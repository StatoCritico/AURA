"""Modelli ORM delle tabelle dei dati (patrimonio e contratti, MySQL 8.4).

Riflettono le colonne reali di 10_PORTFOLIO_BITRIX24/output/01_struttura.sql (schema generato da
schema.py) con 07_migrazione_v7.sql (eseguita il 26/10/2026), 08_migrazione_v8.sql (eseguita in produzione
il 6/11/2026, D107) e 09_migrazione_v9.sql (accordi quadro AQNN e contratti applicativi AQNNCANN,
consorziata esecutrice, D108: pronta il 9/11/2026, da verificare se eseguita), più le colonne aggiunte
dagli script successivi
(superficie_scoperta_2026-10-28.sql, tipologia_contratti_2026-10-28.sql, titolo_rup_2026-10-28.sql)
e quelle create dalle API (tabella `rup`, campi del servizio di documenti).

Base SEPARATA da common.models.Base: `Base.metadata.create_all` di AURA non le crea mai. Su MySQL le crea
la migrazione deploy/k8s/sql/0029_tabelle_dati_base.sql nelle installazioni nuove (in produzione ci sono già,
dalla fusione del 29/11/2026); su SQLite, per i test, `common.dati_ente.prova` (senza trigger veri né
vincoli CHECK). common/tests/test_tabelle_dati_base.py controlla che la 0029 abbia le colonne di questi modelli.

`info` di ogni colonna (letto dalla vista tabellare generica, common/patrimonio/tabelle.py):
  etichetta    titolo della colonna;
  tipo         "scelta" (con `opzioni`), "rif" (chiave esterna, `rif` = tabella), "testo_lungo";
  sistema      colonna di sistema (uuid, valido_dal, creato_il, bitrix_id...): sola lettura, in fondo;
  sola_lettura non modificabile da AURA (es. codice del contratto, assegnato dal trigger);
  nascosta     non mostrata (dal 23/12/2026 superficie_lorda_mq è di nuovo mostrata: la usa Energia);
  facoltativa  può mancare nello schema reale: "v8", "v9", "v10", "v11" (migrazione 0120 di AURA del
               10/12/2026: colonne nuove di `contratti`) se la migrazione non è ancora eseguita, o
               il nome dello script che l'ha aggiunta; AURA la usa solo se information_schema la elenca;
  formato      espressione regolare del vincolo CHECK (controllo prima di scrivere);
  aiuto        commento della colonna in MySQL.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, synonym

from common.patrimonio.codici_sede import AIUTO_PADIGLIONE, AIUTO_SEDE, FORMATO_PADIGLIONE, FORMATO_SEDE, MASSIMO_AMBITO

# BIGINT UNSIGNED in MySQL; INTEGER su SQLite (solo così l'id si numera da solo)
ID = BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql").with_variant(Integer(), "sqlite")
MQ = Numeric(10, 2)
IMPORTO = Numeric(14, 2)

ORIGINE_AURA = "aura"  # valore di `origine` per le righe create da AURA


class BaseDati(DeclarativeBase):
    """Base delle tabelle dei dati: metadata distinto da quello di AURA."""

    type_annotation_map = {int: Integer, str: String, Decimal: Numeric}


# colonne della prevenzione incendi (migrazione 0132): facoltative finché la migrazione non è eseguita
PI = "pi_0132"
COSTRUZIONE = "0231_sedi_costruzione"
COSTRUZIONE_PAD = "0232_padiglioni_costruzione"
CE = "catasto_ente_0133"  # 22/12/2026: colonne della tabella catasto con i dati dell'Agenzia


def _i(etichetta: str, **altro: Any) -> dict[str, Any]:
    return {"etichetta": etichetta, **altro}


def _s(etichetta: str, **altro: Any) -> dict[str, Any]:
    return {"etichetta": etichetta, "sistema": True, **altro}


def _id() -> Mapped[int]:
    return mapped_column(ID, primary_key=True, autoincrement=True, info=_s("ID"))


def _fk(tabella: str, etichetta: str, nullable: bool = True, **altro: Any) -> Any:
    return mapped_column(ID, ForeignKey(f"{tabella}.id"), nullable=nullable,
                         info=_i(etichetta, tipo="rif", rif=tabella, **altro))  # fmt: skip


class _Sistema:
    """Colonne di sistema comuni a tutte le tabelle dello schema (schema.py): uuid stabile,
    validità (non si cancella mai una riga: si chiude valido_al), origine, chi e quando."""

    uuid: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()), info=_s("UUID",
                                      aiuto="Chiave stabile verso l'esterno: non cambia mai"))  # fmt: skip
    valido_dal: Mapped[date] = mapped_column(Date, default=date.today, info=_s("Valido dal"))
    valido_al: Mapped[date | None] = mapped_column(Date, info=_s(
        "Valido al", aiuto="Vuoto se ancora valido. Non si cancella mai una riga"))
    origine: Mapped[str] = mapped_column(String(30), default="manuale", info=_s(
        "Origine", aiuto="manuale, agente, bitrix, import, aura"))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, info=_s("Creato il"))
    creato_da: Mapped[str | None] = mapped_column(String(60), info=_s("Creato da"))
    modificato_il: Mapped[datetime | None] = mapped_column(DateTime, onupdate=datetime.now, info=_s("Modificato il"))
    modificato_da: Mapped[str | None] = mapped_column(String(60), info=_s("Modificato da"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note", tipo="testo_lungo"))


# --------------------------------------------------------------------------- patrimonio

TIPI_SEDE = ("edificio", "terreno", "raggruppamento")
CATEGORIE_SEDE = ("ospedale", "distretto", "supporto", "territorio", "terreno", "ambito")
POSSESSI = ("indisponibile", "proprieta", "locazione", "comodato", "concessione")


_NOME_GESTIONALE = os.environ.get("PATRIMONIO_NOME_GESTIONALE", "").strip()[:60]
_ETICHETTA_GESTIONALE = f"Censito in {_NOME_GESTIONALE}" if _NOME_GESTIONALE else "Censito nel gestionale tecnico"


class Ambito(_Sistema, BaseDati):
    """Ambiti territoriali dell'ente (numero da 1 a 99 = inizio del codice delle sedi)."""

    __tablename__ = "ambiti"
    __table_args__ = (UniqueConstraint("numero", name="uq_ambiti_numero"),)

    id: Mapped[int] = _id()
    numero: Mapped[int] = mapped_column(SmallInteger, info=_i(
        "Numero", aiuto="Da 1 a 99. E' l'inizio del codice delle sue sedi", minimo=1, massimo=MASSIMO_AMBITO))
    nome: Mapped[str] = mapped_column(String(100), info=_i("Nome"))
    descrizione: Mapped[str | None] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo"))
    centro_costo: Mapped[str | None] = mapped_column(String(20), info=_i("Centro di costo"))
    # 22/12/2026: cartella dei documenti della manutenzione dell'ambito; non unica (più ambiti possono condividerla)
    percorso_manutenzione: Mapped[str | None] = mapped_column(String(400), info=_i(
        "Percorso documenti manutenzione", facoltativa="0137_ambiti_percorso",
        formato=r'^(?!.*(^|[\\/])\.\.([\\/]|$))[^<>"|?*]+$',
        aiuto="Cartella in cui salvare i documenti della manutenzione dell'ambito (es. MANUTENZIONE\\Nord, relativa "
              "all'archivio, o un percorso di rete completo). Più ambiti possono avere la stessa"))
    # 23/12/2026: U.O. che segue l'ambito, dalle Strutture organizzative (strutture.id; il database ha il vincolo)
    struttura_id: Mapped[str | None] = mapped_column(String(36), info=_i(
        "U.O. di riferimento", tipo="scelta", elenco="strutture", facoltativa="0166_ambiti_struttura",
        aiuto="Unità operativa che segue l'ambito. L'elenco è quello di Amministrazione → Strutture organizzative"))
    bitrix_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Bitrix24"))


