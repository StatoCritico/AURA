"""Archivi via HTTP (api/src/routers/archivi.py): fonti da aggiornare con Normattiva predefinita e
stato dell'ultima esecuzione, "Aggiorna ora" accodato una volta sola, fonti aggiunte e non
eliminabili se predefinite; censimento MEF caricato da ZIP (righe dell'ente per codice fiscale,
senza il soggetto cedente) e confrontato con le sedi e il catasto REALI di NocoBase (campione su
SQLite): abbinamento per particella o indirizzo, solo dati mancanti proposti, nessuna sede creata,
unità nuove del catasto con anteprima e conferma, senza doppioni.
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
from common.archivi import monitor  # noqa: E402
from common.archivi.modelli import FonteAggiornamento, LavoroArchivi, MefImmobile, ServerMcp  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, NormattivaSync, Ruolo, User  # noqa: E402
from common.nocobase import prova, scrittura  # noqa: E402
from common.nocobase.modelli import Catasto, Sede  # noqa: E402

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
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                # un'unità catastale della sede di Cesena coincide con il censimento; una sede di Rimini
                # ha l'indirizzo del bene 103
                await scrittura.inserisci(db, Catasto, "prova", {"sede_id": 100, "comune_catastale_id": 15, "foglio": "149",
                                                                 "particella": "2187", "subalterno": "3", "principale": True,
                                                                 "origine": "import"})
                await scrittura.inserisci(db, Sede, "prova", {"id": 330, "codice": "6MAT", "denominazione": "Uffici Matteini",
                                                              "tipo": "edificio", "ambito_id": 6, "comune_id": 53,
                                                              "indirizzo": "Via Matteini, 6"})
                await db.commit()
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[], codice_fiscale="02483810392")
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="archivi.example.it", ente_id=ente.id))
                for nome, ruoli in (("admin", [Ruolo.ADMIN]), ("utente", [Ruolo.REDATTORE])):
                    db.add(User(ente_id=ente.id, username=nome, origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=ruoli))  # fmt: skip
                # come la migrazione 0066 (due voci)
                db.add(ServerMcp(codice="zornade", nome="Zornade", url="https://mcp.zornade.com/mcp",
                                 intestazione="x-api-key", predefinito=True, attivo=False))
                db.add(ServerMcp(codice="anac", nome="ANAC", predefinito=True, attivo=False, licenza="non dichiarata"))
                # come la migrazione 0040
                db.add(FonteAggiornamento(codice="normattiva", nome="Normattiva", tipo="NORMATTIVA",
                                          url="https://www.normattiva.it", predefinita=True))
                db.add(NormattivaSync(intervallo_da=datetime(2026, 11, 27), intervallo_a=datetime(2026, 11, 28),
                                      atti_modificati=3, articoli_aggiornati=1, esito="OK"))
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
        stato = c.get(f"{P}/mef", base_url=ENTE).get_json()["tabelle"]
        # tabelle reali di NocoBase: colonne che il confronto può completare
        self.assertTrue(stato["sedi"]["esiste"] and stato["catasto"]["esiste"])
        self.assertEqual(stato["sedi"]["colonne_usate"]["lat"], "latitudine")

        # sedi: solo anteprima, poi conferma; nessuna sede nuova
        a = c.post(f"{P}/mef/sedi", base_url=ENTE).get_json()
        self.assertFalse(a["applicata"])
        abbinate = {x["sede"]: x for x in a["abbinate"]}
        self.assertEqual(sorted(abbinate), ["4CCE – Centro Diurno - SERT Cesena", "6MAT – Uffici Matteini"])
        self.assertEqual(abbinate["4CCE – Centro Diurno - SERT Cesena"]["criterio"], "particella")
        self.assertEqual(abbinate["6MAT – Uffici Matteini"]["criterio"], "indirizzo")
        self.assertEqual(abbinate["4CCE – Centro Diurno - SERT Cesena"]["differenze"]["latitudine"], [None, 44.14])
        self.assertNotIn("latitudine", abbinate["6MAT – Uffici Matteini"]["differenze"])  # punto da indirizzo
        self.assertEqual([x["comune"] for x in a["non_abbinate"]], ["Ravenna"])
        r = c.post(f"{P}/mef/sedi", base_url=ENTE, json={"conferma": True, "scelte": "tutte"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual((r.get_json()["aggiornate"], r.get_json()["con_differenze"]), (2, 0))

        # catasto: unità nuove delle sedi abbinate
        a = c.post(f"{P}/mef/catasto", base_url=ENTE, json={"anno": 2023}).get_json()
        self.assertEqual((len(a["nuove"]), a["gia_presenti"], len(a["senza_sede"])), (2, 1, 1), a)
        r = c.post(f"{P}/mef/catasto", base_url=ENTE, json={"anno": 2023, "conferma": True,
                                                             "scelte": [x["chiave"] for x in a["nuove"]]})  # fmt: skip
        self.assertEqual(r.get_json()["inserite"], 2)
        self.assertEqual(c.post(f"{P}/mef/catasto", base_url=ENTE).get_json()["gia_presenti"], 3)  # niente doppioni

        async def leggi(db):
            sede = (await db.execute(text("SELECT latitudine, superficie_interna_mq, note, modificato_da FROM sedi "
                                          "WHERE codice = '4CCE'"))).one()
            unita = (await db.execute(text("SELECT sede_id, foglio, particella, subalterno, origine, creato_da FROM catasto "
                                           "WHERE origine = 'aura' ORDER BY id"))).all()
            sedi = (await db.execute(text("SELECT COUNT(*) FROM sedi"))).scalar()
            return sede, unita, sedi

        sede, unita, n_sedi = self._db(leggi)
        self.assertEqual((float(sede.latitudine), float(sede.superficie_interna_mq), sede.modificato_da), (44.14, 1234.5, "admin"))
        self.assertIn("censimento MEF 2023", sede.note)
        self.assertEqual([(u.sede_id, u.foglio, u.particella, u.subalterno) for u in unita],
                         [(100, "149", "387", "12"), (330, "74", "1049", "6")])  # fmt: skip
        self.assertEqual(n_sedi, 8)  # le 7 del campione e quella di Rimini: nessuna sede creata dal censimento

        tipi = [x["tipo"] for x in c.get(f"{P}/lavori", base_url=ENTE).get_json()]
        self.assertIn("MEF_CARICA", tipi)
        self.assertIn("MEF_CATASTO", tipi)

    def test_4_file_non_valido_e_permessi(self):
        c = self._client()
        r = c.post(f"{P}/mef/carica", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(b"a;b\n1;2\n"), "x.csv")})
        self.assertEqual(r.status_code, 422)
        u = self._client("utente")
        # senza gruppo: Visitatori, con Archivi «Inattivo» di predefinito (1/12/2026)
        self.assertEqual(u.get(f"{P}/fonti", base_url=ENTE).status_code, 403)
        self.assertEqual(u.post(f"{P}/mef/scarica", base_url=ENTE, json={}).status_code, 403)
        r = c.post(f"{P}/mef/scarica", base_url=ENTE, json={})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.get_json()["richiesta"]["codice_fiscale"], "02483810392")


    def test_5_monitor_convenzioni(self):
        """Pagina aggiunta, primo controllo senza avviso, cambiamento con email in coda, filtro,
        errore di rete, "Controlla ora" e controllo notturno una volta al giorno."""
        import httpx
        from common.models import NotificaEmail

        from unittest import mock

        from common import rete

        # sito finto: considerato pubblico dalla protezione SSRF (common/rete.py)
        finto = mock.patch.object(rete, "_host_pubblico", return_value=True)
        finto.start()
        self.addCleanup(finto.stop)
        c = self._client()
        self.assertEqual(c.post(f"{P}/monitor", base_url=ENTE, json={"titolo": "Listino", "url": "ftp://x"}).status_code, 422)
        self.assertEqual(c.post(f"{P}/monitor", base_url=ENTE, json={
            "titolo": "Listino", "url": "https://listini.example.it/indici", "destinatari": "non-email"}).status_code, 422)
        r = c.post(f"{P}/monitor", base_url=ENTE, json={
            "titolo": "Indici ISTAT", "url": "https://listini.example.it/indici", "filtro": "Indici mensili",
            "destinatari": "tecnico@ausl.example.it, rup@ausl.example.it"})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        pid = r.get_json()["id"]
        self.assertTrue(r.get_json()["da_controllare"])

        pagina = {"html": "<html><head><title>x</title><script>var t=1</script></head><body>"
                          "<p>Oggi 29/11</p><h2>Indici mensili</h2><table><tr><td>Ottobre</td><td>101,2</td></tr></table></body></html>"}

        def risposta(req):
            if pagina["html"] is None:
                return httpx.Response(503)
            return httpx.Response(200, html=pagina["html"])

        async def giro(adesso):
            motore = create_async_engine(self.url)
            try:
                from sqlalchemy.ext.asyncio import async_sessionmaker
                async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                    return await monitor.controlla_dovute(async_sessionmaker(motore, expire_on_commit=False), http, adesso)
            finally:
                await motore.dispose()

        # Ente senza SMTP: accoda non scrive; si configura una posta finta per vedere le email
        async def smtp(db):
            e = await db.get(Ente, self.ente_id)
            e.smtp_json = {"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"}
        self._db(smtp)

        self.assertEqual(asyncio.run(giro(datetime(2026, 11, 29, 15, 0))), {"PRIMA": 1})
        # stessa ora, nessuna segnatura: niente da fare
        self.assertEqual(asyncio.run(giro(datetime(2026, 11, 29, 15, 1))), {})
        # cambia solo la parte prima del filtro: invariata la notte dopo
        pagina["html"] = pagina["html"].replace("Oggi 29/11", "Oggi 30/11")
        self.assertEqual(asyncio.run(giro(datetime(2026, 11, 30, 2, 5))), {"INVARIATA": 1})
        self.assertEqual(asyncio.run(giro(datetime(2026, 11, 30, 3, 5))), {})  # già fatto stanotte
        # nuovo indice mensile: cambiata, email ai due destinatari
        pagina["html"] = pagina["html"].replace("</table>", "<tr><td>Novembre</td><td>101,6</td></tr></table>")
        self.assertEqual(c.post(f"{P}/monitor/{pid}/controlla", base_url=ENTE).status_code, 202)
        self.assertEqual(asyncio.run(giro(datetime(2026, 11, 30, 9, 0))), {"CAMBIATA": 1})
        v = [x for x in c.get(f"{P}/monitor", base_url=ENTE).get_json()["pagine"] if x["id"] == pid][0]
        self.assertEqual((v["ultimo_esito"], v["modifiche"]), ("CAMBIATA", 1))
        self.assertIn("+Novembre", v["differenze"])
        email = self._db(lambda db: db.scalars(select(NotificaEmail).where(NotificaEmail.origine == f"monitor:{pid}")))
        email = list(email)
        self.assertEqual(sorted(e.destinatario for e in email), ["rup@ausl.example.it", "tecnico@ausl.example.it"])
        self.assertIn("Indici ISTAT", email[0].oggetto)
        # sito irraggiungibile: errore registrato, impronta conservata
        pagina["html"] = None
        self.assertEqual(asyncio.run(giro(datetime(2026, 12, 1, 2, 30))), {"ERRORE": 1})
        # sospesa: niente controllo e "Controlla ora" rifiutato
        self.assertFalse(c.put(f"{P}/monitor/{pid}", base_url=ENTE, json={"attiva": False}).get_json()["attiva"])
        self.assertEqual(c.post(f"{P}/monitor/{pid}/controlla", base_url=ENTE).status_code, 409)
        self.assertEqual(asyncio.run(giro(datetime(2026, 12, 2, 2, 30))), {})
        self.assertEqual(c.delete(f"{P}/monitor/{pid}", base_url=ENTE).status_code, 204)

    def test_5b_monitor_indirizzi_interni(self):
        """Protezione SSRF del Monitor (common/rete.py): indirizzo interno rifiutato all'inserimento
        e alla modifica (400 con messaggio chiaro); reindirizzamento verso la rete interna bloccato
        dal worker senza contattarla; «Controlla ora» rifiutato per una pagina interna già salvata."""
        import httpx
        from sqlalchemy.ext.asyncio import async_sessionmaker
        from unittest import mock

        from common import rete

        c = self._client()
        for url in ("http://127.0.0.1:8000/admin", "http://10.0.0.1/", "http://169.254.169.254/latest/meta-data",
                    "http://localhost:3306/", "http://[::1]/"):
            r = c.post(f"{P}/monitor", base_url=ENTE, json={"titolo": "Interna", "url": url})
            self.assertEqual(r.status_code, 400, url)
            self.assertIn("rete interna", r.get_json()["detail"])
        with mock.patch.object(rete, "_host_pubblico", side_effect=lambda h, p: h == "convenzioni.example.it"):
            r = c.post(f"{P}/monitor", base_url=ENTE, json={"titolo": "Convenzioni",
                                                           "url": "https://convenzioni.example.it/listino"})
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            pid = r.get_json()["id"]
            self.assertEqual(c.put(f"{P}/monitor/{pid}", base_url=ENTE, json={"url": "http://10.0.0.7/x"}).status_code, 400)

            chieste = []
            for interno in ("http://127.0.0.1:15672/api/", "http://10.1.2.3/", "http://169.254.169.254/latest/meta-data"):
                chieste.clear()

                def risposta(req, interno=interno):
                    chieste.append(str(req.url))
                    return httpx.Response(302, headers={"Location": interno})

                async def giro():
                    motore = create_async_engine(self.url)
                    try:
                        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                            return await monitor.controlla_dovute(async_sessionmaker(motore, expire_on_commit=False), http,
                                                                  datetime(2026, 12, 6, 10, 0))  # fmt: skip
                    finally:
                        await motore.dispose()

                self.assertEqual(c.post(f"{P}/monitor/{pid}/controlla", base_url=ENTE).status_code, 202)
                self.assertEqual(asyncio.run(giro()), {"ERRORE": 1}, interno)
                self.assertEqual(chieste, ["https://convenzioni.example.it/listino"])  # l'interno non è contattato
                v = [x for x in c.get(f"{P}/monitor", base_url=ENTE).get_json()["pagine"] if x["id"] == pid][0]
                self.assertIn("non consentito", v["ultimo_errore"])

        # pagina interna salvata prima del controllo (06/12/2026): «Controlla ora» rifiutato
        async def interna(db):
            p = await db.get(monitor.PaginaMonitorata, pid)
            p.url = "http://127.0.0.1/"
        self._db(interna)
        self.assertEqual(c.post(f"{P}/monitor/{pid}/controlla", base_url=ENTE).status_code, 400)
        self.assertEqual(c.delete(f"{P}/monitor/{pid}", base_url=ENTE).status_code, 204)

    def test_6_testo_visibile(self):
        t = monitor.testo_visibile("<style>p{}</style><p>Uno &amp; due</p><div>  tre\n quattro </div>")
        self.assertEqual(t, "Uno & due\ntre\nquattro")
        self.assertEqual(monitor.applica_filtro("a\nIndici\nb", "indici"), "Indici\nb")
        self.assertEqual(monitor.destinatari("a@b.it; c@d.it\n"), ["a@b.it", "c@d.it"])


    def test_7_server_mcp(self):
        """Elenco, chiave cifrata mai restituita, attivazione solo con indirizzo, prova con un server
        MCP finto (stretta di mano classica e SSE; chiave inviata nell'intestazione), errore di accesso,
        server aggiunti eliminabili e predefiniti no."""
        import json as _json

        import httpx
        from routers import archivi as r_archivi

        c = self._client()
        server = {s["codice"]: s for s in c.get(f"{P}/mcp", base_url=ENTE).get_json()["server"]}
        z, a = server["zornade"], server["anac"]
        self.assertFalse(z["chiave_impostata"])
        self.assertEqual(c.put(f"{P}/mcp/{a['id']}", base_url=ENTE, json={"attivo": True}).status_code, 422)
        v = c.put(f"{P}/mcp/{z['id']}", base_url=ENTE, json={"chiave": "zrn_segreta", "attivo": True}).get_json()
        self.assertTrue(v["chiave_impostata"] and v["attivo"])
        self.assertNotIn("zrn_segreta", _json.dumps(c.get(f"{P}/mcp", base_url=ENTE).get_json()))
        salvata = self._db(lambda db: db.get(ServerMcp, z["id"]))
        self.assertNotIn("zrn_segreta", salvata.segreto_cifrato)

        visti = []

        def finto(req: httpx.Request):
            visti.append(req)
            if req.headers.get("x-api-key") != "zrn_segreta":
                return httpx.Response(401)
            m = _json.loads(req.content) if req.content else {}
            if m.get("method") == "initialize":
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                    "protocolVersion": "2025-06-18", "serverInfo": {"name": "zornade", "version": "2"}}},
                    headers={"mcp-session-id": "s1"})
            if m.get("method") == "tools/list":
                corpo = _json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [
                    {"name": "zornade_parcel_search", "description": "Particelle per comune e foglio"}]}})
                return httpx.Response(200, text=f"event: message\ndata: {corpo}\n\n",
                                      headers={"content-type": "text/event-stream"})
            return httpx.Response(202)

        r_archivi._HTTP_MCP = httpx.AsyncClient(transport=httpx.MockTransport(finto))
        try:
            v = c.post(f"{P}/mcp/{z['id']}/prova", base_url=ENTE).get_json()
            self.assertEqual(v["ultimo_esito"], "OK", v["ultimo_messaggio"])
            self.assertEqual([t["nome"] for t in v["strumenti"]], ["zornade_parcel_search"])
            self.assertIn("zornade 2: 1 strumenti", v["ultimo_messaggio"])
            self.assertTrue(any(q.headers.get("mcp-session-id") == "s1" for q in visti))
            # chiave sbagliata: errore di accesso registrato
            c.put(f"{P}/mcp/{z['id']}", base_url=ENTE, json={"chiave": "zrn_sbagliata"})
            v = c.post(f"{P}/mcp/{z['id']}/prova", base_url=ENTE).get_json()
            self.assertEqual(v["ultimo_esito"], "ERRORE")
            self.assertIn("Accesso negato", v["ultimo_messaggio"])
        finally:
            r_archivi._HTTP_MCP = None
        # chiave tolta
        self.assertFalse(c.put(f"{P}/mcp/{z['id']}", base_url=ENTE, json={"chiave": ""}).get_json()["chiave_impostata"])
        # aggiunto ed eliminato; predefinito non eliminabile; il redattore non configura
        n = c.post(f"{P}/mcp", base_url=ENTE, json={"codice": "interno", "nome": "Server interno",
                                                   "url": "http://mcp.interno:8000/mcp"})
        self.assertEqual(n.status_code, 201, n.get_data(as_text=True))
        self.assertEqual(c.delete(f"{P}/mcp/{z['id']}", base_url=ENTE).status_code, 409)
        self.assertEqual(self._client("utente").put(f"{P}/mcp/{n.get_json()['id']}", base_url=ENTE,
                                                    json={"attivo": True}).status_code, 403)
        self.assertEqual(c.delete(f"{P}/mcp/{n.get_json()['id']}", base_url=ENTE).status_code, 204)


if __name__ == "__main__":
    unittest.main()
