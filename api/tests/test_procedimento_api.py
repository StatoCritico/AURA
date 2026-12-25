"""API di Procedimento, corrispondenza e protocollo: permessi, fasi e scelte, attività, economico, certificato, collegamenti, file,
impostazioni del protocollo (il segreto non esce mai).
    cd api/tests && python test_procedimento_api.py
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

from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common import testi_documenti as td  # noqa: E402
from common.config import Settings  # noqa: E402
from common.corrispondenza import aggiorna as A  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, ModelloAtto, TipologiaAtto, User  # noqa: E402
from common.modelli import leggi_modello  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.tests import protocollo_finto as PF  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, ConverterFinto, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://proc.example.it"
P = "/api/v1/procedimento"


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.radice)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        scrivi(cls.radice, f"{C1}/01_Istruttoria/Modulo RUP 2025-03-01.pdf", b"%PDF-1.4 modulo")
        scrivi(cls.radice, f"{C1}/54_Ultimazione/Certificato ultimazione 2025-09-30.pdf", b"%PDF-1.4 fine")
        scrivi(cls.radice, f"{C1}/00_Corrisp/Lettera.txt", "Azienda USL della Costa\nProt. 2026/0001000/P del 02/03/2026\nSpett.le Ditta\nOggetto: Richiesta")
        scrivi(cls.radice, f"{C1}/09_Atto/vecchia.txt", "cartella v04")
        from main import create_app

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            S = async_sessionmaker(motore, expire_on_commit=False)
            async with S() as db:
                ente = Ente(codice="ausl", nome="Azienda USL della Costa", dati_json={}, moduli_json=["redazione"])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="proc.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                for nome, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("tecnico", "TECNICI", None), ("lettore", "VISITATORI", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                await db.flush()
                for g in ("RUP", "TECNICI"):
                    await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce.like("procedimento.%")).values(permesso=G.USA))
                db.add(TipologiaAtto(codice="CERTIFICATO", descrizione="Certificato"))
                sorgente = (RADICE / "pacchetto/aura_certificati/modelli/aura_certificato_regolare_esecuzione.yaml").read_text()
                m = leggi_modello(sorgente)
                cls.modello = ModelloAtto(ente_id=ente.id, codice=m.definizione.codice, titolo=m.definizione.titolo, provvedimento=m.definizione.provvedimento,
                                          tipologia_atto="CERTIFICATO", definizione_json=m.definizione.model_dump(mode="json", by_alias=True), sorgente=sorgente)  # fmt: skip
                db.add(cls.modello)
                await db.execute(text("UPDATE contratti SET natura='lavori', importo=90000, importo_base=100000, cup='J91B25000010005' WHERE id=1"))
                await db.execute(text("UPDATE contratti SET cup='J91B25000010005' WHERE id=4"))
                await db.commit()
            await td.Indicizzatore(S, S, ConverterFinto(), td.Impostazioni(), ente_dati="ausl").giro()
            await A.Ricostruzione(S, S, ente_archivio="ausl").giro()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=2, rabbitmq_url="amqp://n:n@127.0.0.1:1/",
            chiave_cifratura="chiave-di-prova-dei-segreti"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def c(self, utente="admin"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(percorso, base_url=ENTE, **k)
            self.assertEqual(r.status_code, atteso, r.get_data(as_text=True)[:600])
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def test_1_fasi(self):
        a = self.c()
        r = a("get", f"{P}/1/fasi")
        f = {x["codice"]: x for x in r["fasi"]}
        self.assertEqual((r["affidamento"]["codice"], r["affidamento"]["natura"], r["affidamento"]["procedura"]), ("36/2023", "lavori", "diretto"))
        self.assertEqual([f[k]["stato"] for k in ("01", "54", "20", "05", "91")], ["FATTA", "FATTA", "SALTATA", "NON_NECESSARIA", "DA_FARE"])
        self.assertEqual((f["01"]["cartella_creata"], f["20"]["cartella_creata"], f["00"]["corrispondenza"]), (True, False, 1))
        self.assertIn("09_Atto", r["avvisi"][0])
        a("put", f"{P}/1/fasi/20", 422, json={"necessaria": False})  # senza motivo
        d = a("put", f"{P}/1/fasi/20", json={"necessaria": False, "motivo": "Controlli fatti per l'accordo quadro"})
        self.assertEqual((d["fase"]["stato"], d["fase"]["motivo_scelta"]), ("NON_NECESSARIA", "Controlli fatti per l'accordo quadro"))
        self.assertEqual(a("put", f"{P}/1/fasi/20", json={})["fase"]["stato"], "SALTATA")
        a("post", f"{P}/1/fasi/20/cartella", 201)
        self.assertTrue(list((self.radice / C1).glob("20_Controlli")))
        d = a("get", f"{P}/1/fasi/54")
        self.assertEqual(d["documenti"][0]["nome"], "Certificato ultimazione 2025-09-30.pdf")
        x = a("get", f"{P}/1/file", query_string={"percorso": d["documenti"][0]["percorso"]})
        self.assertTrue(x.data.startswith(b"%PDF") and x.headers["Content-Disposition"].startswith("inline"))
        a("get", f"{P}/1/file", 422, query_string={"percorso": "../../../etc/passwd"})
        a("get", f"{P}/1/file", 404, query_string={"percorso": "/etc/passwd"})
        a("get", f"{P}/999/fasi", 404)

    def test_1b_scelta_solo_lavori(self):
        a = self.c()
        tutti = a("get", f"{P}/contratti")
        self.assertEqual({c["id"] for c in tutti if c["lavori"]}, {"1", "5"})  # natura scritta, o categoria L
        self.assertGreater(len(tutti), 2)  # gli altri restano per aprirli dai collegamenti
        base = "/api/v1/contabilita/contratti"
        self.assertEqual({c["id"] for c in a("get", base, query_string={"lavori": "1"})["contratti"]}, {1, 5})
        self.assertGreater(len(a("get", base)["contratti"]), 2)  # Contabilità: tutti

    def test_2_permessi(self):
        paolo, tecnico, lettore = self.c("paolo"), self.c("tecnico"), self.c("lettore")
        self.assertTrue(paolo("get", f"{P}/1/fasi")["modificabile"])
        self.assertFalse(paolo("get", f"{P}/5/fasi")["modificabile"])
        paolo("put", f"{P}/5/fasi/20", 403, json={"completata": True})
        tecnico("put", f"{P}/1/fasi/20", 403, json={"completata": True})  # «Usa», ma non è un suo contratto
        lettore("put", f"{P}/1/fasi/20", 403, json={"completata": True})
        self.assertEqual(tecnico("get", f"{P}/1/fasi/00")["corrispondenza"], [])
        self.assertTrue(any("propri contratti" in x for x in tecnico("get", f"{P}/1/attivita")["avvisi"]))
        lettore("get", f"{P}/1/file", 403, query_string={"percorso": "00_Corrisp/Lettera.txt"})  # non PDF: scaricamento
        for p in ("impostazioni",):
            paolo("get", f"/api/v1/protocollo/{p}", 403)

    def test_3_attivita_e_corrispondenza(self):
        a = self.c()
        r = a("get", f"{P}/1/attivita")
        tipi = [x["tipo"] for x in r["attivita"]]
        self.assertEqual(tipi.count("corrispondenza"), 1)
        self.assertFalse([x for x in r["attivita"] if x["tipo"] == "documento" and "Lettera" in x["titolo"]])  # non due volte
        self.assertIn("documento", tipi)
        e = a("get", "/api/v1/corrispondenza", query_string={"contratto_id": "1"})
        self.assertEqual((e["righe"][0]["protocollo"], e["righe"][0]["verso"], e["protocollo_attivo"]), ("1000/2026", "U", False))
        i, doc = e["righe"][0]["id"], e["righe"][0]["documenti"][0]["id"]
        self.assertEqual(a("get", f"/api/v1/corrispondenza/documenti/{doc}/file").data[:7], b"Azienda")
        self.c("tecnico")("get", f"/api/v1/corrispondenza/documenti/{doc}/file", 404)
        x = a("put", f"/api/v1/corrispondenza/{i}", json={"corrispondente": "Ditta Rossi", "nota": "=1+1"})
        self.assertEqual((x["corrispondente"], x["corretta"]), ("Ditta Rossi", ["corrispondente"]))
        testo = a("get", "/api/v1/corrispondenza", query_string={"contratto_id": "1", "formato": "csv"}).data.decode("utf-8-sig")
        self.assertIn("'=1+1", testo)
        self.assertEqual(a("put", f"/api/v1/corrispondenza/{i}", json={"ripristina": True})["corretta"], [])
        a("put", f"/api/v1/corrispondenza/{i}", json={"esclusa": True})
        self.assertEqual(a("get", "/api/v1/corrispondenza", query_string={"contratto_id": "1"})["righe"], [])
        a("put", f"/api/v1/corrispondenza/{i}", json={"esclusa": False})

    def test_4_economico(self):
        a = self.c()
        a("post", f"{P}/1/economico/voci", 201, json={"tipo": "variante", "importo": "10000.00", "data": "2025-06-01"})
        a("post", f"{P}/1/economico/voci", 422, json={"tipo": "pagamento", "importo": "-1"})
        r = a("post", f"{P}/1/economico/voci", 201, json={"tipo": "pagamento", "importo": "60000", "numero": "1"})
        self.assertEqual((r["riepilogo"]["importo_aggiornato"], r["riepilogo"]["da_pagare"], r["riepilogo"]["ribasso"]), (100000.0, 40000.0, 10.0))
        self.c("paolo")("delete", f"{P}/5/economico/voci/{r['voci'][0]['id']}", 403)
        a("delete", f"{P}/4/economico/voci/{r['voci'][0]['id']}", 404)  # di un altro contratto

    def test_5_certificato(self):
        a = self.c()
        r = a("get", f"{P}/1/certificato")
        self.assertEqual((r["certificato"]["tipo"], r["certificato"]["fase"], r["scelta_ammessa"]), ("cre", "91", True))
        self.assertEqual(r["proposte"]["data_ultimazione"]["data"], "2025-09-30")
        self.assertEqual([(m["codice"], m["adatto"]) for m in r["modelli"]], [("AURA_CERTIFICATO_REGOLARE_ESECUZIONE", True)])
        a("put", f"{P}/1/certificato", 422, json={"data_consegna": "2025-10-01", "data_ultimazione": "2025-09-30"})
        r = a("put", f"{P}/1/certificato", json={"data_consegna": "2025-04-01", "data_ultimazione": "2025-09-30", "importo_finale": "99000.00"})
        self.assertEqual((r["certificato"]["scadenza"], r["importo_finale"]), ("2025-12-30", 99000.0))
        r = a("put", f"{P}/1/certificato", json={"tipo_certificato": "collaudo"})
        self.assertEqual((r["certificato"]["tipo"], r["certificato"]["scadenza"]), ("collaudo", "2026-03-30"))
        self.assertIn("Collaudatore", [x["nome"] for x in r["controlli"]])
        r = a("put", f"{P}/1/certificato", json={"tipo_certificato": None})
        m = r["modelli"][0]
        b = a("post", "/api/v1/bozze", 201, json={"modello_id": m["id"], "contratto_id": "1", "fase_id": m["fase_id"]})
        testo = str(b)
        for atteso in ("99.000,00", "2025-09-30", "2025-04-01"):
            self.assertIn(atteso, testo)
        self.assertEqual(len(a("get", f"{P}/1/certificato")["bozze"]), 1)

    def test_6_collegamenti(self):
        a = self.c()
        r = a("get", f"{P}/1/collegamenti")
        self.assertTrue(r["lavori"])
        ruoli = {x["codice"]: x for x in r["ruoli"]}
        self.assertEqual(ruoli["DLL"]["regola"]["esito"], "NECESSARIA")
        cand = a("get", f"{P}/1/collegamenti/candidati")
        self.assertEqual((cand[0]["id"], cand[0]["stesso_cup"]), ("4", True))
        prima = len(ruoli["PROG"]["incarichi"])
        nuovo = {"tipo_ruolo": ruoli["PROG"]["nome"], "contratto_id": 4}
        r = a("post", f"{P}/1/collegamenti", 201, json=nuovo)
        suoi = next(x for x in r["ruoli"] if x["codice"] == "PROG")["incarichi"]
        self.assertEqual(len(suoi), prima + 1)
        a("post", f"{P}/1/collegamenti", 409, json=nuovo)
        a("post", f"{P}/1/collegamenti", 422, json={"tipo_ruolo": "Progettista"})
        a("post", f"{P}/4/collegamenti", 409, json={"tipo_ruolo": "Progettista", "collega": "Bianchi"})  # non è un contratto di lavori
        self.assertIn("1", [x["contratto_id"] for x in a("get", f"{P}/4/collegamenti")["serviti"]])
        a("delete", f"{P}/5/collegamenti/{suoi[-1]['id']}", 404)
        a("delete", f"{P}/1/collegamenti/{suoi[-1]['id']}", 204)

    def test_7_protocollo(self):
        from routers import corrispondenza as router

        a = self.c()
        f = PF.Finto([PF.documento(2026, 1000, "2026-03-02T09:00:00", "P", "Richiesta", ["DITTA"]), PF.documento(2026, 77, "2026-01-02T09:00:00", "A", "Pratica personale", ["ROSSI"])])
        vecchio, router.CREA_PROTOCOLLO = router.CREA_PROTOCOLLO, f.crea
        self.addCleanup(setattr, router, "CREA_PROTOCOLLO", vecchio)
        B = "/api/v1/protocollo"
        a("get", f"{B}/cerca", 409, query_string={"anno": 2026, "numero": 77})
        r = a("get", f"{B}/cerca", query_string={"anno": 2026, "numero": 1000})  # protocollo spento: la lettera viene dalle cartelle
        self.assertEqual((len(r["corrispondenza"]), r["registrazione"]), (1, None))
        self.assertIn("non è attivo", r["avviso"])
        a("put", f"{B}/impostazioni", 422, json={"url": "http://x/y?CID=segreto"})
        a("put", f"{B}/impostazioni", 409, json={"attivo": True})
        r = a("put", f"{B}/impostazioni", json={"url": PF.URL + "?wsdl", "utente": "u", "ruolo": "r", "cid": "!u/segretissima@x"})
        self.assertEqual((r["url"], r["cid_impostato"]), (PF.URL, True))
        self.assertNotIn("segretissima", str(r) + str(a("get", f"{B}/impostazioni")))
        r = a("post", f"{B}/prova", json={"anno": 2026, "numero": 77})
        self.assertEqual((r["ok"], r["numero"]), (True, {"trovato": True, "data": "2026-01-02", "verso": "E"}))
        self.assertEqual(f.collegamento.cid, "!u/segretissima@x")
        self.assertTrue(a("put", f"{B}/impostazioni", json={"attivo": True})["attivo"])
        self.assertEqual(a("get", f"{B}/cerca", query_string={"anno": 2026, "numero": 77})["registrazione"]["oggetto"], "Pratica personale")
        r = self.c("paolo")("get", f"{B}/cerca", query_string={"anno": 2026, "numero": 77})  # 24/12/2026: cercano tutti, non solo Admin e Amministrativi
        self.assertEqual((r["registrazione"]["oggetto"], r["corrispondenza"]), ("Pratica personale", []))
        self.assertEqual(len(self.c("paolo")("get", f"{B}/cerca", query_string={"anno": 2026, "numero": 1000})["corrispondenza"]), 1)
        f.operazioni = ("AltroServizio",)
        r = a("post", f"{B}/prova", json={})
        self.assertFalse(r["ok"])
        self.assertIn("AltroServizio", r["errore"])


if __name__ == "__main__":
    unittest.main()
