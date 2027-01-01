"""Congruità dell'offerta: il modello Excel da far compilare all'operatore, la sua lettura e il prospetto (31/12/2026)."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from common.contabilita import congruita as C
from common.contabilita.documenti import Documento, Font, Tabella
from common.contabilita.numeri import d

DATI, VOCI, SQUADRA = "Dati", "Voci", "Squadra"
TESTI_OFFERTA = {"ccnl": "Contratto collettivo applicato (codice CNEL o nome)"}
TESTI_VOCE = {"codice": "Codice", "descrizione": "Descrizione", "um": "U.M."}
COLONNE_VOCI = {**TESTI_VOCE, **C.CAMPI_VOCE, "giustificazione": "Giustificazione"}
COLONNE_SQUADRA = {"qualifica": "Qualifica e livello", **C.CAMPI_SQUADRA, "fonte": "Fonte del riferimento"}
MAX_RIGHE = 3000
RIGHE_VUOTE = 40
_LINEA = Side(style="thin", color="BFBFBF")
_BORDO = Border(left=_LINEA, right=_LINEA, top=_LINEA, bottom=_LINEA)
_TITOLO, _GIALLO = PatternFill("solid", fgColor="1F4E79"), PatternFill("solid", fgColor="FFF9E5")


class FoglioNonValido(ValueError):
    """Messaggio per l'utente."""


def _numero(v: Any) -> Any:
    try:
        n = d(v)
    except ValueError:
        return v
    return n


def _testo(cella, v: Any) -> None:
    """Un testo non diventa mai una formula."""
    cella.value = v
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        cella.data_type = "s"


def modello(dati: Mapping[str, Any] | None = None, titolo: str = "", operatore: str | None = None, intestazione: str = "") -> bytes:
    """Il foglio con i dati di gara già scritti e le celle gialle da compilare. La prima colonna di «Dati» ha le chiavi che AURA rilegge."""
    dati = dati or {}
    wb = Workbook()
    ws = wb.active
    ws.title = DATI
    for lettera, w in zip("ABC", (22, 62, 24), strict=True):
        ws.column_dimensions[lettera].width = w
    ws["B1"], ws["B2"], ws["B3"] = "Giustificazioni dell'offerta", intestazione, titolo
    ws["B1"].font = Font(bold=True, size=14)
    ws["B4"] = "Compila le celle gialle. Importi in euro, IVA esclusa. Non cambiare la prima colonna e i titoli."
    r = 6
    progetto, offerta = dati.get("progetto") or {}, dati.get("offerta") or {}
    gruppi = (("Dati di gara (li scrive la stazione appaltante)", "progetto", C.CAMPI_PROGETTO, progetto, False),
              ("Offerta", "offerta", {**C.CAMPI_OFFERTA, **TESTI_OFFERTA}, offerta, True))  # fmt: skip
    ws.cell(r, 1, "operatore")
    ws.cell(r, 2, "Operatore economico")
    _testo(ws.cell(r, 3), operatore)
    ws.cell(r, 3).fill, ws.cell(r, 3).border = _GIALLO, _BORDO
    r += 2
    for nome, gruppo, campi, valori, giallo in gruppi:
        ws.cell(r, 2, nome).font = Font(bold=True)
        r += 1
        for k, etichetta in campi.items():
            ws.cell(r, 1, f"{gruppo}.{k}").font = Font(size=8, color="999999")
            ws.cell(r, 2, etichetta).alignment = Alignment(wrap_text=True)
            c = ws.cell(r, 3)
            if k in TESTI_OFFERTA:
                _testo(c, valori.get(k))
            else:
                c.value = _numero(valori.get(k))
                c.number_format = "#,##0.00###"
            c.border = _BORDO
            if giallo:
                c.fill = _GIALLO
            r += 1
        r += 1
    _foglio_righe(wb, VOCI, COLONNE_VOCI, dati.get("voci") or [], {"descrizione": 60, "giustificazione": 50, "codice": 18}, "Importi per unità di misura. Il prezzo offerto è la somma delle parti.",
                  gialle=("prezzo_offerto", *C.PARTI_VOCE, "giustificazione"))  # fmt: skip
    _foglio_righe(wb, SQUADRA, COLONNE_SQUADRA, dati.get("squadra") or [], {"qualifica": 40, "fonte": 50}, "Una riga per qualifica. Il costo di riferimento è quello delle tabelle ministeriali del CCNL applicato.",
                  gialle=tuple(COLONNE_SQUADRA))  # fmt: skip
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _foglio_righe(wb: Workbook, nome: str, colonne: Mapping[str, str], righe: list[Mapping[str, Any]], larghe: Mapping[str, int], nota: str, gialle: tuple[str, ...]) -> None:
    ws = wb.create_sheet(nome)
    ws["A1"] = nota
    for i, (k, titolo) in enumerate(colonne.items(), 1):
        c = ws.cell(2, i, titolo)
        c.font, c.fill, c.border = Font(bold=True, color="FFFFFF"), _TITOLO, _BORDO
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = larghe.get(k, 14)
    ws.freeze_panes = "A3"
    testi = {*TESTI_VOCE, "giustificazione", "qualifica", "fonte"}
    for n in range(max(len(righe), RIGHE_VUOTE)):
        x = righe[n] if n < len(righe) else {}
        for i, k in enumerate(colonne, 1):
            c = ws.cell(3 + n, i)
            if k in testi:
                _testo(c, x.get(k) or None)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            else:
                c.value = _numero(x.get(k))
                c.number_format = "#,##0.00###"
            c.border = _BORDO
            if k in gialle:
                c.fill = _GIALLO


