"""DOCFAP e DIP (common/redazione): conti, soglie, contenuti obbligatori, permessi, foglio Excel.

    python -m unittest common.tests.test_redazione_progetto
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from common.contabilita import quadro as Q
from common.redazione import convenienza as C
from common.redazione import convenienza_excel, dip, docfap
from common.redazione import progetto as P
from common.redazione.base import Raccolta
from common.redazione.convenienza_excel import foglio
from common.tests import redazione_sede_finta as F

GIORNO = date(2026, 12, 31)
PAR = C.Parametri(D(4), 20, D(10), D(22), D(12), D(5), D(10), 12, D(10), D(2))
ALT = [C.Alternativa("1", "Prima", D(100000), D(2000), D(1000)), C.Alternativa("2", "=Seconda", D(300000), D(15000))]


class Conti(unittest.TestCase):
    def test_un_caso_a_mano(self):
        """100 di lavori, senza IVA né altro, che fanno risparmiare 60 all'anno per 2 anni al 10%."""
        p = C.Parametri(D(10), 2, D(0), D(0), D(0), D(0))
        e = C.calcola(C.Alternativa("1", "x", D(100), D(40)), D(100), p)
        self.assertEqual(e.investimento, 100)
        self.assertAlmostEqual(e.van, D(-100) + D(60) / D("1.1") + D(60) / D("1.21"), 12)
        self.assertAlmostEqual(e.tir, D("13.0662386"), 5)
        self.assertAlmostEqual(e.ritorno, D(5) / 3, 12)
        self.assertAlmostEqual(e.ciclo_di_vita, C.ciclo_zero(D(100), p) - e.van, 12)

    def test_iva_tecniche_e_rinnovo(self):
        e = C.calcola(ALT[0], D(20000), PAR)
        self.assertEqual(e.investimento, D(100000) * D("1.05") * D("1.1") + D(12000) * D("1.22"))
        self.assertEqual(e.rinnovo, D(11000))
        self.assertEqual(e.flussi[12], D(19000) - D(11000))

    def test_ritorno_non_raggiunto_o_perso_col_rinnovo(self):
        self.assertIsNone(C.ritorno([D(-100), D(10), D(10)]))
        self.assertEqual(C.ritorno([D(-10), D(10), D(-5), D(10)]), D("2.5"))
        self.assertIsNone(C.tir([D(-1), D(0)]))

    def test_migliore(self):
        esiti = [C.calcola(a, D(20000), PAR) for a in ALT]
        self.assertEqual(C.migliore(esiti, D(20000), "van")[0], "1")
        self.assertEqual(C.migliore(esiti[1:], D(20000), "van")[0], "0")  # VAN negativo: vince l'opzione zero
        self.assertEqual(C.migliore(esiti[1:], D(20000), "costo")[0], "2")  # intervento dovuto
        self.assertIsNone(C.migliore([C.calcola(ALT[0], None, PAR)], None, "van")[0])

    def test_partenariato(self):
        e = C.ppp(ALT[0], D(20000), D(9000), D(15), D(500), PAR)
        self.assertAlmostEqual(C.ppp(ALT[0], D(20000), e.pareggio, D(15), D(500), PAR).van, D(0), 6)
        self.assertAlmostEqual(e.appalto - C.calcola(ALT[0], D(20000), PAR).ciclo_di_vita, D(11000), 6)
        self.assertGreater(e.canoni, 180000)

    @unittest.skipUnless(shutil.which("soffice"), "serve LibreOffice per ricalcolare le formule")
    def test_excel_uguale_a_python(self):
        from openpyxl import load_workbook

        with tempfile.TemporaryDirectory() as cartella:
            f = Path(cartella) / "calcoli.xlsx"
            f.write_bytes(foglio("DOCFAP", ALT, D(20000), PAR))
            subprocess.run(["soffice", f"-env:UserInstallation=file://{cartella}/profilo", "--headless", "--convert-to", "xlsx", "--outdir", f"{cartella}/uscita", str(f)],
                           check=True, capture_output=True, timeout=120)  # fmt: skip
            wb = load_workbook(Path(cartella) / "uscita" / "calcoli.xlsx", data_only=True)
        for col, a in enumerate(ALT, 2):
            e = C.calcola(a, D(20000), PAR)
            attesi = [e.investimento, e.beneficio_annuo, e.van, e.tir / 100, e.ritorno, e.ciclo_di_vita, e.annuo_equivalente]
            for riga, atteso in enumerate(attesi, 2):
                trovato = wb["Confronto"].cell(riga, col).value
                if atteso is None:
                    self.assertEqual(trovato, "oltre la durata")
                else:
                    self.assertAlmostEqual(trovato, float(atteso), 3, convenienza_excel.CONFRONTO[riga - 2])
        attese = [x[1] for x in C.sensitivita(ALT, D(20000), PAR, [], D(20))]
        for riga, valori in enumerate(attese, 2):
            for col, v in enumerate(valori, 2):
                self.assertAlmostEqual(wb["Sensitività"].cell(riga, col).value, float(v), 3)


