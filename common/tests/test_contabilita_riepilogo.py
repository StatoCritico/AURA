"""Fatture classificate nelle voci del quadro e limiti di lavori e somme a disposizione.  python -m unittest common.tests.test_contabilita_riepilogo

Quadro: lavori 95.000 + sicurezza 5.000 = 100.000; somme a disposizione B5 5.000, B6 2.000, B8 12.000 = 19.000,
più 10.000 di economie da ribasso: limite 29.000.
"""

from __future__ import annotations

import unittest
from decimal import Decimal as D

from common.contabilita import quadro as Q
from common.contabilita import riepilogo as R
from common.tests.test_contabilita_quadro import quadro, quota, voce


def contratto(id_, importo, titolo="Incarico", **altro):
    return {"id": id_, "codice": f"26I0{id_}", "titolo": titolo, "operatore": "Studio Esempio", "importo": D(importo), **altro}


def caso(quote=(), collegati=()) -> Q.Situazione:
    eco = {**voce("ECO", 10000), "sezione": "B"}
    voci = [voce("A1", 95000, True), voce("A2", 5000, True), voce("B5", 5000), voce("B6", 2000), voce("B8", 12000), voce("B14", None), eco]
    return Q.Situazione(contratto={"id": 1, "codice": "26L01", "importo": D(100000), "natura": "lavori", "accordo_quadro": False},
                        quadri=[quadro("affidamento", voci)], quote=list(quote), collegati=list(collegati))  # fmt: skip


def esiti(r) -> dict[str, str]:
    return {v["codice"]: v["esito"] for v in r["verifiche"]}


