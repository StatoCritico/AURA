"""Archivi via HTTP (api/src/routers/archivi.py): fonti da aggiornare con Normattiva predefinita e
stato dell'ultima esecuzione, "Aggiorna ora" accodato una volta sola, fonti aggiunte e non
eliminabili se predefinite; censimento MEF caricato da ZIP (righe dell'ente per codice fiscale,
senza il soggetto cedente), sedi e catasto popolati nelle tabelle del patrimonio con le sole
colonne presenti, senza doppioni e con il collegamento delle unità alle sedi; riservato
all'amministratore finché non c'è la matrice dei Gruppi.
    cd api/tests && python test_archivi_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.archivi.modelli import FonteAggiornamento, LavoroArchivi, MefImmobile  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, NormattivaSync, Ruolo, User  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://archivi.example.it"
P = "/api/v1/archivi"

INTESTAZIONE = ("Amministrazione Denominazione;Amministrazione Codice Fiscale;Titolo proprietà;Quota proprietà;"
                "Titolo detenzione;Sogg. cedente (denominazione);Soggetto cedente (CF);ID bene;Natura del bene;"
                "Provincia del bene;Comune del bene;Codice Comune del bene;Indirizzo;Numero Civico;"
                "Fonte Georeferenziazione;Latitudine;Longitudine;Identificativo catastale;Tipologia Bene Immobile;"
                "Superficie (mq);Cubatura (mc);ID Compendio;Descrizione Compendio;Tipologia Compendio")
RIGHE = [
    'AZIENDA USL DELLA ROMAGNA;[02483810392];Proprietà;100;;;;101;FABBRICATO;FORLÌ-CESENA;Cesena;C573;'
    'Viale Ghirotti;286;IDENTIFICATIVI_CATASTALI;44,14;12,24;"C573:::149:2187::3;C573:::149:387::12";'
    'Ospedali, case di cura;"1.234,5";10000;2401;Ospedale di prova;Complesso sanitario/riabilitativo',
    'AZIENDA USL DELLA ROMAGNA;[02483810392];Proprietà;100;;;;102;TERRENO;RAVENNA;Ravenna;H199;'
    'Via dei Campi;SN;IDENTIFICATIVI_CATASTALI;44,4;12,2;H199:A:101:35:::;Terreno agricolo;5000;;;;',
    'AZIENDA USL DELLA ROMAGNA;[02483810392];;;in locazione;MARIO ROSSI;[RSSMRA80A01H199Z];103;FABBRICATO;'
    'RIMINI;Rimini;H294;Via Matteini;6;INDIRIZZO;44,06;12,57;H294:::74:1049::6;Ufficio;70;;;;',
    'ALTRA AZIENDA SANITARIA;[00000000000];Proprietà;100;;;;900;FABBRICATO;BOLOGNA;Bologna;A944;'
    'Via Altrove;1;IDENTIFICATIVI_CATASTALI;44,5;11,3;A944:::1:1::1;Ufficio;10;;;;',
]


def zip_mef() -> bytes:
    csv = ("\r\n".join([INTESTAZIONE, *RIGHE]) + "\r\n").encode("cp1252")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_2023.csv", csv)
    return b.getvalue()


class ArchiviApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="archivi.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                # come la migrazione 0040
                db.add(FonteAggiornamento(codice="normattiva", nome="Normattiva", tipo="NORMATTIVA",
                                          url="https://www.normattiva.it", predefinita=True))
                db.add(NormattivaSync(intervallo_da=datetime(2026, 11, 27), intervallo_a=datetime(2026, 11, 28),
                                      atti_modificati=3, articoli_aggiornati=1, esito="OK"))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/",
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

    def test_1_fonti_e_aggiorna_ora(self):
        c = self._client()
        fonti = c.get(f"{P}/fonti", base_url=ENTE).get_json()["fonti"]
        self.assertEqual([f["codice"] for f in fonti], ["normattiva"])
        n = fonti[0]
        self.assertTrue(n["predefinita"] and n["aggiornabile"])
        self.assertEqual(n["ultima_esecuzione"]["atti_modificati"], 3)
        self.assertIsNone(n["lavoro_in_corso"])

        r = c.post(f"{P}/fonti/{n['id']}/aggiorna", base_url=ENTE)
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        lavoro = r.get_json()
        self.assertEqual((lavoro["tipo"], lavoro["stato"]), ("AGGIORNAMENTO", "IN_CODA"))
        # secondo clic: stesso lavoro, nessun doppione
        self.assertEqual(c.post(f"{P}/fonti/{n['id']}/aggiorna", base_url=ENTE).get_json()["id"], lavoro["id"])
        conta = self._db(lambda db: db.scalar(select(LavoroArchivi.id).where(LavoroArchivi.tipo == "AGGIORNAMENTO")))
        self.assertEqual(conta, lavoro["id"])
        self.assertEqual(c.get(f"{P}/fonti", base_url=ENTE).get_json()["fonti"][0]["lavoro_in_corso"]["id"],
                         lavoro["id"])
        # la predefinita non si elimina
        self.assertEqual(c.delete(f"{P}/fonti/{n['id']}", base_url=ENTE).status_code, 409)

    def test_2_fonte_aggiunta(self):
        c = self._client()
        r = c.post(f"{P}/fonti", base_url=ENTE, json={"codice": "gu", "nome": "Gazzetta Ufficiale",
                                                      "url": "https://www.gazzettaufficiale.it"})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        f = r.get_json()
        self.assertFalse(f["aggiornabile"])
        self.assertEqual(c.post(f"{P}/fonti/{f['id']}/aggiorna", base_url=ENTE).status_code, 422)
        self.assertEqual(c.post(f"{P}/fonti", base_url=ENTE, json={"codice": "gu", "nome": "Doppia"}).status_code, 409)
        self.assertFalse(c.patch(f"{P}/fonti/{f['id']}", base_url=ENTE, json={"attiva": False}).get_json()["attiva"])
        self.assertEqual(c.delete(f"{P}/fonti/{f['id']}", base_url=ENTE).status_code, 204)

    def test_3_censimento_sedi_catasto(self):
        c = self._client()
        # popolare senza censimento: errore chiaro
        self.assertEqual(c.post(f"{P}/mef/sedi", base_url=ENTE).status_code, 409)
        r = c.post(f"{P}/mef/carica", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(zip_mef()), "mef.zip"), "anno": "2023"})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["risultato"]["righe"], 3)  # solo l'AUSL della Romagna
        righe = self._db(lambda db: db.scalars(select(MefImmobile)))
        righe = list(righe)
        self.assertEqual(sorted(m.id_bene for m in righe), ["101", "102", "103"])
        self.assertTrue(all("cedente" not in m.dati and "cedente_cf" not in m.dati for m in righe))
        self.assertEqual(next(m for m in righe if m.id_bene == "101").superficie_mq, 1234.5)

        stato = c.get(f"{P}/mef", base_url=ENTE).get_json()
        self.assertEqual(stato["anni"][0]["righe"], 3)
        self.assertFalse(stato["tabelle"]["sedi"]["esiste"])
        # tabelle del patrimonio non ancora create
        r = c.post(f"{P}/mef/sedi", base_url=ENTE)
        self.assertEqual(r.status_code, 409)
        self.assertIn("0030", r.get_json()["detail"])

        # tabelle del patrimonio con colonne proprie (nomi diversi: denominazione, latitudine, mappale, sub)
        async def crea(db):
            await db.execute(text("CREATE TABLE sedi (id CHAR(36) PRIMARY KEY, ente_id CHAR(36), codice VARCHAR(40), "
                                  "denominazione VARCHAR(255), comune VARCHAR(100), indirizzo VARCHAR(300), "
                                  "latitudine DOUBLE, longitudine DOUBLE, note TEXT)"))
            await db.execute(text("CREATE TABLE catasto_unita (id CHAR(36) PRIMARY KEY, ente_id CHAR(36), "
                                  "sede_id CHAR(36), codice_mef VARCHAR(40), foglio VARCHAR(10), mappale VARCHAR(20),"
                                  " sub VARCHAR(10), comune_catastale VARCHAR(4), catasto CHAR(1))"))

        self._db(crea)
        stato = c.get(f"{P}/mef", base_url=ENTE).get_json()["tabelle"]
        self.assertEqual(stato["sedi"]["colonne_usate"]["nome"], "denominazione")
        self.assertIn("provincia", stato["sedi"]["colonne_mancanti"])

        r = c.post(f"{P}/mef/sedi", base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        esito = r.get_json()
        self.assertEqual((esito["inserite"], esito["chiave"]), (3, "codice"))
        self.assertEqual(c.post(f"{P}/mef/sedi", base_url=ENTE).get_json()["gia_presenti"], 3)  # niente doppioni

        r = c.post(f"{P}/mef/catasto", base_url=ENTE, json={"anno": 2023})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["inserite"], 4)  # bene 101 graffato: due unità

        async def leggi(db):
            sedi = (await db.execute(text("SELECT id, codice, denominazione, latitudine FROM sedi"))).all()
            unita = (await db.execute(text("SELECT codice_mef, sede_id, foglio, mappale, sub, catasto, ente_id "
                                           "FROM catasto_unita ORDER BY codice_mef"))).all()
            return sedi, unita

        sedi, unita = self._db(leggi)
        ospedale = next(s for s in sedi if s.codice == "C2401")
        self.assertEqual((ospedale.denominazione, ospedale.latitudine), ("Ospedale di prova", 44.14))
        self.assertIsNone(next(s for s in sedi if "Matteini" in s.denominazione).latitudine)  # punto da indirizzo
        u = {x.codice_mef: x for x in unita}
        self.assertEqual((u["101-2"].foglio, u["101-2"].mappale, u["101-2"].sub), ("149", "387", "12"))
        self.assertEqual(u["101-1"].sede_id, ospedale.id)
        self.assertEqual((u["102-1"].catasto, u["102-1"].sub), ("T", None))
        self.assertTrue(all(x.ente_id == self.ente_id for x in unita))

        tipi = [x["tipo"] for x in c.get(f"{P}/lavori", base_url=ENTE).get_json()]
        self.assertIn("MEF_CARICA", tipi)
        self.assertIn("MEF_CATASTO", tipi)

    def test_4_file_non_valido_e_permessi(self):
        c = self._client()
        r = c.post(f"{P}/mef/carica", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(b"a;b\n1;2\n"), "x.csv")})
        self.assertEqual(r.status_code, 422)
        u = self._client("utente")
        self.assertEqual(u.get(f"{P}/fonti", base_url=ENTE).status_code, 403)
        self.assertEqual(u.post(f"{P}/mef/scarica", base_url=ENTE, json={}).status_code, 403)
        r = c.post(f"{P}/mef/scarica", base_url=ENTE, json={})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.get_json()["richiesta"]["codice_fiscale"], "02483810392")


if __name__ == "__main__":
    unittest.main()
