"""Archivi → Webhook via HTTP (api/src/routers/webhook.py) con un portale Bitrix24 finto: indirizzo
solo https, salvato cifrato e mostrato mascherato (mai nelle risposte né nell'audit), permessi
della scheda (Mostra vede, Usa modifica e applica), prova di connessione con il controllo delle
uscite, anteprima e applica eseguite dal worker (common/webhook/giri.py), registro dei giri, e
invio immediato dopo il cambio del RUP di un contratto (giro automatico con le e-mail già note).
    cd api/tests && python test_webhook_api.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.cifratura import decifra  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, GruppoVoce, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.nocobase.modelli import Contratto  # noqa: E402
from common.riservatezza.modelli import UscitaRegistrata  # noqa: E402
from common.tests.bitrix24_finto import URL, Bitrix24Finto  # noqa: E402
from common.webhook import giri  # noqa: E402
from common.webhook.modelli import GiroWebhook, Webhook  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://webhook.example.it"
P = "/api/v1/archivi/webhook"
CHIAVE = "chiave-di-prova-dei-segreti"


async def _senza_attesa(_s):
    return None


class WebhookApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                await db.execute(update(Contratto).where(Contratto.id == 1).values(bitrix_id=101))
                await db.execute(update(Contratto).where(Contratto.id == 2).values(bitrix_id=102))
                await db.execute(update(Contratto).where(Contratto.id == 5).values(bitrix_id=105))
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="webhook.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("tecnico", [Ruolo.REDATTORE]), ("ospite", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                                ruoli=ruoli))  # fmt: skip
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                tecnici = gruppi["TECNICI"]
                gv = await db.get(GruppoVoce, (tecnici.id, "archivi.webhook"))
                if gv is None:
                    db.add(GruppoVoce(gruppo_id=tecnici.id, voce="archivi.webhook", permesso=G.MOSTRA))
                else:
                    gv.permesso = G.MOSTRA
                G.assegna(await db.scalar(select(User).where(User.username == "tecnico")), tecnici)
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/", chiave_cifratura=CHIAVE,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.finto = Bitrix24Finto(
            utenti=[{"ID": "11", "EMAIL": "paolo.bianco@ausl.example.it", "ACTIVE": True, "NAME": "Paolo", "LAST_NAME": "Bianco"}],
            elementi={101: {"id": 101, "title": "25L07", "ufCrm13Rup": 99, "assignedById": 99},
                      102: {"id": 102, "title": "24S05", "ufCrm13Rup": 11, "assignedById": 11},
                      105: {"id": 105, "title": "26L19", "ufCrm13Rup": 3, "assignedById": 3}})  # fmt: skip
        import routers.webhook as r_webhook

        cls.r_webhook = r_webhook
        r_webhook._HTTP = cls.finto.client()

    @classmethod
    def tearDownClass(cls):
        cls.r_webhook._HTTP = None
        cls.cartella.cleanup()

    def _client(self, username="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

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

    def _esegui_giro(self, giro_id):
        """Quello che fa il worker (worker/src/webhook.py), con il portale finto e senza attese."""
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                fabbrica = async_sessionmaker(motore, expire_on_commit=False)
                return await giri.esegui_giro(fabbrica, fabbrica, giro_id, CHIAVE, http=self.finto.client(),
                                              attesa=_senza_attesa, nocobase_ente="ausl")  # fmt: skip
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def test_webhook_bitrix24(self):
        c = self._client()
        vuoto = c.get(P, base_url=ENTE).get_json()
        self.assertEqual(vuoto["webhook"], [])
        self.assertEqual(vuoto["predefiniti"]["entity_type_id"], 1044)
        self.assertIn("copie notturne", vuoto["avviso"])
        # solo https e il formato del webhook in ingresso
        http = c.post(P, base_url=ENTE, json={"nome": "Portale", "url": URL.replace("https", "http")})
        self.assertEqual(http.status_code, 422)
        r = c.post(P, base_url=ENTE, json={"nome": "Portale Bitrix24", "url": URL})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        w = r.get_json()
        self.assertEqual(w["url_mascherato"], "https://portale.example.it/rest/7/••••••/")
        self.assertTrue(w["url_impostato"] and w["esterno"])
        self.assertFalse(w["attivo"])
        self.assertEqual(w["mappatura"]["campi_rup"], {"ufCrm13Rup": True, "assignedById": True})
        salvato = self._db(lambda db: db.get(Webhook, w["id"]))
        self.assertNotIn("codicesegreto123", salvato.url_cifrato)
        self.assertEqual(decifra(salvato.url_cifrato, CHIAVE), URL)
        self.assertNotIn("codicesegreto123", json.dumps(c.get(P, base_url=ENTE).get_json()))

        # permessi: Mostra vede ma non modifica né avvia; senza permesso niente
        t = self._client("tecnico")
        self.assertEqual(t.get(P, base_url=ENTE).status_code, 200)
        self.assertEqual(t.put(f"{P}/{w['id']}", base_url=ENTE, json={"attivo": True}).status_code, 403)
        self.assertEqual(t.post(f"{P}/{w['id']}/giri", base_url=ENTE, json={"modalita": "anteprima"}).status_code, 403)
        self.assertEqual(t.post(f"{P}/{w['id']}/prova", base_url=ENTE).status_code, 403)
        self.assertEqual(self._client("ospite").get(P, base_url=ENTE).status_code, 403)

        # prova di connessione: sola lettura, passa dal controllo delle uscite (portale esterno)
        v = c.post(f"{P}/{w['id']}/prova", base_url=ENTE).get_json()
        self.assertEqual(v["ultimo_esito"], "OK", v)
        self.assertEqual(v["prova"]["utente"], "Servizio AURA")
        self.assertIn({"entity_type_id": 1044, "titolo": "Contratti"}, v["prova"]["entita"])
        self.assertFalse(self.finto.metodi("crm.item.update"))
        uscite = self._db(lambda db: db.scalars(select(UscitaRegistrata)))
        uscite = list(uscite)
        self.assertTrue(uscite and all("portale.example.it" in u.destinazione for u in uscite))
        self.assertFalse(any("codicesegreto123" in (u.destinazione + (u.motivo or "")) for u in uscite))
        campi = c.get(f"{P}/{w['id']}/campi?entity_type_id=1044", base_url=ENTE).get_json()["campi"]
        self.assertIn("ufCrm13Rup", [x["nome"] for x in campi if x["tipo"] == "user"])

        # applica solo con il webhook attivo; anteprima sì
        self.assertEqual(c.post(f"{P}/{w['id']}/giri", base_url=ENTE, json={"modalita": "applica"}).status_code, 409)
        g = c.post(f"{P}/{w['id']}/giri", base_url=ENTE, json={"modalita": "anteprima", "conferma_uscita": True})
        self.assertEqual(g.status_code, 202, g.get_data(as_text=True))
        self.assertEqual(self._esegui_giro(g.get_json()["id"]), "COMPLETATO")
        a = c.get(f"{P}/giri/{g.get_json()['id']}", base_url=ENTE).get_json()
        self.assertEqual(a["conteggi"]["da_aggiornare"], 1, a)  # 25L07 (il 4 è senza bitrix_id)
        self.assertEqual(a["conteggi"]["allineato"], 1)
        self.assertEqual(a["conteggi"]["rup_non_in_bitrix"], 1)  # Luca non è in Bitrix24
        self.assertEqual(a["conteggi"]["senza_bitrix_id"], 1)
        self.assertFalse(self.finto.metodi("crm.item.update"))
        # l'invio delle e-mail confermato è registrato fra le uscite con chi ha confermato
        conferme = self._db(lambda db: db.scalars(select(UscitaRegistrata).where(UscitaRegistrata.esito == "confermato")))
        self.assertEqual([u.utente for u in conferme], ["admin"])

        # attivazione, invio automatico, applica
        v = c.put(f"{P}/{w['id']}", base_url=ENTE, json={"attivo": True, "automatica": True}).get_json()
        self.assertTrue(v["attivo"] and v["configurato"])
        g = c.post(f"{P}/{w['id']}/giri", base_url=ENTE, json={"modalita": "applica", "conferma_uscita": True}).get_json()
        self.assertEqual(self._esegui_giro(g["id"]), "COMPLETATO")
        self.assertEqual(self.finto.elementi[101]["ufCrm13Rup"], 11)
        self.assertEqual(self.finto.elementi[101]["assignedById"], 11)
        self.assertEqual(self.finto.elementi[105]["ufCrm13Rup"], 3)  # Luca non in Bitrix24: non toccato
        self.assertEqual(c.get(P, base_url=ENTE).get_json()["webhook"][0]["utenti_noti"], 1)
        registro = c.get(f"{P}/{w['id']}/giri", base_url=ENTE).get_json()["giri"]
        self.assertEqual(sorted(x["modalita"] for x in registro), ["ANTEPRIMA", "APPLICA"])
        self.assertEqual(next(x for x in registro if x["modalita"] == "APPLICA")["conteggi"]["aggiornato"], 1)

        # cambio del RUP di un contratto da AURA: invio immediato del solo contratto, senza
        # conferma (giro automatico) ma con l'e-mail già nota, quindi senza inviarla
        self.assertEqual(c.put("/api/v1/contratti/contratti/5", base_url=ENTE,
                               json={"rup_email": "paolo.bianco@ausl.example.it"}).status_code, 200)
        automatici = self._db(lambda db: db.scalars(select(GiroWebhook).where(GiroWebhook.origine == "contratto")))
        automatici = list(automatici)
        self.assertEqual(len(automatici), 1)
        self.assertEqual(automatici[0].richiesta, {"contratti": [5]})
        prima = len(self.finto.metodi("user.get"))
        self.assertEqual(self._esegui_giro(automatici[0].id), "COMPLETATO")
        self.assertEqual(len(self.finto.metodi("user.get")), prima)
        self.assertEqual(self.finto.elementi[105], {"id": 105, "title": "26L19", "ufCrm13Rup": 11, "assignedById": 11})

        # audit: le modifiche della configurazione senza l'indirizzo
        voci = self._db(lambda db: db.scalars(select(AuditLog).where(AuditLog.entita == "webhook")))
        voci = list(voci)
        self.assertEqual({v.azione for v in voci}, {"CREATO", "MODIFICATO", "APPLICA"})
        self.assertNotIn("codicesegreto123", json.dumps([v.dettaglio for v in voci]))
        # indirizzo tolto: si disattiva
        v = c.put(f"{P}/{w['id']}", base_url=ENTE, json={"url": ""}).get_json()
        self.assertFalse(v["attivo"] or v["url_impostato"])
        self.assertEqual(c.delete(f"{P}/{w['id']}", base_url=ENTE).status_code, 204)


if __name__ == "__main__":
    unittest.main()
