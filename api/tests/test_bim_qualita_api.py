"""Qualità dei modelli via HTTP: quadro della sede, controlli messi in coda una volta sola, matrici personali, permessi. SQLite, servizio `bim`
finto e worker vero.
    cd api/tests && python test_bim_qualita_api.py
Su un MySQL di prova con le migrazioni eseguite: BIM_TEST_DB=mysql+aiomysql://... python test_bim_qualita_api.py"""

from __future__ import annotations

import io
import json
import unittest

from test_bim_api import ALTRO, B, ENTE, BimApi, W

from common.tests.bim_ids_finto import IDS, ServizioConIds

ONTOLOGIA = {"formato": "aura-ontologia-bim", "versione": 1, "classi": [
    {"codice": "MUR", "nome": "Muri", "classe_ifc": "IfcWall", "proprieta": [{"pset": "Ente", "nome": "Codice", "obbligatoria": True}]}]}  # fmt: skip


class Qualita(BimApi):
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
        return self._ok((c or self.c).open(p, method=metodo, base_url=ENTE, json=dati or {}), stato)

    def _file(self, p, dati, nome):
        return self.c.post(p, base_url=ENTE, data={"file": (io.BytesIO(dati), nome)}, content_type="multipart/form-data")

    def test_qualita(self):
        q, sede = B + "/qualita", self.sede["id"]
        m, v = self._pronta(self.c, "Qualità", b"\n" * 9)
        self._no(self.c.get(q, base_url=ENTE), 422, "sede")
        mio = lambda: next(x for x in self._get(f"{q}?sede_id={sede}", self.lettore)["modelli"] if x["id"] == m)  # noqa: E731
        x = mio()
        self.assertEqual({k: (y["stato"], y["valore"]) for k, y in x["controlli"].items()}, {k: ("mai", None) for k in ("ontologia", "ids", "codici", "interferenze")})
        self.assertEqual((x["ultima_versione"]["id"], x["segnalazioni"]), (v, 0))
        p = self._get(f"{q}/possibili?sede_id={sede}")
        self.assertEqual((p["ids"][0]["id"], sorted(p["impedimenti"])), ("ontologia", ["codici", "interferenze"]))
        chiedi = lambda **k: {"sede_id": sede, "modelli": [m], **k}  # noqa: E731
        self._no(self.lettore.post(q + "/controlla", base_url=ENTE, json=chiedi(controlli=["ontologia"])), 403)
        for dati, parola in ((chiedi(controlli=["codici"]), "formati"), (chiedi(controlli=["ids"]), "almeno un IDS"), (chiedi(controlli=["interferenze"]), "matrice"),
                             (chiedi(controlli=["interferenze"], matrici=["boh"]), "non c'è più")):  # fmt: skip
            self._no(self.c.post(q + "/controlla", base_url=ENTE, json=dati), 422, parola)
        self.assertEqual(self.c.post(q + "/controlla", base_url=ENTE, json=chiedi(controlli=[])).status_code, 422)
        i = self._ok(self._file(B + "/ids", IDS, "Fuoco.ids"), 201)["id"]
        r = self._manda("POST", q + "/controlla", chiedi(controlli=["ontologia", "ids"], ids=[i]), 202)
        self.assertEqual((len(r["verifiche"]), r["saltati"]), (2, []))
        self.assertEqual(mio()["controlli"]["ontologia"]["stato"], "in_corso")
        # due volte non si mette in coda due volte
        r = self._manda("POST", q + "/controlla", chiedi(controlli=["ontologia", "ids"], ids=[i], rifai=True), 202)
        self.assertEqual((r["verifiche"], len(r["saltati"])), ([], 2))
        for _ in range(3):
            self._coda()
        c = mio()["controlli"]
        self.assertEqual(c["ids"]["verifiche"][0]["titolo"], "Requisiti del fuoco – Qualità (v1)")
        self.assertEqual((c["ontologia"]["stato"], c["ids"]["stato"], c["ids"]["valore"]), ("fatto", "fatto", 1))
        verifica = self._get(f"{B}/verifiche/{c['ontologia']['verifiche'][0]['id']}")
        self.assertEqual(verifica["riepilogo"]["mancanze"], c["ontologia"]["valore"])
        self.assertEqual(self._manda("POST", q + "/controlla", chiedi(controlli=["ontologia"]), 202)["verifiche"], [])
        self.assertEqual(len(self._manda("POST", q + "/controlla", chiedi(controlli=["ontologia"], rifai=True), 202)["verifiche"]), 1)
        # l'IDS cambia: il controllo di prima non basta più
        self._ok(self._file(f"{B}/ids/{i}/versioni", IDS.replace(b"Almeno una scala", b"Almeno due scale"), "Fuoco.ids"), 201)
        c = mio()["controlli"]["ids"]
        self.assertEqual((c["stato"], c["valore"], "Requisiti cambiati" in c["note"][0]), ("vecchio", 1, True))
        self.assertEqual(len(self._manda("POST", q + "/controlla", chiedi(controlli=["ids"], ids=[i]), 202)["verifiche"]), 1)
        # segnalazioni aperte; un altro ente non vede niente
        s = self._ok(self.c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "Porta", "sede_id": sede, "versioni": [v]}), 201)
        self.assertEqual(mio()["segnalazioni"], 1)
        self._ok(self.c.patch(f"{B}/segnalazioni/{s['id']}", base_url=ENTE, json={"stato": "Chiusa"}))
        self.assertEqual(mio()["segnalazioni"], 0)
        self.assertEqual(self._ok(self.altro.get(f"{q}?sede_id={sede}", base_url=ALTRO))["modelli"], [])

    def test_qualita_interferenze(self):
        from common.bim import verifiche as V

        q, sede = B + "/qualita", self.sede["id"]
        a, va = self._pronta(self.c, "Quadro A", b"\n" * 11)
        b, vb = self._pronta(self.c, "Quadro B", b"\n" * 12)
        g = [self._ok(self.c.post(B + "/gruppi", base_url=ENTE, json={"titolo": t, "sede_id": sede, "modelli": [m]}), 201)["id"] for t, m in (("GA", a), ("GB", b))]
        x = self._ok(self.c.post(B + "/matrici", base_url=ENTE, json={"titolo": "Mia", "sede_id": sede, "coppie": [{"a": g[0], "b": g[1]}]}), 201)["id"]
        r = self._manda("POST", q + "/controlla", {"sede_id": sede, "modelli": [a], "controlli": ["interferenze"], "matrici": [x]}, 202)
        self.assertEqual(len(r["verifiche"]), 1)
        esiti = V.comprimi([{"chiave": k, "a": {"modello": 0, "guid": k}, "b": {"modello": 1, "guid": k}} for k in ("k1", "k2")])
        self._sql(f"UPDATE bim_verifiche SET stato = 'pronto', riepilogo = '{{\"trovati\": 2}}', finita_il = creato_il, esiti = '{esiti.replace(chr(58), chr(92) + chr(58))}' WHERE id = '{r['verifiche'][0]}'")
        quadro = lambda c=None: {y["id"]: y["controlli"]["interferenze"] for y in self._get(f"{q}?sede_id={sede}", c)["modelli"]}  # noqa: E731
        self.assertEqual([quadro()[m]["valore"] for m in (a, b)], [2, 2])
        self._ok(self.c.put(f"{B}/verifiche/{r['verifiche'][0]}/esiti/k1", base_url=ENTE, json={"stato": "accettato"}))
        self.assertEqual(quadro()[a]["valore"], 1)
        # la matrice è personale: per gli altri quel controllo non c'è, come nell'elenco delle verifiche
        self.assertEqual(quadro(self.lettore)[a]["stato"], "mai")
        r = self._manda("POST", q + "/controlla", {"sede_id": sede, "controlli": ["interferenze"], "matrici": [x]}, 202)
        self.assertEqual((r["verifiche"], r["saltati"][-1]["motivo"]), ([], "coppia già controllata o già in coda"))
        self._no(self.collega.post(q + "/controlla", base_url=ENTE, json={"sede_id": sede, "controlli": ["interferenze"], "matrici": [x]}), 422, "non c'è più")
        self._ok(self.c.delete(f"{B}/matrici/{x}", base_url=ENTE), 204)
        self.assertEqual(quadro()[a]["stato"], "mai")


def load_tests(loader, _tests, _pattern):
    nomi = [n for n in vars(Qualita) if n.startswith("test_")]
    return unittest.TestSuite(map(Qualita, nomi))


if __name__ == "__main__":
    unittest.main(verbosity=2)
