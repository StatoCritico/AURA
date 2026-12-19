"""Vocabolario CPV via HTTP (api/src/routers/cpv.py): albero, ricerca, dettaglio con il percorso, proposte di
AURA (lessicali e riordinate da un modello finto, registrate nel Registro IA con la funzione «cpv»),
stato, «Aggiorna ora» e importazione del file di TED, permessi (Contratti o Archivi per consultare,
«Usa» su Archivi → Aggiornamenti per aggiornare).

    cd api/tests && python test_cpv_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.cpv.modelli  # noqa: E402,F401 - tabelle in Base.metadata
from aiuti_gruppi import abilita_tecnici  # noqa: E402
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.cpv import vocabolario as V  # noqa: E402
from common.cpv.modelli import AggiornamentoCpv, CodiceCpv  # noqa: E402
from common.llm import LlmClient  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, GruppoVoce, RegistroIa, User  # noqa: E402
from common.riservatezza import uscite  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://cpv.example.it"
P = "/api/v1/cpv"


class ModelloFinto(LlmClient):
    """Sceglie il terzo candidato dell'elenco (riga «- codice | ...»), con un motivo."""

    provider = "openai_compatibile"

    def __init__(self):
        super().__init__("interno-prova")
        self.messaggi = []

    async def _completa(self, sistema, messaggi, *, formato, redazione, assistente=False):
        self.messaggi.append(messaggi[-1]["content"])
        codici = re.findall(r"^- (\d{8}-\d) \|", messaggi[-1]["content"], re.M)
        return json.dumps({"scelte": [{"codice": codici[2], "motivo": "Scelto dal modello di prova."}]})


