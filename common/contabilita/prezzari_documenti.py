"""Documenti dei prezzari: elenco prezzi, confronto, rapporto di un XPWE, analisi di un nuovo prezzo (23/12/2026)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import analisi_prezzi as A
from common.contabilita import prezzari as P
from common.contabilita import prezzari_xpwe as E
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.numeri import euro

TITOLI = ("Codice", "Descrizione", "U.M.", "Prezzo", "Manodopera %", "Sicurezza %", "Materiali %", "Noli e attrezzature %", "Capitolo")
_INC = ("manodopera", "sicurezza", "materiali", "attrezzature")


def _sicuro(t: str | None) -> str | None:
    """In un CSV aperto da un foglio di calcolo un testo non diventa una formula."""
    return f"'{t}" if t and t[0] in "=+-@\t\r" else t


def voci_csv(voci: Iterable[Any]) -> bytes:
    b = io.StringIO()
    w = csv.writer(b, delimiter=";", lineterminator="\r\n")
    w.writerow(TITOLI)

    def n(v: Decimal | None) -> str:
        return "" if v is None else f"{v.normalize():f}".replace(".", ",")

    for v in voci:
        w.writerow([_sicuro(v.codice), _sicuro(v.descrizione), _sicuro(v.um), n(v.prezzo), *(n(getattr(v, k)) for k in _INC), _sicuro(v.capitolo)])
    return b"\xef\xbb\xbf" + b.getvalue().encode()


def voci_xlsx(voci: Iterable[Any]) -> bytes:
    """Foglio di dati, scritto in sequenza: regge decine di migliaia di voci. AURA lo rilegge con lo stesso significato."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font

    wb = Workbook(write_only=True)
    f = wb.create_sheet("Elenco prezzi")
    for lettera, larga in zip("ABCDEFGHI", (20, 90, 8, 12, 12, 12, 12, 12, 50), strict=True):
        f.column_dimensions[lettera].width = larga
    f.freeze_panes = "A2"

    def cella(v: Any, formato: str | None = None, grassetto: bool = False):
        c = WriteOnlyCell(f, value=v)
        if isinstance(v, str):
            c.data_type = "s"
            c.alignment = Alignment(wrap_text=True, vertical="top")
        if formato:
            c.number_format = formato
        if grassetto:
            c.font = Font(bold=True)
        return c

    f.append([cella(t, grassetto=True) for t in TITOLI])
    for v in voci:
        f.append([cella(v.codice), cella(v.descrizione), cella(v.um), cella(v.prezzo, "#,##0.00###"),
                  *(cella(getattr(v, k), "0.###") for k in _INC), cella(v.capitolo)])  # fmt: skip
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def elenco(voci: Iterable[Any], titolo: str, dati: list[tuple[str, Any]], intestazione: str) -> Documento:
    return Documento(titolo, dati, [Tabella(
        [("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Prezzo (euro)", "quantita"), ("Manodopera %", "quantita")],
        [[v.codice, v.descrizione, v.um, v.prezzo, v.manodopera] for v in voci], larghezze=[18, 62, 8, 14, 12])], intestazione=intestazione,
        foglio="Elenco prezzi")  # fmt: skip


def confronto(righe: list[P.Differenza], testi: dict[int, tuple[str, str | None]], c: P.Confronto, prima: Any, dopo: Any, intestazione: str) -> Documento:
    def riga(x: P.Differenza) -> list[Any]:
        r = x.dopo or x.prima
        note = [P.STATI[x.stato]] + (["unità di misura diversa"] if x.um_diversa else []) + (["descrizione diversa"] if x.descrizione_diversa else [])
        return [r.codice, testi.get(r.id, ("",))[0], r.um, x.prima.prezzo if x.prima else None, x.dopo.prezzo if x.dopo else None, x.variazione, "; ".join(note)]

    n = c.conteggi
    dati = [("Prima", prima.nome), ("Dopo", dopo.nome),
            ("Voci", f"{n['aumentato']} aumentate, {n['diminuito']} diminuite, {n['uguale']} uguali, {n['nuova']} nuove, {n['tolta']} tolte"),
            ("Variazione media", f"{euro(c.media)}% (media semplice delle voci, non pesata sulle quantità)" if c.media is not None else "non calcolabile")]  # fmt: skip
    return Documento("Confronto tra prezzari", dati, [Tabella(
        [("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Prezzo prima", "quantita"), ("Prezzo dopo", "quantita"),
         ("Variazione", "percento"), ("Esito", "testo")], [riga(x) for x in righe], larghezze=[18, 60, 8, 13, 13, 12, 26])],
        intestazione=intestazione, orizzontale=True, foglio="Confronto")  # fmt: skip


