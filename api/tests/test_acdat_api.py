"""BIM → ACDat via HTTP: collegamenti (solo amministratore, segreti mai nelle risposte), accesso OAuth2 con il ritorno dal browser,
scelta e presa dei documenti, segnalazioni e conflitti, anteprima e conferma degli invii, permessi e isolamento fra enti.
L'ACDat è finto (common/tests/acdat_finto.py), il worker è quello vero.
    cd api/tests && python test_acdat_api.py
Su un MySQL di prova con le migrazioni eseguite: ACDAT_TEST_DB=mysql+aiomysql://... python test_acdat_api.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests"), str(RADICE / "common" / "tests")]

import httpx  # noqa: E402
from acdat_finto import AcdatFinto  # noqa: E402
from bim_finto import IFC  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

import common.acdat.modelli  # noqa: E402,F401 - tabelle in Base.metadata
from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

_spec = importlib.util.spec_from_file_location("acdat_worker", RADICE / "worker" / "src" / "acdat.py")
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)

PASSWORD = "Password-di-prova-1"
B = "/api/v1/bim/acdat"
SEGRETO = "segreto-client"
URL_ESTERNO = os.environ.get("ACDAT_TEST_DB")
SUFFISSO = uuid.uuid4().hex[:6]
ENTE, ALTRO = f"http://ente{SUFFISSO}.example.it", f"http://altro{SUFFISSO}.example.it"


async def _prepara(url: str) -> None:
    from common import gruppi as G
    from common.models import GruppoVoce

    motore = create_async_engine(url)
    if not URL_ESTERNO:
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
    async with AsyncSession(motore) as db:
        for codice, dominio in (("e" + SUFFISSO, ENTE), ("a" + SUFFISSO, ALTRO)):
            ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio=dominio[7:], ente_id=ente.id))
            for nome, ruolo in (("capo", Ruolo.ADMIN), ("tecnico", Ruolo.REDATTORE), ("lettore", Ruolo.REDATTORE), ("altri", Ruolo.REDATTORE)):
                db.add(User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=[ruolo]))
        await db.commit()
        for u in (await db.scalars(select(User).where(User.username != "capo"))).all():
            if not u.ente_id:
                continue
            gruppi = await G.assicura_gruppi(db, u.ente_id)
            codice, permesso = {"tecnico": ("TECNICI", G.USA), "lettore": ("VISITATORI", G.MOSTRA), "altri": ("AMMINISTRATIVI", None)}.get(u.username, (None, None))
            if codice is None:
                continue
            if permesso:
                riga = await db.get(GruppoVoce, (gruppi[codice].id, "bim.acdat"))
                riga.permesso = permesso
            G.assegna(u, gruppi[codice])
        await db.commit()
    await motore.dispose()


class AcdatApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main
        from routers import acdat as router

        cls.router = router
        cls.t = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.t.name) / "archivio"
        (cls.radice / "BIM").mkdir(parents=True)
        cls.url = URL_ESTERNO or f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        asyncio.run(_prepara(cls.url))
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(cls.radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        cls.env.start()
        cls.settings = Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="e" + SUFFISSO,
                                secondo_fattore_amministratori=False, chiave_cifratura="chiave-di-prova", llm_provider="ollama", llm_model="prova",
                                archivio_dir=cls.t.name)  # fmt: skip
        cls.app = main.create_app(cls.settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def setUp(self):
        self.f = AcdatFinto()
        dns = mock.patch("common.acdat.rete.risolvi", return_value=["93.184.216.34"])
        dns.start()
        self.addCleanup(dns.stop)
        http = mock.patch.object(self.router, "_HTTP", self.f.http())
        http.start()
        self.addCleanup(http.stop)
        self.c = {n: self.entra(n) for n in ("capo", "tecnico", "lettore")}

    def entra(self, nome: str, dominio: str = ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": nome, "password": PASSWORD}, base_url=dominio)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def chiama(self, chi: str, metodo: str, percorso: str, atteso: int = 200, **k):
        r = self.c[chi].open(B + percorso, method=metodo, base_url=ENTE, **k)
        self.assertEqual(r.status_code, atteso, r.get_data(as_text=True)[:500])
        return r.get_json(silent=True)

    def sql(self, q: str, **k) -> list:
        async def esegui():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                r = await c.execute(text(q), k)
                righe = [tuple(x) for x in r.all()] if r.returns_rows else []
            await motore.dispose()
            return righe

        return asyncio.run(esegui())

    def worker(self):
        async def gira():
            motore = create_async_engine(self.url)
            w = W.LavoriAcdat(async_sessionmaker(motore, expire_on_commit=False), self.settings, http=self.f.http())
            w._avviato = True
            for _ in range(3):
                await w.giro()
                await w.attendi()
            await motore.dispose()

        asyncio.run(gira())

    def collegamento(self, **campi) -> dict:
        r = self.chiama("capo", "POST", "/collegamenti", 201, json={"nome": f"Regione {uuid.uuid4().hex[:6]}", "url_base": self.f.base, "client_id": "aura",
                                                                     "segreto": SEGRETO, **campi})  # fmt: skip
        self.addCleanup(lambda: self.c["capo"].delete(f"{B}/collegamenti/{r['id']}", base_url=ENTE))
        return r

    def accedi(self, chi: str, cid: str, **corpo) -> None:
        """Come il browser: apre la pagina dell'ACDat, che rimanda a /ritorno con il codice."""
        r = self.chiama(chi, "POST", f"/collegamenti/{cid}/accesso", json=corpo)
        q = httpx.URL(r["url"]).params
        self.f.codici["c0d"] = q["code_challenge"]
        self.assertEqual(q["redirect_uri"], ENTE + B + "/ritorno")
        pagina = self.c[chi].get(f"{B}/ritorno", query_string={"code": "c0d", "state": q["state"]}, base_url=ENTE)
        self.assertEqual(pagina.status_code, 200, pagina.get_data(as_text=True))
        self.assertEqual(self.chiama(chi, "GET", f"/operazioni/{r['operazione']}")["stato"], "fatta")

    def pronto(self, **campi) -> tuple[dict, dict]:
        """Collegamento con il tecnico collegato e un progetto associato."""
        c = self.collegamento()
        self.accedi("tecnico", c["id"])
        p = self.chiama("tecnico", "POST", "/progetti", 201, json={"collegamento_id": c["id"], "esterno_id": "P1", "nome": "Ospedale", **campi})
        return c, p

    # --- collegamenti ----------------------------------------------------------------------------------------------

    def test_solo_admin_e_segreti_mai_fuori(self):
        corpo = {"nome": "X", "url_base": self.f.base, "client_id": "aura", "segreto": SEGRETO}
        self.chiama("tecnico", "POST", "/collegamenti", 403, json=corpo)
        self.chiama("lettore", "POST", "/collegamenti", 403, json=corpo)
        c = self.collegamento()
        self.assertEqual((c["stato"], c["segreto_impostato"], c["ritorno"]), ("da_collegare", True, ENTE + B + "/ritorno"))
        for chi in ("tecnico", "lettore"):
            visto = json.dumps(self.chiama(chi, "GET", "/collegamenti"))
            self.assertNotIn(SEGRETO, visto)
            self.assertIn('"client_id": null', visto)
        self.chiama("tecnico", "PATCH", f"/collegamenti/{c['id']}", 403, json={"nome": "Y"})
        self.assertNotIn(SEGRETO, json.dumps(self.chiama("capo", "PATCH", f"/collegamenti/{c['id']}", json={"nome": "Y"})))
        self.assertTrue(all(SEGRETO not in str(x) for x in self.sql("SELECT segreto_cifrato FROM acdat_collegamenti")))
        self.assertTrue(all(SEGRETO not in str(x) for x in self.sql("SELECT dettaglio FROM audit_log")))
        self.assertEqual(self.entra("altri").get(B + "/collegamenti", base_url=ENTE).status_code, 403)  # nasce inattivo

    def test_indirizzi_rifiutati(self):
        for url, detto in (("http://acdat.example.org", "https"), ("https://169.254.169.254", "non ammesso"), ("https://localhost", "non è ammesso"),
                           ("https://u:p@acdat.example.org", "credenziali"), ("https://acdat.example.org?x=1", "senza parametri")):  # fmt: skip
            r = self.chiama("capo", "POST", "/collegamenti", 422, json={"nome": "X", "url_base": url, "client_id": "a", "segreto": "s"})
            self.assertIn(detto, r["detail"], url)
        with mock.patch("common.acdat.rete.risolvi", return_value=["10.0.0.4"]):
            r = self.chiama("capo", "POST", "/collegamenti", 422, json={"nome": "X", "url_base": self.f.base, "client_id": "a", "segreto": "s"})
            self.assertIn("eccezione per la rete interna", r["detail"])
            self.collegamento(rete_interna=True)
        self.chiama("capo", "POST", "/collegamenti", 422, json={"nome": "X", "url_base": self.f.base, "tipo_accesso": "bearer"})

    def test_cambiare_indirizzo_toglie_segreto_e_accessi(self):
        c, _ = self.pronto()
        r = self.chiama("capo", "PATCH", f"/collegamenti/{c['id']}", json={"url_base": "https://altro.example.org"})
        self.assertEqual((r["segreto_impostato"], r["account_collegati"], r["stato"]), (False, 0, "non_valido"))
        self.assertFalse(any(x["usabile"] for x in r["capacita"] if x["chiave"].startswith("bcf.")))

    def test_altro_ente(self):
        c, p = self.pronto()
        self.c["fuori"] = self.entra("capo", ALTRO)
        for metodo, percorso in (("GET", f"/segnalazioni?progetto_id={p['id']}"), ("POST", f"/collegamenti/{c['id']}/verifica"), ("DELETE", f"/progetti/{p['id']}")):
            r = self.c["fuori"].open(B + percorso, method=metodo, base_url=ALTRO)
            self.assertEqual(r.status_code, 404)
        self.assertEqual(self.c["fuori"].get(B + "/collegamenti", base_url=ALTRO).get_json()["collegamenti"], [])

    # --- accesso --------------------------------------------------------------------------------------------------------

    def test_ritorno_solo_dallo_stesso_browser(self):
        c = self.collegamento()
        r = self.chiama("tecnico", "POST", f"/collegamenti/{c['id']}/accesso")
        q = httpx.URL(r["url"]).params
        self.f.codici["c0d"] = q["code_challenge"]
        altro = self.app.test_client()
        for client, stato in ((altro, q["state"]), (self.c["capo"], q["state"]), (self.c["tecnico"], "inventato")):
            self.assertEqual(client.get(f"{B}/ritorno", query_string={"code": "c0d", "state": stato}, base_url=ENTE).status_code, 400)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM acdat_accessi WHERE collegamento_id = :c", c=c["id"]), [(0,)])
        r = self.c["tecnico"].get(f"{B}/ritorno", query_string={"code": "c0d", "state": q["state"]}, base_url=ENTE)
        self.assertEqual((r.status_code, r.headers["Referrer-Policy"], r.headers["Cache-Control"]), (200, "no-referrer", "no-store"))
        self.assertEqual(self.c["tecnico"].get(f"{B}/ritorno", query_string={"code": "c0d", "state": q["state"]}, base_url=ENTE).status_code, 400)  # una volta sola
        mio = self.chiama("tecnico", "GET", "/collegamenti")["collegamenti"]
        self.assertEqual(next(x for x in mio if x["id"] == c["id"])["mio_accesso"]["account"], "tecnico@example.org")

    def test_accesso_negato_e_html(self):
        c = self.collegamento()
        r = self.chiama("tecnico", "POST", f"/collegamenti/{c['id']}/accesso")
        pagina = self.c["tecnico"].get(f"{B}/ritorno", query_string={"error": "<script>x</script>", "state": httpx.URL(r["url"]).params["state"]}, base_url=ENTE)
        self.assertEqual(pagina.status_code, 400)
        self.assertNotIn("<script>", pagina.get_data(as_text=True))
        self.assertIn("default-src 'none'", pagina.headers["Content-Security-Policy"])

    def test_account_dei_lavori_automatici(self):
        c = self.collegamento()
        self.chiama("tecnico", "POST", f"/collegamenti/{c['id']}/accesso", 403, json={"per_servizio": True})
        self.accedi("capo", c["id"], per_servizio=True)
        visto = next(x for x in self.chiama("tecnico", "GET", "/collegamenti")["collegamenti"] if x["id"] == c["id"])
        self.assertEqual((visto["accesso_servizio"]["utente"], visto["mio_accesso"], visto["stato"]), ("capo", None, "ok"))
        self.chiama("tecnico", "POST", "/selezioni", 409, json={"collegamento_id": c["id"]})  # il tecnico non sceglie con l'account del capo

    # --- documenti ---------------------------------------------------------------------------------------------------------

    def scegli(self, c, p, *scelti):
        self.f.scelti = list(scelti)
        r = self.chiama("tecnico", "POST", "/selezioni", json={"collegamento_id": c["id"], "progetto_id": p["id"], "solo_ifc": True})
        s = httpx.URL(r["url"]).params["s"]
        self.assertEqual(self.f.sessioni[s]["callback"]["url"], ENTE + B + "/ritorno")
        cattivo = self.c["tecnico"].get(f"{B}/ritorno", query_string={"selected_documents_url": "https://cattivo.example/x"}, base_url=ENTE)
        self.assertEqual(cattivo.status_code, 400)
        pagina = self.c["tecnico"].get(f"{B}/ritorno", query_string={"selected_documents_url": f"{self.f.base}/documents/1.0/scelta/{s}"}, base_url=ENTE)
        self.assertEqual(pagina.status_code, 200)
        return self.chiama("tecnico", "GET", f"/operazioni/{r['operazione']}")

    def test_documenti_da_prendere(self):
        self._presi()

    def _presi(self):
        c, p = self.pronto()
        ifc, pdf, exe = self.f.nuovo_documento(IFC), self.f.nuovo_documento(b"%PDF", "r.pdf", "Relazione"), self.f.nuovo_documento(b"MZ", "x.exe")
        o = self.scegli(c, p, (ifc, 1), (pdf, 1), (exe, 1))
        self.assertEqual([(d["ifc"], bool(d["rifiuto"])) for d in o["documenti"]], [(True, False), (False, False), (False, True)])
        percorso = f"/operazioni/{o['id']}/importa"
        self.chiama("tecnico", "POST", percorso, 422, json={"documenti": [{"documento_id": "altro", "versione": "v1"}]})
        self.chiama("tecnico", "POST", percorso, 422, json={"documenti": [{"documento_id": exe, "versione": "v1"}]})
        self.assertEqual(self.chiama("tecnico", "POST", percorso, json={"documenti": [{"documento_id": x, "versione": "v1"} for x in (ifc, pdf)]})["in_coda"], 2)
        self.chiama("tecnico", "POST", percorso, 409, json={"documenti": [{"documento_id": ifc, "versione": "v1"}]})
        self.worker()
        d = {x["titolo"]: x for x in self.chiama("lettore", "GET", f"/documenti?collegamento_id={c['id']}")}
        self.assertEqual([(d[t]["stato"], d[t]["errore"]) for t in ("Modello", "Relazione")], [("importato", None)] * 2)
        self.assertTrue(d["Modello"]["versione_id"])
        r = self.c["tecnico"].get(f"{B}/documenti/{d['Relazione']['id']}/file", base_url=ENTE)
        self.addCleanup(r.close)
        self.assertEqual((r.data, r.mimetype, "attachment" in r.headers["Content-Disposition"]), (b"%PDF", "application/octet-stream", True))
        self.assertEqual(self.c["lettore"].get(f"{B}/documenti/{d['Relazione']['id']}/file", base_url=ENTE).status_code, 403)
        # versione nuova: proposta, poi presa
        self.f.nuovo_documento(IFC.replace(b"x.ifc", b"z.ifc"), id_=ifc)
        self.assertEqual(self.chiama("tecnico", "POST", f"/progetti/{p['id']}/allinea")["documenti"], {"controllati": 2, "nuovi": 1})
        nuovo = self.chiama("tecnico", "GET", f"/documenti?collegamento_id={c['id']}&stato=proposto")[0]
        self.assertEqual(self.chiama("tecnico", "POST", f"/documenti/{nuovo['id']}", json={"azione": "prendi"})["stato"], "in_coda")
        self.worker()
        self.assertEqual(self.sql("SELECT MAX(numero) FROM bim_versioni WHERE modello_id = :m", m=d["Modello"]["modello_id"]), [(2,)])
        return c, p, d["Modello"]

    def test_scelta_annullata(self):
        c, p = self.pronto()
        r = self.chiama("tecnico", "POST", "/selezioni", json={"collegamento_id": c["id"]})
        self.assertEqual(self.c["tecnico"].get(f"{B}/ritorno?user_cancelled_selection=true", base_url=ENTE).status_code, 200)
        self.assertEqual(self.chiama("tecnico", "GET", f"/operazioni/{r['operazione']}")["stato"], "annullata")

    def test_invio_documenti(self):
        c, _, modello = self._presi()
        n = len(self.f.scritture)
        corpo = {"collegamento_id": c["id"], "versioni": [modello["versione_id"]]}
        self.chiama("lettore", "POST", "/invii/documenti/anteprima", 403, json=corpo)
        a = self.chiama("tecnico", "POST", "/invii/documenti/anteprima", 201, json=corpo)
        self.assertEqual((a["confermabile"], a["destinazione"]["host"], a["voci"][0]["aggiorna"]), (True, "acdat.example.org", "Modello (v2)"))
        self.assertEqual(len(self.f.scritture), n)  # l'anteprima non apre niente nell'ACDat
        conferma = f"/invii/{a['id']}/conferma"
        self.chiama("tecnico", "POST", conferma, 409, json={"impronta": "0" * 64})
        self.chiama("capo", "POST", conferma, 404, json={"impronta": a["impronta"]})  # è di chi l'ha chiesta
        r = self.chiama("tecnico", "POST", conferma, json={"impronta": a["impronta"]})
        self.chiama("tecnico", "POST", conferma, 409, json={"impronta": a["impronta"]})  # una volta sola
        self.worker()
        self.assertEqual(self.f.parti, {})  # finché la persona non ha finito nel browser non parte niente
        s = httpx.URL(r["url"]).params["s"]
        self.c["tecnico"].get(f"{B}/ritorno", query_string={"upload_documents_url": f"{self.f.base}/documents/1.0/istruzioni/{s}"}, base_url=ENTE)
        self.worker()
        o = self.chiama("tecnico", "GET", f"/operazioni/{r['operazione']}")
        self.assertEqual((o["stato"], o["esito"]["riusciti"]), ("fatta", 1), o)
        registro = self.chiama("lettore", "GET", f"/registro?collegamento_id={c['id']}")
        inviato = next(x for x in registro if x["azione"] == "documento_inviato")
        self.assertEqual((inviato["utente"], inviato["destinazione"], inviato["direzione"]), ("tecnico", "acdat.example.org", "uscita"))
        self.assertTrue(self.sql("SELECT esito FROM riservatezza_uscite WHERE contesto = 'ACDat: documenti'"))

    # --- segnalazioni --------------------------------------------------------------------------------------------------------

    def nuova_segnalazione(self, p, **campi) -> str:
        sid = str(uuid.uuid4())
        eid = self.sql("SELECT ente_id FROM acdat_progetti WHERE id = :p", p=p["id"])[0][0]
        v = {"titolo": "Da AURA", "descrizione": None, **campi}
        self.sql("INSERT INTO bim_segnalazioni (id, ente_id, guid, numero, titolo, descrizione, tipo, stato, origine, sede_id, creato_il) SELECT :i, :e, :g,"
                 " COALESCE(MAX(numero), 0) + 1, :t, :d, 'Problema', 'Aperta', 'utente', :s, '2026-12-24 10:00:00' FROM bim_segnalazioni WHERE ente_id = :e",
                 i=sid, e=eid, g=str(uuid.uuid4()), t=v["titolo"], d=v["descrizione"], s=p["sede_id"])  # fmt: skip
        return sid

    def test_segnalazioni_conflitto_e_invio(self):
        sede = self.sql("SELECT id FROM sedi ORDER BY id LIMIT 1")[0][0]
        c, p = self.pronto(sede_id=sede)
        g = self.f.nuovo_topic()
        self.assertEqual(self.chiama("tecnico", "POST", f"/progetti/{p['id']}/allinea")["segnalazioni"]["create"], 1)
        elenco = f"/segnalazioni?progetto_id={p['id']}"
        s = next(x for x in self.chiama("lettore", "GET", elenco)["segnalazioni"] if x["guid"] == g.lower())
        self.sql("UPDATE bim_segnalazioni SET titolo = 'Qui' WHERE id = :i", i=s["segnalazione_id"])
        self.assertEqual(next(x for x in self.chiama("lettore", "GET", elenco)["segnalazioni"] if x["id"] == s["id"])["stato"], "modificata_qui")
        self.f.cambia(g, title="Là")
        self.assertEqual(self.chiama("tecnico", "POST", f"/progetti/{p['id']}/allinea")["segnalazioni"]["conflitti"], 1)
        s = self.chiama("lettore", "GET", elenco + "&stato=conflitto")["segnalazioni"][0]
        self.assertEqual([(x["aura"], x["acdat"]) for x in s["confronto"]], [("Qui", "Là")])
        self.sql("UPDATE bim_segnalazioni SET titolo = 'Qui dopo' WHERE id = :i", i=s["segnalazione_id"])
        self.chiama("tecnico", "POST", f"/segnalazioni/{s['id']}/risolvi", 409, json={"tieni": "aura", "impronta": s["impronta"]})  # ha visto altri dati
        s = self.chiama("lettore", "GET", elenco + "&stato=conflitto")["segnalazioni"][0]
        self.assertEqual(self.chiama("tecnico", "POST", f"/segnalazioni/{s['id']}/risolvi", json={"tieni": "aura", "impronta": s["impronta"]})["stato"], "modificata_qui")
        self.assertEqual(self.f.topic[g]["title"], "Là")

        a = self.chiama("tecnico", "POST", "/invii/segnalazioni/anteprima", 201, json={"progetto_id": p["id"], "segnalazioni": [s["segnalazione_id"]]})
        self.assertEqual(a["voci"][0]["campi"], [{"nome": "Titolo", "prima": "Là", "dopo": "Qui dopo"}])
        self.f.cambia(g, priority="Alta")  # nell'ACDat cambia dopo l'anteprima
        r = self.chiama("tecnico", "POST", f"/invii/{a['id']}/conferma", 409, json={"impronta": a["impronta"]})
        self.assertIn("rifai l'anteprima", r["detail"])
        self.assertEqual(self.f.scritture, [])
        self.chiama("tecnico", "POST", f"/progetti/{p['id']}/allinea")
        s = self.chiama("lettore", "GET", elenco + "&stato=conflitto")["segnalazioni"][0]
        self.chiama("tecnico", "POST", f"/segnalazioni/{s['id']}/risolvi", json={"tieni": "aura", "impronta": s["impronta"]})
        a = self.chiama("tecnico", "POST", "/invii/segnalazioni/anteprima", 201, json={"progetto_id": p["id"], "segnalazioni": [s["segnalazione_id"]]})
        o = self.chiama("tecnico", "POST", f"/invii/{a['id']}/conferma", json={"impronta": a["impronta"]})
        self.assertEqual((o["stato"], self.f.topic[g]["title"]), ("fatta", "Qui dopo"))
        self.chiama("tecnico", "POST", f"/invii/{a['id']}/conferma", 409, json={"impronta": a["impronta"]})

    def test_dati_personali_da_confermare_o_bloccati(self):
        sede = self.sql("SELECT id FROM sedi ORDER BY id LIMIT 1")[0][0]
        c, p = self.pronto(sede_id=sede)
        for testo, esito in (("Scrivere a mario.rossi@example.org", "chiedi"), ("Referente RSSMRA80A01H501U", "blocca")):
            i = self.nuova_segnalazione(p, descrizione=testo)
            a = self.chiama("tecnico", "POST", "/invii/segnalazioni/anteprima", 201, json={"progetto_id": p["id"], "segnalazioni": [i]})
            self.assertEqual((a["controllo"]["esito"], a["confermabile"]), (esito, esito == "chiedi"))
            self.chiama("tecnico", "POST", f"/invii/{a['id']}/conferma", 409, json={"impronta": a["impronta"]})
            a = self.chiama("tecnico", "POST", "/invii/segnalazioni/anteprima", 201, json={"progetto_id": p["id"], "segnalazioni": [i]})
            n = len(self.f.scritture)
            self.chiama("tecnico", "POST", f"/invii/{a['id']}/conferma", 200 if esito == "chiedi" else 409, json={"impronta": a["impronta"], "confermo_dati": True})
            self.assertEqual(len(self.f.scritture) - n, 1 if esito == "chiedi" else 0)

    def test_solo_mostra(self):
        c, p = self.pronto()
        for metodo, percorso, corpo in (("POST", f"/progetti/{p['id']}/allinea", None), ("POST", "/selezioni", {"collegamento_id": c["id"]}),
                                        ("DELETE", f"/progetti/{p['id']}", None), ("POST", f"/collegamenti/{c['id']}/accesso", None),
                                        ("POST", "/invii/segnalazioni/anteprima", {"progetto_id": p["id"], "segnalazioni": ["x"]})):  # fmt: skip
            self.chiama("lettore", metodo, percorso, 403, json=corpo)

    def test_progetti(self):
        c, p = self.pronto()
        self.assertEqual(self.chiama("tecnico", "GET", f"/collegamenti/{c['id']}/progetti-esterni"), [{"id": "P1", "nome": "Ospedale di prova", "associato": True}])
        self.chiama("tecnico", "POST", "/progetti", 409, json={"collegamento_id": c["id"], "esterno_id": "P1", "nome": "Doppio"})
        self.chiama("tecnico", "POST", "/progetti", 422, json={"collegamento_id": c["id"], "nome": "X", "sede_id": 999999})
        self.assertEqual(self.chiama("tecnico", "PATCH", f"/progetti/{p['id']}", json={"ogni_minuti": 0})["ogni_minuti"], 0)
        self.chiama("tecnico", "DELETE", f"/progetti/{p['id']}", 204)
        self.assertEqual([x for x in self.chiama("tecnico", "GET", "/progetti") if x["id"] == p["id"]], [])

    def test_acdat_spento(self):
        c, p = self.pronto()
        self.f.guasti["/"] = httpx.ConnectError("giù")
        r = self.chiama("tecnico", "POST", f"/progetti/{p['id']}/allinea", 502)
        self.assertIn("non è raggiungibile", r["detail"])
        self.assertEqual(self.chiama("tecnico", "POST", f"/collegamenti/{c['id']}/verifica")["stato"], "non_raggiungibile")
        self.chiama("tecnico", "GET", "/collegamenti")


if __name__ == "__main__":
    unittest.main()
