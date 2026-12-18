"""URN NIR e client di Normattiva: forme di sempre (retrocompatibilità), decreti ministeriali nella forma
NIR con l'autorità del ministero (riportati a `urn:nir:stato:decreto`, l'unica accettata dalle API,
verificato l'11/12/2026 con il DM 22 gennaio 2008, n. 37), URN senza numero; client con httpx finto.
    python -m pytest common/tests/test_normattiva_urn.py
"""

from __future__ import annotations

import json
import unittest
from datetime import date

import httpx

from common.normattiva import AttoNonTrovato, NormattivaClient, Urn
from common.normattiva.citazioni import citazione_atto, citazione_riferimento
from common.specialistica.formato import NormaIn

HTML = ('<div class="article-num-akn">Art. 1</div><div class="article-heading-akn">(Ambito di applicazione)</div>'
        '<div class="art-comma-div-akn"><span class="comma-num-akn">1.</span> Il presente decreto si applica agli impianti.</div>')  # fmt: skip


def _atto(titolo: str) -> dict:
    return {"titolo": titolo, "tipoProvvedimentoDescrizione": "DECRETO", "annoProvvedimento": "2008",
            "meseProvvedimento": "1", "giornoProvvedimento": "22", "numeroProvvedimento": "37",
            "articoloHtml": HTML, "articoloDataInizioVigenza": "20221228", "articoloDataFineVigenza": "99999999"}  # fmt: skip


class Forme(unittest.TestCase):
    def test_retrocompatibili(self):
        for urn in ("urn:nir:stato:decreto.legislativo:2005-08-19;192",
                    "urn:nir:stato:legge:1991-01-09;10~art4",
                    "urn:nir:stato:decreto.legislativo:2023-03-31;36:1~art1",
                    "urn:nir:stato:decreto.legge:2020-07-16;76!vig=2024-01-01"):  # fmt: skip
            self.assertEqual(str(Urn.parse(urn)), urn)
        u = Urn.parse("urn:nir:presidente.repubblica:decreto:2001-06-06;380")
        self.assertEqual(u.atto, "urn:nir:stato:decreto.del.presidente.della.repubblica:2001-06-06;380")
        self.assertEqual(Urn.per_tipo("d.lgs.", "2005-08-19", 192).atto, "urn:nir:stato:decreto.legislativo:2005-08-19;192")
        self.assertEqual(Urn.parse("urn:nir:stato:legge:1991;10").data, "1991")
        with self.assertRaises(ValueError):
            Urn.parse("urn:nir:stato:legge:1991")  # senza numero serve la data completa

    def test_decreti_ministeriali(self):
        casi = {
            "urn:nir:ministero.sviluppo.economico:decreto:2008-01-22;37": "urn:nir:stato:decreto:2008-01-22;37",
            "urn:nir:ministero.infrastrutture.e.trasporti:decreto:2018-01-17": "urn:nir:stato:decreto:2018-01-17",
            "urn:nir:ministero.interno:decreto:2015-08-03": "urn:nir:stato:decreto:2015-08-03",
            "urn:nir:ministero.ambiente.e.sicurezza.energetica:decreto:2025-08-07": "urn:nir:stato:decreto:2025-08-07",
            "urn:nir:ministero.economia.e.finanze+ministero.interno:decreto:2020-01-10;5": "urn:nir:stato:decreto:2020-01-10;5",
            "urn:nir:stato:decreto.ministeriale:2008-01-22;37": "urn:nir:stato:decreto:2008-01-22;37",
            "urn:nir:stato:decreto:2008-01-22;37": "urn:nir:stato:decreto:2008-01-22;37",
        }  # fmt: skip
        for nir, api in casi.items():
            with self.subTest(nir):
                u = Urn.parse(nir)
                self.assertEqual(u.atto, api)
        u = Urn.parse("urn:nir:ministero.interno:decreto:2015-08-03~art2")
        self.assertEqual((u.emettitore, u.numero, u.articolo), ("ministero.interno", "", "2"))
        self.assertEqual(u.nir, "urn:nir:ministero.interno:decreto:2015-08-03")
        self.assertEqual(str(u), "urn:nir:stato:decreto:2015-08-03~art2")
        self.assertEqual(u, Urn.parse("urn:nir:stato:decreto:2015-08-03~art2"))  # l'emettitore non conta
        self.assertEqual(Urn.per_tipo("d.m.", "2008-01-22", 37).atto, "urn:nir:stato:decreto:2008-01-22;37")
        self.assertEqual(Urn.da_metadati({"denominazioneAtto": "DECRETO", "annoProvvedimento": "2008",
                                          "meseProvvedimento": "1", "giornoProvvedimento": "22",
                                          "numeroProvvedimento": "37"}).atto, "urn:nir:stato:decreto:2008-01-22;37")  # fmt: skip

    def test_citazioni(self):
        self.assertEqual(citazione_atto("urn:nir:ministero.sviluppo.economico:decreto:2008-01-22;37"),
                         "D.M. 22 gennaio 2008, n. 37")  # fmt: skip
        self.assertEqual(citazione_atto("urn:nir:ministero.interno:decreto:2015-08-03"), "D.M. 3 agosto 2015")
        self.assertEqual(citazione_riferimento("urn:nir:stato:decreto.legislativo:2005-08-19;192", "3", "1"),
                         "art. 3, comma 1, del D.Lgs. 19 agosto 2005, n. 192")  # fmt: skip

    def test_formato_elenchi(self):
        for urn in ("urn:nir:ministero.interno:decreto:2015-08-03", "urn:nir:ministero.sviluppo.economico:decreto:2008-01-22;37"):
            n = NormaIn(chiave="dm", tipo="dm", estremi="D.M. di prova", urn=urn)
            self.assertEqual(n.urn, urn)  # conservata com'è scritta
        with self.assertRaises(ValueError):
            NormaIn(chiave="dm", tipo="dm", estremi="D.M. di prova", urn="urn:nir:ministero.interno:decreto")
        n = NormaIn(chiave="opcm-2003-3274", tipo="dpcm", estremi="O.P.C.M. 20 marzo 2003, n. 3274",
                    sostituito_da="dlgs-2023-36 (allegato II.14)", stato="abrogato", fonte="gu")  # fmt: skip
        self.assertEqual(n.sostituito_da, "dlgs-2023-36 (allegato II.14)")