class Comune(_Sistema, BaseDati):
    """Vocabolario dei comuni (codice ISTAT) con il loro ambito."""

    __tablename__ = "comuni"
    __table_args__ = (UniqueConstraint("codice_istat", name="uq_comuni_codice_istat"),)

    id: Mapped[int] = _id()
    codice_istat: Mapped[str] = mapped_column(String(6), info=_i("Codice ISTAT", formato=r"^[0-9]{6}$"))
    denominazione: Mapped[str] = mapped_column(String(100), info=_i("Denominazione"))
    provincia: Mapped[str | None] = mapped_column(String(2), info=_i("Provincia"))
    ambito_id: Mapped[int] = _fk("ambiti", "Ambito", nullable=False)
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


class Sede(_Sistema, BaseDati):
    """Sedi (comprensori): edifici, terreni e raggruppamenti territoriali, codice NXXX (common/patrimonio/codici_sede.py)."""

    __tablename__ = "sedi"
    __table_args__ = (UniqueConstraint("codice", name="uq_sedi_codice"),)

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(10), info=_i(
        "Codice", formato=FORMATO_SEDE, aiuto=AIUTO_SEDE))
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    tipo: Mapped[str] = mapped_column(String(20), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_SEDE)))
    ambito_id: Mapped[int] = _fk("ambiti", "Ambito", nullable=False)
    comune_id: Mapped[int | None] = _fk("comuni", "Comune")
    destinazione: Mapped[str | None] = mapped_column(String(150), info=_i("Destinazione d'uso"))
    categoria: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Categoria", tipo="scelta", opzioni=list(CATEGORIE_SEDE)))
    possesso: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Possesso", tipo="scelta", opzioni=list(POSSESSI)))
    possesso_dettaglio: Mapped[str | None] = mapped_column(String(80), info=_i("Possesso (dicitura originale)"))
    data_affidamento: Mapped[date | None] = mapped_column(Date, info=_i("Data di affidamento"))
    anno_affidamento: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Anno di affidamento"))
    indirizzo: Mapped[str | None] = mapped_column(String(200), info=_i("Indirizzo"))
    localita: Mapped[str | None] = mapped_column(String(100), info=_i("Località"))
    in_manutenzione: Mapped[bool | None] = mapped_column(Boolean, info=_i("In manutenzione"))
    dismessa: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Dismessa"))
    # 26/12/2026 (0231, common/patrimonio/in_costruzione.py): si usa ovunque, ma resta fuori dalle rendicontazioni. Differite:
    # un select(Sede) non le chiede e funziona anche prima della migrazione; le legge scrittura.seleziona, se ci sono
    in_costruzione: Mapped[bool | None] = mapped_column(Boolean, server_default=text("0"), deferred=True, deferred_raiseload=True, info=_i(
        "In costruzione", facoltativa=COSTRUZIONE,
        aiuto="Sì = si usa in tutte le pagine, ma non entra nelle rendicontazioni e nei documenti ufficiali. Non insieme a Dismessa"))
    fine_lavori_prevista: Mapped[date | None] = mapped_column(Date, deferred=True, deferred_raiseload=True, info=_i(
        "Fine lavori prevista", facoltativa=COSTRUZIONE, aiuto="Facoltativa, per le sedi in costruzione. Alla data il segno non si toglie da solo: AURA avvisa il RUP"))
    # v10 (decisione dell'utente del 29/11/2026): campo apposito, non si ricava da tipo o possesso
    da_reddito: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Immobile da reddito", facoltativa="v10",
        aiuto="Immobile o terreno che rende all'Azienda (locazione attiva, affitto): sottomenu Immobili da reddito"))
    superficie_interna_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie interna m²"))
    superficie_pavimentata_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie pavimentata m²"))
    superficie_verde_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie verde m²"))
    superficie_scoperta_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i(
        "Superficie scoperta m²", facoltativa="superficie_scoperta_2026-10-28",
        aiuto="Coperture calpestabili (ne interne ne esterne)"))
    superficie_lorda_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i(
        "Superficie lorda m²", aiuto="Lorda totale. Energia la usa per le soglie di APE e diagnosi se manca l'interna (23/12/2026)"))
    # colonna storica censito_infocad: «censita nel gestionale tecnico dell'ente» (nome del prodotto
    # in PATRIMONIO_NOME_GESTIONALE, es. il software di facility management usato dall'ufficio)
    censito_infocad: Mapped[bool | None] = mapped_column(Boolean, info=_i(_ETICHETTA_GESTIONALE))
    planimetrie: Mapped[bool | None] = mapped_column(Boolean, info=_i("Planimetrie disponibili"))
    latitudine: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), info=_i("Latitudine"))
    longitudine: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), info=_i("Longitudine"))
    centro_costo: Mapped[str | None] = mapped_column(String(20), info=_i("Centro di costo"))
    bitrix_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Bitrix24"))
    # Prevenzione incendi (21/12/2026, migrazione 0132; common/prevenzione_incendi): dati per la squadra
    # antincendio delle strutture sanitarie (D.M. 19/3/2015, Titolo V), le classi della RTV V.11 e la pratica VVF
    altezza_ai: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i(
        "Altezza antincendio m", facoltativa=PI,
        aiuto="Quota del pavimento dell'ultimo piano agibile (edificio più alto della sede); 0 = monopiano"))
    quota_min_piani: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i(
        "Quota del piano più basso m", facoltativa=PI, aiuto="Negativa per i piani interrati (es. -4,5): classe H della RTV V.11"))
    max_comparto: Mapped[Decimal | None] = mapped_column(MQ, info=_i(
        "Compartimento antincendio più grande m²", facoltativa=PI,
        aiuto="Superficie del compartimento più grande (senza compartimentazione: l'intero edificio)"))
    irai_full: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Rivelazione incendi in tutti i locali", facoltativa=PI,
        aiuto="Impianto di rivelazione e allarme (IRAI) esteso a tutta l'attività e asseverato"))
    scale_protette: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Scale almeno protette", facoltativa=PI, aiuto="Tutte le scale almeno di tipo protetto"))
    posti_letto: Mapped[int | None] = mapped_column(Integer, info=_i(
        "Posti letto", facoltativa=PI, aiuto="Posti letto totali della struttura, anche divisi in padiglioni"))
    num_pos: Mapped[str | None] = mapped_column(String(30), info=_i(
        "N. di posizione VVF", facoltativa=PI,
        aiuto="Numero di posizione (pratica) nel registro del Comando provinciale dei Vigili del fuoco"))
    pi_regola_tecnica: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Regola tecnica antincendio", facoltativa=PI, tipo="scelta", opzioni=["DM 18/9/2002", "RTV V.11", "altra", "nessuna"]))
    pi_piano_2015: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Piano di adeguamento D.M. 19/3/2015", facoltativa=PI,
        aiuto="La struttura ha aderito al piano di adeguamento antincendio per fasi del D.M. 19/3/2015"))
    pi_fase_2015: Mapped[str | None] = mapped_column(String(1), info=_i(
        "Ultima fase del piano completata", facoltativa=PI, tipo="scelta", opzioni=["a", "b", "c", "d", "e"]))
    pi_cartella: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Cartella della pratica VVF", facoltativa=PI, aiuto="Percorso della cartella con le pratiche dei Vigili del fuoco"))


