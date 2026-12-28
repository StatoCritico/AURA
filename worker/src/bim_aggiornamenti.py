"""BIM (24/12/2026): versioni nuove della libreria di That Open.

Ogni notte (dopo le BIM_AGGIORNAMENTI_ORA, predefinite 3; -1 = mai) il worker confronta le versioni installate nel servizio
`bim` con quelle del registro npm. Il lunedì dalle 7 ripete il confronto e, SOLO se c'è una versione più nuova di quella
installata, scrive ai destinatari «Aggiornamenti della libreria BIM» (Amministrazione → Organizzazione → Destinatari delle
e-mail; senza scelte: il gruppo Admin). Ogni versione si segnala una volta sola (bim_versioni_libreria.avvisata): se nessuno
aggiorna l'e-mail non si ripete, ma la versione resta indicata in BIM → Configurazione → Aggiornamenti e nell'e-mail
successiva. Una sola e-mail a settimana: la settimana già valutata sta nel database (bim_controllo_versioni.settimana),
quindi un riavvio non la ripete.

Se il servizio o il registro non rispondono non parte nessuna e-mail: si riprova dopo un'ora, sempre nella giornata.
Si spegne con BIM_AGGIORNAMENTI_EMAIL=0 (tutta l'installazione) o con «avviso_aggiornamenti» in BIM → Configurazione
(il singolo ente). Senza BIM_URL non fa nulla.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import SQLAlchemyError

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.bim import aggiornamenti as A
from common.models import Ente

log = logging.getLogger("atti_worker.bim_aggiornamenti")
TIPO = "aggiornamenti_bim"
RIPROVA = timedelta(hours=1)
NOMI_TIPO = {"maggiore": "aggiornamento maggiore", "minore": "aggiornamento minore", "correzione": "correzioni"}
SPENTO = ("0", "false", "no")


def _ora() -> int:
    try:
        return int((os.environ.get("BIM_AGGIORNAMENTI_ORA") or "").strip() or 3)
    except ValueError:
        return 3


def _giorno(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y") if iso else "data non indicata"


def testo_email(stato: dict, indirizzo: str | None) -> tuple[str, str]:
    nuove = [c for c in stato["componenti"] if c["nuova"]]
    n = len(nuove)
    oggetto = f"AURA – libreria BIM: {'una versione nuova' if n == 1 else f'{n} versioni nuove'}"
    corpo = ["Per la libreria aperta usata dalla voce BIM ci sono versioni più nuove di quelle installate:", ""]
    for c in nuove:
        gia = " – già segnalata" if c["avvisata"] == c["disponibile"] else ""
        corpo.append(f"- {c['pacchetto']}: installata {c['installata']}, disponibile {c['disponibile']} "
                     f"({_giorno(c['pubblicata_il'])}, {NOMI_TIPO[c['tipo']]}){gia}")  # fmt: skip
        corpo.append(f"  Note di rilascio: {c['note']}")
        corpo += [f"  ATTENZIONE, non compatibile: {x}" for x in c["incompatibile"]]
        if c["insieme"]:
            corpo.append(f"  Da aggiornare insieme a: {', '.join(c['insieme'])}")
    corpo += ["", "AURA non si aggiorna da sola. Sul server, nella cartella di AURA, il comando bim/aggiorna.sh prova le "
              "versioni nuove e, se una prova non riesce, lascia quelle di prima.",
              f"Dettagli: {collegamenti.pagina(indirizzo, 'bim', 'Configurazione', 'Aggiornamenti')} (BIM → Configurazione → Aggiornamenti)" if indirizzo
              else "Dettagli in AURA: BIM → Configurazione → Aggiornamenti."]  # fmt: skip
    return oggetto, "\n".join(corpo)


class LavoriAggiornamentiBim:
    def __init__(self, sessionmaker):
        self.sessionmaker = sessionmaker
        self.ora = _ora()
        self.email = (os.environ.get("BIM_AGGIORNAMENTI_EMAIL") or "1").strip().lower() not in SPENTO
        self._prossimo = datetime.min
        self._task: asyncio.Task | None = None

    def manutenzione(self) -> None:
        """Ogni minuto dal worker: avvia il giro senza aspettarlo (il registro può essere lento)."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._giro())

    async def _giro(self) -> None:
        try:
            await self.controlla()
        except Exception:
            self._prossimo = datetime.now() + RIPROVA
            log.exception("Errore nel controllo delle versioni della libreria BIM")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Se è il momento controlla le versioni e, il lunedì, accoda le e-mail; restituisce quante."""
        adesso = adesso or datetime.now()
        if self.ora < 0 or not A.url_servizio() or adesso < self._prossimo:
            return 0
        lunedi = adesso.date() if self.email and adesso.weekday() == 0 and adesso.hour >= 7 else None
        async with self.sessionmaker() as db:
            riga = await A.riga_controllo(db)
            da_avvisare = lunedi is not None and (riga.settimana is None or riga.settimana < lunedi)
            fatto_oggi = riga.riuscito_il is not None and riga.riuscito_il.date() >= adesso.date()
            await db.commit()  # la riga unica, se mancava
            if not da_avvisare and (fatto_oggi or adesso.hour < self.ora):
                return 0
            stato = await A.controlla(db, adesso)
        if stato["errore"]:
            self._prossimo = adesso + RIPROVA
            return 0
        if not da_avvisare:
            log.info("Libreria BIM: %d versioni nuove", stato["da_aggiornare"])
            return 0
        return await self._avvisa(stato, lunedi, adesso)

    async def _avvisa(self, stato: dict, lunedi: date, adesso: datetime) -> int:
        """La settimana si segna nella stessa transazione delle e-mail: o tutte e due o nessuna."""
        async with self.sessionmaker() as db:
            presa = await db.execute(
                update(A.ControlloVersioni)
                .where(A.ControlloVersioni.id == A.RIGA,
                       or_(A.ControlloVersioni.settimana.is_(None), A.ControlloVersioni.settimana < lunedi))
                .values(settimana=lunedi))  # fmt: skip
            if presa.rowcount != 1:  # un altro worker l'ha già presa
                return 0
            if not any(c["nuova"] and c["avvisata"] != c["disponibile"] for c in stato["componenti"]):
                await db.commit()
                return 0
            enti = list(await db.scalars(select(Ente).where(Ente.attivo.is_(True))))
            volute = {e.id for e in enti if await _avviso_attivo(db, e.id)}
            inviate = 0
            for ente in enti:
                if ente.id in volute:
                    utenti = await DE.destinatari(db, ente.id, TIPO)
                    oggetto, testo = testo_email(stato, await posta.indirizzo_app(db, ente))
                    inviate += posta.accoda(db, ente, [u.email for u in utenti], oggetto, testo, origine=TIPO)
            if volute and not inviate:
                await db.rollback()
                self._prossimo = adesso + RIPROVA
                log.error("Versioni nuove della libreria BIM, ma nessuna e-mail: controlla la posta in uscita e i "
                          "destinatari «Aggiornamenti della libreria BIM»")  # fmt: skip
                return 0
            if inviate:
                for r in await db.scalars(select(A.VersioneLibreria)):
                    if A.piu_nuova(r.disponibile, r.installata):
                        r.avvisata, r.avvisata_il = r.disponibile, adesso
            await db.commit()
        if inviate:
            log.info("Libreria BIM: %d e-mail su %d versioni nuove", inviate, stato["da_aggiornare"])
        return inviate


async def _avviso_attivo(db, ente_id: str) -> bool:
    """«avviso_aggiornamenti» delle impostazioni BIM dell'ente (0210); attivo se non è stato spento."""
    try:
        async with db.begin_nested():
            dati = await db.scalar(text("SELECT dati FROM bim_impostazioni WHERE ente_id = :e"), {"e": ente_id})
    except SQLAlchemyError as e:
        log.warning("Impostazioni BIM non leggibili: %s", type(e).__name__)
        return True
    dati = json.loads(dati) if isinstance(dati, (str, bytes)) else dati
    return (dati or {}).get("avviso_aggiornamenti", True) is not False
