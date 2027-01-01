"""Tabelle dei documenti che nascono da un computo (31/12/2026; progettazione/aura_computi_documenti.md): letture da PDF (0276), disciplinare
tecnico e congruità dell'offerta (0277). Come le altre della Contabilità: `ente_id`, niente chiave esterna su contratti e OdL, eliminazione
con `eliminato_il`, `versione` che cresce a ogni salvataggio."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.contabilita.modelli import IdLungo, TestoLungo, _Comune, _ente
from common.models import Base, nuovo_id

IN_CODA, IN_CORSO, PRONTO, ERRORE = "in_coda", "in_corso", "pronto", "errore"


class ComputoPdf(_Comune, Base):
    """Un PDF letto. `dati`: le voci come le ha lette AURA e poi corrette dall'utente (common/contabilita/computo_pdf.py); il file resta com'è."""

    __tablename__ = "contab_computi_pdf"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    nome_file: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(IdLungo)
    stato: Mapped[str] = mapped_column(String(12), default=IN_CODA)
    pagine: Mapped[int] = mapped_column(Integer, default=0)
    lette: Mapped[int] = mapped_column(Integer, default=0)  # pagine già lette, per l'avanzamento
    messaggio: Mapped[str | None] = mapped_column(String(1000))
    dati: Mapped[dict | None] = mapped_column(JSON)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    avviato_il: Mapped[datetime | None] = mapped_column(DateTime)
    esito_tipo: Mapped[str | None] = mapped_column(String(12))  # bozza o file: dove è finito
    esito_id: Mapped[str | None] = mapped_column(String(36))


# --------------------------------------------------------------------------- disciplinare tecnico (0277)

BOZZA_TESTO, APPROVATO = "bozza", "approvato"
ORIGINI = ("scritto", "word", "modello", "esempio")


class ParagrafoDisciplinare(_Comune, Base):
    """Un testo dell'ufficio. Nei documenti entra la versione approvata (`versione_approvata`), anche se poi il testo è stato cambiato: le
    modifiche restano in bozza finché qualcuno non le approva."""

    __tablename__ = "contab_disc_paragrafi"

    ente_id: Mapped[str] = _ente()
    titolo: Mapped[str] = mapped_column(String(255))
    testo: Mapped[str] = mapped_column(TestoLungo)
    norme: Mapped[list] = mapped_column(JSON, default=list)
    capitoli: Mapped[list] = mapped_column(JSON, default=list)
    codici: Mapped[list] = mapped_column(JSON, default=list)
    parole: Mapped[list] = mapped_column(JSON, default=list)
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    stato: Mapped[str] = mapped_column(String(12), default=BOZZA_TESTO)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    versione_approvata: Mapped[int | None] = mapped_column(Integer)
    approvato_da: Mapped[str | None] = mapped_column(String(150))
    approvato_il: Mapped[datetime | None] = mapped_column(DateTime)
    origine: Mapped[str] = mapped_column(String(12), default="scritto")


class VersioneParagrafo(Base):
    """Il testo com'era a ogni salvataggio."""

    __tablename__ = "contab_disc_versioni"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    paragrafo_id: Mapped[str] = mapped_column(ForeignKey("contab_disc_paragrafi.id", ondelete="CASCADE"), index=True)
    versione: Mapped[int] = mapped_column(Integer)
    titolo: Mapped[str] = mapped_column(String(255))
    testo: Mapped[str] = mapped_column(TestoLungo)
    norme: Mapped[list] = mapped_column(JSON, default=list)
    salvato_da: Mapped[str | None] = mapped_column(String(150))
    salvato_il: Mapped[datetime] = mapped_column(DateTime)
    approvato_da: Mapped[str | None] = mapped_column(String(150))
    approvato_il: Mapped[datetime | None] = mapped_column(DateTime)


class Disciplinare(_Comune, Base):
    """Un documento montato da un computo. `dati`: {"righe": [{"paragrafo_id", "capitolo", "motivo"}], "tolti": [id dei paragrafi tolti a mano]}."""

    __tablename__ = "contab_disciplinari"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    titolo: Mapped[str] = mapped_column(String(255))
    oggetto: Mapped[str | None] = mapped_column(String(1000))
    computo_tipo: Mapped[str] = mapped_column(String(12))  # bozza o file
    computo_id: Mapped[str] = mapped_column(String(36))
    dati: Mapped[dict] = mapped_column(JSON, default=dict)
    versione: Mapped[int] = mapped_column(Integer, default=1)


# --------------------------------------------------------------------------- congruità dell'offerta (0277)


class Offerta(_Comune, Base):
    """Conto economico dell'offerta di un operatore. `dati`: vedi common/contabilita/congruita.py. AURA confronta e non giudica: decide il RUP."""

    __tablename__ = "contab_offerte"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)
    titolo: Mapped[str] = mapped_column(String(255))
    operatore: Mapped[str | None] = mapped_column(String(255))
    dati: Mapped[dict] = mapped_column(JSON, default=dict)
    versione: Mapped[int] = mapped_column(Integer, default=1)