class Catasto(_Sistema, BaseDati):
    """Unità catastali di ciascuna sede."""

    __tablename__ = "catasto"

    id: Mapped[int] = _id()
    # 22/12/2026 (migrazione 0133): sede vera, o sede di ambito NXXX finché l'unità non è associata; vuota solo per le
    # unità fuori dai comuni dell'ente. Nello schema senza 0133 è ancora obbligatoria (nessuna riga senza sede).
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    comune_catastale_id: Mapped[int | None] = _fk("comuni", "Comune catastale")
    foglio: Mapped[str] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str] = mapped_column(String(10), info=_i("Particella"))
    subalterno: Mapped[str | None] = mapped_column(String(10), info=_i("Subalterno", aiuto="Vuoto per i terreni"))
    categoria: Mapped[str | None] = mapped_column(String(10), info=_i("Categoria catastale"))
    superficie_catastale_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie catastale m²"))
    principale: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Principale", aiuto="Marca l'unita' che rappresenta la sede"))
    # 22/12/2026 (migrazione 0133): dati dell'Agenzia delle Entrate (visura per soggetto) e stato dell'associazione
    tipo_catasto: Mapped[str | None] = mapped_column(String(1), info=_i(
        "Catasto", tipo="scelta", opzioni=["F", "T"], facoltativa=CE, aiuto="F fabbricati, T terreni"))
    belfiore: Mapped[str | None] = mapped_column(String(4), info=_i("Codice catastale del comune", facoltativa=CE))
    sezione: Mapped[str | None] = mapped_column(String(5), info=_i("Sezione", facoltativa=CE))
    classe: Mapped[str | None] = mapped_column(String(10), info=_i("Classe", facoltativa=CE))
    consistenza: Mapped[str | None] = mapped_column(String(40), info=_i("Consistenza", facoltativa=CE))
    rendita_euro: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i("Rendita €", facoltativa=CE))
    qualita: Mapped[str | None] = mapped_column(String(60), info=_i("Qualità (terreni)", facoltativa=CE))
    superficie_terreno_mq: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i(
        "Superficie del terreno m²", facoltativa=CE))
    reddito_dominicale_euro: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i(
        "Reddito dominicale €", facoltativa=CE))
    reddito_agrario_euro: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i(
        "Reddito agrario €", facoltativa=CE))
    indirizzo_catastale: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Indirizzo (visura)", facoltativa=CE))
    piano: Mapped[str | None] = mapped_column(String(60), info=_i("Piano", facoltativa=CE))
    graffati: Mapped[list | None] = mapped_column(JSON, info=_i("Identificativi graffati", facoltativa=CE, nascosta=True))
    dati_agenzia: Mapped[dict | None] = mapped_column(JSON, info=_i("Dati della visura", facoltativa=CE, nascosta=True))
    # senza valore predefinito nel modello (così le righe si scrivono anche senza la 0133); nel database: 1
    associata: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Associata", facoltativa=CE, aiuto="No = sulla sede di ambito, da associare in Identifica"))
    sede_proposta_id: Mapped[int | None] = mapped_column(BigInteger, info=_i(
        "Sede proposta", facoltativa=CE, nascosta=True))
    proposta_motivo: Mapped[str | None] = mapped_column(String(200), info=_i(
        "Motivo della proposta", facoltativa=CE, nascosta=True))
    agenzia_visto_il: Mapped[date | None] = mapped_column(Date, info=_i(
        "Letta dall'Agenzia il", facoltativa=CE, sola_lettura=True))
    rif_particella: Mapped[str | None] = mapped_column(String(40), info=_i(
        "Particella (WFS)", facoltativa=CE, nascosta=True))


PAD_ENERGIA = "0152_padiglioni_energia"


class Padiglione(_Sistema, BaseDati):
    """Padiglioni (edifici o blocchi) di una sede, codice NXXXZZZ = codice sede + 3 caratteri."""

    __tablename__ = "padiglioni"
    __table_args__ = (UniqueConstraint("codice", name="uq_padiglioni_codice"),)

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(10), info=_i(
        "Codice", formato=FORMATO_PADIGLIONE, aiuto=AIUTO_PADIGLIONE))
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    nome: Mapped[str | None] = mapped_column(String(100), info=_i("Nome"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    indirizzo: Mapped[str | None] = mapped_column(String(200), info=_i("Indirizzo"))
    localita: Mapped[str | None] = mapped_column(String(100), info=_i("Località"))
    comune_id: Mapped[int | None] = _fk("comuni", "Comune")
    centro_costo: Mapped[str | None] = mapped_column(String(20), info=_i("Centro di costo"))
    # 30/12/2026 (0232): come per la sede, ma vale solo per il padiglione e ciò che gli è collegato
    in_costruzione: Mapped[bool | None] = mapped_column(Boolean, server_default=text("0"), deferred=True, deferred_raiseload=True, info=_i(
        "In costruzione", facoltativa=COSTRUZIONE_PAD,
        aiuto="Sì = si usa in tutte le pagine, ma lui e ciò che gli è collegato non entrano nelle rendicontazioni; la sede ci resta"))
    fine_lavori_prevista: Mapped[date | None] = mapped_column(Date, deferred=True, deferred_raiseload=True, info=_i(
        "Fine lavori prevista", facoltativa=COSTRUZIONE_PAD, aiuto="Facoltativa, per i padiglioni in costruzione. Alla data il segno non si toglie da solo: AURA avvisa il RUP"))
    # 23/12/2026 (0152): edificio con energia propria (APE, diagnosi, contatori), valutato da solo nella copertura
    energia_autonoma: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Autonomo per l'energia", facoltativa=PAD_ENERGIA, aiuto="Sì se ha un suo APE, una sua diagnosi e contatori suoi"))
    superficie_interna_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i(
        "Superficie interna m²", facoltativa=PAD_ENERGIA, aiuto="Per le soglie dell'obbligo di APE e diagnosi"))
    superficie_lorda_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie lorda m²", facoltativa=PAD_ENERGIA))


class MacroCategoriaAsset(_Sistema, BaseDati):
    __tablename__ = "macro_categorie_asset"

    id: Mapped[int] = _id()
    denominazione: Mapped[str] = mapped_column(String(100), unique=True, info=_i("Denominazione"))
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


class CategoriaAsset(_Sistema, BaseDati):
    __tablename__ = "categorie_asset"

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(3), unique=True, info=_i("Codice"))
    sigla: Mapped[str] = mapped_column(String(40), unique=True, info=_i("Sigla"))
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    macro_categoria_id: Mapped[int] = _fk("macro_categorie_asset", "Macro-categoria", nullable=False)
    livello: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Livello"))
    layer_cad: Mapped[str | None] = mapped_column(String(30), info=_i("Layer CAD"))
    subapp: Mapped[str | None] = mapped_column(String(60), info=_i("Sotto-applicazione"))
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


