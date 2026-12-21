# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
#
# Parte del servizio visure-sister, derivato da visura-api di zornade
# (https://github.com/zornade/visura-api), AGPL-3.0-only.
"""Lavori di scarico dei documenti: coda per sessione (uno alla volta), file in
/dati/lavori/<lavoro_id>/ con impronta sha256, pulizia dopo CONSERVA_ORE."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import flussi, portale
from .config import Config
from .sessioni import ErroreSessione, GestoreSessioni, Sessione, _iso

log = logging.getLogger("visure.lavori")

CATASTI = ("F", "T")
ELEMENTI_MASSIMI = 2000
NOME_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")
CAMPI_IMMOBILE = ("catasto", "belfiore", "comune", "sezione", "foglio", "particella", "subalterno")


@dataclass
class Lavoro:
    id: str
    sessione_id: str
    canale: str
    riferimento: str | None
    elementi: list[dict] | str
    documenti: list[str]
    pausa: float
    cartella: Path
    stato: str = "in_coda"
    totale: int = 0
    fatti: int = 0
    risultati: list[dict] = field(default_factory=list)
    messaggio: str = ""
    creato_il: float = field(default_factory=time.time)
    concluso_il: float | None = None
    fermare: bool = False
    cancellato: bool = False
    # 21/12/2026: «solo elenco» (canale personale): gli immobili con le colonne visibili, nessun documento
    solo_elenco: bool = False
    visure_soggetto: str | None = None  # «sintetica» o «analitica»: dopo l'elenco, una per denominazione × provincia
    elenco: list[dict] | None = None
    ricognizione: dict | None = None
    note: list[str] = field(default_factory=list)

    @property
    def concluso(self) -> bool:
        return self.stato in ("completato", "fermato", "errore")

    def descrivi(self) -> dict:
        return {
            "lavoro_id": self.id,
            "sessione_id": self.sessione_id,
            "riferimento": self.riferimento,
            "stato": self.stato,
            "totale": self.totale,
            "fatti": self.fatti,
            "messaggio": self.messaggio,
            "creato_il": _iso(self.creato_il),
            "concluso_il": _iso(self.concluso_il),
            "file_cancellati": self.cancellato,
            "risultati": self.risultati,
            **({"solo_elenco": True, "elenco": self.elenco, "ricognizione": self.ricognizione, "note": self.note}
               if self.solo_elenco else {}),
        }


def _testo(v, nome: str, massimo: int = 40, obbligatorio: bool = False) -> str | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        if obbligatorio:
            raise ErroreSessione(422, f"{nome} mancante")
        return None
    if not isinstance(v, (str, int)) or isinstance(v, bool):
        raise ErroreSessione(422, f"{nome} non valido")
    s = str(v).strip()
    if len(s) > massimo:
        raise ErroreSessione(422, f"{nome} troppo lungo")
    return s


def _documenti(v, dove: str) -> list[str]:
    if not isinstance(v, list) or not v:
        raise ErroreSessione(422, f"{dove}: documenti mancanti")
    if any(d not in portale.DOCUMENTI for d in v):
        raise ErroreSessione(422, f"{dove}: documenti non validi; ammessi: " + ", ".join(portale.DOCUMENTI))
    return list(dict.fromkeys(v))


def valida_elemento(e, i: int, predefiniti: list[str] | None) -> dict:
    if not isinstance(e, dict):
        raise ErroreSessione(422, f"elemento {i + 1}: atteso un oggetto")
    catasto = (_testo(e.get("catasto"), "catasto", 1, True) or "").upper()
    if catasto not in CATASTI:
        raise ErroreSessione(422, f"elemento {i + 1}: catasto F o T")
    el = {
        "chiave": _testo(e.get("chiave"), "chiave", 100) or str(i + 1),
        "catasto": catasto,
        "provincia": _testo(e.get("provincia"), "provincia", 40),
        "comune": _testo(e.get("comune"), "comune", 80),
        "belfiore": (_testo(e.get("belfiore"), "belfiore", 4) or "").upper() or None,
        "sezione": _testo(e.get("sezione"), "sezione", 10),
        "foglio": _testo(e.get("foglio"), "foglio", 10, True),
        "particella": _testo(e.get("particella"), "particella", 10, True),
        "subalterno": _testo(e.get("subalterno"), "subalterno", 10),
    }
    # 21/12/2026: denominazione dell'ente (indice nella pagina degli omonimi) in cui l'elenco ha trovato l'immobile
    if isinstance(e.get("omonimo"), int) and not isinstance(e.get("omonimo"), bool) and 0 <= e["omonimo"] < 100:
        el["omonimo"] = e["omonimo"]
    if not el["comune"] and not el["belfiore"]:
        raise ErroreSessione(422, f"elemento {i + 1}: comune o belfiore obbligatorio")
    if e.get("documenti") is not None:
        el["documenti"] = _documenti(e["documenti"], f"elemento {i + 1}")
    elif predefiniti:
        el["documenti"] = list(predefiniti)
    else:
        raise ErroreSessione(422, f"elemento {i + 1}: documenti mancanti")
    return el


class GestoreLavori:
    def __init__(self, config: Config, sessioni: GestoreSessioni):
        self.config = config
        self.sessioni = sessioni
        self.lavori: dict[str, Lavoro] = {}
        self._pulitore: asyncio.Task | None = None
        sessioni.alla_chiusura = self._sessione_finita

    async def avvia(self) -> None:
        self.config.cartella_lavori.mkdir(parents=True, exist_ok=True)
        await self.pulisci()
        self._pulitore = asyncio.create_task(self._pulisci_sempre(), name="pulizia-lavori")

    async def ferma(self) -> None:
        if self._pulitore:
            self._pulitore.cancel()
            try:
                await self._pulitore
            except (asyncio.CancelledError, Exception):
                pass

    # ----------------------------------------------------------------- creazione
    def crea(self, sess: Sessione, corpo) -> Lavoro:
        if not isinstance(corpo, dict):
            raise ErroreSessione(422, "corpo non valido")
        if sess.stato not in ("pronta", "occupata"):
            raise ErroreSessione(409, f"la sessione non è pronta (stato «{sess.stato}»): completa l'accesso")
        solo_elenco = corpo.get("solo_elenco") is True
        visure_soggetto = corpo.get("visure_soggetto")
        if visure_soggetto is not None and (not solo_elenco or visure_soggetto not in portale.SEL_PERSONALE_VISURA_SOGGETTO):
            raise ErroreSessione(422, "«visure_soggetto» vale con «solo_elenco»: sintetica o analitica")
        predefiniti = _documenti(corpo["documenti"], "lavoro") if corpo.get("documenti") and not solo_elenco else None
        elementi = corpo.get("elementi")
        if solo_elenco and (elementi != "tutti" or sess.canale != "personale"):
            raise ErroreSessione(422, "«solo_elenco» vale con «tutti» nel canale personale")
        if elementi == "tutti":
            if sess.canale != "personale":
                raise ErroreSessione(422, "«tutti» vale solo per il canale personale")
            if not predefiniti and not solo_elenco:
                raise ErroreSessione(422, "con «tutti» servono i documenti del lavoro")
            totale = 0
        else:
            if not isinstance(elementi, list) or not elementi:
                raise ErroreSessione(422, "elementi mancanti")
            if len(elementi) > ELEMENTI_MASSIMI:
                raise ErroreSessione(422, f"troppi elementi (massimo {ELEMENTI_MASSIMI})")
            elementi = [valida_elemento(e, i, predefiniti) for i, e in enumerate(elementi)]
            totale = sum(len(e["documenti"]) for e in elementi)
        pausa = corpo.get("pausa_secondi", self.config.pausa_secondi)
        try:
            pausa = max(0.0, min(60.0, float(pausa)))
        except (TypeError, ValueError):
            raise ErroreSessione(422, "pausa_secondi non valida") from None
        lavoro_id = secrets.token_hex(12)
        cartella = self.config.cartella_lavori / lavoro_id
        cartella.mkdir(parents=True, exist_ok=False)
        lavoro = Lavoro(
            id=lavoro_id,
            sessione_id=sess.id,
            canale=sess.canale,
            riferimento=_testo(corpo.get("riferimento"), "riferimento", 100),
            elementi=elementi,
            documenti=predefiniti or [],
            pausa=pausa,
            cartella=cartella,
            totale=totale,
            solo_elenco=solo_elenco,
            visure_soggetto=visure_soggetto,
        )
        self.lavori[lavoro_id] = lavoro
        sess.coda.put_nowait(lavoro)
        if sess.esecutore is None or sess.esecutore.done():
            sess.esecutore = asyncio.create_task(self._esegui_coda(sess), name=f"lavori-{sess.id}")
        sess.tocca()
        log.info("Lavoro %s in coda (sessione %s, %d documenti)", lavoro_id, sess.id, totale)
        return lavoro

    def trova(self, lavoro_id: str) -> Lavoro:
        lavoro = self.lavori.get(lavoro_id)
        if not lavoro:
            raise ErroreSessione(404, "lavoro non trovato")
        return lavoro

    def file(self, lavoro_id: str, nome: str) -> Path:
        lavoro = self.trova(lavoro_id)
        if not NOME_FILE.match(nome or "") or nome.endswith(".part"):
            raise ErroreSessione(404, "file non trovato")
        percorso = (lavoro.cartella / nome).resolve()
        if percorso.parent != lavoro.cartella.resolve() or not percorso.is_file():
            raise ErroreSessione(404, "file non trovato")
        return percorso

    async def cancella(self, lavoro_id: str) -> Lavoro:
        lavoro = self.trova(lavoro_id)
        if not lavoro.concluso:
            lavoro.fermare = True
            if lavoro.stato == "in_coda":
                self._concludi(lavoro, "fermato", "fermato prima di iniziare")
            else:
                # aspetta che l'esecutore si fermi tra un documento e l'altro (al massimo 2 minuti)
                for _ in range(1200):
                    if lavoro.concluso:
                        break
                    await asyncio.sleep(0.1)
        shutil.rmtree(lavoro.cartella, ignore_errors=True)
        lavoro.cancellato = True
        log.info("Lavoro %s cancellato (%s)", lavoro.id, lavoro.stato)
        return lavoro

    # ---------------------------------------------------------------- esecuzione
    def _concludi(self, lavoro: Lavoro, stato: str, messaggio: str = "") -> None:
        if lavoro.concluso:
            return
        lavoro.stato = stato
        lavoro.messaggio = messaggio or lavoro.messaggio
        lavoro.concluso_il = time.time()
        log.info("Lavoro %s %s (%d/%d)", lavoro.id, stato, lavoro.fatti, lavoro.totale)

    def _sessione_finita(self, sess: Sessione) -> None:
        for lavoro in self.lavori.values():
            if lavoro.sessione_id == sess.id and not lavoro.concluso:
                lavoro.fermare = True
                if lavoro.stato == "in_coda":
                    self._concludi(lavoro, "errore", f"sessione {sess.stato}: {sess.messaggio}")

    async def _esegui_coda(self, sess: Sessione) -> None:
        while sess.attiva:
            try:
                lavoro = await asyncio.wait_for(sess.coda.get(), timeout=5)
            except asyncio.TimeoutError:
                if sess.coda.empty():
                    return
                continue
            if lavoro.concluso:
                continue
            try:
                await self._esegui(sess, lavoro)
            except Exception as e:  # non deve mai fermare la coda
                log.error("Lavoro %s: %s", lavoro.id, type(e).__name__)
                self._concludi(lavoro, "errore", "errore interno del servizio")

    def _diario(self, lavoro: Lavoro):
        """Salva l'HTML delle pagine dei lavori solo con LOG_PAGES=1 (mai durante l'accesso)."""
        if not self.config.log_pages:
            return flussi._niente
        cartella = self.config.cartella_pagine / lavoro.id
        cartella.mkdir(parents=True, exist_ok=True)
        contatore = {"n": 0}

        async def diario(pagina, etichetta: str) -> None:
            contatore["n"] += 1
            try:
                html = await pagina.content()
                nome = f"{contatore['n']:04d}_{re.sub(r'[^A-Za-z0-9_]+', '_', etichetta)}.html"
                (cartella / nome).write_text(html, encoding="utf-8")
            except Exception:
                pass

        return diario

    async def _esegui(self, sess: Sessione, lavoro: Lavoro) -> None:
        if not sess.attiva:
            self._concludi(lavoro, "errore", "sessione non più attiva")
            return
        async with sess.blocco:
            if not sess.attiva:
                self._concludi(lavoro, "errore", "sessione non più attiva")
                return
            sess.stato = "occupata"
            sess.lavoro_corrente = lavoro.id
            sess.messaggio = "Scarico dei documenti in corso"
        lavoro.stato = "in_corso"
        diario = self._diario(lavoro)
        pagina = sess.pagina
        try:
            elementi = lavoro.elementi
            if elementi == "tutti":
                try:
                    albero: dict = {}
                    elementi = await flussi.elenca_personale(pagina, diario, con_dati=lavoro.solo_elenco, note=lavoro.note,
                                                             albero=albero, fase=lambda t: setattr(lavoro, "messaggio", t))  # fmt: skip
                except Exception as e:
                    self._concludi(lavoro, "errore", f"elenco degli immobili non letto: {_messaggio(e)}")
                    return
                if lavoro.solo_elenco:
                    lavoro.elenco = elementi
                    lavoro.totale = lavoro.fatti = len(elementi)
                    # che cosa offre il portale per la visura (XML?): sul primo fabbricato, o sul primo immobile
                    if elementi and not lavoro.fermare and sess.attiva:
                        primo_f = next((e for e in elementi if e["catasto"] == "F"), elementi[0])
                        lavoro.ricognizione = await flussi.ricognizione_personale(pagina, primo_f, diario)
                    lavoro.ricognizione = {**(lavoro.ricognizione or {}), "albero": albero}
                    if lavoro.visure_soggetto:
                        await self._visure_soggetto(sess, lavoro, pagina, albero, diario)
                        if lavoro.concluso:
                            return
                    ok = sum(1 for r in lavoro.risultati if r["esito"] == "ok")
                    self._concludi(lavoro, "completato", f"{len(elementi)} immobili nell'elenco"
                                   + (f", {ok} visure per soggetto" if lavoro.visure_soggetto else ""))  # fmt: skip
                    return
                for el in elementi:
                    el["documenti"] = list(lavoro.documenti)
                lavoro.elementi = elementi
                lavoro.totale = sum(len(e["documenti"]) for e in elementi)
                lavoro.messaggio = ""
                if not elementi:
                    self._concludi(lavoro, "completato", "nessun immobile nella Consultazione personale")
                    return
            primo = True
            for i, el in enumerate(elementi):
                for documento in el["documenti"]:
                    if lavoro.fermare or not sess.attiva:
                        if sess.attiva:
                            self._concludi(lavoro, "fermato", "fermato su richiesta")
                        else:
                            self._concludi(lavoro, "errore", f"sessione {sess.stato}: {sess.messaggio}")
                        return
                    if not primo and lavoro.pausa:
                        await asyncio.sleep(lavoro.pausa)
                    primo = False
                    sess.tocca()
                    await self._documento(sess, lavoro, pagina, i, el, documento, diario)
                    lavoro.fatti += 1
            self._concludi(lavoro, "completato")
        finally:
            if sess.stato == "occupata":
                sess.stato = "pronta"
                sess.messaggio = "Pronta"
            sess.lavoro_corrente = None
            sess.tocca()

    async def _visure_soggetto(self, sess, lavoro, pagina, albero: dict, diario) -> None:
        """Dopo l'elenco: la visura per soggetto di ogni denominazione × provincia (21/12/2026)."""
        coppie = [(j, k, x.get("soggetto"), prov) for j, x in enumerate(albero.get("province") or [])
                  for k, prov in enumerate(x.get("province") or [])]  # fmt: skip
        lavoro.totale += len(coppie)
        for n, (j, k, soggetto, provincia) in enumerate(coppie):
            if lavoro.fermare or not sess.attiva:
                self._concludi(lavoro, "fermato" if sess.attiva else "errore",
                               "fermato su richiesta" if sess.attiva else f"sessione {sess.stato}: {sess.messaggio}")  # fmt: skip
                return
            if n and lavoro.pausa:
                await asyncio.sleep(lavoro.pausa)
            sess.tocca()
            lavoro.messaggio = f"Visura per soggetto {n + 1} di {len(coppie)}: {provincia} – {soggetto or ''}"
            base = {"chiave": f"soggetto-{j + 1}-{k + 1}", "documento": "visura_soggetto",
                    "immobile": {"soggetto": soggetto, "provincia": provincia, "omonimo": j, "tipo": lavoro.visure_soggetto}}  # fmt: skip
            try:
                f = await flussi.visura_soggetto(pagina, j, k, lavoro.visure_soggetto, lavoro.cartella,
                                                 f"soggetto_{j + 1:02d}_{k + 1:02d}", self.config.attesa_documento_secondi,
                                                 diario)  # fmt: skip
                lavoro.risultati.append({**base, "esito": "ok", "messaggio": "", "file": f.descrivi()})
            except flussi.NonDisponibile as e:
                lavoro.risultati.append({**base, "esito": "non_disponibile", "messaggio": str(e), "file": None})
            except Exception as e:
                log.warning("Lavoro %s, visura per soggetto %d-%d: %s", lavoro.id, j + 1, k + 1, type(e).__name__)
                lavoro.risultati.append({**base, "esito": "errore", "messaggio": _messaggio(e), "file": None})
            lavoro.fatti += 1

    async def _documento(self, sess, lavoro, pagina, i, el, documento, diario) -> None:
        immobile = {k: el.get(k) for k in CAMPI_IMMOBILE}
        base = {"chiave": el.get("chiave"), "documento": documento, "immobile": immobile}
        nome_base = f"{i + 1:04d}_{documento}"
        try:
            file, nota = await flussi.scarica(
                pagina, sess.canale, el, documento, lavoro.cartella, nome_base,
                self.config.attesa_documento_secondi, diario, variante=self.config.storica_personale,
            )
            for f in file:
                lavoro.risultati.append({**base, "esito": "ok", "messaggio": nota, "file": f.descrivi()})
        except flussi.NonDisponibile as e:
            lavoro.risultati.append({**base, "esito": "non_disponibile", "messaggio": str(e), "file": None})
        except Exception as e:
            log.warning("Lavoro %s, elemento %s, %s: %s", lavoro.id, el.get("chiave"), documento, type(e).__name__)
            await diario(pagina, f"errore_{documento}")
            lavoro.risultati.append({**base, "esito": "errore", "messaggio": _messaggio(e), "file": None})

    # ------------------------------------------------------------------- pulizia
    async def pulisci(self) -> int:
        """Cancella i lavori conclusi da più di CONSERVA_ORE e le cartelle orfane."""
        limite = time.time() - self.config.conserva_ore * 3600
        tolti = 0
        for lavoro in list(self.lavori.values()):
            if lavoro.concluso and (lavoro.concluso_il or lavoro.creato_il) < limite:
                shutil.rmtree(lavoro.cartella, ignore_errors=True)
                del self.lavori[lavoro.id]
                tolti += 1
        for radice in (self.config.cartella_lavori, self.config.cartella_pagine):
            if not radice.is_dir():
                continue
            for cartella in radice.iterdir():
                if cartella.name in self.lavori or not cartella.is_dir():
                    continue
                try:
                    if cartella.stat().st_mtime < limite:
                        shutil.rmtree(cartella, ignore_errors=True)
                        tolti += radice == self.config.cartella_lavori
                except OSError:
                    pass
        self.sessioni.dimentica_vecchie(self.config.conserva_ore)
        if tolti:
            log.info("Pulizia: %d lavori tolti", tolti)
        return tolti

    async def _pulisci_sempre(self) -> None:
        while True:
            await asyncio.sleep(self.config.pulizia_secondi)
            try:
                await self.pulisci()
            except Exception as e:
                log.warning("Pulizia non riuscita: %s", type(e).__name__)


def _messaggio(e: Exception) -> str:
    if isinstance(e, (flussi.ErroreFlusso, flussi.NonDisponibile)):
        return str(e)
    testo = str(e).splitlines()[0] if str(e) else ""
    return f"{type(e).__name__}: {testo[:200]}".strip(": ")
