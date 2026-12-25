"""Pianta DXF di prova: un poliambulatorio inventato su due piani, con le quantità note.

    python -m common.tests.planimetria_prova poliambulatorio_prova.dxf

Il disegno è in centimetri e ha di proposito ciò che si trova nei file veri: un corridoio a L, una parete curva, pilastri, muri di quattro
spessori, porte specchiate e ruotate, blocchi dentro blocchi, arredi e quote da ignorare, un layer spento, un contorno doppio, l'ingombro del
piano, un locale senza nome, una superficie scritta sbagliata. `ATTESI` viene dalle misure con cui si disegna, non da planimetria.py.
"""

from __future__ import annotations

import io
import math
import sys

import ezdxf
from ezdxf import units

H = 300
# piano terra: x, y, larghezza, altezza (cm) all'interno dei muri; muri esterni 40, di spina 25, tramezzi 10
STANZE = [
    ("0.01 Atrio e attesa", 0, 0, 900, 600), ("0.02 Accettazione", 910, 0, 390, 290), ("0.03 Archivio", 910, 300, 390, 300),
    ("0.04 Ambulatorio 1", 0, 825, 380, 480), ("0.05 Ambulatorio 2", 390, 825, 380, 480), ("0.06 Ambulatorio 3", 780, 825, 380, 480),
    ("0.07 WC pubblico", 1170, 825, 200, 235), ("0.08 WC disabili", 1170, 1070, 200, 235), ("0.09 Sala prelievi", 1725, 0, 475, 600),
    ("0.10 Deposito pulito", 1725, 610, 475, 300), ("", 1725, 920, 475, 385),
]  # fmt: skip
CORRIDOIO = [(0, 625), (1325, 625), (1325, 0), (1700, 0), (1700, 1305), (1395, 1305), (1395, 800), (0, 800)]
PRIMO = [
    ("1.01 Sala riunioni", 0, 0, 800, 600), ("1.02 Studio medico 1", 810, 0, 400, 600), ("1.03 Studio medico 2", 1220, 0, 400, 600),
    ("1.04 Corridoio", 0, 625, 2200, 175), ("1.05 Bagno personale", 0, 825, 300, 480), ("1.06 Spogliatoio personale", 310, 825, 500, 480),
    ("1.07 Locale tecnico h=2,70", 820, 825, 600, 480),
]  # fmt: skip
SALTO = 4000  # distanza fra le due piante


