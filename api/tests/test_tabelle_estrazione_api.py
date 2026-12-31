"""Atti → Tabelle via HTTP con i passi del worker: documenti di un contratto e caricati, celle, annulla e riprendi, correzione, estratto,
Excel, registro, permessi.
    cd api/tests && python test_tabelle_estrazione_api.py
"""

from __future__ import annotations

import io
import unittest
from datetime import timedelta

from aiuti_documentali import Documentali
from openpyxl import load_workbook
from sqlalchemy import select, update

from common import letture
from common.llm import LlmError
from common.tabelle_estrazione.modelli import Cella, Riga, Tabella

API = "/api/v1/tabelle-estrazione"
POLIZZA = "Polizza fideiussoria n. 777 a garanzia definitiva.\nGarante: Compagnia Esempio.\nSomma garantita euro 12.000,00.\n".encode()


def _modello(sistema, testo):
    if "garante" in testo.split("<<<")[0].lower():
        return {"presente": "Compagnia" in testo, "valore": "Compagnia Esempio", "frase": "Garante: Compagnia Esempio."}
    if "garantito" in testo.split("<<<")[0]:
        return {"presente": True, "valore": "12.000,00", "frase": "Somma garantita di 12.000,00 euro inventata"}
    return {"presente": False}


COLONNE = [{"titolo": "Garante", "domanda": "Chi è il garante?", "campo": "garante"},
           {"titolo": "Importo garantito", "domanda": "Qual è l'importo garantito?", "tipo": "importo", "campo": "importo"},
           {"titolo": "Scadenza", "domanda": "Quando scade?", "tipo": "data", "campo": "scadenza"}]  # fmt: skip


