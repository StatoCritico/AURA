"""Protezione SSRF comune (common/rete.py): schemi e indirizzi interni rifiutati, validazione
degli indirizzi inseriti dagli utenti (motivo_rifiuto), reindirizzamenti seguiti a mano e
verificati uno per uno (scarica e flusso), alias compatibile common/trasparenza/rete.py.
    python -m unittest common.tests.test_rete
"""

from __future__ import annotations

import asyncio
import unittest
from unittest import mock

import httpx

from common import rete

INTERNI = ("http://127.0.0.1/", "http://10.1.2.3/admin", "http://172.16.0.9/", "http://192.168.1.1/",
           "http://[::1]/", "http://169.254.169.254/latest/meta-data", "http://localhost:3306/",
           "http://0.0.0.0/", "http://[::ffff:127.0.0.1]/")  # fmt: skip


def _pubblico(*host: str):
    """_host_pubblico finto: pubblici solo gli host indicati (niente DNS nei test)."""
    return mock.patch.object(rete, "_host_pubblico", side_effect=lambda h, p: h in host)


class Ssrf(unittest.TestCase):
    def test_indirizzi_interni_e_schemi_non_ammessi(self):
        for url in ("ftp://example.org/x", "file:///etc/passwd", "gopher://x/", *INTERNI):
            with self.subTest(url=url), self.assertRaises(rete.UrlNonConsentito):
                rete.verifica_url(url)

    def test_motivo_rifiuto(self):
        for url in INTERNI:
            with self.subTest(url=url):
                self.assertIn("rete interna", rete.motivo_rifiuto(url) or "")
        self.assertIn("http", rete.motivo_rifiuto("ftp://example.org/x"))
        self.assertIsNotNone(rete.motivo_rifiuto("http:///senza-host"))
        # host che oggi non si risolve: accettato (il controllo si ripete a ogni scaricamento)
        self.assertIsNone(rete.motivo_rifiuto("https://non-esiste.invalid/pagina"))
        with mock.patch.object(rete.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.215.14", 443))]):
            self.assertIsNone(rete.motivo_rifiuto("https://www.istat.it/elenco.xlsx"))
        with mock.patch.object(rete.socket, "getaddrinfo",
                               return_value=[(2, 1, 6, "", ("93.184.215.14", 443)), (2, 1, 6, "", ("10.0.0.1", 443))]):
            self.assertIsNotNone(rete.motivo_rifiuto("https://in-parte-interno.example/"))  # basta un indirizzo

    def test_servizio_dell_amministratore(self):
        """motivo_rifiuto_servizio (server SearXNG impostato dall'amministratore): rete interna
        ammessa, solo la forma controllata; per gli indirizzi degli utenti la protezione resta."""
        for url in ("http://searxng:8080", "http://searxng:8080/", "https://ricerca.example.org/searxng"):
            with self.subTest(url=url):
                self.assertIsNone(rete.motivo_rifiuto_servizio(url))
        for url in ("", "ftp://searxng/", "http://", "http://utente:segreto@searxng:8080", "http://searxng:8080/?q=x",
                    "http://searxng:8080/#a", "http://searxng:porta", "http://searx ng:8080", "file:///etc/passwd"):
            with self.subTest(url=url):
                self.assertIsNotNone(rete.motivo_rifiuto_servizio(url))
        with mock.patch.object(rete.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("172.18.0.5", 8080))]):
            self.assertIn("rete interna", rete.motivo_rifiuto("http://searxng:8080") or "")
            self.assertFalse(rete.url_consentito("http://searxng:8080/search"))

    def test_alias_trasparenza(self):
        from common.trasparenza import rete as vecchio
        from common.trasparenza.rete import UrlNonConsentito, scarica

        self.assertIs(vecchio, rete)
        self.assertIs(UrlNonConsentito, rete.UrlNonConsentito)
        self.assertIs(scarica, rete.scarica)


