"""Gestione informativa: regola sull'obbligo, capitolato, livelli, confronto delle offerte, differenze del piano, consegne.
    python -m unittest common.tests.test_bim_informativa"""

from __future__ import annotations

import io
import re
import unittest
import zipfile
from datetime import date
from decimal import Decimal as D

from lxml import etree

from common.bim import informativa as N
from common.bim.ontologia import Classe, Ontologia, Proprieta

OGGI = date(2026, 6, 1)


def caso(**k) -> N.Caso:
    base = {"tipo_intervento": "nuova", "importo_lavori": D(3_000_000), "data_avvio": OGGI, "bene_culturale": False, "gia_digitale": False, "docfap_2024": False}
    return N.Caso(**{**base, **k})


class Obbligo(unittest.TestCase):
    def _esito(self, atteso: str, **k) -> dict:
        r = N.obbligo(caso(**k))
        self.assertEqual(r["esito"], atteso, r)
        self.assertTrue(r["motivo"].endswith(".") and r["riferimento"].startswith("D.Lgs. 36/2023"), r)
        return r

    def test_soglia(self):
        self._esito(N.SI, importo_lavori=D("2000000.01"))
        self._esito(N.NO, importo_lavori=D(2_000_000))  # «superiore a»
        self._esito(N.SI, tipo_intervento="esistente")
        self.assertIsNotNone(self._esito(N.NO, importo_lavori=D(0))["facolta"])

    def test_beni_culturali_con_la_soglia_del_periodo(self):
        for giorno, soglia in ((date(2025, 12, 31), 5_538_000), (date(2026, 1, 1), 5_404_000)):
            self._esito(N.NO, bene_culturale=True, data_avvio=giorno, importo_lavori=D(soglia))
            r = self._esito(N.SI, bene_culturale=True, data_avvio=giorno, importo_lavori=D(soglia) + 1)
            self.assertIn("Reg. delegato", r["motivo"])
        # una soglia che AURA non conosce non si indovina
        r = self._esito(N.NON_VERIFICABILE, bene_culturale=True, data_avvio=date(2028, 1, 1))
        self.assertIn("01/01/2028", r["motivo"])
        self._esito(N.SI, data_avvio=date(2028, 1, 1))  # per gli altri la soglia è nel codice

    def test_manutenzione(self):
        self._esito(N.NO, tipo_intervento="manutenzione", importo_lavori=D(9_000_000))
        self.assertIn("non è esclusa", self._esito(N.SI, tipo_intervento="manutenzione", gia_digitale=True)["motivo"])
        self._esito(N.NO, tipo_intervento="manutenzione", gia_digitale=True, importo_lavori=D(500_000))
        self.assertEqual(self._esito(N.NON_VERIFICABILE, tipo_intervento="manutenzione", gia_digitale=None)["mancano"], ["gia_digitale"])

    def test_decorrenza_e_deroga(self):
        self.assertIn("560/2017", self._esito(N.NON_VERIFICABILE, data_avvio=date(2024, 12, 31))["motivo"])
        self._esito(N.SI, data_avvio=date(2025, 1, 1))
        self.assertIn("225-bis", self._esito(N.NO, docfap_2024=True, importo_lavori=D(5_538_001))["riferimento"])
        # la deroga si misura con la soglia di allora, non con quella di oggi
        self._esito(N.NON_VERIFICABILE, docfap_2024=True, importo_lavori=D(5_450_000))
        self._esito(N.NO, docfap_2024=True, importo_lavori=D(1_000_000))

    def test_dati_mancanti(self):
        vuoto = N.obbligo(N.Caso())
        self.assertEqual((vuoto["esito"], set(vuoto["mancano"])), (N.NON_VERIFICABILE, set(N.NOMI)))
        for campo in ("tipo_intervento", "importo_lavori", "data_avvio", "bene_culturale", "docfap_2024"):
            self.assertEqual(self._esito(N.NON_VERIFICABILE, **{campo: None})["mancano"], [campo])
        # un dato che non può cambiare la risposta non la blocca
        self._esito(N.SI, gia_digitale=None)
        r = self._esito(N.NO, importo_lavori=D(100), bene_culturale=None, gia_digitale=None, docfap_2024=None)
        self.assertIn("100 euro", r["motivo"])
        self._esito(N.NO, tipo_intervento="senza_lavori", importo_lavori=None, data_avvio=None)
        r = self._esito(N.NO, tipo_intervento="manutenzione", importo_lavori=D(100), gia_digitale=None)
        self.assertNotIn("non è stata eseguita", r["motivo"])  # non si dà per certo un dato che manca


