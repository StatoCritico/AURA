"""Tabelle del collegamento al gestionale contabile (migrazione 0173, 23/12/2026), nel database di AURA."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.contabilita.modelli import IdLungo, Importo
from common.models import Base, nuovo_id

SOAP, CARTELLA = "soap", "cartella"
TIPI = {CARTELLA: "Cartella di file XML e p7m", SOAP: "Web service SOAP"}


class CollegamentoContabile(Base):
    """Configurazione, una riga per ente. I segreti sono cifrati (common/cifratura.py) e non escono mai dall'API."""

    __tablename__ = "contab_collegamento"
    __table_args__ = (UniqueConstraint("ente_id", name="uq_contab_collegamento"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    nome: Mapped[str | None] = mapped_column(String(100))  # nome del gestionale, per l'interfaccia
    tipo: Mapped[str] = mapped_column(String(10), default=CARTELLA)
    cartella: Mapped[str | None] = mapped_column(String(400))  # sottocartella dell'archivio
    url_wsdl: Mapped[str | None] = mapped_column(String(500))
    endpoint: Mapped[str | None] = mapped_column(String(500))  # vuoto = quello del WSDL, se è sullo stesso sito
    autenticazione: Mapped[str] = mapped_column(String(12), default="nessuna")
    utente: Mapped[str | None] = mapped_column(String(200))
    intestazione: Mapped[str | None] = mapped_column(String(60))
    segreto_cifrato: Mapped[str | None] = mapped_column(Text)
    mappatura: Mapped[dict | None] = mapped_column(JSON)
    struttura: Mapped[dict | None] = mapped_column(JSON)  # operazioni lette dal WSDL
    wsdl_letto_il: Mapped[datetime | None] = mapped_column(DateTime)
    attivo: Mapped[bool] = mapped_column(Boolean, default=False)
    intervallo_ore: Mapped[int | None] = mapped_column(SmallInteger)  # giro periodico; vuoto = solo a mano
    ora: Mapped[int | None] = mapped_column(SmallInteger)  # non prima di quest'ora
    automatico: Mapped[bool] = mapped_column(Boolean, default=False)  # il giro registra da sé; altrimenti conta soltanto
    ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(10))  # OK, PARZIALE, ERRORE
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text)
    ultimo_giro: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    aggiornato_da: Mapped[str | None] = mapped_column(String(150))


class Sincronizzazione(Base):
    """Registro delle sincronizzazioni: periodo, conteggi, errori."""

    __tablename__ = "contab_sincronizzazioni"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(10))  # soap, cartella
    origine: Mapped[str] = mapped_column(String(10), default="manuale")  # manuale, periodica
    contratto_id: Mapped[int | None] = mapped_column(IdLungo)
    dal: Mapped[date | None] = mapped_column(Date)
    al: Mapped[date | None] = mapped_column(Date)
    esito: Mapped[str] = mapped_column(String(10))  # OK, PARZIALE, ERRORE
    conteggi: Mapped[dict | None] = mapped_column(JSON)
    errori: Mapped[list | None] = mapped_column(JSON)
    avviata_il: Mapped[datetime] = mapped_column(DateTime)
    conclusa_il: Mapped[datetime | None] = mapped_column(DateTime)
    utente: Mapped[str | None] = mapped_column(String(150))  # username; vuoto = worker

