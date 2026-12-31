"""Trasparenza → Obblighi (22/12/2026): lettura delle pagine del sito dell'ente ed e-mail del lunedì.

- Ogni minuto `manutenzione()`: se ci sono obblighi da controllare (chiesti con «Controlla ora», mai controllati o,
  dopo TRASPARENZA_ORA_CONTROLLO, non ancora riletti oggi) parte un giro in un task che non ferma il resto del worker.
  Le pagine si leggono una alla volta. TRASPARENZA_ORA_CONTROLLO=-1 lascia solo i controlli chiesti.
- Il lunedì dalle 7 un'e-mail ai destinatari «Scadenze della trasparenza» (senza scelte: gruppo Amministrativi) e a
  ciascun responsabile, solo per i suoi obblighi; nessuna se non c'è niente da segnalare. TRASPARENZA_EMAIL=0 la spegne.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, time

from sqlalchemy import func, select

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.models import Ente, NotificaEmail
from common.scadenzario.modelli import email_unica
from common.trasparenza_sito import confronto, giro
from common.trasparenza_sito import lettura as L
from common.trasparenza_sito import obblighi as O
from common.trasparenza_sito.modelli import Obbligo

log = logging.getLogger("atti_worker.trasparenza_sito")
TIPO = "scadenze_trasparenza"
ORIGINE = "trasparenza_sito"


def _numero(nome: str, predefinito: int) -> int:
    try:
        return int(os.environ.get(nome, "") or predefinito)
    except ValueError:
        return predefinito


def _segnala(o: Obbligo, s: O.Situazione) -> str | None:
    """Riga dell'e-mail per un obbligo, None se è a posto."""
    if s.stato == "scaduto":
        return f"- {o.titolo}: SCADUTO da {-s.giorni} giorni (entro il {s.scadenza:%d/%m/%Y})"
    if s.stato == "in_scadenza":
        return f"- {o.titolo}: da pubblicare entro il {s.scadenza:%d/%m/%Y} (tra {s.giorni} giorni)"
    if s.stato == "vuota":
        return f"- {o.titolo}: la pagina non ha contenuti"
    if s.stato == "errore":
        return f"- {o.titolo}: pagina non letta ({(o.controllo or {}).get('messaggio') or 'errore'})"
    return None


def testo_email(righe: list[str], da_verificare: int | None, indirizzo: str | None) -> tuple[str, str]:
    oggetto = f"AURA – trasparenza: {len(righe)} obblighi da guardare" if righe else "AURA – trasparenza: contratti da verificare"
    corpo = []
    if righe:
        corpo += ["Obblighi di pubblicazione scaduti, in scadenza o con la pagina da controllare:", "", *righe, ""]
    if da_verificare:
        corpo += [f"Contratti di AURA che non risultano pubblicati sul sito: {da_verificare}.", ""]
    corpo.append(f"Dettagli: {collegamenti.pagina(indirizzo, 'trasparenza', 'Obblighi')} (Trasparenza → Obblighi e Contratti pubblicati)" if indirizzo
                 else "Dettagli in AURA: Trasparenza → Obblighi e Contratti pubblicati.")  # fmt: skip
    return oggetto, "\n".join(corpo)


