"""Modelli ORM dell'area contratti. Allineati a deploy/k8s/sql/0050-0053.

Le tabelle di riferimento (tipi di contratto, codici degli appalti, tipi di ruolo,
classificazioni, categorie) sono comuni all'installazione, come le norme: AURA serve un solo
ente (AUSL della Romagna) e i codici degli appalti sono nazionali. Operatori, contratti, ruoli e
ordini di lavoro sono per ente, come il resto dei dati dell'applicazione.

Ogni tabella importabile da NocoBase ha `nocobase_id` (l'id della riga nell'esportazione, per
reimportare senza duplicati) e le tabelle principali `dati_extra` (JSON): le colonne
dell'esportazione che lo schema non ha ancora finiscono lì invece di andare perse.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

Importo = Numeric(14, 2)


class _Riferimento:
    """Colonne comuni delle tabelle di riferimento (voci di un elenco)."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codice: Mapped[str | None] = mapped_column(String(50))
    nome: Mapped[str] = mapped_column(String(255))
    descrizione: Mapped[str | None] = mapped_column(Text)
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    nocobase_id: Mapped[str | None] = mapped_column(String(64))


class TipoContratto(_Riferimento, Base):
    """Tipo di contratto (tabella NocoBase "Tipi di contratto"). `macro` è la famiglia
    (common.contratti.MACRO_TIPI): affidamento, accordo quadro, contratto applicativo,
    incarico professionale; i tipi della stessa famiglia sono i sottotipi (es. per gli
    incarichi: Energy, Occasionale...)."""

    __tablename__ = "tipi_contratto"
    macro: Mapped[str] = mapped_column(String(30))


class CodiceAppalti(Base):
    """Un'evoluzione del codice degli appalti, dal D.Lgs. 50/2016: `ccnn` progressivo (CC01,
    CC02...) assegnato al contratto quando nasce, così i modelli di atto seguono la disciplina
    vigente alla sua nascita."""

    __tablename__ = "codici_appalti"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ccnn: Mapped[str] = mapped_column(String(10), unique=True)
    denominazione: Mapped[str] = mapped_column(String(255))
    riferimento_normativo: Mapped[str | None] = mapped_column(String(500))
    urn_normattiva: Mapped[str | None] = mapped_column(String(255))
    vigenza_inizio: Mapped[date | None] = mapped_column(Date)
    vigenza_fine: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    nocobase_id: Mapped[str | None] = mapped_column(String(64))


class TipoRuolo(_Riferimento, Base):
    """Ruolo in un contratto: RUP, DL, CSE, CSP, DEC, collaudatore..."""

    __tablename__ = "tipi_ruolo"


class ClassificazioneIntervento(_Riferimento, Base):
    __tablename__ = "classificazioni_intervento"


class CategoriaContratto(_Riferimento, Base):
    """Lavori, forniture, servizi, servizi di ingegneria e architettura, concessioni..."""

    __tablename__ = "categorie_contratto"


