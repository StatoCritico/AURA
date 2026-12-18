"""Area contratti via HTTP sulle tabelle REALI di NocoBase (campione su SQLite,
common/nocobase/prova.py): vocabolari (sola lettura) e codici degli appalti (AURA), operatori
(ricerca, autocompletamento, importazione ed esportazione CSV, chiusura invece della
cancellazione), contratti con i filtri e le famiglie (Affidamenti, Accordi quadro, Contratti
applicativi, Servizi professionali), codice AAXNN assegnato dal trigger, campi fissi e fase decisa
da Bitrix24, RUP dalla tabella rup, storico, CCNN alla nascita, applicativi, ordini di lavoro,
interventi e ruoli (specchi di Bitrix24, v7 e v8), dati per Crea atto; ente di NocoBase.
    cd api/tests && python test_contratti_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import insert, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.nocobase.modelli import CodiceAppalti  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/contratti"


class _Base(unittest.TestCase):
    versione = "v8"

    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore, versione=cls.versione)
            async with AsyncSession(motore) as db:
                for codice, dominio in (("ausl", "aura.example.it"), ("altro", "altro.example.it")):
                    ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
                    db.add(User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                # codici degli appalti (tabella di NocoBase): solo le colonne sempre presenti (anche v7)
                await db.execute(insert(CodiceAppalti.__table__), [
                    dict(id=1, codice="D50", denominazione="D.Lgs. 50/2016",
                         vigente_dal=date(2016, 4, 19), vigente_al=date(2019, 4, 18)),
                    dict(id=5, codice="D36", denominazione="D.Lgs. 36/2023",
                         vigente_dal=date(2023, 7, 1), vigente_al=date(2024, 12, 30)),
                    dict(id=6, codice="D36C", denominazione="Correttivo", vigente_dal=date(2024, 12, 31), vigente_al=None),
                ])  # fmt: skip
                await db.commit()
            async with AsyncSession(motore) as db:
                from aiuti_gruppi import abilita_tecnici

                await abilita_tecnici(db, ("contratti",))
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _get(self, c, percorso, atteso=200, base=ENTE, **query):
        r = c.get(P + percorso, base_url=base, query_string=query)
        self.assertEqual(r.status_code, atteso, r.get_data(as_text=True))
        return r.get_json()

    def _invia(self, c, metodo, percorso, corpo=None, stato=200):
        r = getattr(c, metodo)(P + percorso, base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _sql(self, sql: str):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def _codici(self, c, **filtri):
        return sorted(x["codice"] for x in self._get(c, "/contratti", **filtri)["contratti"])


class ContrattiApi(_Base):
    def test_1_riferimenti_e_codici(self):
        c = self._client()
        self.assertEqual(self.app.test_client().get(P + "/riferimenti", base_url=ENTE).status_code, 401)
        r = self._get(c, "/riferimenti")
        self.assertEqual([t["sigla"] for t in r["tipi"]], ["AD", "AQ", "BG", "CA"])
        self.assertEqual(next(x["nome"] for x in r["categorie"] if x["codice"] == "I"), "Servizi professionali")
        self.assertEqual(len(r["fasi"]), 11)
        self.assertIn("Direttore dei lavori", r["tipi_ruolo"])
        # tipi di ruolo senza la tabella tipi_ruolo: valori dei ruoli ed elenco di riferimento
        tipi = self._get(c, "/tabelle/tipi-ruolo")
        self.assertFalse(tipi["tabella_presente"])
        dl = next(v for v in tipi["voci"] if v["codice"] == "DLL")
        self.assertEqual((dl["nome"], dl["ruoli"], dl["dove"]), ("Direttore dei lavori", 1, "riferimento"))
        self.assertIn("Responsabile unico del progetto", r["tipi_ruolo"])
        self._invia(c, "post", "/tabelle/tipi-ruolo/importa", {}, stato=403)  # solo l'amministratore
        self.assertEqual([x["nome_firma"] for x in r["rup"]], [None, "Ing. Paolo Bianco"])  # Soprani senza titolo
        self.assertEqual({x["email"] for x in r["rup"]}, {"paolo.bianco@auslromagna.it", "luca.soprani@auslromagna.it"})
        self.assertEqual(r["etichette_famiglie"]["servizio_professionale"], "Servizi professionali")
        self.assertEqual([x["ccnn"] for x in r["codici"]], ["D50", "D36", "D36C"])
        self.assertTrue(self._get(c, "/tabelle/tipi")["sola_lettura"])
        self._invia(c, "post", "/tabelle/tipi", {"nome": "X"}, stato=409)  # vocabolario di NocoBase
        # codici degli appalti: tabella unica di NocoBase (29/11/2026), sola lettura in AURA
        self.assertTrue(self._get(c, "/tabelle/codici")["sola_lettura"])
        self._invia(c, "post", "/tabelle/codici", {"ccnn": "D99", "denominazione": "Prova"}, stato=409)
        self._invia(c, "put", "/tabelle/codici/5", {"note": "da verificare"}, stato=409)
        self._invia(c, "delete", "/tabelle/codici/5", stato=409)

    def test_2_operatori(self):
        c = self._client()
        self.assertEqual(self._get(c, "/operatori")["totale"], 2)
        tutti = self._get(c, "/operatori")
        self.assertEqual(sum(tutti["per_tipo"].values()), 2)
        for t, n in tutti["per_tipo"].items():
            if t:
                solo = self._get(c, "/operatori", tipo=t)
                self.assertEqual(solo["totale"], n)
                self.assertTrue(all(o["tipo"] == t for o in solo["operatori"]))
                self.assertEqual(solo["per_tipo"], tutti["per_tipo"])  # i conteggi ignorano il tipo
        self.assertEqual([o["denominazione"] for o in self._get(c, "/operatori", q="rossi")["operatori"]], ["Studio Tecnico Rossi"])
        self.assertEqual(self._get(c, "/operatori/autocompleta", q="edil")["operatori"][0]["id"], 1)
        r = c.get(P + "/operatori/csv", base_url=ENTE, query_string={"modello": "1"})
        self.assertEqual(r.data.decode("utf-8-sig").strip(), ";".join(
            ["denominazione", "tipo", "partita_iva", "codice_fiscale", "pec", "indirizzo", "localita",
             "ordine_professionale", "numero_iscrizione", "note"]))  # fmt: skip
        csv = ("Ragione sociale;P.IVA;Città\nImpianti Bianchi srl;IT09876543210;Rimini\n"
               "Edilcostruzioni Romagna;01234567890;Cesena\nSenza piva giusta;123;\n").encode()  # fmt: skip
        r = c.post(P + "/operatori/importa", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(csv), "operatori.csv")})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        esito = r.get_json()
        self.assertEqual((esito["creati"], esito["aggiornati"], len(esito["scartati"])), (1, 1, 1))
        nuovo = self._get(c, "/operatori", q="bianchi")["operatori"][0]
        self.assertEqual((nuovo["partita_iva"], nuovo["tipo"], nuovo["origine"]), ("09876543210", "impresa", "aura"))
        self.assertEqual(self._get(c, "/operatori/1")["localita"], "Cesena")
        self._invia(c, "post", "/operatori", {"denominazione": "Altro", "partita_iva": "09876543210"}, stato=409)
        self._invia(c, "post", "/operatori", {"denominazione": "Ente X", "tipo": "comune"}, stato=422)
        self._invia(c, "put", "/operatori/2", {"pec": "rossi@pec.it"})
        self.assertEqual(self._get(c, "/operatori/1")["contratti"], 2)
        self._invia(c, "delete", "/operatori/1", stato=409)  # ha contratti
        self._invia(c, "delete", f"/operatori/{nuovo['id']}", stato=204)
        self.assertEqual(self._get(c, "/operatori", q="bianchi")["totale"], 0)
        self.assertEqual(self._sql("SELECT valido_al IS NOT NULL FROM operatori WHERE denominazione LIKE 'Impianti%'")[0][0], 1)

    def test_3_filtri_e_famiglie(self):
        c = self._client()
        self.assertEqual(self._codici(c, macro="affidamento"), ["24UBT", "25L07", "26L19"])
        self.assertEqual(self._codici(c, macro="accordo_quadro"), ["24S05"])
        self.assertEqual(self._codici(c, macro="contratto_applicativo"), ["25S11"])
        self.assertEqual(self._codici(c, macro="servizio_professionale"), ["23I34"])
        # pagina unica: affidamenti e servizi professionali insieme; più lettere in OR
        self.assertEqual(self._codici(c, macro="affidamento|servizio_professionale"), ["23I34", "24UBT", "25L07", "26L19"])
        self.assertEqual(self._codici(c, macro="affidamento|servizio_professionale", categoria="L|I"), ["23I34", "25L07", "26L19"])
        self.assertEqual(self._codici(c, anno="2025"), ["25L07", "25S11"])
        self.assertEqual(self._codici(c, categoria="L"), ["25L07", "26L19"])
        self.assertEqual(self._codici(c, categoria="I|E"), ["23I34"])
        self.assertEqual(self._codici(c, operatore_id="1"), ["25L07", "25S11"])
        self.assertEqual(self._codici(c, classificazione_id="2"), ["25L07"])
        self.assertEqual(self._codici(c, stato="istruttoria"), ["26L19"])
        self.assertEqual(self._codici(c, q="caldaia"), ["23I34", "25L07"])
        self._get(c, "/contratti", atteso=422, categoria="X")
        self._get(c, "/contratti", atteso=422, macro="incarico_professionale")
        self._get(c, "/contratti", atteso=422, macro="affidamento|incarico_professionale")
        self.assertEqual(self._get(c, "/contratti/anni")["anni"], [2026, 2025, 2024, 2023])
        v = self._get(c, "/contratti/1")
        self.assertEqual((v["codice"], v["tipo_sigla"], v["famiglia"], v["operatore"], v["rup"], v["classificazione"]),
                         ("25L07", "AD", "Affidamenti", self._get(c, "/operatori/1")["denominazione"], "Paolo Bianco",
                          "Manutenzione straordinaria"))  # fmt: skip
        self.assertEqual(v["percorso_cartella"], "CONTRATTI\\25\\L\\25L07_DV_CaldaiaRiccione")
        self.assertEqual(self._get(c, "/contratti/3")["padre"]["codice"], "24S05")

    def test_4_scrittura(self):
        c = self._client()
        n = self._invia(c, "post", "/contratti", {
            "anno": 2026, "categoria": "L", "sigla_operatore": "AS", "oggetto_breve": "TettoLugo",
            "titolo": "Rifacimento copertura Lugo", "tipo_contratto_id": 3, "rup_email": "PAOLO.BIANCO@auslromagna.it",
            "data_nascita": "2025-01-10", "importo": 12000.5}, stato=201)  # fmt: skip
        self.assertEqual((n["codice"], n["progressivo"], n["origine"], n["creato_da"]), ("26L20", 20, "aura", "tecnico"))
        self.assertEqual((n["ccnn"], n["rup_email"], n["stato"]), ("D36C", "paolo.bianco@auslromagna.it", "pianificazione"))
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "stato": "esecuzione"}, stato=422)  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "codice": "26L99"}, stato=422)  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "U", "oggetto_breve": "X", "titolo": "X"}, stato=422)
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "rup_email": "nessuno@auslromagna.it"}, stato=422)  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "padre_id": 1}, stato=422)  # 25L07 non è un accordo quadro  # fmt: skip
        m = self._invia(c, "put", f"/contratti/{n['id']}", {"titolo": "Rifacimento copertura Ospedale di Lugo",
                                                            "anno": 2026, "codice_appalti_id": 5})  # fmt: skip
        self.assertEqual((m["titolo"], m["ccnn"], m["modificato_da"]), ("Rifacimento copertura Ospedale di Lugo", "D36", "tecnico"))
        storico = self._get(c, f"/contratti/{n['id']}/storico")["storico"]
        self.assertEqual((storico[0]["campo"], storico[0]["utente"]), ("titolo", "tecnico"))
        self._invia(c, "put", f"/contratti/{n['id']}", {"anno": 2025}, stato=422)
        self._invia(c, "put", f"/contratti/{n['id']}", {"stato": "esecuzione"}, stato=422)
        self._invia(c, "put", f"/contratti/{n['id']}", {"classificazione_id": 1}, stato=422)
        self._invia(c, "delete", "/contratti/2", stato=409)  # accordo quadro con applicativi
        self._invia(c, "delete", f"/contratti/{n['id']}", stato=204)
        self.assertNotIn("26L20", self._codici(c))
        self.assertIn("26L20", self._codici(c, storico="1"))
        self.assertEqual(self._sql("SELECT COUNT(*) FROM contratti WHERE codice = '26L20'")[0][0], 1)

    def test_5_schede_annidate_e_atto(self):
        c = self._client()
        self.assertEqual([x["codice"] for x in self._get(c, "/contratti/2/applicativi")["contratti"]], ["25S11"])
        self._get(c, "/contratti/1/applicativi", atteso=409)
        o1 = self._invia(c, "post", "/contratti/1/ordini", {"progetto": "Centrale termica", "importo": 1000}, stato=201)
        o2 = self._invia(c, "post", "/contratti/1/ordini", {"capitolo": "B.1.2"}, stato=201)
        self.assertEqual((o1["numero"], o2["numero"]), (1, 2))
        self._invia(c, "post", "/contratti/1/ordini", {"numero": 2}, stato=409)
        self._invia(c, "post", "/contratti/2/ordini", {}, stato=409)  # accordo quadro
        self.assertEqual(self._get(c, "/contratti/1/ordini")["totale_importo"], 1000.0)
        # stato, codice, ordinato e residuo (gli annullati non contano)
        self.assertEqual((o1["stato"], o1["codice"]), ("emesso", "25L07-OdL01"))
        self._invia(c, "put", f"/ordini/{o2['id']}", {"importo": 500, "stato": "annullato"})
        self._invia(c, "put", f"/ordini/{o2['id']}", {"stato": "bloccato"}, stato=422)
        od = self._get(c, "/contratti/1/ordini")
        self.assertEqual((od["ordini_validi"], od["annullati"], od["ordinato"]), (1, 1, 1000.0))
        if od["importo_contratto"] is not None:
            self.assertEqual(od["residuo"], od["importo_contratto"] - 1000.0)
        self.assertIn("in corso", od["stati"])
        self._invia(c, "delete", f"/ordini/{o2['id']}", stato=204)
        self.assertEqual(self._get(c, "/contratti/1/interventi")["interventi"][0]["ordine_di_lavoro"], "OdL 1")
        ruoli = self._get(c, "/contratti/1/ruoli")
        self.assertTrue(ruoli["v8"])
        self.assertEqual(sorted(r["tipo_ruolo"] for r in ruoli["ruoli"]),
                         ["Coordinatore per la sicurezza in esecuzione", "Direttore dei lavori"])  # fmt: skip
        self.assertEqual(ruoli["ruoli"][0]["contratto"]["codice"], "23I34")
        mappati = self._get(c, "/contratti/4/ruoli")["ruoli_mappati"]
        self.assertEqual({r["contratto_servito"]["codice"] for r in mappati}, {"25L07"})
        self.assertEqual(self._get(c, "/contratti/3/ruoli")["ruoli"][0]["collega"], "Mario Verdi")
        atto = self._get(c, "/contratti/1/dati-atto")
        self.assertEqual((atto["codice_contratto"], atto["ccnn"], atto["oggetto"], atto["cig"]),
                         ("25L07", "D36C", "Sostituzione caldaia della sede di Riccione", "B123456789"))  # fmt: skip
        self.assertEqual(atto["rup"]["nome_firma"], "Ing. Paolo Bianco")
        self.assertEqual(atto["operatore"]["partita_iva"], "01234567890")
        self.assertEqual(len(atto["ruoli"]), 2)
        self.assertEqual(self._get(c, "/contratti/3/dati-atto")["accordo_quadro"]["codice"], "24S05")

    def test_6_altro_ente(self):
        c = self._client(ALTRO)
        self._get(c, "/contratti", atteso=404, base=ALTRO)
        self._get(c, "/operatori", atteso=404, base=ALTRO)


class TipiRuolo(_Base):
    """«Importa i tipi di ruolo» dell'amministratore nella tabella tipi_ruolo dell'archivio (creata da
    NocoBase: created_at NOT NULL senza valore predefinito, nomi_bitrix)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.execute(text("CREATE TABLE tipi_ruolo (id INTEGER PRIMARY KEY AUTOINCREMENT, codice VARCHAR(20), "
                                     "denominazione VARCHAR(255), nomi_bitrix TEXT, created_at DATETIME NOT NULL, "
                                     "updated_at DATETIME NOT NULL)"))
                await c.execute(text("INSERT INTO tipi_ruolo (codice, denominazione, nomi_bitrix, created_at, updated_at) "
                                     "VALUES ('CSE', 'Coordinatore sicurezza esecuzione', "
                                     "'Coordinatore per la sicurezza in esecuzione', '2026-10-18', '2026-10-18')"))
            async with AsyncSession(motore) as db:
                ente = (await db.execute(text("SELECT id FROM enti WHERE codice = 'ausl'"))).scalar_one()
                db.add(User(ente_id=ente, username="admin", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.ADMIN]))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())

    def test_importa(self):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "admin", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        tipi = self._get(c, "/tabelle/tipi-ruolo")
        self.assertTrue(tipi["tabella_presente"])
        cse = next(v for v in tipi["voci"] if v["in_archivio"])
        self.assertEqual((cse["codice"], cse["ruoli"], cse["id"]), ("CSE", 1, 1))
        anteprima = self._invia(c, "post", "/tabelle/tipi-ruolo/importa", {})
        self.assertTrue(anteprima["importabile"])
        self.assertEqual(anteprima["colonne"]["nome"], "denominazione")
        self.assertEqual(anteprima["gia_presenti"], 1)
        nomi = [v["nome"] for v in anteprima["voci"]]
        self.assertIn("Direttore dei lavori", nomi)
        self.assertNotIn("Coordinatore per la sicurezza in esecuzione", nomi)
        self.assertEqual(len(self._sql("SELECT id FROM tipi_ruolo")), 1, "l'anteprima non scrive")
        esito = self._invia(c, "post", "/tabelle/tipi-ruolo/importa",
                            {"conferma": True, "nomi": ["Direttore dei lavori", "Progettista"]})
        self.assertEqual(esito["aggiunti"], 2)
        righe = self._sql("SELECT codice, denominazione, created_at FROM tipi_ruolo ORDER BY id")
        self.assertEqual([r[0] for r in righe], ["CSE", "DLL", "PROG"])
        self.assertTrue(all(r[2] is not None for r in righe))
        esito = self._invia(c, "post", "/tabelle/tipi-ruolo/importa", {"conferma": True})
        self.assertEqual(esito["aggiunti"], len(anteprima["voci"]) - 2)
        self.assertEqual(self._invia(c, "post", "/tabelle/tipi-ruolo/importa", {})["voci"], [])
        self.assertEqual(self._sql("SELECT azione FROM audit_log WHERE entita = 'contratti.tipi_ruolo'")[0][0], "IMPORTA")