class Asset(_Sistema, BaseDati):
    __tablename__ = "asset"

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(12), unique=True, info=_i("Codice"))
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    categoria_asset_id: Mapped[int] = _fk("categorie_asset", "Categoria", nullable=False)
    locale: Mapped[str | None] = mapped_column(String(20), info=_i("Locale"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    marca: Mapped[str | None] = mapped_column(String(100), info=_i("Marca"))
    modello: Mapped[str | None] = mapped_column(String(100), info=_i("Modello"))
    potenza: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Potenza"))
    potenza_udm: Mapped[str | None] = mapped_column(String(10), info=_i("Unità della potenza"))
    matricola: Mapped[str | None] = mapped_column(String(100), info=_i("Matricola"))
    anno_installazione: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Anno di installazione"))


# --------------------------------------------------------------------------- contratti

# Categoria del contratto (lettera del codice AAXNN). I ed E sono i «Servizi professionali»
# (D87: la parola «incarichi» non si usa più).
CATEGORIE_CONTRATTO: dict[str, str] = {
    "F": "Forniture", "L": "Lavori", "I": "Servizi professionali", "S": "Servizi",
    "E": "Servizi professionali energy", "U": "Utenze", "P": "Patrimonio", "O": "Occasionali",
    "R": "PNRR", "A": "Emergenze e calamità",
}  # fmt: skip


def _etichette_categorie(valore: str) -> dict[str, str]:
    """CONTRATTI_CATEGORIE_ETICHETTE, es. «A=Alluvione;R=PNRR»: nomi propri dell'ente per le lettere
    esistenti (le lettere stesse sono fissate dal vincolo del codice e non si aggiungono)."""
    out = {}
    for pezzo in valore.split(";"):
        lettera, _, nome = pezzo.partition("=")
        lettera, nome = lettera.strip().upper(), nome.strip()[:60]
        if lettera in CATEGORIE_CONTRATTO and nome:
            out[lettera] = nome
    return out


CATEGORIE_CONTRATTO.update(_etichette_categorie(os.environ.get("CONTRATTI_CATEGORIE_ETICHETTE", "")))
CATEGORIE_SERVIZI_PROFESSIONALI = ("I", "E")
# Fase del contratto (D82): valori del vincolo ck_contratti_stato (v7)
FASI_CONTRATTO = ("pianificazione", "istruttoria", "gara", "affidamento", "esecuzione", "sospensione",
                  "collaudo", "verifica", "consegna", "chiusura", "revoca")  # fmt: skip
# istruttoria anche per gli incarichi: i contratti creati dai Nuovi affidamenti nascono sempre in
# istruttoria (decisione dell'utente del 19/12/2026)
FASI_SERVIZI_PROFESSIONALI = ("istruttoria", "affidamento", "esecuzione", "consegna", "verifica", "chiusura", "revoca")
TIPI_OPERATORE = ("impresa", "professionista", "ente")
# vincolo ck_contratti_codice_formato della v9 (D108) con i global service GSNN e le gare AAGNN
# (migrazione 0109 del 18/12/2026)
FORMATO_CODICE_CONTRATTO = (r"^([0-9]{2}([FLISEPORA][0-9]{2,3}|G[0-9]{2,3}|U(MT|BT|GN|GC|AA))"
                            r"|AQ[0-9]{2}(CA[0-9]{2})?|GS[0-9]{2})$")
# accordo quadro, contratto applicativo, global service e bando di gara (tipi_contratto.sigla)
SIGLA_AQ, SIGLA_CA, SIGLA_GS, SIGLA_BG = "AQ", "CA", "GS", "BG"
CODICE_GLOBAL = re.compile(r"^GS[0-9]{2}$")
CODICE_GARA = re.compile(r"^[0-9]{2}G[0-9]{2,3}$")


def tipo_da_codice(codice: str | None) -> str | None:
    """"AQ" per AQNN, "CA" per AQNNCANN, "GS" per GSNN, "BG" per AAGNN (gara), None per gli altri
    codici (AAXNN e utenze)."""
    codice = (codice or "").strip().upper()
    if CODICE_GLOBAL.match(codice):
        return SIGLA_GS
    if CODICE_GARA.match(codice):
        return SIGLA_BG
    if not codice.startswith("AQ"):
        return None
    return SIGLA_CA if "CA" in codice[4:] else SIGLA_AQ


class TipoContratto(_Sistema, BaseDati):
    """Tipi di contratto: AQ accordo quadro, CA contratto applicativo, AD affidamento diretto,
    BG bando di gara."""

    __tablename__ = "tipi_contratto"
    __table_args__ = (UniqueConstraint("sigla", name="uq_tipi_contratto_sigla"),)

    id: Mapped[int] = _id()
    sigla: Mapped[str] = mapped_column(String(10), info=_i("Sigla"))
    denominazione: Mapped[str] = mapped_column(String(100), info=_i("Denominazione"))
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


class Operatore(_Sistema, BaseDati):
    """Operatori economici (imprese, professionisti, enti) affidatari dei contratti."""

    __tablename__ = "operatori"
    __table_args__ = (UniqueConstraint("partita_iva", name="uq_operatori_partita_iva"),)

    id: Mapped[int] = _id()
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    tipo: Mapped[str] = mapped_column(String(20), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_OPERATORE)))
    partita_iva: Mapped[str | None] = mapped_column(String(11), info=_i("Partita IVA", formato=r"^[0-9]{11}$"))
    codice_fiscale: Mapped[str | None] = mapped_column(String(16), info=_i("Codice fiscale"))
    pec: Mapped[str | None] = mapped_column(String(150), info=_i("PEC"))
    indirizzo: Mapped[str | None] = mapped_column(String(200), info=_i("Indirizzo"))
    localita: Mapped[str | None] = mapped_column(String(100), info=_i("Località"))
    ordine_professionale: Mapped[str | None] = mapped_column(String(100), info=_i("Ordine professionale"))
    numero_iscrizione: Mapped[str | None] = mapped_column(String(30), info=_i("Numero di iscrizione"))
    bitrix_company_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Azienda Bitrix24"))
    bitrix_contact_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Contatto Bitrix24"))


class Rup(BaseDati):
    """Tabella `rup` nata fuori da AURA (D82, 24/10/2026): RUP con e-mail aziendale. Colonne di
    sistema (createdAt...) e titolo/nome_firma (titolo_rup_2026-10-28.sql) facoltative.
    Collazione utf8mb4_0900_ai_ci (le tabelle dello schema sono utf8mb4_unicode_ci).
    La struttura non si altera: l'anagrafica per gli atti (nome e cognome separati, nascita,
    codice fiscale cifrato, unità operativa) sta in `rup_anagrafica` del database di AURA
    (common/contratti/modelli.py, RupAnagrafica, migrazione 0093)."""

    __tablename__ = "rup"

    id: Mapped[int] = _id()
    nome: Mapped[str | None] = mapped_column(String(255), info=_i("Nome"))
    email: Mapped[str | None] = mapped_column(String(255), info=_i("E-mail"))
    attivo: Mapped[bool | None] = mapped_column(Boolean, info=_i("Attivo"))
    titolo: Mapped[str | None] = mapped_column(String(20), info=_i("Titolo", facoltativa="titolo_rup_2026-10-28"))
    nome_firma: Mapped[str | None] = mapped_column(String(150), info=_s(
        "Nome per i documenti", facoltativa="titolo_rup_2026-10-28"))
    createdAt: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Creato il", facoltativa="sistema"))
    updatedAt: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Modificato il", facoltativa="sistema"))
    # secondo nome delle stesse colonne: created_at e updated_at, spesso NOT NULL senza valore predefinito
    # (8/12: «Field 'created_at' doesn't have a default value» importando i RUP). AURA li valorizza
    # in scrittura.inserisci / aggiorna_campi quando esistono.
    created_at: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Creato il", facoltativa="sistema"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Modificato il", facoltativa="sistema"))


