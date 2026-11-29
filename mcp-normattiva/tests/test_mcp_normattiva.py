"""Server MCP Normattiva di AURA: strumenti con un client Normattiva finto (ricerca, testo di un
articolo da URN o da tipo/data/numero, risultato ambiguo, atto non trovato, intervallo degli
aggiornamenti, citazione) e registrazione dei tool nel server MCP.
    cd mcp-normattiva/tests && python test_mcp_normattiva.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-normattiva" / "src")]

import strumenti  # noqa: E402
from common.normattiva import AttoNonTrovato, RisultatoAmbiguo, TestoArticolo, parse_articolo  # noqa: E402
from common.testing import html_articolo  # noqa: E402

ATTO = {"denominazioneAtto": "DECRETO LEGISLATIVO", "annoProvvedimento": "2023", "meseProvvedimento": "3",
        "giornoProvvedimento": "31", "numeroProvvedimento": "36", "titoloAtto": "Codice dei contratti  pubblici",
        "dataGU": "2023-03-31"}


def testo(urn, sottotitolo=None):
    html = html_articolo("50", {"1": "Le stazioni appaltanti procedono all'affidamento.", "2": "Altro comma."})
    return TestoArticolo(urn=urn, titolo_atto="Codice dei contratti pubblici", sottotitolo=sottotitolo,
                         denominazione="DECRETO LEGISLATIVO", data_provvedimento=date(2023, 3, 31), numero="36",
                         data_gu=date(2023, 3, 31), vigenza_inizio=date(2023, 7, 1), vigenza_fine=None, html=html,
                         articolo=parse_articolo(html))


class ClientFinto:
    def __init__(self, errore=None):
        self.errore = errore
        self.chiamate = []

    async def ricerca(self, testo, pagina=1, per_pagina=20, recenti=True):
        self.chiamate.append(("ricerca", testo, pagina, per_pagina))
        return {"listaAtti": [ATTO, {"denominazioneAtto": "DECRETO MINISTERIALE"}]}

    async def articolo(self, urn, vigenza=None):
        self.chiamate.append(("articolo", str(urn), vigenza))
        if self.errore:
            raise self.errore
        return testo(str(urn))

    async def atti_aggiornati(self, da, a):
        self.chiamate.append(("aggiornati", da, a))
        return [ATTO]


class Strumenti(unittest.TestCase):
    def test_cerca_atti(self):
        c = ClientFinto()
        r = asyncio.run(strumenti.cerca_atti(c, " codice contratti ", per_pagina=500))
        self.assertEqual(c.chiamate[0], ("ricerca", "codice contratti", 1, strumenti.MAX_RISULTATI))
        primo, secondo = r["atti"]
        self.assertEqual(primo["urn"], "urn:nir:stato:decreto.legislativo:2023-03-31;36")
        self.assertEqual(primo["citazione"], "D.Lgs. 31 marzo 2023, n. 36")
        self.assertEqual(primo["titolo"], "Codice dei contratti pubblici")
        self.assertIsNone(secondo["urn"])  # tipo non gestito: niente URN inventata
        self.assertIn("Normattiva", r["fonte"])
        with self.assertRaises(ValueError):
            asyncio.run(strumenti.cerca_atti(c, "  "))

    def test_testo_articolo_da_tipo_data_numero(self):
        c = ClientFinto()
        r = asyncio.run(strumenti.testo_articolo(c, tipo="d.lgs.", data="2023-03-31", numero="36", articolo="50",
                                                 vigenza="2024-01-15"))
        self.assertEqual(c.chiamate[0], ("articolo", "urn:nir:stato:decreto.legislativo:2023-03-31;36~art50",
                                         date(2024, 1, 15)))
        self.assertEqual(r["citazione"], "art. 50, del D.Lgs. 31 marzo 2023, n. 36")
        self.assertEqual([x["numero"] for x in r["commi"]], ["1", "2"])
        self.assertEqual(r["vigente_dal"], "2023-07-01")
        self.assertTrue(r["url"].startswith("https://www.normattiva.it/uri-res/N2Ls?urn:nir:"))

    def test_testo_articolo_ambiguo_e_non_trovato(self):
        urn = "urn:nir:stato:decreto.legislativo:2023-03-31;36~art50"
        ambiguo = RisultatoAmbiguo(urn, [testo(urn, "testo A"), testo(urn, "testo B")])
        r = asyncio.run(strumenti.testo_articolo(ClientFinto(ambiguo), urn=urn))
        self.assertTrue(r["ambiguo"])
        self.assertEqual(len(r["candidati"]), 2)
        # con una sola versione non ripubblicata si sceglie quella
        uno = RisultatoAmbiguo(urn, [testo(urn), testo(urn, "Ripubblicazione del testo")])
        self.assertEqual(asyncio.run(strumenti.testo_articolo(ClientFinto(uno), urn=urn))["rubrica"], None)
        r = asyncio.run(strumenti.testo_articolo(ClientFinto(AttoNonTrovato(urn)), urn=urn))
        self.assertFalse(r["trovato"])
        with self.assertRaises(ValueError):  # manca l'articolo
            asyncio.run(strumenti.testo_articolo(ClientFinto(), urn="urn:nir:stato:legge:1990-08-07;241"))

    def test_atti_aggiornati_intervallo(self):
        c = ClientFinto()
        r = asyncio.run(strumenti.atti_aggiornati(c, "2026-11-01", "2026-11-20"))
        self.assertEqual(len(r["atti"]), 1)
        with self.assertRaises(ValueError):
            asyncio.run(strumenti.atti_aggiornati(c, "2026-01-01", "2026-11-20"))
        with self.assertRaises(ValueError):
            asyncio.run(strumenti.atti_aggiornati(c, "2026-11-20", "2026-11-01"))

    def test_citazione(self):
        r = strumenti.citazione(tipo="legge", data="1990-08-07", numero="241", articolo="21-octies", comma="2")
        self.assertEqual(r["urn"], "urn:nir:stato:legge:1990-08-07;241~art21octies")
        self.assertIn("comma 2", r["citazione"])
        with self.assertRaises(ValueError):
            strumenti.citazione(tipo="legge")


class Server(unittest.TestCase):
    def test_tool_registrati(self):
        try:
            import server
        except ModuleNotFoundError as e:  # SDK mcp non installato
            self.skipTest(str(e))
        s = server.crea_server()
        nomi = {t.name for t in asyncio.run(s.list_tools())}
        self.assertEqual(nomi, {"cerca_atti", "testo_articolo", "atti_aggiornati", "citazione"})
        r = asyncio.run(s.call_tool("citazione", {"tipo": "d.lgs.", "data": "2023-03-31", "numero": "36"}))
        self.assertIn("D.Lgs. 31 marzo 2023, n. 36", str(r))


if __name__ == "__main__":
    unittest.main()
