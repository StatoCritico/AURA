"""mcp-contabilita: protocollo, ente, strumenti, riservatezza, gestionale SIMULATO. SQLite, dati inventati, nessuna rete.
    cd mcp-contabilita/tests && python test_servizio.py
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-contabilita" / "src")]

import httpx  # noqa: E402
from sqlalchemy import event, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import servizio as SV  # noqa: E402
import common.contratti.modelli  # noqa: E402,F401 - ordini_lavoro in Base.metadata
import common.procedimento.modelli  # noqa: E402,F401 - procedimento_voci, letta dal riepilogo
from common import archivio  # noqa: E402
from common.contabilita import fatture as FT  # noqa: E402
from common.contabilita import modelli as M  # noqa: E402
from common.contabilita import strumenti as ST  # noqa: E402
from common.contabilita import xpwe  # noqa: E402
from common.contabilita.gestionale import soap as S  # noqa: E402
from common.contabilita.gestionale import wsdl as W  # noqa: E402
from common.contabilita.gestionale.modelli import CollegamentoContabile  # noqa: E402
from common.models import Base, Ente, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.db import azzera_cache  # noqa: E402
from common.dati_ente.modelli import Contratto  # noqa: E402
from common.tests import contabilita_gestionale_finto as F  # noqa: E402

CIG = "A00000000A"
CON_QUADRO = importlib.util.find_spec("common.contabilita.quadro_dati") is not None


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        azzera_cache()
        S._SESSIONI.clear()
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.g = F.Gestionale([("D1", "1", "05/11/2026", CIG, "1.220,00", "P")])
        async with self.S() as db:
            ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            c = (await db.scalars(select(Contratto).order_by(Contratto.id).limit(1))).one()
            c.cig, c.importo = CIG, Decimal("5000")
            self.ente, self.codice = ente.id, c.codice
            contenuto = F.fattura_xml("1", "2026-11-05", "1000.00", CIG).replace(b"Lavori di prova", b"Lavori, referente RSSMRA80A01H501U, conto IT60X0542811101000000123456")
            [e] = await FT.registra(db, ente.id, contenuto, "a.xml", "nfs", "prova", "D1", "liquidata", [{"data": "2026-11-20", "importo": "400", "riferimento": "10"}],
                                    archivio_dir=self.cartella.name)  # fmt: skip
            self.fattura = e.fattura_id
            sal = M.Sal(ente_id=ente.id, contratto_id=c.id, numero=1, data=date(2026, 10, 1), totale=Decimal("1500"))
            db.add(sal)
            await db.flush()
            db.add(M.Certificato(ente_id=ente.id, contratto_id=c.id, sal_id=sal.id, numero=1, stato="emesso", importo=Decimal("1000"), iva=Decimal("220"), totale=Decimal("1220")))
            p = M.Prezzario(ente_id=ente.id, nome="Prezzario di prova", anno=2026, numero_voci=2)
            db.add(p)
            await db.flush()
            db.add_all([M.VocePrezzario(prezzario_id=p.id, codice="A.01", chiave="A.01", descrizione="Scavo a mano", um="m³", prezzo=Decimal("12.5")),
                        M.VocePrezzario(prezzario_id=p.id, codice="A.02", chiave="A.02", descrizione="Scavo a macchina", um="m³")])  # fmt: skip
            doc = xpwe.DocumentoXpwe(elenco=[xpwe.VoceElenco(1, "A.01", descrizione="Scavo a mano", um="m³", prezzi=[Decimal("12.50")] + [None] * 4)],
                                     voci=[xpwe.VoceComputo(1, 1, Decimal("4"), misure=[xpwe.RigaMisura("tratto", parti=Decimal("4"), quantita=Decimal("4"))])])  # fmt: skip
            archivio.scrivi(self.cartella.name, "contabilita/a.xpwe", xpwe.scrivi(doc))
            f = M.FileXpwe(ente_id=ente.id, contratto_id=c.id, nome_file="a.xpwe", percorso="contabilita/a.xpwe", sha256="0", dimensione=1, totale=Decimal("50"))
            db.add_all([f, User(ente_id=ente.id, username="ragioneria", origine="LOCALE", ruoli=[])])
            await db.commit()
            self.file = f.id
        self.scritture: list[str] = []
        event.listen(self.motore.sync_engine, "before_cursor_execute", self._sorveglia)
        self.imp = SimpleNamespace(archivio_dir=self.cartella.name, chiave_cifratura="x", upload_max_mb=5)
        self.http = self._client()

    def _sorveglia(self, _c, _k, sql, *_):
        if not sql.lstrip().upper().startswith(("SELECT", "PRAGMA")):
            self.scritture.append(sql)

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()

    def _client(self, **kw):
        s = SV.Servizio(self.S, self.imp, **{"ente": "prova", "http": self.g.http(), **kw})
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=SV.App(s)), base_url="http://mcp-contabilita:8000")

    async def _rpc(self, metodo, http=None, **params):
        r = await (http or self.http).post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params}, headers={"Authorization": "Bearer segreta"})
        self.assertEqual(r.status_code, 200, r.text)
        for vietato in ("IT60X", "RSSMRA80A01H501U"):  # mai IBAN né codici fiscali di persone
            self.assertNotIn(vietato, r.text)
        return r.json()["result"]

    async def ok(self, nome, http=None, **argomenti):
        r = await self._rpc("tools/call", http, name=nome, arguments=argomenti)
        self.assertFalse(r["isError"], r["structuredContent"])
        return r["structuredContent"]

    async def errore(self, nome, http=None, **argomenti):
        r = await self._rpc("tools/call", http, name=nome, arguments=argomenti)
        self.assertTrue(r["isError"], r["structuredContent"])
        return r["structuredContent"]["errore"]

    async def _collega(self, **valori):
        async with self.S() as db:
            db.add(CollegamentoContabile(**{"ente_id": self.ente, "tipo": "soap", "autenticazione": "nessuna", "endpoint": F.BASE + "/ws", "attivo": True,
                                            "mappatura": F.MAPPATURA, "struttura": await W.leggi(file={"finto.wsdl": F.WSDL, "ws": F.XSD_TIPI}), **valori}))  # fmt: skip
            await db.commit()
        self.scritture.clear()

    async def test_protocollo_e_ente(self):
        strumenti = (await self._rpc("tools/list"))["tools"]
        nomi = [s["name"] for s in strumenti]
        self.assertEqual(nomi, [x.nome for x in ST.STRUMENTI])
        self.assertTrue(all(s["annotations"]["readOnlyHint"] for s in strumenti))
        self.assertEqual({s["name"] for s in strumenti if s["annotations"]["openWorldHint"]}, {"gestionale_elenco_fatture", "gestionale_fattura", "gestionale_autorizzazioni"})
        self.assertEqual((await self.http.get("/ready")).json()["ente"], "prova")
        for kw in ({"ente": "nessuno"}, {"ente_dati": "altro"}):
            async with self._client(**kw) as h:
                self.assertEqual((await h.get("/ready")).status_code, 503)
        async with self._client(chiave="altra") as h:
            self.assertEqual((await h.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})).status_code, 401)

    async def test_archivi_di_aura(self):
        r = await self.ok("cerca_contratti", testo=CIG)
        self.assertEqual((r["totale"], r["contratti"][0]["codice"], r["contratti"][0]["importo_affidato"]), (1, self.codice, "5000.00 EUR"))
        r = await self.ok("sal_e_certificati", contratto=CIG)
        self.assertEqual((r["sal"][0]["totale_progressivo"], r["certificati"][0]["importo"], r["certificati"][0]["sal"]), ("1500.00 EUR", "1000.00 EUR", 1))
        for filtri in ({"contratto": self.codice}, {"cig": CIG}, {"partita_iva": "01234567897", "dal": "2026-11-01", "al": "2026-11-30"}, {"stato": "liquidata", "testo": "impresa"}):
            r = await self.ok("cerca_fatture", **filtri)
            self.assertEqual((r["totale"], r["imponibile_complessivo"], r["fatture"][0]["id"]), (1, "1000.00 EUR", self.fattura), filtri)
        self.assertEqual((await self.ok("cerca_fatture", dal="2027-01-01"))["totale"], 0)
        self.assertIn("aaaa-mm-gg", await self.errore("cerca_fatture", dal="01/11/2026"))
        r = await self.ok("leggi_fattura", id=self.fattura)
        self.assertEqual((r["fattura"]["totale"], r["riepilogo_iva"][0]["imposta"], r["contratti"][0]["codice"]), ("1220.00 EUR", "220.00 EUR", self.codice))
        self.assertIn("[codice fiscale]", r["righe"][0]["descrizione"])
        r = await self.ok("fattura_xml", id=self.fattura)
        self.assertIn("FatturaElettronicaBody", r["xml"])
        self.assertIn("[IBAN]", r["xml"])
        r = await self.ok("pagamenti_fattura", id=self.fattura)
        self.assertEqual((r["pagamenti"][0]["mandato"], r["pagato"], r["residuo"]), ("10", "400.00 EUR", "600.00 EUR"))
        r = await self.ok("cerca_voci_prezzario", testo="scavo", prezzario="2026")
        self.assertEqual([v.get("prezzo") for v in r["voci"]], ["12.5 EUR/m³", None])
        self.assertTrue(any("non hanno il prezzo" in x for x in r["avvisi"]))
        self.assertEqual((await self.ok("voci_computo", contratto=CIG))["file"][0]["id"], self.file)
        r = await self.ok("voci_computo", contratto=CIG, file=self.file)
        self.assertEqual((r["voci"][0]["quantita"], r["voci"][0]["importo"], r["importo_voci"]), ("4 m³", "50.00 EUR", "50.00 EUR"))
        for nome, argomenti in (("leggi_fattura", {"id": "x"}), ("quadro_contratto", {"contratto": "NIENTE"}), ("voci_computo", {"contratto": CIG, "file": "x"}), ("leggi_fattura", {})):
            await self.errore(nome, **argomenti)
        self.assertEqual(self.scritture, [])  # nemmeno una scrittura

    @unittest.skipUnless(CON_QUADRO, "quadro economico non ancora presente in questo ramo")
    async def test_quadro_e_quadratura(self):
        r = await self.ok("quadro_contratto", contratto=self.codice)
        self.assertEqual({k: r["importi"][k] for k in ("affidato", "contabilizzato", "certificato", "fatturato")},
                         {"affidato": "5000.00 EUR", "contabilizzato": "1500.00 EUR", "certificato": "1000.00 EUR", "fatturato": "1000.00 EUR"})  # fmt: skip
        self.assertEqual(r["importi"]["pagato"], "400.00 EUR")
        self.assertEqual(r["residui"]["contrattuale"], "4000.00 EUR")
        self.assertTrue(any("Nessun quadro economico" in x for x in r["avvisi"]))
        r = await self.ok("verifica_quadratura", contratto=self.codice)
        self.assertTrue(r["verifiche"])
        self.assertEqual(self.scritture, [])

    async def test_gestionale_non_configurato(self):
        r = await self.ok("stato_collegamento")
        self.assertFalse(r["pronto"])
        for nome, argomenti in (("gestionale_elenco_fatture", {"cig": CIG}), ("gestionale_fattura", {"id": "1"}), ("gestionale_autorizzazioni", {})):
            self.assertIn("Collegamento non configurato", await self.errore(nome, **argomenti))
        self.assertEqual(self.g.richieste, [])

    async def test_gestionale_configurato(self):
        await self._collega()
        r = await self.ok("gestionale_elenco_fatture", cig=CIG)
        self.assertEqual((r["fatture"][0]["totale"], r["fatture"][0]["data"]), ("1220.00 EUR", "2026-11-05"))
        self.assertTrue(any("verificata" in x for x in r["avvisi"]))
        self.assertEqual((await self.ok("gestionale_fattura", id="D1"))["stato"]["mandato_numero"], "M-77")
        self.assertIn("non configurato", await self.errore("gestionale_autorizzazioni"))  # funzione non abbinata
        self.assertIn("filtro", await self.errore("gestionale_elenco_fatture"))
        self.g.guasto = httpx.Response(503, text="x")
        self.assertIn("503", await self.errore("gestionale_fattura", id="D1"))
        self.assertEqual(self.scritture, [])

    async def test_risposte_grandi(self):
        a = ST.Ambito("x", "prova", None, None, None)
        avvisi: list[str] = []
        r = ST._risposta(a, avvisi, voci=[{"descrizione": "x" * 5000}] * 100)
        self.assertLessEqual(ST._lungo(r), ST.MAX_RISPOSTA)
        self.assertTrue(any("accorciato" in x for x in r["avvisi"]))


if __name__ == "__main__":
    unittest.main()