class Contratto(_Sistema, BaseDati):
    """Contratti di tutte le categorie (servizi professionali compresi), codice AAXNN e fase."""

    __tablename__ = "contratti"
    __table_args__ = (
        UniqueConstraint("codice", name="uq_contratti_codice"),
        UniqueConstraint("anno", "categoria", "progressivo", name="uq_contratti_progressivo"),
    )

    id: Mapped[int] = _id()
    # v9 (D108): fino a 10 caratteri; AAXNN, utenze AAU.., accordo quadro AQNN, applicativo AQNNCANN
    codice: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Codice", sola_lettura=True, formato=FORMATO_CODICE_CONTRATTO,
        aiuto="AAXNN, AQNN, AQNNCANN, GSNN (global service) o AAGNN (gara) assegnato dal trigger alla creazione; non si cambia"))
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", fisso=True, minimo=2000, massimo=2099))
    categoria: Mapped[str] = mapped_column(String(1), info=_i(
        "Categoria", tipo="scelta", opzioni=list(CATEGORIE_CONTRATTO), fisso=True))
    progressivo: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Progressivo", sola_lettura=True))
    sigla_operatore: Mapped[str] = mapped_column(String(4), default="XX", info=_i(
        "Sigla operatore interno", formato=r"^[A-Z]{2,4}$", fisso=True))
    oggetto_breve: Mapped[str] = mapped_column(String(40), info=_i("Oggetto breve (cartella)"))
    titolo: Mapped[str] = mapped_column(String(255), info=_i("Titolo (oggetto)"))
    tipo_contratto_id: Mapped[int | None] = _fk("tipi_contratto", "Tipo di contratto")
    classificazione_id: Mapped[int | None] = mapped_column(ID, ForeignKey("classificazioni.id"), info=_i(
        "Classificazione", tipo="rif", rif="classificazioni",
        facoltativa="tipologia_contratti_2026-10-28", aiuto="Dal 18/12/2026 si decide in AURA (prima Bitrix24, D98)"))
    padre_id: Mapped[int | None] = _fk("contratti", "Accordo quadro")
    stato: Mapped[str] = mapped_column(String(20), default="pianificazione", info=_i(
        "Fase", tipo="scelta", opzioni=list(FASI_CONTRATTO),
        aiuto="Fase del contratto (D82): dal 18/12/2026 si decide in AURA (dal 27/10 la decideva Bitrix24)"))
    operatore_id: Mapped[int | None] = _fk("operatori", "Operatore economico")
    esecutrice_id: Mapped[int | None] = mapped_column(ID, ForeignKey("operatori.id"), info=_i(
        "Consorziata esecutrice", tipo="rif", rif="operatori", facoltativa="v9",
        aiuto="Indicata dal consorzio aggiudicatario, su accordi quadro e contratti applicativi (D108)"))
    cig: Mapped[str | None] = mapped_column(String(10), info=_i("CIG"))
    cup: Mapped[str | None] = mapped_column(String(15), info=_i("CUP"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo contrattuale €"))
    determina_numero: Mapped[str | None] = mapped_column(String(30), info=_i("Numero della determina"))
    determina_data: Mapped[date | None] = mapped_column(Date, info=_i("Data della determina"))
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Data di inizio"))
    data_fine: Mapped[date | None] = mapped_column(Date, info=_i("Data di fine"))
    rup_email: Mapped[str | None] = mapped_column(String(255), info=_i(
        "RUP (e-mail)", aiuto="Chiave verso la tabella rup: il trigger rifiuta e-mail non in rup"))
    # assistente al RUP (decisione dell'utente del 19/12/2026, migrazione 0116): un solo assistente per
    # contratto, scelto dall'elenco dei RUP, con gli stessi poteri del RUP sul contratto. Lo scrivono
    # solo il RUP del contratto e l'amministratore dalla scheda Contratti → Assistenti
    # (common/contratti/assistenti.py): qui sola lettura, anche nella griglia dei contratti.
    assistente_rup_email: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Assistente al RUP (e-mail)", sola_lettura=True, facoltativa="0116_assistenti_rup",
        aiuto="Dall'elenco dei RUP; si sceglie in Contratti → Assistenti (solo il RUP del contratto o l'amministratore)"))
    assistente_rup_conferma: Mapped[str | None] = mapped_column(String(255), info=_i(
        "RUP che ha confermato l'assistente", sola_lettura=True, facoltativa="0116_assistenti_rup",
        aiuto="E-mail del RUP del contratto quando l'assistente è stato associato o confermato: se il RUP cambia, "
              "l'associazione resta ma è da confermare"))
    percorso_cartella: Mapped[str | None] = mapped_column(String(400), info=_i(
        "Cartella", aiuto="CONTRATTI\\AA\\X\\AAXNN_SIGLA_OggettoBreve"))
    # campi creati dalle API dal servizio di documenti (D73): facoltativi
    # codice degli appalti vigente alla nascita del contratto (tabella unica codici_appalti,
    # decisione del 29/11/2026): lo assegna AURA se vuoto, lo usa il servizio documenti
    codice_appalti_id: Mapped[int | None] = mapped_column(ID, ForeignKey("codici_appalti.id"), info=_i(
        "Codice appalti", tipo="rif", rif="codici_appalti", facoltativa="servizio_documenti"))
    data_avvio_procedura: Mapped[date | None] = mapped_column(Date, info=_i(
        "Data di avvio della procedura", facoltativa="servizio_documenti"))
    # v11 (migrazione 0120 di AURA, 10/12/2026: dal database unico AURA aggiunge colonne NULL a
    # `contratti`). I tre oggetti: oggetto_rup (del RUP), oggetto_esteso (validato dagli
    # amministrativi; titolo = i suoi primi 255 caratteri), oggetto_compatto = oggetto_breve (sinonimo)
    oggetto_rup: Mapped[str | None] = mapped_column(Text, info=_i(
        "Oggetto (RUP)", tipo="testo_lungo", facoltativa="v11", aiuto="Descrizione scritta dal RUP nel modulo"))
    oggetto_esteso: Mapped[str | None] = mapped_column(Text, info=_i(
        "Oggetto esteso", tipo="testo_lungo", facoltativa="v11", aiuto="Oggetto completo validato dagli amministrativi"))
    proposta_id: Mapped[str | None] = mapped_column(String(36), info=_s(
        "Proposta del RUP", facoltativa="v11", aiuto="Modulo RUP (proposte_contratto) da cui è nato"))
    referente_amministrativo: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Referente amministrativo (e-mail)", facoltativa="v11"))
    prezzario_id: Mapped[str | None] = mapped_column(String(36), info=_s(
        "Prezzario applicabile", facoltativa="0178_quadro_e_prezzario",
        aiuto="Edizione del prezzario del contratto (prezzari.id): si sceglie nella scheda del contratto"))
    dec_nome: Mapped[str | None] = mapped_column(String(150), info=_i("DEC o DL", facoltativa="v11"))
    dec_email: Mapped[str | None] = mapped_column(String(255), info=_i("E-mail del DEC", facoltativa="v11"))
    importo_base: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo a base €", facoltativa="v11"))
    importo_opzioni: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Opzioni €", facoltativa="v11"))
    importo_sicurezza: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Oneri della sicurezza €", facoltativa="v11"))
    importo_incentivi: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Incentivi €", facoltativa="v11"))
    oneri_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), info=_i("Oneri %", facoltativa="v11"))
    procedura: Mapped[str | None] = mapped_column(String(40), info=_i("Procedura", facoltativa="v11"))
    operatori_invitati: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Operatori invitati", facoltativa="v11"))
    provvedimento_tipo: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Tipo di provvedimento", tipo="scelta", opzioni=["determina", "delibera", "scheda_istruttoria", "protocollo"],
        facoltativa="v11"))
    finanziamento: Mapped[str | None] = mapped_column(String(40), info=_i("Finanziamento", facoltativa="v11"))
    finanziamento_dettaglio: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Finanziamento (dettaglio)", facoltativa="v11"))
    incentivi: Mapped[str | None] = mapped_column(String(12), info=_i(
        "Incentivi", tipo="scelta", opzioni=["si", "no", "non_dovuto"], facoltativa="v11"))
    data_stipula: Mapped[date | None] = mapped_column(Date, info=_i("Data di stipula", facoltativa="v11"))
    durata_giorni: Mapped[int | None] = mapped_column(Integer, info=_i("Durata (giorni)", facoltativa="v11"))
    cui: Mapped[str | None] = mapped_column(String(21), info=_i("CUI (programmazione)", facoltativa="v11"))
    # modulo RUP (migrazione 0120, 20/12/2026): dati del modulo che restano nel contratto
    natura: Mapped[str | None] = mapped_column(String(30), info=_i(
        "Natura della prestazione", tipo="scelta", facoltativa="v11",
        opzioni=["lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa"]))
    cpv: Mapped[str | None] = mapped_column(String(12), info=_i(
        "CPV", facoltativa="v11", aiuto="Codice CPV principale (vocabolario comune per gli appalti), es. 45331000-6"))
    cpv_secondari: Mapped[list | None] = mapped_column(JSON, info=_i("CPV secondari", facoltativa="v11", nascosta=True))
    ccnl: Mapped[str | None] = mapped_column(String(255), info=_i(
        "CCNL", facoltativa="v11", aiuto="Contratto collettivo applicato (lo indica l'ufficio amministrativo)"))
    cse_nome: Mapped[str | None] = mapped_column(String(150), info=_i("CSE", facoltativa="v11"))
    cse_email: Mapped[str | None] = mapped_column(String(255), info=_i("E-mail del CSE", facoltativa="v11"))
    sicurezza: Mapped[str | None] = mapped_column(String(40), info=_i(
        "Sicurezza (DUVRI/PSC)", facoltativa="v11", aiuto="Documento sulla sicurezza scelto nel modulo RUP"))
    importo_manodopera: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Costo della manodopera €", facoltativa="v11"))
    iva_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), info=_i("IVA %", facoltativa="v11"))
    data_opzione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Opzione entro il", facoltativa="v11", aiuto="Data entro cui si può usare l'opzione"))
    bitrix_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Bitrix24"))
    createdById: Mapped[int | None] = mapped_column(ID, info=_s("Creato da (numero utente)"))
    updatedById: Mapped[int | None] = mapped_column(ID, info=_s("Modificato da (numero utente)"))

    # nelle API e nell'app si parla di oggetto_compatto: è la colonna oggetto_breve (25 caratteri usati
    # nel nome della cartella), che non si rinomina perché la usano trigger, storico e copie notturne
    oggetto_compatto = synonym("oggetto_breve")


