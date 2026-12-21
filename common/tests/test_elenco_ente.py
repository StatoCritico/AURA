"""Elenco degli immobili dell'ente (21/12/2026): confronto con il Catasto di AURA e proposte di sede."""

import unittest

from common.patrimonio import elenco_ente as EE


class ElencoEnte(unittest.TestCase):
    def test_numeri_e_indirizzi(self):
        self.assertEqual((EE.num(" 0012 "), EE.num("a"), EE.num(None), EE.num("0")), ("12", "A", "", "0"))
        self.assertEqual(EE.somiglianza("VIALE VINCENZO RANDI n. 5", "Viale Vincenzo Randi, 5"), 1.0)
        self.assertLess(EE.somiglianza("Via Roma 1", "Via Garibaldi 1"), EE.SOGLIA_INDIRIZZO)
        self.assertEqual(EE.indirizzo_riga({"Foglio": "1", "Ubicazione": "VIA ROMA 1"}), "VIA ROMA 1")

    def test_confronto(self):
        unita = [EE.UnitaAura(1, 10, "H199", None, "120", "1450", "1"), EE.UnitaAura(2, 20, "B188", None, "30", "210", None),
                 EE.UnitaAura(3, 10, "H199", "A", "5", "5", "1")]  # fmt: skip
        luoghi = [EE.Luogo(30, "H199", "Via Port'Aurea, 57", "1RAU"), EE.Luogo(31, "D704", "Via Port'Aurea, 57", "Altro")]
        sedi = {10: "1RAV", 20: "2FBR", 30: "1RAU"}
        el = [
            {"catasto": "F", "belfiore": "H199", "foglio": "0120", "particella": "1450", "subalterno": "001"},
            {"catasto": "T", "belfiore": "B188", "foglio": "30", "particella": "210", "subalterno": None},
            {"catasto": "F", "belfiore": "H199", "sezione": "B", "foglio": "5", "particella": "5", "subalterno": "1"},
            {"catasto": "F", "belfiore": "H199", "foglio": "1", "particella": "2", "subalterno": "3",
             "dati": {"Indirizzo": "VIA PORT'AUREA 57"}},
        ]  # fmt: skip
        c = EE.confronta(el, unita, luoghi, sedi)
        self.assertEqual([x["catasto_id"] for x in c.abbinati], [1, 2])
        # sezione diversa: non abbinata; stessa particella → proposta della sede 10
        self.assertEqual(c.da_abbinare[0]["proposta"]["sede_id"], 10)
        # indirizzo: solo i luoghi dello stesso comune
        self.assertEqual(c.da_abbinare[1]["proposta"]["sede_id"], 30)
        self.assertEqual([x["catasto_id"] for x in c.solo_aura], [3])
        self.assertEqual(c.riepilogo(), {"abbinati": 2, "da_abbinare": 2, "con_proposta": 2, "solo_aura": 1,
                                         "differenze": 0})
        self.assertIn("solo in AURA", EE.csv_confronto(c))

    def test_differenze_e_unione_con_le_visure(self):
        unita = [EE.UnitaAura(1, 10, "H199", None, "120", "1450", "1", categoria="B/2", superficie=5000),
                 EE.UnitaAura(2, 10, "H199", None, "120", "1450", "2", categoria="C/1", superficie=None)]  # fmt: skip
        portale = [{"chiave": "F-H199--120-1450-1", "catasto": "F", "belfiore": "H199", "foglio": "120", "particella": "1450",
                    "subalterno": "1", "dati": {"Ubicazione": "VIA ROMA 1"}, "soggetti": ["ENTE A"]},
                   {"chiave": "F-H199--120-1450-2", "catasto": "F", "belfiore": "H199", "foglio": "120", "particella": "1450",
                    "subalterno": "2"}]  # fmt: skip
        visure = [{"chiave": "F-H199--120-1450-1", "dati": {"categoria": "B/2", "superficie_catastale": 5079}, "soggetti": ["ENTE B"]},
                  {"chiave": "F-H199--120-1450-2", "dati": {"categoria": "C/1", "superficie_catastale": 28}},
                  {"chiave": "F-H199--7-7-1", "catasto": "F", "belfiore": "H199", "foglio": "7", "particella": "7",
                   "subalterno": "1", "dati": {}}]  # fmt: skip
        el = EE.unisci_elenchi(portale, visure)
        self.assertEqual(len(el), 3)
        self.assertEqual(el[0]["soggetti"], ["ENTE A", "ENTE B"])
        self.assertEqual(el[0]["dati"]["Ubicazione"], "VIA ROMA 1")
        self.assertEqual(el[2]["fonte"], "visura per soggetto")
        c = EE.confronta(el, unita, [], {10: "1RAV"})
        self.assertEqual([(d["catasto_id"], d["campo"], d["aura"], d["agenzia"]) for d in c.differenze],
                         [(1, "superficie_catastale", 5000, 5079), (2, "superficie_catastale", None, 28)])
        self.assertIn("differenza;F", EE.csv_confronto(c))

    def test_unione_sezione_zeri_e_graffati(self):
        """21/12/2026 sera, dall'elenco vero: il portale non dà la sezione dei terreni (la visura sì, «A»), gli zeri
        iniziali possono differire, e per un'unità graffata il portale mostra un'altra particella."""
        def el(cat, bf, sez, fg, part, sub, **altro):
            e = {"catasto": cat, "belfiore": bf, "sezione": sez, "foglio": fg, "particella": part, "subalterno": sub,
                 "comune": "COMUNE DI PROVA", **altro}  # fmt: skip
            e["chiave"] = EE.chiave_unita(e)
            return e

        portale = [el("T", "Z001", None, "78", "105", None), el("F", "Z001", None, "06", "2324", "4"),
                   el("F", "Z002", None, "10", "20", "1"), el("F", "Z001", None, "9", "9", "9")]  # fmt: skip
        visure = [el("T", "Z001", "A", "78", "105", None, dati={"qualita": "SEMINATIVO"}),
                  el("F", "Z001", None, "6", "884", "9", graffati=[{"sezione": None, "foglio": "6", "particella": "2324",
                                                                    "subalterno": "4"}], dati={"categoria": "B/2"}),
                  el("F", "Z002", None, "10", "020", "01", dati={"categoria": "A/10"}),
                  el("F", "Z003", None, "1", "1", "1", dati={"categoria": "C/2"})]  # fmt: skip
        u = EE.unisci_elenchi(portale, visure)
        self.assertEqual(len(u), 5)  # 4 del portale, 3 unite, 1 solo nella visura
        per = {e["chiave"]: e for e in u}
        self.assertEqual(per["T-Z001-A-78-105-"]["dati"], {"qualita": "SEMINATIVO"})
        self.assertEqual(per["F-Z001--06-2324-4"]["dati"], {"categoria": "B/2"})
        self.assertEqual(len(per["F-Z001--06-2324-4"]["graffati"]), 1)
        self.assertEqual(per["F-Z002--10-20-1"]["dati"], {"categoria": "A/10"})
        self.assertNotIn("dati", per["F-Z001--9-9-9"])
        self.assertEqual(per["F-Z003--1-1-1"]["fonte"], "visura per soggetto")


if __name__ == "__main__":
    unittest.main()
