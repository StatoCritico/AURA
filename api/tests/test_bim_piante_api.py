"""Piante DXF sotto il modello via HTTP (api/src/routers/bim_piante.py) con la lettura vera del worker (worker/src/bim_piante.py).
    cd api/tests && python test_bim_piante_api.py
"""

from __future__ import annotations

import asyncio
import functools
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bim_api as T  # noqa: E402 - intero: importando la classe se ne ripeterebbero le prove
from test_bim_correzioni_api import carica_worker  # noqa: E402

ALTRO, ENTE, RADICE, B = T.ALTRO, T.ENTE, T.RADICE, T.B

import ezdxf  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.bim.piante as P  # noqa: E402

URL = B + "/piante"
_, _, W = carica_worker("bim_correzioni", "bim_piante")


@functools.cache
def dxf(unita=4, lato=10_000) -> bytes:
    d = ezdxf.new("R2010")
    d.header["$INSUNITS"] = unita
    d.layers.add("MURI", color=1)
    d.layers.add("ARREDI").off()
    d.modelspace().add_lwpolyline([(0, 0), (lato, 0), (lato, lato / 2), (0, lato / 2)], close=True, dxfattribs={"layer": "MURI"})
    d.modelspace().add_circle((lato / 2, lato / 4), lato / 10, dxfattribs={"layer": "ARREDI"})
    u = io.StringIO()
    d.write(u)
    return u.getvalue().encode()


