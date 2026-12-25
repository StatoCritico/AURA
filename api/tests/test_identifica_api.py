"""Patrimonio → Identifica via HTTP (18/12/2026): sede e particelle, particelle del WFS attorno a un punto
con le sedi che le hanno, anteprima e conferma (righe della tabella catasto, catasto_mappa, punto), permesso
della voce `patrimonio.identifica`, contorno ricalcolato dalle particelle scelte senza il WFS.
    cd api/tests && python test_identifica_api.py
"""

from __future__ import annotations

import unittest
from unittest import mock

import httpx

from test_patrimonio_api import ENTE, P, _Base

GML = """<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver"
  xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:wfs="http://www.opengis.net/wfs/2.0">{}</wfs:FeatureCollection>"""
MEMBRO = """<wfs:member><CP:CadastralParcel><CP:msGeometry><gml:Polygon><gml:exterior><gml:LinearRing>
  <gml:posList>{}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></CP:msGeometry>
  <CP:NATIONALCADASTRALREFERENCE>{}</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>"""
DENTRO = "44.4060 12.1850 44.4075 12.1850 44.4075 12.1875 44.4060 12.1875 44.4060 12.1850"
LONTANA = "44.4080 12.1880 44.4090 12.1880 44.4090 12.1890 44.4080 12.1880"
RISPOSTA = GML.format(MEMBRO.format(DENTRO, "H199A011900.77") + MEMBRO.format(LONTANA, "H199A012000.1450"))
GEOMETRIA = {"type": "Polygon", "coordinates": [[[12.185, 44.406], [12.185, 44.4075], [12.1875, 44.4075],
                                                  [12.1875, 44.406], [12.185, 44.406]]]}


