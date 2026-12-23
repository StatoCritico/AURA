"""Energia → Collegamenti via HTTP: configurazione senza segreti nelle risposte, prova, sincronizzazione con anteprima
e conferma (cliente finto), permessi. Nessuna rete.

    cd api/tests && python test_energia_collegamenti_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import httpx  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.energia import cliente as C  # noqa: E402
from common.energia import curve_dati as CD  # noqa: E402
from common.models import GruppoVoce, User  # noqa: E402
from common.tests import energia_collegamenti_finti as F  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/energia/collegamenti"
INTERNO = "gestionale"  # nome della rete interna ammesso dall'amministratore: niente DNS nei test


class CollegamentiApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self._permessi(**{"energia.collegamenti": G.USA, "energia.contatori": G.USA})
        env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(self.cartella.name) / "catasto")})
        env.start()
        self.addCleanup(env.stop)
        self.archivio = str(Path(self.cartella.name) / "CONTRATTI")
        Path(self.archivio).mkdir()
        self.app = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5,
            chiave_cifratura="chiave-di-prova", energia_host_interni=INTERNO))  # fmt: skip
        self.c = self.app.test_client()
        self._ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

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

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _put(self, fonte="elyx", stato=200, **dati):
        return self._ok(self.c.put(f"{P}/{fonte}", base_url=ENTE, json=dati), stato)

    def _post(self, percorso, stato=200, **dati):
        return self._ok(self.c.post(f"{P}/{percorso}", base_url=ENTE, json=dati), stato)

    def test_configurazione_e_segreti(self):
        r = self._ok(self.c.get(P, base_url=ENTE))
        self.assertEqual([x["fonte"] for x in r["collegamenti"]], ["elyx", "ento"])
        self.assertFalse(any(x["attivo"] or x["segreto_impostato"] or x["documentato"] for x in r["collegamenti"]))
        self._put(url=f"http://{INTERNO}/api", autenticazione="chiave", intestazione="X-Prova", segreto="abc-123-segreto")
        testo = self.c.get(P, base_url=ENTE).get_data(as_text=True)
        self.assertNotIn("abc-123-segreto", testo)
        self.assertNotIn("cifrato", testo)
        self.assertIn('"segreto_impostato":true', testo.replace(" ", ""))

        async def righe(db):
            return (await db.execute(text("SELECT segreto_cifrato FROM energia_collegamenti"))).scalar_one(), str(
                (await db.execute(text("SELECT dettaglio FROM audit_log WHERE entita = 'energia_collegamento'"))).all())  # fmt: skip

        cifrato, traccia = self._db(righe)
        self.assertNotIn("abc-123-segreto", cifrato + traccia)
        # indirizzi non ammessi, tipo di accesso sconosciuto, MCP solo per Ento, attivo senza indirizzo
        for dati in ({"url": "http://127.0.0.1/"}, {"url": "https://10.0.0.1/"}, {"autenticazione": "altro"}, {"url_mcp": f"http://{INTERNO}/mcp"}):
            self._put(stato=422, **dati)
        self._put("ento", stato=422, attivo=True)
        self._put("altra", stato=404, attivo=False)
        # la griglia generica non la mostra
        self.assertEqual(self.c.get("/api/v1/patrimonio/energia_collegamenti", base_url=ENTE).status_code, 404)

    def test_prova(self):
        import routers.energia_collegamenti as V

        self._put(url=f"http://{INTERNO}/api")
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        with mock.patch.object(V, "_HTTP", http):
            r = self._post("elyx/prova")
        self.assertEqual(r["ultimo_esito"], "PARZIALE")
        self.assertIn("non sono ancora documentate", r["ultimo_messaggio"])
        self.assertTrue(r["ultimo_controllo"])
        r = self._post("ento/prova", cosa="mcp")
        self.assertEqual(r["ultimo_esito"], "ERRORE")

    def test_sincronizzazione(self):
        self._post("elyx/sincronizza", stato=409)  # non attivo
        self._put(url=f"http://{INTERNO}/api", attivo=True)
        r = self._post("elyx/sincronizza", stato=409)
        self.assertIn("non sono ancora configurate", str(r))
        sede = self._db(lambda db: F.sedi_di_prova(db, 1))[0]

        class Finto(F.ClienteFinto):
            SITI = [C.Sito("S1", "Edificio di prova", codice_ente=sede.codice)]
            PUNTI = [C.Punto("P1", "Energia elettrica", "IT001E00000001", "S1", {"matricola": "M1"})]

        with mock.patch.dict(C.CLIENTI, {"elyx": Finto}):
            r = self._post("elyx/sincronizza")
            self.assertEqual([x["esito"] for x in r["righe"]], ["nuovo", "nuovo"])
            righe = {x["chiave"]: x["impronta"] for x in r["righe"]}
            self._permessi(**{"energia.contatori": G.MOSTRA})
            self._post("elyx/sincronizza", stato=403, conferma=True, righe=righe)
            self._permessi(**{"energia.contatori": G.USA})
            r = self._post("elyx/sincronizza", conferma=True, righe=righe)
            self.assertEqual((r["salvate"], r["non_salvate"]), (2, []))
            self.assertEqual([x["esito"] for x in self._post("elyx/sincronizza")["righe"]], ["invariato", "invariato"])
        # il legame compare nella scheda energetica della sede
        r = self._ok(self.c.get(f"/api/v1/energia/sedi/{sede.id}", base_url=ENTE))
        self.assertIn(["Elyx", "S1"], next(z for z in r["sezioni"] if z["scheda"] == "collegamenti")["righe"])

    def test_fonte_che_prevale_solo_amministratore(self):
        r = self._ok(self.c.get(f"{P}/impostazioni", base_url=ENTE))
        self.assertEqual(({o["ambito"]: o["fonti"][0]["chiave"] for o in r["ordini"]}, r["modificabile"]), ({"curve": "ento", "consumi": "elyx"}, False))
        nuovo = ["ento", "elyx", "distributore", "foglio"]
        self._put("impostazioni", stato=403, ordine={"consumi": nuovo})
        # un ADMIN vero entra solo con il secondo fattore: qui basta il ruolo
        ruolo = mock.patch.object(User, "ha_ruolo", lambda _u, *ruoli: "ADMIN" in ruoli)
        ruolo.start()
        self.addCleanup(ruolo.stop)
        self._put("impostazioni", stato=422, ordine={"consumi": ["ento"]})
        self._put("impostazioni", stato=422, ordine={"altro": nuovo})
        r = self._put("impostazioni", ordine={"consumi": nuovo})
        self.assertEqual(([f["chiave"] for f in r["ordini"][1]["fonti"]], r["modificabile"]), (nuovo, True))
        traccia = self._db(lambda db: db.scalar(text("SELECT dettaglio FROM audit_log WHERE entita = 'energia_fonti_ordine'")))
        self.assertIn("ento", str(traccia))

    def test_lettura_dei_dati(self):
        corpo = {"cosa": "curve", "dal": "2026-10-01", "al": "2026-10-31"}
        self._post("ento/leggi", stato=403, **corpo)  # serve anche «Usa» sulle curve
        self._permessi(**{"energia.collegamenti": G.USA, "energia.contatori": G.USA, "energia.curve": G.USA})
        self._post("ento/leggi", stato=409, **corpo)  # non attivo
        self._put("ento", url=f"http://{INTERNO}/api", attivo=True)
        self.assertIn("non sono ancora configurate", str(self._post("ento/leggi", stato=409, **{**corpo, "cosa": "produzione"})))
        for dati in ({"cosa": "altro"}, {"cosa": "consumi"}, {"cosa": "produzione"}):
            self._post("ento/leggi", stato=422, **dati)

        async def contatore(db):
            sede = (await F.sedi_di_prova(db, 1))[0]
            db.add(F.Contatore(vettore="Energia elettrica", codice="IT001E00000001", sede_id=sede.id, id_ento="Q1"))

        self._db(contatore)

        class Finto(F.ClienteFinto):
            fonte, nome = "ento", "Ento"
            CURVE = {("Q1", "attiva_prelevata"): [C.ValoreCurva(t, CD.Decimal(1)) for t in CD.istanti_mese("2026-10")]}

        conta = lambda: self._db(lambda db: db.scalar(text("SELECT count(*) FROM energia_curve WHERE fonte = 'ento'")))  # noqa: E731
        with mock.patch.dict(C.CLIENTI, {"ento": Finto}), mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": self.archivio}):
            r = self._post("ento/leggi", **corpo)
            self.assertEqual((r["applicata"], r["punti"][0]["mesi"][0]["esito"], conta()), (False, "nuovo", 0))
            r = self._post("ento/leggi", conferma=True, **corpo)
            self.assertEqual((r["applicata"], r["punti"][0]["mesi"][0]["presenti"], conta()), (True, 2980, 1))

    def test_solo_mostra(self):
        self._permessi(**{"energia.collegamenti": G.MOSTRA})
        self._ok(self.c.get(P, base_url=ENTE))
        self._put(stato=403, attivo=False)
        self._post("elyx/prova", stato=403)
        self._post("elyx/sincronizza", stato=403)


if __name__ == "__main__":
    unittest.main()
