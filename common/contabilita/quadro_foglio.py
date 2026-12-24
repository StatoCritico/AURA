"""Quadro economico e avanzamento come documento (xlsx, ods, pdf) e lettura delle voci da un foglio Excel."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import quadro as Q
from common.contabilita import riepilogo as R
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.numeri import cent, d, euro

COLONNE = [("Codice", "testo"), ("Voce", "testo"), ("Importo", "importo"), ("IVA %", "percento"), ("IVA", "importo"), ("Totale", "importo"), ("Affidata", "testo")]
MASSIMO_VOCI = 200
SEZIONI = {"A": "Lavori, prestazioni o forniture", "B": "Somme a disposizione"}


def _riga(v: Mapping[str, Any]) -> list[Any]:
    iva = Q.iva_voce(v)
    return [v["codice"], v["descrizione"], v["importo"], v["aliquota_iva"], iva, None if v["importo"] is None else v["importo"] + (iva or 0),
            "Sì" if v["contrattuale"] else "No"]  # fmt: skip


def documento(quadro: Mapping[str, Any], contratto: Mapping[str, Any], intestazione: str, precedente: Mapping[str, Any] | None = None,
              vuote: bool = True) -> Documento:  # fmt: skip
    """Il quadro di una versione; con [precedente] anche le voci cambiate. [vuote]: anche le voci senza importo, che servono al
    foglio da compilare e non al documento da firmare."""
    t = Q.totali(quadro["voci"])
    righe = [_riga(v) for v in quadro["voci"] if vuote or v["importo"] is not None]
    totali = [["", f"Totale {s} – {SEZIONI.get(s, 'Altre somme')}", x["imponibile"], None, x["iva"], x["imponibile"] + x["iva"], ""] for s, x in t["sezioni"].items()]
    totali.append(["", "Totale del quadro economico", t["imponibile"], None, t["iva"], t["totale"], ""])
    tabelle = [Tabella(COLONNE, righe, totali=totali, larghezze=[9, 58, 17, 17, 17, 17, 10])]
    if precedente:
        confronto = [x for x in Q.confronta(precedente["voci"], quadro["voci"]) if x["differenza"]]
        tabelle.append(Tabella([("Codice", "testo"), ("Voce", "testo"), (precedente["nome"], "importo"), (quadro["nome"], "importo"), ("Differenza", "importo")],
                               [[x["codice"], x["descrizione"], x["prima"], x["dopo"], x["differenza"]] for x in confronto],
                               f"Differenze da «{precedente['nome']}» (IVA esclusa)" + ("" if confronto else ": nessuna")))  # fmt: skip
    note = [Q.FONTE_LAVORI + "." if quadro["tipo"] == Q.LAVORI else Q.FONTE_SERVIZI + "."]
    if t["senza_importo"]:
        note.append(f"Voci senza importo, non comprese nei totali: {t['senza_importo']}.")
    if t["senza_aliquota"]:
        note.append(f"Voci con importo e senza aliquota IVA: {t['senza_aliquota']}. La loro IVA non è compresa.")
    if quadro["importo_atto"] is not None and abs(quadro["importo_atto"] - t["totale"]) > Decimal("0.01"):
        note.append(f"Il totale scritto nell'atto è {euro(quadro['importo_atto'])}, le voci fanno {euro(t['totale'])}.")
    return Documento(
        titolo="Quadro economico", intestazione=intestazione, bozza=True, orizzontale=True, foglio="Quadro economico",
        dati=[("Contratto", " – ".join(x for x in (contratto["codice"], contratto["titolo"]) if x)) if contratto.get("codice") else ("Oggetto", quadro.get("oggetto") or "–"),
              ("CIG", ", ".join(contratto.get("cig") or []) or "–"), ("CUP", ", ".join(contratto.get("cup") or []) or quadro.get("cup") or "–"), ("Versione", f"{quadro['nome']} ({Q.FASI[quadro['fase']]})"), ("Data", quadro["data"] or "–"),
              ("Atto", quadro["atto"] or "–")],
        tabelle=tabelle, note=note, firme=["Il RUP"])  # fmt: skip


GRANDEZZE = (("affidato", "Affidato"), ("varianti", "Varianti"), ("aggiornato", "Contratto e varianti"), ("contabilizzato", "Contabilizzato"), ("certificato", "Certificato"),
             ("fatturato", "Fatturato"), ("liquidato", "Liquidato"), ("pagato", "Pagato"), ("revisione_prezzi", "Revisione dei prezzi, a parte"))  # fmt: skip
RESIDUI = (("da_contabilizzare", "Da contabilizzare"), ("da_fatturare", "Da fatturare"), ("da_liquidare", "Da liquidare"), ("da_pagare", "Da pagare"),
           ("contrattuale", "Residuo del contratto"))  # fmt: skip
ESITI = {"ok": "A posto", "attenzione": "Da controllare", "errore": "Non torna", "non_verificabile": "Non verificabile"}


def tabella_fatture(r: Mapping[str, Any]) -> Tabella:
    gruppi = {g["codice"]: g["nome"] for g in r["gruppi"]}
    return Tabella([("Fattura", "testo"), ("Data", "data"), ("Fornitore", "testo"), ("Contratto", "testo"), ("Gruppo", "testo"), ("Voce", "testo"), ("Importo", "importo"),
                    ("IVA", "importo"), ("Classificata", "testo"), ("Contata", "testo")],
                   [[x["numero"], x["data"], x["fornitore"], x["contratto"], gruppi.get(x["gruppo"], "Da scegliere"), x["voce"], x["importo"], x["iva"],
                     R.ORIGINI[x["origine"]], "Sì" if x["conta"] else "No"] for x in r["fatture"]],
                   "Fatture classificate (IVA esclusa; note di credito sottratte)", larghezze=[46, 14, 28, 15, 20, 16, 16, 14, 22, 10])  # fmt: skip


def documento_avanzamento(s: Q.Situazione, intestazione: str, oggi: date) -> Documento:
    a, c, r = Q.avanzamento(s), s.contratto, R.riepilogo(s)
    tabelle = [
        Tabella([("Limiti", "testo"), ("Importo", "importo"), ("Impegnato", "importo"), ("Fatturato", "importo"), ("Residuo", "importo"), ("Esito", "testo")],
                [[" ".join(x for x in (v["codice"] if v["codice"] not in ("lavori", "somme", "A") else "", v["nome"]) if x), v["importo"], v["impegnato"], v["fatturato"],
                  v["residuo"], ESITI[v["esito"]]] for v in (*r["gruppi"], *r["voci"])],
                "Lavori e somme a disposizione (IVA esclusa)", larghezze=[58, 17, 17, 17, 17, 18]),
        Tabella([("Grandezza", "testo"), ("Importo", "importo"), ("% del contratto", "percento"), ("Fonte", "testo")],
                [[n, a[k], a["percentuali"].get(k), a["fonti"].get(k)] for k, n in GRANDEZZE if k != "revisione_prezzi" or a[k] is not None],
                "Avanzamento (IVA esclusa)", larghezze=[34, 18, 16, 50]),
        Tabella([("Residuo", "testo"), ("Importo", "importo")], [[n, a["residui"][k]] for k, n in RESIDUI], "Residui (IVA esclusa)"),
    ]  # fmt: skip
    if r["fatture"]:
        tabelle.append(tabella_fatture(r))
    if len(s.ordini) > 0:
        righe = []
        for o in s.ordini:
            x = Q.avanzamento(s, o["id"])
            righe.append([f"OdL {o['numero']:02d}", x["affidato"], x["contabilizzato"], x["fatturato"]])
        tabelle.append(Tabella([("Ordine di lavoro", "testo"), ("Importo", "importo"), ("Contabilizzato", "importo"), ("Fatturato", "importo")], righe, "Ordini di lavoro"))
    tabelle.append(Tabella([("Verifica", "testo"), ("Differenza", "importo"), ("Esito", "testo"), ("Spiegazione", "testo")],
                           [[v["titolo"], v["differenza"], ESITI[v["esito"]], v["spiegazione"]] for v in (*r["verifiche"], *Q.quadratura(s))],
                           f"Quadratura (tolleranza {euro(s.tolleranza)} €)"))  # fmt: skip
    return Documento(
        titolo="Riepilogo economico", intestazione=intestazione, orizzontale=True, foglio="Avanzamento",
        dati=[("Contratto", " – ".join(x for x in (c["codice"], c["titolo"]) if x)), ("Operatore", c["operatore"] or "–"), ("CIG", ", ".join(c["cig"]) or "–"),
              ("Situazione al", oggi)],
        tabelle=tabelle, note=["Dati presenti in AURA alla data indicata. Vuoto = dato che AURA non ha.", *(n + "." for n in a["note"])])  # fmt: skip


# --------------------------------------------------------------------------- lettura dal foglio


def _nome(v: Any) -> str:
    return re.sub(r"[^a-z%]", "", str(v or "").lower())


_TITOLI = {"codice": "codice", "cod": "codice", "voce": "descrizione", "descrizione": "descrizione", "importo": "importo", "importoivaesclusa": "importo",
           "iva%": "aliquota_iva", "aliquotaiva": "aliquota_iva", "aliquota": "aliquota_iva", "aliquotaiva%": "aliquota_iva", "affidata": "contrattuale",
           "contrattuale": "contrattuale", "sezione": "sezione"}  # fmt: skip


def leggi_voci(contenuto: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """(voci, avvisi) dal primo foglio con le colonne Codice, Voce e Importo: il file esportato da AURA o uno scritto
    dall'ufficio. ValueError con un messaggio per l'utente. Le formule valgono con l'ultimo risultato salvato."""
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            if sum(i.file_size for i in z.infolist()) > 100 * 1024 * 1024:
                raise ValueError("Il foglio è troppo grande")
        wb = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Il file non è un foglio Excel .xlsx leggibile") from e
    for ws in wb.worksheets:
        colonne: dict[str, int] = {}
        voci, avvisi, visti = [], [], set()
        for n, riga in enumerate(ws.iter_rows(max_row=2000, max_col=40, values_only=True), 1):
            if not colonne:
                trovate = {_TITOLI[k]: i for i, v in reversed(list(enumerate(riga))) if (k := _nome(v)) in _TITOLI}
                if {"codice", "descrizione", "importo"} <= set(trovate):
                    colonne = trovate
                continue
            valori = {k: riga[i] if i < len(riga) else None for k, i in colonne.items()}
            codice = str(valori["codice"] or "").strip().upper()
            if not codice:
                if voci and not any(riga):
                    break  # finita la tabella: sotto ci sono confronto e note
                continue
            if codice in visti:
                raise ValueError(f"Riga {n}: il codice {codice} è ripetuto")
            visti.add(codice)
            voci.append(_voce(valori, codice, n, avvisi))
            if len(voci) > MASSIMO_VOCI:
                raise ValueError(f"Troppe voci: il massimo è {MASSIMO_VOCI}")
        if voci:
            return Q.riordina(voci), avvisi
    raise ValueError("Nel foglio non c'è una tabella con le colonne Codice, Voce e Importo")


