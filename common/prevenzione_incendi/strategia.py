"""Documento di strategia antincendio, adeguamento e SGSA (23/12/2026, migrazione 0190).

Tabelle con le colonne di sistema (`valido_al`: nessuna riga si cancella), mostrate e modificate con la griglia di
Patrimonio come quelle di common/energia/registro.py. Da qui AURA compila le tabelle e i totali del documento.

- Adeguamento: pi_strutture (una riga per struttura del documento), pi_lotti, pi_interventi, pi_incarichi
- Programma: pi_finanziamenti, pi_stime (importi comunicati), pi_spese_sgsa
- SGSA: pi_sgsa (squadra e centro di gestione delle emergenze), pi_addetti, pi_formazione, pi_piani_emergenza, pi_eventi
- Riferimenti: pi_scadenze_legge, pi_riferimenti, pi_gruppo
- Documento: pi_edizioni, pi_testi

Lo stato della struttura è una dichiarazione dell'ufficio; AURA la confronta con i dati ma non la cambia.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import IMPORTO, MQ, BaseDati, _fk, _i, _id, _s, _Sistema

OSPEDALE, AMB_GRANDE, AMB_PICCOLO, ALTRA = (
    "Oltre 25 posti letto", "Ambulatorio oltre 1000 m²", "Ambulatorio 500-1000 m²", "Altra struttura")
TIPOLOGIE = (OSPEDALE, AMB_GRANDE, AMB_PICCOLO, ALTRA)
ANTE_2015 = "Progetto ante 2015"
PERCORSI = ("Per lotti", "Per punti", ANTE_2015, "Adeguamento unico")
STATI = ("Adeguata", "Allineata", "Prossima all'allineamento", "Parzialmente adeguata", "Lavori in corso", "Non allineata", "Non soggetta")
CATEGORIE_INTERVENTO = (
    "Adeguamento complessivo", "Compartimentazioni", "Rivelazione incendi (IRAI)", "Evacuazione sonora (EVAC)",
    "Impianto idrico antincendio", "Vie di fuga", "Depositi e archivi", "Gas medicali", "Scariche atmosferiche",
    "Ascensori antincendio", "Strutture (resistenza al fuoco)", "Demolizione e ricostruzione", "Altro")  # fmt: skip
STATI_INTERVENTO = ("Da programmare", "Programmato", "In progettazione", "In corso", "Completato")
STATI_FINANZIAMENTO = ("Richiesto", "Ammesso", "Assegnato", "Concluso")
STATI_INCARICO = ("Da affidare", "Affidato", "Concluso")
TIPI_CORSO = ("Corso abilitante", "Aggiornamento", "Esercitazione")
GRAVITA = ("Principio di incendio", "Incendio contenuto", "Incendio esteso", "Falso allarme")
TIPI_RIFERIMENTO = ("Norma", "Procedura aziendale", "Atto")
RUOLI_GRUPPO = ("RTA", "RSGSA", "Direttore", "Componente")
STATI_EDIZIONE = ("Bozza", "In revisione", "Firmata")
_T = String  # brevità


def _testo(etichetta: str, n: int = 255, **k: Any):
    return mapped_column(_T(n), info=_i(etichetta, **k))


def _lungo(etichetta: str, **k: Any):
    return mapped_column(Text, info=_i(etichetta, tipo="testo_lungo", **k))


def _scelta(etichetta: str, opzioni: tuple[str, ...], n: int = 40, **k: Any):
    predefinito = {"default": k.pop("default")} if "default" in k else {}
    return mapped_column(_T(n), info=_i(etichetta, tipo="scelta", opzioni=list(opzioni), **k), **predefinito)


def _intero(etichetta: str, **k: Any):
    return mapped_column(Integer, info=_i(etichetta, **k))


def _ordine():
    return mapped_column(SmallInteger, info=_i("Ordine", aiuto="Posizione nel documento"))


def _anno():
    return mapped_column(SmallInteger, info=_i("Anno", minimo=2000, massimo=2100))


class Struttura(_Sistema, BaseDati):
    """Struttura del documento di strategia: una sede, o un suo padiglione valutato da solo."""

    __tablename__ = "pi_strutture"
    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Solo se la struttura è un padiglione valutato da solo")
    denominazione: Mapped[str] = _testo("Nome nel documento")
    tipologia: Mapped[str] = _scelta("Tipologia", TIPOLOGIE, aiuto="Decide le scadenze di legge")
    percorso: Mapped[str | None] = _scelta("Percorso di adeguamento", PERCORSI)
    superficie_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie m²"))
    posti_letto: Mapped[int | None] = _intero("Posti letto", aiuto="Vuoto: quelli della sede")
    stato: Mapped[str] = _scelta("Stato", STATI)
    step_raggiunto: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Step raggiunto", minimo=0, massimo=4))
    percentuale: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), info=_i(
        "Superficie adeguata %", aiuto="Vuota: calcolata dai lotti", minimo=0, massimo=100))
    data_scia_finale: Mapped[date | None] = mapped_column(Date, info=_i("SCIA finale"))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Prossima scadenza periodica", aiuto="Rinnovo di SCIA o CPI"))
    sgsa: Mapped[bool | None] = mapped_column(Boolean, info=_i("Soggetta a SGSA"))
    proprietario: Mapped[str | None] = _testo("Proprietario", 120, aiuto="Solo se l'immobile non è dell'ente")
    descrizione: Mapped[str | None] = _lungo("Testo per il documento", aiuto="Va nella colonna «Stato adeguamento» o nel paragrafo dell'ospedale")
    nel_documento: Mapped[bool] = mapped_column(Boolean, default=True, info=_i("Nel documento"))
    ordine: Mapped[int | None] = _ordine()


class Lotto(_Sistema, BaseDati):
    """Lotto o blocco della struttura, per la percentuale di superficie adeguata."""

    __tablename__ = "pi_lotti"
    id: Mapped[int] = _id()
    struttura_id: Mapped[int] = _fk("pi_strutture", "Struttura", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione")
    nome: Mapped[str] = _testo("Lotto o blocco")
    superficie_mq: Mapped[Decimal | None] = mapped_column(MQ, info=_i("Superficie m²"))
    adeguato: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Adeguato"))
    data_adeguamento: Mapped[date | None] = mapped_column(Date, info=_i("Adeguato il"))
    step_previsto: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Step previsto", minimo=1, massimo=4))
    descrizione: Mapped[str | None] = _lungo("Descrizione")


class Finanziamento(_Sistema, BaseDati):
    __tablename__ = "pi_finanziamenti"
    id: Mapped[int] = _id()
    nome: Mapped[str] = _testo("Finanziamento")
    codice: Mapped[str | None] = _testo("Codice", 60)
    fonte: Mapped[str | None] = _testo("Fonte", 150, aiuto="Es. Stato/Regione, PNRR, fondi di manutenzione")
    anno: Mapped[int | None] = _anno()
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo €"))
    stato: Mapped[str | None] = _scelta("Stato", STATI_FINANZIAMENTO)
    descrizione: Mapped[str | None] = _lungo("Descrizione")


class InterventoPI(_Sistema, BaseDati):
    """Lavori di adeguamento con costo e scadenza di legge a cui servono."""

    __tablename__ = "pi_interventi"
    id: Mapped[int] = _id()
    struttura_id: Mapped[int] = _fk("pi_strutture", "Struttura", nullable=False)
    lotto_id: Mapped[int | None] = _fk("pi_lotti", "Lotto")
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Intervento"))
    categoria: Mapped[str | None] = _scelta("Categoria", CATEGORIE_INTERVENTO)
    step: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Per lo step", aiuto="Vuoto: adeguamento completo", minimo=1, massimo=4))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo stimato €"))
    compreso_altrove: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Costo già in un'altra struttura", aiuto="Sì: non si somma nei totali"))
    stato: Mapped[str] = _scelta("Stato", STATI_INTERVENTO, default="Da programmare")
    data_prevista: Mapped[date | None] = mapped_column(Date, info=_i("Fine prevista"))
    finanziamento_id: Mapped[int | None] = _fk("pi_finanziamenti", "Finanziamento")
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")


class Incarico(_Sistema, BaseDati):
    """Incarico a un professionista antincendio."""

    __tablename__ = "pi_incarichi"
    id: Mapped[int] = _id()
    struttura_id: Mapped[int] = _fk("pi_strutture", "Struttura", nullable=False)
    oggetto: Mapped[str] = _testo("Oggetto", aiuto="Es. verifica con il Codice di prevenzione incendi, SCIA finale")
    professionista: Mapped[str | None] = _testo("Professionista", 150)
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    stato: Mapped[str] = _scelta("Stato", STATI_INCARICO, default="Affidato")
    data: Mapped[date | None] = mapped_column(Date, info=_i("Data"))


class Stima(_Sistema, BaseDati):
    """Importi comunicati ad altri (es. comitato regionale), accanto a quelli calcolati dagli interventi."""

    __tablename__ = "pi_stime"
    id: Mapped[int] = _id()
    anno: Mapped[int] = _anno()
    voce: Mapped[str] = _testo("Voce")
    tipologia: Mapped[str | None] = _scelta("Tipologia", ("Ospedali", "Territorio"))
    step: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Step", minimo=1, massimo=4))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo €"))
    destinatario: Mapped[str | None] = _testo("Comunicato a", 150)


class SpesaSGSA(_Sistema, BaseDati):
    __tablename__ = "pi_spese_sgsa"
    id: Mapped[int] = _id()
    anno: Mapped[int] = _anno()
    voce: Mapped[str] = _testo("Voce")
    previsto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Previsto € (IVA compresa)"))
    sostenuto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Sostenuto € (IVA compresa)"))
    descrizione: Mapped[str | None] = _lungo("Descrizione", aiuto="Es. ricompreso nel servizio di vigilanza")


class SquadraSede(_Sistema, BaseDati):
    """Struttura soggetta a SGSA: squadra antincendio e centro di gestione delle emergenze."""

    __tablename__ = "pi_sgsa"
    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    struttura_id: Mapped[int | None] = _fk("pi_strutture", "Struttura")
    denominazione: Mapped[str] = _testo("Nome nel documento")
    ospedale: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Ospedale", aiuto="Per i totali «Ospedali / Altre strutture»"))
    addetti_squadra: Mapped[int | None] = _intero("Addetti squadra (SQA)", minimo=0)
    tecnici_giorno: Mapped[int | None] = _intero("Tecnici di giorno", minimo=0)
    tecnici_notte: Mapped[int | None] = _intero("Tecnici di notte", minimo=0)
    sanitari_giorno: Mapped[int | None] = _intero("Sanitari/amministrativi di giorno", minimo=0)
    sanitari_notte: Mapped[int | None] = _intero("Sanitari/amministrativi di notte", minimo=0)
    addetti_compartimento: Mapped[int | None] = _intero("Addetti di compartimento", minimo=0)
    locale_cge: Mapped[str | None] = _testo("Locale CGE", aiuto="Centro di gestione delle emergenze")
    ordine: Mapped[int | None] = _ordine()


class Addetti(_Sistema, BaseDati):
    """Totale degli addetti antincendio designati, senza nomi."""

    __tablename__ = "pi_addetti"
    id: Mapped[int] = _id()
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    totale: Mapped[int] = _intero("Addetti designati", minimo=0)
    atto: Mapped[str | None] = _testo("Atto di designazione")


class Formazione(_Sistema, BaseDati):
    __tablename__ = "pi_formazione"
    id: Mapped[int] = _id()
    anno: Mapped[int] = _anno()
    tipo: Mapped[str] = _scelta("Tipo", TIPI_CORSO)
    corso: Mapped[str] = _testo("Corso")
    codice: Mapped[str | None] = _testo("Codice corso", 60)
    ore: Mapped[int | None] = _intero("Ore", minimo=0)
    edizioni_previste: Mapped[int | None] = _intero("Edizioni previste", minimo=0)
    edizioni_svolte: Mapped[int | None] = _intero("Edizioni svolte", minimo=0)
    costo_previsto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Costo previsto €"))
    costo_sostenuto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Costo sostenuto €"))


class PianoEmergenza(_Sistema, BaseDati):
    __tablename__ = "pi_piani_emergenza"
    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    revisione: Mapped[str | None] = _testo("Revisione", 20)
    data: Mapped[date | None] = mapped_column(Date, info=_i("Data"))
    atto: Mapped[str | None] = _testo("Determina di adozione")
    prossima_revisione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prossima revisione", aiuto="Facoltativa: solo se la comunica il servizio che gestisce i piani"))
    documento: Mapped[str | None] = _testo("Documento", 400, aiuto="Percorso del file")


class Evento(_Sistema, BaseDati):
    """Incendi e principi di incendio."""

    __tablename__ = "pi_eventi"
    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione")
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    gravita: Mapped[str | None] = _scelta("Gravità", GRAVITA)
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Che cosa è successo"))
    causa: Mapped[str | None] = _testo("Causa")
    gestione: Mapped[str | None] = _lungo("Come è stato gestito")
    segnalato_regione: Mapped[bool | None] = mapped_column(Boolean, info=_i("Inserito nel portale regionale"))


class ScadenzaLegge(_Sistema, BaseDati):
    """Scadenze del D.M. 19/3/2015 per tipologia e step, con le proroghe."""

    __tablename__ = "pi_scadenze_legge"
    __table_args__ = (UniqueConstraint("tipologia", "percorso", "step", name="uq_pi_scadenze_legge"),)
    id: Mapped[int] = _id()
    tipologia: Mapped[str] = _scelta("Tipologia", TIPOLOGIE)
    percorso: Mapped[str] = _testo("Percorso", 40, aiuto="Tutti, oppure «Progetto ante 2015»")
    step: Mapped[int] = mapped_column(SmallInteger, info=_i("Step", minimo=1, massimo=5))
    requisito: Mapped[str | None] = _testo("Requisito")
    percentuale: Mapped[int | None] = _intero("Superficie minima %", aiuto="Solo adeguamento per lotti")
    scadenza: Mapped[date] = mapped_column(Date, info=_i("Scadenza"))
    scadenza_precedente: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza prima della proroga"))
    norma: Mapped[str | None] = _testo("Fonte")
    da_verificare: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Da verificare"))


class Riferimento(_Sistema, BaseDati):
    __tablename__ = "pi_riferimenti"
    id: Mapped[int] = _id()
    tipo: Mapped[str] = _scelta("Tipo", TIPI_RIFERIMENTO)
    codice: Mapped[str] = _testo("Codice o estremi", 120)
    titolo: Mapped[str | None] = _testo("Titolo", 500)
    data: Mapped[date | None] = mapped_column(Date, info=_i("Data"))
    documento: Mapped[str | None] = _testo("Documento o indirizzo", 400)
    ordine: Mapped[int | None] = _ordine()


class Componente(_Sistema, BaseDati):
    """Gruppo di lavoro della prevenzione incendi."""

    __tablename__ = "pi_gruppo"
    id: Mapped[int] = _id()
    nome: Mapped[str] = _testo("Nome e cognome", 150, aiuto="Con il titolo, es. Ing. Maria Rossi")
    unita: Mapped[str | None] = _testo("Unità operativa")
    ruolo: Mapped[str] = _scelta("Ruolo", RUOLI_GRUPPO, default="Componente")
    utente: Mapped[str | None] = _testo("Utente di AURA", 100, aiuto="Si sceglie dal cognome: solo il RTA in carica firma il documento. "
                                        "RTA e utente li indica l'amministratore")
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    al: Mapped[date | None] = mapped_column(Date, info=_i("Al", aiuto="Vuoto se è nel gruppo"))
    ordine: Mapped[int | None] = _ordine()


class Edizione(_Sistema, BaseDati):
    """Edizione annuale del documento di strategia."""

    __tablename__ = "pi_edizioni"
    id: Mapped[int] = _id()
    anno: Mapped[int] = _anno()
    codice: Mapped[str | None] = _testo("Codice del documento", 40)
    revisione: Mapped[str | None] = _testo("Revisione", 10)
    data_revisione: Mapped[date | None] = mapped_column(Date, info=_i("Data della revisione"))
    titolo: Mapped[str | None] = _testo("Titolo")
    responsabile: Mapped[str | None] = _testo("Responsabile tecnico antincendio", 150)
    stato: Mapped[str] = _scelta("Stato", STATI_EDIZIONE, default="Bozza")
    data_firma: Mapped[date | None] = mapped_column(Date, info=_i("Firmata il"))
    documento: Mapped[str | None] = _testo("File firmato", 400, aiuto="Percorso del PDF")
    istantanea: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), info=_s("Dati al momento della firma"))


class TestoEdizione(_Sistema, BaseDati):
    """Paragrafo dell'edizione. Nel testo: {{segnaposto}} per i valori, [[tabella:nome]] su una riga per le tabelle."""

    __tablename__ = "pi_testi"
    id: Mapped[int] = _id()
    edizione_id: Mapped[int] = _fk("pi_edizioni", "Edizione", nullable=False)
    codice: Mapped[str] = _testo("Codice", 40, aiuto="Es. A3.1")
    titolo: Mapped[str] = _testo("Titolo")
    livello: Mapped[int] = mapped_column(SmallInteger, default=1, info=_i("Livello", minimo=1, massimo=4))
    testo: Mapped[str | None] = _lungo("Testo")
    ordine: Mapped[int | None] = _ordine()


