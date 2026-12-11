"""R2 (MikeOSS) - Cronologia delle versioni via HTTP (routers/versioni.py e ganci): il
salvataggio nella cartella del contratto e lo scaricamento del documento registrano versioni con
l'impronta SHA-256; elenco, scaricamento della copia, verifica (identico / modificato fuori da
AURA, con il registro attività), confronto, ripristino con conferma del contenuto cambiato fuori
da AURA, versioni «cancellate» (singola o con l'atto), permessi uguali a quelli dell'atto. Una
versione nasce solo se il contenuto cambia (11/12/2026): gli scaricamenti uguali restano nel
registro attività; l'atto caricato in Controllo atti non è una versione.

Database SQLite temporaneo con i pacchetti standard e AURA e il campione di NocoBase.
    cd api/tests && python test_versioni_api.py
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, Modulo, Ruolo, User, VersioneDocumento  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402

PASSWORD = "Password-di-prova-1"
API = "/api/v1/versioni"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class VersioniApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.archivio = Path(cls.cartella.name) / "CONTRATTI"
        (cls.archivio / "25" / "L" / "25L07_DV_CaldaiaRiccione").mkdir(parents=True)
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.archivio)
        os.environ.pop("AURA_VERSIONI_DIR", None)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def schema():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={})
                db.add(ente)
                await db.flush()
                db.add_all([
                    EnteDominio(dominio="localhost", ente_id=ente.id),
                    User(ente_id=ente.id, username="admin", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD), ruoli=list(Ruolo.TUTTI)),
                    User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]),
                    User(ente_id=ente.id, username="altro", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]),
                ])  # fmt: skip
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto")))
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura")))
                await db.commit()
            await motore.dispose()

        asyncio.run(schema())
        asyncio.run(usa_ovunque(cls.url))
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
        )  # fmt: skip
        cls.app = create_app(settings)
        cls.copie = Path(cls.cartella.name) / "versioni"

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def _client(self, utente="tecnico"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:800])
        return r.get_json()

    def _sql(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore) as db:
                    return await funzione(db)
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _bozza(self, c):
        modello = next(m for m in self._ok(c.get("/api/v1/modelli")) if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")
        fase = next(f for f in self._ok(c.get("/api/v1/fasi")) if f["codice"] == "09")
        return self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "1",
                                                      "fase_id": fase["id"]}), 201)  # fmt: skip

    def _cambia(self, c, b, unita):
        valori = {**self._ok(c.get(f"/api/v1/bozze/{b['id']}"))["valori"], "unita_operativa": unita}
        self._ok(c.put(f"/api/v1/bozze/{b['id']}", json={"valori": valori}))

    def test_cronologia_della_bozza(self):
        c = self._client()
        b = self._bozza(c)
        base = f"{API}/bozza/{b['id']}"
        self.assertEqual(self._ok(c.get(base))["versioni"], [])
        # primo salvataggio nella cartella = versione 1; lo stesso contenuto di nuovo: nessuna versione
        r1 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        r2 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        self.assertNotEqual(r1["file"], r2["file"])
        # scaricamenti con lo stesso contenuto: solo nel registro attività (con l'impronta dei byte)
        doc = c.get(f"/api/v1/bozze/{b['id']}/documento?formato=odt")
        self.assertEqual(doc.status_code, 200)
        c.get(f"/api/v1/bozze/{b['id']}/documento?formato=odt")
        versioni = self._ok(c.get(base))["versioni"]
        self.assertEqual([v["numero"] for v in versioni], [1])
        v1 = versioni[0]
        self.assertEqual((v1["percorso"], v1["formati"]), (r1["file"], ["odt"]))
        self.assertEqual(v1["sha256"], hashlib.sha256(Path(r1["file"]).read_bytes()).hexdigest())
        self.assertEqual((v1["origine"], v1["formato"], v1["autore"]), ("utente", "odt", "tecnico"))
        self.assertTrue(v1["ripristinabile"] and v1["verificabile"] and not v1["cancellata"])
        self.assertTrue((self.copie / self._ente_dir() / v1["sha256"][:2] / v1["sha256"]).is_file())
        registro = self._sql(lambda db: db.scalars(select(AuditLog).where(
            AuditLog.entita == "bozza", AuditLog.entita_id == b["id"], AuditLog.azione == "DOCUMENTO")))  # fmt: skip
        self.assertEqual([r.dettaglio["sha256"] for r in registro.all()], [hashlib.sha256(doc.data).hexdigest()] * 2)

        # testo cambiato: lo scaricamento è la versione 2 (senza file nella cartella)...
        self._cambia(c, b, "Servizi tecnici")
        doc2 = c.get(f"/api/v1/bozze/{b['id']}/documento?formato=odt")
        v2 = self._ok(c.get(base))["versioni"][0]
        self.assertEqual((v2["numero"], v2["percorso"], v2["nota"]), (2, None, "scaricamento ODT"))
        self.assertEqual(v2["sha256"], hashlib.sha256(doc2.data).hexdigest())
        # ...che, salvata poi nella cartella con lo stesso contenuto, prende quel file
        r3 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        v2 = self._ok(c.get(base))["versioni"][0]
        self.assertEqual((v2["numero"], v2["percorso"]), (2, r3["file"]))

        # scaricamento della copia
        f = c.get(f"{base}/1/file")
        self.assertEqual(f.status_code, 200)
        self.assertEqual(f.data, Path(r1["file"]).read_bytes())
        self.assertIn("attachment", f.headers["Content-Disposition"])

        # verifica: identico, poi modificato fuori da AURA (nel registro attività)
        self.assertEqual(self._ok(c.get(f"{base}/1/verifica"))["esito"], "identico")
        Path(r1["file"]).write_bytes(b"cambiato fuori da AURA")
        esito = self._ok(c.get(f"{base}/1/verifica"))
        self.assertEqual((esito["esito"], esito["copia"]), ("modificato fuori da AURA", "identico"))
        registro = self._sql(lambda db: db.scalars(select(AuditLog).where(
            AuditLog.entita == "bozza", AuditLog.entita_id == b["id"], AuditLog.azione == "VERSIONE_VERIFICATA")))  # fmt: skip
        self.assertEqual(len(registro.all()), 1)

        # confronto con la precedente: il testo cambiato
        conf = self._ok(c.get(f"{base}/2/confronto"))
        self.assertEqual((conf["da"], conf["a"], conf["identici"]), (1, 2, False))
        self.assertIn("Servizi tecnici", " ".join(r.get("testo", "") for r in conf["righe"] if r["tipo"] == "aggiunta"))
        self._ok(c.get(f"{base}/1/confronto"), 409)  # nessuna precedente

        # ripristino: il contenuto trovato diventa la versione 3, il ripristino la 4
        nuova = self._ok(c.post(f"{base}/1/ripristina"), 201)
        self.assertEqual((nuova["numero"], nuova["origine"], nuova["nota"], nuova["nuova"]),
                         (4, "sistema", "ripristino della versione 1", True))  # fmt: skip
        self.assertEqual(hashlib.sha256(Path(r1["file"]).read_bytes()).hexdigest(), v1["sha256"])
        self.assertEqual(self._ok(c.get(f"{base}/1/verifica"))["esito"], "identico")
        v3 = next(v for v in self._ok(c.get(base))["versioni"] if v["numero"] == 3)
        self.assertEqual(v3["origine"], "importazione")
        self.assertEqual(self._ok(c.get(f"/api/v1/bozze/{b['id']}"))["ultimo_file"], r1["file"])
        # di nuovo: contenuto uguale all'ultima versione, nessuna versione nuova
        stessa = self._ok(c.post(f"{base}/1/ripristina"), 200)
        self.assertEqual((stessa["numero"], stessa["nuova"]), (4, False))

        # file mancante
        Path(r3["file"]).unlink()
        self.assertEqual(self._ok(c.get(f"{base}/2/verifica"))["esito"], "file mancante")

        # cancellazione di una versione: resta nell'elenco, non si scarica né si ripristina
        canc = self._ok(c.delete(f"{base}/2"))
        self.assertTrue(canc["cancellata"])
        self.assertIn(2, [v["numero"] for v in self._ok(c.get(base))["versioni"]])
        self._ok(c.get(f"{base}/2/file"), 409)
        self._ok(c.post(f"{base}/2/ripristina"), 409)
        self._ok(c.get(f"{base}/99/verifica"), 404)

        # permessi: chi non vede l'atto non vede le versioni
        altro = self._client("altro")
        self._ok(altro.get(base), 404)
        self._ok(altro.get(f"{base}/1/file"), 404)
        self._ok(altro.post(f"{base}/1/ripristina"), 404)
        self._ok(c.get(f"{API}/sconosciuto/x"), 404)
        self._ok(c.get(f"{API}/atto/x"), 404)  # l'atto caricato non ha versioni
        self._ok(c.get(f"{API}/verbale/x"), 403)  # tecnico: non è un controllore
        # l'amministratore vede tutti gli atti dell'ente
        self.assertEqual(len(self._ok(self._client("admin").get(base))["versioni"]), 4)

        # eliminazione dell'atto: le versioni restano, «cancellate»
        self._ok(c.delete(f"/api/v1/bozze/{b['id']}"), 204)
        rimaste = self._sql(lambda db: db.scalars(select(VersioneDocumento).where(VersioneDocumento.oggetto_id == b["id"])))
        rimaste = rimaste.all()
        self.assertEqual(len(rimaste), 4)
        self.assertTrue(all(v.cancellata_il is not None for v in rimaste))
        self._ok(c.get(base), 404)

    def test_atto_caricato_in_controllo_non_e_una_versione(self):
        admin = self._client("admin")
        r = admin.post("/api/v1/controllo/controlli", content_type="multipart/form-data",
                       data={"titolo": "Determina", "data_adozione": "2026-03-01", "file": (io.BytesIO(PDF), "determina.pdf")})  # fmt: skip
        atto = self._ok(r, 201)["atto"]
        self._ok(admin.get(f"{API}/atto/{atto['id']}"), 404)
        quante = self._sql(lambda db: db.scalars(select(VersioneDocumento).where(VersioneDocumento.oggetto_id == atto["id"])))
        self.assertEqual(quante.all(), [])

    def _ente_dir(self) -> str:
        from common.models import Ente as E

        return self._sql(lambda db: db.scalar(select(E.id).where(E.codice == "ausl")))


class VersioniDelVerbale(unittest.TestCase):
    """Verbale del controllo: versione 1 alla prima produzione; invariato (anche un altro giorno,
    con la data di generazione diversa) nessuna versione nuova; esito rivisto = versione 2."""

    @classmethod
    def setUpClass(cls):
        from datetime import date

        from main import create_app
        from test_verbale_api import AUTOMATICI, RIFERIMENTI

        from common.models import AttoControllato, SessioneControllo, StatoVerifica, TipologiaAtto, Verifica

        cls.cartella = tempfile.TemporaryDirectory()
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                db.add(TipologiaAtto(codice="DETERMINA", descrizione="Determinazione dirigenziale"))
                ente = Ente(codice="locale", nome="Prova", moduli_json=list(Modulo.TUTTI), dati_json={"ente": "Prova"})
                db.add(ente)
                await db.flush()
                user = User(ente_id=ente.id, username="locale", nome_completo="Utente locale", origine="LOCALE",
                            ruoli=list(Ruolo.TUTTI), password_hash=pw.calcola(PASSWORD))  # fmt: skip
                db.add_all([user, EnteDominio(dominio="localhost", ente_id=ente.id)])
                await db.flush()
                controllo = SessioneControllo(ente_id=ente.id, titolo="Controllo", creata_da=user.id)
                db.add(controllo)
                await db.flush()
                atto = AttoControllato(
                    ente_id=ente.id, sessione_id=controllo.id, numero_registro="123/2026", data_adozione=date(2026, 3, 2),
                    tipologia_atto="DETERMINA", oggetto="Affidamento", file_nome="atto.pdf",
                    file_mime="application/pdf", stato="ANALIZZATO",
                )  # fmt: skip
                db.add(atto)
                await db.flush()
                verifica = Verifica(
                    ente_id=ente.id, atto_controllato_id=atto.id, data_riferimento=atto.data_adozione,
                    stato=StatoVerifica.COMPLETATA, richiesta_da=user.id, modello_llm="prova",
                    esito_automatico=AUTOMATICI, esito_riferimenti=RIFERIMENTI,
                )  # fmt: skip
                db.add(verifica)
                await db.commit()
                cls.verifica_id = verifica.id
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(_env_file=None, secondo_fattore_amministratori=False,  # AURA S1
                            database_url=url, jwt_secret="x" * 40, cookie_secure=False,
                            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name)  # fmt: skip
        cls.c = create_app(settings).test_client()
        r = cls.c.post("/api/v1/auth/login", json={"username": "locale", "password": PASSWORD})
        assert r.status_code == 200, r.get_data(as_text=True)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _versioni(self):
        r = self.c.get(f"{API}/verbale/{self.verifica_id}")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        return r.get_json()["versioni"]

    def test_verbale(self):
        from datetime import datetime
        from unittest import mock

        verbale = f"/api/v1/verifiche/{self.verifica_id}/verbale?formato=odt"
        self.assertEqual(self.c.get(verbale).status_code, 200)
        self.assertEqual([v["numero"] for v in self._versioni()], [1])
        # invariato, anche il giorno dopo (la data di generazione nel verbale cambia)
        with mock.patch("routers.verifiche.datetime") as orologio:
            orologio.now.return_value = datetime(2030, 1, 2, 9, 0)
            domani = self.c.get(verbale)
        self.assertEqual(domani.status_code, 200)
        self.assertIn("02/01/2030", _testo_odt(domani.data))
        self.assertEqual([v["numero"] for v in self._versioni()], [1])
        # il controllore rivede un esito: versione 2
        r = self.c.put(f"/api/v1/verifiche/{self.verifica_id}/revisione", json={
            "esiti": [{"elemento_id": "e1", "titolo": "Oggetto dell'atto", "esito": "NON_CONFORME"}],
            "motivazione": "Oggetto non chiaro.", "conclusa": False})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])
        self.c.get(verbale)
        self.assertEqual([v["numero"] for v in self._versioni()], [2, 1])


def _testo_odt(contenuto: bytes) -> str:
    import zipfile

    with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
        return z.read("content.xml").decode()


if __name__ == "__main__":
    unittest.main()
