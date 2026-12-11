"""AURA - "I miei atti" con il filtro per RUP e gruppi di primo livello delle fasi, via HTTP.

- Admin e Amministrativi: vedono gli atti di tutti, filtro per RUP libero (predefinito "Tutti").
- RUP (gruppo RUP e/o e-mail nella tabella `rup` di NocoBase): filtro bloccato su di lui, il
  server ignora il parametro `rup`; vede i propri atti e quelli dei suoi contratti.
- Altri gruppi: solo i propri atti, come prima; il filtro restringe soltanto i propri.

Database SQLite temporaneo con il pacchetto AURA e il campione di NocoBase (common/nocobase/prova.py:
contratti 1, 2, 4 di Paolo Bianco, 5 di Luca Soprani).
    cd api/tests && python test_atti_rup_api.py
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common import atti_aura as aa  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402

PASSWORD = "Password-di-prova-1"
PAOLO = "paolo.bianco@auslromagna.it"
LUCA = "luca.soprani@auslromagna.it"


class FiltroRupApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        archivio = Path(cls.cartella.name) / "CONTRATTI"
        archivio.mkdir()
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(archivio)
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def schema():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={})
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="localhost", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)

                def nuovo(username, gruppo, email=None, nome=None):
                    u = User(ente_id=ente.id, username=username, origine="LOCALE", email=email,
                             nome_completo=nome, password_hash=pw.calcola(PASSWORD))  # fmt: skip
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)

                nuovo("admin", "ADMIN")
                nuovo("amministrativo", "AMMINISTRATIVI")
                nuovo("tecnico", "TECNICI", nome="Tecnico di prova")
                nuovo("paolo", "RUP", email=PAOLO.upper())  # e-mail con maiuscole diverse
                nuovo("luca.soprani", "TECNICI")  # RUP per username = parte prima della @
                nuovo("rupx", "RUP", email="nessuno@auslromagna.it")  # gruppo RUP, non in tabella
                nuovo("energia", "ENERGIA")
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto")))
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura")))
                await db.commit()
            await motore.dispose()

        asyncio.run(schema())
        asyncio.run(usa_ovunque(url))  # «Mostra» = sola consultazione: qui «Usa» ovunque
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls._crea_atti()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    @classmethod
    def _client_cls(cls, utente):
        c = cls.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": utente, "password": PASSWORD})
        assert r.status_code == 200, r.get_data(as_text=True)
        return c

    def _client(self, utente):
        return self._client_cls(utente)

    @classmethod
    def _crea_atti(cls):
        """Atti di prova: id per (autore, contratto)."""
        cls.atti = {}
        for autore, contratti in (("tecnico", ("1", "5", None)), ("amministrativo", ("5",)),
                                  ("paolo", ("4", "5")), ("rupx", (None,)), ("energia", ("1",))):  # fmt: skip
            c = cls._client_cls(autore)
            modello = next(m for m in c.get("/api/v1/modelli").get_json()
                           if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")  # fmt: skip
            for contratto in contratti:
                corpo = {"modello_id": modello["id"], "contratto_id": contratto}
                if contratto is None:
                    corpo["cartella"] = {"chiave": "contratti", "sottocartella": "Varie"}
                r = c.post("/api/v1/bozze", json=corpo)
                assert r.status_code == 201, r.get_data(as_text=True)
                cls.atti[(autore, contratto)] = r.get_json()["id"]

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:800])
        return r.get_json()

    def _ids(self, c, query=""):
        return {b["id"] for b in self._ok(c.get(f"/api/v1/bozze{query}"))}

    def _di(self, *chiavi):
        return {self.atti[k] for k in chiavi}

    # --- filtro per RUP ---

    def test_admin_filtro_libero(self):
        for utente in ("admin", "amministrativo"):
            c = self._client(utente)
            f = self._ok(c.get("/api/v1/atti/filtro-rup"))
            self.assertEqual(f["modalita"], "tutti", utente)
            self.assertFalse(f["bloccato"])
            self.assertIsNone(f["rup"])
            self.assertEqual(f["elimina_altrui"], utente == "admin")
            self.assertEqual({r["email"] for r in f["elenco"]}, {PAOLO, LUCA})
            # predefinito "Tutti": gli atti di tutti gli utenti
            self.assertEqual(self._ids(c), set(self.atti.values()))
            self.assertEqual(self._ids(c, "?rup=tutti"), set(self.atti.values()))
            # filtro per RUP: solo gli atti dei contratti di quel RUP (1, 2, 4 di Paolo; 5 di Luca)
            self.assertEqual(self._ids(c, f"?rup={LUCA}"),
                             self._di(("tecnico", "5"), ("amministrativo", "5"), ("paolo", "5")))  # fmt: skip
            self.assertEqual(self._ids(c, f"?rup={PAOLO}"),
                             self._di(("tecnico", "1"), ("paolo", "4"), ("energia", "1")))  # fmt: skip
            self.assertEqual(self._ids(c, "?rup=sconosciuto@x.it"), set())
            # filtri combinati: RUP e contratto
            self.assertEqual(self._ids(c, f"?rup={PAOLO}&contratto_id=4"), self._di(("paolo", "4")))
        # l'amministrativo apre e modifica l'atto di un altro, ma non lo elimina
        c = self._client("amministrativo")
        altrui = self.atti[("tecnico", "1")]
        d = self._ok(c.get(f"/api/v1/bozze/{altrui}"))
        self.assertFalse(d["proprio"])
        self.assertEqual(d["autore"], "Tecnico di prova")
        self._ok(c.put(f"/api/v1/bozze/{altrui}", json={"valori": {"oggetto": "modificato"}}))
        self._ok(c.delete(f"/api/v1/bozze/{altrui}"), 404)

    def test_rup_filtro_forzato(self):
        c = self._client("paolo")
        f = self._ok(c.get("/api/v1/atti/filtro-rup"))
        self.assertEqual(f["modalita"], "rup")
        self.assertTrue(f["bloccato"])
        self.assertEqual(f["rup"]["email"], PAOLO)
        self.assertEqual([r["email"] for r in f["elenco"]], [PAOLO])  # niente altri RUP tra cui scegliere
        # solo i contratti di cui è RUP oggi: il suo atto sul contratto 5 (di un altro RUP) non lo vede
        attesi = self._di(("tecnico", "1"), ("energia", "1"), ("paolo", "4"))
        self.assertEqual(self._ids(c), attesi)
        # cambiare il parametro non mostra gli atti di altri RUP
        self.assertEqual(self._ids(c, f"?rup={LUCA}"), attesi)
        self.assertEqual(self._ids(c, "?rup=tutti"), attesi)
        self.assertEqual(self._ids(c, "?contratto_id=5"), set())
        # gli atti dei suoi contratti si aprono e (fuori dalle fasi 00-29 Affidamento) si eliminano; quelli degli altri RUP no
        self._ok(c.get(f"/api/v1/bozze/{self.atti[('tecnico', '1')]}"))
        self._ok(c.get(f"/api/v1/bozze/{self.atti[('tecnico', '5')]}"), 404)
        self._ok(c.get(f"/api/v1/bozze/{self.atti[('tecnico', None)]}"), 404)
        self._ok(c.delete(f"/api/v1/bozze/{self.atti[('tecnico', '5')]}"), 404)
        self._ok(c.delete(f"/api/v1/bozze/{self.atti[('energia', '1')]}"), 204)

    def test_rup_per_username(self):
        c = self._client("luca.soprani")  # gruppo Tecnici, ma è RUP nella tabella
        f = self._ok(c.get("/api/v1/atti/filtro-rup"))
        self.assertTrue(f["bloccato"])
        self.assertEqual(f["rup"]["email"], LUCA)
        self.assertEqual(self._ids(c, f"?rup={PAOLO}"),
                         self._di(("tecnico", "5"), ("amministrativo", "5"), ("paolo", "5")))  # fmt: skip

    def test_gruppo_rup_senza_tabella(self):
        c = self._client("rupx")
        f = self._ok(c.get("/api/v1/atti/filtro-rup"))
        self.assertTrue(f["bloccato"])
        self.assertIsNone(f["rup"])
        self.assertIn("tabella dei RUP", f["messaggio"])
        self.assertEqual(self._ids(c, f"?rup={PAOLO}"), self._di(("rupx", None)))

    def test_altri_gruppi_solo_propri(self):
        c = self._client("tecnico")
        f = self._ok(c.get("/api/v1/atti/filtro-rup"))
        self.assertEqual(f["modalita"], "propri")
        self.assertFalse(f["bloccato"])
        propri = self._di(("tecnico", "1"), ("tecnico", "5"), ("tecnico", None))
        self.assertEqual(self._ids(c), propri)
        self.assertEqual(self._ids(c, "?rup=tutti"), propri)
        self.assertEqual(self._ids(c, f"?rup={PAOLO}"), self._di(("tecnico", "1")))  # restringe, non allarga
        self._ok(c.get(f"/api/v1/bozze/{self.atti[('paolo', '4')]}"), 404)

    # --- eliminazione (decisione del 30/11/2026) ---

    def test_eliminazione_per_gestione_della_fase(self):
        """Admin tutto; Amministrativi le fasi con gestione «Amministrativi» (Affidamento 00-29, 44,
        45) o «Mista» (41-43) di qualunque contratto; RUP i suoi nelle fasi «RUP» e «Mista»; gli
        altri gruppi i propri."""
        fasi = {f["codice"]: f["id"] for f in self._ok(self._client("tecnico").get("/api/v1/fasi"))}
        t = self._client("tecnico")
        modello = next(m for m in t.get("/api/v1/modelli").get_json() if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")

        def atto(contratto, fase):
            r = t.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": contratto, "fase_id": fasi[fase]})
            return self._ok(r, 201)["id"]

        amm, ese = atto("1", "23"), atto("1", "48")  # contratto 1: RUP Paolo
        p, a = self._client("paolo"), self._client("amministrativo")
        elenco = {b["id"]: b["eliminabile"] for b in self._ok(p.get("/api/v1/bozze"))}
        self.assertEqual((elenco[amm], elenco[ese]), (False, True))
        self._ok(p.delete(f"/api/v1/bozze/{amm}"), 404)
        self._ok(a.delete(f"/api/v1/bozze/{ese}"), 404)
        self._ok(a.delete(f"/api/v1/bozze/{amm}"), 204)  # amministrativo: fase 23 di un contratto non suo
        self._ok(p.delete(f"/api/v1/bozze/{ese}"), 204)  # RUP: fase 48 del suo contratto
        # 29_Contratto (era 11) resta nel gruppo Affidamento, 33_PFTE (era 21) no
        con, pfte = atto("1", "29"), atto("1", "33")
        elenco = {b["id"]: b["eliminabile"] for b in self._ok(p.get("/api/v1/bozze"))}
        self.assertEqual((elenco[con], elenco[pfte]), (False, True))
        self._ok(a.delete(f"/api/v1/bozze/{pfte}"), 404)
        self._ok(a.delete(f"/api/v1/bozze/{con}"), 204)
        self._ok(p.delete(f"/api/v1/bozze/{pfte}"), 204)
        # 41-43 (Mista): li eliminano entrambi; 44 Ordini e 45 Fatture: solo gli Amministrativi
        mod1, mod2, ordini, fatture = atto("1", "41"), atto("1", "43"), atto("1", "44"), atto("1", "45")
        elenco = {b["id"]: b["eliminabile"] for b in self._ok(p.get("/api/v1/bozze"))}
        self.assertEqual([elenco[x] for x in (mod1, mod2, ordini, fatture)], [True, True, False, False])
        elenco = {b["id"]: b["eliminabile"] for b in self._ok(a.get("/api/v1/bozze"))}
        self.assertEqual([elenco[x] for x in (mod1, mod2, ordini, fatture)], [True, True, True, True])
        self._ok(p.delete(f"/api/v1/bozze/{ordini}"), 404)
        self._ok(p.delete(f"/api/v1/bozze/{mod1}"), 204)
        self._ok(a.delete(f"/api/v1/bozze/{mod2}"), 204)
        self._ok(a.delete(f"/api/v1/bozze/{fatture}"), 204)
        # un altro RUP non elimina le fasi miste di un contratto non suo (non le vede nemmeno)
        self._ok(self._client("luca.soprani").delete(f"/api/v1/bozze/{ordini}"), 404)
        self._ok(a.delete(f"/api/v1/bozze/{ordini}"), 204)  # gli altri test contano gli atti
        x = atto("5", "23")
        self._ok(self._client("admin").delete(f"/api/v1/bozze/{x}"), 204)

    def test_logout_cancella_il_cookie(self):
        c = self._client("tecnico")
        r = c.post("/api/v1/auth/logout")
        self.assertEqual(r.status_code, 204)
        cookie = r.headers.get("Set-Cookie", "")
        self.assertIn("Max-Age=0", cookie)
        self.assertIn("Path=/api", cookie)
        self.assertEqual(c.get("/api/v1/bozze").status_code, 401)

    # --- verifiche e Home con lo stesso ambito (ambito_bozze) ---

    def test_verifiche_secondo_ambito(self):
        """Chi vede l'atto ne avvia e ne vede la verifica; gli altri ricevono 404."""
        t = self._client("tecnico")
        modello = next(m for m in t.get("/api/v1/modelli").get_json() if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")
        atto = self._ok(t.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "1"}), 201)["id"]
        # RUP del contratto 1 (Paolo), amministrativo, admin e autore: avviano e vedono la verifica
        per_utente = {}
        for utente in ("paolo", "amministrativo", "admin", "tecnico"):
            c = self._client(utente)
            v = self._ok(c.post("/api/v1/verifiche", json={"bozza_id": atto}), 202)
            self.assertEqual(v["bozza_id"], atto)
            per_utente[utente] = v["id"]
            elenco = {x["id"] for x in self._ok(c.get(f"/api/v1/verifiche?bozza_id={atto}"))}
            self.assertIn(v["id"], elenco, utente)
            self._ok(c.get(f"/api/v1/verifiche/{v['id']}"))
        # chi non vede l'atto (RUP di un altro contratto, altro gruppo) non ne avvia né vede le verifiche
        for utente in ("luca.soprani", "energia", "rupx"):
            c = self._client(utente)
            self._ok(c.post("/api/v1/verifiche", json={"bozza_id": atto}), 404)
            self._ok(c.get(f"/api/v1/verifiche?bozza_id={atto}"), 404)
            self._ok(c.get(f"/api/v1/verifiche/{per_utente['tecnico']}"), 404)

    def test_home_conta_gli_atti_visibili(self):
        """Il contatore della Home è il numero di atti di "I miei atti", non solo di quelli propri."""
        for utente in ("admin", "amministrativo", "paolo", "luca.soprani", "rupx", "tecnico", "energia"):
            c = self._client(utente)
            attesi = len(self._ids(c))
            voci = [v for v in self._ok(c.get("/api/v1/home"))["da_fare"] if v["voce"] == "Atti" and v["dove"] == "I miei atti"]
            self.assertEqual(voci[0]["numero"] if voci else 0, attesi, utente)
        # Paolo (RUP) conta anche gli atti degli altri sui suoi contratti
        p = self._client("paolo")
        n = next(v["numero"] for v in self._ok(p.get("/api/v1/home"))["da_fare"] if v["dove"] == "I miei atti")
        propri = sum(1 for b in self._ok(p.get("/api/v1/bozze")) if b["proprio"])
        self.assertGreater(n, propri)

    # --- gruppi delle fasi ---

    def test_gruppi_fasi_api(self):
        c = self._client("tecnico")
        gruppi = self._ok(c.get("/api/v1/fasi/gruppi"))
        self.assertEqual(gruppi[0], {"codice": "affidamento", "nome": "Affidamento",
                                     "descrizione": gruppi[0]["descrizione"], "da": 0, "a": 29})  # fmt: skip
        self.assertEqual([(g["codice"], g["da"], g["a"]) for g in gruppi],
                         [("affidamento", 0, 29), ("progettazione", 30, 39), ("esecuzione", 40, 60),
                          ("altre", 61, 90), ("chiusura", 91, 98), ("archivio", 99, 99)])  # fmt: skip
        fasi = {f["codice"]: f["gruppo"] for f in self._ok(c.get("/api/v1/fasi"))}
        self.assertEqual(fasi["00"], "affidamento")
        self.assertEqual(fasi["23"], "affidamento")
        self.assertEqual(fasi["29"], "affidamento")
        self.assertEqual(fasi["31"], "progettazione")  # DOCFAP
        self.assertEqual(fasi["37"], "progettazione")  # Pareri
        self.assertEqual(fasi["40"], "esecuzione")  # Professionisti
        self.assertEqual(fasi["59"], "esecuzione")
        self.assertEqual(fasi["98"], "chiusura")
        self.assertEqual(fasi["99"], "archivio")
        gestione = {f["codice"]: f["gestione"] for f in self._ok(c.get("/api/v1/fasi"))}
        self.assertEqual([gestione[x] for x in ("23", "33", "40", "41", "43", "44", "45", "48", "95")],
                         ["Amministrativi", "RUP", "RUP", "Mista", "Mista", "Amministrativi", "Amministrativi", "RUP", "RUP"])


