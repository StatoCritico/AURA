"""BIM via HTTP: sedi, modelli, caricamento a pezzi, IFC dall'archivio, file con ETag, viste e ricerche, Esplora, BCF,
verifiche, giornale dei lavori, configurazione, permessi e isolamento fra enti. SQLite; il servizio `bim` è finto e la coda la
fa girare il worker vero (worker/src/bim.py), come in produzione.
    cd api/tests && python test_bim_api.py
Su un MySQL di prova con le migrazioni eseguite, una sede e due contratti: BIM_TEST_DB=mysql+aiomysql://... python test_bim_api.py
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
import uuid
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests"), str(RADICE / "common" / "tests")]

from bim_finto import IFC, MURO, PORTA, ServizioFinto  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

import common.bim.modelli  # noqa: E402,F401 - tabelle in Base.metadata
from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402

# il modulo del worker ha lo stesso nome del router: si carica dal percorso
_spec = importlib.util.spec_from_file_location("bim_worker", RADICE / "worker" / "src" / "bim.py")
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)

PASSWORD = "Password-di-prova-1"
B = "/api/v1/bim"
URL_ESTERNO = os.environ.get("BIM_TEST_DB")
SUFFISSO = uuid.uuid4().hex[:6]
ENTE, ALTRO = f"http://bim{SUFFISSO}.example.it", f"http://altro{SUFFISSO}.example.it"


class _Documenti:
    """Converter finto: conserva l'HTML."""

    def __init__(self):
        self.html = ""

    async def converti(self, contenuto, nome, formato):
        self.html = contenuto.decode()
        return b"%PDF-finto" if formato == "pdf" else b"PK-finto"

    async def close(self):
        pass


async def _prepara(url: str) -> None:
    from aiuti_gruppi import abilita_tecnici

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
            for utente in ("tecnico", "collega", "lettore"):
                db.add(User(ente_id=ente.id, username=utente, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))
        await db.commit()
    async with AsyncSession(motore) as db:
        await abilita_tecnici(db, ("bim",))
        for u in (await db.scalars(select(User).where(User.username == "lettore"))).all():  # solo «Mostra»
            gruppi = await G.assicura_gruppi(db, u.ente_id)
            for voce in G.foglie_di("bim"):
                (await db.get(GruppoVoce, (gruppi["VISITATORI"].id, voce))).permesso = G.MOSTRA
            G.assegna(u, gruppi["VISITATORI"])
        await db.commit()
    await motore.dispose()


class BimApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main

        cls.t = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.t.name) / "archivio"
        cls.radice.mkdir()
        cls.url = URL_ESTERNO or f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        asyncio.run(_prepara(cls.url))
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(cls.radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        cls.env.start()
        cls.settings = Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="e" + SUFFISSO,
                                llm_provider="ollama", llm_model="prova", archivio_dir=cls.t.name, upload_max_mb=5)  # fmt: skip
        cls.app = main.create_app(cls.settings)
        cls.documenti = cls.app.state.documenti = _Documenti()
        cls.servizio = ServizioFinto()
        c = cls._client()
        cls.sede = c.get(B + "/sedi", base_url=ENTE).get_json()[0]
        cls.contratto = cls._sql("SELECT id FROM contratti WHERE valido_al IS NULL ORDER BY id LIMIT 2")

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    @classmethod
    def _sql(cls, sql: str) -> list:
        async def leggi():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                r = await c.execute(text(sql))
                righe = [x[0] for x in r.all()] if r.returns_rows else []
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    @classmethod
    def _client(cls, utente="tecnico", base=ENTE):
        c = cls.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": utente, "password": PASSWORD})
        assert r.status_code == 200, r.get_data(as_text=True)
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:2000])
        return r.get_json()

    def _no(self, r, stato, parola=""):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:2000])
        self.assertIn(parola, str(r.get_json()["detail"]))

    def _coda(self) -> None:
        """Il worker esegue quello che è in coda."""

        async def giro():
            motore = create_async_engine(self.url)
            lavori = W.LavoriBim(async_sessionmaker(motore, expire_on_commit=False), self.settings, self.servizio.cliente())
            while await lavori.giro():
                await lavori.attendi()
            await motore.dispose()

        asyncio.run(giro())

    def _carica(self, c, modello: str, dati: bytes, nome="Mio modello.ifc", **k) -> object:
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": nome, "dimensione": len(dati), **k}), 201)
        for n in range(r["pezzi"]):
            self._ok(c.put(f"{B}/caricamenti/{r['id']}/{n}", base_url=ENTE, data=dati[n * r["pezzo"] : (n + 1) * r["pezzo"]]))
        return c.post(f"{B}/modelli/{modello}/versioni", base_url=ENTE, json={"caricamento_id": r["id"]})

    def _pronta(self, c, titolo="M", coda=b"") -> tuple[str, str]:
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": titolo, "sede_id": self.sede["id"], "disciplina": "strutturale"}), 201)
        v = self._ok(self._carica(c, m["id"], IFC + coda), 201)
        self._coda()
        self.assertEqual(self._ok(c.get(f"{B}/versioni/{v['id']}", base_url=ENTE))["stato"], "pronto")
        return m["id"], v["id"]

    # --- modelli e file -------------------------------------------------------------------------------

    # --- contesto ---
    def _contesto(self, c, v, **k):
        return self._ok(c.get(B + "/contesto", base_url=ENTE, query_string={"versioni": v, **k}))

    def _geolocalizzata(self) -> int:
        return self._sql("SELECT id FROM sedi WHERE latitudine IS NOT NULL AND valido_al IS NULL ORDER BY id LIMIT 1")[0]

    def _con_ifc(self, c, testo: str) -> str:
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Contesto", "sede_id": self._geolocalizzata()}), 201)
        v = self._ok(self._carica(c, m["id"], IFC.replace(b"\nDATA;\n", b"\nDATA;\n" + testo.encode())), 201)
        self._coda()
        return v["id"]

    def test_contesto_posizione(self):
        c, lettore = self._client(), self._client("lettore")
        _, v = self._pronta(c, "Sede senza coordinate")
        if self._sql(f"SELECT latitudine FROM sedi WHERE id = {int(self.sede['id'])}") == [None]:
            self.assertEqual(self._contesto(c, v), {"sede": None, "posizione": None, "salvabile": False, "avviso": None})
        v = self._con_ifc(c, "")
        r = self._contesto(lettore, v, centro="5,5")
        self.assertAlmostEqual(r["sede"]["lat"], 44.4067, 4)
        self.assertEqual((r["posizione"], r["salvabile"], r["avviso"]), ({"origine": "sede", "rotazione": 0.0}, True, None))
        # coordinate UTM 33 usate direttamente nel modello; le stesse nel fuso 32 sono lontane e non valgono
        r = self._contesto(c, v, centro="276000,4921000")["posizione"]
        self.assertEqual((r["origine"], r["x"], r["y"]), ("coordinate", 276000, 4921000))
        self.assertAlmostEqual(r["lat"], 44.406, 2)
        self.assertAlmostEqual(r["rotazione"], -1.97, 1)  # a ovest del meridiano centrale il nord della griglia va a ovest
        # salvata a mano, per tutti; «Mostra» non basta
        dati = {"versioni": [v], "x": 5, "y": 6, "lat": 44.4, "lon": 12.2, "rotazione": 12.5, "quota": 0.3}
        self.assertEqual(lettore.put(B + "/posizione", base_url=ENTE, json=dati).status_code, 403)
        self.assertEqual(lettore.delete(f"{B}/posizione?versioni={v}", base_url=ENTE).status_code, 403)
        self.assertEqual(c.put(B + "/posizione", base_url=ENTE, json=dati | {"lat": 200}).status_code, 422)
        for _ in range(2):  # anche sopra una già salvata
            self.assertEqual(c.put(B + "/posizione", base_url=ENTE, json=dati).status_code, 204)
        r = self._contesto(lettore, v, centro="276000,4921000")["posizione"]
        self.assertEqual({k: r[k] for k in ("origine", "x", "y", "lat", "lon", "rotazione", "quota")},
                         {"origine": "salvata"} | {k: x for k, x in dati.items() if k != "versioni"})  # fmt: skip
        altro = self._client(base=ALTRO)
        self.assertEqual(altro.get(f"{B}/contesto?versioni={v}", base_url=ALTRO).status_code, 404)
        self.assertEqual(altro.put(B + "/posizione", base_url=ALTRO, json=dati).status_code, 404)
        self.assertEqual(c.delete(f"{B}/posizione?versioni={v}", base_url=ENTE).status_code, 204)
        self.assertEqual(self._contesto(c, v)["posizione"]["origine"], "sede")
        self._no(c.get(B + "/contesto", base_url=ENTE), 422, "versioni")

    def test_contesto_georeferenziato(self):
        c = self._client()
        v = self._con_ifc(c, "#1=IFCPROJECTEDCRS('EPSG:32633',$,'WGS84',$,'UTM','33N',$);\n"
                             "#2=IFCMAPCONVERSION(#9,#1,276000.,4921000.,3.,1.,0.,$);\n")  # fmt: skip
        r = self._contesto(c, v)["posizione"]
        self.assertEqual((r["origine"], r["x"], r["y"]), ("crs", 0, 0))
        # lontana dalla sede (Chicago): non si usa, ma il nord dichiarato sì
        v = self._con_ifc(c, "#1=IFCSITE('g',$,$,$,$,$,$,$,.ELEMENT.,(41,52,27,840000),(-87,-38,-21,-840000),0.,$,$);\n"
                             "#2=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,0.01,#4,#3);\n#3=IFCDIRECTION((1.,1.));\n")  # fmt: skip
        r = self._contesto(c, v)
        self.assertEqual(r["posizione"], {"origine": "sede", "rotazione": -45.0})
        self.assertIn("lontane", r["avviso"])

    def test_contesto_senza_migrazione(self):
        """Prima della 0223 il contesto si vede, ma la posizione non si salva."""
        if URL_ESTERNO:
            self.skipTest("toglie una tabella: solo su SQLite")
        c = self._client()
        v = self._con_ifc(c, "")
        self._sql("ALTER TABLE bim_posizioni RENAME TO bim_posizioni_via")
        try:
            r = self._contesto(c, v)
            self.assertEqual((r["salvabile"], r["posizione"]["origine"]), (False, "sede"))
            dati = {"versioni": [v], "x": 0, "y": 0, "lat": 44.4, "lon": 12.2, "rotazione": 0, "quota": 0}
            self._no(c.put(B + "/posizione", base_url=ENTE, json=dati), 503, "0223")
        finally:
            self._sql("ALTER TABLE bim_posizioni_via RENAME TO bim_posizioni")

    def test_contesto_rotte_della_mappa(self):
        """Fonti e tetti della mappa di Patrimonio bastano a chi vede solo il BIM; l'elenco delle sedi no."""
        c = self._client("lettore")
        mappa = "/api/v1/patrimonio/mappa/"
        altre = " OR ".join(f"voce LIKE '{x}%'" for x in ("patrimonio", "manutenzione", "energia", "prevenzione_incendi"))
        visitatori = "gruppo_id IN (SELECT id FROM gruppi WHERE codice = 'VISITATORI')"
        prima = self._sql(f"SELECT voce FROM gruppo_voci WHERE permesso = 'mostra' AND ({altre}) AND {visitatori}")
        self._sql(f"UPDATE gruppo_voci SET permesso = 'inattivo' WHERE ({altre}) AND {visitatori}")
        try:
            self.assertIn("edifici3d", self._ok(c.get(mappa + "config", base_url=ENTE)))
            self.assertIn("tetti", self._ok(c.get(mappa + "tetti", base_url=ENTE)))
            self.assertEqual(c.get(mappa + "sedi", base_url=ENTE).status_code, 403)
        finally:
            for voce in set(prima):
                self._sql(f"UPDATE gruppo_voci SET permesso = 'mostra' WHERE voce = '{voce}' AND {visitatori}")

    def test_modelli_sulla_mappa(self):
        """`modelli_bim` in /patrimonio/mappa/sedi solo a chi vede il BIM; mai i modelli di un altro ente o eliminati."""
        c, l = self._client(), self._client("lettore")
        mappa = "/api/v1/patrimonio/mappa/sedi?anche_senza_posizione=1"

        def quanti(chi):
            return {s["id"]: s.get("modelli_bim") for s in self._ok(chi.get(mappa, base_url=ENTE))["sedi"]}

        visitatori = "gruppo_id IN (SELECT id FROM gruppi WHERE codice = 'VISITATORI')"
        prima = self._sql(f"SELECT voce FROM gruppo_voci WHERE permesso = 'mostra' AND voce LIKE 'bim%' AND {visitatori}")
        self._sql(f"UPDATE gruppo_voci SET permesso = 'mostra' WHERE voce LIKE 'patrimonio%' AND {visitatori}")
        base = quanti(c)[self.sede["id"]]
        self.assertIsNotNone(base)
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Sulla mappa", "sede_id": self.sede["id"]}), 201)
        self._ok(self._client(base=ALTRO).post(B + "/modelli", base_url=ALTRO, json={"titolo": "Di altri"}), 201)
        self.assertEqual((quanti(c)[self.sede["id"]], quanti(l)[self.sede["id"]]), (base + 1, base + 1))
        self._sql(f"UPDATE gruppo_voci SET permesso = 'inattivo' WHERE voce LIKE 'bim%' AND {visitatori}")
        try:
            testo = l.get(mappa, base_url=ENTE).get_data(as_text=True)
            self.assertNotIn("modelli_bim", testo)
        finally:
            for voce in set(prima):
                self._sql(f"UPDATE gruppo_voci SET permesso = 'mostra' WHERE voce = '{voce}' AND {visitatori}")
        self.assertEqual(c.delete(f"{B}/modelli/{m['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(quanti(c)[self.sede["id"]], base)

    def test_modelli_versioni_e_file(self):
        c = self._client()
        self._no(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "X", "sede_id": 999999}), 422, "Sede")
        self._no(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "X", "disciplina": "boh"}), 422)
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Struttura", "sede_id": self.sede["id"], "contratto_id": self.contratto[0]}), 201)
        self.assertTrue(m["contratto"] and m["sede"].startswith(self.sede["codice"]))
        dati = IFC + os.urandom(11 * 1024 * 1024)  # tre pezzi da 5 MB (UPLOAD_MAX_MB)
        self._no(self._carica(c, m["id"], dati, sha256="0" * 64), 409, "SHA-256")
        v = self._ok(self._carica(c, m["id"], dati, nome="C:\\x\\Mio modello.IFC", sha256=hashlib.sha256(dati).hexdigest()), 201)
        self.assertEqual((v["numero"], v["stato"], v["nome_file"], v["dimensione"]), (1, "in_coda", "Mio modello.ifc", len(dati)))
        self._no(self._carica(c, m["id"], dati), 409, "versione 1")
        cartella = self.radice / "BIM" / self.sede["codice"] / m["id"]
        self.assertEqual([p.name for p in cartella.iterdir()], ["v01"])  # il doppione non lascia cartelle
        self._no(c.get(f"{B}/versioni/{v['id']}/frag", base_url=ENTE), 409)
        self._no(c.post(B + "/esplora", base_url=ENTE, json={"versioni": [v["id"]]}), 409)
        self._coda()
        d = self._ok(c.get(f"{B}/modelli?sede_id={self.sede['id']}", base_url=ENTE))
        u = next(x for x in d if x["id"] == m["id"])["ultima_versione"]
        self.assertEqual((u["stato"], u["schema_ifc"], u["statistiche"]["elementi"], u["componenti"]), ("pronto", "IFC4", 3, {"web-ifc": "0.0.81"}))
        r = c.get(f"{B}/versioni/{v['id']}/frag", base_url=ENTE)
        self.assertTrue(r.data.startswith(b"FRAGISO"))
        self.assertIn("private", r.headers["Cache-Control"])
        self.assertEqual(c.get(f"{B}/versioni/{v['id']}/frag", base_url=ENTE, headers={"If-None-Match": r.headers["ETag"]}).status_code, 304)
        r = c.get(f"{B}/versioni/{v['id']}/ifc", base_url=ENTE, headers={"Range": "bytes=0-11"})
        self.assertEqual((r.status_code, r.data), (206, b"ISO-10303-21"))
        r = c.get(f"{B}/versioni/{v['id']}/indice", base_url=ENTE, headers={"Accept-Encoding": "gzip"})
        self.assertEqual((r.headers["Content-Encoding"], len(json.loads(gzip.decompress(r.data))["elementi"])), ("gzip", 3))
        self.assertEqual(len(json.loads(c.get(f"{B}/versioni/{v['id']}/indice", base_url=ENTE).data)["elementi"]), 3)
        # il lettore vede ma non scarica l'IFC né modifica
        let = self._client("lettore")
        self.assertEqual(let.get(f"{B}/versioni/{v['id']}/frag", base_url=ENTE).status_code, 200)
        self._no(let.get(f"{B}/versioni/{v['id']}/ifc", base_url=ENTE), 403, "Mostra")
        self._no(let.patch(f"{B}/modelli/{m['id']}", base_url=ENTE, json={"titolo": "Y"}), 403)
        self._no(let.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.ifc", "dimensione": 1}), 403)
        self.assertEqual(self._ok(c.patch(f"{B}/modelli/{m['id']}", base_url=ENTE, json={"note": "n"}))["titolo"], "Struttura")
        self.assertEqual(self._ok(c.post(f"{B}/versioni/{v['id']}/riconverti", base_url=ENTE))["stato"], "in_coda")
        self.assertEqual(self._ok(c.get(f"{B}/sedi?con_modelli=1", base_url=ENTE))[0]["codice"], self.sede["codice"])
        # eliminazione logica: i file restano
        self.assertEqual(c.delete(f"{B}/modelli/{m['id']}", base_url=ENTE).status_code, 204)
        self._no(c.get(f"{B}/versioni/{v['id']}", base_url=ENTE), 404)
        self.assertTrue((cartella / "v01" / "originale.ifc").is_file())
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM bim_modelli WHERE id='{m['id']}'"), [1])

    def test_sedi(self):
        c = self._client()
        tutte = self._ok(c.get(B + "/sedi", base_url=ENTE))
        self.assertEqual(set(tutte[0]), {"id", "codice", "nome", "comune", "ambito", "ambito_id", "comune_id", "livello", "modelli", "in_costruzione"})
        for q in ({"q": tutte[0]["codice"]}, {"ambito": tutte[0]["ambito"]}, {"ambito": str(tutte[0]["ambito_id"])}, {"q": tutte[0]["nome"].split()[0].lower()}):
            self.assertIn(tutte[0]["id"], [s["id"] for s in self._ok(c.get(B + "/sedi", base_url=ENTE, query_string=q))], q)
        self.assertEqual(self._ok(c.get(B + "/sedi?q=%25%25zz", base_url=ENTE)), [])

        def ids(**q):
            return {s["id"] for s in self._ok(c.get(B + "/sedi", base_url=ENTE, query_string=q))}

        # comune e livelli (nessuno = tutte; territorio = tutto ciò che non è ospedale né distretto)
        for comune in {s["comune_id"] for s in tutte if s["comune_id"]}:
            self.assertEqual(ids(comune=comune), {s["id"] for s in tutte if s["comune_id"] == comune})
        self.assertEqual(ids(comune="inventato"), set())
        per_livello = {x: ids(livelli=x) for x in ("ospedale", "distretto", "territorio")}
        self.assertTrue(per_livello["ospedale"])
        self.assertEqual({s["id"] for s in tutte if s["livello"] == "territorio"}, per_livello["territorio"])
        self.assertEqual(sum(map(len, per_livello.values())), len(tutte))
        self.assertEqual(ids(livelli="ospedale,territorio"), per_livello["ospedale"] | per_livello["territorio"])
        self.assertEqual(ids(livelli="ospedale,distretto,territorio"), {s["id"] for s in tutte})
        self.assertEqual(ids(livelli="nessuno"), set())

    def test_caricamenti(self):
        c, altro = self._client(), self._client("collega")
        for corpo, stato in (({"nome": "a.pdf", "dimensione": 5}, 422), ({"nome": "a.ifc", "dimensione": 0}, 422), ({"nome": "a.ifc", "dimensione": 10**13}, 413)):
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json=corpo), stato)
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.ifc", "dimensione": 10}), 201)
        p = f"{B}/caricamenti/{r['id']}"
        self._no(altro.put(p + "/0", base_url=ENTE, data=b"x" * 10), 404)
        self._no(c.put(p + "/0", base_url=ENTE, data=b"x" * 9), 422, "incompleto")
        self._no(c.put(p + "/1", base_url=ENTE, data=b"x"), 422)
        self.assertEqual(self._ok(c.get(p, base_url=ENTE))["ricevuti"], [])
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "C"}), 201)
        self._no(c.post(f"{B}/modelli/{m['id']}/versioni", base_url=ENTE, json={"caricamento_id": r["id"]}), 409, "mancano 1")
        self._ok(c.put(p + "/0", base_url=ENTE, data=b"x" * 10))
        for _ in range(2):  # non è un IFC: si può riprovare o annullare, non resta «in uso»
            self._no(c.post(f"{B}/modelli/{m['id']}/versioni", base_url=ENTE, json={"caricamento_id": r["id"]}), 422, "STEP")
        self.assertEqual(self._ok(c.get(f"{B}/modelli/{m['id']}", base_url=ENTE))["versioni"], [])
        self.assertEqual(c.delete(p, base_url=ENTE).status_code, 204)
        self.assertFalse((self.radice / "BIM/.caricamenti" / r["id"]).exists())
        # abbandonati: il worker li toglie
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.ifc", "dimensione": 10}), 201)
        self._sql(f"UPDATE bim_caricamenti SET attivita_il='2020-01-01 00:00:00' WHERE id='{r['id']}'")
        self._coda()
        self._no(c.get(f"{B}/caricamenti/{r['id']}", base_url=ENTE), 404)
        self.assertFalse((self.radice / "BIM/.caricamenti" / r["id"]).exists())

    def test_archivio(self):
        c = self._client()
        cartella = self.radice / "26" / "progetto"
        cartella.mkdir(parents=True, exist_ok=True)
        (cartella / "Impianti.ifc").write_bytes(IFC)
        (cartella / "nota.docx").write_bytes(b"x")
        self.assertIn("26", self._ok(c.get(B + "/archivio", base_url=ENTE))["cartelle"])
        d = self._ok(c.get(B + "/archivio?cartella=26/progetto", base_url=ENTE))
        self.assertEqual([f["nome"] for f in d["file"]], ["Impianti.ifc"])
        self._no(c.get(B + "/archivio?cartella=../..", base_url=ENTE), 422)
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Da archivio"}), 201)
        p = f"{B}/modelli/{m['id']}/versioni"
        for cattivo, stato in (("../../etc/passwd", 422), ("26/progetto/nota.docx", 404), ("26/progetto/no.ifc", 404)):
            self._no(c.post(p, base_url=ENTE, json={"percorso": cattivo}), stato)
        self._no(c.post(p, base_url=ENTE, json={}), 422)
        self.assertEqual(self._ok(c.post(p, base_url=ENTE, json={"percorso": "26/progetto/Impianti.ifc"}), 201)["nome_file"], "Impianti.ifc")
        self.assertTrue((cartella / "Impianti.ifc").is_file())
        self.assertTrue((self.radice / "BIM/_senza_sede" / m["id"] / "v01/originale.ifc").is_file())
        with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.radice / "smontata")}):
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.ifc", "dimensione": 10}), 503, "montata")
            self.assertIn("montata", self._ok(c.get(B + "/configurazione", base_url=ENTE))["percorsi"]["messaggio"])

    def test_isolamento_fra_enti(self):
        c, altro = self._client(), self._client(base=ALTRO)
        m, v = self._pronta(c, "Riservato")
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "versioni": [v]}), 201)
        p = self._ok(c.post(B + "/giornale", base_url=ENTE, json={"contratto_id": self.contratto[0], "data": "2026-01-05"}), 201)
        ve = self._ok(c.post(B + "/verifiche", base_url=ENTE, json={"tipo": "ids", "titolo": "V", "versioni": [v], "riepilogo": {}, "esiti": []}), 201)
        for x in (f"/modelli/{m}", f"/versioni/{v}", f"/versioni/{v}/frag", f"/versioni/{v}/ifc", f"/versioni/{v}/indice", f"/versioni/{v}/campi",
                  f"/segnalazioni/{s['id']}", f"/giornale/{p['id']}", f"/verifiche/{ve['id']}", "/archivio"):  # fmt: skip
            self.assertEqual(altro.get(B + x, base_url=ALTRO).status_code, 404, x)
        for x in ("/modelli", "/segnalazioni", "/giornale", "/verifiche", "/sedi"):
            self.assertEqual(self._ok(altro.get(B + x, base_url=ALTRO)), [], x)
        self._no(altro.post(B + "/esplora", base_url=ALTRO, json={"versioni": [v]}), 404)
        self._no(altro.post(B + "/segnalazioni", base_url=ALTRO, json={"titolo": "S", "versioni": [v]}), 422)
        self._no(altro.post(B + "/verifiche", base_url=ALTRO, json={"tipo": "clash", "titolo": "V", "versioni": [v]}), 404)
        self._no(altro.post(B + "/giornale", base_url=ALTRO, json={"contratto_id": self.contratto[0], "data": "2026-01-05"}), 404)
        self.assertEqual(self.app.test_client().get(B + "/modelli", base_url=ENTE).status_code, 401)

    # --- viste, ricerche, esplora ------------------------------------------------------------------------

    def test_viste_ricerche_esplora(self):
        c, collega = self._client(), self._client("collega")
        for percorso in ("/viste", "/ricerche"):
            mia = self._ok(c.post(B + percorso, base_url=ENTE, json={"titolo": "Mia", "dati": {"a": 1}}), 201)
            comune = self._ok(c.post(B + percorso, base_url=ENTE, json={"titolo": "Comune", "dati": {}, "condivisa": True}), 201)
            self.assertEqual([x["titolo"] for x in self._ok(collega.get(B + percorso, base_url=ENTE))], ["Comune"])
            self._no(collega.delete(f"{B}{percorso}/{mia['id']}", base_url=ENTE), 404)
            self._no(collega.delete(f"{B}{percorso}/{comune['id']}", base_url=ENTE), 403)
            for x in (mia, comune):
                self.assertEqual(c.delete(f"{B}{percorso}/{x['id']}", base_url=ENTE).status_code, 204)
            self.assertEqual(self._ok(c.get(B + percorso, base_url=ENTE)), [])
        _, v = self._pronta(c, "=Esplora")
        q = {"versioni": [v], "filtri": [{"campo": "pset.*.FireRating", "op": "esiste"}], "raggruppa": "classe"}
        r = self._ok(c.post(B + "/esplora", base_url=ENTE, json=q))
        self.assertEqual((r["totale"], len(r["gruppi"]), r["righe"][0]["versione"]), (2, 2, v))
        self._no(c.post(B + "/esplora", base_url=ENTE, json={**q, "raggruppa": "boh"}), 422, "sconosciuto")
        self.assertIn("IFCWALL", self._ok(c.get(f"{B}/versioni/{v}/campi", base_url=ENTE))["classi"])
        for formato, inizio in (("csv", b"\xef\xbb\xbfmodello;guid"), ("xlsx", b"PK"), ("json", b"{")):
            r = c.post(f"{B}/esplora/esporta?formato={formato}", base_url=ENTE, json=q)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.data.startswith(inizio), formato)
        self._no(c.post(B + "/esplora/esporta?formato=pdf", base_url=ENTE, json=q), 422)
        self._no(self._client("lettore").post(B + "/esplora/esporta", base_url=ENTE, json=q), 403)

    # --- segnalazioni ---------------------------------------------------------------------------------------

    def test_segnalazioni_e_bcf(self):
        c = self._client()
        vista = {"guid": str(uuid.uuid4()), "clipping_planes": [{"location": {"x": 1, "y": 2, "z": 3}, "direction": {"x": 0, "y": 0, "z": 1}}],
                 "perspective_camera": {"camera_view_point": {"x": 1, "y": 2, "z": 3}, "camera_direction": {"x": 0, "y": 1, "z": 0},
                                        "camera_up_vector": {"x": 0, "y": 0, "z": 1}, "field_of_view": 60}}  # fmt: skip
        corpo = {"titolo": " Trave ", "sede_id": self.sede["id"], "contratto_id": self.contratto[0], "scadenza": "2027-02-01", "etichette": ["a"], "viste": [vista]}
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json=corpo), 201)
        self.assertEqual((s["titolo"], s["stato"], s["tipo"], s["viste"][0]["format_version"]), ("Trave", "Aperta", "Problema", 2))
        self._no(c.post(B + "/segnalazioni", base_url=ENTE, json={**corpo, "viste": [{"lines": 3}]}), 422)
        due = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "Due"}), 201)
        self.assertEqual(due["numero"], s["numero"] + 1)
        p = f"{B}/segnalazioni/{s['id']}"
        self._no(c.post(p + "/commenti", base_url=ENTE, json={"testo": "x", "vista_guid": str(uuid.uuid4())}), 422)
        self._ok(c.post(p + "/commenti", base_url=ENTE, json={"testo": "Visto", "vista_guid": vista["guid"]}), 201)
        self.assertEqual(self._ok(c.patch(p, base_url=ENTE, json={"stato": "In corso"}))["titolo"], "Trave")
        elenco = self._ok(c.get(f"{B}/segnalazioni?sede_id={self.sede['id']}&stato=In corso", base_url=ENTE))
        riga = next(x for x in elenco if x["id"] == s["id"])
        self.assertEqual((riga["commenti"], "viste" in riga), (1, False))
        for versione in ("2.1", "3.0"):
            r = c.get(f"{B}/segnalazioni/esporta?versione={versione}&id={s['id']}", base_url=ENTE)
            self.assertEqual(r.status_code, 200)

            def importa(contenuto, r=r):
                return c.post(B + "/segnalazioni/importa", base_url=ENTE, data={"file": (io.BytesIO(contenuto), "x.bcfzip")})

            esito = self._ok(importa(r.data))
            self.assertEqual((esito["create"], esito["aggiornate"], esito["invariate"], esito["avvisi"]), (0, 0, 1, []))
            # un altro GUID: segnalazione nuova con commenti e viste
            from common.bim import bcf

            t = bcf.leggi(r.data)["topic"][0]
            t.update(guid=str(uuid.uuid4()), titolo="Arrivata")
            esito = self._ok(importa(bcf.scrivi([t], versione)))
            self.assertEqual(esito["create"], 1)
            n = self._ok(c.get(f"{B}/segnalazioni/{esito['segnalazioni'][0]}", base_url=ENTE))
            self.assertEqual((n["origine"], n["commenti"][0]["testo"], n["viste"][0]["clipping_planes"], n["scadenza"]),
                             ("bcf", "Visto", s["viste"][0]["clipping_planes"], "2027-02-01"))  # fmt: skip
            t["modificato_il"] = t["creato_il"] + timedelta(days=400)
            t["stato"] = "Chiusa"
            self.assertEqual(self._ok(importa(bcf.scrivi([t], versione)))["aggiornate"], 1)
            self.assertEqual(self._ok(c.get(f"{B}/segnalazioni/{n['id']}", base_url=ENTE))["stato"], "Chiusa")
        self._no(importa(b"non zip"), 422, "bcfzip")
        self._no(c.get(B + "/segnalazioni/esporta?versione=1.0", base_url=ENTE), 422)
        self.assertEqual(c.delete(p, base_url=ENTE).status_code, 204)
        self._no(c.get(p, base_url=ENTE), 404)

    # --- verifiche ---------------------------------------------------------------------------------------------

    def test_clash_confronto_ids(self):
        c = self._client()
        (_, a), (_, b) = self._pronta(c, "A"), self._pronta(c, "B", b"\n")
        corpo = {"tipo": "clash", "titolo": "Muri e porte", "versioni": [a, b], "sede_id": self.sede["id"],
                 "parametri": {"gruppi": {"a": {"modelli": [0], "filtro": {"classi": ["IFCWALL"]}}, "b": {"modelli": [1], "filtro": {"classi": []}}},
                               "tipo": "rigido", "tolleranza_mm": 5}}  # fmt: skip
        v = self._ok(c.post(B + "/verifiche", base_url=ENTE, json=corpo), 201)
        self.assertEqual(v["stato"], "in_coda")
        self._coda()
        p = f"{B}/verifiche/{v['id']}"
        d = self._ok(c.get(p, base_url=ENTE))
        self.assertEqual((d["stato"], d["riepilogo"]["trovati"], d["conteggi"], d["totale"]), ("pronto", 1, {"nuovo": 1}, 1))
        e = d["esiti"][0]
        self.assertEqual((e["chiave"], e["a"]["versione"], e["b"]["versione"], e["stato"]), ("ab12", a, b, "nuovo"))
        self.assertIn(b'"tolleranza_mm": 5.0', self.servizio.richieste[-1][1])
        self.assertEqual(self._ok(c.put(p + "/esiti/ab12", base_url=ENTE, json={"stato": "accettato", "nota": "ok"}))["nota"], "ok")
        self._no(c.put(p + "/esiti/zz", base_url=ENTE, json={"stato": "accettato"}), 404)
        r = self._ok(c.post(p + "/segnalazioni", base_url=ENTE, json={"chiavi": ["ab12"]}), 201)
        self.assertEqual(len(r["create"]), 1)
        self.assertEqual(self._ok(c.post(p + "/segnalazioni", base_url=ENTE, json={"chiavi": ["ab12"]}), 201)["create"], [])
        s = self._ok(c.get(f"{B}/segnalazioni/{r['create'][0]['id']}", base_url=ENTE))
        self.assertEqual((s["origine"], s["versioni"]), ("clash", [a, b]))
        self.assertEqual([x["ifc_guid"] for x in s["viste"][0]["components"]["selection"]], [MURO, PORTA])
        # la verifica ripetuta riprende gli stati
        n = self._ok(c.post(B + "/verifiche", base_url=ENTE, json={**corpo, "riprende": v["id"]}), 201)
        self._coda()
        d = self._ok(c.get(f"{B}/verifiche/{n['id']}", base_url=ENTE))
        self.assertEqual((d["esiti"][0]["stato"], d["esiti"][0]["segnalazione_id"], d["riepilogo"]["confermati"]), ("accettato", s["id"], 1))
        # confronto
        self._no(c.post(B + "/verifiche", base_url=ENTE, json={"tipo": "confronto", "titolo": "C", "versioni": [a]}), 422, "due versioni")
        n = self._ok(c.post(B + "/verifiche", base_url=ENTE, json={"tipo": "confronto", "titolo": "C", "versioni": [a, b]}), 201)
        self._coda()
        d = self._ok(c.get(f"{B}/verifiche/{n['id']}", base_url=ENTE))
        self.assertEqual([(x["tipo"], x["versione"]) for x in d["esiti"]], [("aggiunto", b), ("tolto", a), ("modificato", b)])
        self.assertEqual(d["esiti"][2]["campi"][0]["dopo"], "b")
        # IDS eseguito nel browser; GUID che differiscono solo per le maiuscole restano distinti
        ids = {"tipo": "ids", "titolo": "I", "versioni": [a], "riepilogo": {"superate": 1}, "esiti": [{"chiave": g, "guid": g} for g in (MURO, PORTA)]}
        n = self._ok(c.post(B + "/verifiche", base_url=ENTE, json=ids), 201)
        self.assertEqual(n["stato"], "pronto")
        for g, stato in ((MURO, "risolto"), (PORTA, "ignorato")):
            self._ok(c.put(f"{B}/verifiche/{n['id']}/esiti/{g}", base_url=ENTE, json={"stato": stato}))
        d = self._ok(c.get(f"{B}/verifiche/{n['id']}?pagina=1&per_pagina=1", base_url=ENTE))
        self.assertEqual((d["conteggi"], len(d["esiti"]), d["totale"]), ({"risolto": 1, "ignorato": 1}, 1, 2))
        self._no(c.post(B + "/verifiche", base_url=ENTE, json={"tipo": "ids", "titolo": "I", "versioni": [a]}), 422, "non eseguita")
        self.assertEqual(c.delete(p, base_url=ENTE).status_code, 204)
        self._no(c.get(p, base_url=ENTE), 404)

    # --- giornale ------------------------------------------------------------------------------------------------

    def test_segnalazione_dal_giornale(self):
        """Funzione 19: la proposta compilata, il legame fuori dalla pagina chiusa, le foto, la stampa solo a richiesta."""
        c, l, altro = self._client(), self._client("lettore"), self._client(base=ALTRO)
        g = B + "/giornale"
        p = self._ok(c.post(g, base_url=ENTE, json={
            "contratto_id": self.contratto[1], "sede_id": self.sede["id"], "data": "2025-11-04", "compilato_da": "Direttore di prova", "ruolo_compilatore": "direttore_lavori",
            "lavorazioni": [{"testo": "Posa delle canaline"}, {"testo": "Parete con fessura passante\nda controllare", "luogo": "Piano 1, locale 12",
                                                                 "elementi": [{"guid": "0" * 22, "versione": "non-c-e-piu"}]}],
            "disposizioni": "Rifare il giunto entro venerdì"}), 201)
        self.assertEqual(p["segnalazioni"], [])
        f = self._ok(c.post(f"{g}/{p['id']}/allegati", base_url=ENTE, data={"file": (io.BytesIO(b"\xff\xd8foto"), "crepa.jpg")}), 201)
        k = self._ok(c.post(f"{g}/{p['id']}/chiudi", base_url=ENTE))
        prop = self._ok(c.get(f"{g}/{p['id']}/segnalazioni/proposta?parte=lavorazioni&riga=1", base_url=ENTE))
        self.assertEqual((prop["titolo"], prop["contratto_id"], prop["sede"]["id"], prop["versioni"]), ("Parete con fessura passante", self.contratto[1], self.sede["id"], []))
        self.assertIn("Dove: Piano 1, locale 12", prop["descrizione"])
        self.assertIn(f"pagina n. {p['progressivo']} del 04/11/2025", prop["descrizione"])
        self.assertEqual([(x["id"], x["scelta"]) for x in prop["foto"]], [(f["id"], True)])
        for parte, testo in (("lavorazioni&riga=7", "non è più nella pagina"), ("osservazioni", "vuoto"), ("boh", "sconosciuta"), ("allegato&allegato_id=x", "allegato")):
            self._no(c.get(f"{g}/{p['id']}/segnalazioni/proposta?parte={parte}", base_url=ENTE), 422, testo)
        self._no(l.get(f"{g}/{p['id']}/segnalazioni/proposta?parte=disposizioni", base_url=ENTE), 403)
        self._no(altro.get(f"{g}/{p['id']}/segnalazioni/proposta?parte=disposizioni", base_url=ALTRO), 404)

        corpo = {"parte": "lavorazioni", "riga": 1, "titolo": prop["titolo"], "descrizione": prop["descrizione"], "assegnato_a": "Impresa di prova",
                 "scadenza": "2025-11-10", "foto": [f["id"]], "contratto_id": self.contratto[0], "sede_id": None}  # contratto e sede: quelli della pagina
        s = self._ok(c.post(f"{g}/{p['id']}/segnalazioni", base_url=ENTE, json=corpo), 201)
        self.assertEqual((s["origine"], s["contratto_id"], s["sede_id"], s["scadenza"]), ("giornale", self.contratto[1], self.sede["id"], "2025-11-10"))
        self.assertEqual((s["giornale"]["pagina_id"], s["giornale"]["data"], s["giornale"]["contratto"]["id"]), (p["id"], "2025-11-04", self.contratto[1]))
        self.assertEqual([d["nome"] for d in s["documenti"]], ["crepa.jpg"])
        self.assertEqual(c.get(f"{B}/segnalazioni/{s['id']}/documenti/{s['documenti'][0]['id']}", base_url=ENTE).data, b"\xff\xd8foto")
        self._no(c.post(f"{g}/{p['id']}/segnalazioni", base_url=ENTE, json={**corpo, "foto": ["x"]}), 422, "foto")
        self._no(l.post(f"{g}/{p['id']}/segnalazioni", base_url=ENTE, json=corpo), 403)
        self._no(altro.post(f"{g}/{p['id']}/segnalazioni", base_url=ALTRO, json=corpo), 404)

        letta = self._ok(l.get(f"{g}/{p['id']}", base_url=ENTE))  # chi vede il giornale vede le segnalazioni
        self.assertEqual([(x["numero"], x["stato"], x["parte"], x["riga"]) for x in letta["segnalazioni"]], [(s["numero"], "Aperta", "lavorazioni", 1)])
        self.assertEqual((letta["integra"], letta["impronta"], letta["aggiornato_il"]), (True, k["impronta"], k["aggiornato_il"]))
        self._ok(c.patch(f"{B}/segnalazioni/{s['id']}", base_url=ENTE, json={"stato": "Risolta"}))
        esporta = f"{g}/esporta?contratto_id={self.contratto[1]}&dal=2025-11-04&al=2025-11-04"
        self.assertEqual(c.get(esporta, base_url=ENTE).status_code, 200)
        self.assertNotIn("Segnalazioni aperte da questa pagina", self.documenti.html)
        self.assertEqual(c.get(esporta + "&segnalazioni=1", base_url=ENTE).status_code, 200)
        self.assertIn("Segnalazioni aperte da questa pagina", self.documenti.html)
        self.assertIn("Risolta", self.documenti.html)
        self.assertEqual(c.delete(f"{B}/segnalazioni/{s['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(self._ok(c.get(f"{g}/{p['id']}", base_url=ENTE))["segnalazioni"], [])
        # una segnalazione che non viene dal giornale non ha un giorno di origine
        self.assertIsNone(self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "A mano"}), 201)["giornale"])

    def test_giornale(self):
        c, (contratto, altro) = self._client(), self.contratto
        g = B + "/giornale"
        ieri, oggi = str(date.today() - timedelta(days=1)), str(date.today())
        self._no(c.post(g, base_url=ENTE, json={"contratto_id": contratto, "data": str(date.today() + timedelta(days=1))}), 422, "futura")
        self._no(c.post(g, base_url=ENTE, json={"contratto_id": 999999, "data": oggi}), 422, "Contratto")
        a = self._ok(c.post(g, base_url=ENTE, json={
            "contratto_id": altro, "data": ieri, "meteo": "Sereno", "temperatura_min": 2, "temperatura_max": 9.5,
            "operai": [{"impresa": "Edil", "qualifica": "Muratore", "n": 3}], "mezzi": [{"descrizione": "Gru"}],
            "lavorazioni": [{"testo": "Muri P1", "elementi": [{"guid": MURO}, PORTA]}], "annotazioni": {"infortuni": "Nessuno", "varianti": ""}}), 201)  # fmt: skip
        self.assertEqual((a["progressivo"], a["operai"][0]["numero"], a["annotazioni"], a["temperatura_max"]), (1, 3, {"infortuni": "Nessuno"}, 9.5))
        self._no(c.post(g, base_url=ENTE, json={"contratto_id": altro, "data": ieri}), 409, "già la pagina")
        # il giorno dopo propone operai e mezzi, non le lavorazioni
        prop = self._ok(c.get(f"{g}/proposta?contratto_id={altro}&data={oggi}", base_url=ENTE))
        self.assertEqual((prop["da_pagina"], prop["operai"], prop["mezzi"][0]), (1, a["operai"], {"impresa": None, "descrizione": "Gru", "numero": 1}))
        self.assertIsNone(self._ok(c.get(f"{g}/proposta?contratto_id={altro}&data={ieri}", base_url=ENTE))["da_pagina"])
        b = self._ok(c.post(g, base_url=ENTE, json={"contratto_id": altro, "data": oggi, "copia_precedente": True}), 201)
        self.assertEqual((b["progressivo"], b["operai"], b["lavorazioni"]), (2, a["operai"], []))
        self._no(c.patch(f"{g}/{b['id']}", base_url=ENTE, json={"data": ieri}), 409)
        # allegati
        def manda(id_, nome, contenuto):
            return c.post(f"{g}/{id_}/allegati", base_url=ENTE, data={"file": (io.BytesIO(contenuto), nome)})

        foto = self._ok(manda(a["id"], "../foto è.JPG", b"\xff\xd8\xffx"), 201)
        self.assertEqual((foto["nome"], foto["tipo"]), ("foto è.JPG", "image/jpeg"))
        self._no(manda(a["id"], "x.html", b"x"), 415)
        self._no(manda(a["id"], "x.pdf", b""), 422)
        r = c.get(f"{g}/{a['id']}/allegati/{foto['id']}", base_url=ENTE)
        self.assertEqual((r.data, r.mimetype), (b"\xff\xd8\xffx", "image/jpeg"))
        # chiusura
        self._no(c.post(f"{g}/{a['id']}/chiudi", base_url=ENTE), 422, "chi tiene il giornale")
        self._ok(c.patch(f"{g}/{a['id']}", base_url=ENTE, json={"compilato_da": "Rossi", "ruolo_compilatore": "ispettore_cantiere"}))
        self._no(self._client("lettore").post(f"{g}/{a['id']}/chiudi", base_url=ENTE), 403)
        chiusa = self._ok(c.post(f"{g}/{a['id']}/chiudi", base_url=ENTE))
        self.assertEqual((chiusa["stato"], chiusa["chiuso_da"], chiusa["integra"], chiusa["da_verificare_dl"]), ("chiuso", "tecnico", True, True))
        for r in (c.patch(f"{g}/{a['id']}", base_url=ENTE, json={"meteo": "Pioggia"}), c.post(f"{g}/{a['id']}/chiudi", base_url=ENTE),
                  manda(a["id"], "y.pdf", b"y"), c.delete(f"{g}/{a['id']}/allegati/{foto['id']}", base_url=ENTE)):  # fmt: skip
            self._no(r, 409, "chiusa")
        self.assertTrue(self._ok(c.get(f"{g}/{a['id']}", base_url=ENTE))["integra"])
        # verifica del direttore dei lavori (art. 12, c. 4): una volta, senza toccare il contenuto
        self._ok(c.post(f"{g}/{a['id']}/verifica-dl", base_url=ENTE, json={"nome": "Ing. Verdi", "osservazioni": "Ok"}))
        self._no(c.post(f"{g}/{a['id']}/verifica-dl", base_url=ENTE, json={"nome": "Ing. Verdi"}), 409)
        self.assertTrue(self._ok(c.get(f"{g}/{a['id']}", base_url=ENTE))["integra"])
        # rettifica
        self._no(c.post(f"{g}/{b['id']}/rettifica", base_url=ENTE, json={"motivo": "Errore"}), 409, "bozza")
        self._no(c.post(f"{g}/{a['id']}/rettifica", base_url=ENTE, json={}), 422)
        ret = self._ok(c.post(f"{g}/{a['id']}/rettifica", base_url=ENTE, json={"motivo": "Operai: 4 e non 3"}), 201)
        self.assertEqual((ret["progressivo"], ret["rettifica_di"], ret["data"], ret["allegati"]), (3, a["id"], ieri, []))
        self._no(c.post(f"{g}/{a['id']}/rettifica", base_url=ENTE, json={"motivo": "Ancora"}), 409, "già una rettifica")
        self._no(c.patch(f"{g}/{ret['id']}", base_url=ENTE, json={"data": oggi}), 422)
        self._ok(c.patch(f"{g}/{ret['id']}", base_url=ENTE, json={"operai": [{"qualifica": "Muratore", "numero": 4}]}))
        self._ok(c.post(f"{g}/{ret['id']}/chiudi", base_url=ENTE))
        originale = self._ok(c.get(f"{g}/{a['id']}", base_url=ENTE))
        self.assertEqual((originale["operai"][0]["numero"], originale["rettifiche"][0]["progressivo"]), (3, 3))
        # numerazione per contratto, filtri, stampa
        self.assertEqual(self._ok(c.post(g, base_url=ENTE, json={"contratto_id": contratto, "data": oggi}), 201)["progressivo"], 1)
        self.assertEqual(len(self._ok(c.get(f"{g}?contratto_id={altro}&dal={oggi}", base_url=ENTE))), 1)
        self._no(c.get(f"{g}?dal=ieri", base_url=ENTE), 422)
        r = c.get(f"{g}/esporta?formato=pdf&contratto_id={altro}&dal=&al=", base_url=ENTE)
        self.assertEqual((r.status_code, r.data), (200, b"%PDF-finto"))
        titoli = re.findall(r"<h2>Pagina n\. (\d)", self.documenti.html)
        self.assertEqual(titoli, ["1", "2", "3"])
        for testo in ("BOZZA", "Rettifica della pagina n. 1", "Ing. Verdi", "allegato II.14, art. 12", chiusa["impronta"][:16]):
            self.assertIn(testo, self.documenti.html)
        self._no(c.get(f"{g}/esporta?formato=pdf", base_url=ENTE), 422)
        self._no(c.get(f"{g}/esporta?formato=pdf&contratto_id={altro}&al=2001-01-01", base_url=ENTE), 404)
        # una pagina alterata nel database si riconosce
        self._sql(f"UPDATE bim_giornale SET meteo='Neve' WHERE id='{a['id']}'")
        self.assertFalse(self._ok(c.get(f"{g}/{a['id']}", base_url=ENTE))["integra"])

    # --- configurazione ---------------------------------------------------------------------------------------------

    def test_configurazione(self):
        c = self._client()
        d = self._ok(c.get(B + "/configurazione", base_url=ENTE))
        self.assertEqual((d["servizio"]["configurato"], d["impostazioni"]["dimensione_massima_mb"]), (False, 2048))
        self._no(c.put(B + "/configurazione", base_url=ENTE, json={"conversioni_parallele": 99}), 422)
        self.assertEqual(self._ok(c.put(B + "/configurazione", base_url=ENTE, json={"conversioni_parallele": 2}))["impostazioni"]["conversioni_parallele"], 2)
        self._no(self._client("lettore").put(B + "/configurazione", base_url=ENTE, json={}), 403)
        import types

        import routers.bim as R

        with mock.patch.object(R, "crea_cliente", lambda _s: self.servizio.cliente()):
            s = self._ok(c.get(B + "/configurazione", base_url=ENTE))["servizio"]
            self.assertEqual((s["raggiungibile"], s["componenti"]), (True, {"web-ifc": "0.0.81"}))
        with mock.patch.object(R, "_aggiornamenti", lambda: None):
            self.assertFalse(self._ok(c.get(B + "/configurazione/aggiornamenti", base_url=ENTE))["disponibile"])
            self._no(c.post(B + "/configurazione/aggiornamenti/controlla", base_url=ENTE), 503)

        async def finto(_db):
            return {"componenti": []}

        with mock.patch.object(R, "_aggiornamenti", lambda: types.SimpleNamespace(stato=finto, controlla=finto)):
            self.assertEqual(self._ok(c.get(B + "/configurazione/aggiornamenti", base_url=ENTE)), {"componenti": []})
            self._ok(c.post(B + "/configurazione/aggiornamenti/controlla", base_url=ENTE))


if __name__ == "__main__":
    unittest.main()
