"""Tabelle di Materiali e CAM e documenti dell'esecuzione (deploy/k8s/sql/0246_esecuzione_materiali.sql)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

IdLungo = BigInteger().with_variant(Integer(), "sqlite")


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class Comune:
    """`versione` cresce a ogni salvataggio: due persone non si sovrascrivono. Le righe tolte si segnano con `eliminato_il`."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)  # contratti.id
    versione: Mapped[int] = mapped_column(Integer, default=1)
    creato_da: Mapped[str | None] = mapped_column(String(150))
    modificato_da: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


def _ente():
    return mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))


class Materiale(Comune, Base):
    """Un materiale o componente proposto dall'impresa e la decisione della direzione dei lavori."""

    __tablename__ = "esec_materiali"

    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(255))
    fornitore: Mapped[str | None] = mapped_column(String(200))
    marca_modello: Mapped[str | None] = mapped_column(String(255))
    voce_codice: Mapped[str | None] = mapped_column(String(80))  # voce di computo, copiata al momento della scelta
    voce_descrizione: Mapped[str | None] = mapped_column(String(500))
    voce_fonte: Mapped[dict | None] = mapped_column(JSON)  # {"tipo": "bozza"|"file", "id", "numero", "titolo"}
    richiesta_il: Mapped[date | None] = mapped_column(Date)
    esito: Mapped[str] = mapped_column(String(25), default="in_esame")
    motivo: Mapped[str | None] = mapped_column(String(2000))  # del rifiuto, o le prescrizioni
    deciso_da: Mapped[str | None] = mapped_column(String(150))
    deciso_il: Mapped[date | None] = mapped_column(Date)
    documenti_richiesti: Mapped[list | None] = mapped_column(JSON)
    posa_dove: Mapped[str | None] = mapped_column(String(500))
    posa_il: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class CamContratto(Comune, Base):
    """L'edizione dei CAM che vale per il contratto."""

    __tablename__ = "esec_cam_contratti"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_esec_cam_contratti"),)

    ente_id: Mapped[str] = _ente()
    edizione: Mapped[str] = mapped_column(String(20))
    motivo: Mapped[str | None] = mapped_column(String(500))


class CamVerifica(Comune, Base):
    """Che cosa l'ufficio ha scritto su un criterio di un'edizione. Cambiando edizione le risposte della vecchia restano."""

    __tablename__ = "esec_cam_verifiche"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "edizione", "criterio", name="uq_esec_cam_verifiche"),)

    ente_id: Mapped[str] = _ente()
    edizione: Mapped[str] = mapped_column(String(20))
    criterio: Mapped[str] = mapped_column(String(20))
    applicabile: Mapped[bool | None] = mapped_column(Boolean)
    motivo: Mapped[str | None] = mapped_column(String(1000))
    verificato: Mapped[bool] = mapped_column(Boolean, default=False)
    verificato_il: Mapped[date | None] = mapped_column(Date)
    verificato_da: Mapped[str | None] = mapped_column(String(150))
    prova: Mapped[str | None] = mapped_column(String(1000))
    prova_documento_id: Mapped[str | None] = mapped_column(String(36))  # esec_documentazione.id


class Documento(Comune, Base):
    """Documento di un materiale, di un criterio CAM, di un'impresa o del cantiere. Il file sta nella cartella del contratto."""

    __tablename__ = "esec_documentazione"

    ente_id: Mapped[str] = _ente()
    ambito: Mapped[str] = mapped_column(String(12))  # materiale, cam, impresa, cantiere
    oggetto_id: Mapped[str | None] = mapped_column(String(36), index=True)  # materiale, criterio (codice) o impresa; vuoto: cantiere
    tipo: Mapped[str] = mapped_column(String(20))
    nome: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str | None] = mapped_column(String(600))  # dentro la cartella del contratto; vuoto: registrato senza file
    sha256: Mapped[str | None] = mapped_column(String(64))
    dimensione: Mapped[int | None] = mapped_column(IdLungo)
    numero: Mapped[str | None] = mapped_column(String(60))
    data: Mapped[date | None] = mapped_column(Date)
    scadenza: Mapped[date | None] = mapped_column(Date)
    esito: Mapped[str | None] = mapped_column(String(20))  # POS: idoneo, da_integrare
    esito_il: Mapped[date | None] = mapped_column(Date)
    esito_da: Mapped[str | None] = mapped_column(String(150))
    testo: Mapped[str | None] = mapped_column(Text)  # verbale scritto in AURA
    note: Mapped[str | None] = mapped_column(String(1000))
