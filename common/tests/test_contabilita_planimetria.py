"""Lettura di una pianta DXF e quantità, contro le misure con cui è disegnata (common/tests/planimetria_prova.py).

    python -m unittest common.tests.test_contabilita_planimetria
"""

from __future__ import annotations

import io
import unittest

import ezdxf

from common.contabilita import computo_bozza as B
from common.contabilita import planimetria as PL
from common.tests.planimetria_prova import ATTESI, disegna


def dxf(costruisci, insunits=6) -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    costruisci(doc.modelspace(), doc)
    b = io.StringIO()
    doc.write(b)
    return b.getvalue().encode()


def quadro(m, x, y, a, b, layer="LOCALI"):
    m.add_lwpolyline([(x, y), (x + a, y), (x + a, y + b), (x, y + b)], close=True, dxfattribs={"layer": layer})


def totali(lavori) -> dict[str, float]:
    out = {}
    for q in lavori:
        d = B.documento({"voci": [{"descrizione": q.descrizione, "misure": q.misure, "prezzo": "1"}]})
        out[q.descrizione] = float(d.quantita(d.voci[0]) or 0)
    return out


class Prova(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.l = PL.leggi(disegna())

    def test_lettura(self):
        l = self.l
        self.assertEqual((l.unita, l.piani, len(l.locali)), ("cm", ["PIANO TERRA", "PIANO PRIMO"], ATTESI["locali"]))
        self.assertEqual([sum(a.tipo == t for a in l.aperture) for t in (PL.PORTE, PL.FINESTRE)], [ATTESI["porte"], ATTESI["finestre"]])
        per_nome = {x.nome: x for x in l.locali}
        self.assertEqual(per_nome["1.07 Locale tecnico"].altezza, 2.7)
        self.assertTrue(per_nome["0.07 WC pubblico"].bagno and not per_nome["0.11 Corridoio"].bagno)
        self.assertEqual(len(per_nome["0.01 Atrio e attesa"].pilastri), 2)
        avvisi = " ".join(l.avvisi)
        for testo in ("ingombro del piano", "contorni doppi", "senza nome", "99,99", "non toccano un locale", "senza larghezza scritta", "senza altezza scritta"):
            self.assertIn(testo, avvisi)

    def test_aperture_e_muri(self):
        spessori = {round(a.spessore, 2) for a in self.l.aperture if a.tipo == PL.PORTE}
        self.assertTrue(all(min(abs(s - 0.25), abs(s - 0.10)) <= 0.011 for s in spessori), spessori)
        self.assertTrue(all(len(a.locali) == 2 for a in self.l.aperture if a.tipo == PL.PORTE))
        self.assertTrue(all(a.spessore is None and len(a.locali) == 1 for a in self.l.aperture if a.tipo == PL.FINESTRE))

    def test_quantita(self):
        t = totali(PL.quantita(self.l, list(PL.LAVORI), PL.Parametri()))
        for k in ("pavimenti", "tinta_pareti", "rivestimenti", "demolizione_tramezzi", "demolizione_murature", "nuovi_tramezzi", "porte"):
            self.assertAlmostEqual(t[PL.LAVORI[k][0]], ATTESI[k], delta=0.06, msg=k)

    def test_correzioni(self):
        atrio = next(x for x in self.l.locali if "Atrio" in x.nome)
        prima = totali(PL.quantita(self.l, ["pavimenti"], PL.Parametri()))["Pavimenti"]
        dopo = totali(PL.quantita(self.l, ["pavimenti"], PL.Parametri(), {atrio.id: {"escluso": True}}))["Pavimenti"]
        self.assertAlmostEqual(prima - dopo, 54 - 0.64, places=2)


class Casi(unittest.TestCase):
    def test_unita_mancante_e_scelta(self):
        c = dxf(lambda m, d: [quadro(m, i * 5000, 0, 4000, 3500) for i in range(3)], insunits=0)
        l = PL.leggi(c)
        self.assertEqual((l.unita, round(l.locali[0].area, 2)), ("mm", 14.0))
        self.assertIn("unità di misura", l.avvisi[0])
        self.assertEqual(PL.leggi(c, unita="cm").locali[0].area, 1400)

    def test_ruoli_scelti(self):
        c = dxf(lambda m, d: quadro(m, 0, 0, 4, 3, "Livello 7"))
        self.assertEqual(PL.leggi(c).locali, [])
        self.assertEqual(len(PL.leggi(c, {"Livello 7": "locali"}).locali), 1)

    def test_vuoto_per_pieno(self):
        def pianta(spessore, larga):
            def f(m, d):
                quadro(m, 0, 0, 4, 3)
                quadro(m, 4 + spessore, 0, 4, 3)
                d.blocks.new("PORTA").add_lwpolyline([(0, 0), (larga, 0)])
                m.add_blockref("PORTA", (4 + spessore / 2, 0.5), dxfattribs={"layer": "PORTE", "rotation": 90})

            return totali(PL.quantita(PL.leggi(dxf(f)), ["tinta_pareti"], PL.Parametri()))["Tinteggiatura delle pareti"]

        self.assertAlmostEqual(pianta(0.10, 1.0), 84 - 2 * 2.10, places=2)  # tramezzo: si detrae dalle due parti
        self.assertAlmostEqual(pianta(0.30, 1.0), 84, places=2)  # muro grosso, 2,10 mq: vuoto per pieno
        self.assertAlmostEqual(pianta(0.30, 2.0), 84 - 2 * 4.20, places=2)  # oltre i 4 mq

    def test_blocco_annidato_e_layer_zero(self):
        def f(m, d):
            quadro(d.blocks.new("STANZA"), 0, 0, 4, 3, "0")
            m.add_blockref("STANZA", (10, 10), dxfattribs={"layer": "LOCALI", "xscale": 2})

        self.assertAlmostEqual(PL.leggi(dxf(f)).locali[0].area, 24)

    def test_file_sbagliati(self):
        for c, atteso in ((b"AC1032xxxx", "DWG"), (b"PK\x03\x04", "zip"), (b"ciao", "DXF leggibile")):
            with self.assertRaisesRegex(B.BozzaNonValida, atteso):
                PL.leggi(c)

    def test_striscia(self):
        self.assertEqual([round(v, 3) for v in PL.striscia([(0, 0), (5, 0), (5, 0.1), (0, 0.1)])], [5, 0.1])


if __name__ == "__main__":
    unittest.main()
