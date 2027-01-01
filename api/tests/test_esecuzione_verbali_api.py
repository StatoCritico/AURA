"""API di Procedimento → Esecuzione → Verbali e ordini: permessi, numeri, registrazione e annullamento, termini, file, documento, scheda CRE.
    cd api/tests && python test_esecuzione_verbali_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common import odt  # noqa: E402
from common.bim.modelli import BimGiornale  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contratti.modelli import OrdineLavoro  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://verbali.example.it"
B = "/api/v1/esecuzione/verbali"
PDF = b"%PDF-1.4 verbale"


class Api(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.radice = Path(self.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(self.radice)
        scrivi(self.radice, f"{C1}/01_Istruttoria/Modulo.pdf", PDF)
        url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as s:
                ente = Ente(codice="ausl", nome="Azienda USL di Esempio", dati_json={}, moduli_json=["redazione"])
                s.add(ente)
                await s.flush()
                s.add(EnteDominio(dominio="verbali.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(s, ente.id)
                for nome, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("lettore", "TECNICI", None), ("fuori", "VISITATORI", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                    G.assegna(u, gruppi[gruppo])
                    s.add(u)
                await s.flush()
                for g, p in (("RUP", G.USA), ("TECNICI", G.MOSTRA), ("VISITATORI", G.INATTIVO)):
                    await s.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce.like("procedimento.%")).values(permesso=p))
                await s.execute(text("UPDATE contratti SET natura='lavori', importo=90000, dec_nome='Ing. Mario Verdi' WHERE id=1"))
                self.odl = OrdineLavoro(ente_id=ente.id, contratto_id=1, numero=3, oggetto="Copertura")
                self.pagina = BimGiornale(ente_id=ente.id, contratto_id=1, data=date(2026, 1, 7), progressivo=4)
                s.add_all([self.odl, self.pagina])
                await s.commit()
                self.odl, self.pagina = self.odl.id, self.pagina.id
            await motore.dispose()

        from main import create_app  # prima dei dati: registra tutte le tabelle

        asyncio.run(dati())

        self.app = create_app(Settings(secondo_fattore_amministratori=False, _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
                                       llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=1,
                                       rabbitmq_url="amqp://n:n@127.0.0.1:1/", chiave_cifratura="chiave-di-prova"))  # fmt: skip

    def tearDown(self):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        self.cartella.cleanup()

    def c(self, utente="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(f"{B}{percorso}", base_url=ENTE, **k)
            self.assertEqual(r.status_code, atteso, r.get_data()[:900])
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def nuovo(self, a, atteso=201, registra=True, **campi):
        r = a("post", "/1/verbali", atteso, json={"tipo": "consegna", "modalita": "totale", "data": "2026-01-07", **campi})
        if atteso != 201 or not registra:
            return r if atteso != 201 else r["verbale"]
        v = r["verbale"]
        return a("post", f"/1/verbali/{v['id']}/registra", json={"versione": v["versione"]})["verbale"]

    def test_vuoto_e_permessi(self):
        a = self.c("lettore")
        r = a("get", "/1")
        self.assertEqual((r["verbali"], r["termini"]["scadenza"], r["contratto"]["lavori"], r["modificabile"]), ([], None, True, False))
        corpo = {"tipo": "altro", "data": "2026-01-07"}
        a("post", "/1/verbali", 403, json=corpo)
        a("post", "/1/componi", 403, json=corpo)
        a("put", "/1/durata", 403, json={"giorni": 10})
        a("put", "/testi/altro", 403, json={"testo": "x" * 30})
        self.c("fuori")("get", "/1", 403)
        paolo = self.c("paolo")
        self.assertTrue(paolo("get", "/1")["modificabile"])
        self.assertFalse(paolo("get", "/5")["modificabile"])  # si legge, ma non è suo
        paolo("post", "/5/verbali", 403, json=corpo)
        paolo("get", "/999", 404)
        paolo("post", "/1/verbali", 422, json={"tipo": "consegna", "data": "2026-01-07"})  # senza modalità
        paolo("post", "/1/verbali", 422, json={"tipo": "altro", "modalita": "totale", "data": "2026-01-07"})
        paolo("post", "/1/verbali", 422, json={"tipo": "altro"})

    def test_giro_completo(self):
        a = self.c("paolo")
        self.assertEqual(self.nuovo(a, numero=None, oggetto="Consegna")["numero"], 1)
        self.assertEqual(a("get", "/1")["termini"]["scadenza"], None)
        r = a("put", "/1/durata", json={"giorni": 100})
        self.assertEqual((r["termini"]["durata_giorni"], r["termini"]["scadenza"]), (100, "2026-04-17"))
        a("put", "/1/durata", 409, json={"giorni": 120})  # c'è già: si cambia nel contratto
        self.nuovo(a, tipo="sospensione", data="2026-02-01", motivo="Gelo")
        self.assertEqual(a("get", "/1")["termini"]["sospeso_dal"], "2026-02-01")
        v = self.nuovo(a, tipo="ripresa", modalita=None, data="2026-02-11")
        self.assertTrue(v["sospensione_id"])  # l'unica aperta
        self.nuovo(a, tipo="proroga", modalita=None, data="2026-03-01", giorni=20)
        u = self.nuovo(a, tipo="ultimazione", modalita=None, data="2026-05-20")
        r = a("get", "/1")
        t = r["termini"]
        self.assertEqual((t["giorni_sospensione"], t["giorni_proroga"], t["scadenza"], t["ultimazione"], t["giorni"]), (10, 20, "2026-05-17", "2026-05-20", -3))
        self.assertTrue(any("3 giorni dopo la scadenza" in c["testo"] for c in r["controlli"]))
        self.assertEqual({v["fase"] for v in r["verbali"]}, {"47", "53", "52", "54"})
        # la scheda CRE e collaudo: si propone, non si scrive da soli
        self.assertEqual({x["campo"] for x in r["da_riportare"]}, {"data_consegna", "data_ultimazione", "giorni_sospensione", "giorni_proroga"})
        scelti = [{k: x[k] for k in ("campo", "attuale", "proposto")} for x in r["da_riportare"]]
        a("post", "/1/riporta", 409, json={"campi": [scelti[0] | {"attuale": "2026-01-01"}]})
        r = a("post", "/1/riporta", json={"campi": scelti})
        self.assertEqual(r["da_riportare"], [])
        # annullato: resta nell'elenco con il motivo, non conta più, e il numero è usato
        a("post", f"/1/verbali/{u['id']}/annulla", 422, json={"versione": u["versione"], "motivo": " "})
        a("post", f"/1/verbali/{u['id']}/annulla", 409, json={"versione": 1, "motivo": "Data sbagliata"})
        r = a("post", f"/1/verbali/{u['id']}/annulla", json={"versione": u["versione"], "motivo": "Data sbagliata"})
        self.assertEqual((r["verbale"]["stato"], r["termini"]["fonti"]["ultimazione"]), ("annullato", "scheda"))
        self.assertEqual(self.nuovo(a, tipo="ultimazione", modalita=None, data="2026-05-19")["numero"], 2)

    def test_bozze_numeri_e_conflitti(self):
        a = self.c("paolo")
        v = self.nuovo(a, registra=False, tipo="ordine_servizio", modalita=None, numero=7)
        r = self.nuovo(a, 409, tipo="ordine_servizio", modalita=None, numero=7)
        self.assertIn("n. 7 c'è già", r["detail"])
        self.assertEqual(self.nuovo(a, registra=False, tipo="ordine_servizio", modalita=None)["numero"], 8)
        corpo = {"tipo": "ordine_servizio", "data": "2026-01-08", "oggetto": "Pulizia", "versione": v["versione"]}
        w = a("put", f"/1/verbali/{v['id']}", json=corpo)["verbale"]
        self.assertEqual((w["numero"], w["oggetto"], w["versione"]), (7, "Pulizia", 2))
        a("put", f"/1/verbali/{v['id']}", 409, json=corpo)  # versione vecchia
        a("put", f"/1/verbali/{v['id']}", 409, json=corpo | {"versione": 2, "numero": 8})
        a("get", "/1")
        a("delete", f"/1/verbali/{v['id']}", 204)
        a("delete", f"/1/verbali/{v['id']}", 404)
        self.assertEqual(self.nuovo(a, tipo="ordine_servizio", modalita=None, numero=7)["stato"], "registrato")  # il numero è tornato libero
        reg = a("get", "/1")["verbali"]
        reg = next(x for x in reg if x["numero"] == 7)
        a("delete", f"/1/verbali/{reg['id']}", 409)
        a("put", f"/1/verbali/{reg['id']}", 409, json=corpo | {"versione": reg["versione"]})
        a("put", f"/5/verbali/{reg['id']}", 403, json=corpo)
        self.c()("get", f"/5/verbali/{reg['id']}/file", 404)  # di un altro contratto

    def test_registrare_chiede_i_dati_del_conto(self):
        a = self.c("paolo")
        for tipo, modalita, pezzo in (("proroga", None, "giorni"), ("sospensione", "totale", "motivo")):
            v = self.nuovo(a, registra=False, tipo=tipo, modalita=modalita)
            self.assertIn(pezzo, a("post", f"/1/verbali/{v['id']}/registra", 422, json={"versione": 1})["detail"])
        s = self.nuovo(a, registra=False, tipo="sospensione", modalita="totale", data="2026-03-01")
        self.nuovo(a, 422, tipo="ripresa", modalita=None, data="2026-02-01", sospensione_id=s["id"])
        self.nuovo(a, 422, tipo="ripresa", modalita=None, data="2026-04-01", sospensione_id="non-esiste")

    def test_file_firmato(self):
        a, lettore = self.c("paolo"), self.c("lettore")
        v = self.nuovo(a, modalita="urgenza", motivo="Infiltrazioni")
        p = f"/1/verbali/{v['id']}/file"

        def manda(contenuto, nome, atteso=200, chi=a):
            return chi("post", p, atteso, data={"file": (io.BytesIO(contenuto), nome)}, content_type="multipart/form-data")

        a("get", p, 404)
        manda(b"MZ programma", "verbale.exe", 422)
        manda(b"testo", "verbale.pdf", 422)
        manda(b"", "verbale.pdf", 422)
        manda(PDF + b"x" * (1024 * 1024), "grande.pdf", 422)
        manda(PDF, "verbale.p7m", 422)
        manda(PDF, "verbale.pdf", 403, lettore)
        r = manda(PDF, "../../verbale.pdf")
        self.assertEqual(r["verbale"]["firmato"], "2026-01-07 Consegna in via d urgenza n 1 firmato.pdf")
        self.assertEqual([x.read_bytes() for x in (self.radice / C1 / "47_Consegna").iterdir()], [PDF])
        manda(PDF, "verbale.pdf", 409)
        manda(PDF + b" bis", "verbale.pdf")
        self.assertEqual(len(list((self.radice / C1 / "47_Consegna").iterdir())), 2)  # il vecchio resta
        x = lettore("get", p)
        self.assertTrue(x.data.endswith(b"bis") and x.headers["Content-Disposition"].startswith("inline"))
        manda(b"\xff\xd8\xff scansione", "foto.jpg")
        lettore("get", p, 403)  # non è un PDF: chiede «Usa»
        self.assertTrue(a("get", p).data.startswith(b"\xff\xd8"))

    def test_componi_e_documento(self):
        a = self.c("paolo")
        a("put", "/1/durata", json={"giorni": 100})
        self.nuovo(a)
        self.nuovo(a, tipo="sospensione", data="2026-02-01", motivo="Gelo")
        x = {"tipo": "ripresa", "data": "2026-02-11", "riferimento": "nota del 10/02/2026", "firmatari": [{"ruolo": "Impresa", "nome": "Anna Neri"}]}
        r = a("post", "/1/componi", json=x)
        for pezzo in ("Ing. Mario Verdi", "Anna Neri", "dal 01/02/2026", "durata 10 giorni", "termine contrattuale è il 27/04/2026", "nota del 10/02/2026", "[[luogo]]"):
            self.assertIn(pezzo, r["testo"])
        self.assertEqual(len(a("get", "/1")["verbali"]), 2)  # componi non salva
        v = self.nuovo(a, registra=False, **x, testo=r["testo"], modalita=None)
        self.assertGreater(v["da_completare"], 0)
        doc = a("get", f"/1/verbali/{v['id']}/documento?formato=odt").data
        scritto = odt.estrai_testo(doc)
        for pezzo in ("Verbale di ripresa dei lavori", "Impresa: Anna Neri", "Numero 1 del 11/02/2026"):
            self.assertIn(pezzo, scritto)
        a("get", f"/1/verbali/{v['id']}/documento?formato=exe", 422)
        a("get", f"/1/verbali/{v['id']}/documento?formato=docx", 502)  # senza il servizio di conversione
        self.c("lettore")("get", f"/1/verbali/{v['id']}/documento?formato=odt", 403)
        r = a("post", f"/1/verbali/{v['id']}/archivia", json={"formato": "odt"})
        self.assertEqual(r["verbale"]["documento"], "2026-02-11 Ripresa n 1.odt")
        self.assertTrue((self.radice / C1 / "53_Sospensioni" / "2026-02-11 Ripresa n 1.odt").is_file())
        vuoto = self.nuovo(a, registra=False, tipo="altro", modalita=None)
        a("get", f"/1/verbali/{vuoto['id']}/documento?formato=odt", 422)

    def test_testo_dell_ente(self):
        a = self.c("paolo")
        a("put", "/testi/inventato", 404, json={"testo": "x" * 30})
        a("put", "/testi/altro", 422, json={"testo": "Con un {{segnaposto_ignoto}} dentro"})
        a("put", "/testi/altro", json={"testo": "Testo nostro del {{giorno}}: {{fatti}}"})
        r = a("post", "/1/componi", json={"tipo": "altro", "data": "2026-02-11"})
        self.assertEqual((r["testo"], r["testo_ente"]), ("Testo nostro del 11/02/2026: [[fatti]]", True))
        self.assertFalse(a("delete", "/testi/altro")["testo_ente"])
        self.assertIn("letto, confermato", a("post", "/1/componi", json={"tipo": "altro", "data": "2026-02-11"})["testo"])

    def test_giornale_e_ordine_di_lavoro(self):
        a = self.c()
        self.assertEqual(a("get", "/1/giornale?data=2026-01-07")["pagina"]["numero"], 4)
        self.assertIsNone(a("get", "/1/giornale?data=2026-01-08")["pagina"])
        a("get", "/1/giornale?data=ieri", 422)
        self.nuovo(a, 422, data="2026-01-08", giornale_id=self.pagina)
        v = self.nuovo(a, giornale_id=self.pagina, ordine_id=self.odl, giorni=30)
        self.assertEqual((v["giornale"], v["ordine"]), (4, "OdL 03"))
        r = a("get", "/1")
        self.assertIsNone(r["termini"]["consegna"])  # il verbale dell'OdL non vale per il contratto
        self.assertEqual(r["termini_ordini"][self.odl]["scadenza"], "2026-02-06")
        self.nuovo(a, 422, ordine_id="altro")


if __name__ == "__main__":
    unittest.main()
