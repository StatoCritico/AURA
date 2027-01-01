"""Diagramma di Gantt in PDF, orizzontale (31/12/2026): la tabella delle attività a sinistra e le barre a destra, sulle pagine che servono."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from typing import Any

from common.contabilita.numeri import euro
from common.contabilita.pdf_semplice import A3_ORIZZONTALE, A4_ORIZZONTALE, MARGINE, Pdf, a_capo, larghezza
from common.esecuzione.cronoprogramma import Esito

FOGLI = {"a4": A4_ORIZZONTALE, "a3": A3_ORIZZONTALE}
MESI = ("gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic")
_BLU, _BLU_SCURO, _ROSSO, _ROSSO_SCURO, _GRIGIO = "0.55 0.70 0.88", "0.16 0.38 0.66", "0.95 0.66 0.62", "0.75 0.16 0.12", "0.25 0.25 0.25"
_RIGA = 15.0


def _it(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else ""


def _tagliato(testo: str, largo: float, corpo: float, grassetto: bool) -> str:
    if larghezza(testo, corpo, grassetto) <= largo:
        return testo
    while testo and larghezza(testo + "...", corpo, grassetto) > largo:
        testo = testo[:-1]
    return testo.rstrip() + "..."


def _tacche(dal: date, al: date, largo: float) -> tuple[list[tuple[date, str]], list[tuple[date, str]]]:
    """(anni o mesi in alto, mesi o settimane in basso) secondo quanto spazio c'è per un giorno."""
    giorno = largo / ((al - dal).days + 1)
    mesi, d = [], dal.replace(day=1)
    while d <= al:
        mesi.append(d)
        d += timedelta(monthrange(d.year, d.month)[1])
    if giorno * 7 >= 22:  # c'è posto per scrivere le settimane
        sopra = [(max(m, dal), f"{MESI[m.month - 1]} {m.year}") for m in mesi]
        lunedi = dal + timedelta((7 - dal.weekday()) % 7)
        return sopra, [(lunedi + timedelta(7 * i), f"{lunedi + timedelta(7 * i):%d/%m}") for i in range(((al - lunedi).days // 7) + 1 if lunedi <= al else 0)]
    anni = [(max(date(a, 1, 1), dal), str(a)) for a in range(dal.year, al.year + 1)]
    if giorno * 30 >= 17:
        return anni, [(max(m, dal), MESI[m.month - 1]) for m in mesi]
    return anni, [(m, MESI[m.month - 1]) for m in mesi if m.month in (1, 4, 7, 10) and m >= dal] if giorno * 90 >= 17 else []


def gantt(esito: Esito, titolo: str, dati: list[tuple[str, Any]], *, scadenza: date | None = None, oggi: date | None = None, note: list[str] | None = None,
          intestazione: str = "", foglio: str = "a3") -> bytes:  # fmt: skip
    f = Pdf(titolo, f"{intestazione} - {titolo}" if intestazione else titolo, FOGLI[foglio])
    if intestazione:
        f.paragrafo(intestazione, 10, centro=True)
    f.paragrafo(titolo, 14, True, centro=True)
    f.salto(4)
    f.dati([(k, _it(v) if isinstance(v, date) else str(v)) for k, v in dati if v not in (None, "")], 9)
    f.salto(8)
    if esito.inizio is None:
        f.paragrafo("Il cronoprogramma non ha ancora attività.")
        return f.byte()
    dal, al = esito.inizio, max(x for x in (esito.fine, esito.inizio, scadenza) if x)
    if (al - dal).days < 13:
        al = dal + timedelta(13)
    colonne = [("Cod.", 38), ("Attività", 190 if foglio == "a3" else 150), ("Inizio", 48), ("Fine", 48), ("Giorni", 30), ("Importo", 62), ("%", 24)]
    inizio_barre = MARGINE + sum(w for _, w in colonne)
    largo = f.foglio[0] - MARGINE - inizio_barre
    giorno = largo / ((al - dal).days + 1)
    sopra, sotto = _tacche(dal, al, largo)

    def x(d: date) -> float:
        return inizio_barre + (d - dal).days * giorno

    def disegna(comando: str) -> None:
        f.pagine[-1].append(comando.encode())

    def testata() -> float:
        alto = f.y
        disegna(f"0.92 g {MARGINE:.2f} {alto - 26:.2f} {f.foglio[0] - 2 * MARGINE:.2f} 26 re f 0 g")
        px = MARGINE
        for nome, w in colonne:
            f._testo(px + 3, alto - 17, nome, 7.5, True)
            px += w
        for serie, y in ((sopra, alto - 10), (sotto, alto - 22)):
            for i, (d, t) in enumerate(serie):
                fine = x(serie[i + 1][0]) if i + 1 < len(serie) else inizio_barre + largo
                if larghezza(t, 7) + 3 <= fine - x(d):
                    f._testo(x(d) + 2, y, t, 7, serie is sopra)
        f.y = alto - 26
        return f.y

    def verticali(cima: float) -> None:
        for d, _ in sotto or sopra:
            disegna(f"0.4 w 0.85 G {x(d):.2f} {cima:.2f} m {x(d):.2f} {f.y:.2f} l S")
        for d, colore, tratto in ((oggi, "0.10 0.50 0.20", "[3 2] 0 d"), (scadenza, _ROSSO_SCURO, "[] 0 d")):
            if d and dal <= d <= al:
                px = x(d) + (giorno if d is scadenza else 0)
                disegna(f"q 1.2 w {colore} RG {tratto} {px:.2f} {cima:.2f} m {px:.2f} {f.y:.2f} l S Q")

    cima = testata()
    for a in esito.attivita:
        if f.y - _RIGA < MARGINE + 20:
            verticali(cima)
            f.nuova_pagina()
            cima = testata()
        y = f.y - _RIGA
        px, corpo = MARGINE, 7.5
        valori = [a.codice, "   " * min(a.livello, 6) + a.nome, _it(a.inizio), _it(a.fine), "" if a.durata is None else str(0 if a.cardine else a.durata), euro(a.importo),
                  euro(a.avanzamento, 0)]  # fmt: skip
        for i, (t, (_, w)) in enumerate(zip(valori, colonne, strict=True)):
            t = _tagliato(t, w - 5, corpo, a.gruppo)
            f._testo(px + (w - 3 - larghezza(t, corpo, a.gruppo) if i > 3 else 3), y + 4.5, t, corpo, a.gruppo)
            px += w
        disegna(f"0.3 w 0.88 G {MARGINE:.2f} {y:.2f} m {f.foglio[0] - MARGINE:.2f} {y:.2f} l S")
        if a.inizio and a.cardine:
            cx, cy = x(a.inizio) + giorno / 2, y + _RIGA / 2
            colore = _ROSSO_SCURO if a.critica else _GRIGIO
            disegna(f"{colore} rg {cx - 4:.2f} {cy:.2f} m {cx:.2f} {cy + 4:.2f} l {cx + 4:.2f} {cy:.2f} l {cx:.2f} {cy - 4:.2f} l f 0 g")
        elif a.inizio and a.fine:
            w = max(((a.fine - a.inizio).days + 1) * giorno, 0.8)
            if a.gruppo:
                disegna(f"{_GRIGIO} rg {x(a.inizio):.2f} {y + 6:.2f} {w:.2f} 3 re f 0 g")
            else:
                chiaro, scuro = (_ROSSO, _ROSSO_SCURO) if a.critica else (_BLU, _BLU_SCURO)
                disegna(f"{chiaro} rg {x(a.inizio):.2f} {y + 3:.2f} {w:.2f} 9 re f {scuro} rg {x(a.inizio):.2f} {y + 3:.2f} {w * float(a.avanzamento) / 100:.2f} 9 re f "
                        f"0.5 w {scuro} RG {x(a.inizio):.2f} {y + 3:.2f} {w:.2f} 9 re S 0 g")
        f.y = y
    verticali(cima)
    f.salto(8)
    legenda = "Barre rosse: attività critiche, senza margine. Parte scura: avanzamento. Rombi: attività cardine. Giorni naturali e consecutivi."
    if scadenza:
        legenda += f" Linea rossa: termine contrattuale, {_it(scadenza)}."
    if oggi and dal <= oggi <= al:
        legenda += f" Linea verde tratteggiata: {_it(oggi)}."
    for t in [legenda, *(note or [])]:
        f._spazio(12 * len(a_capo(t, f.largo, 8)))
        f.paragrafo(t, 8)
    return f.byte()