class OperatoreEconomico(Base):
    """Operatore economico o professionista (tabella NocoBase "Operatori")."""

    __tablename__ = "operatori_economici"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    ragione_sociale: Mapped[str] = mapped_column(String(255))
    codice_fiscale: Mapped[str | None] = mapped_column(String(16))
    partita_iva: Mapped[str | None] = mapped_column(String(11))
    forma_giuridica: Mapped[str | None] = mapped_column(String(100))
    indirizzo: Mapped[str | None] = mapped_column(String(255))
    cap: Mapped[str | None] = mapped_column(String(10))
    comune: Mapped[str | None] = mapped_column(String(100))
    provincia: Mapped[str | None] = mapped_column(String(5))
    pec: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(255))
    telefono: Mapped[str | None] = mapped_column(String(50))
    referente: Mapped[str | None] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    nocobase_id: Mapped[str | None] = mapped_column(String(64))
    dati_extra: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Contratto(Base):
    """Contratto: affidamento, accordo quadro, contratto applicativo (figlio di un accordo
    quadro, `parent_id`) o incarico professionale, secondo la famiglia del tipo. `codice_id` è il
    codice degli appalti vigente alla nascita (`data_nascita`), assegnato alla creazione."""

    __tablename__ = "contratti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipi_contratto.id"))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("contratti.id", ondelete="SET NULL"))
    codice_id: Mapped[int | None] = mapped_column(ForeignKey("codici_appalti.id"))
    categoria_id: Mapped[int | None] = mapped_column(ForeignKey("categorie_contratto.id"))
    classificazione_id: Mapped[int | None] = mapped_column(ForeignKey("classificazioni_intervento.id"))
    operatore_id: Mapped[str | None] = mapped_column(ForeignKey("operatori_economici.id", ondelete="SET NULL"))
    # immobile del patrimonio (agente patrimonio): senza vincolo, la tabella è di un'altra area
    sede_id: Mapped[str | None] = mapped_column(String(36))
    anno: Mapped[int | None] = mapped_column(Integer)
    numero: Mapped[str | None] = mapped_column(String(50))  # numero/repertorio interno
    cig: Mapped[str | None] = mapped_column(String(20))
    cup: Mapped[str | None] = mapped_column(String(20))
    oggetto: Mapped[str] = mapped_column(Text)
    importo_base: Mapped[Decimal | None] = mapped_column(Importo)  # a base d'asta / stimato
    importo_aggiudicato: Mapped[Decimal | None] = mapped_column(Importo)  # netto, senza oneri
    oneri_sicurezza: Mapped[Decimal | None] = mapped_column(Importo)
    importo_contrattuale: Mapped[Decimal | None] = mapped_column(Importo)  # aggiudicato + oneri
    data_nascita: Mapped[date | None] = mapped_column(Date)  # avvio del procedimento: decide il codice
    data_stipula: Mapped[date | None] = mapped_column(Date)
    data_inizio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    stato: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    # cartella nell'archivio CONTRATTI, relativa al percorso della famiglia o assoluta (0052)
    cartella: Mapped[str | None] = mapped_column(String(500))
    nocobase_id: Mapped[str | None] = mapped_column(String(64))
    dati_extra: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class ContrattoRuolo(Base):
    """Chi svolge un ruolo (RUP, DL, CSE...) in un contratto. Se il ruolo è affidato con un
    incarico professionale, `incarico_id` è quell'incarico: la scheda "Ruoli" dell'incarico
    mappa così i ruoli che copre sui contratti. La persona è un testo, eventualmente con
    l'utente dell'app o l'operatore (professionista) collegati."""

    __tablename__ = "contratto_ruoli"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str | None] = mapped_column(ForeignKey("contratti.id", ondelete="CASCADE"))
    tipo_ruolo_id: Mapped[int] = mapped_column(ForeignKey("tipi_ruolo.id"))
    incarico_id: Mapped[str | None] = mapped_column(ForeignKey("contratti.id", ondelete="SET NULL"))
    persona: Mapped[str | None] = mapped_column(String(255))
    utente_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    operatore_id: Mapped[str | None] = mapped_column(ForeignKey("operatori_economici.id", ondelete="SET NULL"))
    data_inizio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    nocobase_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class OrdineLavoro(Base):
    """Ordine di lavoro (OdL) dentro un affidamento o un contratto applicativo: incarico
    distinto per progetto e avvio, ma l'oggetto contrattuale resta il contratto padre (ruoli e
    contabilità sono del contratto; l'OdL porta il capitolo contabile)."""

    __tablename__ = "ordini_lavoro"
    __table_args__ = (UniqueConstraint("contratto_id", "numero", name="uq_odl_contratto_numero"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(ForeignKey("contratti.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    oggetto: Mapped[str | None] = mapped_column(Text)
    progetto: Mapped[str | None] = mapped_column(String(255))
    cup: Mapped[str | None] = mapped_column(String(20))
    data_avvio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    importo: Mapped[Decimal | None] = mapped_column(Importo)
    capitolo: Mapped[str | None] = mapped_column(String(100))
    sede_id: Mapped[str | None] = mapped_column(String(36))
    note: Mapped[str | None] = mapped_column(Text)
    nocobase_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
