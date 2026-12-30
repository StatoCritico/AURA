"""Energia – adempimenti verso ARERA dell'ente come produttore di energia elettrica (migrazione 0147): anagrafica
operatori, scadenze (indagine annuale, contributo di funzionamento, separazione contabile), dati annuali di produzione.

Fonti (consultate il 23/12/2026 su arera.it):
- Anagrafica operatori: allegato A alla deliberazione 102/2022/R/com (variazioni entro 15 giorni; comma 4.2: esonero dei
  produttori fino a 100 kW complessivi) e «Manuale AO 2026» (l'esonero chiede anche nessun'altra attività nei settori
  di ARERA e la registrazione su GAUDÌ);
- indagine produttori: comunicato «Indagine annuale sui settori regolati» 2026 e manuale 2026 dei produttori (kWh interi,
  generazione lorda ai morsetti e netta degli ausiliari; autoconsumi più cessioni = generazione netta totale; per il
  fotovoltaico, a potenza netta uguale alla lorda corrisponde generazione netta uguale alla lorda);
- contributo 2026: deliberazione 382/2026/A. AURA tiene solo i dati per compilare i modelli: lo calcola il portale di ARERA
  (ufficio, 23/12/2026).
Regole di anni successivi: da verificare ogni anno. Qui non ci sono codici fiscali di persone né documenti di identità.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.registro import RegolaViolata, Sezione, Tabella, testo
from common.energia.riferimenti import attivi, finale, impianti, in_ordine, nome_impianto, rif
from common.dati_ente.modelli import IMPORTO, BaseDati, _i, _id, _Sistema
from common.patrimonio.in_costruzione import esclusioni

GIORNI_VARIAZIONE = 15
SOGLIA_ESONERO_KW = 100
SEZIONI = ("operatore", "attività", "legale rappresentante", "delegato")
INDAGINE, CONTRIBUTO, COMUNICAZIONE, SEPARAZIONE = (
    "indagine produttori", "contributo", "comunicazione contributo", "separazione contabile")  # fmt: skip
TIPI = (INDAGINE, CONTRIBUTO, COMUNICAZIONE, SEPARAZIONE, "altro")
STATI = ("da verificare", "da fare", "in corso", "inviato", "non dovuto")
CHIUSI = ("inviato", "non dovuto")
KWH = Numeric(16, 0)
KW = Numeric(12, 3)
_CODICE_FISCALE = re.compile(r"\b[A-Z]{6}[0-9LMNP-V]{2}[A-Z][0-9LMNP-V]{2}[A-Z][0-9LMNP-V]{3}[A-Z]\b", re.I)


class AnagraficaArera(_Sistema, BaseDati):
    """Dato dell'ente nell'Anagrafica operatori di ARERA."""

    __tablename__ = "energia_arera_anagrafica"

    id: Mapped[int] = _id()
    sezione: Mapped[str] = mapped_column(String(25), info=_i("Sezione", tipo="scelta", opzioni=list(SEZIONI)))
    denominazione: Mapped[str] = mapped_column(String(200), info=_i(
        "Denominazione", aiuto="Ragione sociale, attività dichiarata o nome e cognome. Senza codice fiscale né documenti"))
    dettaglio: Mapped[str | None] = mapped_column(Text, info=_i("Dettaglio", aiuto="Es. identificativo operatore, raccolte delegate"))
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    al: Mapped[date | None] = mapped_column(Date, info=_i("Al"))
    data_variazione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Ultima variazione", aiuto="Giorno in cui la variazione è certa e conosciuta: da qui decorrono i 15 giorni"))
    termine_comunicazione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Termine per comunicarla", sola_lettura=True, aiuto="Ultima variazione + 15 giorni"))
    data_comunicazione: Mapped[date | None] = mapped_column(Date, info=_i("Comunicata il"))
    ricevuta: Mapped[str | None] = mapped_column(String(255), info=_i("Ricevuta"))


class AdempimentoArera(_Sistema, BaseDati):
    """Scadenza verso ARERA (indagine annuale, contributo, separazione contabile)."""

    __tablename__ = "energia_arera_adempimenti"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(30), info=_i("Adempimento", tipo="scelta", opzioni=list(TIPI)))
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i(
        "Anno", minimo=2000, massimo=2100, aiuto="Anno dell'adempimento; i dati sono di norma dell'anno prima"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    apertura: Mapped[date | None] = mapped_column(Date, info=_i("Apertura"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza"))
    stato: Mapped[str] = mapped_column(String(20), default="da fare", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    data_invio: Mapped[date | None] = mapped_column(Date, info=_i("Inviato o versato il"))
    ricevuta: Mapped[str | None] = mapped_column(String(255), info=_i("Ricevuta", aiuto="Protocollo, CRO o percorso del file"))
    ricavi_a1: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Ricavi A1 €", aiuto="Solo contributo: ricavi del settore elettrico, voce A1"))
    ricavi_a5: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Ricavi A5 €", aiuto="Solo contributo: altri ricavi del settore elettrico, voce A5"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Importo €", aiuto="Quello calcolato dal portale di ARERA: AURA non lo calcola"))
    fonte: Mapped[str | None] = mapped_column(String(255), info=_i("Fonte della scadenza"))


class ProduzioneArera(_Sistema, BaseDati):
    """Dati annuali di produzione di un impianto per l'indagine di ARERA."""

    __tablename__ = "energia_arera_produzioni"

    id: Mapped[int] = _id()
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno dei dati", minimo=2000, massimo=2100))
    impianto_id: Mapped[int] = rif("energia_impianti", "Impianto", nullable=False)
    stato_impianto: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Impianto nell'anno", tipo="scelta", opzioni=["attivo", "fermo"], aiuto="Fermo: mai disponibile nell'anno"))
    potenza_lorda_kw: Mapped[Decimal | None] = mapped_column(KW, info=_i("Potenza lorda kW", aiuto="Installata al 31/12"))
    potenza_netta_kw: Mapped[Decimal | None] = mapped_column(KW, info=_i("Potenza netta kW"))
    generazione_lorda_kwh: Mapped[Decimal | None] = mapped_column(KWH, info=_i(
        "Generazione lorda kWh", aiuto="Ai morsetti dei generatori"))
    generazione_netta_kwh: Mapped[Decimal | None] = mapped_column(KWH, info=_i(
        "Generazione netta kWh", aiuto="Tolti i servizi ausiliari e le perdite dei trasformatori di centrale"))
    combustibile: Mapped[str | None] = mapped_column(String(60), info=_i("Combustibile"))
    combustibile_quantita: Mapped[Decimal | None] = mapped_column(Numeric(16, 1), info=_i(
        "Quantità di combustibile", aiuto="m³ per i gassosi, tonnellate per solidi e liquidi"))
    autoconsumi_kwh: Mapped[Decimal | None] = mapped_column(KWH, info=_i("Autoconsumi kWh"))
    immissioni_kwh: Mapped[Decimal | None] = mapped_column(KWH, info=_i(
        "Immissioni e cessioni kWh", aiuto="Energia ceduta: GSE, contratti, rete"))


