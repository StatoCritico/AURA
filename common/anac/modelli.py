"""Tabelle della copia locale dei dati ANAC (deploy/k8s/sql/0135_anac.sql). Stessa Base di common/models.py.

- anac_impostazioni  per ente: codice fiscale della stazione appaltante, primo anno, richiesta «Aggiorna ora»,
                     avanzamento ed esito dell'ultimo giro;
- anac_file          file di ANAC già letti (data di modifica e dimensione): un giro interrotto riprende da qui;
- anac_cig           un CIG o SmartCIG dell'ente per riga;
- anac_schede        dati collegati al CIG (aggiudicazione, aggiudicatari, CUP, avvio, SAL, fine, varianti...).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String,
                        Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

ID = BigInteger().with_variant(Integer, "sqlite")

COMPLETATO, PARZIALE, ERRORE = "COMPLETATO", "PARZIALE", "ERRORE"

# tipi di scheda (= dataset di ANAC con un CIG per riga) e campi che ne identificano una riga: gli
# aggiornamenti mensili ripetono le righe già pubblicate, con i dati nuovi
TIPI_SCHEDA: dict[str, tuple[str, ...]] = {
    "aggiudicazioni": ("id_aggiudicazione",),
    "aggiudicatari": ("id_aggiudicazione", "codice_fiscale", "denominazione", "ruolo"),
    "partecipanti": ("codice_fiscale", "denominazione", "ruolo"),
    "cup": ("cup",),
    "avvio-contratto": ("id_aggiudicazione",),
    "stati-avanzamento": ("id_aggiudicazione", "progressivo_sal"),
    "sospensioni": ("id_aggiudicazione", "data_sospensione"),
    "varianti": ("id_variante", "cod_motivo_variante"),
    "subappalti": ("id_subappalto", "codice_fiscale"),
    "fine-contratto": ("id_aggiudicazione",),
    "collaudo": ("id_aggiudicazione",),
    "quadro-economico": ("id_aggiudicazione", "dettaglio_evento", "descrizione_evento"),
    "fonti-finanziamento": ("id_aggiudicazione",),
    "categorie-opera": ("id_categoria", "cod_tipo_categoria"),
    "pubblicazioni": (),
}


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class AnacImpostazioni(Base):
    __tablename__ = "anac_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    codice_fiscale: Mapped[str | None] = mapped_column(String(16))
    dal_anno: Mapped[int] = mapped_column(SmallInteger, default=2019)
    richiesto_il: Mapped[datetime | None] = mapped_column(DateTime)
    in_corso_dal: Mapped[datetime | None] = mapped_column(DateTime)
    avanzamento: Mapped[str | None] = mapped_column(String(300))
    ultima_verifica: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_scaricamento: Mapped[datetime | None] = mapped_column(DateTime)
    esito: Mapped[str | None] = mapped_column(String(20))
    messaggio: Mapped[str | None] = mapped_column(Text)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class AnacFile(Base):
    __tablename__ = "anac_file"
    __table_args__ = (UniqueConstraint("ente_id", "nome", name="uq_anac_file"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(100))
    dataset: Mapped[str] = mapped_column(String(40))
    data_fonte: Mapped[date | None] = mapped_column(Date)  # Last-Modified
    byte: Mapped[int | None] = mapped_column(BigInteger)
    righe: Mapped[int] = mapped_column(Integer, default=0)  # righe dell'ente trovate
    letto_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class AnacCig(Base):
    __tablename__ = "anac_cig"
    __table_args__ = (UniqueConstraint("ente_id", "cig", name="uq_anac_cig"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    cig: Mapped[str] = mapped_column(String(10))
    smartcig: Mapped[bool] = mapped_column(Boolean, default=False)  # da `smartcig`: solo anagrafica
    anno: Mapped[int | None] = mapped_column(SmallInteger)
    data_pubblicazione: Mapped[date | None] = mapped_column(Date)
    oggetto: Mapped[str | None] = mapped_column(Text)
    oggetto_gara: Mapped[str | None] = mapped_column(Text)
    natura: Mapped[str | None] = mapped_column(String(30))  # LAVORI, SERVIZI, FORNITURE
    importo: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))  # importo del lotto
    importo_sicurezza: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    procedura: Mapped[str | None] = mapped_column(String(200))
    stato: Mapped[str | None] = mapped_column(String(60))
    esito: Mapped[str | None] = mapped_column(String(100))
    centro_costo: Mapped[str | None] = mapped_column(String(255))
    numero_gara: Mapped[str | None] = mapped_column(String(40))
    cig_accordo_quadro: Mapped[str | None] = mapped_column(String(10))
    cpv: Mapped[str | None] = mapped_column(String(12))  # prevalente
    cui: Mapped[str | None] = mapped_column(String(40))
    pnrr: Mapped[bool | None] = mapped_column(Boolean)
    dati: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # altri campi pubblicati, tutti i CPV
    data_fonte: Mapped[date | None] = mapped_column(Date)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class AnacScheda(Base):
    __tablename__ = "anac_schede"
    __table_args__ = (UniqueConstraint("ente_id", "cig", "tipo", "chiave", name="uq_anac_schede"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    cig: Mapped[str] = mapped_column(String(10))
    tipo: Mapped[str] = mapped_column(String(30))
    chiave: Mapped[str] = mapped_column(String(40))  # impronta dei campi che identificano la riga
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    data_fonte: Mapped[date | None] = mapped_column(Date)


async def impostazioni(db, ente_id: str, crea: bool = False) -> AnacImpostazioni | None:
    riga = await db.get(AnacImpostazioni, ente_id)
    if riga is None and crea:
        riga = AnacImpostazioni(ente_id=ente_id, attivo=True, dal_anno=2019)
        db.add(riga)
    return riga
