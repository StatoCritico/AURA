"""Client del servizio `bim` (cartella bim/, progettazione/aura_bim.md): conversione IFC → Fragments, clash, IDS, confronto.

I file si mandano e si ricevono a blocchi. Gli errori dicono che cosa fare del lavoro in coda:
- ServizioSpento    non configurato o non raggiungibile: il lavoro resta in coda e non conta come tentativo;
- ServizioOccupato  429: resta in coda, si riprova dopo `attesa` secondi;
- LavoroRifiutato   4xx: il file o i parametri non vanno, ritentare non serve;
- ErroreServizio    5xx, tempo scaduto o connessione caduta a metà: si ritenta un numero limitato di volte."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("common.bim.cliente")

BLOCCO = 1024 * 1024
MAX_RISULTATO = 8 * 1024 * 1024 * 1024  # decompresso, ogni file


class ErroreBim(Exception):
    pass


class ServizioSpento(ErroreBim):
    pass


class ServizioOccupato(ErroreBim):
    def __init__(self, messaggio: str, attesa: int = 20):
        super().__init__(messaggio)
        self.attesa = attesa


class LavoroRifiutato(ErroreBim):
    pass


class ErroreServizio(ErroreBim):
    pass


def _errore(r: httpx.Response, testo: bytes) -> ErroreBim:
    try:
        dati = json.loads(testo)
        messaggio, dettagli = str(dati.get("errore") or ""), dati.get("dettagli")
        if dettagli:
            messaggio += f" ({dettagli if isinstance(dettagli, str) else json.dumps(dettagli, ensure_ascii=False)})"
    except (ValueError, AttributeError):
        messaggio = testo[:300].decode("utf-8", "replace")
    messaggio = messaggio.strip()[:1000] or f"risposta {r.status_code}"
    if r.status_code == 429:
        attesa = r.headers.get("Retry-After", "")
        return ServizioOccupato("Il servizio BIM ha altre lavorazioni in corso: si riprova tra poco",
                                min(600, max(5, int(attesa))) if attesa.isdigit() else 20)  # fmt: skip
    if r.status_code in (401, 403):
        return ServizioSpento("Il servizio BIM rifiuta la chiave: controllare BIM_API_KEY")
    if r.status_code in (502, 503):
        return ServizioSpento(f"Il servizio BIM non è disponibile: {messaggio}")
    if r.status_code == 413:
        return LavoroRifiutato(_troppo_grande(messaggio))
    if 400 <= r.status_code < 500 and r.status_code != 408:
        return LavoroRifiutato(messaggio)
    return ErroreServizio(f"Errore del servizio BIM: {messaggio}")


def _troppo_grande(messaggio: str) -> str:
    """I limiti del servizio sono nel suo file .env, non fra le impostazioni di AURA: si dice quale alzare."""
    if "memoria" in messaggio.lower():
        cosa = "La conversione ha bisogno di più memoria: aumentare BIM_MEMORIA_MB e BIM_MEM_LIMIT"
    else:
        cosa = ("Il limite è del servizio BIM, non di AURA: aumentare BIM_MASSIMO_MB e, in proporzione, BIM_MEMORIA_MB e "
                "BIM_MEM_LIMIT (circa 350 MB più 10 per ogni MB di IFC)")
    return f"{messaggio}. {cosa} nel file .env del servizio, riavviarlo e poi premere «Riconverti»"


class ClienteBim:
    def __init__(self, url: str, chiave: str = "", timeout: float = 3900.0, http: httpx.AsyncClient | None = None):
        self.url = (url or "").strip().rstrip("/")
        self.chiave = chiave
        self.timeout = httpx.Timeout(timeout, connect=10.0, pool=None)
        self._http = http
        self._mio = http is None

    @property
    def configurato(self) -> bool:
        return bool(self.url)

    async def close(self) -> None:
        if self._mio and self._http is not None:
            await self._http.aclose()
            self._http = None

    def _client(self) -> httpx.AsyncClient:
        if not self.configurato:
            raise ServizioSpento("Il servizio BIM non è configurato (BIM_URL): il lavoro resta in coda")
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout, trust_env=False)  # rete interna: mai dal proxy
        return self._http

    @staticmethod
    def _rete(e: httpx.HTTPError) -> ErroreBim:
        if isinstance(e, httpx.ConnectError | httpx.ConnectTimeout | httpx.UnsupportedProtocol):
            return ServizioSpento("Il servizio BIM non è raggiungibile: il lavoro resta in coda e riparte da solo")
        if isinstance(e, httpx.TimeoutException):
            return ErroreServizio("Il servizio BIM non ha finito nel tempo massimo")
        return ErroreServizio(f"Collegamento con il servizio BIM interrotto ({type(e).__name__})")

    async def _json(self, metodo: str, percorso: str, timeout: float | None = None, **altro) -> dict[str, Any]:
        http = self._client()
        try:
            r = await http.request(metodo, self.url + percorso, headers={"X-API-Key": self.chiave},
                                   timeout=timeout or self.timeout, **altro)  # fmt: skip
        except httpx.HTTPError as e:
            raise self._rete(e) from e
        if r.status_code != 200:
            raise _errore(r, r.content)
        try:
            dati = r.json()
        except ValueError as e:
            raise ErroreServizio("Risposta del servizio BIM non valida") from e
        if not isinstance(dati, dict):
            raise ErroreServizio("Risposta del servizio BIM non valida")
        return dati

    async def versione(self) -> dict[str, Any]:
        """{servizio, componenti, node}: è anche la prova che il servizio risponde."""
        return await self._json("GET", "/versione", timeout=5.0)

    async def libero(self) -> None:
        """ServizioOccupato se sta già lavorando al massimo: chiederlo prima evita di mandare un IFC da centinaia di MB
        per sentirsi rispondere 429. Il limite vero resta il 429."""
        stato = await self._json("GET", "/healthz", timeout=5.0)
        posti, presi = stato.get("parallele"), stato.get("in_corso")
        if isinstance(posti, int) and isinstance(presi, int) and presi >= posti:
            raise ServizioOccupato("Il servizio BIM ha altre lavorazioni in corso: si riprova tra poco")

    async def converti(self, ifc: Path, uscita: Path) -> dict[str, Any]:
        """Manda l'IFC e mette in [uscita] modello.frag e indice.json; restituisce esito.json."""
        await self.libero()
        http = self._client()
        dimensione = (await asyncio.to_thread(ifc.stat)).st_size
        provvisorio = uscita / "risposta.zip"
        try:
            async with http.stream("POST", f"{self.url}/api/converti", content=_blocchi(ifc), timeout=self.timeout, headers={
                "X-API-Key": self.chiave, "Content-Type": "application/octet-stream", "Content-Length": str(dimensione),
            }) as r:  # fmt: skip
                if r.status_code != 200:
                    raise _errore(r, await r.aread())
                with open(provvisorio, "wb") as f:
                    async for blocco in r.aiter_bytes(BLOCCO):
                        await asyncio.to_thread(f.write, blocco)
        except httpx.HTTPError as e:
            raise self._rete(e) from e
        return await asyncio.to_thread(_estrai, provvisorio, uscita)

    async def clash(self, modelli: list[Path], parametri: dict[str, Any], elementi: dict[str, Any] | None = None) -> dict[str, Any]:
        """Più .frag (m0, m1...) e i parametri del contratto. [elementi]: gli id già scelti (common/bim/coordinamento.py); vanno
        in un file, perché i campi di una richiesta multipart hanno un limite di 1 MB."""
        await self.libero()
        file = {f"m{i}": p for i, p in enumerate(modelli)}
        dati = {"parametri": json.dumps(parametri)}
        if elementi is None:
            return await self._con_file("/api/clash", file, dati, "application/octet-stream")
        with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
            scelti = Path(t) / "elementi.json"
            await asyncio.to_thread(lambda: scelti.write_text(json.dumps(elementi, separators=(",", ":"))))
            return await self._con_file("/api/clash", {**file, "elementi": scelti}, dati, "application/octet-stream")

    async def ids(self, modelli: list[Path], ids: Path, parametri: dict[str, Any]) -> dict[str, Any]:
        """Più .frag e l'IDS già letto (common/bim/ids.py: leggi, in JSON): riepilogo ed esiti come quelli del visualizzatore."""
        await self.libero()
        try:
            return await self._con_file("/api/ids", {"ids": ids, **{f"m{i}": p for i, p in enumerate(modelli)}}, {"parametri": json.dumps(parametri)},
                                        "application/octet-stream")  # fmt: skip
        except LavoroRifiutato as e:
            if "Indirizzo sconosciuto" in str(e):
                raise LavoroRifiutato("Il servizio BIM installato non sa eseguire gli IDS: aggiornarlo alla stessa versione di AURA") from e
            raise

    async def leggi_dati(self, ifc: Path, guid: list[str], proprieta: list[list[str]]) -> dict[str, Any]:
        """Attributi e proprietà di adesso degli elementi, con il tipo di dato e la provenienza (bim/src/server/scrivi.js)."""
        return await self._scrivi(ifc, {"modo": "leggi", "guid": guid, "proprieta": proprieta})

    async def scrivi_dati(self, ifc: Path, modifiche: list[dict[str, Any]], uscita: Path) -> dict[str, Any]:
        """Scrive in [uscita] un IFC nuovo con le [modifiche]; restituisce i conti del servizio. L'originale non si tocca."""
        return await self._scrivi(ifc, {"modo": "scrivi", "modifiche": modifiche}, uscita)

    async def _scrivi(self, ifc: Path, richiesta: dict[str, Any], uscita: Path | None = None) -> dict[str, Any]:
        await self.libero()
        with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
            corpo, zip_ = Path(t) / "richiesta.json", Path(t) / "risposta.zip"
            await asyncio.to_thread(lambda: corpo.write_text(json.dumps(richiesta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"))
            try:
                if uscita is None:
                    return await self._con_file("/api/scrivi", {"ifc": ifc, "richiesta": corpo}, {}, "application/octet-stream")
                with open(ifc, "rb") as f, open(corpo, "rb") as g:
                    parti = {"ifc": ("ifc", f, "application/octet-stream"), "richiesta": ("richiesta", g, "application/json")}
                    async with self._client().stream("POST", f"{self.url}/api/scrivi", files=parti, headers={"X-API-Key": self.chiave}, timeout=self.timeout) as r:
                        if r.status_code != 200:
                            raise _errore(r, await r.aread())
                        with open(zip_, "wb") as z:
                            async for blocco in r.aiter_bytes(BLOCCO):
                                await asyncio.to_thread(z.write, blocco)
            except httpx.HTTPError as e:
                raise self._rete(e) from e
            except LavoroRifiutato as e:
                if "Indirizzo sconosciuto" in str(e):
                    raise LavoroRifiutato("Il servizio BIM installato non sa correggere gli IFC: aggiornarlo alla stessa versione di AURA") from e
                raise
            return await asyncio.to_thread(_estrai_ifc, zip_, uscita)

    async def confronta(self, prima: Path, dopo: Path) -> dict[str, Any]:
        """Due indici (indice.json non compresso): riepilogo e gli elenchi aggiunti, tolti, modificati."""
        return await self._con_file("/api/confronta", {"prima": prima, "dopo": dopo}, {}, "application/json")

    async def _con_file(self, percorso: str, file: dict[str, Path], dati: dict[str, str], tipo: str) -> dict[str, Any]:
        aperti: list[Any] = []
        try:
            for p in file.values():
                aperti.append(open(p, "rb"))  # noqa: SIM115 - chiusi nel finally
            parti = {k: (p.name, f, tipo) for (k, p), f in zip(file.items(), aperti, strict=True)}
            return await self._json("POST", percorso, files=parti, data=dati)
        finally:
            for f in aperti:
                f.close()


async def _blocchi(percorso: Path) -> AsyncIterator[bytes]:
    with open(percorso, "rb") as f:
        while blocco := await asyncio.to_thread(f.read, BLOCCO):
            yield blocco


def _estrai(zip_: Path, uscita: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(zip_) as z:
            esito = json.loads(z.read("esito.json")) if "esito.json" in z.namelist() else {}
            for nome in ("modello.frag", "indice.json"):
                info = z.getinfo(nome)
                if info.file_size > MAX_RISULTATO:
                    raise ErroreServizio(f"Risultato troppo grande: {nome}")
                with z.open(info) as da, open(uscita / nome, "wb") as a:
                    while blocco := da.read(BLOCCO):
                        a.write(blocco)
                if not info.file_size:
                    raise ErroreServizio(f"Il servizio BIM ha restituito un {nome} vuoto")
    except (zipfile.BadZipFile, KeyError, ValueError, EOFError) as e:
        raise ErroreServizio("Risposta del servizio BIM incompleta") from e
    finally:
        zip_.unlink(missing_ok=True)
    return esito if isinstance(esito, dict) else {}


def _estrai_ifc(zip_: Path, uscita: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(zip_) as z:
            info = z.getinfo("corretto.ifc")
            if not 0 < info.file_size <= MAX_RISULTATO:
                raise ErroreServizio("Il servizio BIM ha restituito un IFC vuoto o troppo grande")
            with z.open(info) as da, open(uscita, "wb") as a:
                while blocco := da.read(BLOCCO):
                    a.write(blocco)
            return json.loads(z.read("esito.json"))
    except (zipfile.BadZipFile, KeyError, ValueError, EOFError) as e:
        raise ErroreServizio("Risposta del servizio BIM incompleta") from e


def crea_cliente(settings) -> ClienteBim:
    return ClienteBim(getattr(settings, "bim_url", ""), getattr(settings, "bim_api_key", ""), getattr(settings, "bim_timeout", 3900.0))
