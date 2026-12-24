"""Lavorazioni di un file di contabilità o di computo: xlsx, xls, csv, ods (OpenOffice/LibreOffice) e xpwe (23/12/2026).

Da ogni file escono le stesse righe: codice, descrizione, unità di misura, quantità, prezzo, importo, data. Un foglio può avere una
riga per voce oppure la forma della stampa di PriMus (codice e descrizione, poi le misure, poi «SOMMANO» con quantità, prezzo e
importo). Le righe di totale e le misure non sono voci. Ciò che non si legge si segnala, non si inventa."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from common.contabilita import prezzari_lettura as L
from common.contabilita import xpwe as X
from common.contabilita.numeri import ZERO, cent, somma, testo
from common.contabilita.sal import percorso

CODICE, DESCRIZIONE, UM, QUANTITA, PREZZO, IMPORTO, DATA, NUMERO = "codice", "descrizione", "um", "quantita", "prezzo", "importo", "data", "numero"
CAMPI = {NUMERO: "Numero d'ordine", CODICE: "Codice o tariffa", DESCRIZIONE: "Descrizione", UM: "Unità di misura", QUANTITA: "Quantità",
         PREZZO: "Prezzo unitario", IMPORTO: "Importo", DATA: "Data"}  # fmt: skip
ESTENSIONI = ("xpwe", "xlsx", "xlsm", "xls", "ods", "csv", "zip")
MASSIMO_RIGHE = 5000
# titoli normalizzati (L.norma): (campo, uguali, contenuti); vale il primo che corrisponde
_TITOLI = (
    (QUANTITA, ("q ta", "qta", "q", "qt"), ("quantita", "q ta")),
    (PREZZO, ("pu", "p u", "prezzo", "unitario"), ("prezzo", "unitario", "p unit")),
    (IMPORTO, ("totale", "importi", "tot"), ("importo", "totale")),
    (CODICE, ("codice", "cod", "art", "articolo", "voce"), ("tariffa", "codice", "cod ", "articolo", "elenco prezzi")),
    (DESCRIZIONE, ("lavorazione", "lavorazioni", "lavori"), ("designazione", "descrizione", "declaratoria")),
    (UM, ("um", "u m", "u mis", "umis", "udm"), ("unita di misura", "unita misura", "unita mis")),
    (DATA, ("data",), ("data ",)),
    (NUMERO, ("n", "nr", "num", "n ord", "nr ord", "num ord", "numero", "n o"), ("numero d ordine", "n d ordine", "num ord")),
)
_SOMMANO = re.compile(r"^\s*sommano\b[\s.:]*(.*)$", re.I | re.S)
_TOTALE = re.compile(r"^\s*(totale|parziale|riepilogo|a riportare|riporto|importo complessivo)\b", re.I)


class FileNonValido(ValueError):
    """Messaggio per l'utente."""


def _riconosci(titolo: Any) -> str | None:
    n = L.norma(titolo)
    if not n or len(n) > 60:
        return None
    for campo, uguali, _ in _TITOLI:
        if n in uguali:
            return campo
    return next((campo for campo, _, contenuti in _TITOLI if any(c in n for c in contenuti)), None)


def _campi(titoli: list[str]) -> dict[int, str]:
    out: dict[int, str] = {}
    for i, t in enumerate(titoli):
        c = _riconosci(t)
        if c and c not in out.values():
            out[i] = c
    return out


def _basta(campi: dict[int, str]) -> bool:
    c = set(campi.values())
    return QUANTITA in c and bool(c & {PREZZO, IMPORTO}) and bool(c & {CODICE, DESCRIZIONE})


def _testata(righe: list) -> tuple[int, list[str], dict[int, str]] | None:
    """(ultima riga dei titoli, titoli, abbinamento). I titoli possono occupare due righe («IMPORTI» sopra, «unitario» e «TOTALE» sotto)."""
    for i, r in enumerate(righe[:200]):
        if not any(isinstance(v, str) and v.strip() for v in r):
            continue
        sotto = righe[i + 1] if i + 1 < len(righe) else ()
        migliore = None
        for ultima, celle in ((i, [r]), (i + 1, [r, sotto])):
            larghe = max(len(x) for x in celle)
            if any(v is not None and not isinstance(v, str) for x in celle for v in x):
                continue
            titoli = [" ".join(t for x in celle if j < len(x) and (t := L._testo(x[j])))[:100] for j in range(larghe)]
            campi = _campi(titoli)
            if _basta(campi) and (migliore is None or len(campi) > len(migliore[2])):  # la seconda riga conta se aggiunge un dato
                migliore = ultima, titoli, campi
        if migliore:
            return migliore
    return None