def _voce(valori: Mapping[str, Any], codice: str, n: int, avvisi: list[str]) -> dict[str, Any]:
    descrizione = " ".join(str(valori["descrizione"] or "").split())
    if not descrizione:
        raise ValueError(f"Riga {n}: manca la descrizione della voce {codice}")
    try:
        importo, aliquota = cent(d(valori["importo"])), cent(d(str(valori.get("aliquota_iva") if valori.get("aliquota_iva") is not None else "").replace("%", "")))
    except ValueError as e:
        raise ValueError(f"Riga {n}: {e}") from e
    if aliquota is not None and not 0 <= aliquota <= 100:
        raise ValueError(f"Riga {n}: aliquota IVA non valida")
    if aliquota is not None and 0 < aliquota < 1:  # cella in formato percentuale: 0,22
        aliquota = aliquota * 100
        avvisi.append(f"Riga {n}: aliquota letta come {euro(aliquota)}%")
    sezione = str(valori.get("sezione") or "").strip().upper()[:1] or (codice[0] if codice[0].isalpha() and codice[0] in "ABCDFGH" else "B")
    return {"codice": codice[:20], "sezione": sezione, "descrizione": descrizione[:255], "importo": importo, "aliquota_iva": aliquota,
            "contrattuale": str(valori.get("contrattuale") or "").strip().lower() in ("sì", "si", "s", "x", "1", "true"), "fonte": "Foglio Excel", "ordine": 0}  # fmt: skip
