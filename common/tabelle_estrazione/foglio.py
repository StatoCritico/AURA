"""Scarico della tabella in Excel: i valori, colorati se da controllare, e il foglio delle fonti; il foglio per un registro."""

from __future__ import annotations

import io
from typing import Any

from common.patrimonio import fogli
from common.tabelle_estrazione.colonne import REGISTRI
from common.tabelle_estrazione.modelli import DA_CONTROLLARE, FATTA, VERIFICATA
from common.tabelle_estrazione.valori import per_foglio

ESITI = {VERIFICATA: "Verificata", DA_CONTROLLARE: "Da controllare", "vuota": "Vuota"}


def finale(cella: dict[str, Any]) -> str | None:
    """Il valore che conta: quello corretto a mano, altrimenti la proposta."""
    return cella["valore_corretto"] if cella["corretta"] else cella["valore"]


def da_controllare(cella: dict[str, Any]) -> bool:
    return cella["stato"] != FATTA and not cella["corretta"] or cella["esito"] == DA_CONTROLLARE and not (cella["corretta"] or cella["controllata"])


def descrizione(cella: dict[str, Any]) -> str:
    if cella["corretta"]:
        return "Corretta a mano"
    if cella["controllata"]:
        return "Confermata da una persona"
    return ESITI.get(cella["esito"], "Non riuscita" if cella["stato"] == "errore" else "Non fatta") if cella["stato"] in (FATTA, "errore") else "Non fatta"


def valori(colonne: list[dict], righe: list[dict]) -> tuple[list[str], list[list[Any]]]:
    return ["Documento", *(c["titolo"] for c in colonne)], [
        [r["nome"], *(per_foglio(c["tipo"], finale(x)) if (x := r["celle"].get(c["id"])) else None for c in colonne)] for r in righe]


def xlsx(titolo: str, colonne: list[dict], righe: list[dict]) -> bytes:
    from openpyxl import load_workbook
    from openpyxl.styles import Font, PatternFill

    titoli, dati = valori(colonne, righe)
    wb = load_workbook(io.BytesIO(fogli.scrivi("xlsx", titoli, dati, titolo)))
    ws = wb.active
    giallo = PatternFill("solid", fgColor="FFF2CC")
    for i, r in enumerate(righe, 2):
        for j, c in enumerate(colonne, 2):
            cella, x = ws.cell(i, j), r["celle"].get(c["id"])
            if x and da_controllare(x):
                cella.fill = giallo
            if c["tipo"] in ("importo", "data") and cella.value is not None:
                cella.number_format = "#,##0.00" if c["tipo"] == "importo" else "DD/MM/YYYY"
            fogli.cella_testo(cella)
    fonti = wb.create_sheet("Fonti")
    fonti.append(["Documento", "Domanda", "Esito", "Valore proposto", "Valore corretto a mano", "Pagina", "Frase del documento", "Nota"])
    for r in righe:
        for c in colonne:
            if x := r["celle"].get(c["id"]):
                fonti.append([fogli._testo_ammesso(v) if isinstance(v, str) else v for v in (
                    r["nome"], c["titolo"], descrizione(x), per_foglio(c["tipo"], x["valore"]),
                    per_foglio(c["tipo"], x["valore_corretto"]) if x["corretta"] else None, x["pagina"], x["frase"], x["motivo"])])  # fmt: skip
    for cella in fonti[1]:
        cella.font = Font(bold=True)
    for riga in fonti.iter_rows():
        for cella in riga:
            fogli.cella_testo(cella)
    for lettera, larghezza in zip("ABCDEFGH", (32, 26, 18, 24, 24, 8, 70, 40), strict=True):
        fonti.column_dimensions[lettera].width = larghezza
    fonti.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def per_registro(registro: str, colonne: list[dict], righe: list[dict], codici: dict[str, str]) -> tuple[bytes, int]:
    """(foglio con le intestazioni della griglia, celle lasciate vuote perché da controllare). [codici]: id del contratto → codice."""
    titolo, intestazioni = REGISTRI[registro]
    per_campo = {c["campo"]: c for c in colonne if c.get("campo")}
    dati, saltate = [], 0
    for r in righe:
        riga = []
        for campo, _ in intestazioni:
            if campo == "contratto":
                riga.append(codici.get(r["contratto_id"] or ""))
            elif campo == "nota":
                riga.append(f"Da «{r['nome']}» (tabella di estrazione)")
            else:
                c = per_campo.get(campo)
                x = r["celle"].get(c["id"]) if c else None
                if x and da_controllare(x):
                    saltate += x["valore"] is not None
                    x = None
                riga.append(per_foglio(c["tipo"], finale(x)) if x else None)
        if any(v is not None for v in riga[1:-1]):
            dati.append(riga)
    return fogli.scrivi("xlsx", [t for _, t in intestazioni], dati, titolo), saltate
