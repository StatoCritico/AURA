"""Termini di esecuzione e controlli dei verbali: calcoli con i casi limite.
    python -m unittest common.tests.test_esecuzione_termini"""

import unittest
from datetime import date
from types import SimpleNamespace as N

from common.esecuzione import termini as T
from common.esecuzione import verbali as V

OGGI = date(2026, 6, 1)


def f(tipo, giorno, modalita=None, giorni=None, id=None, sospensione_id=None, numero=1, stato="registrato", testo=None, nuovo_termine=None, firmato="x"):
    return N(tipo=tipo, data=giorno, modalita=modalita, giorni=giorni, id=id or f"{tipo}-{giorno}", sospensione_id=sospensione_id, numero=numero, stato=stato, testo=testo,
             nuovo_termine=nuovo_termine, firmato_percorso=firmato)  # fmt: skip


CONSEGNA = f("consegna", date(2026, 1, 1), "totale")


class Termini(unittest.TestCase):
    def test_vuoto(self):
        t = T.calcola([], None)
        self.assertEqual((t.consegna, t.scadenza, t.giorni_sospensione, t.sospeso_dal), (None, None, 0, None))
        self.assertTrue(any("Manca la consegna" in a for a in t.avvisi) and any("Manca la durata" in a for a in t.avvisi))
        self.assertIsNone(T.conto(t, OGGI)["giorni"])

    def test_scadenza_con_sospensioni_e_proroghe(self):
        t = T.calcola([CONSEGNA, f("sospensione", date(2026, 2, 1), "totale"), f("ripresa", date(2026, 2, 11)), f("proroga", date(2026, 3, 1), giorni=15),
                       f("proroga", date(2026, 3, 5), giorni=5, numero=2)], 100)  # fmt: skip
        self.assertEqual((t.giorni_sospensione, t.giorni_proroga), (10, 20))
        self.assertEqual(t.scadenza, date(2026, 5, 11))  # 1/1 + 130 giorni
        self.assertEqual(T.conto(t, date(2026, 5, 11))["giorni"], 0)
        self.assertEqual(T.conto(t, OGGI)["giorni"], -21)
        self.assertEqual(t.fonti["consegna"], T.VERBALE)

    def test_sospensioni_sovrapposte_contano_una_volta(self):
        a, b = f("sospensione", date(2026, 2, 1), "totale", id="a"), f("sospensione", date(2026, 2, 5), "totale", id="b", numero=2)
        t = T.calcola([CONSEGNA, a, b, f("ripresa", date(2026, 2, 11), sospensione_id="a"), f("ripresa", date(2026, 2, 15), sospensione_id="b", numero=2)], 100)
        self.assertEqual(t.giorni_sospensione, 14)
        # contenuta tutta nell'altra
        t = T.calcola([CONSEGNA, a, b, f("ripresa", date(2026, 2, 6), sospensione_id="b"), f("ripresa", date(2026, 2, 11), sospensione_id="a", numero=2)], 100)
        self.assertEqual(t.giorni_sospensione, 10)

    def test_sospensione_aperta(self):
        t = T.calcola([CONSEGNA, f("sospensione", date(2026, 3, 1), "totale")], 200)
        self.assertEqual((t.sospeso_dal, t.giorni_sospensione, t.scadenza), (date(2026, 3, 1), 0, date(2026, 7, 20)))
        self.assertEqual(T.scadenza_provvisoria(t, OGGI), date(2026, 10, 20))  # più 92 giorni
        self.assertEqual(T.conto(t, OGGI)["giorni"], (date(2026, 10, 20) - OGGI).days)
        self.assertEqual(T.scadenza_provvisoria(t, date(2026, 3, 1)), t.scadenza)

    def test_sospensione_e_ripresa_lo_stesso_giorno_e_prima_della_consegna(self):
        t = T.calcola([CONSEGNA, f("sospensione", date(2026, 2, 1), "totale"), f("ripresa", date(2026, 2, 1), numero=1)], 10)
        self.assertEqual((t.giorni_sospensione, t.sospeso_dal), (0, None))
        t = T.calcola([CONSEGNA, f("sospensione", date(2025, 12, 20), "totale"), f("ripresa", date(2026, 1, 6))], 10)
        self.assertEqual(t.giorni_sospensione, 5)  # prima della consegna il termine non correva

    def test_parziale(self):
        s = f("sospensione", date(2026, 2, 1), "parziale", id="p")
        t = T.calcola([CONSEGNA, s], 100)
        self.assertEqual((t.sospeso_dal, t.parziale_dal, t.scadenza), (None, date(2026, 2, 1), date(2026, 4, 11)))
        t = T.calcola([CONSEGNA, s, f("ripresa", date(2026, 3, 1), giorni=7)], 100)
        self.assertEqual((t.giorni_sospensione, t.scadenza), (7, date(2026, 4, 18)))
        t = T.calcola([CONSEGNA, s, f("ripresa", date(2026, 3, 1))], 100)
        self.assertEqual(t.giorni_sospensione, 0)
        self.assertTrue(any("parziale" in a for a in t.avvisi))

    def test_consegne(self):
        p1, p2 = f("consegna", date(2026, 1, 10), "parziale", id="p1"), f("consegna", date(2026, 2, 10), "parziale", id="p2", numero=2)
        u = f("consegna", date(2025, 12, 1), "urgenza", id="u")
        self.assertEqual(T.calcola([u], 10).consegna, date(2025, 12, 1))
        self.assertEqual(T.calcola([u, p1, p2], 10).consegna, date(2026, 2, 10))  # l'ultimo dei parziali
        self.assertEqual(T.calcola([u, p1, CONSEGNA], 10).consegna, date(2026, 1, 1))

    def test_dalla_scheda(self):
        dati = N(data_consegna=date(2026, 1, 1), data_ultimazione=None, giorni_sospensione=10, giorni_proroga=None)
        t = T.calcola([], 100, dati)
        self.assertEqual((t.scadenza, t.fonti), (date(2026, 4, 21), {"consegna": "scheda", "sospensione": "scheda"}))
        t = T.calcola([f("consegna", date(2026, 1, 5), "totale")], 100, dati)
        self.assertEqual((t.consegna, t.fonti["consegna"]), (date(2026, 1, 5), "verbale"))

    def test_bisestile(self):
        self.assertEqual(T.calcola([f("consegna", date(2028, 2, 28), "totale")], 1).scadenza, date(2028, 2, 29))


