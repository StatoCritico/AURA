"""Prev. incendi: riepiloghi di SGSA, Programma e Riferimenti (api/src/routers/prevenzione_sgsa.py) via HTTP, con le
righe scritte dalla griglia di Patrimonio.

    cd api/tests && python test_prevenzione_sgsa_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Gruppo, GruppoVoce  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"
PI = "/api/v1/prevenzione-incendi"


class PrevenzioneSgsaApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self._permessi({k: G.USA for k in G.SECONDARIE["prevenzione_incendi"]})
        env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(self.cartella.name) / "catasto")})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5))  # fmt: skip
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.sedi = [r["id"] for r in self._get(P + "/sedi")["righe"]]

    def _permessi(self, voci):
        async def scrivi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                for gid in (await db.scalars(select(Gruppo.id).where(Gruppo.codice == "TECNICI"))).all():
                    for voce, permesso in voci.items():
                        await db.merge(GruppoVoce(gruppo_id=gid, voce=voce, permesso=permesso))
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def _get(self, percorso, stato=200, **q):
        r = self.c.get(percorso, base_url=ENTE, query_string=q)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _crea(self, tabella, **campi):
        r = self.c.post(f"{P}/{tabella}", base_url=ENTE, json=campi)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()["id"]

    def test_squadre_e_piani(self):
        a, b, d = self.sedi[:3]
        self._crea("pi_sgsa", sede_id=a, denominazione="Ospedale Nord", ospedale=True, addetti_squadra=5, tecnici_giorno=2,
                   sanitari_giorno=3, tecnici_notte=2, sanitari_notte=2, addetti_compartimento=8)  # fmt: skip
        self._crea("pi_sgsa", sede_id=b, denominazione="Ambulatori Sud", ospedale=False, addetti_squadra=1, sanitari_giorno=1)
        self._crea("pi_sgsa", sede_id=d, denominazione="Ambulatori Est", ospedale=False)
        chiusa = self._crea("pi_sgsa", sede_id=b, denominazione="Chiusa", ospedale=True, addetti_squadra=9)
        self.assertLess(self.c.delete(f"{P}/pi_sgsa/{chiusa}", base_url=ENTE).status_code, 300)
        r = self._get(PI + "/sgsa/squadre")
        self.assertEqual(r["ospedali"], {"strutture": 1, "squadra": 5, "compartimento": 8})
        self.assertEqual(r["altre"], {"strutture": 2, "squadra": 1, "compartimento": 0})
        self.assertEqual((r["totale"]["squadra"], r["senza_numero"]), (6, 1))
        self.assertEqual([(x["denominazione"], x["errori"]) for x in r["incoerenti"]],
                         [("Ospedale Nord", ["di notte 4 invece di 5"])])  # fmt: skip
        ieri, domani = date.today() - timedelta(days=1), date.today() + timedelta(days=1)
        self._crea("pi_piani_emergenza", sede_id=a, revisione="1", data="2020-01-01", prossima_revisione="2021-01-01")
        self._crea("pi_piani_emergenza", sede_id=a, revisione="2", data="2022-01-01", prossima_revisione=domani.isoformat())
        self._crea("pi_piani_emergenza", sede_id=b, revisione="1", data="2022-01-01", prossima_revisione=ieri.isoformat())
        r = self._get(PI + "/sgsa/piani")
        self.assertEqual((r["sedi"], [x["sede_id"] for x in r["senza_piano"]]), (3, [d]))
        self.assertEqual({x["sede_id"]: x["revisione"] for x in r["piani"]}, {a: "2", b: "1"})  # il più recente, nessuna scadenza a tempo
        self.assertNotIn("da_rivedere", r)
        self.assertIn(" – ", r["senza_piano"][0]["sede"])

    def test_formazione_e_spese(self):
        self._crea("pi_formazione", anno=2030, tipo="Corso abilitante", corso="Base", edizioni_previste=3, edizioni_svolte=2,
                   costo_previsto=3000.5, costo_sostenuto=2000)  # fmt: skip
        self._crea("pi_formazione", anno=2030, tipo="Aggiornamento", corso="Richiamo", edizioni_previste=10, costo_previsto=1000)
        self._crea("pi_formazione", anno=2031, tipo="Aggiornamento", corso="Richiamo", edizioni_previste=7, costo_previsto=700)
        r = self._get(PI + "/sgsa/formazione", anno=2030)
        self.assertEqual(r["anni"], [2031, 2030])
        self.assertEqual(r["totale"], {"edizioni_previste": 13, "edizioni_svolte": 2, "costo_previsto": 4000.5, "costo_sostenuto": 2000})
        self.assertEqual([t["tipo"] for t in r["tipi"]], ["Corso abilitante", "Aggiornamento"])
        self.assertEqual(self._get(PI + "/sgsa/formazione")["totale"]["edizioni_previste"], 20)
        self._get(PI + "/sgsa/formazione", stato=422, anno="x")
        self._crea("pi_spese_sgsa", anno=2031, voce="Vigilanza", previsto=300, sostenuto=0)
        r = self._get(PI + "/programma/spese")["anni"]
        self.assertEqual([(x["anno"], x["previsto"], x["formazione_prevista"], x["totale_previsto"], x["totale_sostenuto"]) for x in r],
                         [(2031, 300, 700, 1000, 0), (2030, 0, 4000.5, 4000.5, 2000)])  # fmt: skip

    def test_finanziamenti(self):
        s = self._crea("pi_strutture", sede_id=self.sedi[0], denominazione="Ospedale Nord", tipologia="Oltre 25 posti letto",
                       stato="Non allineata")  # fmt: skip
        f = self._crea("pi_finanziamenti", nome="Fondo A", importo=1000)
        g = self._crea("pi_finanziamenti", nome="Fondo B")
        for importo, altrove, fin in ((400, False, f), (900, False, f), (5000, True, f), (None, False, f), (50, False, None)):
            self._crea("pi_interventi", struttura_id=s, descrizione="Lavori", compreso_altrove=altrove,
                       **({"importo": importo} if importo else {}), **({"finanziamento_id": fin} if fin else {}))  # fmt: skip
        r = self._get(PI + "/programma/finanziamenti")
        per = {x["id"]: x for x in r["finanziamenti"]}
        self.assertEqual((per[f]["impegnato"], per[f]["residuo"], per[f]["interventi"], per[f]["senza_importo"]), (1300, -300, 3, 1))
        self.assertEqual((per[g]["impegnato"], per[g]["residuo"]), (0, None))
        self.assertEqual((r["importo"], r["impegnato"]), (1000, 1300))

    def test_scadenze_di_legge(self):
        oggi = date.today()
        for step, giorni, verificare in ((1, -10, False), (2, 0, False), (3, 90, True)):
            self._crea("pi_scadenze_legge", tipologia="Oltre 25 posti letto", percorso="Tutti", step=step,
                       scadenza=(oggi + timedelta(days=giorni)).isoformat(), da_verificare=verificare)  # fmt: skip
        r = self._get(PI + "/riferimenti/scadenze-legge")["scadenze"]
        self.assertEqual([(x["step"], x["giorni"], x["da_verificare"]) for x in r], [(2, 0, False), (3, 90, True)])

    def test_permessi_della_scheda(self):
        """Ogni riepilogo segue il permesso della sua scheda; senza accesso 401."""
        self._permessi({"prevenzione_incendi.programma": G.INATTIVO, "prevenzione_incendi.squadra": G.MOSTRA})
        self._get(PI + "/programma/finanziamenti", stato=403)
        self._get(PI + "/programma/spese", stato=403)
        self._get(PI + "/sgsa/squadre")
        self._get(PI + "/riferimenti/scadenze-legge")
        self.assertEqual(self.app.test_client().get(PI + "/sgsa/squadre", base_url=ENTE).status_code, 401)


if __name__ == "__main__":
    unittest.main()
