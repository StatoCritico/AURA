"""Modelli ORM di Archivi, allineati a deploy/k8s/sql/0040_archivi_aggiornamenti.sql,
0041_censimento_mef.sql, 0066_server_mcp.sql e 0067_popola_banche_dati.sql. Usano la stessa Base di common/models.py (stesso metadata)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Double, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id


class TipoLavoroArchivi:
    AGGIORNAMENTO = "AGGIORNAMENTO"  # "Aggiorna ora" di una fonte (worker)
    MEF_SCARICA = "MEF_SCARICA"  # scaricamento del censimento dal sito del MEF (worker)
    MEF_CARICA = "MEF_CARICA"  # file del MEF caricato dall'utente (API, subito)
    MEF_SEDI = "MEF_SEDI"  # sedi popolate dal censimento (API, subito)
    MEF_CATASTO = "MEF_CATASTO"  # unità catastali popolate dal censimento (API, subito)
    POPOLA_SCARICA = "POPOLA_SCARICA"  # «Popola da banche dati»: scaricamento dalla fonte (worker)
    POPOLA_IMPORTA = "POPOLA_IMPORTA"  # «Popola da banche dati»: righe importate nelle tabelle dei dati (API, subito)


class TipoFonte:
    NORMATTIVA = "NORMATTIVA"


class FonteAggiornamento(Base):
    __tablename__ = "fonti_aggiornamento"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    codice: Mapped[str] = mapped_column(String(40), unique=True)
    nome: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(500))
    tipo: Mapped[str] = mapped_column(String(30))
    descrizione: Mapped[str | None] = mapped_column(Text)
    pianificazione: Mapped[str | None] = mapped_column(String(200))
    attiva: Mapped[bool] = mapped_column(Boolean, default=True)
    predefinita: Mapped[bool] = mapped_column(Boolean, default=False)
    ultimo_avvio: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(20))
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


def _adesso() -> datetime:
    """Valore predefinito lato applicazione: con MySQL (senza RETURNING) quello del server
    resterebbe da rileggere dopo il commit e la risposta dell'API fallirebbe."""
    return datetime.now().replace(microsecond=0)


class LavoroArchivi(Base):
    __tablename__ = "archivi_lavori"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str | None] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente_id: Mapped[str | None] = mapped_column(String(36))
    tipo: Mapped[str] = mapped_column(String(30))
    fonte_id: Mapped[str | None] = mapped_column(ForeignKey("fonti_aggiornamento.id", ondelete="SET NULL"))
    stato: Mapped[str] = mapped_column(String(20), default="IN_CODA")
    richiesta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    risultato: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    errore: Mapped[str | None] = mapped_column(Text)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    worker: Mapped[str | None] = mapped_column(String(100))
    avviato_il: Mapped[datetime | None] = mapped_column(DateTime)
    completato_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_adesso, server_default=func.now())


class MefImmobile(Base):
    __tablename__ = "mef_immobili"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    anno: Mapped[int] = mapped_column(Integer)
    id_bene: Mapped[str] = mapped_column(String(40))
    natura: Mapped[str | None] = mapped_column(String(20))
    amministrazione: Mapped[str | None] = mapped_column(String(300))
    amm_cf: Mapped[str | None] = mapped_column(String(16))
    comune: Mapped[str | None] = mapped_column(String(100))
    comune_cod: Mapped[str | None] = mapped_column(String(4))
    provincia: Mapped[str | None] = mapped_column(String(100))
    indirizzo: Mapped[str | None] = mapped_column(String(300))
    civico: Mapped[str | None] = mapped_column(String(30))
    lat: Mapped[float | None] = mapped_column(Double)
    lon: Mapped[float | None] = mapped_column(Double)
    geo_fonte: Mapped[str | None] = mapped_column(String(40))
    id_catastale: Mapped[str | None] = mapped_column(String(1000))
    tipologia: Mapped[str | None] = mapped_column(String(200))
    superficie_mq: Mapped[float | None] = mapped_column(Double)
    cubatura_mc: Mapped[float | None] = mapped_column(Double)
    id_compendio: Mapped[str | None] = mapped_column(String(40))
    compendio: Mapped[str | None] = mapped_column(String(300))
    titolo_proprieta: Mapped[str | None] = mapped_column(String(100))
    titolo_detenzione: Mapped[str | None] = mapped_column(String(100))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    importato_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    COLONNE = ("id_bene", "natura", "amministrazione", "amm_cf", "comune", "comune_cod", "provincia", "indirizzo",
               "civico", "lat", "lon", "geo_fonte", "id_catastale", "tipologia", "superficie_mq", "cubatura_mc",
               "id_compendio", "compendio", "titolo_proprieta", "titolo_detenzione")

    @classmethod
    def da_riga(cls, ente_id: str, anno: int, riga: dict[str, Any]) -> MefImmobile:
        def corto(v, n):
            return v[:n] if isinstance(v, str) else v

        lunghezze = {c.name: getattr(c.type, "length", None) for c in cls.__table__.columns}
        valori = {c: corto(riga.get(c) if riga.get(c) != "" else None, lunghezze.get(c)) for c in cls.COLONNE}
        valori["id_bene"] = str(riga.get("id_bene") or "")
        return cls(ente_id=ente_id, anno=anno, dati=riga, **valori)

    def come_riga(self) -> dict[str, Any]:
        return dict(self.dati or {})


class ServerMcp(Base):
    """Server MCP (Model Context Protocol) configurati in Archivi → Server MCP: comuni a tutta
    l'installazione, come le fonti di aggiornamento. Il segreto (chiave API) è cifrato con
    CHIAVE_CIFRATURA e non esce mai dall'API (0066_server_mcp.sql)."""

    __tablename__ = "server_mcp"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    codice: Mapped[str] = mapped_column(String(40), unique=True)
    nome: Mapped[str] = mapped_column(String(200))
    descrizione: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500))
    url_alternativo: Mapped[str | None] = mapped_column(String(500))  # es. servizio pubblico dell'autore
    intestazione: Mapped[str | None] = mapped_column(String(60))  # x-api-key, Authorization...
    segreto_cifrato: Mapped[str | None] = mapped_column(Text)
    attivo: Mapped[bool] = mapped_column(Boolean, default=False)
    predefinito: Mapped[bool] = mapped_column(Boolean, default=False)
    # AURA riservatezza (0083): esterno = i dati inviati escono dall'ente e passano dal controllo
    # delle uscite (common/riservatezza); predefinito per i server nuovi, interno per normattiva-mcp
    # nel suo contenitore
    esterno: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    sorgente: Mapped[str | None] = mapped_column(String(300))  # repository
    licenza: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(Text)
    ultima_prova: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(20))  # OK, ERRORE
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text)
    strumenti: Mapped[list[Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DatoPopola(Base):
    """Righe scaricate da una banca dati esterna per «Popola da banche dati» (common/archivi/popola.py):
    tabella di appoggio, come mef_immobili per il censimento MEF. Ogni scaricamento della stessa
    tipologia sostituisce le righe dell'ente; da qui l'anteprima confronta con le tabelle dei dati."""

    __tablename__ = "popola_dati"
    __table_args__ = (UniqueConstraint("ente_id", "tipologia", "chiave", name="uq_popola_dati_chiave"),)

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    tipologia: Mapped[str] = mapped_column(String(20))  # COMUNI, CATASTO, CONTRATTI, OPERATORI
    chiave: Mapped[str] = mapped_column(String(120))  # chiave naturale normalizzata
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    fonte: Mapped[str | None] = mapped_column(String(500))
    lavoro_id: Mapped[str | None] = mapped_column(String(36))
    scaricato_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
