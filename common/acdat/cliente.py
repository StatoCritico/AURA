"""Client di OpenCDE: Foundation API 1.0/1.1, Documents API 1.0, BCF API 2.1/3.0 (github.com/buildingSMART).

Nessuna conoscenza di un prodotto: gli indirizzi si scoprono da `/foundation/versions` (o da `/bcf/versions`, come fanno i
servizi con la sola BCF API 2.1), quelli dei documenti dai `links` delle risposte."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx

from common.acdat.rete import (AccessoNecessario, Canale, ErroreAcdat, IndirizzoRifiutato, Irraggiungibile, NonOfferto, NonPermesso, Politica, Rifiutata,
                               RispostaNonValida, errore_http, origine, pulito)  # fmt: skip

# versioni che AURA sa usare, dalla preferita
SUPPORTATE = {"foundation": ("1.1", "1.0"), "documents": ("1.0",), "bcf": ("3.0", "2.1")}
NOMI_API = {"foundation": "Foundation API", "documents": "Documents API", "bcf": "BCF API"}
MAX_TOPIC = 5000
PAGINA = 200
BLOCCO = 1024 * 1024
FILE = httpx.Timeout(120.0, connect=10.0)
COMPLETAMENTO = httpx.Timeout(900.0, connect=10.0)  # il servizio ricompone il file: può durare minuti
MAX_IMMAGINE = 10 * 1024 * 1024
# intestazioni che il servizio non può imporre nell'invio delle parti
_INTESTAZIONI_VIETATE = re.compile(r"^(host|authorization|cookie|connection|transfer-encoding|te|trailer|upgrade|expect|content-length|proxy-.*)$", re.I)
_INTESTAZIONE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}$")


def normalizza_base(url: str) -> str:
    """L'indirizzo scritto dall'amministratore, senza i percorsi di OpenCDE che può aver copiato."""
    u = (url or "").strip().rstrip("/")
    return re.sub(r"/(foundation|bcf|documents)(/(versions|v?\d+(\.\d+)*))?$", "", u, flags=re.I).rstrip("/")


def _versione(testo: Any) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", str(testo or ""))[:3])


class ClienteAcdat:
    def __init__(self, politica: Politica, credenziali=None, http: httpx.AsyncClient | None = None, ca_file: str = ""):
        self.canale = Canale(politica, credenziali, http, ca_file)
        self.politica = politica
        self.base = politica.base
        self.api: dict[str, dict[str, Any]] = {}  # api scelta -> {versione, url}
        self.dichiarate: list[dict[str, Any]] = []
        self.accesso: dict[str, Any] | None = None

    async def __aenter__(self) -> ClienteAcdat:
        return self

    async def __aexit__(self, *_) -> None:
        await self.canale.chiudi()

    # --- Foundation ---------------------------------------------------------------------------------------

    async def scopri(self) -> list[dict[str, Any]]:
        """Le API dichiarate, con quella che AURA userà di ognuna in `self.api`."""
        vecchio, rifiuti = False, (NonOfferto, RispostaNonValida, AccessoNecessario, NonPermesso, Rifiutata)
        try:
            r = (await self.canale.chiedi("GET", f"{self.base}/foundation/versions", credenziali=False)).oggetto()
        except rifiuti as e:
            try:  # BCF API 2.1 senza Foundation API: gli elenchi stanno sotto /bcf
                r = (await self.canale.chiedi("GET", f"{self.base}/bcf/versions", credenziali=False)).oggetto()
                vecchio = True
            except rifiuti:
                raise RispostaNonValida(f"A questo indirizzo non risponde un ACDat OpenCDE. {e}", e.stato) from e
        voci = r.get("versions")
        if not isinstance(voci, list):
            raise RispostaNonValida("L'elenco delle API non segue la Foundation API: manca «versions»")
        self.api, self.dichiarate, trovate = {}, [], {}
        for v in voci[:100]:
            if not isinstance(v, dict):
                continue
            nome = "bcf" if vecchio else pulito(v.get("api_id"), 40).lower()
            numero = pulito(v.get("version_id"), 20).lower().removeprefix("v")
            if not nome or not numero:
                continue
            voce: dict[str, Any] = {"api": nome, "versione": numero, "url": None, "usabile": False, "motivo": None}
            self.dichiarate.append(voce)
            if numero not in SUPPORTATE.get(nome, ()):
                nuova = nome in SUPPORTATE and _versione(numero) > _versione(SUPPORTATE[nome][0])
                voce["motivo"] = ("versione più recente di quelle che AURA conosce" if nuova else "versione che AURA non usa" if nome in SUPPORTATE
                                  else "API che AURA non usa")  # fmt: skip
                continue
            url = v.get("api_base_url") or f"{self.base}/{nome}/{numero}"
            try:
                voce["url"] = self.politica.controlla(str(url).rstrip("/"), NOMI_API[nome])
            except IndirizzoRifiutato as e:
                voce["motivo"] = str(e)
                continue
            voce["usabile"] = True
            trovate[nome, numero] = voce
        for nome, versioni in SUPPORTATE.items():
            if scelta := next((trovate[nome, x] for x in versioni if (nome, x) in trovate), None):
                self.api[nome] = {"versione": scelta["versione"], "url": scelta["url"]}
        self.canale.fidati(a["url"] for a in self.api.values())
        return self.dichiarate

    def usa(self, api: dict[str, dict[str, Any]]) -> None:
        """API già scoperte da una verifica precedente (gli indirizzi si ricontrollano)."""
        self.api = {k: v for k, v in (api or {}).items() if k in SUPPORTATE and isinstance(v, dict) and v.get("url")}
        self.canale.fidati(a["url"] for a in self.api.values())

    async def _url(self, api: str) -> str:
        if not self.api:
            await self.scopri()
        if api not in self.api:
            raise NonOfferto(f"L'ACDat non offre la {NOMI_API[api]} in una versione che AURA usa")
        return self.api[api]["url"]

    async def informazioni_accesso(self) -> dict[str, Any]:
        """{auth_url, token_url, basic, flussi} dalla risorsa pubblica `auth`."""
        if self.accesso is None:
            if not self.api:
                await self.scopri()
            radice = (self.api.get("foundation") or self.api.get("bcf") or {}).get("url")
            if not radice:
                raise NonOfferto("L'ACDat non offre una Foundation API in una versione che AURA usa")
            r = (await self.canale.chiedi("GET", f"{radice}/auth", credenziali=False)).oggetto()
            flussi = r.get("supported_oauth2_flows")
            self.accesso = {
                "auth_url": r.get("oauth2_auth_url") or None, "token_url": r.get("oauth2_token_url") or None,
                "basic": r.get("http_basic_supported") is True,
                "flussi": [pulito(x, 60) for x in flussi[:20]] if isinstance(flussi, list) else [],
            }  # fmt: skip
        return self.accesso

    async def utente(self) -> dict[str, str]:
        if not self.api:
            await self.scopri()
        radice = (self.api.get("foundation") or self.api.get("bcf") or {}).get("url")
        if not radice:
            raise NonOfferto("L'ACDat non offre una Foundation API in una versione che AURA usa")
        r = (await self.canale.chiedi("GET", f"{radice}/current-user", massimo=1024 * 1024)).oggetto()
        return {"id": pulito(r.get("id")), "nome": pulito(r.get("name"))}

    # --- Documents ------------------------------------------------------------------------------------------

    def _pagina(self, r: dict[str, Any], campo: str) -> str:
        """Un indirizzo da aprire nel browser della persona: solo sugli host del collegamento."""
        return self.politica.controlla(r.get(campo), "Pagina dell'ACDat")

    async def seleziona(self, ritorno: str, contesto: str | None = None, estensioni: list[str] | None = None, durata: int = 3600) -> dict[str, Any]:
        """Apre una selezione: la persona sceglie i documenti nelle pagine dell'ACDat."""
        corpo: dict[str, Any] = {"callback": {"url": ritorno, "expires_in": durata}}
        if contesto:
            corpo["server_context"] = contesto
        if estensioni:
            corpo["supported_file_extensions"] = estensioni
        r = (await self.canale.chiedi("POST", f"{await self._url('documents')}/select-documents", corpo=corpo)).oggetto()
        return {"url": self._pagina(r, "select_documents_url"), "scade_fra": _intero(r.get("expires_in"))}

    async def documenti_scelti(self, url: str) -> tuple[str | None, list[dict[str, Any]]]:
        r = (await self.canale.chiedi("GET", url, cosa="Elenco dei documenti scelti")).oggetto()
        voci = r.get("documents")
        if not isinstance(voci, list):
            raise RispostaNonValida("L'elenco dei documenti scelti non segue la Documents API")
        contesto = r.get("server_context")
        return contesto if isinstance(contesto, str) and len(contesto) <= 20_000 else None, [versione_documento(x) for x in voci[:500]]

    async def versione(self, url: str) -> dict[str, Any]:
        return versione_documento((await self.canale.chiedi("GET", url, cosa="Versione del documento")).oggetto())

    async def metadati(self, url: str) -> list[dict[str, Any]]:
        r = (await self.canale.chiedi("GET", url, cosa="Metadati del documento", massimo=4 * 1024 * 1024)).oggetto()
        voci = r.get("metadata") if isinstance(r.get("metadata"), list) else []
        return [{"nome": pulito(v.get("name"), 100), "valore": [pulito(x, 500) for x in (v.get("value") or [])[:50]], "tipo": pulito(v.get("data_type"), 20)}
                for v in voci[:200] if isinstance(v, dict) and isinstance(v.get("value") or [], list)]  # fmt: skip

    async def ultime_versioni(self, ids: list[str]) -> list[dict[str, Any]]:
        """`POST /document-versions`: è un'interrogazione, nell'ACDat non cambia niente."""
        r = (await self.canale.chiedi("POST", f"{await self._url('documents')}/document-versions", corpo={"document_ids": ids})).oggetto()
        voci = r.get("versions")
        if not isinstance(voci, list):
            raise RispostaNonValida("La risposta sulle versioni non segue la Documents API: manca «versions»")
        return [versione_documento(x) for x in voci[:2000]]

    async def scarica(self, url: str, destinazione: Path, massimo: int, atteso: int | None = None) -> tuple[int, str]:
        """Scrive il file a blocchi: (byte, SHA-256). L'indirizzo può essere di un deposito esterno: senza credenziali."""
        impronta, n = hashlib.sha256(), 0
        async with self.canale.flusso("GET", url, cosa="Scaricamento", tempi=FILE) as r:
            if not 200 <= r.status_code < 300:
                raise errore_http(r.status_code, await self.canale.leggi(r, 1024 * 1024))
            dichiarata = r.headers.get("Content-Length", "")
            if (dichiarata.isdigit() and int(dichiarata) > massimo) or (atteso or 0) > massimo:
                raise RispostaNonValida(f"File troppo grande: massimo {massimo // 1024 // 1024} MB")
            with open(destinazione, "wb") as f:
                try:
                    async for blocco in r.aiter_bytes(BLOCCO):
                        n += len(blocco)
                        if n > massimo:
                            raise RispostaNonValida(f"File troppo grande: massimo {massimo // 1024 // 1024} MB")
                        impronta.update(blocco)
                        await asyncio.to_thread(f.write, blocco)
                except httpx.HTTPError as e:
                    raise Irraggiungibile(f"Scaricamento interrotto ({type(e).__name__})") from e
        if atteso is not None and n != atteso:
            raise RispostaNonValida(f"Il file arrivato è di {n} byte, l'ACDat ne dichiarava {atteso}")
        return n, impronta.hexdigest()

    async def apri_invio(self, file: list[dict[str, str]], ritorno: str, contesto: str | None = None, durata: int = 3600) -> dict[str, Any]:
        """[file]: {file_name, session_file_id, document_id?}. La persona indica cartella e metadati nelle pagine dell'ACDat."""
        corpo: dict[str, Any] = {"callback": {"url": ritorno, "expires_in": durata}, "files": file}
        if contesto:
            corpo["server_context"] = contesto
        r = (await self.canale.chiedi("POST", f"{await self._url('documents')}/upload-documents", corpo=corpo)).oggetto()
        return {"url": self._pagina(r, "upload_ui_url"), "scade_fra": _intero(r.get("expires_in")), "massimo": _intero(r.get("max_size_in_bytes"))}

    async def istruzioni_invio(self, url: str, file: list[dict[str, Any]]) -> tuple[str | None, dict[str, dict[str, Any]]]:
        """(server_context, {session_file_id: istruzioni}) dopo che la persona ha finito nel browser."""
        r = (await self.canale.chiedi("POST", url, corpo={"files": file}, cosa="Istruzioni di invio")).oggetto()
        voci = r.get("documents_to_upload")
        if not isinstance(voci, list):
            raise RispostaNonValida("Le istruzioni di invio non seguono la Documents API")
        contesto = r.get("server_context")
        return contesto if isinstance(contesto, str) else None, {str(v.get("session_file_id")): v for v in voci if isinstance(v, dict)}

    async def invia_file(self, percorso: Path, dimensione: int, istruzioni: dict[str, Any], avanzamento=None) -> dict[str, Any]:
        """Manda le parti come dice il servizio e chiude; se qualcosa non va annulla l'invio. Restituisce la DocumentVersion."""
        try:
            for i, parte in enumerate(parti := _parti(istruzioni, dimensione)):
                await self._invia_parte(percorso, parte)
                if avanzamento:
                    await avanzamento(i + 1, len(parti))
            r = await self.canale.chiedi("POST", _link(istruzioni, "upload_completion"), cosa="Chiusura dell'invio", tempi=COMPLETAMENTO, contenuto=b"")
            return versione_documento(r.oggetto())
        except BaseException:
            try:
                await asyncio.shield(self.canale.chiedi("POST", _link(istruzioni, "upload_cancellation"), cosa="Annullamento dell'invio", contenuto=b""))
            except (ErroreAcdat, asyncio.CancelledError):
                pass
            raise

    async def _invia_parte(self, percorso: Path, p: dict[str, Any]) -> None:
        autorizza = p["autorizza"]
        if autorizza and origine(p["url"]) not in self.canale.origini:
            raise IndirizzoRifiutato("L'ACDat chiede di mandare le credenziali a un altro host: invio fermato")
        lunghezza = len(p["prima"]) + p["fine"] - p["inizio"] + 1 + len(p["dopo"])

        async def corpo():
            if p["prima"]:
                yield p["prima"]
            resto = p["fine"] - p["inizio"] + 1
            with open(percorso, "rb") as f:
                f.seek(p["inizio"])
                while resto:
                    blocco = await asyncio.to_thread(f.read, min(BLOCCO, resto))
                    if not blocco:
                        raise RispostaNonValida("Il file è cambiato durante l'invio")
                    resto -= len(blocco)
                    yield blocco
            if p["dopo"]:
                yield p["dopo"]

        testate = {"Content-Type": "application/octet-stream", **p["intestazioni"], "Content-Length": str(lunghezza)}
        async with self.canale.flusso(p["metodo"], p["url"], cosa="Invio di una parte", credenziali=autorizza, intestazioni=testate,
                                      contenuto=corpo(), tempi=FILE) as r:  # fmt: skip
            if not 200 <= r.status_code < 300:
                raise errore_http(r.status_code, await self.canale.leggi(r, 1024 * 1024))

    # --- BCF ------------------------------------------------------------------------------------------------

    async def _bcf(self, *parti: str) -> str:
        return "/".join([await self._url("bcf"), *(quote(str(p), safe="") for p in parti)])

    async def progetti(self) -> list[dict[str, Any]]:
        return [{"id": str(p["project_id"])[:191], "nome": pulito(p.get("name"), 255) or str(p["project_id"])[:100]}
                for p in (await self.canale.chiedi("GET", await self._bcf("projects"))).elenco()[:2000] if p.get("project_id")]  # fmt: skip

    async def estensioni(self, progetto: str) -> dict[str, Any]:
        """Vocabolari e permessi del progetto; un elenco che manca è None: «non detto», non «vuoto» (Foundation API, 1.10)."""
        r = (await self.canale.chiedi("GET", await self._bcf("projects", progetto, "extensions"))).oggetto()

        def voci(k: str) -> list[str] | None:
            v = r.get(k)
            return [pulito(x, 200) for x in v[:2000] if x] if isinstance(v, list) else None

        return {"tipi": voci("topic_type"), "stati": voci("topic_status"), "etichette": voci("topic_label"), "priorita": voci("priority"),
                "utenti": voci("users") if "users" in r else voci("user_id_type"), "azioni_progetto": voci("project_actions"),
                "azioni_topic": voci("topic_actions"), "azioni_commento": voci("comment_actions")}  # fmt: skip

    async def topic(self, progetto: str, massimo: int = MAX_TOPIC) -> tuple[list[dict[str, Any]], bool]:
        """(topic, troncato). Le pagine con $top e $skip sono di OData: chi non le conosce manda sempre lo stesso elenco, e ci
        si ferma quando non arriva niente di nuovo."""
        visti: dict[str, dict[str, Any]] = {}
        indirizzo, salta = await self._bcf("projects", progetto, "topics"), 0
        while len(visti) < massimo:
            q = urlencode({"$orderby": "creation_date asc", "$top": min(PAGINA, massimo), "$skip": salta, "includeAuthorization": "true"}, safe="$")
            pagina = [t for t in (await self.canale.chiedi("GET", f"{indirizzo}?{q}")).elenco() if t.get("guid")]
            nuovi = {str(t["guid"]): t for t in pagina if str(t["guid"]) not in visti}
            if not nuovi:
                return list(visti.values()), False
            visti |= nuovi
            salta += len(pagina)
        return list(visti.values())[:massimo], True

    async def leggi_topic(self, progetto: str, guid: str) -> dict[str, Any]:
        return (await self.canale.chiedi("GET", await self._bcf("projects", progetto, "topics", guid))).oggetto()

    async def crea_topic(self, progetto: str, corpo: dict[str, Any]) -> dict[str, Any]:
        return (await self.canale.chiedi("POST", await self._bcf("projects", progetto, "topics"), corpo=corpo)).oggetto()

    async def cambia_topic(self, progetto: str, guid: str, corpo: dict[str, Any]) -> dict[str, Any]:
        return (await self.canale.chiedi("PUT", await self._bcf("projects", progetto, "topics", guid), corpo=corpo)).oggetto()

    async def commenti(self, progetto: str, guid: str) -> list[dict[str, Any]]:
        return (await self.canale.chiedi("GET", await self._bcf("projects", progetto, "topics", guid, "comments"))).elenco()[:5000]

    async def crea_commento(self, progetto: str, guid: str, corpo: dict[str, Any]) -> dict[str, Any]:
        return (await self.canale.chiedi("POST", await self._bcf("projects", progetto, "topics", guid, "comments"), corpo=corpo)).oggetto()

    async def viste(self, progetto: str, guid: str) -> list[dict[str, Any]]:
        return (await self.canale.chiedi("GET", await self._bcf("projects", progetto, "topics", guid, "viewpoints"))).elenco()[:500]

    async def vista_intera(self, progetto: str, guid: str, vista: dict[str, Any]) -> dict[str, Any]:
        """La vista con gli elementi e l'immagine, che la BCF API dà con richieste separate."""
        v, radice = dict(vista), ("projects", progetto, "topics", guid, "viewpoints", str(vista["guid"]))
        componenti = dict(v.get("components") or {})
        for nome in ("selection", "coloring", "visibility"):
            if nome in componenti:
                continue
            try:
                r = (await self.canale.chiedi("GET", await self._bcf(*radice, nome))).json()
            except NonOfferto:
                continue
            valore = r.get(nome) if isinstance(r, dict) and nome in r else r if isinstance(r, list) or nome == "visibility" else None
            if valore:
                componenti[nome] = valore
        if componenti:
            v["components"] = componenti
        foto = v.pop("snapshot", None)
        if foto and not (isinstance(foto, dict) and foto.get("snapshot_data")):
            try:
                r = await self.canale.chiedi("GET", await self._bcf(*radice, "snapshot"), massimo=MAX_IMMAGINE, intestazioni={"Accept": "image/png, image/jpeg"})
                foto = {"snapshot_data": base64.b64encode(r.corpo).decode()} if r.corpo else None
            except (NonOfferto, RispostaNonValida):
                foto = None
        if foto:
            v["snapshot"] = foto
        return v

    async def crea_vista(self, progetto: str, guid: str, corpo: dict[str, Any]) -> dict[str, Any]:
        return (await self.canale.chiedi("POST", await self._bcf("projects", progetto, "topics", guid, "viewpoints"), corpo=corpo)).oggetto()


