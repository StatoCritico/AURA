"""Documento di strategia antincendio via HTTP (23/12/2026) sul campione dei dati in SQLite: edizione dai capitoli
predefiniti e da un'altra, anteprima, controlli, Word (con e senza servizio documenti), firma con istantanea, riapertura,
permessi. Dati inventati.

    cd api/tests && python test_prevenzione_documento_api.py
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.documenti import DocumentiClient, DocumentiError  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"
E = "/api/v1/prevenzione-incendi/strategia/edizioni"


class DocumentoApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)

        async def permessi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("prevenzione_incendi",))
            await motore.dispose()

        asyncio.run(permessi())
        cls.app = create_app(Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def setUp(self):
        self.c = self.app.test_client()
        self._chiama("post", "/api/v1/auth/login", json={"username": "tecnico", "password": PASSWORD})

    def _chiama(self, metodo: str, percorso: str, stato: int = 200, da_admin: bool = False, **k):
        with mock.patch("common.models.User.ha_ruolo", lambda *_: True) if da_admin else contextlib.nullcontext():
            r = getattr(self.c, metodo)(percorso, base_url=ENTE, **k)
        self.assertEqual(r.status_code, stato, r.data[:600])
        return r.get_json(silent=True) if r.is_json else r

    def _righe(self, sql: str):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def _word(self, id_: int, converti) -> str:
        with mock.patch.object(DocumentiClient, "converti", converti):
            r = self._chiama("get", f"{E}/{id_}/word")
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            return z.read("word/document.xml").decode()

    def test_ciclo_completo(self):
        voc = self._chiama("get", "/api/v1/prevenzione-incendi/strategia/vocabolario")
        self.assertIn("anno_successivo", [v["nome"] for v in voc["segnaposto"]])
        self.assertIn("territorio", [v["nome"] for v in voc["tabelle"]])

        e = self._chiama("post", E, 201, json={"anno": 2026})
        self.assertEqual((e["anno"], e["stato"], e["congelata"]), (2026, "Bozza", False))
        self._chiama("post", E, 409, json={"anno": 2026})
        testi = self._chiama("get", f"{P}/pi_testi", query_string={"f.edizione_id": e["id"]})["righe"]
        self.assertGreater(len(testi), 15)
        sede = self._chiama("get", f"{P}/sedi")["righe"][0]
        nuova = self._chiama("post", f"{P}/pi_strutture", 201, json={
            "sede_id": sede["id"], "denominazione": "Ospedale Nord", "tipologia": "Oltre 25 posti letto", "stato": "Allineata",
            "step_raggiunto": 2, "superficie_mq": 42000, "descrizione": "Stato {{pippo}} al {{anno}}."})  # fmt: skip
        self._chiama("post", f"{P}/pi_gruppo", 201, json={"nome": "Ing. Maria Rossi", "ruolo": "RTA", "utente": "tecnico"}, da_admin=True)
        self._chiama("post", f"{P}/pi_gruppo", 403, json={"nome": "Ing. Anna Bianchi", "ruolo": "RTA"})  # chi firma lo dice l'amministratore

        # anteprima dal vivo e controlli
        a = self._chiama("get", f"{E}/{e['id']}/anteprima")
        self.assertIn("Stato {{pippo}} al 2026.", [b.get("testo") for b in a["blocchi"]])
        self.assertEqual(a["blocchi"][-1]["nome"], "Ing. Maria Rossi")
        c = self._chiama("get", f"{E}/{e['id']}/controlli")
        ignoto = next(x for x in c["controlli"] if x["codice"] == "segnaposto_ignoto")
        self.assertEqual((ignoto["gravita"], ignoto["tabella"], ignoto["id"]), ("errore", "pi_strutture", nuova["id"]))
        self.assertGreater(c["errori"], 1)  # anche le parti da completare

        # Word: senza servizio documenti si scarica lo stesso, con i numeri di pagina lasciati a Word
        async def fermo(*_):
            raise DocumentiError("spento")

        self.assertIn("Ospedale Nord", self._word(e["id"], fermo))

        async def rotto(*_):
            return b"non un pdf"

        self.assertIn("Ospedale Nord", self._word(e["id"], rotto))

        # firma: con errori serve la conferma; poi tutto esce dall'istantanea
        r = self._chiama("post", f"{E}/{e['id']}/firma", 409, json={})
        self.assertEqual(r["detail"]["errori"], c["errori"])
        self._chiama("post", f"{E}/{e['id']}/firma", 422, json={"nonostante_errori": True, "data": "2999-01-01"})
        f = self._chiama("post", f"{E}/{e['id']}/firma", json={"nonostante_errori": True, "data": "2026-12-22"})
        self.assertEqual((f["stato"], f["data_firma"], f["congelata"]), ("Firmata", "2026-12-22", True))
        self._chiama("post", f"{E}/{e['id']}/firma", 409, json={"nonostante_errori": True})
        self._chiama("put", f"{P}/pi_strutture/{nuova['id']}", json={"denominazione": "Ospedale Sud"})
        a2 = self._chiama("get", f"{E}/{e['id']}/anteprima")
        self.assertEqual(a2["blocchi"][:-1], a["blocchi"][:-1])
        self.assertEqual(a2["blocchi"][-1]["data"], "22/12/2026")
        self.assertIn("Ospedale Nord", self._word(e["id"], fermo))
        self.assertEqual(self._chiama("get", f"{E}/{e['id']}/controlli")["controlli"], [])

        # edizione dell'anno dopo con gli stessi testi
        e2 = self._chiama("post", E, 201, json={"da": e["id"]})
        self.assertEqual(e2["anno"], 2027)
        copiati = self._chiama("get", f"{P}/pi_testi", query_string={"f.edizione_id": e2["id"]})["righe"]
        self.assertEqual([(t["codice"], t["testo"]) for t in copiati], [(t["codice"], t["testo"]) for t in testi])
        self.assertEqual([x["anno"] for x in self._chiama("get", E)["edizioni"]], [2027, 2026])

        self.assertEqual((e2["revisione"], e2["data_revisione"]), ("01", None))

        # solo il RTA in carica firma e riapre
        rta = self._chiama("get", f"{P}/pi_gruppo")["righe"][0]["id"]
        # l'utente si sceglie da una tendina, per cognome: senza scrivere arrivano tutti, un testo che non è un utente non si salva
        colonne = {c["campo"]: c.get("elenco") for c in self._chiama("get", f"{P}/tabelle")["pi_gruppo"]["colonne"]}
        self.assertEqual((colonne["utente"], colonne["nome"], colonne["unita"]), ("utenti", "persone", None))
        r = self._chiama("get", f"{P}/pi_gruppo/suggerimenti/utente")
        self.assertIn("tecnico", r["voci"])
        self.assertEqual(set(r["etichette"]), set(r["voci"]))
        self._chiama("put", f"{P}/pi_gruppo/{rta}", 422, json={"utente": "ros"}, da_admin=True)
        self._chiama("put", f"{P}/pi_gruppo/{rta}", json={"utente": None}, da_admin=True)
        self.assertFalse(self._chiama("get", E)["puo_firmare"])
        self._chiama("post", f"{E}/{e['id']}/riapri", 403)
        self._chiama("post", f"{E}/{e2['id']}/firma", 403, json={"nonostante_errori": True})
        self._chiama("put", f"{P}/pi_gruppo/{rta}", json={"utente": " Tecnico"}, da_admin=True)
        self.assertTrue(self._chiama("get", E)["puo_firmare"])

        # riapertura: si torna ai dati di adesso, con la traccia nel registro
        self._chiama("post", f"{E}/{e2['id']}/riapri", 409)
        b = self._chiama("post", f"{E}/{e['id']}/riapri")
        self.assertEqual((b["stato"], b["data_firma"], b["congelata"]), ("Bozza", None, False))
        self.assertIn("**Ospedale Sud**", [x.get("testo") for x in self._chiama("get", f"{E}/{e['id']}/anteprima")["blocchi"]])
        self.assertEqual([r[0] for r in self._righe("SELECT azione FROM audit_log WHERE entita = 'pi_edizione' ORDER BY id")], ["FIRMATA", "RIAPERTA"])
        self.assertEqual(self._righe(f"SELECT COUNT(*) FROM pi_edizioni WHERE id = {e['id']} AND istantanea IS NULL")[0][0], 1)
        self._chiama("get", f"{E}/99999/anteprima", 404)

    def test_permessi(self):
        self.assertEqual(self.app.test_client().get(E, base_url=ENTE).status_code, 401)
        from common import gruppi as G

        async def mostra(*_):
            return G.MOSTRA

        with mock.patch.object(G, "permesso_utente", mostra):
            self._chiama("get", E)
            self._chiama("get", f"{E}/1/word", 403)
            for percorso in (E, f"{E}/1/firma", f"{E}/1/riapri"):
                self._chiama("post", percorso, 403, json={})


if __name__ == "__main__":
    unittest.main()
