"""Tabelle della voce BIM (deploy/k8s/sql/0210_bim.sql). Stessa Base di common/models.py.

sede_id, padiglione_id e contratto_id sono id delle tabelle dei dati (common/dati_ente), senza chiave esterna."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (JSON, BigInteger, Boolean, Date, DateTime, Double, ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint, func, select)
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, TestoLungo, nuovo_id

INTERO = BigInteger().with_variant(Integer, "sqlite")

DISCIPLINE = ("architettonico", "strutturale", "impianti", "meccanico", "elettrico", "antincendio", "idrico", "coordinato", "altro")
FASI = ("stato_di_fatto", "progetto", "as_built")
IN_CODA, IN_CORSO, PRONTO, ERRORE = "in_coda", "in_corso", "pronto", "errore"
TIPI_VERIFICA = ("clash", "ids", "confronto", "dati")
STATI_ESITO = ("nuovo", "accettato", "risolto", "ignorato")
BOZZA, CHIUSO = "bozza", "chiuso"

IMPOSTAZIONI: dict[str, Any] = {
    "conversioni_parallele": 1,  # conversioni insieme per l'ente (il servizio ha comunque il suo limite)
    "dimensione_massima_mb": 2048,  # IFC, anche dopo l'estrazione da un .ifczip
    "ore_caricamenti": 24,  # un caricamento fermo da più ore si cancella
    "avviso_aggiornamenti": True,  # e-mail del lunedì sulle versioni nuove della libreria
    "chi_carica_approva": False,  # chi ha caricato una versione la può anche verificare e approvare (common/bim/flussi.py)
}


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


def _id() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=nuovo_id)


def _ente() -> Mapped[str]:
    return mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))


def _creato() -> Mapped[datetime]:
    return mapped_column(DateTime, default=adesso, server_default=func.now())


class BimModello(Base):
    __tablename__ = "bim_modelli"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    padiglione_id: Mapped[int | None] = mapped_column(INTERO)
    contratto_id: Mapped[int | None] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(255))
    disciplina: Mapped[str] = mapped_column(String(20), default="altro")
    fase: Mapped[str] = mapped_column(String(20), default="stato_di_fatto")
    note: Mapped[str | None] = mapped_column(Text)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class BimPosizione(Base):
    """Dove sta il modello nel «Contesto», deciso a mano (migrazione 0223): vince sulla georeferenziazione dell'IFC."""

    __tablename__ = "bim_posizioni"

    modello_id: Mapped[str] = mapped_column(ForeignKey("bim_modelli.id", ondelete="CASCADE"), primary_key=True)
    ente_id: Mapped[str] = _ente()
    x: Mapped[float] = mapped_column(Double)  # punto dell'IFC (metri) che sta a lat e lon: il centro del modello quando si salva
    y: Mapped[float] = mapped_column(Double)
    lat: Mapped[float] = mapped_column(Double)
    lon: Mapped[float] = mapped_column(Double)
    rotazione: Mapped[float] = mapped_column(Double)  # gradi dal nord, in senso orario, dell'asse Y dell'IFC
    quota: Mapped[float] = mapped_column(Double)  # quota Z dell'IFC che sta a terra
    aggiornato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class _Coda:
    """Colonne delle tabelle che sono anche code del worker (worker/src/bim.py)."""

    stato: Mapped[str] = mapped_column(String(20), default=IN_CODA)
    errore: Mapped[str | None] = mapped_column(Text)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    prossimo_il: Mapped[datetime | None] = mapped_column(DateTime)
    battito_il: Mapped[datetime | None] = mapped_column(DateTime)
    worker: Mapped[str | None] = mapped_column(String(255))


