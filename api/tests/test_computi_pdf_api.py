"""Computi da PDF via HTTP: caricamento, correzioni, conferma, permessi (dati inventati).

    cd api/tests && python test_computi_pdf_api.py
"""

from __future__ import annotations

import io
import unittest
from decimal import Decimal
from unittest import mock

from computi_documenti_prova import ALTRO, BaseComputi

from common.contabilita import computo_pdf_lavoro as J
from common.contabilita import xpwe as X
from common.tests import computi_pdf_prova as T

U = "/computi-pdf"


class ComputiPdf(BaseComputi):
    def carica(self, a, pdf: bytes, stato=201, nome="computo.pdf", **campi):
        return a("post", U, stato, data={"file": (io.BytesIO(pdf), nome), **{k: str(v) for k, v in campi.items()}})

    def test_1_percorso(self):
        a = self.c("paolo")
        r = self.carica(a, T.con_misure(per_pagina=200, cambia={("importo", 3): Decimal("11798.27")}), contratto_id=1)
        self.assertEqual((r["stato"], r["pagine"], r["numero_voci"], r["contratto_id"], r["verifica"]["dubbie"]), ("pronto", 3, 5, 1, ["v3"]))
        self.assertIn("in meno", r["verifica"]["messaggio"])
        u = f"{U}/{r['id']}"
        self.assertEqual([x["id"] for x in a("get", f"{U}?contratto_id=1")["pdf"]], [r["id"]])
        self.assertEqual(a("get", U)["pdf"], [])
        self.assertEqual(a("get", f"{u}/pagina/2")[:4], b"\x89PNG")
        a("get", f"{u}/pagina/9", 404)
        self.assertEqual(a("get", f"{u}/originale")[:4], b"%PDF")
        self.assertEqual(a("get", f"{u}/esporta?formato=xlsx")[:2], b"PK")
        # con uno scarto non si conferma senza dirlo
        pid = self.prezzario(a, [["X01.001.a", "Scavo di sbancamento", "m³", 8.5, 30, "Scavi"], ["X01.002.b", "Demolizione di tramezzi", "m²", 15, 30, "Demolizioni"]], "Prezzi 2026")
        errore = a("post", f"{u}/bozza", 422, json={"versione": 1, "titolo": "Da PDF", "prezzario_id": pid})["detail"]
        self.assertIn("Resta 1 voce", errore)
        self.assertIn("in meno", errore)
        # accettato: la voce resta «da verificare» e lo scarto è scritto
        b = a("post", f"{u}/bozza", 201, json={"versione": 1, "titolo": "Da PDF", "prezzario_id": pid, "accetta": True})
        self.assertEqual((b["totale"], b["totale_pdf"], b["differenza"]), (str(T.totale()), "329777.13", "-1000.00"))
        self.assertEqual(b["voci"], {"legate": 1, "prezzo_diverso": 1, "fuori_prezzario": 3})
        self.assertIn("329.777,13", b["nota"])
        voci = b["bozza"]["voci"]
        self.assertEqual((voci[0]["voce_id"] is not None, voci[1]["codice"], voci[2]["da_verificare"]), (True, "X01.002.b (PDF)", True))
        self.assertIn("nel prezzario il prezzo", voci[1]["motivo"])
        self.assertEqual((a("get", u)["esito_tipo"], len(a("get", "/bozze?contratto_id=1")["bozze"])), ("bozza", 1))
        # corretto l'importo (e il totale) il computo torna e si archivia
        r["voci"][2]["importo"] = "10.798,27"
        corpo = {"versione": 1, "voci": r["voci"], "totale_pdf": "328.777,13"}
        s = a("put", u, json=corpo)
        self.assertEqual((s["versione"], s["verifica"]["uguale"], s["verifica"]["dubbie"]), (2, True, []))
        a("put", u, 409, json=corpo)
        a("post", f"{u}/archivia", 409, json={"versione": 1, "titolo": "x"})
        f = a("post", f"{u}/archivia", 201, json={"versione": 2, "titolo": "Computo definitivo"})
        self.assertEqual((f["totale"], f["differenza"]), (str(T.totale()), "0.00"))
        self.assertEqual(a("get", f"/file/{f['file_id']}")["totale"], str(T.totale()))
        self.assertEqual(X.leggi(a("get", f"{u}/esporta?formato=xpwe")).totale(), T.totale())
        a("delete", u, 204)
        a("get", u, 404)

    def test_2_elenco_prezzi(self):
        a = self.c()
        r = self.carica(a, T.elenco())
        u, conferma = f"{U}/{r['id']}", {"versione": 1, "titolo": "Elenco"}
        self.assertEqual((r["tipo"], r["verifica"]["totale"]), ("elenco", None))
        self.assertIn("Prezzari", a("post", f"{u}/archivia", 422, json=conferma)["detail"])
        self.assertEqual(len(X.leggi(a("get", f"{u}/esporta?formato=xpwe")).elenco), 5)
        pid = self.prezzario(a, [["Z", "Voce", "m", 1, 0, "Z"]], "Altro prezzario")
        b = a("post", f"{u}/bozza", 201, json={**conferma, "prezzario_id": pid})
        self.assertEqual((len(b["bozza"]["voci"]), b["totale_pdf"]), (5, None))

    def test_3_lavoro_lungo_nel_worker(self):
        import asyncio

        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        a = self.c()
        with mock.patch.object(J, "SUBITO", 1), mock.patch("routers.computi_pdf.notifica") as notifica:
            r = self.carica(a, T.con_misure(per_pagina=200), 202)
        self.assertEqual((r["stato"], notifica.call_args[0][1]), ("in_coda", {"computo_pdf_id": r["id"]}))
        a("put", f"{U}/{r['id']}", 409, json={"versione": 1, "voci": []})
        a("post", f"{U}/{r['id']}/archivia", 409, json={"versione": 1, "titolo": "x"})

        async def lavora():
            motore = create_async_engine(self.url)
            S = async_sessionmaker(motore, expire_on_commit=False)
            self.assertIn(r["id"], await J.in_attesa(S))
            esiti = [await J.esegui(S, self.cartella.name, r["id"]) for _ in range(2)]  # il secondo non lo riprende
            await motore.dispose()
            return esiti

        self.assertEqual(asyncio.run(lavora()), [True, False])
        self.assertEqual(a("get", f"{U}/{r['id']}")["verifica"]["uguale"], True)

    def test_4_file_sbagliati(self):
        a = self.c()
        self.carica(a, b"PK", 422, "x.xlsx")
        self.carica(a, b"non un pdf", 422)
        a("post", U, 422, data={})
        f = T._Foglio()
        f.testo(50, 50, "Una relazione senza tabella")
        r = self.carica(a, f.byte())
        self.assertEqual(r["stato"], "errore")
        self.assertIn("titoli delle colonne", r["messaggio"])
        self.carica(a, T.elenco(), 404, contratto_id=99999)

    def test_5_voci_non_valide(self):
        a = self.c()
        r = self.carica(a, T.a_righe())
        u = f"{U}/{r['id']}"
        for cambia in ({"prezzo": "dieci"}, {"id": "v2"}):
            a("put", u, 422, json={"versione": 1, "voci": [{**r["voci"][0], **cambia}, *r["voci"][1:]]})
        # senza totale non è «uguale»: serve la conferma
        s = a("put", u, json={"versione": 1, "voci": r["voci"], "totale_pdf": None})
        self.assertIsNone(s["verifica"]["uguale"])
        self.assertIn("non trovo un totale", a("post", f"{u}/archivia", 422, json={"versione": 2, "titolo": "x"})["detail"])
        self.assertIn("non trovo un totale", a("post", f"{u}/archivia", 201, json={"versione": 2, "titolo": "x", "accetta": True})["nota"])

    def test_6_permessi(self):
        r = self.carica(self.c("admin"), T.a_righe(), contratto_id=1)
        u = f"{U}/{r['id']}"
        lettore, tecnico = self.c("lettore"), self.c("tecnico")
        self.assertEqual(lettore("get", u)["numero_voci"], 5)
        lettore("get", f"{u}/pagina/1")
        for metodo, percorso in (("post", U), ("put", u), ("get", f"{u}/originale"), ("get", f"{u}/esporta"), ("post", f"{u}/bozza"), ("post", f"{u}/archivia"), ("delete", u)):
            lettore(metodo, percorso, 403)
        # «Usa» su Computi e SAL basta, anche se il contratto non è suo: come per i file XPWE e le bozze
        self.assertEqual(tecnico("get", f"{u}/esporta?formato=csv")[:3], b"\xef\xbb\xbf")
        suo = self.carica(tecnico, T.a_righe(), contratto_id=1)
        tecnico("delete", f"{U}/{suo['id']}", 204)
        self.c("admin", ALTRO)("get", u, 404)
        self.sql("UPDATE gruppo_voci SET permesso='inattivo' WHERE voce='contabilita.computi' AND gruppo_id IN (SELECT id FROM gruppi WHERE codice='VISITATORI')")
        self.c("lettore")("get", u, 403)


if __name__ == "__main__":
    unittest.main()
