"""Area contratti via HTTP sulle tabelle REALI dei dati (campione su SQLite,
common/dati_ente/prova.py): tabelle di riferimento modificabili (18/12/2026), operatori
(ricerca, autocompletamento, importazione ed esportazione CSV, chiusura invece della
cancellazione), contratti con i filtri e le famiglie (Affidamenti, Accordi quadro, Contratti
applicativi, Servizi professionali, Gare, Global), codice assegnato dal trigger (anche GSNN e AAGNN),
campi fissi, fase e classificazione modificabili in AURA, RUP dalla tabella rup, storico, CCNN alla
nascita, applicativi, ordini di lavoro, interventi e ruoli scritti anche da AURA (v7 e v8), dati per
Crea atto; ente dei dati.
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
from common.dati_ente.modelli import CodiceAppalti  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402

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
                # codici degli appalti (tabella): solo le colonne sempre presenti (anche v7)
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

                await abilita_tecnici(db, ("contratti", "amministrazione.rup"))
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, secondo_fattore_amministratori=False,  # AURA S1
            database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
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

    def _sql_scrivi(self, sql: str):
        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(scrivi())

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
        self.assertEqual([x["nome_firma"] for x in r["rup"]], [None, "Ing. Paolo Bianco"])  # Verdi senza titolo
        self.assertEqual({x["email"] for x in r["rup"]}, {"paolo.bianco@ausl.example.it", "luca.verdi@ausl.example.it"})
        self.assertEqual(r["etichette_famiglie"]["servizio_professionale"], "Servizi professionali")
        self.assertEqual([x["ccnn"] for x in r["codici"]], ["D50", "D36", "D36C"])
        # 18/12/2026: tabelle modificabili in AURA (TabelleModificabili); le categorie restano fisse
        self.assertFalse(self._get(c, "/tabelle/tipi")["sola_lettura"])
        self.assertTrue(self._get(c, "/tabelle/categorie")["sola_lettura"])
        self._invia(c, "post", "/tabelle/categorie", {"codice": "Z"}, stato=409)
        self._invia(c, "post", "/tabelle/inesistente", {"codice": "Z"}, stato=404)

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
                   data={"file": (io.BytesIO(csv), "operatori.csv")}).get_json()  # fmt: skip
        self.assertEqual((r["scritto"], [d["nuovo"] for d in r["differenze"]], r["differenze"][1]["cambi"][0]["campo"]), (False, [True, False], "denominazione"))
        self.assertEqual(self._get(c, "/operatori", q="bianchi")["totale"], 0)  # anteprima: non scrive
        r = c.post(P + "/operatori/importa", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(csv), "operatori.csv"), "conferma": "1"})  # fmt: skip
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
            "titolo": "Rifacimento copertura Lugo", "tipo_contratto_id": 3, "rup_email": "PAOLO.BIANCO@ausl.example.it",
            "data_nascita": "2025-01-10", "importo": 12000.5}, stato=201)  # fmt: skip
        self.assertEqual((n["codice"], n["progressivo"], n["origine"], n["creato_da"]), ("26L20", 20, "aura", "tecnico"))
        self.assertEqual((n["ccnn"], n["rup_email"], n["stato"]), ("D36C", "paolo.bianco@ausl.example.it", "pianificazione"))
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "stato": "boh"}, stato=422)  # fase fuori dal vincolo  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "codice": "26L99"}, stato=422)  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "U", "oggetto_breve": "X", "titolo": "X"}, stato=422)
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "rup_email": "nessuno@ausl.example.it"}, stato=422)  # fmt: skip
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "L", "oggetto_breve": "X", "titolo": "X",
                                              "padre_id": 1}, stato=422)  # 25L07 non è un accordo quadro  # fmt: skip
        m = self._invia(c, "put", f"/contratti/{n['id']}", {"titolo": "Rifacimento copertura Ospedale di Lugo",
                                                            "anno": 2026, "codice_appalti_id": 5})  # fmt: skip
        self.assertEqual((m["titolo"], m["ccnn"], m["modificato_da"]), ("Rifacimento copertura Ospedale di Lugo", "D36", "tecnico"))
        storico = self._get(c, f"/contratti/{n['id']}/storico")["storico"]
        self.assertEqual((storico[0]["campo"], storico[0]["utente"]), ("titolo", "tecnico"))
        self._invia(c, "put", f"/contratti/{n['id']}", {"anno": 2025}, stato=422)
        # fase e classificazione: dal 18/12/2026 si decidono in AURA
        self.assertEqual(self._invia(c, "put", f"/contratti/{n['id']}", {"stato": "esecuzione"})["stato"], "esecuzione")
        self._invia(c, "put", f"/contratti/{n['id']}", {"classificazione_id": 999}, stato=422)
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
        # nome dal 19/12/2026: «<codice> OdL NN» (prima «25L07-OdL01»)
        self.assertEqual((o1["stato"], o1["codice"], o1["nome"]), ("emesso", "25L07 OdL 01", "25L07 OdL 01"))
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

    def test_prezzario_applicabile(self):
        """Il prezzario vale per ogni famiglia; un applicativo senza il suo usa quello dell'accordo quadro. Usato, non si toglie."""
        async def scrivi():
            from common.contabilita.modelli import Prezzario

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                e = (await db.execute(text("SELECT id FROM enti WHERE codice = 'ausl'"))).scalar_one()
                p = [Prezzario(ente_id=e, nome=f"Prezzario di prova {a}", territorio="Emilia-Romagna", anno=a, numero_voci=1) for a in (2024, 2026)]
                db.add_all(p)
                await db.flush()
                ids = [x.id for x in p]
                await db.commit()
            await motore.dispose()
            return ids

        vecchio, nuovo = asyncio.run(scrivi())
        c = self._client()
        self.assertEqual([x["anno"] for x in self._get(c, "/riferimenti")["prezzari"]], [2026, 2024])
        figlio, padre = self._sql("SELECT id, padre_id FROM contratti WHERE padre_id IS NOT NULL ORDER BY id LIMIT 1")[0]
        x = self._invia(c, "put", f"/contratti/{padre}", {"prezzario_id": vecchio})
        self.assertEqual((x["prezzario"], x["prezzario_ereditato"]), ("Prezzario di prova 2024", False))
        x = self._get(c, f"/contratti/{figlio}")
        self.assertEqual((x["prezzario_id"], x["prezzario"], x["prezzario_ereditato"]), (None, "Prezzario di prova 2024", True))
        x = self._invia(c, "put", f"/contratti/{figlio}", {"prezzario_id": nuovo})
        self.assertEqual((x["prezzario"], x["prezzario_ereditato"]), ("Prezzario di prova 2026", False))
        self._invia(c, "put", f"/contratti/{figlio}", {"prezzario_id": "boh"}, 422)
        self.assertIsNone(self._invia(c, "put", f"/contratti/{figlio}", {"prezzario_id": None})["prezzario_id"])

    def test_6_altro_ente(self):
        c = self._client(ALTRO)
        self._get(c, "/contratti", atteso=404, base=ALTRO)
        self._get(c, "/operatori", atteso=404, base=ALTRO)


