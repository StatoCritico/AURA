"""Tabelle della corrispondenza e del collegamento al protocollo (deploy/k8s/sql/0153_procedimento.sql).

- protocollo_impostazioni   per ente: indirizzo e accesso al web service del protocollo, stato dell'ultimo giro;
- protocollo_registrazioni  registrazioni lette dal protocollo (metadati, mai il contenuto degli allegati);
- corrispondenza            uno scambio di un contratto per riga;
- corrispondenza_documenti  file esaminati, con l'analisi e lo scambio a cui appartengono (NULL: non è corrispondenza).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

ID = BigInteger().with_variant(Integer, "sqlite")

# esito dell'incrocio con il protocollo
TROVATO, NON_TROVATO, DIVERSO, ERRORE = "TROVATO", "NON_TROVATO", "DIVERSO", "ERRORE"
# campi che l'utente può correggere: la correzione resta anche quando il documento si rilegge
CORREGGIBILI = ("verso", "data", "oggetto", "corrispondente", "numero", "anno")


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class ProtocolloImpostazioni(Base):
    __tablename__ = "protocollo_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    attivo: Mapped[bool] = mapped_column(Boolean, default=False)
    url: Mapped[str | None] = mapped_column(String(500))
    utente: Mapped[str | None] = mapped_column(String(100))
    ruolo: Mapped[str | None] = mapped_column(String(100))
    codice_amministrazione: Mapped[str | None] = mapped_column(String(100))
    codice_aoo: Mapped[str | None] = mapped_column(String(100))
    segreto_cifrato: Mapped[str | None] = mapped_column(Text)  # CID, può contenere una password
    operazioni: Mapped[dict[str, str] | None] = mapped_column(JSON)  # dal WSDL, all'ultima prova
    provato_il: Mapped[datetime | None] = mapped_column(DateTime)
    richiesto_il: Mapped[datetime | None] = mapped_column(DateTime)  # «Aggiorna ora»
    in_corso_dal: Mapped[datetime | None] = mapped_column(DateTime)
    operatori_il: Mapped[date | None] = mapped_column(Date)  # ultima ricerca per operatore
    ultimo_giro: Mapped[datetime | None] = mapped_column(DateTime)
    messaggio: Mapped[str | None] = mapped_column(Text)
    errore: Mapped[bool] = mapped_column(Boolean, default=False)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class ProtocolloRegistrazione(Base):
    __tablename__ = "protocollo_registrazioni"
    __table_args__ = (UniqueConstraint("ente_id", "anno", "numero", name="uq_protocollo_registrazioni"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    anno: Mapped[int] = mapped_column(SmallInteger)
    numero: Mapped[int] = mapped_column(Integer)
    id_documento: Mapped[int | None] = mapped_column(BigInteger)
    data: Mapped[datetime | None] = mapped_column(DateTime)
    verso: Mapped[str | None] = mapped_column(String(1))
    oggetto: Mapped[str | None] = mapped_column(Text)
    corrispondenti: Mapped[list[str] | None] = mapped_column(JSON)
    classifica: Mapped[str | None] = mapped_column(String(255))
    riservato: Mapped[bool] = mapped_column(Boolean, default=False)
    allegati: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)  # id, nome, tipo
    completa: Mapped[bool] = mapped_column(Boolean, default=True)
    operatore_id: Mapped[int | None] = mapped_column(Integer)  # trovata con la ricerca per operatore
    letto_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class Corrispondenza(Base):
    __tablename__ = "corrispondenza"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "chiave", name="uq_corrispondenza"),)

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(String(36))
    chiave: Mapped[str] = mapped_column(String(80))
    verso: Mapped[str | None] = mapped_column(String(1))  # E ingresso, U uscita, I interna, NULL da verificare
    data: Mapped[date | None] = mapped_column(Date)  # primo giorno del periodo se la precisione non è il giorno
    precisione: Mapped[str] = mapped_column(String(10), default="giorno")
    fonte_data: Mapped[str | None] = mapped_column(String(12))  # protocollo, email, nome, testo, file, utente
    numero: Mapped[int | None] = mapped_column(Integer)
    anno: Mapped[int | None] = mapped_column(SmallInteger)
    oggetto: Mapped[str | None] = mapped_column(Text)
    corrispondente: Mapped[str | None] = mapped_column(String(300))
    citati: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    email: Mapped[bool] = mapped_column(Boolean, default=False)
    da_verificare: Mapped[bool] = mapped_column(Boolean, default=False)
    registrazione_id: Mapped[int | None] = mapped_column(ForeignKey("protocollo_registrazioni.id", ondelete="SET NULL"))
    esito_protocollo: Mapped[str | None] = mapped_column(String(12))
    controllato_il: Mapped[datetime | None] = mapped_column(DateTime)
    collegata: Mapped[bool] = mapped_column(Boolean, default=False)  # aggiunta dal protocollo: resta anche senza file
    esclusa: Mapped[bool] = mapped_column(Boolean, default=False)  # «non è corrispondenza»
    manuale: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # correzioni dell'utente
    nota: Mapped[str | None] = mapped_column(String(1000))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class CorrispondenzaDocumento(Base):
    __tablename__ = "corrispondenza_documenti"

    documento_id: Mapped[str] = mapped_column(String(36), primary_key=True)  # testi_documenti.id
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[str] = mapped_column(String(36))
    corrispondenza_id: Mapped[int | None] = mapped_column(ForeignKey("corrispondenza.id", ondelete="SET NULL"))
    percorso: Mapped[str] = mapped_column(String(1024))  # relativo alla radice CONTRATTI
    nome: Mapped[str] = mapped_column(String(255))
    fase: Mapped[str | None] = mapped_column(String(200))
    formato: Mapped[str | None] = mapped_column(String(20))
    versione: Mapped[str] = mapped_column(String(80))  # data, dimensione e stato del testo, regole: se cambia si rilegge
    analisi: Mapped[dict[str, Any] | None] = mapped_column(JSON)


async def impostazioni(db, ente_id: str, crea: bool = False) -> ProtocolloImpostazioni | None:
    riga = await db.get(ProtocolloImpostazioni, ente_id)
    if riga is None and crea:
        riga = ProtocolloImpostazioni(ente_id=ente_id, attivo=False, errore=False)
        db.add(riga)
    return riga