def rapporto(righe: list[E.RigaEsame], r: dict[str, Any], nome_file: str, prezzario: Any, intestazione: str) -> list[Documento]:
    n = r["conteggi"]

    def importo(t: str | None) -> str:
        return f"{euro(Decimal(t))} euro" if t is not None else "–"

    dati = [("File", nome_file), ("Oggetto", r["oggetto"] or "–"), ("Prezzario", prezzario.nome), ("Totale del file", importo(r["totale"])),
            ("Totale con i prezzi del prezzario", importo(r["totale_aggiornato"])), ("Differenza", importo(r["differenza"])),
            ("Esito", f"{n['uguale']} prezzi uguali, {n['prezzo_diverso']} diversi, {n['assente']} voci non presenti nel prezzario, "
                      f"{n['um_diversa']} unità di misura e {n['descrizione_diversa']} descrizioni diverse")]  # fmt: skip
    note = ["Le voci non presenti nel prezzario e quelle con unità di misura diversa restano al prezzo del file nel totale con i prezzi del prezzario.",
            f"Rapporto prodotto da AURA il {date.today():%d/%m/%Y} dal file indicato, che resta com'è."]  # fmt: skip
    diverse = [x for x in righe if x.trovata is not None and (x.stato != E.UGUALE or x.um_diversa or x.descrizione_diversa)]

    def esito(x: E.RigaEsame) -> str:
        return "; ".join(([] if x.stato == E.UGUALE else [E.STATI[x.stato]]) + ([f"u.m. {x.voce.um or '–'} / {x.trovata.um or '–'}"] if x.um_diversa else [])
                         + (["descrizione diversa"] if x.descrizione_diversa else []))  # fmt: skip

    return [
        Documento("Verifica dei prezzi", dati, [Tabella(
            [("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo nel file", "quantita"),
             ("Prezzo nel prezzario", "quantita"), ("Differenza sull'importo", "importo"), ("Esito", "testo")],
            [[x.voce.codice, x.voce.testo, x.voce.um, x.quantita, x.voce.prezzo, x.trovata.prezzo, x.differenza, esito(x)] for x in diverse],
            "Voci diverse dal prezzario", larghezze=[16, 50, 8, 12, 12, 12, 14, 24])], note, intestazione=intestazione, orizzontale=True, foglio="Verifica"),
        Documento("Nuovi prezzi", [("File", nome_file), ("Prezzario", prezzario.nome), ("Importo", importo(r["importo_assenti"]))], [Tabella(
            [("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo", "quantita"), ("Importo", "importo"),
             ("Analisi nel file", "testo")],
            [[x.voce.codice, x.voce.testo, x.voce.um, x.quantita, x.voce.prezzo, x.importo, "sì" if x.voce.analisi else "no"] for x in righe if x.stato == E.ASSENTE],
            larghezze=[16, 60, 8, 12, 12, 14, 12])], ["Voci del file il cui codice non è nel prezzario."], intestazione=intestazione, orizzontale=True,
            foglio="Nuovi prezzi"),
    ]  # fmt: skip


def analisi(v: Any, calcolo: dict[str, Any], righe: list[A.Riga], dati: list[tuple[str, Any]], intestazione: str) -> Documento:
    a = v.analisi or {}
    tabelle = []
    for t, nome in A.TIPI.items():
        parte = [r for r in righe if r.tipo == t]
        if parte:
            tabelle.append(Tabella(
                [("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo unitario", "quantita"), ("Importo", "quantita")],
                [[r.codice or None, r.descrizione + (f" (fonte: {r.fonte})" if r.fonte else ""), r.um, r.quantita, r.prezzo, r.importo] for r in parte], nome,
                [[None, f"Totale {nome.lower()}", None, None, None, calcolo["parti"][t]]], [16, 52, 8, 12, 14, 14]))  # fmt: skip
    k = calcolo
    utile = "Utile d'impresa (escluso: costi della sicurezza)" if k["di_sicurezza"] else f"Utile d'impresa {euro(k['utile_percento'])}% su costo tecnico e spese generali"
    tabelle.append(Tabella([("Passaggio", "testo"), ("Importo (euro)", "quantita")], [
        ["Costo tecnico", k["costo"]], [f"Spese generali {euro(k['spese_percento'])}% sul costo tecnico", k["spese"]], [utile, k["utile"]],
        ["Somma", k["intero"]], ["Arrotondamento", k["arrotondamento"]]], "Prezzo", [[f"Prezzo per {v.um or 'unità'}", k["prezzo"]]]))  # fmt: skip
    note = [f"Incidenza della manodopera: {euro(k['manodopera'])}% del prezzo ({euro(k['manodopera_su_costo'])}% del costo tecnico)."]
    if a.get("motivazione"):
        note.append(f"Motivazione: {a['motivazione']}")
    note += [f"Percentuali: {a.get('fonte_percentuali') or A.FONTE}.",
             f"Nuovo prezzo da analisi in contraddittorio fra direttore dei lavori ed esecutore, da approvare dal RUP ({A.FONTE_NUOVI_PREZZI})."]  # fmt: skip
    return Documento("Analisi di nuovo prezzo", [("Codice", v.codice), ("Descrizione", v.descrizione), ("Unità di misura", v.um), *dati], tabelle, note,
                     ["Il direttore dei lavori", "L'esecutore", "Il RUP"], intestazione, foglio="Analisi", bozza=True)  # fmt: skip
