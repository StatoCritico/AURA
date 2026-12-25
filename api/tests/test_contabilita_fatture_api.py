"""Contabilità via HTTP: fatture (caricamento, conferma del PDF, quote, stati, pagamenti, scadenzario, esportazioni) e quadro
economico (versioni, avanzamento, quadratura con due SAL e una variante, foglio Excel, vista d'insieme), permessi, altri enti.

    cd api/tests && python test_contabilita_fatture_api.py
"""

from __future__ import annotations

import asyncio
import io
import re
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import Workbook, load_workbook  # noqa: E402
from sqlalchemy import delete, select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.contabilita.modelli import Certificato, Sal  # noqa: E402
from common.models import Gruppo, GruppoVoce, User  # noqa: E402
from common.nocobase.modelli import Cig, Contratto, Operatore  # noqa: E402
from common.tests import fatture_finte as X  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

B = "/api/v1/contabilita"


class DocumentiFinti:
    async def converti(self, contenuto, nome, formato):
        return b"%PDF-finto " + formato.encode()

    async def close(self):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        asyncio.run(cls._dati())
        cls.permesso("usa")
        cls.app = create_app(Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
                                      secondo_fattore_amministratori=False))  # fmt: skip
        cls.app.state.llm = None
        cls.app.state.documenti = DocumentiFinti()

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    async def _dati(cls):
        """Due contratti del campione con importi, operatore e CIG inventati."""
        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as s:
            impresa = Operatore(denominazione="Impresa Esempio S.r.l.", tipo="impresa", partita_iva=X.PIVA_IMPRESA)
            s.add(impresa)
            await s.flush()
            ids = (await s.execute(text("SELECT id FROM contratti WHERE padre_id IS NULL AND categoria <> 'U' ORDER BY id LIMIT 2"))).scalars().all()
            for i, codice in zip(ids, (X.CIG1, X.CIG2), strict=True):
                await s.execute(update(Contratto).where(Contratto.id == i).values(operatore_id=impresa.id, cig=codice, natura="lavori"))
                s.add(Cig(contratto_id=i, cig=codice, stato="attivo", tipo="principale"))
            await s.execute(update(Contratto).where(Contratto.id == ids[0]).values(
                importo=100000, importo_base=110000, importo_sicurezza=5000, iva_percentuale=22, importo_incentivi=None, importo_opzioni=None, cup=X.CUP1))  # fmt: skip
            await s.commit()
            cls.c1, cls.c2 = ids
        await motore.dispose()

    @classmethod
    def permesso(cls, livello: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("contabilita", "procedimento"))
                await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE 'contabilita.%' OR voce LIKE 'procedimento.%'"), {"p": livello})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    async def _utente(self, gruppo):
        """Gruppo e ruolo dell'utente di prova."""
        motore = create_async_engine(self.url)
        async with AsyncSession(motore) as s:
            for u in (await s.scalars(select(User).where(User.username == "tecnico"))).all():
                g = await s.scalar(select(Gruppo).where(Gruppo.ente_id == u.ente_id, Gruppo.codice == gruppo))
                await s.execute(delete(GruppoVoce).where(GruppoVoce.gruppo_id == g.id, GruppoVoce.voce == "contabilita.fatture"))
                s.add(GruppoVoce(gruppo_id=g.id, voce="contabilita.fatture", permesso="usa"))
                u.gruppo_id, u.ruoli = g.id, ["ADMIN", "REDATTORE"] if gruppo == "ADMIN" else ["REDATTORE"]
            await s.commit()
        await motore.dispose()

    def _client(self, dominio=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=dominio, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.dominio = dominio
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:2000])
        return r.get_json()

    def get(self, c, p, atteso=200, **q):
        return self._ok(c.get(B + p, base_url=self.dominio, query_string=q), atteso)

    def invia(self, c, metodo, p, corpo=None, stato=200):
        return self._ok(getattr(c, metodo)(B + p, base_url=self.dominio, json=corpo or {}), stato)

    def carica(self, c, *file, stato=200, **campi):
        return self._ok(c.post(B + "/fatture/carica", base_url=self.dominio, data={"file": [(io.BytesIO(b), n) for b, n in file], **campi}), stato)


