"""Registro delle modifiche del contratto (deploy/k8s/sql/0244_esecuzione_varianti.sql). Computi, nuovi prezzi, quadro economico e atti
restano nelle loro tabelle: qui c'è solo il riferimento."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

ID = BigInteger().with_variant(Integer, "sqlite")


class Variante(Base):
    """Una modifica del contratto: tipo, stato, importi NETTI (dopo il ribasso, IVA esclusa), giorni, date e collegamenti."""

    __tablename__ = "esec_varianti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(ID, index=True)
    numero: Mapped[int] = mapped_column(SmallInteger)
    tipo: Mapped[str] = mapped_column(String(20))  # common/esecuzione/varianti.TIPI
    titolo: Mapped[str] = mapped_column(String(255))
    motivo: Mapped[str | None] = mapped_column(Text)
    stato: Mapped[str] = mapped_column(String(15), default="istruttoria")
    in_piu: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    in_meno: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))  # positivo
    ribasso: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))  # con cui dal raffronto si passa agli importi netti
    giorni: Mapped[int | None] = mapped_column(SmallInteger)  # in più (o in meno) sul termine: AURA non cambia i termini da sola
    prevista_in_gara: Mapped[bool | None] = mapped_column(Boolean)  # clausola, opzione o quinto nei documenti di gara
    errore_progetto: Mapped[bool] = mapped_column(Boolean, default=False)
    data_proposta: Mapped[date | None] = mapped_column(Date)
    data_approvazione: Mapped[date | None] = mapped_column(Date)
    data_sottoscrizione: Mapped[date | None] = mapped_column(Date)
    data_pubblicazione: Mapped[date | None] = mapped_column(Date)  # avviso della modifica
    data_anac: Mapped[date | None] = mapped_column(Date)  # comunicazione
    data_anac_documenti: Mapped[date | None] = mapped_column(Date)  # documenti delle varianti oltre il 10% sopra soglia
    prima_tipo: Mapped[str | None] = mapped_column(String(10))  # file (contab_file) o bozza (contab_bozze)
    prima_id: Mapped[str | None] = mapped_column(String(36))
    dopo_tipo: Mapped[str | None] = mapped_column(String(10))
    dopo_id: Mapped[str | None] = mapped_column(String(36))
    quadro_id: Mapped[str | None] = mapped_column(String(36))  # quadri_economici.id
    atti: Mapped[list | None] = mapped_column(JSON)  # [{"tipo": "atto", "id"} | {"tipo": "file", "percorso"}]
    nuovi_prezzi: Mapped[list | None] = mapped_column(JSON)  # [{"voce_id", "codice"}] di prezzari_voci
    note: Mapped[str | None] = mapped_column(Text)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    creato_da: Mapped[str | None] = mapped_column(String(150))
    modificato_da: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