def disegna() -> bytes:
    doc = ezdxf.new("R2010", setup=True)
    doc.units = units.CM
    m = doc.modelspace()
    for nome, colore in (("A-MURI", 7), ("A-PILASTRI", 7), ("A-LOCALI", 3), ("A-TESTI", 2), ("A-PORTE", 4), ("A-FINESTRE", 5), ("A-ARREDI", 8), ("A-QUOTE", 8),
                         ("D-DEMOLIZIONI", 2), ("D-COSTRUZIONI", 1), ("VECCHIO RILIEVO LOCALI", 9)):  # fmt: skip
        doc.layers.add(nome, color=colore)
    doc.layers.get("VECCHIO RILIEVO LOCALI").off()

    porta = doc.blocks.new("PORTA_BATTENTE")
    porta.add_lwpolyline([(0, 0), (100, 0)])  # la luce, in centesimi della larghezza
    porta.add_line((0, 0), (0, 100))
    porta.add_arc((0, 0), 100, 0, 90)
    porta.add_attdef("L", (10, -30), height=10)
    porta.add_attdef("H", (10, -45), height=10)
    scorrevole = doc.blocks.new("PORTA_SCORREVOLE_120x210")
    scorrevole.add_lwpolyline([(0, 0), (120, 0), (120, 5), (0, 5)], close=True)
    anonima = doc.blocks.new("PORTA_REI")  # nessuna misura scritta: 90 cm sul disegno
    anonima.add_lwpolyline([(0, 0), (90, 0)])
    anonima.add_arc((0, 0), 90, 0, 90)
    finestra = doc.blocks.new("FINESTRA")
    finestra.add_lwpolyline([(-50, 0), (50, 0), (50, 40), (-50, 40)], close=True)
    for t in ("L", "H", "DAVANZALE"):
        finestra.add_attdef(t, (0, 60), height=10)
    sedia = doc.blocks.new("SEDIA")
    sedia.add_lwpolyline([(0, 0), (45, 0), (45, 45), (0, 45)], close=True)
    fila = doc.blocks.new("FILA_SEDIE")
    for i in range(5):
        fila.add_blockref("SEDIA", (i * 60, 0))

    def stanza(nome, x, y, a, b, dx=0):
        m.add_lwpolyline([(x + dx, y), (x + a + dx, y), (x + a + dx, y + b), (x + dx, y + b)], close=True, dxfattribs={"layer": "A-LOCALI"})
        if nome:
            t = m.add_mtext(f"{nome}\\P{a * b / 1e4:.2f} mq", dxfattribs={"layer": "A-TESTI", "char_height": 15})
            t.set_location((x + dx + a / 2, y + b / 2), attachment_point=5)

    for s in STANZE:
        stanza(*s)
    for s in PRIMO:
        stanza(*s, dx=SALTO)
    m.add_lwpolyline(CORRIDOIO, close=True, dxfattribs={"layer": "A-LOCALI"})
    m.add_text("0.11 Corridoio", dxfattribs={"layer": "A-TESTI", "height": 15}).set_placement((600, 700))
    m.add_text("mq 99,99", dxfattribs={"layer": "A-TESTI", "height": 15}).set_placement((600, 675))  # formato e valore sbagliati di proposito
    m.add_text("99,99 mq", dxfattribs={"layer": "A-TESTI", "height": 15}).set_placement((600, 650))
    # sala d'attesa con parete curva: rettangolo 580 × 480 chiuso da un semicerchio di raggio 240
    sala = [(1430 + SALTO, 825, 0), (1960 + SALTO, 825, 1), (1960 + SALTO, 1305, 0), (1430 + SALTO, 1305, 0)]
    m.add_lwpolyline(sala, format="xyb", close=True, dxfattribs={"layer": "A-LOCALI"})
    m.add_text("1.08 Attesa panoramica", dxfattribs={"layer": "A-TESTI", "height": 15}).set_placement((1600 + SALTO, 1000))
    # doppio contorno, ingombro del piano, rilievo spento
    x, y, a, b = STANZE[1][1:]
    m.add_lwpolyline([(x, y), (x + a, y), (x + a, y + b), (x, y + b)], close=True, dxfattribs={"layer": "A-LOCALI"})
    m.add_lwpolyline([(-40, -40), (2240, -40), (2240, 1345), (-40, 1345)], close=True, dxfattribs={"layer": "A-LOCALI"})
    m.add_lwpolyline([(5, 5), (400, 5), (400, 400), (5, 400)], close=True, dxfattribs={"layer": "VECCHIO RILIEVO LOCALI"})
    # muri come linee, pilastri come impronte: 40 × 40 (sotto 0,50 mq) e 80 × 80
    for p in ([(-40, -40), (2240, -40)], [(2240, -40), (2240, 1345)], [(0, 600), (900, 600)], [(0, 625), (1300, 625)]):
        m.add_line(*p, dxfattribs={"layer": "A-MURI"})
    for x, y, a in ((300, 280, 40), (600, 260, 80)):
        m.add_lwpolyline([(x, y), (x + a, y), (x + a, y + a), (x, y + a)], close=True, dxfattribs={"layer": "A-PILASTRI"})

    def metti(blocco, x, y, larga=None, alta=None, dav=None, gradi=0, layer="A-PORTE", specchio=False, scala=None):
        r = m.add_blockref(blocco, (x, y), dxfattribs={"layer": layer, "rotation": gradi, "xscale": (-1 if specchio else 1) * (scala or 1), "yscale": scala or 1})
        v = {k: str(n) for k, n in (("L", larga), ("H", alta), ("DAVANZALE", dav)) if n is not None}
        if v:
            r.add_auto_attribs(v)

    # porte fra corridoio e locali: nei muri di spina da 25 (y 800-825 e 600-625) e nei tramezzi da 10
    metti("PORTA_BATTENTE", 100, 812, 90, 210, scala=0.9)
    metti("PORTA_BATTENTE", 600, 812, 90, 210, scala=0.9, specchio=True)
    metti("PORTA_REI", 900, 812)
    metti("PORTA_BATTENTE", 1230, 812, 80, 210, scala=0.8)
    metti("PORTA_BATTENTE", 1382, 1150, 90, 210, scala=0.9, gradi=90)  # WC disabili, muro da 25 verticale
    metti("PORTA_SCORREVOLE_120x210", 400, 610)  # atrio-corridoio
    metti("PORTA_BATTENTE", 905, 100, 90, 210, scala=0.9, gradi=90)  # atrio-accettazione, tramezzo da 10
    metti("PORTA_BATTENTE", 1000, 295, 80, 210, scala=0.8)  # accettazione-archivio, tramezzo da 10
    metti("PORTA_BATTENTE", 1712, 200, 120, 210, scala=1.2, gradi=90)  # corridoio-prelievi, 25
    metti("PORTA_BATTENTE", 1712, 700, 90, 210, scala=0.9, gradi=90)
    metti("PORTA_BATTENTE", 1712, 1000, 90, 210, scala=0.9, gradi=90)
    metti("PORTA_BATTENTE", 5000, 3000, 90, 210)  # fuori da ogni locale (legenda)
    for x in (100, 900, 1300):
        metti("PORTA_BATTENTE", x + SALTO, 612, 90, 210, scala=0.9)
    for x in (100, 500, 1000, 1600):
        metti("PORTA_BATTENTE", x + SALTO, 812, 90, 210, scala=0.9)
    # finestre sul prospetto sud (muro esterno da 40) e una vetrata oltre i 4 mq
    metti("FINESTRA", 300, -40, 300, 240, 0, layer="A-FINESTRE")  # 7,20 mq: si detrae
    metti("FINESTRA", 1100, -40, 120, 140, 100, layer="A-FINESTRE")
    metti("FINESTRA", 1950, -40, 240, 140, 100, layer="A-FINESTRE")  # 3,36 mq: vuoto per pieno
    for x in (190, 580, 970):
        metti("FINESTRA", x, 1305, 120, 140, 100, layer="A-FINESTRE")
    metti("FINESTRA", 1270, 1305, 60, 60, 160, layer="A-FINESTRE")
    for x in (400, 1000, 1400):
        metti("FINESTRA", x + SALTO, -40, 160, 140, 100, layer="A-FINESTRE")
    metti("FINESTRA", 150 + SALTO, 1305, 60, 60, 160, layer="A-FINESTRE")
    # comparativa: tramezzi 10, muro 25, muro a L da 10; una demolizione ha polilinea e tratteggio
    def impronta(p, layer, retino=False):
        m.add_lwpolyline(p, close=True, dxfattribs={"layer": layer})
        if retino:
            m.add_hatch(color=2, dxfattribs={"layer": layer}).paths.add_polyline_path(p, is_closed=True)

    impronta([(200, 830), (210, 830), (210, 1300), (200, 1300)], "D-DEMOLIZIONI", True)  # 4,70 × 0,10
    impronta([(0, 400), (500, 400), (500, 425), (0, 425)], "D-DEMOLIZIONI")  # 5,00 × 0,25
    impronta([(900 + SALTO, 100), (1200 + SALTO, 100), (1200 + SALTO, 110), (910 + SALTO, 110), (910 + SALTO, 500), (900 + SALTO, 500)], "D-DEMOLIZIONI")  # L: 2,95 + 3,95
    impronta([(400 + SALTO, 830), (412 + SALTO, 830), (412 + SALTO, 1300), (400 + SALTO, 1300)], "D-COSTRUZIONI")  # 4,70 × 0,12
    # da ignorare
    for x, y in ((50, 50), (50, 150), (1430 + SALTO, 900)):
        m.add_blockref("FILA_SEDIE", (x, y), dxfattribs={"layer": "A-ARREDI"})
    m.add_linear_dim(base=(0, -150), p1=(0, 0), p2=(900, 0), dxfattribs={"layer": "A-QUOTE"}).render()
    m.add_text("PIANO TERRA", dxfattribs={"layer": "A-TESTI", "height": 40}).set_placement((800, -300))
    m.add_text("PIANO PRIMO", dxfattribs={"layer": "A-TESTI", "height": 40}).set_placement((800 + SALTO, -300))
    b = io.StringIO()
    doc.write(b)
    return b.getvalue().encode("utf-8")


