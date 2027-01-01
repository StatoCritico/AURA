"""BIM → Gestione informativa (progettazione/aura_bim_informativa.md): obbligo, capitolato, confronto delle offerte, piano e consegne.

Qui stanno le regole e i calcoli, senza database. Le soglie, gli adempimenti e il modello del capitolato sono in
dati/informativa.yaml. AURA non dà punteggi alle offerte e non dichiara un obbligo se manca un dato che può cambiare la risposta."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from functools import cache
from itertools import product
from pathlib import Path
from typing import Any

import yaml

from common.bim.ontologia import Ontologia
from common.prevenzione_incendi import documento_docx as W

DATI = Path(__file__).with_name("dati") / "informativa.yaml"

BOZZA, APPROVATO, SUPERATO = "bozza", "approvato", "superato"
STATI_CAPITOLATO = {BOZZA: "Bozza", APPROVATO: "Approvato", SUPERATO: "Superato"}
STATI_ADEMPIMENTO = {"da_fare": "Da fare", "in_corso": "In corso", "fatto": "Fatto", "non_dovuto": "Non dovuto"}
DIFFERENZE = {"da_vedere": "Da esaminare", "uguale": "Corrisponde", "diverso": "Diverso", "manca": "Manca", "non_serve": "Non serve"}
MAX_LIVELLI = 2000
DA_COMPLETARE = re.compile(r"\[da completare[^\]]*\]", re.I)


class InformativaNonValida(ValueError):
    """Messaggio per l'utente."""


@cache
def modello() -> dict[str, Any]:
    return yaml.safe_load(DATI.read_text(encoding="utf-8"))


# --- il BIM è obbligatorio? -------------------------------------------------------------------------------------

NUOVA, ESISTENTE, MANUTENZIONE, SENZA_LAVORI = "nuova", "esistente", "manutenzione", "senza_lavori"
TIPI = {NUOVA: "Nuova costruzione", ESISTENTE: "Intervento su una costruzione esistente", MANUTENZIONE: "Manutenzione ordinaria o straordinaria",
        SENZA_LAVORI: "Fornitura o servizio senza progettazione né lavori"}  # fmt: skip
SI, NO, NON_VERIFICABILE = "obbligatorio", "non_obbligatorio", "non_verificabile"
ESITI = {SI: "Obbligatorio", NO: "Non obbligatorio", NON_VERIFICABILE: "Non verificabile"}
ART43 = "D.Lgs. 36/2023, art. 43, comma 1"
FACOLTA = "D.Lgs. 36/2023, art. 43, comma 2"
DEROGA = "D.Lgs. 36/2023, art. 225-bis, comma 2"
DEROGA_AL = date(2024, 12, 31)
NOMI = {"tipo_intervento": "tipo di intervento", "importo_lavori": "costo presunto dei lavori", "data_avvio": "data di avvio della procedura",
        "bene_culturale": "se l'edificio è un bene culturale", "gia_digitale": "se l'opera è già stata eseguita con la gestione informativa digitale",
        "docfap_2024": "se il procedimento era già avviato, con il documento di fattibilità delle alternative, al 31/12/2024"}  # fmt: skip


@dataclass(frozen=True)
class Caso:
    tipo_intervento: str | None = None
    importo_lavori: Decimal | None = None
    data_avvio: date | None = None
    bene_culturale: bool | None = None
    gia_digitale: bool | None = None
    docfap_2024: bool | None = None


def euro(v: Decimal | int) -> str:
    return f"{Decimal(v):,.2f}".replace(",", "x").replace(".", ",").replace("x", ".").removesuffix(",00") + " euro"


def soglia_ue(giorno: date) -> dict[str, Any] | None:
    return next((s for s in modello()["obbligo"]["soglie_ue"] if s["dal"] <= giorno <= s["al"]), None)


