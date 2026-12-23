"""Prev. incendi (21/12/2026): ogni lunedì (dalle 7) un'e-mail con i rinnovi periodici di conformità antincendio
scaduti o in scadenza entro PI_SCADENZE_GIORNI (predefinito 180) ai destinatari del tipo «Scadenze antincendio»
(Amministrazione → Organizzazione → Destinatari delle e-mail; senza scelte: il gruppo Tecnici). Una sola e-mail a
settimana per ente; nessuna se non c'è niente in scadenza o se la posta dell'ente non è configurata.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime

from sqlalchemy import select

from common import destinatari_email as DE
from common import posta
from common.models import Ente
from common.prevenzione_incendi import attivita as A

log = logging.getLogger("atti_worker.prevenzione_incendi")
TIPO = "scadenze_antincendio"


def testo_email(righe: list[dict], giorni: int, indirizzo: str | None) -> tuple[str, str]:
    scadute = [r for r in righe if r["giorni"] < 0]
    oggetto = f"AURA – rinnovi antincendio: {len(scadute)} scaduti, {len(righe) - len(scadute)} entro {giorni} giorni"
    corpo = ["Rinnovi periodici di conformità antincendio (D.P.R. 151/2011, art. 5) scaduti o in scadenza:", ""]
    for r in righe:
        quando = f"SCADUTO da {-r['giorni']} giorni" if r["giorni"] < 0 else f"tra {r['giorni']} giorni"
        pos = f", pos. VVF {r['num_pos']}" if r.get("num_pos") else ""
        corpo.append(f"- {r['prossimo_rinnovo'][8:10]}/{r['prossimo_rinnovo'][5:7]}/{r['prossimo_rinnovo'][:4]} ({quando}): "
                     f"{r['sede']} – attività {r['codice']}{pos}{' – ' + r['descrizione'] if r.get('descrizione') else ''}")  # fmt: skip
    corpo += ["", f"Elenco completo: {indirizzo}/#prevenzione_incendi (Prev. incendi → Scadenze)" if indirizzo
              else "Elenco completo in AURA: Prev. incendi → Scadenze."]  # fmt: skip
    return oggetto, "\n".join(corpo)


class LavoriPrevenzioneIncendi:
    def __init__(self, sessionmaker, settings, sessionmaker_nocobase=None):
        self.sessionmaker = sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker
        self.settings = settings
        self._ultima: date | None = None
        self.giorni = int(os.environ.get("PI_SCADENZE_GIORNI", "180") or 180)

    def dovuto(self, adesso: datetime) -> bool:
        return adesso.weekday() == 0 and adesso.hour >= 7 and self._ultima != adesso.date() and self.giorni > 0

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Se è il momento, accoda le e-mail; restituisce quante."""
        adesso = adesso or datetime.now()
        if not self.dovuto(adesso):
            return 0
        self._ultima = adesso.date()
        async with self.sessionmaker_nocobase() as dbn:
            righe = await A.scadenze(dbn, self.giorni, oggi=adesso.date())
        if not righe:
            return 0
        codice = (getattr(self.settings, "nocobase_ente", "") or "").strip()
        inviate = 0
        async with self.sessionmaker() as db:
            q = select(Ente).where(Ente.attivo.is_(True))
            enti = [e for e in (await db.scalars(q)).all() if not codice or e.codice == codice]
            for ente in enti[:1] if not codice and len(enti) > 1 else enti:  # i dati delle sedi sono di un solo ente
                utenti = await DE.destinatari(db, ente.id, TIPO)
                oggetto, testo = testo_email(righe, self.giorni, await posta.indirizzo_app(db, ente))
                inviate += posta.accoda(db, ente, [u.email for u in utenti], oggetto, testo, origine="prevenzione_incendi")
            await db.commit()
        if inviate:
            log.info("Prev. incendi: %d e-mail sulle scadenze dei rinnovi (%d attività)", inviate, len(righe))
        return inviate
