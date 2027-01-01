"""Controlli dei computi via HTTP: prezzi, TOL, passaggio di prezzario, categorie SOA (dati inventati).

    cd api/tests && python test_computi_verifiche_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import time
import unittest
from decimal import Decimal as D

import test_contabilita_prezzari_api as T
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from test_contabilita_prezzari_api import ENTE, PASSWORD, TITOLI, foglio

from common.contabilita import xpwe as X
from common.tests.computo_prova import computo, listino

K = "/api/v1/contabilita"
VER, TOL = "/computi-verifiche", "/computi-tol"


def righe(edizione, fattore="1", quante=400):
    return foglio(TITOLI, *([v.codice, v.descrizione, v.um, float(v.prezzo), int(v.manodopera), v.capitolo] for v in listino(quante, edizione, fattore)))


class Llm:
    provider = "ollama"
    modello = "prova"

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        return {"assegnazioni": [{"n": 1, "codice": "14"}, {"n": 2, "codice": "99"}]}

    async def close(self):
        pass


class Controlli(unittest.TestCase):
    permesso = classmethod(T.PrezzariApi.permesso.__func__)
    tearDownClass = classmethod(T.PrezzariApi.tearDownClass.__func__)

    @classmethod
    def setUpClass(cls):
        T.PrezzariApi.setUpClass.__func__(cls)
        cls.sql("UPDATE users SET email = (SELECT rup_email FROM contratti WHERE id = 1) WHERE username = 'tecnico'")  # è il RUP del contratto 1
        cls.altrui = cls.sql("SELECT id FROM contratti WHERE valido_al IS NULL AND (rup_email IS NULL OR rup_email <> (SELECT rup_email FROM contratti WHERE id = 1)) LIMIT 1")[0][0]
        c = cls()
        c.setUp()
        cls.p25, cls.p26 = c.prezzario(righe("RER25"), "Elenco 2025"), c.prezzario(righe("RER26", "1.1"), "Elenco 2026")
        cls.file_id = c.carica(X.scrivi(computo(edizione="RER25")), "computo.xpwe", contratto_id="1")

    @classmethod
    def sql(cls, comando, **valori):
        async def esegui():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                r = await c.execute(text(comando), valori)
                righe_ = r.fetchall() if r.returns_rows else None
            await motore.dispose()
            return righe_

        return asyncio.run(esegui())

    def setUp(self):
        self.c = self.app.test_client()
        self.assertEqual(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}).status_code, 200)

    def runTest(self):
        pass

    def ok(self, metodo, percorso, stato=200, **altro):
        r = getattr(self.c, metodo)(K + percorso, base_url=ENTE, **altro)
        self.assertEqual(r.status_code, stato, r.get_data()[:900].decode(errors="replace"))
        return r.get_json() if r.is_json else r.get_data()

    def prezzario(self, contenuto, nome):
        r = self.ok("post", "/prezzari/importa", data={"file": (io.BytesIO(contenuto), f"{nome}.xlsx"), "conferma": "1", "opzioni": json.dumps({"dati": {"nome": nome, "anno": int(nome[-4:])}, "controllato": True})})
        return r["prezzario"]["id"]

    def carica(self, contenuto, nome, **campi):
        return self.ok("post", "/file", 201, data={"file": (io.BytesIO(contenuto), nome), "conferma": "1", **campi})["file"]["id"]

    # ------------------------------------------------------------------ 9

    def test_prezzi(self):
        u = f"{VER}/file/{self.file_id}"
        self.ok("get", f"{u}/prezzi", 422)  # il contratto non ha un prezzario
        self.assertEqual(self.ok("get", f"{u}/prezzari")["predefinito"], None)
        self.sql("UPDATE contratti SET prezzario_id = :p WHERE id = 1", p=self.p26)
        try:
            self.assertEqual(self.ok("get", f"{u}/prezzari")["predefinito"], self.p26)
            r = self.ok("get", f"{u}/prezzi")
        finally:
            self.sql("UPDATE contratti SET prezzario_id = NULL WHERE id = 1")
        self.assertEqual((r["prezzario"]["nome"], len(r["righe"])), ("Elenco 2026", 161))
        # l'edizione nuova costa il 10% in più: il computo sembra «ribassato» di circa il 9,09%
        self.assertAlmostEqual(float(r["ribasso"]["percentuale"]), 9.09, places=1)
        r = self.ok("get", f"{u}/prezzi?prezzario_id={self.p25}")
        self.assertEqual({x["esito"]: x["articoli"] for x in r["riepilogo"]}, {"uguale": 160, "inesistente": 1})
        self.assertIsNone(r["ribasso"])
        self.assertEqual(sum(D(x["importo"]) for x in r["riepilogo"]), D(r["totale"]))
        self.assertEqual(self.ok("get", f"{u}/prezzi/documento?formato=xlsx&prezzario_id={self.p25}")[:2], b"PK")
        self.ok("get", f"{u}/prezzi?prezzario_id=nessuno", 404)
        self.ok("get", f"{VER}/file/nessuno/prezzi", 404)
        self.ok("get", f"{VER}/altro/{self.file_id}/prezzi", 404)

    # ------------------------------------------------------------------ 10

    def test_tol(self):
        u = f"{TOL}/file/{self.file_id}"
        t0 = time.monotonic()
        r = self.ok("get", u)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual((len(r["articoli"]), r["scomposizione"]["completa"], r["scomposizione"]["righe"]), (161, False, []))
        lavori = [a for a in r["articoli"] if not a["sicurezza"]]
        self.assertTrue(all(a["proposta"] for a in lavori))
        # una proposta non vale finché non è confermata
        corpo = {"righe": [{"chiave": a["chiave"], "valore": a["proposta"]["valore"], "versione": 0, "origine": a["proposta"]["origine"]} for a in lavori]}
        dopo = self.ok("put", u, json=corpo)
        s = dopo["scomposizione"]
        self.assertEqual((s["completa"], s["somma_pesi"], s["voci_senza"]), (True, "100.00", []))
        self.assertEqual(sum(D(x["importo"]) for x in s["righe"]) + D(s["sicurezza"]), D(self.ok("get", f"/file/{self.file_id}")["totale"]))
        a = dopo["articoli"][0]
        self.assertEqual((a["versione"], a["origine"], a["confermata_da"]), (1, "regola", "tecnico"))
        # versione vecchia, valore non ammesso, voce che non c'è
        self.ok("put", u, 409, json={"righe": [{"chiave": a["chiave"], "valore": "20", "versione": 0}]})
        self.ok("put", u, 422, json={"righe": [{"chiave": a["chiave"], "valore": "21", "versione": 1}]})
        self.ok("put", u, 409, json={"righe": [{"chiave": "0" * 64, "valore": "1"}]})
        self.ok("put", u, json={"righe": [{"chiave": a["chiave"], "valore": a["valore"], "versione": 0}]})  # già così: niente da fare
        # si toglie e si rimette: resta scritto chi e quando
        r = self.ok("put", u, json={"righe": [{"chiave": a["chiave"], "valore": None, "versione": 1}]})
        self.assertEqual((r["scomposizione"]["completa"], r["articoli"][0]["versione"], r["articoli"][0]["valore"]), (False, 2, None))
        self.ok("put", u, json={"righe": [{"chiave": a["chiave"], "valore": a["valore"], "versione": 2}]})
        self.assertEqual(self.ok("get", f"{u}/documento?formato=xlsx")[:2], b"PK")
        # un altro computo dell'ente prende le proposte da questo
        altro = self.carica(X.scrivi(computo(voci=40, edizione="RER26")), "altro.xpwe")
        r = self.ok("get", f"{TOL}/file/{altro}")
        self.assertEqual({x["proposta"]["origine"] for x in r["articoli"] if not x["sicurezza"]}, {"stesso_codice"})
        # pesi per la revisione, con il SAL
        self.ok("post", "/sal", 201, json=self._sal(1, 100))
        s2 = self.ok("post", "/sal", 201, json=self._sal(2, 220))
        self.assertEqual([x["numero"] for x in self.ok("get", u)["sal"]], [1, 2])
        r = self.ok("get", f"{u}/pesi?sal_id={s2['id']}&base=2026-04&dal=2026-06&al=2026-07")
        self.assertEqual((r["pronti"], r["metodo"], r["sal"]["precedente"], r["problemi"]), (True, "C", 1, []))
        self.assertEqual((sum(D(x["peso"]) for x in r["indici"]), sum(D(x["peso_sal"]) for x in r["indici"])), (100, 100))
        k = self.ok("post", "/revisioni/calcola", json={"importo_periodo": r["sal"]["importo_periodo"], "soglia": "3", "quota": "90", "solo_eccedenza": True, "metodo": r["metodo"], "indici": r["indici"]})
        self.assertIn("variazione_sal", k)
        self.assertEqual(r["sintetico"][0], {"mese": "2026-04", "indice": "100.000"})
        # una categoria che il SAL conta come sicurezza resta fuori dai suoi pesi
        self.assertEqual({v["categoria"] for v in self.ok("get", f"/file/{self.file_id}/voci")["voci"]}, {"Piano primo", "Piano terra"})
        meta = self._sal(3, 319)
        meta["criterio"]["sicurezza"] = {"categorie": ["Piano primo"]}
        s3 = self.ok("post", "/sal", 201, json=meta)
        intero = self.ok("get", f"{u}/pesi?sal_id={s2['id']}")["sal"]
        self.assertNotEqual([x["peso"] for x in self.ok("get", f"{u}/pesi?sal_id={s3['id']}")["sal"]["righe"]], [x["peso"] for x in intero["righe"]])
        r = self.ok("get", f"{u}/pesi?base=2026-04&dal=2026-06&al=2026-12")
        self.assertFalse(r["pronti"])
        self.assertIn("Indici mancanti", " ".join(r["problemi"]))
        self.ok("get", f"{u}/pesi?base=aprile", 422)
        self.ok("get", f"{u}/pesi?sal_id={s2['id']}&semplifica=1&base=2026-04", 422 if any(x["minore"] for x in s["righe"]) else 200)

    def _sal(self, numero, fino):
        return {"contratto_id": 1, "numero": numero, "file_id": self.file_id, "criterio": {"modo": "voci", "fino_voce": fino, "prezzi_ribassati": False}, "ribasso": "0", "data": f"2026-0{numero + 4}-01"}

    def test_modello(self):
        from deps import risorse

        doc = X.DocumentoXpwe(elenco=[X.VoceElenco(n, f"Q{n}", descrizione=f"Prestazione particolare {n}", um="cad", prezzi=[D(5)]) for n in (1, 2)],
                              voci=[X.VoceComputo(n, n, D(1), numero=n) for n in (1, 2)])  # fmt: skip
        f = self.carica(X.scrivi(doc), "strano.xpwe")
        with self.app.app_context():
            r = risorse()
        prima, r.llm = r.llm, Llm()
        try:
            x = self.ok("post", f"{TOL}/file/{f}/modello", json={})
            self.assertEqual((len(x["proposte"]), x["chieste"], next(iter(x["proposte"].values()))["valore"]), (1, 2, "14"))
            self.assertIsNone(self.ok("get", f"{TOL}/file/{f}")["articoli"][0]["valore"])  # non salva
            r.llm = None
            self.ok("post", f"{VER}/file/{f}/soa/modello", 503, json={})
        finally:
            r.llm = prima

    # ------------------------------------------------------------------ 11

    def test_cambio(self):
        u = f"{VER}/file/{self.file_id}/cambio"
        r = self.ok("post", u, json={"prezzario_id": self.p26})
        self.assertEqual((r["conteggi"], len(r["righe"])), ({"applicata": 160, "da_decidere": 0, "vecchio": 1}, 161))
        self.assertEqual(D(r["totale"]) + D(r["differenza"]), D(r["totale_nuovo"]))
        self.assertEqual(sum(D(c["dopo"]) for c in r["categorie"]), D(r["totale_nuovo"]))
        prima = self.ok("get", f"/file/{self.file_id}")
        crea = {"prezzario_id": self.p26, "titolo": "Computo ai prezzi 2026", "totale_atteso": r["totale_nuovo"]}
        self.ok("post", f"{u}/crea", 409, json={**crea, "totale_atteso": "1.00"})
        n = self.ok("post", f"{u}/crea", 201, json=crea)
        self.assertEqual((n["totale"], n["da_verificare"]), (r["totale_nuovo"], 1))
        self.assertEqual(self.ok("get", f"/file/{self.file_id}"), prima)
        b = self.ok("get", f"/bozze/{n['id']}")
        self.assertEqual((b["totale"], b["contratto_id"], b["prezzario_id"], len(b["voci"])), (r["totale_nuovo"], 1, self.p26, 320))
        # si salva dall'app senza perdere nulla, e l'incidenza di un nuovo prezzo resta
        voci = b["voci"]
        voci[-1]["incidenze"] = {"manodopera": "25"}
        s = self.ok("put", f"/bozze/{n['id']}", json={"versione": 1, "titolo": b["titolo"], "voci": voci})
        self.assertEqual((s["totale"], s["voci"][-1]["incidenze"]["manodopera"]), (b["totale"], "25"))
        voci[-1]["incidenze"] = {"manodopera": "125"}
        self.ok("put", f"/bozze/{n['id']}", 422, json={"versione": 2, "titolo": b["titolo"], "voci": voci})
        # da una bozza, con la versione vecchia
        w = f"{VER}/bozza/{n['id']}/cambio"
        self.ok("post", w, 409, json={"prezzario_id": self.p25, "versione": 1})
        torna = self.ok("post", w, json={"prezzario_id": self.p25, "versione": 2})
        self.assertEqual(torna["totale_nuovo"], r["totale"])
        self.ok("post", u, 422, json={"prezzario_id": self.p26, "scelte": {r["righe"][0]["chiave"]: 999999999}})
        self.ok("post", u, 404, json={"prezzario_id": "nessuno"})

    def test_cambio_con_proposte(self):
        v = listino(8, "RER26")
        doc = X.DocumentoXpwe(elenco=[X.VoceElenco(1, "ZZ.1", descrizione=v[5].descrizione, um="mq", prezzi=[D(9)]), X.VoceElenco(2, v[2].codice, descrizione=v[2].descrizione, um="cad", prezzi=[D(7)])],
                              voci=[X.VoceComputo(1, 1, D(2), numero=1), X.VoceComputo(2, 2, D(3), numero=2)])  # fmt: skip
        u = f"{VER}/file/{self.carica(X.scrivi(doc), 'proposte.xpwe')}/cambio"
        r = self.ok("post", u, json={"prezzario_id": self.p26})
        self.assertEqual((r["conteggi"]["da_decidere"], r["totale_nuovo"]), (2, r["totale"]))
        x = next(y for y in r["righe"] if y["codice"] == "ZZ.1")
        self.assertTrue(x["candidati"][0]["um_uguale"])
        scelte = {x["chiave"]: x["candidati"][0]["id"]}
        r = self.ok("post", u, json={"prezzario_id": self.p26, "scelte": scelte})
        self.assertNotEqual(r["totale_nuovo"], r["totale"])
        n = self.ok("post", f"{u}/crea", 201, json={"prezzario_id": self.p26, "titolo": "Con proposte", "scelte": scelte, "totale_atteso": r["totale_nuovo"]})
        voci = self.ok("get", f"/bozze/{n['id']}")["voci"]
        self.assertEqual([(y["codice"], y["da_verificare"]) for y in voci], [(x["candidati"][0]["codice"], True), (f"NP.{v[2].codice}", True)])
        # il codice «NP.» non urta con la regola dei nuovi prezzi: la bozza si salva
        self.ok("put", f"/bozze/{n['id']}", json={"versione": 1, "titolo": "Con proposte", "voci": voci})

    # ------------------------------------------------------------------ 12

    def test_soa_e_viaggio_delle_scelte(self):
        r = self.ok("post", f"{VER}/file/{self.file_id}/cambio", json={"prezzario_id": self.p25})
        n = self.ok("post", f"{VER}/file/{self.file_id}/cambio/crea", 201, json={"prezzario_id": self.p25, "titolo": "Per la gara", "totale_atteso": r["totale_nuovo"]})
        u = f"{VER}/bozza/{n['id']}/soa"
        r = self.ok("get", u)
        self.assertEqual([c["nome"] for c in r["categorie"]], ["Piano primo", "Piano terra", "Sicurezza"])
        # una categoria intera e un articolo che fa eccezione
        a = next(x for x in r["articoli"] if x["capitolo"] == "Impianti elettrici")
        r = self.ok("put", u, json={"righe": [*({"ambito": "categoria", "chiave": c["chiave"], "valore": "OG1"} for c in r["categorie"][:2]), {"chiave": a["chiave"], "valore": "os30"}]})
        p = r["prospetto"]
        self.assertEqual(([x["codice"] for x in p["righe"]], p["completo"], p["righe"][0]["ruolo"]), (["OG1", "OS30"], True, "prevalente"))
        self.assertEqual(sum(D(x["totale"]) for x in p["righe"]), D(p["totale"]))
        self.assertEqual(p["totale"], n["totale"])
        self.assertGreater(D(p["manodopera"]), 0)
        self.assertEqual(self.ok("get", f"{u}?ripartisci=0")["prospetto"]["sicurezza_a_parte"], p["sicurezza"])
        self.assertEqual(self.ok("get", f"{u}/documento?formato=xlsx")[:2], b"PK")
        self.ok("put", u, 422, json={"righe": [{"chiave": a["chiave"], "valore": "OG99", "versione": 1}]})
        # archiviata, duplicata, passata a un altro prezzario: le scelte la seguono
        f = self.ok("post", f"/bozze/{n['id']}/archivia", 201)["file"]
        copia = self.ok("post", "/bozze", 201, json={"titolo": "Copia", "da": n["id"]})
        x = self.ok("post", f"{VER}/bozza/{n['id']}/cambio", json={"prezzario_id": self.p26})
        nuova = self.ok("post", f"{VER}/bozza/{n['id']}/cambio/crea", 201, json={"prezzario_id": self.p26, "titolo": "2026", "totale_atteso": x["totale_nuovo"]})
        for dove in (f"file/{f['id']}", f"bozza/{copia['id']}", f"bozza/{nuova['id']}"):
            q = self.ok("get", f"{VER}/{dove}/soa")
            self.assertEqual(([y["codice"] for y in q["prospetto"]["righe"]], q["prospetto"]["completo"]), (["OG1", "OS30"], True), dove)
        codice = self.sql("SELECT codice FROM contab_classificazioni WHERE oggetto_id = :i AND ambito = 'articolo'", i=nuova["id"])[0][0]
        self.assertTrue(codice.startswith("RER26-"), codice)

    def test_nuovi_affidamenti(self):
        """I dati che la finestra porta nel modulo «Nuovi affidamenti» sono quelli che il modulo sa leggere."""
        self.sql("UPDATE gruppo_voci SET permesso = 'usa' WHERE voce = 'contratti.proposte'")
        corpo = {"categoria": "L", "natura": "lavori", "oggetto_rup": "Prova", "importo_base": "90000.00", "oneri_inclusi": False, "oneri_sicurezza_tipo": "euro", "oneri_sicurezza": "10000.00",
                 "manodopera_tipo": "euro", "manodopera_euro": "30000.00", "soa_categorie": ["OG1", "OS30"]}  # fmt: skip
        r = self.c.post("/api/v1/contratti/proposte", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True)[:400])
        p = r.get_json()
        self.assertEqual((p["stato"], p["soa_categorie"], D(str(p["valore_complessivo"])), D(str(p["manodopera_percentuale"]))), ("bozza", ["OG1", "OS30"], D(100000), D(30)))

    # ------------------------------------------------------------------ permessi

    def test_permessi(self):
        f, u = self.file_id, f"{TOL}/file/{self.file_id}"
        chiave = self.ok("get", u)["articoli"][-1]["chiave"]
        scelta = {"righe": [{"chiave": chiave, "valore": "1"}]}
        self.permesso("mostra")
        try:
            for x in (u, f"{u}/pesi", f"{VER}/file/{f}/soa", f"{VER}/file/{f}/prezzi?prezzario_id={self.p25}", f"{VER}/file/{f}/prezzari"):
                self.ok("get", x)
            self.ok("post", f"{VER}/file/{f}/cambio", json={"prezzario_id": self.p26})
            for m, x in (("put", u), ("put", f"{VER}/file/{f}/soa"), ("post", f"{u}/modello"), ("post", f"{VER}/file/{f}/soa/modello"), ("post", f"{VER}/file/{f}/cambio/crea")):
                self.ok(m, x, 403, json=scelta)
            for x in (f"{u}/documento", f"{VER}/file/{f}/soa/documento", f"{VER}/file/{f}/prezzi/documento"):
                self.ok("get", f"{x}?formato=xlsx", 403)
            self.permesso("inattivo")
            self.ok("get", u, 403)
            self.ok("get", f"{VER}/file/{f}/soa", 403)
        finally:
            self.permesso("usa")
        # il contratto di un altro RUP: vale il permesso di Computi e SAL, come per caricare il file
        altro = self.carica(X.scrivi(computo(voci=16, edizione="RER25")), "del_collega.xpwe", contratto_id=str(self.altrui))
        r = self.ok("get", f"{TOL}/file/{altro}")
        self.ok("put", f"{TOL}/file/{altro}", json={"righe": [{"chiave": r["articoli"][0]["chiave"], "valore": "1"}]})
        self.ok("put", f"{TOL}/file/{altro}", json={"righe": [{"chiave": r["articoli"][0]["chiave"], "valore": None, "versione": 1}]})
        # un altro ente non vede il file
        c = self.app.test_client()
        c.post("/api/v1/auth/login", base_url=T.ALTRO, json={"username": "tecnico", "password": PASSWORD})
        self.assertIn(c.get(K + u, base_url=T.ALTRO).status_code, (403, 404))


if __name__ == "__main__":
    unittest.main()
