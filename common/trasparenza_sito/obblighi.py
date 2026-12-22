"""Registro degli obblighi di pubblicazione: elenco iniziale dell'ufficio tecnico, scadenze e stato di ogni obbligo.

Scadenze: gli obblighi periodici riguardano l'ultimo periodo chiuso (trimestre, semestre, anno) e si pubblicano entro
GIORNI_TOLLERANZA giorni dalla sua fine; quelli «tempestivi» non hanno una data. I 30 giorni sono una soglia di lavoro
di AURA, non un termine di legge. Nessuna IA.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.trasparenza_sito.modelli import Obbligo

GIORNI_TOLLERANZA = 30
GIORNI_PREAVVISO = 30

# art. 41 (sanità) e canoni di locazione NON ci sono: decisione dell'utente del 22/12/2026
PREDEFINITI: tuple[dict[str, Any], ...] = (
    {"codice": "affidamenti_diretti", "titolo": "Affidamenti diretti", "frequenza": "tempestivo", "tabella": "affidamenti",
     "norma": "Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023"},
    {"codice": "procedure_lavori", "titolo": "Procedure per lavori", "frequenza": "tempestivo", "tabella": "lavori",
     "norma": "Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023"},
    {"codice": "procedure_servizi_forniture", "titolo": "Procedure per forniture e servizi", "frequenza": "tempestivo",
     "tabella": "servizi_forniture",
     "norma": "Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023"},
    {"codice": "somma_urgenza", "titolo": "Procedure di somma urgenza", "frequenza": "tempestivo", "tabella": "somma_urgenza",
     "norma": "Art. 140 d.lgs. 36/2023; art. 42 d.lgs. 33/2013"},
    {"codice": "programma_lavori", "titolo": "Programma triennale dei lavori pubblici ed elenco annuale",
     "frequenza": "annuale", "norma": "Art. 38, c. 2, d.lgs. 33/2013; art. 37 d.lgs. 36/2023"},
    {"codice": "opere_tempi_costi", "titolo": "Tempi, costi e indicatori delle opere pubbliche", "frequenza": "tempestivo",
     "norma": "Art. 38, c. 2, d.lgs. 33/2013"},
    {"codice": "progetti_cup", "titolo": "Elenco annuale dei progetti di investimento pubblico (CUP)",
     "frequenza": "annuale", "norma": "Art. 11, c. 2-quater, l. 3/2003"},
    {"codice": "patrimonio", "titolo": "Patrimonio immobiliare (senza i canoni di locazione)", "frequenza": "trimestrale",
     "norma": "Art. 30 d.lgs. 33/2013"},
    {"codice": "procedimenti", "titolo": "Tipologie di procedimento dell'ufficio tecnico", "frequenza": "tempestivo",
     "norma": "Art. 35 d.lgs. 33/2013"},
)  # fmt: skip


async def assicura(db: AsyncSession, ente_id: str) -> int:
    """Aggiunge gli obblighi dell'elenco iniziale che l'ente non ha (quelli tolti dall'uso restano, non attivi)."""
    presenti = set((await db.scalars(select(Obbligo.codice).where(Obbligo.ente_id == ente_id))).all())
    nuovi = [Obbligo(ente_id=ente_id, ordine=(i + 1) * 10, **o) for i, o in enumerate(PREDEFINITI) if o["codice"] not in presenti]
    db.add_all(nuovi)
    if nuovi:
        await db.flush()
    return len(nuovi)


def fine_periodo(frequenza: str, oggi: date) -> date | None:
    """Ultimo giorno dell'ultimo periodo già chiuso (None per gli obblighi tempestivi)."""
    mesi = {"trimestrale": 3, "semestrale": 6, "annuale": 12}.get(frequenza)
    if mesi is None:
        return None
    return date(oggi.year, (oggi.month - 1) // mesi * mesi + 1, 1) - timedelta(days=1)


def periodo_successivo(frequenza: str, fine: date) -> date:
    """Fine del periodo che segue quello finito il giorno [fine]."""
    mesi = {"trimestrale": 3, "semestrale": 6, "annuale": 12}[frequenza]
    n = fine.month + mesi  # mese (da 1) in cui finisce il periodo dopo
    anno, mese = fine.year + n // 12, n % 12 + 1  # primo giorno del mese seguente
    return date(anno, mese, 1) - timedelta(days=1)


@dataclass(frozen=True)
class Situazione:
    stato: str  # da_configurare | da_controllare | errore | vuota | scaduto | in_scadenza | ok
    ultima: date | None = None
    scadenza: date | None = None
    giorni: int | None = None  # alla scadenza (negativi: scaduto)


DA_SISTEMARE = ("errore", "vuota", "scaduto")


def _data(v: Any) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def situazione(o: Obbligo, oggi: date | None = None) -> Situazione:
    """Stato dell'obbligo dall'ultimo controllo della sua pagina e dalle date. La data scritta a mano vale se è più
    recente di quella letta (una pubblicazione che il sito non data)."""
    oggi = oggi or date.today()
    c = o.controllo or {}
    letta = _data(c.get("ultima"))
    ultima = max((d for d in (letta, o.ultima_manuale) if d is not None), default=None)
    scadenza = giorni = None
    fine = fine_periodo(o.frequenza, oggi)
    if fine is not None:
        # pubblicato dopo la fine dell'ultimo periodo chiuso: tocca al periodo in corso
        riferimento = periodo_successivo(o.frequenza, fine) if ultima is not None and ultima > fine else fine
        scadenza = riferimento + timedelta(days=GIORNI_TOLLERANZA)
        giorni = (scadenza - oggi).days
    dati = {"ultima": ultima, "scadenza": scadenza, "giorni": giorni}
    if not o.url and o.ultima_manuale is None:
        return Situazione("da_configurare", **dati)
    esito = c.get("esito")
    if o.url and esito == "errore":
        return Situazione("errore", **dati)
    if o.url and not esito and o.ultima_manuale is None:
        return Situazione("da_controllare", **dati)
    if o.url and esito == "vuota" and o.ultima_manuale is None:
        return Situazione("vuota", **dati)
    if fine is not None and ultima is None:  # la pagina c'è ma non se ne ricava la data
        return Situazione("da_controllare", **dati)
    if giorni is not None and giorni < 0:
        return Situazione("scaduto", **dati)
    if giorni is not None and giorni <= GIORNI_PREAVVISO:
        return Situazione("in_scadenza", **dati)
    return Situazione("ok", **dati)
