"""Foglio Excel del DOCFAP (31/12/2026): lo stesso conto di convenienza.py scritto con formule. Si cambiano le celle gialle e si aggiorna tutto.

openpyxl c'è nell'API e nel worker: l'importazione è dentro la funzione perché il resto del modulo serva anche senza."""

from __future__ import annotations

import io
from collections.abc import Sequence
from decimal import Decimal

from common.redazione.convenienza import Alternativa, Parametri

EURO, PERCENTO, ANNI = '#,##0.00 "€"', "0.00%", "0.0"
CONFRONTO = ("Investimento, IVA compresa", "Beneficio annuo", "Valore attuale netto", "Tasso interno di rendimento", "Tempo di ritorno, anni",
             "Costo del ciclo di vita", "Costo annuo equivalente")  # fmt: skip


def _testo(v: str) -> str:
    """Un nome scritto dall'utente non deve diventare una formula."""
    return "'" + v if v[:1] in "=+-@" else v


def foglio(titolo: str, alternative: Sequence[Alternativa], attuale: Decimal | None, p: Parametri, scarto: Decimal = Decimal(20)) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    giallo, testata, grassetto = PatternFill("solid", fgColor="FFF2CC"), PatternFill("solid", fgColor="D9E1F2"), Font(bold=True)
    wb = Workbook()
    ip = wb.active
    ip.title = "Ipotesi"
    ip["A1"], ip["A1"].font = _testo(titolo), Font(bold=True, size=12)
    ip["A2"] = "Modificare solo le celle gialle, qui e nel foglio Alternative: il resto si aggiorna. Le modifiche non tornano da sole in AURA."
    voci = [("Costo annuo attuale (opzione zero)", attuale, EURO), ("Tasso di attualizzazione", p.tasso / 100, PERCENTO),
            ("Durata dell'analisi, anni (massimo 50)", p.anni, "0"), ("IVA sui lavori", p.iva_lavori / 100, PERCENTO), ("IVA sui servizi", p.iva_servizi / 100, PERCENTO),
            ("Spese tecniche, quota dei lavori", p.tecniche / 100, PERCENTO), ("Imprevisti, quota dei lavori", p.imprevisti / 100, PERCENTO),
            ("Rinnovo, quota dei lavori", p.rinnovo / 100, PERCENTO), ("Anno del rinnovo (0 = nessuno)", p.anno_rinnovo, "0"),
            ("Scarto dell'analisi di sensitività", scarto / 100, PERCENTO)]  # fmt: skip
    for r, (nome, v, formato) in enumerate(voci, 4):
        ip.cell(r, 1, nome)
        c = ip.cell(r, 2, v)
        c.fill, c.number_format = giallo, formato
    ZERO_, TASSO, DURATA, IVA_L, IVA_S, TEC, IMP, RIN, ANNO, SCARTO = (f"Ipotesi!$B${r}" for r in range(4, 14))
    al = wb.create_sheet("Alternative")
    for i, t in enumerate(("Alternativa", "Lavori, IVA esclusa", "Costo annuo dopo l'intervento", "Ricavi annui", "Mesi per realizzarla",
                           "Investimento, IVA compresa", "Rinnovo, IVA compresa"), 1):  # fmt: skip
        c = al.cell(1, i, t)
        c.font, c.fill = grassetto, testata
    cf, se = wb.create_sheet("Confronto"), wb.create_sheet("Sensitività")
    for foglio_, prima in ((cf, "Grandezza"), (se, "Valore attuale netto: ipotesi cambiata")):
        foglio_.cell(1, 1, prima).font = grassetto
    for r, nome in enumerate(CONFRONTO, 2):
        cf.cell(r, 1, nome)
    se_righe = (("Caso di base", 1, 1, 1), ("Lavori +", "+", 1, 1), ("Lavori −", "-", 1, 1), ("Costi annui dopo l'intervento +", 1, "+", 1),
                ("Costi annui dopo l'intervento −", 1, "-", 1), ("Ricavi annui +", 1, 1, "+"), ("Ricavi annui −", 1, 1, "-"))  # fmt: skip
    for r, x in enumerate(se_righe, 2):
        se.cell(r, 1, x[0] + (" scarto" if r > 2 else ""))
    for n, a in enumerate(alternative, 1):
        r = n + 1
        for col, v in enumerate((_testo(f"{a.codice}. {a.nome}"), a.lavori, a.costi, a.ricavi, a.mesi), 1):
            c = al.cell(r, col, v)
            c.fill = giallo
            if 1 < col < 5:
                c.number_format = EURO
        al.cell(r, 6, f"=B{r}*(1+{IMP})*(1+{IVA_L})+B{r}*{TEC}*(1+{IVA_S})").number_format = EURO
        al.cell(r, 7, f"=IF(AND({ANNO}>0,{ANNO}<={DURATA}),B{r}*{RIN}*(1+{IVA_L}),0)").number_format = EURO
        w = wb.create_sheet(f"Flussi {a.codice}")
        for i, t in enumerate(("Anno", "Costo attuale", "Costo nuovo", "Ricavi", "Investimento e rinnovo", "Flusso", "Saldo", "Uscite nette", "Attualizzazione", "Anno del ritorno"), 1):
            c = w.cell(1, i, t)
            c.font, c.fill = grassetto, testata
        for t in range(51):  # le righe oltre la durata valgono zero
            y, dentro = t + 2, f"AND(A{t + 2}>0,A{t + 2}<={DURATA})"
            w.cell(y, 1, t)
            w.cell(y, 2, f"=IF({dentro},{ZERO_},0)")
            w.cell(y, 3, f"=IF({dentro},Alternative!$C${r},0)")
            w.cell(y, 4, f"=IF({dentro},Alternative!$D${r},0)")
            w.cell(y, 5, f"=Alternative!$F${r}" if t == 0 else f"=IF(A{y}={ANNO},Alternative!$G${r},0)")
            w.cell(y, 6, f"=B{y}-C{y}+D{y}-E{y}")
            w.cell(y, 7, f"=F{y}" if t == 0 else f"=G{y - 1}+F{y}")
            w.cell(y, 8, f"=C{y}-D{y}+E{y}")
            w.cell(y, 9, f"=IF(A{y}<={DURATA},(1+{TASSO})^-A{y},0)")
            # attraversa lo zero; conta l'ultimo attraversamento, se poi un rinnovo riporta sotto
            w.cell(y, 10, 0 if t == 0 else f"=IF(AND(A{y}<={DURATA},G{y - 1}<0,G{y}>=0),A{y - 1}-G{y - 1}/F{y},0)")
            for col in range(2, 9):
                w.cell(y, col).number_format = EURO
        w.freeze_panes = "B2"
        f, k = f"'Flussi {a.codice}'!", get_column_letter(n + 1)
        for foglio_ in (cf, se):
            c = foglio_.cell(1, n + 1, _testo(f"{a.codice}. {a.nome}"))
            c.font, c.fill = grassetto, testata
            foglio_.column_dimensions[k].width = 24
        va = lambda colonna: f"SUMPRODUCT({f}{colonna}2:{colonna}52,{f}I2:I52)"  # noqa: E731
        serve = lambda x: f'=IF({ZERO_}="","",{x})'  # noqa: E731  senza costo attuale niente confronto con l'opzione zero
        # fuori dalla durata i flussi sono zero: per il TIR non cambiano il risultato
        formule = ((f"=Alternative!F{r}", EURO), (serve(f"{ZERO_}-Alternative!C{r}+Alternative!D{r}"), EURO), (serve(va("F")), EURO),
                   (serve(f'IFERROR(IRR({f}F2:F52,0.05),IFERROR(IRR({f}F2:F52,-0.1),"non calcolabile"))'), PERCENTO),
                   (serve(f'IF(SUM({f}F2:F52)<0,"oltre la durata",MAX({f}J2:J52))'), ANNI), ("=" + va("H"), EURO),
                   (f"={k}7/(SUM({f}I3:I52))", EURO))  # fmt: skip
        for y, (formula, formato) in enumerate(formule, 2):
            cf.cell(y, n + 1, formula).number_format = formato
        for y, (_, lav, cos, ric) in enumerate(se_righe, 2):
            q = [x if x == 1 else f"(1{x}{SCARTO})" for x in (lav, cos, ric)]
            se.cell(y, n + 1, serve(f"{va('B')}-{q[1]}*{va('C')}+{q[2]}*{va('D')}-{q[0]}*{va('E')}")).number_format = EURO
    for w, larghezze in ((ip, (46, 18)), (al, (40, 20, 26, 18, 20, 26, 22)), (cf, (32,)), (se, (44,))):
        for i, x in enumerate(larghezze, 1):
            w.column_dimensions[get_column_letter(i)].width = x
    uscita = io.BytesIO()
    wb.save(uscita)
    return uscita.getvalue()
