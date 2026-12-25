"""Chat AI: la richiesta con gli strumenti al gateway compatibile OpenAI (common/llm.py, passo_con_strumenti).
    python3 common/tests/test_chat_ai_llm.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402

from common.llm import ClientAnthropic, ClientCompatibileOpenAI, LlmError  # noqa: E402

STRUMENTI = [{"type": "function", "function": {"name": "x", "description": "d", "parameters": {"type": "object", "properties": {}}}}]
CHIAMATA = {"role": "assistant", "content": None, "tool_calls": [{"id": "a", "type": "function", "function": {"name": "x", "arguments": "{}"}}]}


class PassoConStrumenti(unittest.TestCase):
    def _passo(self, risposta: httpx.Response | Exception, **opzioni):
        corpi: list[dict] = []

        def gateway(r: httpx.Request) -> httpx.Response:
            corpi.append(json.loads(r.content))
            if isinstance(risposta, Exception):
                raise risposta
            return risposta

        async def prova():
            async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as http:
                c = ClientCompatibileOpenAI("http://gateway/v1", "risposte", http=http)
                # nella conversazione ci sono anche messaggi senza testo (chiamate) e risultati
                return await c.passo_con_strumenti("sistema", [{"role": "user", "content": "u"}, CHIAMATA,
                                                               {"role": "tool", "tool_call_id": "a", "content": "r"}], STRUMENTI, **opzioni)  # fmt: skip

        return asyncio.run(prova()), corpi[0]

    def test_chiamata(self):
        ok = httpx.Response(200, json={"choices": [{"message": CHIAMATA}]})
        messaggio, corpo = self._passo(ok)
        self.assertEqual(messaggio, CHIAMATA)
        self.assertEqual((corpo["tools"], corpo["tool_choice"], corpo["temperature"]), (STRUMENTI, "auto", 0.0))
        self.assertEqual([m["role"] for m in corpo["messages"]], ["system", "user", "assistant", "tool"])
        self.assertEqual(self._passo(ok, solo_testo=True)[1]["tool_choice"], "none")

    def test_errori(self):
        for risposta, atteso in ((httpx.Response(500, text="no"), "HTTP 500"), (httpx.Response(200, json={}), "fallita"),
                                 (httpx.ReadTimeout("t"), "non ha risposto")):  # fmt: skip
            with self.assertRaisesRegex(LlmError, atteso):
                self._passo(risposta)

    def test_modello_senza_strumenti(self):
        with self.assertRaisesRegex(LlmError, "strumenti"):
            asyncio.run(ClientAnthropic("claude", "k").passo_con_strumenti("s", [], []))


if __name__ == "__main__":
    unittest.main()