class Tabelle(Documentali):
    def _nuova(self, c, **altro):
        return self.ok(c.post(API, json={"titolo": "Polizze", "colonne": COLONNE, **altro}), 201)

    def test_flusso(self):
        c = self.client()
        t = self._nuova(c)
        base = f"{API}/{t['id']}"
        documenti = self.ok(c.get(f"{API}/documenti?contratto_id=1"))["documenti"]
        self.assertTrue(any(not d["leggibile"] for d in documenti))  # le scansioni si vedono, con il motivo
        note = next(d for d in documenti if d["nome"] == "note.txt")
        self.ok(c.post(f"{base}/documenti", json={"documenti": [note["id"]]}))
        self.ok(c.post(f"{base}/documenti", json={"documenti": [note["id"]]}))  # non si ripete
        r = self.file(c, f"{base}/file", ("polizza.txt", POLIZZA), codice=200)
        self.assertEqual((len(r["righe"]), r["conteggi"]["da_fare"]), (2, 6))
        r = self.ok(c.post(f"{base}/avvia"), 202)
        self.assertEqual(r["stato"], "in_coda")
        self.assertEqual(self.coda.messaggi, [{"documentale": "tabelle", "id": t["id"]}])
        self.assertEqual(c.put(base, json={"titolo": "Altro"}).status_code, 409)

        self.llm.risposta = _modello
        self.worker(4)  # due letture e due celle, poi si annulla
        r = self.ok(c.post(f"{base}/annulla"))
        self.assertEqual((r["stato"], r["conteggi"]["in_lavorazione"]), ("annullata", 0))
        fatte = r["conteggi"]["fatte"]
        self.assertGreater(fatte, 0)
        self.assertEqual(self.worker(), 1)  # il messaggio rimasto in coda non fa niente
        self.ok(c.post(f"{base}/avvia"), 202)
        prima = len(self.llm.richieste)
        self.worker()
        self.assertEqual(len(self.llm.richieste) - prima, 6 - fatte)  # le celle fatte non si rifanno

        r = self.ok(c.get(base))
        self.assertEqual((r["stato"], r["conteggi"]["fatte"]), ("completata", 6))
        polizza = next(x for x in r["righe"] if x["nome"] == "polizza.txt")
        per_titolo = {col["titolo"]: polizza["celle"][col["id"]] for col in r["colonne"]}
        self.assertEqual((per_titolo["Garante"]["esito"], per_titolo["Garante"]["valore"]), ("verificata", "Compagnia Esempio"))
        self.assertEqual(per_titolo["Importo garantito"]["esito"], "da_controllare")  # la frase non è nel documento
        self.assertEqual(per_titolo["Scadenza"]["esito"], "vuota")
        cella = self.ok(c.get(f"{base}/celle/{per_titolo['Garante']['id']}"))
        self.assertEqual(cella["estratto"]["frase"], "Garante: Compagnia Esempio.")
        self.assertIn("garanzia definitiva", cella["estratto"]["prima"])

        # correzione a mano: la proposta resta
        importo = f"{base}/celle/{per_titolo['Importo garantito']['id']}"
        self.assertEqual(c.put(importo, json={"valore": "tanto"}).status_code, 422)
        x = self.ok(c.put(importo, json={"valore": "12.500,00"}))
        self.assertEqual((x["valore"], x["valore_corretto"], x["corretta"]), ("12000.00", "12500.00", True))
        foglio = load_workbook(io.BytesIO(c.get(f"{base}/esporta?formato=xlsx").data))
        self.assertEqual(foglio.sheetnames, ["Polizze", "Fonti"])
        self.assertIn(12500, [v for r_ in foglio.worksheets[0].iter_rows(values_only=True) for v in r_])
        self.assertTrue(c.get(f"{base}/esporta?formato=csv").data)
        registro = load_workbook(io.BytesIO(c.get(f"{base}/registro/garanzie").data)).active
        self.assertEqual([x.value for x in registro[1]][:4], ["Contratto", "CIG", "Tipo", "Garante"])
        self.assertEqual(c.get(f"{base}/registro/subappalti").status_code, 422)

        # rifare la colonna lascia la correzione; cambiare la domanda rifà la colonna
        importo_id = next(x["id"] for x in r["colonne"] if x["titolo"] == "Importo garantito")
        self.ok(c.post(f"{base}/rifai", json={"colonna_id": importo_id}), 202)
        self.worker()
        self.assertEqual(self.ok(c.get(importo))["valore_corretto"], "12500.00")
        colonne = [dict(x) for x in r["colonne"]]
        colonne[2]["domanda"] = "In che data finisce?"
        r = self.ok(c.put(base, json={"colonne": colonne}))
        self.assertEqual((r["stato"], r["conteggi"]["da_fare"], r["conteggi"]["fatte"]), ("bozza", 2, 4))
        self.assertEqual(c.delete(base).status_code, 204)
        self.assertEqual(self.sql(lambda db: db.scalar(select(Cella.id).where(Cella.tabella_id == t["id"]))), None)

    def test_permessi(self):
        paolo, luca, lettore = self.client(), self.client("luca"), self.client("lettore")
        t = self._nuova(paolo)
        base = f"{API}/{t['id']}"
        documento = next(d for d in self.ok(paolo.get(f"{API}/documenti?contratto_id=1"))["documenti"] if d["leggibile"])
        self.assertEqual(self.ok(luca.get(f"{API}/documenti?contratto_id=1"))["documenti"], [])  # contratto di un altro RUP
        di_luca = self._nuova(luca)
        self.assertEqual(luca.post(f"{API}/{di_luca['id']}/documenti", json={"documenti": [documento["id"]]}).status_code, 404)
        self.assertEqual(luca.get(base).status_code, 404)  # la tabella è di chi la crea
        self.assertEqual(lettore.get(API).status_code, 200)
        self.assertEqual(lettore.post(API, json={"titolo": "Polizze", "colonne": COLONNE}).status_code, 403)
        self.assertEqual(self.app.test_client().get(API).status_code, 401)
        # il contratto passa a un altro RUP: il documento non si vede più nemmeno qui
        self.ok(paolo.post(f"{base}/documenti", json={"documenti": [documento["id"]]}))
        self.sql(lambda db: db.execute(update(Riga).where(Riga.tabella_id == t["id"]).values(contratto_id="5")))
        riga = self.ok(paolo.get(base))["righe"][0]
        self.assertEqual((riga["celle"], riga["contratto_id"]), ({}, None))
        self.assertIn("non più visibile", riga["nome"])

    def test_errori_e_ripresa(self):
        c = self.client()
        t = self._nuova(c, colonne=COLONNE[:1])
        base = f"{API}/{t['id']}"
        self.assertEqual(c.post(f"{base}/avvia").status_code, 409)  # niente documenti
        r = c.post(f"{base}/file", data={"file": [(io.BytesIO(b"MZ"), "virus.exe")]}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 422)
        self.file(c, f"{base}/file", ("polizza.txt", POLIZZA), codice=200)
        self.ok(c.post(f"{base}/avvia"), 202)
        self.llm.risposta = lambda s, t: LlmError("modello fermo")
        self.worker()
        r = self.ok(c.get(base))
        self.assertEqual((r["stato"], r["conteggi"]["errori"], len(self.llm.richieste)), ("completata", 1, 3))
        # il worker si ferma a metà di una cella: la manutenzione la ritrova e la rifà
        self.ok(c.post(f"{base}/avvia"), 202)
        self.coda.messaggi.clear()
        vecchio = letture.ora() - timedelta(hours=2)

        async def fermo(db):
            await db.execute(update(Cella).where(Cella.tabella_id == t["id"]).values(stato="in_corso", avviata_il=vecchio, tentativi=1))
            await db.execute(update(Tabella).where(Tabella.id == t["id"]).values(toccata_il=vecchio))
            from common.tabelle_estrazione.lavoro import fermi

            return await fermi(db, letture.ora() - timedelta(minutes=10))

        self.assertEqual(self.sql(fermo), [t["id"]])
        self.coda.messaggi.append({"documentale": "tabelle", "id": t["id"]})
        self.llm.risposta = _modello
        self.worker()
        r = self.ok(c.get(base))
        self.assertEqual((r["stato"], r["conteggi"]["fatte"], r["conteggi"]["errori"]), ("completata", 1, 0))

    def test_modelli(self):
        c = self.client()
        m = self.ok(c.get(f"{API}/modelli"))
        self.assertLessEqual({"garanzie", "contratti", "preventivi", "ape", "subappalti"}, {x["codice"] for x in m["modelli"]})
        self.assertEqual(len(self._nuova(c, colonne=None, modello="ape")["colonne"]), 7)
        mio = self.ok(c.post(f"{API}/modelli", json={"titolo": "Mio", "colonne": COLONNE, "condiviso": True}), 201)
        luca = self.client("luca")
        self.assertEqual(len(self._nuova(luca, colonne=None, modello=mio["codice"])["colonne"]), 3)
        self.assertEqual(luca.delete(f"{API}/modelli/{mio['codice']}").status_code, 404)
        self.assertEqual(c.delete(f"{API}/modelli/{mio['codice']}").status_code, 204)


if __name__ == "__main__":
    unittest.main()
