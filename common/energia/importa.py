"""Importazione dei fogli di calcolo della voce Energia: riconoscimento del file, anteprima, conferma.

I file veri dell'ente non stanno nel repository: li carica l'utente. Un'area espone `IMPORTATORI`; ogni
[Importatore] riconosce il file dalle intestazioni e restituisce [Righe] per tabella. Le sedi si scrivono con
`sede_codice` (codice o denominazione del file): [Sedi] le risolve, anche con i codici vecchi tramite
gli abbinamenti confermati dall'utente (tabella energia_codici_sede), e chiede quelle che non trova.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO, StringIO
from typing import Any

Fogli = dict[str, list[list[Any]]]  # nome del foglio -> righe di celle (None = vuota)


@dataclass
class RigaImportata:
    tabella: str
    valori: dict[str, Any]  # colonne del modello; `sede_codice` al posto di sede_id
    chiave: tuple[str, ...]  # colonne che identificano la riga già presente (aggiorna invece di duplicare)
    origine: str = ""  # foglio e riga, per i messaggi
    avvisi: list[str] = field(default_factory=list)
    luoghi: tuple[str, ...] = ()  # testi con il comune, dal più sicuro: per l'ambito di un impianto senza sede
    ambito: str | None = None  # colonna Ambito del file


@dataclass(frozen=True)
class Importatore:
    codice: str
    nome: str
    scheda: str  # permesso richiesto: energia.<scheda> «usa»
    riconosce: Callable[[Fogli], bool]
    leggi: Callable[[Fogli], list[RigaImportata]]


def leggi_fogli(contenuto: bytes, nome: str) -> Fogli:
    """Fogli di un .xlsx/.xlsm (openpyxl, solo valori) o .xls (xlrd), oppure un .csv. Le date restano date."""
    if nome.lower().endswith((".csv", ".txt")):
        return leggi_csv(contenuto, nome)
    if nome.lower().endswith(".xls"):
        import xlrd

        libro = xlrd.open_workbook(file_contents=contenuto)

        def cella(c):
            if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                return None
            if c.ctype == xlrd.XL_CELL_DATE:
                try:
                    return xlrd.xldate_as_datetime(c.value, libro.datemode)
                except (ValueError, OverflowError):
                    return c.value
            if c.ctype == xlrd.XL_CELL_BOOLEAN:
                return bool(c.value)
            return c.value

        return {s.name: [[cella(c) for c in s.row(r)] for r in range(s.nrows)] for s in libro.sheets()}
    import openpyxl

    libro = openpyxl.load_workbook(BytesIO(contenuto), data_only=True, read_only=True)
    uscita: Fogli = {}
    for f in libro.worksheets:
        righe, vuote = [], 0
        for r in f.iter_rows(values_only=True):  # alcuni modelli dichiarano decine di migliaia di righe vuote
            piena = any(v is not None for v in r)
            vuote = 0 if piena else vuote + 1
            righe.append(list(r))
            if vuote > 200:
                break
        uscita[f.title] = righe[: len(righe) - vuote]
    libro.close()
    return uscita


_NUMERO = re.compile(r"-?(0|[1-9]\d{0,14}|[1-9]\d{0,2}(\.\d{3})+)(,\d+)?")
_DATA = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?: (\d{1,2}):(\d{2})(?::\d{2})?)?")


def leggi_csv(contenuto: bytes, nome: str) -> Fogli:
    """Un CSV come unico foglio, con il nome del file. Nel CSV di AURA (colonna «tabella») i testi restano testi; in un foglio
    salvato in CSV numeri e date tornano numeri e date, come nel foglio, tranne i codici con gli zeri davanti."""
    try:
        testo = contenuto.decode("utf-8-sig")
    except UnicodeDecodeError:
        testo = contenuto.decode("cp1252", errors="replace")  # CSV di Excel per Windows
    prima = testo.split("\n", 1)[0]
    separatore = max(";\t,", key=prima.count)
    righe = [[c.strip() or None for c in r] for r in csv.reader(StringIO(testo, newline=""), delimiter=separatore)]
    if not righe or not any(any(c for c in r) for r in righe):
        raise ValueError("CSV vuoto")
    if "tabella" not in {norma(c) for c in righe[0]}:
        righe = [[_cella_csv(c) for c in r] for r in righe]
    return {re.sub(r"\.(csv|txt)$", "", nome.rsplit("/", 1)[-1], flags=re.I): righe}


def _cella_csv(t: str | None) -> Any:
    if t is None:
        return None
    if m := _DATA.fullmatch(t):
        try:
            return datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4] or 0), int(m[5] or 0))
        except ValueError:
            return t
    if _NUMERO.fullmatch(t):
        n = t.replace(".", "")
        return float(n.replace(",", ".")) if "," in n else int(n)
    return {"VERO": True, "FALSO": False}.get(t, t)


def norma(v: Any) -> str:
    """Intestazione confrontabile: minuscola, senza spazi doppi né a capo."""
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def intestazioni(righe: list[list[Any]], attese: set[str], entro: int = 20) -> tuple[int, dict[str, int]] | None:
    """Prima riga (entro le prime [entro]) che contiene tutte le intestazioni [attese] (già normalizzate):
    indice della riga e colonna di ogni intestazione (la prima, se ripetuta)."""
    for i, r in enumerate(righe[:entro]):
        nomi: dict[str, int] = {}
        for j, v in enumerate(r):
            if v is not None:
                nomi.setdefault(norma(v), j)
        if attese <= set(nomi):
            return i, nomi
    return None


def codice_testo(v: Any) -> str | None:
    """Codice letto da Excel come numero («2490000207672.0») senza decimali; None se vuoto."""
    if v is None or v == "":
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip() or None


def pdr(v: Any) -> str | None:
    """PDR a 14 cifre: Excel toglie gli zeri iniziali. Un testo non numerico (es. «in fase di ottenimento») → None."""
    t = codice_testo(v)
    return t.zfill(14) if t and t.isdigit() and len(t) <= 14 else None


def pod(v: Any) -> str | None:
    """POD in maiuscolo senza spazi se ha la forma IT + 3 cifre + E + 8 cifre (e carattere di controllo), altrimenti None."""
    t = re.sub(r"\s", "", str(v or "")).upper()
    return t if re.fullmatch(r"IT\d{3}E\d{8}[A-Z0-9]?", t) else None