class ContrattiV7(_Base):
    """Produzione prima della migrazione 08: niente contratto servito nei ruoli né classificazione."""

    versione = "v7"

    def test_ruoli_e_classificazione(self):
        c = self._client()
        r = self._get(c, "/contratti/1/ruoli")
        self.assertEqual((r["v8"], r["ruoli"]), (False, []))
        self.assertIn("v8", r["avviso"])
        self.assertEqual(len(self._get(c, "/contratti/4/ruoli")["ruoli_mappati"]), 2)
        self._get(c, "/contratti", atteso=422, classificazione_id="1")
        v = self._get(c, "/contratti/1")
        self.assertNotIn("classificazione_id", v)
        self.assertIsNone(v["classificazione"])
        n = self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "S", "oggetto_breve": "Pulizie",
                                                  "titolo": "Pulizie"}, stato=201)  # fmt: skip
        self.assertEqual(n["codice"], "26S01")
        self.assertEqual(self._get(c, "/riferimenti")["rup"][0]["nome_firma"], None)



class FamiglieContratti(_Base):
    """Sottovoci di Contratti del 18/12/2026: Diretti (affidamenti e servizi professionali), Accordi
    quadro, Contratti applicativi, Gare (tipo BG) e Global (tipo GS o GL, che NocoBase oggi non ha:
    vuota finché non c'è), con i nomi di prima ancora validi."""

    def test_famiglie_del_menu(self):
        c = self._client()
        r = self._get(c, "/riferimenti")
        self.assertEqual(r["sottovoci"], ["diretto", "accordo_quadro", "contratto_applicativo", "gara", "global"])
        self.assertEqual(r["etichette_famiglie"]["diretto"], "Diretti")
        # senza il tipo global service la sottovoce Global è vuota (e valida)
        self.assertEqual(self._codici(c, macro="global"), [])
        self.assertEqual(self._codici(c, macro="gara"), [])
        diretti = ["23I34", "24UBT", "25L07", "26L19"]
        self.assertEqual(self._codici(c, macro="diretto"), diretti)
        self.assertEqual(self._codici(c, macro="affidamento|servizio_professionale"), diretti)
        # una gara (anche di servizi professionali) e, creato il tipo GS in NocoBase, un global service
        gara = self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "sigla_operatore": "GA",
                                                     "oggetto_breve": "Pronto", "titolo": "Nuovo pronto soccorso",
                                                     "tipo_contratto_id": 4}, stato=201)  # fmt: skip
        gara_i = self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "I", "sigla_operatore": "PR",
                                                       "oggetto_breve": "Progetto", "titolo": "Progettazione pronto soccorso",
                                                       "tipo_contratto_id": 4}, stato=201)  # fmt: skip
        self._sql_scrivi("INSERT INTO tipi_contratto (id, sigla, denominazione, origine, uuid, valido_dal, creato_il) "
                         "VALUES (9, 'GS', 'Global service', 'manuale', '00000000-0000-4000-8000-999999999999', '2026-01-01', "
                         "'2026-01-01 00:00:00')")
        glob = self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "S", "sigla_operatore": "GS",
                                                     "oggetto_breve": "Manutenzione", "titolo": "Global service manutenzione",
                                                     "tipo_contratto_id": 9}, stato=201)  # fmt: skip
        self.assertEqual((gara["macro"], gara["famiglia"], gara["schede"]), ("gara", "Gare", ["ordini_lavoro", "interventi", "ruoli"]))
        self.assertEqual((gara_i["macro"], gara_i["schede"]), ("gara", ["ruoli_mappati"]))
        self.assertEqual((glob["macro"], glob["famiglia"]), ("global", "Global"))
        self.assertEqual(self._codici(c, macro="gara"), sorted([gara["codice"], gara_i["codice"]]))
        self.assertEqual(self._codici(c, macro="global"), [glob["codice"]])
        self.assertEqual(self._codici(c, macro="diretto"), diretti)  # gare e global non sono diretti
        self.assertEqual(self._codici(c, macro="servizio_professionale"), ["23I34"])
        self.assertEqual(self._codici(c, macro="gara", categoria="I"), [gara_i["codice"]])
        self.assertEqual(self._codici(c, macro="gara|global"), sorted([gara["codice"], gara_i["codice"], glob["codice"]]))
        self.assertEqual(self._codici(c, macro="diretto|accordo_quadro"), sorted([*diretti, "24S05"]))
        self.assertEqual([t["macro"] for t in r["tipi"]], ["affidamento", "accordo_quadro", "gara", "contratto_applicativo"])
        # ordini di lavoro anche per gare e global service
        self._invia(c, "post", f"/contratti/{gara['id']}/ordini", {"progetto": "Lotto 1"}, stato=201)
        self._invia(c, "post", f"/contratti/{glob['id']}/ordini", {"progetto": "Canone"}, stato=201)
        self._get(c, "/contratti", atteso=422, macro="diretti")

    def _sql_scrivi(self, sql: str):
        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(scrivi())

if __name__ == "__main__":
    unittest.main()
