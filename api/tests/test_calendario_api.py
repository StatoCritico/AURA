"""API delle scadenze nel calendario: categorie secondo i permessi, periodo, file .ics, errori.
    cd api/tests && python test_calendario_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from common.config import Settings  # noqa: E402
from common.models import Ente, GruppoVoce  # noqa: E402

K = "/api/v1/calendario"
OGGI = date.today()
TUTTE = ("contratti.contratti", "procedimento.esecuzione", "affitti", "prevenzione_incendi", "manutenzione", "contabilita.fatture", "contratti.garanzie", "contratti.subappalti", "programmazione.finanziamenti")


class CalendarioApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.permessi({v: "usa" for v in TUTTE})
        self.in_db(self.dati)
        self.c = create_app(Settings(_env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl", llm_provider="ollama",
                                     llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5)).test_client()  # fmt: skip
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200)

    def in_db(self, fai):
        async def corpo():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await fai(db)
                await db.commit()
            await motore.dispose()

        asyncio.run(corpo())

    def permessi(self, voci: dict[str, str]) -> None:
        async def fai(db):
            from aiuti_gruppi import abilita_tecnici

            from common import gruppi as G

            await abilita_tecnici(db, tuple(voci))
            for voce, p in voci.items():
                for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.in_(G.foglie_di(voce) or [voce])))).all():
                    gv.permesso = p

        self.in_db(fai)

    async def dati(self, db):
        from common.affitti.modelli import TABELLE as AF
        from common.contabilita.modelli import Fattura
        from common.esecuzione.modelli_verbali import REGISTRATO, Verbale
        from common.manutenzione.registri import REGISTRI
        from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI

        ente = (await db.scalar(select(Ente).where(Ente.codice == "ausl"))).id
        await db.execute(text("UPDATE contratti SET stato='esecuzione', data_fine=:f, data_opzione=:o, durata_giorni=60 WHERE id=1"), {"f": OGGI + timedelta(20), "o": OGGI + timedelta(10)})
        await db.execute(text("UPDATE contratti SET stato='chiusura', data_fine=:f WHERE id=5"), {"f": OGGI + timedelta(20)})
        sede = (await db.execute(text("SELECT id FROM sedi ORDER BY id LIMIT 1"))).scalar()
        if await db.scalar(select(AttivitaPI.id).limit(1)) is None:
            db.add(AttivitaPI(codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Strutture sanitarie"))
            await db.flush()
        attivita = await db.scalar(select(AttivitaPI.id).limit(1))
        from common.garanzie.modelli import DEFINITIVA, Garanzia

        db.add(Garanzia(contratto_id=1, tipo=DEFINITIVA, garante="Compagnia Prova", numero="7", scadenza=OGGI + timedelta(12)))
        db.add_all([
            Verbale(ente_id=ente, contratto_id=1, tipo="consegna", modalita="totale", numero=1, data=OGGI - timedelta(30), oggetto="c", fase="47", stato=REGISTRATO),
            Verbale(ente_id=ente, contratto_id=1, tipo="sospensione", modalita="totale", numero=1, data=OGGI - timedelta(5), oggetto="s", fase="53", stato=REGISTRATO),
            Fattura(ente_id=ente, chiave="a", numero="77", fornitore="Impresa Prova", data_scadenza=OGGI + timedelta(9), netto_a_pagare=Decimal("100"), stato="ricevuta"),
            Fattura(ente_id=ente, chiave="b", numero="78", fornitore="Impresa Prova", data_scadenza=OGGI + timedelta(9), stato="pagata"),
            AF["affitti_attive"].modello(sede_id=sede, controparte="Bar Prova", data_decorrenza=OGGI - timedelta(1000), data_scadenza=OGGI + timedelta(12), canone_annuo=100),
            SedeAttivitaPI(sede_id=sede, attivita_id=attivita, numero=68, stato="attiva", prossimo_rinnovo=OGGI + timedelta(15)),
            REGISTRI["mt_autorizzazioni"].modello(sede_id=sede, materia="antincendio", tipo="AUA", termine_rinnovo=OGGI + timedelta(18)),
        ])  # fmt: skip

    def get(self, percorso, atteso=200):
        r = self.c.get(f"{K}{percorso}", base_url=ENTE)
        self.assertEqual(r.status_code, atteso, r.get_data()[:600])
        return r.get_json(silent=True) if r.is_json else r

    def ics(self, query, atteso=200) -> str:
        r = self.get(f"/scadenze.ics?{query}", atteso)
        return r.data.decode().replace("\r\n ", "") if atteso == 200 else r["detail"]

    def test_categorie_e_file(self):
        r = self.get("")
        n = {c["codice"]: c["eventi"] for c in r["categorie"]}
        self.assertEqual(set(n), {"contratti", "verbali", "affitti", "antincendio", "manutenzione", "fatture", "garanzie", "subappalti", "finanziamenti"})
        self.assertFalse([c for c in r["categorie"] if c["errore"]])
        self.assertEqual((n["contratti"], n["verbali"], n["fatture"], n["garanzie"]), (2, 2, 1, 1))  # il contratto chiuso e la fattura pagata no
        self.assertGreaterEqual(min(n["affitti"], n["antincendio"], n["manutenzione"]), 1)
        f = self.ics(f"categorie={','.join(n)}&promemoria=7,1")
        self.assertEqual(f.count("BEGIN:VEVENT"), sum(n.values()))
        self.assertEqual(f.count("BEGIN:VALARM"), 2 * f.count("BEGIN:VEVENT"))
        for pezzo in ("Fine del contratto", "Ultimo giorno per l'opzione", "Scadenza dei lavori", "Pagare la fattura 77 di Impresa Prova", "68.3.B", "Scade la garanzia"):
            self.assertIn(pezzo, f)
        # la sospensione aperta: 60 giorni di durata, un quarto = 15 giorni
        self.assertIn(f"DTSTART;VALUE=DATE:{OGGI + timedelta(10):%Y%m%d}", f)
        r = self.get("/scadenze.ics?categorie=fatture")
        self.assertIn("text/calendar", r.headers["Content-Type"])
        self.assertIn("attachment", r.headers["Content-Disposition"])

    def test_periodo_e_parametri(self):
        self.assertEqual({c["codice"]: c["eventi"] for c in self.get(f"?al={OGGI + timedelta(9)}")["categorie"]}["contratti"], 0)
        self.assertIn("Nessuna scadenza", self.ics(f"categorie=contratti&al={OGGI + timedelta(9)}", 404))
        for q in ("", "categorie=boh", "categorie=contratti&dal=ieri", "categorie=contratti&promemoria=5", "categorie=contratti&promemoria=x",
                  "categorie=contratti&dal=2026-02-01&al=2026-01-01", "categorie=contratti&dal=2026-01-01&al=2036-01-01"):  # fmt: skip
            self.ics(q, 422)
        self.assertEqual({c["codice"]: c["eventi"] for c in self.get("?miei=1")["categorie"]}["contratti"], 0)  # non è RUP di nessuno

    def test_permessi(self):
        self.permessi({"contratti.contratti": "mostra", "procedimento.esecuzione": "inattivo", "affitti": "usa", "affitti.attive": "mostra", "contabilita.fatture": "inattivo"})
        r = {c["codice"]: c for c in self.get("")["categorie"]}
        self.assertNotIn("verbali", r)
        self.assertNotIn("fatture", r)
        self.assertEqual((r["contratti"]["scaricabile"], r["contratti"]["eventi"]), (False, None))
        self.assertEqual(r["affitti"]["eventi"], 0)  # le righe delle locazioni attive chiedono «Usa» su quella scheda
        self.assertIn("«Usa»", self.ics("categorie=contratti", 403))
        self.ics("categorie=fatture", 403)
        self.c.post("/api/v1/auth/logout", base_url=ENTE)
        self.c.delete_cookie("sessione")
        self.assertIn(self.app_anonima(), (401, 403))

    def app_anonima(self) -> int:
        return self.c.application.test_client().get(K, base_url=ENTE).status_code


if __name__ == "__main__":
    unittest.main()