def ontologia() -> Ontologia:
    return Ontologia({
        "IMP": Classe("IMP", "Impianti", proprieta=[Proprieta("Ente", "Codice", obbligatoria=True), Proprieta("Ente", "Note")]),
        "UTA": Classe("UTA", "Unità di trattamento aria", padre="IMP", classe_ifc="IfcUnitaryEquipment", tipo_predefinito="AIRHANDLER",
                      proprieta=[Proprieta("Ente", "Portata", "numero", "m3/h", True)]),
    })  # fmt: skip


class Capitolato(unittest.TestCase):
    def test_modello(self):
        s = N.sezioni_iniziali(oggetto="Nuovo {ente} poliambulatorio", ente="Azienda USL di Esempio", cup=None)
        self.assertEqual(N.norma_sezioni(s), s)
        testo = "\n".join(x["testo"] for x in s)
        self.assertIn("«Nuovo {ente} poliambulatorio»", testo)  # un segnaposto scritto dall'utente resta com'è
        self.assertIn("[da completare: CUP]", testo)
        self.assertNotRegex(testo, r"\{(oggetto|cup)\}")
        for x in s:
            self.assertTrue(x["riferimento"] and x["testo"], x["codice"])
        mancano = N.da_completare(s, [{}])
        self.assertEqual(len(N.da_completare(s, [])), len(mancano) + 1)  # anche la tabella dei livelli
        self.assertEqual(len(mancano), testo.lower().count("[da completare"))
        # contenuti minimi dell'allegato I.9: livelli, produzione e consegna, ambiente dei dati, interoperabilità
        self.assertLessEqual({"livelli", "flussi", "consegne", "acdat", "proprieta", "formati", "ruoli", "usi", "interferenze"}, {x["codice"] for x in s})

    def test_sezioni_non_valide(self):
        for sbagliate, parola in (([], "almeno"), ([{"titolo": " "}], "titolo"), ([{"codice": "a", "titolo": "A"}] * 2, "due volte")):
            with self.assertRaisesRegex(N.InformativaNonValida, parola):
                N.norma_sezioni(sbagliate)
        self.assertRegex(N.norma_sezioni([{"titolo": "Nuova"}])[0]["codice"], r"^s[0-9a-f]{10}$")

    def test_livelli(self):
        righe, conti = N.livelli_da_ontologia(ontologia())
        self.assertEqual(conti, {"aggiunte": 2, "non_piu_in_ontologia": 0})
        uta = next(r for r in righe if r["codice"] == "UTA")
        self.assertEqual((uta["classe_ifc"], uta["as_built"]), ("IfcUnitaryEquipment.AIRHANDLER", "costruito"))
        self.assertEqual(uta["informazioni"], "Portata (Ente, m3/h); Codice (Ente)")  # le proprie prima delle ereditate, solo le obbligatorie
        self.assertEqual(N.norma_livelli(righe), righe)
        # una riga cambiata a mano resta; si aggiungono solo le classi nuove
        righe[0]["pfte"] = "nessuno"
        dopo, conti = N.livelli_da_ontologia(ontologia(), [righe[0], {**uta, "codice": "VECCHIA"}])
        self.assertEqual((dopo[0]["pfte"], len(dopo), conti), ("nessuno", 3, {"aggiunte": 1, "non_piu_in_ontologia": 1}))
        for sbagliata, parola in (({**uta, "pfte": "LOD300"}, "non previsto"), ({**uta, "classe": ""}, "nome della classe"), ({**uta, "informazioni_da": "x"}, "fase")):
            with self.assertRaisesRegex(N.InformativaNonValida, parola):
                N.norma_livelli([sbagliata])
        titoli, celle = N.tabella_livelli(righe)
        self.assertTrue(all(len(c) == len(titoli) for c in celle))
        self.assertIn("Di dettaglio", celle[1])

    def test_word(self):
        sezioni = N.sezioni_iniziali(oggetto="Lavori <A> & B", ente="Azienda USL di Esempio", cup="E11B26000000001")
        ids = {"titolo": "Requisiti", "nome_file": "r.ids", "specifiche": 1, "sha256": "ab" * 32, "elenco": ["Muri & porte"]}
        for stato in (N.BOZZA, N.APPROVATO):
            dati = N.word(titolo="Capitolato informativo", ente="Azienda USL di Esempio", numero=2, stato=stato, giorno=OGGI, sezioni=sezioni,
                          livelli=N.livelli_da_ontologia(ontologia())[0], ids=ids)  # fmt: skip
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                self.assertIsNone(z.testzip())
                for nome in z.namelist():
                    if nome.endswith((".xml", ".rels")):
                        etree.fromstring(z.read(nome))
                xml = z.read("word/document.xml").decode()
            testo = re.sub(r"<[^>]+>", "", xml)
            self.assertEqual("documento non approvato" in testo, stato == N.BOZZA)
            for atteso in ("Lavori &lt;A&gt; &amp; B", "Unità di trattamento aria", "Muri &amp; porte", "Allegato B", "1. Oggetto e documenti di riferimento"):
                self.assertIn(atteso, testo)
            self.assertIn('w:val="yellow"', xml)  # le parti da completare si vedono
        N.word(titolo="C", ente="E", numero=1, stato=N.BOZZA, giorno=OGGI, sezioni=sezioni, livelli=[], ids=None)