class GruppiFasi(unittest.TestCase):
    def test_intervalli_coprono_00_99(self):
        numeri = [n for da, a, *_ in aa.GRUPPI_FASI for n in range(da, a + 1)]
        self.assertEqual(numeri, list(range(100)))  # senza buchi né sovrapposizioni, in ordine
        self.assertEqual(len({g[2] for g in aa.GRUPPI_FASI}), len(aa.GRUPPI_FASI))

    def test_ogni_fase_v06_ha_un_gruppo(self):
        for f in aa.FASI_V06:
            self.assertIsNotNone(aa.gruppo_fase(f.codice), f.codice)
        self.assertIsNone(aa.gruppo_fase("xx"))
        self.assertIsNone(aa.gruppo_fase(None))

    def test_allineati_al_frontend(self):
        dart = (RADICE / "frontend" / "src" / "lib" / "ui" / "atti" / "gruppi_fasi.dart").read_text(encoding="utf-8")
        trovati = re.findall(r"GruppoFasi\(\s*(\d+),\s*(\d+),\s*'([^']+)',\s*'([^']+)'", dart)
        self.assertEqual([(int(da), int(a), k, n) for da, a, k, n in trovati],
                         [(da, a, k, n) for da, a, k, n, _d in aa.GRUPPI_FASI])  # fmt: skip


class RupDellUtente(unittest.TestCase):
    ELENCO = [{"email": PAOLO, "nome": "Paolo"}, {"email": LUCA, "nome": "Luca"},
              {"email": "mario.rossi@a.it", "nome": "M1"}, {"email": "mario.rossi@b.it", "nome": "M2"}]  # fmt: skip

    def test_corrispondenze(self):
        r = aa.rup_dell_utente
        self.assertEqual(r(" Paolo.Bianco@AuslRomagna.it ", "x", self.ELENCO)["nome"], "Paolo")
        self.assertEqual(r(None, LUCA, self.ELENCO)["nome"], "Luca")
        self.assertEqual(r(None, "luca.soprani", self.ELENCO)["nome"], "Luca")
        self.assertIsNone(r(None, "mario.rossi", self.ELENCO))  # ambiguo: due e-mail
        self.assertIsNone(r("altro@x.it", "altro", self.ELENCO))
        self.assertIsNone(r(None, None, self.ELENCO))


if __name__ == "__main__":
    unittest.main()