# --- forme delle risposte -----------------------------------------------------------------------------------


def _intero(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _link(d: dict[str, Any], nome: str) -> str:
    v = d.get(nome)
    url = v.get("url") if isinstance(v, dict) else None
    if not isinstance(url, str) or not url:
        raise RispostaNonValida(f"Nella risposta dell'ACDat manca l'indirizzo «{nome}»")
    return url


def nome_file(testo: Any) -> str:
    """Nome di file arrivato da fuori: senza cartelle, caratteri vietati, punti all'inizio."""
    nome = pulito(str(testo or "").replace("\\", "/").rsplit("/", 1)[-1], 4000)
    nome = re.sub(r'[<>:"/\\|?*]', "_", nome).strip(". ") or "documento"
    base, est = os.path.splitext(nome)
    return f"{base[: 180 - len(est)]}{est}" if len(est) <= 20 else nome[:180]


def versione_documento(d: Any) -> dict[str, Any]:
    """Una DocumentVersion dello standard, con i campi obbligatori controllati."""
    if not isinstance(d, dict) or not d.get("document_id") or not isinstance(d.get("links"), dict):
        raise RispostaNonValida("Un documento dell'ACDat non segue la Documents API (document_id e links)")
    if len(str(d["document_id"])) > 255:
        raise RispostaNonValida("Identificativo del documento troppo lungo")
    file = d.get("file_description") if isinstance(d.get("file_description"), dict) else {}
    link = {k: v["url"] for k, v in d["links"].items() if isinstance(v, dict) and isinstance(v.get("url"), str) and len(v["url"]) <= 4000}
    indice = _intero(d.get("version_index")) or 0
    nome = nome_file(file.get("name") or d.get("title"))
    return {"documento_id": str(d["document_id"]), "versione": pulito(d.get("version_number"), 100) or str(indice), "indice": indice,
            "titolo": pulito(d.get("title"), 255) or nome, "nome_file": nome, "dimensione": _intero(file.get("size_in_bytes")),
            "creato": pulito(d.get("creation_date"), 40) or None, "link": link}  # fmt: skip


def _parti(istruzioni: dict[str, Any], dimensione: int) -> list[dict[str, Any]]:
    """Le parti da mandare, controllate: insieme coprono il file esattamente una volta."""
    voci = istruzioni.get("upload_file_parts")
    if not isinstance(voci, list) or not voci or len(voci) > 20_000:
        raise RispostaNonValida("Le istruzioni di invio non hanno le parti del file")
    parti = []
    for v in voci:
        inizio, fine = _intero(v.get("content_range_start")), _intero(v.get("content_range_end"))
        metodo = str(v.get("http_method") or "").upper()
        if inizio is None or fine is None or metodo not in ("PUT", "POST") or not isinstance(v.get("url"), str):
            raise RispostaNonValida("Una parte dell'invio non segue la Documents API")
        intestazioni = {}
        aggiunte = v.get("additional_headers")
        for h in (aggiunte.get("values") if isinstance(aggiunte, dict) else None) or []:
            nome, valore = str(h.get("name") or ""), str(h.get("value") or "")
            if _INTESTAZIONE.match(nome) and not _INTESTAZIONI_VIETATE.match(nome) and valore.isprintable() and len(valore) <= 4000:
                intestazioni[nome] = valore
        forma = v.get("multipart_form_data") if isinstance(v.get("multipart_form_data"), dict) else {}
        try:
            prima, dopo = (base64.b64decode(forma.get(k) or "", validate=True) for k in ("prefix", "suffix"))
        except (binascii.Error, ValueError, TypeError) as e:
            raise RispostaNonValida("Le istruzioni di invio hanno una cornice non valida") from e
        parti.append({"url": v["url"], "metodo": metodo, "inizio": inizio, "fine": fine, "intestazioni": intestazioni, "prima": prima, "dopo": dopo,
                      "autorizza": v.get("include_authorization") is True})  # fmt: skip
    atteso = 0
    for p in sorted(parti, key=lambda p: p["inizio"]):
        # un file vuoto può avere una parte 0..-1
        if p["inizio"] != atteso or p["fine"] < p["inizio"] - (1 if not dimensione else 0):
            raise RispostaNonValida("Le parti chieste dall'ACDat non coprono il file una volta sola")
        atteso = p["fine"] + 1
    if atteso != dimensione:
        raise RispostaNonValida("Le parti chieste dall'ACDat non corrispondono alla dimensione del file")
    return parti


def schermo(url: str) -> str:
    """Schema e host di un indirizzo, per i messaggi e i registri: mai percorso e parametri."""
    u = urlsplit(url)
    return f"{u.scheme}://{u.hostname or ''}{f':{u.port}' if u.port else ''}"