class Controlli(unittest.TestCase):
    def esiti(self, verbali, durata=100, dati=None):
        t = T.calcola([v for v in verbali if v.stato == "registrato"], durata, dati)
        return [(c["livello"], c["testo"]) for c in V.controlli(verbali, t, OGGI)]

    def ha(self, esiti, livello, parte):
        self.assertTrue(any(l == livello and parte in t for l, t in esiti), esiti)

    def test_tutto_a_posto(self):
        self.assertEqual(self.esiti([CONSEGNA], 365), [])

    def test_avvisi(self):
        self.ha(self.esiti([CONSEGNA, f("consegna", date(2026, 1, 5), "totale", numero=2)]), "errore", "c'è già una consegna totale")
        self.ha(self.esiti([CONSEGNA, f("ripresa", date(2026, 2, 1))]), "errore", "non c'è una sospensione aperta")
        self.ha(self.esiti([CONSEGNA, f("sospensione", date(2025, 12, 1), "totale")]), "errore", "prima della consegna")
        self.ha(self.esiti([CONSEGNA, f("proroga", date(2026, 7, 1))]), "attenzione", "nel futuro")
        self.ha(self.esiti([CONSEGNA, f("ordine_servizio", date(2026, 2, 1), firmato=None)]), "info", "manca il file firmato")
        self.ha(self.esiti([CONSEGNA, f("altro", date(2026, 2, 1), stato="bozza", testo="a [[fatti]] b [[luogo]]")]), "info", "restano 2 punti")

    def test_sospensione_troppo_lunga(self):
        s = [CONSEGNA, f("sospensione", date(2026, 4, 1), "totale")]  # 61 giorni a oggi
        self.ha(self.esiti(s, 200), "attenzione", "un quarto della durata (50)")
        self.assertFalse([1 for _, t in self.esiti(s, 400) if "risoluzione" in t])
        self.assertEqual(V.limite_sospensione(None)[0], 182)
        self.assertEqual(V.limite_sospensione(2000)[0], 182)

    def test_ultimazione_in_ritardo(self):
        e = self.esiti([CONSEGNA, f("ultimazione", date(2026, 4, 12))], 100)
        self.ha(e, "attenzione", "1 giorno dopo la scadenza")
        self.assertFalse([1 for _, t in self.esiti([CONSEGNA, f("ultimazione", date(2026, 4, 11))], 100) if "scadenza" in t])
        self.ha(self.esiti([CONSEGNA, f("sospensione", date(2026, 2, 1), "totale"), f("ultimazione", date(2026, 3, 1))]), "errore", "manca la ripresa")

    def test_termine_scritto(self):
        s, r = f("sospensione", date(2026, 2, 1), "totale"), f("ripresa", date(2026, 2, 11), nuovo_termine=date(2026, 4, 21))
        self.assertFalse([1 for _, t in self.esiti([CONSEGNA, s, r]) if "termine scritto" in t])
        r.nuovo_termine = date(2026, 4, 22)
        self.ha(self.esiti([CONSEGNA, s, r]), "attenzione", "il conto di AURA dà 21/04/2026")
        # una proroga dopo non rende sbagliato il termine scritto prima
        r.nuovo_termine = date(2026, 4, 21)
        self.assertFalse([1 for _, t in self.esiti([CONSEGNA, s, r, f("proroga", date(2026, 3, 1), giorni=30)]) if "termine scritto" in t])

    def test_annullati_non_contano(self):
        self.assertEqual(self.esiti([CONSEGNA, f("consegna", date(2026, 1, 5), "totale", numero=2, stato="annullato")], 365), [])

    def test_da_riportare(self):
        t = T.calcola([CONSEGNA, f("ultimazione", date(2026, 3, 1))], 100)
        r = {x["campo"]: x for x in V.da_riportare(t, N(data_consegna=date(2026, 1, 2), data_ultimazione=date(2026, 3, 1), giorni_sospensione=None, giorni_proroga=None))}
        self.assertEqual(list(r), ["data_consegna"])
        self.assertEqual(r["data_consegna"]["attuale"], date(2026, 1, 2))
        self.assertEqual({x["campo"] for x in V.da_riportare(t, None)}, {"data_consegna", "data_ultimazione"})