class CpvApi(unittest.TestCase):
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
                ente = Ente(codice="cpv", nome="Ente di prova", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="cpv.example.it", ente_id=ente.id))
                for username in ("admin", "tecnico", "ospite"):
                    db.add(User(ente_id=ente.id, username=username, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                                ruoli=["ADMIN"] if username == "admin" else []))  # fmt: skip
                await db.commit()
                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.commit()
                await abilita_tecnici(db, ("contratti",))
                utenti = {u.username: u for u in (await db.scalars(select(User))).all()}
                G.assegna(utenti["admin"], gruppi["ADMIN"])
                G.assegna(utenti["ospite"], gruppi["VISITATORI"])
                for gruppo, voce, permesso in ((gruppi["TECNICI"], "archivi.aggiornamenti", G.MOSTRA),
                                               *((gruppi["VISITATORI"], v, G.INATTIVO) for v in G.FOGLIE
                                                 if v.startswith(("contratti", "archivi")))):  # fmt: skip
                    gv = await db.get(GruppoVoce, (gruppo.id, voce))
                    if gv is None:
                        db.add(GruppoVoce(gruppo_id=gruppo.id, voce=voce, permesso=permesso))
                    else:
                        gv.permesso = permesso
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40,
            cookie_secure=False, llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
            chiave_cifratura="c" * 40, mcp_limite_chiamate=0,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.modello = ModelloFinto()
        cls.app.state.llm = cls.modello
        V.imposta(None)

    @classmethod
    def tearDownClass(cls):
        uscite.reimposta_configurazione()
        V.imposta(None)
        cls.cartella.cleanup()

    def _client(self, username):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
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

    def test_1_consultazione_e_proposte(self):
        c = self._client("tecnico")
        radice = self._ok(c.get(f"{P}/albero", base_url=ENTE))
        self.assertEqual(len(radice["figli"]), 45)
        self.assertEqual(radice["figli"][0]["codice"], "03000000-1")
        self.assertFalse(radice["figli"][0]["proponibile"])
        figli = self._ok(c.get(f"{P}/albero?padre=45330000&natura=servizi", base_url=ENTE))
        self.assertEqual(figli["padre"]["codice"], "45330000-9")
        x = {f["codice"]: f for f in figli["figli"]}
        self.assertTrue(x["45331000-6"]["proponibile"])
        self.assertFalse(x["45331000-6"]["coerente"])  # lavori, natura servizi
        self.assertEqual(c.get(f"{P}/albero?padre=99999999", base_url=ENTE).status_code, 404)

        r = self._ok(c.get(f"{P}/cerca?q=ascensori&natura=servizi", base_url=ENTE))["risultati"]
        self.assertIn("50750000-7", [x["codice"] for x in r])
        self.assertTrue(all(x["codice"][:2] >= "50" for x in r))
        r = self._ok(c.get(f"{P}/cerca?q=4533", base_url=ENTE))["risultati"]
        self.assertTrue(r and all(x["codice"].startswith("4533") for x in r))
        self.assertEqual(r[0]["percorso"][0]["codice"], "45000000-7")
        lino = self._ok(c.get(f"{P}/cerca?q=03115130", base_url=ENTE))["risultati"][0]
        self.assertIn("piattaforme regionali", lino["non_proponibile"])

        d = self._ok(c.get(f"{P}/45331000", base_url=ENTE))
        self.assertEqual((d["codice"], d["livello_nome"], len(d["percorso"])), ("45331000-6", "categoria", 4))
        self.assertIn("it", d["descrizioni"])
        self.assertEqual(c.get(f"{P}/12345678", base_url=ENTE).status_code, 404)

        corpo = {"testo": "Manutenzione degli impianti antincendio", "natura": "servizi", "usa_modello": False}
        p = self._ok(c.post(f"{P}/suggerisci", base_url=ENTE, json=corpo))
        self.assertEqual(p["proposte"][0]["codice"], "50413200-5")
        self.assertFalse(p["modello"])
        self.assertIn("ANAC", p["avviso"])
        self.assertEqual(len(p["proposte"]), 5)
        self.assertEqual(c.post(f"{P}/suggerisci", base_url=ENTE, json={"testo": " "}).status_code, 422)
        self.assertEqual(c.post(f"{P}/suggerisci", base_url=ENTE, json={"testo": "x", "natura": "boh"}).status_code, 422)

        # con il modello: sceglie fra i candidati, la richiesta si registra (funzione «cpv»)
        p = self._ok(c.post(f"{P}/suggerisci", base_url=ENTE, json=corpo | {"usa_modello": True}))
        self.assertTrue(p["modello"])
        self.assertEqual((p["proposte"][0]["fonte"], p["proposte"][0]["motivo"]), ("modello", "Scelto dal modello di prova."))
        self.assertIn("antincendio", self.modello.messaggi[-1])
        righe = self._sql(lambda db: db.scalars(select(RegistroIa).where(RegistroIa.funzione == "cpv")))
        righe = list(righe)
        self.assertEqual(len(righe), 1)
        self.assertEqual((righe[0].compito, righe[0].utente, righe[0].esito), ("cpv_utente", "tecnico", "riuscito"))

    def test_2_permessi(self):
        ospite = self._client("ospite")
        for r in (ospite.get(f"{P}/albero", base_url=ENTE), ospite.get(f"{P}/45331000", base_url=ENTE),
                  ospite.post(f"{P}/suggerisci", base_url=ENTE, json={"testo": "pulizie"}),
                  ospite.get(f"{P}/stato", base_url=ENTE)):  # fmt: skip
            self.assertEqual(r.status_code, 403)
        tecnico = self._client("tecnico")
        self._ok(tecnico.get(f"{P}/stato", base_url=ENTE))  # «Mostra» su Aggiornamenti
        self.assertEqual(tecnico.post(f"{P}/aggiorna", base_url=ENTE).status_code, 403)
        self.assertEqual(tecnico.post(f"{P}/importa", base_url=ENTE, data={"file": (io.BytesIO(b"x"), "a.xml")}).status_code, 403)

    def test_3_aggiornamenti(self):
        c = self._client("admin")
        st = self._ok(c.get(f"{P}/stato", base_url=ENTE))
        self.assertEqual(st["codici"], 0)  # tabella vuota: si usa il seme in memoria
        r = self._ok(c.post(f"{P}/aggiorna", base_url=ENTE), 202)
        r2 = self._ok(c.post(f"{P}/aggiorna", base_url=ENTE), 202)
        self.assertEqual(r["aggiornamento"], r2["aggiornamento"])  # già in coda: lo stesso
        st = self._ok(c.get(f"{P}/stato", base_url=ENTE))
        self.assertEqual((st["in_corso"]["fonte"], st["in_corso"]["stato"]), ("repository", "in_coda"))

        # importazione del file di TED (XML), applicata subito
        righe = ['<?xml version="1.0" encoding="UTF-8"?><CPV_CODE>']
        for codice, k, d in V.leggi_seme():
            d = d.replace("&", "&amp;").replace("<", "&lt;")
            righe.append(f'<CPV CODE="{codice}-{k}"><TEXT LANG="IT">{d}</TEXT><TEXT LANG="EN">EN {d}</TEXT></CPV>')
        righe.append("</CPV_CODE>")
        dati = "\n".join(righe).encode()
        st = self._ok(c.post(f"{P}/importa", base_url=ENTE, data={"file": (io.BytesIO(dati), "cpv_2008.xml")},
                             content_type="multipart/form-data"))  # fmt: skip
        self.assertEqual((st["codici"], st["validi"], st["ultimo"]["fonte"], st["ultimo"]["stato"]), (9454, 9454, "file", "fatto"))
        self.assertEqual(st["ultimo"]["lingue"], "en,it")
        self.assertEqual(st["ultimo"]["file_nome"], "cpv_2008.xml")
        n = self._sql(lambda db: db.scalar(select(CodiceCpv.descrizioni).where(CodiceCpv.codice == "45331000")))
        self.assertTrue(n["en"].startswith("EN "))
        audit = self._sql(lambda db: db.scalars(select(AuditLog.azione).where(AuditLog.entita == "cpv")))
        self.assertEqual(sorted(set(audit)), ["AGGIORNA_ORA", "IMPORTA"])
        # file non valido
        r = c.post(f"{P}/importa", base_url=ENTE, data={"file": (io.BytesIO(b"%PDF-1"), "x.pdf")},
                   content_type="multipart/form-data")  # fmt: skip
        self.assertEqual(r.status_code, 422)
        self.assertIn("Formato non riconosciuto", r.get_json()["detail"])
        corto = b'<?xml version="1.0"?><CPV_CODE><CPV CODE="45331000-6"><TEXT LANG="IT">x</TEXT></CPV></CPV_CODE>'
        r = c.post(f"{P}/importa", base_url=ENTE, data={"file": (io.BytesIO(corto), "c.xml")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 422)
        self.assertIn("solo 1 codici", r.get_json()["detail"])
        errori = self._sql(lambda db: db.scalar(select(AggiornamentoCpv.stato).where(AggiornamentoCpv.file_nome == "c.xml")))
        self.assertEqual(errori, "errore")


if __name__ == "__main__":
    unittest.main()