class BimVersione(_Coda, Base):
    __tablename__ = "bim_versioni"
    __table_args__ = (UniqueConstraint("modello_id", "numero", name="uq_bim_versioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    modello_id: Mapped[str] = mapped_column(ForeignKey("bim_modelli.id", ondelete="CASCADE"))
    numero: Mapped[int] = mapped_column(Integer)
    nome_file: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(INTERO)
    schema_ifc: Mapped[str | None] = mapped_column(String(30))
    statistiche: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    componenti: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    cartella: Mapped[str] = mapped_column(String(400))
    nota: Mapped[str | None] = mapped_column(Text)  # che cosa cambia, scritta da chi carica (0216)
    nota_da: Mapped[str | None] = mapped_column(String(255))
    nota_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    convertito_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimCaricamento(Base):
    __tablename__ = "bim_caricamenti"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(255))
    dimensione: Mapped[int] = mapped_column(INTERO)
    pezzo: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    stato: Mapped[str] = mapped_column(String(20), default="aperto")
    creato_da: Mapped[str] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    attivita_il: Mapped[datetime] = _creato()


class BimVista(Base):
    __tablename__ = "bim_viste"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(255))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    condivisa: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class BimRicerca(Base):
    __tablename__ = "bim_ricerche"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    titolo: Mapped[str] = mapped_column(String(255))
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    condivisa: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class BimSegnalazione(Base):
    __tablename__ = "bim_segnalazioni"
    __table_args__ = (UniqueConstraint("ente_id", "guid", name="uq_bim_segnalazioni_guid"),
                      UniqueConstraint("ente_id", "numero", name="uq_bim_segnalazioni_numero"))  # fmt: skip

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    guid: Mapped[str] = mapped_column(String(36))
    numero: Mapped[int] = mapped_column(Integer)
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    contratto_id: Mapped[int | None] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(500))
    descrizione: Mapped[str | None] = mapped_column(Text)
    tipo: Mapped[str] = mapped_column(String(100))
    stato: Mapped[str] = mapped_column(String(100))
    priorita: Mapped[str | None] = mapped_column(String(100))
    assegnato_a: Mapped[str | None] = mapped_column(String(255))  # il nome, anche di chi non è in AURA: quello che va nel BCF
    assegnato_id: Mapped[str | None] = mapped_column(String(36))  # l'utente di AURA, se è uno di loro (0216)
    tavola: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))  # {tavola_id, x, y}: segno su una tavola
    scadenza: Mapped[date | None] = mapped_column(Date)
    etichette: Mapped[list[Any] | None] = mapped_column(JSON)
    versioni: Mapped[list[Any] | None] = mapped_column(JSON)
    viste: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)  # JSON con le immagini: non negli elenchi
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    origine: Mapped[str] = mapped_column(String(20), default="utente")
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimCommento(Base):
    __tablename__ = "bim_commenti"
    __table_args__ = (UniqueConstraint("segnalazione_id", "guid", name="uq_bim_commenti"),)

    id: Mapped[str] = _id()
    segnalazione_id: Mapped[str] = mapped_column(ForeignKey("bim_segnalazioni.id", ondelete="CASCADE"))
    guid: Mapped[str] = mapped_column(String(36), default=nuovo_id)
    testo: Mapped[str] = mapped_column(Text)
    vista_guid: Mapped[str | None] = mapped_column(String(36))
    autore: Mapped[str] = mapped_column(String(255))
    data: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class BimVerifica(_Coda, Base):
    __tablename__ = "bim_verifiche"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    tipo: Mapped[str] = mapped_column(String(20))
    titolo: Mapped[str] = mapped_column(String(255))
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    versioni: Mapped[list[Any]] = mapped_column(JSON)
    parametri: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    riepilogo: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    esiti: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    finita_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimEsitoStato(Base):
    __tablename__ = "bim_esiti_stato"

    verifica_id: Mapped[str] = mapped_column(ForeignKey("bim_verifiche.id", ondelete="CASCADE"), primary_key=True)
    chiave: Mapped[str] = mapped_column(String(191), primary_key=True)
    stato: Mapped[str] = mapped_column(String(20), default="nuovo")
    nota: Mapped[str | None] = mapped_column(Text)
    segnalazione_id: Mapped[str | None] = mapped_column(String(36))
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class BimGiornale(Base):
    __tablename__ = "bim_giornale"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "progressivo", name="uq_bim_giornale_numero"),
                      UniqueConstraint("ente_id", "giorno", name="uq_bim_giornale_giorno"))  # fmt: skip

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(INTERO)
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    data: Mapped[date] = mapped_column(Date)
    progressivo: Mapped[int] = mapped_column(Integer)
    giorno: Mapped[str | None] = mapped_column(String(40))
    meteo: Mapped[str | None] = mapped_column(String(255))
    temperatura_min: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    temperatura_max: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    operai: Mapped[list[Any] | None] = mapped_column(JSON)
    mezzi: Mapped[list[Any] | None] = mapped_column(JSON)
    lavorazioni: Mapped[list[Any] | None] = mapped_column(JSON)
    forniture: Mapped[str | None] = mapped_column(Text)
    disposizioni: Mapped[str | None] = mapped_column(Text)
    osservazioni: Mapped[str | None] = mapped_column(Text)
    annotazioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    compilato_da: Mapped[str | None] = mapped_column(String(255))
    ruolo_compilatore: Mapped[str | None] = mapped_column(String(30))
    stato: Mapped[str] = mapped_column(String(20), default=BOZZA)
    chiuso_da: Mapped[str | None] = mapped_column(String(255))
    chiuso_il: Mapped[datetime | None] = mapped_column(DateTime)
    impronta: Mapped[str | None] = mapped_column(String(64))
    rettifica_di: Mapped[str | None] = mapped_column(String(36))
    motivo_rettifica: Mapped[str | None] = mapped_column(Text)
    dl_nome: Mapped[str | None] = mapped_column(String(255))
    dl_osservazioni: Mapped[str | None] = mapped_column(Text)
    dl_verificato_da: Mapped[str | None] = mapped_column(String(255))
    dl_verificato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimGiornaleAllegato(Base):
    __tablename__ = "bim_giornale_allegati"

    id: Mapped[str] = _id()
    giornale_id: Mapped[str] = mapped_column(ForeignKey("bim_giornale.id", ondelete="CASCADE"))
    nome: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(100))
    dimensione: Mapped[int] = mapped_column(INTERO)
    sha256: Mapped[str] = mapped_column(String(64))
    percorso: Mapped[str] = mapped_column(String(400))
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class BimImpostazioni(Base):
    __tablename__ = "bim_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


