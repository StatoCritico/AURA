"""Energia – pratiche con il GSE: convenzioni (SSP, RID, Conto energia II-V, Conto termico, CER), domande di Conto
termico e pratiche annuali di Cogenerazione ad Alto Rendimento (migrazione 0146).

Ogni convenzione e ogni domanda di Conto termico dice se riguarda l'attività istituzionale o quella commerciale.
Le scadenze del GSE non si calcolano: sono date che scrive l'ufficio.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.importa import pod as leggi_pod
from common.energia.registro import RegolaViolata, Sezione, Tabella
from common.energia.riferimenti import attivi, finale, impianti, in_ordine, nome_impianto, rif
from common.nocobase.modelli import IMPORTO, BaseNocobase, _fk, _i, _id, _Sistema

TIPI = ("SSP", "RID", "Conto energia II", "Conto energia III", "Conto energia IV", "Conto energia V", "Conto termico",
        "TIP/CER", "Altro")  # fmt: skip
ATTIVITA = ("istituzionale", "commerciale")
STATI_CONVENZIONE = ("in attivazione", "attiva", "sospesa", "scaduta", "risolta")
VERSIONI = ("2.0", "3.0")
MODALITA = ("accesso diretto", "prenotazione")
STATI_CONTO_TERMICO = ("da preparare", "inviata", "in istruttoria", "integrazioni richieste", "ammessa", "in erogazione",
                       "conclusa", "respinta", "annullata")  # fmt: skip
STATI_CAR = ("da preparare", "inviata", "in istruttoria", "integrazioni richieste", "riconosciuta", "non riconosciuta")
ENERGIA = Numeric(14, 3)
_CARTELLA = "Percorso della cartella con i documenti"


def _attivita() -> Any:
    return mapped_column(String(15), info=_i("Attività", tipo="scelta", opzioni=list(ATTIVITA),
                                             aiuto="Istituzionale o commerciale"))  # fmt: skip


class ConvenzioneGse(_Sistema, BaseNocobase):
    """Convenzione con il GSE."""

    __tablename__ = "energia_gse_convenzioni"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(20), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI), aiuto=(
        "SSP scambio sul posto, RID ritiro dedicato, TIP/CER tariffa della comunità energetica")))
    numero: Mapped[str | None] = mapped_column(String(40), info=_i("N. convenzione"))
    impianto_id: Mapped[int | None] = rif("energia_impianti", "Impianto", aiuto="Se vuoti, sede e POD si prendono dall'impianto")
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    pod: Mapped[str | None] = mapped_column(String(15), info=_i("POD"))
    attivita: Mapped[str | None] = _attivita()
    decorrenza: Mapped[date | None] = mapped_column(Date, info=_i("Decorrenza"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza"))
    tariffa: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), info=_i(
        "Tariffa €/kWh", aiuto="Solo se la convenzione ne riporta una fissa"))
    stato: Mapped[str] = mapped_column(String(20), default="attiva", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_CONVENZIONE)))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella documenti", aiuto=_CARTELLA))


class ContoTermico(_Sistema, BaseNocobase):
    """Domanda di incentivo del Conto termico."""

    __tablename__ = "energia_gse_conto_termico"

    id: Mapped[int] = _id()
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    versione: Mapped[str | None] = mapped_column(String(3), info=_i("Conto termico", tipo="scelta", opzioni=list(VERSIONI)))
    intervento_codice: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Codice intervento", aiuto="Come nelle regole applicative (es. 1.A)"))
    intervento: Mapped[str] = mapped_column(String(255), info=_i("Intervento"))
    modalita: Mapped[str | None] = mapped_column(String(20), info=_i("Modalità", tipo="scelta", opzioni=list(MODALITA)))
    codice_richiesta: Mapped[str | None] = mapped_column(String(40), info=_i("Codice richiesta GSE"))
    stato: Mapped[str] = mapped_column(String(25), default="da preparare", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_CONTO_TERMICO)))
    attivita: Mapped[str | None] = _attivita()
    data_invio: Mapped[date | None] = mapped_column(Date, info=_i("Invio"))
    data_ammissione: Mapped[date | None] = mapped_column(Date, info=_i("Ammissione"))
    data_avvio_lavori: Mapped[date | None] = mapped_column(Date, info=_i("Avvio lavori"))
    data_fine_lavori: Mapped[date | None] = mapped_column(Date, info=_i("Fine lavori"))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prossima scadenza", aiuto="La scrive l'ufficio: AURA non la calcola"))
    scadenza_descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Che cosa scade"))
    spesa_ammissibile: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Spesa ammissibile €"))
    incentivo_richiesto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Incentivo richiesto €"))
    incentivo_riconosciuto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Incentivo riconosciuto €"))
    rate: Mapped[int | None] = mapped_column(SmallInteger, info=_i("N. rate", minimo=1, massimo=30))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella documenti", aiuto=_CARTELLA))


class PraticaCar(_Sistema, BaseNocobase):
    """Pratica annuale di Cogenerazione ad Alto Rendimento di un impianto."""

    __tablename__ = "energia_gse_car"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = rif("energia_impianti", "Impianto", nullable=False)
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno di produzione", minimo=2000, massimo=2100))
    anno_avvio_pratica: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Anno di avvio della pratica", minimo=2000, massimo=2100, aiuto="Se vuoto, quello della pratica CB dell'impianto"))
    energia_elettrica_mwh: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i("Energia elettrica prodotta MWh"))
    calore_utile_mwh: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i("Calore utile MWh"))
    gas_smc: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i("Gas Smc"))
    pes: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i(
        "PES %", aiuto="Risparmio di energia primaria, dal calcolo della pratica"))
    car: Mapped[bool | None] = mapped_column(Boolean, info=_i("CAR", aiuto="Qualifica di alto rendimento riconosciuta per l'anno"))
    certificati_bianchi: Mapped[int | None] = mapped_column(Integer, info=_i(
        "Certificati bianchi", aiuto="Numero di titoli (TEE)", minimo=0))
    stato: Mapped[str] = mapped_column(String(25), default="da preparare", info=_i("Stato", tipo="scelta", opzioni=list(STATI_CAR)))
    data_invio: Mapped[date | None] = mapped_column(Date, info=_i("Invio"))
    data_esito: Mapped[date | None] = mapped_column(Date, info=_i("Esito del GSE"))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella documenti", aiuto=_CARTELLA))


TABELLE: dict[str, Tabella] = {
    "energia_gse_convenzioni": Tabella(ConvenzioneGse, "gse", "tipo", lambda o: f"{o.tipo} {o.numero or 'senza numero'}"),
    "energia_gse_conto_termico": Tabella(
        ContoTermico, "gse", "id", lambda o: f"{o.codice_richiesta or 'Conto termico'} – {o.intervento}"),
    "energia_gse_car": Tabella(PraticaCar, "gse", "anno", lambda o: f"CAR {o.anno}"),
}


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    v = dict(valori)
    if tabella == "energia_gse_convenzioni":
        in_ordine(finale(v, attuale, "decorrenza"), finale(v, attuale, "scadenza"), "La scadenza è precedente alla decorrenza")
        if v.get("pod"):
            v["pod"] = leggi_pod(v["pod"])
            if v["pod"] is None:
                raise RegolaViolata("POD non valido: IT, 3 cifre, E, 8 cifre (es. IT001E00000001)")
        if v.get("impianto_id"):
            im = (await impianti(sessione, lambda m: m.id == v["impianto_id"])).get(v["impianto_id"])
            for campo in ("sede_id", "pod"):
                if im is not None and finale(v, attuale, campo) is None and getattr(im, campo):
                    v[campo] = getattr(im, campo)
    elif tabella == "energia_gse_conto_termico":
        in_ordine(finale(v, attuale, "data_avvio_lavori"), finale(v, attuale, "data_fine_lavori"),
                  "La fine dei lavori è precedente all'avvio")
        in_ordine(finale(v, attuale, "data_invio"), finale(v, attuale, "data_ammissione"), "L'ammissione è precedente all'invio")
    elif tabella == "energia_gse_car":
        in_ordine(finale(v, attuale, "data_invio"), finale(v, attuale, "data_esito"), "L'esito è precedente all'invio")
        impianto_id, anno = finale(v, attuale, "impianto_id"), finale(v, attuale, "anno")
        altra = [] if attuale is None else [lambda m: m.id != attuale.id]
        if await attivi(sessione, tabella, lambda m: m.impianto_id == impianto_id, lambda m: m.anno == anno, *altra):
            raise RegolaViolata(f"La pratica CAR {anno} di questo impianto c'è già")
        if attuale is None and v.get("anno_avvio_pratica") is None:
            im = (await impianti(sessione, lambda m: m.id == impianto_id)).get(impianto_id)
            if im is not None and im.anno_pratica_cb:
                v["anno_avvio_pratica"] = im.anno_pratica_cb
    return v


async def scheda_sede(sessione, sede) -> list[Sezione]:
    oggi = date.today()
    miei = await impianti(sessione, lambda m: m.sede_id == sede.id)
    ids = list(miei)
    uscita = []
    if conv := await attivi(sessione, "energia_gse_convenzioni", lambda m: (m.sede_id == sede.id) | m.impianto_id.in_(ids)):
        scadute = sum(c.stato == "attiva" and c.scadenza is not None and c.scadenza < oggi for c in conv)
        senza = sum(c.attivita is None for c in conv)
        avvisi = ([f"{scadute} segnate attive ma con la scadenza passata"] if scadute else []) + (
            [f"{senza} senza indicazione istituzionale/commerciale"] if senza else [])
        uscita.append(Sezione(
            "Convenzioni GSE", "gse", "attenzione" if avvisi else "ok", "; ".join(avvisi) or None,
            colonne=["Tipo", "Numero", "Impianto", "POD", "Attività", "Decorrenza", "Scadenza", "Stato"],
            righe=[[c.tipo, c.numero, nome_impianto(miei.get(c.impianto_id)), c.pod, c.attivita, c.decorrenza, c.scadenza, c.stato]
                   for c in conv]))  # fmt: skip
    if ct := await attivi(sessione, "energia_gse_conto_termico", lambda m: m.sede_id == sede.id):
        passate = [c for c in ct if c.prossima_scadenza and c.prossima_scadenza < oggi
                   and c.stato not in ("conclusa", "respinta", "annullata")]  # fmt: skip
        uscita.append(Sezione(
            "Conto termico", "gse", "attenzione" if passate else "informazione",
            f"{len(passate)} con la scadenza passata" if passate else None,
            colonne=["Versione", "Intervento", "Richiesta", "Stato", "Attività", "Incentivo riconosciuto €", "Prossima scadenza"],
            righe=[[c.versione, " ".join(x for x in (c.intervento_codice, c.intervento) if x), c.codice_richiesta, c.stato,
                    c.attivita, c.incentivo_riconosciuto, c.prossima_scadenza] for c in ct]))  # fmt: skip
    if car := await attivi(sessione, "energia_gse_car", lambda m: m.impianto_id.in_(ids)) if ids else []:
        car.sort(key=lambda c: (-c.anno, c.impianto_id))
        uscita.append(Sezione(
            "Cogenerazione ad Alto Rendimento", "gse",
            colonne=["Anno", "Impianto", "Energia elettrica MWh", "Calore utile MWh", "PES %", "CAR", "Certificati bianchi", "Stato"],
            righe=[[c.anno, nome_impianto(miei.get(c.impianto_id)), c.energia_elettrica_mwh, c.calore_utile_mwh, c.pes, c.car,
                    c.certificati_bianchi, c.stato] for c in car]))  # fmt: skip
    return uscita
