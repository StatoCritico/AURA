"""AURA - Assistenti al RUP (decisione dell'utente del 19/12/2026, common/contratti/assistenti.py) via HTTP.

- Contratti → Assistenti: il RUP associa un assistente (dall'elenco dei RUP attivi, escluso se
  stesso) ai suoi contratti; anche l'amministratore, su qualunque contratto (19/12/2026, 00:10);
  nessun altro;
- l'assistente ha sul contratto gli stessi poteri del RUP (I miei atti: vede, apre, modifica ed
  elimina come il RUP) e l'audit lo dice; tolto o disattivato dall'elenco dei RUP, li perde;
- cambio del RUP del contratto: l'assistente resta, da confermare; se diventa lui il RUP, si toglie;
- la colonna non si scrive dal generico PUT /contratti; senza la migrazione 0116 la pagina lo dice.

Database SQLite temporaneo con il pacchetto AURA e il campione di NocoBase (common/nocobase/prova.py:
contratti 1, 2, 4 di Paolo Bianco, 5 di Luca Verdi) più il RUP Mario Verdi.
    cd api/tests && python -m pytest test_assistenti_rup_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from aiuti_gruppi import usa_ovunque  # noqa: E402
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contratti import assistenti as A  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402

PASSWORD = "Password-di-prova-1"
PAOLO = "paolo.bianco@ausl.example.it"
LUCA = "luca.verdi@ausl.example.it"
MARIO = "mario.verdi@ausl.example.it"
P = "/api/v1/contratti"


def _prepara(cartella: str, versione: str) -> str:
    import main  # noqa: F401 - tutti i modelli di AURA nel metadata prima del create_all
    archivio = Path(cartella) / "CONTRATTI"
    archivio.mkdir(exist_ok=True)
    os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(archivio)
    url = f"sqlite+aiosqlite:///{cartella}/prova.db"

    async def schema():
        motore = create_async_engine(url)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore, versione=versione)
        async with motore.begin() as c:
            await c.execute(text("INSERT INTO rup (id, nome, email, attivo) VALUES (3, 'Mario Verdi', :e, 1)"), {"e": MARIO})
        async with AsyncSession(motore) as db:
            ente = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={})
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio="localhost", ente_id=ente.id))
            gruppi = await G.assicura_gruppi(db, ente.id)
            for username, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO.upper()),
                                            ("luca", "RUP", LUCA), ("mario", "RUP", MARIO),
                                            ("tecnico", "TECNICI", None)):  # fmt: skip
                u = User(ente_id=ente.id, username=username, origine="LOCALE", email=email,
                         nome_completo=username.title(), password_hash=pw.calcola(PASSWORD))  # fmt: skip
                G.assegna(u, gruppi[gruppo])
                db.add(u)
            await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto")))
            await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura")))
            await db.commit()
        await motore.dispose()

    asyncio.run(schema())
    asyncio.run(usa_ovunque(url))
    return url


def _app(cartella: str, url: str):
    from main import create_app

    settings = Settings(
        _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
        llm_provider="ollama", llm_model="prova", archivio_dir=cartella, chiave_cifratura="chiave-di-prova-rup",
        secondo_fattore_amministratori=False,  # base MikeOSS: admin con la sola password nei test
    )  # fmt: skip
    return create_app(settings)


class AssistentiRupApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = _prepara(cls.cartella.name, "v8")
        cls.app = _app(cls.cartella.name, cls.url)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def _client(self, utente):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:800])
        return r.get_json()

    def _sql(self, sql: str, **parametri):
        async def esegui():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                r = await c.execute(text(sql), parametri)
                righe = r.all() if r.returns_rows else None
            await motore.dispose()
            return righe

        return asyncio.run(esegui())

    def _bozza(self, c, contratto: str) -> str:
        modello = next(m for m in c.get("/api/v1/modelli").get_json() if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")
        return self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": contratto}), 201)["id"]

    def _assistente_negli_avvisi(self, contratto: str) -> str | None:
        """Assistente al RUP letto dagli avvisi normativi (common/monitoraggio/avvisi.lettore_nocobase)."""
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from common.monitoraggio import avvisi as av

        async def leggi():
            motore = create_async_engine(self.url)
            try:
                info = await av.lettore_nocobase(async_sessionmaker(motore, expire_on_commit=False))({contratto})
            finally:
                await motore.dispose()
            return info[contratto].assistente_email

        return asyncio.run(leggi())

    def _ids(self, c) -> set[str]:
        return {b["id"] for b in self._ok(c.get("/api/v1/bozze"))}

    def test_regole_pure(self):
        attivi = {PAOLO: 1, MARIO: 1}
        self.assertTrue(A.puo_associare(rup_contratto=PAOLO, rup_utente=PAOLO.upper(), admin=False))
        self.assertFalse(A.puo_associare(rup_contratto=PAOLO, rup_utente=LUCA, admin=False))
        self.assertFalse(A.puo_associare(rup_contratto=PAOLO, rup_utente=None, admin=False))
        self.assertTrue(A.puo_associare(rup_contratto=PAOLO, rup_utente=None, admin=True))
        self.assertEqual(A.motivi_assistente(rup_contratto=PAOLO, assistente=MARIO, attivi=attivi), [])
        self.assertTrue(A.motivi_assistente(rup_contratto=PAOLO, assistente=PAOLO, attivi=attivi))
        self.assertTrue(A.motivi_assistente(rup_contratto=PAOLO, assistente=LUCA, attivi=attivi))  # non attivo
        self.assertEqual(A.avvisi(rup_contratto=LUCA, assistente=MARIO, conferma=PAOLO, attivi=attivi), [A.AVVISO_DA_CONFERMARE])
        self.assertEqual(A.avvisi(rup_contratto=PAOLO, assistente=LUCA, conferma=PAOLO, attivi=attivi), [A.AVVISO_NON_ATTIVO])

    def test_percorso_completo(self):
        paolo, mario, luca = self._client("paolo"), self._client("mario"), self._client("luca")
        tecnico, admin = self._client("tecnico"), self._client("admin")
        atto = self._bozza(tecnico, "1")  # atto di un altro utente sul contratto 1 di Paolo

        # 1. la pagina di Paolo: i suoi contratti, i RUP attivi tranne lui, nessuna associazione
        pagina = self._ok(paolo.get(P + "/assistenti"))
        self.assertTrue(pagina["disponibile"])
        self.assertFalse(pagina["admin"])
        self.assertEqual(sorted(c["codice"] for c in pagina["contratti"]), ["23I34", "24S05", "25L07"])
        self.assertEqual({r["email"] for r in pagina["rup"]}, {LUCA, MARIO})
        self.assertEqual(pagina["associazioni"], [])
        # prima dell'associazione Mario non vede l'atto
        self.assertNotIn(atto, self._ids(mario))
        self._ok(mario.get(f"/api/v1/bozze/{atto}"), 404)

        # 2. regole lato server: solo il RUP del contratto (o l'admin), assistente attivo e diverso dal RUP
        self._ok(luca.put(P + "/assistenti/1", json={"assistente_email": MARIO}), 403)
        self._ok(tecnico.put(P + "/assistenti/1", json={"assistente_email": MARIO}), 403)
        self._ok(paolo.put(P + "/assistenti/1", json={"assistente_email": PAOLO}), 422)
        self._ok(paolo.put(P + "/assistenti/1", json={"assistente_email": "nessuno@ausl.example.it"}), 422)
        self._ok(paolo.put(P + "/assistenti/5", json={"assistente_email": MARIO}), 403)  # contratto di Luca
        # il generico PUT del contratto non scrive l'assistente
        r = self._ok(admin.put(P + "/contratti/1", json={"assistente_rup_email": MARIO}), 422)
        self.assertIn("Assistenti", r["detail"] if "detail" in r else str(r))

        # 3. Paolo associa Mario al contratto 1 (maiuscole diverse: si scrive come nella tabella rup)
        riga = self._ok(paolo.put(P + "/assistenti/1", json={"assistente_email": MARIO.upper()}))
        self.assertEqual((riga["assistente_email"], riga["confermato_da"], riga["avvisi"]), (MARIO, PAOLO, []))
        self.assertEqual([a["codice"] for a in self._ok(paolo.get(P + "/assistenti"))["associazioni"]], ["25L07"])
        come = self._ok(mario.get(P + "/assistenti"))["come_assistente"]
        self.assertEqual([a["codice"] for a in come], ["25L07"])
        self.assertEqual(self._ok(mario.get(P + "/contratti/1"))["assistente_rup"], "Mario Verdi")

        # 4. Mario ha i poteri del RUP sul contratto 1: vede, apre, modifica (audit «come assistente»)
        self.assertIn(atto, self._ids(mario))
        self._ok(mario.get(f"/api/v1/bozze/{atto}"))
        self._ok(mario.put(f"/api/v1/bozze/{atto}", json={"valori": {"oggetto": "modificato dall'assistente"}}))
        dettagli = self._sql("SELECT dettaglio FROM audit_log WHERE entita = 'bozza' AND entita_id = :i AND azione = 'MODIFICATA'",
                             i=atto)  # fmt: skip
        self.assertTrue(any('"come_assistente_rup": true' in str(d[0]).lower() or "come_assistente_rup" in str(d[0])
                            for d in dettagli), dettagli)  # fmt: skip
        # ...ma non sugli altri contratti di Paolo
        altro = self._bozza(tecnico, "4")
        self.assertNotIn(altro, self._ids(mario))
        # il filtro «per RUP» dell'admin conta il solo RUP: Mario non ha contratti come RUP
        self.assertNotIn(atto, {b["id"] for b in self._ok(admin.get(f"/api/v1/bozze?rup={MARIO}"))})
        self.assertIn(atto, {b["id"] for b in self._ok(admin.get(f"/api/v1/bozze?rup={PAOLO}"))})
        # audit dell'associazione
        azioni = self._sql("SELECT azione, dettaglio FROM audit_log WHERE entita = 'contratti.assistenti' ORDER BY created_at")
        self.assertEqual(azioni[0][0], "ASSOCIA")

        # avvisi normativi (19/12/2026): anche all'assistente al RUP con i poteri
        self.assertEqual(self._assistente_negli_avvisi("1"), MARIO)

        # 5. Mario disattivato nell'elenco dei RUP: associazione ignorata e segnalata
        self._sql("UPDATE rup SET attivo = 0 WHERE email = :e", e=MARIO)
        self.assertNotIn(atto, self._ids(mario))
        self.assertIsNone(self._assistente_negli_avvisi("1"))  # senza poteri niente avvisi
        riga = self._ok(paolo.get(P + "/assistenti"))["associazioni"][0]
        self.assertIn(A.AVVISO_NON_ATTIVO, riga["avvisi"])
        self._sql("UPDATE rup SET attivo = 1 WHERE email = :e", e=MARIO)
        self.assertIn(atto, self._ids(mario))

        # 6. l'admin cambia il RUP del contratto 1 in Luca: l'assistente resta, da confermare
        vista = self._ok(admin.put(P + "/contratti/1", json={"rup_email": LUCA}))
        self.assertIn("Assistenti", vista["avviso_assistente"])
        self.assertEqual(vista["assistente_rup_email"], MARIO)
        self.assertEqual(self._ok(paolo.get(P + "/assistenti"))["associazioni"], [])  # non è più suo
        riga = next(a for a in self._ok(luca.get(P + "/assistenti"))["associazioni"] if a["codice"] == "25L07")
        self.assertIn(A.AVVISO_DA_CONFERMARE, riga["avvisi"])
        self.assertIn(atto, self._ids(mario))  # i poteri restano
        self._ok(paolo.put(P + "/assistenti/1", json={"assistente_email": MARIO}), 403)  # Paolo non è più il RUP
        riga = self._ok(luca.put(P + "/assistenti/1", json={"assistente_email": MARIO}))  # Luca conferma
        self.assertEqual((riga["confermato_da"], riga["avvisi"]), (LUCA, []))

        # 7. l'admin associa su un contratto non suo (5 di Luca) e l'audit lo dice
        self._ok(admin.put(P + "/assistenti/5", json={"assistente_email": PAOLO}))
        pagina = self._ok(admin.get(P + "/assistenti"))
        self.assertTrue(pagina["admin"])
        self.assertEqual(len(pagina["contratti"]), 6)  # tutti i contratti validi
        self.assertEqual({a["codice"] for a in pagina["associazioni"]}, {"25L07", "26L19"})
        ultimo = self._sql("SELECT dettaglio FROM audit_log WHERE entita = 'contratti.assistenti' AND entita_id = '5'")
        self.assertIn("da_amministratore", str(ultimo[0][0]))
        self.assertIn("true", str(ultimo[0][0]).lower())

        # 8. il RUP del contratto 5 diventa Paolo, che ne era l'assistente: l'associazione si toglie
        vista = self._ok(admin.put(P + "/contratti/5", json={"rup_email": PAOLO}))
        self.assertIsNone(vista["assistente_rup_email"])
        self.assertIn("tolta", vista["avviso_assistente"])

        # 9. il RUP cambia e-mail (scheda RUP, amministratore): l'associazione segue la persona
        self._ok(admin.put(P + "/rup/3", json={"email": "m.verdi@ausl.example.it"}))
        self.assertEqual(self._sql("SELECT assistente_rup_email FROM contratti WHERE id = 1")[0][0], "m.verdi@ausl.example.it")
        self._ok(admin.put(P + "/rup/3", json={"email": MARIO}))

        # 10. Luca toglie l'associazione: Mario perde i poteri
        self._ok(luca.delete(P + "/assistenti/1"))
        self.assertNotIn(atto, self._ids(mario))
        self._ok(luca.delete(P + "/assistenti/1"), 404)
        azioni = [a for (a,) in self._sql("SELECT azione FROM audit_log WHERE entita = 'contratti.assistenti'")]
        self.assertEqual(sorted(azioni), ["ASSOCIA", "ASSOCIA", "CONFERMA", "TOGLIE"])


class AssistentiSenzaMigrazione(unittest.TestCase):
    """Archivio senza la colonna (migrazione 0116 non eseguita): la pagina lo dice, niente scritture."""

    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        url = _prepara(cls.cartella.name, "v7")
        cls.app = _app(cls.cartella.name, url)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def test_senza_colonna(self):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", json={"username": "paolo", "password": PASSWORD}).status_code, 200)
        r = c.get(P + "/assistenti")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertFalse(r.get_json()["disponibile"])
        self.assertIn("0116", r.get_json()["messaggio"])
        self.assertEqual(c.put(P + "/assistenti/1", json={"assistente_email": MARIO}).status_code, 409)
        # I miei atti funziona come prima
        self.assertEqual(c.get("/api/v1/bozze").status_code, 200)
        self.assertIsNone(c.get(P + "/contratti/1").get_json()["assistente_rup"])


if __name__ == "__main__":
    unittest.main()