TABELLE: dict[str, Tabella] = {
    "energia_arera_anagrafica": Tabella(AnagraficaArera, "arera", "sezione", lambda o: f"{o.sezione}: {o.denominazione}"),
    "energia_arera_adempimenti": Tabella(AdempimentoArera, "arera", "scadenza", lambda o: f"{o.tipo} {o.anno}"),
    "energia_arera_produzioni": Tabella(ProduzioneArera, "arera", "anno", lambda o: f"produzione {o.anno}"),
}


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    v = dict(valori)
    if tabella == "energia_arera_anagrafica":
        if any(_CODICE_FISCALE.search(str(v.get(c) or "")) for c in ("denominazione", "dettaglio", "ricevuta", "note")):
            raise RegolaViolata("Qui non si scrivono codici fiscali di persone: basta il nome")
        in_ordine(finale(v, attuale, "dal"), finale(v, attuale, "al"), "«Al» è precedente a «Dal»")
        if "data_variazione" in v:
            giorno = v["data_variazione"]
            v["termine_comunicazione"] = giorno + timedelta(days=GIORNI_VARIAZIONE) if giorno else None
            # una variazione nuova è da comunicare: la comunicazione registrata era della precedente
            if attuale is not None and "data_comunicazione" not in v and giorno and attuale.data_comunicazione \
                    and attuale.data_comunicazione < giorno:
                v["data_comunicazione"] = None
    elif tabella == "energia_arera_adempimenti":
        in_ordine(finale(v, attuale, "apertura"), finale(v, attuale, "scadenza"), "La scadenza è precedente all'apertura")
        if v.get("data_invio") and "stato" not in v and (attuale is None or attuale.stato not in CHIUSI):
            v["stato"] = "inviato"
    elif tabella == "energia_arera_produzioni":
        impianto_id, anno = finale(v, attuale, "impianto_id"), finale(v, attuale, "anno")
        altra = [] if attuale is None else [lambda m: m.id != attuale.id]
        if await attivi(sessione, tabella, lambda m: m.impianto_id == impianto_id, lambda m: m.anno == anno, *altra):
            raise RegolaViolata(f"I dati {anno} di questo impianto ci sono già")
        for c in ("potenza_lorda_kw", "potenza_netta_kw", "generazione_lorda_kwh", "generazione_netta_kwh",
                  "combustibile_quantita", "autoconsumi_kwh", "immissioni_kwh"):  # fmt: skip
            if v.get(c) is not None and v[c] < 0:
                raise RegolaViolata("Potenze ed energie non possono essere negative")
    return v


