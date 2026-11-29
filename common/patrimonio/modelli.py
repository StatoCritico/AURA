"""Modelli ORM del Patrimonio (migrazioni deploy/k8s/sql/0030_patrimonio.sql e
0031_catasto_visure.sql). Devono restare allineati a quei file.

Ogni colonna porta in `info` i dati che servono alla vista tabellare generica (tabelle.py):
  etichetta    titolo della colonna nella griglia e nella scheda singola;
  tipo         solo dove il tipo SQL non basta: "scelta" (con `opzioni`), "rif" (chiave esterna
               mostrata con il nome dell'oggetto, `rif` = tabella), "testo_lungo";
  sola_lettura la griglia non la fa modificare (date di sistema, fonte, id...);
  nascosta     non compare (ente_id).
Lo schema è ispirato al censimento MEF «Patrimonio della PA» (EuGEnio, fase 7) e resta
tollerante: le colonne dell'export NocoBase che non hanno un posto vanno in `extra` (JSON).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

TIPOLOGIE_SEDE = ("immobile", "terreno", "reddito")
TIPOLOGIE_ETICHETTE = {"immobile": "Immobile", "terreno": "Terreno", "reddito": "Immobile da reddito"}
TIPI_CATASTO = ("F", "T")  # Fabbricati, Terreni
STATI_VISURA = ("da_scaricare", "in_coda", "scaricata", "allineata", "errore")
TIPI_VISURA = ("attuale", "storica")


def _i(etichetta: str, **altro: Any) -> dict[str, Any]:
    return {"etichetta": etichetta, **altro}


_ENTE = {"nascosta": True}
_SISTEMA = {"sola_lettura": True}


class _Comuni:
    """Colonne comuni a tutte le tabelle: id intero (come NocoBase), ente, id NocoBase
    d'origine, note, colonne in più dell'import e date di sistema."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, info=_i("ID", **_SISTEMA))
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), info=_ENTE)
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note", tipo="testo_lungo"))
    nocobase_id: Mapped[str | None] = mapped_column(String(64), info=_i("ID NocoBase", **_SISTEMA))
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON, info=_i("Altri dati (import)", **_SISTEMA))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, server_default=func.now(), info=_i("Creato il", **_SISTEMA)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, server_default=func.now(), onupdate=datetime.now,
        info=_i("Modificato il", **_SISTEMA),
    )


class Ambito(_Comuni, Base):
    """Ambito territoriale dell'AUSL (Ravenna, Forlì, Cesena, Rimini...)."""

    __tablename__ = "ambiti"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_ambiti_codice"),)

    codice: Mapped[str | None] = mapped_column(String(30), info=_i("Codice"))
    nome: Mapped[str] = mapped_column(String(150), info=_i("Nome"))
    descrizione: Mapped[str | None] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo"))
    responsabile: Mapped[str | None] = mapped_column(String(150), info=_i("Responsabile"))


class Comune(_Comuni, Base):
    """Comune in cui l'AUSL ha sedi; il codice catastale (Belfiore) e la provincia servono
    alle visure (visura-api chiede provincia e comune per nome)."""

    __tablename__ = "comuni"
    __table_args__ = (UniqueConstraint("ente_id", "codice_istat", name="uq_comuni_istat"),)

    ambito_id: Mapped[int | None] = mapped_column(
        ForeignKey("ambiti.id", ondelete="SET NULL"), info=_i("Ambito", tipo="rif", rif="ambiti")
    )
    nome: Mapped[str] = mapped_column(String(150), info=_i("Nome"))
    codice_istat: Mapped[str | None] = mapped_column(String(6), info=_i("Codice ISTAT"))
    codice_catastale: Mapped[str | None] = mapped_column(String(4), info=_i("Codice catastale (Belfiore)"))
    provincia: Mapped[str | None] = mapped_column(String(2), info=_i("Sigla provincia"))
    provincia_nome: Mapped[str | None] = mapped_column(String(100), info=_i("Provincia"))
    cap: Mapped[str | None] = mapped_column(String(5), info=_i("CAP"))
    lat: Mapped[float | None] = mapped_column(Double, info=_i("Latitudine"))
    lon: Mapped[float | None] = mapped_column(Double, info=_i("Longitudine"))


