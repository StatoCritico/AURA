"""Affitti: modelli di documento, dati già compilati, intestazione, indice FOI dall'ISTAT (dati inventati)."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as N

from common import odt
from common.affitti import analisi as A
from common.affitti import documenti as DOC
from common.affitti import foi as FOI
from common.affitti import impostazioni as I
from common.affitti import modelli as M
from common.contratti.unita import valori_carta
from common.modelli import DatiBozza, Valutazione, leggi_modello
from common.pacchetti import da_cartella, leggi_pacchetto

RADICE = Path(__file__).resolve().parents[2]
CARTELLA = RADICE / "pacchetto" / "aura_affitti"
MODELLI = {m.d.codice: m for m in (leggi_modello(f.read_text(encoding="utf-8")) for f in sorted((CARTELLA / "modelli").glob("*.yaml")))}
OGGI = date(2027, 2, 10)
STRUTTURA = N(id="s", descrizione="S.S.D. Gestione Amministrativa Patrimonio", responsabile="Dott. Ugo Esempio", qualifica="Responsabile", sede="Via Prova 1",
              pec="pec@ente.example.it", peo="patrimonio@ente.example.it", telefono="000 1", fax=None, attiva=True)  # fmt: skip


def dati() -> A.Dati:
    c = M.LocazioneAttiva(id=1, sede_id=9, controparte="Bar Prova srl", contatti="bar@pec.example.it", tipo=M.USO_DIVERSO, stato=M.IN_CORSO, uso="bar",
                          data_decorrenza=date(2023, 1, 1), data_scadenza=date(2028, 12, 31), canone_annuo=D(12000), periodicita="Mensile", istat_percentuale=D(75))  # fmt: skip
    p = M.LocazionePassiva(id=2, sede_id=9, controparte="Casa Prova", tipo=M.USO_DIVERSO, stato=M.IN_CORSO, data_decorrenza=date(2024, 1, 1),
                           data_scadenza=date(2029, 12, 31), canone_annuo=D(6000), periodicita="Trimestrale")  # fmt: skip
    r = M.Incasso(id=5, contratto_id=1, voce=M.CANONE, scadenza=date(2027, 1, 5), importo=D(1000), periodo_dal=date(2027, 1, 1), periodo_al=date(2027, 1, 31))
    k = M.Condominio(id=3, denominazione="Condominio Prova")
    s = M.SpesaCondominiale(id=4, condominio_id=3, esercizio=2026, fase="Conguaglio", importo=D(1000), locazione_id=1, quota_conduttore=D(60))
    a = M.Asta(id=7, oggetto="Terreno di prova", sede_id=9, scopo="Vendita", esperimento=1, stato="Aggiudicata", base=D(50000), seduta=date(2027, 1, 20),
               aggiudicatario="Verdi", aggiudicazione=D(51000))  # fmt: skip
    o = [M.Offerta(id=8, asta_id=7, offerente="Verdi", protocollo="12", importo=D(51000), ammessa=True),
         M.Offerta(id=9, asta_id=7, offerente="Neri", ammessa=False, motivo="cauzione assente")]  # fmt: skip
    return A.Dati(OGGI, sedi={9: N(id=9, denominazione="Ex ambulatorio", indirizzo="Via Prova 3", comune_id=1)}, comuni={1: "Comune Esempio"},
                  contratti={"attive": [c], "passive": [p]}, rate={"attive": {1: [r]}, "passive": {}}, condomini={3: k}, spese=[s], aste=[a], offerte=o,
                  indici={(2026, 11): D("5.2")}, tassi={2027: D("3.4")})  # fmt: skip


def riga(d: A.Dati, tabella: str):
    return {"affitti_attive": d.contratti["attive"], "affitti_passive": d.contratti["passive"], "affitti_aste": d.aste, "affitti_offerte": d.offerte}[tabella][0]


class Documenti(unittest.TestCase):
    def test_pacchetto(self):
        p = leggi_pacchetto(da_cartella(CARTELLA))
        self.assertEqual({o.codice for o in p.oggetti}, set(DOC.DOCUMENTI))
        self.assertEqual(set(MODELLI), set(DOC.DOCUMENTI))
        self.assertLessEqual({m.d.tipologia_atto for m in MODELLI.values()}, {t.codice for t in p.manifesto.tipologie})

    def test_ogni_scenario_si_compone(self):
        for codice, m in MODELLI.items():
            for s in m.d.scenari:
                with self.subTest(codice, scenario=s.nome):
                    v = Valutazione(m, DatiBozza(risposte=s.risposte))
                    self.assertTrue(v.domande_complete())
                    self.assertNotIn("{{", v.testo())
                    self.assertTrue(all(v.parti().values()))

    def test_dati_gia_compilati(self):
        d = dati()
        for codice, (_, tabelle) in DOC.DOCUMENTI.items():
            for t in tabelle:
                with self.subTest(codice, tabella=t):
                    m = MODELLI[codice]
                    r, v = DOC.compila(m.d.model_dump(), d, t, riga(d, t), STRUTTURA)
                    val = Valutazione(m, DatiBozza(risposte=r, valori=v))
                    errori = {n: e for n in m.d.campi if (e := val.campo(n)["errore"])}
                    self.assertEqual(errori, {})
                    self.assertLessEqual(set(v), set(m.d.campi))

    def _testo(self, codice, tabella="affitti_attive", i=0, **risposte):
        d = dati()
        r, v = DOC.compila(MODELLI[codice].d.model_dump(), d, tabella, riga(d, tabella) if not i else d.offerte[i], STRUTTURA)
        return Valutazione(MODELLI[codice], DatiBozza(risposte={**r, **risposte}, valori=v)).testo()

    def test_testi(self):
        t = self._testo("AFFITTI_SOLLECITO", mora=True)
        for atteso in ("Spett.le Bar Prova srl\nbar@pec.example.it", "Canone dal 01/01/2027 al 31/01/2027, scaduta il 05/01/2027: euro 1.000,00", "Totale dovuto: euro 1.000,00",
                       "pari a euro 3,35", "Firmato digitalmente da Dott. Ugo Esempio, Responsabile", "Ex ambulatorio, Via Prova 3, Comune Esempio"):  # fmt: skip
            self.assertIn(atteso, t)
        t = self._testo("AFFITTI_ISTAT")  # 12.000 × (1 + 5,2% × 75%)
        for atteso in ("novembre 2026", "variazione annua: 5,2%", "euro 12.468,00", "dal 01/01/2027", "euro 1.039,00"):
            self.assertIn(atteso, t)
        self.assertIn("quota a vostro carico 60%, pari a euro 600,00", self._testo("AFFITTI_RIMBORSO_SPESE"))
        t = self._testo("AFFITTI_VERBALE_ASTA", "affitti_aste")
        self.assertIn("- Verdi (prot. 12): ammessa, offerta di euro 51.000,00;", t)
        self.assertIn("- Neri: esclusa;", t)
        self.assertIn("vi è stata aggiudicata", self._testo("AFFITTI_ESITO_ASTA", "affitti_offerte"))
        self.assertIn("esclusa per il motivo seguente: cauzione assente", self._testo("AFFITTI_ESITO_ASTA", "affitti_offerte", 1))

    def test_senza_riga(self):
        r, v = DOC.compila(MODELLI["AFFITTI_AVVISO_ASTA"].d.model_dump(), dati(), None, None, None)
        self.assertEqual((r, v), ({}, {"data_documento": "2027-02-10"}))

    def test_intestazione_e_firma(self):
        altra = N(descrizione="U.O. Patrimonio Immobiliare", attiva=True)
        self.assertIs(I.predefinita([altra, STRUTTURA]), STRUTTURA)
        self.assertIsNone(I.predefinita([altra]))
        self.assertIsNone(I.predefinita([STRUTTURA, STRUTTURA]))
        self.assertIsNone(I.predefinita([N(**{**vars(STRUTTURA), "attiva": False})]))
        carta = odt.nuovo_odt(["{{uo_nome}}", "Tel. {{uo_telefono}} - Fax {{uo_fax}} - PEC: {{uo_pec}}", *(f"{{{{{p}}}}}" for p in odt.PARTI)])
        parti = {"intestazione": "a\nb", "preambolo": "c", "dispositivo": "d", "chiusura": "Firmato digitalmente da Dott. Ugo Esempio, Responsabile"}
        doc = odt.compila(carta, parti, impagina=True, fissi=valori_carta(STRUTTURA))
        self.assertIn("Tel. 000 1 - PEC: pec@ente.example.it", odt.estrai_testo(doc))
        _, x = odt._leggi_content(doc)
        self.assertTrue(any("AuraFirma" in (p.get(odt._TEXT + "style-name") or "") for p in odt._paragrafi(x)))


TSV = """DATAFLOW\tDATA_TYPE\tECOICOP_2\tFREQ\tMEASURE\tREF_AREA\tTIME_PERIOD\tOBS_VALUE
IT1:X(1.0)\t101\t00ST\tM\t7\tIT\t2026-11\t5.2
IT1:X(1.0)\t101\t00ST\tM\t7\tIT\t2026-12\t5
IT1:X(1.0)\t101\t00\tM\t7\tIT\t2026-12\t4.9

---
## How to reproduce this query
"""


class IndiceFoi(unittest.TestCase):
    def test_lettura(self):
        self.assertEqual(FOI.leggi(TSV), {(2026, 11): D("5.2"), (2026, 12): D("5")})  # non l'indice con i tabacchi
        for testo in ("", "Error: rate limit", TSV.replace("5.2", "n.d."), TSV.replace("5.2", "520")):
            with self.subTest(testo[:20]), self.assertRaises(FOI.FoiNonDisponibile):
                FOI.leggi(testo)

    def test_mese_atteso(self):
        self.assertEqual(FOI.mese_atteso(date(2027, 1, 16)), (2026, 11))
        self.assertEqual(FOI.mese_atteso(date(2027, 1, 17)), (2026, 12))
        self.assertEqual(FOI.mese_atteso(date(2027, 2, 1)), (2026, 12))

    def test_confronto(self):
        nuovi, diversi = FOI.confronta({(2026, 11): D("5.100")}, FOI.leggi(TSV))
        self.assertEqual((nuovi, diversi), ([(2026, 12)], ["11/2026: in AURA 5,1%, ISTAT 5,2%"]))


if __name__ == "__main__":
    unittest.main()