def _regola(c: Caso) -> tuple[str, str, str]:
    """(esito, motivo, riferimento) con tutti i dati presenti."""
    o = modello()["obbligo"]
    if c.tipo_intervento == SENZA_LAVORI:
        return NO, "La regola riguarda la progettazione e la realizzazione di opere: questo affidamento non ne comprende.", ART43
    if c.data_avvio < o["dal"]:
        return (NON_VERIFICABILE, f"L'obbligo dell'art. 43 vale dal {o['dal']:%d/%m/%Y}. Per le procedure avviate prima valevano altre regole "
                "(d.m. 560/2017), che AURA non controlla.", ART43)  # fmt: skip
    if c.tipo_intervento == MANUTENZIONE and not c.gia_digitale:
        return NO, "La manutenzione ordinaria e straordinaria è esclusa, perché l'opera non è stata eseguita con la gestione informativa digitale.", ART43
    ue = soglia_ue(c.data_avvio)
    soglia, fonte = Decimal(o["soglia"]), ""
    if c.bene_culturale:
        if ue is None:
            return (NON_VERIFICABILE, f"Per i beni culturali vale la soglia europea dell'art. 14, comma 1, lett. a): AURA non ha quella in vigore il "
                    f"{c.data_avvio:%d/%m/%Y}.", ART43)  # fmt: skip
        soglia, fonte = Decimal(ue["importo"]), f", la soglia europea per gli edifici che sono beni culturali ({ue['fonte']})"
    if c.importo_lavori <= soglia:
        return NO, f"Il costo presunto dei lavori ({euro(c.importo_lavori)}) non supera {euro(soglia)}{fonte}.", f"{ART43} e comma 2"
    if c.docfap_2024:
        ue = soglia_ue(DEROGA_AL)  # i procedimenti «già avviati» si guardano a quella data
        if c.importo_lavori > ue["importo"]:
            return (NO, "Il procedimento supera la soglia europea, era già avviato al 31/12/2024 e aveva il documento di fattibilità delle "
                    "alternative progettuali: si applica la deroga transitoria.", DEROGA)  # fmt: skip
        return (NON_VERIFICABILE, f"La deroga transitoria nomina i procedimenti sopra le soglie dell'art. 14 ({euro(ue['importo'])}). Questo importo sta fra "
                "la soglia dell'obbligo e quella europea: va deciso dal RUP, guardando i pareri del Ministero.", DEROGA)  # fmt: skip
    motivo = f"Il costo presunto dei lavori ({euro(c.importo_lavori)}) supera {euro(soglia)}{fonte}."
    if c.tipo_intervento == MANUTENZIONE:
        motivo += " La manutenzione non è esclusa, perché l'opera è già stata eseguita con la gestione informativa digitale."
    return SI, motivo, ART43


def obbligo(c: Caso) -> dict[str, Any]:
    """Con un dato mancante si provano tutti i valori che potrebbe avere: se la risposta non cambia si dà, altrimenti «non verificabile» con
    l'elenco dei dati che la possono cambiare."""
    prove = {"tipo_intervento": (NUOVA, MANUTENZIONE, SENZA_LAVORI), "importo_lavori": (Decimal(0), Decimal(3_000_000), Decimal(10_000_000)),
             "data_avvio": (date(2024, 6, 1), date(2025, 6, 1), date(2026, 6, 1)), "bene_culturale": (False, True), "gia_digitale": (False, True),
             "docfap_2024": (False, True)}  # fmt: skip
    ignoti = [k for k in prove if getattr(c, k) is None]
    if not ignoti:
        esito, motivo, rif = _regola(c)
        mancano: list[str] = []
    else:
        casi = {v: _regola(replace(c, **dict(zip(ignoti, v, strict=True)))) for v in product(*(prove[k] for k in ignoti))}
        # un dato conta se, a parità degli altri, cambiarlo cambia la risposta
        mancano = [k for i, k in enumerate(ignoti) if any(casi[v][0] != casi[(*v[:i], x, *v[i + 1 :])][0] for v in casi for x in prove[k])]
        if mancano:
            esito, rif = NON_VERIFICABILE, ART43
            motivo = "Manca: " + "; ".join(NOMI[k] for k in mancano) + "."
        else:
            # la risposta è una sola: si dà il motivo che regge nel caso meno favorevole, senza dare per certo un dato supposto
            supposti = {"gia_digitale": True, "bene_culturale": False, "docfap_2024": False}
            esito, motivo, rif = _regola(replace(c, **{k: supposti.get(k, prove[k][0]) for k in ignoti}))
            if len({x[1] for x in casi.values()}) > 1:
                motivo += " I dati che mancano non cambiano la risposta."
    return {"esito": esito, "nome": ESITI[esito], "motivo": motivo, "riferimento": rif, "mancano": mancano,
            "facolta": f"L'ente può adottare la gestione informativa digitale anche quando non è obbligatoria ({FACOLTA}), con le stesse misure organizzative."
            if esito == NO else None}  # fmt: skip


