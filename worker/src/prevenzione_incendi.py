"""Prev. incendi (21/12/2026): ogni lunedì (dalle 7) un'e-mail con i rinnovi periodici di conformità antincendio
scaduti o in scadenza entro PI_SCADENZE_GIORNI (predefinito 180) ai destinatari del tipo «Scadenze antincendio»
(Amministrazione → Organizzazione → Destinatari delle e-mail; senza scelte: il gruppo Tecnici). Una sola e-mail a
settimana per ente; nessuna se non c'è niente in scadenza o se la posta dell'ente non è configurata.

Dal 23/12/2026 anche i rinnovi di SCIA e CPI scritti nelle strutture, se non sono già fra le attività soggette, e le
scadenze di legge dei prossimi 12 mesi. Queste ultime da sole fanno partire l'e-mail solo se c'è almeno una struttura
da adeguare. Senza la migrazione 0190 l'e-mail resta quella dei rinnovi.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.models import Ente
from common.scadenzario.modelli import email_unica
from common.prevenzione_incendi import attivita as A
from common.prevenzione_incendi import sgsa
from common.prevenzione_incendi import strategia as S

log = logging.getLogger("atti_worker.prevenzione_incendi")
TIPO = "scadenze_antincendio"


def _data(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def _quando(giorni: int) -> str:
    if giorni < 0:
        return f"SCADUTO da {-giorni} giorni"
    return "oggi" if giorni == 0 else f"tra {giorni} giorni"


def testo_email(righe: list[dict], giorni: int, indirizzo: str | None, strutture: list[dict] | None = None,
                legge: list[dict] | None = None) -> tuple[str, str]:  # fmt: skip
    strutture, legge = strutture or [], legge or []
    rinnovi = [*righe, *strutture]
    scadute = [r for r in rinnovi if r["giorni"] < 0]
    if rinnovi or not legge:
        oggetto = f"AURA – rinnovi antincendio: {len(scadute)} scaduti, {len(rinnovi) - len(scadute)} entro {giorni} giorni"
    else:
        oggetto = f"AURA – adeguamento antincendio: scadenze di legge nei prossimi 12 mesi: {len(legge)}"
    corpo: list[str] = []
    if righe:
        corpo += ["Rinnovi periodici di conformità antincendio (D.P.R. 151/2011, art. 5) scaduti o in scadenza:", ""]
    for r in righe:
        pos = f", pos. VVF {r['num_pos']}" if r.get("num_pos") else ""
        corpo.append(f"- {_data(r['prossimo_rinnovo'])} ({_quando(r['giorni'])}): "
                     f"{r['sede']} – attività {r['codice']}{pos}{' – ' + r['descrizione'] if r.get('descrizione') else ''}")  # fmt: skip
    if strutture:
        corpo += [*([""] if corpo else []), "Rinnovi di SCIA o CPI delle strutture, non presenti fra le attività soggette:", ""]
        corpo += [f"- {_data(s['scadenza'])} ({_quando(s['giorni'])}): {s['struttura']}" for s in strutture]
    if legge:
        corpo += [*([""] if corpo else []), "Scadenze di legge dell'adeguamento nei prossimi 12 mesi:", ""]
        for s in legge:
            percorso = "" if s["percorso"] == "Tutti" else f", {s['percorso'].lower()}"
            corpo.append(f"- {_data(s['scadenza'])} ({_quando(s['giorni'])}): {s['tipologia']}{percorso}, step {s['step']}"
                         f"{' – ' + s['requisito'] if s['requisito'] else ''}{' (da verificare)' if s['da_verificare'] else ''}")  # fmt: skip
    schede = " e ".join([*(["Attività soggette → Scadenze"] if righe or not (strutture or legge) else []),
                         *(["Adeguamento"] if strutture else []), *(["Riferimenti"] if legge else [])])  # fmt: skip
    prima = ("Attività soggette", "Scadenze") if righe or not (strutture or legge) else (("Adeguamento",) if strutture else ("Riferimenti",))
    corpo += ["", f"Elenco completo: {collegamenti.pagina(indirizzo, 'prevenzione_incendi', *prima)} (Prev. incendi → {schede})" if indirizzo
              else f"Elenco completo in AURA: Prev. incendi → {schede}."]  # fmt: skip
    return oggetto, "\n".join(corpo)


class LavoriPrevenzioneIncendi:
    def __init__(self, sessionmaker, settings, sessionmaker_dati=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker
        self.settings = settings
        self._ultima: date | None = None
        self.giorni = int(os.environ.get("PI_SCADENZE_GIORNI", "180") or 180)

    def dovuto(self, adesso: datetime) -> bool:
        return adesso.weekday() == 0 and adesso.hour >= 7 and self._ultima != adesso.date() and self.giorni > 0

    async def _strategia(self, oggi: date) -> tuple[list[dict], list[dict], bool]:
        """Rinnovi delle strutture, scadenze di legge e se bastano da sole a far partire l'e-mail. Senza le tabelle
        della strategia (migrazione 0190 non eseguita): niente."""
        async with self.sessionmaker_dati() as dbn:
            try:
                strutture = await sgsa.scadenze_strutture(dbn, self.giorni, oggi)
                legge = sgsa.prossime_scadenze_legge(await sgsa.valide(dbn, S.ScadenzaLegge), oggi, oggi + timedelta(days=365))
                return strutture, legge, bool(legge) and await sgsa.strutture_da_adeguare(dbn)
            except DBAPIError as e:
                log.warning("Prev. incendi: tabelle della strategia non lette (migrazione 0190?): %s", e.orig)
                await dbn.rollback()
                return [], [], False

    async def messaggi(self, db, ente: Ente, adesso: datetime) -> list[tuple[list[str], str, str]]:
        """(destinatari, oggetto, testo) dell'e-mail di oggi; vuoto se non c'è niente in scadenza."""
        if self.giorni <= 0:
            return []
        async with self.sessionmaker_dati() as dbn:
            righe = await A.scadenze(dbn, self.giorni, oggi=adesso.date())
        strutture, legge, legge_da_sola = await self._strategia(adesso.date())
        if not (righe or strutture or legge_da_sola):
            return []
        utenti = await DE.destinatari(db, ente.id, TIPO)
        return [([u.email for u in utenti], *testo_email(righe, self.giorni, await posta.indirizzo_app(db, ente), strutture, legge))]

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Se è il momento, accoda le e-mail; restituisce quante."""
        adesso = adesso or datetime.now()
        if not self.dovuto(adesso):
            return 0
        self._ultima = adesso.date()
        codice = (getattr(self.settings, "ente_dati", "") or "").strip()
        inviate = 0
        async with self.sessionmaker() as db:
            q = select(Ente).where(Ente.attivo.is_(True))
            enti = [e for e in (await db.scalars(q)).all() if not codice or e.codice == codice]
            for ente in enti[:1] if not codice and len(enti) > 1 else enti:  # i dati delle sedi sono di un solo ente
                if await email_unica(db, ente.id):  # la prepara lo scadenzario, con lo stesso testo (scadenzario.py)
                    continue
                for emails, oggetto, testo in await self.messaggi(db, ente, adesso):
                    inviate += posta.accoda(db, ente, emails, oggetto, testo, origine="prevenzione_incendi")
            await db.commit()
        if inviate:
            log.info("Prev. incendi: %d e-mail sulle scadenze", inviate)
        return inviate