class Reindirizzamenti(unittest.TestCase):
    def _client(self, pagine: dict[str, httpx.Response], chieste: list[str]) -> httpx.AsyncClient:
        def risposta(req: httpx.Request) -> httpx.Response:
            chieste.append(str(req.url))
            return pagine[str(req.url)]

        return httpx.AsyncClient(transport=httpx.MockTransport(risposta), follow_redirects=True)

    def test_reindirizzamento_pubblico_seguito(self):
        chieste: list[str] = []
        pagine = {
            "https://www.istat.it/vecchio": httpx.Response(301, headers={"Location": "/nuovo"}),
            "https://www.istat.it/nuovo": httpx.Response(200, headers={"Content-Type": "text/html; charset=iso-8859-1"},
                                                         content="Città".encode("latin-1")),
        }  # fmt: skip

        async def prova():
            async with self._client(pagine, chieste) as http:
                return await rete.scarica(http, "https://www.istat.it/vecchio")

        with _pubblico("www.istat.it"):
            r = asyncio.run(prova())
        self.assertEqual((r.url, r.stato, r.tipo, r.testo()), ("https://www.istat.it/nuovo", 200, "text/html", "Città"))
        self.assertEqual(chieste, ["https://www.istat.it/vecchio", "https://www.istat.it/nuovo"])

    def test_reindirizzamento_interno_bloccato(self):
        for interno in ("http://127.0.0.1:8000/admin", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data",
                        "http://mysql:3306/"):  # fmt: skip
            chieste: list[str] = []
            pagine = {"https://sito.example/": httpx.Response(302, headers={"Location": interno})}

            async def prova(pagine=pagine, chieste=chieste):
                async with self._client(pagine, chieste) as http:
                    return await rete.scarica(http, "https://sito.example/")

            with self.subTest(interno=interno), _pubblico("sito.example"), self.assertRaises(rete.UrlNonConsentito):
                asyncio.run(prova())
            self.assertEqual(chieste, ["https://sito.example/"])  # l'indirizzo interno non è contattato

    def test_host_interno_ammesso_dall_amministratore(self):
        ammessi = rete.elenco_host(" Sito.Ente.example , ")
        self.assertTrue(rete.host_ammesso("https://sito.ente.example/x", ammessi))
        for url in ("http://sito.ente.example/", "https://sito.ente.example:8443/", "https://altro.ente.example/",
                    "https://sito.ente.example.evil.test/", "https://sito.ente.example:abc/"):  # fmt: skip
            self.assertFalse(rete.host_ammesso(url, ammessi), url)
        pagine = {"https://sito.ente.example/": httpx.Response(200, text="ok"),
                  "https://sito.ente.example/via": httpx.Response(302, headers={"Location": "http://10.0.0.5/"})}  # fmt: skip

        async def prova(url, host):
            async with self._client(pagine, []) as http:
                return (await rete.scarica(http, url, host_interni=host)).stato

        with _pubblico("nessuno"), mock.patch.object(rete, "_ip_connesso", return_value="172.28.0.9"):
            self.assertEqual(asyncio.run(prova("https://sito.ente.example/", ammessi)), 200)
            with self.assertRaises(rete.UrlNonConsentito):  # senza eccezione resta vietato
                asyncio.run(prova("https://sito.ente.example/", frozenset()))
            with self.assertRaises(rete.UrlNonConsentito):  # il reindirizzamento altrove non eredita l'eccezione
                asyncio.run(prova("https://sito.ente.example/via", ammessi))

    def test_flusso_e_troppi_reindirizzamenti(self):
        chieste: list[str] = []
        pagine = {f"https://sito.example/{i}": httpx.Response(302, headers={"Location": f"/{i + 1}"}) for i in range(10)}
        pagine["https://sito.example/file.zip"] = httpx.Response(200, content=b"PK" * 10)

        async def prova(url):
            async with self._client(pagine, chieste) as http:
                async with rete.flusso(http, url) as r:
                    return b"".join([b async for b in r.aiter_bytes()])

        with _pubblico("sito.example"):
            self.assertEqual(asyncio.run(prova("https://sito.example/file.zip")), b"PK" * 10)
            with self.assertRaises(rete.UrlNonConsentito):
                asyncio.run(prova("https://sito.example/0"))
        self.assertEqual(len(chieste), 1 + rete.MAX_REDIRECT + 1)

    def test_limite_di_dimensione(self):
        pagine = {"https://sito.example/grande": httpx.Response(200, content=b"x" * 100)}

        async def prova():
            async with self._client(pagine, []) as http:
                return await rete.scarica(http, "https://sito.example/grande", max_byte=10)

        with _pubblico("sito.example"), self.assertRaises(rete.UrlNonConsentito):
            asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