class Fatture(Base):
    def test_1_caricamento_multiplo_e_scheda(self):
        c = self._client()
        r = self.carica(c, (X.semplice(), "IT1_1.xml"), (X.metadati("IT1_1.xml", "555"), "IT1_1_MT.xml"), (X.lotto(), "lotto.xml"), (b"boh", "x.txt"),
                        (X.firma(X.parcella()), "p.xml.p7m"))  # fmt: skip
        self.assertEqual(r["conteggi"], {"nuova": 4, "scartata": 2})
        self.assertEqual([e["contratti"][0]["id"] if e["contratti"] else None for e in r["esiti"] if e["esito"] == "nuova"], [self.c1, self.c1, self.c2, None])
        f = self.get(c, f"/fatture/{r['esiti'][0]['fattura_id']}")
        self.assertEqual((f["imponibile"], f["identificativo_sdi"], f["quote"][0]["proposta"], f["split_payment"], f["netto_a_pagare"]), ("10000.00", "555", False, True, "10000.00"))
        self.assertNotIn(X.IBAN, str(f))
        self.assertEqual(self.carica(c, (X.semplice(), "di nuovo.xml"))["conteggi"], {"invariata": 1})
        e = self.get(c, "/fatture")
        self.assertEqual((e["totale"], e["somme"]["imponibile"]), (4, "12240.00"))
        self.assertEqual([x["numero"] for x in self.get(c, "/fatture", q=X.CIG2.lower())["fatture"]], ["L/2"])
        self.assertEqual([x["numero"] for x in self.get(c, "/fatture", senza_contratto=1)["fatture"]], ["7"])
        self.assertEqual(self.get(c, "/fatture", contratto_id=self.c1)["totale"], 2)
        self.assertEqual(self.get(c, "/fatture", scadute=1)["totale"], 4)
        self.assertEqual(self.get(c, "/fatture", q="studio", dal="2026-02-01", al="2026-02-28", stato="ricevuta")["totale"], 1)
        self.get(c, "/fatture", 422, stato="boh")
        # file
        r = c.get(f"{B}/fatture/{f['id']}/originale", base_url=ENTE)
        self.assertEqual((r.status_code, r.data), (200, X.semplice()))
        self.assertEqual(c.get(f"{B}/fatture/{f['id']}/pdf", base_url=ENTE).status_code, 404)
        r = c.get(f"{B}/fatture/{f['id']}/riepilogo", base_url=ENTE)
        self.assertEqual((r.status_code, r.data[:5]), (200, b"%PDF-"))
        r = c.get(f"{B}/fatture/{f['id']}/riepilogo?formato=xlsx", base_url=ENTE)
        celle = [v for riga in load_workbook(io.BytesIO(r.data)).active.iter_rows(values_only=True) for v in riga if v is not None]
        self.assertIn("Lavori di manutenzione", celle)
        # conferma dell'abbinamento, note e scadenza; i dati dell'XML non si cambiano
        f = self.invia(c, "post", f"/fatture/{f['id']}/conferma-abbinamento")
        self.assertFalse(f["quote"][0]["proposta"])
        f = self.invia(c, "put", f"/fatture/{f['id']}", {"note": "vista", "data_scadenza": "2030-01-01", "numero": "altro", "imponibile": "1"})
        self.assertEqual((f["note"], f["data_scadenza"], f["numero"], f["imponibile"]), ("vista", "2030-01-01", "12/PA", "10000.00"))
        # esportazioni
        r = c.get(B + "/fatture/esporta?formato=csv", base_url=ENTE)
        self.assertIn("10000,00", r.data.decode("utf-8-sig"))
        self.assertEqual(c.get(B + "/fatture/esporta", base_url=ENTE).status_code, 200)
        s = self.get(c, "/fatture/scadenzario")
        self.assertEqual({x["codice"]: x["fatture"] for x in s["fasce"]}, {"scadute": 3, "7": 0, "30": 0, "oltre": 1, "senza": 0})
        self.assertEqual(c.get(B + "/fatture/scadenzario/esporta?formato=csv", base_url=ENTE).status_code, 200)

    def test_2_quote_stati_e_pagamenti(self):
        c = self._client()
        i = self.carica(c, (X.semplice("Q1", imponibile="1000.00"), "q.xml"))["esiti"][0]["fattura_id"]
        p = f"/fatture/{i}"
        self.invia(c, "put", p + "/quote", {"quote": [{"contratto_id": self.c1, "imponibile": "1000,01"}]}, 422)
        self.invia(c, "put", p + "/quote", {"quote": [{"contratto_id": 999999, "imponibile": "1"}]}, 404)
        self.invia(c, "put", p + "/quote", {"quote": [{"contratto_id": self.c1, "imponibile": "1", "certificato_id": "x"}]}, 422)
        f = self.invia(c, "put", p + "/quote", {"quote": [{"contratto_id": self.c1, "imponibile": "333,33"}, {"contratto_id": self.c2, "imponibile": "666.67"}]})
        self.assertEqual([q["iva"] for q in f["quote"]], ["73.33", "146.67"])
        self.invia(c, "post", p + "/stato", {"stato": "rifiutata", "motivo": "importo diverso dal SAL"}, 422)
        self.invia(c, "post", p + "/stato", {"stato": "contestata"}, 422)
        f = self.invia(c, "post", p + "/stato", {"stato": "contestata", "motivo": "Manca il riferimento al SAL"})
        self.assertEqual((f["stato"], f["dati"]["storia_stati"][0]["da"]), ("contestata", "ricevuta"))
        self.invia(c, "post", p + "/stato", {"stato": "liquidata"})
        self.invia(c, "post", p + "/pagamenti", {"data": "2026-05-01", "importo": "0"}, 422)
        f = self.invia(c, "post", p + "/pagamenti", {"data": "2026-05-01", "importo": "400", "riferimento": "M1"}, 201)
        self.assertEqual((f["stato"], f["resta"]), ("liquidata", "600.00"))
        self.invia(c, "post", p + "/pagamenti", {"data": "2026-05-01", "importo": "400", "riferimento": "M1"}, 409)
        f = self.invia(c, "post", p + "/pagamenti", {"data": "2026-05-02", "importo": "600"}, 201)
        self.assertEqual((f["stato"], f["resta"]), ("pagata", "0.00"))
        self.assertEqual(c.delete(f"{B}{p}/pagamenti/{f['pagamenti'][0]['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(self.get(c, p)["stato"], "liquidata")
        self.assertEqual(c.delete(B + p, base_url=ENTE).status_code, 204)
        self.get(c, p, 404)
        self.assertEqual(self.carica(c, (X.semplice("Q1", imponibile="1000.00"), "q.xml"))["conteggi"], {"nuova": 1})  # si può ricaricare
        s = self.get(c, f"/fatture/contratto/{self.c1}/scelte")
        self.assertEqual((s["certificati"], s["voci"]), ([], []))

    def test_3_pdf_e_a_mano(self):
        c = self._client()
        e = self.carica(c, (X.pdf(X.PDF_COMPLETO), "copia.pdf"))["esiti"][0]
        self.assertTrue(e["da_confermare"])
        f = self.get(c, f"/fatture/{e['fattura_id']}")
        # il nome del fornitore il PDF non lo etichetta: viene dall'anagrafica, con la partita IVA
        self.assertEqual((f["totale"], f["dati"]["lettura"]["mancano"], f["fornitore"]), ("2440.00", ["fornitore"], "Impresa Esempio S.r.l."))
        self.assertIn("2.440,00", f["dati"]["lettura"]["fonti"]["totale"])
        r = c.get(f"{B}/fatture/{f['id']}/pdf", base_url=ENTE)
        self.assertEqual((r.status_code, r.headers["Content-Disposition"].split(";")[0]), (200, "inline"))
        self.invia(c, "post", f"/fatture/{f['id']}/stato", {"stato": "verificata"}, 409)
        dati = {"numero": "45/2026", "data": "2026-04-15", "fornitore": "Impresa Esempio S.r.l.", "fornitore_piva": X.PIVA_IMPRESA, "imponibile": "2.000,00", "iva": "440",
                "totale": "2.500,00", "cig": [X.CIG1], "split_payment": True}  # fmt: skip
        r = self.invia(c, "put", f"/fatture/{f['id']}", dati, 409)
        self.assertTrue(r["detail"]["conferma"])
        self.invia(c, "put", f"/fatture/{f['id']}", {**dati, "totale": "2.440,00", "fornitore_piva": "01234567890"}, 422)
        self.invia(c, "put", f"/fatture/{f['id']}", {**dati, "totale": "2.440,00", "split_payment": None}, 422)
        f = self.invia(c, "put", f"/fatture/{f['id']}", {**dati, "totale": "2.440,00"})
        self.assertEqual((f["da_confermare"], f["netto_a_pagare"], len(f["quote"])), (False, "2000.00", 1))
        r = self.invia(c, "post", "/fatture", {**dati, "totale": "2.440,00"}, 409)
        self.assertEqual(r["detail"]["fattura_id"], f["id"])
        f = self.invia(c, "post", "/fatture", {**dati, "numero": "46", "totale": "2.440,00", "cig": [], "contratto_id": self.c2, "tipo_documento": "TD04"}, 201)
        self.assertEqual((f["segno"], f["quote"][0]["contratto_id"], f["origine"]), (-1, self.c2, "manuale"))
        # scansione: un messaggio chiaro, e si completa a mano
        self.assertIn("scansione", self.carica(c, (X.pdf(""), "s.pdf"))["esiti"][0]["messaggio"])

    def test_4_impostazioni_e_riabbina(self):
        c = self._client()
        self.assertEqual(self.get(c, "/fatture/impostazioni")["giorni_pagamento"], 60)
        i = self.carica(c, (X.semplice("I1", "2026-06-01", cig_=X.CIG3, cup=None, scadenza=None), "i.xml"))["esiti"][0]["fattura_id"]
        self.assertEqual(self.get(c, f"/fatture/{i}")["data_scadenza"], "2026-07-31")
        # i termini li cambiano solo Amministrativi e Admin
        self.invia(c, "put", "/fatture/impostazioni", {"giorni_pagamento": 30, "tolleranza": "1"}, 403)
        asyncio.run(self._utente("AMMINISTRATIVI"))
        self.invia(c, "put", "/fatture/impostazioni", {"giorni_pagamento": 60, "tolleranza": "-1"}, 422)
        # la partita IVA dell'ente sta in Dati per gli atti, e resta salvando gli altri dati
        asyncio.run(self._utente("ADMIN"))
        c = self._client()  # le sessioni aperte prima di diventare Admin non valgono più
        ente = lambda corpo, stato=200: self._ok(c.put("/api/v1/ente", base_url=self.dominio, json=corpo), stato)  # noqa: E731
        self.assertIn("non è valida", str(ente({"partita_iva": "12345678901"}, 422)))
        ente({"partita_iva": f"IT {X.PIVA_ESTRANEA}"})
        r = ente({"valori": {"tar_sezione": "Bologna", "partita_iva": "1"}})
        self.assertEqual((r["partita_iva"], r["valori"]["partita_iva"], r["valori"]["tar_sezione"]), (X.PIVA_ESTRANEA, X.PIVA_ESTRANEA, "Bologna"))
        self.assertEqual(self.get(c, "/fatture/impostazioni")["partita_iva"], X.PIVA_ESTRANEA)
        self.invia(c, "put", "/fatture/impostazioni", {"giorni_pagamento": 30, "fine_mese": True, "tolleranza": "2,00"})
        f = self.get(c, f"/fatture/{i}")
        self.assertEqual((f["data_scadenza"], f["dati"]["scadenza_fonte"]), ("2026-07-31", "30 giorni dalla data della fattura, fine mese"))
        self.assertIn("cessionario", [v["codice"] for v in f["controlli"]])  # la partita IVA dell'ente è un'altra
        ente({"partita_iva": X.PIVA_ENTE})
        self.invia(c, "put", "/fatture/impostazioni", {"giorni_pagamento": 30, "fine_mese": False, "scadenza_dal_file": True, "tolleranza": "1"})
        self.assertEqual(self.invia(c, "post", "/fatture/abbina")["abbinate"], 0)

        async def nuovo_cig():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                s.add(Cig(contratto_id=self.c2, cig=X.CIG3, stato="attivo", tipo="derivato"))
                await s.commit()
            await motore.dispose()

        asyncio.run(nuovo_cig())
        self.assertGreaterEqual(self.invia(c, "post", "/fatture/abbina")["abbinate"], 1)
        self.assertEqual(self.get(c, f"/fatture/{i}")["quote"][0]["contratto_id"], self.c2)

    def test_5_permessi_e_altro_ente(self):
        c = self._client()
        i = self.carica(c, (X.semplice("P1"), "p.xml"))["esiti"][0]["fattura_id"]
        self.permesso("mostra")
        try:
            c = self._client()
            self.get(c, "/fatture")
            self.get(c, f"/fatture/{i}")
            self.get(c, "/quadri/panoramica")
            self.carica(c, (X.semplice("P2"), "p.xml"), stato=403)
            for p in (f"/fatture/{i}/originale", "/fatture/esporta", "/quadri/panoramica/esporta", f"/contratti/{self.c1}/quadro/documento"):
                self.get(c, p, 403)
            self.invia(c, "post", f"/fatture/{i}/stato", {"stato": "verificata"}, 403)
            self.invia(c, "post", f"/contratti/{self.c1}/quadri", {}, 403)
        finally:
            self.permesso("usa")
        altro = self._client("http://altro.example.it")
        self.get(altro, f"/fatture/{i}", 404)
        self.get(altro, "/fatture", 404)
        self.get(altro, "/quadri/panoramica", 404)


class QuadroEconomico(Base):
    """Il caso di common/tests/test_contabilita_quadro.py dall'inizio alla fine: due SAL, una variante, fatture vere in XML."""

    def _sal(self):
        async def scrivi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                ente = (await s.execute(text("SELECT id FROM enti WHERE codice = 'ausl'"))).scalar_one()
                for n, totale, importo, ritenuta in ((1, 40000, 39800, 200), (2, 100000, 59700, 500)):
                    sal = Sal(ente_id=ente, contratto_id=self.c1, numero=n, data=date(2026, 2 + n, 1), totale=D(totale))
                    s.add(sal)
                    await s.flush()
                    s.add(Certificato(ente_id=ente, contratto_id=self.c1, sal_id=sal.id, numero=n, stato="emesso", importo=D(importo), ritenuta=D(ritenuta)))
                await s.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def test_caso_completo(self):
        c = self._client()
        u = f"/contratti/{self.c1}"
        z = self.get(c, u + "/quadro")
        self.assertEqual((z["quadri"], z["semaforo"], z["tipo_predefinito"]), ([], "non_verificabile", "lavori"))
        q1 = self.invia(c, "post", u + "/quadri", {"fase": "affidamento", "atto": "Atto di prova 1", "data": "2026-01-10"}, 201)
        voci = {v["codice"]: v for v in q1["voci"]}
        self.assertEqual((voci["A1"]["importo"], voci["A2"]["importo"], voci["ECO"]["importo"], voci["B5"]["importo"]), ("95000.00", "5000.00", "15000.00", None))
        self.assertEqual((q1["totali"]["contrattuale"], q1["totali"]["totale"]), ("100000.00", "140300.00"))  # 115.000 x 1,22
        q2 = self.invia(c, "post", u + "/quadri", {"fase": "variante", "da": q1["id"]}, 201)
        self.assertEqual((q2["nome"], q2["versione"], q2["vigente"]), ("Variante n. 1", 2, True))
        for v in q2["voci"]:
            v["importo"] = {"A1": "115.000,00", "ECO": "0"}.get(v["codice"], v["importo"])
        q2 = self.invia(c, "put", f"/quadri/{q2['id']}", {**q2, "importo_atto": "146400"})  # 120.000 x 1,22
        self.assertEqual(q2["totali"]["totale"], "146400.00")
        self.invia(c, "put", f"/quadri/{q2['id']}", {**q2, "voci": [q2["voci"][0], q2["voci"][0]]}, 422)
        self._sal()
        r = self.carica(c, (X.semplice("F1", "2026-03-05", "39800.00", sal=1), "1.xml"), (X.semplice("F2", "2026-04-05", "60000.00", sal=2), "2.xml"),
                        (X.semplice("NC1", "2026-04-20", "1000.00", tipo="TD04", collegata="F2"), "3.xml"))  # fmt: skip
        f1, f2, nc = (e["fattura_id"] for e in r["esiti"])
        self.assertEqual([self.get(c, f"/fatture/{x}")["quote"][0]["certificato"] for x in (f1, f2, nc)], ["Certificato n. 1", "Certificato n. 2", None])
        for x in (f1, f2, nc):
            self.invia(c, "post", f"/fatture/{x}/conferma-abbinamento")
            self.invia(c, "post", f"/fatture/{x}/stato", {"stato": "liquidata"})
        self.invia(c, "post", f"/fatture/{f1}/pagamenti", {"data": "2026-05-01", "importo": "39800", "riferimento": "1"}, 201)
        self.invia(c, "post", f"/fatture/{f2}/pagamenti", {"data": "2026-05-20", "importo": "30000", "riferimento": "2"}, 201)
        z = self.get(c, u + "/quadro")
        a = z["avanzamento"]
        self.assertEqual({k: D(a[k]) for k in ("affidato", "varianti", "aggiornato", "contabilizzato", "certificato", "fatturato", "liquidato", "pagato")},
                         {"affidato": 100000, "varianti": 20000, "aggiornato": 120000, "contabilizzato": 100000, "certificato": 99500, "fatturato": 98800,
                          "liquidato": 98800, "pagato": 69800})  # fmt: skip
        self.assertEqual({v["titolo"]: v["esito"] for v in z["quadratura"] if v["esito"] != "ok"}, {})
        # riepilogo: le fatture del contratto sono lavori, 98.800 su 120.000
        r = z["riepilogo"]
        self.assertEqual([(g["codice"], g["importo"], g["fatturato"], g["esito"]) for g in r["gruppi"]], [("lavori", "120000.00", "98800.00", "ok"), ("somme", None, "0", "non_verificabile")])
        self.assertEqual({(x["voce"], x["origine"]) for x in r["fatture"]}, {("A1", "contratto")})
        self.assertEqual({v["codice"]: v["esito"] for v in r["verifiche"]}, {"lavori": "ok", "iva": "ok", "voce": "attenzione"})
        # l'incarico del campione arriva dai ruoli: 8.900 in B8, che nel quadro è senza importo
        self.assertEqual([(x["voce"], x["importo"], x["da_ruolo"], x["conta"]) for x in z["collegati"]], [("B8", "8900.00", True, True)])
        self.assertEqual((z["semaforo"], z["confronto"][0]["differenza"]), ("ok", "20000.00"))
        # documenti e foglio
        for p in (f"/quadri/{q2['id']}/esporta?formato=pdf&confronto=1", u + "/quadro/documento?formato=ods"):
            self.assertEqual(c.get(B + p, base_url=ENTE).status_code, 200)
        self.assertEqual(c.get(B + u + "/quadro/documento?formato=xlsx", base_url=ENTE).status_code, 200)
        foglio = c.get(f"{B}/quadri/{q2['id']}/esporta?formato=xlsx&confronto=1", base_url=ENTE).data
        r = self._ok(c.post(f"{B}/quadri/{q2['id']}/importa", base_url=ENTE, data={"file": (io.BytesIO(foglio), "q.xlsx")}))
        self.assertEqual((r["applicata"], r["totali"]["totale"], [x["differenza"] for x in r["confronto"] if x["differenza"] not in (None, "0.00")]), (False, "146400.00", []))
        wb = Workbook()
        for riga in (["Codice", "Descrizione", "Importo", "Aliquota IVA"], ["A1", "Lavori", 1000, 0.22], ["B1", "Altro", "2.000,50", None]):
            wb.active.append(riga)
        b = io.BytesIO()
        wb.save(b)
        r = self._ok(c.post(f"{B}/quadri/{q1['id']}/importa", base_url=ENTE, data={"file": (io.BytesIO(b.getvalue()), "q.xlsx"), "conferma": "1"}))
        self.assertEqual((r["applicata"], r["totali"]["imponibile"], r["voci"][0]["aliquota_iva"], r["voci"][0]["contrattuale"]), (True, "3000.50", "22.00", True))
        self._ok(c.post(f"{B}/quadri/{q1['id']}/importa", base_url=ENTE, data={"file": (io.BytesIO(b"no"), "q.xlsx")}), 422)
        # versioni
        self.assertTrue(self.invia(c, "post", f"/quadri/{q1['id']}/vigente")["vigente"])
        self.assertEqual([q["vigente"] for q in self.get(c, u + "/quadro")["quadri"]], [True, False])
        self.assertEqual(c.delete(f"{B}/quadri/{q1['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual([(q["versione"], q["vigente"]) for q in self.get(c, u + "/quadro")["quadri"]], [(2, True)])
        # vista d'insieme
        p = self.get(c, "/quadri/panoramica", con_dati=1)
        self.assertEqual([(x["id"], x["fatturato"]) for x in p["contratti"]], [(self.c1, "98800.00")])
        self.assertEqual(p["somme"]["pagato"], "69800.00")
        tutti = self.get(c, "/quadri/panoramica")
        self.assertGreater(tutti["totale"], 1)
        self.assertEqual(self.get(c, "/quadri/panoramica", anno=1999)["totale"], 0)
        self.assertEqual(self.get(c, "/quadri/panoramica", q="impresa esempio")["totale"], 2)
        self.get(c, "/quadri/panoramica", 422, stato="boh")
        for formato in ("csv", "xlsx"):
            self.assertEqual(c.get(f"{B}/quadri/panoramica/esporta?formato={formato}", base_url=ENTE).status_code, 200)
        self.get(c, "/contratti/999999/quadro", 404)
        self._incarichi(c, u)

    def _incarichi(self, c, u):
        """Una parcella dell'incarico collegato va nelle somme a disposizione; la voce di una fattura si cambia dal riepilogo."""
        dai_ruoli = self.get(c, u + "/quadro")["collegati"]
        self.carica(c, (X.semplice("PARC", "2026-06-05", "3000.00", cig_=X.CIG2, cup=None), "p.xml"))
        self._ok(c.put(f"{B}{u}/collegati/{self.c2}", base_url=ENTE, json={"voce": "b8", "percentuale": "50"}), 204)
        z = self.get(c, u + "/quadro")
        x = next(x for x in z["collegati"] if x["id"] == self.c2)
        self.assertEqual((x["id"], x["voce"], x["percentuale"], x["conta"], x["fatture"]), (self.c2, "B8", "50.00", True, 1))
        p = next(f for f in z["riepilogo"]["fatture"] if f["numero"] == "PARC")
        self.assertEqual((p["gruppo"], p["voce"], p["importo"], p["origine"]), ("somme", "B8", "1500.00", "incarico"))
        self.assertIn("voce", [v["codice"] for v in z["riepilogo"]["verifiche"]])  # B8 nel quadro è senza importo
        for corpo, stato in (({"voce": "B8", "percentuale": "0"}, 422), ({"voce": "B8", "percentuale": "101"}, 422)):
            self._ok(c.put(f"{B}{u}/collegati/{self.c2}", base_url=ENTE, json=corpo), stato)
        self._ok(c.put(f"{B}{u}/collegati/999999", base_url=ENTE, json={}), 404)
        self._ok(c.put(f"{B}{u}/collegati/{self.c1}", base_url=ENTE, json={}), 422)
        f1 = next(f for f in z["riepilogo"]["fatture"] if f["numero"] == "F1")
        self._ok(c.put(f"{B}/quote/{f1['id']}/voce", base_url=ENTE, json={"voce": "B5"}), 204)
        r = self.get(c, u + "/quadro")["riepilogo"]
        self.assertEqual([x["fatturato"] for x in r["gruppi"]], ["59000.00", "41300.00"])
        self._ok(c.put(f"{B}/quote/{f1['id']}/voce", base_url=ENTE, json={}), 204)
        self._ok(c.put(f"{B}/quote/boh/voce", base_url=ENTE, json={}), 404)
        csv = c.get(f"{B}{u}/quadro/documento?formato=csv", base_url=ENTE)
        self.assertIn("PARC", csv.data.decode("utf-8-sig"))
        self.assertEqual(c.delete(f"{B}{u}/collegati/{self.c2}", base_url=ENTE).status_code, 204)
        self.assertEqual(self.get(c, u + "/quadro")["collegati"], dai_ruoli)


class QuadroPrimaDellAppalto(Base):
    def test_modello_foglio_e_collegamento(self):
        c = self._client()
        for tipo, codici in (("lavori", 22), ("servizi_forniture", 9)):
            r = c.get(f"{B}/quadri/modello?tipo={tipo}", base_url=ENTE)
            ws = load_workbook(io.BytesIO(r.data)).active
            righe = [x for x in ws.iter_rows(values_only=True) if re.fullmatch(r"[AB]\d+", str(x[0] or ""))]
            self.assertEqual(len(righe), codici)
        self.get(c, "/quadri/modello", 422, tipo="boh")
        # si compila il modello: 200.000 di lavori, 10.000 di sicurezza, 14.700 di imprevisti
        wb = load_workbook(io.BytesIO(c.get(f"{B}/quadri/modello", base_url=ENTE).data))
        ws = wb.active
        for riga in ws.iter_rows(min_row=1, max_row=60):
            if (x := {"A1": 200000, "A2": 10000, "B5": 14700}.get(riga[0].value)) is not None:
                riga[2].value, riga[3].value = x, 22
        b = io.BytesIO()
        wb.save(b)
        letto = self._ok(c.post(f"{B}/quadri/leggi-foglio", base_url=ENTE, data={"file": (io.BytesIO(b.getvalue()), "q.xlsx")}))
        self.assertEqual((len(letto["voci"]), letto["totali"]["imponibile"], letto["totali"]["contrattuale"]), (22, "224700.00", "210000.00"))
        voci = [{k: v[k] for k in ("codice", "sezione", "descrizione", "importo", "aliquota_iva", "contrattuale", "fonte")} for v in letto["voci"]]
        self.invia(c, "post", "/quadri", {"voci": voci}, 422)  # manca l'oggetto
        q = self.invia(c, "post", "/quadri", {"oggetto": "Rifacimento di una copertura", "cup": "", "voci": voci}, 201)
        self.assertEqual((q["contratto_id"], q["fase"], q["totali"]["totale"]), (None, "iniziale", "274134.00"))
        vuoto = self.invia(c, "post", "/quadri", {"oggetto": "Altro lavoro", "tipo": "servizi_forniture"}, 201)
        self.assertEqual(vuoto["voci"][0]["descrizione"], "Prestazioni o forniture da affidare")
        self.assertEqual({x["oggetto"] for x in self.get(c, "/quadri/liberi")["quadri"]}, {"Rifacimento di una copertura", "Altro lavoro"})
        self.invia(c, "put", f"/quadri/{q['id']}", {**{k: q[k] for k in ("nome", "tipo", "fase")}, "atto": "Atto di prova", "voci": voci})
        foglio = load_workbook(io.BytesIO(c.get(f"{B}/quadri/{q['id']}/esporta?formato=xlsx", base_url=ENTE).data)).active
        self.assertTrue(any(str(x.value).startswith("=SUM(") for r in foglio.iter_rows() for x in r))
        self.assertEqual(c.get(f"{B}/quadri/{q['id']}/esporta?formato=pdf", base_url=ENTE).status_code, 200)
        z = self.invia(c, "post", f"/quadri/{q['id']}/collega", {"contratto_id": self.c2})
        self.assertEqual((z["contratto_id"], z["versione"], z["vigente"]), (self.c2, 1, True))
        self.invia(c, "post", f"/quadri/{q['id']}/collega", {"contratto_id": self.c1}, 409)
        self.invia(c, "post", f"/quadri/{vuoto['id']}/collega", {"contratto_id": 999999}, 404)
        r = self.get(c, f"/contratti/{self.c2}/quadro")["riepilogo"]
        self.assertEqual({v["codice"]: v["esito"] for v in r["verifiche"]}, {"quadro": "attenzione", "lavori": "ok", "somme": "ok", "imprevisti": "ok"})
        self.assertEqual(c.delete(f"{B}/quadri/{vuoto['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(self.get(c, "/quadri/liberi")["quadri"], [])


if __name__ == "__main__":
    unittest.main()
