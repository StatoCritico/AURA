"""Area contratti: codice degli appalti vigente a una data (voci della tabella unica,
contigue), famiglie dei contratti, conversione dei
valori dei CSV, lettura di CSV e xlsx, operatori importati nella tabella operatori
(riconosciuti per partita IVA, origine "aura", modificato_da).
    python -m unittest common.tests.test_contratti
"""

from __future__ import annotations

import asyncio
import io
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.contratti import (
    SOTTOVOCI_CONTRATTI,
    codice_vigente,
    famiglia,
    famiglie_del_filtro,
    ids_tipi_per_famiglia,
    schede_annidate,
    servizio_professionale,
)
from common.contratti import importazione as imp

RADICE = Path(__file__).resolve().parents[2]
SCRIPT_DATI = RADICE / "deploy" / "k8s" / "sql" / "0029_tabelle_dati_base.sql"

# Voci della tabella unica codici_appalti (servizio di documenti, estendi_documenti.py,
# D73): dal 29/11/2026 AURA non ha più una sua tabella (CC01-CC06).
VOCI_DATI = [
    ("D163", "2006-07-01", "2016-04-18"),
    ("D50", "2016-04-19", "2017-05-19"),
    ("D50C", "2017-05-20", "2023-06-30"),
    ("D36", "2023-07-01", "2024-12-30"),
    ("D36C", "2024-12-31", None),
]


def codici_tabella_dei_dati() -> list[SimpleNamespace]:
    return [
        SimpleNamespace(ccnn=c, codice=c, vigenza_inizio=date.fromisoformat(i),
                        vigenza_fine=date.fromisoformat(f) if f else None)
        for c, i, f in VOCI_DATI
    ]  # fmt: skip


class CodiceVigente(unittest.TestCase):
    def test_voci_contigue(self):
        codici = codici_tabella_dei_dati()
        for prima, dopo in zip(codici, codici[1:], strict=False):
            self.assertEqual(prima.vigenza_fine + timedelta(days=1), dopo.vigenza_inizio, dopo.ccnn)
        self.assertIsNone(codici[-1].vigenza_fine)

    def test_codice_a_una_data(self):
        codici = codici_tabella_dei_dati()

        def ccnn(giorno):
            c = codice_vigente(codici, giorno)
            return c.ccnn if c else None

        self.assertIsNone(ccnn(date(2006, 6, 30)))
        self.assertEqual(ccnn(date(2016, 4, 19)), "D50")
        self.assertEqual(ccnn(date(2019, 4, 19)), "D50C")  # Sblocca cantieri: nelle note di D50C
        self.assertEqual(ccnn(date(2023, 6, 30)), "D50C")
        self.assertEqual(ccnn(date(2023, 7, 1)), "D36")
        self.assertEqual(ccnn(date(2024, 12, 31)), "D36C")
        self.assertEqual(ccnn(date(2026, 11, 28)), "D36C")
        self.assertIsNone(ccnn(None))

    def test_script_dati_copre_le_voci(self):
        testo = SCRIPT_DATI.read_text(encoding="utf-8")
        for codice, _, _ in VOCI_DATI:
            self.assertIn(f"('{codice}', ", testo)
        self.assertNotIn("CREATE TABLE IF NOT EXISTS codici_appalti",
                         (RADICE / "deploy" / "k8s" / "sql" / "0050_aura_contratti_extra.sql").read_text(encoding="utf-8"))


