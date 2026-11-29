"""Area contratti: codice degli appalti vigente a una data (anche sulle voci iniziali della
migrazione 0050, che devono essere contigue), conversione dei valori dei CSV, lettura di CSV e
xlsx, importazione dalle esportazioni NocoBase con la mappa YAML (riferimenti, accordo quadro
dopo l'applicativo, scarti, reimportazione senza duplicati, dati_extra).
    python -m unittest common.tests.test_contratti
"""

from __future__ import annotations

import asyncio
import io
import re
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.contratti import codice_vigente
from common.contratti import importazione as imp
from common.contratti.modelli import CodiceAppalti, Contratto, ContrattoRuolo, OperatoreEconomico, OrdineLavoro, TipoContratto
from common.models import Base, Ente

RADICE = Path(__file__).resolve().parents[2]
SQL = RADICE / "deploy" / "k8s" / "sql" / "0050_contratti_riferimenti.sql"
MAPPA = RADICE / "deploy" / "manutenzione" / "nocobase_contratti_mappa.yaml"


def codici_della_migrazione() -> list[SimpleNamespace]:
    testo = SQL.read_text(encoding="utf-8")
    righe = re.findall(r"\('(CC\d\d)',.*?'(\d{4}-\d\d-\d\d)', (NULL|'\d{4}-\d\d-\d\d')", testo, re.S)
    return [
        SimpleNamespace(ccnn=c, vigenza_inizio=date.fromisoformat(i),
                        vigenza_fine=None if f == "NULL" else date.fromisoformat(f.strip("'")))
        for c, i, f in righe
    ]  # fmt: skip


class CodiceVigente(unittest.TestCase):
    def test_voci_iniziali_contigue(self):
        codici = codici_della_migrazione()
        self.assertEqual([c.ccnn for c in codici], ["CC01", "CC02", "CC03", "CC04", "CC05", "CC06"])
        for prima, dopo in zip(codici, codici[1:], strict=False):
            self.assertEqual(prima.vigenza_fine + timedelta(days=1), dopo.vigenza_inizio, dopo.ccnn)
        self.assertIsNone(codici[-1].vigenza_fine)

    def test_codice_a_una_data(self):
        codici = codici_della_migrazione()

        def ccnn(giorno):
            c = codice_vigente(codici, giorno)
            return c.ccnn if c else None

        self.assertIsNone(ccnn(date(2016, 4, 18)))
        self.assertEqual(ccnn(date(2016, 4, 19)), "CC01")
        self.assertEqual(ccnn(date(2019, 4, 19)), "CC02")
        self.assertEqual(ccnn(date(2020, 12, 1)), "CC03")
        self.assertEqual(ccnn(date(2023, 6, 30)), "CC04")
        self.assertEqual(ccnn(date(2023, 7, 1)), "CC05")
        self.assertEqual(ccnn(date(2024, 12, 31)), "CC06")
        self.assertEqual(ccnn(date(2026, 11, 28)), "CC06")
        self.assertIsNone(ccnn(None))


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
            {"Denominazione": "Ditta", "P.IVA": "01234567890", "Prov.": "fc"},
            {"Denominazione": "", "P.IVA": "01234567890"},
            {"Denominazione": "CF errato", "CF": "XYZ"},
            {"Denominazione": "", "P.IVA": ""},
        ])  # fmt: skip
        self.assertEqual(validi, [(2, {"ragione_sociale": "Ditta", "partita_iva": "01234567890",
                                       "provincia": "FC", "codice_fiscale": None})])  # fmt: skip
        self.assertEqual([s["riga"] for s in scarti], [3, 4])


def _csv(intestazioni: list[str], *righe: list[str]) -> bytes:
    return ("\n".join(";".join(r) for r in [intestazioni, *righe]) + "\n").encode()


