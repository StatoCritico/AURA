"""Affitti – tabelle (migrazione 0200), con le regole delle tabelle dei dati (valido_al: nessuna riga si cancella).

Le locazioni attive (l'ente dà in locazione) e passive (l'ente prende in locazione) hanno le stesse colonne ma due tabelle
distinte: così il permesso si dà scheda per scheda. Lo stesso vale per le rate (incassi e pagamenti).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.nocobase.modelli import ID, IMPORTO, MQ, BaseNocobase, _fk, _i, _id, _Sistema

PERC = Numeric(6, 3)
USO_DIVERSO, ABITATIVA, FONDO, COMODATO = "Uso diverso", "Abitativa", "Fondo rustico", "Comodato"
TIPI = (USO_DIVERSO, ABITATIVA, FONDO, "Concessione", "Area o antenna", COMODATO, "Altro")
IN_CORSO, SENZA_TITOLO = "In corso", "Occupazione senza titolo"
STATI = (IN_CORSO, "In trattativa", "Disdettata", SENZA_TITOLO, "Cessata")
ATTIVI = (IN_CORSO, "Disdettata", SENZA_TITOLO)  # stati in cui il canone corre
TACITO = "Tacito"
MESI_RATA = {"Mensile": 1, "Bimestrale": 2, "Trimestrale": 3, "Quadrimestrale": 4, "Semestrale": 6, "Annuale": 12}
CANONE = "Canone"
VOCI_RATA = (CANONE, "Oneri accessori", "Spese condominiali", "Imposta di registro", "Interessi", "Altro")


def scelta(etichetta: str, opzioni, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, tipo="scelta", opzioni=list(opzioni), **altro)


class _Locazione(_Sistema):
    id: Mapped[int] = _id()
    riferimento: Mapped[str | None] = mapped_column(String(60), info=_i("Riferimento", aiuto="Numero o codice del contratto usato dall'ufficio"))
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    porzione: Mapped[str | None] = mapped_column(String(255), info=_i("Porzione", aiuto="Piano, unità, locale; vuoto se tutta la sede"))
    dati_catastali: Mapped[str | None] = mapped_column(String(255), info=_i("Dati catastali"))
    tipo: Mapped[str] = mapped_column(String(20), default=USO_DIVERSO, info=scelta("Tipo", TIPI))
    stato: Mapped[str] = mapped_column(String(30), default=IN_CORSO, info=scelta("Stato", STATI))
    controparte: Mapped[str] = mapped_column(String(255), info=_i("Controparte", aiuto="Conduttore nelle attive, locatore nelle passive"))
    controparte_cf: Mapped[str | None] = mapped_column(String(16), info=_i("Codice fiscale o partita IVA"))
    contatti: Mapped[str | None] = mapped_column(String(255), info=_i("Contatti"))
    uso: Mapped[str | None] = mapped_column(String(255), info=_i("Destinazione d'uso"))
    superficie_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie locata m²"))
    data_stipula: Mapped[date | None] = mapped_column(Date, info=_i("Data di stipula"))
    data_decorrenza: Mapped[date] = mapped_column(Date, info=_i("Decorrenza"))
    data_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza", aiuto="Fine del periodo in corso"))
    rinnovo: Mapped[str | None] = mapped_column(String(10), info=scelta("Rinnovo", (TACITO, "Espresso", "Nessuno")))
    rinnovo_anni: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Anni del rinnovo", minimo=1, massimo=99))
    preavviso_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Preavviso di disdetta (mesi)", minimo=0, massimo=36, aiuto="Vuoto: 12 per uso diverso e fondi rustici, 6 per abitativa"))
    data_disdetta: Mapped[date | None] = mapped_column(Date, info=_i("Disdetta del"))
    canone_annuo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Canone annuo €", aiuto="Quello in vigore, senza IVA"))
    canone_iniziale: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Canone annuo iniziale €"))
    periodicita: Mapped[str] = mapped_column(String(16), default="Mensile", info=scelta("Rata", MESI_RATA))
    giorno_scadenza: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Giorno di scadenza della rata", minimo=1, massimo=28, aiuto="Vuoto: 5. Rate anticipate, nel primo mese del periodo"))
    aliquota_iva: Mapped[Decimal | None] = mapped_column(PERC, info=_i("IVA %", aiuto="Vuoto se esente o fuori campo"))
    istat_percentuale: Mapped[Decimal | None] = mapped_column(PERC, info=_i(
        "Aggiornamento ISTAT %", minimo=0, massimo=100, aiuto="Quota della variazione FOI scritta nel contratto; vuoto se non previsto"))
    istat_mese: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Mese dell'indice ISTAT", minimo=1, massimo=12, aiuto="Vuoto: due mesi prima della ricorrenza, l'ultimo di solito già pubblicato"))
    ultimo_aggiornamento: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo aggiornamento ISTAT"))
    registrazione: Mapped[str | None] = mapped_column(String(120), info=_i("Estremi di registrazione"))
    data_registrazione: Mapped[date | None] = mapped_column(Date, info=_i("Registrato il"))
    registro_modo: Mapped[str | None] = mapped_column(String(12), info=scelta("Imposta di registro", ("Annuale", "Unica", "Non dovuta")))
    deposito: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Deposito cauzionale €"))
    deposito_forma: Mapped[str | None] = mapped_column(String(16), info=scelta("Forma della garanzia", ("Contante", "Fideiussione", "Polizza", "Nessuna")))
    deposito_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza della garanzia"))
    canone_congruo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Canone congruo €/anno", aiuto="Dal parere di congruità o dalla stima"))
    congruita: Mapped[str | None] = mapped_column(String(255), info=_i("Parere di congruità", aiuto="Chi lo ha dato, numero e data"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto", aiuto="Delibera o determina"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", aiuto="Percorso del file o della cartella"))


class LocazioneAttiva(_Locazione, BaseNocobase):
    __tablename__ = "affitti_attive"


class LocazionePassiva(_Locazione, BaseNocobase):
    __tablename__ = "affitti_passive"


class _Rata(_Sistema):
    id: Mapped[int] = _id()
    voce: Mapped[str] = mapped_column(String(24), default=CANONE, info=scelta("Voce", VOCI_RATA))
    periodo_dal: Mapped[date | None] = mapped_column(Date, info=_i("Periodo dal"))
    periodo_al: Mapped[date | None] = mapped_column(Date, info=_i("Periodo al"))
    scadenza: Mapped[date] = mapped_column(Date, info=_i("Scadenza"))
    importo: Mapped[Decimal] = mapped_column(IMPORTO, info=_i("Importo €", aiuto="IVA compresa, se dovuta"))
    pagato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Pagato €"))
    data_pagamento: Mapped[date | None] = mapped_column(Date, info=_i("Pagato il"))
    estremi: Mapped[str | None] = mapped_column(String(120), info=_i("Estremi", aiuto="Fattura, reversale o mandato"))
    sollecito: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo sollecito"))


class Incasso(_Rata, BaseNocobase):
    __tablename__ = "affitti_incassi"

    contratto_id: Mapped[int] = _fk("affitti_attive", "Locazione attiva", nullable=False)


class Pagamento(_Rata, BaseNocobase):
    __tablename__ = "affitti_pagamenti"

    contratto_id: Mapped[int] = _fk("affitti_passive", "Locazione passiva", nullable=False)


class Condominio(_Sistema, BaseNocobase):
    __tablename__ = "affitti_condomini"

    id: Mapped[int] = _id()
    denominazione: Mapped[str] = mapped_column(String(255), info=_i("Condominio"))
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    titolo: Mapped[str | None] = mapped_column(String(16), info=scelta("L'ente è", ("Proprietario", "Conduttore")))
    amministratore: Mapped[str | None] = mapped_column(String(255), info=_i("Amministratore"))
    contatti: Mapped[str | None] = mapped_column(String(255), info=_i("Contatti"))
    codice_fiscale: Mapped[str | None] = mapped_column(String(16), info=_i("Codice fiscale"))
    millesimi: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), info=_i("Millesimi dell'ente", minimo=0, massimo=1000))
    chiusura_esercizio: Mapped[str | None] = mapped_column(String(5), info=_i(
        "Chiusura dell'esercizio", formato=r"^(0[1-9]|[12]\d|3[01])/(0[1-9]|1[0-2])$", aiuto="giorno/mese, es. 31/12"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", aiuto="Percorso di regolamento, tabelle e verbali"))


class SpesaCondominiale(_Sistema, BaseNocobase):
    __tablename__ = "affitti_spese"

    id: Mapped[int] = _id()
    condominio_id: Mapped[int] = _fk("affitti_condomini", "Condominio", nullable=False)
    esercizio: Mapped[int] = mapped_column(SmallInteger, info=_i("Esercizio", minimo=1990, massimo=2100))
    fase: Mapped[str] = mapped_column(String(12), default="Preventivo", info=scelta("Fase", ("Preventivo", "Conguaglio")))
    natura: Mapped[str] = mapped_column(String(14), default="Ordinaria", info=scelta("Natura", ("Ordinaria", "Straordinaria")))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    delibera: Mapped[date | None] = mapped_column(Date, info=_i("Delibera dell'assemblea"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza"))
    importo: Mapped[Decimal] = mapped_column(IMPORTO, info=_i("Quota dell'ente €", aiuto="Negativa se è un conguaglio a credito"))
    pagato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Pagato €"))
    data_pagamento: Mapped[date | None] = mapped_column(Date, info=_i("Pagato il"))
    estremi: Mapped[str | None] = mapped_column(String(120), info=_i("Estremi"))
    locazione_id: Mapped[int | None] = _fk("affitti_attive", "A carico della locazione attiva", aiuto="Conduttore a cui chiedere il rimborso")
    quota_conduttore: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Quota del conduttore %", minimo=0, massimo=100))
    richiesta: Mapped[date | None] = mapped_column(Date, info=_i("Rimborso chiesto il"))
    rimborsato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Rimborsato €"))


class Stima(_Sistema, BaseNocobase):
    __tablename__ = "affitti_stime"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    porzione: Mapped[str | None] = mapped_column(String(255), info=_i("Porzione", aiuto="Vuoto se tutta la sede"))
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    metodo: Mapped[str] = mapped_column(String(20), default="Perizia interna", info=scelta(
        "Metodo", ("Perizia interna", "Perizia esterna", "Agenzia Entrate", "Agenzia Demanio", "Valori OMI", "Altro")))
    valore: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Valore di mercato €"))
    canone: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Canone di mercato €/anno"))
    autore: Mapped[str | None] = mapped_column(String(255), info=_i("Autore"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento"))


class Costo(_Sistema, BaseNocobase):
    __tablename__ = "affitti_costi"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=1990, massimo=2100))
    voce: Mapped[str] = mapped_column(String(24), info=scelta(
        "Voce", ("IMU", "Manutenzione", "Assicurazione", "Gestione", "Altro"), aiuto="Le spese condominiali si sommano da sole"))
    importo: Mapped[Decimal] = mapped_column(IMPORTO, info=_i("Importo €"))


STATI_ASTA = ("In preparazione", "Pubblicata", "Deserta", "Aggiudicata", "Stipulata", "Annullata")


class Asta(_Sistema, BaseNocobase):
    __tablename__ = "affitti_aste"

    id: Mapped[int] = _id()
    oggetto: Mapped[str] = mapped_column(String(255), info=_i("Oggetto"))
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    lotto: Mapped[str | None] = mapped_column(String(60), info=_i("Lotto"))
    scopo: Mapped[str] = mapped_column(String(12), default="Vendita", info=scelta("Per", ("Vendita", "Locazione", "Permuta")))
    procedura: Mapped[str] = mapped_column(String(30), default="Asta pubblica", info=scelta(
        "Procedura", ("Asta pubblica", "Trattativa privata", "Manifestazione di interesse")))
    esperimento: Mapped[int] = mapped_column(SmallInteger, default=1, info=_i("Esperimento n.", minimo=1, massimo=20))
    stato: Mapped[str] = mapped_column(String(16), default=STATI_ASTA[0], info=scelta("Stato", STATI_ASTA))
    base: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Base d'asta €", aiuto="Prezzo, o canone annuo se per locazione"))
    cauzione: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Deposito cauzionale €"))
    delibera: Mapped[str | None] = mapped_column(String(255), info=_i("Delibera"))
    autorizzazione: Mapped[str] = mapped_column(String(16), default="Da verificare", info=scelta(
        "Autorizzazione regionale", ("Da verificare", "Non necessaria", "Chiesta", "Ottenuta"), aiuto="D.Lgs. 502/1992, art. 5: vendite"))
    interesse_culturale: Mapped[str] = mapped_column(String(20), default="Da verificare", info=scelta(
        "Interesse culturale", ("Da verificare", "Non necessaria", "Chiesta", "Senza interesse", "Vincolato, autorizzato", "Vincolato"),
        aiuto="D.Lgs. 42/2004: verifica per gli immobili con più di 70 anni"))  # fmt: skip
    prelazione: Mapped[str] = mapped_column(String(16), default="Da verificare", info=scelta(
        "Prelazione", ("Da verificare", "Nessuna", "Conduttore", "Ministero", "Coltivatore", "Rinunciata", "Esercitata")))
    prelazione_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Termine per la prelazione"))
    conformita: Mapped[bool | None] = mapped_column(Boolean, info=_i("Conformità edilizia e catastale verificata"))
    ape: Mapped[bool | None] = mapped_column(Boolean, info=_i("APE disponibile", aiuto="Sì anche se non dovuto"))
    cdu: Mapped[bool | None] = mapped_column(Boolean, info=_i("Certificato di destinazione urbanistica", aiuto="Terreni; sì anche se non dovuto"))
    libero: Mapped[bool | None] = mapped_column(Boolean, info=_i("Libero da persone e cose"))
    pubblicazione: Mapped[date | None] = mapped_column(Date, info=_i("Avviso pubblicato il"))
    termine_offerte: Mapped[date | None] = mapped_column(Date, info=_i("Termine per le offerte"))
    seduta: Mapped[date | None] = mapped_column(Date, info=_i("Seduta pubblica"))
    aggiudicatario: Mapped[str | None] = mapped_column(String(255), info=_i("Aggiudicatario"))
    aggiudicazione: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo di aggiudicazione €"))
    stipula_entro: Mapped[date | None] = mapped_column(Date, info=_i("Stipula entro il"))
    data_stipula: Mapped[date | None] = mapped_column(Date, info=_i("Stipulato il"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento"))


class Offerta(_Sistema, BaseNocobase):
    __tablename__ = "affitti_offerte"

    id: Mapped[int] = _id()
    asta_id: Mapped[int] = _fk("affitti_aste", "Asta", nullable=False)
    offerente: Mapped[str] = mapped_column(String(255), info=_i("Offerente"))
    protocollo: Mapped[str | None] = mapped_column(String(60), info=_i("Protocollo"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Offerta €"))
    cauzione: Mapped[bool | None] = mapped_column(Boolean, info=_i("Cauzione regolare"))
    ammessa: Mapped[bool | None] = mapped_column(Boolean, info=_i("Ammessa"))
    motivo: Mapped[str | None] = mapped_column(Text, info=_i("Motivo dell'esclusione", tipo="testo_lungo"))


class IndiceFoi(_Sistema, BaseNocobase):
    __tablename__ = "affitti_indici"

    id: Mapped[int] = _id()
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=1990, massimo=2100))
    mese: Mapped[int] = mapped_column(SmallInteger, info=_i("Mese", minimo=1, massimo=12))
    variazione: Mapped[Decimal] = mapped_column(PERC, info=_i("Variazione annua FOI %", aiuto="Sullo stesso mese dell'anno prima, senza tabacchi"))


class TassoLegale(_Sistema, BaseNocobase):
    __tablename__ = "affitti_tassi"

    id: Mapped[int] = _id()
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=1990, massimo=2100))
    tasso: Mapped[Decimal] = mapped_column(PERC, info=_i("Interesse legale %"))
    norma: Mapped[str | None] = mapped_column(String(120), info=_i("Decreto"))


class Aggiornamento(_Sistema, BaseNocobase):
    """Storico degli aggiornamenti ISTAT applicati: lo scrive solo AURA, non è nella griglia."""

    __tablename__ = "affitti_aggiornamenti"

    id: Mapped[int] = _id()
    verso: Mapped[str] = mapped_column(String(8))  # attive | passive
    contratto_id: Mapped[int] = mapped_column(ID)
    data: Mapped[date] = mapped_column(Date)
    indice: Mapped[str] = mapped_column(String(7))  # aaaa-mm
    variazione: Mapped[Decimal] = mapped_column(PERC)
    percentuale: Mapped[Decimal] = mapped_column(PERC)
    canone_prima: Mapped[Decimal] = mapped_column(IMPORTO)
    canone_dopo: Mapped[Decimal] = mapped_column(IMPORTO)


@dataclass(frozen=True)
class Tabella:
    modello: type
    scheda: str  # scheda di Affitti che la modifica: "attive" = permesso affitti.attive
    ordine: str = "id"
    etichetta: Callable[[Any], str] = lambda o: str(o.id)
    voci_da: tuple[str, ...] = ()  # altre schede che la usano nei selettori
    sola_lettura: bool = False


def _contratto(o) -> str:
    return " – ".join(x for x in (o.riferimento, o.controparte, o.porzione) if x)


def _rata(o) -> str:
    return f"{o.voce} del {o.scadenza:%d/%m/%Y}"


TABELLE: dict[str, Tabella] = {
    "affitti_attive": Tabella(LocazioneAttiva, "attive", "data_scadenza", _contratto, ("condomini",)),
    "affitti_incassi": Tabella(Incasso, "attive", "scadenza", _rata),
    "affitti_passive": Tabella(LocazionePassiva, "passive", "data_scadenza", _contratto),
    "affitti_pagamenti": Tabella(Pagamento, "passive", "scadenza", _rata),
    "affitti_condomini": Tabella(Condominio, "condomini", "denominazione", lambda o: o.denominazione),
    "affitti_spese": Tabella(SpesaCondominiale, "condomini", "scadenza", lambda o: f"{o.esercizio} – {o.descrizione or o.fase}"),
    "affitti_stime": Tabella(Stima, "reddito", "data", lambda o: f"{o.metodo} del {o.data:%d/%m/%Y}"),
    "affitti_costi": Tabella(Costo, "reddito", "anno", lambda o: f"{o.voce} {o.anno}"),
    "affitti_aste": Tabella(Asta, "aste", "termine_offerte", lambda o: f"{o.oggetto} – {o.esperimento}° esperimento"),
    "affitti_offerte": Tabella(Offerta, "aste", "importo", lambda o: o.offerente),
    "affitti_indici": Tabella(IndiceFoi, "indici", "anno", lambda o: f"{o.mese:02d}/{o.anno}"),
    "affitti_tassi": Tabella(TassoLegale, "indici", "anno", lambda o: str(o.anno)),
}  # fmt: skip