class LavoriTrasparenzaSito:
    def __init__(self, sessionmaker, settings, sessionmaker_dati=None, lettore=L.leggi):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker
        self.settings = settings
        self.lettore = lettore
        self.ora = _numero("TRASPARENZA_ORA_CONTROLLO", 4)
        self.email = _numero("TRASPARENZA_EMAIL", 1) != 0
        self._task: asyncio.Task | None = None
        self._ultima_email = None

    async def manutenzione(self, adesso: datetime | None = None) -> None:
        adesso = adesso or datetime.now()
        if self._task is None or self._task.done():
            if ids := await self._dovuti(adesso):
                self._task = asyncio.create_task(self._esegui(ids))
        await self.avvisa(adesso)

    def soglia(self, adesso: datetime) -> datetime | None:
        """L'ora del giro notturno di oggi, se è passata (None: solo i controlli chiesti)."""
        if not 0 <= self.ora <= 23 or adesso.hour < self.ora:
            return None
        return datetime.combine(adesso.date(), time(self.ora))

    async def _enti(self, db) -> list[Ente]:
        return list((await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all())

    async def _dovuti(self, adesso: datetime) -> list[int]:
        async with self.sessionmaker() as db:
            return [i for e in await self._enti(db) for i in await giro.da_controllare(db, e.id, self.soglia(adesso))]

    async def _esegui(self, ids: list[int]) -> None:
        esiti: dict[str, int] = {}
        for i in ids:
            try:
                esito = await giro.controlla(self.sessionmaker, i, self.lettore) or "saltato"
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Obbligo di pubblicazione %s non controllato", i)
                esito = "errore"
            esiti[esito] = esiti.get(esito, 0) + 1
        log.info("Trasparenza, pagine del sito controllate: %s", ", ".join(f"{k} {v}" for k, v in sorted(esiti.items())))

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def avvisa(self, adesso: datetime) -> int:
        """Il lunedì dalle 7, una volta (anche dopo un riavvio del worker); restituisce le e-mail accodate."""
        if not self.email or adesso.weekday() != 0 or adesso.hour < 7 or self._ultima_email == adesso.date():
            return 0
        self._ultima_email = adesso.date()
        inviate = 0
        codice = (getattr(self.settings, "ente_dati", "") or "").strip()
        async with self.sessionmaker() as db:
            for ente in await self._enti(db):
                gia = await db.scalar(select(func.count()).select_from(NotificaEmail).where(
                    NotificaEmail.ente_id == ente.id, NotificaEmail.origine == ORIGINE,
                    NotificaEmail.created_at >= datetime.combine(adesso.date(), time.min)))  # fmt: skip
                if not gia and not await email_unica(db, ente.id):  # altrimenti la prepara lo scadenzario (scadenzario.py)
                    inviate += await self._avvisa_ente(db, ente, adesso, contratti=not codice or ente.codice == codice)
            await db.commit()
        return inviate

    async def _avvisa_ente(self, db, ente: Ente, adesso: datetime, *, contratti: bool) -> int:
        return sum(posta.accoda(db, ente, emails, oggetto, testo, origine=ORIGINE)
                   for emails, oggetto, testo in await self.messaggi(db, ente, adesso, contratti=contratti))

    async def messaggi(self, db, ente: Ente, adesso: datetime, *, contratti: bool) -> list[tuple[list[str], str, str]]:
        """(destinatari, oggetto, testo) delle e-mail di oggi: una per i destinatari generali, una per ogni responsabile."""
        obblighi = (await db.scalars(select(Obbligo).where(Obbligo.ente_id == ente.id, Obbligo.attivo.is_(True))
                                     .order_by(Obbligo.ordine))).all()  # fmt: skip
        segnalati = [(o, r) for o in obblighi if (r := _segnala(o, O.situazione(o, adesso.date())))]
        da_verificare = None
        # solo se almeno un elenco di contratti è stato letto: altrimenti mancherebbero tutti
        if contratti and any(o.tabella and (o.controllo or {}).get("elementi") for o in obblighi):
            async with self.sessionmaker_dati() as dbn:
                da_verificare = (await confronto.leggi(db, dbn, ente.id))["conteggi"]["da_verificare"]
        if not segnalati and not da_verificare:
            return []
        indirizzo = await posta.indirizzo_app(db, ente)
        generali = {u.email.lower(): u.email for u in await DE.destinatari(db, ente.id, TIPO) if u.email}
        uscita = []
        if generali:
            uscita.append((list(generali.values()), *testo_email([r for _, r in segnalati], da_verificare, indirizzo)))
        personali: dict[str, list[str]] = {}
        for o, r in segnalati:
            if o.responsabile_email and o.responsabile_email.lower() not in generali:
                personali.setdefault(o.responsabile_email.lower(), []).append(r)
        for email, righe in personali.items():
            uscita.append(([email], *testo_email(righe, None, indirizzo)))
        return uscita
