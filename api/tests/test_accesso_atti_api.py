"""Accesso agli atti via HTTP (31/12/2026), dati inventati in SQLite: registro, termini, controinteressati, fascicolo con i permessi, copia oscurata, bozze.

    cd api/tests && python test_accesso_atti_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_affitti_api import AffittiApi
from test_patrimonio_api import ENTE

import common.accesso_atti.modelli  # noqa: F401 - le tabelle prima di create_all
from common.accesso_atti.scadenze import scadenze
from common.dati_ente.modelli import Contratto, Operatore, Rup
from common.models import AuditLog, Ente, TestoDocumento, User
from common.tests.test_accesso_atti import pdf

A = "/api/v1/accesso-atti"
OGGI = date.today()
_Base = type("_Base", (AffittiApi,), {n: None for n in dir(AffittiApi) if n.startswith("test_")})


class Modello:
    """Il modello finto trova solo il nome."""

    max_caratteri_atto = 10_000

    async def trova_dati_personali(self, prompt, *, interattiva=False):
        return SimpleNamespace(dati=[SimpleNamespace(categoria="NOME", testo="Mario Rossi", motivo="persona")] if "Mario Rossi" in prompt else [])

    async def close(self):
        pass


class Documenti:
    async def converti(self, contenuto, nome, formato):
        self.ultimo = (contenuto, nome, formato)
        return pdf([(0, ["Il tecnico Mario Rossi firma la relazione"])]) if formato == "pdf" else b"documento"

    async def close(self):
        pass


class AccessoAttiApi(_Base):
    def setUp(self):
        super().setUp()
        self.permessi({"atti.accesso": "usa"})
        self.app = self.c.application
        self.app.state.llm, self.app.state.documenti = Modello(), Documenti()
        self.radice = Path(self.cartella.name) / "CONTRATTI"
        cartella = self.radice / "26" / "L" / "26L99_XX_Tetto"
        cartella.mkdir(parents=True)
        self.pdf = pdf([(0, ["Il signor Mario Rossi, RSSMRA80A01H501U, abita qui", "Il contratto vale mille euro"]), (0, [])])
        (cartella / "offerta.pdf").write_bytes(self.pdf)
        for nome in ("relazione.docx", "conti.xlsx"):
            (cartella / nome).write_bytes(b"PK finto")
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice)})
        env.start()
        self.addCleanup(env.stop)

        ente = asyncio.run(self._prepara())
        self.scrivi(Operatore(id=902, denominazione="Alfa Prova srl", tipo="impresa", pec="alfa@pec.example.it"),
                    Contratto(id=901, codice="26L99", anno=2026, categoria="L", progressivo=99, oggetto_breve="Tetto", titolo="Tetto", operatore_id=902, rup_email="rup@ente.example.it",
                              data_avvio_procedura=date(2026, 1, 10)),
                    *(TestoDocumento(id=i, ente_id=ente, chiave=i, origine="contratti", contratto_id=c, fase="10_Offerte", percorso=f"26/L/26L99_XX_Tetto/{n}", nome=n, formato=n.split(".")[1], stato="indicizzato")
                      for i, c, n in (("d1", "901", "offerta.pdf"), ("d2", "901", "relazione.docx"), ("d3", "901", "conti.xlsx"), ("d4", "902", "altro.pdf"))))  # fmt: skip

    async def _prepara(self, email="rup@ente.example.it") -> str:
        motore = create_async_engine(self.url)
        async with AsyncSession(motore) as s:
            ente = await s.scalar(select(Ente.id).where(Ente.codice == "ausl"))
            await s.execute(update(User).where(User.ente_id == ente).values(email=email))
            await s.execute(delete(Rup).where(Rup.email == "rup@ente.example.it"))
            s.add(Rup(nome="Ada Prova", email="rup@ente.example.it", attivo=True))
            await s.commit()
        await motore.dispose()
        return ente

    def put(self, percorso, corpo, stato=200):
        return self.ok(self.c.put(percorso, base_url=ENTE, json=corpo), stato)

    def nuova(self, **k):
        dati = {"tipo": "civico_generalizzato", "richiedente": "Giulia Richiedente", "data": (OGGI - timedelta(days=5)).isoformat(), "contratto_id": 901, "oggetto": "Offerta tecnica", **k}
        return dati, self.post(A, dati, 201)

    def test_percorso(self):
        dati, r = self.nuova()
        id_ = r["richiesta"]["id"]
        self.assertEqual((r["richiesta"]["numero"], r["richiesta"]["giorni"], r["richiesta"]["contratto"]), (1, 25, "26L99 – Tetto"))
        self.assertEqual([p["nome"] for p in r["proposti"]], ["Alfa Prova srl"])
        r = self.post(f"{A}/{id_}/controinteressati", {k: r["proposti"][0][k] for k in ("nome", "contatti")}, 201)
        self.assertEqual(r["proposti"], [])
        r = self.post(f"{A}/{id_}/lettere", {"tipo": "controinteressati"}, 201)
        self.assertIn("alfa@pec.example.it", r["lettere"][0]["testo"])
        c = r["controinteressati"][0]
        ieri = (OGGI - timedelta(days=1)).isoformat()
        r = self.put(f"{A}/controinteressati/{c['id']}", {"nome": c["nome"], "comunicazione": ieri, "ricevuta": ieri})
        self.assertEqual((r["richiesta"]["giorni"], r["richiesta"]["sospeso"]), (35, True))
        self.put(f"{A}/{id_}", {**dati, "stato": "Conclusa"}, 422)
        self.put(f"{A}/{id_}", {**dati, "esito": "Diniego"}, 422)
        r = self.put(f"{A}/{id_}", {**dati, "stato": "Conclusa", "esito": "Diniego", "esito_motivo": "Segreti tecnici", "esito_data": OGGI.isoformat()})
        r = self.post(f"{A}/{id_}/lettere", {"tipo": "diniego"}, 201)
        lettera = r["lettere"][-1]
        self.assertIn("Segreti tecnici", lettera["testo"])
        self.put(f"{A}/lettere/{lettera['id']}", {"titolo": "Diniego", "testo": "Testo corretto"})
        self.assertEqual(self.c.get(f"{A}/lettere/{lettera['id']}/file", base_url=ENTE).data, b"documento")
        self.assertIn(b"Testo corretto", self.app.state.documenti.ultimo[0])
        self.ok(self.c.delete(f"{A}/{id_}", base_url=ENTE), 409)

    def test_copia_oscurata(self):
        from pypdf import PdfReader

        _, r = self.nuova()
        id_ = r["richiesta"]["id"]
        self.assertEqual({d["nome"] for d in self.get(f"{A}/{id_}/fascicolo")["documenti"]}, {"offerta.pdf", "relazione.docx", "conti.xlsx"})
        self.post(f"{A}/{id_}/documenti", {"documenti": ["d4"]}, 404)  # di un altro contratto
        doc = {d["nome"]: d for d in self.post(f"{A}/{id_}/documenti", {"documenti": ["d1", "d2", "d3"]}, 201)["documenti"]}
        self.post(f"{A}/documenti/{doc['conti.xlsx']['id']}/oscuramento", {}, 422)
        self.put(f"{A}/documenti/{doc['conti.xlsx']['id']}", {"decisione": "oscurato"}, 422)
        via = f"{A}/documenti/{doc['offerta.pdf']['id']}"
        v = self.post(f"{via}/oscuramento")
        self.assertEqual([p["senza_testo"] for p in v["pagine"]], [False, True])
        self.post(f"{via}/copia", {}, 409)
        self.post(f"{via}/oscuramento/pagine/1")
        v = self.post(f"{via}/oscuramento/pagine/2")
        self.assertEqual({(d["categoria"], d["testo"]) for d in v["dati"]}, {("NOME", "Mario Rossi"), ("CODICE_FISCALE", "RSSMRA80A01H501U")})
        self.post(f"{via}/copia", {}, 409)  # niente è confermato
        v = self.put(f"{via}/oscuramento", {"dati": {d["id"]: True for d in v["dati"]}, "aggiungi": "mille euro"})
        self.post(f"{via}/copia", {}, 409)  # la pagina senza testo
        self.put(f"{via}/oscuramento", {"escluse": [2]})
        self.assertEqual(self.post(f"{via}/copia"), {"pagine": 1, "coperte": 3, "copia_il": mock.ANY})
        copia = self.c.get(f"{via}/copia", base_url=ENTE)
        self.assertEqual(PdfReader(io.BytesIO(copia.data)).pages[0].extract_text().strip(), "")
        self.assertNotIn(b"Rossi", copia.data)
        self.put(f"{via}/oscuramento", {"escluse": []})  # scelte cambiate: la copia non vale più
        self.get(f"{via}/copia", 404)
        (self.radice / "26/L/26L99_XX_Tetto/offerta.pdf").write_bytes(self.pdf + b"%")
        self.put(f"{via}/oscuramento", {"escluse": [2]})
        self.post(f"{via}/copia", {}, 409)  # l'originale è cambiato
        word = self.post(f"{A}/documenti/{doc['relazione.docx']['id']}/oscuramento")
        self.assertEqual(len(word["pagine"]), 1)
        registro = asyncio.run(self._registro())
        self.assertIn("COPIA_OSCURATA", registro)
        self.assertNotIn("Rossi", registro)
        self.assertNotIn("Richiedente", registro)

    async def _registro(self) -> str:
        motore = create_async_engine(self.url)
        async with AsyncSession(motore) as s:
            r = str([(x.azione, x.dettaglio) for x in (await s.scalars(select(AuditLog).where(AuditLog.entita == "accesso_atti"))).all()])
        await motore.dispose()
        return r

    def test_permessi(self):
        _, r = self.nuova()
        id_ = r["richiesta"]["id"]
        d = self.post(f"{A}/{id_}/documenti", {"documenti": ["d1"]}, 201)["documenti"][0]
        asyncio.run(self._prepara("altro@ente.example.it"))  # l'utente non è più il RUP del contratto
        self.assertEqual(self.get(f"{A}/{id_}/fascicolo")["documenti"], [])
        self.assertNotIn("offerta.pdf", str(self.get(f"{A}/{id_}")))
        self.post(f"{A}/documenti/{d['id']}/oscuramento", {}, 404)
        self.permessi({"atti.accesso": "mostra"})
        self.get(A)
        self.post(A, {}, 403)
        self.get(f"{A}/documenti/{d['id']}/copia", 403)
        self.permessi({"atti.accesso": "inattivo", "atti.miei_atti": "usa"})
        self.get(A, 403)

    def test_scadenzario_senza_nomi(self):
        self.nuova()
        ente = self.ente()

        async def leggi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                r = await scadenze(s, s, ente, 30), await scadenze(s, s, ente, 5)
            await motore.dispose()
            return r

        entro30, entro5 = asyncio.run(leggi())
        self.assertEqual((len(entro30), entro5), (1, []))
        self.assertEqual((entro30[0].oggetto, entro30[0].peso), (f"Richiesta 1/{(OGGI - timedelta(days=5)).year}, contratto 26L99", "alto"))
        self.assertNotIn("Giulia", str(entro30))


del AffittiApi, _Base

if __name__ == "__main__":
    unittest.main()
