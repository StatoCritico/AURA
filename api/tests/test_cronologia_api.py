"""Cronologia del contratto via HTTP (GET /api/v1/contratti/contratti/<id>/cronologia) sul
campione di NocoBase in SQLite (common/nocobase/prova.py) e su una cartella CONTRATTI temporanea:
fonte sempre presente, conflitto tra il campo data_inizio e la data nel nome del verbale di
consegna, date parziali, lacune con la soglia, scadenze indicative, ordini di lavoro e storico
come fonti, apertura del documento di una fonte (e rifiuto dei percorsi fuori cartella),
esportazione CSV, contratto senza cartella, ente diverso.
    cd api/tests && python test_cronologia_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]

from test_contratti_api import ALTRO, _Base  # noqa: E402

CARTELLA = "25/L/25L07_DV_CaldaiaRiccione"  # percorso_cartella del contratto 1 del campione
DOCUMENTI = {
    "47_Consegna/2025-04-10 Verbale di consegna.pdf": b"%PDF-1.4 prova",
    "23_Aggiudicazione/Determina di affidamento 14-03-2025.pdf": b"x",
    "49_Contab/SAL 1 luglio 2025.pdf": b"x",
    "54_Ultimazione/2026-02-20 Certificato di ultimazione.pdf": b"x",
    "02_Normativa/2019-01-01 Circolare.pdf": b"x",
}


class CronologiaApi(_Base):
    @classmethod
    def setUpClass(cls):
        cls.archivio = tempfile.TemporaryDirectory()
        cls._prima = os.environ.get("AURA_ARCHIVIO_CONTRATTI")
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls.archivio.name
        for nome, contenuto in DOCUMENTI.items():
            p = Path(cls.archivio.name) / CARTELLA / nome
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(contenuto)
        (Path(cls.archivio.name) / "segreto.txt").write_text("fuori dalla cartella del contratto")
        super().setUpClass()
        asyncio.run(cls._lettore())

    @classmethod
    async def _lettore(cls):
        """Utente «lettore» nel gruppo Visitatori con «Mostra» (sola consultazione) su Contratti."""
        from auth import password as pw
        from common import gruppi as G
        from common.models import Ente, GruppoVoce, Ruolo, User
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from test_contratti_api import PASSWORD

        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as db:
            ente = (await db.scalars(select(Ente).where(Ente.codice == "ausl"))).one()
            gruppi = await G.assicura_gruppi(db, ente.id)
            visitatori = gruppi["VISITATORI"]
            for voce in G.foglie_di("contratti"):
                gv = await db.get(GruppoVoce, (visitatori.id, voce))
                if gv is None:
                    db.add(GruppoVoce(gruppo_id=visitatori.id, voce=voce, permesso=G.MOSTRA))
                else:
                    gv.permesso = G.MOSTRA
            u = User(ente_id=ente.id, username="lettore", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                     ruoli=[Ruolo.REDATTORE])  # fmt: skip
            G.assegna(u, visitatori)
            db.add(u)
            await db.commit()
        await motore.dispose()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.archivio.cleanup()
        if cls._prima is None:
            os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        else:
            os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls._prima

    def test_cronologia_completa(self):
        c = self._client()
        self._invia(c, "post", "/contratti/1/ordini", {"numero": 1, "oggetto": "Sostituzione", "data_emissione": "2025-05-05"}, 201)
        self._invia(c, "put", "/contratti/1", {"importo": 39000})  # storico (trigger) sull'importo
        r = self._get(c, "/contratti/1/cronologia")
        self.assertTrue(r["cartella"]["trovata"], r["cartella"])
        self.assertEqual(r["cartella"]["documenti"], 4)  # 02_Normativa esclusa (cartelle v06)
        eventi = r["eventi"]
        # nessun evento senza fonte, e ogni fonte dice dove guardare
        for e in eventi:
            self.assertTrue(e["fonti"], e)
            for f in e["fonti"]:
                if f["tipo"] == "campo":
                    self.assertTrue(f["tabella"] and f["campo"], f)
                elif f["tipo"] == "file":
                    self.assertTrue(f["percorso"], f)
        per_tipo = {}
        for e in eventi:
            per_tipo.setdefault(e["tipo"], []).append(e)
        # conflitto: contratti.data_inizio 1/4/2025, verbale di consegna 10/4/2025
        (inizio,) = per_tipo["inizio"]
        self.assertEqual([v["data"] for v in inizio["conflitto"]], ["2025-04-01", "2025-04-10"])
        self.assertEqual({f["tipo"] for f in inizio["fonti"]}, {"campo", "file"})
        self.assertEqual(r["riepilogo"]["conflitti"], 1)
        # determina: campo e file concordano -> un evento, due fonti, nessun conflitto
        (aff,) = per_tipo["affidamento"]
        self.assertEqual((aff["data"], aff["conflitto"], len(aff["fonti"])), ("2025-03-14", None, 2))
        self.assertIn("n. 1234", aff["descrizione"])
        # data parziale: SAL di luglio 2025 resta al mese
        (sal,) = per_tipo["sal"]
        self.assertEqual((sal["data"], sal["precisione"], sal["data_testo"]), ("2025-07", "mese", "luglio 2025"))
        # ordine di lavoro e storico come fonti strutturate
        self.assertTrue(any(f["tabella"] == "ordini_lavoro" for e in per_tipo["ordine"] for f in e["fonti"]))
        self.assertTrue(any("Importo" in e["descrizione"] for e in per_tipo["modifica"]))
        # scadenze indicative dall'ultimazione (20/2/2026)
        self.assertEqual(sorted(e["data"] for e in per_tipo["scadenza"]), ["2026-05-20", "2026-08-20"])
        self.assertTrue(all(e["indicativa"] for e in per_tipo["scadenza"]))
        # lacune: dal SAL (luglio 2025) all'ultimazione (febbraio 2026) con la soglia predefinita
        self.assertTrue(any(l["dal"] == "2025-07-31" and l["al"] == "2026-02-20" for l in r["lacune"]), r["lacune"])
        self.assertEqual(r["soglia_lacune"], 90)
        senza = self._get(c, "/contratti/1/cronologia", soglia_lacune=3650)
        self.assertEqual(senza["lacune"], [])
        self._get(c, "/contratti/1/cronologia", 422, soglia_lacune=2)
        self._get(c, "/contratti/1/cronologia", 422, formato="pdf")
        self.assertTrue(r["avvertenza"])

    def test_documento_della_fonte(self):
        c = self._client()
        r = c.get("/api/v1/contratti/contratti/1/cronologia/file", base_url="http://aura.example.it",
                  query_string={"percorso": "47_Consegna/2025-04-10 Verbale di consegna.pdf"})  # fmt: skip
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, b"%PDF-1.4 prova")
        self.assertIn("inline", r.headers["Content-Disposition"])
        for cattivo in ("../../../../segreto.txt", "/etc/passwd", "47_Consegna/manca.pdf", ""):
            r = c.get("/api/v1/contratti/contratti/1/cronologia/file", base_url="http://aura.example.it",
                      query_string={"percorso": cattivo})  # fmt: skip
            self.assertIn(r.status_code, (404, 422), cattivo)

    def test_csv_e_senza_cartella(self):
        c = self._client()
        r = c.get("/api/v1/contratti/contratti/1/cronologia", base_url="http://aura.example.it", query_string={"formato": "csv"})
        self.assertEqual(r.status_code, 200)
        testo = r.get_data(as_text=True)
        self.assertTrue(testo.lstrip("﻿").startswith("Data;Precisione;Tipo"))
        self.assertIn("Verbale di consegna", testo)
        # contratto 5: nessuna cartella, nessun dato datato -> cronologia vuota con l'avviso
        r = self._get(c, "/contratti/5/cronologia")
        self.assertFalse(r["cartella"]["trovata"])
        self.assertTrue(r["avvisi"])
        self.assertEqual(r["eventi"], [])
        self._get(c, "/contratti/999/cronologia", 404)

    def test_docx_con_il_convertitore(self):
        from unittest import mock

        from common.documenti import DocumentiClient

        ricevuto = {}

        async def converti(_self, contenuto, nome, formato):
            ricevuto.update(html=contenuto.decode(), formato=formato)
            return b"DOCX"

        c = self._client()
        with mock.patch.object(DocumentiClient, "converti", converti):
            r = c.get("/api/v1/contratti/contratti/1/cronologia", base_url="http://aura.example.it",
                      query_string={"formato": "docx"})  # fmt: skip
        self.assertEqual((r.status_code, r.data, ricevuto["formato"]), (200, b"DOCX", "docx"))
        self.assertIn("Conflitti tra le fonti", ricevuto["html"])
        self.assertIn("cronologia_25L07.docx", r.headers["Content-Disposition"])

    def test_mostra_sola_consultazione(self):
        """Con «Mostra» la cronologia si consulta; esportazioni e documenti chiedono «Usa»."""
        from test_contratti_api import PASSWORD

        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url="http://aura.example.it", json={"username": "lettore", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(self._get(c, "/contratti/1/cronologia")["eventi"])
        self._get(c, "/contratti/1/cronologia", 403, formato="csv")
        r = c.get("/api/v1/contratti/contratti/1/cronologia/file", base_url="http://aura.example.it",
                  query_string={"percorso": "47_Consegna/2025-04-10 Verbale di consegna.pdf"})  # fmt: skip
        self.assertEqual(r.status_code, 403)
        self.assertIn("Mostra", r.get_json()["errore"] if "errore" in (r.get_json() or {}) else r.get_data(as_text=True))

    def test_altro_ente(self):
        c = self._client(ALTRO)
        r = c.get("/api/v1/contratti/contratti/1/cronologia", base_url=ALTRO)
        self.assertIn(r.status_code, (403, 404))


if __name__ == "__main__":
    unittest.main()
