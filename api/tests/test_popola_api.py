"""Archivi → Popola da banche dati via HTTP (api/src/routers/archivi.py, common/archivi/popola.py):
righe già scaricate dal worker (tabella popola_dati) confrontate con le tabelle REALI di NocoBase
(campione su SQLite) per chiave naturale normalizzata: nuovi, già presenti uguali, già presenti ma
diversi; si importano solo i nuovi scelti e si aggiornano solo i diversi scelti; nessun doppione al
secondo giro, nessuna riga cancellata, origine "aura".
    cd api/tests && python test_popola_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.archivi import popola  # noqa: E402
from common.archivi.modelli import LavoroArchivi, ServerMcp  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://popola.example.it"
P = "/api/v1/archivi/popola"

ISTAT = [  # come le righe lette da common/archivi/istat.py
    {"codice_istat": "039014", "denominazione": "Ravenna", "provincia": "RA", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Ravenna"},  # uguale
    {"codice_istat": "039004", "denominazione": "Brisighella", "provincia": "RA", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Ravenna"},  # uguale
    {"codice_istat": "039010", "denominazione": "Faenza (RA)", "provincia": "RA", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Ravenna"},  # diverso: denominazione
    {"codice_istat": "039001", "denominazione": "Alfonsine", "provincia": "RA", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Ravenna"},  # nuovo
    {"codice_istat": "099001", "denominazione": "Bellaria-Igea Marina", "provincia": "RN", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Rimini"},  # nuovo
    {"codice_istat": "037006", "denominazione": "Bologna", "provincia": "BO", "regione": "Emilia-Romagna",
     "codice_regione": "08", "provincia_nome": "Bologna"},  # provincia non scelta
]


class PopolaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="popola.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                db.add(ServerMcp(codice="zornade", nome="Zornade", url="https://mcp.zornade.com/mcp",
                                 intestazione="x-api-key", predefinito=True, attivo=False))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/", chiave_cifratura="chiave-di-prova-dei-segreti",
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, username="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _db(self, funzione):
        async def esegui():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as db:
                    risultato = await funzione(db)
                    await db.commit()
                    return risultato
            finally:
                await motore.dispose()

        return asyncio.run(esegui())

    def _salva(self, tipologia, righe):
        self._db(lambda db: popola.salva(db, self.ente_id, tipologia, righe, "prova"))

    def _conta(self, sql):
        async def f(db):
            return (await db.execute(text(sql))).scalar()

        return self._db(f)

    def test_0_normalizzazione_e_confronto(self):
        self.assertEqual(popola.norma_istat("39014"), "039014")
        self.assertEqual(popola.norma_testo("Edil S.r.l."), popola.norma_testo("EDIL SRL"))
        self.assertEqual(popola.chiave_catasto(5, "0120", " 1450 ", None), "5|120|1450|")
        self.assertEqual(popola.oggetto_breve("Servizio di manutenzione del verde di Ravenna"), "ManutenzioneVerdeRavenna")
        r = popola.confronto(
            [{"chiave": "a", "valori": {"x": "Uno"}}, {"chiave": "a", "valori": {"x": "Doppio"}},
             {"chiave": "b", "valori": {"x": "Due", "y": 5.0}}, {"chiave": "c", "valori": {"x": "Tre"}}],
            {"b": {"id": 2, "descrizione": "b", "valori": {"x": "due", "y": 7}},
             "c": {"id": 3, "descrizione": "c", "valori": {"x": "TRE"}}},
            {"x": "sovrascrivi", "y": "completa"})  # fmt: skip
        self.assertEqual(([v["chiave"] for v in r["nuovi"]], [v["chiave"] for v in r["uguali"]], r["totale"]), (["a"], ["b", "c"], 3))
        self.assertEqual(r["diversi"], [])  # "completa" non sovrascrive un valore presente

    def test_1_stato_e_scaricamenti_accodati(self):
        c = self._client()
        # senza codice fiscale nel profilo dell'ente né in PATRIMONIO_CF_ENTE: va indicato a ogni import
        with mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": ""}):
            self.assertEqual(c.get(P, base_url=ENTE).get_json()["predefiniti"]["codice_fiscale"], "")
            r = c.post(f"{P}/operatori/scarica", base_url=ENTE, json={"anno": 2025})
            self.assertEqual(r.status_code, 422)
            self.assertIn("Profilo dell'ente", r.get_json()["detail"])
        variabile = mock.patch.dict(os.environ, {"PATRIMONIO_CF_ENTE": "02483810392, 01234567890"})
        variabile.start()
        self.addCleanup(variabile.stop)
        s = c.get(P, base_url=ENTE).get_json()
        self.assertEqual(s["predefiniti"]["codice_fiscale"], "02483810392")
        self.assertIn("Elenco-comuni-italiani.xlsx", s["predefiniti"]["url_istat"])
        self.assertFalse(s["zornade"]["chiave"])
        # indirizzo dell'elenco verso la rete interna: rifiutato (protezione SSRF, common/rete.py)
        for url in ("http://127.0.0.1:5672/", "http://10.0.0.1/elenco.xlsx", "http://169.254.169.254/latest/"):
            r = c.post(f"{P}/comuni/scarica", base_url=ENTE, json={"url": url})
            self.assertEqual(r.status_code, 400, url)
            self.assertIn("rete interna", r.get_json()["detail"])
        r = c.post(f"{P}/posizioni/scarica", base_url=ENTE, json={"url": "http://localhost/INDIR_{regione}"})
        self.assertEqual(r.status_code, 400)
        r = c.post(f"{P}/comuni/scarica", base_url=ENTE)
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["richiesta"]["tipologia"], "COMUNI")
        self.assertEqual(c.post(f"{P}/comuni/scarica", base_url=ENTE).get_json()["id"], r.get_json()["id"])  # una volta
        a = c.post(f"{P}/operatori/scarica", base_url=ENTE, json={"anno": 2025, "mesi": [1, 2, 13]}).get_json()
        self.assertEqual(a["richiesta"], {"tipologia": "ANAC", "anno": 2025, "codice_fiscale": "02483810392", "mesi": [1, 2]})
        # contratti: stesso scaricamento ANAC già in coda
        self.assertEqual(c.post(f"{P}/contratti/scarica", base_url=ENTE, json={"anno": 2025}).get_json()["id"], a["id"])
        # catasto: serve la chiave di Zornade e il foglio
        self.assertEqual(c.post(f"{P}/catasto/scarica", base_url=ENTE, json={"comune_id": 51}).status_code, 422)
        self.assertEqual(c.post(f"{P}/catasto/scarica", base_url=ENTE, json={"comune_id": 51, "foglio": "120"}).status_code, 409)
        self.assertEqual(c.post(f"{P}/sconosciuta/scarica", base_url=ENTE).status_code, 404)
        self.assertEqual(c.post(f"{P}/catasto", base_url=ENTE).status_code, 409)  # niente scaricato

    def test_2_comuni(self):
        self._salva("COMUNI", {r["codice_istat"]: r for r in ISTAT})
        c = self._client()
        regioni = c.get(f"{P}/comuni/province", base_url=ENTE).get_json()["regioni"]
        self.assertEqual([p["sigla"] for p in regioni[0]["province"]], ["BO", "RA", "RN"])
        a = c.post(f"{P}/comuni", base_url=ENTE, json={"province": ["RA", "RN"]}).get_json()
        self.assertEqual(sorted(v["chiave"] for v in a["nuovi"]), ["039001", "099001"])
        self.assertEqual(sorted(v["chiave"] for v in a["uguali"]), ["039004", "039014"])
        self.assertEqual(a["diversi"][0]["differenze"], {"denominazione": ["Faenza", "Faenza (RA)"]})
        # ambito proposto: il più frequente dei comuni della provincia (RA: 1 e 2 a pari merito -> il primo visto)
        self.assertEqual(a["ambito_provincia"]["RN"], 6)
        self.assertEqual(len(a["ambiti"]), 6)
        r = c.post(f"{P}/comuni", base_url=ENTE, json={"province": ["RA", "RN"], "conferma": True, "nuovi": "tutti",
                                                       "aggiorna": [], "ambiti": {"RA": 3}}).get_json()  # fmt: skip
        self.assertEqual((r["inseriti"], r["aggiornati"]), (2, 0), r)
        self.assertEqual(len(r["nuovi"]), 0)
        self.assertEqual(len(r["diversi"]), 1)  # non scelto: resta diverso
        self.assertEqual(self._conta("SELECT ambito_id FROM comuni WHERE codice_istat = '039001'"), 3)
        self.assertEqual(self._conta("SELECT origine FROM comuni WHERE codice_istat = '099001'"), "aura")
        # secondo giro con tutto: nessun doppione, il diverso aggiornato
        r = c.post(f"{P}/comuni", base_url=ENTE, json={"province": ["RA", "RN"], "conferma": True, "nuovi": "tutti",
                                                       "aggiorna": "tutti"}).get_json()  # fmt: skip
        self.assertEqual((r["inseriti"], r["aggiornati"], len(r["uguali"])), (0, 1, 5))
        self.assertEqual(self._conta("SELECT COUNT(*) FROM comuni WHERE codice_istat = '039001'"), 1)
        self.assertEqual(self._conta("SELECT denominazione FROM comuni WHERE codice_istat = '039010'"), "Faenza (RA)")

    def test_3_operatori_e_contratti(self):
        contratti = {
            "B123456789": {"cig": "B123456789", "oggetto": "Sostituzione caldaia Riccione", "importo": 40000.0,
                           "oggetto_principale": "LAVORI", "anno": 2025, "data_pubblicazione": "2025-02-01",
                           "aggiudicatari": [{"codice_fiscale": "01234567890", "denominazione": "EDILCOSTRUZIONI ROMAGNA SRL",
                                              "ruolo": "", "tipo_soggetto": "IMPRESA"}]},  # presente: uguale
            "C000000001": {"cig": "C000000001", "oggetto": "Fornitura di arredi per il distretto", "importo": 12500.5,
                           "oggetto_principale": "FORNITURE", "anno": 2025, "data_pubblicazione": "2025-03-10",
                           "procedura": "AFFIDAMENTO DIRETTO",
                           "aggiudicatari": [{"codice_fiscale": "09876543210", "denominazione": "Arredi Nuovi S.p.A.",
                                              "ruolo": "", "tipo_soggetto": "IMPRESA"}]},  # nuovo
            "Z1A2B3C4D5": {"cig": "Z1A2B3C4D5", "oggetto": "Servizio di pulizia straordinaria", "importo": None,
                           "oggetto_principale": "SERVIZI", "anno": 2025,
                           "aggiudicatari": [{"codice_fiscale": "RSSMRA70A01H199Z", "denominazione": "Studio Tecnico Rossi Ing.",
                                              "ruolo": "", "tipo_soggetto": ""}]},  # nuovo, operatore presente per CF
        }
        from common.archivi import anac

        self._salva("CONTRATTI", contratti)
        self._salva("OPERATORI", anac.operatori_da_contratti(contratti))
        c = self._client()
        a = c.post(f"{P}/operatori", base_url=ENTE).get_json()
        self.assertEqual([v["chiave"] for v in a["nuovi"]], ["09876543210"])
        diversi = {v["chiave"]: v["differenze"] for v in a["diversi"]}
        # S.r.l. = SRL: cambia solo il codice fiscale mancante (= partita IVA)
        self.assertEqual(diversi["01234567890"], {"codice_fiscale": [None, "01234567890"]})
        self.assertEqual(diversi["RSSMRA70A01H199Z"], {"denominazione": ["Studio Tecnico Rossi", "Studio Tecnico Rossi Ing."]})
        # contratti prima degli operatori: il nuovo fornitore manca in anagrafica
        k = c.post(f"{P}/contratti", base_url=ENTE).get_json()
        self.assertEqual(sorted(v["chiave"] for v in k["nuovi"]), ["C000000001", "Z1A2B3C4D5"])
        self.assertEqual(k["senza_operatore"], 1)
        self.assertEqual(k["diversi"], [])  # il contratto 25L07 ha già importo e operatore
        r = c.post(f"{P}/operatori", base_url=ENTE, json={"conferma": True, "nuovi": "tutti"}).get_json()
        self.assertEqual((r["inseriti"], r["aggiornati"]), (1, 0))
        r = c.post(f"{P}/operatori", base_url=ENTE, json={"conferma": True, "aggiorna": ["01234567890"]}).get_json()
        self.assertEqual((r["inseriti"], r["aggiornati"], len(r["uguali"]), len(r["diversi"])), (0, 1, 2, 1))
        k = c.post(f"{P}/contratti", base_url=ENTE, json={"conferma": True, "nuovi": ["C000000001", "Z1A2B3C4D5"]}).get_json()
        self.assertEqual(k["inseriti"], 2, k)
        self.assertEqual(len(k["uguali"]), 3)

        async def leggi(db):
            return (await db.execute(text(
                "SELECT c.codice, c.categoria, c.anno, c.importo, c.oggetto_breve, o.denominazione, c.origine "
                "FROM contratti c LEFT JOIN operatori o ON o.id = c.operatore_id WHERE c.cig IN ('C000000001', 'Z1A2B3C4D5') "
                "ORDER BY c.cig"))).all()  # fmt: skip

        righe = self._db(leggi)
        self.assertEqual(righe[0][:3], ("25F01", "F", 2025))  # codice dal trigger
        self.assertEqual((float(righe[0][3]), righe[0][5], righe[0][6]), (12500.5, "Arredi Nuovi S.p.A.", "aura"))
        self.assertEqual((righe[1][1], righe[1][5]), ("S", "Studio Tecnico Rossi"))
        self.assertEqual(righe[1][4], "PuliziaStraordinaria")
        # di nuovo: niente doppioni
        self.assertEqual(c.post(f"{P}/contratti", base_url=ENTE, json={"conferma": True, "nuovi": "tutti"}).get_json()["inseriti"], 0)
        self.assertEqual(self._conta("SELECT COUNT(*) FROM operatori WHERE partita_iva = '09876543210'"), 1)
        tipi = self._db(lambda db: db.scalars(select(LavoroArchivi.tipo)))
        self.assertIn("POPOLA_IMPORTA", list(tipi))

    def test_4_catasto(self):
        # campione: catasto 1 = sede 9, Ravenna (51) fg 120 part 1450 sub 1; catasto 2 = sede 50, Brisighella fg 30 part 210
        particelle = [
            {"fid": 1, "foglio": "120", "particella": "1450", "area_m2": 900.0},  # presente con sub: uguale
            {"fid": 2, "foglio": "120", "particella": "1451", "area_m2": 321.456},  # nuova
            {"fid": 3, "foglio": "120", "particella": "1452", "area_m2": None, "comune": "Ravenna"},  # nuova
            {"fid": 4, "foglio": "120", "particella": "99", "comune": "Ravello"},  # altro comune (ricerca approssimata)
        ]
        self._salva("CATASTO", popola.righe_catasto(particelle, 51, "Ravenna"))
        particelle_b = popola.righe_catasto([{"fid": 9, "foglio": "030", "particella": "210", "area_m2": 1500.0}], 8, "Brisighella")
        self._db(lambda db: self._aggiungi(db, particelle_b))
        c = self._client()
        a = c.post(f"{P}/catasto", base_url=ENTE, json={"sede_id": 9}).get_json()
        self.assertEqual(sorted(v["chiave"] for v in a["nuovi"]), ["51|120|1451|", "51|120|1452|"])
        self.assertEqual([v["chiave"] for v in a["uguali"]], ["51|120|1450|"])
        self.assertEqual(a["diversi"][0]["differenze"], {"superficie_catastale_mq": [None, 1500.0]})  # foglio 030 = 30
        self.assertIn("1RAV", a["sede"])
        self.assertEqual(c.post(f"{P}/catasto", base_url=ENTE, json={"conferma": True, "nuovi": "tutti"}).status_code, 422)
        r = c.post(f"{P}/catasto", base_url=ENTE, json={"sede_id": 9, "conferma": True, "nuovi": ["51|120|1451|"],
                                                        "aggiorna": "tutti"}).get_json()  # fmt: skip
        self.assertEqual((r["inseriti"], r["aggiornati"], len(r["nuovi"])), (1, 1, 1))
        self.assertEqual(float(self._conta("SELECT superficie_catastale_mq FROM catasto WHERE particella = '1451'")), 321.46)
        self.assertEqual(float(self._conta("SELECT superficie_catastale_mq FROM catasto WHERE id = 2")), 1500.0)
        self.assertEqual(self._conta("SELECT COUNT(*) FROM catasto WHERE particella = '1451'"), 1)

    def test_5_posizioni_anncsu(self):
        from common.archivi import anncsu
        from common.tests.anncsu_finto import zip_finto

        c = self._client()
        s = c.get(P, base_url=ENTE).get_json()
        self.assertTrue(s["predefiniti"]["url_anncsu"].endswith("getds.php?INDIR_{regione}"))
        self.assertEqual(s["predefiniti"]["province_anncsu"], [])  # POPOLA_ANNCSU_PROVINCE non impostata
        self.assertEqual(s["predefiniti"]["regione_anncsu"], "")
        # senza regione (né POPOLA_ANNCSU_REGIONE): va scelta
        r = c.post(f"{P}/posizioni/scarica", base_url=ENTE, json={"province": ["RA"]})
        self.assertEqual(r.status_code, 422)
        self.assertIn("regione", r.get_json()["detail"])
        self.assertIn("CC BY 4.0", s["attribuzioni"]["POSIZIONI"])
        self.assertIn("POSIZIONI", s["tipologie"])
        # nessuna sede nelle province scelte, regione sconosciuta
        self.assertEqual(c.post(f"{P}/posizioni/scarica", base_url=ENTE, json={"province": ["BO"]}).status_code, 422)
        self.assertEqual(c.post(f"{P}/posizioni/scarica", base_url=ENTE, json={"regione": "XXXX"}).status_code, 422)
        r = c.post(f"{P}/posizioni/scarica", base_url=ENTE, json={"province": ["ra", "FC", "RN"], "regione": "emil"})
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        richiesta = r.get_json()["richiesta"]
        self.assertEqual((richiesta["tipologia"], richiesta["regione"], richiesta["province"]), ("POSIZIONI", "EMIL", ["FC", "RA", "RN"]))
        self.assertTrue(richiesta["url"].endswith("getds.php?INDIR_EMIL"))
        # sedi valide con indirizzo e comune, non dismesse (6RAB è dismessa, 5TPR senza indirizzo, 1TTT senza comune)
        self.assertEqual([x["codice"] for x in richiesta["sedi"]], ["1RAU", "1RAV", "2FBR", "4CCE"])
        self.assertEqual(richiesta["sedi"][0] | {}, {"id": 8, "codice": "1RAU", "denominazione": "Casa Circondariale",
                         "indirizzo": "Via Port'Aurea, 57", "comune": "Ravenna", "provincia": "RA", "istat": "039014"})
        self.assertEqual(c.post(f"{P}/posizioni", base_url=ENTE).status_code, 409)  # niente scaricato

        # quello che fa il worker: abbinamento con l'indirizzario finto (formato reale)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.zip"
            f.write_bytes(zip_finto())
            indice = anncsu.leggi_indice(anncsu.righe_file(f))
        esiti = {str(x["id"]): anncsu.abbina(x, indice) for x in richiesta["sedi"]}
        esiti["999"] = esiti["8"] | {"id": 999}  # sede che non c'è più
        self._salva("POSIZIONI", esiti)

        prima = c.get("/api/v1/patrimonio/mappa/sedi", base_url=ENTE).get_json()["diagnosi"]
        a = c.post(f"{P}/posizioni", base_url=ENTE).get_json()
        voci = {v["codice"]: v for v in a["voci"]}
        self.assertEqual(list(voci), ["1RAU", "4CCE", "2FBR"])  # per tipo: esatti, poi vicini; 1RAV ha già la posizione
        self.assertEqual(a["con_posizione_nascoste"], 1)
        self.assertEqual(a["conteggi"], {"ESATTO": 2, "VICINO": 1, "VIA": 0, "NON_TROVATA": 0})
        self.assertEqual({k: v["preselezionata"] for k, v in voci.items()}, {"1RAU": True, "4CCE": True, "2FBR": False})
        v = voci["1RAU"]
        self.assertEqual((v["anncsu"], v["tipo_descrizione"], v["lat"], v["lon"], v["lat_attuale"], v["distanza_m"]),
                         ("VIA PORT'AUREA 57", "civico esatto", 44.414364, 12.192637, None, None))
        self.assertEqual((voci["2FBR"]["differenza"], voci["2FBR"]["anncsu"]), (-2, "VIA FRATELLI CARDINALI CICOGNANI 74"))
        self.assertIn("1 sedi non più valide", a["messaggio"])
        # anche le sedi con la posizione: 1RAV con la distanza fra la posizione attuale e il civico 5
        a = c.post(f"{P}/posizioni", base_url=ENTE, json={"anche_con_posizione": True}).get_json()
        v = {x["codice"]: x for x in a["voci"]}["1RAV"]
        self.assertEqual((v["ha_posizione"], v["preselezionata"], v["lat_attuale"]), (True, False, 44.4067))
        self.assertEqual(v["distanza_m"], 509)
        # indirizzo cambiato dopo lo scaricamento: avviso, non spuntata
        self._db(lambda db: db.execute(text("UPDATE sedi SET indirizzo = 'Via Emilia, 1' WHERE id = 100")))
        v = {x["codice"]: x for x in c.post(f"{P}/posizioni", base_url=ENTE).get_json()["voci"]}["4CCE"]
        self.assertIn("indirizzo cambiato", v["avviso"])
        self.assertFalse(v["preselezionata"])

        # importazione delle spuntate: solo latitudine e longitudine, modificato_da, nessuna riga in più
        sedi_prima = self._conta("SELECT COUNT(*) FROM sedi")
        r = c.post(f"{P}/posizioni", base_url=ENTE, json={"conferma": True, "aggiorna": ["8", "50"]}).get_json()
        self.assertEqual((r["aggiornati"], r["inseriti"]), (2, 0), r)
        self.assertTrue(r["messaggio"].startswith("Posizione scritta per 2 sedi"), r["messaggio"])
        self.assertEqual([x["codice"] for x in r["voci"]], ["4CCE"])  # le altre ora hanno la posizione
        riga = self._db(lambda db: db.execute(text(
            "SELECT latitudine, longitudine, modificato_da, origine, indirizzo FROM sedi WHERE id = 8")))
        riga = riga.one()
        self.assertEqual((float(riga[0]), float(riga[1]), riga[2], riga[3], riga[4]),
                         (44.414364, 12.192637, "admin", "import", "Via Port'Aurea, 57"))
        self.assertEqual(float(self._conta("SELECT longitudine FROM sedi WHERE id = 50")), 11.76518)
        self.assertEqual(self._conta("SELECT COUNT(*) FROM sedi"), sedi_prima)
        dopo = c.get("/api/v1/patrimonio/mappa/sedi", base_url=ENTE).get_json()["diagnosi"]
        self.assertEqual(dopo["con_coordinate"], prima["con_coordinate"] + 2)
        # una sede che ha già la posizione si aggiorna solo se proposta e scelta
        r = c.post(f"{P}/posizioni", base_url=ENTE, json={"conferma": True, "aggiorna": ["9"]}).get_json()
        self.assertEqual(r["aggiornati"], 0)
        r = c.post(f"{P}/posizioni", base_url=ENTE, json={"conferma": True, "aggiorna": ["9"], "anche_con_posizione": True}).get_json()
        self.assertEqual(r["aggiornati"], 1)
        self.assertEqual(float(self._conta("SELECT latitudine FROM sedi WHERE id = 9")), 44.410063)
        tipi = self._db(lambda db: db.scalars(select(LavoroArchivi.tipo)))
        self.assertIn("POPOLA_IMPORTA", list(tipi))

    async def _aggiungi(self, db, righe):
        from common.archivi.modelli import DatoPopola

        for k, d in righe.items():
            db.add(DatoPopola(ente_id=self.ente_id, tipologia="CATASTO", chiave=k, dati=d))


if __name__ == "__main__":
    unittest.main()
