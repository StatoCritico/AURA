"""Disciplinare tecnico via HTTP: archivio dei testi, approvazione, documento, permessi (testi e codici inventati).

    cd api/tests && python test_computi_disciplinare_api.py
"""

from __future__ import annotations

import io
import unittest

from computi_documenti_prova import ALTRO, BaseComputi

from common.odt import estrai_testo
from common.tests.test_contabilita_disciplinare import STILI, cap, docx

U = "/disciplinari"


class Llm:
    provider, modello = "ollama", "prova"

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        assert "<<<" in testo
        return {"titolo": "Pavimenti", "testo": "Si posa secondo il D.M. 14/01/2008.", "parole": ["pavimento", 3]}

    async def close(self):
        pass


class Disciplinari(BaseComputi):
    def bozza(self, a, contratto_id=1) -> str:
        pid = self.prezzario(a, [["Y01.002", "Demolizione di tramezzi", "m²", 10, 30, "Demolizioni"], ["Y02.001", "Intonaco civile", "m²", 20, 30, "Finiture"],
                                 ["Y03.001", "Tinteggiatura di pareti", "m²", 5, 60, "Finiture"]], f"Prezzi {contratto_id}")  # fmt: skip
        voci = {v["codice"]: v["id"] for v in a("get", f"/prezzari/voci?prezzario={pid}")["voci"]}
        b = a("post", "/bozze", 201, json={"titolo": "Ambulatori", "prezzario_id": pid, "contratto_id": contratto_id})
        a("put", f"/bozze/{b['id']}", json={"versione": 1, "titolo": "Ambulatori", "voci": [{"voce_id": voci[c], "quantita": "10"} for c in ("Y01.002", "Y02.001", "Y03.001")]})
        return b["id"]

    def test_1_archivio_e_documento(self):
        a = self.c("paolo")
        nuovo = lambda **k: a("post", f"{U}/paragrafi", 201, json=k)  # noqa: E731
        demo = nuovo(titolo="Demolizioni", testo="Testo **demolizioni**, L. 7/1990.", codici=["Y01"], ordine=1)
        into = nuovo(titolo="Intonaci", testo="Testo intonaci.", parole=["intonaco"], ordine=2)
        altro = nuovo(titolo="Scavi", testo="Testo scavi.", parole=["scavo"])
        self.assertEqual((demo["stato"], demo["norme"], demo["versione"]), ("bozza", ["L. 7/1990"], 1))
        bozza = self.bozza(a)
        d = a("post", U, 201, json={"titolo": "Disciplinare", "computo_tipo": "bozza", "computo_id": bozza})
        u = f"{U}/{d['id']}"
        self.assertEqual([(r["titolo"], r["capitolo"], r["entra"], r["voci"]) for r in d["righe"]], [("Demolizioni", "Demolizioni", False, ["Y01.002"]), ("Intonaci", "Finiture", False, ["Y02.001"])])
        self.assertEqual([x["codice"] for x in d["senza_testo"]], ["Y03.001"])
        # niente di approvato: niente documento
        self.assertIn("Nessun paragrafo approvato", a("get", f"{u}/documento?formato=odt", 422)["detail"])
        a("post", f"{U}/paragrafi/{demo['id']}/approva", 409, json={"versione": 9})
        p = a("post", f"{U}/paragrafi/{demo['id']}/approva", json={"versione": 1})
        self.assertEqual((p["stato"], p["approvato_da"], p["versione_approvata"]), ("approvato", "paolo", 1))
        self.assertIsNotNone(p["approvato_il"])
        # modificato dopo: nel documento resta la versione approvata
        campi = {k: p[k] for k in ("titolo", "testo", "norme", "capitoli", "codici", "parole", "ordine")}
        q = a("put", f"{U}/paragrafi/{demo['id']}", json={**campi, "testo": "Testo cambiato", "versione": 1})
        self.assertEqual((q["stato"], q["versione"], q["versione_approvata"]), ("bozza", 2, 1))
        a("put", f"{U}/paragrafi/{demo['id']}", 409, json={**campi, "versione": 1})
        self.assertTrue(a("get", u)["righe"][0]["modifiche_in_bozza"])
        t = estrai_testo(a("get", f"{u}/documento?formato=odt"))
        self.assertIn("Testo demolizioni, L. 7/1990.", t)
        self.assertIn("Norme citate", t)
        self.assertNotIn("Testo cambiato", t)
        self.assertNotIn("Testo intonaci", t)  # in bozza: non entra
        # cambiare solo gli abbinamenti non tocca l'approvazione
        i = a("post", f"{U}/paragrafi/{into['id']}/approva", json={"versione": 1})
        i = a("put", f"{U}/paragrafi/{into['id']}", json={**{k: i[k] for k in campi}, "parole": ["intonaco", "rasatura"], "versione": 1})
        self.assertEqual((i["stato"], i["versione"], i["versione_approvata"]), ("approvato", 2, 2))
        self.assertIn("Testo intonaci", estrai_testo(a("get", f"{u}/documento?formato=odt")))
        # ordine, aggiunta e rimozione a mano
        righe = [{"paragrafo_id": altro["id"], "capitolo": "Varie"}, {"paragrafo_id": into["id"], "capitolo": "Finiture"}]
        s = a("put", u, json={"versione": 1, "titolo": "Disciplinare", "righe": righe})
        self.assertEqual([(r["titolo"], r["motivo"]) for r in s["righe"]], [("Scavi", "aggiunto a mano"), ("Intonaci", "parole «intonaco»")])
        self.assertEqual([x["codice"] for x in s["senza_testo"]], ["Y01.002", "Y03.001"])
        a("put", u, 409, json={"versione": 1, "titolo": "Disciplinare", "righe": righe})
        a("put", u, 422, json={"versione": 2, "titolo": "Disciplinare", "righe": [righe[0], righe[0]]})
        a("put", u, 422, json={"versione": 2, "titolo": "Disciplinare", "righe": [{"paragrafo_id": "x"}]})
        # la nuova ricerca trova il testo nuovo e non rimette quello tolto
        nuovo(titolo="Tinte", testo="Testo tinte.", parole=["tinteggiatura"])
        s = a("post", f"{u}/ricerca", json={"versione": 2})
        self.assertEqual([r["titolo"] for r in s["righe"]], ["Scavi", "Intonaci", "Tinte"])
        # ritirata l'approvazione il testo esce; versioni e autori restano
        a("post", f"{U}/paragrafi/{into['id']}/ritira", json={"versione": 2})
        a("get", f"{u}/documento?formato=odt", 422)
        v = a("get", f"{U}/paragrafi/{demo['id']}")["versioni"]
        self.assertEqual([(x["versione"], x["approvato_da"]) for x in v], [(2, None), (1, "paolo")])
        # paragrafo eliminato: lo dice il disciplinare
        a("delete", f"{U}/paragrafi/{altro['id']}", 204)
        self.assertIn("Scavi", a("get", u)["avvisi"][0])
        self.assertEqual(len(a("get", f"{U}?contratto_id=1")["disciplinari"]), 1)
        a("get", f"{u}/documento?formato=exe", 422)
        a("delete", f"/bozze/{bozza}", 204)  # senza il computo il disciplinare si apre lo stesso
        self.assertIn("non c'è più", a("get", u)["avvisi"][0])
        a("delete", u, 204)
        a("get", u, 404)

    def test_2_word_esempi_modello(self):
        a = self.c()
        f = docx(cap("Opere", "Titolo1") + cap("Massetti", "Titolo2") + cap("Testo massetti, CEI 64-8.") + cap("Soglie", "Titolo2") + cap("Testo soglie."), STILI)

        def manda(stato=200, contenuto=f, nome="capitolato.docx", **campi):
            return a("post", f"{U}/paragrafi/importa", stato, data={"file": (io.BytesIO(contenuto), nome), **campi})

        prima = len(a("get", f"{U}/paragrafi")["paragrafi"])
        r = manda()["sezioni"]
        self.assertEqual([(s["titolo"], s["capitolo"], s["norme"]) for s in r], [("Opere", "", []), ("Massetti", "Opere", ["CEI 64-8"]), ("Soglie", "Opere", [])])
        self.assertEqual(len(a("get", f"{U}/paragrafi")["paragrafi"]), prima)  # l'anteprima non scrive
        manda(422, conferma="1", scelti="[]")
        manda(422, conferma="1", scelti="{")
        self.assertEqual(manda(201, conferma="1", scelti="[1, 99]"), {"importati": 1})
        p = next(x for x in a("get", f"{U}/paragrafi")["paragrafi"] if x["titolo"] == "Massetti")
        self.assertEqual((p["stato"], p["origine"], p["capitoli"], p["note"]), ("bozza", "word", ["Opere"], "Da «capitolato.docx»"))
        manda(422, b"x")
        manda(422, b"x", "x.pdf")
        self.assertEqual([a("post", f"{U}/paragrafi/esempi", 201)["aggiunti"] for _ in range(2)], [4, 0])
        # modello: senza, 503; con il modello nasce una bozza con l'avviso sulle norme
        from deps import risorse

        with self.app.app_context():
            r = risorse()
        prima, r.llm = r.llm, None
        try:
            a("post", f"{U}/paragrafi/proponi", 503, json={"lavorazione": "Pavimento in gomma"})
            r.llm = Llm()
            p = a("post", f"{U}/paragrafi/proponi", 201, json={"lavorazione": "Pavimento in gomma"})
        finally:
            r.llm = prima
        self.assertEqual((p["titolo"], p["stato"], p["origine"], p["parole"]), ("Pavimenti", "bozza", "modello", ["pavimento"]))
        self.assertIn("D.M. 14/01/2008", p["note"])

    def test_3_permessi(self):
        admin = self.c()
        p = admin("post", f"{U}/paragrafi", 201, json={"titolo": "Prova", "testo": "x"})
        bozza = self.bozza(admin)
        d = admin("post", U, 201, json={"titolo": "D", "computo_tipo": "bozza", "computo_id": bozza})
        admin("post", U, 422, json={"titolo": "D", "computo_tipo": "altro", "computo_id": bozza})
        admin("post", U, 404, json={"titolo": "D", "computo_tipo": "file", "computo_id": bozza})
        lettore, tecnico, altro = self.c("lettore"), self.c("tecnico"), self.c("admin", ALTRO)
        for x in (lettore, tecnico):
            x("get", f"{U}/{d['id']}")
            x("get", f"{U}/paragrafi/{p['id']}")
        for metodo, percorso in (("post", f"{U}/paragrafi"), ("put", f"{U}/paragrafi/{p['id']}"), ("post", f"{U}/paragrafi/{p['id']}/approva"), ("delete", f"{U}/paragrafi/{p['id']}"),
                                 ("post", U), ("put", f"{U}/{d['id']}"), ("get", f"{U}/{d['id']}/documento"), ("post", f"{U}/paragrafi/proponi")):  # fmt: skip
            lettore(metodo, percorso, 403)
        # «Usa» su Computi e SAL basta, anche sui contratti di altri
        suo = tecnico("post", U, 201, json={"titolo": "D", "computo_tipo": "bozza", "computo_id": bozza})
        tecnico("delete", f"{U}/{suo['id']}", 204)
        for percorso in (f"{U}/{d['id']}", f"{U}/paragrafi/{p['id']}"):
            altro("get", percorso, 404)
        self.assertEqual(altro("get", f"{U}/paragrafi")["paragrafi"], [])


if __name__ == "__main__":
    unittest.main()
