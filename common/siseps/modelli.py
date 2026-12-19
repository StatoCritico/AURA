"""Tabelle della copia locale di SISEPS (deploy/k8s/sql/0117_siseps.sql). Stessa Base (e stesso metadata)
di common/models.py.

- siseps_impostazioni  per ente: azienda di ReportER (nome e codice), anni da tenere, stato del controllo
                       notturno per fonte (impronta, data di aggiornamento pubblicata, esito), richiesta
                       «Aggiorna ora»;
- siseps_versioni      storico dei controlli e degli scaricamenti (uno per fonte e giro);
- siseps_strutture     presidi e stabilimenti dell'azienda, con l'anagrafe «Ospedali» (indirizzo, comune,
                       distretto, pubblico o privato);
- siseps_abbinamenti   stabilimento (o presidio) → sedi di AURA: proposti da AURA, confermati o scritti
                       dall'utente; la sede è copiata (codice e denominazione) perché le sedi stanno nelle
                       tabelle ex NocoBase, che il server MCP non legge;
- siseps_posti_letto   posti letto per anno, stabilimento e disciplina, per regime di ricovero;
- siseps_degenze       giornate di degenza (accessi in day hospital) e dimessi per anno, stabilimento e
                       disciplina.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

ID = BigInteger().with_variant(Integer, "sqlite")

# fonti (colonna `fonte` di siseps_versioni e chiavi di siseps_impostazioni.stato)
POSTI_LETTO = "posti_letto"  # Anagrafe strutture: posti letto per bilancio annuale
DEGENZE = "degenze"  # banca dati SDO: giornate (e accessi in DH) e dimessi
OSPEDALI = "ospedali"  # anagrafe «Ospedali»: indirizzo, comune, distretto, pubblico o privato
FONTI = (POSTI_LETTO, DEGENZE, OSPEDALI)

# livelli delle strutture
PRESIDIO = "presidio"
STABILIMENTO = "stabilimento"

# esiti dei controlli
INVARIATO = "INVARIATO"
SCARICATO = "SCARICATO"
ERRORE = "ERRORE"

# origine degli abbinamenti
PROPOSTA = "proposta"
MANUALE = "manuale"


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


class SisepsImpostazioni(Base):
    __tablename__ = "siseps_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    azienda: Mapped[str | None] = mapped_column(String(100))  # nome in ReportER (es. PARMA)
    azienda_codice: Mapped[str | None] = mapped_column(String(10))  # codice dell'anagrafe Ospedali
    anni: Mapped[int] = mapped_column(Integer, default=5)
    # {fonte: {impronta, data_aggiornamento, verificato_il, variato_il, scaricato_il, esito, messaggio, anni}}
    stato: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    richiesto_il: Mapped[datetime | None] = mapped_column(DateTime)  # «Aggiorna ora» (scaricamento completo)
    in_corso_dal: Mapped[datetime | None] = mapped_column(DateTime)
    ultima_verifica: Mapped[datetime | None] = mapped_column(DateTime)
    ultima_variazione: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_scaricamento: Mapped[datetime | None] = mapped_column(DateTime)
    esito: Mapped[str | None] = mapped_column(String(20))
    messaggio: Mapped[str | None] = mapped_column(Text)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class SisepsVersione(Base):
    __tablename__ = "siseps_versioni"

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    fonte: Mapped[str] = mapped_column(String(30))
    controllato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    esito: Mapped[str] = mapped_column(String(20))  # INVARIATO, SCARICATO, ERRORE
    motivo: Mapped[str | None] = mapped_column(String(30))  # primo, variato, settimanale, richiesto, strutture
    data_aggiornamento: Mapped[str | None] = mapped_column(String(20))  # «Ultimo aggiornamento» di ReportER
    impronta: Mapped[str | None] = mapped_column(String(64))
    anni: Mapped[str | None] = mapped_column(String(200))
    righe: Mapped[int | None] = mapped_column(Integer)
    richieste: Mapped[int | None] = mapped_column(Integer)
    durata_ms: Mapped[int | None] = mapped_column(Integer)
    messaggio: Mapped[str | None] = mapped_column(Text)


class SisepsStruttura(Base):
    __tablename__ = "siseps_strutture"
    __table_args__ = (UniqueConstraint("ente_id", "livello", "nome", name="uq_siseps_strutture"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    livello: Mapped[str] = mapped_column(String(20))  # presidio, stabilimento
    nome: Mapped[str] = mapped_column(String(200))
    presidio: Mapped[str | None] = mapped_column(String(200))  # degli stabilimenti
    tipo: Mapped[str | None] = mapped_column(String(200))  # «Ospedale a gestione diretta / presidio USL (pubblico)»
    pubblica: Mapped[bool | None] = mapped_column(Boolean)
    indirizzo: Mapped[str | None] = mapped_column(String(255))
    cap: Mapped[str | None] = mapped_column(String(5))
    comune: Mapped[str | None] = mapped_column(String(100))
    provincia: Mapped[str | None] = mapped_column(String(2))
    distretto_codice: Mapped[str | None] = mapped_column(String(10))
    distretto: Mapped[str | None] = mapped_column(String(100))
    telefono: Mapped[str | None] = mapped_column(String(40))
    attiva: Mapped[bool] = mapped_column(Boolean, default=True)  # presente nell'ultimo scaricamento
    rivista: Mapped[bool] = mapped_column(Boolean, default=False)  # abbinamenti rivisti: niente più proposte
    prima_vista: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    ultima_vista: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class SisepsAbbinamento(Base):
    __tablename__ = "siseps_abbinamenti"
    __table_args__ = (UniqueConstraint("struttura_id", "sede_id", name="uq_siseps_abbinamenti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    struttura_id: Mapped[str] = mapped_column(ForeignKey("siseps_strutture.id", ondelete="CASCADE"))
    sede_id: Mapped[int] = mapped_column(ID)
    sede_codice: Mapped[str | None] = mapped_column(String(10))
    sede_denominazione: Mapped[str | None] = mapped_column(String(200))
    sede_comune: Mapped[str | None] = mapped_column(String(100))
    origine: Mapped[str] = mapped_column(String(20), default=MANUALE)  # proposta, manuale
    confermato: Mapped[bool] = mapped_column(Boolean, default=False)
    punteggio: Mapped[float | None] = mapped_column(Float)
    motivo: Mapped[str | None] = mapped_column(String(300))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


class SisepsPostiLetto(Base):
    __tablename__ = "siseps_posti_letto"
    __table_args__ = (UniqueConstraint("ente_id", "anno", "presidio", "stabilimento", "disciplina_codice",
                                       name="uq_siseps_posti_letto"),)  # fmt: skip

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    anno: Mapped[int] = mapped_column(SmallInteger)
    data_rilevazione: Mapped[str | None] = mapped_column(String(10))  # 31/12/2025, 30/11/2026 (anno in corso)
    presidio: Mapped[str] = mapped_column(String(200))
    stabilimento: Mapped[str] = mapped_column(String(200))
    disciplina_codice: Mapped[str] = mapped_column(String(5))
    disciplina: Mapped[str | None] = mapped_column(String(100))
    day_hospital: Mapped[int] = mapped_column(Integer, default=0)
    ordinario: Mapped[int] = mapped_column(Integer, default=0)
    day_surgery: Mapped[int] = mapped_column(Integer, default=0)
    totale: Mapped[int] = mapped_column(Integer, default=0)
    versione_id: Mapped[int | None] = mapped_column(ID)


class SisepsDegenza(Base):
    __tablename__ = "siseps_degenze"
    __table_args__ = (UniqueConstraint("ente_id", "anno", "presidio", "stabilimento", "disciplina_codice",
                                       name="uq_siseps_degenze"),)  # fmt: skip

    id: Mapped[int] = mapped_column(ID, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    anno: Mapped[int] = mapped_column(SmallInteger)
    provvisorio: Mapped[bool] = mapped_column(Boolean, default=False)
    presidio: Mapped[str] = mapped_column(String(200))
    stabilimento: Mapped[str] = mapped_column(String(200))
    disciplina_codice: Mapped[str] = mapped_column(String(5))
    disciplina: Mapped[str | None] = mapped_column(String(100))
    giornate_ordinario: Mapped[int] = mapped_column(Integer, default=0)
    accessi_dh: Mapped[int] = mapped_column(Integer, default=0)  # giornate-accessi in day hospital
    dimessi_ordinario: Mapped[int] = mapped_column(Integer, default=0)
    dimessi_dh: Mapped[int] = mapped_column(Integer, default=0)
    versione_id: Mapped[int | None] = mapped_column(ID)


async def impostazioni(db, ente_id: str, crea: bool = False) -> SisepsImpostazioni | None:
    """Impostazioni dell'ente (con [crea] la riga nasce se manca, senza commit)."""
    riga = await db.get(SisepsImpostazioni, ente_id)
    if riga is None and crea:
        riga = SisepsImpostazioni(ente_id=ente_id, attivo=True, anni=5, stato={})
        db.add(riga)
    return riga