class Famiglie(unittest.TestCase):
    def test_famiglia(self):
        self.assertEqual(famiglia("S", "AQ", None), "accordo_quadro")
        self.assertEqual(famiglia("S", "CA", 2), "contratto_applicativo")
        self.assertEqual(famiglia("L", None, 2), "contratto_applicativo")
        self.assertEqual(famiglia("I", None, None), "servizio_professionale")
        self.assertEqual(famiglia("E", "AD", None), "servizio_professionale")
        self.assertEqual(famiglia("L", "AD", None), "affidamento")
        self.assertEqual(famiglia("U", None, None), "affidamento")
        # 18/12/2026: gare (BG) e global service (GS o GL, anche minuscole) hanno la loro famiglia
        self.assertEqual(famiglia("L", "BG", None), "gara")
        self.assertEqual(famiglia("I", "BG", None), "gara")
        self.assertEqual(famiglia("S", "GS", None), "global")
        self.assertEqual(famiglia("S", " gs ", None), "global")
        self.assertEqual(famiglia("S", "GL", None), "affidamento")  # GL tolto il 18/12
        self.assertEqual(famiglia("S", "BG", 2), "contratto_applicativo")  # con l'accordo quadro
        self.assertEqual(famiglia("S", "GSX", None), "affidamento")
        # 0109: famiglia anche dal codice (GSNN global service, AAGNN gara); il tipo vale per primo
        self.assertEqual(famiglia("S", None, None, "GS04"), "global")
        self.assertEqual(famiglia("L", "AD", None, "27G01"), "gara")
        self.assertEqual(famiglia("S", "BG", None, "GS04"), "gara")
        self.assertEqual(famiglia("L", None, None, "27L01"), "affidamento")
        self.assertEqual(famiglia("L", "AQ", None, "AQ03"), "accordo_quadro")

    def test_codici(self):
        from common.dati_ente.modelli import FORMATO_CODICE_CONTRATTO, tipo_da_codice
        import re

        for codice, tipo in (("GS04", "GS"), ("27G01", "BG"), ("27G101", "BG"), ("AQ03", "AQ"), ("AQ03CA08", "CA"),
                             ("25L07", None), ("24UBT", None), ("GSX1", None)):  # fmt: skip
            self.assertEqual(tipo_da_codice(codice), tipo, codice)
        for codice in ("GS04", "27G01", "27G101", "AQ03", "AQ03CA08", "25L07", "24UBT"):
            self.assertRegex(codice, FORMATO_CODICE_CONTRATTO)
        for codice in ("GS4", "GS004", "G01", "27G1", "gs04", "27g01"):
            self.assertIsNone(re.match(FORMATO_CODICE_CONTRATTO, codice), codice)
        from common.atti_aura import cartella_derivata

        self.assertEqual(cartella_derivata("GS04", "XX", "Manutenzione"), "GS04_Manutenzione")
        self.assertEqual(cartella_derivata("27G01", "GA", "Pronto"), "27/G/27G01_GA_Pronto")

    def test_sottovoci_e_schede(self):
        self.assertEqual(SOTTOVOCI_CONTRATTI, ("diretto", "accordo_quadro", "contratto_applicativo", "gara", "global"))
        self.assertEqual(famiglie_del_filtro("diretto"), {"affidamento", "servizio_professionale"})
        self.assertEqual(famiglie_del_filtro("gara"), {"gara"})
        tipi = [SimpleNamespace(id=i, sigla=s) for i, s in ((1, "AQ"), (2, "CA"), (3, "AD"), (4, "BG"), (5, "gs"), (6, "GL"))]  # GL non è global
        self.assertEqual(ids_tipi_per_famiglia(tipi), {"accordo_quadro": [1], "contratto_applicativo": [2], "gara": [4],
                                                       "global": [5]})  # fmt: skip
        # 19/12/2026: niente più scheda Interventi (sono OdL); OdL anche nei servizi professionali
        self.assertEqual(schede_annidate("gara", "L"), ("ordini_lavoro", "ruoli"))
        self.assertEqual(schede_annidate("global", "S"), ("ordini_lavoro", "ruoli"))
        self.assertEqual(schede_annidate("gara", "I"), ("ruoli_mappati",))  # gara di servizi professionali
        self.assertEqual(schede_annidate("accordo_quadro", "I"), ("applicativi", "ruoli"))
        self.assertTrue(servizio_professionale("servizio_professionale", "E"))
        self.assertFalse(servizio_professionale("affidamento", "I"))  # non succede: I ed E sono servizi


