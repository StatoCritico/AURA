"""Cronologia del contratto (common/contratti/cronologia.py): date parziali e loro precisione,
date nei nomi dei file, nessun evento senza fonte, conflitti tra fonti affidabili (e nessun
conflitto dalle date di modifica dei file), lacune oltre la soglia, scadenze indicative
deterministiche, documenti delle cartelle di fase v06 (cartella temporanea; le altre con un avviso), esportazione CSV.
    python -m unittest common.tests.test_cronologia
"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from common.contratti import cronologia as cr
from common.contratti.cronologia import Candidato, DataParziale, Fonte


def campo(tipo, d, descrizione="x", tabella="contratti", nome="data_inizio", riga="1"):
    return Candidato(tipo, d if isinstance(d, DataParziale) else DataParziale(d), descrizione,
                     Fonte("campo", f"{tabella}.{nome}", "alta", tabella=tabella, campo=nome, riga_id=riga))


def file_(tipo, d, percorso, affidabilita="media", fase=None):
    return Candidato(tipo, d if isinstance(d, DataParziale) else DataParziale(d), Path(percorso).stem,
                     Fonte("file", percorso, affidabilita, percorso=percorso), fase)


class DateParziali(unittest.TestCase):
    def test_precisione_e_testo(self):
        m = DataParziale.mese(2025, 4)
        self.assertEqual((m.iso(), m.testo(), m.fine), ("2025-04", "aprile 2025", date(2025, 4, 30)))
        a = DataParziale.anno(2024)
        self.assertEqual((a.iso(), a.testo(), a.fine), ("2024", "2024", date(2024, 12, 31)))
        g = DataParziale(date(2025, 4, 3))
        self.assertEqual((g.iso(), g.testo()), ("2025-04-03", "03/04/2025"))
        self.assertTrue(m.compatibile(g) and a.compatibile(DataParziale(date(2024, 7, 1))))
        self.assertFalse(m.compatibile(DataParziale(date(2025, 5, 1))))
        with self.assertRaises(ValueError):
            DataParziale(date(2025, 1, 1), "settimana")

    def test_date_nei_nomi(self):
        casi = {
            "2025-04-03 Verbale di consegna": ("2025-04-03", "giorno"),
            "20250403_verbale": ("2025-04-03", "giorno"),
            "Verbale 03.04.2025 firmato": ("2025-04-03", "giorno"),
            "SAL 1 del 3/4/25": ("2025-04-03", "giorno"),  # giorno/mese/anno, anno a due cifre
            "Verbale del 3 aprile 2025": ("2025-04-03", "giorno"),
            "SAL 1 luglio 2025": ("2025-07", "mese"),  # SAL n. 1, non il 1° luglio
            "Fattura n. 3 marzo 2025": ("2025-03", "mese"),
            "Fattura apr. 2025": ("2025-04", "mese"),
            "Relazione marzo 2024": ("2024-03", "mese"),
            "Contabilità 2025-04": ("2025-04", "mese"),
            "Polizza 2024": ("2024", "anno"),
        }
        for nome, atteso in casi.items():
            d, _pezzo = cr.data_da_testo(nome)
            self.assertEqual((d.iso(), d.precisione), atteso, nome)
        # nessuna data inventata: codici, date impossibili, numeri qualsiasi
        for nome in ("25L07_DV_CaldaiaRiccione", "Offerta Rossi", "Tavola 12-34", "31.02.2025"):
            self.assertIsNone(cr.data_da_testo(nome), nome)

    def test_aggiungi_mesi(self):
        self.assertEqual(cr.aggiungi_mesi(date(2025, 3, 1), 6), date(2025, 9, 1))
        self.assertEqual(cr.aggiungi_mesi(date(2025, 8, 31), 6), date(2026, 2, 28))
        self.assertEqual(cr.aggiungi_mesi(date(2023, 8, 31), 6), date(2024, 2, 29))


class Riconciliazione(unittest.TestCase):
    def test_nessun_evento_senza_fonte(self):
        senza = Candidato("sal", DataParziale(date(2025, 5, 1)), "SAL", Fonte("file", "", "media", percorso=""))
        eventi = cr.unisci([senza, campo("inizio", date(2025, 4, 1))])
        self.assertEqual([e.tipo for e in eventi], ["inizio"])
        risultato = cr.costruisci([campo("inizio", date(2025, 4, 1)), file_("sal", date(2025, 6, 1), "45_Contab/SAL 1.pdf")],
                                  oggi=date(2025, 7, 1))
        for e in risultato["eventi"]:
            self.assertTrue(e["fonti"], e)
            for f in e["fonti"]:
                self.assertTrue(f["etichetta"])

    def test_conflitto_tra_fonti_affidabili(self):
        eventi = cr.unisci([
            campo("inizio", date(2025, 4, 1)),
            file_("inizio", date(2025, 4, 10), "47_Consegna/2025-04-10 Verbale di consegna.pdf", fase="47"),
        ])
        self.assertEqual(len(eventi), 1)
        e = eventi[0]
        self.assertEqual(len(e.fonti), 2)
        self.assertEqual(e.data.inizio, date(2025, 4, 1))  # la più antica, per l'ordinamento
        self.assertEqual([v["data"] for v in e.conflitto], ["2025-04-01", "2025-04-10"])
        self.assertEqual([[e.fonti[i].tipo for i in v["fonti"]] for v in e.conflitto], [["campo"], ["file"]])
        self.assertEqual(e.fase, "47")

    def test_date_compatibili_non_sono_conflitto(self):
        # «aprile 2025» e il 3/4/2025: stesso evento, due fonti, precisione al giorno
        eventi = cr.unisci([file_("stipula", DataParziale.mese(2025, 4), "11_Contratto/Contratto aprile 2025.pdf"),
                            campo("stipula", date(2025, 4, 3), "Stipula")])  # fmt: skip
        self.assertEqual(len(eventi), 1)
        self.assertEqual((eventi[0].data.precisione, eventi[0].conflitto, len(eventi[0].fonti)), ("giorno", [], 2))
        self.assertEqual(eventi[0].descrizione, "Stipula")  # quella della fonte più affidabile

    def test_date_di_modifica_non_creano_conflitti(self):
        debole = file_("ultimazione", date(2026, 1, 20), "51_Ultimazione/Certificato ultimazione.pdf", "bassa", "51")
        eventi = cr.unisci([file_("ultimazione", date(2025, 12, 15), "54_Ultimazione/2025-12-15 Ultimazione.pdf", fase="54"),
                            debole])  # fmt: skip
        self.assertEqual(sorted(e.tipo for e in eventi), ["documento", "ultimazione"])
        self.assertFalse(any(e.conflitto for e in eventi))
        # senza fonti affidabili ogni documento resta un evento a sé, senza conflitto
        soli = cr.unisci([debole, file_("ultimazione", date(2026, 2, 1), "51_Ultimazione/altro.pdf", "bassa", "51")])
        self.assertEqual([e.tipo for e in soli], ["ultimazione", "ultimazione"])
        self.assertEqual(soli[0].affidabilita, "bassa")

    def test_doppioni_riuniti(self):
        a = campo("ordine", date(2025, 5, 1), "OdL 1", "ordini_lavoro", "data_emissione", "a")
        b = file_("ordine", date(2025, 5, 1), "19_Ordini/OdL 1.pdf")
        b.descrizione = "OdL 1"
        eventi = cr.unisci([a, b, campo("ordine", date(2025, 5, 1), "OdL 2", "ordini_lavoro", "data_emissione", "b")])
        self.assertEqual([len(e.fonti) for e in eventi], [2, 1])


class LacuneScadenze(unittest.TestCase):
    def test_lacune(self):
        eventi = cr.unisci([campo("affidamento", date(2025, 1, 10)), campo("inizio", date(2025, 2, 1)),
                            campo("ultimazione", date(2025, 9, 1), nome="x")])  # fmt: skip
        trovate = cr.lacune(eventi, 90, date(2026, 3, 1), aperto=True)
        self.assertEqual([(l["dal"], l["al"], l["giorni"], l["fino_a_oggi"]) for l in trovate],
                         [("2025-02-01", "2025-09-01", 212, False), ("2025-09-01", "2026-03-01", 181, True)])
        self.assertEqual(len(cr.lacune(eventi, 90, date(2026, 3, 1), aperto=False)), 1)
        # una data al mese copre tutto il mese: nessuna lacuna inventata al suo interno
        mese = cr.unisci([file_("sal", DataParziale.mese(2025, 1), "45_Contab/SAL gennaio 2025.pdf"),
                          campo("inizio", date(2025, 4, 30))])  # fmt: skip
        self.assertEqual(cr.lacune(mese, 90, date(2025, 5, 1)), [])
        self.assertEqual(len(cr.lacune(mese, 89, date(2025, 5, 1))), 1)
        # gli eventi futuri (scadenza del contratto) non chiudono le lacune
        futuro = cr.unisci([campo("inizio", date(2025, 1, 1)), campo("fine", date(2027, 1, 1), nome="data_fine")])
        self.assertEqual(cr.lacune(futuro, 90, date(2025, 2, 1), aperto=True), [])

    def test_scadenze_indicative(self):
        ult = campo("ultimazione", date(2025, 3, 15), "Ultimazione", nome="u")
        risultato = cr.costruisci([ult], oggi=date(2025, 4, 1))
        scad = [e for e in risultato["eventi"] if e["indicativa"]]
        self.assertEqual(sorted(e["data"] for e in scad), ["2025-06-15", "2025-09-15"])
        for e in scad:
            self.assertEqual(e["tipo"], "scadenza")
            self.assertTrue(e["ancorata_a"] and e["fonti"][0]["tipo"] == "calcolo")
            self.assertIn("D.Lgs.", e["fonti"][0]["etichetta"])
        # con il CRE già emesso nessuna scadenza; il collaudo toglie anche quella del CRE
        con_cre = cr.costruisci([ult, campo("cre", date(2025, 5, 2), nome="c")], oggi=date(2025, 6, 1))
        self.assertEqual([e["etichetta"] if False else e["descrizione"] for e in con_cre["eventi"] if e["indicativa"]],
                         ["Collaudo o verifica di conformità: termine indicativo"])
        # ancora al mese o in conflitto: nessun calcolo
        self.assertEqual(cr.scadenze(cr.unisci([file_("ultimazione", DataParziale.mese(2025, 3), "51_Ultimazione/u marzo 2025.pdf")])), [])
        in_conflitto = cr.unisci([ult, file_("ultimazione", date(2025, 4, 1), "51_Ultimazione/2025-04-01 Ultimazione.pdf")])
        self.assertEqual(cr.scadenze(in_conflitto), [])

    def test_regole_configurabili(self):
        with mock.patch.dict(os.environ, {"AURA_CRONOLOGIA_SCADENZE": "[]"}):
            self.assertEqual(cr.regole_scadenze(), ())
        regola = '[{"ancora": "inizio", "giorni": 10, "etichetta": "Prova", "base": "regola di prova"}]'
        with mock.patch.dict(os.environ, {"AURA_CRONOLOGIA_SCADENZE": regola}):
            (r,) = cr.regole_scadenze()
            (s,) = cr.scadenze(cr.unisci([campo("inizio", date(2025, 1, 25))]), (r,))
            self.assertEqual(s.data.inizio, date(2025, 2, 4))
        with mock.patch.dict(os.environ, {"AURA_CRONOLOGIA_SCADENZE": "non json"}):
            self.assertEqual(cr.regole_scadenze(), cr.REGOLE_SCADENZE)


class CartellaDocumenti(unittest.TestCase):
    def test_cartelle_di_fase(self):
        with tempfile.TemporaryDirectory() as t:
            radice = Path(t)
            file = {
                "47_Consegna/2025-04-10 Verbale di consegna.pdf": None,
                "47_Consegna/Corrispondenza.pdf": datetime(2025, 4, 12, 9, 0),
                "53_Sospensioni/2025-06-01 Verbale di sospensione.pdf": None,
                "53_Sospensioni/2025-07-15 Verbale di ripresa.pdf": None,
                "49_contab/SAL/SAL maggio 2025.pdf": None,  # sottocartella della fase; maiuscole indifferenti
                "02_Normativa/2020-01-01 Circolare.pdf": None,  # fase esclusa
                "99_Archivio/2019-01-01 vecchio.pdf": None,  # fase esclusa
                "25L08_XX_Altro/2025-01-01 non mio.pdf": None,  # contratto applicativo: ignorato senza avviso
                "Nota 2025.txt": None,  # nella cartella del contratto
                "47_Consegna/~$Verbale.docx": None,  # file temporaneo di Office
                "48_Esecuzione/2025-05-02 Ordine di servizio.pdf": None,
                "_Lavoro/2025-05-03 bozza.docx": None,  # cartella di lavoro: ignorata senza avviso
                "41_Consegna/2025-04-11 Verbale v04.pdf": None,  # nome v04: non più riconosciuto
                "Contabilità/2025-05-01 SAL 1.pdf": None,  # nome libero: non riconosciuto
                "Z_ARCHIVIO/2018-01-01 superato.pdf": None,
            }
            for nome, mtime in file.items():
                p = radice / nome
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x")
                if mtime:
                    os.utime(p, (time.mktime(mtime.timetuple()),) * 2)
            candidati, avvisi = cr.documenti_cartella(radice)
            per_percorso = {c.fonte.percorso: c for c in candidati}
            self.assertEqual(sorted(per_percorso), sorted([
                "47_Consegna/2025-04-10 Verbale di consegna.pdf", "47_Consegna/Corrispondenza.pdf",
                "53_Sospensioni/2025-06-01 Verbale di sospensione.pdf", "53_Sospensioni/2025-07-15 Verbale di ripresa.pdf",
                "49_contab/SAL/SAL maggio 2025.pdf", "Nota 2025.txt",
                "48_Esecuzione/2025-05-02 Ordine di servizio.pdf"]))  # fmt: skip
            self.assertEqual(avvisi, ["Cartelle non nell'elenco delle fasi, non lette: 41_Consegna, Contabilità, Z_ARCHIVIO"])
            consegna = per_percorso["47_Consegna/2025-04-10 Verbale di consegna.pdf"]
            self.assertEqual((consegna.tipo, consegna.fase, consegna.fonte.affidabilita), ("inizio", "47", "media"))
            corr = per_percorso["47_Consegna/Corrispondenza.pdf"]
            self.assertEqual((corr.tipo, corr.fonte.affidabilita, corr.data.inizio), ("documento", "bassa", date(2025, 4, 12)))
            self.assertIn("modifica", corr.fonte.nota)
            self.assertEqual(per_percorso["53_Sospensioni/2025-07-15 Verbale di ripresa.pdf"].tipo, "ripresa")
            self.assertEqual(per_percorso["53_Sospensioni/2025-06-01 Verbale di sospensione.pdf"].tipo, "sospensione")
            sal = per_percorso["49_contab/SAL/SAL maggio 2025.pdf"]
            self.assertEqual((sal.tipo, sal.data.precisione, sal.fase), ("sal", "mese", "49"))
            self.assertEqual(per_percorso["48_Esecuzione/2025-05-02 Ordine di servizio.pdf"].fase, "48")
            self.assertEqual(per_percorso["Nota 2025.txt"].data.precisione, "anno")
            # limite dei file
            pochi, avvisi = cr.documenti_cartella(radice, limite=2)
            self.assertEqual((len(pochi), len(avvisi)), (2, 2))
            self.assertTrue(avvisi[1].startswith("La cartella ha più di 2 documenti"))
            self.assertEqual(cr.documenti_cartella(radice / "manca"), ([], []))

    def test_tipi_da_file(self):
        self.assertEqual(cr.tipo_da_file("29", "2025-04-03 Contratto firmato"), "stipula")
        self.assertEqual(cr.tipo_da_file("29", "Polizza fideiussoria"), "documento")
        self.assertEqual(cr.tipo_da_file("91", "CRE_firmato"), "cre")
        self.assertEqual(cr.tipo_da_file("95", "Certificato di collaudo"), "collaudo")
        self.assertEqual(cr.tipo_da_file("23", "Determina a contrarre"), "atto")
        self.assertEqual(cr.tipo_da_file("23", "Determina di affidamento"), "affidamento")
        self.assertEqual(cr.tipo_da_file("09", "Determina"), "documento")  # 09 v06 = CIG e CUP
        self.assertEqual(cr.tipo_da_file(None, "Contratto"), "documento")


class Esportazione(unittest.TestCase):
    def test_righe(self):
        risultato = cr.costruisci([campo("inizio", date(2025, 1, 1)), campo("ultimazione", date(2025, 8, 1), nome="u"),
                                   file_("inizio", date(2025, 1, 9), "41_Consegna/2025-01-09 consegna.pdf")],
                                  oggi=date(2025, 8, 2), soglia_lacune=60)  # fmt: skip
        testo = "\n".join(" ".join(r) for r in cr.righe_esportazione(risultato))
        self.assertEqual(cr.INTESTAZIONI[:3], ["Data", "Precisione", "Tipo"])
        self.assertIn("LACUNA", testo)
        self.assertIn("01/01/2025 / 09/01/2025", testo)  # conflitto
        self.assertIn("indicativa: verificare", testo)
        self.assertEqual(risultato["riepilogo"]["conflitti"], 1)
        self.assertEqual(risultato["tipi"][0]["tipo"], "inizio")


if __name__ == "__main__":
    unittest.main()
