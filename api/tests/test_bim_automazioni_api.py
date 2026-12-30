"""BIM via HTTP: archivio degli IDS (caricamento, versioni, eliminazione, IDS dall'ontologia, esecuzione dal worker) e automazioni
(modifica, seguire, «Esegui adesso», registro), permessi e isolamento fra enti. SQLite e servizio `bim` finto, worker vero.
    cd api/tests && python test_bim_automazioni_api.py
Su un MySQL di prova con le migrazioni eseguite: BIM_TEST_DB=mysql+aiomysql://... python test_bim_automazioni_api.py
"""

from __future__ import annotations

import io
import json
import unittest

from test_bim_api import ALTRO, B, ENTE, BimApi, W

from common.tests.bim_finto import IFC, PORTA
from common.tests.bim_ids_finto import IDS, ServizioConIds

ONTOLOGIA = {"formato": "aura-ontologia-bim", "versione": 1, "classi": [
    {"codice": "MUR", "nome": "Muri", "classe_ifc": "IfcWall", "proprieta": [{"pset": "Ente", "nome": "Codice", "obbligatoria": True}]}]}  # fmt: skip


class AutomazioniApi(BimApi):
    """Usa la preparazione di BimApi, non le sue prove (load_tests)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.servizio = ServizioConIds()
        cls.c, cls.lettore, cls.altro = cls._client(), cls._client("lettore"), cls._client(base=ALTRO)

    def setUp(self):
        W.bim_automazioni._fermo_fino = W.bim_automazioni.datetime.min

    def _file(self, c=None, dati=IDS, percorso="/ids", nome="Fuoco.ids", **campi):
        return (c or self.c).post(B + percorso, base_url=ENTE, data={"file": (io.BytesIO(dati), nome), **campi}, content_type="multipart/form-data")

    def _get(self, p, c=None):
        return self._ok((c or self.c).get(B + p, base_url=ENTE))

    def _post(self, p, dati, stato=201, c=None):
        return self._ok((c or self.c).post(B + p, base_url=ENTE, json=dati), stato)

    def _lavora(self):
        for _ in range(4):
            self._coda()

    def test_archivio(self):
        x = self._ok(self._file(note=" Per i bandi "), 201)
        self.assertEqual((x["titolo"], x["note"], x["numero"], x["specifiche"], x["nome_file"], x["creato_da"]),
                         ("Requisiti del fuoco", "Per i bandi", 1, 2, "Fuoco.ids", "tecnico"))  # fmt: skip
        s = x["elenco_specifiche"][0]
        self.assertEqual((s["nome"], s["richiede"], s["obbligo_testo"]),
                         ("Muri REI", ["Proprietà «FireRating» del gruppo «Pset_WallCommon» compilata"], "Deve esserci almeno un elemento"))  # fmt: skip
        id_ = x["id"]
        # versioni: lo stesso file no, uno nuovo sì; il file torna com'era
        self._no(self._file(percorso=f"/ids/{id_}/versioni"), 409, "stesso file")
        nuovo = IDS.replace(b"Almeno una scala", b"Almeno due scale")
        due = self._ok(self._file(percorso=f"/ids/{id_}/versioni", dati=nuovo, nota="corretto"), 201)
        self.assertEqual((due["numero"], due["versioni"], [v["nota"] for v in due["elenco_versioni"]]), (2, 2, ["corretto", None]))
        r = self.c.get(f"{B}/ids/{id_}/file", base_url=ENTE)
        self.assertEqual((r.data, "attachment" in r.headers["Content-Disposition"], "Requisiti_del_fuoco_v2.ids" in r.headers["Content-Disposition"]), (nuovo, True, True))
        self.assertEqual(self.c.get(f"{B}/ids/{id_}/file?versione=1", base_url=ENTE).data, IDS)
        self._no(self.c.get(f"{B}/ids/{id_}/file?versione=9", base_url=ENTE), 404)
        self.assertEqual(self._get(f"/ids/{id_}?versione=1")["elenco_specifiche"][1]["nome"], "Almeno una scala")
        self.assertEqual(self._ok(self.c.patch(f"{B}/ids/{id_}", base_url=ENTE, json={"titolo": "Fuoco"}))["titolo"], "Fuoco")
        self.assertEqual([(y["titolo"], y["numero"], y["versioni"]) for y in self._get("/ids") if y["id"] == id_], [("Fuoco", 2, 2)])
        # file che non vanno
        for dati, nome, parola in ((b"<html/>", "a.ids", "<ids>"), (b'<!DOCTYPE x [<!ENTITY a "b">]><ids/>', "a.ids", "DTD"), (IDS, "a.pdf", ".ids"), (b"", "a.ids", "vuoto")):
            self._no(self._file(dati=dati, nome=nome), 422, parola)
        # permessi: chi ha «Mostra» legge e lo passa al visualizzatore, non scarica né cambia
        self.assertEqual(self._get(f"/ids/{id_}", self.lettore)["titolo"], "Fuoco")
        r = self.lettore.get(f"{B}/ids/{id_}/xml", base_url=ENTE)
        self.assertEqual((r.status_code, r.mimetype, r.headers["X-Content-Type-Options"]), (200, "text/plain", "nosniff"))
        self.assertIn(b"Almeno due scale", r.data)
        self._no(self.lettore.get(f"{B}/ids/{id_}/file", base_url=ENTE), 403)
        self._no(self._file(self.lettore), 403)
        # un altro ente non lo vede
        self._no(self.altro.get(f"{B}/ids/{id_}", base_url=ALTRO), 404)
        self.assertEqual([y for y in self._ok(self.altro.get(B + "/ids", base_url=ALTRO)) if y["id"] == id_], [])
        self.assertEqual(self.c.delete(f"{B}/ids/{id_}", base_url=ENTE).status_code, 204)
        self._no(self.c.get(f"{B}/ids/{id_}", base_url=ENTE), 404)

    def test_dall_ontologia_ed_esecuzione(self):
        self._no(self.altro.get(B + "/ids/ontologia", base_url=ALTRO), 422, "Nessuna specifica")
        self._ok(self.c.post(B + "/ontologia/importa", base_url=ENTE, data={"file": (io.BytesIO(json.dumps(ONTOLOGIA).encode()), "o.json")}, content_type="multipart/form-data"))
        prima = self._get("/ids")[0]
        self.assertEqual((prima["id"], prima["ontologia"], prima["specifiche"] >= 1), ("ontologia", True, True))
        self.assertIn("MUR - Muri", [s["nome"] for s in self._get("/ids/ontologia")["elenco_specifiche"]])
        self.assertIn(b"MUR - Muri", self.c.get(f"{B}/ids/ontologia/file", base_url=ENTE).data)

        x = self._ok(self._file(titolo="Fuoco"), 201)["id"]
        _, v = self._pronta(self.c, "Edificio", b"\n")
        self._no(self.lettore.post(B + "/ids/esegui", base_url=ENTE, json={"ids": [x], "versioni": [v]}), 403)
        self._no(self.c.post(B + "/ids/esegui", base_url=ENTE, json={"ids": [x], "versioni": ["boh"]}), 422, "non c'è più")
        self._no(self.c.post(B + "/ids/esegui", base_url=ENTE, json={"ids": ["boh"], "versioni": [v]}), 422, "archivio")
        r = self._post("/ids/esegui", {"ids": [x, "ontologia"], "versioni": [v], "sede_id": self.sede["id"]}, 202)
        self._lavora()
        uno, due = (self._get(f"/verifiche/{i}") for i in r["verifiche"])
        self.assertEqual((uno["tipo"], uno["stato"], uno["titolo"], uno["riepilogo"]["superate"], uno["riepilogo"]["non_superate"]), ("ids", "pronto", "Fuoco – Edificio (v1)", 1, 1))
        self.assertEqual((uno["esiti"][0]["versione"], uno["esiti"][0]["motivo"], uno["esiti"][0]["stato"]), (v, "Manca la proprietà FireRating", "nuovo"))
        self.assertEqual(due["riepilogo"]["file"], "ontologia_bim.ids")
        # la stessa verifica fatta di nuovo riprende gli stati già dati
        self._ok(self.c.put(f"{B}/verifiche/{uno['id']}/esiti/{uno['esiti'][0]['chiave']}", base_url=ENTE, json={"stato": "accettato", "nota": "ok"}))
        dopo = self._post("/ids/esegui", {"ids": [x], "versioni": [v]}, 202)["verifiche"][0]
        self._lavora()
        e = self._get(f"/verifiche/{dopo}")
        self.assertEqual((e["esiti"][0]["stato"], e["riepilogo"]["nuovi"], e["riepilogo"]["confermati"]), ("accettato", 0, 1))

    def test_automazioni(self):
        x = self._ok(self._file(titolo="Fuoco"), 201)["id"]
        m, v1 = self._pronta(self.c, "Centrale", b"\n\n")
        for dati, parola in (({}, "almeno un controllo"), ({"passi": {"ids": ["boh"]}}, "Un IDS"), ({"passi": {"confronto": True}, "modello_id": "boh"}, "modello"),
                             ({"passi": {"confronto": True}, "segnalazioni": True}, "almeno una matrice"), ({"passi": {"matrici": ["boh"]}}, "Una matrice")):  # fmt: skip
            self._no(self.c.post(B + "/automazioni", base_url=ENTE, json={"titolo": "A", "passi": {}, **dati}), 422, parola)
        a = self._post("/automazioni", {"titolo": "Controlli", "modello_id": m, "passi": {"confronto": True, "ids": [x]}})
        self.assertEqual((a["sede_id"], a["modello"], a["attiva"], a["segnalazioni"], a["nomi"]["ids"], a["ultima"]),
                         (self.sede["id"], "Centrale", True, False, [{"id": x, "titolo": "Fuoco"}], None))  # fmt: skip
        id_ = a["id"]
        self._no(self.lettore.post(B + "/automazioni", base_url=ENTE, json={"titolo": "A", "passi": {"confronto": True}}), 403)
        self._no(self.altro.get(f"{B}/automazioni/{id_}", base_url=ALTRO), 404)
        # ognuno segue per sé, anche con «Mostra»
        self._ok(self.lettore.put(f"{B}/automazioni/{id_}/segui", base_url=ENTE, json={"quando": "problemi"}))
        self._ok(self.c.put(f"{B}/automazioni/{id_}/segui", base_url=ENTE, json={"quando": "tutte"}))
        self._ok(self.c.put(f"{B}/automazioni/{id_}/segui", base_url=ENTE, json={"quando": None}))
        self._no(self.c.put(f"{B}/automazioni/{id_}/segui", base_url=ENTE, json={"quando": "mai"}), 422)
        self.assertEqual([(y["segui"], y["seguaci"]) for y in (self._get(f"/automazioni/{id_}", c) for c in (self.c, self.lettore))], [(None, 1), ("problemi", 1)])

        # arriva la versione 2
        v2 = self._ok(self._carica(self.c, m, IFC + b"\n\n\n"), 201)["id"]
        self._lavora()
        e = self._get(f"/automazioni/{id_}/esecuzioni")
        self.assertEqual([(y["versione_id"], y["versione"], y["stato"], y["origine"], y["problemi"], y["nuovi"]) for y in e], [(v2, 2, "finita", "versione", 1, 1)], e)
        self.assertEqual([(p["tipo"], p["stato"]) for p in e[0]["passi"]], [("confronto", "fatto"), ("ids", "fatto")])
        self.assertEqual(self._get(f"/verifiche/{e[0]['passi'][0]['verifiche'][0]}")["versioni"], [v1, v2])
        self.assertEqual(self._get(f"/automazioni?sede_id={self.sede['id']}")[-1]["ultima"]["id"] is not None, True)

        # «Esegui adesso»: sull'ultima versione; due volte insieme no
        self._no(self.lettore.post(f"{B}/automazioni/{id_}/esegui", base_url=ENTE, json={}), 403)
        self.servizio.falliti = [PORTA]
        self.assertEqual(len(self._post(f"/automazioni/{id_}/esegui", {}, 202)["esecuzioni"]), 1)
        self._no(self.c.post(f"{B}/automazioni/{id_}/esegui", base_url=ENTE, json={}), 409, "già in corso")
        self._lavora()
        self.assertEqual(sorted((y["origine"], y["stato"], y["nuovi"]) for y in self._get(f"/esecuzioni?sede_id={self.sede['id']}") if y["automazione_id"] == id_),
                         [("utente", "finita", 1), ("versione", "finita", 1)])  # fmt: skip
        self.assertEqual(self._post(f"/automazioni/{id_}/esegui", {"versioni": [v1]}, 202)["esecuzioni"] != [], True)
        self._no(self.c.post(f"{B}/automazioni/{id_}/esegui", base_url=ENTE, json={"versioni": ["boh"]}), 422)
        self._lavora()

        # spenta: una versione nuova non fa partire niente; modifica senza perdere i passi
        y = self._ok(self.c.patch(f"{B}/automazioni/{id_}", base_url=ENTE, json={"attiva": False}))
        self.assertEqual((y["attiva"], y["passi"]["ids"], y["titolo"], y["modello_id"]), (False, [x], "Controlli", m))
        self._ok(self._carica(self.c, m, IFC + b"\n\n\n\n"), 201)
        self._lavora()
        self.assertEqual(len(self._get(f"/automazioni/{id_}/esecuzioni")), 3)
        # l'IDS eliminato si vede nell'automazione, che si può ancora modificare
        self.c.delete(f"{B}/ids/{x}", base_url=ENTE)
        y = self._ok(self.c.patch(f"{B}/automazioni/{id_}", base_url=ENTE, json={"passi": {"ids": [x], "confronto": False}}))
        self.assertEqual(y["nomi"]["ids"], [{"id": x, "titolo": None}])
        self.assertEqual(self.c.delete(f"{B}/automazioni/{id_}", base_url=ENTE).status_code, 204)
        self._no(self.c.get(f"{B}/automazioni/{id_}", base_url=ENTE), 404)
        self.assertEqual(len([y for y in self._get("/esecuzioni") if y["automazione_id"] == id_]), 3)  # il registro resta


def load_tests(loader, _tests, _pattern):
    return unittest.TestSuite(AutomazioniApi(n) for n in vars(AutomazioniApi) if n.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
