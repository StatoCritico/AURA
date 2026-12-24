"""Il quadro economico come foglio Excel che calcola: tutte le voci dell'Allegato I.7, art. 5, con IVA, totali e controlli in formule.
Vuoto è il modello da compilare fuori da AURA; pieno è la versione esportata. Lo rilegge quadro_foglio.leggi_voci."""

from __future__ import annotations

import io
from collections.abc import Mapping
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from common.contabilita import quadro as Q
from common.contabilita.documenti import Font

COLONNE = ("Codice", "Voce", "Importo", "IVA %", "IVA", "Totale", "Affidata", "Riferimento")
LARGHEZZE = (9, 70, 17, 9, 16, 17, 10, 26)
EURO, PERCENTO = "#,##0.00", "0.00"
_LINEA = Side(style="thin", color="BFBFBF")
_BORDO = Border(left=_LINEA, right=_LINEA, top=_LINEA, bottom=_LINEA)
_DA_SCRIVERE, _TITOLO, _TOTALE = (PatternFill("solid", fgColor=c) for c in ("FFF9E5", "1F4E79", "E8EEF4"))
RIGHE_LIBERE = 3  # per sezione B, nel modello vuoto


def _titoli_sezione(tipo: str) -> dict[str, str]:
    return {"A": "A. Lavori" if tipo == Q.LAVORI else "A. Prestazioni o forniture", "B": "B. Somme a disposizione della stazione appaltante"}


def crea(quadro: Mapping[str, Any], contratto: Mapping[str, Any] | None = None, intestazione: str | None = None) -> bytes:
    """[quadro]: tipo, voci e, se ci sono, nome, fase, data, atto, oggetto, cup. Senza `id` è il modello vuoto, con righe libere."""
    tipo, c, vuoto = quadro["tipo"], contratto or {}, not quadro.get("id")
    wb = Workbook()
    ws = wb.active
    ws.title = "Quadro economico"
    for i, larghezza in enumerate(LARGHEZZE):
        ws.column_dimensions["ABCDEFGH"[i]].width = larghezza
    ws["A1"], ws["A2"] = "Quadro economico", intestazione
    ws["A1"].font, ws["A2"].font = Font(bold=True, size=14), Font()
    cig, cup = ", ".join(c.get("cig") or []), ", ".join(c.get("cup") or []) or quadro.get("cup")
    dati = (("Oggetto", " – ".join(x for x in (c.get("codice"), c.get("titolo") or quadro.get("oggetto")) if x) or None), ("CUP", cup or None), ("CIG", cig or None),
            ("Versione", f"{quadro['nome']} ({Q.FASI[quadro['fase']]})" if not vuoto else None), ("Data", quadro.get("data")), ("Atto", quadro.get("atto")))  # fmt: skip
    r = 3
    for nome, valore in dati:
        ws.cell(r, 1, nome).font = Font(bold=True)
        x = ws.cell(r, 2, valore)
        x.font, x.alignment = Font(), Alignment(wrap_text=True, vertical="top", horizontal="left")
        if isinstance(valore, date):
            x.number_format = "dd/mm/yyyy"
        if valore is None:
            x.fill = _DA_SCRIVERE
        r += 1
    r += 1
    for i, nome in enumerate(COLONNE, 1):
        x = ws.cell(r, i, nome)
        x.font, x.fill, x.border = Font(bold=True, color="FFFFFF"), _TITOLO, _BORDO
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    testa, r = r, r + 1
    ws.freeze_panes = ws.cell(r, 3)

    prime: dict[str, int] = {}
    totali: dict[str, int] = {}
    dove: dict[str, int] = {}
    sezioni = list(dict.fromkeys(["A", "B", *(v["sezione"] for v in quadro["voci"])]))
    for s in sezioni:
        righe = [v for v in quadro["voci"] if v["sezione"] == s]
        if not righe and not vuoto:
            continue
        ws.cell(r, 2, _titoli_sezione(tipo).get(s, f"Sezione {s}")).font = Font(bold=True)
        for i in range(1, 9):
            ws.cell(r, i).fill = _TOTALE
        r += 1
        prime[s] = r
        for v in [*righe, *([None] * (RIGHE_LIBERE if vuoto and s == "B" else 0))]:
            if v:
                dove[v["codice"]] = r
            valori = (v["codice"], v["descrizione"], v["importo"], v["aliquota_iva"]) if v else (None,) * 4
            for i, valore in enumerate(valori, 1):
                ws.cell(r, i, valore)
            ws.cell(r, 5, f'=IF(C{r}="","",ROUND(C{r}*D{r}/100,2))')
            ws.cell(r, 6, f'=IF(C{r}="","",C{r}+E{r})')
            ws.cell(r, 7, ("Sì" if v["contrattuale"] else "No") if v else "No")
            ws.cell(r, 8, v["fonte"] if v else None)
            for i in range(1, 9):
                x = ws.cell(r, i)
                x.font, x.border = Font(size=9) if i == 8 else Font(), _BORDO
                x.alignment = Alignment(wrap_text=i in (2, 8), vertical="top", horizontal={7: "center"}.get(i))
                if i in (3, 4) or (v is None and i in (1, 2)):
                    x.fill = _DA_SCRIVERE
            for i, formato in ((3, EURO), (4, PERCENTO), (5, EURO), (6, EURO)):
                ws.cell(r, i).number_format = formato
            r += 1
        for i, x in enumerate((None, f"Totale {s}", f"=SUM(C{prime[s]}:C{r - 1})", None, f"=SUM(E{prime[s]}:E{r - 1})", f"=C{r}+E{r}"), 1):
            _cella_totale(ws.cell(r, i, x), i)
        totali[s] = r
        r += 1
    insieme = [f"{{0}}{x}" for x in totali.values()]
    for i, x in enumerate((None, "Totale del quadro economico", "=" + "+".join(y.format("C") for y in insieme), None, "=" + "+".join(y.format("E") for y in insieme), f"=C{r}+E{r}"), 1):
        _cella_totale(ws.cell(r, i, x), i)
    totale = r
    ultima = max(totali.values(), default=r)
    vero = DataValidation(type="list", formula1='"Sì,No"', allow_blank=True)
    numeri = DataValidation(type="decimal", operator="between", formula1="0", formula2="100", allow_blank=True, showErrorMessage=True, errorTitle="IVA", error="Scrivi l'aliquota da 0 a 100")
    ws.add_data_validation(vero)
    ws.add_data_validation(numeri)
    vero.add(f"G{testa + 1}:G{ultima}")
    numeri.add(f"D{testa + 1}:D{ultima}")
    # importo senza aliquota: si vede
    ws.conditional_formatting.add(f"D{testa + 1}:D{ultima}", FormulaRule(formula=[f'AND(ISNUMBER($C{testa + 1}),$D{testa + 1}="",$A{testa + 1}<>"")'], fill=PatternFill("solid", bgColor="F8CBAD")))

    r += 2
    if tipo == Q.LAVORI:
        r = _controlli(ws, r, dove, prime, totali, totale)
    note = [f"{Q.FONTE_LAVORI if tipo == Q.LAVORI else Q.FONTE_SERVIZI}.",
            "Celle gialle: da compilare. Importi IVA esclusa; l'IVA si calcola voce per voce. Una voce senza importo non entra nei totali.",
            "Affidata = Sì: la voce fa parte dell'importo del contratto con l'operatore.",
            "Per riportarlo in AURA: Procedimento → Quadro economico → «Da foglio Excel». Non cambiare i titoli delle colonne né i codici."]  # fmt: skip
    for x in note:
        ws.cell(r, 2, x).font = Font(italic=True, size=9)
        ws.cell(r, 2).alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", ws.PAPERSIZE_A4, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{testa}:{testa}"
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _cella_totale(x, i: int) -> None:
    x.font, x.fill, x.border = Font(bold=True), _TOTALE, _BORDO
    if i > 2:
        x.number_format = EURO