# tipi e stati di un CIG (tabella cig, migrazione 0120)
TIPI_CIG = ("principale", "lotto", "derivato", "integrativo", "ordinativo")
STATI_CIG = ("attivo", "concluso", "annullato")
PIATTAFORME_CIG = ("SATER", "PCP", "MePA", "altro")
FORMATO_CUP = r"^[A-Z][0-9]{2}[A-Z][0-9]{11}$"


class Cig(_Sistema, BaseDati):
    """CIG (codice identificativo di gara, ANAC) del database unico (migrazione 0120 di AURA, 10/12/2026):
    un contratto ha zero, uno o più CIG; un CIG appartiene a un solo contratto (UNIQUE). Al massimo un
    CIG `principale` per contratto (controllo nell'API); contratti.cig resta = CIG principale."""

    __tablename__ = "cig"
    __table_args__ = (UniqueConstraint("cig", name="uq_cig_cig"),)

    id: Mapped[int] = _id()
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto", aiuto="Vuoto = CIG da abbinare a un contratto")
    cig: Mapped[str] = mapped_column(String(10), info=_i("CIG", aiuto="10 caratteri: SmartCIG (X, Y, Z), SIMOG, PCP (A, B)"))
    tipo: Mapped[str | None] = mapped_column(String(20), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_CIG)))
    stato: Mapped[str] = mapped_column(String(20), default="attivo", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_CIG)))
    sostituito_da: Mapped[str | None] = mapped_column(String(10), info=_i("Sostituito da"))
    sistema: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Sistema", sola_lettura=True, aiuto="smartcig, simog, pcp: calcolato dal codice"))
    piattaforma: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Piattaforma", tipo="scelta", opzioni=list(PIATTAFORME_CIG)))
    id_appalto: Mapped[str | None] = mapped_column(String(40), info=_i("ID appalto"))
    scheda: Mapped[str | None] = mapped_column(String(12), info=_i("Scheda", aiuto="AD3, AD5, P1_16..."))
    numero_gara: Mapped[str | None] = mapped_column(String(20), info=_i("Numero di gara"))
    cig_accordo_quadro: Mapped[str | None] = mapped_column(String(10), info=_i("CIG dell'accordo quadro"))
    cpv: Mapped[str | None] = mapped_column(String(12), info=_i("CPV"))
    categoria_prevalente: Mapped[str | None] = mapped_column(String(10), info=_i("Categoria prevalente"))
    oggetto: Mapped[str | None] = mapped_column(Text, info=_i("Oggetto", tipo="testo_lungo"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo €"))
    importo_sicurezza: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Oneri della sicurezza €"))
    data_acquisizione: Mapped[date | None] = mapped_column(Date, info=_i("Data di acquisizione"))
    rup_anac: Mapped[str | None] = mapped_column(String(150), info=_i("RUP presso ANAC"))
    registro_sater: Mapped[str | None] = mapped_column(String(20), info=_i("Registro SATER"))


class Cup(_Sistema, BaseDati):
    """Anagrafica dei CUP (codice unico di progetto) del database unico (migrazione 0120): lo stesso CUP
    serve spesso più contratti dello stesso progetto (progettazione, lavori, DL); i collegamenti sono in
    `contratti_cup` (un contratto ha zero, uno o più CUP); contratti.cup resta il codice del principale."""

    __tablename__ = "cup"
    __table_args__ = (UniqueConstraint("codice", name="uq_cup_codice"),)

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(15), info=_i("Codice", formato=FORMATO_CUP))
    descrizione: Mapped[str | None] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo"))
    finanziamento: Mapped[str | None] = mapped_column(String(40), info=_i("Finanziamento"))


class ContrattoCup(_Sistema, BaseDati):
    """Collegamento contratto ↔ CUP (migrazione 0120, decisione dell'utente del 10/12/2026): al massimo
    un CUP principale per contratto (controllo nell'API), che è anche contratti.cup (testo, per Bitrix24)."""

    __tablename__ = "contratti_cup"
    __table_args__ = (UniqueConstraint("contratto_id", "cup_id", name="uq_contratti_cup"),)

    id: Mapped[int] = _id()
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False)
    cup_id: Mapped[int] = _fk("cup", "CUP", nullable=False)
    principale: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Principale"))