class Soglie(unittest.TestCase):
    def test_docfap(self):
        self.assertIn("obbligatorio", P.docfap_dovuto(D(5_404_000), GIORNO))
        self.assertIn("facoltativo", P.docfap_dovuto(D(5_403_999), GIORNO))
        self.assertIn("non previsto", P.docfap_dovuto(D(150_000), GIORNO))

    def test_bim(self):
        bim = lambda n, **k: P.bim_dovuto(D(n), giorno=GIORNO, **{"manutenzione": False, "vincolato": False, **k})[0]  # noqa: E731
        self.assertEqual([bim(2_000_000), bim(2_000_001), bim(3_000_000, vincolato=True), bim(9_000_000, manutenzione=True)], [False, True, False, False])
        self.assertIsNone(P.bim_dovuto(None, manutenzione=None, vincolato=None, giorno=GIORNO)[0])

    def test_procedure_e_date(self):
        for importo, parola in ((149_999, "diretto"), (150_000, "5 operatori"), (1_000_000, "10 operatori"), (5_404_000, "ordinaria")):
            self.assertIn(parola, P.procedura_lavori(D(importo), GIORNO))
        self.assertIn("diretto", P.procedura_progettazione(D(139_999), GIORNO))
        self.assertIn("24/11/2025", P.norma("cam_edilizia", GIORNO).valore)
        self.assertIn("256", P.norma("cam_edilizia", date(2026, 2, 1)).valore)
        self.assertIn("senza prelazione", P.norma("finanza_progetto", GIORNO).valore)

    def test_configurazione_completa(self):
        for codice, t in P.tipi().items():
            with self.subTest(tipo=codice):
                self.assertIn(t["regola"], ("costo", "van"))
                self.assertTrue(all(t[k] for k in ("nome", "opzione_zero", "obiettivi", "alternative", "requisiti", "autorizzazioni", "monitoraggio")))
                self.assertTrue(all(x.get("dato") is None or x["dato"] in P.PRESENZE for x in t["documenti"] + P.configurazione()["documenti_comuni"]))

    def test_quadro(self):
        voci = Q.voci_predefinite(Q.LAVORI)
        for codice, importo in (("A1", 1000), ("B5", 110)):
            next(v for v in voci if v["codice"] == codice)["importo"] = D(importo)
        self.assertIn("11%", dip.controlla_quadro(voci, GIORNO)[0])