class Sede(_Comuni, Base):
    """Sede (immobile, terreno o immobile da reddito), con i campi principali del censimento
    MEF. Una sede può essere divisa in padiglioni (ha_padiglioni) e ha le sue unità catastali."""

    __tablename__ = "sedi"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_sedi_codice"),)

    codice: Mapped[str | None] = mapped_column(String(30), info=_i("Codice"))
    denominazione: Mapped[str] = mapped_column(String(255), info=_i("Denominazione"))
    tipologia: Mapped[str] = mapped_column(
        String(20), default="immobile",
        info=_i("Tipologia", tipo="scelta", opzioni=list(TIPOLOGIE_SEDE)),
    )  # fmt: skip
    dismesso: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Dismesso"))
    ha_padiglioni: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Diviso in padiglioni"))
    ambito_id: Mapped[int | None] = mapped_column(
        ForeignKey("ambiti.id", ondelete="SET NULL"), info=_i("Ambito", tipo="rif", rif="ambiti")
    )
    comune_id: Mapped[int | None] = mapped_column(
        ForeignKey("comuni.id", ondelete="SET NULL"), info=_i("Comune", tipo="rif", rif="comuni")
    )
    indirizzo: Mapped[str | None] = mapped_column(String(255), info=_i("Indirizzo"))
    civico: Mapped[str | None] = mapped_column(String(20), info=_i("Civico"))
    cap: Mapped[str | None] = mapped_column(String(5), info=_i("CAP"))
    lat: Mapped[float | None] = mapped_column(Double, info=_i("Latitudine"))
    lon: Mapped[float | None] = mapped_column(Double, info=_i("Longitudine"))
    destinazione_uso: Mapped[str | None] = mapped_column(String(150), info=_i("Destinazione d'uso"))
    utilizzo: Mapped[str | None] = mapped_column(String(150), info=_i("Utilizzo (MEF)"))
    titolo_possesso: Mapped[str | None] = mapped_column(String(100), info=_i("Titolo (proprietà, locazione...)"))
    quota_proprieta: Mapped[float | None] = mapped_column(Double, info=_i("Quota di proprietà %"))
    canone_annuo: Mapped[float | None] = mapped_column(Double, info=_i("Canone annuo €"))
    superficie_lorda: Mapped[float | None] = mapped_column(Double, info=_i("Superficie lorda m²"))
    superficie_utile: Mapped[float | None] = mapped_column(Double, info=_i("Superficie utile m²"))
    superficie_terreno: Mapped[float | None] = mapped_column(Double, info=_i("Superficie del lotto/terreno m²"))
    volume: Mapped[float | None] = mapped_column(Double, info=_i("Volume m³"))
    anno_costruzione: Mapped[int | None] = mapped_column(Integer, info=_i("Anno di costruzione"))
    epoca_costruzione: Mapped[str | None] = mapped_column(String(50), info=_i("Epoca di costruzione (MEF)"))
    piani_fuori_terra: Mapped[int | None] = mapped_column(Integer, info=_i("Piani fuori terra"))
    piani_interrati: Mapped[int | None] = mapped_column(Integer, info=_i("Piani interrati"))
    vincolo: Mapped[str | None] = mapped_column(String(100), info=_i("Vincolo culturale/paesaggistico"))
    sezione: Mapped[str | None] = mapped_column(String(5), info=_i("Sezione catastale"))
    foglio: Mapped[str | None] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str | None] = mapped_column(String(20), info=_i("Particella"))
    # altre particelle della sede, "foglio/particella" separate da ";" (es. "12/45; 12/46")
    altre_particelle: Mapped[str | None] = mapped_column(Text, info=_i("Altre particelle (fg/part; ...)"))
    id_bene_mef: Mapped[str | None] = mapped_column(String(50), info=_i("ID bene MEF"))
    codice_mef: Mapped[str | None] = mapped_column(String(40), info=_i("Codice censimento MEF", **_SISTEMA))  # 0032
    data_dismissione: Mapped[date | None] = mapped_column(Date, info=_i("Data di dismissione"))


