"""API delle relazioni guidate: domande, raccolta, una sezione per volta, correzione, versioni, documento, archivio, permessi.
    cd api/tests && python3 test_redazione_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import QuadroEconomico, VoceQuadro  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, TipologiaAtto, User  # noqa: E402
from common.procedimento.modelli import ProcedimentoVoce  # noqa: E402
from common.specialistica.modelli import SpecArgomento  # noqa: E402
from common.testing import FakeNormattiva, html_articolo  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://red.example.it"
P = "/api/v1/redazione"
FINE = date.today() - timedelta(days=40)


class LlmFinto:
    """Scrive il titolo della sezione, un numero che non è nei dati e una sentenza inventata."""

    def __init__(self):
        self.prompt: list[str] = []

    async def scrivi(self, sistema: str, testo: str) -> str:
        self.prompt.append(testo)
        return "Testo della sezione. Il ritardo vale 98.765,43 euro. Così il TAR Lazio, n. 4321/2024. Si applica l'art. 120 del D.Lgs. 36/2023."

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        self.prompt.append(testo)
        return {"quesito": "Il contratto può essere prorogato?", "fatti": ["La proroga era prevista in gara?"]}

    async def close(self):
        pass


class DocumentiFinti:
    async def converti(self, contenuto: bytes, nome: str, formato: str) -> bytes:
        self.odt = contenuto
        return b"PK-docx"

    async def close(self):
        pass


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.radice)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        scrivi(cls.radice, f"{C1}/01_Istruttoria/Modulo RUP 2025-03-01.pdf", b"%PDF-1.4 modulo")
        from main import create_app

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=["redazione"])
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="red.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                for nome, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("anna", "RUP", "anna@example.it"), ("tecnico", "TECNICI", None), ("lettore", "VISITATORI", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                await db.flush()
                for g in ("RUP", "TECNICI"):
                    for voce in ("atti.relazioni", "contratti.contratti", "procedimento.%", "contabilita.%", "atti.assistente"):
                        await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce.like(voce)).values(permesso=G.USA))
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi["TECNICI"].id, GruppoVoce.voce.like("contabilita.%")).values(permesso=G.INATTIVO))
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi["TECNICI"].id, GruppoVoce.voce.in_(("procedimento.riepilogo", "procedimento.quadro"))).values(permesso=G.INATTIVO))
                db.add(TipologiaAtto(codice="DETERMINA", descrizione="Determina"))
                db.add(SpecArgomento(ente_id=ente.id, codice="appalti", nome="Appalti", descrizione="Contratti pubblici"))
                await db.execute(text("UPDATE contratti SET natura='lavori', importo=400000, importo_base=450000, stato='esecuzione', data_avvio_procedura='2025-02-01', codice_appalti_id=NULL, "
                                      f"data_fine='{FINE.isoformat()}', iva_percentuale=22 WHERE id=1"))
                await db.execute(text("UPDATE contratti SET importo=90000, data_avvio_procedura='2022-02-01', codice_appalti_id=NULL WHERE id=4"))
                db.add(ProcedimentoVoce(ente_id=ente.id, contratto_id="1", tipo="variante", data=date(2025, 9, 1), numero="1", descrizione="Prima variante", importo=35000))
                from common.esecuzione.varianti_modelli import Variante

                # il registro delle modifiche: la n. 1 è la stessa scritta a mano, la n. 2 è nuova, la n. 3 è ancora in istruttoria
                db.add_all([Variante(ente_id=ente.id, contratto_id=1, numero=1, tipo="imprevista", titolo="Prima variante", stato="approvata", in_piu=35000, data_approvazione=date(2025, 9, 1)),
                            Variante(ente_id=ente.id, contratto_id=1, numero=2, tipo="supplementare", titolo="Opere di finitura", stato="sottoscritta", in_piu=5000, in_meno=1000, data_sottoscrizione=date(2025, 10, 1)),
                            Variante(ente_id=ente.id, contratto_id=1, numero=3, tipo="supplementare", titolo="Ancora da decidere", stato="istruttoria", in_piu=9000)])  # fmt: skip
                q = QuadroEconomico(ente_id=ente.id, contratto_id=1, nome="Affidamento", tipo="lavori", fase="affidamento", vigente=True)
                db.add(q)
                await db.flush()
                db.add_all([VoceQuadro(quadro_id=q.id, codice="A1", sezione="A", descrizione="Lavori", importo=400000, aliquota_iva=22, contrattuale=True),
                            VoceQuadro(quadro_id=q.id, codice="B5", sezione="B", descrizione="Imprevisti", importo=20000, aliquota_iva=22, ordine=1)])  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="prova",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, rabbitmq_url="amqp://n:n@127.0.0.1:1/", chiave_cifratura="chiave-di-prova-dei-segreti"))  # fmt: skip
        n = FakeNormattiva()
        n.aggiungi("urn:nir:stato:decreto.legislativo:2023-03-31;36~art120", html_articolo("120", {"1": "I contratti possono essere modificati.", "2": "Limite del 50 per cento."}), date(2023, 4, 1), titolo="Codice")
        n.aggiungi("urn:nir:stato:decreto.legislativo:2023-03-31;36~art1", html_articolo("1", {"1": "Risultato."}), date(2023, 4, 1))
        cls.app.state.normattiva = n
        cls.app.state.documenti = cls.documenti = DocumentiFinti()

    def setUp(self):
        self.llm = self.app.state.llm = LlmFinto()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def c(self, utente="paolo"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(P + percorso, base_url=ENTE, **k)
            self.assertEqual(r.status_code, atteso, r.data[:800])
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def fino_in_fondo(self, a, r):
        for _ in range(20):
            if not r["da_fare"]:
                return r
            r = a("post", f"/relazioni/{r['id']}/avanti")
        self.fail("Non finisce")

    def sezione(self, r, id_):
        return next(s for s in r["sezioni"] if s["id"] == id_)

    def test_1_relazione_del_rup(self):
        a = self.c()
        tipi = {t["codice"]: t for t in a("get", "/tipi")["tipi"]}
        self.assertTrue({"rup_stato", "variante", "parere"} <= set(tipi) and tipi["rup_stato"]["disponibile"])
        a("post", "/relazioni", 422, json={"tipo": "rup_stato"})
        a("post", "/relazioni", 404, json={"tipo": "rup_stato", "contratto_id": 999})
        r = a("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        codici = {d["codice"] for d in r["domande_nuove"]}
        self.assertIn("causa_ritardo", codici)  # la fine è passata da 40 giorni
        a("post", f"/relazioni/{r['id']}/avanti", 409)
        a("post", f"/relazioni/{r['id']}/risposte", 422, json={"risposte": {"destinatario": "altro"}})
        r = a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": [{"codice": "destinatario", "valore": "finanziatore"}, {"codice": "forma", "valore": "estesa"}, {"codice": "cronologia", "valore": True}]})
        self.assertEqual((r["stato"], r["domande_nuove"], r["da_fare"]), ("raccolta", [], 1))
        r = self.fino_in_fondo(a, r)
        self.assertEqual(r["stato"], "pronta")
        tempi = self.sezione(r, "tempi")
        self.assertIn("40 giorni di ritardo", tempi["da_verificare"][0])
        self.assertIn("98.765,43", [x["testo"] for x in tempi["avvisi"]])
        self.assertTrue(any(x["tipo"] == "sentenza" for x in tempi["avvisi"]))
        self.assertIn("40 giorni oltre", str(self.sezione(r, "criticita")["tabelle"]))
        modifiche = str(self.sezione(r, "modifiche")["tabelle"])
        self.assertEqual((modifiche.count("Prima variante"), modifiche.count("Opere di finitura"), modifiche.count("Ancora da decidere")), (1, 1, 0))
        self.assertIn("439.000,00", str(self.llm.prompt))  # importo aggiornato, calcolato da AURA
        self.assertTrue(self.sezione(r, "cronologia")["tabelle"][0]["righe"])
        # correzione, avviso controllato, versioni
        s = f"/relazioni/{r['id']}/sezioni/tempi"
        a("put", s, 409, json={"testo": "x", "prima": "un altro testo"})
        r = a("put", s, json={"testo": "Testo rivisto, importo 11.111,11.", "prima": tempi["testo"], "confermati": ["11.111,11"], "da_verificare": []})
        t = self.sezione(r, "tempi")
        self.assertEqual((t["origine"], t["avvisi"], t["da_verificare"], r["versione"]), ("utente", [], [], 2))
        r = a("post", s + "/riscrivi", json={"indicazioni": "Più breve"})
        self.assertIn("Più breve", self.llm.prompt[-1])
        self.assertEqual([v["versione"] for v in a("get", f"/relazioni/{r['id']}/versioni")], [2, 1])
        r = a("post", f"/relazioni/{r['id']}/versioni/2/ripristina")
        self.assertIn("Testo rivisto", self.sezione(r, "tempi")["testo"])
        # dati riletti: uguali, il testo resta
        r = a("post", f"/relazioni/{r['id']}/aggiorna")
        self.assertIn("Testo rivisto", self.sezione(r, "tempi")["testo"])
        # documento e archivio
        odt = a("get", f"/relazioni/{r['id']}/documento?formato=odt").data
        self.assertIn("Testo rivisto", zipfile.ZipFile(io.BytesIO(odt)).read("content.xml").decode())
        self.assertEqual(a("get", f"/relazioni/{r['id']}/documento").data, b"PK-docx")
        a("get", f"/relazioni/{r['id']}/documento?formato=pdf", 422)
        r = a("post", f"/relazioni/{r['id']}/archivia", json={"formato": "odt"})
        self.assertEqual(r["stato"], "archiviata")
        self.assertTrue((self.radice / C1 / r["file"]).is_file())

    def test_2_variante(self):
        a = self.c()
        r = a("post", "/relazioni", 201, json={"tipo": "variante", "contratto_id": 1})
        a("post", f"/relazioni/{r['id']}/risposte", 422, json={"risposte": {"giorni": 10}})  # manca la causa
        ambiguo = {"causa": "x", "importo": "1,500"}
        self.assertIn("1,500 = 1,50", a("post", f"/relazioni/{r['id']}/risposte", 409, json={"risposte": ambiguo})["detail"])
        r = a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"causa": "Trovata una vecchia fondazione", "importo": "30.000,00", "giorni": 20, "circostanza": "rinvenimenti", "prevedibile": "no",
              "struttura_inalterata": "si", "supplementari": "si", "contraente_sostituibile": "no", "conosciuta_il": "2025-01-10"}})  # fmt: skip
        nuove = {d["codice"]: d for d in r["domande_nuove"]}
        self.assertEqual(set(nuove), {"caso", "spiega_data"})  # nota prima dell'avvio della procedura
        self.assertTrue({"impreviste", "supplementari", "minori", "da_decidere"} <= {o[0] for o in nuove["caso"]["opzioni"]})
        r = self.fino_in_fondo(a, a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"caso": None, "spiega_data": None}}))
        limiti = {x[0]: x for x in self.sezione(r, "limiti")["tabelle"][0]["righe"]}
        self.assertEqual(limiti["Minore importo: 15% del contratto"][2:], ["60.000,00", "39.000,00", "21.000,00", "30.000,00", "-9.000,00", "NO"])
        self.assertEqual(limiti["Quinto d'obbligo"][2], "87.800,00")
        self.assertIn("lo sceglie il RUP", self.sezione(r, "caso")["da_verificare"][0])
        self.assertIn("mancano 10.000,00 €", self.sezione(r, "copertura")["testo"])
        self.assertIn((FINE + timedelta(days=20)).strftime("%d/%m/%Y"), self.sezione(r, "tempi")["testo"])
        self.assertIn("Una causa già nota non è imprevedibile", str(self.sezione(r, "fatto")["da_verificare"]))
        self.assertEqual(r["fase"], "43")

    def test_3_codice_2016(self):
        a = self.c("admin")
        r = a("post", "/relazioni", 201, json={"tipo": "variante", "contratto_id": 4})
        self.assertNotIn("circostanza", {d["codice"] for d in r["domande"]})
        r = self.fino_in_fondo(a, a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"causa": "Servizi in più", "importo": 1000}}))
        self.assertIn("regole non calcolate", self.sezione(r, "caso")["testo"])
        self.assertNotIn("limiti", {s["id"] for s in r["sezioni"]})

    def test_4_parere(self):
        a = self.c()
        r = a("post", "/relazioni", 201, json={"tipo": "parere", "contratto_id": 1})
        r = a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"quesito": "Possiamo prorogare?", "norme": "art. 120, comma 2, del D.Lgs. 36/2023 e art. 999 del D.Lgs. 36/2023"}})
        self.assertEqual([(d["codice"], d["ipotesi"]) for d in r["domande_nuove"]], [("quesito_riscritto", "Il contratto può essere prorogato?"), ("fatto_1", None)])
        n = len(self.llm.prompt)
        r = a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"quesito_riscritto": "Il contratto può essere prorogato di sei mesi?", "fatto_1": "No"}})
        self.assertEqual(len(self.llm.prompt), n)  # il quesito non si riscrive due volte
        r = self.fino_in_fondo(a, r)
        self.assertEqual([s["id"] for s in r["sezioni"]], ["quesito", "fatti", "norme", "favore", "contrari", "conclusione", "approfondire"])
        self.assertIn("Limite del 50 per cento", self.llm.prompt[-1] + str(self.llm.prompt))
        self.assertTrue(any("art. 999" in m for m in r["mancanti"]))
        contrari = self.sezione(r, "contrari")
        self.assertNotIn("TAR Lazio", contrari["testo"])  # la sentenza inventata è tolta
        self.assertIn("4321/2024", contrari["tolte"][0])
        self.assertIn("Testo della sezione", [p for p in self.llm.prompt if "Sei la controparte" in p][0].split("Sezioni già scritte")[1])
        self.assertIn("medio", self.sezione(r, "approfondire")["testo"])

    def test_5_senza_modello_e_senza_fonti(self):
        self.app.state.llm = None
        a = self.c()
        r = a("post", "/relazioni", 201, json={"tipo": "parere"})
        r = a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {"quesito": "Si può fare?"}})
        r = self.fino_in_fondo(a, a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {}}))
        self.assertIn("non bastano", self.sezione(r, "conclusione")["testo"])
        a("post", f"/relazioni/{r['id']}/archivia", 409, json={})  # senza contratto
        r = a("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        r = self.fino_in_fondo(a, a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {}}))
        self.assertIn("Importo del contratto: 400.000,00", self.sezione(r, "economico")["testo"])
        self.assertTrue({"domanda": "Breve o estesa?", "valore": "Breve"} in r["ipotesi"])

    def test_5b_modello_che_non_risponde(self):
        from common.llm import LlmError

        async def scrivi(*_):
            raise LlmError("spento")

        self.llm.scrivi = scrivi
        a = self.c()
        r = a("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {}})
        a("post", f"/relazioni/{r['id']}/avanti")
        a("post", f"/relazioni/{r['id']}/avanti", 502)
        r = a("post", f"/relazioni/{r['id']}/avanti", json={"senza_modello": True})
        s = self.sezione(r, "oggetto")
        self.assertEqual((s["stato"], s["origine"], s["riscrivibile"]), ("scritta", "aura", True))

    def test_5c_foglio_e_rilievi_del_tipo(self):
        """Le funzioni facoltative del modulo di un tipo: il foglio di calcolo e i controlli, rifatti a ogni correzione."""
        from common.redazione import rup_stato

        def verifica(raccolta, testi):
            return [f"Frase da togliere: {i}" for i, t in testi.items() if "certamente" in t and any(s.id == i for s in raccolta.sezioni)]

        def foglio_calcolo(soggetto, risposte):
            if risposte["forma"] == "breve":  # l'ipotesi
                raise LookupError("Servono i costi")
            return "Calcoli à.xlsx", b"PK"

        a = self.c()
        r = a("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        r = self.fino_in_fondo(a, a("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {}}))
        u = f"/relazioni/{r['id']}"
        self.assertEqual((r["foglio"], r["rilievi"]), (False, []))
        a("get", u + "/foglio", 404)
        rup_stato.verifica, rup_stato.foglio_calcolo = verifica, foglio_calcolo
        self.addCleanup(lambda: (delattr(rup_stato, "verifica"), delattr(rup_stato, "foglio_calcolo")))
        self.assertTrue(a("get", u)["foglio"])
        self.assertIn("Servono i costi", a("get", u + "/foglio", 409)["detail"])
        self.assertEqual(a("put", u + "/sezioni/tempi", json={"testo": "È certamente così."})["rilievi"], ["Frase da togliere: tempi"])
        self.assertEqual(a("put", u + "/sezioni/tempi", json={"testo": "È così."})["rilievi"], [])
        r = a("post", u + "/risposte", json={"risposte": {"forma": "estesa"}})
        self.assertEqual(a("get", u + "/foglio").data, b"PK")

    def test_6_permessi(self):
        paolo = self.c()
        r = paolo("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        r = self.fino_in_fondo(paolo, paolo("post", f"/relazioni/{r['id']}/risposte", json={"risposte": {}}))
        for altro in ("anna", "tecnico"):  # un altro RUP non vede il contratto; il tecnico non ha gli importi
            a = self.c(altro)
            a("get", f"/relazioni/{r['id']}", 404)
            self.assertNotIn(r["id"], [x["id"] for x in a("get", "/relazioni")])
        self.c("lettore")("post", "/relazioni", 403, json={"tipo": "parere"})
        self.assertIn(r["id"], [x["id"] for x in self.c("admin")("get", "/relazioni?contratto_id=1")])
        # il tecnico raccoglie solo quello che vede
        t = self.c("tecnico")
        x = t("post", "/relazioni", 201, json={"tipo": "rup_stato", "contratto_id": 1})
        x = self.fino_in_fondo(t, t("post", f"/relazioni/{x['id']}/risposte", json={"risposte": {}}))
        self.assertTrue(any("Riepilogo economico: non visibile" in m for m in x["mancanti"]))
        self.assertNotIn("439.000", str(x["sezioni"]))
        t("post", f"/relazioni/{x['id']}/archivia", 403, json={})
        t("delete", f"/relazioni/{x['id']}", 204)
        t("get", f"/relazioni/{x['id']}", 404)


if __name__ == "__main__":
    unittest.main()
