"""AURA - Atti via HTTP: fasi (elenco provvisorio, CRUD dell'amministratore, sola lettura per
gli altri), contratti e codici letti dalle tabelle dell'area Contratti, codice vigente,
"I miei atti" con filtro per contratto, atto libero con cartella scelta, salvataggio del
documento in <cartella del contratto>/<sottocartella della fase>.

Database SQLite temporaneo con il pacchetto standard e il pacchetto AURA importati; contratti
e codici_appalti sono quelli dell'area Contratti (common/contratti/modelli.py).
    cd api/tests && python test_atti_aura_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import atti_aura as aa  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402
from common.contratti.modelli import CodiceAppalti, Contratto, TipoContratto  # noqa: E402

PASSWORD = "Password-di-prova-1"


class AttiAuraApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.archivio = Path(cls.cartella.name) / "CONTRATTI"
        (cls.archivio / "AFFIDAMENTI_DIRETTI" / "2026-001 Tetto").mkdir(parents=True)
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.archivio)
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def schema():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={})
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add_all([
                    EnteDominio(dominio="localhost", ente_id=ente.id),
                    User(ente_id=ente.id, username="admin", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD), ruoli=list(Ruolo.TUTTI)),
                    User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]),
                ])  # fmt: skip
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto")))
                await importa(db, ente.id, leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura")))
                db.add_all([
                    TipoContratto(id=1, codice="AFF_DIRETTO", nome="Affidamento diretto", macro="affidamento", ordine=1),
                    TipoContratto(id=2, codice="AQ", nome="Accordo quadro", macro="accordo_quadro", ordine=2),
                    CodiceAppalti(id=50, ccnn="CC01", denominazione="D.Lgs. 50/2016",
                                  vigenza_inizio=date(2016, 4, 19), vigenza_fine=date(2023, 6, 30)),
                    CodiceAppalti(id=36, ccnn="CC05", denominazione="D.Lgs. 36/2023", vigenza_inizio=date(2023, 7, 1)),
                ])
                await db.flush()
                db.add_all([
                    Contratto(id="c1", ente_id=ente.id, tipo_id=1, numero="2026-001", oggetto="Rifacimento copertura padiglione A",
                              cig="B123456789", cartella="2026-001 Tetto", data_stipula=date(2026, 3, 1)),
                    Contratto(id="c2", ente_id=ente.id, tipo_id=2, numero="2026-002", oggetto="Manutenzione impianti",
                              data_stipula=date(2026, 4, 1)),
                ])
                altro = Ente(codice="altro", nome="Altro", moduli_json=[], dati_json={})
                db.add(altro)
                await db.flush()
                db.add(Contratto(id="cx", ente_id=altro.id, tipo_id=2, numero="9999", oggetto="Di un altro ente", cartella="x"))
                await db.commit()
            await motore.dispose()

        asyncio.run(schema())
        settings = Settings(
            _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def _client(self, utente="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, codice=200):
        self.assertEqual(r.status_code, codice, r.get_data(as_text=True)[:800])
        return r.get_json()

    def _modello(self, c, codice="AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI"):
        return next(m for m in self._ok(c.get("/api/v1/modelli")) if m["codice"] == codice)

    def _fase(self, c, codice):
        return next(f for f in self._ok(c.get("/api/v1/fasi")) if f["codice"] == codice)

    # --- fasi ---

    def test_fasi_provvisorie_e_permessi(self):
        tecnico = self._client("tecnico")
        fasi = self._ok(tecnico.get("/api/v1/fasi"))
        self.assertEqual([f["codice"] for f in fasi][:3], ["01", "02", "03"])
        self.assertTrue(all(f["provvisoria"] for f in fasi if f["codice"] in ("01", "99")))
        self.assertEqual(fasi[0]["nome_sottocartella"], "01 Programmazione")
        # sola lettura per chi non è amministratore
        self.assertEqual(tecnico.post("/api/v1/fasi", json={"codice": "50", "nome": "X"}).status_code, 403)
        self.assertEqual(tecnico.put(f"/api/v1/fasi/{fasi[0]['id']}", json={"codice": "01", "nome": "X"}).status_code, 403)

    def test_fasi_crud_admin(self):
        c = self._client()
        nuova = self._ok(c.post("/api/v1/fasi", json={"codice": "7", "nome": "Prova"}), 409)  # 07 esiste
        self.assertIn("07", nuova["detail"])
        nuova = self._ok(c.post("/api/v1/fasi", json={"codice": "55", "nome": "Prova"}), 201)
        self.assertEqual(nuova["nome_sottocartella"], "55 Prova")
        self.assertFalse(nuova["provvisoria"])
        self._ok(c.post("/api/v1/fasi", json={"codice": "00", "nome": "No"}), 422)
        self._ok(c.post("/api/v1/fasi", json={"codice": "56", "nome": "No", "nome_sottocartella": "a/b"}), 422)
        mod = self._ok(c.put(f"/api/v1/fasi/{nuova['id']}", json={"codice": "55", "nome": "Prova 2",
                                                                    "nome_sottocartella": "55 - Prova", "attiva": False}))  # fmt: skip
        self.assertEqual(mod["nome_sottocartella"], "55 - Prova")
        self.assertNotIn("55", [f["codice"] for f in self._ok(c.get("/api/v1/fasi"))])
        self.assertIn("55", [f["codice"] for f in self._ok(c.get("/api/v1/fasi?tutte=true"))])
        self._ok(c.delete(f"/api/v1/fasi/{nuova['id']}"), 204)

    # --- contratti e codici ---

    def test_contratti_e_codici(self):
        c = self._client("tecnico")
        r = self._ok(c.get("/api/v1/atti/contratti"))
        self.assertTrue(r["disponibili"])
        self.assertEqual({x["id"] for x in r["contratti"]}, {"c1", "c2"})  # non quelli di altri enti
        self.assertEqual(self._ok(c.get("/api/v1/atti/contratti?q=copertura"))["contratti"][0]["id"], "c1")
        codici = self._ok(c.get("/api/v1/atti/codici"))
        self.assertTrue(codici["da_tabella"])
        self.assertEqual(codici["vigente_id"], "36")
        self.assertEqual(self._ok(c.get("/api/v1/atti/codici?data=2020-05-01"))["vigente_id"], "50")

    def test_percorsi_e_destinazione(self):
        c = self._client("tecnico")
        percorsi = {p["chiave"]: p for p in self._ok(c.get("/api/v1/atti/percorsi"))}
        self.assertTrue(percorsi["affidamenti_diretti"]["esiste"])
        fase = self._fase(c, "05")
        d = self._ok(c.get(f"/api/v1/atti/destinazione?contratto_id=c1&fase_id={fase['id']}"))
        self.assertEqual(d["percorso"], str(self.archivio / "AFFIDAMENTI_DIRETTI" / "2026-001 Tetto" / "05 Affidamento"))
        d = self._ok(c.get("/api/v1/atti/destinazione?contratto_id=c2"))
        self.assertIsNone(d["percorso"])
        self.assertIn("cartella", d["motivo"])
        self._ok(c.get("/api/v1/atti/destinazione?chiave=gare&sottocartella=../../etc"), 422)

    # --- I miei atti ---

    def test_atto_per_contratto_e_salvataggio(self):
        c = self._client("tecnico")
        modello = self._modello(c)
        self.assertIn("05", modello["classificazione"]["fasi"])
        fase = self._fase(c, "05")
        b = self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "c1",
                                                   "fase_id": fase["id"]}), 201)  # fmt: skip
        self.assertEqual(b["contratto_id"], "c1")
        self.assertEqual(b["codice_id"], "36")  # vigente oggi
        self.assertEqual(b["codice"], "D.Lgs. 36/2023")
        self.assertEqual(b["fase"]["codice"], "05")
        self.assertTrue(b["percorso_salvataggio"].endswith("05 Affidamento"))
        self.assertEqual(b["valori"].get("cig"), "B123456789")  # dal contratto
        self.assertEqual(b["valori"].get("codice_contratti"), "D.Lgs. 36/2023")  # campo_codice
        # filtro per contratto
        self.assertIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=c1"))])
        self.assertNotIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=libero"))])
        # salvataggio nella cartella, senza sovrascrivere
        r1 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        r2 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        self.assertTrue(Path(r1["file"]).is_file())
        self.assertNotEqual(r1["file"], r2["file"])
        self.assertEqual(Path(r1["file"]).parent, self.archivio / "AFFIDAMENTI_DIRETTI" / "2026-001 Tetto" / "05 Affidamento")
        self.assertEqual(self._ok(c.get(f"/api/v1/bozze/{b['id']}"))["ultimo_file"], r2["file"])

    def test_atto_libero_e_codice_alla_data(self):
        c = self._client("tecnico")
        modello = self._modello(c, "AURA_NOMINA_RUP")
        b = self._ok(c.post("/api/v1/bozze", json={
            "modello_id": modello["id"], "data_atto": "2022-01-10",
            "cartella": {"chiave": "gare", "sottocartella": "Varie/Nomine"}}), 201)  # fmt: skip
        self.assertIsNone(b["contratto_id"])
        self.assertEqual(b["codice_id"], "50")  # vigente alla data dell'atto
        self.assertEqual(b["percorso_salvataggio"], str(self.archivio / "GARE" / "Varie" / "Nomine"))
        self.assertIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=libero"))])
        # cambio di collocazione: contratto e fase
        fase = self._fase(c, "02")
        b2 = self._ok(c.put(f"/api/v1/bozze/{b['id']}/collocazione",
                            json={"contratto_id": "c1", "fase_id": fase["id"], "codice_id": "36"}))  # fmt: skip
        self.assertTrue(b2["percorso_salvataggio"].endswith("2026-001 Tetto/02 Nomine"))
        # atto libero senza cartella: si crea, ma non si salva
        b3 = self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"]}), 201)
        self.assertIsNone(b3["percorso_salvataggio"])
        self._ok(c.post(f"/api/v1/bozze/{b3['id']}/archivia", json={}), 409)
        # cartella fuori dall'archivio o percorso inesistente
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"],
                                               "cartella": {"chiave": "gare", "sottocartella": "../x"}}), 422)  # fmt: skip
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"],
                                               "cartella": {"chiave": "inesistente"}}), 422)  # fmt: skip
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "cx"}), 422)


class FunzioniAtti(unittest.TestCase):
    def test_nome_file(self):
        self.assertEqual(aa.nome_file('Lavori: "tetto" / A?', date(2026, 11, 28), "odt"),
                         "2026-11-28 Lavori tetto - A.odt")  # fmt: skip
        self.assertEqual(aa.nome_file("", date(2026, 1, 2), "pdf"), "2026-01-02 atto.pdf")

    def test_sottocartella_sicura(self):
        self.assertEqual(aa.sottocartella_sicura(" a/ b \\c/"), Path("a/b/c"))
        for cattiva in ("../x", "a/../b", "c:", "a/b."):
            with self.assertRaises(aa.CartellaNonValida):
                aa.sottocartella_sicura(cattiva)

    def test_codice_vigente_predefiniti(self):
        elenco = [aa._codice_out(c) for c in aa.CODICI_PREDEFINITI]
        self.assertEqual(aa.codice_vigente(elenco, date(2026, 11, 28))["nome"], "D.Lgs. 36/2023")
        self.assertEqual(aa.codice_vigente(elenco, date(2023, 6, 30))["nome"], "D.Lgs. 50/2016")
        self.assertEqual(aa.codice_vigente(elenco, date(2010, 1, 1))["nome"], "D.Lgs. 163/2006")

    def test_fasi_sql_allineate(self):
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0060_fasi.sql").read_text(encoding="utf-8")
        for codice, nome, descrizione in aa.FASI_PROVVISORIE:
            self.assertIn(f"'{nome}'", sql)
            self.assertIn(descrizione.replace("'", "\\'"), sql)

    def test_salva_documento_non_sovrascrive(self):
        with tempfile.TemporaryDirectory() as d:
            a = aa.salva_documento(Path(d) / "x", "a.odt", b"1")
            b = aa.salva_documento(Path(d) / "x", "a.odt", b"2")
            self.assertEqual((a.name, b.name), ("a.odt", "a (2).odt"))
            self.assertEqual(b.read_bytes(), b"2")
            self.assertEqual(sorted(p.name for p in (Path(d) / "x").iterdir()), ["a (2).odt", "a.odt"])


if __name__ == "__main__":
    unittest.main()