class IdentificaApi(_Base):
    def test_01_stato_particelle_conferma(self):
        c = self._client()
        st = self._get(c, "/identifica/stato", sede_id=9)
        self.assertTrue(st["installata"])
        self.assertEqual(st["sede"]["codice"], "1RAV")
        self.assertEqual(st["sede"]["belfiore"], "H199")  # Ravenna, ISTAT 039014
        self.assertEqual([(p["belfiore"], p["foglio"], p["numero"]) for p in st["particelle"]], [("H199", 120, "1450")])
        self.assertEqual(st["particelle"][0]["subalterni"], ["1"])
        self.assertGreater(st["codici_comuni"]["comuni"], 7000)
        self._get(c, "/identifica/stato", sede_id=99999, stato=404)

        chieste = []

        async def wfs(_self, url, **_):
            chieste.append(url)
            return httpx.Response(200, content=RISPOSTA.encode(), headers={"Content-Type": "text/xml"})

        with mock.patch("httpx.AsyncClient.get", wfs):
            fc = self._get(c, "/identifica/particelle", lat=44.4067, lon=12.1862, raggio=5000)
        self.assertEqual(fc["raggio"], 600)  # al più 600 m
        per = {f["properties"]["rif"]: f["properties"] for f in fc["features"]}
        self.assertEqual(per["H199A012000.1450"]["sedi"][0]["codice"], "1RAV")
        self.assertEqual((per["H199A011900.77"]["comune"], per["H199A011900.77"]["sedi"]), ("Ravenna", []))
        self._get(c, "/identifica/particelle", lat=1, lon=1, stato=422)

        corpo = {"sede_id": 9,
                 "aggiungi": [{"rif": "H199A011900.77", "geometria": GEOMETRIA, "subalterni": "1-2"},
                              {"rif": "Z999A000100.1"}, {"rif": "non valido"}],
                 "togli": [{"rif": "H199A012000.1450"}],
                 "punto": {"lat": 44.40672, "lon": 12.18625}}  # fmt: skip
        a = self._post(c, "/identifica/anteprima", corpo)
        ids = [o["id"] for o in a["operazioni"]]
        self.assertEqual(ids, ["catasto+H199A011900.77", "mappa+H199A011900.77", "chiudi-H199A012000.1450",
                               "mappa-H199A012000.1450", "punto"])  # fmt: skip
        self.assertIn("sub 1, 2", a["operazioni"][0]["testo"])
        self.assertTrue(any("Z999" in x and "tabella comuni" in x for x in a["avvisi"]))
        self.assertTrue(any("non valido" in x for x in a["avvisi"]))

        # «Mostra» sulla voce Identifica: anteprima sì, conferma no
        self._sql_scrivi("UPDATE gruppo_voci SET permesso='mostra' WHERE voce='patrimonio.identifica'")
        try:
            self._post(c, "/identifica/anteprima", corpo)
            self._post(c, "/identifica/conferma", corpo, stato=403)
        finally:
            self._sql_scrivi("UPDATE gruppo_voci SET permesso='usa' WHERE voce='patrimonio.identifica'")

        chieste.clear()
        with mock.patch("httpx.AsyncClient.get", wfs):
            r = self._post(c, "/identifica/conferma", corpo | {"scelte": [x for x in ids if not x.startswith("chiudi")]})
        self.assertEqual(r["fatto"], {"righe_create": 2, "righe_chiuse": 0, "incluse": 1, "escluse": 1, "punto": True})
        self.assertEqual(chieste, [])  # Identifica copre tutto: niente WFS
        self.assertEqual((r["contorno"]["esito"], [p["rif"] for p in r["contorno"]["particelle"]]),
                         ("catasto", ["H199A011900.77"]))  # fmt: skip
        righe = self._sql("SELECT foglio, particella, subalterno, origine, comune_catastale_id FROM catasto "
                          "WHERE sede_id=9 AND valido_al IS NULL ORDER BY id")  # fmt: skip
        self.assertEqual([tuple(x) for x in righe],
                         [("120", "1450", "1", "import", 51), ("119", "77", "1", "aura", 51), ("119", "77", "2", "aura", 51)])
        mappate = self._sql("SELECT rif, stato, foglio, numero, catasto_uuid FROM catasto_mappa WHERE sede_id=9 ORDER BY rif")
        self.assertEqual([(x[0], x[1]) for x in mappate], [("H199A011900.77", "inclusa"), ("H199A012000.1450", "esclusa")])
        self.assertIn('"', mappate[0][4])  # due uuid delle righe create
        self.assertEqual([tuple(x) for x in self._sql("SELECT latitudine, longitudine FROM sedi WHERE id=9")][0][0] is not None, True)
        # la mappa legge il contorno appena scritto, senza chiedere il WFS
        with mock.patch("httpx.AsyncClient.get", wfs):
            k = self._get(c, "/mappa/contorni", ids="9")["contorni"]["9"]
        self.assertEqual((k["esito"], chieste), ("catasto", []))
        # stato della sede dopo la conferma
        st = self._get(c, "/identifica/stato", sede_id=9)
        self.assertEqual({(p["foglio"], p["numero"]) for p in st["particelle"]}, {(120, "1450"), (119, "77")})
        self.assertEqual(st["contorno"]["esito"], "catasto")
        self.assertEqual({d["rif"]: d["stato"] for d in st["identificate"]},
                         {"H199A011900.77": "inclusa", "H199A012000.1450": "esclusa"})  # fmt: skip

        # togliere anche dalla tabella catasto: chiude la riga 120/1450
        r = self._post(c, "/identifica/conferma", {"sede_id": 9, "togli": [{"rif": "H199A012000.1450"}]})
        self.assertEqual(r["fatto"]["righe_chiuse"], 1)
        self.assertEqual(self._sql("SELECT COUNT(*) FROM catasto WHERE sede_id=9 AND foglio='120' AND valido_al IS NULL")[0][0], 0)
        self._post(c, "/identifica/conferma", {"sede_id": 9}, stato=422)  # nessuna operazione

    def test_02_tetti_scelti(self):
        c = self._client()
        d = self._get(c, "/mappa/tetti")
        self.assertEqual((d["tetti"], d["modificabile"], d["installata"]), ({}, True, True))
        k = "cc-by/er/cesena|8aa77b33-5470-489c-96c0-490843b96831"
        r = c.put(P + "/mappa/tetti", base_url=ENTE, json={"chiave": k, "forma": "padiglione", "inclinazione": 75})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["tetto"]["i"], 60.0)  # al più 60°
        c.put(P + "/mappa/tetti", base_url=ENTE, json={"chiave": "cc-by/er/rimini|a1", "forma": "piano"})
        t = self._get(c, "/mappa/tetti")["tetti"]
        self.assertEqual((t[k]["f"], t[k]["i"], t[k]["u"]), ("padiglione", 60.0, "tecnico"))
        self.assertEqual((t["cc-by/er/rimini|a1"]["f"], t["cc-by/er/rimini|a1"]["i"]), ("piano", None))
        for male in ({"chiave": "senza-barra", "forma": "capanna"}, {"chiave": "../x|1"}, {"chiave": "a|1", "forma": "cupola"}):
            self.assertEqual(c.put(P + "/mappa/tetti", base_url=ENTE, json=male).status_code, 422, male)
        self.assertEqual(c.delete(P + "/mappa/tetti", base_url=ENTE, query_string={"chiave": k}).status_code, 204)
        self.assertNotIn(k, self._get(c, "/mappa/tetti")["tetti"])
        # file esportato da EuGEnio (inclinazione sola) e da AURA (forma e inclinazione)
        r = self._post(c, "/mappa/tetti/importa", {"tipo": "eugenio-tetti", "tetti": {
            k: {"i": 30, "t": 1}, "cc-by/er/rimini|a1": {"f": "monofalda", "i": 10}, "male": {"i": 3}}})
        self.assertEqual((r["importati"], r["n_scartati"]), (2, 1))
        t = self._get(c, "/mappa/tetti")["tetti"]
        self.assertEqual((t[k]["f"], t[k]["i"], t["cc-by/er/rimini|a1"]["f"]), ("auto", 30.0, "monofalda"))
        # «Mostra» su tutte le voci della mappa: si legge, non si scrive
        self._sql_scrivi("UPDATE gruppo_voci SET permesso='mostra' WHERE voce IN ('patrimonio.mappa','patrimonio.identifica')")
        try:
            self.assertFalse(self._get(c, "/mappa/tetti")["modificabile"])
            self.assertEqual(c.put(P + "/mappa/tetti", base_url=ENTE, json={"chiave": k, "forma": "piano"}).status_code, 403)
        finally:
            self._sql_scrivi("UPDATE gruppo_voci SET permesso='usa' WHERE voce IN ('patrimonio.mappa','patrimonio.identifica')")

    def test_03_tetti_falde(self):
        """Migrazione 0149: lato di discesa, quota di gronda, falde disegnate; e tutto come prima finché manca."""
        from common.dati_ente.db import azzera_cache

        c = self._client()
        k, q = "cc-by/er/prova|b2", [[12.0, 42.0], [12.0001, 42.0], [12.0001, 42.00005], [12.0, 42.00005]]

        def salva(stato=200, **corpo):
            r = c.put(P + "/mappa/tetti", base_url=ENTE, json={"chiave": k, **corpo})
            self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
            return r.get_json()["tetto"] if stato == 200 else r.get_data(as_text=True)

        self.assertTrue(self._get(c, "/mappa/tetti")["falde"])
        t = salva(forma="monofalda", inclinazione=15, giro=3, gronda=6.5)
        self.assertEqual((t["f"], t["i"], t["g"], t["q"], "a" in t), ("monofalda", 15, 3, 6.5, False))
        t = salva(forma="falde", falde=[{"anello": q, "lato": 0, "pendenza": 20, "gronda": 5}])
        self.assertEqual((t["f"], t["i"], t["g"], t["q"]), ("falde", 20, 0, None))
        self.assertEqual((t["a"][0]["anello"][0][2], t["a"][0]["lato"]), (5, 0))
        self.assertAlmostEqual(t["a"][0]["anello"][2][2], 5 + 5.55 * 0.364, 1)
        self.assertIn("falda 1", salva(422, forma="falde", falde=[{"anello": q, "lato": 9, "pendenza": 20, "gronda": 5}]))
        salva(422, forma="falde")
        salva(422, forma="capanna", giro=7)
        salva(422, forma="capanna", gronda=900)
        self.assertEqual(self._get(c, "/mappa/tetti")["tetti"][k], t)  # i rifiuti non cambiano niente
        # esportato e importato di nuovo
        r = self._post(c, "/mappa/tetti/importa", {"tetti": {"cc-by/er/prova|b3": {x: t[x] for x in "fiqga" if x in t},
                                                             "cc-by/er/prova|b4": {"f": "falde", "a": []}}})  # fmt: skip
        self.assertEqual((r["importati"], r["n_scartati"]), (1, 1))
        self.assertEqual(self._get(c, "/mappa/tetti")["tetti"]["cc-by/er/prova|b3"]["a"], t["a"])
        salva(forma="capanna", inclinazione=30)  # torna parametrico: le falde si tolgono
        self.assertEqual(self._sql("SELECT giro, gronda, falde FROM tetti_scelti WHERE corpo_id='b2'")[0], (0, None, None))

        # senza la 0149
        for x in ("giro", "gronda", "falde"):
            self._sql_scrivi(f"ALTER TABLE tetti_scelti DROP COLUMN {x}")
        azzera_cache()
        try:
            d = self._get(c, "/mappa/tetti")
            self.assertEqual((d["falde"], d["modificabile"], d["tetti"][k]["f"], d["tetti"][k]["g"]), (False, True, "capanna", 0))
            self.assertEqual(salva(forma="padiglione", inclinazione=25)["i"], 25)
            self.assertIn("0149", salva(422, forma="capanna", giro=1))
            self.assertIn("0149", salva(422, forma="falde", falde=[{"anello": q, "lato": 0, "pendenza": 20, "gronda": 5}]))
            self.assertEqual(c.delete(P + "/mappa/tetti", base_url=ENTE, query_string={"chiave": k}).status_code, 204)
        finally:
            for x in ("giro INTEGER NOT NULL DEFAULT 0", "gronda DOUBLE", "falde JSON"):
                self._sql_scrivi(f"ALTER TABLE tetti_scelti ADD COLUMN {x}")
            azzera_cache()

    def test_04_tetti_permesso_manutenzione(self):
        """Con «Usa» solo su Manutenzione → Sedi, o solo su una scheda di Energia, si disegnano i tetti."""
        c = self._client()
        self._sql_scrivi("UPDATE gruppo_voci SET permesso='mostra' WHERE voce LIKE 'patrimonio%'")
        try:
            for voce in ("manutenzione.sedi", "energia.autoproduzione"):
                self._get(c, "/mappa/tetti")
                self._sql_scrivi(f"UPDATE gruppo_voci SET permesso='usa' WHERE voce='{voce}'")
                self.assertTrue(self._get(c, "/mappa/tetti")["modificabile"], voce)
                r = c.put(P + "/mappa/tetti", base_url=ENTE, json={"chiave": "cc-by/er/prova|m1", "forma": "piano", "gronda": 4})
                self.assertEqual(r.status_code, 200, voce)
                self._sql_scrivi(f"UPDATE gruppo_voci SET permesso='mostra' WHERE voce='{voce}'")
                self.assertFalse(self._get(c, "/mappa/tetti")["modificabile"])
        finally:
            self._sql_scrivi("UPDATE gruppo_voci SET permesso='usa' WHERE voce LIKE 'patrimonio%'")

    def _sql_scrivi(self, sql: str):
        import asyncio

        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(scrivi())


if __name__ == "__main__":
    unittest.main()