def _data(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v or "").strip()
    if m := re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t):
        a, mm, g = int(m[3]), int(m[2]), int(m[1])
    elif m := re.match(r"(\d{4})-(\d{2})-(\d{2})", t):
        a, mm, g = int(m[1]), int(m[2]), int(m[3])
    else:
        return None
    try:
        return date(a, mm, g)
    except ValueError:
        return None


def _riga(n: int, codice: str, descrizione: str, um: str, q: Decimal | None, p: Decimal | None, imp: Decimal | None, data: date | None,
          sicurezza: bool = False, categoria: str = "") -> dict[str, Any]:  # fmt: skip
    return {"n": n, "codice": codice[:80], "descrizione": descrizione[:2000], "um": um[:30], "quantita": testo(q), "prezzo": testo(p), "importo": testo(imp),
            "data": data.isoformat() if data else None, "sicurezza": sicurezza, "categoria": categoria[:300]}  # fmt: skip


def _da_xpwe(contenuto: bytes) -> dict[str, Any]:
    try:
        doc = X.leggi(contenuto)
    except X.XpweNonValido as e:
        raise FileNonValido(str(e)) from e
    if not doc.voci:
        raise FileNonValido("Il file XPWE è un elenco prezzi: serve un computo o una contabilità, con le voci misurate")
    righe, senza = [], []
    for v in doc.voci:
        e = doc.voce_elenco(v.voce_id)
        imp = doc.importo(v)
        if e is None or imp is None:
            senza.append(v.numero)
        righe.append(_riga(v.numero, e.codice if e else "", e.testo if e else "", e.um if e else "", doc.quantita(v), e.prezzo if e else None, imp, v.data,
                           doc.di_sicurezza(v), percorso(v.categorie)))  # fmt: skip
    avvisi = list(doc.avvisi[:20])
    if senza:
        avvisi.append(f"{len(senza)} voci senza quantità o prezzo: {', '.join(map(str, senza[:10]))}")
    return {"formato": "XPWE", "righe": righe, "avvisi": avvisi, "colonne": [], "fogli": []}


