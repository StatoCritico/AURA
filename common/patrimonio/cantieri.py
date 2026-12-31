"""Promemoria della fine dei lavori (30/12/2026; progettazione/aura_sedi_costruzione.md).

Quando un RUP apre AURA e un suo cantiere (sede o padiglione segnato «in costruzione») ha la fine lavori prevista passata, compare un
avviso. Giorni: 1, 2 e 3 dopo la data, poi ogni 30 contati dalla data stessa (30, 60, 90...). Se in uno di quei giorni il RUP non apre
AURA, alla prima apertura successiva compare un avviso solo, con l'elenco di tutti i suoi cantieri scaduti e dei giorni saltati
([arretrati]); mai più di una volta al giorno. Con una data nuova si ricomincia (decisioni dell'utente, 31/12/2026).
Quando è comparso resta in `cantieri_avvisi` (migrazione 0232), utente per utente.

Chi è il RUP ([rup_dei_cantieri]): sempre quello dei lavori, cioè dei contratti di lavori collegati al cantiere.
- sede: contratti degli ordini di lavoro, dei modelli BIM, degli interventi e incarichi di prevenzione incendi, dei nuovi impianti di
  quella sede;
- padiglione: prima i lavori collegati proprio a lui, altrimenti quelli della sua sede.
Se non se ne ricava nessuno (o il RUP non è attivo o non entra in AURA), l'avviso va ad Amministrativi e Admin, dicendolo.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import BigInteger, Date, ForeignKey, String, UniqueConstraint, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id
from common.patrimonio import in_costruzione as IC

log = logging.getLogger("aura.cantieri")
SEDE, PADIGLIONE = "sede", "padiglione"
GIORNI, OGNI = 3, 30
SENZA_RUP = "Nessun contratto di lavori collegato dice chi è il RUP"


class CantiereAvviso(Base):
    __tablename__ = "cantieri_avvisi"
    __table_args__ = (UniqueConstraint("ente_id", "utente", "oggetto", "oggetto_id", name="uq_cantieri_avvisi"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente: Mapped[str] = mapped_column(String(100))
    oggetto: Mapped[str] = mapped_column(String(20))
    oggetto_id: Mapped[int] = mapped_column(BigInteger)
    scadenza: Mapped[date] = mapped_column(Date)
    mostrato_il: Mapped[date] = mapped_column(Date)


# --------------------------------------------------------------------------- quando

def ultimo_dovuto(scadenza: date, oggi: date) -> date | None:
    """L'ultimo giorno, fino a [oggi], in cui l'avviso doveva comparire; None se la data non è passata."""
    ritardo = (oggi - scadenza).days
    if ritardo < 1:
        return None
    return scadenza + timedelta(days=ritardo if ritardo <= GIORNI else max(GIORNI, ritardo // OGNI * OGNI))


def arretrati(scadenza: date, oggi: date, mostrato_il: date | None = None) -> list[date]:
    """I giorni passati in cui l'avviso doveva comparire e non è comparso, dopo l'ultima volta ([mostrato_il])."""
    giorni = [*range(1, GIORNI + 1), *range(OGNI, (oggi - scadenza).days + 1, OGNI)]
    return [d for n in giorni if (d := scadenza + timedelta(days=n)) < oggi and (mostrato_il is None or d > mostrato_il)]


def da_mostrare(scadenza: date, oggi: date, mostrato_il: date | None = None) -> bool:
    """L'avviso compare oggi? [mostrato_il]: l'ultima volta che è comparso per questa scadenza."""
    dovuto = ultimo_dovuto(scadenza, oggi)
    return dovuto is not None and (mostrato_il is None or mostrato_il < dovuto)


# --------------------------------------------------------------------------- di chi

@dataclass(frozen=True)
class Legame:
    """Un contratto collegato a una sede o a un suo padiglione."""

    contratto_id: int
    sede_id: int | None
    padiglione_id: int | None = None


@dataclass
class Cantiere:
    oggetto: str
    id: int
    sede_id: int
    etichetta: str
    scadenza: date
    rup: set[str] = field(default_factory=set)  # e-mail, in minuscolo
    contratti: list[str] = field(default_factory=list)

    @property
    def chiave(self) -> tuple[str, int]:
        return self.oggetto, self.id


def contratti_di(oggetto: str, id_: int, sede_id: int, legami: Iterable[Legame], lavori: set[int]) -> set[int]:
    """I contratti di lavori del cantiere (vedi l'inizio del file). [lavori]: tutti i contratti di lavori."""
    legami = [x for x in legami if x.contratto_id in lavori]
    if oggetto == PADIGLIONE:
        propri = {x.contratto_id for x in legami if x.padiglione_id == id_}
        return propri or {x.contratto_id for x in legami if x.sede_id == sede_id and x.padiglione_id is None}
    return {x.contratto_id for x in legami if x.sede_id == sede_id}


async def cantieri_scaduti(dbn, oggi: date) -> list[Cantiere]:
    """Sedi e padiglioni validi in costruzione con la fine lavori prevista passata. Un padiglione di una sede tutta in costruzione
    si segue da solo solo se ha la sua data."""
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Padiglione, Sede

    es = await IC.esclusioni(dbn)
    uscita = []
    for oggetto, modello, voci in ((SEDE, Sede, es.sedi), (PADIGLIONE, Padiglione, es.padiglioni)):
        scadute = {i: date.fromisoformat(v[IC.FINE]) for i, v in voci.items() if v[IC.FINE] and date.fromisoformat(v[IC.FINE]) < oggi}
        if not scadute:
            continue
        for o in await dbn.scalars((await scrittura.seleziona(dbn, modello)).where(modello.id.in_(scadute)).order_by(modello.codice)):
            nome = o.denominazione if oggetto == SEDE else o.nome
            uscita.append(Cantiere(oggetto, o.id, o.id if oggetto == SEDE else o.sede_id, f"{o.codice} – {nome}" if nome else o.codice, scadute[o.id]))
    return uscita


async def legami(db, dbn, ente_id: str, sedi: set[int]) -> list[Legame]:
    """I contratti collegati alle [sedi] nelle tabelle di AURA e in quelle dei dati. Una tabella che manca non ferma le altre."""
    from common.bim.modelli import BimModello
    from common.contratti.modelli import OrdineLavoro
    from common.manutenzione.nuovi_impianti import NuovoImpianto
    from common.prevenzione_incendi.strategia import Incarico, InterventoPI, Lotto, Struttura

    uscita: list[Legame] = []

    async def leggi(sessione, q) -> list[Any]:
        try:
            async with sessione.begin_nested():
                return list((await sessione.execute(q)).all())
        except SQLAlchemyError as e:  # tabella non ancora installata: gli altri collegamenti valgono lo stesso
            log.warning("Contratti dei cantieri: %s", str(e).splitlines()[0])
            return []

    def aggiungi(righe) -> None:
        uscita.extend(Legame(int(c), s, p) for c, s, p in righe if c)

    aggiungi((c, s, None) for c, s in await leggi(db, select(OrdineLavoro.contratto_id, OrdineLavoro.sede_id).where(
        OrdineLavoro.ente_id == ente_id, OrdineLavoro.sede_id.in_(sedi), OrdineLavoro.stato != "annullato")))  # fmt: skip
    aggiungi(await leggi(db, select(BimModello.contratto_id, BimModello.sede_id, BimModello.padiglione_id).where(
        BimModello.ente_id == ente_id, BimModello.sede_id.in_(sedi), BimModello.contratto_id.is_not(None), BimModello.eliminato_il.is_(None))))  # fmt: skip
    aggiungi(await leggi(dbn, select(NuovoImpianto.contratto_id, NuovoImpianto.sede_id, NuovoImpianto.padiglione_id).where(
        NuovoImpianto.sede_id.in_(sedi), NuovoImpianto.contratto_id.is_not(None), NuovoImpianto.valido_al.is_(None))))  # fmt: skip
    for m, lotto in ((InterventoPI, InterventoPI.lotto_id), (Incarico, None)):
        q = select(m.contratto_id, Struttura.sede_id, Struttura.padiglione_id, Lotto.padiglione_id if lotto is not None else Struttura.padiglione_id)
        q = q.join(Struttura, Struttura.id == m.struttura_id)
        if lotto is not None:
            q = q.outerjoin(Lotto, Lotto.id == lotto)
        q = q.where(Struttura.sede_id.in_(sedi), m.contratto_id.is_not(None), m.valido_al.is_(None))
        aggiungi((c, s, dl or ds) for c, s, ds, dl in await leggi(dbn, q))
    return uscita


async def rup_dei_cantieri(db, dbn, ente_id: str, cantieri: list[Cantiere], seguiti: set[str]) -> None:
    """Scrive in ogni cantiere i RUP, solo fra quelli [seguiti]: e-mail dei RUP attivi che entrano in AURA."""
    from common.dati_ente.modelli import Contratto

    if not cantieri:
        return
    tutti = await legami(db, dbn, ente_id, {c.sede_id for c in cantieri})
    ids = {x.contratto_id for x in tutti}
    righe = (await dbn.execute(select(Contratto.id, Contratto.codice, Contratto.categoria, Contratto.rup_email).where(
        Contratto.id.in_(ids), Contratto.valido_al.is_(None)))).all() if ids else []  # fmt: skip
    di = {i: (codice, (rup or "").strip().lower()) for i, codice, _, rup in righe}
    lavori = {i for i, _, categoria, _ in righe if categoria == "L"}
    validi = [x for x in tutti if x.contratto_id in di]
    for c in cantieri:
        for i in contratti_di(c.oggetto, c.id, c.sede_id, validi, lavori):
            codice, rup = di[i]
            if rup in seguiti:
                c.rup.add(rup)
                c.contratti.append(codice or f"n. {i}")
        c.contratti = sorted(set(c.contratti))
