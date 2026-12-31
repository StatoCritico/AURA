"""Documenti della Contabilità come foglio di calcolo: un titolo, i dati del contratto, una o più tabelle, i totali e le
firme. Da qui l'API ricava xlsx, ods e PDF (converter). I numeri restano numeri; niente formule: gli importi sono quelli
calcolati e mostrati da AURA."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.styles import Font as _Font
from openpyxl.utils import get_column_letter

from common.contabilita.numeri import euro

FORMATI = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "pdf": "application/pdf",
}


def Font(**campi):  # noqa: N802 - un solo carattere in tutto il foglio
    return _Font(name="Arial", **{"size": 10, **campi})


_LINEA = Side(style="thin", color="999999")
_BORDO = Border(left=_LINEA, right=_LINEA, top=_LINEA, bottom=_LINEA)


@dataclass
class Tabella:
    colonne: list[tuple[str, str]]  # (titolo, tipo: testo | importo | quantita | percento | data | intero)
    righe: list[list[Any]]
    titolo: str | None = None
    totali: list[list[Any]] = field(default_factory=list)
    larghezze: list[float] = field(default_factory=list)  # in caratteri


@dataclass
class Documento:
    titolo: str
    dati: list[tuple[str, Any]] = field(default_factory=list)
    tabelle: list[Tabella] = field(default_factory=list)
    note: list[str] = field(default_factory=list)
    firme: list[str] = field(default_factory=list)
    intestazione: str | None = None  # ente e unità operativa
    orizzontale: bool = False
    una_pagina: bool = False  # si rimpicciolisce per stare in una pagina sola
    foglio: str = "Documento"
    bozza: bool = False
    testo: list[str] = field(default_factory=list)  # dichiarazioni sotto le tabelle, in evidenza rispetto alle note


_FORMATO = {"importo": "[$-410]#,##0.00", "quantita": "[$-410]#,##0.00###", "percento": '[$-410]0.00###"%"', "data": "dd/mm/yyyy", "intero": "0"}


def _scrivi(c, v: Any, tipo: str = "testo") -> None:
    if isinstance(v, str) and v[:1] in "=+-@" and v[:1]:  # un testo del file non diventa mai una formula
        c.value = v
        c.data_type = "s"
    else:
        c.value = v
    if isinstance(v, date):
        c.number_format = _FORMATO["data"]
    elif isinstance(v, Decimal | int | float) and tipo in _FORMATO:
        c.number_format = _FORMATO[tipo]
    numerico = isinstance(v, Decimal | int | float)
    c.font = Font()
    c.alignment = Alignment(wrap_text=not numerico, vertical="top", horizontal="right" if numerico else "left")


def xlsx(*documenti: Documento) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for doc in documenti:
        ws = wb.create_sheet(doc.foglio[:31])
        larghe = max([len(t.colonne) for t in doc.tabelle] or [4])
        r = 1

        def unita(testo: Any, grassetto=False, dimensione=10, centro=False, colonne=larghe):
            nonlocal r
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=max(colonne, 1))
            c = ws.cell(r, 1)
            _scrivi(c, testo)
            c.font = Font(bold=grassetto, size=dimensione)
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if centro else "left")
            largo = sum(ws.column_dimensions[get_column_letter(i)].width or 10 for i in range(1, colonne + 1))
            ws.row_dimensions[r].height = 14 * dimensione / 10 * max(1, -(-len(str(testo or "")) // max(int(largo), 1)))
            r += 1

        principale = max(doc.tabelle, key=lambda t: len(t.colonne), default=None)
        for i in range(1, larghe + 1):
            w = principale.larghezze[i - 1] if principale and len(principale.larghezze) >= i else 16
            ws.column_dimensions[get_column_letter(i)].width = w
        if doc.intestazione:
            for riga in doc.intestazione.splitlines():
                unita(riga, centro=True)
        unita(doc.titolo + (" – BOZZA" if doc.bozza else ""), True, 14, True)
        r += 1
        larghezze = [ws.column_dimensions[get_column_letter(i)].width for i in range(1, larghe + 1)]
        prime = next((k for k in range(1, larghe) if sum(larghezze[:k]) >= 22), larghe)  # colonne prese dall'etichetta
        for etichetta, v in doc.dati:
            if sum(larghezze[prime:]) < 40:  # il valore non ci starebbe: tutto su una riga
                valore = v.strftime("%d/%m/%Y") if isinstance(v, date) else euro(v) if isinstance(v, Decimal) else str(v if v is not None else "")
                unita(f"{etichetta}: {valore}")
                continue
            for da, fine, contenuto, tipo in ((1, prime, etichetta, "testo"), (prime + 1, larghe, v, "importo")):
                if fine > da:
                    ws.merge_cells(start_row=r, start_column=da, end_row=r, end_column=fine)
                c = ws.cell(r, da)
                _scrivi(c, contenuto, tipo)
                c.font = Font(bold=da == 1)
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="left")
            ws.row_dimensions[r].height = 14 * max(-(-len(str(v or "")) // int(sum(larghezze[prime:]))), -(-len(etichetta) // int(sum(larghezze[:prime]))), 1)
            r += 1
        for t in doc.tabelle:
            r += 1
            if t.titolo:
                unita(t.titolo, True, 11)
            for i, (nome, _) in enumerate(t.colonne, 1):
                c = ws.cell(r, i, nome)
                c.font, c.fill, c.border = Font(bold=True), PatternFill("solid", fgColor="E8EDF3"), _BORDO
                c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            if len(doc.tabelle) == 1:
                ws.print_title_rows = f"{r}:{r}"
            r += 1
            for grassetto, righe in ((False, t.righe), (True, t.totali)):
                for valori in righe:
                    for i, v in enumerate(valori, 1):
                        c = ws.cell(r, i)
                        _scrivi(c, v, t.colonne[i - 1][1])
                        c.border = _BORDO
                        if grassetto:
                            c.font = Font(bold=True)
                    r += 1
        if doc.testo:
            r += 1
            for n in doc.testo:
                unita(n, dimensione=11)
        if doc.note:
            r += 1
            for n in doc.note:
                unita(n, dimensione=9)
        if doc.firme:
            r += 2
            passo = max(1, larghe // len(doc.firme))
            for i, f in enumerate(doc.firme):
                c = ws.cell(r, min(1 + i * passo, larghe), f"{f}\n\n________________")
                c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="top")
                fine = min(i * passo + passo, larghe)
                if fine > 1 + i * passo:
                    ws.merge_cells(start_row=r, start_column=1 + i * passo, end_row=r, end_column=fine)
            ws.row_dimensions[r].height = 60
        ws.page_setup.orientation = "landscape" if doc.orizzontale else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, int(doc.una_pagina)
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = ws.page_margins.top = 0.5
        ws.page_margins.bottom = 0.7
        ws.oddFooter.center.text = "Pagina &P di &N"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
