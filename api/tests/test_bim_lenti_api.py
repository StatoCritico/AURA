"""Lenti BIM via HTTP: salvataggio, condivisione, sede, permessi, enti separati, lente nelle viste e nelle segnalazioni.
    cd api/tests && python test_bim_lenti_api.py
Su un MySQL di prova con le migrazioni eseguite: BIM_TEST_DB=mysql+aiomysql://... python test_bim_lenti_api.py
"""

from __future__ import annotations

import unittest
import uuid

import test_bim_api as T

B, ENTE, ALTRO = T.B, T.ENTE, T.ALTRO
DATI = {"formato": 1, "regole": [{"nome": "Muri", "filtri": [{"campo": "classe", "op": "=", "valore": "IfcWall"}], "modo": "tutti", "colore": "#ff0000", "opacita": 1}],
        "altri": {"colore": None, "opacita": 0.12}}  # fmt: skip


class LentiApi(unittest.TestCase):
    setUpClass = classmethod(lambda cls: T.BimApi.setUpClass.__func__(cls))
    tearDownClass = classmethod(lambda cls: T.BimApi.tearDownClass.__func__(cls))
    _client, _sql = classmethod(T.BimApi._client.__func__), classmethod(T.BimApi._sql.__func__)
    _ok, _no = T.BimApi._ok, T.BimApi._no

    def _salva(self, c, base=ENTE, **k) -> dict:
        return self._ok(c.post(B + "/lenti", base_url=base, json={"titolo": "Mia", "dati": DATI, **k}), 201)

    def _titoli(self, c, q="", base=ENTE) -> list[str]:
        return [x["titolo"] for x in self._ok(c.get(B + "/lenti" + q, base_url=base))]

    def test_personali_e_condivise(self):
        c, collega, lettore = self._client(), self._client("collega"), self._client("lettore")
        mia, comune = self._salva(c), self._salva(c, titolo=" Comune ", descrizione="d", condivisa=True)
        self.assertEqual((mia["mia"], mia["condivisa"], mia["sede_id"], mia["dati"], comune["titolo"]), (True, False, None, DATI, "Comune"))
        self.assertEqual((self._titoli(c), self._titoli(collega), self._titoli(lettore)), (["Comune", "Mia"], ["Comune"], ["Comune"]))
        p, q = f"{B}/lenti/{mia['id']}", f"{B}/lenti/{comune['id']}"
        self._no(collega.get(p, base_url=ENTE), 404)
        self.assertFalse(self._ok(collega.get(q, base_url=ENTE))["mia"])
        self._no(collega.patch(p, base_url=ENTE, json={"titolo": "x"}), 404)
        self._no(collega.patch(q, base_url=ENTE, json={"titolo": "x"}), 403, "copia")
        self._no(collega.delete(q, base_url=ENTE), 403)
        # modifica solo ciò che arriva
        r = self._ok(c.patch(q, base_url=ENTE, json={"dati": {**DATI, "altri": {"colore": "#CCCCCC", "opacita": 1}}}))
        self.assertEqual((r["titolo"], r["descrizione"], r["condivisa"], r["dati"]["altri"]["colore"]), ("Comune", "d", True, "#cccccc"))
        self.assertTrue(r["aggiornato_il"])
        self.assertEqual(self._ok(c.patch(q, base_url=ENTE, json={"condivisa": False, "descrizione": None}))["dati"], r["dati"])
        self.assertEqual(self._titoli(collega), [])
        # «Mostra» legge e basta
        for x in (lettore.post(B + "/lenti", base_url=ENTE, json={"titolo": "x", "dati": DATI}), lettore.patch(q, base_url=ENTE, json={"titolo": "x"}), lettore.delete(q, base_url=ENTE)):
            self._no(x, 403)
        for x in (p, q):
            self.assertEqual(c.delete(x, base_url=ENTE).status_code, 204)
            self._no(c.get(x, base_url=ENTE), 404)
            self._no(c.patch(x, base_url=ENTE, json={"titolo": "x"}), 404)
        self.assertEqual(self._titoli(c), [])
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM bim_lenti WHERE id IN ('{mia['id']}', '{comune['id']}')"), [2], "eliminazione solo logica")

    def test_sede_ed_enti(self):
        c, altro, sede = self._client(), self._client(base=ALTRO), self.sede["id"]
        a, b = self._salva(c, titolo="Ente", condivisa=True), self._salva(c, titolo="Sede", sede_id=sede, condivisa=True)
        self.assertEqual(self._titoli(c, f"?sede_id={sede}"), ["Ente", "Sede"])
        self.assertEqual(self._titoli(c, "?sede_id=987654"), ["Ente"])
        self.assertEqual(self._titoli(c), ["Ente", "Sede"])
        self._no(c.post(B + "/lenti", base_url=ENTE, json={"titolo": "x", "dati": DATI, "sede_id": 987654}), 422, "Sede")
        self.assertIsNone(self._ok(c.patch(f"{B}/lenti/{b['id']}", base_url=ENTE, json={"sede_id": None}))["sede_id"])
        self.assertEqual(self._titoli(altro, base=ALTRO), [])
        for x in (altro.get, altro.delete):
            self._no(x(f"{B}/lenti/{a['id']}", base_url=ALTRO), 404)
        self.assertEqual(self.app.test_client().get(B + "/lenti", base_url=ENTE).status_code, 401)
        for x in (a, b):
            c.delete(f"{B}/lenti/{x['id']}", base_url=ENTE)

    def test_dati_controllati(self):
        c = self._client()
        for dati, parola in (({}, "Non è una lente"), ({**DATI, "regole": []}, "da 1 a 60"), ({**DATI, "regole": [{**DATI["regole"][0], "colore": "red"}]}, "colore")):
            self._no(c.post(B + "/lenti", base_url=ENTE, json={"titolo": "x", "dati": dati}), 422, parola)
        self._no(c.post(B + "/lenti", base_url=ENTE, json={"titolo": " ", "dati": DATI}), 422)
        self._no(c.post(B + "/lenti", base_url=ENTE, json={"titolo": "x", "dati": {**DATI, "z": "x" * (1024 * 1024)}}), 413)

    def test_nelle_viste_e_nelle_segnalazioni(self):
        c = self._client()
        vista = {"formato": 1, "versioni": [], "lente": "pronta:piano", "lente_dati": {"titolo": "Per piano", "dati": DATI}}
        self.assertEqual(self._ok(c.post(B + "/viste", base_url=ENTE, json={"titolo": "V", "dati": vista}), 201)["dati"], vista)
        guid = str(uuid.uuid4())
        bcf = {"guid": guid, "components": {"selection": [], "coloring": [{"color": "59FF0000", "components": [{"ifc_guid": "0aaaaaaaaaaaaaaaaaaaa1"}]}]},
               "lente": {"id": None, "titolo": "Per piano", "voci": [{"nome": "Terra", "colore": "#ff0000"}], "altri": None}}  # fmt: skip
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "viste": [bcf]}), 201)
        letta = self._ok(c.get(f"{B}/segnalazioni/{s['id']}", base_url=ENTE))["viste"][0]
        self.assertEqual((letta["lente"], letta["components"]["coloring"][0]["color"]), (bcf["lente"], "59FF0000"))
        self.assertEqual(c.get(f"{B}/segnalazioni/esporta?versione=3.0", base_url=ENTE).status_code, 200)


if __name__ == "__main__":
    unittest.main(defaultTest="LentiApi")
