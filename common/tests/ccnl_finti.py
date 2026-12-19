"""File Excel del CNEL finti (stesse schede e colonne di quelli veri, dati inventati) per i test dei CCNL."""

from __future__ import annotations

import io
from datetime import date, datetime

import openpyxl

CONF = ["confindustria", "Confapi", "confcommercio", "Confesercenti", "confartigianato cna casa",
        "legacoop confcooperative agci", "CGIL CISL UIL", "Confsal", "Cisal", "UGL"]  # fmt: skip
FIRM = ["firmatari datoriali", "firmatari sindacali", "firmatari sindacali su tavolo separato con i soli datoriali",
        "firmatari sindacali per adesione con i soli datoriali"]  # fmt: skip

# codice, titolo, sottosezione, status, cgil-cisl-uil, divisioni, dipendenti, scadenza, sottocategorie
CCNL = [
    ("F012", "CCNL per i lavoratori delle imprese edili ed affini", "CCNL settore vigenti o ultrattivi", "vigente", True,
     ["41", "43"], 400000, date(2028, 6, 30), [("43.21.01", "Installazione di impianti elettrici in edifici"),
                                               ("41.00.00", "Costruzione di edifici")]),
    ("F015", "CCNL per le imprese artigiane dell'edilizia", "CCNL settore vigenti o ultrattivi", "vigente", True,
     ["41", "43"], 150000, date(2028, 9, 30), [("41.00.00", "Costruzione di edifici")]),
    ("C011", "CCNL per le aziende metalmeccaniche e della installazione di impianti", "CCNL settore vigenti o ultrattivi",
     "vigente", True, ["33", "43", "62"], 1700000, date(2024, 6, 30),
     [("43.21.01", "Installazione di impianti elettrici in edifici"),
      ("33.12.00", "Riparazione e manutenzione di macchinari")]),
    ("K511", "CCNL per le imprese di pulizia e servizi integrati/multiservizi", "CCNL settore vigenti o ultrattivi",
     "vigente", True, ["81"], 400000, date(2028, 12, 31), [("81.21.00", "Attività di pulizia generale di edifici")]),
    ("H442", "CCNL per i dipendenti degli studi e delle attività professionali", "CCNL settore vigenti o ultrattivi",
     "vigente", True, ["71", "69", "43", "81"], 340000, date(2027, 2, 15), [("71.12.00", "Attività di ingegneria")]),
    ("K5ZZ", "Pulizie: piccole imprese", "altri CCNL", "vigente", False, [], 0, None, []),
    ("F0X1", "Edilizia: contratto confluito", "altri CCNL", "confluito", False, [], 0, None, []),
    ("C0D1", "Metalmeccanici: dirigenti", "CCNL dirigenti settore privato", "vigente", True, [], 0, None, []),
]


def _guida(wb, titolo: str, data: date) -> None:
    ws = wb.active
    ws.title = "guida al file"
    ws.append([None, None, None, "Archivio del contratti collettivi nazionali di lavoro depositati al CNEL"])
    ws.append([None, None, None, titolo])
    ws.append([None, None, None, "aggiornamento al", None, None, None, None, datetime(data.year, data.month, data.day)])


def _bytes(wb) -> bytes:
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def riepilogo(data: date = date(2026, 11, 30), escludi: tuple[str, ...] = (), titoli: dict | None = None) -> bytes:
    wb = openpyxl.Workbook()
    _guida(wb, "DOCUMENTO RIEPILOGATIVO DEI CCNL E AEC DEPOSITATI", data)
    ws = wb.create_sheet("1 - tutti i codici")
    ws.append(["CCNL id", "Settore privato - sottosezione", "status", "tipo CCNL", "CCNL titolo", *FIRM, "dirigenti", *CONF])
    for c, t, sez, st, cgil, *_ in CCNL:
        if c in escludi:
            continue
        ws.append([c, sez, st, "dipendenti", (titoli or {}).get(c, t), "DATORI " + c, "SINDACATI " + c, None, None,
                   "Sì" if "dirigenti" in sez else "No", *["Sì" if (n == "CGIL CISL UIL" and cgil) else "No" for n in CONF]])  # fmt: skip
    return _bytes(wb)


def settore(data: date = date(2026, 11, 30)) -> bytes:
    wb = openpyxl.Workbook()
    _guida(wb, "Settore privato - CCNL di settore per i lavoratori dipendenti", data)
    ws = wb.create_sheet("1 - CCNL settore - elenco")
    ws.append(["CCNL id", "CCNL titolo", *FIRM, "inizio storia CCNL", "data scadenza contrattuale",
               "n° datori di lavoro 2025", "n° dipendenti M 2025", "n° dipendenti F 2025", "n° dipendenti 2025", *CONF])  # fmt: skip
    for c, t, sez, st, cgil, divs, dip, scad, _ in CCNL:
        if sez != "CCNL settore vigenti o ultrattivi":
            continue
        ws.append([c, t, "DATORI " + c, "SINDACATI " + c, None, None, datetime(1990, 1, 1),
                   datetime(scad.year, scad.month, scad.day) if scad else None, str(dip // 10), "0", "0", str(dip),
                   *["Sì" if (n == "CGIL CISL UIL" and cgil) else "No" for n in CONF]])  # fmt: skip
    wb.create_sheet("2 - CCNL per Sezione ATECO")
    return _bytes(wb)


def stazioni_appaltanti(data: date = date(2026, 11, 30)) -> bytes:
    wb = openpyxl.Workbook()
    _guida(wb, "INFORMAZIONI RILEVANTI PER LE STAZIONI APPALTANTI", data)
    wb.create_sheet("settori sottosettori ATECO")
    ws = wb.create_sheet("1 - CCNL per Divisione ATECO")
    ws.append(["ateco1", "desc1", "ateco2", "desc2", "CCNL id", "CCNL titolo", *FIRM, "n° datori di lavoro 2025",
               "n° dipendenti M 2025", "n° dipendenti F 2025", "n° dipendenti 2025", *CONF])  # fmt: skip
    ws2 = wb.create_sheet("2 - coll CCNL e ATECO 6° cifra")
    ws2.append(["CCNL id", "CCNL titolo", *FIRM, "Sezione ATECO", "Sezione ATECO descrizione", "Divisione ATECO",
                "Divisione ATECO descrizione", "Gruppo ATECO", "Gruppo ATECO descrizione", "Classe ATECO",
                "Classe ATECO descrizione", "Categoria ATECO", "Categoria ATECO descrizione", "Sottocategoria ATECO",
                "Sottocategoria ATECO descrizione"])  # fmt: skip
    for c, t, sez, st, cgil, divs, dip, scad, sotto in CCNL:
        for d in divs:
            ws.append(["X", "SEZIONE", d, f"Divisione {d}", c, t, "DATORI " + c, "SINDACATI " + c, None, None,
                       str(dip // 10), "0", "0", str(dip), *["Sì" if (n == "CGIL CISL UIL" and cgil) else "No" for n in CONF]])  # fmt: skip
        for sc, desc in sotto:
            ws2.append([c, t, "DATORI " + c, "SINDACATI " + c, None, None, "X", "SEZIONE", sc[:2], f"Divisione {sc[:2]}",
                        sc[:4], "g", sc[:5], "c", sc[:7], "cat", sc, desc])  # fmt: skip
    return _bytes(wb)
