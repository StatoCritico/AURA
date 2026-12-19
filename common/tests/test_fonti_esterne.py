"""Fonti esterne degli strumenti MCP (common/fonti_esterne): EUR-Lex (SPARQL di CELLAR) e OpenGA (CKAN), con
risposte registrate il 06/12/2026 (common/tests/fixture_fonti) e senza rete; due tentativi e poi «fonte non
raggiunta»; protezione SSRF; query SPARQL senza iniezioni. Più il protocollo JSON-RPC del server MCP
(common/mcp_server/protocollo.py).
    python -m unittest common.tests.test_fonti_esterne
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

import httpx  # noqa: E402

from common.fonti_esterne import eurlex, openga  # noqa: E402
from common.fonti_esterne import rete as rete_fonti  # noqa: E402
from common.fonti_esterne.rete import FonteNonRaggiunta  # noqa: E402
from common.mcp_server import chiavi  # noqa: E402
from common.mcp_server import protocollo as P  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixture_fonti"


def _f(nome: str) -> bytes:
    return (FIXTURE / nome).read_bytes()


class _ConRete(unittest.TestCase):
    """Rete finta: DNS «pubblico» per la verifica SSRF, nessuna pausa tra i tentativi."""

    def setUp(self):
        self.richieste: list[httpx.Request] = []
        for p in (mock.patch("common.trasparenza.rete._host_pubblico", return_value=True),
                  mock.patch.object(rete_fonti, "PAUSA", 0)):
            p.start()
            self.addCleanup(p.stop)

    def esegui(self, gestore, funzione, *args):
        def registra(richiesta):
            self.richieste.append(richiesta)
            return gestore(richiesta)

        async def corpo():
            async with httpx.AsyncClient(transport=httpx.MockTransport(registra)) as c:
                return await funzione(c, *args)

        return asyncio.run(corpo())


class EurLex(_ConRete):
    def test_atto(self):
        r = self.esegui(lambda q: httpx.Response(200, content=_f("eurlex_atto_32016R0679.json")),
                        eurlex.atto, "celex:32016r0679")
        self.assertTrue(r["trovato"])
        a = r["atto"]
        self.assertEqual((a["celex"], a["data"], a["tipo"], a["in_vigore"], a["fine_validita"]),
                         ("32016R0679", "2016-04-27", "REG", True, None))
        self.assertEqual(a["link"], "https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:32016R0679")
        q = self.richieste[0].url.params["query"]
        self.assertIn('"32016R0679"^^xsd:string', q)
        self.assertEqual(self.richieste[0].headers["Accept"], "application/sparql-results+json")

    def test_celex_non_valido_niente_richieste(self):
        for celex in ('32016R0679" } DROP', "abc", ""):
            with self.assertRaises(ValueError):
                self.esegui(lambda q: httpx.Response(500), eurlex.atto, celex)
        self.assertEqual(self.richieste, [])

    def test_cerca(self):
        r = self.esegui(lambda q: httpx.Response(200, content=_f("eurlex_cerca_appalti_dir.json")),
                        eurlex.cerca, "Appalti pubblici, della direttiva!", "direttiva", 2)
        self.assertEqual(r["parole"], ["appalti", "pubblici", "direttiva"])
        self.assertEqual([a["celex"] for a in r["atti"]], ["32014L0024R(17)", "32007L0066R(02)"])
        q = self.richieste[0].url.params["query"]
        self.assertIn("'\"appalti\" AND \"pubblici\" AND \"direttiva\"'", q)
        self.assertIn("resource-type/DIR_IMPL>", q)
        self.assertEqual(eurlex.parole("l'«efficienza» ENERGETICA; per"), ["efficienza", "energetica"])
        with self.assertRaises(ValueError):
            self.esegui(lambda q: httpx.Response(200), eurlex.cerca, "a b")
        with self.assertRaises(ValueError):
            self.esegui(lambda q: httpx.Response(200), eurlex.cerca, "appalti", "circolare")

    def test_fonte_non_raggiunta(self):
        def lenta(richiesta):
            raise httpx.ReadTimeout("lenta", request=richiesta)

        with self.assertRaises(FonteNonRaggiunta) as e:
            self.esegui(lenta, eurlex.atto, "32016R0679")
        self.assertEqual(len(self.richieste), 2)  # un solo nuovo tentativo
        self.assertIn("nessuna risposta", e.exception.motivo)
        # 5xx: due tentativi; 4xx: uno solo; risposta non JSON: errore dichiarato
        self.richieste.clear()
        with self.assertRaises(FonteNonRaggiunta):
            self.esegui(lambda q: httpx.Response(503), eurlex.atto, "32016R0679")
        self.assertEqual(len(self.richieste), 2)
        self.richieste.clear()
        with self.assertRaises(FonteNonRaggiunta):
            self.esegui(lambda q: httpx.Response(400), eurlex.atto, "32016R0679")
        self.assertEqual(len(self.richieste), 1)
        with self.assertRaises(FonteNonRaggiunta):
            self.esegui(lambda q: httpx.Response(200, content=b"<html>"), eurlex.atto, "32016R0679")

    def test_ssrf(self):
        with mock.patch("common.trasparenza.rete._host_pubblico", return_value=False):
            with self.assertRaises(FonteNonRaggiunta) as e:
                self.esegui(lambda q: httpx.Response(200), eurlex.atto, "32016R0679")
        self.assertIn("non consentito", e.exception.motivo)
        self.assertEqual(self.richieste, [])


class OpenGA(_ConRete):
    @staticmethod
    def risposte(richiesta: httpx.Request) -> httpx.Response:
        if richiesta.url.path.endswith("/package_show"):
            return httpx.Response(200, content=_f("openga_package_tar_er_bo.json"))
        return httpx.Response(200, content=_f("openga_datastore_2023.json"))

    def test_sede_e_periodo(self):
        self.assertEqual(openga.risolvi_sede("Bologna"), ["tar-emilia-romagna-bologna"])
        self.assertEqual(openga.risolvi_sede("Consiglio di Stato"), ["cds"])
        with mock.patch.dict(os.environ, {"OPENGA_SEDI_PREDEFINITE": ""}):
            self.assertEqual(openga.risolvi_sede(None), ["cds"])
        # sedi predefinite dell'ente (es. il TAR del suo territorio); i codici sconosciuti si ignorano
        with mock.patch.dict(os.environ, {"OPENGA_SEDI_PREDEFINITE": "TAR-Toscana, cds, atlantide"}):
            self.assertEqual(openga.risolvi_sede(None), ["tar-toscana", "cds"])
        with self.assertRaises(ValueError):
            openga.risolvi_sede("emilia")  # Bologna o Parma
        with self.assertRaises(ValueError):
            openga.risolvi_sede("Atlantide")
        self.assertEqual(openga.periodo("TAR X - Sentenze - 2017-2024 CSV"), (2017, 2024))
        self.assertEqual(openga.periodo("TAR X - Sentenze - 2025"), (2025, 2025))
        self.assertEqual(openga.numero(202300432), "432/2023")

    def test_cerca_con_anno(self):
        r = self.esegui(self.risposte, openga.cerca, "appalto manutenzione", 2023, "bologna", 5)
        self.assertEqual(len(r["provvedimenti"]), 1)
        p = r["provvedimenti"][0]
        self.assertEqual((p["numero"], p["esito"], p["data_pubblicazione"]), ("432/2023", "PRENDE ATTO RINUNZIA",
                                                                             "2023-07-03"))
        self.assertIn("non il testo delle sentenze", r["nota"])
        ricerca = self.richieste[1].url.params
        self.assertEqual(ricerca["resource_id"], "06a36984-e2ff-47f4-b432-532c570ef989")  # CSV 2017-2024
        self.assertEqual(json.loads(ricerca["filters"]), {"ANNO_PUBBLICAZIONE": 2023})

    def test_cerca_senza_anno_legge_i_periodi_recenti(self):
        r = self.esegui(self.risposte, openga.cerca, "appalto", None, "tar-emilia-romagna-bologna", 25)
        lette = [x["risorsa"] for x in r["risorse_lette"]]
        self.assertEqual(lette, ["TAR Emilia Romagna - Bologna - Sentenze - 2026",
                                 "TAR Emilia Romagna - Bologna - Sentenze - 2025",
                                 "TAR Emilia Romagna - Bologna - Sentenze - 2017-2024"])

    def test_non_raggiunta(self):
        def giu(richiesta):
            raise httpx.ConnectError("rifiutata", request=richiesta)

        with self.assertRaises(FonteNonRaggiunta):
            self.esegui(giu, openga.cerca, "appalto", 2023, "bologna")
        with self.assertRaises(ValueError):
            self.esegui(giu, openga.cerca, "ab")


class Protocollo(unittest.TestCase):
    def setUp(self):
        async def eco(a):
            return {"eco": a}

        self.strumento = P.Strumento("eco", "Eco", "Restituisce gli argomenti",
                                     {"type": "object", "properties": {"n": {"type": "integer", "maximum": 5},
                                                                       "t": {"type": "string", "enum": ["a", "b"]}},
                                      "required": ["n"], "additionalProperties": False}, eco)
        self.server = P.Server("prova", "1", [self.strumento], "istruzioni")

    def gestisci(self, messaggio):
        async def visibili():
            return [self.strumento]

        async def chiama(s, argomenti):
            if errore := P.valida_argomenti(argomenti, s.schema):
                return P.risultato_strumento({"errore": errore}, errore_=True)
            return P.risultato_strumento(await s.esegui(argomenti))

        return asyncio.run(self.server.gestisci(messaggio, visibili, chiama))

    def test_metodi(self):
        r = self.gestisci({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        self.assertIsNone(self.gestisci({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIsNone(self.gestisci({"jsonrpc": "2.0", "id": 9, "result": {}}))
        self.assertEqual(self.gestisci({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})
        t = self.gestisci({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(t[0]["name"], "eco")
        r = self.gestisci({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "eco",
                                                                                          "arguments": {"n": 2}}})
        self.assertEqual(r["result"]["structuredContent"], {"eco": {"n": 2}})
        self.assertFalse(r["result"]["isError"])
        self.assertEqual(self.gestisci({"jsonrpc": "1.0", "id": 5, "method": "ping"})["error"]["code"], -32600)
        self.assertEqual(self.gestisci({"jsonrpc": "2.0", "id": 6, "method": "x"})["error"]["code"], -32601)

    def test_validazione(self):
        schema = self.strumento.schema
        self.assertIsNone(P.valida_argomenti({"n": 1, "t": "a"}, schema))
        self.assertIn("manca", P.valida_argomenti({}, schema))
        self.assertIn("tipo integer", P.valida_argomenti({"n": "1"}, schema))
        self.assertIn("tipo integer", P.valida_argomenti({"n": True}, schema))
        self.assertIn("al massimo", P.valida_argomenti({"n": 9}, schema))
        self.assertIn("non ammesso", P.valida_argomenti({"n": 1, "t": "c"}, schema))
        self.assertIn("sconosciuto", P.valida_argomenti({"n": 1, "x": 1}, schema))


class Chiavi(unittest.TestCase):
    def test_chiavi(self):
        a, b = chiavi.nuova(), chiavi.nuova()
        self.assertNotEqual(a, b)
        self.assertTrue(chiavi.sembra_chiave(a))
        self.assertFalse(chiavi.sembra_chiave("eyJhbGciOi.token.jwt"))
        self.assertEqual(len(chiavi.impronta(a)), 64)
        self.assertEqual(chiavi.prefisso(a), a[:14])


if __name__ == "__main__":
    unittest.main()