class OffertePianoConsegne(unittest.TestCase):
    SEZIONI = [{"codice": "a", "titolo": "A", "testo": "chiede", "risposta": True}, {"codice": "b", "titolo": "B", "testo": "", "risposta": False}]

    def test_confronto(self):
        r = N.confronto(self.SEZIONI, [{"id": "1", "risposte": {"a": " Sì "}}, {"id": "2", "risposte": {"vecchia": "resta", "a": ""}}])
        self.assertEqual([(x["sezione"], x["chiesta"], x["risposte"]) for x in r],
                         [("a", True, {"1": "Sì", "2": None}), ("vecchia", False, {"1": None, "2": "resta"})])  # fmt: skip
        self.assertFalse([k for x in r for k in x if "punt" in k])

    def test_differenze(self):
        d = N.norma_differenze({"a": {"capitolato": "uguale", "offerta": "diverso", "nota": "altro formato"}}, self.SEZIONI)
        self.assertEqual(N.conta_differenze(d, self.SEZIONI, True), {"da_vedere": 1, "diverse": 1})
        self.assertEqual(N.conta_differenze({"b": {"capitolato": "uguale"}}, self.SEZIONI, True), {"da_vedere": 1, "diverse": 0})  # B non si chiede nell'offerta
        for x, parola in (({"a": {"capitolato": "manca"}}, "nota"), ({"z": {}}, "ricaricare"), ({"a": {"offerta": "boh"}}, "Differenza")):
            with self.assertRaisesRegex(N.InformativaNonValida, parola):
                N.norma_differenze(x, self.SEZIONI)

    def _consegne(self, righe, versioni, oggi=OGGI):
        r = N.consegne([{"id": str(i), "modello_id": "m", "versione_id": None, **x} for i, x in enumerate(righe)], versioni, oggi)
        return [(r[str(i)]["stato"], (r[str(i)]["versione"] or {}).get("numero"), r[str(i)]["giorni"]) for i in range(len(righe))]

    def test_consegne(self):
        v = lambda n, m, g: {"id": f"v{n}", "numero": n, "data": date(2026, m, g)}  # noqa: E731
        s = lambda m, g, **k: {"scadenza": date(2026, m, g), **k}  # noqa: E731
        self.assertEqual(self._consegne([s(3, 1), s(4, 1), s(6, 30)], {"m": [v(1, 2, 1), v(2, 3, 1), v(3, 4, 11)]}),
                         [("consegnata", 2, 0), ("in_ritardo", 3, 10), ("in_attesa", None, 29)])  # fmt: skip
        self.assertEqual(self._consegne([s(5, 31), s(6, 1)], {"m": []}), [("mancante", None, 1), ("in_attesa", None, 0)])
        # una versione non vale per due consegne; quella scelta a mano resta alla sua
        self.assertEqual(self._consegne([s(3, 1), s(4, 1)], {"m": [v(1, 2, 1)]}), [("consegnata", 1, 0), ("mancante", None, 61)])
        self.assertEqual(self._consegne([s(3, 1), s(4, 1, versione_id="v1")], {"m": [v(1, 2, 1)]}), [("mancante", None, 92), ("consegnata", 1, 0)])
        # a pari scadenza vale l'ordine in cui sono scritte, non quello degli id
        uguali = N.consegne([{"id": i, "scadenza": date(2026, 3, 1), "modello_id": "m", "versione_id": None} for i in ("z", "a")], {"m": [v(1, 2, 1)]}, OGGI)
        self.assertEqual([uguali[i]["stato"] for i in ("z", "a")], ["consegnata", "mancante"])
        self.assertEqual(self._consegne([s(3, 1, modello_id=None), s(3, 1, modello_id="tolto")], {}), [("non_verificabile", None, None)] * 2)


if __name__ == "__main__":
    unittest.main()