def controlla(p, impianto=None) -> list[str]:
    """Incoerenze e dati mancanti di una riga di produzione (elenco vuoto = a posto)."""
    if p.stato_impianto == "fermo":
        prodotto = (p.generazione_lorda_kwh or 0) + (p.generazione_netta_kwh or 0)
        return ["impianto fermo ma con generazione"] if prodotto else []
    uscita = [f"manca {n}" for n, v in (
        ("la potenza lorda", p.potenza_lorda_kw), ("la potenza netta", p.potenza_netta_kw),
        ("la generazione lorda", p.generazione_lorda_kwh), ("la generazione netta", p.generazione_netta_kwh),
        ("l'autoconsumo", p.autoconsumi_kwh), ("l'energia immessa o ceduta", p.immissioni_kwh)) if v is None]  # fmt: skip
    pl, pn, gl, gn = p.potenza_lorda_kw, p.potenza_netta_kw, p.generazione_lorda_kwh, p.generazione_netta_kwh
    if pl is not None and pn is not None and pn > pl:
        uscita.append("potenza netta maggiore della lorda")
    if gl is not None and gn is not None and gn > gl:
        uscita.append("generazione netta maggiore della lorda")
    if gl is not None and pl and gl > pl * 8784:
        uscita.append("generazione superiore a quella possibile con questa potenza in un anno")
    if None not in (gn, p.autoconsumi_kwh, p.immissioni_kwh) and abs(gn - p.autoconsumi_kwh - p.immissioni_kwh) > 1:
        diff = gn - p.autoconsumi_kwh - p.immissioni_kwh
        uscita.append(f"autoconsumi più immissioni diversi dalla generazione netta ({testo(Decimal(diff))} kWh)")
    tipo = getattr(impianto, "tipo", None)
    if tipo == "Fotovoltaico" and None not in (pl, pn, gl, gn) and pl == pn and gl != gn:
        uscita.append("fotovoltaico con potenza netta uguale alla lorda: anche la generazione deve esserlo")
    if tipo in ("Cogenerazione", "Trigenerazione") and gl and p.combustibile_quantita is None:
        uscita.append("manca la quantità di combustibile")
    archivio = getattr(impianto, "potenza_kw", None)
    if archivio and pl and abs(pl - archivio) > Decimal(str(archivio)) * Decimal("0.05"):
        uscita.append(f"potenza lorda diversa da quella in Autoproduzione ({testo(archivio)} kW)")
    return uscita


async def _in_esercizio(sessione, anno: int | None = None) -> dict[int, Any]:
    tutti = await impianti(sessione, lambda m: m.stato == "esercizio")
    return {i: o for i, o in tutti.items() if anno is None or o.data_esercizio is None or o.data_esercizio.year <= anno}