class Padiglione(_Comuni, Base):
    """Padiglione (corpo di fabbrica) di una sede divisa in padiglioni."""

    __tablename__ = "padiglioni"
    __table_args__ = (UniqueConstraint("ente_id", "sede_id", "codice", name="uq_padiglioni_codice"),)

    sede_id: Mapped[int] = mapped_column(
        ForeignKey("sedi.id", ondelete="CASCADE"), info=_i("Sede", tipo="rif", rif="sedi")
    )
    codice: Mapped[str | None] = mapped_column(String(30), info=_i("Codice"))
    denominazione: Mapped[str] = mapped_column(String(255), info=_i("Denominazione"))
    destinazione_uso: Mapped[str | None] = mapped_column(String(150), info=_i("Destinazione d'uso"))
    dismesso: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Dismesso"))
    piani_fuori_terra: Mapped[int | None] = mapped_column(Integer, info=_i("Piani fuori terra"))
    piani_interrati: Mapped[int | None] = mapped_column(Integer, info=_i("Piani interrati"))
    superficie_lorda: Mapped[float | None] = mapped_column(Double, info=_i("Superficie lorda m²"))
    superficie_utile: Mapped[float | None] = mapped_column(Double, info=_i("Superficie utile m²"))
    volume: Mapped[float | None] = mapped_column(Double, info=_i("Volume m³"))
    anno_costruzione: Mapped[int | None] = mapped_column(Integer, info=_i("Anno di costruzione"))
    foglio: Mapped[str | None] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str | None] = mapped_column(String(20), info=_i("Particella"))
    subalterni: Mapped[str | None] = mapped_column(String(255), info=_i("Subalterni"))
    lat: Mapped[float | None] = mapped_column(Double, info=_i("Latitudine"))
    lon: Mapped[float | None] = mapped_column(Double, info=_i("Longitudine"))


class CatastoUnita(_Comuni, Base):
    """Unità catastale (fabbricato o terreno) letta dalle visure o inserita a mano.

    Dati personali: gli intestatari NON si salvano. Restano nei PDF delle visure, nella
    cartella del catasto; qui solo `titolarita` (es. "Proprietà per 1/1") e se l'intestatario è
    l'ente (`intestata_ente`), ricavato confrontando il codice fiscale dell'ente senza salvarlo.
    """

    __tablename__ = "catasto_unita"
    __table_args__ = (
        UniqueConstraint(
            "ente_id", "catasto", "codice_comune", "sezione", "foglio", "particella", "subalterno",
            name="uq_catasto_unita",
        ),
    )  # fmt: skip

    sede_id: Mapped[int | None] = mapped_column(
        ForeignKey("sedi.id", ondelete="SET NULL"), info=_i("Sede", tipo="rif", rif="sedi")
    )
    padiglione_id: Mapped[int | None] = mapped_column(
        ForeignKey("padiglioni.id", ondelete="SET NULL"), info=_i("Padiglione", tipo="rif", rif="padiglioni")
    )
    catasto: Mapped[str] = mapped_column(
        String(1), default="F", info=_i("Catasto (F/T)", tipo="scelta", opzioni=list(TIPI_CATASTO))
    )
    comune: Mapped[str | None] = mapped_column(String(150), info=_i("Comune catastale"))
    codice_comune: Mapped[str] = mapped_column(String(4), default="", info=_i("Codice comune"))
    sezione: Mapped[str] = mapped_column(String(5), default="", info=_i("Sezione"))
    foglio: Mapped[str] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str] = mapped_column(String(20), info=_i("Particella"))
    subalterno: Mapped[str] = mapped_column(String(10), default="", info=_i("Subalterno"))
    categoria: Mapped[str | None] = mapped_column(String(10), info=_i("Categoria"))
    classe: Mapped[str | None] = mapped_column(String(10), info=_i("Classe"))
    consistenza: Mapped[float | None] = mapped_column(Double, info=_i("Consistenza"))
    unita_consistenza: Mapped[str | None] = mapped_column(String(10), info=_i("Unità consistenza"))
    superficie_catastale: Mapped[float | None] = mapped_column(Double, info=_i("Superficie catastale m²"))
    rendita: Mapped[float | None] = mapped_column(Double, info=_i("Rendita €"))
    zona_censuaria: Mapped[str | None] = mapped_column(String(10), info=_i("Zona censuaria"))
    microzona: Mapped[str | None] = mapped_column(String(10), info=_i("Microzona"))
    indirizzo: Mapped[str | None] = mapped_column(String(255), info=_i("Indirizzo"))
    piano: Mapped[str | None] = mapped_column(String(100), info=_i("Piano"))
    # terreni
    qualita: Mapped[str | None] = mapped_column(String(100), info=_i("Qualità (terreni)"))
    classe_terreno: Mapped[str | None] = mapped_column(String(10), info=_i("Classe (terreni)"))
    superficie_m2: Mapped[float | None] = mapped_column(Double, info=_i("Superficie m² (terreni)"))
    reddito_dominicale: Mapped[float | None] = mapped_column(Double, info=_i("Reddito dominicale €"))
    reddito_agrario: Mapped[float | None] = mapped_column(Double, info=_i("Reddito agrario €"))
    # titolarità minimizzata (niente nomi né codici fiscali)
    titolarita: Mapped[str | None] = mapped_column(String(150), info=_i("Titolarità"))
    intestata_ente: Mapped[bool | None] = mapped_column(Boolean, info=_i("Intestata all'ente"))
    soppressa: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Soppressa / non più in visura"))
    fonte: Mapped[str | None] = mapped_column(String(20), info=_i("Fonte", **_SISTEMA))  # visura_pdf, visura_api, manuale, nocobase
    codice_mef: Mapped[str | None] = mapped_column(String(40), info=_i("Codice censimento MEF", **_SISTEMA))  # 0032
    visura_id: Mapped[int | None] = mapped_column(
        ForeignKey("visure.id", ondelete="SET NULL"), info=_i("Visura", tipo="rif", rif="visure", sola_lettura=True)
    )
    data_visura: Mapped[date | None] = mapped_column(Date, info=_i("Data visura", **_SISTEMA))


