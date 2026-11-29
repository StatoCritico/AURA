"""Patrimonio via HTTP: descrizione delle tabelle, CRUD con filtri e ricerca, modifica a blocchi
(tutto o niente), separazione per ente, selettori, esportazione e reimportazione (.ods/.xlsx)
con anteprima, mappa, visure con visura-api finto e allineamento dalla cartella del catasto.
    cd api/tests && python test_patrimonio_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.patrimonio.modelli  # noqa: E402,F401 - tabelle del patrimonio in Base.metadata
from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.patrimonio import fogli  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/patrimonio"


class PatrimonioApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.catasto = Path(cls.cartella.name) / "catasto"
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                for codice, dominio in (("ausl", "aura.example.it"), ("altro", "altro.example.it")):
                    ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
                    db.add(User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                await db.commit()
            async with AsyncSession(motore) as db:
                from aiuti_gruppi import abilita_tecnici

                await abilita_tecnici(db, ('patrimonio',))
            await motore.dispose()

        asyncio.run(dati())
        cls.env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(cls.catasto), "VISURA_API_URL": "http://visure"})
        cls.env.start()
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def _client(self, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _post(self, c, percorso, corpo, base=ENTE, stato=200):
        r = c.post(P + percorso, base_url=base, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _get(self, c, percorso, base=ENTE, stato=200, **query):
        r = c.get(P + percorso, base_url=base, query_string=query)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def test_01_crud_filtri_blocco(self):
        c = self._client()
        self.assertEqual(self.app.test_client().get(P + "/sedi", base_url=ENTE).status_code, 401)
        d = self._get(c, "/tabelle")
        self.assertIn("ambito_id", [x["campo"] for x in d["sedi"]["colonne"]])
        amb = self._post(c, "/ambiti", {"nome": "Ravenna", "codice": "RA"}, stato=201)
        com = self._post(c, "/comuni", {"nome": "Ravenna", "ambito_id": amb["id"], "codice_catastale": "H199",
                                        "provincia": "RA", "provincia_nome": "Ravenna", "codice_istat": "039014"}, stato=201)  # fmt: skip
        s1 = self._post(c, "/sedi", {"denominazione": "Ospedale S. Maria delle Croci", "codice": "H01", "ambito_id": amb["id"],
                                     "comune_id": com["id"], "foglio": "120", "particella": "1450", "lat": "44,41",
                                     "lon": 12.19, "ha_padiglioni": "sì"}, stato=201)  # fmt: skip
        self.assertEqual((s1["lat"], s1["ha_padiglioni"], s1["tipologia"]), (44.41, True, "immobile"))
        s2 = self._post(c, "/sedi", {"denominazione": "Terreno agricolo", "tipologia": "Terreno", "dismesso": True,
                                     "comune_id": com["id"]}, stato=201)  # fmt: skip
        self._post(c, "/sedi", {"codice": "X"}, stato=422)  # denominazione obbligatoria
        self._post(c, "/sedi", {"denominazione": "X", "ambito_id": 9999}, stato=422)
        self._post(c, "/sedi", {"denominazione": "Doppio", "codice": "H01"}, stato=409)
        self._post(c, "/padiglioni", {"sede_id": s1["id"], "denominazione": "Padiglione A", "codice": "A"}, stato=201)

        e = self._get(c, "/sedi", **{"f.tipologia": "immobile", "f.dismesso": "no"})
        self.assertEqual([r["id"] for r in e["righe"]], [s1["id"]])
        self.assertEqual(e["etichette"]["ambito_id"][str(amb["id"])], "Ravenna")
        self.assertEqual(self._get(c, "/sedi", q="terreno")["totale"], 1)
        self.assertEqual(self._get(c, "/sedi", **{"f.ambito_id": "_vuoto"})["righe"][0]["id"], s2["id"])
        self._get(c, "/sedi", stato=422, **{"f.inesistente": "1"})
        v = self._get(c, "/sedi/voci", **{"f.ha_padiglioni": "1"})["voci"]
        self.assertEqual(v, [{"id": s1["id"], "etichetta": "H01 – Ospedale S. Maria delle Croci"}])
        sch = self._get(c, f"/sedi/{s1['id']}")
        self.assertEqual([x["etichetta"] for x in sch["collegati"]["padiglioni"]], ["A – Padiglione A"])
        self.assertEqual(len(self._get(c, f"/ambiti/{amb['id']}")["collegati"]["sedi"]), 1)

        # blocco: un errore annulla tutto
        r = c.post(P + "/sedi/blocco", base_url=ENTE, json={
            "modifiche": [{"id": s1["id"], "campi": {"superficie_lorda": "12.500,5"}}, {"id": s2["id"], "campi": {"anno_costruzione": "boh"}}]})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["detail"]["errori"][0]["id"], s2["id"])
        self.assertIsNone(self._get(c, f"/sedi/{s1['id']}")["riga"]["superficie_lorda"])
        esito = self._post(c, "/sedi/blocco", {
            "modifiche": [{"id": s1["id"], "campi": {"superficie_lorda": "12.500,5"}}],
            "nuove": [{"denominazione": "Casa della salute", "tipologia": "reddito"}], "elimina": []})
        self.assertEqual((esito["modificate"], len(esito["create"])), (1, 1))
        self.assertEqual(self._get(c, f"/sedi/{s1['id']}")["riga"]["superficie_lorda"], 12500.5)
        self._post(c, "/sedi/blocco", {"modifiche": [{"id": s1["id"], "campi": {"created_at": "2020-01-01"}}]}, stato=422)
        r = c.delete(f"{P}/sedi/{esito['create'][0]}", base_url=ENTE)
        self.assertEqual(r.status_code, 204)

        # un altro ente non vede niente
        c2 = self._client(ALTRO)
        self.assertEqual(self._get(c2, "/sedi", base=ALTRO)["totale"], 0)
        self._get(c2, f"/sedi/{s1['id']}", base=ALTRO, stato=404)
        r = c2.patch(f"{P}/sedi/{s1['id']}", base_url=ALTRO, json={"denominazione": "x"})
        self.assertEqual(r.status_code, 404)

        # mappa: solo le sedi con le coordinate
        m = self._get(c, "/mappa/sedi")["sedi"]
        self.assertEqual([(x["id"], x["comune"]) for x in m], [(s1["id"], "Ravenna")])
        self.assertIn("catasto", [f["id"] for f in self._get(c, "/mappa/config")["fonti"]])
        r = c.get(P + "/mappa/tessere/catasto/5/1/1.png", base_url=ENTE)  # fuori dagli zoom: tessera vuota
        self.assertEqual((r.status_code, r.mimetype), (200, "image/png"))

    def test_02_esporta_importa(self):
        c = self._client()
        for formato in ("ods", "xlsx"):
            r = c.get(P + "/sedi/esporta", base_url=ENTE, query_string={"formato": formato})
            self.assertEqual(r.status_code, 200, r.data[:300])
            titoli, righe = fogli.leggi(r.data, f"x.{formato}")
            self.assertIn("Ambito (nome)", titoli)
            i_den, i_sup, i_amb = titoli.index("Denominazione"), titoli.index("Superficie lorda m²"), titoli.index("Ambito")
            riga = next(x for x in righe if x[i_den] == "Ospedale S. Maria delle Croci")
            riga[i_sup] = 13000 if formato == "ods" else 14000
            nuova = [None] * len(titoli)
            nuova[i_den] = f"Nuova sede {formato}"
            nuova[titoli.index("Ambito (nome)")] = "Ravenna"
            contenuto = fogli.scrivi(formato, titoli + ["Colonna strana"], [r + [1] for r in righe] + [nuova + [2]])
            dati = {"file": (io.BytesIO(contenuto), f"sedi.{formato}")}
            a = c.post(P + "/sedi/importa", base_url=ENTE, data=dati, content_type="multipart/form-data").get_json()
            self.assertEqual(a["conteggi"], {"nuove": 1, "modificate": 1, "errori": 0}, a)
            self.assertEqual(a["colonne_ignorate"], ["Colonna strana"])
            self.assertFalse(a["applicata"])
            dati = {"file": (io.BytesIO(contenuto), f"sedi.{formato}"), "conferma": "1"}
            a = c.post(P + "/sedi/importa", base_url=ENTE, data=dati, content_type="multipart/form-data").get_json()
            self.assertTrue(a["applicata"], a)
            nuove = self._get(c, "/sedi", q=f"Nuova sede {formato}")["righe"]
            self.assertEqual((nuove[0]["ambito_id"], nuove[0]["tipologia"]), (riga[i_amb], "immobile"))
        # errori: niente si applica
        contenuto = fogli.scrivi("csv", ["ID", "Anno di costruzione"], [[99999, 1990], [None, "x"]])
        a = c.post(P + "/sedi/importa", base_url=ENTE, data={"file": (io.BytesIO(contenuto), "s.csv"), "conferma": "1"},
                   content_type="multipart/form-data").get_json()  # fmt: skip
        self.assertFalse(a["applicata"])
        self.assertEqual(a["conteggi"]["errori"], 2, a)

    def test_03_visure(self):
        c = self._client()
        sede = self._get(c, "/sedi", q="Croci")["righe"][0]
        self._post(c, f"/sedi/blocco", {"modifiche": [{"id": sede["id"], "campi": {"altre_particelle": "120/1451"}}]})
        risposta = {"request_id": "req_F_1", "tipo_catasto": "F", "status": "completed", "timestamp": "2026-11-20T10:00:00",
                    "data": {"immobili": [{"Foglio": "120", "Particella": "1450", "Sub": "2", "Categoria": "B/2",
                                           "Classe": "2", "Consistenza": "42300", "Rendita": "98.450,00"}]}}  # fmt: skip
        chiamate = []

        def gestore(req: httpx.Request) -> httpx.Response:
            chiamate.append((req.method, req.url.path))
            if req.url.path == "/visura":
                corpo = json.loads(req.content)
                return httpx.Response(200, json={"request_ids": [f"req_F_{corpo['particella']}"], "status": "queued"})
            if req.url.path == "/health":
                return httpx.Response(200, json={"status": "healthy", "authenticated": True, "queue_size": 0})
            if req.url.path == "/visura/req_F_1450":
                return httpx.Response(200, json=risposta)
            return httpx.Response(200, json={"status": "error", "error": "particella inesistente"})

        trasporto = httpx.MockTransport(gestore)
        originale = httpx.AsyncClient.__init__

        def init(self_, *a, **kw):
            kw["transport"] = trasporto
            originale(self_, *a, **kw)

        with mock.patch.object(httpx.AsyncClient, "__init__", init):
            st = self._get(c, "/visure/stato")
            self.assertTrue(st["visura_api"]["autenticato"])
            elenco = {x["id"]: x for x in self._get(c, "/visure/sedi", **{"f.dismesso": "0"})["sedi"]}
            self.assertEqual(elenco[sede["id"]]["particelle"], ["120/1450", "120/1451"])
            e = self._post(c, "/visure/scarica", {"tipo": "attuale", "sede_ids": [sede["id"]], "catasto": "F"})
            self.assertEqual(len(e["richieste"]), 2)
            self._post(c, "/visure/scarica", {"tipo": "storica", "sede_ids": [sede["id"]]}, stato=501)
            a = self._post(c, "/visure/aggiorna", {})
            self.assertEqual((a["completate"], a["errori"], a["in_coda"]), (1, 1, 0))
        files = list(self.catasto.rglob("*.json"))
        self.assertEqual(len(files), 1)

        an = self._post(c, "/visure/allinea/anteprima", {})
        self.assertEqual(an["conteggi"]["nuove"], 1)
        self.assertEqual(an["nuove"][0]["sede_id"], sede["id"])
        ok = self._post(c, "/visure/allinea/conferma", {"nuove": "tutte"})
        self.assertEqual(ok["applicate"]["nuove"], 1)
        u = self._get(c, "/catasto", **{"f.sede_id": str(sede["id"])})["righe"][0]
        self.assertEqual((u["categoria"], u["rendita"], u["fonte"], u["codice_comune"]), ("B/2", 98450.0, "visura_api", "H199"))
        self.assertEqual(self._post(c, "/visure/allinea/anteprima", {})["conteggi"]["nuove"], 0)
        visure = self._get(c, "/visure")["righe"]
        self.assertEqual(sorted(v["stato"] for v in visure), ["allineata", "errore"])


if __name__ == "__main__":
    unittest.main()
