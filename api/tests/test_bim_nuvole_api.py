"""Rilievi via HTTP (api/src/routers/bim_nuvole.py): caricamento a pezzi di una nuvola, file già in archivio, formati rifiutati,
limiti, indice e blocchi con ETag, allineamento, eliminazione, spazio liberato, permessi ed enti. La coda la fa il worker vero.
    cd api/tests && python test_bim_nuvole_api.py        (anche BIM_TEST_DB=mysql+aiomysql://…, come test_bim_api.py)
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bim_api as T  # noqa: E402 - intero: importando la classe se ne ripeterebbero le prove

ALTRO, ENTE, RADICE, B = T.ALTRO, T.ENTE, T.RADICE, T.B

sys.path.append(str(RADICE / "common" / "tests"))
from nuvole_finte import scrivi_las, scrivi_ply, stanza  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.bim.nuvole as N  # noqa: E402

# bim_nuvole.py del worker fa «from bim import …»: qui `bim` è il modulo del worker solo mentre lo si carica
_moduli = {k: sys.modules.get(k) for k in ("bim",)}
_spec = importlib.util.spec_from_file_location("bim", RADICE / "worker" / "src" / "bim.py")
sys.modules["bim"] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sys.modules["bim"])
_spec = importlib.util.spec_from_file_location("bim_nuvole_worker", RADICE / "worker" / "src" / "bim_nuvole.py")
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)
sys.modules.pop("bim")
if _moduli["bim"] is not None:
    sys.modules["bim"] = _moduli["bim"]


class NuvoleApi(unittest.TestCase):
    setUpClass, tearDownClass = classmethod(T.BimApi.setUpClass.__func__), classmethod(T.BimApi.tearDownClass.__func__)
    _sql, _client = classmethod(T.BimApi._sql.__func__), classmethod(T.BimApi._client.__func__)
    _ok, _no = T.BimApi._ok, T.BimApi._no

    def _coda(self) -> None:
        async def giro():
            motore = create_async_engine(self.url)
            lavori = W.LavoriNuvole(async_sessionmaker(motore, expire_on_commit=False), self.settings)
            while await lavori.giro():
                await lavori.attendi()
            await motore.dispose()

        asyncio.run(giro())

    def _file(self, nome="stanza.las", n=30_000) -> bytes:
        f = Path(self.t.name) / nome
        return (scrivi_las if nome.endswith("las") else scrivi_ply)(f, *stanza(n)).read_bytes()

    def _carica(self, c, dati: bytes, nome="stanza.las", **k):
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "nuvola", "nome": nome, "dimensione": len(dati)}), 201)
        for i in range(r["pezzi"]):
            self._ok(c.put(f"{B}/caricamenti/{r['id']}/{i}", base_url=ENTE, data=dati[i * r["pezzo"] : (i + 1) * r["pezzo"]]))
        return c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "Piano terra", "sede_id": self.sede["id"], "caricamento_id": r["id"], **k}), r["id"]

    def test_giro_completo(self):
        c, let = self._client(), self._client("lettore")
        dati = self._file()
        r, caricamento = self._carica(c, dati, data_rilievo="2026-03-04", eseguito_da="Studio di prova")
        v = self._ok(r, 201)
        self.assertEqual((v["stato"], v["punti_originali"], v["formato"], v["originale"], v["visibile"], v["spazio"]), ("in_coda", 30_000, "las", "copia", False, len(dati)))
        self._no(c.get(f"{B}/caricamenti/{caricamento}", base_url=ENTE), 404)
        self.assertFalse((self.radice / "BIM" / ".caricamenti" / caricamento).exists())
        self._no(c.get(f"{B}/nuvole/{v['id']}/indice/x", base_url=ENTE), 409, "non è ancora pronto")
        self._coda()
        v = next(x for x in self._ok(let.get(f"{B}/nuvole?sede_id={self.sede['id']}", base_url=ENTE)) if x["id"] == v["id"])
        self.assertEqual((v["stato"], v["data_rilievo"], v["eseguito_da"], v["visibile"]), ("pronto", "2026-03-04", "Studio di prova", True))
        self.assertTrue(v["sede"].startswith(self.sede["codice"]))
        # indice e blocchi, anche con «Mostra»
        base = f"{B}/nuvole/{v['id']}"
        r = let.get(f"{base}/indice/{v['impronta']}", base_url=ENTE)
        i = self._ok(r)
        self.assertIn("immutable", r.headers["Cache-Control"])
        self.assertEqual(let.get(f"{base}/indice/{v['impronta']}", base_url=ENTE, headers={"If-None-Match": r.headers["ETag"]}).status_code, 304)
        self.assertEqual(sum(n[5] for n in i["nodi"]), v["punti"])
        da, n = i["nodi"][0][4:]
        blocco = f"{base}/blocchi/{v['impronta']}/{da}-{da + 12 * n}"
        r = let.get(blocco, base_url=ENTE)
        self.assertEqual((r.status_code, len(r.data), r.mimetype), (200, 12 * n, "application/octet-stream"))
        self.assertIn("private", r.headers["Cache-Control"])
        r = let.get(blocco, base_url=ENTE, headers={"If-None-Match": r.headers["ETag"]})
        self.assertEqual((r.status_code, r.data), (304, b""))
        for coda, stato in (("0-0", 416), (f"0-{N.MASSIMO_BLOCCO + 1}", 416), ("0-8000000", 416)):
            self._no(let.get(f"{base}/blocchi/{v['impronta']}/{coda}", base_url=ENTE), stato)
        self._no(let.get(f"{base}/blocchi/00000000-0000-4000-8000-000000000000/0-12", base_url=ENTE), 410, "di nuovo")
        # permessi ed enti
        self.assertEqual(c.get(f"{base}/originale", base_url=ENTE).data, dati)
        self._no(let.get(f"{base}/originale", base_url=ENTE), 403)
        for m, u, corpo in (("patch", base, {"note": "x"}), ("delete", base, None), ("post", f"{base}/libera", {}), ("put", f"{base}/allineamento", {}),
                            ("post", f"{base}/riprepara", {}), ("put", f"{B}/nuvole/limiti", {}), ("post", f"{B}/nuvole", {})):  # fmt: skip
            self._no(getattr(let, m)(u, base_url=ENTE, json=corpo), 403)
        self._no(self._client(base=ALTRO).get(blocco, base_url=ALTRO), 404)
        # dati
        self.assertEqual(self._ok(c.patch(base, base_url=ENTE, json={"note": "n"}))["titolo"], "Piano terra")
        self._no(c.patch(base, base_url=ENTE, json={"data_rilievo": "2999-01-01"}), 422, "futuro")
        self._no(c.patch(base, base_url=ENTE, json={"sede_id": 999999}), 422, "Sede")
        # riprepara: il vecchio resta visibile finché non c'è il nuovo
        d = self._ok(c.post(f"{base}/riprepara", base_url=ENTE, json={"passo_mm": 100}))
        self.assertEqual((d["stato"], d["impronta"]), ("in_coda", v["impronta"]))
        self._coda()
        d = self._ok(c.get(base, base_url=ENTE))
        self.assertNotEqual(d["impronta"], v["impronta"])
        self.assertLess(d["punti"], v["punti"])
        # spazio: l'originale, poi tutto
        self._no(c.post(f"{base}/libera", base_url=ENTE, json={"cosa": "tutto", "conferma": "Piano terra"}), 404)
        self._no(c.post(f"{base}/libera", base_url=ENTE, json={"cosa": "originale", "conferma": "altro"}), 422, "titolo")
        self.assertEqual(self._ok(c.post(f"{base}/libera", base_url=ENTE, json={"cosa": "originale", "conferma": "Piano terra"})), {"liberati": len(dati)})
        self._no(c.post(f"{base}/riprepara", base_url=ENTE, json={}), 409, "non è stato conservato")
        self._no(c.get(f"{base}/originale", base_url=ENTE), 409)
        self.assertEqual(c.delete(base, base_url=ENTE).status_code, 204)
        self._no(c.get(base, base_url=ENTE), 404)
        self.assertIn(v["id"], [x["id"] for x in self._ok(c.get(f"{B}/nuvole?eliminate=1", base_url=ENTE))])
        self._ok(c.post(f"{base}/ripristina", base_url=ENTE))
        self.assertEqual(c.delete(base, base_url=ENTE).status_code, 204)
        cartella = self.radice / "BIM" / "_nuvole" / v["id"]
        self.assertTrue(cartella.is_dir())
        self.assertGreater(self._ok(c.post(f"{base}/libera", base_url=ENTE, json={"cosa": "tutto", "conferma": "Piano terra"}))["liberati"], 0)
        self.assertFalse(cartella.exists())
        self._no(c.post(f"{base}/ripristina", base_url=ENTE), 409, "caricato di nuovo")
        self.assertNotIn(v["id"], [x["id"] for x in self._ok(c.get(f"{B}/nuvole?eliminate=1", base_url=ENTE))])

    def test_dall_archivio(self):
        c = self._client()
        (self.radice / "Rilievi").mkdir(exist_ok=True)
        f = scrivi_ply(self.radice / "Rilievi" / "torre.ply", *stanza(5000))
        (self.radice / "Rilievi" / "a.ifc").write_bytes(b"x")
        self.assertEqual([x["nome"] for x in self._ok(c.get(f"{B}/nuvole/archivio?cartella=Rilievi", base_url=ENTE))["file"]], ["torre.ply"])
        self._no(c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "T", "percorso": "../x.las"}), 422)
        self._no(c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "T", "percorso": "Rilievi/manca.las"}), 404)
        v = self._ok(c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "T", "percorso": "Rilievi/torre.ply", "conserva_originale": False}), 201)
        self.assertEqual((v["originale"], v["spazio_originale"], v["conserva_originale"]), ("archivio", 0, True))
        self._coda()
        self.assertEqual(self._ok(c.get(f"{B}/nuvole/{v['id']}", base_url=ENTE))["stato"], "pronto")
        self._no(c.post(f"{B}/nuvole/{v['id']}/libera", base_url=ENTE, json={"cosa": "originale", "conferma": "T"}), 409, "archivio")
        self.assertTrue(f.is_file())

    def test_rifiuti_e_limiti(self):
        c = self._client()
        for nome, parola in (("a.rcp", "ReCap"), ("a.xyz", "CloudCompare"), ("a.ifc", "LAS, LAZ, PLY o E57")):
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "nuvola", "nome": nome, "dimensione": 10}), 422, parola)
        self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.las", "dimensione": 10}), 422)  # senza tipo resta un IFC
        prima = self._ok(c.get(f"{B}/nuvole/limiti", base_url=ENTE))
        self.assertEqual(set(prima["limiti"]), set(prima["predefiniti"]))
        self._no(c.put(f"{B}/nuvole/limiti", base_url=ENTE, json={"memoria_mb": 1}), 422, "memoria_mb")
        try:
            self._ok(c.put(f"{B}/nuvole/limiti", base_url=ENTE, json={"dimensione_massima_mb": 1}))
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "nuvola", "nome": "a.las", "dimensione": 2 * 1024 * 1024}), 413, "massimo per un rilievo è 1 MB")
            # gli altri limiti e le altre impostazioni non si perdono
            self._ok(c.put(f"{B}/configurazione", base_url=ENTE, json={"ore_caricamenti": 12}))
            r = self._ok(c.put(f"{B}/nuvole/limiti", base_url=ENTE, json={"dimensione_massima_mb": 4096, "spazio_totale_mb": 1}))
            self.assertEqual((r["dimensione_massima_mb"], r["spazio_totale_mb"]), (4096, 1))
            self.assertEqual(self._ok(c.get(f"{B}/configurazione", base_url=ENTE))["impostazioni"]["ore_caricamenti"], 12)
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "nuvola", "nome": "a.las", "dimensione": 2 * 1024 * 1024}), 507, "liberare lo spazio")
            self._ok(c.put(f"{B}/nuvole/limiti", base_url=ENTE, json={"spazio_totale_mb": 0, "punti_letti_massimi": 1000}))
            r, id_ = self._carica(c, self._file(n=2000))
            self._no(r, 422, "milioni di punti")
        finally:
            self._ok(c.put(f"{B}/nuvole/limiti", base_url=ENTE, json=prima["limiti"]))
        self._ok(c.get(f"{B}/caricamenti/{id_}", base_url=ENTE))  # ancora lì: si può riprovare
        self._ok(c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "T", "caricamento_id": id_}), 201)
        # contenuto sbagliato, disco pieno, errore a metà
        self._no(self._carica(c, b"non sono un las")[0], 422, "non è una nuvola")
        with mock.patch("common.bim.archivio.shutil.disk_usage", return_value=mock.Mock(free=1024)):
            self._no(c.post(B + "/caricamenti", base_url=ENTE, json={"tipo": "nuvola", "nome": "a.las", "dimensione": 10}), 507, "Spazio insufficiente")
        with mock.patch("routers.bim_nuvole.audit", side_effect=RuntimeError("x")):
            r, id_ = self._carica(c, self._file(n=1000))
        self.assertEqual(r.status_code, 500)
        self._ok(c.post(B + "/nuvole", base_url=ENTE, json={"titolo": "Riprovato", "caricamento_id": id_}), 201)
        for x in self._sql("SELECT id FROM bim_caricamenti"):
            c.delete(f"{B}/caricamenti/{x}", base_url=ENTE)

    def test_allineamento(self):
        c = self._client()
        v = self._ok(self._carica(c, self._file(n=1000))[0], 201)
        u = f"{B}/nuvole/{v['id']}/allineamento"
        d = self._ok(c.put(u, base_url=ENTE, json={"modo": "mano", "rotazione": 12.5, "perno": [1, 2, 0], "traslazione": [100.25, -3, 0.5]}))["allineamento"]
        self.assertEqual((d["rotazione"], d["traslazione"]), (12.5, [100.25, -3, 0.5]))
        coppie = [{"nuvola": p, "modello": [p[0] + 10, p[1], p[2] + 1]} for p in ([0, 0, 0], [6, 0, 0], [0, 4, 3])]
        coppie[2]["modello"][2] += 0.012
        # gli scarti li calcola il server: quelli mandati si ignorano
        d = self._ok(c.put(u, base_url=ENTE, json={"modo": "punti", "coppie": coppie, "errore_mm": 0}))["allineamento"]
        self.assertAlmostEqual(d["errore_mm"], 5.7, 1)
        self.assertEqual(d["scarti_mm"], [4.0, 4.0, 8.0])
        for corpo, parola in (({"modo": "punti", "coppie": coppie[:1]}, "due coppie"), ({"modo": "mano", "rotazione": 999}, ""), ({"modo": "mano", "traslazione": [1, 2]}, ""),
                              ({"modo": "punti", "coppie": [coppie[0], coppie[0]]}, "uno sopra l'altro")):  # fmt: skip
            self._no(c.put(u, base_url=ENTE, json=corpo), 422, parola)
        self.assertIsNone(self._ok(c.put(u, base_url=ENTE, json={"modo": "file"}))["allineamento"])


if __name__ == "__main__":
    unittest.main()