class Documenti(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.s = await F.prepara()
        self.c = F.contesto(self.s)

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    DOCFAP = {"tipo_intervento": "antincendio", "titolo": "Adeguamento antincendio", "obiettivi": "Rispettare la regola tecnica.", "costo_attuale": D(30000), "a1_nome": "Per lotti",
              "a1_descrizione": "Lavori un piano alla volta.", "a1_lavori": D(400000), "a1_costi": D(20000), "a1_mesi": D(24), "a2_nome": "Unico", "a2_lavori": D(350000), "a2_costi": D(21000)}  # fmt: skip

    async def docfap(self, c=None, sede=5, **altro) -> tuple[Raccolta, dict]:
        soggetto = {"sede_id": sede} if sede else {}
        r = await F.rispondi(docfap.TIPO, c or self.c, soggetto, **{**self.DOCFAP, **altro})
        return await docfap.TIPO.raccogli(c or self.c, soggetto, r), r

    async def test_domande_a_giri(self):
        primo = await docfap.TIPO.domande(self.c, {"sede_id": 5})
        self.assertLess(len(primo), 10)
        r = await F.rispondi(docfap.TIPO, self.c, {"sede_id": 5}, tipo_intervento="sismica", numero_alternative="3", modalita="ppp")
        self.assertTrue({"sp_indice", "a3_nome", "ppp_canone"} <= set(r))
        self.assertNotIn("sp_reparti", r)
        self.assertEqual(r["tasso"], D(4))

    async def test_docfap_completo(self):
        r, risposte = await self.docfap(soluzione="2")
        s = {x.id: x for x in r.sezioni}
        self.assertEqual((r.fase, r.sede_id, docfap.verifica(r)), ("31", 5, []))
        self.assertIn("2.000", s["stato_fatto"].testo)
        self.assertIn("Compartimentazioni", F.assembla(r))
        self.assertIn("Costa oggi 30.000,00 € all'anno", s["opzione_zero"].testo)
        e = C.calcola(C.Alternativa("1", "Per lotti", D(400000), D(20000)), D(30000), docfap.parametri(P.Risposte(docfap.elenco_domande({"risposte": risposte}), risposte)))
        self.assertIn(P.eur(e.van), s["indicatori"].testo)
        self.assertIn(P.eur(e.van), s["indicatori"].dati["risultati"][0])  # il modello riceve gli importi già scritti
        self.assertIn("«Unico»", s["conclusioni"].testo)  # costa meno nel ciclo di vita ed è quella proposta
        self.assertFalse(any("non è quella preferita" in x for x in s["conclusioni"].da_verificare))
        self.assertTrue(any("Tasso di attualizzazione" in x and "Ipotesi usata: 4" in x for x in s["metodo"].da_verificare))
        self.assertTrue(any("strumento urbanistico" in x for x in r.mancanti))
        nome, contenuto = docfap.foglio_calcolo({"sede_id": 5}, risposte)
        self.assertTrue(nome.endswith(".xlsx") and contenuto[:2] == b"PK")

    async def test_scelta_diversa_dai_conti_e_dati_mancanti(self):
        r, _ = await self.docfap(soluzione="1", a2_costi=D(1000))
        self.assertTrue(any("non è quella preferita dai conti" in x for x in next(s for s in r.sezioni if s.id == "conclusioni").da_verificare))
        r, risposte = await self.docfap(a1_lavori=None, a2_lavori=None, costo_attuale=None)
        self.assertEqual(docfap.verifica(r), [])
        self.assertIn("nessuna alternativa ha il costo dei lavori", F.assembla(r))
        with self.assertRaises(LookupError):
            docfap.foglio_calcolo({}, risposte)

    async def test_valori_negativi_come_non_dati(self):
        r, _ = await self.docfap(a1_lavori=D(-5), tasso=D(-4))
        self.assertIn("tasso di attualizzazione del 4%", next(s for s in r.sezioni if s.id == "metodo").testo)
        self.assertIn("Alternativa 1: costo dei lavori", F.assembla(r))

    async def test_fotovoltaico_non_conveniente(self):
        r, _ = await self.docfap(tipo_intervento="fotovoltaico", costo_attuale=D(21000))
        self.assertIn("l'intervento non conviene", next(s for s in r.sezioni if s.id == "conclusioni").testo)

    async def test_partenariato(self):
        r, _ = await self.docfap(modalita="ppp", ppp_canone=D(40000))
        testo = next(s for s in r.sezioni if s.id == "ppp").testo
        self.assertIn("D.L. 220/2026", testo)
        self.assertRegex(testo, r"Il partenariato costa .* in (più|meno) dell'appalto")

    async def test_permessi_e_senza_sede(self):
        r, _ = await self.docfap(F.contesto(self.s, ("prevenzione_incendi", "contratti", "patrimonio.catasto", "manutenzione")))
        testo = F.assembla(r)
        for parola in ("Compartimentazioni", "26L001", "particella 345", "1.200"):
            self.assertNotIn(parola, testo)
        self.assertIn("Adeguamento antincendio: non visibile con i tuoi permessi", r.mancanti)
        r, _ = await self.docfap(sede=None)
        self.assertEqual(docfap.verifica(r), [])

    async def test_controlli_di_qualita(self):
        r, _ = await self.docfap()
        self.assertIn("Frase da togliere («certamente»): 6.2 Soluzione proposta", docfap.verifica(r, {"conclusioni": "Certamente, ecco."}))
        self.assertTrue(any("superato" in x for x in docfap.verifica(r, {"premessa": "Ai sensi del D.Lgs. 50/2016."})))
        r.sezioni = [s for s in r.sezioni if s.id not in ("opzione_zero", "tempi", "firma")]
        testo = " ".join(docfap.verifica(r))
        for parola in ("opzione zero", "lettera e", "dichiarazione"):
            self.assertIn(parola, testo)

    async def dip(self, soggetto=None, c=None, **valori):
        soggetto = soggetto or {"sede_id": 5}
        base = {"tipo_intervento": "impianti", "titolo": "Nuova centrale termica", "obiettivi": "Continuità del calore."}
        return await dip.TIPO.raccogli(c or self.c, soggetto, await F.rispondi(dip.TIPO, c or self.c, soggetto, **{**base, **valori}))

    async def test_dip_dalle_risposte(self):
        r = await self.dip(importo_lavori=D(2_000_000), manutenzione=False, vincolato=False, limite_spesa=D(2_000_000), inizio=date(2027, 1, 31), m_lavori=D(12), importo_incarico=D(300000),
                           criterio="prezzo", realizzazione="integrato", piu_imprese=False)  # fmt: skip
        s = {x.id: x for x in r.sezioni}
        self.assertEqual((r.fase, dip.verifica(r)), ("32", []))
        self.assertEqual(len(dip.COPERTURA.voci), 20)  # le lettere dalla a alla v del comma 1
        # 2.060.000 di lavori e sicurezza + 103.000 di imprevisti, IVA 10%; 240.000 di spese tecniche, IVA 22%
        self.assertIn(P.eur(D(2_163_000) * D("1.1") + D(240_000) * D("1.22")), s["quadro"].testo)
        self.assertTrue(any("supera il limite di spesa" in x for x in s["quadro"].da_verificare))
        self.assertTrue(any("più basse dell'incarico" in x for x in s["quadro"].da_verificare))
        self.assertIn("capitolato informativo", s["livelli"].testo)  # con la sicurezza i lavori passano i 2 milioni
        self.assertIn("(BIM): dovuti, per lavori sopra", s["livelli"].testo)
        self.assertIn("elaborato progettuale della sicurezza", s["sicurezza"].testo)
        self.assertTrue(any("appalto integrato" in x for x in s["criterio"].da_verificare))
        righe = s["tempi"].tabelle[0].righe
        self.assertEqual(righe[0][2:], [date(2027, 1, 31), date(2027, 4, 30)])
        self.assertEqual(righe[-1][3], date(2030, 1, 31))

    async def test_dip_quadro_di_aura(self):
        r = await self.dip({"sede_id": 5, "contratto_id": 7})
        q = next(s for s in r.sezioni if s.id == "quadro")
        self.assertIn("3.080.000,00 €", q.testo)
        self.assertTrue(any("imprevisti pari al 12%" in x for x in q.da_verificare))
        self.assertEqual(q.fonti[0].voce, "procedimento.quadro")
        r = await self.dip({"sede_id": 5, "contratto_id": 7}, F.contesto(self.s, ("procedimento",)))
        self.assertNotIn("3.080.000", F.assembla(r))
        self.assertTrue(any(x.startswith("Quadro economico del contratto: non visibile") for x in r.mancanti))

    async def test_dip_manutenzione_senza_pfte(self):
        r = await self.dip(manutenzione=True, m_pfte=D(0), importo_lavori=D(3_000_000))
        s = {x.id: x for x in r.sezioni}
        self.assertNotIn("PFTE", [x[0] for x in s["elaborati"].tabelle[0].righe])
        self.assertIn("esclusa", s["livelli"].testo)
        self.assertIn("durata di lavori", s["tempi"].testo)


if __name__ == "__main__":
    unittest.main()
