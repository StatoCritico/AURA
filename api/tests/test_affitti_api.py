"""Affitti via HTTP (23/12/2026), dati inventati sul campione in SQLite: permessi scheda per scheda, rate, ISTAT, rapporti, Excel.

    cd api/tests && python test_affitti_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from common.affitti import calcoli as C  # noqa: E402
from common.affitti.modelli import Aggiornamento  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import GruppoVoce  # noqa: E402

P, AF = "/api/v1/patrimonio", "/api/v1/affitti"
SEDE = 9


class AffittiApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.permessi({"affitti": "usa"})
        self.c = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5)).test_client()  # fmt: skip
        self.ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

    def permessi(self, voci: dict[str, str]) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            from common import gruppi as G

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, tuple(voci))
                for voce, p in voci.items():
                    for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.in_(G.foglie_di(voce))))).all():
                        gv.permesso = p
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:500])
        return r.get_json(silent=True)

    def get(self, percorso, stato=200):
        return self.ok(self.c.get(percorso, base_url=ENTE), stato)

    def post(self, percorso, corpo=None, stato=200):
        return self.ok(self.c.post(percorso, base_url=ENTE, json=corpo or {}), stato)

    def contratto(self, tabella="affitti_attive", **k):
        oggi = date.today()
        r = C.ricorrenza(date(2020, 1, 1), oggi)
        base = {"sede_id": SEDE, "controparte": "Bar Prova srl", "data_decorrenza": "2020-01-01", "data_scadenza": f"{oggi.year + 5}-12-31",
                "canone_annuo": 12000, "istat_percentuale": 75, "ultimo_aggiornamento": C.piu_mesi(r, -12).isoformat()}  # fmt: skip
        return self.post(f"{P}/{tabella}", {**base, **k}, 201)["id"], r

    def test_rate_e_istat(self):
        id_, r = self.contratto()
        anno = r.year
        self.assertEqual(len(self.get(f"{AF}/attive/rate?anno={anno}")["righe"]), 12)
        self.assertEqual(self.post(f"{AF}/attive/rate?anno={anno}")["create"], 12)
        self.assertEqual(self.post(f"{AF}/attive/rate?anno={anno}")["create"], 0)  # niente doppioni
        righe = self.get(f"{P}/affitti_incassi")["righe"]
        prima = min(righe, key=lambda x: x["scadenza"])
        self.ok(self.c.patch(f"{P}/affitti_incassi/{prima['id']}", base_url=ENTE, json={"data_pagamento": f"{anno}-01-04"}))  # pagata: importo pieno
        self.assertEqual(self.get(f"{AF}/attive/istat")["righe"][0]["stato"], "manca_indice")
        self.post(f"{AF}/attive/istat", {"contratti": [id_]}, 409)
        self.post(f"{P}/affitti_indici", {"anno": anno - 1, "mese": 11, "variazione": 4}, 201)
        self.post(f"{P}/affitti_indici", {"anno": anno - 1, "mese": 11, "variazione": 4}, 409)
        self.assertEqual(self.get(f"{AF}/attive/istat")["righe"][0]["canone_dopo"], 12360)
        self.assertEqual(self.post(f"{AF}/attive/istat", {"contratti": [id_]}), {"aggiornati": 1, "rate": 11})
        self.assertEqual(self.get(f"{AF}/attive/istat")["righe"], [])
        importi = sorted(x["importo"] for x in self.get(f"{P}/affitti_incassi")["righe"])
        self.assertEqual((importi[0], importi[1], importi[-1]), (1000, 1030, 1030))
        self.assertEqual(self.get(f"{P}/affitti_attive/{id_}")["riga"]["canone_annuo"], 12360)

        async def storico():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                a = (await s.scalars(select(Aggiornamento))).all()
            await motore.dispose()
            return a

        (a,) = asyncio.run(storico())
        self.assertEqual((float(a.canone_prima), float(a.canone_dopo)), (12000, 12360))
        (t,) = self.get(f"{AF}/trasparenza?anno={anno}")["righe"]
        self.assertEqual((t["tipo"], t["importo"]), ("Percepito", 1000))
        self.assertNotIn("Bar Prova", str(t))

    def test_rapporti_ed_excel(self):
        self.contratto()
        self.contratto("affitti_passive", controparte="Locatore spa")
        for p in ("quadro", "scadenze", "indagini", "attive/morosita", "passive/morosita", "passive/istat", "passive/rate", "condomini/rimborsi",
                  "immobili", "aste/controlli", "trasparenza"):  # fmt: skip
            self.get(f"{AF}/{p}")
        r = self.c.get(f"{AF}/indagini?formato=xlsx", base_url=ENTE)
        self.assertEqual((r.status_code, r.data[:2]), (200, b"PK"))
        self.get(f"{AF}/scadenze?entro=abc", 422)
        self.assertEqual(self.get(f"{P}/tabelle")["affitti_aste"]["colonne"][1]["campo"], "oggetto")

    def test_permessi(self):
        self.contratto()
        self.contratto("affitti_passive", controparte="Locatore spa")
        self.permessi({"affitti": "inattivo", "affitti.passive": "mostra", "affitti.scadenze": "mostra", "affitti.quadro": "mostra"})
        self.get(f"{P}/affitti_attive", 403)
        self.get(f"{P}/affitti_attive/voci", 403)
        self.get(f"{AF}/attive/morosita", 403)
        self.get(f"{P}/affitti_passive")
        self.get(f"{P}/sedi/voci")
        self.post(f"{P}/affitti_passive", {"controparte": "x"}, 403)
        self.post(f"{AF}/passive/rate", stato=403)
        self.get(f"{AF}/scadenze?formato=xlsx", 403)
        self.assertNotIn("Bar Prova", str(self.get(f"{AF}/scadenze?entro=3660")))
        self.assertEqual({v["scheda"] for v in self.get(f"{AF}/quadro")["voci"]}, {"passive"})
        self.permessi({"affitti": "inattivo", "affitti.condomini": "mostra"})
        self.get(f"{P}/affitti_attive/voci")  # serve a scegliere il conduttore della spesa
        self.get(f"{P}/affitti_attive", 403)


if __name__ == "__main__":
    unittest.main()
