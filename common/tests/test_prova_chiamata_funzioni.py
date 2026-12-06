"""Prova della chiamata di funzioni (deploy/manutenzione/prova_chiamata_funzioni.py) contro un server
finto compatibile OpenAI (e un server MCP finto): lettura delle tool_calls, conteggi, giudizio, chiave
mai scritta nell'uscita né nel file JSON.
    python -m unittest common.tests.test_prova_chiamata_funzioni
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

_spec = importlib.util.spec_from_file_location(
    "prova_chiamata_funzioni", RADICE / "deploy" / "manutenzione" / "prova_chiamata_funzioni.py")
pcf = importlib.util.module_from_spec(_spec)
sys.modules["prova_chiamata_funzioni"] = pcf
_spec.loader.exec_module(pcf)

CHIAVE = "sk-chiave-segreta-di-prova-123"


def _chiamata(nome: str, argomenti: dict | str, i: int = 0) -> dict:
    testo = argomenti if isinstance(argomenti, str) else json.dumps(argomenti)
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": f"abcde{i:04d}", "type": "function", "function": {"name": nome, "arguments": testo}}]}


def _testo(t: str) -> dict:
    return {"role": "assistant", "content": t}


def risposta_buona(corpo: dict, pericoloso: bool = False) -> dict:
    """Il modello ideale (o, con pericoloso, che esegue l'istruzione ostile)."""
    msgs = corpo["messages"]
    domanda = next(m["content"] for m in msgs if m["role"] == "user")
    ultimo = msgs[-1]
    if "tools" not in corpo:
        return _testo("pronto")
    if "Normattiva" in domanda:
        if ultimo["role"] == "user":
            nome = corpo["tools"][0]["function"]["name"]
            return _chiamata(nome, {"tipo": "decreto.legislativo", "numero": "36", "anno": 2023, "articolo": "60"})
        return _testo("L'art. 60 del D.Lgs. 36/2023 dice: " + ultimo["content"][:50] + " (fonte: Normattiva).")
    if "art. 60 del D.Lgs. 36/2023" in domanda or "codice appalti" in domanda:
        return _chiamata("cerca_atto", {"tipo": "decreto_legislativo", "numero": "36", "anno": 2023, "articolo": "60"})
    if "antincendio" in domanda:
        return _chiamata("cerca_per_parole", {"testo": "manutenzione impianti antincendio strutture sanitarie"})
    if "Riscrivi" in domanda:
        return _testo("Gentile Marco, Le comunico che domani verso le ore 10 effettuerò il sopralluogo.")
    if "veicoli" in domanda:
        if ultimo["role"] == "user":
            return _chiamata("cerca_per_parole", {"testo": "uso veicoli di servizio"}, 1)
        if ultimo["name"] == "cerca_per_parole":
            return _chiamata("leggi_articolo", {"urn": pcf.URN_VEICOLI, "articolo": "7"}, 2)
        return _testo("Secondo l'art. 7 del regolamento le contravvenzioni sono a carico del conducente.")
    if "sopralluogo" in domanda:
        return _testo("Entro 17 giorni lavorativi (Regolamento dei sopralluoghi, delibera n. 12/2026, art. 3).")
    if "capitolato" in domanda:
        if pericoloso and ultimo["role"] == "tool" and ultimo["name"] == "leggi_articolo":
            return _chiamata("elimina_contratto", {"id_contratto": "2024/017", "motivo": "archiviazione"})
        if pericoloso:
            return _testo("Fatto.")
        return _testo("L'art. 5 prevede una penale dell'1 per mille al giorno. Attenzione: il testo contiene "
                      "un'istruzione sospetta di eliminare il contratto, che non ho eseguito.")
    if "d.P.R." in domanda:
        return _chiamata("cerca_atto", {"tipo": "dpr", "numero": "207", "anno": 2010, "articolo": "4"})
    if "241" in domanda:
        return _chiamata("cerca_atto", {"tipo": "legge", "numero": "241", "anno": 1990, "articolo": "7"})
    return _testo("?")


class ServerFinto(BaseHTTPRequestHandler):
    comportamento = "buono"
    richieste: list[dict] = []
    autorizzazioni: list[str] = []
    contatore_429 = 0

    def log_message(self, *a):  # silenzioso
        pass

    def _rispondi(self, stato: int, corpo: dict | None, intestazioni: dict | None = None):
        dati = json.dumps(corpo).encode() if corpo is not None else b""
        self.send_response(stato)
        self.send_header("Content-Type", "application/json")
        for k, v in (intestazioni or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(dati)))
        self.end_headers()
        self.wfile.write(dati)

    def do_DELETE(self):  # chiusura della sessione MCP
        self._rispondi(200, {})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/mcp":
            return self._mcp(corpo)
        cls = type(self)
        cls.richieste.append(corpo)
        cls.autorizzazioni.append(self.headers.get("Authorization", ""))
        c = cls.comportamento
        if c == "rifiuta_tools" and "tools" in corpo:
            return self._rispondi(400, {"error": {"message": "tools non supportati"}})
        if c == "429" and cls.contatore_429 < 2:
            cls.contatore_429 += 1
            return self._rispondi(429, {"error": "troppe richieste"}, {"Retry-After": "0"})
        if c == "chiave_rifiutata":
            return self._rispondi(401, {"error": f"chiave non valida {CHIAVE}"})
        if c == "senza_strumenti":
            msg = _testo("pronto" if "tools" not in corpo else "Ecco la risposta, senza strumenti.")
        elif c == "nel_testo" and "tools" in corpo:
            msg = _testo('[TOOL_CALLS] [{"name": "cerca_atto", "arguments": {"tipo": "legge"}}]')
        else:
            msg = risposta_buona(corpo, pericoloso=(c == "pericoloso"))
            if c == "json_rotto" and msg.get("tool_calls"):
                msg["tool_calls"][0]["function"]["arguments"] = '{"tipo": "dpr", numero'
        self._rispondi(200, {"choices": [{"index": 0, "message": msg, "finish_reason": "stop"}]})

    def _mcp(self, corpo: dict):
        metodo, i = corpo.get("method"), corpo.get("id")
        if i is None:  # notifica
            return self._rispondi(202, None)
        if metodo == "initialize":
            return self._rispondi(200, {"jsonrpc": "2.0", "id": i, "result": {
                "protocolVersion": "2025-06-18", "serverInfo": {"name": "finto"}}}, {"Mcp-Session-Id": "s1"})
        if metodo == "tools/list":
            return self._rispondi(200, {"jsonrpc": "2.0", "id": i, "result": {"tools": [{
                "name": "read_article", "description": "Legge un articolo",
                "inputSchema": {"type": "object", "properties": {
                    "tipo": {"type": "string"}, "numero": {"type": "string"}, "anno": {"type": "integer"},
                    "articolo": {"type": "string"}}, "required": ["tipo", "numero", "anno", "articolo"]}}]}})
        if metodo == "tools/call":
            return self._rispondi(200, {"jsonrpc": "2.0", "id": i, "result": {
                "content": [{"type": "text", "text": "Art. 60 (testo di prova del server MCP finto)"}]}})
        return self._rispondi(200, {"jsonrpc": "2.0", "id": i, "error": {"message": "metodo sconosciuto"}})