@dataclass(frozen=True)
class TabellaPI:
    modello: type
    scheda: str  # permesso: prevenzione_incendi.<scheda>
    ordine: str = "id"
    etichetta: Callable[[Any], str] = lambda o: str(o.id)
    sola_lettura: bool = False


def _voci(*campi: str) -> Callable[[Any], str]:
    return lambda o: " – ".join(str(v) for c in campi if (v := getattr(o, c)) not in (None, ""))


TABELLE: dict[str, TabellaPI] = {
    "pi_strutture": TabellaPI(Struttura, "adeguamento", "ordine", _voci("denominazione")),
    "pi_lotti": TabellaPI(Lotto, "adeguamento", "nome", _voci("nome")),
    "pi_interventi": TabellaPI(InterventoPI, "adeguamento", "struttura_id", lambda o: (o.descrizione or "")[:90]),
    "pi_incarichi": TabellaPI(Incarico, "adeguamento", "struttura_id", _voci("oggetto", "professionista")),
    "pi_finanziamenti": TabellaPI(Finanziamento, "programma", "anno", _voci("nome", "codice")),
    "pi_stime": TabellaPI(Stima, "programma", "anno", _voci("voce", "anno")),
    "pi_spese_sgsa": TabellaPI(SpesaSGSA, "programma", "anno", _voci("voce", "anno")),
    "pi_sgsa": TabellaPI(SquadraSede, "squadra", "ordine", _voci("denominazione")),
    "pi_addetti": TabellaPI(Addetti, "squadra", "data", _voci("data", "totale")),
    "pi_formazione": TabellaPI(Formazione, "squadra", "anno", _voci("corso", "anno")),
    "pi_piani_emergenza": TabellaPI(PianoEmergenza, "squadra", "sede_id", _voci("revisione", "data")),
    "pi_eventi": TabellaPI(Evento, "squadra", "data", _voci("data", "gravita")),
    "pi_scadenze_legge": TabellaPI(ScadenzaLegge, "riferimenti", "scadenza", _voci("tipologia", "step")),
    "pi_riferimenti": TabellaPI(Riferimento, "riferimenti", "ordine", _voci("codice", "titolo")),
    "pi_gruppo": TabellaPI(Componente, "riferimenti", "ordine", _voci("nome", "ruolo")),
    "pi_edizioni": TabellaPI(Edizione, "documento", "anno", _voci("anno", "revisione")),
    "pi_testi": TabellaPI(TestoEdizione, "documento", "ordine", _voci("codice", "titolo")),
}


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    """Regole prima di salvare (common/prevenzione_incendi/regole.py, se la tabella ne ha)."""
    from common.prevenzione_incendi import regole

    return await regole.prepara(sessione, tabella, valori, attuale)


async def prima_di_eliminare(sessione, tabella: str, o) -> None:
    from common.prevenzione_incendi import regole

    await regole.prima_di_eliminare(sessione, tabella, o)
