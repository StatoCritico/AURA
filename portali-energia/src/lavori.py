# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
#
# Schema ripreso da visure-sister/src/lavori.py (servizio derivato da visura-api di zornade, AGPL-3.0-only).
"""Lavori di scarico delle curve: uno alla volta per sessione, file in /dati/lavori/<lavoro_id>/ con impronta.

Se il portale chiede l'utente (CAPTCHA o sessione scaduta) il lavoro va in pausa, la sessione passa in «attesa» (i
comandi tornano ammessi) e riprende da dove era quando la pagina è di nuovo pronta."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import edistribuzione as E
from . import portale
from .config import Config
from .sessioni import ErroreSessione, GestoreSessioni, Sessione, _iso

log = logging.getLogger("portali.lavori")

PUNTI_MASSIMI = 300
RE_MESE = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")
NOME_FILE = re.compile(r"^[A-Z0-9]{14}_[a-z_]{1,40}_20\d{2}-\d{2}\.csv$")
MOTIVI = {
    "captcha": "Il portale chiede di confermare che sei una persona: completa il controllo nella pagina, poi lo scarico riprende",
    "accesso": "La sessione del portale è scaduta: entra di nuovo nella pagina, poi lo scarico riprende",
}


@dataclass
class Lavoro:
    id: str
    sessione_id: str
    canale: str
    riferimento: str | None
    elementi: list[dict]  # {"pod", "grandezza", "mesi"}
    cartella: Path
    stato: str = "in_coda"
    risultati: list[dict] = field(default_factory=list)
    messaggio: str = ""
    motivo: str | None = None  # captcha | accesso, solo in pausa
    creato_il: float = field(default_factory=time.time)
    concluso_il: float | None = None
    fermare: bool = False
    riprendi: bool = False
    cancellato: bool = False
    ricognizione: list[str] | None = None

    @property
    def concluso(self) -> bool:
        return self.stato in ("completato", "fermato", "errore")

    @property
    def totale(self) -> int:
        return sum(len(e["mesi"]) for e in self.elementi)

    def descrivi(self) -> dict:
        return {"lavoro_id": self.id, "sessione_id": self.sessione_id, "riferimento": self.riferimento,
                "stato": self.stato, "motivo": self.motivo, "totale": self.totale,
                "fatti": len(self.risultati), "messaggio": self.messaggio, "creato_il": _iso(self.creato_il),
                "concluso_il": _iso(self.concluso_il), "file_cancellati": self.cancellato,
                "risultati": self.risultati, "ricognizione": self.ricognizione}  # fmt: skip


def valida_elementi(elementi) -> list[dict]:
    if not isinstance(elementi, list) or not elementi:
        raise ErroreSessione(422, "elementi mancanti")
    uscita, visti = [], set()
    for i, e in enumerate(elementi, start=1):
        pod = str(e.get("pod") or "").upper() if isinstance(e, dict) else ""
        if not portale.RE_POD.fullmatch(pod):
            raise ErroreSessione(422, f"elemento {i}: POD non valido (IT, 3 cifre, E, 8 cifre)")
        grandezza = e.get("grandezza", "attiva_prelevata")
        if grandezza not in portale.ED_GRANDEZZE:
            raise ErroreSessione(422, f"elemento {i}: grandezza non valida")
        if (pod, grandezza) in visti:
            raise ErroreSessione(422, f"elemento {i}: POD e grandezza ripetuti")
        visti.add((pod, grandezza))
        if len({p for p, _g in visti}) > PUNTI_MASSIMI:
            raise ErroreSessione(422, f"troppi punti (massimo {PUNTI_MASSIMI})")
        mesi = e.get("mesi")
        if not isinstance(mesi, list) or not mesi or len(mesi) > 36 or any(
                not isinstance(m, str) or not RE_MESE.match(m) for m in mesi):  # fmt: skip
            raise ErroreSessione(422, f"elemento {i}: mesi non validi (AAAA-MM)")
        uscita.append({"pod": pod, "grandezza": grandezza, "mesi": sorted(set(mesi))})
    return uscita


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
        if not portale.CANALI[sess.canale].lavori:
            raise ErroreSessione(422, "scarico automatico non realizzato per questo portale: scarica i file con i pulsanti "
                                      "della pagina, il servizio li raccoglie")  # fmt: skip
        if sess.stato not in ("pronta", "occupata", "attesa"):
            raise ErroreSessione(409, f"la sessione non è pronta (stato «{sess.stato}»): completa l'accesso")
        riferimento = corpo.get("riferimento")
        elementi = valida_elementi(corpo.get("elementi"))
        lavoro_id = secrets.token_hex(12)
        cartella = self.config.cartella_lavori / lavoro_id
        cartella.mkdir(parents=True)
        lavoro = Lavoro(lavoro_id, sess.id, sess.canale, str(riferimento)[:100] if riferimento else None,
                        elementi, cartella)  # fmt: skip
        self.lavori[lavoro_id] = lavoro
        sess.coda.put_nowait(lavoro)
        if sess.esecutore is None or sess.esecutore.done():
            sess.esecutore = asyncio.create_task(self._esegui_coda(sess), name=f"lavori-{sess.id}")
        sess.tocca()
        log.info("Lavoro %s in coda (sessione %s, %d punti, %d mesi)", lavoro_id, sess.id, len(elementi), lavoro.totale)
        return lavoro

    def trova(self, lavoro_id: str) -> Lavoro:
        lavoro = self.lavori.get(lavoro_id)
        if not lavoro:
            raise ErroreSessione(404, "lavoro non trovato")
        return lavoro

    def file(self, lavoro_id: str, nome: str) -> Path:
        lavoro = self.trova(lavoro_id)
        percorso = lavoro.cartella / nome
        if not NOME_FILE.match(nome or "") or not percorso.is_file():
            raise ErroreSessione(404, "file non trovato")
        return percorso

    def riprendi(self, lavoro_id: str) -> Lavoro:
        lavoro = self.trova(lavoro_id)
        if lavoro.stato != "in_pausa":
            raise ErroreSessione(409, "il lavoro non è in pausa")
        lavoro.riprendi = True
        return lavoro

    async def ferma_lavoro(self, lavoro_id: str) -> Lavoro:
        """Ferma il lavoro tra un mese e l'altro; i file pronti restano finché non si cancella."""
        lavoro = self.trova(lavoro_id)
        if not lavoro.concluso:
            lavoro.fermare = True
            if lavoro.stato == "in_coda":
                self._concludi(lavoro, "fermato", "fermato prima di iniziare")
            for _ in range(1200):  # al massimo 2 minuti
                if lavoro.concluso:
                    break
                await asyncio.sleep(0.1)
        return lavoro

    async def cancella(self, lavoro_id: str) -> Lavoro:
        lavoro = await self.ferma_lavoro(lavoro_id)
        shutil.rmtree(lavoro.cartella, ignore_errors=True)
        lavoro.cancellato = True
        return lavoro

    # ---------------------------------------------------------------- esecuzione
    def _concludi(self, lavoro: Lavoro, stato: str, messaggio: str = "") -> None:
        if lavoro.concluso:
            return
        lavoro.stato, lavoro.messaggio, lavoro.motivo = stato, messaggio, None
        lavoro.concluso_il = time.time()
        log.info("Lavoro %s %s (%d/%d)", lavoro.id, stato, len(lavoro.risultati), lavoro.totale)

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

    async def _esegui(self, sess: Sessione, lavoro: Lavoro) -> None:
        async with sess.blocco:
            if not sess.attiva:
                self._concludi(lavoro, "errore", "sessione non più attiva")
                return
            sess.stato = "occupata"
            sess.lavoro_corrente = lavoro.id
            sess.messaggio = "Scarico delle curve in corso"
        lavoro.stato = "in_corso"
        try:
            for n, e in enumerate(lavoro.elementi, start=1):
                nome = e["grandezza"].replace("_", " ")
                lavoro.messaggio = f"Curva {n} di {len(lavoro.elementi)}: {e['pod']}, {nome}"
                await self._punto(sess, lavoro, e["pod"], e["grandezza"], e["mesi"])
                if lavoro.fermare or not sess.attiva:
                    if sess.attiva:
                        self._concludi(lavoro, "fermato", "fermato su richiesta")
                    else:
                        self._concludi(lavoro, "errore", f"sessione {sess.stato}: {sess.messaggio}")
                    return
            self._concludi(lavoro, "completato")
        finally:
            if sess.stato in ("occupata", "attesa"):
                sess.stato, sess.messaggio = "pronta", "Accesso completato"
            sess.lavoro_corrente = None
            sess.tocca()

    def _esito(self, lavoro: Lavoro, pod: str, grandezza: str, mese: str, esito: str, messaggio: str,
               dati: bytes | None = None) -> None:  # fmt: skip
        file = None
        if dati is not None:
            nome = f"{pod}_{grandezza}_{mese}.csv"
            (lavoro.cartella / nome).write_bytes(dati)
            file = {"nome": nome, "byte": len(dati), "sha256": hashlib.sha256(dati).hexdigest()}
        lavoro.risultati.append({"pod": pod, "grandezza": grandezza, "mese": mese, "esito": esito, "messaggio": messaggio, "file": file})

    async def _punto(self, sess: Sessione, lavoro: Lavoro, pod: str, grandezza: str, mesi: list[str]) -> None:
        def fatti() -> set[str]:
            return {r["mese"] for r in lavoro.risultati if (r["pod"], r["grandezza"]) == (pod, grandezza)}

        def su_mese(mese, esito, messaggio, dati):
            sess.tocca()
            self._esito(lavoro, pod, grandezza, mese, esito, messaggio, dati)

        def chiudi(elenco, esito, messaggio):
            for m in elenco:
                if m not in fatti():
                    su_mese(m, esito, messaggio, None)

        singoli: set[str] = set()  # mesi di un periodo rifiutato: si chiedono uno alla volta
        aperto = ritentato = False
        while not lavoro.fermare and sess.attiva:
            restano = [m for m in mesi if m not in fatti()]
            if not restano:
                return
            # la pagina può cambiare con l'intervento dell'utente: il flusso si ricostruisce a ogni giro
            flusso = E.CurveEDistribuzione(sess.pagina, self.config, lambda: lavoro.fermare or not sess.attiva,
                                           lambda x: self._viste(lavoro, x), grandezza)  # fmt: skip
            gruppo = [restano[0]] if restano[0] in singoli else E.blocchi([m for m in restano if m not in singoli])[0]
            try:
                if not aperto:
                    await flusso.apri_punto(pod)
                    aperto = True
                await flusso.blocco(pod, gruppo, su_mese)
            except E.Interrotto as e:
                aperto = False
                if not await self._pausa(sess, lavoro, e.motivo):
                    return
            except E.PeriodoRifiutato:
                if len(gruppo) == 1:
                    chiudi(gruppo, "errore", "il portale rifiuta anche il periodo di un solo mese")
                singoli |= set(gruppo)
            except E.NonDisponibile as e:
                chiudi(gruppo if aperto else restano, "non_disponibile", str(e))
            except E.VoceMancante as e:  # la pagina non ha questa grandezza: riprovare non serve
                chiudi(restano, "errore", str(e))
            except E.ErroreFlusso as e:
                # una seconda prova dall'inizio, poi i mesi rimasti del blocco (o tutti, se il punto non si apre)
                if ritentato:
                    chiudi(gruppo if aperto else restano, "errore", str(e))
                    ritentato = False
                else:
                    ritentato = True
                aperto = False
            except Exception as e:
                if not sess.attiva:
                    return
                log.warning("Lavoro %s, punto: %s", lavoro.id, type(e).__name__)
                chiudi(gruppo, "errore", f"errore della pagina ({type(e).__name__})")
                aperto = False

    @staticmethod
    def _viste(lavoro: Lavoro, voci: list[str]) -> None:
        """Voci della pagina senza ripetizioni, dai primi punti del lavoro."""
        lavoro.ricognizione = list(dict.fromkeys([*(lavoro.ricognizione or []), *voci]))[:60]

    async def _pausa(self, sess: Sessione, lavoro: Lavoro, motivo: str) -> bool:
        """Aspetta l'utente. True = si riprende; False = lavoro fermato o sessione finita."""
        lavoro.stato, lavoro.motivo, lavoro.messaggio, lavoro.riprendi = "in_pausa", motivo, MOTIVI[motivo], False
        sess.stato, sess.messaggio = "attesa", MOTIVI[motivo]
        sess.tocca()
        log.info("Lavoro %s in pausa (%s)", lavoro.id, motivo)
        pronte = 0
        while not lavoro.riprendi and pronte < 2:
            await asyncio.sleep(self.config.controllo_secondi)
            if lavoro.fermare or not sess.attiva:
                return False
            try:
                pronte = pronte + 1 if await self.sessioni.stato_pagina(sess) == "pronta" else 0
            except Exception:
                pronte = 0
        sess.stato, sess.messaggio = "occupata", "Scarico delle curve in corso"
        lavoro.stato, lavoro.motivo, lavoro.messaggio = "in_corso", None, "Scarico ripreso"
        sess.tocca()
        log.info("Lavoro %s ripreso", lavoro.id)
        return True

    # ------------------------------------------------------------------- pulizia
    async def pulisci(self) -> int:
        """Cancella i lavori conclusi e i file raccolti da più di CONSERVA_ORE, e le cartelle orfane."""
        limite = time.time() - self.config.conserva_ore * 3600
        tolti = 0
        for lavoro in list(self.lavori.values()):
            if lavoro.concluso and (lavoro.concluso_il or lavoro.creato_il) < limite:
                shutil.rmtree(lavoro.cartella, ignore_errors=True)
                del self.lavori[lavoro.id]
                tolti += 1
        attive = {s.id for s in self.sessioni.attive()}
        for radice, in_uso in ((self.config.cartella_lavori, self.lavori), (self.config.cartella_raccolte, attive)):
            if not radice.is_dir():
                continue
            for cartella in radice.iterdir():
                try:
                    if cartella.is_dir() and cartella.name not in in_uso and cartella.stat().st_mtime < limite:
                        shutil.rmtree(cartella, ignore_errors=True)
                        tolti += 1
                except OSError:
                    pass
        self.sessioni.dimentica_vecchie(self.config.conserva_ore)
        return tolti

    async def _pulisci_sempre(self) -> None:
        while True:
            await asyncio.sleep(self.config.pulizia_secondi)
            try:
                await self.pulisci()
            except Exception as e:
                log.warning("Pulizia non riuscita: %s", type(e).__name__)