class Visura(_Comuni, Base):
    """Visura richiesta o archiviata: il file (PDF o JSON di visura-api) sta nella cartella del
    catasto (Archivi → Percorsi, chiave "catasto"); qui lo stato e il collegamento alla sede."""

    __tablename__ = "visure"
    __table_args__ = (UniqueConstraint("ente_id", "impronta", name="uq_visure_impronta"),)

    sede_id: Mapped[int | None] = mapped_column(
        ForeignKey("sedi.id", ondelete="SET NULL"), info=_i("Sede", tipo="rif", rif="sedi")
    )
    tipo: Mapped[str] = mapped_column(
        String(10), default="attuale", info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_VISURA))
    )
    catasto: Mapped[str | None] = mapped_column(
        String(1), info=_i("Catasto (F/T)", tipo="scelta", opzioni=list(TIPI_CATASTO))
    )
    provincia: Mapped[str | None] = mapped_column(String(100), info=_i("Provincia"))
    comune: Mapped[str | None] = mapped_column(String(150), info=_i("Comune"))
    sezione: Mapped[str | None] = mapped_column(String(5), info=_i("Sezione"))
    foglio: Mapped[str | None] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str | None] = mapped_column(String(20), info=_i("Particella"))
    subalterno: Mapped[str | None] = mapped_column(String(10), info=_i("Subalterno"))
    stato: Mapped[str] = mapped_column(
        String(20), default="da_scaricare",
        info=_i("Stato", tipo="scelta", opzioni=list(STATI_VISURA), sola_lettura=True),
    )  # fmt: skip
    richiesta_id: Mapped[str | None] = mapped_column(String(100), info=_i("ID richiesta visura-api", **_SISTEMA))
    percorso: Mapped[str | None] = mapped_column(String(500), info=_i("File (nella cartella catasto)", **_SISTEMA))
    formato: Mapped[str | None] = mapped_column(String(10), info=_i("Formato", **_SISTEMA))  # pdf, json
    impronta: Mapped[str | None] = mapped_column(String(64), info=_i("Impronta SHA-256", **_SISTEMA))
    unita_lette: Mapped[int | None] = mapped_column(Integer, info=_i("Unità lette", **_SISTEMA))
    errore: Mapped[str | None] = mapped_column(Text, info=_i("Errore", **_SISTEMA))
    data_visura: Mapped[date | None] = mapped_column(Date, info=_i("Data visura", **_SISTEMA))
    scaricata_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Scaricata il", **_SISTEMA))
    allineata_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Allineata il", **_SISTEMA))
    utente_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), info=_i("Utente", nascosta=True)
    )


MODELLI: dict[str, type[Base]] = {
    "ambiti": Ambito,
    "comuni": Comune,
    "sedi": Sede,
    "padiglioni": Padiglione,
    "catasto": CatastoUnita,
    "visure": Visura,
}