def _da_griglia(griglia: L.Griglia, formato: str, mappa: dict[str, str] | None, foglio: str | None) -> dict[str, Any]:
    trovati = {nome: t for nome, righe in griglia.items() if (t := _testata(righe))}
    nome = foglio if foglio in griglia else max(trovati or griglia, key=lambda n: len(griglia[n]), default=None)
    if nome is None or not griglia[nome]:
        raise FileNonValido("Il file non contiene righe")
    righe = griglia[nome]
    if nome in trovati:
        i0, titoli, campi = trovati[nome]
    else:
        i0 = L._riga_ignota(righe)
        titoli, campi = [L._testo(v) for v in righe[i0]] if i0 >= 0 else [], {}
    larghe = min(max((len(r) for r in righe), default=0), 100)
    titoli = L._titoli_unici(titoli, larghe)
    if mappa is not None:
        if any(c not in CAMPI for c in mappa.values()):
            raise FileNonValido("Abbinamento delle colonne non valido")
        campi = {i: mappa[t] for i, t in enumerate(titoli) if t in mappa}
        if len(set(campi.values())) < len(campi):
            raise FileNonValido("Un dato è abbinato a due colonne: lasciane una sola")
    dati = righe[i0 + 1 :]
    colonne = []
    for i, t in enumerate(titoli):
        valori = [L._testo(r[i]) for r in dati if i < len(r) and r[i] not in (None, "")]
        if valori:
            colonne.append({"titolo": t, "campo": campi.get(i), "esempi": list(dict.fromkeys(v[:80] for v in valori[:50]))[:3]})
    base = {"formato": formato, "colonne": colonne, "fogli": [{"nome": n, "scelto": n == nome} for n in griglia]}
    if not _basta(campi):
        return {**base, "righe": [], "avvisi": ["Colonne non riconosciute: abbina almeno quantità, prezzo o importo, e codice o descrizione"]}

    posto = {c: i for i, c in campi.items()}

    def cella(r, campo: str) -> Any:
        i = posto.get(campo)
        return r[i] if i is not None and i < len(r) else None

    lettori, avvisi = {}, []
    for c in (QUANTITA, PREZZO, IMPORTO):
        lettori[c], ambiguo = L._lettore_numeri(cella(r, c) for r in dati)
        if ambiguo:
            avvisi.append(f"{CAMPI[c]}: numeri con il punto e tre cifre («1.234») letti come decimali. Se sono migliaia, scrivili con la virgola")

    def numero(r, campo: str) -> Decimal | None:
        try:
            return lettori[campo](cella(r, campo))
        except ValueError:
            return None

    out: list[dict[str, Any]] = []
    aperta: dict[str, Any] | None = None
    incompleti: list[str] = []
    diversi: list[int] = []
    ricavati = 0

    def chiudi(v: dict[str, Any], q: Decimal | None, p: Decimal | None, imp: Decimal | None) -> None:
        nonlocal ricavati
        if p is None and imp is not None and q:
            p, ricavati = (imp / q).quantize(Decimal("0.00001")), ricavati + 1
        calcolato = None if p is None or q is None else cent(q * p / 100 if v["um"].strip() == "%" else q * p)
        n = len(out) + 1
        if imp is not None and calcolato is not None and abs(cent(imp) - calcolato) > Decimal("0.01"):
            diversi.append(n)
        out.append(_riga(n, v["codice"], v["descrizione"], v["um"], q, p, cent(imp) if imp is not None else calcolato, v["data"]))

    for r in dati:
        codice, descrizione = re.sub(r"\s+", " ", L._testo(cella(r, CODICE))), L._testo(cella(r, DESCRIZIONE))
        q, p, imp = numero(r, QUANTITA), numero(r, PREZZO), numero(r, IMPORTO)
        completa = q is not None and (p is not None or imp is not None)
        # senza una colonna del codice la descrizione fa da voce
        inizia = bool(codice) if CODICE in posto else bool(descrizione) and completa and not _SOMMANO.match(descrizione)
        if _TOTALE.match(descrizione) or _TOTALE.match(codice):
            continue
        if inizia:
            if aperta is not None and not completa and aperta["codice"].isdigit() and not codice.isdigit():
                aperta["codice"] = codice  # numero d'ordine e tariffa nella stessa colonna, su due righe
                if descrizione:
                    aperta["descrizione"] += "\n" + descrizione
                continue
            if aperta is not None and aperta["um"] and not aperta["codice"].isdigit():
                incompleti.append(aperta["codice"])
            v = {"codice": codice, "descrizione": descrizione, "um": L._testo(cella(r, UM)), "data": _data(cella(r, DATA))}
            if completa:
                chiudi(v, q, p, imp)
                aperta = None
            else:
                aperta = v
        elif aperta is not None:
            sommano = _SOMMANO.match(descrizione)
            if completa and (sommano or p is not None):
                um = (sommano[1].strip() if sommano else "") or L._testo(cella(r, UM))
                aperta["um"] = aperta["um"] or um
                chiudi(aperta, q, p, imp)
                aperta = None
            elif descrizione and q is None and not aperta["descrizione"]:
                aperta["descrizione"] = descrizione
        if len(out) > MASSIMO_RIGHE:
            raise FileNonValido(f"Il file ha più di {MASSIMO_RIGHE} voci: dividilo per SAL")
    if incompleti:
        avvisi.append(f"{len(incompleti)} voci senza quantità o prezzo, non lette: {', '.join(incompleti[:8])}")
    if ricavati:
        avvisi.append(f"{ricavati} prezzi ricavati da importo diviso quantità, perché nel file mancano")
    if diversi:
        avvisi.append(f"In {len(diversi)} voci l'importo del file non è quantità × prezzo: {', '.join(map(str, diversi[:10]))}. Il calcolo usa quantità × prezzo")
    return {**base, "righe": out, "avvisi": avvisi}


def leggi(contenuto: bytes, nome: str, mappa: dict[str, str] | None = None, foglio: str | None = None) -> dict[str, Any]:
    """{formato, righe, totale, avvisi, colonne, fogli}. `mappa` = {titolo della colonna: campo} corretta dall'utente."""
    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione not in ESTENSIONI:
        raise FileNonValido("Formato non previsto: carica un file .xlsx, .xls, .csv, .ods o .xpwe")
    if not contenuto.strip():
        raise FileNonValido("Il file è vuoto")
    if estensione in ("xpwe", "zip"):
        out = _da_xpwe(contenuto)
    else:
        try:
            griglia = L.griglia(contenuto, nome)
        except L.PrezzarioNonValido as e:
            raise FileNonValido(str(e)) from e
        out = _da_griglia(griglia, {"csv": "CSV", "ods": "OpenDocument"}.get(estensione, "Excel"), mappa, foglio)
    if len(out["righe"]) > MASSIMO_RIGHE:
        raise FileNonValido(f"Il file ha più di {MASSIMO_RIGHE} voci: dividilo per SAL")
    return {**out, "totale": testo(somma(Decimal(r["importo"]) for r in out["righe"] if r["importo"] is not None) or ZERO)}
