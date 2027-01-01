"""Dal giornale dei lavori a una segnalazione: la proposta e la stampa. python -m unittest common.tests.test_giornale_segnalazioni"""

import unittest
from datetime import date
from types import SimpleNamespace as N

from common.bim import giornale as G
from common.bim import giornale_segnalazioni as GS


def pagina(**k):
    base = {c: None for c in (*G.CAMPI, "motivo_rettifica", "rettifica_di", "chiuso_da", "chiuso_il", "impronta", "dl_verificato_il")}
    return N(**{**base, "id": "p", "progressivo": 3, "stato": "bozza", "contratto_id": 5, "sede_id": 7, "data": date(2026, 3, 2), **k})


class Proposta(unittest.TestCase):
    def test_lavorazione(self):
        p = pagina(lavorazioni=[{"testo": "Posa " + "molto " * 40 + "lunga\nseconda riga", "luogo": "Piano 2",
                                 "elementi": [{"guid": f"{i:022d}", "versione": "v1"} for i in range(25)]}])  # fmt: skip
        foto = [N(id="f", nome="a.jpg", tipo="image/jpeg"), N(id="d", nome="b.pdf", tipo="application/pdf")]
        r = GS.proposta(p, foto, "lavorazioni", 0)
        self.assertLessEqual(len(r["titolo"]), GS.MAX_TITOLO)
        self.assertTrue(r["titolo"].endswith("…"))
        self.assertIn("seconda riga\nDove: Piano 2", r["descrizione"])
        self.assertIn("e altri 5", r["descrizione"])
        self.assertIn("pagina n. 3 del 02/03/2026 (lavorazione)", r["descrizione"])
        self.assertEqual((r["contratto_id"], r["sede_id"], r["versioni"]), (5, 7, ["v1"]))
        self.assertEqual([(f["id"], f["scelta"]) for f in r["foto"]], [("f", True), ("d", False)])

    def test_testi_e_foto(self):
        p = pagina(annotazioni={"contestazioni": "Riserva a voce"}, disposizioni="  ")
        self.assertEqual(GS.proposta(p, [], "annotazioni.contestazioni")["titolo"], "Riserva a voce")
        r = GS.proposta(p, [N(id="f", nome="a.jpg", tipo="image/jpeg"), N(id="g", nome="b.jpg", tipo="image/jpeg")], "allegato", allegato_id="g")
        self.assertEqual(([f["id"] for f in r["foto"] if f["scelta"]], r["titolo"]), (["g"], "Foto del giornale del 02/03/2026"))
        for parte in ("disposizioni", "osservazioni", "annotazioni.nessuna", "annotazioni", "lavorazioni", "allegato", "id", ""):
            with self.assertRaises(GS.RigaNonTrovata, msg=parte):
                GS.proposta(p, [], parte, 0)

    def test_stampa(self):
        p = pagina(lavorazioni=[{"testo": "x"}], ruolo_compilatore="direttore_lavori")
        nate = {"p": [{"numero": 4, "stato": "Aperta", "parte_nome": "Lavorazione", "titolo": "T"}]}

        def titoli(x):
            return [t["titolo"] for t in G.sezioni([(p, [], None)], x)[0]["tabelle"]]

        self.assertEqual(titoli(None), titoli({}))
        in_piu = set(titoli(nate)) - set(titoli(None))
        self.assertEqual(len(in_piu), 1)
        self.assertIn("non fanno parte della pagina", in_piu.pop())


if __name__ == "__main__":
    unittest.main()