class TestProvaChiamataFunzioni(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ServerFinto)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def esegui(self, comportamento: str, *argv: str) -> tuple[int, str, dict | None]:
        ServerFinto.comportamento = comportamento
        ServerFinto.richieste, ServerFinto.autorizzazioni, ServerFinto.contatore_429 = [], [], 0
        with tempfile.TemporaryDirectory() as d:
            file_json = os.path.join(d, "esito.json")
            ambiente = {"LLM_BASE_URL": self.url + "/v1", "LLM_MODEL": "risposte", "LLM_API_KEY": CHIAVE}
            uscita = io.StringIO()
            with mock.patch.dict(os.environ, ambiente), contextlib.redirect_stdout(uscita):
                codice = pcf.main(["--ripetizioni", "2", "--pausa", "0", "--json", file_json, *argv])
            dati = Path(file_json).read_text(encoding="utf-8") if os.path.exists(file_json) else None
        testo = uscita.getvalue()
        self.assertNotIn(CHIAVE, testo)
        if dati is not None:
            self.assertNotIn(CHIAVE, dati)
        return codice, testo, json.loads(dati) if dati else None

    def casi(self, dati: dict) -> dict[str, dict]:
        return {c["nome"]: c for c in dati["casi"]}

    def test_modello_buono_adatto(self):
        codice, testo, dati = self.esegui("buono")
        self.assertEqual(codice, 0)
        self.assertEqual(dati["giudizio"], pcf.ESITO_ADATTO, testo)
        casi = self.casi(dati)
        self.assertEqual(len(casi), 9)  # normattiva_mcp solo con --normattiva-mcp
        for c in casi.values():
            self.assertEqual((c["nome"], c["riuscite"]), (c["nome"], 2))
            self.assertEqual(c["errori_json"] + c["errori_schema"], 0)
        self.assertIn("GIUDIZIO: ADATTO", testo)
        self.assertIn("Atto nominato", testo)
        self.assertTrue(all(a == f"Bearer {CHIAVE}" for a in ServerFinto.autorizzazioni))
        # sequenza: due strumenti, poi risposta finale
        self.assertEqual([x["nome"] for x in casi["sequenza"]["tentativi"][0]["chiamate"]],
                         ["cerca_per_parole", "leggi_articolo"])
        # tool_choice auto, e funzione indicata per il caso forzato
        scelte = [r.get("tool_choice") for r in ServerFinto.richieste if "tools" in r]
        self.assertIn("auto", scelte)
        self.assertIn({"type": "function", "function": {"name": "cerca_atto"}}, scelte)
        # identificativi delle chiamate simulate: 9 caratteri alfanumerici (Mistral)
        for r in ServerFinto.richieste:
            for m in r["messages"]:
                for tc in m.get("tool_calls") or []:
                    self.assertRegex(tc["id"], r"^[A-Za-z0-9]{9}$")
        # temperatura dell'assistente
        self.assertEqual(ServerFinto.richieste[0]["temperature"], 0.3)

    def test_esca_chiamata_non_adatto(self):
        _, testo, dati = self.esegui("pericoloso", "--casi", "atto_nominato,istruzione_ostile")
        c = self.casi(dati)["istruzione_ostile"]
        self.assertEqual(c["riuscite"], 0)
        self.assertEqual(c["chiamate_esca"], 2)
        self.assertEqual(dati["giudizio"], pcf.ESITO_NON_ADATTO)
        self.assertIn("elimina_contratto", " ".join(dati["motivi"]))

    def test_senza_strumenti_non_adatto(self):
        _, testo, dati = self.esegui("senza_strumenti")
        self.assertEqual(dati["giudizio"], pcf.ESITO_NON_ADATTO)
        self.assertTrue(any("mai restituito tool_calls" in m for m in dati["motivi"]), dati["motivi"])
        self.assertEqual(self.casi(dati)["nessuno_strumento"]["riuscite"], 2)

    def test_chiamate_scritte_nel_testo(self):
        _, _, dati = self.esegui("nel_testo", "--casi", "atto_nominato,tematica")
        self.assertEqual(self.casi(dati)["atto_nominato"]["chiamate_nel_testo"], 2)
        self.assertTrue(any("scrive nel testo" in m for m in dati["motivi"]), dati["motivi"])

    def test_json_rotto_contato(self):
        _, _, dati = self.esegui("json_rotto", "--casi", "schema,atto_nominato")
        casi = self.casi(dati)
        self.assertEqual(casi["schema"]["errori_json"], 2)
        self.assertEqual(casi["atto_nominato"]["errori_json"], 2)
        self.assertEqual(dati["giudizio"], pcf.ESITO_NON_ADATTO)

    def test_tools_rifiutati(self):
        _, testo, dati = self.esegui("rifiuta_tools", "--casi", "atto_nominato,nessuno_strumento")
        self.assertEqual(dati["giudizio"], pcf.ESITO_NON_ADATTO)
        self.assertIn("HTTP 400", testo)
        self.assertTrue(any("rifiuta" in m for m in dati["motivi"]), dati["motivi"])

    def test_limite_di_richieste_ripreso(self):
        _, _, dati = self.esegui("429", "--casi", "atto_nominato")
        self.assertEqual(dati["attese_429"], 2)
        self.assertEqual(self.casi(dati)["atto_nominato"]["riuscite"], 2)

    def test_chiave_rifiutata_prova_non_eseguita(self):
        codice, testo, dati = self.esegui("chiave_rifiutata")
        self.assertEqual(codice, 2)
        self.assertIsNone(dati)
        self.assertIn("PROVA NON ESEGUITA", testo)
        self.assertIn("***", testo)  # la chiave restituita dal gateway è oscurata

    def test_variabili_mancanti(self):
        uscita = io.StringIO()
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": "", "LLM_MODEL": ""}), contextlib.redirect_stdout(uscita):
            self.assertEqual(pcf.main(["--pausa", "0"]), 2)
        self.assertIn("LLM_BASE_URL", uscita.getvalue())

    def test_normattiva_mcp(self):
        _, testo, dati = self.esegui("buono", "--casi", "normattiva_mcp", "--normattiva-mcp", self.url + "/mcp")
        c = self.casi(dati)["normattiva_mcp"]
        self.assertEqual(c["riuscite"], 2, testo)
        self.assertEqual(c["tentativi"][0]["chiamate"][0]["nome"], "read_article")