class Client(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.richieste: list[tuple[str, dict]] = []

        def risposta(r: httpx.Request) -> httpx.Response:
            corpo = json.loads(r.content)
            percorso = r.url.path.rsplit("/api/v1", 1)[1]
            self.richieste.append((percorso, corpo))
            if percorso == "/atto/dettaglio-atto-urn":
                if not corpo["urn"].startswith("urn:nir:stato:"):
                    return httpx.Response(400, json={"message": "urn assente o non valido", "code": "1003"})
                if corpo["urn"].startswith("urn:nir:stato:decreto:2008-01-22;37~art1"):
                    return httpx.Response(200, json={"data": {"atto": _atto("DECRETO 22 gennaio 2008, n. 37")}})
                return httpx.Response(404, json={"message": "atto non trovato"})
            if percorso == "/ricerca/avanzata":
                if corpo["dataInizioEmanazione"] == "2020-05-05":  # un DM senza numero (finto)
                    return httpx.Response(200, json={"listaAtti": [
                        {"denominazioneAtto": "DECRETO", "numeroProvvedimento": "", "codiceRedazionale": "20A00001",
                         "dataGU": "2020-05-20"}]})  # fmt: skip
                return httpx.Response(200, json={"listaAtti": []})
            if percorso == "/atto/dettaglio-atto":
                return httpx.Response(200, json={"data": {"atto": {**_atto("DECRETO 5 maggio 2020"), "numeroProvvedimento": ""}}})
            return httpx.Response(404)

        self.client = NormattivaClient(base_url="https://api.example.it", tentativi=1,
                                       http=httpx.AsyncClient(transport=httpx.MockTransport(risposta)))  # fmt: skip

    async def asyncTearDown(self):
        await self.client.close()

    async def test_decreto_ministeriale_con_numero(self):
        t = await self.client.articolo("urn:nir:ministero.sviluppo.economico:decreto:2008-01-22;37~art1", date(2026, 12, 11))
        self.assertEqual(t.articolo.commi[0].numero, "1")
        self.assertTrue(self.richieste[0][1]["urn"].startswith("urn:nir:stato:decreto:2008-01-22;37~art1"))

    async def test_senza_numero(self):
        t = await self.client.articolo("urn:nir:ministero.salute:decreto:2020-05-05~art1", date(2026, 12, 11))
        self.assertIn("presente decreto", t.articolo.commi[0].testo)
        self.assertNotIn("numeroProvvedimento", self.richieste[0][1])
        with self.assertRaises(AttoNonTrovato) as e:
            await self.client.articolo("urn:nir:ministero.interno:decreto:2015-08-03~art1", date(2026, 12, 11))
        self.assertIn("senza numero", str(e.exception))


if __name__ == "__main__":
    unittest.main()
