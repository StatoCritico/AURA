"""Computo che segue la pianta DXF: chiavi stabili dei locali, differenze, righe corrette a mano protette.

    python -m unittest common.tests.test_contabilita_pianta
"""

from __future__ import annotations

import io
import unittest
from decimal import Decimal

import ezdxf

from common.contabilita import computo_bozza as B
from common.contabilita import computo_origini as O
from common.contabilita import computo_pianta as P
from common.contabilita import planimetria as PL
from common.tests.planimetria_prova import disegna

VOCE = {"voce_id": 5, "codice": "A05.001", "descrizione": "Pavimento", "um": "mq", "prezzo": "10.00"}


def pianta(stanze, dx=0.0, dy=0.0, porte=(), muri=()):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    m = doc.modelspace()
    for nome, x, y, a, b in stanze:
        m.add_lwpolyline([(x + dx, y + dy), (x + a + dx, y + dy), (x + a + dx, y + b + dy), (x + dx, y + b + dy)], close=True, dxfattribs={"layer": "LOCALI"})
        if nome:
            m.add_text(nome, dxfattribs={"layer": "TESTI", "height": 0.2}).set_placement((x + dx + 0.5, y + dy + 0.5))
    if porte:
        doc.blocks.new("PORTA_90x210").add_line((0, 0), (0.9, 0))
        for x, y in porte:
            m.add_blockref("PORTA_90x210", (x + dx, y + dy), dxfattribs={"layer": "PORTE"})
    for x, y, a, b in muri:
        m.add_lwpolyline([(x + dx, y + dy), (x + a + dx, y + dy), (x + a + dx, y + b + dy), (x + dx, y + b + dy)], close=True, dxfattribs={"layer": "DEMOLIZIONI"})
    b_ = io.StringIO()
    doc.write(b_)
    return PL.leggi(b_.getvalue().encode())


BASE = [("Atrio", 0, 0, 5, 4), ("Studio", 5.1, 0, 4, 4), ("WC", 9.2, 0, 2, 4), ("WC", 11.3, 0, 2, 4), ("", 13.4, 0, 3, 4)]


