"""Censimento MEF (common/patrimonio/import_mef.py): lettura del CSV (cp1252, virgola decimale,
codice fiscale tra parentesi quadre, soggetto cedente scartato), identificativi catastali di
terreni e fabbricati anche graffati, sedi per compendio o indirizzo, sinonimi delle colonne,
link della pagina del MEF.
    python -m unittest common.tests.test_import_mef
"""

from __future__ import annotations

import unittest

from common.patrimonio import import_mef as m

CSV = ("Amministrazione Denominazione;Amministrazione Codice Fiscale;Soggetto cedente (CF);ID bene;Natura del bene;"
       "Comune del bene;Codice Comune del bene;Indirizzo;Numero Civico;Fonte Georeferenziazione;Latitudine;"
       "Longitudine;Identificativo catastale;Superficie (mq);ID Compendio;Descrizione Compendio\r\n"
       'AUSL;[02483810392];[RSSMRA80A01H199Z];1;FABBRICATO;Cesena;C573;"Viale\nGhirotti";286;IDENTIFICATIVI_CATASTALI;'
       '44,1;12,2;"C573:::149:2187::3;C573:::149:387::12";"1.200,5";2401;Ospedale\r\n'
       "AUSL;[02483810392];;2;FABBRICATO;Cesena;C573;Viale Ghirotti;286;IDENTIFICATIVI_CATASTALI;44,3;12,4;"
       "C573:::149:2187::4;100;2401;Ospedale\r\n"
       "AUSL;[02483810392];;3;TERRENO;Ravenna;H199;Via dei Campi;SN;INDIRIZZO;44,0;12,0;H199:A:0101:035:::;;;\r\n"
       ).encode("cp1252")


class ImportMef(unittest.TestCase):
    def test_lettura(self):
        righe = m.leggi_file("x.csv", CSV)
        self.assertEqual(len(righe), 3)
        self.assertEqual(righe[0]["amm_cf"], "02483810392")
        self.assertNotIn("cedente_cf", righe[0])
        self.assertEqual(righe[0]["superficie_mq"], 1200.5)
        self.assertEqual(righe[0]["indirizzo"], "Viale Ghirotti")  # a capo nel campo
        self.assertEqual(len(m.filtra_ente(righe, cf="02483810392")), 3)
        self.assertEqual(m.filtra_ente(righe, cf="123"), [])
        with self.assertRaises(m.FileMefNonValido):
            m.leggi_file("x.csv", b"a;b\r\n1;2\r\n")

    def test_identificativi(self):
        f = m.identificativi("C573:::149:2187::3;C573:::149:387::12", "FABBRICATO")
        self.assertEqual([(k["foglio"], k["particella"], k["subalterno"]) for k in f], [("149", "2187", "3"),
                                                                                       ("149", "387", "12")])
        (t,) = m.identificativi("H199:A:0101:035:::", "TERRENO")
        self.assertEqual((t["sezione"], t["foglio"], t["particella"], t["catasto"]), ("A", "101", "35", "T"))
        (tr,) = m.identificativi("205:::1:2::3", "FABBRICATO", "F205")  # codice comune troncato
        self.assertEqual(tr["comune_catastale"], "F205")
        self.assertEqual(m.identificativi("", "TERRENO"), [])

    def test_sedi_e_unita(self):
        righe = m.leggi_file("x.csv", CSV)
        sedi = {s["codice_mef"]: s for s in m.sedi_da_mef(righe)}
        osp = sedi["C2401"]
        self.assertEqual((osp["nome"], osp["n_beni"], osp["superficie_mq"]), ("Ospedale", 2, 1300.5))
        self.assertAlmostEqual(osp["lat"], 44.2)
        terreno = next(s for k, s in sedi.items() if k.startswith("A"))
        self.assertIsNone(terreno["lat"])  # punto da indirizzo: non usato
        self.assertEqual(terreno["indirizzo"], "Via dei Campi")  # «SN» tolto
        unita = m.unita_da_mef(righe)
        self.assertEqual([u["codice_mef"] for u in unita], ["1-1", "1-2", "2-1", "3-1"])
        self.assertIsNone(unita[1]["superficie_mq"])  # graffata: superficie solo sulla prima

    def test_mappa_colonne(self):
        mappa = m.mappa_colonne(["ID", "Denominazione", "Codice", "Latitudine", "Comune"], m.COLONNE_SEDI)
        self.assertEqual(mappa, {"codice_mef": "Codice", "nome": "Denominazione", "comune": "Comune",
                                 "lat": "Latitudine"})

    def test_link(self):
        html = ('<a href="/modules/x/immobili_2023/opendata_imm/Imm_Universita_2023.zip">'
                '<a href="/modules/x/immobili_2023/opendata_imm/Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_2023.zip">')
        link = m.link_mef(html, 2023)
        self.assertTrue(m.scegli_link(link, 2023).endswith("Servizio_Sanitario_Nazionale_2023.zip"))
        with self.assertRaises(m.FileMefNonValido):
            m.scegli_link(link, 2022)


if __name__ == "__main__":
    unittest.main()