async def produzioni(sessione, anno: int) -> dict[str, Any]:
    """Righe di produzione dell'anno con i controlli, gli impianti in esercizio senza dati e i totali dell'ente. Senza gli
    impianti delle sedi in costruzione (`in_costruzione`: quante e quali)."""
    es = await esclusioni(sessione)
    archivio = await impianti(sessione)
    righe = es.filtra(await attivi(sessione, "energia_arera_produzioni", lambda m: m.anno == anno),
                      lambda p: getattr(archivio.get(p.impianto_id), "sede_id", None),
                      lambda p: getattr(archivio.get(p.impianto_id), "padiglione_id", None))  # fmt: skip
    righe.sort(key=lambda p: nome_impianto(archivio.get(p.impianto_id)).lower())
    presenti = {p.impianto_id for p in righe}
    return {
        "anno": anno,
        "righe": [{"riga": p, "impianto": archivio.get(p.impianto_id), "controlli": controlla(p, archivio.get(p.impianto_id))}
                  for p in righe],
        "mancanti": [o for i, o in (await _in_esercizio(sessione, anno)).items() if i not in presenti and es.tiene(o.sede_id, o.padiglione_id)],
        "in_costruzione": es.come_dict(),
        "totali": {c: sum((getattr(p, c) or Decimal(0) for p in righe), Decimal(0)) for c in (
            "potenza_lorda_kw", "generazione_lorda_kwh", "generazione_netta_kwh", "autoconsumi_kwh", "immissioni_kwh")},
    }  # fmt: skip


async def riepilogo(sessione, oggi: date | None = None) -> dict[str, Any]:
    """Potenza in esercizio (per l'esonero dall'anagrafica), scadenze aperte e variazioni da comunicare."""
    oggi = oggi or date.today()
    es = await esclusioni(sessione)
    attivi_ora = es.filtra((await _in_esercizio(sessione)).values())
    potenza = sum((o.potenza_kw or Decimal(0) for o in attivi_ora), Decimal(0))
    aperti = [a for a in await attivi(sessione, "energia_arera_adempimenti") if a.stato not in CHIUSI and a.scadenza]
    aperti.sort(key=lambda a: a.scadenza)
    variazioni = [a for a in await attivi(sessione, "energia_arera_anagrafica")
                  if a.termine_comunicazione and not a.data_comunicazione]
    variazioni.sort(key=lambda a: a.termine_comunicazione)
    return {
        "potenza_kw": float(potenza), "impianti": len(attivi_ora), "senza_potenza": sum(o.potenza_kw is None for o in attivi_ora),
        "in_costruzione": es.come_dict(),
        "soglia_esonero_kw": SOGLIA_ESONERO_KW, "oltre_soglia": potenza > SOGLIA_ESONERO_KW,
        "scadenze": [{"id": a.id, "tipo": a.tipo, "anno": a.anno, "scadenza": a.scadenza.isoformat(), "stato": a.stato,
                      "importo": None if a.importo is None else float(a.importo),
                      "giorni": (a.scadenza - oggi).days} for a in aperti],
        "variazioni": [{"id": a.id, "voce": f"{a.sezione}: {a.denominazione}", "termine": a.termine_comunicazione.isoformat(),
                        "giorni": (a.termine_comunicazione - oggi).days} for a in variazioni],
    }  # fmt: skip


async def scheda_sede(sessione, sede) -> list[Sezione]:
    miei = await impianti(sessione, lambda m: m.sede_id == sede.id)
    if not miei:
        return []
    righe = await attivi(sessione, "energia_arera_produzioni", lambda m: m.impianto_id.in_(list(miei)))
    if not righe:
        return []
    ultimo = max(p.anno for p in righe)
    righe = [p for p in righe if p.anno == ultimo]
    problemi = sum(bool(controlla(p, miei[p.impianto_id])) for p in righe)
    return [Sezione(f"Produzione {ultimo} per ARERA", "arera", "attenzione" if problemi else "ok",
                    f"{problemi} impianti con dati da completare o correggere" if problemi else None,
                    colonne=["Impianto", "Generazione lorda kWh", "Generazione netta kWh", "Autoconsumi kWh", "Immissioni kWh"],
                    righe=[[nome_impianto(miei[p.impianto_id]), p.generazione_lorda_kwh, p.generazione_netta_kwh, p.autoconsumi_kwh,
                            p.immissioni_kwh] for p in righe])]  # fmt: skip
