"""Computo dal modello IFC: quantità, unità, coperture e aggiornamento con le righe corrette a mano protette.

    python -m unittest common.tests.test_contabilita_origini
"""

from __future__ import annotations

import unittest
from copy import deepcopy

from common.contabilita import computo_ifc as I
from common.contabilita import computo_origini as O
from common.contabilita.bozze_copia import copia

UNITA = {k: {"nome": "METRE", "fattore_si": 1} for k in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT", "MASSUNIT")}
TESTATA = {"unita": UNITA, "piani": [{"id": 1, "nome": "Piano terra"}, {"id": 2, "nome": "Piano primo"}]}
VOCE = {"voce_id": 5, "codice": "A05.001", "descrizione": "Muratura", "um": "mq", "prezzo": "10.00"}


def el(n, classe="IFCWALL", piano=1, **altro):
    return {"id": n, "guid": f"g{n}", "classe": classe, "nome": f"Muro {n}", "tipo": "M30", "piano": piano, "materiali": [], "pset": {}, "quantita": {}, **altro}


def modello(*elementi, testata=TESTATA):
    return [(testata, e) for e in elementi]


def regola(id_="r1", raggruppa="elemento", campo="NetSideArea", classe="IFCWALL", **misura):
    return I.Regola(id_, f"Regola {id_}", [{"campo": "classe", "op": "=", "valore": classe}], {"campo": campo, **misura}, raggruppa=raggruppa)


MURI = modello(el(1, quantita={"NetSideArea": 12.5}), el(2, quantita={"NetSideArea": 7.25}, piano=2), el(3), el(4, "IFCSLAB", quantita={"NetArea": 30}))


class Ifc(unittest.TestCase):
    def test_grandezza_dal_nome(self):
        self.assertEqual(I.grandezza_campo("NetSideArea"), (I.AREA, True))
        self.assertEqual(I.grandezza_campo("Qto_WallBaseQuantities.GrossVolume"), (I.VOLUME, True))
        self.assertEqual(I.grandezza_campo("Superficie netta"), (I.AREA, False))
        self.assertEqual(I.grandezza_campo("Pippo"), (None, False))

    def test_anteprima_elenca_chi_non_ha_la_quantita(self):
        l = I.leggi([regola()], MURI)
        a = I.anteprima(l, {"r1": VOCE}, "v1")
        r = a["regole"][0]
        self.assertEqual((r["blocco"], r["elementi"], r["righe"], r["quantita"], r["importo"], a["totale"]), (None, 2, 2, "19.75", "197.50", "197.50"))
        self.assertEqual([(x["guid"], x["motivo"]) for x in r["senza_quantita"]], [("g3", "manca la quantità «NetSideArea»")])
        copertura = {c["classe"]: (c["totale"], c["presi"], c["liberi"], c["guid"]) for c in a["copertura"]}
        self.assertEqual(copertura, {"IfcWall": (3, 3, 0, []), "IfcSlab": (1, 0, 1, ["g4"])})
        self.assertEqual(a["liberi"], 1)

    def test_quantita_non_usabili(self):
        casi = modello(el(1, quantita={"NetSideArea": 0}), el(2, quantita={"NetSideArea": -3}), el(3, quantita={"NetSideArea": 5, "Altro.NetSideArea": 6}),
                       el(4, quantita={"NetSideArea": 5, "Altro.NetSideArea": 5}), {**el(5, quantita={"NetSideArea": 5}), "guid": None},
                       {**el(6, quantita={"NetSideArea": 9}), "guid": "g4"}, el(7, quantita={"NetSideArea": float("nan")}))  # fmt: skip
        x = I.leggi([regola()], casi).esiti["r1"]
        self.assertEqual([p.guid for p in x.presi], ["g4"])
        self.assertEqual(len(x.senza), 6)

    def test_unita_incompatibile_blocca(self):
        def blocco(um, **m):
            return I.anteprima(I.leggi([regola(**m)], MURI), {"r1": {**VOCE, "um": um}}, "v")["regole"][0]["blocco"]

        self.assertIsNone(blocco("m²"))
        self.assertIn("la regola dà superficie", blocco("m³"))
        self.assertIsNone(blocco("mc", fattore="0,30", fattore_um="m"))
        self.assertIn("a mano", blocco("a corpo"))
        self.assertIn("a mano", blocco("mq/cm"))
        self.assertIn("non si applica", blocco("kg", fattore="2", fattore_um="kg/m³"))
        self.assertIn("nello standard IFC è superficie", blocco("m³", grandezza="volume"))
        self.assertIn("indica se è", blocco("m²", campo="Pippo"))
        self.assertIn("Scrivi il valore", blocco("m³", fattore_um="m"))
        self.assertIn("maggiore di zero", blocco("m²", fattore="0"))
        self.assertIn("non è nel prezzario", I.anteprima(I.leggi([regola()], MURI), {"r1": None}, "v")["regole"][0]["blocco"])
        senza_filtri = regola()
        senza_filtri.filtri = []
        self.assertIn("almeno un filtro", I.leggi([senza_filtri], MURI).esiti["r1"].errore)

    def test_espressioni(self):
        def quantita(um, r):
            return I.anteprima(I.leggi([r], MURI), {"r1": {**VOCE, "um": um}}, "v")["regole"][0]["quantita"]

        self.assertEqual(quantita("m³", regola(fattore="0,30", fattore_um="m")), "5.93")  # 3,75 + 2,175 → 2,18
        self.assertEqual(quantita("t", regola(fattore="100", fattore_um="kg/m²", raggruppa="tipo")), "1.98")  # 19,75 × 100 kg = 1975 kg
        self.assertEqual(quantita("m²", regola(percentuale="10", raggruppa="tipo")), "1.98")
        self.assertEqual(quantita("cad", regola(tipo="conteggio")), "3.00")
        self.assertEqual(quantita("kg", regola(tipo="conteggio", raggruppa="piano", fattore="2,5", fattore_um="kg/cad")), "7.50")
        self.assertEqual(quantita("m²", regola(detrazione=True)), "-19.75")

    def test_piccole_quantita(self):
        piccoli = modello(*(el(n, quantita={"NetVolume": 0.0012}) for n in range(10)))
        r = I.anteprima(I.leggi([regola(campo="NetVolume")], piccoli), {"r1": {**VOCE, "um": "m³"}}, "v")["regole"][0]
        self.assertIn("10 righe si arrotondano a 0,00", " ".join(r["avvisi"]))
        r = I.anteprima(I.leggi([regola(campo="NetVolume", raggruppa="tipo")], piccoli), {"r1": {**VOCE, "um": "m³"}}, "v")["regole"][0]
        self.assertEqual((r["quantita"], r["avvisi"]), ("0.01", []))

    def test_avvisi_unita_e_geometria(self):
        l = I.leggi([regola(campo="NetVolume")], modello(el(1, quantita={"NetVolume": 3000}, geometria={"volume": 3.0, "area": 20}), testata={"piani": []}))
        self.assertEqual(len(l.esiti["r1"].sospetti), 1)
        self.assertIn("non dichiara l'unità", " ".join(l.esiti["r1"].conto.avvisi))

    def test_due_regole_stessa_voce(self):
        a = I.anteprima(I.leggi([regola("a"), regola("b", campo="GrossSideArea"), regola("c")], modello(el(1, quantita={"NetSideArea": 2, "GrossSideArea": 3}))),
                        {"a": VOCE, "b": VOCE, "c": {**VOCE, "voce_id": 6, "codice": "X"}}, "v")  # fmt: skip
        self.assertEqual([(d["guid"], d["regole"], d["voce"]) for d in a["doppi"]], [("g1", ["Regola a", "Regola b"], "A05.001")])
        a = I.anteprima(I.leggi([regola("a"), regola("b", detrazione=True)], MURI), {"a": VOCE, "b": VOCE}, "v")
        self.assertEqual(a["n_doppi"], 0)  # una detrazione sugli stessi elementi è voluta

    def _bozza(self, **r):
        return I.applica({"voci": []}, I.leggi([regola(**r)], MURI), {"r1": VOCE}, "v1", "m1", {"v1", "v2"})

    def test_applica(self):
        d = self._bozza()
        v = d["voci"][0]
        self.assertEqual([m["origine"]["guid"] for m in v["misure"]], ["g1", "g2"])
        self.assertTrue(v["da_verificare"])  # un muro non ha la quantità
        self.assertIn("1 elementi", v["motivo"])
        with self.assertRaisesRegex(I.RegolaNonValida, "già nel computo"):
            I.applica(d, I.leggi([regola()], MURI), {"r1": VOCE}, "v2", "m1", {"v1", "v2"})
        altro = I.applica(d, I.leggi([regola()], MURI), {"r1": VOCE}, "w1", "m2", {"w1"})  # un altro modello, stessa voce
        self.assertEqual((len(altro["voci"]), len(altro["voci"][0]["misure"]), len(altro["origini"])), (1, 4, 2))
        con_quantita = {"voci": [{**VOCE, "categoria": None, "quantita": "3", "misure": []}]}  # una quantità scritta a mano non si perde
        self.assertEqual(len(I.applica(con_quantita, I.leggi([regola()], MURI), {"r1": VOCE}, "v1", "m1", {"v1"})["voci"]), 2)

    def _aggiorna(self, d, elementi, **r):
        return I.aggiorna(d, I.leggi([regola(**r)], elementi), "v2", "m1", {"v1", "v2"})

    def test_aggiorna(self):
        d = self._bozza()
        prima = deepcopy(d)
        nuovo = modello(el(1, quantita={"NetSideArea": 20}), el(3, quantita={"NetSideArea": 1}), el(9, quantita={"NetSideArea": 4}))
        c, avvisi = self._aggiorna(d, nuovo)
        self.assertEqual(d, prima)
        self.assertEqual({k: v for k, v in c.conteggi.items() if v}, {"cambiata": 1, "aggiunta": 2, "tolta": 1})
        v = c.voci[0]
        self.assertEqual((v["quantita_prima"], v["quantita_dopo"], v["differenza_importo"]), ("19.75", "25.00", "52.50"))
        self.assertEqual([m["origine"]["versione"] for m in c.dati["voci"][0]["misure"]], ["v2"] * 3)
        self.assertEqual(c.json()["differenza"], "52.50")
        c2, _ = self._aggiorna(c.dati, nuovo)
        self.assertFalse(c2.cambia)

    def test_correzione_a_mano_protetta(self):
        d = self._bozza()
        d["voci"][0]["misure"][0]["lunghezza"] = "13"
        d["voci"][0]["misure"][1]["lunghezza"] = "7,250"  # uguale, scritto in un altro modo
        nuovo = modello(el(1, quantita={"NetSideArea": 20}), el(2, quantita={"NetSideArea": 8}))
        c, _ = self._aggiorna(d, nuovo)
        self.assertEqual([m["lunghezza"] for m in c.dati["voci"][0]["misure"]], ["13", "8"])
        self.assertEqual((c.conteggi["corretta"], c.conteggi["cambiata"]), (1, 1))
        self.assertIn("scritto 13, la fonte ora dice 20", c.dati["voci"][0]["motivo"])
        c2, _ = self._aggiorna(c.dati, nuovo)  # la fonte non è più cambiata: non si ripete l'avviso, la correzione resta
        self.assertFalse(c2.cambia)
        self.assertEqual(c2.dati["voci"][0]["misure"][0]["lunghezza"], "13")
        self.assertTrue(O.corretta(c2.dati["voci"][0]["misure"][0]))
        c3, _ = self._aggiorna(d, modello(el(2, quantita={"NetSideArea": 8})))  # l'elemento corretto è sparito
        self.assertEqual((c3.conteggi["corretta_senza_origine"], len(c3.dati["voci"][0]["misure"])), (1, 2))

    def test_descrizione_riscritta_resta(self):
        d = self._bozza()
        d["voci"][0]["misure"][0]["descrizione"] = "Muro dell'atrio"
        c, _ = self._aggiorna(d, modello(el(1, quantita={"NetSideArea": 20}), el(2, quantita={"NetSideArea": 7.25})))
        self.assertEqual((c.dati["voci"][0]["misure"][0]["descrizione"], c.dati["voci"][0]["misure"][0]["lunghezza"]), ("Muro dell'atrio", "20"))

    def test_riga_tolta_a_mano_non_torna(self):
        d = self._bozza()
        del d["voci"][0]["misure"][0]
        c, _ = self._aggiorna(d, MURI)
        self.assertEqual((c.conteggi["tolta_a_mano"], c.conteggi["aggiunta"], len(c.dati["voci"][0]["misure"])), (1, 0, 1))
        # tolta dal modello nella 2 e rimessa nella 3: non è stata tolta a mano
        d = self._bozza()
        c, _ = self._aggiorna(d, modello(el(2, quantita={"NetSideArea": 7.25})))
        c, _ = self._aggiorna(c.dati, MURI)
        self.assertEqual((c.conteggi["aggiunta"], c.conteggi["tolta_a_mano"]), (1, 0))

    def test_quantita_persa_nella_versione_nuova(self):
        c, avvisi = self._aggiorna(self._bozza(), modello(el(1), el(2, quantita={"NetSideArea": 7.25})))
        self.assertEqual((c.conteggi["ferma"], c.conteggi["tolta"], c.voci[0]["quantita_dopo"]), (1, 0, "19.75"))
        self.assertIn("manca la quantità", c.dati["voci"][0]["motivo"])
        self.assertTrue(avvisi)

    def test_raggruppata(self):
        d = self._bozza(raggruppa="tipo")
        m = d["voci"][0]["misure"][0]
        self.assertEqual((m["lunghezza"], m["origine"]["elementi"], m["origine"]["gruppo"]), ("19,75", {"g1": "12,5", "g2": "7,25"}, "tipo:M30"))
        c, _ = self._aggiorna(d, modello(el(1, quantita={"NetSideArea": 13}), el(9, quantita={"NetSideArea": 1})), raggruppa="tipo")
        self.assertEqual(c.voci[0]["righe"][0]["elementi"], {"aggiunti": ["g9"], "tolti": ["g2"], "cambiati": ["g1"]})
        self.assertEqual(c.dati["voci"][0]["misure"][0]["lunghezza"], "14")

    def test_regola_che_non_si_calcola_non_tocca_le_righe(self):
        d = self._bozza()
        c, avvisi = I.aggiorna(d, I.leggi([], MURI), "v2", "m1", {"v1", "v2"})
        self.assertEqual((c.dati, len(avvisi)), (d, 1))
        c, avvisi = self._aggiorna(d, MURI, raggruppa="tipo")  # le righe vecchie e quelle nuove conterebbero gli stessi elementi
        self.assertEqual((c.dati["voci"], c.cambia), (d["voci"], False))
        self.assertIn("raggruppa in un altro modo", avvisi[0])
        c, avvisi = self._aggiorna(d, MURI, campo="NetVolume")
        self.assertEqual(c.dati["voci"][0]["misure"], d["voci"][0]["misure"])
        self.assertIn("non si aggiorna", avvisi[0])

    def test_copia_e_pulizia(self):
        d = self._bozza(raggruppa="tipo")
        self.assertEqual(copia(d)["voci"][0]["misure"][0]["origine"], d["voci"][0]["misure"][0]["origine"])
        o = d["voci"][0]["misure"][0]["origine"]
        self.assertEqual(O.pulisci({**o, "estraneo": 1}), o)
        for sbagliata in (None, "x", {}, {"tipo": "altro"}, {"tipo": "ifc", "guid": "g"}, {"tipo": "dxf", "pianta": "p"}):
            self.assertIsNone(O.pulisci(sbagliata))
        self.assertTrue(O.corretta({"lunghezza": "2", "origine": {"tipo": "ifc", "versione": "v", "guid": "g"}}))  # senza `scritto` si protegge

    def test_firma(self):
        a, _ = self._aggiorna(self._bozza(), MURI)
        b, _ = self._aggiorna(self._bozza(), MURI)
        c, _ = self._aggiorna(self._bozza(), modello(el(1, quantita={"NetSideArea": 1})))
        self.assertEqual(a.firma, b.firma)
        self.assertNotEqual(a.firma, c.firma)

if __name__ == "__main__":
    unittest.main()
