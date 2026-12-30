"""Tabelle dei flussi del BIM (deploy/k8s/sql/0216_bim_flussi.sql): storico e documenti delle segnalazioni, avvisi, approvazioni.

Lo storico delle segnalazioni si scrive da solo quando una riga cambia ([_storico]): vale per le modifiche dall'interfaccia, per
un BCF importato e per l'allineamento con un ACDat, senza che ognuno se ne ricordi."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, event, insert, inspect
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, BimSegnalazione, _creato, _ente, _id, adesso
from common.models import Base

IN_CODA, INVIATO, NON_INVIATO = "in_coda", "inviato", "non_inviato"

# campi di una segnalazione che entrano nello storico
CAMPI_STORICO = ("titolo", "descrizione", "tipo", "stato", "priorita", "assegnato_a", "scadenza", "etichette")


class BimSegnalazioneStorico(Base):
    __tablename__ = "bim_segnalazioni_storico"

    id: Mapped[int] = mapped_column(INTERO, primary_key=True, autoincrement=True)
    segnalazione_id: Mapped[str] = mapped_column(ForeignKey("bim_segnalazioni.id", ondelete="CASCADE"))
    campo: Mapped[str] = mapped_column(String(30))  # uno di CAMPI_STORICO, «documento», o «email» (30/12/2026: a chi è andato un commento)
    prima: Mapped[str | None] = mapped_column(Text)
    dopo: Mapped[str | None] = mapped_column(Text)
    utente: Mapped[str | None] = mapped_column(String(255))
    quando: Mapped[datetime] = _creato()


class BimSegnalazioneDocumento(Base):
    """Un file dell'archivio dell'ente (`origine` = archivio: resta dov'è) o un allegato caricato in AURA."""

    __tablename__ = "bim_segnalazioni_documenti"

    id: Mapped[str] = _id()
    segnalazione_id: Mapped[str] = mapped_column(ForeignKey("bim_segnalazioni.id", ondelete="CASCADE"))
    origine: Mapped[str] = mapped_column(String(10))
    nome: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(100))
    dimensione: Mapped[int | None] = mapped_column(INTERO)
    sha256: Mapped[str | None] = mapped_column(String(64))  # solo gli allegati
    percorso: Mapped[str] = mapped_column(String(1000))  # archivio: dalla radice; allegato: dalla cartella «bim»
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class BimAvviso(Base):
    """Un avviso per una persona. Il worker ne mette più d'uno nella stessa e-mail (worker/src/bim_avvisi.py)."""

    __tablename__ = "bim_avvisi"
    __table_args__ = (UniqueConstraint("chiave", name="uq_bim_avvisi_chiave"),)

    id: Mapped[int] = mapped_column(INTERO, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = _ente()
    user_id: Mapped[str] = mapped_column(String(36))  # users.id
    tipo: Mapped[str] = mapped_column(String(40))
    titolo: Mapped[str] = mapped_column(String(500))
    testo: Mapped[str] = mapped_column(Text)
    scheda: Mapped[str | None] = mapped_column(String(100))
    oggetto_id: Mapped[str | None] = mapped_column(String(100))
    chiave: Mapped[str | None] = mapped_column(String(191))  # gli avvisi che si danno una volta sola
    stato: Mapped[str] = mapped_column(String(15), default=IN_CODA)
    motivo: Mapped[str | None] = mapped_column(String(255))  # perché non è partito
    prossimo_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_il: Mapped[datetime] = _creato()
    chiuso_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimAvvisoPreferenza(Base):
    __tablename__ = "bim_avvisi_preferenze"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)  # users.id
    attivi: Mapped[bool] = mapped_column(Boolean, default=True)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class BimApprovazione(Base):
    """Lo stato di adesso di un oggetto (versione di un modello, serie di tavole). Senza riga: «in lavorazione»."""

    __tablename__ = "bim_approvazioni"
    __table_args__ = (UniqueConstraint("oggetto_tipo", "oggetto_id", name="uq_bim_approvazioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    oggetto_tipo: Mapped[str] = mapped_column(String(20))
    oggetto_id: Mapped[str] = mapped_column(String(36))
    gruppo: Mapped[str] = mapped_column(String(36))  # il modello della versione, o la serie: dentro il gruppo vale l'ultima approvata
    ordine: Mapped[int] = mapped_column(Integer, default=0)  # numero della versione
    stato: Mapped[str] = mapped_column(String(20))
    verifica_id: Mapped[str | None] = mapped_column(String(36))
    approva_id: Mapped[str | None] = mapped_column(String(36))
    verificata_il: Mapped[datetime | None] = mapped_column(DateTime)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class BimApprovazionePasso(Base):
    """Registro dei passaggi: si aggiunge soltanto (nel database due trigger rifiutano modifiche ed eliminazioni)."""

    __tablename__ = "bim_approvazioni_registro"

    id: Mapped[int] = mapped_column(INTERO, primary_key=True, autoincrement=True)
    approvazione_id: Mapped[str] = mapped_column(ForeignKey("bim_approvazioni.id", ondelete="CASCADE"))
    azione: Mapped[str] = mapped_column(String(20))
    da: Mapped[str] = mapped_column(String(20))
    a: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[str | None] = mapped_column(String(36))
    utente: Mapped[str] = mapped_column(String(255))  # il nome di allora: resta anche se l'utente cambia
    nota: Mapped[str | None] = mapped_column(Text)
    persone: Mapped[str | None] = mapped_column(String(600))  # chi deve verificare e approvare, quando si manda in verifica
    quando: Mapped[datetime] = _creato()


@event.listens_for(BimApprovazionePasso, "before_update")
@event.listens_for(BimApprovazionePasso, "before_delete")
def _immutabile(_mapper, _connessione, _riga) -> None:
    raise RuntimeError("Il registro delle approvazioni non si modifica e non si elimina")


def _testo(v: Any) -> str | None:
    if v is None or v == "" or v == []:
        return None
    if isinstance(v, list | tuple | set):
        return ", ".join(sorted(map(str, v)))
    return v.isoformat() if isinstance(v, date) else str(v)[:4000]


@event.listens_for(BimSegnalazione, "before_update")
def _storico(_mapper, connessione, s: BimSegnalazione) -> None:
    stato, righe = inspect(s), []
    for campo in CAMPI_STORICO:
        h = stato.attrs[campo].history
        if not h.has_changes():
            continue
        prima, dopo = _testo(h.deleted[0] if h.deleted else None), _testo(h.added[0] if h.added else None)
        if prima != dopo:
            righe.append({"segnalazione_id": s.id, "campo": campo, "prima": prima, "dopo": dopo, "utente": s.modificato_da,
                          "quando": s.aggiornato_il or adesso()})  # fmt: skip
    if any(r["campo"] == "assegnato_a" for r in righe) and not stato.attrs.assegnato_id.history.has_changes():
        s.assegnato_id = None  # il nome è cambiato fuori da AURA (BCF, ACDat): non si sa più se è un utente
    if righe:
        connessione.execute(insert(BimSegnalazioneStorico), righe)