class PianteApi(unittest.TestCase):
    setUpClass, tearDownClass = classmethod(T.BimApi.setUpClass.__func__), classmethod(T.BimApi.tearDownClass.__func__)
    _sql, _client = classmethod(T.BimApi._sql.__func__), classmethod(T.BimApi._client.__func__)
    _ok, _no, _pronta = T.BimApi._ok, T.BimApi._no, T.BimApi._pronta
    _carica, _coda_ifc = T.BimApi._carica, T.BimApi._coda

    def _coda(self) -> None:
        self._coda_ifc()

        async def giro():
            motore = create_async_engine(self.url)
            lavori = W.LavoriPiante(async_sessionmaker(motore, expire_on_commit=False), self.settings)
            while await lavori.giro():
                await lavori.attendi()
            await motore.dispose()

        asyncio.run(giro())

    def _manda(self, c, dati: bytes, nome="Pianta piano terra.dxf", stato=201, **k):
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "dxf", "nome": nome, "dimensione": len(dati)}), 201)
        for i in range(r["pezzi"]):
            self._ok(c.put(f"{B}/caricamenti/{r['id']}/{i}", base_url=ENTE, data=dati[i * r["pezzo"] : (i + 1) * r["pezzo"]]))
        return c.post(URL, base_url=ENTE, json={"titolo": "Piano terra", "sede_id": self.sede["id"], "caricamento_id": r["id"], **k})

    def test_giro_completo(self):
        c, let = self._client(), self._client("lettore")
        p = self._ok(self._manda(c, dxf(), piano="Terra", quota=0.5), 201)
        self.assertEqual((p["stato"], p["impronta"], p["quota"], p["piano"]), ("in_coda", None, 0.5, "Terra"))
        self._no(c.get(f"{URL}/{p['id']}/disegno/x", base_url=ENTE), 409, "non è ancora pronta")
        self._no(c.put(f"{URL}/{p['id']}/posizione", base_url=ENTE, json={"revisione": 1, "modo": "file"}), 409)
        self._coda()
        p = next(x for x in self._ok(let.get(f"{URL}?sede_id={self.sede['id']}", base_url=ENTE)) if x["id"] == p["id"])
        self.assertEqual((p["stato"], p["errore"], p["unita_file"], p["unita"], p["misura_m"], p["aspetto"]), ("pronto", None, "mm", "mm", [10, 5], {"layer_spenti": ["ARREDI"]}))
        self.assertEqual([(x["nome"], x["linee"]) for x in p["layer"]], [("ARREDI", 1), ("MURI", 1)])
        r = let.get(f"{URL}/{p['id']}/disegno/{p['impronta']}", base_url=ENTE)
        self.assertEqual((r.status_code, r.data[:8]), (200, P.FIRMA))
        self.assertIn("immutable", r.headers["Cache-Control"])
        self._no(let.get(f"{URL}/{p['id']}/disegno/altra", base_url=ENTE), 410, "letta di nuovo")
        self.assertEqual(c.get(f"{URL}/{p['id']}/originale", base_url=ENTE).data, dxf())
        # permessi ed enti
        self._no(let.get(f"{URL}/{p['id']}/originale", base_url=ENTE), 403)
        for metodo, coda in (("post", ""), ("patch", f"/{p['id']}"), ("put", f"/{p['id']}/posizione"), ("delete", f"/{p['id']}"), ("post", f"/{p['id']}/rileggi"), ("get", "/archivio")):
            self._no(getattr(let, metodo)(URL + coda, base_url=ENTE, json={}), 403)
        self._no(self._client(base=ALTRO).get(f"{URL}/{p['id']}/disegno/{p['impronta']}", base_url=ALTRO), 404)
        # aspetto e dati, con il controllo delle modifiche contemporanee
        q = self._ok(c.patch(f"{URL}/{p['id']}", base_url=ENTE, json={"revisione": p["revisione"], "aspetto": {"colore": "#ff0000", "opacita": 0.5, "layer_spenti": ["MURI"], "testi": True}, "quota": 3}))
        self.assertEqual((q["aspetto"]["colore"], q["quota"], q["titolo"]), ("#ff0000", 3, "Piano terra"))
        self._no(c.patch(f"{URL}/{p['id']}", base_url=ENTE, json={"revisione": p["revisione"], "quota": 4}), 409, "altro utente")
        self._no(c.patch(f"{URL}/{p['id']}", base_url=ENTE, json={"revisione": q["revisione"], "unita": "km"}), 422)
        self._no(c.patch(f"{URL}/{p['id']}", base_url=ENTE, json={"revisione": q["revisione"], "aspetto": {"colore": "rosso"}}), 422)
        # due punti: spostata di (100, 50) e girata di 90°
        corpo = {"revisione": q["revisione"], "modo": "punti", "disegno": [[0, 0], [10_000, 0]], "modello": [[100, 50], [100, 60]]}
        self._no(c.put(f"{URL}/{p['id']}/posizione", base_url=ENTE, json={**corpo, "modello": [[1, 1]]}), 422)
        self._no(c.put(f"{URL}/{p['id']}/posizione", base_url=ENTE, json={**corpo, "modello": [[1, 1], [1, 1]]}), 422, "troppo vicini")
        q = self._ok(c.put(f"{URL}/{p['id']}/posizione", base_url=ENTE, json=corpo))
        self.assertEqual((q["posizione"]["rotazione"], q["posizione"]["scala"], q["avviso_scala"]), (90, 1, None))
        self.assertEqual([round(v, 6) for v in q["posizione"]["traslazione"]], [100, 50])
        # con un'altra unità gli stessi punti danno un'altra scala, che si segnala
        q = self._ok(c.patch(f"{URL}/{p['id']}", base_url=ENTE, json={"revisione": q["revisione"], "unita": "cm"}))
        self.assertAlmostEqual(q["posizione"]["scala"], 0.1)
        self.assertIn("«mm»", q["avviso_scala"])
        # riletta: l'unità scelta a mano e l'aspetto restano
        self._ok(c.post(f"{URL}/{p['id']}/rileggi", base_url=ENTE))
        self._coda()
        z = self._ok(c.get(f"{URL}/{p['id']}", base_url=ENTE))
        self.assertEqual((z["unita"], z["aspetto"]["colore"], z["impronta"] == p["impronta"]), ("cm", "#ff0000", False))
        self.assertEqual(sorted(x.name for x in (self.radice / "BIM" / "_piante" / p["id"]).iterdir()), sorted([z["impronta"], "originale.dxf"]))
        z = self._ok(c.put(f"{URL}/{p['id']}/posizione", base_url=ENTE, json={"revisione": z["revisione"], "modo": "file"}))
        self.assertIsNone(z["posizione"])
        self.assertEqual(c.delete(f"{URL}/{p['id']}", base_url=ENTE).status_code, 204)
        self._no(c.get(f"{URL}/{p['id']}", base_url=ENTE), 404)

    def test_dall_archivio(self):
        c = self._client()
        (self.radice / "Disegni").mkdir(exist_ok=True)
        (self.radice / "Disegni" / "p1.dxf").write_bytes(dxf(0, 5000))
        (self.radice / "Disegni" / "x.ifc").write_bytes(b"x")
        self.assertEqual([x["nome"] for x in self._ok(c.get(f"{URL}/archivio?cartella=Disegni", base_url=ENTE))["file"]], ["p1.dxf"])
        crea = lambda percorso: c.post(URL, base_url=ENTE, json={"titolo": "P1", "sede_id": self.sede["id"], "percorso": percorso})  # noqa: E731
        self._no(crea("../fuori.dxf"), 422, "non ammesso")
        self._no(crea("Disegni/x.ifc"), 404)
        self._no(crea("Disegni/manca.dxf"), 404)
        p = self._ok(crea("Disegni/p1.dxf"), 201)
        self.assertEqual(p["origine_percorso"], "Disegni/p1.dxf")
        self._coda()
        p = self._ok(c.get(f"{URL}/{p['id']}", base_url=ENTE))
        self.assertEqual((p["unita_file"], p["unita"]), (None, "cm"))
        self.assertIn("non dice l'unità", p["statistiche"]["avvisi"][0])
        self.assertTrue((self.radice / "Disegni" / "p1.dxf").is_file(), "quello dell'archivio resta")

    def test_file_sbagliati(self):
        c = self._client()
        self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "dxf", "nome": "a.dwg", "dimensione": 5}), 422, "DWG")
        self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "dxf", "nome": "a.dxf", "dimensione": 81 * 1024 * 1024}), 413, "80 MB")
        self._no(self._manda(c, b"AC1032 finto"), 422, "DWG")
        self._no(self._manda(c, dxf(), sede_id=999999), 422, "Sede")
        self._no(c.post(URL, base_url=ENTE, json={"titolo": "x", "sede_id": self.sede["id"]}), 422, "Indicare")
        self.assertFalse(any(not list(x.iterdir()) for x in (self.radice / "BIM" / "_piante").iterdir()) if (self.radice / "BIM" / "_piante").is_dir() else False, "niente cartelle vuote")
        p = self._ok(self._manda(c, b"non sono un disegno"), 201)
        self._coda()
        p = self._ok(c.get(f"{URL}/{p['id']}", base_url=ENTE))
        self.assertEqual(p["stato"], "errore")
        self.assertIn("non è un DXF leggibile", p["errore"])
        self.assertEqual([x.name for x in (self.radice / "BIM" / "_piante" / p["id"]).iterdir()], ["originale.dxf"])

    def test_piani(self):
        c = self._client()
        self._pronta(c, "Con i piani")
        r = self._ok(self._client("lettore").get(f"{URL}/piani?sede_id={self.sede['id']}", base_url=ENTE))
        self.assertIn(("Primo", 3), [(x["nome"], x["quota"]) for x in r])
        self._no(c.get(URL + "/piani", base_url=ENTE), 422)


if __name__ == "__main__":
    unittest.main()
