"""Gestione informativa via HTTP: obbligo, adempimenti, capitolato, offerte, piano con approvazione, consegne. Permessi, contratti non visibili, 409, file sbagliati. SQLite, servizio `bim` finto e worker vero.
    cd api/tests && python test_bim_informativa_api.py
Su un MySQL di prova con le migrazioni eseguite: BIM_TEST_DB=mysql+aiomysql://... python test_bim_informativa_api.py"""

from __future__ import annotations

import dataclasses
import io
import json
import unittest
import zipfile
from datetime import date, timedelta
from unittest import mock

from test_bim_api import ALTRO, B, ENTE, BimApi, W

from common import ricerca_documenti as rd
from common.tests.bim_ids_finto import IDS, ServizioConIds

N = B + "/informativa"
ONTOLOGIA = {"formato": "aura-ontologia-bim", "versione": 1, "classi": [
    {"codice": "MUR", "nome": "Muri", "classe_ifc": "IfcWall", "proprieta": [{"pset": "Ente", "nome": "Codice", "obbligatoria": True}]}]}  # fmt: skip
PDF = b"%PDF-1.4 finto"


def tutti(p):
    """Come un amministratore: ogni contratto è visibile."""
    return dataclasses.replace(p, modalita=rd.TUTTI)


class Informativa(BimApi):
    """Usa la preparazione di BimApi, non le sue prove (load_tests)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.servizio = ServizioConIds()
        cls.c, cls.collega, cls.lettore, cls.altro = cls._client(), cls._client("collega"), cls._client("lettore"), cls._client(base=ALTRO)
        r = cls.c.post(B + "/ontologia/importa", base_url=ENTE, data={"file": (io.BytesIO(json.dumps(ONTOLOGIA).encode()), "o.json")}, content_type="multipart/form-data")
        assert r.status_code == 200, r.get_data(as_text=True)

    def setUp(self):
        W.bim_automazioni._fermo_fino = W.bim_automazioni.datetime.min

    def _get(self, p, c=None):
        return self._ok((c or self.c).get(p, base_url=ENTE))

    def _manda(self, metodo, p, dati=None, stato=200, c=None):
        r = (c or self.c).open(p, method=metodo, base_url=ENTE, json=dati or {})
        return self._ok(r, stato) if stato != 204 else self.assertEqual(r.status_code, 204, r.get_data(as_text=True))

    def _file(self, p, dati=PDF, nome="atto.pdf", c=None, **campi):
        return (c or self.c).post(p, base_url=ENTE, data={"file": (io.BytesIO(dati), nome), **campi}, content_type="multipart/form-data")

    def _nuova(self, oggetto="Nuovo poliambulatorio", **k):
        return self._manda("POST", N, {"oggetto": oggetto, **k}, 201)

    def _visibili(self):
        vera = rd.permessi

        async def finta(*a):
            return tutti(await vera(*a))

        return mock.patch("routers.bim_informativa.rd.permessi", finta)

    # --- testata e adempimenti ---

    def test_obbligo(self):
        x = self._nuova(importo_lavori="3000000", tipo_intervento="nuova")
        self.assertEqual((x["obbligo"]["esito"], x["obbligo"]["mancano"], x["importo_lavori"], x["modificabile"]),
                         ("non_verificabile", ["data_avvio", "bene_culturale", "docfap_2024"], "3000000", True))  # fmt: skip
        dati = {"oggetto": x["oggetto"], "importo_lavori": 3000000, "tipo_intervento": "nuova", "data_avvio": "2026-05-01", "bene_culturale": False, "docfap_2024": False}
        y = self._manda("PATCH", f"{N}/{x['id']}", {**dati, "revisione": x["revisione"]})
        self.assertEqual((y["obbligo"]["esito"], y["revisione"]), ("obbligatorio", 2))
        self._no(self.collega.patch(f"{N}/{x['id']}", base_url=ENTE, json={**dati, "revisione": 1}), 409, "tecnico")
        for sbagliato in ({"oggetto": ""}, {"oggetto": "A", "importo_lavori": -1}, {"oggetto": "A", "tipo_intervento": "boh"}):
            self.assertEqual(self.c.post(N, base_url=ENTE, json=sbagliato).status_code, 422)
        self.assertIn(x["id"], [r["id"] for r in self._get(N, self.lettore)])
        self._no(self.lettore.patch(f"{N}/{x['id']}", base_url=ENTE, json={**dati, "revisione": 2}), 403)
        self._no(self.lettore.post(N, base_url=ENTE, json={"oggetto": "A"}), 403)
        self._no(self.altro.get(f"{N}/{x['id']}", base_url=ALTRO), 404)
        self.assertEqual([r for r in self._ok(self.altro.get(N, base_url=ALTRO)) if r["id"] == x["id"]], [])
        self.assertEqual(self._get(N + "/riferimenti")["obbligo"]["soglia"], 2000000)
        self._manda("DELETE", f"{N}/{x['id']}", stato=204)
        self._no(self.c.get(f"{N}/{x['id']}", base_url=ENTE), 404)

    def test_contratto_visibile(self):
        cid = self.contratto[0]
        elenco = self._get(N + "/contratti")
        self.assertIn(cid, [x["id"] for x in elenco])
        for x in elenco:  # di un incarico non si propone l'importo come costo dei lavori
            self.assertTrue(x["lavori"] or x["importo_lavori"] is None, x)
        if not next(x for x in elenco if x["id"] == cid)["modificabile"]:
            self._no(self.c.post(N, base_url=ENTE, json={"oggetto": "A", "contratto_id": cid}), 403, "tuoi contratti")
        self.assertTrue(any(x["importo_lavori"] for x in elenco))

        async def senza_contratti(voce):
            return "inattivo" if voce.startswith("contratti") else "usa"

        with mock.patch("routers.bim_informativa.permesso", senza_contratti):  # l'importo è di Contratti: chi non li vede non lo riceve da qui
            self.assertFalse(any(x["importo_lavori"] for x in self._get(N + "/contratti")))
        with self._visibili():
            x = self._nuova(contratto_id=cid)
            self.assertEqual((x["contratto"]["id"], x["modificabile"]), (cid, True))
            self._no(self.c.post(N, base_url=ENTE, json={"oggetto": "B", "contratto_id": cid}), 409, "già")
            self._no(self.c.post(N, base_url=ENTE, json={"oggetto": "B", "contratto_id": 10**9}), 422, "inesistente")
            libera = self._nuova("Senza contratto")
            self._no(self.c.patch(f"{N}/{libera['id']}", base_url=ENTE, json={"oggetto": "B", "contratto_id": cid, "revisione": 1}), 409, "già")
        y = self._get(f"{N}/{x['id']}")
        if not y["modificabile"]:  # chi non vede il contratto legge e non scrive niente, nemmeno nelle parti
            for metodo, p, dati in (("POST", f"{x['id']}/capitolati", {}), ("POST", f"{x['id']}/offerte", {"concorrente": "A"}), ("DELETE", x["id"], {}),
                                    ("POST", f"{x['id']}/consegne", {"titolo": "A", "scadenza": "2026-01-01"}),
                                    ("PUT", f"adempimenti/piano?informativa={x['id']}", {"stato": "fatto"})):  # fmt: skip
                self._no(self.c.open(f"{N}/{p}", method=metodo, base_url=ENTE, json=dati), 403, "tuoi contratti")

    def test_adempimenti(self):
        a = {x["codice"]: x for x in self._get(N + "/adempimenti")}
        self.assertEqual((set(a), a["atto_organizzativo"]["revisione"]), ({"formazione", "strumenti", "atto_organizzativo", "gestore_acdat", "gestore_processi", "acdat"}, 0))
        r = self._manda("PUT", N + "/adempimenti/atto_organizzativo", {"stato": "fatto", "data": "2026-02-01", "estremi": "Delibera 1/2026", "revisione": 0})
        x = next(x for x in r if x["codice"] == "atto_organizzativo")
        self.assertEqual((x["stato"], x["data"], x["revisione"], x["documento"]), ("fatto", "2026-02-01", 1, None))
        self._no(self.c.put(N + "/adempimenti/atto_organizzativo", base_url=ENTE, json={"stato": "da_fare", "revisione": 0}), 409)
        self._no(self.c.put(N + "/adempimenti/strumenti", base_url=ENTE, json={"stato": "non_dovuto"}), 422, "motivo")
        self._no(self.c.put(N + "/adempimenti/piano", base_url=ENTE, json={"stato": "fatto"}), 404)  # è dell'intervento
        d = next(x for x in self._ok(self._file(N + "/adempimenti/atto_organizzativo/documento"), 201) if x["codice"] == "atto_organizzativo")["documento"]
        f = self.c.get(f"{N}/documenti/{d['id']}", base_url=ENTE)
        self.assertEqual((f.data, f.mimetype, f.headers["X-Content-Type-Options"]), (PDF, "application/pdf", "nosniff"))
        self._no(self.lettore.get(f"{N}/documenti/{d['id']}", base_url=ENTE), 403)
        self._no(self.altro.get(f"{N}/documenti/{d['id']}", base_url=ALTRO), 404)
        self._no(self._file(N + "/adempimenti/acdat/documento", nome="a.exe"), 415, "Formato")
        self._no(self._file(N + "/adempimenti/acdat/documento", dati=b""), 422, "vuoto")
        self.assertEqual(next(x["documento"] for x in self._get(N + "/adempimenti") if x["codice"] == "acdat"), None)
        x = self._nuova()
        r = self._manda("PUT", f"{N}/adempimenti/coordinatore_flussi?informativa={x['id']}", {"stato": "in_corso", "persona": "Ufficio tecnico"})
        self.assertEqual({y["codice"]: y["stato"] for y in r}["coordinatore_flussi"], "in_corso")
        self.assertEqual({y["codice"]: y["stato"] for y in self._get(f"{N}/{x['id']}")["adempimenti"]}["coordinatore_flussi"], "in_corso")

    # --- capitolato, offerte, piano ---

    def _capitolato(self, id_: str, completo=True) -> dict:
        c = self._manda("POST", f"{N}/{id_}/capitolati", {}, 201)
        if completo:
            sezioni = [{**s, "testo": s["testo"].replace("[da completare", "(deciso").replace("]", ")")} for s in c["sezioni"]]
            c = self._manda("PATCH", f"{N}/capitolati/{c['id']}", {"revisione": c["revisione"], "sezioni": sezioni})
        return c

    def test_capitolato(self):
        x = self._nuova("Nuova ala")
        c = self._capitolato(x["id"], completo=False)
        self.assertEqual((c["numero"], c["stato"], [r["codice"] for r in c["livelli"]]), (1, "bozza", ["MUR"]))
        self.assertIn("Nuova ala", c["sezioni"][0]["testo"])
        self._no(self.c.post(f"{N}/capitolati/{c['id']}/stato", base_url=ENTE, json={"revisione": 1, "stato": "approvato"}), 422, "da completare")
        self._no(self.c.patch(f"{N}/capitolati/{c['id']}", base_url=ENTE, json={"revisione": 1, "livelli": [{"codice": "A", "classe": "A", "pfte": "x"}]}), 422, "non previsto")
        self._no(self.c.patch(f"{N}/capitolati/{c['id']}", base_url=ENTE, json={"revisione": 1, "livelli": [{"codice": ["A"]}]}), 422)
        # la tabella dei livelli: una riga tolta torna con le classi dell'ontologia
        c = self._manda("PATCH", f"{N}/capitolati/{c['id']}", {"revisione": 1, "livelli": []})
        c = self._manda("POST", f"{N}/capitolati/{c['id']}/livelli", {"revisione": 2})
        self.assertEqual((c["aggiunte"], c["livelli"][0]["informazioni"]), (1, "Codice (Ente)"))
        # IDS: dell'ontologia, dell'archivio, e una copia che non cambia più
        c = self._manda("PUT", f"{N}/capitolati/{c['id']}/ids", {"revisione": 3, "ids": "ontologia"})
        self.assertEqual((c["ids"]["versione"], c["ids"]["elenco"]), (None, ["MUR - Muri"]))
        i = self._ok(self._file(B + "/ids", IDS, "Fuoco.ids"), 201)
        self._no(self.c.put(f"{N}/capitolati/{c['id']}/ids", base_url=ENTE, json={"revisione": 4, "ids": "boh"}), 404)
        c = self._manda("PUT", f"{N}/capitolati/{c['id']}/ids", {"revisione": 4, "ids": i["id"]})
        self.assertEqual((c["ids"]["versione"], c["ids"]["specifiche"]), (1, 2))
        self._ok(self._file(f"{B}/ids/{i['id']}/versioni", IDS.replace(b"Almeno una scala", b"Almeno due scale"), "Fuoco.ids"), 201)
        self.assertEqual(self.c.get(f"{N}/documenti/{c['ids']['documento_id']}", base_url=ENTE).data, IDS)
        # Word e foglio
        w = self.c.get(f"{N}/capitolati/{c['id']}/word", base_url=ENTE)
        self.assertIn("capitolato_informativo_v1_bozza.docx", w.headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(w.data)) as z:
            self.assertIn("Nuova ala", z.read("word/document.xml").decode())
        for formato in ("xlsx", "ods", "csv"):
            f = self.c.get(f"{N}/capitolati/{c['id']}/livelli?formato={formato}", base_url=ENTE)
            self.assertEqual((f.status_code, f.data[:2] == b"PK"), (200, formato != "csv"))
        self.assertIn("Come costruito", f.data.decode("utf-8-sig"))
        for p in ("word", "livelli"):
            self._no(self.lettore.get(f"{N}/capitolati/{c['id']}/{p}", base_url=ENTE), 403)
        # approvazione: non si cambia più, la versione nuova parte da lì e la supera
        sezioni = [{**s, "testo": s["testo"].replace("[da completare", "(deciso").replace("]", ")")} for s in c["sezioni"]]
        c = self._manda("PATCH", f"{N}/capitolati/{c['id']}", {"revisione": c["revisione"], "sezioni": sezioni})
        self._no(self.c.post(f"{N}/capitolati/{c['id']}/stato", base_url=ENTE, json={"revisione": 1, "stato": "approvato"}), 409)
        c = self._manda("POST", f"{N}/capitolati/{c['id']}/stato", {"revisione": c["revisione"], "stato": "approvato"})
        self.assertEqual((c["stato"], c["approvato_da"]), ("approvato", "tecnico"))
        self._no(self.c.patch(f"{N}/capitolati/{c['id']}", base_url=ENTE, json={"revisione": c["revisione"], "titolo": "X"}), 409, "nuova versione")
        self._no(self.c.delete(f"{N}/capitolati/{c['id']}", base_url=ENTE), 409)
        d = self._manda("POST", f"{N}/{x['id']}/capitolati", {"da": c["id"]}, 201)
        self.assertEqual((d["numero"], d["stato"], d["sezioni"], d["ids"]), (2, "bozza", c["sezioni"], c["ids"]))
        self._manda("POST", f"{N}/capitolati/{d['id']}/stato", {"revisione": 1, "stato": "approvato"})
        self.assertEqual([(y["numero"], y["stato"]) for y in self._get(f"{N}/{x['id']}")["capitolati"]], [(2, "approvato"), (1, "superato")])
        self._no(self.c.post(f"{N}/{self._nuova()['id']}/capitolati", base_url=ENTE, json={"da": c["id"]}), 404)

    def test_offerte(self):
        x = self._nuova()
        self._capitolato(x["id"])
        r = self._manda("POST", f"{N}/{x['id']}/offerte", {"concorrente": "Impresa Alfa", "risposte": [{"sezione": "formati", "testo": "IFC4"}, {"sezione": "usi", "testo": ""}]}, 201)
        r = self._manda("POST", f"{N}/{x['id']}/offerte", {"concorrente": "Impresa Beta"}, 201)
        a, b = r["offerte"]
        # quante offerte sono arrivate è riservato come le offerte
        conto = lambda c: next(y["offerte"] for y in self._get(N, c) if y["id"] == x["id"])  # noqa: E731
        self.assertEqual((conto(self.c), conto(self.lettore)), (2, None))
        riga = next(y for y in r["confronto"] if y["sezione"] == "formati")
        self.assertEqual(riga["risposte"], {a["id"]: "IFC4", b["id"]: None})
        self.assertNotIn("punteggio", json.dumps(r))
        r = self._manda("POST", f"{N}/offerte/{a['id']}/note", {"sezione": "formati", "commissario": "Commissario 1", "testo": "Chiaro"}, 201)
        self._no(self.c.post(f"{N}/offerte/{a['id']}/note", base_url=ENTE, json={"sezione": "boh", "commissario": "C", "testo": "x"}), 422)
        nota = r["note"][0]
        self.assertTrue(nota["mia"])
        self.assertFalse(self._get(f"{N}/{x['id']}/offerte", self.collega)["note"][0]["mia"])
        self._no(self.collega.patch(f"{N}/note/{nota['id']}", base_url=ENTE, json={"commissario": "C", "testo": "x"}), 403, "scritto tu")
        self._no(self.collega.delete(f"{N}/note/{nota['id']}", base_url=ENTE), 403)
        self.assertEqual(self._manda("PATCH", f"{N}/note/{nota['id']}", {"commissario": "Commissario 1", "testo": "Molto chiaro"})["note"][0]["testo"], "Molto chiaro")
        f = self.c.get(f"{N}/{x['id']}/offerte/esporta?formato=csv", base_url=ENTE).data.decode("utf-8-sig")
        self.assertIn("Impresa Beta", f)
        self.assertIn("Non risponde", f)
        self.assertIn("Commissario 1: Molto chiaro", f)
        # un solo affidatario
        self._manda("PATCH", f"{N}/offerte/{a['id']}", {"revisione": 1, "affidatario": True})
        r = self._manda("PATCH", f"{N}/offerte/{b['id']}", {"revisione": 1, "affidatario": True, "risposte": {"usi": "Tutti"}})
        self.assertEqual([y["affidatario"] for y in r["offerte"]], [False, True])
        self._no(self.c.patch(f"{N}/offerte/{b['id']}", base_url=ENTE, json={"revisione": 1, "concorrente": "X"}), 409)
        self.assertEqual(self._ok(self._file(f"{N}/offerte/{b['id']}/documento", nome="offerta.pdf"), 201)["offerte"][1]["documento"]["nome"], "offerta.pdf")
        self._manda("DELETE", f"{N}/note/{nota['id']}", stato=204)
        self._manda("DELETE", f"{N}/offerte/{a['id']}", stato=204)
        self.assertEqual(len(self._get(f"{N}/{x['id']}/offerte")["offerte"]), 1)

    def test_piano_e_approvazione(self):
        x = self._nuova()
        self._no(self.c.post(f"{N}/{x['id']}/piani", base_url=ENTE), 422, "File")
        self._capitolato(x["id"])
        o = self._manda("POST", f"{N}/{x['id']}/offerte", {"concorrente": "Impresa Alfa", "risposte": [{"sezione": "formati", "testo": "IFC4"}]}, 201)["offerte"][0]
        self._manda("PATCH", f"{N}/offerte/{o['id']}", {"revisione": 1, "affidatario": True})
        r = self._ok(self._file(f"{N}/{x['id']}/piani", nome="piano.pdf", data="2026-05-02"), 201)
        p = r["piani"][0]
        self.assertEqual((p["numero"], p["data"], p["stato"], r["affidatario"]), (1, "2026-05-02", "in_lavorazione", "Impresa Alfa"))
        self.assertEqual(next(s for s in r["sezioni"] if s["codice"] == "formati")["offerta"], "IFC4")
        self._no(self._file(f"{N}/{x['id']}/piani", nome="uguale.pdf"), 409, "stesso file")
        self._no(self._file(f"{N}/{x['id']}/piani", PDF + b"2", data="domani"), 422, "Data")
        self._no(self.c.patch(f"{N}/piani/{p['id']}", base_url=ENTE, json={"revisione": 1, "differenze": {"formati": {"offerta": "diverso"}}}), 422, "nota")
        r = self._manda("PATCH", f"{N}/piani/{p['id']}", {"revisione": 1, "differenze": {"formati": {"capitolato": "uguale", "offerta": "diverso", "nota": "IFC2X3"}}})
        self.assertEqual(r["piani"][0]["conti"]["diverse"], 1)
        # approvazione con il flusso delle versioni e delle tavole: chi carica il file per l'affidatario lo può approvare
        ap = f"{B}/approvazioni/piano/{p['id']}"
        io_ = next(u for u in self._get(B + "/utenti?per=piano&q=tecnico"))["id"]
        self._no(self.lettore.post(ap, base_url=ENTE, json={"azione": "condividi"}), 403)
        self._no(self.altro.get(ap, base_url=ALTRO), 404)
        self._manda("POST", ap, {"azione": "manda", "approva_id": io_})
        self.assertEqual(self._manda("POST", ap, {"azione": "approva"})["stato"], "approvata")
        self._no(self.c.patch(f"{N}/piani/{p['id']}", base_url=ENTE, json={"revisione": 2, "nota": "x"}), 409, "approvata")
        self._no(self.c.delete(f"{N}/piani/{p['id']}", base_url=ENTE), 409)
        due = self._ok(self._file(f"{N}/{x['id']}/piani", PDF + b" 2"), 201)["piani"][0]
        self.assertEqual((due["numero"], due["differenze"]), (2, {}))
        ap = f"{B}/approvazioni/piano/{due['id']}"
        self._manda("POST", ap, {"azione": "manda", "approva_id": io_})
        self._manda("POST", ap, {"azione": "approva"})
        self.assertEqual([y["stato"] for y in self._get(f"{N}/{x['id']}/piani")["piani"]], ["approvata", "superata"])
        self.assertEqual(next(y for y in self._get(N) if y["id"] == x["id"])["piano"], {"numero": 2, "stato": "approvata"})

    def test_consegne(self):
        x = self._nuova()
        m, v = self._pronta(self.c, "Consegne", b"\n" * 7)
        oggi = date.today()
        r = self._manda("POST", f"{N}/{x['id']}/consegne", {"titolo": "Esecutivo", "scadenza": oggi.isoformat(), "modello_id": m}, 201)
        self.assertEqual((r[0]["stato"], r[0]["versione"]["id"], r[0]["modello"]), ("consegnata", v, "Consegne"))
        r = self._manda("POST", f"{N}/{x['id']}/consegne", {"titolo": "Prima", "scadenza": (oggi - timedelta(3)).isoformat(), "modello_id": m}, 201)
        self.assertEqual([(y["titolo"], y["stato"], y["giorni"]) for y in r], [("Prima", "in_ritardo", 3), ("Esecutivo", "in_attesa", 0)])
        # la versione era per l'esecutivo: lo dice chi controlla
        r = self._manda("PATCH", f"{N}/consegne/{r[1]['id']}", {"revisione": 1, "titolo": "Esecutivo", "scadenza": oggi.isoformat(), "modello_id": m, "versione_id": v})
        self.assertEqual([y["stato"] for y in r], ["mancante", "consegnata"])
        self._no(self.c.patch(f"{N}/consegne/{r[1]['id']}", base_url=ENTE, json={"revisione": 1, "titolo": "E", "scadenza": "2026-01-01"}), 409)
        for sbagliata, stato in (({"modello_id": "boh"}, 404), ({"modello_id": m, "versione_id": "boh"}, 422), ({"versione_id": v}, 422), ({"scadenza": "boh"}, 422)):
            self.assertEqual(self.c.post(f"{N}/{x['id']}/consegne", base_url=ENTE, json={"titolo": "A", "scadenza": "2026-01-01", **sbagliata}).status_code, stato)
        self.assertIn(m, [y["id"] for y in self._get(N + "/modelli?q=Conse")])
        self._manda("DELETE", f"{N}/consegne/{r[0]['id']}", stato=204)
        self.assertEqual(len(self._get(f"{N}/{x['id']}/consegne")), 1)


def load_tests(loader, _tests, _pattern):
    nomi = [n for n in vars(Informativa) if n.startswith("test_")]
    return unittest.TestSuite(map(Informativa, nomi))


if __name__ == "__main__":
    unittest.main(verbosity=2)
