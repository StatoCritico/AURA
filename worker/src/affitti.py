"""Affitti (23/12/2026): ogni lunedì (dalle 7) un'e-mail con le scadenze passate o entro 90 giorni di locazioni, spese
condominiali e aste, ai destinatari del tipo «Scadenze degli affitti». Senza destinatari scelti non parte: contiene i nomi dei
conduttori. Una sola e-mail a settimana per ente; nessuna se non c'è niente in scadenza.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from sqlalchemy import select

from common import destinatari_email as DE
from common import posta
from common.affitti import analisi as A
from common.models import Ente

log = logging.getLogger("atti_worker.affitti")
TIPO = "scadenze_affitti"
GIORNI = 90
MASSIMO = 100  # righe nell'e-mail: le altre in AURA


def testo_email(righe: list[dict], indirizzo: str | None) -> tuple[str, str]:
    passate = sum(1 for r in righe if r["giorni"] < 0)
    corpo = ["Scadenze di locazioni, spese condominiali e aste:", ""]
    for r in righe[:MASSIMO]:
        quando = f"PASSATA da {-r['giorni']} giorni" if r["giorni"] < 0 else f"tra {r['giorni']} giorni"
        corpo.append(f"- {r['data']:%d/%m/%Y} ({quando}): {' – '.join(x for x in (r['tipo'], r['soggetto'], r['sede'], r['dettaglio']) if x)}")
    if len(righe) > MASSIMO:
        corpo.append(f"… e altre {len(righe) - MASSIMO}")
    corpo += ["", f"Elenco completo: {indirizzo}/#affitti (Affitti → Scadenze)" if indirizzo else "Elenco completo in AURA: Affitti → Scadenze."]
    return f"AURA – scadenze degli affitti: {passate} passate, {len(righe) - passate} entro {GIORNI} giorni", "\n".join(corpo)


class LavoriAffitti:
    def __init__(self, sessionmaker, settings, sessionmaker_nocobase=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker
        self.settings = settings
        self._ultima: date | None = None

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Se è il momento, accoda le e-mail; restituisce quante."""
        adesso = adesso or datetime.now()
        if adesso.weekday() != 0 or adesso.hour < 7 or self._ultima == adesso.date():
            return 0
        self._ultima = adesso.date()
        codice = (getattr(self.settings, "nocobase_ente", "") or "").strip()
        inviate = 0
        async with self.sessionmaker() as db:
            enti = [e for e in (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all() if not codice or e.codice == codice]
            for ente in enti[:1]:  # i dati delle sedi sono di un solo ente
                if not (utenti := await DE.destinatari(db, ente.id, TIPO)):
                    continue
                async with self.sessionmaker_nocobase() as dbn:
                    righe = A.scadenze(await A.leggi(dbn, adesso.date()), GIORNI)
                if righe:
                    oggetto, testo = testo_email(righe, await posta.indirizzo_app(db, ente))
                    inviate += posta.accoda(db, ente, [u.email for u in utenti], oggetto, testo, origine="affitti")
            await db.commit()
        if inviate:
            log.info("Affitti: %d e-mail sulle scadenze", inviate)
        return inviate