def leggi(contenuto: bytes) -> dict[str, Any]:
    """{"operatore", "progetto", "offerta", "voci", "squadra", "avvisi"} dal modello compilato. I numeri sono testi con il punto; le formule valgono con
    l'ultimo risultato salvato. FoglioNonValido con un messaggio per l'utente."""
    try:
        wb = load_workbook(io.BytesIO(contenuto), data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise FoglioNonValido("Il file non è un foglio Excel (.xlsx) leggibile") from e
    if DATI not in wb.sheetnames:
        raise FoglioNonValido("Manca il foglio «Dati»: usa il modello scaricato da AURA")
    fuori: dict[str, Any] = {"operatore": None, "progetto": {}, "offerta": {}, "voci": [], "squadra": [], "avvisi": []}

    def numero(v: Any, dove: str) -> str | None:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, float):
            v = repr(round(v, 8))
        try:
            n = d(v)
        except ValueError as e:
            raise FoglioNonValido(f"{dove}: {e}") from e
        return None if n is None else format(Decimal(n), "f")

    trovate = 0
    for riga in wb[DATI].iter_rows(max_row=200, max_col=3, values_only=True):
        chiave, v = str(riga[0] or "").strip(), riga[2] if len(riga) > 2 else None
        if chiave == "operatore":
            fuori["operatore"] = str(v).strip()[:255] if v else None
        gruppo, _, k = chiave.partition(".")
        campi = {"progetto": C.CAMPI_PROGETTO, "offerta": {**C.CAMPI_OFFERTA, **TESTI_OFFERTA}}.get(gruppo, {})
        if k in campi:
            trovate += 1
            fuori[gruppo][k] = (str(v).strip()[:255] if v else None) if k in TESTI_OFFERTA else numero(v, f"Foglio Dati, {campi[k]}")
    if not trovate:
        raise FoglioNonValido("Nel foglio «Dati» non trovo i campi: la prima colonna del modello non va cambiata")
    for nome, colonne, testi in ((VOCI, COLONNE_VOCI, (*TESTI_VOCE, "giustificazione")), (SQUADRA, COLONNE_SQUADRA, ("qualifica", "fonte"))):
        if nome not in wb.sheetnames:
            fuori["avvisi"].append(f"Manca il foglio «{nome}»: non letto")
            continue
        posti: dict[str, int] | None = None
        per_titolo = {t.casefold(): k for k, t in colonne.items()}
        for n, riga in enumerate(wb[nome].iter_rows(max_row=MAX_RIGHE + 10, max_col=40, values_only=True), 1):
            if posti is None:
                titoli = {per_titolo[t]: i for i, v in enumerate(riga) if (t := " ".join(str(v or "").split()).casefold()) in per_titolo}
                posti = titoli if len(titoli) >= 3 else None
                continue
            x: dict[str, Any] = {}
            for k, i in posti.items():
                v = riga[i]
                x[k] = (str(v).strip()[:5000] if v is not None else "") if k in testi else numero(v, f"Foglio {nome}, riga {n}, {colonne[k]}")
            if any(v for v in x.values()):
                fuori[nome.lower()].append(x)
        if posti is None:
            fuori["avvisi"].append(f"Nel foglio «{nome}» non trovo i titoli delle colonne: non letto")
    return fuori


