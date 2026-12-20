"""Amministrazione → Registro IA via HTTP (S2, api/src/routers/registro_ia.py): solo l'amministratore
(403 agli altri gruppi, anche con la scheda «Usa»), righe del solo ente, filtri, pagine da 50,
collegamento al registro delle uscite, esportazione CSV con «;» e formule neutralizzate, riepilogo,
giorni di conservazione (con l'audit e l'avviso per 0); registrazione dal gancio centrale durante una
richiesta all'assistente e dal server MCP di AURA, senza contenuti.

    cd api/tests && python test_registro_ia_api.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from aiuti_gruppi import abilita_tecnici  # noqa: E402
from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.llm import LlmClient  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, Modulo, RegistroIa, Ruolo, User  # noqa: E402
from common.riservatezza import uscite  # noqa: E402
from common.riservatezza.modelli import UscitaRegistrata  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://registro.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/registro-ia"
SEGRETO = "Mario Inventato, via delle Prove 1"


class ModelloFinto(LlmClient):
    """Modello interno finto che passa dal gancio centrale di LlmClient."""

    provider = "openai_compatibile"

    def __init__(self):
        super().__init__("interno-prova")

    async def _completa(self, sistema, messaggi, *, formato, redazione, assistente=False):
        return "Risposta del modello"


class RegistroIaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="registro", nome="Ente di prova", dati_json={}, moduli_json=[Modulo.ASSISTENTE])
                altro = Ente(codice="altro", nome="Altro", dati_json={}, moduli_json=[])
                db.add_all([ente, altro])
                await db.flush()
                cls.ente_id, cls.altro_id = ente.id, altro.id
                db.add_all([EnteDominio(dominio="registro.example.it", ente_id=ente.id),
                            EnteDominio(dominio="altro.example.it", ente_id=altro.id)])  # fmt: skip
                for username, ruoli, e in [("admin", [Ruolo.ADMIN], ente), ("tecnico", [], ente),
                                           ("ospite", [], ente), ("admin2", [Ruolo.ADMIN], altro)]:  # fmt: skip
                    db.add(User(ente_id=e.id, username=username, origine="LOCALE", nome_completo=username.title(),
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                await db.commit()
                from common import gruppi as G

                gruppi = await G.assicura_gruppi(db, cls.ente_id)
                await G.assicura_gruppi(db, cls.altro_id)
                await db.commit()
                # i Tecnici hanno anche la scheda Registro IA con «Usa»: non basta, serve l'amministratore
                await abilita_tecnici(db, ("amministrazione.registro_ia", "atti.assistente"))
                utenti = {u.username: u for u in (await db.scalars(select(User))).all()}
                G.assegna(utenti["ospite"], gruppi["VISITATORI"])
                G.assegna(utenti["admin"], gruppi["ADMIN"])
                altri = await G.assicura_gruppi(db, cls.altro_id)
                G.assegna(utenti["admin2"], altri["ADMIN"])
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
            chiave_cifratura="c" * 40, mcp_limite_chiamate=0,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.app.state.llm = ModelloFinto()

    @classmethod
    def tearDownClass(cls):
        uscite.reimposta_configurazione()
        cls.cartella.cleanup()

    def _client(self, username, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:500])
        return r.get_json()

    def _sql(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                risultato = await funzione(db)
                await db.commit()
            await motore.dispose()
            return risultato

        return asyncio.run(esegui())

    def _righe_di_prova(self):
        adesso = datetime.now().replace(microsecond=0)

        async def righe(db):
            await db.execute(RegistroIa.__table__.delete())
            await db.execute(UscitaRegistrata.__table__.delete())
            uscita = UscitaRegistrata(ente_id=self.ente_id, tipo="LLM", destinazione="Modello esterno", esito="consenti",
                                      modalita="bilanciata", categorie=["EMAIL"], motivo="Dati ammessi")  # fmt: skip
            db.add(uscita)
            await db.flush()
            for i in range(55):
                db.add(RegistroIa(ente_id=self.ente_id, utente="mario", funzione="assistente", compito="assistente_sistema",
                                  destinazione="interno", esito="riuscito", caratteri_inviati=100, caratteri_ricevuti=10,
                                  creato_il=adesso - timedelta(minutes=i)))  # fmt: skip
            db.add(RegistroIa(ente_id=self.ente_id, utente="anna", funzione="verifica", compito="=HYPERLINK(\"x\")",
                              destinazione="esterno", esito="rifiutato", uscita_id=uscita.id, oggetto="bozza",
                              oggetto_id="b-1", segnalazioni={"errore": "UscitaBloccata"}, creato_il=adesso))  # fmt: skip
            db.add(RegistroIa(ente_id=self.ente_id, utente="anna", funzione="trasparenza", esito="errore",
                              creato_il=adesso - timedelta(days=40)))  # fuori dagli ultimi 30 giorni
            db.add(RegistroIa(ente_id=self.altro_id, utente="altro", funzione="assistente", esito="riuscito",
                              creato_il=adesso))  # fmt: skip
            return uscita.id

        return self._sql(righe)

    def test_1_solo_amministratore(self):
        for username in ("tecnico", "ospite"):
            c = self._client(username)
            for percorso in ("", "/esporta", "/riepilogo", "/conservazione"):
                self.assertEqual(c.get(f"{P}{percorso}", base_url=ENTE).status_code, 403, (username, percorso))
            self.assertEqual(c.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": 1}).status_code, 403)
        self.assertEqual(self.app.test_client().get(P, base_url=ENTE).status_code, 401)

    def test_2_elenco_filtri_e_pagine(self):
        uscita_id = self._righe_di_prova()
        admin = self._client("admin")
        r = self._ok(admin.get(P, base_url=ENTE))
        self.assertEqual((r["totale"], r["pagine"], r["per_pagina"], len(r["righe"])), (56, 2, 50, 50))
        self.assertEqual(len(self._ok(admin.get(f"{P}?pagina=2", base_url=ENTE))["righe"]), 6)
        self.assertEqual(self._ok(admin.get(f"{P}?pagina=999999999999", base_url=ENTE))["righe"], [])
        (v,) = self._ok(admin.get(f"{P}?utente=anna", base_url=ENTE))["righe"]
        self.assertEqual((v["funzione"], v["esito"], v["oggetto"], v["oggetto_id"]), ("verifica", "rifiutato", "bozza", "b-1"))
        self.assertEqual(v["uscita"], {"id": uscita_id, "esito": "consenti", "modalita": "bilanciata",
                                       "categorie": ["EMAIL"], "motivo": "Dati ammessi"})  # fmt: skip
        self.assertEqual(self._ok(admin.get(f"{P}?destinazione=esterno", base_url=ENTE))["totale"], 1)
        self.assertEqual(self._ok(admin.get(f"{P}?esito=riuscito&funzione=assistente", base_url=ENTE))["totale"], 55)
        self.assertEqual(self._ok(admin.get(f"{P}?oggetto=bozza&oggetto_id=b-1", base_url=ENTE))["totale"], 1)
        # periodo: la riga di 40 giorni fa
        dal = (datetime.now() - timedelta(days=45)).date().isoformat()
        self.assertEqual(self._ok(admin.get(f"{P}?dal={dal}&funzione=trasparenza", base_url=ENTE))["totale"], 1)
        self.assertEqual(self._ok(admin.get(f"{P}?funzione=trasparenza", base_url=ENTE))["totale"], 0)
        self.assertEqual(admin.get(f"{P}?dal=2026-12-10&al=2026-12-01", base_url=ENTE).status_code, 422)
        self.assertEqual(admin.get(f"{P}?esito=boh", base_url=ENTE).status_code, 422)
        # l'amministratore di un altro ente vede solo le sue righe
        altro = self._ok(self._client("admin2", ALTRO).get(P, base_url=ALTRO))
        self.assertEqual([x["utente"] for x in altro["righe"]], ["altro"])

    def test_3_csv_e_riepilogo(self):
        self._righe_di_prova()
        admin = self._client("admin")
        r = admin.get(f"{P}/esporta", base_url=ENTE)
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.headers["Content-Type"])
        self.assertIn("attachment", r.headers["Content-Disposition"])
        testo = r.get_data().decode("utf-8-sig")
        righe = list(csv.reader(io.StringIO(testo), delimiter=";"))
        self.assertEqual(righe[0][:3], ["Data e ora", "Utente", "Funzione"])
        self.assertEqual(len(righe), 1 + 56)
        anna = next(x for x in righe if x[1] == "anna")
        self.assertEqual(anna[3], "'=HYPERLINK(\"x\")")  # formula neutralizzata
        self.assertEqual((anna[14], anna[15]), ("Rifiutato dal controllo delle uscite", "consenti"))
        filtrate = list(csv.reader(io.StringIO(admin.get(f"{P}/esporta?utente=anna", base_url=ENTE)
                                               .get_data().decode("utf-8-sig")), delimiter=";"))  # fmt: skip
        self.assertEqual(len(filtrate), 2)
        s = self._ok(admin.get(f"{P}/riepilogo", base_url=ENTE))
        self.assertEqual((s["totale"], s["caratteri_inviati"], s["caratteri_ricevuti"]), (56, 5500, 550))
        self.assertEqual([(x["chiave"], x["conteggio"]) for x in s["per_funzione"]], [("assistente", 55), ("verifica", 1)])
        self.assertEqual(s["per_funzione"][0]["etichetta"], "Assistente (messaggi)")
        self.assertEqual({x["chiave"]: x["conteggio"] for x in s["per_utente"]}, {"mario": 55, "anna": 1})
        self.assertEqual({x["chiave"]: x["conteggio"] for x in s["per_destinazione"]}, {"interno": 55, "esterno": 1})
        self.assertEqual({x["chiave"]: x["conteggio"] for x in s["per_esito"]}, {"riuscito": 55, "rifiutato": 1})

    def test_4_conservazione(self):
        admin = self._client("admin")
        c = self._ok(admin.get(f"{P}/conservazione", base_url=ENTE))
        self.assertEqual((c["giorni"], c["predefiniti"], c["scelti_dall_ente"], c["avviso"]), (184, 184, False, None))
        self.assertEqual(admin.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": -1}).status_code, 422)
        c = self._ok(admin.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": 0}))
        self.assertEqual((c["giorni"], c["scelti_dall_ente"], c["modificata_da"]), (0, True, "admin"))
        self.assertIn("non si cancella mai", c["avviso"])
        c = self._ok(admin.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": 30}))
        self.assertEqual(c["giorni"], 30)
        self.assertIn("almeno sei mesi", c["avviso"])  # sotto i sei mesi dell'AI Act
        c = self._ok(admin.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": 365}))
        self.assertEqual((c["giorni"], c["avviso"]), (365, None))
        c = self._ok(admin.put(f"{P}/conservazione", base_url=ENTE, json={"giorni": None}))
        self.assertEqual((c["giorni"], c["scelti_dall_ente"]), (184, False))
        voci = self._sql(lambda db: db.scalars(select(AuditLog).where(AuditLog.entita == "registro_ia")
                                               .order_by(AuditLog.id)))  # fmt: skip
        self.assertEqual([a.dettaglio for a in voci.all()], [{"prima": None, "dopo": 0}, {"prima": 0, "dopo": 30},
                                                              {"prima": 30, "dopo": 365},
                                                              {"prima": 365, "dopo": None}])  # fmt: skip

    def test_5_registrato_dall_assistente_e_dal_server_mcp(self):
        self._sql(lambda db: db.execute(RegistroIa.__table__.delete()))
        tecnico = self._client("tecnico")
        r = tecnico.post("/api/v1/assistente/messaggi", base_url=ENTE,
                         json={"messaggi": [{"role": "user", "content": f"Scrivi una lettera a {SEGRETO}"}]})
        self.assertEqual(self._ok(r)["testo"], "Risposta del modello")
        # server MCP di AURA: chiave personale dell'amministratore e uno strumento di calcolo
        admin = self._client("admin")
        chiave = self._ok(admin.post("/api/v1/mcp/chiavi", base_url=ENTE, json={"nome": "prova"}), 201)["chiave"]
        corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "converti", "arguments": {"valore": 1, "coefficiente": 2, "unita_da": "a", "unita_a": "b"}}}
        r = self.app.test_client().post("/api/v1/mcp", base_url=ENTE, json=corpo,
                                        headers={"Authorization": f"Bearer {chiave}"})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        righe = {x["funzione"]: x for x in self._ok(admin.get(P, base_url=ENTE))["righe"]}
        a = righe["assistente"]
        self.assertEqual((a["utente"], a["compito"], a["modello"], a["destinazione"], a["esito"]),
                         ("tecnico", "assistente_sistema", "interno-prova", "interno", "riuscito"))
        self.assertEqual(a["caratteri_ricevuti"], len("Risposta del modello"))
        m = righe["mcp_server"]
        self.assertEqual((m["utente"], m["compito"], m["esito"], m["oggetto"]), ("admin", "converti", "riuscito", "chiave_mcp"))
        self.assertGreater(m["caratteri_inviati"], 0)
        tutte = self._sql(lambda db: db.scalars(select(RegistroIa)))
        self.assertNotIn("Inventato", json.dumps([{c.name: getattr(x, c.name) for c in RegistroIa.__table__.columns}
                                                  for x in tutte.all()], default=str))  # fmt: skip


if __name__ == "__main__":
    unittest.main()