# --- adempimenti ---------------------------------------------------------------------------------------------------


def adempimenti(ambito: str) -> list[dict[str, Any]]:
    """[ambito]: ente o intervento."""
    return [a for a in modello()["adempimenti"] if a["ambito"] == ambito]


# --- capitolato ----------------------------------------------------------------------------------------------------


def sezioni_iniziali(*, oggetto: str, ente: str, cup: str | None) -> list[dict[str, Any]]:
    """Il modello generico con i dati dell'intervento."""
    valori = {"{oggetto}": oggetto, "{ente}": ente, "{cup}": cup or "[da completare: CUP]"}

    def riempi(t: str) -> str:
        return re.sub(r"\{(?:oggetto|ente|cup)\}", lambda m: valori[m.group()], t).strip()

    return [{"codice": s["codice"], "titolo": s["titolo"], "riferimento": s.get("riferimento"), "risposta": bool(s.get("risposta")), "testo": riempi(s["testo"])}
            for s in modello()["sezioni"]]  # fmt: skip


def norma_sezioni(sezioni: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Codici unici e stabili: le risposte e le differenze si legano al codice. Una sezione nuova riceve il suo."""
    fuori, visti = [], set()
    for s in sezioni:
        titolo = " ".join(str(s.get("titolo") or "").split())
        if not titolo:
            raise InformativaNonValida("Ogni sezione deve avere un titolo")
        codice = s.get("codice") or f"s{uuid.uuid4().hex[:10]}"
        if codice in visti:
            raise InformativaNonValida(f"La sezione «{titolo}» compare due volte")
        visti.add(codice)
        fuori.append({"codice": codice, "titolo": titolo, "riferimento": (s.get("riferimento") or "").strip() or None, "risposta": bool(s.get("risposta")),
                      "testo": (s.get("testo") or "").strip()})  # fmt: skip
    if not fuori:
        raise InformativaNonValida("Il capitolato deve avere almeno una sezione")
    return fuori


def da_completare(sezioni: Iterable[dict[str, Any]], livelli: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le parti da scrivere prima di approvare: [{sezione, titolo, testo}]; anche le sezioni vuote e la tabella dei livelli senza righe."""
    fuori = []
    for s in sezioni:
        trovate = DA_COMPLETARE.findall(s["testo"])
        fuori += [{"sezione": s["codice"], "titolo": s["titolo"], "testo": t[1:-1]} for t in trovate]
        if not s["testo"]:
            fuori.append({"sezione": s["codice"], "titolo": s["titolo"], "testo": "sezione vuota"})
    if not livelli:
        fuori.append({"sezione": "livelli", "titolo": "Allegato A – Livelli di fabbisogno informativo", "testo": "tabella vuota: aggiungere le classi dall'ontologia"})
    return fuori


def riga_livelli(o: Ontologia, codice: str) -> dict[str, Any]:
    """La riga di una classe dell'ontologia: informazioni = le proprietà obbligatorie, proprie ed ereditate."""
    c = o.classi[codice]
    ifc, tipo = o.ifc(codice)
    obbligatorie = [f"{p.nome} ({p.pset}{f', {p.unita}' if p.unita else ''})" for p, _ in o.proprieta(codice) if p.obbligatoria]
    return {"codice": codice, "classe": c.nome, "classe_ifc": f"{ifc}.{tipo}" if ifc and tipo else ifc, **modello()["geometria_predefinita"],
            "informazioni": "; ".join(obbligatorie), "informazioni_da": "esecutivo", "documentazione": ""}  # fmt: skip


def livelli_da_ontologia(o: Ontologia, attuali: Iterable[dict[str, Any]] = ()) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """(tabella, conteggi). Le righe già scritte restano come sono; si aggiungono solo le classi che mancano. Una riga con un codice che
    l'ontologia non ha più resta (può essere voluta) e si conta."""
    righe = [dict(r) for r in attuali]
    presenti = {r["codice"] for r in righe}
    nuove = [riga_livelli(o, k) for k in sorted(o.classi) if k not in presenti]
    if len(righe) + len(nuove) > MAX_LIVELLI:
        raise InformativaNonValida(f"Troppe classi: la tabella dei livelli arriva a {MAX_LIVELLI} righe")
    return righe + nuove, {"aggiunte": len(nuove), "non_piu_in_ontologia": sum(k not in o.classi for k in presenti)}


def norma_livelli(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fasi, scala = modello()["fasi"], modello()["geometria"]
    if len(righe) > MAX_LIVELLI:
        raise InformativaNonValida(f"La tabella dei livelli arriva a {MAX_LIVELLI} righe")
    fuori, visti = [], set()
    for r in righe:
        codice, classe = (" ".join(str(r.get(k) or "").split()) for k in ("codice", "classe"))
        if not classe:
            raise InformativaNonValida("Ogni riga dei livelli deve avere il nome della classe")
        codice = codice or classe[:60]
        if codice in visti:
            raise InformativaNonValida(f"La classe «{codice}» compare due volte nella tabella dei livelli")
        visti.add(codice)
        for f in fasi:
            if (r.get(f) or "nessuno") not in scala:
                raise InformativaNonValida(f"{codice}: livello «{r[f]}» non previsto")
        if (da := r.get("informazioni_da") or "esecutivo") not in fasi:
            raise InformativaNonValida(f"{codice}: fase «{da}» non prevista")
        fuori.append({"codice": codice[:60], "classe": classe[:255], "classe_ifc": (r.get("classe_ifc") or "").strip()[:200] or None,
                      **{f: r.get(f) or "nessuno" for f in fasi}, "informazioni": (r.get("informazioni") or "").strip()[:5000], "informazioni_da": da,
                      "documentazione": (r.get("documentazione") or "").strip()[:2000]})  # fmt: skip
    return fuori


def tabella_livelli(righe: Iterable[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    """(titoli, righe) per il foglio di calcolo."""
    fasi, scala = modello()["fasi"], modello()["geometria"]
    titoli = ["Codice", "Classe", "Classe IFC", *(f"Geometria – {n}" for n in fasi.values()), "Informazioni obbligatorie", "Informazioni da", "Documenti collegati"]
    return titoli, [[r["codice"], r["classe"], r["classe_ifc"], *(scala[r[f]]["nome"] for f in fasi), r["informazioni"], fasi[r["informazioni_da"]],
                     r["documentazione"]] for r in righe]  # fmt: skip


def _blocchi_testo(testo: str) -> list[dict[str, Any]]:
    """Le righe che cominciano con «- » diventano un elenco, le altre paragrafi."""
    fuori: list[dict[str, Any]] = []
    for r in (x.strip() for x in testo.splitlines()):
        if r.startswith("- "):
            if not fuori or fuori[-1]["tipo"] != "elenco":
                fuori.append({"tipo": "elenco", "voci": []})
            fuori[-1]["voci"].append({"marca": "–", "testo": r[2:].strip()})
        elif r:
            fuori.append({"tipo": "paragrafo", "testo": r})
    return fuori


def word(*, titolo: str, ente: str, numero: int, stato: str, giorno: date, sezioni: list[dict[str, Any]], livelli: list[dict[str, Any]],
         ids: dict[str, Any] | None) -> bytes:  # fmt: skip
    """Il capitolato in .docx: sezioni numerate, allegato A con i livelli, allegato B con l'IDS."""
    fasi, scala = modello()["fasi"], modello()["geometria"]
    blocchi: list[dict[str, Any]] = []
    if stato != APPROVATO:
        blocchi.append({"tipo": "paragrafo", "testo": f"**{STATI_CAPITOLATO[stato]}: documento non approvato.**"})
    for n, s in enumerate(sezioni, 1):
        blocchi.append({"tipo": "titolo", "livello": 2, "testo": f"{n}. {s['titolo']}"})
        if s.get("riferimento"):
            blocchi.append({"tipo": "paragrafo", "testo": f"Riferimento: {s['riferimento']}"})
        blocchi += _blocchi_testo(s["testo"])
    blocchi.append({"tipo": "titolo", "livello": 1, "testo": "Allegato A – Livelli di fabbisogno informativo"})
    if livelli:
        blocchi += [{"tipo": "paragrafo", "testo": "Significato dei livelli della geometria:"},
                    {"tipo": "elenco", "voci": [{"marca": "–", "testo": f"**{x['nome']}**: {x['significato']}"} for x in scala.values()]}]  # fmt: skip
        colonna = lambda t, peso: {"titolo": t, "peso": peso, "allinea": "sinistra"}  # noqa: E731
        blocchi.append({"tipo": "tabella", "colonne": [colonna("Classe", 20), *(colonna(n, 15) for n in fasi.values()), colonna("Informazioni e documenti", 27)],
                        "righe": [{"stile": "normale", "celle": [
                            f"{r['classe']}\n{r['codice']}" + (f" · {r['classe_ifc']}" if r["classe_ifc"] else ""), *(scala[r[f]]["nome"] for f in fasi),
                            "\n".join(x for x in (f"{r['informazioni']} (da: {fasi[r['informazioni_da']]})" if r["informazioni"] else "", r["documentazione"]) if x),
                        ]} for r in livelli]})  # fmt: skip
    else:
        blocchi.append({"tipo": "paragrafo", "testo": "[da completare: tabella dei livelli]"})
    blocchi.append({"tipo": "titolo", "livello": 1, "testo": "Allegato B – Requisiti in formato IDS"})
    if ids:
        blocchi += [{"tipo": "paragrafo", "testo": f"File «{ids['nome_file']}» ({ids['titolo']}), allegato a questo capitolato. Contiene {ids['specifiche']} specifiche. "
                                                   f"Impronta SHA-256: {ids['sha256']}."}]  # fmt: skip
        if ids.get("elenco"):
            blocchi.append({"tipo": "elenco", "voci": [{"marca": "–", "testo": x} for x in ids["elenco"]]})
    else:
        blocchi.append({"tipo": "paragrafo", "testo": "Nessun file IDS allegato."})
    return W.scrivi({"intestazione": {"titolo": titolo, "ente": ente, "revisione": str(numero), "data_revisione": f"{giorno:%d/%m/%Y}", "anno": giorno.year},
                     "blocchi": blocchi})  # fmt: skip


# --- offerte -------------------------------------------------------------------------------------------------------------


def sezioni_offerta(sezioni: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in sezioni if s.get("risposta")]


def confronto(sezioni: list[dict[str, Any]], offerte: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una riga per sezione con la risposta di ogni concorrente, o None se non ha risposto. Nessun punteggio. Le risposte a sezioni che il
    capitolato non ha più restano visibili in fondo."""
    chieste = sezioni_offerta(sezioni)
    note = {s["codice"] for s in chieste}
    altre = list(dict.fromkeys(k for o in offerte for k, v in o["risposte"].items() if k not in note and v))
    titoli = {s["codice"]: s["titolo"] for s in sezioni}
    righe = [(s["codice"], s["titolo"], s["testo"], True) for s in chieste] + [(k, titoli.get(k, k), "", False) for k in altre]
    return [{"sezione": k, "titolo": t, "richiesta": testo, "chiesta": chiesta,
             "risposte": {o["id"]: (o["risposte"].get(k) or "").strip() or None for o in offerte}} for k, t, testo, chiesta in righe]  # fmt: skip


# --- piano ---------------------------------------------------------------------------------------------------------------


def norma_differenze(d: dict[str, Any], sezioni: Iterable[dict[str, Any]]) -> dict[str, Any]:
    ammesse = {s["codice"] for s in sezioni}
    fuori = {}
    for k, x in d.items():
        if k not in ammesse:
            raise InformativaNonValida("Una sezione segnata non è nel capitolato: ricaricare la pagina")
        riga = {c: x.get(c) or "da_vedere" for c in ("capitolato", "offerta")}
        if any(v not in DIFFERENZE for v in riga.values()):
            raise InformativaNonValida("Differenza: " + ", ".join(DIFFERENZE.values()))
        nota = (x.get("nota") or "").strip()[:5000]
        if not nota and any(v in ("diverso", "manca") for v in riga.values()):
            raise InformativaNonValida("Per ogni differenza scrivere in una nota che cosa cambia")
        fuori[k] = {**riga, "nota": nota}
    return fuori


def conta_differenze(d: dict[str, Any], sezioni: Iterable[dict[str, Any]], con_offerta: bool) -> dict[str, int]:
    """Quante sezioni sono da esaminare e quante diverse o mancanti."""
    conti = {"da_vedere": 0, "diverse": 0}
    for s in sezioni:
        x = d.get(s["codice"]) or {}
        valori = [x.get("capitolato", "da_vedere"), *([x.get("offerta", "da_vedere")] if con_offerta and s.get("risposta") else [])]
        conti["da_vedere"] += "da_vedere" in valori
        conti["diverse"] += any(v in ("diverso", "manca") for v in valori)
    return conti


# --- consegne -------------------------------------------------------------------------------------------------------------

CONSEGNE = {"consegnata": "Consegnata", "in_ritardo": "Consegnata in ritardo", "mancante": "Scaduta e non consegnata", "in_attesa": "In attesa",
            "non_verificabile": "Non verificabile"}  # fmt: skip


def consegne(righe: list[dict[str, Any]], versioni: dict[str, list[dict[str, Any]]], oggi: date) -> dict[str, dict[str, Any]]:
    """id della consegna → {stato, versione, giorni, motivo}. [righe]: {id, scadenza, modello_id, versione_id}; [versioni]: modello → le sue
    versioni {id, numero, data} dalla prima.

    Per lo stesso modello le consegne si guardano in ordine di scadenza (a pari data, nell'ordine in cui arrivano): ognuna prende l'ultima versione caricata entro la sua data fra quelle
    che le precedenti non hanno usato; se non ce n'è, la prima caricata dopo (in ritardo). Vince la versione scelta a mano."""
    fuori: dict[str, dict[str, Any]] = {}
    per: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(righe, key=lambda r: r["scadenza"]):
        if r["modello_id"] is None or r["modello_id"] not in versioni:
            fuori[r["id"]] = {"stato": "non_verificabile", "versione": None, "giorni": None,
                              "motivo": "Scegli il modello da consegnare" if r["modello_id"] is None else "Il modello non è più in BIM → Modelli"}  # fmt: skip
        else:
            per.setdefault(r["modello_id"], []).append(r)
    for modello_id, sue in per.items():
        tutte = versioni[modello_id]
        scelte = {r["versione_id"] for r in sue if r["versione_id"]}
        usata = 0
        for r in sue:
            a_mano = next((v for v in tutte if v["id"] == r["versione_id"]), None)
            libere = [v for v in tutte if v["numero"] > usata and v["id"] not in scelte]
            entro = [v for v in libere if v["data"] <= r["scadenza"]]
            v = a_mano or (entro[-1] if entro else libere[0] if libere else None)
            if v is not None:
                usata = max(usata, v["numero"])
                giorni = (v["data"] - r["scadenza"]).days
                fuori[r["id"]] = {"stato": "in_ritardo" if giorni > 0 else "consegnata", "versione": v, "giorni": max(giorni, 0),
                                  "motivo": "Versione scelta a mano" if a_mano else None}  # fmt: skip
            else:
                giorni = (oggi - r["scadenza"]).days
                fuori[r["id"]] = {"stato": "mancante" if giorni > 0 else "in_attesa", "versione": None, "giorni": abs(giorni), "motivo": None}
    return fuori
