"""Monitoraggio normativo via HTTP (api/src/routers/monitoraggio.py, progettazione/aura_monitoraggio.md):
temi sorvegliati (crea/modifica con URN validate, «Controlla ora», iscrizione, correzione della
classificazione) con i permessi della scheda Archivi → Aggiornamenti («Usa» per modificare,
«Mostra» per leggere e iscriversi, «Inattivo» niente), avvisi personali da segnare come letti,
preferenza «ricevi avvisi normativi» e voce nella Home.
    cd api/tests && python test_monitoraggio_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, Modulo, Ruolo, User  # noqa: E402
from common.monitoraggio.modelli import AvvisoNormativo, NovitaTema  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
M = "/api/v1/monitoraggio"
CODICE = "urn:nir:stato:decreto.legislativo:2023-03-31;36"


class MonitoraggioApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="aura", nome="AUSL", dati_json={}, moduli_json=[Modulo.REDAZIONE])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="aura.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                # Tecnici: «Usa» sugli Aggiornamenti; RUP: «Mostra»; Visitatori: Archivi inattivo
                for codice, permesso in (("TECNICI", G.USA), ("RUP", G.MOSTRA), ("VISITATORI", G.INATTIVO)):
                    gv = await db.get(GruppoVoce, (gruppi[codice].id, "archivi.aggiornamenti"))
                    if gv is None:
                        db.add(GruppoVoce(gruppo_id=gruppi[codice].id, voce="archivi.aggiornamenti", permesso=permesso))
                    else:
                        gv.permesso = permesso
                cls.utenti = {}
                for username, gruppo in (("tecnico", "TECNICI"), ("rup", "RUP"), ("visitatore", "VISITATORI")):
                    u = User(ente_id=ente.id, username=username, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                             email=f"{username}@aura.example.it", ruoli=[Ruolo.REDATTORE])  # fmt: skip
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                    await db.flush()
                    cls.utenti[username] = u.id
                cls.ente_id = ente.id
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, username):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:500])
        return r.get_json()

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    risultato = await funzione(db)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def test_temi_e_permessi(self):
        tec, rup, vis = self._client("tecnico"), self._client("rup"), self._client("visitatore")
        tema = self._ok(tec.post(f"{M}/temi", base_url=ENTE, json={
            "nome": "Revisione prezzi", "parole_chiave": "revisione prezzi\nclausole revisione",
            "norme": [{"urn": f"{CODICE}~art60"}, {"urn": CODICE}, {"urn": CODICE, "articolo": "60"}]}), 201)  # fmt: skip
        self.assertTrue(tema["iscritto"])  # chi crea il tema lo segue
        self.assertEqual(tema["frequenza_giorni"], 7)
        self.assertEqual([(n["urn"], n["articolo"]) for n in tema["norme"]], [(CODICE, None), (CODICE, "60")])
        self.assertEqual(tema["norme"][1]["citazione"], "art. 60, del D.Lgs. 31 marzo 2023, n. 36")
        self.assertTrue(tema["norme"][1]["link"].endswith(f"{CODICE}~art60"))

        # URN non valide o di norme inserite a mano
        self.assertEqual(tec.post(f"{M}/temi", base_url=ENTE, json={"nome": "X", "norme": [{"urn": "d.lgs. 36/2023"}]}).status_code, 422)
        self.assertEqual(tec.post(f"{M}/temi", base_url=ENTE, json={
            "nome": "Regolamento", "norme": [{"urn": "urn:nir:locale.aura:regolamento:2024-01-01;contratti"}]}).status_code, 422)  # fmt: skip

        # «Mostra»: legge e si iscrive, non modifica; «Inattivo»: niente
        elenco = self._ok(rup.get(f"{M}/temi", base_url=ENTE))
        self.assertEqual(elenco["classificazione"], "modello linguistico interno")
        self.assertEqual([(t["nome"], t["iscritto"], t["iscritti"]) for t in elenco["temi"]], [("Revisione prezzi", False, 1)])
        self.assertEqual(rup.post(f"{M}/temi", base_url=ENTE, json={"nome": "Altro"}).status_code, 403)
        self.assertEqual(rup.post(f"{M}/temi/{tema['id']}/controlla", base_url=ENTE).status_code, 403)
        self.assertTrue(self._ok(rup.post(f"{M}/temi/{tema['id']}/iscrizione", base_url=ENTE))["iscritto"])
        self.assertEqual(self._ok(rup.get(f"{M}/temi", base_url=ENTE))["temi"][0]["iscritti"], 2)
        self.assertFalse(self._ok(rup.delete(f"{M}/temi/{tema['id']}/iscrizione", base_url=ENTE))["iscritto"])
        self.assertEqual(vis.get(f"{M}/temi", base_url=ENTE).status_code, 403)

        # modifica, «Controlla ora»
        t = self._ok(tec.put(f"{M}/temi/{tema['id']}", base_url=ENTE, json={"frequenza_giorni": 14, "norme": [{"urn": CODICE}]}))
        self.assertEqual((t["frequenza_giorni"], len(t["norme"])), (14, 1))
        self.assertTrue(self._ok(tec.post(f"{M}/temi/{tema['id']}/controlla", base_url=ENTE), 202)["da_controllare"])

        # novità classificata dal modello, corretta dall'utente con «Usa»
        async def novita(db):
            n = NovitaTema(tema_id=tema["id"], tipo="ATTO_NUOVO", chiave="NUOVO:1", titolo="Atto nuovo", materiale=True,
                           motivazione="Pertinente", classificata_da="LLM", giro_il=datetime(2026, 12, 7, 5))  # fmt: skip
            db.add(n)
            await db.flush()
            return n.id

        nid = self._db(novita)
        self.assertEqual(rup.put(f"{M}/novita/{nid}", base_url=ENTE, json={"materiale": False}).status_code, 403)
        n = self._ok(tec.put(f"{M}/novita/{nid}", base_url=ENTE, json={"materiale": False, "motivazione": "Altro settore"}))
        self.assertEqual((n["materiale"], n["classificata_da"], n["motivazione"]), (False, "UTENTE", "Altro settore"))
        self.assertEqual(self._ok(rup.get(f"{M}/temi/{tema['id']}/novita", base_url=ENTE))["novita"][0]["materiale"], False)

        self._ok(tec.delete(f"{M}/temi/{tema['id']}", base_url=ENTE), 204)
        self.assertEqual(self._ok(tec.get(f"{M}/temi", base_url=ENTE))["temi"], [])

    def test_avvisi_preferenze_e_home(self):
        vis, tec = self._client("visitatore"), self._client("tecnico")

        async def avvisi(db):
            for username in ("visitatore", "tecnico"):
                db.add(AvvisoNormativo(ente_id=self.ente_id, user_id=self.utenti[username], tipo="NORMA",
                                       oggetto="[AURA] Norma cambiata: art. 60", testo="Testo dell'avviso"))  # fmt: skip

        self._db(avvisi)
        da_fare = {f"{v['voce']}/{v['dove']}": v["testo"] for v in self._ok(vis.get("/api/v1/home", base_url=ENTE))["da_fare"]}
        # chi non vede Archivi → Aggiornamenti va ad Atti → I miei atti
        self.assertEqual(da_fare.get("Atti/I miei atti"), "1 avviso normativo da leggere")
        da_fare = {f"{v['voce']}/{v['dove']}": v["testo"] for v in self._ok(tec.get("/api/v1/home", base_url=ENTE))["da_fare"]}
        self.assertEqual(da_fare.get("Archivi/Aggiornamenti"), "1 avviso normativo da leggere")

        miei = self._ok(vis.get(f"{M}/avvisi", base_url=ENTE))
        self.assertEqual((len(miei["avvisi"]), miei["da_leggere"], miei["preferenze"]), (1, 1, {"avvisi_normativi": True}))
        # l'avviso di un altro non si tocca
        altro = self._ok(tec.get(f"{M}/avvisi", base_url=ENTE))["avvisi"][0]["id"]
        self.assertEqual(vis.post(f"{M}/avvisi/{altro}/letto", base_url=ENTE).status_code, 404)
        self.assertIsNotNone(self._ok(vis.post(f"{M}/avvisi/{miei['avvisi'][0]['id']}/letto", base_url=ENTE))["letto_il"])
        self.assertNotIn("Atti/I miei atti", {f"{v['voce']}/{v['dove']}" for v in self._ok(vis.get("/api/v1/home", base_url=ENTE))["da_fare"]})
        self.assertEqual(self._ok(tec.post(f"{M}/avvisi/letti", base_url=ENTE))["segnati"], 1)

        self.assertEqual(self._ok(vis.put(f"{M}/preferenze", base_url=ENTE, json={"avvisi_normativi": False})),
                         {"avvisi_normativi": False})
        self.assertEqual(self._ok(vis.get(f"{M}/preferenze", base_url=ENTE)), {"avvisi_normativi": False})
        self.assertEqual(vis.put(f"{M}/preferenze", base_url=ENTE, json={}).status_code, 422)

        async def conta(db):
            return len(list(await db.scalars(select(AvvisoNormativo).where(AvvisoNormativo.letto_il.is_(None)))))

        self.assertEqual(self._db(conta), 0)


if __name__ == "__main__":
    unittest.main()
