"""Tabelle della prevenzione incendi (migrazione 0132), con le colonne di sistema delle tabelle dei dati
dell'ufficio (uuid, valido_dal/valido_al: non si cancella mai una riga, origine, chi e quando), così la
griglia di Patrimonio (common/patrimonio/tabelle.py) le mostra e le modifica come le altre.

- pi_attivita: archivio delle attività soggette dell'Allegato I del D.P.R. 151/2011, una riga per sottoclasse
  (codice N.s.C, es. 68.3.B). Testo dell'attività e soglia della categoria dall'Allegato I (Normattiva);
  sottoclassi come nella modulistica dei Vigili del fuoco. `in_evidenza` porta in cima le attività più usate
  dall'ente (le sceglie chi ha «Usa» sull'elenco), `rinnovo_anni` = 5, o 10 per le attività 6, 7, 8, 64, 71,
  72 e 77 (art. 5, comma 2).
- sedi_attivita_pi: le attività soggette di una sede (padiglione facoltativo); per sede al più una riga attiva
  per numero di attività (ciascuna di un tipo diverso). Tipo di permesso (SCIA, DIA, CPI), riferimenti e data
  dell'ultima pratica, prossimo rinnovo (calcolato, modificabile).
- pi_pratiche: lo storico delle pratiche di ogni attività della sede, con la sottoclasse e la categoria che
  aveva allora.
- pi_fasi_2015: le scadenze del piano di adeguamento del D.M. 19/3/2015 (strutture sanitarie esistenti), con
  le proroghe: modificabili quando cambiano.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

CATEGORIE = ("A", "B", "C")
TIPI_PERMESSO = ("SCIA", "DIA", "CPI")
# attività privilegiate (21/12/2026, scelta dell'utente), ripetute in cima alle scelte (★) in quest'ordine, come le SOA frequenti, e poi di nuovo al loro posto:
# 68 strutture sanitarie, 5 gas comburenti (ossigeno medicale), 49 gruppi elettrogeni e cogenerazione, 74 impianti
# termici, 34 archivi e depositi di carta, 71 uffici con oltre 300 persone, 72 edifici tutelati aperti al pubblico,
# 75 autorimesse (Allegato I del D.P.R. 151/2011)
ATTIVITA_FREQUENTI = (68, 5, 49, 74, 34, 71, 72, 75)
TIPI_PRATICA = ("SCIA", "DIA", "CPI", "Rinnovo periodico", "Valutazione progetto", "Variante", "Voltura",
                "Deroga", "Cessazione")  # fmt: skip
STATI_ATTIVITA = ("attiva", "in progetto", "cessata")
_ = Decimal  # (Numeric nelle altre tabelle)


class AttivitaPI(_Sistema, BaseNocobase):
    """Sottoclasse dell'Allegato I del D.P.R. 151/2011 (archivio)."""

    __tablename__ = "pi_attivita"
    __table_args__ = (UniqueConstraint("codice", name="uq_pi_attivita_codice"),)

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(10), info=_i("Codice", aiuto="N.s.C: attività, sottoclasse, categoria (es. 68.3.B)"))
    numero: Mapped[int] = mapped_column(SmallInteger, info=_i("Attività n."))
    sottoclasse: Mapped[int] = mapped_column(SmallInteger, info=_i("Sottoclasse"))
    categoria: Mapped[str] = mapped_column(String(1), info=_i("Categoria", tipo="scelta", opzioni=list(CATEGORIE)))
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Attività (Allegato I)"))
    soglia: Mapped[str | None] = mapped_column(Text, info=_i("Categoria: soglia (Allegato I)"))
    rinnovo_anni: Mapped[int] = mapped_column(SmallInteger, default=5, info=_i(
        "Rinnovo ogni (anni)", aiuto="Art. 5 D.P.R. 151/2011: 5 anni; 10 per le attività 6, 7, 8, 64, 71, 72 e 77"))
    in_evidenza: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "In evidenza", aiuto="Le attività in evidenza si ripetono in cima alle scelte con ★ (come OG1, OG11, OS28, OS30) e restano anche al loro posto; all'inizio 68, 5, 49, 74, 34, 71, 72, 75, in quest'ordine"))


class SedeAttivitaPI(_Sistema, BaseNocobase):
    """Attività soggetta presente in una sede (o in un suo padiglione)."""

    __tablename__ = "sedi_attivita_pi"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: il padiglione dove si trova")
    attivita_id: Mapped[int] = _fk("pi_attivita", "Attività soggetta", nullable=False)
    numero: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Attività n.", sola_lettura=True, aiuto="Dal codice: per sede una sola attività attiva per numero"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione", aiuto="Es. centrale termica padiglione B, 1.200 kW"))
    stato: Mapped[str] = mapped_column(String(20), default="attiva", info=_i("Stato", tipo="scelta", opzioni=list(STATI_ATTIVITA)))
    tipo_permesso: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Tipo di permesso", tipo="scelta", opzioni=list(TIPI_PERMESSO), aiuto="SCIA, DIA o CPI (dall'ultima pratica)"))
    riferimenti: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Riferimenti", aiuto="Protocollo del Comando, n. della pratica, ricevuta"))
    data_scia: Mapped[date | None] = mapped_column(Date, info=_i("Data SCIA / permesso"))
    data_rinnovo: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo rinnovo periodico"))
    prossimo_rinnovo: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prossimo rinnovo", aiuto="Calcolato da AURA (ultimo rinnovo o SCIA + 5 o 10 anni); si può correggere"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


class PraticaPI(_Sistema, BaseNocobase):
    """Pratica di prevenzione incendi di un'attività della sede (storico)."""

    __tablename__ = "pi_pratiche"

    id: Mapped[int] = _id()
    sede_attivita_id: Mapped[int] = _fk("sedi_attivita_pi", "Attività della sede", nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), info=_i("Tipo di pratica", tipo="scelta", opzioni=list(TIPI_PRATICA)))
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    riferimenti: Mapped[str | None] = mapped_column(String(255), info=_i("Riferimenti", aiuto="Protocollo, n. della pratica"))
    codice_attivita: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Sottoclasse allora", aiuto="Codice N.s.C dell'attività alla data della pratica"))
    categoria: Mapped[str | None] = mapped_column(String(1), info=_i("Categoria allora", tipo="scelta", opzioni=list(CATEGORIE)))
    esito: Mapped[str | None] = mapped_column(String(100), info=_i("Esito", aiuto="Es. ricevuta, parere favorevole, CPI rilasciato"))
    documento: Mapped[str | None] = mapped_column(String(255), info=_i("Documento", aiuto="Percorso del file nella cartella della pratica"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note"))


class Fase2015(_Sistema, BaseNocobase):
    """Scadenza di una fase del piano di adeguamento antincendio del D.M. 19/3/2015."""

    __tablename__ = "pi_fasi_2015"
    __table_args__ = (UniqueConstraint("articolo", "fase", name="uq_pi_fasi_2015"),)

    id: Mapped[int] = _id()
    articolo: Mapped[str] = mapped_column(String(20), info=_i("Articolo", aiuto="Es. art. 2 c. 1"))
    fase: Mapped[str] = mapped_column(String(1), info=_i("Fase (lettera)"))
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Descrizione"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza"))
    norma: Mapped[str | None] = mapped_column(String(255), info=_i("Fonte della scadenza", aiuto="Decreto o legge di proroga"))
