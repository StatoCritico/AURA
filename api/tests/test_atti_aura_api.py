"""AURA - Atti via HTTP: fasi (cartelle v03, CRUD dell'amministratore, sola lettura per gli
altri), contratti della tabella reale di NocoBase e codici degli appalti (tabella unica di NocoBase), codice
vigente o assegnato al contratto alla nascita, "I miei atti" con filtro per contratto, atto
libero con cartella scelta, salvataggio del documento in
<radice CONTRATTI>/<percorso_cartella del contratto>/<NN_Fase>.

Database SQLite temporaneo con il pacchetto standard e il pacchetto AURA importati e il campione
delle tabelle di NocoBase (common/nocobase/prova.py).
    cd api/tests && python test_atti_aura_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "common" / "tests")]

import foglio_finto  # noqa: E402
import openpyxl  # noqa: E402
import yaml  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common import atti_aura as aa  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.pacchetti import da_cartella, importa, leggi_pacchetto  # noqa: E402
from common.nocobase.modelli import CodiceAppalti  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"


class AttiAuraApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.archivio = Path(cls.cartella.name) / "CONTRATTI"
        cls.cartella_25l07 = cls.archivio / "25" / "L" / "25L07_DV_CaldaiaRiccione"
        cls.cartella_25l07.mkdir(parents=True)
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.archivio)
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
                await importa(db, ente.id, leggi_pacchetto({  # modello Excel di prova (common/foglio.py)
                    "pacchetto.yaml": "nome: Fogli\nversione: '1'\ntipologie:\n- {codice: CERTIFICATO, descrizione: Certificato}\n",
                    "modelli/prova.yaml": yaml.safe_dump(foglio_finto.modello(), allow_unicode=True)}))
                db.add_all([
                    CodiceAppalti(id=50, ccnn="D50", denominazione="D.Lgs. 50/2016",
                                  vigenza_inizio=date(2016, 4, 19), vigenza_fine=date(2023, 6, 30)),
                    CodiceAppalti(id=36, ccnn="D36", denominazione="D.Lgs. 36/2023", vigenza_inizio=date(2023, 7, 1)),
                ])
                await db.flush()
                # 23I34: codice degli appalti assegnato alla nascita (contratti.codice_appalti_id di NocoBase)
                await db.execute(text("UPDATE contratti SET codice_appalti_id = 50 WHERE id = 4"))
                # ordini di lavoro (19/12/2026): uno dell'affidamento 25L07, uno del contratto applicativo 25S11
                from common.contratti.modelli import OrdineLavoro

                odl = OrdineLavoro(ente_id=ente.id, contratto_id=1, numero=2, oggetto="Bruciatore", importo=Decimal("12000"),
                                   cup="J99J26000000001", data_avvio=date(2026, 2, 1))  # fmt: skip
                odl_ca = OrdineLavoro(ente_id=ente.id, contratto_id=3, numero=1, oggetto="Sfalcio")
                db.add_all([odl, odl_ca])
                await db.flush()
                cls.odl_id, cls.odl_ca_id = odl.id, odl_ca.id
                db.add(Ente(codice="altro", nome="Altro", moduli_json=[], dati_json={}))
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

    def test_fasi_v06_e_permessi(self):
        tecnico = self._client("tecnico")
        fasi = self._ok(tecnico.get("/api/v1/fasi"))
        self.assertEqual([f["codice"] for f in fasi][:3], ["00", "01", "02"])
        self.assertEqual(len(fasi), 52)
        self.assertFalse(any(f["provvisoria"] for f in fasi))
        self.assertEqual(fasi[0]["nome_sottocartella"], "00_Corrisp")
        self.assertEqual(self._fase(tecnico, "23")["nome_sottocartella"], "23_Aggiudicazione")
        busta = self._fase(tecnico, "12")
        self.assertEqual((busta["nome"], busta["nome_sottocartella"]), ("Busta Amm", "12_Busta_Amm"))
        self.assertNotIn("parole_chiave", busta)  # dal 18/12/2026 le parole chiave non si usano più
        self.assertEqual(self._fase(tecnico, "47")["bitrix_lavori"], "Consegna lavori")
        self.assertEqual(self._fase(tecnico, "99")["nome_sottocartella"], "99_Archivio")
        # sola lettura per chi non è amministratore
        self.assertEqual(tecnico.post("/api/v1/fasi", json={"codice": "50", "nome": "X"}).status_code, 403)
        self.assertEqual(tecnico.put(f"/api/v1/fasi/{fasi[0]['id']}", json={"codice": "01", "nome": "X"}).status_code, 403)

    def test_fasi_crud_admin(self):
        c = self._client()
        nuova = self._ok(c.post("/api/v1/fasi", json={"codice": "8", "nome": "Prova"}), 409)  # 08 esiste
        self.assertIn("08", nuova["detail"])
        nuova = self._ok(c.post("/api/v1/fasi", json={"codice": "55", "nome": "Prova nuova"}), 201)  # 55 libero
        self.assertEqual(nuova["nome_sottocartella"], "55_Prova_nuova")  # trattino basso nei nomi composti
        self.assertEqual(nuova["gruppo"], "esecuzione")
        self.assertFalse(nuova["provvisoria"])
        self._ok(c.post("/api/v1/fasi", json={"codice": "100", "nome": "No"}), 422)
        self._ok(c.post("/api/v1/fasi", json={"codice": "58", "nome": "No", "nome_sottocartella": "a/b"}), 422)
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
        self.assertEqual({x["id"] for x in r["contratti"]}, {"1", "2", "3", "4", "5", "6"})
        uno = next(x for x in r["contratti"] if x["id"] == "1")
        self.assertEqual((uno["numero"], uno["tipo"], uno["cartella"]), ("25L07", "affidamento", "25/L/25L07_DV_CaldaiaRiccione"))
        self.assertEqual(next(x for x in r["contratti"] if x["id"] == "4")["codice_id"], "50")
        self.assertEqual(next(x for x in r["contratti"] if x["id"] == "5")["cartella"], "26/L/26L19_XX_Antincendio")
        self.assertEqual({x["id"] for x in self._ok(c.get("/api/v1/atti/contratti?q=caldaia"))["contratti"]}, {"1", "4"})
        codici = self._ok(c.get("/api/v1/atti/codici"))
        self.assertTrue(codici["da_tabella"])
        self.assertEqual(codici["vigente_id"], "36")
        self.assertEqual(self._ok(c.get("/api/v1/atti/codici?data=2020-05-01"))["vigente_id"], "50")

    def test_percorsi_e_destinazione(self):
        c = self._client("tecnico")
        percorsi = {p["chiave"]: p for p in self._ok(c.get("/api/v1/atti/percorsi"))}
        self.assertEqual(percorsi["contratti"]["percorso"], str(self.archivio))
        self.assertTrue(percorsi["contratti"]["esiste"])
        fase = self._fase(c, "23")
        d = self._ok(c.get(f"/api/v1/atti/destinazione?contratto_id=1&fase_id={fase['id']}"))
        self.assertEqual(d["percorso"], str(self.cartella_25l07 / "23_Aggiudicazione"))
        d = self._ok(c.get(f"/api/v1/atti/destinazione?contratto_id=5&fase_id={fase['id']}"))  # cartella ricavata
        self.assertEqual(d["percorso"], str(self.archivio / "26" / "L" / "26L19_XX_Antincendio" / "23_Aggiudicazione"))
        d = self._ok(c.get("/api/v1/atti/destinazione?contratto_id=1"))
        self.assertIsNone(d["percorso"])
        self.assertIn("fase", d["motivo"])
        self._ok(c.get("/api/v1/atti/destinazione?chiave=energia&sottocartella=../../etc"), 422)

    # --- I miei atti ---

    def test_atto_per_contratto_e_salvataggio(self):
        c = self._client("tecnico")
        modello = self._modello(c)
        self.assertIn("23", modello["classificazione"]["fasi"])
        self.assertEqual(modello["classificazione"]["tipi_contratto"], ["affidamento"])
        fase = self._fase(c, "23")
        b = self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "1",
                                                   "fase_id": fase["id"]}), 201)  # fmt: skip
        self.assertEqual(b["contratto_id"], "1")
        self.assertEqual(b["codice_id"], "36")  # vigente oggi (il contratto non ha un CCNN in AURA)
        self.assertEqual(b["codice"], "D.Lgs. 36/2023")
        self.assertEqual(b["fase"]["codice"], "23")
        self.assertTrue(b["percorso_salvataggio"].endswith("25L07_DV_CaldaiaRiccione/23_Aggiudicazione"))
        self.assertEqual(b["valori"].get("cig"), "B123456789")  # dal contratto
        self.assertEqual(b["valori"].get("codice_contratti"), "D.Lgs. 36/2023")  # campo_codice
        # filtro per contratto
        self.assertIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=1"))])
        self.assertNotIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=libero"))])
        # salvataggio nella cartella, senza sovrascrivere
        r1 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        r2 = self._ok(c.post(f"/api/v1/bozze/{b['id']}/archivia", json={"formato": "odt"}))
        self.assertTrue(Path(r1["file"]).is_file())
        self.assertNotEqual(r1["file"], r2["file"])
        self.assertEqual(Path(r1["file"]).parent, self.cartella_25l07 / "23_Aggiudicazione")
        self.assertEqual(self._ok(c.get(f"/api/v1/bozze/{b['id']}"))["ultimo_file"], r2["file"])
        # contratto con il CCNN assegnato alla nascita: vale quello, non il vigente oggi
        b4 = self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "4",
                                                    "fase_id": fase["id"]}), 201)  # fmt: skip
        self.assertEqual((b4["codice_id"], b4["codice"]), ("50", "D.Lgs. 50/2016"))

    def test_atti_contabili_per_odl(self):
        """19/12/2026: fuori dai contratti applicativi l'atto contabile si collega all'OdL: sottocartella
        «OdL NN» in 49_Contab, segnaposto dell'OdL, numerazione di SAL e certificati per OdL."""
        c = self._client("tecnico")
        sal = self._modello(c, "AURA_LIQUIDAZIONE_SAL")
        fase = self._fase(c, "49")
        # gli OdL tra cui scegliere in «Nuovo atto»: nell'affidamento sì, nel contratto applicativo no
        scelta = self._ok(c.get("/api/v1/atti/ordini?contratto_id=1"))
        self.assertEqual((scelta["contabilita_per_odl"], [o["nome"] for o in scelta["ordini"]]), (True, ["25L07 OdL 02"]))
        self.assertEqual(self._ok(c.get("/api/v1/atti/ordini?contratto_id=3")), {"contabilita_per_odl": False, "ordini": []})
        b = self._ok(c.post("/api/v1/bozze", json={"modello_id": sal["id"], "contratto_id": "1", "ordine_id": self.odl_id,
                                                   "fase_id": fase["id"]}), 201)  # fmt: skip
        self.assertTrue(b["percorso_salvataggio"].endswith("25L07_DV_CaldaiaRiccione/49_Contab/OdL 02"))
        self.assertEqual((b["ordine_id"], b["ordine"]), (self.odl_id, "25L07 OdL 02"))
        self.assertEqual((b["valori"]["numero_sal"], b["valori"]["numero_certificato"]), ("1", "1"))
        self.assertEqual(b["valori"]["cup"], "J99J26000000001")  # il CUP dell'OdL
        # il secondo SAL dello stesso OdL prende il 2; un SAL del contratto senza OdL riparte da 1
        self._ok(c.put(f"/api/v1/bozze/{b['id']}", json={"valori": {**b["valori"], "numero_sal": "1", "numero_certificato": "1"}}))
        b2 = self._ok(c.post("/api/v1/bozze", json={"modello_id": sal["id"], "contratto_id": "1", "ordine_id": self.odl_id,
                                                    "fase_id": fase["id"]}), 201)  # fmt: skip
        self.assertEqual(b2["valori"]["numero_sal"], "2")
        b3 = self._ok(c.post("/api/v1/bozze", json={"modello_id": sal["id"], "contratto_id": "1", "fase_id": fase["id"]}), 201)
        self.assertEqual(b3["valori"]["numero_sal"], "1")
        self.assertTrue(b3["percorso_salvataggio"].endswith("/49_Contab"))
        # anteprima della destinazione con l'OdL; in un'altra fase niente sottocartella
        d = self._ok(c.get(f"/api/v1/atti/destinazione?contratto_id=1&fase_id={fase['id']}&ordine_id={self.odl_id}"))
        self.assertTrue(d["percorso"].endswith("49_Contab/OdL 02"))
        f23 = self._fase(c, "23")
        d = self._ok(c.get(f"/api/v1/atti/destinazione?contratto_id=1&fase_id={f23['id']}&ordine_id={self.odl_id}"))
        self.assertTrue(d["percorso"].endswith("/23_Aggiudicazione"))
        # OdL di un altro contratto, o di un contratto applicativo: no
        self._ok(c.post("/api/v1/bozze", json={"modello_id": sal["id"], "contratto_id": "4", "ordine_id": self.odl_id,
                                               "fase_id": fase["id"]}), 422)  # fmt: skip
        self._ok(c.post("/api/v1/bozze", json={"modello_id": sal["id"], "contratto_id": "3", "ordine_id": self.odl_ca_id,
                                               "fase_id": fase["id"]}), 422)  # fmt: skip
        # l'elenco degli atti porta il nome dell'OdL
        elenco = {x["id"]: x for x in self._ok(c.get("/api/v1/bozze?contratto_id=1"))}
        self.assertEqual(elenco[b["id"]]["ordine"], "25L07 OdL 02")
        self.assertIsNone(elenco[b3["id"]]["ordine"])

    def test_modello_excel(self):
        """22/12/2026: un modello con il foglio si scarica e si salva in xlsx, ods e PDF, non in ODT/DOCX."""
        from common.documenti import DocumentiClient, DocumentiError

        c = self._client("tecnico")
        b = self._ok(c.post("/api/v1/bozze", json={"modello_id": self._modello(c, foglio_finto.CODICE)["id"],
                                                   "contratto_id": "1", "fase_id": self._fase(c, "49")["id"]}), 201)  # fmt: skip
        self.assertTrue(b["modello"]["foglio"])
        self.assertTrue(b["valori"]["oggetto_contratto"])  # dal contratto
        self._ok(c.put(f"/api/v1/bozze/{b['id']}", json={
            "risposte": {"ha_ribasso": True}, "valori": {**b["valori"], "totale": "1000", "ribasso": "21,2"}}))  # fmt: skip
        url, chiamate = f"/api/v1/bozze/{b['id']}", []

        async def converti(_, contenuto, nome, formato):
            chiamate.append((nome, formato))
            return contenuto if formato == "xlsx" else formato.encode()

        with mock.patch.object(DocumentiClient, "converti", converti):
            r = c.get(f"{url}/documento?formato=xlsx")
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertIn("spreadsheetml", r.mimetype)
            self.assertEqual(openpyxl.load_workbook(io.BytesIO(r.data))["Conto"]["B3"].value, 0.212)
            for formato, tipo in (("ods", "opendocument.spreadsheet"), ("pdf", "pdf"), ("pdfa", "pdf")):
                r = c.get(f"{url}/documento?formato={formato}")
                self.assertEqual((r.status_code, r.data), (200, formato.encode()))
                self.assertIn(tipo, r.mimetype)
            self.assertEqual(set(chiamate), {("atto.xlsx", f) for f in ("xlsx", "ods", "pdf", "pdfa")})
            for no in ("formato=odt", "formato=docx", "formato=pdfa&omissis=true"):
                self.assertEqual(c.get(f"{url}/documento?{no}").status_code, 422, no)
            for formato, estensione in (("xlsx", ".xlsx"), ("ods", ".ods"), ("pdfa", ".pdf")):
                file = Path(self._ok(c.post(f"{url}/archivia", json={"formato": formato}))["file"])
                self.assertTrue(file.is_file() and file.suffix == estensione, file)
            versioni = self._ok(c.get(f"/api/v1/versioni/bozza/{b['id']}"))
            versioni = versioni if isinstance(versioni, list) else versioni["versioni"]
            self.assertEqual(len(versioni), 1)  # stesso contenuto in formati diversi: una versione

        async def guasto(*_):
            raise DocumentiError("converter fermo")

        with mock.patch.object(DocumentiClient, "converti", guasto):
            self.assertEqual(c.get(f"{url}/documento?formato=xlsx").status_code, 200)  # Excel calcola all'apertura
            self.assertEqual(c.get(f"{url}/documento?formato=pdf").status_code, 502)
        # un modello di testo non diventa un foglio
        t = self._ok(c.post("/api/v1/bozze", json={"modello_id": self._modello(c, "AURA_NOMINA_RUP")["id"]}), 201)
        self.assertFalse(t["modello"]["foglio"])
        self.assertEqual(c.get(f"/api/v1/bozze/{t['id']}/documento?formato=xlsx").status_code, 422)

    def test_atto_libero_e_codice_alla_data(self):
        c = self._client("tecnico")
        modello = self._modello(c, "AURA_NOMINA_RUP")
        b = self._ok(c.post("/api/v1/bozze", json={
            "modello_id": modello["id"], "data_atto": "2022-01-10",
            "cartella": {"chiave": "energia", "sottocartella": "Varie/Nomine"}}), 201)  # fmt: skip
        self.assertIsNone(b["contratto_id"])
        self.assertEqual(b["codice_id"], "50")  # vigente alla data dell'atto
        self.assertEqual(b["percorso_salvataggio"], str(self.archivio / "ENERGIA" / "Varie" / "Nomine"))
        self.assertIn(b["id"], [x["id"] for x in self._ok(c.get("/api/v1/bozze?contratto_id=libero"))])
        # cambio di collocazione: contratto e fase
        fase = self._fase(c, "01")
        b2 = self._ok(c.put(f"/api/v1/bozze/{b['id']}/collocazione",
                            json={"contratto_id": "1", "fase_id": fase["id"], "codice_id": "36"}))  # fmt: skip
        self.assertTrue(b2["percorso_salvataggio"].endswith("25L07_DV_CaldaiaRiccione/01_Istruttoria"))
        # atto libero senza cartella: si crea, ma non si salva
        b3 = self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"]}), 201)
        self.assertIsNone(b3["percorso_salvataggio"])
        self._ok(c.post(f"/api/v1/bozze/{b3['id']}/archivia", json={}), 409)
        # cartella fuori dall'archivio o percorso inesistente
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"],
                                               "cartella": {"chiave": "energia", "sottocartella": "../x"}}), 422)  # fmt: skip
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"],
                                               "cartella": {"chiave": "inesistente"}}), 422)  # fmt: skip
        self._ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "999"}), 422)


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
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0063_fasi_v04.sql").read_text(encoding="utf-8")
        for codice, nome, descrizione in aa.FASI_V04:
            self.assertIn(f"'{nome}'", sql)
            self.assertIn(descrizione.replace("'", "\\'"), sql)
        # le fasi v06 (common/tests/test_fasi_contratti.py confronta anche il file Excel)
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0108_fasi_v06.sql").read_text(encoding="utf-8")
        for f in aa.FASI_V06:
            self.assertIn(f"'{f.cartella}'", sql)

    def test_cartelle_regole_v04(self):
        self.assertEqual(aa.cartella_derivata("25L07", "DV", "CaldaiaRiccione"), "25/L/25L07_DV_CaldaiaRiccione")
        self.assertEqual(aa.cartella_derivata("AQ03", "XX", "Opere"), "AQ03_Opere")
        self.assertEqual(aa.cartella_derivata("AQ03CA08", "XX", "Blocco4Aule", "AQ03_Opere"),
                         "AQ03_Opere/AQ03CA08_Blocco4Aule")
        self.assertIsNone(aa.cartella_derivata("AQ03CA08", "XX", "Blocco4Aule"))
        self.assertEqual(aa.relativa_contratti(r"T:\Tecniche\AttivTecniche\CONTRATTI\AQ03_Opere\AQ03CA08_B"),
                         "AQ03_Opere/AQ03CA08_B")

    def test_salva_documento_non_sovrascrive(self):
        with tempfile.TemporaryDirectory() as d:
            a = aa.salva_documento(Path(d) / "x", "a.odt", b"1")
            b = aa.salva_documento(Path(d) / "x", "a.odt", b"2")
            self.assertEqual((a.name, b.name), ("a.odt", "a (2).odt"))
            self.assertEqual(b.read_bytes(), b"2")
            self.assertEqual(sorted(p.name for p in (Path(d) / "x").iterdir()), ["a (2).odt", "a.odt"])


if __name__ == "__main__":
    unittest.main()