class ContrattoStorico(_Sistema, BaseDati):
    """Storico delle modifiche dei contratti, scritto dal trigger trg_contratti_storico_upd."""

    __tablename__ = "contratti_storico"

    id: Mapped[int] = _id()
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False)
    campo: Mapped[str] = mapped_column(String(60), info=_i("Colonna"))
    valore_prima: Mapped[str | None] = mapped_column(Text, info=_i("Prima"))
    valore_dopo: Mapped[str | None] = mapped_column(Text, info=_i("Dopo"))
    modificato_da_utente: Mapped[str | None] = mapped_column(String(60), info=_i("Utente"))


class CodiceAppalti(BaseDati):
    """Tabella `codici_appalti` creata dal servizio di documenti con le API (D73):
    UNICA tabella dei codici degli appalti (decisione dell'utente del 29/11/2026: AURA non ne tiene
    una copia). Voci: D163, D50, D50C, D36, D36C; il servizio documenti vi collega riferimenti
    normativi e modelli. riferimento_normativo e urn_normattiva li aggiunge
    deploy/datitec/codici_appalti_unificati.py (sempre via API, D107). Sola lettura per AURA.
    Sinonimi `ccnn`, `vigenza_inizio`, `vigenza_fine`: nomi della tabella che AURA aveva prima."""

    __tablename__ = "codici_appalti"

    id: Mapped[int] = _id()
    codice: Mapped[str | None] = mapped_column(String(255), info=_i("Codice"))
    denominazione: Mapped[str | None] = mapped_column(String(255), info=_i("Denominazione"))
    vigente_dal: Mapped[date | None] = mapped_column(Date, info=_i("Si applica alle procedure avviate dal"))
    vigente_al: Mapped[date | None] = mapped_column(Date, info=_i("Fino al (vuoto se in vigore)"))
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note", tipo="testo_lungo"))
    riferimento_normativo: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Riferimento normativo", facoltativa="codici_appalti_unificati"))
    urn_normattiva: Mapped[str | None] = mapped_column(String(255), info=_i(
        "URN Normattiva", facoltativa="codici_appalti_unificati"))
    createdAt: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Creato il", facoltativa="sistema"))
    updatedAt: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Modificato il", facoltativa="sistema"))
    # secondo nome delle stesse colonne: created_at e updated_at, spesso NOT NULL senza valore predefinito
    # (8/12: «Field 'created_at' doesn't have a default value» importando i RUP). AURA li valorizza
    # in scrittura.inserisci / aggiorna_campi quando esistono.
    created_at: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Creato il", facoltativa="sistema"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Modificato il", facoltativa="sistema"))

    ccnn = synonym("codice")
    vigenza_inizio = synonym("vigente_dal")
    vigenza_fine = synonym("vigente_al")


class Classificazione(_Sistema, BaseDati):
    """Classificazioni funzionali degli interventi (e dei contratti, D98)."""

    __tablename__ = "classificazioni"
    __table_args__ = (UniqueConstraint("sigla", name="uq_classificazioni_sigla"),)

    id: Mapped[int] = _id()
    sigla: Mapped[str] = mapped_column(String(10), info=_i("Sigla"))
    denominazione: Mapped[str] = mapped_column(String(100), info=_i("Denominazione"))
    criterio: Mapped[str | None] = mapped_column(Text, info=_i("Criterio", tipo="testo_lungo"))
    ordine: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Ordine"))
    bitrix_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Bitrix24"))
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


CATEGORIE_INTERVENTO = ("lavori", "servizi", "forniture")


class Intervento(_Sistema, BaseDati):
    """Interventi (lavori, servizi, forniture): prima specchio in sola lettura degli Interventi di Bitrix24
    (copie notturne); dal 18/12/2026 (decisione dell'utente: AURA autonoma da Bitrix24) si scrivevano
    anche in AURA (bitrix_id vuoto, migrazione 0109). Dal 19/12/2026 SUPERATI (decisione dell'utente:
    «gli interventi sono superati, diventano OdL per tutti»): la migrazione 0115 li copia in
    ordini_lavoro (common/contratti/modelli.OrdineLavoro, con intervento_id) e la tabella resta solo
    in lettura per la tracciabilità; non si cancella."""

    __tablename__ = "interventi"

    id: Mapped[int] = _id()
    bitrix_id: Mapped[int | None] = mapped_column(Integer, unique=True, info=_s("ID Bitrix24"))
    codice: Mapped[str | None] = mapped_column(String(20), info=_i("Codice"))
    titolo: Mapped[str] = mapped_column(String(255), info=_i("Titolo"))
    categoria: Mapped[str] = mapped_column(String(10), info=_i(
        "Categoria", tipo="scelta", opzioni=list(CATEGORIE_INTERVENTO)))
    stato: Mapped[str | None] = mapped_column(String(60), info=_i("Fase", tipo="scelta", opzioni=list(FASI_CONTRATTO)))
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    classificazione_id: Mapped[int | None] = _fk("classificazioni", "Classificazione")
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Inizio"))
    data_fine: Mapped[date | None] = mapped_column(Date, info=_i("Fine"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo €"))
    ordine_di_lavoro: Mapped[str | None] = mapped_column(String(30), info=_i("Ordine di lavoro"))
    rup_nome: Mapped[str | None] = mapped_column(String(100), info=_i("RUP"))
    sincronizzato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, info=_s("Sincronizzato il"))


class Ruolo(_Sistema, BaseDati):
    """Ruoli (D87): ruolo nel contratto del professionista (contratto_id) o di un collega, con il
    contratto servito (v8). Prima specchio in sola lettura dei Ruoli di Bitrix24; dal 18/12/2026 si
    scrivono anche in AURA (bitrix_id vuoto per le righe create da AURA, migrazione 0109)."""

    __tablename__ = "ruoli"

    id: Mapped[int] = _id()
    bitrix_id: Mapped[int | None] = mapped_column(Integer, unique=True, info=_s("ID Bitrix24"))
    titolo: Mapped[str] = mapped_column(String(255), info=_i("Titolo"))
    tipo_ruolo: Mapped[str | None] = mapped_column(String(100), info=_i("Tipo di ruolo"))
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto del professionista")
    intervento_id: Mapped[int | None] = _fk("interventi", "Intervento (non più usato)")
    contratto_servito_id: Mapped[int | None] = mapped_column(ID, ForeignKey("contratti.id"), info=_i(
        "Contratto servito", tipo="rif", rif="contratti", facoltativa="v8"))
    collega_nome: Mapped[str | None] = mapped_column(String(100), info=_i("Collega", facoltativa="v8"))
    stato: Mapped[str | None] = mapped_column(String(60), info=_i("Fase", tipo="scelta", opzioni=list(FASI_CONTRATTO)))
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Inizio"))
    data_fine: Mapped[date | None] = mapped_column(Date, info=_i("Fine"))
    compenso: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Compenso €"))
    sincronizzato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, info=_s("Sincronizzato il"))


# --------------------------------------------------------------------------- documenti


