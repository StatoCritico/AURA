"""Procedimento (common/procedimento): regole, certificato finale, stato delle fasi, sequenza, riepilogo economico, modelli.
    python -m unittest common.tests.test_procedimento
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

from common.fasi_contratti import FASI_V06
from common.modelli import leggi_modello
from common.procedimento import economico as EC
from common.procedimento import regole as R
from common.procedimento import stato as S

RADICE = Path(__file__).resolve().parents[2]
OGGI = date(2026, 12, 23)


def lavori(importo, codice=R.C36, procedura=R.DIRETTO, manutenzione=False):
    return R.Affidamento(R.LAVORI, codice, procedura, D(importo), manutenzione, OGGI)


class Regole(unittest.TestCase):
    def test_ogni_fase_ha_una_regola(self):
        for a in (lavori(90000), lavori(3_000_000, procedura=R.NEGOZIATA), R.Affidamento(), R.Affidamento(R.SERVIZI, R.C50, R.APERTA, D(300000)),
                  R.Affidamento(R.INTELLETTUALI, R.C36, R.DIRETTO, None), R.Affidamento(None, R.C36, None, None)):  # fmt: skip
            for f in FASI_V06:
                r = R.fase(f.codice, a)
                self.assertTrue(r.motivo, f.codice)
                self.assertNotIn("amministratore", r.motivo, f.codice)
                if a.codice == R.C50:
                    self.assertNotIn("36/2023", r.riferimento, f.codice)

    def test_diretto_negoziata_applicativo(self):
        self.assertEqual(R.fase("05", lavori(90000)).esito, R.NON_NECESSARIA)
        self.assertEqual(R.fase("05", lavori(900000, procedura=R.NEGOZIATA)).esito, R.NECESSARIA)
        self.assertIn("almeno 5", R.fase("08", lavori(900000, procedura=R.NEGOZIATA)).motivo)
        self.assertIn("almeno 10", R.fase("08", lavori(2_000_000, procedura=R.NEGOZIATA)).motivo)
        self.assertEqual(R.fase("16", lavori(90000, procedura=R.APPLICATIVO)).esito, R.NON_NECESSARIA)
        self.assertEqual(R.fase("20", lavori(39999)).esito, R.SECONDO_CASI)
        self.assertEqual(R.fase("20", lavori(40000)).esito, R.NECESSARIA)
        self.assertEqual(R.fase("33", lavori(90000, manutenzione=True)).esito, R.SECONDO_CASI)
        self.assertEqual(R.fase("33", lavori(90000, manutenzione=None)).esito, R.SECONDO_CASI)
        self.assertEqual(R.fase("47", R.Affidamento(R.SERVIZI, R.C36, R.DIRETTO, D(1000))).esito, R.SECONDO_CASI)
        self.assertEqual(R.fase("36", R.Affidamento(R.SERVIZI, R.C36, R.DIRETTO, D(1000))).esito, R.NON_NECESSARIA)
        self.assertEqual(R.fase("23", R.Affidamento(R.LAVORI, None)).esito, R.SECONDO_CASI)  # codice precedente: nessuna regola

    def test_procedura_e_codice(self):
        self.assertEqual(R.procedura_da(None, "affidamento", R.LAVORI, D(149999)), R.DIRETTO)
        self.assertIsNone(R.procedura_da(None, "affidamento", R.LAVORI, D(150000)))
        self.assertIsNone(R.procedura_da(None, "affidamento", R.SERVIZI, D(140000)))
        self.assertEqual(R.procedura_da("affidamento_diretto", "contratto_applicativo", None, None), R.APPLICATIVO)
        for nome, atteso in (("D.Lgs. 36/2023", R.C36), ("D36C", R.C36), ("D50", R.C50), ("D163 D.Lgs. 163/2006", None), (None, None)):
            self.assertEqual(R.codice_da(nome), atteso)

    def test_certificato(self):
        c = R.certificato(lavori(1_000_000))
        self.assertEqual((c.tipo, c.fase, R.scadenza(c, date(2026, 11, 30))), (R.CRE, "91", date(2027, 2, 28)))
        dubbio = lavori(1_000_001)
        self.assertEqual(R.certificato(dubbio).tipo, R.SCELTA)
        nessuna = {k: False for k, _ in R.ESCLUSIONI_CRE}
        self.assertEqual(R.certificato(dubbio, nessuna).tipo, R.CRE)
        self.assertEqual(R.certificato(dubbio, nessuna | {"sismica": True}).tipo, R.COLLAUDO)
        self.assertEqual(R.certificato(lavori(5_404_000), nessuna).tipo, R.COLLAUDO)
        self.assertEqual(R.certificato(R.Affidamento(R.LAVORI, R.C36, None, D(5_404_000), None, date(2025, 5, 1)), nessuna).tipo, R.CRE)  # soglia 2024-25
        s = R.certificato(R.Affidamento(R.SERVIZI, R.C36, None, D(216_000), None, OGGI))
        self.assertEqual((s.tipo, R.scadenza(s, date(2026, 1, 1))), (R.CONFORMITA, date(2026, 3, 2)))
        self.assertIsNone(R.certificato(R.Affidamento(R.LAVORI, None, None, D(1))))
        self.assertEqual(R.ruoli_dei_lavori(lavori(6_000_000))["COLL"].esito, R.NECESSARIA)
        self.assertEqual(R.ruoli_dei_lavori(lavori(60_000))["COLL"].esito, R.SECONDO_CASI)


class Stato(unittest.TestCase):
    def fasi(self, a=None, **k):
        a = a or lavori(90000)
        return {f.codice: f for f in S.costruisci(a, certificato=R.certificato(a), **k)}

    def test_stati(self):
        scelte = {"35": SimpleNamespace(necessaria=False, completata=None, motivo="Progetto dell'accordo quadro"),
                  "36": SimpleNamespace(necessaria=None, completata=True, motivo=None), "49": SimpleNamespace(necessaria=None, completata=False, motivo=None)}  # fmt: skip
        f = self.fasi(documenti={"01": 2, "47": 1, "49": 3, "99": 5}, cartelle={"01", "20"}, scelte=scelte)
        self.assertEqual([f[c].stato for c in ("01", "20", "05", "54", "35", "36", "49")],
                         [S.FATTA, S.SALTATA, S.NON_NECESSARIA, S.DA_FARE, S.NON_NECESSARIA, S.FATTA, S.DA_FARE])  # fmt: skip
        self.assertTrue(f["20"].cartella_creata and not f["20"].documenti)
        r = S.riepilogo(list(f.values()))
        self.assertEqual(r["fatta"], 3)

    def test_documento_in_archivio_non_fa_saltare(self):
        f = self.fasi(documenti={"99": 5, "98": 1, "09": 1})
        self.assertFalse([x for x in f.values() if x.stato == S.SALTATA])

    def test_un_solo_certificato(self):
        f = self.fasi(documenti={"95": 1})
        self.assertEqual((f["95"].stato, f["91"].stato), (S.FATTA, S.NON_NECESSARIA))
        f = self.fasi(lavori(6_000_000, procedura=R.APERTA))
        self.assertEqual((f["95"].stato, f["91"].stato), (S.DA_FARE, S.NON_NECESSARIA))

    def test_sequenza_senza_doppioni(self):
        def evento(percorso, giorno):
            return {"indicativa": False, "fonti": [{"tipo": "file", "percorso": percorso}], "dal": giorno, "data_testo": giorno, "affidabilita": "media",
                    "descrizione": percorso, "tipo_etichetta": "Documento", "fase": "00"}  # fmt: skip

        lettera = {"id": 7, "documenti": [{"fase": "00_Corrisp", "nome": "a.pdf"}], "oggetto": "Sollecito", "data": "2026-02-01", "data_testo": "01/02/2026",
                   "fonte_data": "protocollo", "verso": "E"}  # fmt: skip
        r = S.attivita([evento("00_Corrisp/a.pdf", "2026-02-01"), evento("29_Contratto/b.pdf", "2026-01-01")], [lettera], {"00_Corrisp/a.pdf": 7})
        self.assertEqual([(x["tipo"], x["titolo"]) for x in r], [("documento", "29_Contratto/b.pdf"), ("corrispondenza", "Sollecito")])


class Economico(unittest.TestCase):
    def test_riepilogo(self):
        atti = EC.voci_da_atti([{"id": "b1", "oggetto": "SAL 1", "valori": {"numero_sal": "1", "importo_progressivo": "40.000,00", "importo_pagamento": "39.800,00", "numero_certificato": "1"}},
                                {"id": "b2", "oggetto": "SAL 2", "valori": {"numero_sal": "2", "importo_progressivo": "90.000,00"}}])  # fmt: skip
        manuali = [{"tipo": "variante", "numero": None, "data": None, "importo": D(25000)}, {"tipo": "pagamento", "numero": "01", "data": None, "importo": D("39800.00")},
                   {"tipo": "pagamento", "numero": "2", "data": None, "importo": D(50000)}]  # fmt: skip
        EC.senza_doppioni(manuali, atti)
        self.assertEqual([m["doppia"] for m in manuali], [False, True, False])
        r = EC.riepilogo({"importo_base": D(125000), "importo": D(100000), "iva_percentuale": D(22)}, manuali + atti, incarichi=[D(8000), None])
        self.assertEqual((r["ribasso"], r["importo_aggiornato"], r["contabilizzato"], r["pagato"], r["da_pagare"]), (20.0, 125000.0, 90000.0, 89800.0, 35200.0))
        self.assertEqual((r["varianti_percentuale"], r["costo_complessivo"], r["importo_con_iva"]), (25.0, 133000.0, 152500.0))
        self.assertEqual(len(r["avvisi"]), 2)

    def test_vuoto_non_zero(self):
        r = EC.riepilogo({}, [])
        self.assertTrue(all(v is None for k, v in r.items() if k not in ("avvisi", "numero_incarichi")))


class ModelliCertificato(unittest.TestCase):
    def test_si_leggono(self):
        for nome, fase in (("regolare_esecuzione", "91"), ("collaudo", "95")):
            testo = (RADICE / "pacchetto" / "aura_certificati" / "modelli" / f"aura_certificato_{nome}.yaml").read_text()
            m = leggi_modello(testo)
            self.assertEqual(m.definizione.classificazione.fasi, [fase])


if __name__ == "__main__":
    unittest.main()