def prospetto(dati: Mapping[str, Any], calcolo: Mapping[str, Any], titolo: str, operatore: str | None, testata: list[tuple[str, Any]], intestazione: str) -> Documento:
    """Il confronto da allegare all'istruttoria, con i calcoli e le segnalazioni. Nessun esito: solo i numeri."""
    conto, o = calcolo["conto"], dati.get("offerta") or {}
    tabelle = [Tabella([("Voce", "testo"), ("Progetto", "importo"), ("Offerta", "importo"), ("Differenza", "importo"), ("Scostamento %", "percento")],
                       [[r["voce"], r["progetto"], r["offerta"], r["differenza"], r["scostamento"]] for r in calcolo["righe"]], "Progetto e offerta (IVA esclusa)", larghezze=[58, 18, 18, 18, 16])]  # fmt: skip
    righe = [["Importo offerto, senza la sicurezza", conto["ricavo"], None], ["Costi dichiarati", conto["costi"], None], ["Resta per spese generali e utile", conto["residuo"], conto["residuo_percentuale"]],
             ["Spese generali dichiarate", conto["spese_generali"], None], ["Utile che risulta", conto["utile"], conto["utile_percentuale"]]]  # fmt: skip
    tabelle.append(Tabella([("Conto economico dell'offerta", "testo"), ("Importo", "importo"), ("% dell'importo offerto", "percento")], righe, "Conto economico"))
    if dati.get("squadra"):
        tabelle.append(Tabella([("Qualifica", "testo"), ("Ore", "quantita"), ("Costo orario", "importo"), ("Riferimento", "importo"), ("Costo", "importo")],
                               [[x.get("qualifica"), d(x.get("ore")), d(x.get("costo")), d(x.get("riferimento")), y["costo_totale"]] for x, y in zip(dati["squadra"], calcolo["squadra"]["righe"], strict=True)],
                               "Manodopera", totali=[["Totale", calcolo["squadra"]["ore"], None, None, calcolo["squadra"]["totale"]]]))  # fmt: skip
    if dati.get("voci"):
        tabelle.append(Tabella([("Voce", "testo"), ("Quantità", "quantita"), ("Prezzo di progetto", "importo"), ("Prezzo offerto", "importo"), ("Ribasso %", "percento"), ("Somma delle parti", "importo"), ("Importo offerto", "importo")],
                               [[" – ".join(t for t in (x.get("codice"), (x.get("descrizione") or "")[:200]) if t), d(x.get("quantita")), d(x.get("prezzo_progetto")), d(x.get("prezzo_offerto")), y["ribasso"], y["somma_parti"], y["importo"]]
                                for x, y in zip(dati["voci"], calcolo["voci"]["righe"], strict=True)], "Voci giustificate"))  # fmt: skip
    tabelle.append(Tabella([("Che cosa si nota", "testo")], [[a["messaggio"]] for a in calcolo["avvisi"]] or [["Nessuna differenza da segnalare sui dati inseriti"]], "Segnalazioni"))
    note = [C.AVVERTENZA, f"Ribasso applicato: {C.BASI[o.get('base_ribasso') or C.CON_MANODOPERA].lower()}."]
    if conto["mancano"]:
        note.append(f"Costi non dichiarati, non compresi nel conto: {', '.join(x.lower() for x in conto['mancano'])}.")
    return Documento("Confronto fra progetto e offerta", [*testata, ("Offerta", titolo), ("Operatore", operatore or "–")], tabelle, note=note, firme=["Il RUP"], intestazione=intestazione, orizzontale=True, foglio="Offerta", bozza=True)