class TipoDocumento(_Sistema, BaseDati):
    __tablename__ = "tipi_documento"

    id: Mapped[int] = _id()
    sigla: Mapped[str] = mapped_column(String(20), unique=True, info=_i("Sigla"))
    denominazione: Mapped[str] = mapped_column(String(100), info=_i("Denominazione"))
    criterio_riconoscimento: Mapped[str | None] = mapped_column(Text, info=_i("Criterio di riconoscimento"))
    rilevante_default: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Rilevante"))
    iri: Mapped[str | None] = mapped_column(String(255), info=_s("IRI (ontologia)"))


class Modello(_Sistema, BaseDati):
    """Modelli Word del servizio di documenti: una riga per versione."""

    __tablename__ = "modelli"
    __table_args__ = (UniqueConstraint("codice", "versione", name="uq_modelli_codice_versione"),)

    id: Mapped[int] = _id()
    codice: Mapped[str] = mapped_column(String(30), info=_i("Codice"))
    versione: Mapped[int] = mapped_column(SmallInteger, default=1, info=_i("Versione"))
    denominazione: Mapped[str] = mapped_column(String(150), info=_i("Denominazione"))
    descrizione: Mapped[str | None] = mapped_column(Text, info=_i("Descrizione"))
    tipo_documento_id: Mapped[int | None] = _fk("tipi_documento", "Tipo di documento")
    fase_cartella: Mapped[str | None] = mapped_column(String(30), info=_i("Cartella di fase"))
    stato: Mapped[str] = mapped_column(String(20), default="bozza", info=_i("Stato"))
    file_nome: Mapped[str | None] = mapped_column(String(255), info=_i("File"))
    file_impronta: Mapped[str | None] = mapped_column(String(64), info=_s("Impronta"))
    scheda: Mapped[Any | None] = mapped_column(JSON, info=_s("Scheda dei campi"))
    esito_verifica: Mapped[str | None] = mapped_column(Text, info=_s("Esito della verifica"))
    verificato_il: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Verificato il"))
    autore: Mapped[str | None] = mapped_column(String(60), info=_i("Autore"))
    approvato_da: Mapped[str | None] = mapped_column(String(60), info=_i("Approvato da"))
    approvato_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Approvato il"))
    createdById: Mapped[int | None] = mapped_column(ID, info=_s("Creato da (numero utente)"))
    updatedById: Mapped[int | None] = mapped_column(ID, info=_s("Modificato da (numero utente)"))


class RichiestaDocumento(_Sistema, BaseDati):
    __tablename__ = "richieste_documenti"

    id: Mapped[int] = _id()
    modello_id: Mapped[int] = _fk("modelli", "Modello", nullable=False)
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    intervento_id: Mapped[int | None] = _fk("interventi", "Intervento")
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    dati_inseriti: Mapped[Any | None] = mapped_column(JSON, info=_i("Dati inseriti"))
    stato: Mapped[str] = mapped_column(String(20), default="in attesa", info=_i("Stato"))
    esito: Mapped[str | None] = mapped_column(Text, info=_i("Esito"))
    file_nome: Mapped[str | None] = mapped_column(String(255), info=_i("File"))
    file_impronta: Mapped[str | None] = mapped_column(String(64), info=_s("Impronta"))
    percorso_salvataggio: Mapped[str | None] = mapped_column(String(1024), info=_i("Percorso di salvataggio"))
    prodotta_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Prodotta il"))
    createdById: Mapped[int | None] = mapped_column(ID, info=_s("Creato da (numero utente)"))


class Cartella(_Sistema, BaseDati):
    __tablename__ = "cartelle"

    id: Mapped[int] = _id()
    percorso: Mapped[str] = mapped_column(String(1024), info=_i("Percorso"))
    percorso_impronta: Mapped[str] = mapped_column(String(64), unique=True, info=_s("Impronta del percorso"))
    oggetto_tipo: Mapped[str] = mapped_column(String(30), info=_i("Oggetto"))
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    oggetto_bitrix_id: Mapped[int | None] = mapped_column(Integer, info=_s("ID Bitrix24 dell'oggetto"))
    oggetto_codice: Mapped[str | None] = mapped_column(String(20), info=_i("Codice dell'oggetto"))
    contenuto_impronta: Mapped[str | None] = mapped_column(String(255), info=_s("Impronta del contenuto"))
    marcatore_scritto_il: Mapped[datetime | None] = mapped_column(DateTime, info=_s("Marcatore scritto il"))
    stato: Mapped[str] = mapped_column(String(20), info=_i("Stato"))
    associata_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, info=_s("Associata il"))
    associata_da: Mapped[str] = mapped_column(String(60), info=_s("Associata da"))


class Documento(_Sistema, BaseDati):
    __tablename__ = "documenti"

    id: Mapped[int] = _id()
    cartella_id: Mapped[int | None] = _fk("cartelle", "Cartella")
    percorso: Mapped[str] = mapped_column(String(1024), info=_i("Percorso"))
    percorso_impronta: Mapped[str] = mapped_column(String(64), unique=True, info=_s("Impronta del percorso"))
    nome: Mapped[str] = mapped_column(String(255), info=_i("Nome"))
    estensione: Mapped[str | None] = mapped_column(String(20), info=_i("Estensione"))
    dimensione_byte: Mapped[int | None] = mapped_column(BigInteger, info=_i("Dimensione (byte)"))
    data_modifica: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Data del file"))
    contenuto_impronta: Mapped[str | None] = mapped_column(String(64), info=_s("Impronta del contenuto"))
    tipo_documento_id: Mapped[int | None] = _fk("tipi_documento", "Tipo di documento")
    rilevante: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Rilevante"))
    visto_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, info=_s("Visto il"))
    stato: Mapped[str] = mapped_column(String(20), info=_i("Stato"))


# tabella -> modello, per la verifica dello schema e la vista tabellare
MODELLI: dict[str, type[BaseDati]] = {
    m.__tablename__: m
    for m in (Ambito, Comune, Sede, Catasto, Padiglione, MacroCategoriaAsset, CategoriaAsset, Asset,
              TipoContratto, Operatore, Rup, CodiceAppalti, Cup, Contratto, Cig, ContrattoCup, ContrattoStorico, Classificazione,
              Intervento, Ruolo,
              TipoDocumento, Modello, RichiestaDocumento, Cartella, Documento)
}  # fmt: skip
# tabelle che AURA modifica (permessi INSERT/UPDATE dell'utente MySQL `aura`)
# dal 18/12/2026 (decisione dell'utente: AURA autonoma da Bitrix24) anche i vocabolari, gli
# interventi e i ruoli (common/contratti/vocabolari.py, api/src/routers/contratti.py)
# rup dal 08/12/2026: righe dei RUP importati da Word (progettazione/aura_rup.md), mai la struttura
# interventi: dal 19/12/2026 solo in lettura (sono ordini di lavoro, tabella ordini_lavoro di AURA, 0115)
# cig, cup e contratti_cup dal 20/12/2026 (migrazione 0120): CIG e CUP dei contratti
TABELLE_SCRITTE = ("ambiti", "comuni", "sedi", "catasto", "padiglioni", "operatori", "contratti", "rup",
                   "tipi_contratto", "classificazioni", "codici_appalti", "tipi_ruolo", "ruoli",
                   "cig", "cup", "contratti_cup")


def facoltativa(colonna) -> str | None:
    return (colonna.info or {}).get("facoltativa")