def _attesi() -> dict[str, float]:
    """Quantità dalle misure qui sopra, con altezza 3,00, rivestimento 2,00 e le regole del prezzario ER 2026."""
    def arr(v: float) -> float:
        return math.floor(v * 100 + 0.5 + 1e-9) / 100

    rett = [(n, a / 100, b / 100) for n, _, _, a, b in STANZE + PRIMO]
    corr = 13.25 * 1.75 + 3.75 * 13.05  # braccio 1325 × 175 + braccio 375 × 1305
    corr -= (13.95 - 13.25) * (13.05 - 8.00)  # sopra y 800 il braccio comincia a x 1395
    corr_p = 2 * (17.00 + 13.05)  # le rientranze stanno negli angoli: è il perimetro del rettangolo circoscritto
    curva, curva_p = 5.30 * 4.80 + math.pi * 2.4**2 / 2, 2 * 5.30 + 4.80 + math.pi * 2.4
    bagni = ("WC", "Bagno", "Spogliatoio")
    pavimenti = sum(arr(a * b) for _, a, b in rett) + arr(corr) + arr(curva) - 0.64
    perimetri = {n or "x": 2 * (a + b) for n, a, b in rett} | {"corr": corr_p, "curva": curva_p}
    pareti = 0.0
    for n, p in perimetri.items():
        h = (2.70 if "tecnico" in n else 3.0) - (2.0 if any(x in n for x in bagni) else 0)
        pareti += arr(arr(p) * h)
    pareti += 1.60 * 3 + 3.20 * 3  # pilastri
    pareti -= 3.00 * 2.40 + 2 * arr(0.90 * 2.10) + 2 * arr(0.80 * 2.10)  # vetrata; porte dei tramezzi, dalle due parti
    # bagni: porte 80, 90, 90, 90 fino a 2,00; finestre 60 × 60 con davanzale 1,60: 0,40 sotto i 2,00
    rivestimenti = sum(arr(p * 2) for n, p in perimetri.items() if any(x in n for x in bagni)) - 2.0 * (0.80 + 0.90 + 0.90 + 0.90) - 2 * arr(0.6 * 0.4)
    return {"locali": 20, "porte": 18, "finestre": 11, "pavimenti": pavimenti, "tinta_pareti": pareti, "rivestimenti": rivestimenti,
            "demolizione_tramezzi": 14.10 + 20.70, "demolizione_murature": 3.75, "nuovi_tramezzi": 14.10}  # fmt: skip


ATTESI = _attesi()

if __name__ == "__main__":
    with open(sys.argv[1], "wb") as f:
        f.write(disegna())
    print(ATTESI)
