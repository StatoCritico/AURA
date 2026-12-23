"""Assistente specialistico, testi da CELLAR e dalla Gazzetta Ufficiale, rilettura a scaglioni delle fonti
con indirizzo e doppioni regionali del raccoglitore `portali` (22/12/2026). Senza rete.
    python -m pytest common/tests/test_specialistica_testi.py
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import httpx

from common import rete
from common.fonti_esterne import eurlex
from common.specialistica import gazzetta
from common.specialistica import modelli as M
from common.specialistica.indicizza import Esito, Indicizzatore, da_indirizzo, da_rileggere
from common.specialistica.raccoglitori import Contesto
from common.specialistica.raccoglitori import portali as P

ELI = "https://www.gazzettaufficiale.it/eli/id/2015/08/20/15A06189/sg"
VOCE = ('<a href="/atto/serie_generale/caricaArticolo?art.versione=1&amp;art.flagTipoArticolo={f}'
        '&amp;art.codiceRedazionale=15A06189&amp;art.idArticolo={n}&amp;art.progressivo=0#art">{n}</a>')  # fmt: skip


def _cons(*celex):
    return httpx.Response(200, json={"results": {"bindings": [{"celex": {"value": c}} for c in celex]}})


def _fonte(**k):
    dati = {"ente_id": "e", "argomento_id": "a", "categoria": M.NORMA, "chiave": "x", "tipo": "dm", "estremi": "X",
            "stato": M.VIGENTE, "origine": "pacchetto", "regione": "", "etichette": []}  # fmt: skip
    return M.SpecFonte(**{**dati, **k})


class Testi(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        p = mock.patch.object(rete, "verifica_url", lambda u: u)
        p.start()
        self.addCleanup(p.stop)

    def _ind(self, risposta):
        http = httpx.AsyncClient(transport=httpx.MockTransport(risposta))
        self.addAsyncCleanup(http.aclose)
        return Indicizzatore(None, http, oggi=date(2026, 12, 22))

    async def test_gazzetta(self):
        def risposta(r: httpx.Request):
            if "caricaAlberoArticoli" in r.url.path:
                self.assertEqual(r.url.params["atto.dataPubblicazioneGazzetta"], "2015-08-20")
                return httpx.Response(200, text=VOCE.format(f=0, n=1) * 2 + VOCE.format(f=1, n=1))
            if r.url.params["art.flagTipoArticolo"] == "1":
                return httpx.Response(200, text=f"<pre>Allegato 1\n\n{gazzetta.SENZA_TESTO}</pre>")
            return httpx.Response(200, text="<pre>  Sono approvate le norme\ntecniche di prevenzione.\n  2. Altro.</pre>")

        f = _fonte(url=ELI)
        passaggi = await self._ind(risposta).passaggi(None, f, Esito("invariata"))
        testo = "\n".join(p.testo for p in passaggi)
        self.assertEqual(testo.count("Sono approvate le norme tecniche di prevenzione."), 1)
        self.assertIn("Allegato 1", testo)
        self.assertEqual(passaggi[0].riferimento, "art. 1")
        self.assertIsNone(gazzetta.atto_da_url("https://www.gazzettaufficiale.it/home"))
        self.assertIn("/atto/regioni/", gazzetta.url_indice(*gazzetta.atto_da_url(ELI[:-2] + "s3")))

    async def test_gazzetta_senza_indice(self):
        async def leggi(u):
            if "caricaAlberoArticoli" in u:
                return "<html><body></body></html>"
            if u == ELI:
                return '<iframe src="/atto/serie_generale/caricaArticoloDefault/originario?a=1&amp;atto.tipoProvvedimento=DECRETO">'
            self.assertTrue(u.endswith("originario?a=1&atto.tipoProvvedimento=DECRETO"))
            return "<pre>IL MINISTRO\n  Decreta:</pre>"

        self.assertEqual(await gazzetta.leggi(leggi, ELI, 0), "IL MINISTRO\n\nDecreta:")

    async def test_eurlex_consolidato_e_ripiego(self):
        chiesti = []

        def risposta(r: httpx.Request):
            if "sparql" in r.url.path:
                return _cons("02008L0098-20271231", "02008L0098-20251016", "02008L0098-20240218")
            chiesti.append(r.url.path)
            self.assertEqual(r.headers["Accept-Language"], "ita")
            if "02008L0098" in r.url.path and self.manca:
                return httpx.Response(404)
            return httpx.Response(200, html="<html><body><p>DIRETTIVA sui rifiuti</p></body></html>")

        for self.manca, atteso in ((False, "02008L0098-20251016"), (True, "32008L0098")):
            chiesti.clear()
            f = _fonte(tipo="direttiva_ue", celex="32008L0098")
            with mock.patch.object(eurlex, "atto", mock.AsyncMock(return_value={"atto": {"in_vigore": True}})):
                passaggi = await self._ind(risposta).passaggi(None, f, Esito("invariata"))
            self.assertIn("rifiuti", passaggi[0].testo)
            self.assertEqual(f.dettagli["testo_celex"], atteso)
            self.assertTrue(chiesti[-1].endswith(atteso))

    async def test_pagine_e_formati(self):
        import io
        import zipfile

        from common.specialistica import testo as T

        lungo = "La Regione promulga la seguente legge. " * 100
        pagina = f"<body><form action='x'><p>{lungo}</p></form><form><p>Cerca</p></form></body>"
        self.assertIn("promulga", T.da_html(pagina))  # pagina ASP.NET, tutta in un modulo
        self.assertNotIn("Cerca", T.da_html(pagina))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="u"><w:p><w:r><w:t>LA GIUNTA </w:t></w:r><w:r>'
                                            '<w:t>delibera</w:t></w:r></w:p></w:document>')  # fmt: skip
        self.assertEqual(T.da_contenuto(buf.getvalue(), "application/msword"), "LA GIUNTA delibera")
        self.assertEqual(T.da_contenuto(b"\xd0\xcf\x11\xe0...", "application/msword"), "")
        ind = self._ind(lambda r: httpx.Response(200, html="<body><p>The requested URL was rejected.</p></body>"))
        with self.assertRaisesRegex(ValueError, "non contiene il testo"):
            await ind.passaggi(None, _fonte(url="https://esempio.example.it/atto"), Esito("invariata"))

    def test_certificati_intermedi(self):
        import ssl

        from common.specialistica.raccoglitori import contesto_tls

        ctx = contesto_tls()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertFalse(ctx.verify_flags & ssl.VERIFY_X509_PARTIAL_CHAIN)

    def test_certificati_intermedi_nel_repository(self):
        """Fino al 23/12/2026 .gitignore (*.pem) lasciava fuori il file: sul server il giro si fermava subito."""
        import subprocess
        from pathlib import Path
        from unittest import mock

        from common.specialistica import raccoglitori as R

        testo = R.CA_INTERMEDI.read_text(encoding="utf-8")
        self.assertIn("BEGIN CERTIFICATE", testo)
        self.assertNotIn("PRIVATE KEY", testo)
        radice = Path(__file__).resolve().parents[2]
        if (radice / ".git").exists():
            esito = subprocess.run(["git", "check-ignore", "-q", str(R.CA_INTERMEDI)], cwd=radice)
            self.assertEqual(esito.returncode, 1, "ca_intermedi.pem è escluso da .gitignore")
        with mock.patch.object(R, "CA_INTERMEDI", radice / "non_esiste.pem"), self.assertLogs(R.log, "WARNING"):
            R.contesto_tls()  # senza il file si va avanti

    async def test_pagina_vuota_202(self):
        ind = self._ind(lambda r: httpx.Response(202))
        with self.assertRaisesRegex(ValueError, "202"):
            await ind.passaggi(None, _fonte(url="https://esempio.example.it/atto"), Esito("invariata"))

    async def test_stesso_numero_in_due_regioni(self):
        def risposta(r: httpx.Request):
            return httpx.Response(200, html='<ul><li><a href="/doc">L.R. n. 1/2020</a> Norme</li>'
                                            '<li><a href="/dm">D.M. 22 gennaio 2008, n. 37</a> Impianti</li></ul>')

        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            ctx = Contesto(http, [], {})
            ctx.pagine = ["https://uno.example.it/n", "https://due.example.it/n"]
            novita = await P.raccogli(ctx)
        self.assertEqual(sorted(n.tipo for n in novita), ["dm", "legge_regionale", "legge_regionale"])

    async def test_novita_ue(self):
        from common.specialistica.raccoglitori import RaccoglitoreSaltato, eurlex_novita, registro

        def riga(celex, base, rel="based_on", titolo="Regolamento di esecuzione (UE) 2026/2520 della Commissione, del..."):
            return {"celex": {"value": celex}, "base": {"value": base}, "data": {"value": "2026-11-13"},
                    "titolo": {"value": titolo}, "rel": {"value": f"x#resource_legal_{rel}_resource_legal"}}  # fmt: skip

        def risposta(r: httpx.Request):
            self.assertIn('"32024R0573"^^xsd:string', r.url.params["query"])
            return httpx.Response(200, json={"results": {"bindings": [
                riga("32026R2520", "32024R0573"), riga("32026R2520", "32009L0125", "amends"),
                riga("52026PC0639", "32009L0125")]}})  # fmt: skip

        self.assertIn("eurlex_novita", registro())
        async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
            ctx = Contesto(http, ["32024R0573", "32009L0125", "ecodesign"], {})
            novita = await eurlex_novita.raccogli(ctx)
            with self.assertRaises(RaccoglitoreSaltato):
                await eurlex_novita.raccogli(Contesto(http, ["ecodesign"], {}))
        self.assertEqual([(n.celex, n.estremi, n.tipo) for n in novita],
                         [("32026R2520", "Regolamento di esecuzione (UE) 2026/2520", "regolamento_ue")])  # fmt: skip
        self.assertTrue(Contesto.corrisponde_a(["32009L0125"], novita[0]))
        self.assertFalse(Contesto.corrisponde_a(["32011R0305"], novita[0]))
        self.assertIn("ultimo", ctx.stato)

    async def test_prima_lettura_di_riferimento(self):
        righe = ['<li><a href="/dm">D.M. 22 gennaio 2008, n. 37</a> Impianti</li>']
        pagina = "https://uno.example.it/n"
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200, html=f"<ul>{''.join(righe)}</ul>"))) as http:  # fmt: skip
            stato: dict = {}
            for attese in ([], ["D.M. 1 dicembre 2026, n. 200"]):
                ctx = Contesto(http, [], stato, pagine=[pagina], pagine_solo_novita={pagina})
                self.assertEqual([n.estremi for n in await P.raccogli(ctx)], attese)
                righe.append('<li><a href="/dm2">D.M. 1 dicembre 2026, n. 200</a> Nuovo</li>')

    async def test_robots(self):
        from common.specialistica.robots import Robots, VietatoDaRobots

        testi = {"https://a.example.it/robots.txt": "User-agent: *\nDisallow: /chiusa/\nVisit-time: 0600-0845"}

        async def leggi(u):
            return (200, "text/plain", testi[u]) if u in testi else (404, "text/html", "<html>no</html>")

        r = Robots(leggi)
        mattina, notte = datetime(2026, 12, 22, 7, 0), datetime(2026, 12, 22, 2, 0)
        await r.attendi("https://a.example.it/aperta/x", mattina)
        for url, ora in (("https://a.example.it/chiusa/x", mattina), ("https://a.example.it/aperta/x", notte)):
            with self.assertRaises(VietatoDaRobots):
                await r.attendi(url, ora)
        await r.attendi("https://b.example.it/tutto", notte)

        # l'indicizzatore non scarica la pagina vietata: errore nella fonte, resta il collegamento
        def risposta(q: httpx.Request):
            self.assertEqual(q.url.path, "/robots.txt")
            return httpx.Response(200, text="User-agent: *\nDisallow: /", headers={"Content-Type": "text/plain"})

        with self.assertRaisesRegex(ValueError, "robots"):
            await self._ind(risposta).passaggi(None, _fonte(url="https://c.example.it/x"), Esito("invariata"))


class Scaglioni(unittest.TestCase):
    def test_da_rileggere(self):
        oggi = date(2026, 12, 22)
        ieri = datetime(2026, 12, 21, 3)
        base = {"url": "https://r.example.it/a", "impronta_testo": "z", "ultimo_controllo": ieri}
        fonti = [_fonte(chiave=f"lr-{i}", **base) for i in range(140)]
        # ognuna una volta sola in 7 giorni, più o meno in parti uguali
        turni = [sum(da_rileggere(f, oggi + timedelta(days=g), 7) for f in fonti) for g in range(6)]
        self.assertTrue(all(5 < t < 40 for t in turni), turni)
        self.assertTrue(all(da_rileggere(f, oggi + timedelta(days=6), 7) for f in fonti))
        for diversa in ({"errore": "HTTP 500"}, {"impronta_testo": None}, {"ultimo_controllo": None},
                        {"urn": "urn:nir:stato:legge:1990-08-07;241"}, {"celex": "32008L0098"}):  # fmt: skip
            self.assertTrue(all(da_rileggere(_fonte(chiave=f"k-{i}", **{**base, **diversa}), oggi, 7) for i in range(20)))
        self.assertTrue(all(da_rileggere(f, oggi, 1) for f in fonti))
        self.assertTrue(da_indirizzo(_fonte(url="https://r", urn="urn:nir:stato:decreto:2015-08-03",
                                            dettagli={"normattiva": "non trovato"})))  # fmt: skip


class ElenchiDiTutteLeRegioni(unittest.TestCase):
    """Dal pacchetto 2026.12.7: due argomenti nuovi e gli elenchi delle 21 regioni e province autonome."""

    @classmethod
    def setUpClass(cls):
        from pathlib import Path

        from common.specialistica import formato

        cartella = Path(__file__).resolve().parents[2] / "pacchetto" / "specialistica"
        cls.ps = formato.leggi({f"specialistica/{p.relative_to(cartella).as_posix()}": p.read_text(encoding="utf-8")
                                for p in cartella.rglob("*.yaml")})  # fmt: skip

    def test_copertura(self):
        from common.specialistica.regioni import REGIONI

        self.assertEqual(self.ps.avvisi, [])
        self.assertEqual([a.codice for a in self.ps.argomenti][-2:], ["urbanistica", "fisco"])
        self.assertTrue(all(r.elenchi and r.fonti for r in self.ps.regioni.regioni))
        for codice, nome in REGIONI:
            con = [a for r, a in self.ps.regionali if r == codice]
            self.assertGreaterEqual(len(con), 8, nome)
            self.assertIn("urbanistica", con, nome)
        self.assertIn("dpr-2001-380", {n.chiave for n in self.ps.elenchi["urbanistica"].norme})

    def test_indirizzi(self):
        """Nessun collegamento ai siti le cui condizioni vietano l'estrazione o che servono solo da indice."""
        import re

        vietati = re.compile(r"nextville|reteambiente|rivistarifiuti|certifico\.com|bosettiegatti|biblus|mauromalizia")
        elenchi = [*self.ps.elenchi.values(), *self.ps.regionali.values()]
        voci = [v for e in elenchi for v in (*e.norme, *e.documenti)]
        self.assertGreater(len(voci), 5000)
        self.assertEqual([v.chiave for v in voci if vietati.search(v.url or "")], [])
        self.assertEqual([p for e in elenchi for f in e.fonti_aggiornamento for p in f.pagine if vietati.search(p)], [])
        # le trascrizioni di un sito privato si riconoscono e restano da verificare finché non lo dice una fonte ufficiale
        for v in voci:
            if "tuttoprevenzioneincendi" in (v.url or ""):
                self.assertIn("trascrizione_non_ufficiale", v.etichette, v.chiave)


if __name__ == "__main__":
    unittest.main()