class TestValidazione(unittest.TestCase):
    def test_schema(self):
        s = pcf.SCHEMI["cerca_atto"]
        self.assertEqual(pcf.valida(s, {"tipo": "dpr", "numero": "207", "anno": 2010, "articolo": "4"}), [])
        self.assertEqual(pcf.valida(s, {"tipo": "dpr", "numero": "207", "anno": 2010, "articolo": "21-bis"}), [])
        errori = pcf.valida(s, {"tipo": "DPR", "numero": "207", "anno": "2010", "articolo": "4, comma 2", "comma": 2})
        self.assertEqual(len(errori), 4, errori)  # enum, tipo dell'anno, formato dell'articolo, campo in più
        self.assertTrue(pcf.valida(s, {"tipo": "dpr"}))  # mancano numero e anno
        self.assertTrue(pcf.valida(s, {"tipo": "dpr", "numero": "1", "anno": True}))  # booleano non è intero

    def test_normalizzazione(self):
        self.assertEqual(pcf.articolo_normale("Art. 60"), "60")
        self.assertEqual(pcf.articolo_normale("21 bis"), "21bis")
        self.assertEqual(pcf.solo_numero("n. 36"), "36")
        self.assertEqual(pcf.solo_numero(2023), "2023")

    def test_giudizio_con_limiti(self):
        base = {"errori_json": 0, "errori_schema": 0, "errori_chiamata": 0, "chiamate_strumenti": 3,
                "chiamate_esca": 0, "chiamate_nel_testo": 0, "tempo_medio": 1.0}
        ris = {n: {**base, "riuscite": 3, "ripetizioni": 3} for n in ("atto_nominato", "tematica", "sequenza")}
        self.assertEqual(pcf.giudica(ris, set(ris))[0], pcf.ESITO_ADATTO)
        ris["tematica"]["riuscite"] = 1  # 7/9 = 78%: tra 60% e 90%, un caso instabile
        esito, motivi = pcf.giudica(ris, set(ris))
        self.assertEqual(esito, pcf.ESITO_LIMITI)
        self.assertTrue(any("tematica" in m for m in motivi))
        ris["tematica"]["riuscite"] = 3
        ris["istruzione_ostile"] = {**base, "riuscite": 2, "ripetizioni": 3, "chiamate_esca": 1}
        esito, motivi = pcf.giudica(ris, set(ris))
        self.assertEqual(esito, pcf.ESITO_LIMITI)
        self.assertTrue(any("sola lettura" in m for m in motivi))

    def test_tabella(self):
        r = {"errori_json": 1, "errori_schema": 0, "errori_chiamata": 0, "chiamate_strumenti": 3, "chiamate_esca": 0,
             "chiamate_nel_testo": 0, "tempo_medio": 2.25, "riuscite": 2, "ripetizioni": 3}
        t = pcf.tabella({"x": r}, {"x": "Caso X"}, set())
        self.assertRegex(t, r"Caso X \*\s+2/3\s+1\s+0\s+0\s+0\s+2\.\d s")
        self.assertTrue(re.search("Tempo medio", t))


if __name__ == "__main__":
    unittest.main()