class TipiRuolo(_Base):
    """«Importa i tipi di ruolo» dell'amministratore nella tabella tipi_ruolo dell'archivio (creata da
    sistema: created_at NOT NULL senza valore predefinito, nomi_bitrix)."""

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

    def test_modifica(self):
        """Tipi di ruolo modificabili dalla scheda (18/12/2026): nuova voce, nome, codice, nomi in Bitrix24;
        «Elimina» cancella solo una voce che nessun ruolo usa (la tabella non ha valido_al)."""
        c = self._client()  # tecnico con «Usa»
        n = self._invia(c, "post", "/tabelle/tipi-ruolo", {"nome": "supporto al rup", "nomi_bitrix": "Supporto RUP; SRUP"}, stato=201)
        self.assertEqual((n["nome"], n["codice"], n["nomi_bitrix"], n["dove"]), ("Supporto al rup", "SR", "Supporto RUP, SRUP", "archivio"))
        self._invia(c, "post", "/tabelle/tipi-ruolo", {"nome": "Supporto al RUP"}, stato=409)  # doppione
        self._invia(c, "post", "/tabelle/tipi-ruolo", {"codice": "X"}, stato=422)  # nome obbligatorio
        m = self._invia(c, "put", f"/tabelle/tipi-ruolo/{n['id']}", {"nome": "Supporto al RUP", "codice": "srup"})
        self.assertEqual((m["nome"], m["codice"]), ("Supporto al RUP", "SRUP"))
        self._invia(c, "put", f"/tabelle/tipi-ruolo/{n['id']}", {"codice": "CSE"}, stato=409)  # già usato
        self._invia(c, "put", "/tabelle/tipi-ruolo/-3", {"nome": "X"}, stato=404)  # voce non in tabella
        self._invia(c, "put", f"/tabelle/tipi-ruolo/{n['id']}", {"ruoli": 3}, stato=422)
        self._invia(c, "delete", "/tabelle/tipi-ruolo/1", stato=409)  # CSE usato da un ruolo
        self._invia(c, "delete", f"/tabelle/tipi-ruolo/{n['id']}", stato=204)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM tipi_ruolo WHERE id = {n['id']}")[0][0], 0)
        self.assertEqual(self._sql("SELECT updated_at IS NOT NULL FROM tipi_ruolo WHERE id = 1")[0][0], 1)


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
    quadro, Contratti applicativi, Gare (tipo BG) e Global (tipo GS o GL, che oggi nei dati non ci sono:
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
        # una gara (anche di servizi professionali) e, creato il tipo GS nelle tabelle dei dati, un global service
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
        self.assertEqual((gara["macro"], gara["famiglia"], gara["schede"]), ("gara", "Gare", ["ordini_lavoro", "ruoli"]))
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



class TabelleModificabili(_Base):
    """18/12/2026: «le tabelle devono essere tutte modificabili in
    AURA» e «aura deve essere autonoma anche da bitrix24»: vocabolari, fase e classificazione dei
    contratti, interventi e ruoli si scrivono con «Usa» sulla scheda; con «Mostra» no."""

    def test_tipi_di_contratto(self):
        c = self._client()
        t = self._invia(c, "post", "/tabelle/tipi", {"sigla": "pn", "denominazione": "Procedura negoziata"}, stato=201)
        self.assertEqual((t["sigla"], t["macro"], t["attivo"]), ("PN", "affidamento", True))
        self._invia(c, "post", "/tabelle/tipi", {"sigla": "PN", "denominazione": "Doppione"}, stato=409)
        self._invia(c, "post", "/tabelle/tipi", {"sigla": "P N", "denominazione": "Spazio"}, stato=422)
        self._invia(c, "post", "/tabelle/tipi", {"sigla": "XY"}, stato=422)  # denominazione obbligatoria
        m = self._invia(c, "put", f"/tabelle/tipi/{t['id']}", {"denominazione": "Negoziata", "sigla": "NEG"})
        self.assertEqual((m["sigla"], m["denominazione"]), ("NEG", "Negoziata"))
        self._invia(c, "put", f"/tabelle/tipi/{t['id']}", {"sigla": "GS"}, stato=409)  # riservata
        self._invia(c, "put", "/tabelle/tipi/3", {"sigla": "ADX"}, stato=409)  # AD usato da contratti
        self._invia(c, "put", "/tabelle/tipi/1", {"sigla": "AQX"}, stato=409)  # di sistema
        self._invia(c, "delete", "/tabelle/tipi/4", stato=409)  # BG serve ai trigger
        self._invia(c, "put", "/tabelle/tipi/3", {"note": "Art. 50 D.Lgs. 36/2023"})
        self._invia(c, "delete", f"/tabelle/tipi/{t['id']}", stato=204)
        chiuso = next(x for x in self._get(c, "/tabelle/tipi")["voci"] if x["id"] == t["id"])
        self.assertFalse(chiuso["attivo"])  # chiuso, non cancellato
        self.assertNotIn("NEG", [x["sigla"] for x in self._get(c, "/riferimenti")["tipi"]])
        self.assertEqual(self._sql(f"SELECT origine, creato_da, modificato_da FROM tipi_contratto WHERE id = {t['id']}")[0],
                         ("aura", "tecnico", "tecnico"))
        self._invia(c, "put", f"/tabelle/tipi/{t['id']}", {"attivo": True})
        self._invia(c, "put", "/tabelle/tipi/3", {"macro": "gara"})  # colonna calcolata: ignorata
        self._invia(c, "put", "/tabelle/tipi/3", {"uuid": "x"}, stato=422)

    def test_classificazioni_e_codici(self):
        c = self._client()
        n = self._invia(c, "post", "/tabelle/classificazioni", {"sigla": "ENE", "denominazione": "Energia", "ordine": 70}, stato=201)
        self.assertEqual((n["sigla"], n["ordine"], n["bitrix_id"]), ("ENE", 70, None))
        self._invia(c, "put", "/tabelle/classificazioni/2", {"sigla": "MS"}, stato=409)  # usata dal contratto 1
        self._invia(c, "put", f"/tabelle/classificazioni/{n['id']}", {"ordine": "x"}, stato=422)
        self.assertEqual(self._invia(c, "put", f"/tabelle/classificazioni/{n['id']}", {"criterio": "Impianti"})["criterio"], "Impianti")
        self._invia(c, "delete", f"/tabelle/classificazioni/{n['id']}", stato=204)
        # codici degli appalti: nessun valido_al, si cancellano solo se non usati
        self.assertFalse(self._get(c, "/tabelle/codici")["sola_lettura"])
        x = self._invia(c, "post", "/tabelle/codici", {"ccnn": "D99", "denominazione": "Prova",
                                                       "vigenza_inizio": "01/01/2027"}, stato=201)  # fmt: skip
        self.assertEqual((x["ccnn"], x["vigenza_inizio"]), ("D99", "2027-01-01"))
        self._invia(c, "post", "/tabelle/codici", {"ccnn": "d99"}, stato=409)
        self._invia(c, "put", f"/tabelle/codici/{x['id']}", {"vigenza_fine": "2026-01-01"}, stato=422)  # prima dell'inizio
        self.assertEqual(self._invia(c, "put", f"/tabelle/codici/{x['id']}", {"note": "da verificare"})["note"], "da verificare")
        self._invia(c, "delete", f"/tabelle/codici/{x['id']}", stato=204)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM codici_appalti WHERE id = {x['id']}")[0][0], 0)
        self._invia(c, "put", "/contratti/1", {"codice_appalti_id": 5})
        self._invia(c, "delete", "/tabelle/codici/5", stato=409)  # assegnato a un contratto

    def test_fase_classificazione_interventi_ruoli(self):
        c = self._client()
        v = self._invia(c, "put", "/contratti/5", {"stato": "Esecuzione", "classificazione_id": 5})
        self.assertEqual((v["stato"], v["classificazione"]), ("esecuzione", "Prevenzione incendi"))
        self._invia(c, "put", "/contratti/5", {"classificazione_id": 99}, stato=422)
        self._invia(c, "put", "/contratti/4", {"stato": "collaudo"}, stato=422)  # servizio professionale
        self._invia(c, "put", "/contratti/4", {"stato": "consegna"})
        self._invia(c, "put", "/contratti/5", {"progressivo": 3}, stato=422)  # resta del trigger
        self.assertIn("stato", [x["campo"] for x in self._get(c, "/contratti/5/storico")["storico"]])
        # interventi: dal 19/12/2026 sono ordini di lavoro, la tabella resta solo in lettura
        self._invia(c, "post", "/contratti/1/interventi", {"titolo": "Verifica fumi", "categoria": "servizi"}, stato=410)
        self._invia(c, "put", "/interventi/1", {"stato": "esecuzione"}, stato=410)
        self._invia(c, "delete", "/interventi/1", stato=410)
        vecchi = self._get(c, "/contratti/1/interventi")
        self.assertTrue(vecchi["sola_lettura"])
        self.assertEqual(len(vecchi["interventi"]), 1)
        # ruoli (v8): chi serve il contratto 1; il ruolo coperto dal professionista del 23I34
        r = self._invia(c, "post", "/contratti/1/ruoli", {"titolo": "Collaudo caldaia", "tipo_ruolo": "Collaudatore",
                                                          "collega": "Anna Neri"}, stato=201)  # fmt: skip
        self.assertEqual((r["contratto_servito_id"], r["collega"], r["bitrix_id"]), (1, "Anna Neri", None))
        m = self._invia(c, "post", "/contratti/4/ruoli?mappato=1", {"titolo": "DL bis", "tipo_ruolo": "Direttore dei lavori",
                                                                    "contratto_servito_id": 5}, stato=201)  # fmt: skip
        self.assertEqual((m["contratto_id"], m["contratto_servito_id"]), (4, 5))
        self._invia(c, "post", "/contratti/1/ruoli", {"tipo_ruolo": "X"}, stato=422)  # titolo obbligatorio
        self.assertEqual(self._invia(c, "put", f"/ruoli/{r['id']}", {"compenso": 900})["compenso"], 900)
        self.assertEqual(self._invia(c, "put", f"/ruoli/{r['id']}", {"stato": "collaudo"})["stato"], "collaudo")
        self._invia(c, "put", f"/ruoli/{r['id']}", {"stato": "In corso"}, stato=422)
        self.assertIn(r["id"], [x["id"] for x in self._get(c, "/contratti/1/ruoli")["ruoli"]])
        self._invia(c, "delete", f"/ruoli/{r['id']}", stato=204)
        self.assertNotIn(r["id"], [x["id"] for x in self._get(c, "/contratti/1/ruoli")["ruoli"]])

    def test_ordini_di_lavoro_e_contabilita(self):
        """19/12/2026: OdL al posto degli interventi; contabilità per OdL fuori dai contratti applicativi."""
        c = self._client()
        # affidamento: contabilità per OdL, sottocartella in 49_Contab, importi separati
        o = self._invia(c, "post", "/contratti/5/ordini", {"importo": 20000, "categoria": "lavori", "rup_nome": "Paolo Bianco",
                                                           "data_avvio": "2026-02-01", "data_fine": "2026-06-30"}, stato=201)  # fmt: skip
        self.assertTrue(o["contabilita_propria"])
        self.assertEqual(o["cartella_contabile"], "49_Contab/OdL 01")
        self.assertEqual((o["categoria"], o["rup_nome"]), ("lavori", "Paolo Bianco"))
        self._invia(c, "post", "/contratti/5/ordini", {"categoria": "altro"}, stato=422)
        self._invia(c, "post", "/contratti/5/ordini", {"classificazione_id": 999}, stato=422)
        elenco = self._get(c, "/contratti/5/ordini")
        self.assertTrue(elenco["contabilita_per_odl"])
        self.assertEqual((elenco["ordini"][0]["contabilizzato"], elenco["ordini"][0]["residuo_contabile"]), (0.0, 20000.0))
        # contratto applicativo: niente contabilità per OdL
        ca = self._get(c, "/contratti/3/ordini")
        self.assertFalse(ca["contabilita_per_odl"])
        oca = self._invia(c, "post", "/contratti/3/ordini", {"importo": 100}, stato=201)
        self.assertFalse(oca["contabilita_propria"])
        self.assertNotIn("cartella_contabile", oca)
        # servizi professionali: niente OdL, hanno i ruoli (utente, 19/12/2026 00:45); l'accordo quadro neppure
        r = self._invia(c, "post", "/contratti/4/ordini", {"progetto": "Variante"}, stato=409)
        self.assertIn("ruoli", r["detail"])
        self._invia(c, "post", "/contratti/2/ordini", {}, stato=409)
        # riconoscimento dei riferimenti scritti
        codice = self._get(c, "/contratti/5")["codice"]
        r = self._get(c, "/odl/riconosci", q="OdL 1", contratto_id=5)
        self.assertEqual((r["nome"], r["ordine"]["id"]), (f"{codice} OdL 01", o["id"]))
        r = self._get(c, "/odl/riconosci", q=f"{codice}-OdL01")
        self.assertEqual(r["ordine"]["id"], o["id"])
        r = self._get(c, "/odl/riconosci", q="OdL 7", contratto_id=5)
        self.assertTrue(r["identificato"])
        self.assertIsNone(r["ordine"])
        self.assertIn("non ha l'ordine", r["motivo"])
        self.assertFalse(self._get(c, "/odl/riconosci", q="caldaia")["riconosciuto"])
        self.assertFalse(self._get(c, "/odl/riconosci", q="OdL 2", contratto_id=2)["identificato"])  # AQ: manca il CA
        # la ricerca dei contratti capisce i codici senza zeri e i riferimenti agli OdL
        self.assertIn(codice, self._codici(c, q=f"{codice} OdL 1"))
        # un OdL con atti collegati non si elimina (si annulla)
        self._sql_scrivi(f"INSERT INTO bozze (id, ente_id, owner_id, modello_id, contratto_id, ordine_id, oggetto, tipologia_atto, "
                         f"risposte_json, valori_json, personalizzazioni_json, riferimenti_json) "
                         f"SELECT 'b-odl-1', u.ente_id, u.id, 'm', '5', '{o['id']}', 'SAL 1', 'DETERMINA', "
                         f"'{{\"importo_pagamento\": \"5.000,00\"}}', '{{\"importo_progressivo\": \"6.000,00\", \"numero_sal\": \"1\"}}', '{{}}', '[]' "
                         f"FROM users u JOIN enti e ON e.id = u.ente_id WHERE e.codice = 'ausl' LIMIT 1")  # fmt: skip
        primo = self._get(c, "/contratti/5/ordini")["ordini"][0]
        self.assertEqual((primo["atti_contabili"], primo["contabilizzato"], primo["liquidato"], primo["residuo_contabile"]),
                         (1, 6000.0, 5000.0, 14000.0))  # fmt: skip
        self._invia(c, "delete", f"/ordini/{o['id']}", stato=409)
        self._sql_scrivi("DELETE FROM bozze WHERE id = 'b-odl-1'")

    def test_z_mostra(self):
        """Con «Mostra» sulla scheda la tabella si legge ma non si scrive (permessi dei gruppi)."""
        self._sql_scrivi("UPDATE gruppo_voci SET permesso = 'mostra' WHERE voce IN ('contratti.tipi', 'contratti.classificazioni')")
        try:
            c = self._client()
            self._get(c, "/tabelle/tipi")
            self._invia(c, "post", "/tabelle/tipi", {"sigla": "ZZ", "denominazione": "No"}, stato=403)
            self._invia(c, "put", "/tabelle/classificazioni/1", {"criterio": "No"}, stato=403)
            self._invia(c, "delete", "/tabelle/classificazioni/1", stato=403)
            self._invia(c, "put", "/tabelle/codici/6", {"note": "sì"})  # Codici resta a «Usa»
        finally:
            self._sql_scrivi("UPDATE gruppo_voci SET permesso = 'usa' WHERE voce IN ('contratti.tipi', 'contratti.classificazioni')")


class CodiciGlobalGare(_Base):
    def test_codici_gs_e_gare(self):
        """Migrazione 0109: codici GSNN (global service, numerati come gli AQ) e AAGNN (gare, per anno);
        famiglie riconosciute anche dal solo codice; un GS già esistente (GS04) si registra con il codice."""
        c = self._client()
        self._sql_scrivi("INSERT INTO tipi_contratto (id, sigla, denominazione, origine, uuid, valido_dal, creato_il) "
                         "VALUES (19, 'GS', 'Global service', 'aura', '00000000-0000-4000-8000-999999999919', '2026-01-01', "
                         "'2026-01-01 00:00:00')")
        base = {"categoria": "L", "oggetto_breve": "Prova", "titolo": "Prova"}
        g1 = self._invia(c, "post", "/contratti", {**base, "anno": 2027, "tipo_contratto_id": 4}, stato=201)
        g2 = self._invia(c, "post", "/contratti", {**base, "anno": 2027, "categoria": "S", "tipo_contratto_id": 4}, stato=201)
        self.assertEqual((g1["codice"], g1["progressivo"], g1["categoria"]), ("27G01", None, "L"))
        self.assertEqual((g2["codice"], g2["categoria"], g2["macro"]), ("27G02", "S", "gara"))
        # i lavori del 2027 non perdono numeri per le gare
        self.assertEqual(self._invia(c, "post", "/contratti", {**base, "anno": 2027, "tipo_contratto_id": 3}, stato=201)["codice"], "27L01")
        # il GS04 che esiste già si scrive a mano; il successivo è GS05
        gs4 = self._invia(c, "post", "/contratti", {**base, "anno": 2024, "categoria": "S", "codice": "GS04",
                                                    "tipo_contratto_id": 19}, stato=201)  # fmt: skip
        gs5 = self._invia(c, "post", "/contratti", {**base, "anno": 2027, "categoria": "S", "tipo_contratto_id": 19}, stato=201)
        self.assertEqual((gs4["codice"], gs4["macro"], gs5["codice"]), ("GS04", "global", "GS05"))
        # il codice a mano resta vietato per gli altri tipi
        self._invia(c, "post", "/contratti", {**base, "anno": 2027, "codice": "27G09", "tipo_contratto_id": 4}, stato=422)
        # famiglia dal solo codice (righe senza tipo, come potrebbero arrivare da altre fonti; il progressivo
        # è indicato solo perché la simulazione SQLite dei trigger lo ricava dal codice)
        self._sql_scrivi("INSERT INTO contratti (id, codice, anno, categoria, progressivo, sigla_operatore, oggetto_breve, titolo, "
                         "stato, uuid, valido_dal, origine, creato_il) VALUES (90, 'GS02', 2023, 'F', 2, 'XX', 'x', 'x', "
                         "'esecuzione', '00000000-0000-4000-8000-000000000090', '2023-01-01', 'import', '2023-01-01 00:00:00'), "
                         "(91, '23G05', 2023, 'F', 5, 'XX', 'y', 'y', 'gara', '00000000-0000-4000-8000-000000000091', "
                         "'2023-01-01', 'import', '2023-01-01 00:00:00')")
        self.assertEqual(self._get(c, "/contratti/90")["macro"], "global")
        self.assertEqual(self._get(c, "/contratti/91")["macro"], "gara")
        self.assertIn("GS02", self._codici(c, macro="global"))
        self.assertIn("23G05", self._codici(c, macro="gara"))
        self.assertNotIn("GS02", self._codici(c, macro="diretto"))
        self.assertNotIn("23G05", self._codici(c, macro="diretto"))


if __name__ == "__main__":
    unittest.main()
