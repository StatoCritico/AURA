"""Controllo dell'atto prima della firma via HTTP con i passi del worker: atto di «I miei atti» con un CIG sbagliato, decisioni, correzione
applicata dopo la conferma con la versione precedente conservata, file .docx caricato, permessi.
    cd api/tests && python test_controllo_firma_api.py
"""

from __future__ import annotations

import io
import unittest

from aiuti_documentali import Documentali
from docx import Document

from common.linee_guida import word

API = "/api/v1/controllo-firma"


class ControlloFirma(Documentali):
    PACCHETTI = True

    def _bozza(self, c, **valori):
        modello = next(m for m in self.ok(c.get("/api/v1/modelli")) if m["codice"] == "AURA_DD_AFFIDAMENTO_DIRETTO_LAVORI")
        fase = next(f for f in self.ok(c.get("/api/v1/fasi")) if f["codice"] == "09")
        b = self.ok(c.post("/api/v1/bozze", json={"modello_id": modello["id"], "contratto_id": "1", "fase_id": fase["id"]}), 201)
        return self.ok(c.put(f"/api/v1/bozze/{b['id']}", json={"valori": {**b["valori"], **valori}}))

    def _controlla(self, c, bozza_id):
        r = self.ok(c.post(API, json={"bozza_id": bozza_id}), 202)
        self.assertEqual((r["stato"], r["esito"]), ("in_coda", None))
        self.worker()
        return self.ok(c.get(f"{API}/{r['id']}"))

    def test_atto_con_cig_sbagliato(self):
        c = self.client()
        giusto = self._bozza(c)["valori"]["cig"]
        sbagliato = giusto[:-1] + ("1" if giusto[-1] != "1" else "2")
        b = self._bozza(c, cig=sbagliato)
        self.llm.risposta = lambda s, t: {"contraddizioni": [{"frase_premesse": "inventata", "frase_dispositivo": "inventata", "motivo": "x"}]}
        r = self._controlla(c, b["id"])
        self.assertEqual((r["stato"], r["esito"]), ("completato", "non_firmare"))
        self.assertIn("non è un giudizio", r["nota"])
        codici = {x["codice"]: x["stato"] for x in r["controlli"]}
        self.assertEqual(len(codici), 11)
        self.assertEqual((codici["codici"], codici["premesse"]), ("con_rilievi", "superato"))  # frasi inventate: scartate
        self.assertEqual([x["gravita"] for x in r["rilievi"]], sorted((x["gravita"] for x in r["rilievi"]), key=list(r["gravita"]).index))
        self.assertTrue(any(x["titolo"] == "Dato obbligatorio mancante" for x in r["rilievi"]))
        cig = next(x for x in r["rilievi"] if x["controllo"] == "codici")
        self.assertEqual((cig["da"], cig["a"]), (sbagliato, giusto))
        qui = f"{API}/{r['id']}"
        self.assertEqual(self.ok(c.get(f"{qui}/rilievi/{cig['id']}/estratto"))["frase"], sbagliato)
        self.assertEqual(c.put(f"{qui}/rilievi/{cig['id']}", json={"decisione": "ignorato"}).status_code, 422)  # serve il motivo
        self.assertEqual(c.post(f"{qui}/applica", json={}).status_code, 409)
        self.ok(c.put(f"{qui}/rilievi/{cig['id']}", json={"decisione": "accettato"}))
        prova = self.ok(c.post(f"{qui}/applica", json={}))
        self.assertEqual((prova["applicato"], prova["cambi"][0]["dopo"]), (False, giusto))
        self.assertEqual(self.ok(c.get(f"/api/v1/bozze/{b['id']}"))["valori"]["cig"], sbagliato)  # senza conferma non cambia
        fatto = self.ok(c.post(f"{qui}/applica", json={"conferma": True}))
        self.assertTrue(fatto["applicato"])
        self.assertEqual(self.ok(c.get(f"/api/v1/bozze/{b['id']}"))["valori"]["cig"], giusto)
        versioni = self.ok(c.get(f"/api/v1/versioni/bozza/{b['id']}"))["versioni"]
        self.assertEqual([v["numero"] for v in versioni], [2, 1])  # com'era prima e com'è adesso
        r = self.ok(c.get(qui))
        self.assertEqual((r["atto_cambiato"], next(x for x in r["rilievi"] if x["id"] == cig["id"])["applicato"]), (True, True))
        self.assertNotEqual(r["esito"], "superati")
        self.assertFalse(any(x["controllo"] == "codici" for x in self._controlla(c, b["id"])["rilievi"]))
        self.assertEqual(len(self.ok(c.get(f"{API}?bozza_id={b['id']}"))["controlli"]), 2)
        self.assertEqual(c.get(f"{qui}/esporta?formato=xlsx").status_code, 200)

    def test_atto_cambiato_dopo_il_controllo(self):
        c = self.client()
        giusto = self._bozza(c)["valori"]["cig"]
        b = self._bozza(c, cig="Z" + giusto[1:])
        r = self._controlla(c, b["id"])
        cig = next(x for x in r["rilievi"] if x["controllo"] == "codici")
        self.ok(c.put(f"{API}/{r['id']}/rilievi/{cig['id']}", json={"decisione": "accettato"}))
        self.ok(c.put(f"/api/v1/bozze/{b['id']}", json={"valori": {**b["valori"], "unita_operativa": "Un'altra unità"}}))
        self.assertEqual(c.post(f"{API}/{r['id']}/applica", json={"conferma": True}).status_code, 409)

    def test_file_caricato(self):
        c = self.client()
        d = Document()
        for t in ("Il CIG è A000000000;", "Si affida per € 1.000,00 oltre IVA 22% pari a € 200,00;", "DETERMINA", "di affidare il servizio."):
            d.add_paragraph(t)
        out = io.BytesIO()
        d.save(out)
        r = self.file(c, f"{API}/file", ("atto.docx", out.getvalue()), contratto_id="1")
        self.worker()
        r = self.ok(c.get(f"{API}/{r['id']}"))
        self.assertEqual((r["esito"], r["word"]), ("non_firmare", True))
        self.assertIn("Checklist", r["non_fatti"])
        iva = next(x for x in r["rilievi"] if x["titolo"] == "IVA sbagliata")
        self.ok(c.put(f"{API}/{r['id']}/rilievi/{iva['id']}", json={"decisione": "accettato"}))
        copia = c.get(f"{API}/{r['id']}/word").data
        self.assertIn("pari a € 220,00;", word.dopo(copia, accetta=True))
        self.assertIn("pari a € 200,00;", word.dopo(copia, accetta=False))
        self.assertEqual(c.post(f"{API}/{r['id']}/applica", json={"conferma": True}).status_code, 422)
        luca = self.client("luca")
        self.assertEqual(luca.get(f"{API}/{r['id']}").status_code, 404)
        self.assertEqual(c.delete(f"{API}/{r['id']}").status_code, 204)
        r = luca.post(f"{API}/file", data={"file": (io.BytesIO(out.getvalue()), "a.docx"), "contratto_id": "1"}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 422)  # contratto di un altro RUP

    def test_permessi(self):
        b = self._bozza(self.client())
        self.assertEqual(self.client("lettore").post(API, json={"bozza_id": b["id"]}).status_code, 403)
        self.assertEqual(self.client("luca").post(API, json={"bozza_id": b["id"]}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
