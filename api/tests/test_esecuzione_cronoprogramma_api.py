"""API del cronoprogramma: versioni e vigente, attività e legami, permessi, 409, computo, sospensioni, economia, file.
    cd api/tests && python test_esecuzione_cronoprogramma_api.py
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
from unittest.mock import patch

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import BozzaComputo, Certificato, Sal  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.esecuzione import cronoprogramma as C  # noqa: E402
from common.esecuzione import cronoprogramma_file as F  # noqa: E402
from common.esecuzione.termini import Termini  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.patrimonio import fogli  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://crono.example.it"
U = "/api/v1/esecuzione/cronoprogramma"


def termini(**k):
    async def finti(_db, _ente, _contratto):
        return Termini(**k)

    return patch("common.esecuzione.termini.termini", finti)


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.radice)
        scrivi(cls.radice, f"{C1}/01_Istruttoria/x.txt", "x")
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        from main import create_app

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                ente, altro = Ente(codice="esempio", nome="Azienda USL di Esempio", dati_json={}, moduli_json=["redazione"]), Ente(codice="altro", nome="Altro", dati_json={}, moduli_json=[])
                db.add_all([ente, altro])
                await db.flush()
                cls.ente_id, cls.altro_id = ente.id, altro.id
                db.add(EnteDominio(dominio="crono.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                for nome, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("lettore", "TECNICI", None), ("fuori", "VISITATORI", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                await db.flush()
                for g, p in (("RUP", G.USA), ("TECNICI", G.MOSTRA), ("VISITATORI", G.INATTIVO)):
                    await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce == "procedimento.esecuzione").values(permesso=p))
                await db.execute(text("UPDATE contratti SET natura='lavori', importo=1000 WHERE id=1"))
                db.add(BozzaComputo(id="b1", ente_id=ente.id, contratto_id=1, prezzario_id="p", titolo="Computo", dati={"voci": [
                    {"codice": "A", "descrizione": "Scavo", "um": "mc", "prezzo": "10", "quantita": "50", "categoria": "Edili"},
                    {"codice": "S", "descrizione": "Ponteggio", "um": "mq", "prezzo": "1", "quantita": "100", "categoria": "Edili", "sicurezza": True},
                    {"codice": "B", "descrizione": "Quadro", "um": "cad", "prezzo": "200", "quantita": "2", "categoria": "Impianti"}]}))  # fmt: skip
                db.add(BozzaComputo(id="b5", ente_id=ente.id, contratto_id=5, prezzario_id="p", titolo="Di un altro contratto", dati={"voci": []}))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="esempio",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=1, rabbitmq_url="amqp://n:n@127.0.0.1:1/"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def c(self, utente="paolo"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(U + percorso, base_url=ENTE, **k)
            self.assertEqual(r.status_code, atteso, r.data[:600].decode("utf-8", "replace"))
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def nel_db(self, *righe, sql=None):
        async def fa():
            motore = create_async_engine(self.url)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                db.add_all(righe)
                r = (await db.execute(text(sql))).all() if sql and sql.upper().startswith("SELECT") else await db.execute(text(sql)) if sql else None
                await db.commit()
            await motore.dispose()
            return r

        return asyncio.run(fa())

    def nuova(self, c, contratto=1, **k):
        return c("post", f"/{contratto}/versioni", 201, json={"inizio": "2027-03-01", **k})

    def aggiungi(self, c, v, **k):
        return c("post", f"/versioni/{v['id']}/attivita", 201, json={"versione": v["versione"], **k})

    @staticmethod
    def riga(v, codice):
        return next(x for x in v["attivita"] if x["codice"] == codice)

    def test_attivita(self):
        c = self.c()
        c("post", "/1/versioni", 422, json={})
        c("post", "/1/versioni", 422, json={"inizio": "0227-03-01"})
        v = self.nuova(c, nome="Prova")
        self.assertEqual((v["stato"], v["attivita"], v["versione"]), ("preparazione", [], 1))
        v = self.aggiungi(c, v, nome="Scavi", durata=10, importo="1.234,50")
        v = self.aggiungi(c, v, nome="Getti", durata=5, predecessori="1", importo=100.25)
        v = self.aggiungi(c, v, nome="Fine", cardine=True, durata=None, predecessori="2+3")
        a, b, f = (self.riga(v, x) for x in "123")
        self.assertEqual((a["inizio"], a["fine"], b["inizio"], b["fine"], f["inizio"]), ("2027-03-01", "2027-03-10", "2027-03-11", "2027-03-15", "2027-03-18"))
        self.assertEqual((v["importo"], b["predecessori"], f["predecessori"], f["cardine"], a["critica"], v["versione"]), ("1334.75", "1", "2+3", True, True, 4))
        self.assertTrue(any("il contratto vale 1.000,00" in x for x in v["avvisi"]))
        vecchia = v["versione"]
        v = c("put", f"/attivita/{b['id']}", json={"versione": v["versione"], "inizio": "2027-03-05"})
        self.assertIn("I legami fanno cominciare «Getti» il 11/03/2027", v["messaggi"][0])
        v = c("put", f"/attivita/{b['id']}", json={"versione": v["versione"], "fissa": True})
        self.assertEqual((self.riga(v, "2")["inizio"], self.riga(v, "2")["fissa"]), ("2027-03-05", True))
        self.assertTrue(any("non rispetta il legame" in x for x in v["avvisi"]))
        v = c("put", f"/attivita/{b['id']}", json={"versione": v["versione"], "inizio": None, "fine": "2027-03-20"})
        self.assertEqual((self.riga(v, "2")["fissa"], self.riga(v, "2")["vincolo"], self.riga(v, "2")["durata"]), (False, None, 16))
        # richieste che non tornano: niente cambia
        r = c("put", f"/attivita/{a['id']}", 409, json={"versione": vecchia, "durata": 1})
        self.assertIn("collega", r["detail"])
        n = v["versione"]
        for corpo, pezzo in (({"predecessori": "3"}, "in tondo"), ({"predecessori": "99"}, "«99»"), ({"codice": "2"}, "già di"), ({"codice": ""}, "Il codice"), ({"nome": " "}, "nome"),
                             ({"fine": "2027-02-01"}, "La fine"), ({"importo": "abc"}, "Importo"), ({"importo": -5}, "importo"), ({"importo": "1e999999"}, "troppo grande"), ({"avanzamento": 101}, "0 a 100"),
                             ({"inizio": "0207-01-01"}, "anno"), ({"predecessori": "1"}, "sé stessa")):  # fmt: skip
            r = c("put", f"/attivita/{a['id']}", 422, json={"versione": n, **corpo})
            self.assertIn(pezzo, str(r["detail"]), corpo)
        c("put", f"/attivita/{a['id']}", 422, json={"versione": n, "durata": -1})
        self.assertEqual(c("get", f"/versioni/{v['id']}")["versione"], n)
        c("put", "/attivita/inesistente", 404, json={"versione": 1})
        # gruppi: «Getti» dentro «Scavi», che perde l'importo proprio
        v = c("post", f"/attivita/{b['id']}/sposta", json={"versione": n, "verso": "dentro"}, atteso=422)
        self.assertIn("in tondo", v["detail"])  # è legata a quella che diventerebbe il suo gruppo
        v = c("put", f"/attivita/{b['id']}", json={"versione": n, "predecessori": ""})
        v = c("post", f"/attivita/{b['id']}/sposta", json={"versione": v["versione"], "verso": "dentro"})
        self.assertIn("è diventata un gruppo", v["messaggi"][0])
        self.assertEqual((self.riga(v, "1")["gruppo"], self.riga(v, "1")["importo"], self.riga(v, "2")["livello"]), (True, "100.25", 1))
        x = c("post", f"/attivita/{b['id']}/sposta", json={"versione": v["versione"], "verso": "fuori"})
        self.assertIn("non è più un gruppo", x["messaggi"][0])
        self.assertEqual((self.riga(x, "1")["importo"], x["importo"]), (None, "100.25"))  # non si conta due volte
        v = c("post", f"/attivita/{b['id']}/sposta", json={"versione": x["versione"], "verso": "dentro"})
        r = c("put", f"/attivita/{a['id']}", 422, json={"versione": v["versione"], "durata": 3})
        self.assertIn("è un gruppo", r["detail"])
        c("post", f"/attivita/{a['id']}/sposta", 422, json={"versione": v["versione"], "verso": "su"})
        c("post", f"/versioni/{v['id']}/attivita", 409, json={"versione": v["versione"], "dopo_id": "sparita"})
        c("delete", f"/attivita/{a['id']}", 422)
        v = c("delete", f"/attivita/{a['id']}?versione={v['versione']}")
        self.assertEqual([x["codice"] for x in v["attivita"]], ["3"])
        self.assertIn("Attività tolte: 2. Tolto anche un legame", v["messaggi"][0])
        self.assertEqual(self.riga(v, "3")["predecessori"], "")
        v = c("put", f"/versioni/{v['id']}", json={"versione": v["versione"], "inizio": "2027-04-01", "nome": "Nuovo", "giorni_termini": 5})
        self.assertEqual((v["inizio"], v["nome"], self.riga(v, "3")["inizio"], v["giorni_termini"]), ("2027-04-01", "Nuovo", "2027-04-01", 5))
        c("put", f"/versioni/{v['id']}", 422, json={"versione": v["versione"], "nome": " "})
        c("put", f"/versioni/{v['id']}", 409, json={"versione": 1, "nome": "x"})

    def test_versioni(self):
        c = self.c("admin")
        v1 = self.aggiungi(c, self.nuova(c, 4, vigente=True), nome="A", durata=3)
        v1 = self.aggiungi(c, v1, nome="B", durata=3, predecessori="1")
        self.assertEqual(v1["stato"], "vigente")
        v2 = c("post", "/4/versioni", 201, json={"da": v1["id"], "tipo": "aggiornato"})
        self.assertEqual((v2["numero"], v2["inizio"], v2["stato"], [x["predecessori"] for x in v2["attivita"]]), (v1["numero"] + 1, "2027-03-01", "preparazione", ["", "1"]))
        self.assertFalse({x["id"] for x in v1["attivita"]} & {x["id"] for x in v2["attivita"]})
        c("post", f"/versioni/{v2['id']}/vigente", 409, json={"versione": 99})
        v2 = c("post", f"/versioni/{v2['id']}/vigente", json={"versione": v2["versione"]})
        c("post", f"/versioni/{v2['id']}/vigente", 409, json={"versione": v2["versione"]})
        e = c("get", "/4")
        self.assertEqual((e["vigente"], [x["stato"] for x in e["versioni"]]), (v2["id"], ["vigente", "superato"]))
        # la superata si legge e si copia, non si modifica
        self.assertFalse(c("get", f"/versioni/{v1['id']}")["modificabile"])
        a = v1["attivita"][0]["id"]
        c("put", f"/attivita/{a}", 409, json={"versione": v1["versione"], "durata": 9})
        c("delete", f"/versioni/{v1['id']}", 409)
        c("post", f"/versioni/{v1['id']}/vigente", 409, json={"versione": v1["versione"]})
        c("post", "/1/versioni", 404, json={"da": v1["id"]})  # di un altro contratto

        async def vigenti():
            motore = create_async_engine(self.url)
            async with async_sessionmaker(motore)() as db:
                r = await C.attivita_vigenti(db, self.ente_id, "4"), await C.attivita_vigenti(db, self.altro_id, "4"), await C.attivita_vigenti(db, self.ente_id, "2")
            await motore.dispose()
            return r

        mie, altrui, senza = asyncio.run(vigenti())
        self.assertEqual(([(x.codice, x.inizio, x.fine) for x in mie], altrui, senza), ([("1", date(2027, 3, 1), date(2027, 3, 3)), ("2", date(2027, 3, 4), date(2027, 3, 6))], [], []))
        c("delete", f"/versioni/{v2['id']}", 204)
        c("get", f"/versioni/{v2['id']}", 404)
        self.assertEqual(self.nuova(c, 4)["numero"], v2["numero"] + 1)  # il numero di una versione tolta non si riusa

    def test_permessi(self):
        c = self.c()
        v = self.aggiungi(c, self.nuova(c), nome="A", durata=3)
        a = v["attivita"][0]["id"]
        lettore, fuori = self.c("lettore"), self.c("fuori")
        self.assertFalse(lettore("get", "/1")["modificabile"])
        for x in (f"/versioni/{v['id']}", f"/versioni/{v['id']}/economia", f"/versioni/{v['id']}/spostamento", "/1/computi"):
            lettore("get", x)
            fuori("get", x, 403)
        fuori("get", "/1", 403)
        n = {"versione": v["versione"]}
        scritture = [("post", "/1/versioni", {"inizio": "2027-01-01"}), ("post", "/1/importa", {}), ("put", f"/versioni/{v['id']}", n), ("delete", f"/versioni/{v['id']}", {}),
                     ("post", f"/versioni/{v['id']}/vigente", n), ("post", f"/versioni/{v['id']}/attivita", n), ("put", f"/attivita/{a}", n), ("delete", f"/attivita/{a}?versione=1", {}),
                     ("post", f"/attivita/{a}/sposta", {**n, "verso": "su"}), ("post", f"/versioni/{v['id']}/computo", {**n, "origine": "bozza", "id": "b1"}),
                     ("post", f"/versioni/{v['id']}/spostamento", {"giorni": 3}), ("post", f"/versioni/{v['id']}/documento", {}), ("get", f"/versioni/{v['id']}/esporta", None),
                     ("get", "/modello", None)]  # fmt: skip
        for metodo, percorso, corpo in scritture:
            lettore(metodo, percorso, 403, **({"json": corpo} if corpo is not None else {}))
        # paolo ha «Usa» ma il contratto 5 non è suo: legge e non scrive
        self.assertFalse(c("get", "/5")["modificabile"])
        c("post", "/5/versioni", 403, json={"inizio": "2027-01-01"})
        altrui = self.aggiungi(self.c("admin"), self.nuova(self.c("admin"), 5), nome="A", durata=3)
        n = {"versione": altrui["versione"]}
        self.assertFalse(c("get", f"/versioni/{altrui['id']}")["modificabile"])
        c("put", f"/versioni/{altrui['id']}", 403, json=n)
        c("put", f"/attivita/{altrui['attivita'][0]['id']}", 403, json=n)
        c("post", f"/versioni/{altrui['id']}/spostamento", 403, json={"giorni": 3})
        c("get", "/999", 404)
        # una versione di un altro ente non esiste
        self.nel_db(sql=f"UPDATE esec_cronoprogrammi SET ente_id='{self.altro_id}' WHERE id='{altrui['id']}'")
        c("get", f"/versioni/{altrui['id']}", 404)
        self.assertFalse(any(x["id"] == altrui["id"] for x in c("get", "/5")["versioni"]))

    def test_computo(self):
        c = self.c()
        self.assertEqual([x["id"] for x in c("get", "/1/computi")["computi"]], ["b1"])
        v = self.nuova(c)
        dati = {"versione": v["versione"], "origine": "bozza", "id": "b1"}
        r = c("post", f"/versioni/{v['id']}/computo", json=dati)
        self.assertEqual((r["salvato"], r["lordo"], r["importo"]), (False, "1000.00", "1000.00"))
        self.assertIn("ribasso", r["avvisi"][0])
        c("post", f"/versioni/{v['id']}/computo", 422, json={**dati, "conferma": True})
        c("post", f"/versioni/{v['id']}/computo", 422, json={**dati, "ribasso": "100"})
        c("post", f"/versioni/{v['id']}/computo", 404, json={**dati, "id": "b5"})
        r = c("post", f"/versioni/{v['id']}/computo", json={**dati, "ribasso": "10", "conferma": True})
        self.assertEqual([(x["nome"], x["importo"], x["durata"]) for x in r["cronoprogramma"]["attivita"]], [("Edili", "550.00", None), ("Impianti", "360.00", None)])  # la sicurezza non si ribassa
        self.assertIn("2 attività non hanno la durata", " ".join(r["cronoprogramma"]["avvisi"]))

    def test_sospensione(self):
        c = self.c()
        v = self.aggiungi(c, self.nuova(c), nome="A", durata=10, avanzamento=100)
        v = self.aggiungi(c, v, nome="B", durata=10, predecessori="1")
        with termini(avvisi=["Nessun verbale registrato"]):
            r = c("get", f"/versioni/{v['id']}/spostamento")
            self.assertEqual((r["proposti"], r["righe"], len(r["avvisi"])), (0, [], 2))
            c("get", f"/versioni/{v['id']}/spostamento?giorni=x", 422)
        with termini(giorni_sospensione=15, giorni_proroga=5, scadenza=date(2027, 3, 25), sospeso_dal=date(2027, 3, 12)):
            self.assertIn("scadenza", c("get", "/1")["termini"])
            r = c("get", f"/versioni/{v['id']}/spostamento")
            self.assertEqual((r["proposti"], r["fine_prima"], r["fine"], r["finite"], len(r["righe"])), (20, "2027-03-20", "2027-04-09", 1, 1))
            self.assertIn("sospesi dal 12/03/2027", " ".join(r["avvisi"]))
            n = c("post", f"/versioni/{v['id']}/spostamento", 201, json={"giorni": 20, "atto": "Verbale di ripresa n. 1"})
            self.assertEqual((n["tipo"], n["stato"], n["giorni_termini"], self.riga(n, "2")["inizio"], n["al"]), ("aggiornato", "preparazione", 20, "2027-03-31", "2027-04-09"))
            self.assertIn("15 giorni dopo il termine contrattuale", " ".join(n["avvisi"]))
            self.assertEqual(c("get", f"/versioni/{n['id']}/spostamento")["proposti"], 0)  # non si contano due volte
        self.assertEqual(self.riga(c("get", f"/versioni/{v['id']}"), "2")["inizio"], "2027-03-11")
        c("post", f"/versioni/{v['id']}/spostamento", 422, json={"giorni": 0})
        vuota = self.nuova(c)
        c("post", f"/versioni/{vuota['id']}/spostamento", 422, json={"giorni": 3})

    def test_economia(self):
        c = self.c("admin")
        v = self.nuova(c, 2)
        r = c("get", f"/versioni/{v['id']}/economia")
        self.assertEqual((r["curva"], r["scostamento"], r["mesi"]), ([], None, []))
        v = self.aggiungi(c, v, nome="A", durata=10, importo=1000)
        v = self.aggiungi(c, v, nome="B", importo=50)
        self.nel_db(Sal(ente_id=self.ente_id, contratto_id=2, numero=1, data=date(2027, 3, 8), totale=Decimal(500)), Sal(ente_id=self.ente_id, contratto_id=2, numero=2, totale=Decimal(900)),
                    Certificato(ente_id=self.ente_id, contratto_id=2, numero=1, data=date(2027, 3, 9), stato="emesso", importo=Decimal(490)))  # fmt: skip
        r = c("get", f"/versioni/{v['id']}/economia?giorni=30&iva=10&anticipazione=20")
        self.assertEqual((r["scostamento"]["previsto"], r["scostamento"]["euro"], r["scostamento"]["giorni"]), ("800.00", "-300.00", -3))
        self.assertIn("ritardo di 3 giorni", r["scostamento"]["messaggio"])
        self.assertEqual([(m["mese"], m["lavori"], m["pagamento"], m["totale"], m["certificato"]) for m in r["mesi"]],
                         [("2027-03", "1000.00", "200.00", "220.00", "490.00"), ("2027-04", "0", "800.00", "880.00", "0")])  # fmt: skip
        self.assertEqual((r["anni"][0]["anno"], r["anni"][0]["pagamento"], len(r["sal"])), (2027, "1000.00", 1))
        self.assertTrue(any("50,00" in x for x in r["avvisi"]) and any("1 SAL senza data" in x for x in r["avvisi"]))
        for q in ("giorni=-1", "iva=abc", "anticipazione=31"):
            c("get", f"/versioni/{v['id']}/economia?{q}", 422)

    def test_importi_di_contabilita(self):
        """Chi non vede Contabilità non legge qui totali dei computi, SAL e certificati."""
        v = self.aggiungi(self.c("admin"), self.nuova(self.c("admin"), 1), nome="A", durata=10, importo=1000)
        self.nel_db(Sal(ente_id=self.ente_id, contratto_id=1, numero=1, data=date(2027, 3, 8), totale=Decimal(777)),
                    Certificato(ente_id=self.ente_id, contratto_id=1, numero=1, data=date(2027, 3, 9), stato="emesso", importo=Decimal(666)))  # fmt: skip
        via = "UPDATE gruppo_voci SET permesso='{}' WHERE voce IN ('contabilita.computi','contabilita.certificati') AND gruppo_id = (SELECT gruppo_id FROM users WHERE username='paolo')"
        self.nel_db(sql=via.format("inattivo"))
        try:
            c = self.c()
            self.assertTrue(all(x["totale"] is None for x in c("get", "/1/computi")["computi"]))
            r = c("get", f"/versioni/{v['id']}/economia")
            self.assertEqual((r["sal"], r["scostamento"], {m["certificato"] for m in r["mesi"]}), ([], None, {None}))
            self.assertTrue(any("mancano i SAL e i certificati" in x for x in r["avvisi"]))
            c("post", f"/versioni/{v['id']}/computo", 403, json={"versione": v["versione"], "origine": "bozza", "id": "b1"})
        finally:
            self.nel_db(sql=via.format("mostra"))
        self.assertEqual(len(self.c()("get", f"/versioni/{v['id']}/economia")["sal"]), 1)

    def test_file(self):
        c = self.c()
        v = self.aggiungi(c, self.nuova(c, nome="Da esportare"), nome="=Scavi", durata=10, importo=500, avanzamento=50)
        v = self.aggiungi(c, v, nome="Getti", durata=5, predecessori="1II+2")
        x = c("get", f"/versioni/{v['id']}/esporta?formato=pdf&foglio=a4")
        self.assertTrue(x.data.startswith(b"%PDF"))
        c("get", f"/versioni/{v['id']}/esporta?formato=doc", 422)

        def importa(contenuto, nome_file, atteso=200, **campi):
            return c("post", "/1/importa", atteso, data={"file": (io.BytesIO(contenuto), nome_file), **campi}, content_type="multipart/form-data")

        for formato in ("xml", "xlsx", "ods", "csv"):
            b = c("get", f"/versioni/{v['id']}/esporta?formato={formato}").data
            r = importa(b, f"piano.{formato}")
            self.assertEqual((r["salvato"], r["errori"], r["inizio"]), (False, [], "2027-03-01"), formato)
            r = importa(b, f"piano.{formato}", 201, conferma="1", nome=f"Da {formato}", tipo="progetto")["cronoprogramma"]
            self.assertEqual([(a["nome"], a["inizio"], a["fine"], a["importo"], a["avanzamento"], a["predecessori"]) for a in r["attivita"]],
                             [("=Scavi", "2027-03-01", "2027-03-10", "500.00", "50.00", ""), ("Getti", "2027-03-03", "2027-03-07", None, "0.00", "1II+2")], formato)  # fmt: skip
            self.assertEqual((r["nome"], r["tipo"], r["stato"]), (f"Da {formato}", "progetto", "preparazione"))
        m = c("get", "/modello?formato=xlsx").data
        r = importa(m, "modello.xlsx")
        self.assertIn("non ha date", " ".join(r["avvisi"]))
        importa(m, "modello.xlsx", 422, conferma="1")
        r = importa(m, "modello.xlsx", 201, conferma="1", inizio="2027-05-01", vigente="1")["cronoprogramma"]
        self.assertEqual((r["inizio"], r["stato"], len(r["attivita"])), ("2027-05-01", "vigente", 5))
        sbagliato = fogli.scrivi("csv", list(F.COLONNE), [["1", "A", 1, None, 3, None, None, 0, "7", "no", "no"]])
        self.assertIn("«7»", importa(sbagliato, "x.csv")["errori"][0])
        self.assertIn("«7»", importa(sbagliato, "x.csv", 422, conferma="1")["detail"])
        for b, nome in ((b"x", "a.txt"), (b"non xml", "a.xml"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "a.mpp"), (b"", "a.csv"), (b"nonzip", "a.xlsx")):
            importa(b, nome, 422)
        importa(b"x" * (1024 * 1024 + 5), "a.xml", 413)
        importa(m, "modello.xlsx", 422, inizio="31/12/2027")
        c("post", "/1/importa", 422, data={}, content_type="multipart/form-data")

    def test_documento(self):
        c = self.c()
        v = self.nuova(c, data="2027-02-10")

        def carica(contenuto, nome, atteso, id_=v["id"]):
            return c("post", f"/versioni/{id_}/documento", atteso, data={"file": (io.BytesIO(contenuto), nome)}, content_type="multipart/form-data")

        c("get", f"/versioni/{v['id']}/documento", 404)
        carica(b"ciao", "crono.pdf", 422)
        carica(b"MZ", "crono.exe", 422)
        r = carica(b"%PDF-1.4 x", "../../crono firmato.pdf", 201)
        self.assertEqual(r["documento"], "2027-02-10 crono firmato.pdf")
        self.assertTrue(list((self.radice / C1).glob("48_Esecuzione/2027-02-10 crono firmato.pdf")))
        self.assertTrue(self.c("lettore")("get", f"/versioni/{v['id']}/documento").data.startswith(b"%PDF"))
        carica(b"xxxx", "piano.mpp", 201)
        self.c("lettore")("get", f"/versioni/{v['id']}/documento", 403)
        self.assertEqual(c("get", f"/versioni/{v['id']}/documento").data, b"xxxx")
        admin = self.c("admin")
        senza = admin("post", "/2/versioni", 201, json={"inizio": "2027-01-01"})
        admin("post", f"/versioni/{senza['id']}/documento", 409, data={"file": (io.BytesIO(b"%PDF-1.4"), "a.pdf")}, content_type="multipart/form-data")


if __name__ == "__main__":
    unittest.main()
