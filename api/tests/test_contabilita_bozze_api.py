"""Contabilità, computi in preparazione via HTTP (dati inventati).

    cd api/tests && python test_contabilita_bozze_api.py
"""

from __future__ import annotations

import io
import json
import unittest
from decimal import Decimal

import test_contabilita_prezzari_api as T  # noqa: E402 - i suoi test non si ripetono qui
from test_contabilita_prezzari_api import A25, A26, ENTE, PASSWORD, foglio

from common.contabilita import xpwe as X

K = "/api/v1/contabilita"


class Llm:
    provider = "ollama"
    modello = "prova"

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        return {"lavorazioni": [{"lavorazione": "Intonaco", "ricerca": "intonaco civile", "um": "m²", "categoria": "Finiture"}]}

    async def close(self):
        pass


class Bozze(unittest.TestCase):
    permesso = classmethod(T.PrezzariApi.permesso.__func__)
    setUpClass = classmethod(T.PrezzariApi.setUpClass.__func__)
    tearDownClass = classmethod(T.PrezzariApi.tearDownClass.__func__)

    def setUp(self):
        self.c = self.app.test_client()
        self.assertEqual(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}).status_code, 200)

    def ok(self, metodo, percorso, stato=200, **altro):
        r = getattr(self.c, metodo)(K + percorso, base_url=ENTE, **altro)
        self.assertEqual(r.status_code, stato, r.get_data()[:600].decode(errors="replace"))
        return r.get_json() if r.is_json else r.get_data()

    def prezzario(self, contenuto, nome):
        r = self.ok("post", "/prezzari/importa", data={"file": (io.BytesIO(contenuto), f"{nome}.xlsx"), "conferma": "1",
                                                          "opzioni": json.dumps({"dati": {"nome": nome, "anno": 2026}})})  # fmt: skip
        pid = r["prezzario"]["id"]
        return pid, {v["codice"]: v for v in self.ok("get", f"/prezzari/voci?prezzario={pid}")["voci"]}

    def test_percorso(self):
        pid, voci = self.prezzario(A26, "ER 2026")
        _, altre = self.prezzario(A25, "ER 2025")
        b = self.ok("post", "/bozze", 201, json={"titolo": "Ambulatori", "prezzario_id": pid, "contratto_id": 1})
        u = f"/bozze/{b['id']}"
        intonaco = voci["RER26-C01.001"]
        # prezzo e testo mandati dall'app non contano
        salva = {"versione": 1, "titolo": "Ambulatori", "oggetto": "Lavori di prova", "voci": [
            {"voce_id": intonaco["id"], "prezzo": "1", "descrizione": "falsa", "categoria": "Finiture", "misure": [{"parti": "2", "lunghezza": "5", "altezza": "3"}]},
            {"codice": "NP.01", "descrizione": "Voce speciale", "um": "cad", "prezzo": "50", "quantita": "2"}]}  # fmt: skip
        r = self.ok("put", u, json=salva)
        self.assertEqual((r["voci"][0]["prezzo"], r["voci"][0]["descrizione"], r["importi"][0]["quantita"], r["totale"], r["versione"]),
                         (intonaco["prezzo"], intonaco["descrizione"], "30.00", "640.00", 2))
        self.assertIn("RER26-C01.001", r["voci"][0]["codice"])
        self.ok("put", u, 409, json=salva)  # versione vecchia
        for sbagliata in ({"voce_id": altre["RER25-A01.001"]["id"]}, {"codice": "RER26-A01.001", "descrizione": "x"}, {"descrizione": " "},
                          {"voce_id": intonaco["id"], "misure": [{"parti": "due"}]}):  # fmt: skip
            self.ok("put", u, 422, json={**salva, "versione": 2, "voci": [sbagliata]})
        self.assertEqual(self.ok("get", "/bozze?contratto_id=1")["bozze"][0]["numero_voci"], 2)
        # il prezzario usato non si toglie
        self.assertIn("in preparazione", str(self.ok("delete", f"/prezzari/{pid}", 409)))
        # elenco da un foglio
        f = foglio(["Descrizione", "U.M.", "Quantità"], ["Intonaco civile", "mq", 12], ["Ascensore", "cad", 1])
        p = self.ok("post", f"{u}/abbina", data={"file": (io.BytesIO(f), "elenco.xlsx")})["proposte"]
        self.assertEqual([(x["esito"], x["quantita"], (x["candidati"] or [{}])[0].get("codice")) for x in p], [("probabile", "12", "RER26-C01.001"), ("nessuna", "1", None)])
        self.assertEqual(self.ok("get", u)["versione"], 2)  # le proposte non salvano
        # documenti
        for nome in ("computo", "misure", "elenco_prezzi", "manodopera"):
            self.assertEqual(self.ok("get", f"{u}/documenti/{nome}?formato=xlsx")[:2], b"PK")
        self.assertEqual(X.leggi(self.ok("get", f"{u}/xpwe")).totale(), Decimal("640.00"))
        # archiviazione, copia, eliminazione
        a = self.ok("post", f"{u}/archivia", 201)["file"]
        self.assertEqual((a["tipo"], a["totale"], a["contratto_id"]), ("computo", "640.00", 1))
        self.assertEqual(self.ok("get", f"/file/{a['id']}/voci")["importo"], "640.00")
        copia = self.ok("post", "/bozze", 201, json={"titolo": "Copia", "da": b["id"]})
        self.assertEqual((copia["totale"], copia["contratto_id"], len(copia["voci"])), ("640.00", None, 2))
        self.ok("put", u, json={**salva, "versione": 2, "voci": [{"codice": "NP", "descrizione": "senza prezzo", "quantita": "1"}]})
        self.ok("post", f"{u}/archivia", 422)
        self.ok("delete", u, 204)
        self.ok("get", u, 404)

    def test_planimetria(self):
        from common.tests.planimetria_prova import disegna

        pid, _ = self.prezzario(A26, "ER 2026 pianta")
        u = f"/bozze/{self.ok('post', '/bozze', 201, json={'titolo': 'Pianta', 'prezzario_id': pid})['id']}/planimetria"

        def manda(stato=200, contenuto=None, **scelte):
            return self.ok("post", u, stato, data={"file": (io.BytesIO(contenuto or disegna()), "pianta.dxf"), "scelte": json.dumps(scelte)})

        r = manda()
        self.assertEqual((r["unita"], len(r["locali"]), len(r["elementi"])), ("cm", 20, 4))
        p = manda(lavori=["intonaco", "pavimenti"], ricerche={"intonaco": "intonaco civile"}, locali={r["locali"][0]["id"]: {"altezza": 4}})["proposte"]
        self.assertEqual([x["descrizione"] for x in p], ["Intonaco delle pareti", "Pavimenti"])
        self.assertEqual((p[0]["candidati"][0]["codice"], p[0]["misure"][0]["altezza"]), ("RER26-C01.001", "4,00"))
        manda(422, altezza=99)
        manda(422, contenuto=b"AC1032 dwg")
        manda(422, lavori=["pavimenti"], ruoli={"A-LOCALI": "ignora"})

    def test_modello_e_permessi(self):
        pid, _ = self.prezzario(A26, "ER 2026 bis")
        b = self.ok("post", "/bozze", 201, json={"titolo": "Senza contratto", "prezzario_id": pid})
        from deps import risorse

        with self.app.app_context():
            r = risorse()
        prima, r.llm = r.llm, Llm()
        try:
            p = self.ok("post", f"/bozze/{b['id']}/scomponi", json={"testo": "Rifare gli intonaci"})["proposte"]
            self.assertEqual((p[0]["candidati"][0]["codice"], p[0]["quantita"]), ("RER26-C01.001", None))
            r.llm = None
            self.ok("post", f"/bozze/{b['id']}/scomponi", 503, json={"testo": "Rifare gli intonaci"})
        finally:
            r.llm = prima
        self.permesso("mostra")
        try:
            self.ok("get", f"/bozze/{b['id']}")
            self.ok("post", "/bozze", 403, json={"titolo": "x", "prezzario_id": pid})
            self.ok("get", f"/bozze/{b['id']}/documenti/computo?formato=xlsx", 403)
        finally:
            self.permesso("usa")


if __name__ == "__main__":
    unittest.main()