async def impostazioni_ente(sessione, ente_id: str) -> dict[str, Any]:
    """Impostazioni dell'ente completate con quelle predefinite."""
    riga = await sessione.get(BimImpostazioni, ente_id)
    salvate = (riga.dati if riga else None) or {}
    return {k: salvate.get(k, v) for k, v in IMPOSTAZIONI.items()}


async def copia_stati(sessione, verifica_id: str, precedente: BimVerifica, chiavi: set[str]) -> dict[str, int]:
    """Stato, nota e segnalazione degli esiti che c'erano già nella verifica precedente (con `esiti` caricati);
    restituisce quanti sono nuovi, confermati e spariti."""
    from common.bim import verifiche as V

    stati = {s.chiave: s for s in (await sessione.scalars(select(BimEsitoStato).where(BimEsitoStato.verifica_id == precedente.id))).all()}
    ancora, conti = V.riprendi_stati({e["chiave"]: stati.get(e["chiave"]) for e in V.decomprimi(precedente.esiti)}, chiavi)
    for c, s in ancora.items():
        sessione.add(BimEsitoStato(verifica_id=verifica_id, chiave=c, stato=s.stato, nota=s.nota, segnalazione_id=s.segnalazione_id,
                                   modificato_da=s.modificato_da))  # fmt: skip
    return conti