class Testi(unittest.TestCase):
    def test_ogni_tipo_ha_testo_fase_ed_etichette(self):
        from common.fasi_contratti import PER_CODICE
        from common.odt import SEGNAPOSTO

        for k, t in V.TIPI.items():
            self.assertIn(t.fase, PER_CODICE)
            for m in t.modalita or [None]:
                testo = V.TESTI[V.chiave_testo(k, m)]
                self.assertLessEqual(set(SEGNAPOSTO.findall(testo)), set(V.ETICHETTE) | {"anno", "giorno", *V.parole(True)}, k)

    def test_componi(self):
        r = V.componi("sospensione", "totale", {"giorno": date(2026, 2, 1), "anno": 2026, "motivo": "ritrovamento di una condotta"}, True)
        self.assertEqual(r["titolo"], "Verbale di sospensione dei lavori")
        self.assertIn("dal 01/02/2026 per il seguente motivo: ritrovamento di una condotta.", r["testo"])
        self.assertIn("L'anno 2026,", r["testo"])
        self.assertIn("[[stato_avanzamento]]", r["testo"])
        self.assertIn("stato di avanzamento", r["mancanti"])
        self.assertIn("delle prestazioni", V.componi("ripresa", None, {}, False)["testo"])

    def test_documento(self):
        parti, gialli = V.documento("T", 2, date(2026, 2, 1), "o", "a\nb [[luogo]]", {"codice": "26L01", "titolo": "x", "cig": None}, [{"ruolo": "RUP", "nome": "Rossi"}])
        self.assertEqual(gialli, ["b [[luogo]]"])
        self.assertIn("RUP: Rossi", parti["chiusura"])
        self.assertNotIn("CIG", parti["preambolo"])


if __name__ == "__main__":
    unittest.main()
