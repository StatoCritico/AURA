"""Patrimonio → Visure da SISTER via HTTP con un servizio visure-sister finto (httpx.MockTransport) e una cartella
temporanea (progettazione/aura_visure_sister.md, sezione 4): accesso con l'utente AURA della sessione, schermata,
input mai registrati (log e registro), lavori costruiti dalle righe catasto valide (Belfiore e provincia),
archiviazione idempotente nelle cartelle di ambito e sede, cancellazione nel servizio solo a copia completata,
canale personale in _prove, archivio e scarico con percorsi confinati, permessi della scheda «visure».
    cd api/tests && python test_visure_sister_api.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx
from auth import password as pw
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import common.patrimonio.modelli  # noqa: F401 - tabelle delle visure in Base.metadata
from common import gruppi as G
from common.config import Settings
from common.models import Base, Ente, EnteDominio, GruppoVoce, Ruolo, User
from common.nocobase import prova

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
P = "/api/v1/patrimonio"
SEGRETO = "PasswordSegreta-SPID-123"
OGGI = date.today().strftime("%Y%m%d")
TUTTI = ["attuale_pdf", "attuale_xml", "storica_pdf", "storica_xml", "planimetria", "elaborato", "mappa", "mappa_vettoriale"]


def prepara_db(url: str) -> None:
    async def dati():
        motore = create_async_engine(url)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
        async with AsyncSession(motore) as db:
            ente = Ente(codice="ausl", nome="ausl", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            id_ente = ente.id
            db.add(EnteDominio(dominio="aura.example.it", ente_id=id_ente))
            for nome in ("tecnico", "lettore", "energetico"):
                db.add(User(ente_id=id_ente, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.REDATTORE]))  # fmt: skip
            await db.commit()
        async with AsyncSession(motore) as db:
            gruppi = await G.assicura_gruppi(db, id_ente)

            async def permesso(gruppo, voce, valore):
                gv = await db.get(GruppoVoce, (gruppo.id, voce))
                if gv is None:
                    db.add(GruppoVoce(gruppo_id=gruppo.id, voce=voce, permesso=valore))
                else:
                    gv.permesso = valore

            for voce in G.foglie_di("patrimonio"):
                await permesso(gruppi["TECNICI"], voce, G.USA)
                await permesso(gruppi[G.VISITATORI], voce, G.MOSTRA if voce == "patrimonio.visure" else G.INATTIVO)
                await permesso(gruppi["ENERGIA"], voce, G.INATTIVO if voce == "patrimonio.visure" else G.USA)
            utenti = {u.username: u for u in (await db.scalars(select(User))).all()}
            G.assegna(utenti["tecnico"], gruppi["TECNICI"])
            G.assegna(utenti["lettore"], gruppi[G.VISITATORI])
            G.assegna(utenti["energetico"], gruppi["ENERGIA"])
            for u in utenti.values():
                if "REDATTORE" not in (u.ruoli or []):
                    u.ruoli = [*(u.ruoli or []), "REDATTORE"]
            await db.commit()
        await motore.dispose()

    asyncio.run(dati())


class ServizioFinto:
    """visure-sister finto: sessioni per utente, schermata, input, lavori con esiti e file."""

    def __init__(self):
        self.chiamate: list[tuple[str, str, bytes]] = []
        self.sessioni: dict[str, dict] = {}
        self.lavori: dict[str, dict] = {}
        self.file: dict[str, bytes] = {}
        self.corpi_lavori: list[dict] = []
        self.cancellati: list[str] = []
        self.n = 0

    def conta(self, metodo: str, percorso: str) -> int:
        return sum(1 for m, p, _c in self.chiamate if m == metodo and p == percorso)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.chiamate.append((req.method, req.url.path, req.content))
        if req.headers.get("X-API-Key") != "chiave-servizio":
            return httpx.Response(403, json={"detail": "API Key non valida"})
        parti = req.url.path.strip("/").split("/")
        corpo = json.loads(req.content) if req.content else {}
        if parti == ["health"]:
            return httpx.Response(200, json={"status": "ok", "sessioni": len(self.sessioni), "browser": True})
        if parti == ["sessioni"] and req.method == "POST":
            s = self.sessioni.get(corpo["utente"])
            if s and s["stato"] not in ("chiusa", "scaduta"):
                return httpx.Response(200, json=s)
            s = {"sessione_id": f"s-{len(self.sessioni) + 1}", "utente": corpo["utente"], "canale": corpo["canale"],
                 "stato": "accesso", "pagina": "iampe.agenziaentrate.gov.it — Accesso"}  # fmt: skip
            self.sessioni[corpo["utente"]] = s
            return httpx.Response(201, json=s)
        if parti == ["sessioni"]:
            s = self.sessioni.get(req.url.params.get("utente"))
            return httpx.Response(200, json={"sessione": s if s and s["stato"] != "chiusa" else None})
        if parti[0] == "sessioni":
            s = next((x for x in self.sessioni.values() if x["sessione_id"] == parti[1] and x["stato"] != "chiusa"), None)
            if s is None:
                return httpx.Response(404, json={"detail": "Sessione non trovata"})
            if len(parti) == 2:
                return httpx.Response(200, json=s)
            if parti[2] == "schermo":
                if req.url.params.get("dopo") == "7":
                    return httpx.Response(204)
                return httpx.Response(200, content=b"\xff\xd8\xff schermata", headers={"X-Schermo-N": "7",
                                                                                    "Content-Type": "image/jpeg"})  # fmt: skip
            if parti[2] == "input":
                return httpx.Response(204)
            if parti[2] == "esci":
                s["stato"] = "chiusa"
                return httpx.Response(200, json={"stato": "chiusa"})
            if parti[2] == "lavori":
                self.corpi_lavori.append(corpo)
                self.n += 1
                lid = f"L{self.n}"
                totale = sum(len(e["documenti"]) for e in corpo["elementi"]) if isinstance(corpo["elementi"], list) else 0
                self.lavori[lid] = {"lavoro_id": lid, "stato": "in_coda", "totale": totale, "fatti": 0, "risultati": []}
                return httpx.Response(202, json={"lavoro_id": lid, "stato": "in_coda", "totale": totale})
        if parti[0] == "lavori":
            lavoro = self.lavori.get(parti[1])
            if lavoro is None:
                return httpx.Response(404, json={"detail": "Lavoro non trovato"})
            if req.method == "DELETE":
                self.cancellati.append(parti[1])
                del self.lavori[parti[1]]
                return httpx.Response(204)
            if len(parti) == 2:
                return httpx.Response(200, json=lavoro)
            if parti[2] == "file" and parti[3] in self.file:
                return httpx.Response(200, content=self.file[parti[3]])
        return httpx.Response(404, json={"detail": "Non trovato"})

    def ok(self, lavoro: str, chiave: str, documento: str, nome: str, contenuto: bytes, immobile: dict | None = None):
        import hashlib

        self.file[nome] = contenuto
        self.lavori[lavoro]["risultati"].append({
            "chiave": chiave, "documento": documento, "esito": "ok", "messaggio": None, "immobile": immobile,
            "file": {"nome": nome, "byte": len(contenuto), "sha256": hashlib.sha256(contenuto).hexdigest(),
                     "tipo_mime": "application/pdf", "estensione": nome.rsplit(".", 1)[1]}})  # fmt: skip

    def esito(self, lavoro: str, chiave: str, documento: str, esito: str, messaggio: str):
        self.lavori[lavoro]["risultati"].append({"chiave": chiave, "documento": documento, "esito": esito,
                                                 "messaggio": messaggio, "immobile": None, "file": None})  # fmt: skip


class _Registro(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.testi: list[str] = []

    def emit(self, record):
        self.testi.append(record.getMessage() + repr(record.args) + str(record.exc_info))


class VisureSisterApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.archivio = Path(cls.cartella.name) / "CONTRATTI"
        cls.archivio.mkdir()
        cls.visure = cls.archivio / "VISURE"
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(cls.archivio), "VISURA_URL": "http://aura-visure:8000",
                                               "VISURA_API_KEY": "chiave-servizio"})  # fmt: skip
        cls.env.start()
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def setUp(self):
        from routers import patrimonio_visure

        self.servizio = ServizioFinto()
        self.trasporto = mock.patch.object(patrimonio_visure, "_trasporto", httpx.MockTransport(self.servizio))
        self.trasporto.start()
        patrimonio_visure._sessioni.clear()

    def tearDown(self):
        self.trasporto.stop()

    def _client(self, nome="tecnico"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _r(self, c, metodo, percorso, stato=200, **kw):
        r = getattr(c, metodo)(P + percorso, base_url=ENTE, **kw)
        self.assertEqual(r.status_code, stato, r.get_data()[:500])
        return r

    def _sql(self, sql: str):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def _id_utente(self, nome="tecnico") -> str:
        return self._sql(f"SELECT id FROM users WHERE username = '{nome}'")[0][0]

    def _accedi(self, c, canale="sister"):
        s = self._r(c, "post", "/visure/accesso", json={"canale": canale, "utente": "un-altro"}).get_json()["sessione"]
        self.servizio.sessioni[self._id_utente()]["stato"] = "pronta"
        return s

    # ------------------------------------------------------------------ test

    def test_01_servizio_e_accesso(self):
        c = self._client()
        st = self._r(c, "get", "/visure/servizio").get_json()
        self.assertEqual((st["servizio"]["raggiungibile"], st["servizio"]["browser"], st["scrivibile"]), (True, True, True))
        self.assertEqual(st["cartella"], str(self.visure))
        self.assertNotIn("chiave-servizio", json.dumps(st))
        self.assertEqual(self._r(c, "get", "/visure/accesso").get_json(), {"sessione": None})
        self._r(c, "post", "/visure/accesso", 422, json={"canale": "altro"})
        s = self._r(c, "post", "/visure/accesso", json={"canale": "sister", "utente": "un-altro"}).get_json()["sessione"]
        # l'utente della sessione è quello di AURA, non quello mandato dal client
        corpo = json.loads(next(cc for m, p, cc in self.servizio.chiamate if m == "POST" and p == "/sessioni"))
        self.assertEqual(corpo, {"utente": self._id_utente(), "canale": "sister"})
        self.assertEqual(self._r(c, "get", "/visure/accesso").get_json()["sessione"]["sessione_id"], s["sessione_id"])
        r = self._r(c, "get", "/visure/accesso/schermo")
        self.assertEqual((r.data, r.headers["X-Schermo-N"], r.mimetype), (b"\xff\xd8\xff schermata", "7", "image/jpeg"))
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self._r(c, "get", "/visure/accesso/schermo?dopo=7", 204)
        # lavoro prima che l'accesso sia pronto
        r = self._r(c, "post", "/visure/lavori", 409, json={"sede_ids": [9], "documenti": ["attuale_pdf"]})
        self.assertIn("SPID", r.get_json()["detail"])

    def test_02_input_mai_registrato(self):
        c = self._client()
        self._accedi(c)
        registro = _Registro()
        radice = logging.getLogger()
        livello = radice.level
        radice.addHandler(registro)
        radice.setLevel(logging.DEBUG)
        try:
            self._r(c, "post", "/visure/accesso/input", 204, json={"tipo": "testo", "testo": SEGRETO})
            self._r(c, "post", "/visure/accesso/input", 204, json={"tipo": "clic", "x": 640, "y": 400})
            self._r(c, "post", "/visure/accesso/input", 204, json={"tipo": "tasto", "tasto": "Enter"})
            r = self._r(c, "post", "/visure/accesso/input", 422, json={"tipo": "tasto", "tasto": SEGRETO + "!"})
            self.assertNotIn(SEGRETO, r.get_data(as_text=True))
            self._r(c, "post", "/visure/accesso/input", 422, json={"tipo": "testo", "testo": SEGRETO * 50})
        finally:
            radice.removeHandler(registro)
            radice.setLevel(livello)
        self.assertTrue(registro.testi)  # il registro ha ricevuto i log delle richieste
        self.assertFalse([t for t in registro.testi if SEGRETO in t])
        inviati = [json.loads(cc) for m, p, cc in self.servizio.chiamate if p.endswith("/input")]
        self.assertEqual(inviati[0], {"tipo": "testo", "testo": SEGRETO})  # passa solo verso la pagina
        self.assertEqual(len(inviati), 3)
        self.assertFalse([r for r in self._sql("SELECT dettaglio, azione FROM audit_log") if SEGRETO in str(r)])
        self.assertIn("ACCESSO", [r[0] for r in self._sql("SELECT azione FROM audit_log WHERE entita = 'visura'")])
        self.assertEqual(self._r(c, "post", "/visure/accesso/esci").get_json(), {"stato": "chiusa"})
        self._r(c, "post", "/visure/accesso/input", 409, json={"tipo": "indietro"})

    def test_03_lavoro_sister_e_archivio(self):
        c = self._client()
        self._accedi(c)
        self._r(c, "post", "/visure/lavori", 422, json={"sede_ids": [9], "documenti": ["altro"]})
        self._r(c, "post", "/visure/lavori", 422, json={"sede_ids": [], "documenti": ["attuale_pdf"]})
        self._r(c, "post", "/visure/lavori", 422, json={"sede_ids": [9], "documenti": ["attuale_pdf"], "catasto": "X"})
        d = self._r(c, "post", "/visure/lavori", 201, json={"sede_ids": [9, 50, 8], "documenti": TUTTI, "catasto": ""}).get_json()
        lid = d["lavoro_id"]
        self.assertEqual((d["id"], d["canale"], d["stato"], d["sedi"]), (lid, "sister", "in_coda", 3))
        self.assertTrue(any("1RAU" in a for a in d["avvisi"]))  # sede senza righe catasto
        corpo = self.servizio.corpi_lavori[-1]
        self.assertEqual(corpo["riferimento"], str(lid))
        el = {e["chiave"]: e for e in corpo["elementi"]}
        self.assertEqual(sorted(el), ["50-2-F", "50-2-T", "9-1-F"])
        self.assertEqual({k: v for k, v in el["9-1-F"].items() if k != "documenti"}, {
            "chiave": "9-1-F", "catasto": "F", "provincia": "RA", "comune": "RAVENNA", "belfiore": "H199", "sezione": None,
            "foglio": "120", "particella": "1450", "subalterno": "1"})  # fmt: skip
        self.assertEqual(el["9-1-F"]["documenti"], TUTTI)
        self.assertEqual(el["50-2-T"]["documenti"], TUTTI[:4])  # niente planimetrie nei terreni, mappa una volta sola
        self.assertEqual(el["50-2-T"]["belfiore"], "B188")  # Brisighella dal codice ISTAT
        self.assertNotIn("sede_id", el["50-2-F"])  # campi di AURA non mandati al servizio

        # prima passata: due file pronti e un non disponibile
        lavoro = self.servizio.lavori["L1"]
        lavoro.update(stato="in_corso", fatti=3)
        self.servizio.ok("L1", "9-1-F", "attuale_pdf", "f1.pdf", b"%PDF visura attuale")
        self.servizio.esito("L1", "9-1-F", "attuale_xml", "non_disponibile", "XML non offerto")
        self.servizio.ok("L1", "50-2-F", "mappa", "f2.pdf", b"%PDF mappa")
        s = self._r(c, "get", f"/visure/lavori/{lid}").get_json()
        self.assertEqual((s["stato"], s["fatti"], s["ok"], s["non_disponibili"], s["errori"], s["concluso"]),
                         ("in_corso", 3, 2, 1, 0, False))  # fmt: skip
        sede9 = self.visure / "1_Ravenna" / '1RAV_Ospedale S. Maria delle Croci Ravenna'
        attuale = sede9 / "aggiornata" / f"H199_F120_P1450_S1_F_attuale_{OGGI}.pdf"
        self.assertEqual(attuale.read_bytes(), b"%PDF visura attuale")
        mappa = self.visure / "2_Faenza" / "2FBR_Casa Salute Brisighella" / "mappe" / f"B188_F30_P210_F_mappa_{OGGI}.pdf"
        self.assertTrue(mappa.is_file())
        self.assertTrue((sede9 / "storica").is_dir())
        percorsi = {r["documento"]: r["percorso"] for r in s["risultati"]}
        self.assertEqual(percorsi["attuale_pdf"], f"1_Ravenna/1RAV_Ospedale S. Maria delle Croci Ravenna/aggiornata/{attuale.name}")
        self.assertIsNone(percorsi["attuale_xml"])
        # seconda passata: niente da riscaricare, il servizio non cancella ancora
        self._r(c, "get", f"/visure/lavori/{lid}")
        self.assertEqual(self.servizio.conta("GET", "/lavori/L1/file/f1.pdf"), 1)
        self.assertEqual(self.servizio.cancellati, [])
        self.assertEqual(self._sql("SELECT count(*) FROM visure_documenti")[0][0], 3)

        # lettore («Mostra» su Visure) vede lo stato ma non avvia
        lettore = self._client("lettore")
        self.assertEqual(self._r(lettore, "get", "/visure/lavori").get_json()["lavori"][0]["id"], lid)
        self._r(lettore, "post", "/visure/accesso", 403, json={"canale": "sister"})
        self._r(lettore, "get", "/visure/accesso/schermo", 403)
        self._r(lettore, "post", "/visure/lavori", 403, json={"sede_ids": [9], "documenti": ["attuale_pdf"]})
        self._r(lettore, "delete", f"/visure/lavori/{lid}", 403)
        energetico = self._client("energetico")  # Patrimonio sì, scheda Visure inattiva
        self._r(energetico, "get", "/visure/servizio", 403)
        self._r(energetico, "get", "/visure/lavori", 403)
        self._r(energetico, "get", "/visure/archivio?sede_id=9", 403)

        # conclusione: un file in più (con un'impronta diversa da un file dello stesso nome) e un errore
        lavoro.update(stato="completato", fatti=lavoro["totale"])
        self.servizio.ok("L1", "9-1-F", "attuale_pdf", "f3.pdf", b"%PDF seconda attuale")
        self.servizio.esito("L1", "50-2-T", "storica_pdf", "errore", "Particella non trovata")
        s = self._r(lettore, "get", f"/visure/lavori/{lid}").get_json()  # anche con «Mostra» si archivia
        self.assertEqual((s["stato"], s["ok"], s["errori"], s["concluso"]), ("completato", 2, 1, True))  # coppie
        self.assertEqual(attuale.with_name(attuale.stem + "_2.pdf").read_bytes(), b"%PDF seconda attuale")
        self.assertEqual(self.servizio.cancellati, ["L1"])  # cancellato solo a copia completata
        self.assertEqual(self.servizio.conta("GET", "/lavori/L1/file/f1.pdf"), 1)
        indice = json.loads((sede9 / "indice.json").read_text())["file"]
        self.assertEqual([(v["documento"], v["utente"], v["lavoro"]) for v in indice], [("attuale_pdf", "tecnico", lid)] * 2)
        chiamate = len(self.servizio.chiamate)
        s = self._r(c, "get", f"/visure/lavori/{lid}").get_json()  # concluso: dal database, senza il servizio
        self.assertEqual(len(self.servizio.chiamate), chiamate)
        self.assertEqual(len(s["risultati"]), 5)
        self.assertEqual(sorted(r[0] for r in self._sql("SELECT esito FROM visure_documenti")),
                         ["errore", "non_disponibile", "ok", "ok", "ok"])  # fmt: skip

        # sedi: ambito, righe catasto, ultimi documenti per tipo
        sedi = {x["id"]: x for x in self._r(c, "get", "/visure/sedi").get_json()["sedi"]}
        self.assertEqual((sedi[9]["ambito_numero"], sedi[9]["righe_catasto"], sedi[8]["righe_catasto"]), (1, 1, 0))
        self.assertEqual(sorted(sedi[9]["ultimi_documenti"]), ["attuale_pdf"])
        self.assertEqual(sorted(sedi[50]["ultimi_documenti"]), ["mappa"])

        # archivio e scarico
        a = self._r(lettore, "get", "/visure/archivio?sede_id=9").get_json()
        self.assertEqual(a["cartella"], "1_Ravenna/1RAV_Ospedale S. Maria delle Croci Ravenna")
        self.assertEqual([(f["sottocartella"], f["nome"]) for f in a["file"]],
                         [("aggiornata", attuale.name), ("aggiornata", attuale.stem + "_2.pdf")])  # fmt: skip
        self.assertTrue(all(f["data"] and f["byte"] for f in a["file"]))
        self.assertEqual(len(a["indice"]), 2)
        r = self._r(lettore, "get", "/visure/archivio/file", query_string={"percorso": a["file"][0]["percorso"]})
        self.assertEqual((r.data, r.mimetype), (b"%PDF visura attuale", "application/pdf"))
        self.assertIn("attachment", r.headers["Content-Disposition"])
        self.assertEqual(self._r(c, "get", "/visure/archivio?sede_id=100").get_json(), {"cartella": None, "file": [], "indice": []})
        self._r(c, "get", "/visure/archivio", 422)
        (self.archivio / "segreto.txt").write_text("fuori")
        for errato in ("../segreto.txt", "/etc/passwd", "..\\segreto.txt", "1_Ravenna/../../segreto.txt", ".temporanei/x",
                       "C:/x", ""):  # fmt: skip
            self._r(c, "get", "/visure/archivio/file", 422, query_string={"percorso": errato})
        self._r(c, "get", "/visure/archivio/file", 404, query_string={"percorso": "1_Ravenna/nessuno.pdf"})
        self._r(c, "get", "/visure/archivio/file", 404, query_string={"percorso": "1_Ravenna"})  # cartella

    def test_04_personale_in_prove(self):
        c = self._client()
        self._accedi(c, "personale")
        self._r(c, "post", "/visure/lavori", 409, json={"sede_ids": [9], "documenti": ["attuale_pdf"]})  # canale sbagliato
        d = self._r(c, "post", "/visure/lavori/personale", 201, json={"documenti": ["attuale_pdf", "planimetria", "attuale_xml"]}).get_json()
        corpo = self.servizio.corpi_lavori[-1]
        self.assertEqual((corpo["elementi"], corpo["documenti"]), ("tutti", ["attuale_pdf", "planimetria", "attuale_xml"]))
        lid = self.servizio.corpi_lavori[-1]["riferimento"]
        self.assertEqual(str(d["lavoro_id"]), lid)
        lavoro = self.servizio.lavori["L1"]
        lavoro.update(stato="completato", totale=3, fatti=3)
        immobile = {"catasto": "F", "belfiore": "D704", "comune": "FORLI'", "sezione": None, "foglio": "88", "particella": "12",
                    "subalterno": "3"}  # fmt: skip
        self.servizio.ok("L1", "F-D704--88-12-3", "attuale_pdf", "a.pdf", b"%PDF mia casa", immobile)
        self.servizio.ok("L1", "F-D704--88-12-3", "planimetria", "b.pdf", b"%PDF planimetria", immobile)
        self.servizio.ok("L1", "F-D704--88-12-3", "planimetria", "c.pdf", b"%PDF seconda planimetria", immobile)  # stessa coppia
        self.servizio.esito("L1", "F-D704--88-12-3", "attuale_xml", "non_disponibile", "La Consultazione personale non offre l'XML")
        s = self._r(c, "get", f"/visure/lavori/{d['lavoro_id']}").get_json()
        self.assertTrue(s["concluso"])
        self.assertEqual((s["ok"], s["non_disponibili"]), (2, 1))  # coppie elemento×documento
        prove = self.visure / "_prove" / "tecnico"
        self.assertEqual((prove / "mappe" / f"D704_F88_P12_S3_F_planimetria_{OGGI}_2.pdf").read_bytes(), b"%PDF seconda planimetria")
        self.assertTrue((prove / "aggiornata" / f"D704_F88_P12_S3_F_attuale_{OGGI}.pdf").is_file())
        self.assertTrue((prove / "mappe" / f"D704_F88_P12_S3_F_planimetria_{OGGI}.pdf").is_file())
        self.assertEqual(self._sql("SELECT count(*) FROM visure_documenti WHERE sede_id IS NULL AND esito = 'ok'")[0][0], 3)
        a = self._r(c, "get", "/visure/archivio?prove=1").get_json()
        self.assertEqual(a["cartella"], "_prove/tecnico")
        self.assertEqual(len(a["file"]), 3)
        self._r(c, "get", "/visure/archivio/file", query_string={"percorso": a["file"][0]["percorso"]})
        lettore = self._client("lettore")
        self._r(lettore, "get", "/visure/archivio/file", 403, query_string={"percorso": a["file"][0]["percorso"]})
        self.assertEqual(self._r(lettore, "get", "/visure/archivio?prove=1").get_json()["file"], [])

    def test_06_elenco_ente(self):
        """21/12/2026: accesso come incaricato dell'ente, lavoro «solo elenco», confronto con il Catasto di AURA salvato
        in visure/_elenco_ente (JSON e CSV), ultimo elenco leggibile anche con «Mostra»."""
        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "01234567890"}):
            c = self._client()
            self._accedi(c, "personale")
            # senza «per conto di»: rifiutato
            r = self._r(c, "post", "/visure/lavori/elenco_ente", 409)
            self.assertIn("Cambia utenza", r.get_json()["errore"] if "errore" in r.get_json() else r.get_data(as_text=True))
            s = self.servizio.sessioni[self._id_utente()]
            s["per_conto_di"] = {"nome": "PERSONA FISICA", "codice_fiscale": "RSSMRA80A01H199Z"}
            self.assertEqual(self._r(c, "get", "/visure/accesso").get_json()["sessione"]["per_conto_di"],
                             {"nome": "PERSONA FISICA", "ente": False})  # mai il codice fiscale verso l'app
            self._r(c, "post", "/visure/lavori/elenco_ente", 409)
            s["per_conto_di"] = {"nome": "AZIENDA USL DI ESEMPIO", "codice_fiscale": "01234567890"}
            self.assertEqual(self._r(c, "get", "/visure/accesso").get_json()["sessione"]["per_conto_di"],
                             {"nome": "AZIENDA USL DI ESEMPIO", "ente": True})
            d = self._r(c, "post", "/visure/lavori/elenco_ente", 201).get_json()
            corpo = self.servizio.corpi_lavori[-1]
            self.assertEqual((corpo["elementi"], corpo.get("solo_elenco"), "documenti" in corpo), ("tutti", True, False))
            self.assertEqual(corpo.get("visure_soggetto"), "sintetica")  # con l'elenco anche le visure per soggetto
            self.assertTrue(d["solo_elenco"])
            lid = corpo["riferimento"]
            lavoro = self.servizio.lavori[f"L{self.servizio.n}"]
            el = lambda cat, bel, fg, part, sub, dati=None: {  # noqa: E731
                "catasto": cat, "provincia": "RAVENNA", "comune": "RAVENNA", "belfiore": bel, "sezione": None, "foglio": fg,
                "particella": part, "subalterno": sub, "chiave": f"{cat}-{bel}--{fg}-{part}-{sub or ''}", "dati": dati or {}}
            lavoro.update(stato="completato", totale=5, fatti=5, solo_elenco=True, note=[], ricognizione={"xml": False}, elenco=[
                el("F", "H199", "0120", "1450", "1", {"Indirizzo": "VIALE RANDI n. 5"}),          # abbinato (zeri iniziali)
                el("F", "H199", "120", "1450", "2"),                                              # stessa particella
                el("F", "H199", "99", "7", "3", {"Indirizzo": "VIALE VINCENZO RANDI n. 5 Piano T"}),  # indirizzo
                el("F", "H199", "98", "8", "1", {"Indirizzo": "VIA PORT'AUREA n. 57"}),
                el("T", "H294", "1", "1", None, {"Indirizzo": "VIA SCONOSCIUTA"}),                # nessuna proposta
            ])  # fmt: skip
            st = self._r(c, "get", f"/visure/lavori/{lid}").get_json()
            self.assertTrue(st["concluso"])
            self.assertEqual(st["riepilogo"], {"abbinati": 1, "da_abbinare": 4, "con_proposta": 3, "solo_aura": 1, "differenze": 0,
                                               "immobili": 5})
            self.assertIs(st["xml"], False)
            self.assertTrue(st["file_elenco"].startswith("_elenco_ente/elenco_ente_") and st["file_elenco"].endswith(".json"))
            self.assertIn(f"L{self.servizio.n}", self.servizio.cancellati)  # salvato: il servizio libera il lavoro
            testo = (self.visure / st["file_csv"]).read_text(encoding="utf-8")
            self.assertTrue(testo.startswith("\ufeffesito;catasto"))
            self.assertIn('abbinato;F;RAVENNA;RAVENNA;H199;;0120;1450;1;VIALE RANDI n. 5;"1RAV – Ospedale', testo)
            self.assertIn("solo in AURA", testo)
            lettore = self._client("lettore")
            u = self._r(lettore, "get", "/visure/elenco_ente").get_json()["elenco"]
            self.assertEqual(u["per_conto_di"], "AZIENDA USL DI ESEMPIO")
            proposte = {(x["foglio"], x["particella"]): x["proposta"] for x in u["da_abbinare"]}
            self.assertEqual(proposte[("120", "1450")]["motivo"], "stessa particella (altro subalterno) già nella sede")
            self.assertTrue(proposte[("99", "7")]["sede"].startswith("1RAV"))
            self.assertIn("indirizzo simile", proposte[("99", "7")]["motivo"])
            self.assertTrue(proposte[("98", "8")]["sede"].startswith("1RAU"))
            self.assertIsNone(proposte[("1", "1")])
            self.assertEqual([x["catasto_id"] for x in u["solo_aura"]], [2])
            self.assertEqual(u["abbinati"][0]["catasto_id"], 1)
            self._r(c, "get", "/visure/archivio/file", query_string={"percorso": st["file_csv"]})
            self._r(lettore, "post", "/visure/lavori/elenco_ente", 403)

    def test_07_elenco_ente_con_visure_per_soggetto(self):
        """Visure per soggetto del lavoro: PDF unico con i segnalibri in visure/_elenco_ente, lette e unite all'elenco;
        una visura non riuscita resta fra gli errori."""
        import hashlib

        from pypdf import PdfReader

        sys.path.insert(0, str(RADICE))
        from common.tests.test_visura_soggetto import visura_sintetica

        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "01234567890"}):
            c = self._client()
            self._accedi(c, "personale")
            self.servizio.sessioni[self._id_utente()]["per_conto_di"] = {"nome": "AZIENDA USL DI ESEMPIO", "codice_fiscale": "01234567890"}
            d = self._r(c, "post", "/visure/lavori/elenco_ente", 201).get_json()
            lid = self.servizio.corpi_lavori[-1]["riferimento"]
            nome = f"L{self.servizio.n}"
            pdf = visura_sintetica()
            self.servizio.file["soggetto_01_01.pdf"] = pdf
            self.servizio.lavori[nome].update(stato="completato", totale=3, fatti=3, solo_elenco=True, note=[], ricognizione={},
                elenco=[{"chiave": "F-H199--120-1450-1", "catasto": "F", "provincia": "RAVENNA", "comune": "RAVENNA",
                         "belfiore": "H199", "sezione": None, "foglio": "120", "particella": "1450", "subalterno": "1",
                         "dati": {}}],
                risultati=[
                    {"chiave": "soggetto-1-1", "documento": "visura_soggetto", "esito": "ok", "messaggio": "",
                     "immobile": {"soggetto": "AZIENDA USL DI ESEMPIO", "provincia": "ESEMPIO", "omonimo": 0},
                     "file": {"nome": "soggetto_01_01.pdf", "byte": len(pdf), "sha256": hashlib.sha256(pdf).hexdigest(),
                              "tipo_mime": "application/pdf", "estensione": "pdf"}},
                    {"chiave": "soggetto-2-1", "documento": "visura_soggetto", "esito": "errore", "messaggio": "pagina inattesa",
                     "immobile": {"soggetto": "AUSL DI ESEMPIO", "provincia": "RAVENNA", "omonimo": 1}, "file": None},
                ])  # fmt: skip
            st = self._r(c, "get", f"/visure/lavori/{lid}").get_json()
            self.assertTrue(st["concluso"], st)
            self.assertEqual(st["riepilogo"]["immobili"], 9)  # 1 dal portale + 8 dalle due visure del PDF
            self.assertTrue(st["file_pdf"].endswith("_visure_per_soggetto.pdf"))
            unito = PdfReader(str(self.visure / st["file_pdf"]))
            self.assertEqual(len(unito.pages), len(PdfReader(__import__("io").BytesIO(pdf)).pages))
            self.assertEqual(len(unito.outline), 1)
            u = self._r(c, "get", "/visure/elenco_ente").get_json()["elenco"]
            self.assertEqual([(v["numero"], v["unita"]) for v in u["visure_per_soggetto"]], [("T000001/2026", 6), ("T000002/2026", 2)])
            self.assertEqual(u["errori_visure"], [{"soggetto": "AUSL DI ESEMPIO", "provincia": "RAVENNA", "messaggio": "pagina inattesa"}])
            self.assertEqual(u["file_pdf"], st["file_pdf"])
            self.assertEqual(self.servizio.conta("GET", f"/lavori/{nome}/file/soggetto_01_01.pdf"), 1)
            self.assertEqual(d["lavoro_id"], int(lid))

    def test_05_ferma_e_servizio_senza_lavoro(self):
        c = self._client()
        self._accedi(c)
        d = self._r(c, "post", "/visure/lavori", 201, json={"sede_ids": [9], "documenti": ["attuale_pdf", "storica_pdf"],
                                                            "catasto": "F"}).get_json()  # fmt: skip
        self.servizio.lavori["L1"].update(stato="in_corso", fatti=1)
        self.servizio.ok("L1", "9-1-F", "attuale_pdf", "g1.pdf", b"%PDF da fermare")
        s = self._r(c, "delete", f"/visure/lavori/{d['lavoro_id']}").get_json()
        self.assertEqual((s["stato"], s["concluso"], s["ok"]), ("fermato", True, 1))
        self.assertEqual(self.servizio.cancellati, ["L1"])
        self.assertEqual(self.servizio.conta("GET", "/lavori/L1/file/g1.pdf"), 1)  # copiato prima di fermare
        self.assertIn("LAVORO_FERMATO", [r[0] for r in self._sql("SELECT azione FROM audit_log WHERE entita = 'visura'")])
        # lavoro sparito dal servizio (riavvio): si chiude con un messaggio
        d = self._r(c, "post", "/visure/lavori", 201, json={"sede_ids": [9], "documenti": ["attuale_pdf"]}).get_json()
        del self.servizio.lavori["L2"]
        s = self._r(c, "get", f"/visure/lavori/{d['lavoro_id']}").get_json()
        self.assertEqual((s["stato"], s["concluso"]), ("errore", True))
        self.assertIn("24 ore", s["messaggio"])
        self._r(c, "get", "/visure/lavori/99999", 404)
        # servizio spento: errori leggibili
        from routers import patrimonio_visure

        def giu(_req):
            raise httpx.ConnectError("rifiutata")

        with mock.patch.object(patrimonio_visure, "_trasporto", httpx.MockTransport(giu)):
            st = self._r(c, "get", "/visure/servizio").get_json()
            self.assertEqual((st["servizio"]["raggiungibile"], st["servizio"]["errore"]),
                             (False, "Il servizio delle visure non risponde"))  # fmt: skip
            r = self._r(c, "post", "/visure/accesso", 502, json={"canale": "sister"})
            self.assertEqual(r.get_json()["detail"], "Il servizio delle visure non risponde")


    def test_08_catasto_ente_e_identifica(self):
        """22/12/2026: elenco con «popola» → tutte le unità nella tabella catasto (nuove sulle sedi di ambito NXXX create
        al bisogno), dati di Identifica, forme, associa/dissocia, nuova sede da una particella, controlli, planimetria
        dall'archivio e chiesta al portale."""
        from sqlalchemy import insert

        from common.patrimonio.modelli import CatastoParticella, VisuraDocumento

        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "01234567890"}):
            c = self._client()
            self._accedi(c, "personale")
            self.servizio.sessioni[self._id_utente()]["per_conto_di"] = {"nome": "AZIENDA USL DI ESEMPIO",
                                                                         "codice_fiscale": "01234567890"}  # fmt: skip
            self._r(c, "post", "/visure/lavori/elenco_ente", 201, json={"popola": True, "visure_soggetto": False})
            self.assertTrue(self.servizio.corpi_lavori[-1].get("solo_elenco"))
            lid = self.servizio.corpi_lavori[-1]["riferimento"]
            el = lambda cat, bel, fg, part, sub, dati=None: {  # noqa: E731
                "catasto": cat, "provincia": "RAVENNA", "comune": "RAVENNA", "belfiore": bel, "sezione": None, "foglio": fg,
                "particella": part, "subalterno": sub, "chiave": f"{cat}-{bel}--{fg}-{part}-{sub or ''}", "dati": dati or {}}
            self.servizio.lavori[f"L{self.servizio.n}"].update(stato="completato", totale=5, fatti=5, solo_elenco=True, note=[],
                ricognizione={}, elenco=[
                    el("F", "H199", "0120", "1450", "1", {"categoria": "B/2", "rendita_euro": 1234.5}),
                    el("F", "H199", "120", "1450", "2", {"categoria": "C/6"}),
                    el("F", "H199", "99", "7", "3", {"Indirizzo": "VIALE VINCENZO RANDI n. 5 Piano T"}),
                    el("F", "H199", "98", "8", "1", {"Indirizzo": "VIA PORT'AUREA n. 57", "categoria": "A/10"}),
                    el("T", "H294", "1", "1", None, {"qualita": "SEMINATIVO", "superficie_m2": 3855}),
                ])  # fmt: skip
            st = self._r(c, "get", f"/visure/lavori/{lid}").get_json()
            self.assertTrue(st["concluso"])
            righe = {(r[1], r[2], r[3]): r for r in self._sql(
                "SELECT id, foglio, particella, subalterno, sede_id, associata, sede_proposta_id, tipo_catasto, belfiore, "
                "rendita_euro, origine, qualita FROM catasto WHERE valido_al IS NULL")}  # fmt: skip
            self.assertEqual(float(righe[("120", "1450", "1")][9]), 1234.5)  # già presente: solo i dati dell'Agenzia
            self.assertEqual(righe[("120", "1450", "1")][4], 9)
            sedi = dict(self._sql("SELECT codice, id FROM sedi"))
            self.assertIn("1XXX", sedi)
            self.assertIn("6XXX", sedi)  # Rimini (H294) è nell'ambito 6
            nuova = righe[("120", "1450", "2")]
            self.assertEqual((nuova[4], nuova[5], nuova[6], nuova[7], nuova[8], nuova[10]), (sedi["1XXX"], 0, 9, "F", "H199", "agenzia"))
            self.assertEqual(righe[("98", "8", "1")][6], sedi["1RAU"])
            terreno = righe[("1", "1", None)]
            self.assertEqual((terreno[4], terreno[7], terreno[11]), (sedi["6XXX"], "T", "SEMINATIVO"))
            # ripetere il popolamento non raddoppia nulla
            r = self._r(c, "post", "/catasto/popola").get_json()
            self.assertEqual((r["nuove"], r["aggiornate"]), (0, 5))

            # dati per le tre schede
            d = self._r(c, "get", "/identifica/dati").get_json()
            self.assertTrue(d["installata"])
            per = {u["id"]: u for u in d["unita"]}
            u2 = per[nuova[0]]
            self.assertEqual((u2["associata"], u2["sede_proposta_id"], u2["comune"], u2["provincia"], u2["regione"], u2["ambito"]),
                             (False, 9, "Ravenna", "RA", "Emilia-Romagna", 1))  # fmt: skip
            s1 = next(s for s in d["sedi"] if s["codice"] == "1XXX")
            self.assertTrue(s1["sede_ambito"])

            # forma della particella 120/1450 (di solito la trova la ricerca notturna)
            async def forma():
                motore = create_async_engine(self.url)
                async with motore.begin() as cc:
                    ente = (await cc.execute(text("SELECT id FROM enti WHERE codice='ausl'"))).scalar()
                    await cc.execute(insert(CatastoParticella.__table__).values(
                        ente_id=ente, rif="H199A012000.1450", belfiore="H199", foglio=120, numero="1450",
                        geometria={"type": "Polygon", "coordinates": [[[12.185, 44.406], [12.185, 44.4075], [12.1875, 44.4075],
                                                                       [12.1875, 44.406], [12.185, 44.406]]]},
                        lat=44.4067, lon=12.1862, letta_il=__import__("datetime").datetime(2026, 12, 22)))  # fmt: skip
                await motore.dispose()

            asyncio.run(forma())
            fc = self._r(c, "get", "/identifica/forme").get_json()
            self.assertEqual([(f["properties"]["rif"], f["properties"]["stato"]) for f in fc["features"]],
                             [("H199A012000.1450", "mista")])  # fmt: skip

            # associa → contorno della sede; dissocia → di nuovo sulla sede di ambito
            r = self._r(c, "post", "/identifica/associa", json={"catasto_ids": [nuova[0]], "sede_id": 9}).get_json()
            self.assertEqual((r["associate"], r["contorno"]), (1, 1))
            self.assertEqual(self._sql(f"SELECT sede_id, associata, sede_proposta_id FROM catasto WHERE id={nuova[0]}")[0], (9, 1, None))
            self.assertEqual(self._sql("SELECT stato FROM catasto_mappa WHERE sede_id=9 AND rif='H199A012000.1450'")[0][0], "inclusa")
            self._r(c, "post", "/identifica/associa", 422, json={"catasto_ids": [nuova[0]], "sede_id": sedi["1XXX"]})
            self._r(c, "post", "/identifica/dissocia", json={"catasto_ids": [nuova[0]]})
            self.assertEqual(self._sql(f"SELECT sede_id, associata FROM catasto WHERE id={nuova[0]}")[0], (sedi["1XXX"], 0))

            # nuova sede da una particella
            u98 = righe[("98", "8", "1")][0]
            pr = self._r(c, "get", "/identifica/nuova_sede", query_string={"catasto_ids": str(u98)}).get_json()
            self.assertEqual((pr["tipo"], pr["ambito"], pr["comune"]), ("edificio", 1, "Ravenna"))
            self.assertTrue(pr["codice"].startswith("1RA") and pr["codice"] not in sedi, pr["codice"])
            self.assertIn("Port'Aurea", pr["denominazione"])
            self._r(c, "post", "/identifica/nuova_sede", 409, json={**pr, "codice": "1RAV"})
            self._r(c, "post", "/identifica/nuova_sede", 422, json={**pr, "codice": "1XXX"})
            r = self._r(c, "post", "/identifica/nuova_sede", 201, json={**pr, "denominazione": "Uffici di prova"}).get_json()
            self.assertEqual((r["sede"]["codice"], r["sede"]["denominazione"], r["associate"]), (pr["codice"], "Uffici di prova", 1))
            self.assertEqual(self._sql(f"SELECT sede_id, associata FROM catasto WHERE id={u98}")[0], (r["sede"]["id"], 1))

            # controlli
            k = self._r(c, "get", "/identifica/controlli").get_json()
            tipi = k["conteggi"]
            self.assertGreaterEqual(tipi.get("proposta", 0), 1)  # 99/7 con la proposta 1RAV
            self.assertGreaterEqual(tipi.get("da_associare", 0), 1)  # 120/1450 sub 2 e il terreno di Rimini
            self.assertTrue(any(x["tipo"] == "sede_senza_catasto" and x["sede_id"] == 100 for x in k["controlli"]))
            self.assertTrue(all("regione" in x for x in k["controlli"]))

            # planimetria: dall'archivio se c'è, altrimenti chiesta al portale
            self._r(c, "get", f"/identifica/documento/{nuova[0]}", 404, query_string={"tipo": "planimetria"})
            pdf = self.visure / "1_Ravenna" / "prova_planimetria.pdf"
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(b"%PDF-1.4 planimetria")

            async def documento():
                motore = create_async_engine(self.url)
                async with motore.begin() as cc:
                    ente = (await cc.execute(text("SELECT id FROM enti WHERE codice='ausl'"))).scalar()
                    await cc.execute(insert(VisuraDocumento.__table__).values(
                        ente_id=ente, catasto_id=nuova[0], documento="planimetria", percorso="1_Ravenna/prova_planimetria.pdf",
                        esito="ok", scaricato_il=__import__("datetime").datetime(2026, 12, 22)))  # fmt: skip
                await motore.dispose()

            asyncio.run(documento())
            r = self._r(c, "get", f"/identifica/documento/{nuova[0]}", query_string={"tipo": "planimetria"})
            self.assertEqual((r.data, r.headers["Content-Type"]), (b"%PDF-1.4 planimetria", "application/pdf"))
            self.assertTrue(self._r(c, "get", "/identifica/dati").get_json()["unita"][0] is not None)
            r = self._r(c, "post", f"/identifica/documento/{terreno[0]}", 201, json={"tipo": "mappa"}).get_json()
            corpo = self.servizio.corpi_lavori[-1]
            self.assertEqual([(e["catasto"], e["belfiore"], e["foglio"], e["documenti"]) for e in corpo["elementi"]],
                             [("T", "H294", "1", ["mappa"])])  # fmt: skip
            self.assertNotIn("sede_id", corpo["elementi"][0])  # solo per AURA
            self._r(c, "post", f"/identifica/documento/{terreno[0]}", 422, json={"tipo": "planimetria"})
            # ricerca delle forme: comune senza unità
            self._r(c, "post", "/catasto/ricerca", 422, json={"belfiore": "Z999"})
            self.assertIn("ricerche", self._r(c, "get", "/catasto/ricerca").get_json())
            # «Mostra»: legge ma non scrive
            lettore = self._client("lettore")
            self._r(lettore, "post", "/identifica/associa", 403, json={"catasto_ids": [nuova[0]], "sede_id": 9})


if __name__ == "__main__":
    unittest.main()
