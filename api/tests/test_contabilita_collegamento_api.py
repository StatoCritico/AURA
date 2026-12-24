"""Contabilità → Gestionale contabile via HTTP: configurazione senza segreti nelle risposte, WSDL, mappatura, prova, sincronizzazione
con anteprima e conferma, registro, permessi. Contro un servizio SIMULATO: nessuna rete.

    cd api/tests && python test_contabilita_collegamento_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.gestionale import soap as S  # noqa: E402
from common.models import AuditLog, GruppoVoce, User  # noqa: E402
from common.nocobase.modelli import Contratto  # noqa: E402
from common.tests import contabilita_gestionale_finto as F  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/contabilita/collegamento"
CIG = "A00000000A"


class CollegamentoApi(unittest.TestCase):
    def setUp(self):
        from main import create_app
        from routers import contabilita_collegamento as R

        S._SESSIONI.clear()
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self._permessi(**{"contabilita.collegamento": G.USA, "contabilita.fatture": G.USA})

        async def cig(db):
            c = (await db.scalars(select(Contratto).order_by(Contratto.id).limit(1))).one()
            c.cig = CIG
            return c.id

        self.contratto = self._db(cig)
        self.g = F.Gestionale([("D1", "1", "05/11/2026", CIG, "1.220,00", "P")], {"D1": F.fattura_xml("1", "2026-11-05", "1000.00", CIG)})
        self.archivio = Path(self.cartella.name) / "CONTRATTI"
        self.archivio.mkdir()
        # un ADMIN vero entra solo con il secondo fattore: qui basta il ruolo
        self.admin = mock.patch.object(User, "ha_ruolo", lambda _u, *ruoli: "ADMIN" in ruoli)
        self.admin.start()
        self.addCleanup(mock.patch.stopall)
        for p in (mock.patch.object(R, "_HTTP", self.g.http()), mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.archivio)})):
            p.start()
        self.app = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl", llm_provider="ollama", llm_model="prova",
            archivio_dir=self.cartella.name, upload_max_mb=5, chiave_cifratura="chiave-di-prova", contabilita_host_interni=F.HOST))  # fmt: skip
        self.c = self.app.test_client()
        self.ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

    def _db(self, corpo):
        async def principale():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                esito = await corpo(db)
                await db.commit()
            await motore.dispose()
            return esito

        return asyncio.run(principale())

    def _permessi(self, **voci):
        async def corpo(db):
            for u in (await db.scalars(select(User))).all():
                gruppo = (await G.assicura_gruppi(db, u.ente_id))["TECNICI"]
                G.assegna(u, gruppo)
                for voce, permesso in voci.items():
                    gv = await db.get(GruppoVoce, (gruppo.id, voce))
                    if gv is None:
                        db.add(GruppoVoce(gruppo_id=gruppo.id, voce=voce, permesso=permesso))
                    else:
                        gv.permesso = permesso

        self._db(corpo)

    def ok(self, r, stato=200):
        testo = r.get_data(as_text=True)
        self.assertEqual(r.status_code, stato, testo)
        for segreto in (F.PASSWORD, "S3greta", "segreto_cifrato"):
            self.assertNotIn(segreto, testo)
        return r.get_json()

    def get(self, p="", stato=200, **q):
        return self.ok(self.c.get(P + p, base_url=ENTE, query_string=q), stato)

    def put(self, p="", stato=200, **dati):
        return self.ok(self.c.put(P + p, base_url=ENTE, json=dati), stato)

    def post(self, p, stato=200, **dati):
        return self.ok(self.c.post(P + p, base_url=ENTE, json=dati), stato)

    def test_ciclo_soap(self):
        v = self.get()
        self.assertEqual((v["tipo"], v["attivo"], v["operazioni"]), ("cartella", False, 0))
        self.get("/operazioni", 409)
        self.assertIn("non è attivo", self.post("/sincronizza", 409)["detail"])
        self.put(tipo="soap", url_wsdl="http://10.0.0.8/ws?wsdl", stato=422)
        v = self.put(tipo="soap", url_wsdl=F.WSDL_URL, autenticazione="sessione", utente=F.UTENTE, segreto=F.PASSWORD)
        self.assertTrue(v["segreto_impostato"])
        self.put(attivo=True, stato=422)
        self.assertEqual(self.post("/wsdl")["operazioni"], 8)
        ops = self.get("/operazioni")["operazioni"]
        self.assertEqual([o["nome"] for o in ops if o["scrive"]], ["InserisciFattura", "RegistraLiquidazione"])
        self.assertTrue(self.get("/operazioni", chiave=f"{F.DOC}/ListaFatture")["uscita"])
        self.get("/operazioni", 404, chiave="x")
        self.assertEqual(self.post("/proposta", funzione="elenco_fatture")["probabili"][0]["chiave"], f"{F.DOC}/ListaFatture")
        self.assertEqual(self.post("/proposta", funzione="elenco_fatture", operazione=f"{F.DOC}/ListaFatture")["funzione"]["elenco"], "Fatture/Fattura")
        self.put("/mappatura", 422, mappatura={"funzioni": {"x": {"operazione": "y"}}})
        v = self.put("/mappatura", mappatura=F.MAPPATURA)
        self.assertEqual((v["problemi"], v["pronto"]), ({}, True))
        esportata = self.c.get(P + "/mappatura/esporta", base_url=ENTE)
        self.assertEqual(self.put("/mappatura", mappatura=json.loads(esportata.data))["mappatura"], v["mappatura"])
        self.assertEqual(self.post("/prova")["ultimo_esito"], "OK")
        r = self.post("/prova", funzione="elenco_fatture", parametri={"cig": CIG, "dal": "01/11/2026"})
        self.assertEqual(r["esito"], "OK", r)
        self.assertEqual((r["esito"], r["righe"][0]["totale"], r["righe"][0]["data"]), ("OK", "1220.00", "2026-11-05"))
        self.assertIn("ListaFatture", r["richiesta"])
        self.assertIn("Impresa", r["risposta"])
        self.assertNotIn(self.g.valida, r["richiesta"])  # nemmeno la sessione
        self.assertEqual(self.post("/prova", funzione="fattura_xml", parametri={"id": "D9"})["esito"], "ERRORE")
        self.post("/prova", 422, funzione="elenco_fatture", parametri={"dal": "ieri"})
        # prova di una funzione non ancora salvata
        m = {**F.MAPPATURA["funzioni"]["elenco_fatture"], "elenco": "Fatture/Fattura/Fornitore"}
        self.assertEqual(self.post("/prova", funzione="elenco_fatture", mappa=m, parametri={"cig": CIG})["esito"], "ERRORE")
        self.put(attivo=True)
        r = self.post("/sincronizza", dal="2026-11-01", al="2026-12-31")
        self.assertEqual((r["conteggi"], r["applicata"]), ({"nuova": 1}, False))
        self.assertEqual(self.get("/sincronizzazioni")["giri"], [])
        r = self.post("/sincronizza", conferma=True, dal="2026-11-01", al="2026-12-31", righe={x["chiave"]: x["impronta"] for x in r["righe"]})
        self.assertEqual((r["registrate"], r["non_salvate"]), (1, []))
        [giro] = self.get("/sincronizzazioni")["giri"]
        self.assertEqual((giro["esito"], giro["conteggi"]["registrate"], giro["utente"]), ("OK", 1, "tecnico"))
        # una mappatura incompleta ferma il collegamento
        v = self.put("/mappatura", mappatura={"sessione": F.MAPPATURA["sessione"]})
        self.assertFalse(v["attivo"])
        self.assertIn("disattivato", v["avviso"])
        # altro indirizzo: password e WSDL tolti
        v = self.put(url_wsdl="https://example.org/ws?wsdl")
        self.assertEqual((v["segreto_impostato"], v["operazioni"]), (False, 0))
        self.assertIn("la password salvata e il WSDL letto", v["avviso"])

        async def tracce(db):
            return " ".join(str(vars(a)) for a in (await db.scalars(select(AuditLog))).all())

        self.assertNotIn(F.PASSWORD, self._db(tracce))

    def test_wsdl_da_file(self):
        def carica(*file):
            return self.c.post(P + "/wsdl", base_url=ENTE, data={"file": [(io.BytesIO(d), n) for n, d in file]}, content_type="multipart/form-data")

        v = self.ok(carica(("finto.wsdl", F.WSDL), ("ws", F.XSD_TIPI)))
        self.assertEqual((v["tipo"], v["operazioni"], v["indirizzo_usato"], v["indirizzo_wsdl"]), ("soap", 8, None, F.BASE + "/ws"))
        self.ok(carica(("a.wsdl", b"<!DOCTYPE a><a/>")), 422)

    def test_cartella(self):
        self.put(cartella="../fuori", stato=422)
        self.put(tipo="cartella", cartella="FATTURE", attivo=True)
        self.assertEqual(self.post("/prova")["ultimo_esito"], "ERRORE")  # la cartella non c'è ancora
        self.post("/sincronizza", 409)
        (self.archivio / "FATTURE").mkdir()
        (self.archivio / "FATTURE" / "a.xml").write_bytes(self.g.file["D1"])
        self.assertIn("1 file", self.post("/prova")["ultimo_messaggio"])
        r = self.post("/sincronizza", contratto_id=self.contratto)
        self.assertEqual(r["righe"][0]["esito"], "nuova")
        r = self.post("/sincronizza", conferma=True, righe={x["chiave"]: x["impronta"] for x in r["righe"]})
        self.assertEqual(r["registrate"], 1)
        self.assertEqual(self.post("/sincronizza")["conteggi"], {"invariata": 1})

    def test_permessi(self):
        self.admin.stop()
        self.get()
        self.put(nome="x", stato=403)
        self.post("/wsdl", 403)
        self.put("/mappatura", 403, mappatura={})
        self._permessi(**{"contabilita.collegamento": G.MOSTRA})
        self.post("/prova", 403)
        self._permessi(**{"contabilita.collegamento": G.INATTIVO})
        self.get(stato=403)


if __name__ == "__main__":
    unittest.main()
