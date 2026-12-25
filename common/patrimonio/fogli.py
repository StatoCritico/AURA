"""Fogli di calcolo del Patrimonio: esportazione di una tabella in .ods, .xlsx o .csv (pulsante
"Apri in LibreOffice") e lettura del file modificato per reimportarlo, e dei vecchi elenchi esportati.

Prima riga: i titoli delle colonne (etichette o nomi dei campi, si riconoscono tutti e due).
Le date sono date vere, i numeri numeri, i sì/no booleani: LibreOffice e Excel li mostrano e
li ordinano bene. Nessun servizio esterno: openpyxl per .xlsx, odfpy per .ods (già usato da
pa-common), csv con ";" e BOM per Excel in italiano.

Un testo che comincia come una formula (= + - @ o tabulazione) non si esegue mai: in .xlsx e .ods la cella è
di tipo testo (in .xlsx con il «prefisso apostrofo» di Excel, che non si vede), nel .csv ha davanti un
apostrofo, che [leggi] toglie: la reimportazione ritrova il valore di partenza.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from typing import Any

FORMATI = {
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}
MAX_RIGHE = 50_000  # righe lette da un file (oltre: errore, non un troncamento silenzioso)


MAX_TESTO = 32_767  # caratteri di una cella di Excel
_FORMULA = re.compile(r"'*[=+\-@\t\r]")
_NEGATIVO = re.compile(r"-\d+([.,]\d+)?")
_NON_AMMESSI = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # rifiutati dai formati XML


class FoglioNonValido(ValueError):
    pass


def e_formula(testo: str) -> bool:
    """Il testo sarebbe letto come una formula (un numero negativo no)."""
    return bool(_FORMULA.match(testo)) and not _NEGATIVO.fullmatch(testo)


def con_apostrofo(testo: str) -> str:
    return "'" + testo if e_formula(testo) else testo


def senza_apostrofo(testo: str) -> str:
    """Il contrario di [con_apostrofo], per i .csv esportati e reimportati."""
    return testo[1:] if testo[:1] == "'" and e_formula(testo) else testo


def cella_testo(cella) -> None:
    """Cella di openpyxl con un testo che sembra una formula: resta testo, anche riscrivendola in Excel."""
    if isinstance(cella.value, str) and e_formula(cella.value):
        cella.data_type = "s"
        cella.quotePrefix = True


def _testo_ammesso(v: str) -> str:
    v = _NON_AMMESSI.sub("", v)
    return v if len(v) <= MAX_TESTO else v[:MAX_TESTO - 15] + " […] (tagliato)"


# --------------------------------------------------------------------------- scrittura

def scrivi(formato: str, titoli: list[str], righe: list[list[Any]], nome_foglio: str = "Dati") -> bytes:
    if formato == "xlsx":
        return _scrivi_xlsx(titoli, righe, nome_foglio)
    if formato == "ods":
        return _scrivi_ods(titoli, righe, nome_foglio)
    if formato == "csv":
        return _scrivi_csv(titoli, righe)
    raise FoglioNonValido(f"Formato non supportato: {formato}")


def _scrivi_xlsx(titoli, righe, nome_foglio) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = _nome_foglio(nome_foglio)
    ws.append([_testo_ammesso(str(t)) for t in titoli])
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in righe:
        ws.append([_per_excel(v) for v in r])
    for r in ws.iter_rows():
        for c in r:
            cella_testo(c)
    ws.freeze_panes = "B2"
    for i, t in enumerate(titoli, start=1):
        larghezza = max(10, min(60, max([len(str(t)), *(len(str(r[i - 1])) for r in righe[:200] if i <= len(r) and r[i - 1] is not None)]) + 2))
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = larghezza
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _nome_foglio(nome: str) -> str:
    return re.sub(r"[\[\]:*?/\\']+", " ", _testo_ammesso(nome)).strip()[:31] or "Dati"


def _per_excel(v):
    if isinstance(v, dict | list):
        import json

        v = json.dumps(v, ensure_ascii=False)
    return _testo_ammesso(v) if isinstance(v, str) else v


def _scrivi_ods(titoli, righe, nome_foglio) -> bytes:
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.style import Style, TableCellProperties, TextProperties
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    doc = OpenDocumentSpreadsheet()
    grassetto = Style(name="titolo", family="table-cell")
    grassetto.addElement(TextProperties(fontweight="bold"))
    grassetto.addElement(TableCellProperties(backgroundcolor="#dde4ee"))
    doc.automaticstyles.addElement(grassetto)
    tabella = Table(name=_nome_foglio(nome_foglio))

    def cella(v, stile=None):
        kw = {"stylename": stile} if stile is not None else {}
        if v is None:
            return TableCell(**kw)
        if isinstance(v, bool):
            c = TableCell(valuetype="boolean", booleanvalue="true" if v else "false", **kw)
            c.addElement(P(text="VERO" if v else "FALSO"))
        elif isinstance(v, int | float):
            c = TableCell(valuetype="float", value=v, **kw)
            c.addElement(P(text=str(v)))
        elif isinstance(v, datetime):
            c = TableCell(valuetype="date", datevalue=v.isoformat(timespec="seconds"), **kw)
            c.addElement(P(text=v.strftime("%d/%m/%Y %H:%M")))
        elif isinstance(v, date):
            c = TableCell(valuetype="date", datevalue=v.isoformat(), **kw)
            c.addElement(P(text=v.strftime("%d/%m/%Y")))
        else:
            testo = _per_excel(v)
            c = TableCell(valuetype="string", **kw)
            c.addElement(P(text=str(testo)))
        return c

    riga = TableRow()
    for t in titoli:
        riga.addElement(cella(str(t), grassetto))
    tabella.addElement(riga)
    for r in righe:
        riga = TableRow()
        for v in r:
            riga.addElement(cella(v))
        tabella.addElement(riga)
    doc.spreadsheet.addElement(tabella)
    out = io.BytesIO()
    doc.write(out)
    return out.getvalue()


def _scrivi_csv(titoli, righe) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow([con_apostrofo(_testo_ammesso(str(t))) for t in titoli])
    for r in righe:
        w.writerow(["" if v is None else _testo_csv(v) for v in r])
    return ("﻿" + out.getvalue()).encode("utf-8")


def _testo_csv(v) -> str:
    if isinstance(v, bool):
        return "sì" if v else "no"
    if isinstance(v, float):
        return f"{v}".replace(".", ",")
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M:%S" if v.second else "%d/%m/%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    testo = str(_per_excel(v))
    return con_apostrofo(testo) if isinstance(v, str) else testo


# --------------------------------------------------------------------------- lettura

def leggi(contenuto: bytes, nome: str, foglio: str | None = None) -> tuple[list[str], list[list[Any]]]:
    """Titoli e righe (senza le righe vuote) del primo foglio, o di quello indicato."""
    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione == "xlsx":
        righe = _leggi_xlsx(contenuto, foglio)
    elif estensione == "ods":
        righe = _leggi_ods(contenuto, foglio)
    elif estensione in ("csv", "txt"):
        righe = _leggi_csv(contenuto)
    else:
        raise FoglioNonValido("Formato non supportato: .ods, .xlsx o .csv")
    righe = [r for r in righe if any(v not in (None, "") for v in r)]
    if not righe:
        raise FoglioNonValido("Il file non contiene righe")
    if len(righe) - 1 > MAX_RIGHE:
        raise FoglioNonValido(f"Troppe righe: al massimo {MAX_RIGHE}")
    titoli = [str(t).strip() if t is not None else "" for t in righe[0]]
    while titoli and not titoli[-1]:
        titoli.pop()
    dati = [list(r[: len(titoli)]) + [None] * (len(titoli) - len(r)) for r in righe[1:]]
    return titoli, dati


def _leggi_xlsx(contenuto: bytes, foglio: str | None) -> list[list[Any]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - file rovinato o non xlsx
        raise FoglioNonValido(f"File .xlsx non leggibile: {e}") from e
    ws = wb[foglio] if foglio and foglio in wb.sheetnames else wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _leggi_ods(contenuto: bytes, foglio: str | None) -> list[list[Any]]:
    from odf.namespaces import OFFICENS, TABLENS
    from odf.opendocument import load
    from odf.table import Table, TableRow

    try:
        doc = load(io.BytesIO(contenuto))
    except Exception as e:  # noqa: BLE001
        raise FoglioNonValido(f"File .ods non leggibile: {e}") from e
    tabelle = doc.spreadsheet.getElementsByType(Table)
    if not tabelle:
        raise FoglioNonValido("Il file .ods non ha fogli")
    t = next((x for x in tabelle if foglio and x.getAttribute("name") == foglio), tabelle[0])
    righe: list[list[Any]] = []
    for r in t.getElementsByType(TableRow):
        ripeti_r = int(r.attributes.get((TABLENS, "number-rows-repeated"), 1) or 1)
        valori: list[Any] = []
        for c in r.childNodes:
            if c.qname not in ((TABLENS, "table-cell"), (TABLENS, "covered-table-cell")):
                continue
            ripeti = int(c.attributes.get((TABLENS, "number-columns-repeated"), 1) or 1)
            v = _valore_ods(c, OFFICENS) if c.qname[1] == "table-cell" else None
            valori.extend([v] * min(ripeti, 1000))
        while valori and valori[-1] in (None, ""):
            valori.pop()
        if not valori:  # righe vuote ripetute (in fondo al foglio)
            righe.append([])
            continue
        righe.extend([list(valori) for _ in range(min(ripeti_r, MAX_RIGHE + 2))])
        if len(righe) > MAX_RIGHE + 2:
            break
    return righe


def _valore_ods(c, OFFICENS) -> Any:
    tipo = c.attributes.get((OFFICENS, "value-type"))
    if tipo in ("float", "percentage", "currency"):
        v = float(c.attributes.get((OFFICENS, "value")))
        return int(v) if v.is_integer() else v
    if tipo == "boolean":
        return c.attributes.get((OFFICENS, "boolean-value")) == "true"
    if tipo == "date":
        t = c.attributes.get((OFFICENS, "date-value"))
        return datetime.fromisoformat(t) if "T" in t else date.fromisoformat(t)
    testo = "\n".join(_testo_nodo(p) for p in c.childNodes if p.qname[1] == "p")
    return testo if testo != "" else None


def _testo_nodo(n) -> str:
    if n.nodeType == n.TEXT_NODE:
        return n.data
    if getattr(n, "qname", (None, None))[1] == "s":  # spazi ripetuti <text:s text:c="3"/>
        from odf.namespaces import TEXTNS

        return " " * int(n.attributes.get((TEXTNS, "c"), 1) or 1)
    return "".join(_testo_nodo(x) for x in n.childNodes)


def _leggi_csv(contenuto: bytes) -> list[list[Any]]:
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            testo = contenuto.decode(codifica)
            break
        except UnicodeDecodeError:
            continue
    prima = testo.split("\n", 1)[0]
    sep = ";" if prima.count(";") >= prima.count(",") else ","
    if prima.count("\t") > max(prima.count(";"), prima.count(",")):
        sep = "\t"
    return [[senza_apostrofo(v) for v in r] for r in csv.reader(io.StringIO(testo), delimiter=sep)]