class Valori(unittest.TestCase):
    def test_conversioni(self):
        self.assertEqual(imp.a_data("31/12/2024"), date(2024, 12, 31))
        self.assertEqual(imp.a_data("2024-12-31T10:00:00.000Z"), date(2024, 12, 31))
        self.assertIsNone(imp.a_data(""))
        with self.assertRaises(ValueError):
            imp.a_data("ieri")
        self.assertEqual(imp.a_decimale("1.234,56"), Decimal("1234.56"))
        self.assertEqual(imp.a_decimale("€ 1.000"), Decimal("1000"))
        self.assertEqual(imp.a_decimale("1234.5"), Decimal("1234.5"))
        self.assertEqual(imp.a_decimale("1.000.000"), Decimal("1000000"))
        self.assertEqual(imp.a_intero("2024"), 2024)
        self.assertTrue(imp.a_booleano("Sì"))
        self.assertEqual(imp.pulisci_piva("IT 012 345 678 90"), "01234567890")
        self.assertEqual(imp.normalizza_intestazione(" Città / P.IVA "), "citta_p_iva")

    def test_csv_e_xlsx(self):
        righe = imp.leggi_csv("a;b\n1;è\n".encode("cp1252"))
        self.assertEqual(righe, [{"a": "1", "b": "è"}])
        self.assertEqual(imp.leggi_csv("﻿a,b\n1,2\n".encode()), [{"a": "1", "b": "2"}])
        self.assertEqual(imp.leggi_csv(b""), [])

        from openpyxl import Workbook

        libro = Workbook()
        ws = libro.active
        ws.append(["nome", "data", "vuota"])
        ws.append(["Rossi", date(2024, 1, 2), None])
        ws.append([None, None, None])
        dati = io.BytesIO()
        libro.save(dati)
        self.assertEqual(imp.leggi_tabella(dati.getvalue(), "x.xlsx"), [{"nome": "Rossi", "data": "2024-01-02", "vuota": ""}])

    def test_operatori_da_righe(self):
        validi, scarti = imp.operatori_da_righe([
            {"Denominazione": "Ditta", "P.IVA": "01234567890", "Città": "Forlì"},
            {"Denominazione": "", "P.IVA": "01234567890"},
            {"Denominazione": "CF errato", "CF": "XYZ"},
            {"Denominazione": "", "P.IVA": ""},
        ])  # fmt: skip
        self.assertEqual(validi, [(2, {"denominazione": "Ditta", "partita_iva": "01234567890",
                                       "localita": "Forlì", "codice_fiscale": None})])  # fmt: skip
        self.assertEqual([s["riga"] for s in scarti], [3, 4])


class ImportazioneOperatori(unittest.TestCase):
    """Operatori importati nella tabella operatori (campione su SQLite)."""

    def test_importa_e_riconosce(self):
        from common.dati_ente import prova, scrittura
        from common.dati_ente.modelli import Operatore

        async def esegui():
            motore = create_async_engine("sqlite+aiosqlite://")
            await prova.prepara(motore)
            async with AsyncSession(motore, expire_on_commit=False) as s:
                esito = await imp.importa_operatori(s, "mario", [
                    {"Ragione sociale": "Edilcostruzioni Romagna", "P.IVA": "01234567890", "PEC": "nuova@pec.it"},
                    {"Denominazione": "Mario Bianchi", "CF": "BNCMRA70A01H199Z", "Ordine": "Architetti di Rimini"},
                    {"Denominazione": "Ditta", "Tipo": "cooperativa"},
                ])  # fmt: skip
                await s.commit()
                operatori = {o.denominazione: o for o in (await s.scalars(await scrittura.seleziona(s, Operatore))).all()}
            await motore.dispose()
            return esito, operatori

        esito, operatori = asyncio.run(esegui())
        self.assertEqual((esito["creati"], esito["aggiornati"]), (1, 1))
        self.assertEqual([(d["nome"], d["nuovo"]) for d in esito["differenze"]], [("Edilcostruzioni Romagna S.r.l.", False), ("Mario Bianchi", True)])
        self.assertEqual([c["campo"] for c in esito["differenze"][0]["cambi"]], ["denominazione", "pec"])
        self.assertEqual(esito["scartati"][0]["riga"], 4)
        self.assertIn("tipo non valido", esito["scartati"][0]["motivo"])
        b = operatori["Mario Bianchi"]
        self.assertEqual((b.tipo, b.origine, b.creato_da, b.ordine_professionale), ("professionista", "aura", "mario",
                                                                                     "Architetti di Rimini"))  # fmt: skip
        self.assertEqual(operatori["Edilcostruzioni Romagna"].pec, "nuova@pec.it")
        self.assertEqual(operatori["Edilcostruzioni Romagna"].modificato_da, "mario")
        self.assertEqual(imp.COLONNE_OPERATORI[0], "denominazione")


if __name__ == "__main__":
    unittest.main()
