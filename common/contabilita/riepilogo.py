"""Riepilogo del quadro economico (24/12/2026): ogni fattura in una voce, e i limiti distinti per lavori e somme a disposizione.
Funzioni pure; le letture stanno in quadro_dati.py.

Dove va una fattura (`origine`):
- scelta: la voce l'ha indicata l'ufficio nella fattura;
- testo: la causale parla di revisione o adeguamento dei prezzi: accantonamenti (B6; B2 per servizi e forniture);
- contratto: fattura del contratto dei lavori o di un suo applicativo: lavori (A1);
- incarico: fattura di un incarico o servizio collegato: la voce del collegamento o, se manca, quella del ruolo.

Le fatture del contratto si confrontano con l'insieme delle voci affidate: il documento non separa lavori e sicurezza. Tutto è IVA
esclusa e le note di credito si sottraggono; l'IVA si confronta a parte. Le economie da ribasso allargano il
limite delle somme a disposizione, anche per l'IVA (decisione dell'ufficio del 25/12/2026).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from common.contabilita import quadro as Q
from common.contabilita.numeri import ZERO, cent, d, euro, somma

GRUPPI = {"lavori": "Lavori", "somme": "Somme a disposizione"}
GRUPPI_SERVIZI = {"lavori": "Prestazioni o forniture", "somme": "Somme a disposizione"}
ORIGINI = {"scelta": "scelta dall'ufficio", "testo": "dalla causale", "contratto": "fattura del contratto", "incarico": "incarico collegato"}
_REVISIONE = re.compile(r"\b(?:revision\w*|adeguament\w*|compensazion\w*)\s+(?:\w+\s+){0,2}prezz|sal\s+revisional", re.I)
# (parole del ruolo o dell'oggetto, voce dei lavori): la prima che corrisponde
_RUOLI = (
    (r"archeolog", "B15"),
    (r"collaud", "B14"),
    (r"verific\w*\s+(?:\w+\s+){0,3}progett|verificator|validazion|support\w*\s+(?:\w+\s+){0,2}r\.?u\.?p|assistente al rup", "B9"),
    (r"commission|commissari", "B11"),
    (r"prove\b|laborator|monitoragg", "B13"),
    (r"geolog|geotecnic|indagin|riliev|accertament|diagnos", "B2"),
    (r"collegio consultivo|\bcct\b", "B16"),
    (r"allacciament|interferenz", "B4"),
    (r"pubblicit", "B12"),
    (r"progett|direttor\w* (?:dei )?lavori|direzione (?:dei )?lavori|sicurezza|\b(?:dl|cse|csp|csp/cse|rl)\b|contabil|ispettor|direttore operativo", "B8"),
)


def voce_del_ruolo(*testi: str | None) -> str | None:
    """La voce dell'art. 5 a cui appartiene un incarico, dal ruolo e poi dall'oggetto. None = da scegliere."""
    for testo in testi:
        for modello, voce in _RUOLI:
            if testo and re.search(modello, testo, re.I):
                return voce
    return None


def _voci(s: Q.Situazione) -> list[dict[str, Any]]:
    return s.vigente["voci"] if s.vigente else []


def _tipo(s: Q.Situazione) -> str:
    return s.vigente["tipo"] if s.vigente else Q.tipo_predefinito(s.contratto.get("natura"))


def fatture(s: Q.Situazione) -> list[dict[str, Any]]:
    """Le quote delle fatture con voce, gruppo e origine. `conta` falso: rifiutata, PDF da confermare o incarico da confermare."""
    per_codice = {v["codice"]: v for v in _voci(s)}
    lavori = _tipo(s) == Q.LAVORI

    def riga(q: Mapping[str, Any], voce: str | None, origine: str, collegato: Mapping[str, Any] | None = None) -> dict[str, Any]:
        parte = collegato["percentuale"] if collegato else Decimal(100)
        v = per_codice.get(voce) if voce else None
        sezione = v["sezione"] if v else (voce or "B")[0]
        importo = q["segno"] * q["imponibile"]
        iva = None if q["iva"] is None else q["segno"] * q["iva"]
        return {**{k: q.get(k) for k in ("id", "fattura_id", "numero", "data", "fornitore", "stato", "da_confermare", "proposta")},
                "contratto": collegato["codice"] if collegato else s.contratto.get("codice"), "contratto_id": q.get("contratto_id"), "propria": collegato is None,
                "voce": voce, "descrizione": v["descrizione"] if v else None, "gruppo": None if voce is None else "lavori" if sezione == "A" else "somme",
                "origine": origine, "importo": importo if parte == 100 else cent(importo * parte / 100), "iva": iva if iva is None or parte == 100 else cent(iva * parte / 100),
                "conta": Q.conta(q) and (collegato is None or collegato["conta"])}  # fmt: skip

    def propria(q: Mapping[str, Any], collegato: Mapping[str, Any] | None = None) -> dict[str, Any]:
        if q["voce_quadro"] and (not per_codice or q["voce_quadro"] in per_codice):
            return riga(q, q["voce_quadro"], "scelta", collegato)
        if q.get("causale") and _REVISIONE.search(q["causale"]):
            return riga(q, "B6" if lavori else "B2", "testo", collegato)
        return riga(q, "A1", "contratto", collegato)

    out = [propria(q) for q in s.quote]
    for c in s.collegati:
        for q in c["quote"]:
            out.append(propria(q, c) if c["applicativo"] else riga(q, c["voce"], "incarico", c))
    return sorted(out, key=lambda x: (x["data"] is None, str(x["data"] or ""), x["numero"] or ""))


def _esito(importo: Decimal | None, speso: Decimal, tolleranza: Decimal) -> str:
    if importo is None:
        return Q.NON_VERIFICABILE
    return Q.ERRORE if speso - importo > tolleranza else Q.OK


def _gruppo(codice: str, nome: str, importo: Decimal | None, impegnato: Decimal | None, fatturato: Decimal, tolleranza: Decimal) -> dict[str, Any]:
    return {"codice": codice, "nome": nome, "importo": importo, "impegnato": impegnato, "fatturato": fatturato,
            "residuo": None if importo is None else importo - fatturato, "percentuale": cent(fatturato * 100 / importo) if importo else None,
            "esito": _esito(importo, fatturato, tolleranza)}  # fmt: skip


def riepilogo(s: Q.Situazione) -> dict[str, Any]:
    """Gruppi (lavori, somme a disposizione), voci, fatture classificate e verifiche dei limiti."""
    righe = fatture(s)
    voci, t = _voci(s), s.tolleranza
    contate = [x for x in righe if x["conta"]]
    nomi = GRUPPI if _tipo(s) == Q.LAVORI else GRUPPI_SERVIZI
    _, aggiornato, _ = Q.varianti(s)
    spendibili = [v for v in voci if v["codice"] != Q.ECONOMIE]  # le economie non sono una voce, ma allargano il limite delle somme
    economie = next((v["importo"] for v in voci if v["codice"] == Q.ECONOMIE), None)
    impegni: dict[str | None, Decimal] = {}
    for c in s.collegati:
        if c["conta"] and not c["applicativo"] and c["importo"] is not None:
            impegni[c["voce"]] = impegni.get(c["voce"], ZERO) + cent(c["importo"] * c["percentuale"] / 100)
    speso: dict[str | None, Decimal] = {}
    for x in contate:
        speso[x["voce"]] = speso.get(x["voce"], ZERO) + x["importo"]

    def limite(sezione_a: bool) -> Decimal | None:
        importi = [v["importo"] for v in spendibili if (v["sezione"] == "A") is sezione_a and v["importo"] is not None]
        if not importi:  # solo le economie, senza le voci: il limite non si conosce ancora
            return None
        return somma(importi) + (ZERO if sezione_a else economie or ZERO)

    del_gruppo = {g: somma(x["importo"] for x in contate if x["gruppo"] == g) for g in GRUPPI}
    lavori = limite(True) if voci else aggiornato
    gruppi = [_gruppo("lavori", nomi["lavori"], lavori, aggiornato, del_gruppo["lavori"], t),
              _gruppo("somme", nomi["somme"], limite(False), somma(impegni.values()) if impegni else None, del_gruppo["somme"], t)]  # fmt: skip

    dettaglio = []
    affidate = [v for v in spendibili if v["contrattuale"]]
    if affidate:
        importi = [v["importo"] for v in affidate if v["importo"] is not None]
        tot = somma(importi) if importi else None
        fatto = somma(speso.get(v["codice"]) for v in affidate if v["codice"] in speso)
        dettaglio.append({**_gruppo("A", "Voci affidate: " + ", ".join(v["codice"] for v in affidate), tot, aggiornato, fatto, t), "gruppo": "lavori",
                          "voci": [v["codice"] for v in affidate]})  # fmt: skip
    noti = {v["codice"] for v in affidate}
    for v in spendibili:
        c = v["codice"]
        if c in noti:
            continue
        noti.add(c)
        if v["importo"] is None and c not in speso and c not in impegni:
            continue
        r = _gruppo(c, v["descrizione"], v["importo"], impegni.get(c), speso.get(c, ZERO), t)
        if v["importo"] is None and (speso.get(c) or impegni.get(c)):
            r["esito"] = Q.ATTENZIONE
        elif r["esito"] == Q.OK and (impegni.get(c) or ZERO) - (v["importo"] or ZERO) > t:
            r["esito"] = Q.ATTENZIONE
        dettaglio.append({**r, "gruppo": "lavori" if v["sezione"] == "A" else "somme", "voci": [c]})
    if voci:
        for c in dict.fromkeys([*speso, *impegni]):  # voci che il quadro non ha
            if c not in noti:
                fuori = _gruppo(c or "", "Voce da scegliere" if c is None else "Voce che il quadro non ha", None, impegni.get(c), speso.get(c, ZERO), t)
                dettaglio.append({**fuori, "esito": Q.ATTENZIONE, "gruppo": None if c is None else "lavori" if c[0] == "A" else "somme", "voci": [c] if c else []})
    out = {"tipo": _tipo(s), "quadro": s.vigente["nome"] if s.vigente else None, "fase": s.vigente["fase"] if s.vigente else None, "gruppi": gruppi, "voci": dettaglio,
           "economie": economie, "fatture": righe, "origini": ORIGINI, "iva": _iva(s, contate)}  # fmt: skip
    out["verifiche"] = _verifiche(s, out)
    out["semaforo"] = Q.semaforo(out["verifiche"])
    return out


def _iva(s: Q.Situazione, contate: Iterable[Mapping[str, Any]]) -> dict[str, Decimal | None]:
    voci = _voci(s)
    return {"quadro": Q.totali(voci)["iva"] if voci else None, "fatture": somma(x["iva"] for x in contate if x["iva"] is not None)}


def _verifiche(s: Q.Situazione, r: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    t = s.tolleranza

    def metti(codice: str, titolo: str, esito: str, spiegazione: str, differenza: Decimal | None = None) -> None:
        out.append({"codice": codice, "titolo": titolo, "esito": esito, "spiegazione": spiegazione, "differenza": differenza})

    if s.vigente is None:
        metti("quadro", "Quadro economico", Q.NON_VERIFICABILE, "Il contratto non ha un quadro economico: si scrive in Procedimento → Quadro economico. "
              "Le fatture si confrontano solo con l'importo del contratto")  # fmt: skip
    elif s.vigente["fase"] == "iniziale":
        metti("quadro", "Quadro economico", Q.ATTENZIONE, "Il quadro vigente è quello iniziale, prima del ribasso: aggiungi la versione dopo l'affidamento")
    for g in r["gruppi"]:
        titolo = f"{g['nome']} entro il quadro" if s.vigente else f"{g['nome']} entro il contratto"
        if g["importo"] is None:
            if g["codice"] == "lavori" or s.vigente and g["fatturato"]:
                metti(g["codice"], titolo, Q.NON_VERIFICABILE, "Manca l'importo con cui confrontare le fatture")
            continue
        oltre = g["fatturato"] - g["importo"]
        rimedio = ". Serve una variante o un atto aggiuntivo" if g["codice"] == "lavori" else ". Serve una nuova versione del quadro, con la copertura"
        di_cui = f", di cui {euro(r['economie'])} di economie da ribasso" if g["codice"] == "somme" and r["economie"] else ""
        metti(g["codice"], titolo, g["esito"], f"Fatturato {euro(g['fatturato'])}, limite {euro(g['importo'])}{di_cui}" + (rimedio if g["esito"] == Q.ERRORE else ""),
              oltre if g["esito"] == Q.ERRORE else None)  # fmt: skip
    regolari = {g["codice"]: g["esito"] for g in r["gruppi"]}
    for v in r["voci"]:
        if v["codice"] == "A" and v["importo"] == r["gruppi"][0]["importo"]:
            continue  # è già la verifica dei lavori
        nome = f"Voce {v['codice']}" if v["codice"] not in ("", "A") else v["nome"]
        if v["gruppo"] is None:
            metti("voce", "Fatture senza una voce", Q.ATTENZIONE, "Scegli la voce degli incarichi segnati «voce da scegliere»")
        elif v["importo"] is None:
            if v["esito"] == Q.ATTENZIONE:
                metti("voce", nome, Q.ATTENZIONE, f"Ci sono {euro(max(v['fatturato'], v['impegnato'] or ZERO))} € ma nel quadro la voce non ha un importo")
        elif v["esito"] == Q.ERRORE:
            in_ordine = regolari.get(v["gruppo"]) == Q.OK
            metti("voce", nome, Q.ATTENZIONE if in_ordine else Q.ERRORE, f"Fatturato {euro(v['fatturato'])}, voce {euro(v['importo'])}"
                  + (". Il totale del gruppo basta: sposta le somme fra le voci con una nuova versione" if in_ordine else ""), v["fatturato"] - v["importo"])  # fmt: skip
        elif v["esito"] == Q.ATTENZIONE:
            metti("voce", nome, Q.ATTENZIONE, f"Gli incarichi collegati valgono {euro(v['impegnato'])}, la voce {euro(v['importo'])}", v["impegnato"] - v["importo"])
    somme = r["gruppi"][1]
    if s.vigente and somme["importo"] is not None and somme["impegnato"] is not None and somme["impegnato"] - somme["importo"] > t:
        metti("impegnato", "Incarichi entro le somme a disposizione", Q.ERRORE, f"Incarichi {euro(somme['impegnato'])}, somme a disposizione {euro(somme['importo'])}",
              somme["impegnato"] - somme["importo"])  # fmt: skip
    if r["iva"]["quadro"] is not None and r["iva"]["fatture"]:
        oltre = r["iva"]["fatture"] - r["iva"]["quadro"]
        metti("iva", "IVA entro il quadro", Q.ERRORE if oltre > t else Q.OK, f"IVA delle fatture {euro(r['iva']['fatture'])}, IVA del quadro {euro(r['iva']['quadro'])}",
              oltre if oltre > t else None)  # fmt: skip
    if s.vigente is not None:
        prova = Q._Verifiche(t)
        Q._imprevisti(s.vigente, Q.totali(s.vigente["voci"]), prova) if s.vigente["fase"] == "iniziale" else None
        out += prova
    if dubbi := [c["codice"] or "?" for c in s.collegati if not c["conta"] and not c["escluso"]]:
        metti("incarichi", "Incarichi da confermare", Q.ATTENZIONE, "Servono più contratti: indica la parte che riguarda questo. " + ", ".join(dubbi[:10]))
    if attesa := sorted({x["numero"] or "senza numero" for x in r["fatture"] if x["da_confermare"]}):
        metti("da_confermare", "Fatture lette da PDF", Q.ATTENZIONE, "Da confermare, fuori dai totali: " + ", ".join(attesa[:10]))
    return out


def collegato(contratto: Mapping[str, Any], *, ruoli: Iterable[str | None] = (), serviti: int = 1, scelta: Mapping[str, Any] | None = None,
              compenso: Decimal | None = None, lavori: bool = True, applicativo: bool = False) -> dict[str, Any]:  # fmt: skip
    """Un contratto nel quadro di un altro. Senza una scelta dell'ufficio la voce viene dal ruolo e, se l'incarico serve più
    contratti, non conta finché non si indica la sua parte."""
    ruoli = [x for x in ruoli if x]
    proposta = None if applicativo else voce_del_ruolo(*ruoli, contratto.get("titolo")) if lavori else "B6"
    voce = (scelta or {}).get("voce") or proposta
    escluso = bool(scelta and scelta["escluso"])
    return {"id": contratto["id"], "codice": contratto["codice"], "titolo": contratto["titolo"], "operatore": contratto.get("operatore"), "ruoli": list(dict.fromkeys(ruoli)),
            "importo": compenso if compenso is not None else contratto["importo"], "voce": voce, "percentuale": d((scelta or {}).get("percentuale")) or Decimal(100),
            "serviti": serviti, "applicativo": applicativo, "da_ruolo": bool(ruoli), "confermato": scelta is not None and not escluso, "escluso": escluso,
            "conta": applicativo or (not escluso and (scelta is not None or serviti <= 1)), "quote": []}  # fmt: skip