class Riepilogo(unittest.TestCase):
    def test_voce_del_ruolo(self):
        for ruolo, atteso in (("Direttore dei lavori", "B8"), ("CSE", "B8"), ("Progettista strutturale", "B8"), ("Collaudatore statico", "B14"), ("Archeologo", "B15"),
                              ("Verificatore del progetto", "B9"), ("Verifica del progetto esecutivo", "B9"), ("Supporto al RUP", "B9"), ("Geologo", "B2"),
                              ("Prove di laboratorio", "B13"), ("Fornitura di sedie", None)):  # fmt: skip
            self.assertEqual(R.voce_del_ruolo(ruolo), atteso, ruolo)
        self.assertEqual(R.voce_del_ruolo("Altro", "Collaudo tecnico-amministrativo"), "B14")

    def test_classifica(self):
        dl = {**R.collegato(contratto(2, 10000), ruoli=["DL"]), "quote": [quota("P1", 4000, contratto_id=2)]}
        meta = {**R.collegato(contratto(3, 4000), ruoli=["CSE"], serviti=2, scelta={"voce": None, "percentuale": D(50), "escluso": False}), "quote": [quota("P2", 1000)]}
        r = R.riepilogo(caso([quota("F1", 40000), quota("F2", 1500, causale="Revisione dei prezzi SAL 1"), quota("F3", 500, voce_quadro="B5"),
                              quota("F4", 9000, stato="rifiutata"), quota("N1", 1000, segno=-1, tipo="TD04")], [dl, meta]))  # fmt: skip
        self.assertEqual({x["numero"]: (x["voce"], x["gruppo"], x["origine"], x["importo"], x["conta"]) for x in r["fatture"]}, {
            "F1": ("A1", "lavori", "contratto", D(40000), True), "F2": ("B6", "somme", "testo", D(1500), True), "F3": ("B5", "somme", "scelta", D(500), True),
            "F4": ("A1", "lavori", "contratto", D(9000), False), "N1": ("A1", "lavori", "contratto", D(-1000), True),
            "P1": ("B8", "somme", "incarico", D(4000), True), "P2": ("B8", "somme", "incarico", D(500), True)})  # fmt: skip
        lavori, somme = r["gruppi"]
        self.assertEqual((lavori["importo"], lavori["fatturato"], lavori["residuo"], lavori["percentuale"], lavori["esito"]), (D(100000), D(39000), D(61000), D(39), "ok"))
        self.assertEqual((somme["importo"], somme["impegnato"], somme["fatturato"], somme["residuo"]), (D(29000), D(12000), D(6500), D(22500)))
        self.assertEqual((r["economie"], r["semaforo"]), (D(10000), "ok"))

    def test_limiti_distinti(self):
        # i lavori sforano, le somme no: non si compensano fra loro
        r = R.riepilogo(caso([quota("F1", 101000)]))
        self.assertEqual((esiti(r)["lavori"], esiti(r)["somme"]), ("errore", "ok"))
        self.assertEqual(next(v["differenza"] for v in r["verifiche"] if v["codice"] == "lavori"), D(1000))
        # una voce oltre il suo importo con il totale capiente: si spostano le somme
        r = R.riepilogo(caso([quota("F2", 6000, voce_quadro="B5")]))
        self.assertEqual((esiti(r)["somme"], esiti(r)["voce"]), ("ok", "attenzione"))
        # le economie da ribasso allargano il limite delle somme a disposizione: 19.000 + 10.000
        r = R.riepilogo(caso([quota("F2", 20000, voce_quadro="B5")]))
        self.assertEqual((esiti(r)["somme"], esiti(r)["voce"]), ("ok", "attenzione"))
        self.assertIn("di economie da ribasso", next(v["spiegazione"] for v in r["verifiche"] if v["codice"] == "somme"))
        r = R.riepilogo(caso([quota("F2", 29500, voce_quadro="B5")]))
        self.assertEqual((esiti(r)["lavori"], esiti(r)["somme"], esiti(r)["voce"]), ("ok", "errore", "errore"))

    def test_solo_economie(self):
        s = caso([quota("F2", 500, voce_quadro="B5")])
        for v in s.quadri[0]["voci"]:
            if v["codice"].startswith("B"):
                v["importo"] = None
        r = R.riepilogo(s)
        self.assertEqual((r["gruppi"][1]["importo"], esiti(r)["somme"]), (None, "non_verificabile"))

    def test_incarichi(self):
        piu = {**R.collegato(contratto(2, 10000), ruoli=["DL"], serviti=3), "quote": [quota("P1", 4000)]}
        r = R.riepilogo(caso([], [piu]))
        self.assertEqual((r["gruppi"][1]["fatturato"], esiti(r)["incarichi"]), (D(0), "attenzione"))
        r = R.riepilogo(caso([], [R.collegato(contratto(2, 35000), ruoli=["DL"])]))
        self.assertEqual((esiti(r)["voce"], esiti(r)["impegnato"]), ("attenzione", "errore"))
        r = R.riepilogo(caso([], [{**R.collegato(contratto(2, 100), ruoli=["Collaudatore"]), "quote": [quota("P1", 100)]}]))
        self.assertIn("non ha un importo", next(v["spiegazione"] for v in r["verifiche"] if v["codice"] == "voce"))
        r = R.riepilogo(caso([], [{**R.collegato(contratto(2, 100, "Fornitura")), "quote": [quota("P1", 100)]}]))
        self.assertEqual(next(v["titolo"] for v in r["verifiche"] if v["codice"] == "voce"), "Fatture senza una voce")
        escluso = R.collegato(contratto(2, 100), ruoli=["DL"], scelta={"voce": None, "percentuale": 100, "escluso": True})
        self.assertFalse(escluso["conta"])

    def test_senza_quadro_e_accordo(self):
        s = caso([quota("F1", 100500)])
        s.quadri = []
        r = R.riepilogo(s)
        self.assertEqual((esiti(r)["quadro"], esiti(r)["lavori"], r["gruppi"][0]["importo"]), ("non_verificabile", "errore", D(100000)))
        applicativo = {**R.collegato(contratto(5, 30000), applicativo=True), "quote": [quota("C1", 7000), quota("C2", 300, voce_quadro="B5")]}
        r = R.riepilogo(caso([], [applicativo]))
        self.assertEqual([g["fatturato"] for g in r["gruppi"]], [D(7000), D(300)])

    def test_dettaglio_e_importi_a_mano(self):
        s = caso()
        s.varianti_a_mano = D(20000)
        self.assertEqual(Q.varianti(s), (D(100000), D(120000), D(20000)))
        self.assertEqual(Q.avanzamento(s)["fonti"]["varianti"], "scritte a mano nel Riepilogo")


if __name__ == "__main__":
    unittest.main()