def _controlli(ws, r: int, dove: Mapping[str, int], prime: Mapping[str, int], totali: Mapping[str, int], totale: int) -> int:
    """Le due soglie dell'art. 5, in formule: imprevisti con i lavori in amministrazione diretta, e opere di mitigazione."""
    righe = []
    if "B5" in dove and "A" in totali:
        a = f'SUMIF(G{prime["A"]}:G{totali["A"] - 1},"Sì",C{prime["A"]}:C{totali["A"] - 1})'
        somma = f"N(C{dove['B5']})" + (f"+N(C{dove['B1']})" if "B1" in dove else "")
        righe.append(("Imprevisti e lavori in amministrazione diretta, % dell'importo a base di gara", f'=IF({a}=0,"",ROUND(({somma})/{a}*100,2))', "AND(C{r}>=5,C{r}<=10)",
                      "Fra 5 e 10% (art. 5, c. 2)"))  # fmt: skip
    if "A4" in dove:
        righe.append(("Mitigazione e compensazione, % del costo dell'opera (senza il monitoraggio)", f'=IF(C{totale}=0,"",ROUND(N(C{dove["A4"]})/C{totale}*100,2))', "C{r}<=2",
                      "Massimo 2% (art. 5, lett. d)"))  # fmt: skip
    if not righe:
        return r
    ws.cell(r, 2, "Controlli").font = Font(bold=True)
    r += 1
    for nome, formula, prova, limite in righe:
        ws.cell(r, 2, nome)
        ws.cell(r, 3, formula).number_format = PERCENTO
        ws.cell(r, 4, f'=IF(C{r}="","",IF({prova.format(r=r)},"OK","Rivedi"))')
        ws.cell(r, 5, limite)
        for i in range(2, 6):
            ws.cell(r, i).font = Font()
        r += 1
    return r + 1
