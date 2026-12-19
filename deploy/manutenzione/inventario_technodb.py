#!/usr/bin/env python3
r"""Inventario di una raccolta di normativa organizzata in cartelle (es. TechnoDB).

Scansiona una cartella con tutte le sottocartelle, in SOLA LETTURA (non sposta, non rinomina,
non apre in scrittura nessun file), e produce un inventario da cui ricavare:
- la struttura delle cartelle (argomenti, sottoargomenti) e quanti file contiene ciascuna;
- i tipi di file presenti;
- gli estremi degli atti riconosciuti nei nomi di file e cartelle (tipo, data, numero, anno)
  con la URN NIR proposta per le leggi e i decreti statali da cercare su Normattiva;
- gli schemi dei nomi di file, per decidere la nomenclatura delle cartelle NORMATIVA di AURA.

Solo libreria standard di Python 3.8+: funziona su Windows, Linux e macOS senza installare nulla.

Uso (Windows, dal Prompt dei comandi o da PowerShell):
    py inventario_technodb.py "C:\Users\nome\Documents\claude\TechnoDB"
    py inventario_technodb.py "C:\...\TechnoDB" --uscita "C:\temp\inventario" --impronte

Uso (Linux, es. in produzione):
    python3 inventario_technodb.py /mnt/contratti/TechnoDB

Opzioni:
    --uscita CARTELLA   dove scrivere i risultati (predefinita: inventario_technodb_AAAAMMGG_HHMM
                        accanto a questo script). Non può stare dentro la cartella scansionata.
    --impronte          calcola anche lo SHA-256 di ogni file (più lento: legge tutti i file),
                        utile per trovare i doppioni.
    --profondita N      livelli di cartella riportati in colonne separate (predefinito 6).

Risultati (CSV con separatore ";" e codifica UTF-8 con BOM, si aprono con Excel):
    file.csv          un file per riga, con livelli di cartella ed estremi riconosciuti
    cartelle.csv      una cartella per riga: numero di file (propri e totali), dimensione, tipi
    atti.csv          un atto per riga (estremi senza doppioni) con i file che lo contengono
    collegamenti.csv  i collegamenti Internet (.url, .webloc, .desktop) con l'indirizzo
    errori.csv        le cartelle o i file che non si sono potuti leggere
    riepilogo.md      sintesi leggibile: albero delle cartelle, tipi, schemi dei nomi, esito
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

VERSIONE = "1.0 (18/12/2026)"

# --------------------------------------------------------------------------------------------
# Riconoscimento degli estremi
# --------------------------------------------------------------------------------------------

MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
    "gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7, "ago": 8,
    "set": 9, "sett": 9, "ott": 10, "nov": 11, "dic": 12,
}  # fmt: skip

# (espressione del tipo, codice, descrizione, (autorità, denominazione URN) o None)
# L'ordine conta: le forme più lunghe prima delle più corte.
_TIPI = [
    (r"legge\s+costituzionale", "LCOST", "Legge costituzionale", ("stato", "legge.costituzionale")),
    (r"legge\s+regionale|l\.?\s?r\.?|lr", "LR", "Legge regionale", None),
    (r"regolamento\s+regionale|r\.?\s?r\.?", "RR", "Regolamento regionale", None),
    (r"decreto\s+legislativo|d\.?\s?lgs\.?|dlgs|d\.?\s?l\.?\s?vo|dlvo", "DLGS", "Decreto legislativo",
     ("stato", "decreto.legislativo")),
    (r"decreto[\s-]+legge|d\.?\s?l\.?(?=\s*\d)|dl(?=\s*\d)", "DL", "Decreto-legge", ("stato", "decreto.legge")),
    (r"decreto\s+del\s+presidente\s+della\s+repubblica|d\.?\s?p\.?\s?r\.?|dpr", "DPR",
     "Decreto del Presidente della Repubblica", ("stato", "decreto.del.presidente.della.repubblica")),
    (r"decreto\s+del\s+presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?|d\.?\s?p\.?\s?c\.?\s?m\.?|dpcm",
     "DPCM", "Decreto del Presidente del Consiglio dei ministri",
     ("stato", "decreto.del.presidente.del.consiglio.dei.ministri")),
    (r"decreto\s+interministeriale|d\.?\s?i\.?\s?m\.?|dim", "DIM", "Decreto interministeriale", None),
    (r"decreto\s+ministeriale|d\.?\s?m\.?|dm", "DM", "Decreto ministeriale", None),
    (r"decreto\s+direttoriale|d\.?\s?d\.?|dd", "DD", "Decreto direttoriale", None),
    (r"regio\s+decreto|r\.?\s?d\.?|rd", "RD", "Regio decreto", ("stato", "regio.decreto")),
    (r"deliberazione\s+(?:della\s+)?giunta\s+regionale|d\.?\s?g\.?\s?r\.?|dgr", "DGR",
     "Delibera di Giunta regionale", None),
    (r"lettera\s+circolare|l\.?\s?c\.?(?=\s*(?:n|prot|\d))", "LC", "Lettera circolare", None),
    (r"circolare|circ\.?", "CIRC", "Circolare", None),
    (r"deliberazione|delibera|del\.", "DEL", "Delibera", None),
    (r"direttiva(?:\s+\(?(?:ue|ce|cee)\)?)?|dir\.?\s?(?:ue|ce)", "DIR_UE", "Direttiva UE", None),
    (r"regolamento\s+\(?(?:ue|ce|cee)\)?|reg\.?\s?\(?(?:ue|ce)\)?", "REG_UE", "Regolamento UE", None),
    (r"regola\s+tecnica\s+verticale|rtv|rto|regola\s+tecnica\s+orizzontale", "RT", "Regola tecnica VVF", None),
    (r"legge|l\.(?=\s*\d)|l(?=\s*\d)", "L", "Legge", ("stato", "legge")),
    (r"uni\s+en\s+iso|uni\s+en|uni\s+iso|uni|cei\s+en|cei|en\s+iso|iso", "NT", "Norma tecnica", None),
]
_TIPI_RE = [(re.compile(rf"(?<![a-z0-9])(?:{rx})(?![a-z])", re.IGNORECASE), cod, descr, urn)
            for rx, cod, descr, urn in _TIPI]

_MESI_RX = "|".join(sorted(MESI, key=len, reverse=True))
_DATA_ESTESA = re.compile(rf"(?<!\d)(\d{{1,2}})\s*(?:°|o)?\s+({_MESI_RX})\.?\s+(\d{{4}}|\d{{2}})(?!\d)", re.IGNORECASE)
_DATA_NUM = re.compile(r"(?<!\d)(\d{1,2})[-./ ](\d{1,2})[-./ ](\d{4}|\d{2})(?!\d)")
_DATA_ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})[-./ ]?(\d{2})[-./ ]?(\d{2})(?!\d)")
_NUMERO_N = re.compile(r"(?:\bn\.?|\bnr\.?|\bnum\.?|\bnumero|\bn°|\bn\s)\s*(\d{1,5})"
                       r"(?:\s*/\s*((?:19|20)\d{2}|\d{2})(?!\d)|\s+del(?:l')?\s*((?:19|20)\d{2})(?!\d))?", re.IGNORECASE)
# numero e anno: 81/2008, 81-08, 81_2008 (il trattino basso diventa spazio), 81 2008, 152 del 2006
_NUMERO_ANNO = re.compile(r"(?<![\d/.-])(\d{1,5})(?:\s*[/-]\s*((?:19|20)\d{2}|\d{2})|\s+(?:del(?:l')?\s*)?((?:19|20)\d{2}))(?![\d/.-])", re.IGNORECASE)
_NUMERO_UE = re.compile(r"(?<!\d)(\d{1,5})\s*[/ -]\s*(\d{1,5})(?:\s*/\s*(ue|ce|cee))?", re.IGNORECASE)
_NUMERO_SOLO = re.compile(r"^\s*(?:n\.?\s*)?(\d{1,5})(?![\d/.-])", re.IGNORECASE)
_RTV = re.compile(r"\b(?:v|s)\.?\s?(\d{1,2})\b", re.IGNORECASE)
_NT_CODICE = re.compile(r"((?:uni|cei|en|iso)(?:\s+(?:en|iso|ts|tr|cei))*)\s*[-_ ]?\s*(\d{2,5}(?:[-_.:]\d{1,4})*)", re.IGNORECASE)


def _anno4(a: str) -> int:
    n = int(a)
    if len(a) == 4:
        return n
    return 1900 + n if n >= 40 else 2000 + n


def _data_valida(a: int, m: int, g: int) -> str:
    try:
        d = date(a, m, g)
    except ValueError:
        return ""
    if not (1861 <= d.year <= date.today().year + 1):
        return ""
    return d.isoformat()


def _normalizza(testo: str) -> str:
    t = unicodedata.normalize("NFKC", testo)
    t = t.replace("_", " ").replace("+", " ")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _trova_data(s: str) -> tuple[str, int, int]:
    """(data ISO, inizio, fine) della prima data nel testo, oppure ("", -1, -1)."""
    trovate = []
    for m in _DATA_ESTESA.finditer(s):
        iso = _data_valida(_anno4(m.group(3)), MESI[m.group(2).lower()], int(m.group(1)))
        if iso:
            trovate.append((m.start(), iso, m.end()))
    for m in _DATA_ISO.finditer(s):
        iso = _data_valida(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            trovate.append((m.start(), iso, m.end()))
    for m in _DATA_NUM.finditer(s):
        iso = _data_valida(_anno4(m.group(3)), int(m.group(2)), int(m.group(1)))
        if iso:
            trovate.append((m.start(), iso, m.end()))
    if not trovate:
        return "", -1, -1
    inizio, iso, fine = min(trovate)
    return iso, inizio, fine


def riconosci(testo: str) -> dict | None:
    """Estremi del primo atto citato nel testo (nome di file o di cartella), o None."""
    s = _normalizza(Path(testo).stem if "." in testo[-6:] else testo)
    migliore = None
    for rx, cod, descr, urn in _TIPI_RE:
        for m in rx.finditer(s):
            if migliore is None or m.start() < migliore[0].start():
                migliore = (m, cod, descr, urn)
            break
    if migliore is None:
        return None
    m, cod, descr, urn = migliore
    coda = s[m.end(): m.end() + 70]
    risultato = {"tipo": cod, "tipo_descrizione": descr, "data": "", "numero": "", "anno": "",
                 "urn_proposta": "", "affidabilita": "bassa", "testo_riconosciuto": ""}

    if cod == "NT":
        n = _NT_CODICE.match(s[m.start():])
        if not n:
            return None
        sigla = re.sub(r"\s+", " ", n.group(1).upper())
        risultato.update(numero=f"{sigla} {n.group(2).replace('_', '-')}", affidabilita="media",
                         testo_riconosciuto=n.group(0))
        anno = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", s[n.end(): n.end() + 12])
        if anno:
            risultato["anno"] = anno.group(1)
        return risultato

    if cod in ("DIR_UE", "REG_UE"):
        u = _NUMERO_UE.search(coda)
        if u:
            a, b = u.group(1), u.group(2)
            def e_anno(x: str) -> bool:
                return len(x) == 4 and 1950 <= int(x) <= date.today().year + 1

            # dal 2015 anno/numero (2024/1275); prima i regolamenti numero/anno (1907/2006)
            if e_anno(a) and not e_anno(b):
                risultato.update(anno=a, numero=b)
            elif e_anno(b) and not e_anno(a):
                risultato.update(anno=b, numero=a)
            else:
                risultato.update(anno=a, numero=b)
            risultato["affidabilita"] = "media"
        risultato["testo_riconosciuto"] = s[m.start(): m.end() + (u.end() if u else 0)]
        return risultato if u else None

    if cod == "RT":
        v = _RTV.search(coda[:20])
        if v:
            risultato.update(numero=f"V.{int(v.group(1))}", affidabilita="media",
                             testo_riconosciuto=s[m.start(): m.end() + v.end()])
        else:
            risultato.update(testo_riconosciuto=s[m.start(): m.end()])
        return risultato

    data_iso, d_ini, d_fine = _trova_data(coda)
    numero = anno = ""
    if not data_iso:
        # data prima del tipo: "2008-04-09 DLgs 81"
        data_prima, _, _ = _trova_data(s[: m.start()])
        if data_prima:
            data_iso = data_prima
            d_ini = d_fine = -1
    n = _NUMERO_N.search(coda)
    if n:
        numero = n.group(1)
        if n.group(2) or n.group(3):
            anno = str(_anno4(n.group(2) or n.group(3)))
    else:
        na = None
        for cand in _NUMERO_ANNO.finditer(coda):
            # scarta i pezzi che fanno parte della data già trovata
            if d_ini >= 0 and d_ini <= cand.start() < d_fine:
                continue
            na = cand
            break
        if na:
            numero, anno = na.group(1), str(_anno4(na.group(2) or na.group(3)))
        elif data_iso:
            solo = _NUMERO_SOLO.match(coda)
            if solo and not (d_ini >= 0 and d_ini <= solo.start(1) < d_fine):
                numero = solo.group(1)
    if data_iso and not anno:
        anno = data_iso[:4]
    if data_iso and anno and data_iso[:4] != anno:
        anno = data_iso[:4]
    numero = numero.lstrip("0") or numero

    fine = max([x for x in (d_fine, n.end() if n else -1) if x >= 0] or [0])
    risultato.update(data=data_iso, numero=numero, anno=anno,
                     testo_riconosciuto=s[m.start(): m.end() + fine].strip())
    if not (data_iso or numero or anno):
        return None
    if data_iso and numero:
        risultato["affidabilita"] = "alta"
    elif (numero and anno) or data_iso:
        risultato["affidabilita"] = "media"
    if urn and numero:
        estremi = data_iso or anno
        if estremi:
            risultato["urn_proposta"] = f"urn:nir:{urn[0]}:{urn[1]}:{estremi};{numero}"
    return risultato


# --------------------------------------------------------------------------------------------
# Schemi dei nomi
# --------------------------------------------------------------------------------------------

def schema_nome(nome: str) -> str:
    """Forma astratta di un nome: cifre -> 9, lettere -> a/A, separatori invariati."""
    stem = Path(nome).stem
    out = re.sub(r"\d+", "9", stem)
    out = re.sub(r"[A-ZÀ-Ý]+", "A", out)
    out = re.sub(r"[a-zß-ÿ]+", "a", out)
    out = re.sub(r"(?:Aa)+", "Aa", out)
    return out[:60]


# --------------------------------------------------------------------------------------------
# Scansione
# --------------------------------------------------------------------------------------------

def _percorso_lungo(p: Path) -> str:
    """Su Windows aggiunge il prefisso \\?\\ per i percorsi oltre 260 caratteri."""
    s = str(p)
    if os.name == "nt" and not s.startswith("\\\\?\\"):
        s = os.path.abspath(s)
        if s.startswith("\\\\"):
            return "\\\\?\\UNC\\" + s[2:]
        return "\\\\?\\" + s
    return s


def _leggi_collegamento(percorso: str, est: str) -> str:
    try:
        with open(percorso, "r", encoding="utf-8", errors="replace") as f:
            testo = f.read(20000)
    except OSError:
        return ""
    if est == ".webloc":
        m = re.search(r"<string>(.*?)</string>", testo, re.DOTALL)
        return m.group(1).strip() if m else ""
    m = re.search(r"^\s*URL\s*=\s*(\S+)", testo, re.MULTILINE | re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _sha256(percorso: str) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def scansiona(radice: Path, impronte: bool, profondita: int, avanzamento=True):
    file_righe: list[dict] = []
    cartelle: dict[str, dict] = {}
    collegamenti: list[dict] = []
    errori: list[dict] = []
    radice_str = _percorso_lungo(radice)
    ultimo = time.time()

    def rel(path_str: str) -> str:
        r = os.path.relpath(path_str, radice_str)
        return "" if r == "." else r.replace("\\", "/")

    pila = [radice_str]
    while pila:
        corrente = pila.pop()
        rel_c = rel(corrente)
        info = cartelle.setdefault(rel_c, {"file_propri": 0, "byte_propri": 0, "sottocartelle": 0,
                                           "estensioni": Counter()})
        try:
            voci = list(os.scandir(corrente))
        except OSError as e:
            errori.append({"percorso": rel_c or ".", "errore": f"{type(e).__name__}: {e}"})
            continue
        for v in sorted(voci, key=lambda x: x.name.lower(), reverse=True):
            try:
                if v.is_symlink():
                    errori.append({"percorso": rel(v.path), "errore": "collegamento simbolico non seguito"})
                    continue
                if v.is_dir(follow_symlinks=False):
                    info["sottocartelle"] += 1
                    pila.append(v.path)
                    continue
                st = v.stat(follow_symlinks=False)
            except OSError as e:
                errori.append({"percorso": rel(v.path), "errore": f"{type(e).__name__}: {e}"})
                continue
            r = rel(v.path)
            parti = r.split("/")
            est = os.path.splitext(v.name)[1].lower()
            riga = {
                "percorso": r,
                "cartella": "/".join(parti[:-1]),
                "nome": v.name,
                "estensione": est or "(nessuna)",
                "byte": st.st_size,
                "modificato": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "profondita": len(parti) - 1,
                "schema_nome": schema_nome(v.name),
            }
            for i in range(profondita):
                riga[f"livello_{i + 1}"] = parti[i] if i < len(parti) - 1 else ""
            est_nome = riconosci(v.name)
            origine = "nome"
            if est_nome is None:
                # gli estremi possono stare nel nome della cartella che contiene il file
                for cartella in reversed(parti[:-1]):
                    est_nome = riconosci(cartella)
                    if est_nome:
                        origine = "cartella"
                        break
            est_nome = est_nome or {}
            riga.update({
                "atto_tipo": est_nome.get("tipo", ""),
                "atto_descrizione": est_nome.get("tipo_descrizione", ""),
                "atto_data": est_nome.get("data", ""),
                "atto_numero": est_nome.get("numero", ""),
                "atto_anno": est_nome.get("anno", ""),
                "urn_proposta": est_nome.get("urn_proposta", ""),
                "affidabilita": est_nome.get("affidabilita", ""),
                "riconosciuto_da": origine if est_nome else "",
                "testo_riconosciuto": est_nome.get("testo_riconosciuto", ""),
            })
            if est in (".url", ".webloc", ".desktop"):
                indirizzo = _leggi_collegamento(v.path, est)
                riga["collegamento"] = indirizzo
                urn = re.search(r"urn:nir:[a-z.]+:[a-z.]+:\d{4}(?:-\d{2}-\d{2})?;\d+", indirizzo, re.IGNORECASE)
                if urn and not riga["urn_proposta"]:
                    riga.update(urn_proposta=urn.group(0), riconosciuto_da="collegamento",
                                affidabilita="alta", atto_tipo=riga["atto_tipo"] or "URN",
                                atto_descrizione=riga["atto_descrizione"] or "Atto con URN nel collegamento")
                collegamenti.append({"percorso": r, "indirizzo": indirizzo})
            else:
                riga["collegamento"] = ""
            if impronte:
                try:
                    riga["sha256"] = _sha256(v.path)
                except OSError as e:
                    riga["sha256"] = ""
                    errori.append({"percorso": r, "errore": f"impronta: {type(e).__name__}: {e}"})
            file_righe.append(riga)
            info["file_propri"] += 1
            info["byte_propri"] += st.st_size
            info["estensioni"][riga["estensione"]] += 1
            if avanzamento and time.time() - ultimo > 2:
                print(f"  ... {len(file_righe)} file letti, cartella {rel_c[-80:] or '.'}", file=sys.stderr)
                ultimo = time.time()
    return file_righe, cartelle, collegamenti, errori


def totali_cartelle(cartelle: dict[str, dict]) -> dict[str, dict]:
    tot = {k: {"file_totali": 0, "byte_totali": 0} for k in cartelle}
    for k, v in cartelle.items():
        parti = k.split("/") if k else []
        for i in range(len(parti) + 1):
            antenato = "/".join(parti[:i])
            if antenato in tot:
                tot[antenato]["file_totali"] += v["file_propri"]
                tot[antenato]["byte_totali"] += v["byte_propri"]
    return tot


# --------------------------------------------------------------------------------------------
# Scrittura dei risultati
# --------------------------------------------------------------------------------------------

def _scrivi_csv(percorso: Path, righe: list[dict], colonne: list[str]) -> None:
    with open(percorso, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colonne, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for r in righe:
            w.writerow(r)


def _mb(n: int) -> str:
    return f"{n / 1_048_576:,.1f} MB".replace(",", "X").replace(".", ",").replace("X", ".")


def scrivi(uscita: Path, radice: Path, file_righe, cartelle, collegamenti, errori,
           impronte: bool, profondita: int, durata: float) -> None:
    uscita.mkdir(parents=True, exist_ok=True)
    livelli = [f"livello_{i + 1}" for i in range(profondita)]
    colonne_file = (["percorso", "cartella"] + livelli + ["nome", "estensione", "byte", "modificato",
                     "profondita", "atto_tipo", "atto_descrizione", "atto_data", "atto_numero",
                     "atto_anno", "urn_proposta", "affidabilita", "riconosciuto_da",
                     "testo_riconosciuto", "collegamento", "schema_nome"]
                    + (["sha256"] if impronte else []))
    _scrivi_csv(uscita / "file.csv", sorted(file_righe, key=lambda r: r["percorso"].lower()), colonne_file)

    tot = totali_cartelle(cartelle)
    righe_c = []
    for k in sorted(cartelle, key=str.lower):
        v = cartelle[k]
        righe_c.append({
            "cartella": k or ".",
            "livello": 0 if not k else k.count("/") + 1,
            "nome": k.split("/")[-1] if k else radice.name,
            "file_propri": v["file_propri"],
            "file_totali": tot[k]["file_totali"],
            "sottocartelle": v["sottocartelle"],
            "mb_totali": round(tot[k]["byte_totali"] / 1_048_576, 2),
            "estensioni": ", ".join(f"{e} {n}" for e, n in v["estensioni"].most_common()),
            "estremi_nel_nome": (riconosci(k.split("/")[-1]) or {}).get("testo_riconosciuto", "") if k else "",
        })
    _scrivi_csv(uscita / "cartelle.csv", righe_c, list(righe_c[0].keys()) if righe_c else ["cartella"])

    atti: dict[tuple, dict] = {}
    for r in file_righe:
        if not r["atto_tipo"]:
            continue
        chiave = (r["atto_tipo"], r["atto_data"] or r["atto_anno"], r["atto_numero"])
        a = atti.setdefault(chiave, {
            "tipo": r["atto_tipo"], "descrizione": r["atto_descrizione"], "data": r["atto_data"],
            "anno": r["atto_anno"], "numero": r["atto_numero"], "urn_proposta": r["urn_proposta"],
            "affidabilita": r["affidabilita"], "n_file": 0, "argomenti": set(), "esempio": r["percorso"]})
        a["n_file"] += 1
        a["argomenti"].add(r.get("livello_1") or "(radice)")
        if not a["data"] and r["atto_data"]:
            a["data"] = r["atto_data"]
    righe_a = []
    for a in sorted(atti.values(), key=lambda x: (x["tipo"], x["anno"] or "", x["numero"])):
        a = dict(a)
        a["argomenti"] = " | ".join(sorted(a["argomenti"]))
        righe_a.append(a)
    _scrivi_csv(uscita / "atti.csv", righe_a, ["tipo", "descrizione", "data", "anno", "numero",
                                               "urn_proposta", "affidabilita", "n_file", "argomenti", "esempio"])
    _scrivi_csv(uscita / "collegamenti.csv", collegamenti, ["percorso", "indirizzo"])
    _scrivi_csv(uscita / "errori.csv", errori, ["percorso", "errore"])

    # ---- riepilogo.md
    n = len(file_righe)
    byte = sum(r["byte"] for r in file_righe)
    riconosciuti = [r for r in file_righe if r["atto_tipo"]]
    per_aff = Counter(r["affidabilita"] for r in riconosciuti)
    per_tipo = Counter(r["atto_descrizione"] for r in riconosciuti)
    est = Counter(r["estensione"] for r in file_righe)
    righe = [
        f"# Inventario di {radice}",
        "",
        f"Scansione del {datetime.now():%d/%m/%Y %H:%M}, script versione {VERSIONE}, durata {durata:.0f} s. "
        "Sola lettura: nessun file è stato modificato.",
        "",
        "## Numeri",
        f"- File: **{n}** ({_mb(byte)}); cartelle: **{len(cartelle)}**; profondità massima: "
        f"{max((r['profondita'] for r in file_righe), default=0)}",
        f"- File con estremi riconosciuti: **{len(riconosciuti)}** "
        f"({(100 * len(riconosciuti) / n if n else 0):.0f}%): affidabilità alta {per_aff['alta']}, "
        f"media {per_aff['media']}, bassa {per_aff['bassa']}",
        f"- Atti distinti riconosciuti: **{len(atti)}**, di cui con URN proposta per Normattiva: "
        f"{sum(1 for a in atti.values() if a['urn_proposta'])}",
        f"- Collegamenti Internet: {len(collegamenti)}; errori di lettura: {len(errori)}",
        "",
        "## Tipi di file",
        "| Estensione | File |",
        "|---|---|",
        *[f"| {e} | {c} |" for e, c in est.most_common(25)],
        "",
        "## Tipi di atto riconosciuti",
        "| Tipo | File |",
        "|---|---|",
        *[f"| {t} | {c} |" for t, c in per_tipo.most_common()],
        "",
        "## Albero delle cartelle (fino al 3° livello, file totali)",
        "",
    ]
    for c in righe_c:
        if c["livello"] == 0 or c["livello"] > 3:
            continue
        righe.append(f"{'  ' * (c['livello'] - 1)}- {c['nome']} — {c['file_totali']} file"
                     f"{', ' + str(c['sottocartelle']) + ' sottocartelle' if c['sottocartelle'] else ''}")
    righe += ["", "## Schemi dei nomi di file più frequenti, per cartella di primo livello",
              "(9 = cifre, A/a = lettere maiuscole/minuscole; esempio tra parentesi)", ""]
    per_l1: dict[str, Counter] = defaultdict(Counter)
    esempi: dict[tuple, str] = {}
    for r in file_righe:
        l1 = r.get("livello_1") or "(radice)"
        per_l1[l1][r["schema_nome"]] += 1
        esempi.setdefault((l1, r["schema_nome"]), r["nome"])
    for l1 in sorted(per_l1, key=str.lower):
        righe.append(f"### {l1}")
        for schema, c in per_l1[l1].most_common(5):
            righe.append(f"- `{schema}` × {c} (es. {esempi[(l1, schema)]})")
        righe.append("")
    righe += ["## Esempi di nomi NON riconosciuti (fino a 40)", ""]
    for r in [x for x in file_righe if not x["atto_tipo"]][:40]:
        righe.append(f"- {r['percorso']}")
    if errori:
        righe += ["", "## Errori di lettura (primi 20)", ""]
        righe += [f"- {e['percorso']}: {e['errore']}" for e in errori[:20]]
    (uscita / "riepilogo.md").write_text("\n".join(righe) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Inventario in sola lettura di una raccolta di normativa in cartelle.")
    p.add_argument("cartella", help="cartella da scansionare (es. il percorso di TechnoDB)")
    p.add_argument("--uscita", help="cartella dei risultati")
    p.add_argument("--impronte", action="store_true", help="calcola lo SHA-256 di ogni file")
    p.add_argument("--profondita", type=int, default=6, help="livelli di cartella in colonne (6)")
    a = p.parse_args(argv)

    radice = Path(a.cartella).expanduser()
    if not radice.is_dir():
        print(f"ERRORE: la cartella non esiste o non è raggiungibile: {radice}", file=sys.stderr)
        return 2
    radice = radice.resolve()
    uscita = Path(a.uscita).expanduser().resolve() if a.uscita else \
        Path(__file__).resolve().parent / f"inventario_technodb_{datetime.now():%Y%m%d_%H%M}"
    try:
        uscita.relative_to(radice)
        print("ERRORE: la cartella dei risultati non può stare dentro quella scansionata.", file=sys.stderr)
        return 2
    except ValueError:
        pass

    print(f"Scansione in sola lettura di: {radice}", file=sys.stderr)
    inizio = time.time()
    file_righe, cartelle, collegamenti, errori = scansiona(radice, a.impronte, max(1, a.profondita))
    scrivi(uscita, radice, file_righe, cartelle, collegamenti, errori, a.impronte,
           max(1, a.profondita), time.time() - inizio)
    riconosciuti = sum(1 for r in file_righe if r["atto_tipo"])
    print(f"FATTO: {len(file_righe)} file in {len(cartelle)} cartelle, estremi riconosciuti in "
          f"{riconosciuti} file, {len(errori)} errori.", file=sys.stderr)
    print(f"Risultati in: {uscita}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