class ImportazioneNocoBase(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        self.mappa = yaml.safe_load(MAPPA.read_text(encoding="utf-8"))

    def tearDown(self):
        self.cartella.cleanup()

    def _esegui(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    ente = await db.scalar(select(Ente))
                    if ente is None:
                        ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                        db.add(ente)
                        await db.flush()
                        db.add(CodiceAppalti(ccnn="CC05", denominazione="36/2023", vigenza_inizio=date(2023, 7, 1),
                                             vigenza_fine=date(2024, 12, 30)))  # fmt: skip
                        db.add(CodiceAppalti(ccnn="CC06", denominazione="209/2024", vigenza_inizio=date(2024, 12, 31)))
                    risultato = await funzione(db, ente.id)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _importa(self, entita, contenuto):
        righe = imp.leggi_csv(contenuto)
        return self._esegui(lambda db, ente: imp.importa_entita(db, ente, entita, righe, self.mappa[entita]))

    def test_importazione_completa(self):
        e = self._importa("tipi_contratto", _csv(["id", "nome", "tipo"],
                                                 ["1", "Affidamento diretto", "Affidamento"],
                                                 ["2", "Accordo quadro", "Accordo quadro"],
                                                 ["3", "Contratto applicativo", "Contratto applicativo"],
                                                 ["4", "Strano", "Boh"]))  # fmt: skip
        self.assertEqual((e.creati, [s["riga"] for s in e.scartati]), (3, [5]))
        e = self._importa("categorie", _csv(["id", "codice", "nome"], ["7", "LAV", "Lavori"]))
        self.assertEqual(e.creati, 1)
        e = self._importa("operatori", _csv(["id", "ragione_sociale", "partita_iva", "rating"],
                                            ["10", "Edil srl", "IT01234567890", "A"],
                                            ["11", "", "09999999999", ""]))  # fmt: skip
        self.assertEqual((e.creati, len(e.scartati)), (1, 1))
        self.assertIn("ragione_sociale", e.scartati[0]["motivo"])

        # l'applicativo (riga 2) viene prima del suo accordo quadro (riga 3): si riprova alla fine
        intest = ["id", "tipo_contratto", "oggetto", "cig", "anno", "data_avvio", "importo", "categoria",
                  "operatore", "accordo_quadro", "colonna_nuova"]  # fmt: skip
        e = self._importa("contratti", _csv(intest,
            ["100", "3", "Applicativo 1", "B1", "", "15/01/2025", "1.000,50", "LAV", "01234567890", "101", "x"],
            ["101", "Accordo quadro", "AQ manutenzioni", "AQ1", "2023", "01/09/2023", "", "Lavori", "Edil srl", "", ""],
            ["102", "99", "Tipo inesistente", "", "", "", "", "", "", "", ""],
            ["103", "1", "", "", "", "", "", "", "", "", ""],
        ))  # fmt: skip
        self.assertEqual(e.creati, 2, e.scartati)
        self.assertEqual([s["riga"] for s in e.scartati], [4, 5])
        self.assertIn("oggetto", e.scartati[1]["motivo"])

        e = self._importa("ordini_lavoro", _csv(["id", "contratto", "numero", "importo"], ["500", "100", "1", "300"]))
        self.assertEqual(e.creati, 1)
        e = self._importa("contratto_ruoli", _csv(["id", "contratto", "ruolo", "persona"], ["600", "B1", "RUP", "Rossi"]))
        self.assertEqual(len(e.scartati), 1)  # tipo di ruolo RUP non importato

        async def verifica(db, ente):
            contratti = {c.nocobase_id: c for c in await db.scalars(select(Contratto))}
            ap, aq = contratti["100"], contratti["101"]
            codici = {c.id: c.ccnn for c in await db.scalars(select(CodiceAppalti))}
            return {
                "padre": ap.parent_id == aq.id,
                "codici": (codici.get(ap.codice_id), codici.get(aq.codice_id)),
                "anno_ap": ap.anno,
                "importo": ap.importo_aggiudicato,
                "extra": ap.dati_extra,
                "operatore": ap.operatore_id is not None and ap.operatore_id == aq.operatore_id,
                "odl": [(o.numero, o.contratto_id == ap.id) for o in await db.scalars(select(OrdineLavoro))],
                "ruoli": len((await db.scalars(select(ContrattoRuolo))).all()),
                "tipi": sorted(t.macro for t in await db.scalars(select(TipoContratto))),
            }

        v = self._esegui(verifica)
        self.assertTrue(v["padre"])
        self.assertEqual(v["codici"], ("CC06", "CC05"))
        self.assertIsNone(v["anno_ap"])
        self.assertEqual(v["importo"], Decimal("1000.50"))
        self.assertEqual(v["extra"], {"colonna_nuova": "x"})
        self.assertTrue(v["operatore"])
        self.assertEqual(v["odl"], [(1, True)])
        self.assertEqual(v["ruoli"], 0)
        self.assertEqual(v["tipi"], ["accordo_quadro", "affidamento", "contratto_applicativo"])

        # reimportazione: aggiorna, non duplica
        e = self._importa("operatori", _csv(["id", "ragione_sociale", "partita_iva", "comune"], ["10", "Edil S.r.l.", "", "Forlì"]))
        self.assertEqual((e.creati, e.aggiornati), (0, 1))
        operatori = self._esegui(lambda db, _: db.scalars(select(OperatoreEconomico)))
        operatori = list(operatori)
        self.assertEqual(len(operatori), 1)
        self.assertEqual((operatori[0].ragione_sociale, operatori[0].partita_iva, operatori[0].comune),
                         ("Edil S.r.l.", "01234567890", "Forlì"))  # fmt: skip


if __name__ == "__main__":
    unittest.main()
