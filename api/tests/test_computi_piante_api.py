"""Computo che segue la pianta DXF, via HTTP (dati inventati).

    cd api/tests && python test_computi_piante_api.py
"""

from __future__ import annotations

import io
import json
import unittest

import ezdxf
import test_contabilita_prezzari_api as T  # noqa: E402 - i suoi test non si ripetono qui
from test_contabilita_bozze_api import Bozze
from test_contabilita_prezzari_api import A26

del Bozze.test_percorso, Bozze.test_planimetria, Bozze.test_modello_e_permessi
BASE = [("Atrio", 0, 0, 5, 4), ("Studio", 5.1, 0, 4, 4), ("WC", 9.2, 0, 2, 4), ("WC", 11.3, 0, 2, 4), ("", 13.4, 0, 3, 4)]


def dxf(stanze, unita=6) -> bytes:
    k = {6: 1, 5: 100}[unita]
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = unita
    m = doc.modelspace()
    for nome, x, y, a, b in stanze:
        m.add_lwpolyline([(x, y), (x + a, y), (x + a, y + b), (x, y + b)], close=True, dxfattribs={"layer": "LOCALI"})
        if nome:
            m.add_text(nome, dxfattribs={"layer": "TESTI", "height": 0.2 * k}).set_placement((x + 0.5 * k, y + 0.5 * k))
    f = io.StringIO()
    doc.write(f)
    return f.getvalue().encode()


class Piante(Bozze):
    def test_pianta_che_cambia(self):
        pid, voci = self.prezzario(A26, "Pianta conservata")
        voce, b = voci["RER26-C01.001"], self.ok("post", "/bozze", 201, json={"titolo": "Pianta", "prezzario_id": pid})
        u = "/computi-piante"

        def manda(percorso, stanze, stato=200, contenuto=None, **scelte):
            return self.ok("post", percorso, stato, data={"file": (io.BytesIO(contenuto or dxf(stanze)), "pianta.dxf"), "scelte": json.dumps(scelte)})

        manda(f"{u}/bozze/{b['id']}/misura", BASE, 422)
        manda(f"{u}/bozze/{b['id']}/misura", BASE, 422, lavori=["demolizione_tramezzi"])
        manda(f"{u}/bozze/{b['id']}/misura", BASE, 422, contenuto=b"AC1032 dwg", lavori=["pavimenti"])
        self.assertEqual(self.ok("get", f"{u}/bozze/{b['id']}")["piante"], [])
        p = manda(f"{u}/bozze/{b['id']}/misura", BASE, lavori=["pavimenti"], locali={"L5": {"nome": "Ripostiglio"}, "L4": {"escluso": True}})
        misure = p["proposte"][0]["misure"]
        self.assertEqual(([m["descrizione"] for m in misure], misure[0]["origine"]["pianta"]), (["Atrio", "Studio", "WC", "Ripostiglio"], p["pianta"]))
        self.assertEqual(self.ok("get", f"{u}/bozze/{b['id']}")["piante"][0]["righe"], 0)
        nuova = [("Atrio", 0, 0, 5, 5), *BASE[1:4], BASE[4], ("Deposito", 0, 6, 2, 2)]
        manda(f"{u}/{p['pianta']}/confronto", nuova, 422)  # le voci non sono state salvate nel computo
        misure[1]["lunghezza"] = "4,20"
        self.ok("put", f"/bozze/{b['id']}", json={"versione": 1, "titolo": "Pianta", "voci": [{"voce_id": voce["id"], "misure": misure}]})
        c = manda(f"{u}/{p['pianta']}/confronto", nuova)
        self.assertEqual({k: v for k, v in c["conteggi"].items() if v}, {"cambiata": 1, "aggiunta": 1, "uguale": 3})
        self.assertEqual(([x["nome"] for x in c["elementi"]["nuovi"]], c["elementi"]["cambiati"][0]["nome"], c["voci"][0]["differenza_quantita"]), (["Deposito"], "Atrio", "9.00"))
        manda(f"{u}/{p['pianta']}/aggiorna", nuova, 409, versione_bozza=2, firma="x")
        manda(f"{u}/{p['pianta']}/aggiorna", nuova, 409, versione_bozza=1, firma=c["firma"])
        manda(f"{u}/{p['pianta']}/aggiorna", BASE, 409, versione_bozza=2, firma=c["firma"])  # un altro file
        d = manda(f"{u}/{p['pianta']}/aggiorna", nuova, versione_bozza=2, firma=c["firma"])
        self.assertEqual([m["lunghezza"] for m in d["voci"][0]["misure"]], ["5,00", "4,20", "4,00", "4,00", "2,00"])
        piante = self.ok("get", f"{u}/bozze/{b['id']}")["piante"]
        self.assertEqual([(x["numero"], x["righe"], x["ultima"]) for x in piante], [(1, 0, False), (2, 5, True)])
        self.assertFalse(manda(f"{u}/{piante[1]['id']}/confronto", nuova)["cambia"])
        self.assertIn(b"SECTION", self.ok("get", f"{u}/{piante[1]['id']}/file")[:200])
        # un'altra unità nel disegno: la stessa pianta in centimetri
        self.assertFalse(manda(f"{u}/{piante[1]['id']}/confronto", None, contenuto=dxf([(n, *(v * 100 for v in x)) for n, *x in nuova], 5))["cambia"])
        # la copia segue la pianta per conto suo
        copia = self.ok("post", "/bozze", 201, json={"titolo": "Copia", "da": b["id"]})
        self.assertEqual(len(self.ok("get", f"{u}/bozze/{copia['id']}")["piante"]), 1)
        c = self.ok("post", f"{u}/{piante[1]['id']}/confronto", data={"file": (io.BytesIO(dxf(BASE)), "p.dxf"), "scelte": "{}", "bozza_id": copia["id"]})
        self.ok("post", f"{u}/{piante[1]['id']}/aggiorna", data={"file": (io.BytesIO(dxf(BASE)), "p.dxf"), "bozza_id": copia["id"],
                                                                "scelte": json.dumps({"versione_bozza": 1, "firma": c["firma"]})})  # fmt: skip
        self.assertEqual(self.ok("get", f"/bozze/{b['id']}")["versione"], 3)
        self.ok("delete", f"{u}/{piante[1]['id']}", 204)
        self.assertEqual(self.ok("get", f"{u}/bozze/{b['id']}")["piante"], [])
        self.assertEqual(len(self.ok("get", f"/bozze/{b['id']}")["voci"][0]["misure"]), 5)
        self.ok("get", f"{u}/{piante[1]['id']}/file", 404)

    def test_permessi(self):
        pid, _ = self.prezzario(A26, "Permessi piante")
        u = f"/computi-piante/bozze/{self.ok('post', '/bozze', 201, json={'titolo': 'x', 'prezzario_id': pid})['id']}"
        self.permesso("mostra")
        try:
            self.ok("get", u)
            self.ok("post", f"{u}/misura", 403)
        finally:
            self.permesso("inattivo")
        try:
            self.ok("get", u, 403)
        finally:
            self.permesso("usa")
        self.ok("get", "/computi-piante/bozze/altro", 404)


del Bozze, T

if __name__ == "__main__":
    unittest.main()