class Dxf(unittest.TestCase):
    def _righe(self, l, r, lavori=("pavimenti",), pianta_id="p1", locali=None):
        return P.lavorazioni(l, r.chiavi, list(lavori), PL.Parametri(), locali or {}, {}, None, pianta_id)

    def _bozza(self, righe):
        return {"voci": [{**VOCE, "categoria": k, "misure": x.misure} for k, (x, _) in righe.items()]}

    def test_stesse_righe_di_prima(self):
        """Con l'origine le quantità sono identiche a quelle di planimetria.py, e le chiavi non si ripetono."""
        l = PL.leggi(disegna())
        r = P.riconosci(l)
        self.assertEqual(len(set(r.chiavi.values())), len(l.locali) + len(l.aperture) + len(l.elementi))
        for lavoro in PL.LAVORI:
            if not (q := PL.quantita(l, [lavoro], PL.Parametri(riquadrature=True))):
                continue
            atteso = q[0].misure
            x, righe = P.lavorazioni(l, r.chiavi, [lavoro], PL.Parametri(riquadrature=True), {}, {}, None, "p")[lavoro]
            self.assertEqual([{k: v for k, v in m.items() if k != "origine"} for m in x.misure], atteso)
            self.assertFalse(any("da" in m for m in atteso))
            chiavi = [a.origine["chiave"] for a in righe]
            self.assertEqual(len(set(chiavi)), len(chiavi), lavoro)

    def test_chiavi_stabili(self):
        a = P.riconosci(pianta(BASE, porte=[(4.0, 0.0), (6.0, 0.0)]))
        # ordine diverso, tutto spostato di 100 m, un locale rinominato, il senza nome che resta
        diversa = [BASE[4], BASE[3], BASE[1], ("Ingresso", *BASE[0][1:]), BASE[2]]
        l = pianta(diversa, 100, 50, porte=[(6.0, 0.0), (4.0, 0.0)])
        b = P.riconosci(l, a.elementi)
        self.assertEqual({x["chiave"]: x["centro"][0] for x in a.elementi}, {x["chiave"]: round(x["centro"][0] - 100, 3) for x in b.elementi})
        self.assertEqual((b.nuovi, b.tolti), ([], []))
        self.assertEqual([(c["nome"], c["nome_prima"], c["misure"]) for c in b.cambiati], [("Ingresso", "Atrio", [])])

    def test_titolo_del_piano_cambiato(self):
        a = P.riconosci(pianta(BASE))
        for x in a.elementi:
            x["piano"] = "PIANO TERRA"
        b = P.riconosci(pianta(BASE), a.elementi)
        self.assertEqual((b.nuovi, b.tolti, b.cambiati), ([], [], []))

    def test_aggiornamento(self):
        l = pianta(BASE)
        r = P.riconosci(l)
        righe = self._righe(l, r)
        d = self._bozza(righe)
        self.assertEqual(B.documento(d).totale(), Decimal("640.00"))
        gia = {k: {a.origine["chiave"] for a in x} for k, (_, x) in righe.items()}
        d["voci"][0]["misure"][1]["larghezza"] = "3,50"  # studio, corretto a mano
        l2 = pianta([("Deposito", 20, 0, 2, 2), ("Atrio", 0, 0, 5, 5), ("Studio", 5.1, 0, 4, 6), *BASE[2:4]])
        r2 = P.riconosci(l2, r.elementi)
        self.assertEqual(([x["nome"] for x in r2.nuovi], [x["chiave"] for x in r2.tolti]), (["Deposito"], ["|senza nome"]))
        c = P.aggiorna(d, {k: x for k, (_, x) in self._righe(l2, r2, pianta_id="p2").items()}, {"pavimenti"}, {"p1"}, gia)
        self.assertEqual({k: v for k, v in c.conteggi.items() if v}, {"cambiata": 1, "aggiunta": 1, "tolta": 1, "corretta": 1, "uguale": 2})
        self.assertEqual(c.voci[0]["quantita_dopo"], "59.00")  # 25 + 14 (a mano) + 8 + 8 + 4
        self.assertEqual({m["origine"]["pianta"] for m in c.dati["voci"][0]["misure"]}, {"p2"})
        firma = c.firma
        O.sostituisci_fonte(c.dati, O.DXF, "p2", "p3")
        self.assertEqual(O.fonti(c.dati, O.DXF), {"p3": 5})
        self.assertNotEqual(c.firma, firma)

    def test_lavoro_che_sparisce(self):
        l = pianta(BASE, muri=[(1, 1, 3, 0.1)])
        r = P.riconosci(l)
        d = self._bozza(self._righe(l, r, ("demolizione_tramezzi",)))
        l2 = pianta(BASE)
        r2 = P.riconosci(l2, r.elementi)
        c = P.aggiorna(d, {k: x for k, (_, x) in self._righe(l2, r2, ("demolizione_tramezzi",)).items()}, {"demolizione_tramezzi"}, {"p1"}, {})
        self.assertEqual((c.conteggi["tolta"], c.voci[0]["senza_misure"], c.voci[0]["quantita_dopo"]), (1, True, None))

    def test_correzioni_seguono_il_locale(self):
        l = pianta(BASE)
        r = P.riconosci(l)
        studio = next(x.id for x in l.locali if x.nome == "Studio")
        salvate = P.per_chiave({studio: {"escluso": True}, "L99": {"nome": "x"}}, r.chiavi)
        self.assertEqual(list(salvate), ["|studio"])
        l2 = pianta(list(reversed(BASE)))
        r2 = P.riconosci(l2, r.elementi)
        x, _ = self._righe(l2, r2, locali=salvate)["pavimenti"]
        self.assertEqual(sorted(m["descrizione"] for m in x.misure), ["Atrio", "Locale 1", "WC", "WC"])



if __name__ == "__main__":
    unittest.main()
