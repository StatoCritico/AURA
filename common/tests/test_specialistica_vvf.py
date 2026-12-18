"""Assistente specialistico, prevenzione incendi: elenco `antincendio` del pacchetto (Codice, tutte le
RTV V.1-V.15 con il loro decreto, raccoglitore vvf_prevenzione nelle fonti da sorvegliare) e
raccoglitore `vvf_prevenzione` (pagine della prevenzione incendi di vigilfuoco.it) con httpx finto.
Dati finti, senza rete.
    python -m pytest common/tests/test_specialistica_vvf.py
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import httpx

from common import rete
from common.specialistica import formato
from common.specialistica import raccoglitori as R
from common.specialistica.raccoglitori import vvf_prevenzione as V

PACCHETTO = Path(__file__).resolve().parents[2] / "pacchetto"
NORME = f"{V.SITO}{V.SEZIONE}/norme-di-prevenzione-incendi"
CODICE = f"{V.SITO}{V.SEZIONE}/testi-coordinati-di-prevenzione/codice-prevenzione-incendi"

PAGINA_NORME = """
<html><body>
<header><a href="/sites/default/files/2026-01/logo.pdf">Logo</a></header>
<nav><a href="/servizi-le-aziende-e-i-professionisti/prevenzione-incendi/norme-di-prevenzione-incendi/menu">Menu</a></nav>
<main><ul>
  <li><span>DM 22/11/2022 - Norme tecniche di prevenzione incendi per attività di intrattenimento e di spettacolo
      a carattere pubblico</span> <span>Data 02/12/2022</span> <span>Norma</span>
      <a href="/sites/default/files/rules-docs/DM_22_11_2022.pdf">Scarica</a></li>
  <li><span>DM 1 set 2021 - Ulteriori indicazioni</span> <span>Data 13/03/2023</span> <span>Circolare</span>
      <a href="/sites/default/files/rules-docs/2023-03-13_Circ_DCPREV_3747.pdf">Scarica</a></li>
  {nuove}
</ul>
<a href="?page=1">Pagina successiva</a>
<a href="https://www.example.it/altro.pdf">Altro sito</a>
</main>
<footer><a href="/sites/default/files/privacy.pdf">Privacy</a></footer>
</body></html>
"""

NUOVE = """
  <li><span>Decreto 22 settembre 2026 - Modifiche al decreto 1° settembre 2021 (controlli e manutenzione)</span>
      <span>Data 24/09/2026</span> <span>Norma</span>
      <a href="/sites/default/files/2026-09/DM_22_09_2026.pdf">Scarica</a></li>
  <li><span>Nota DCPREV n. 20188 del 24/09/2026 - Chiarimenti sui tecnici manutentori</span> <span>Circolare</span>
      <a href="/servizi-le-aziende-e-i-professionisti/prevenzione-incendi/norme-di-prevenzione-incendi/nota-20188">
      Nota 20188</a></li>
  <li><span>Testo coordinato DDMM 01-02-03/09/2021 (Aggiornato 09/2026)</span>
      <a href="/sites/default/files/2026-10/COORD_DDMM_01-02-03_09_2021.pdf">COORD_DDMM_01-02-03_09_2021.pdf</a></li>
  <li><span>Bando di concorso per vigili del fuoco</span>
      <a href="/sites/default/files/2026-10/bando_concorso.pdf">Bando</a></li>
"""


def _ctx(http, parole=None, stato=None, url_noti=None, pagine=None):
    return R.Contesto(http, parole if parole is not None else ["prevenzione incendi", "decreto", "manutentori",
                                                               "testo coordinato"],
                      stato if stato is not None else {}, url_noti or set(), None, pagine=pagine or [])  # fmt: skip


def _file_pacchetto() -> dict[str, str]:
    cartella = PACCHETTO / "specialistica"
    return {f"specialistica/{p.relative_to(cartella).as_posix()}": p.read_text(encoding="utf-8")
            for p in cartella.rglob("*.yaml")}  # fmt: skip


class Elenco(unittest.TestCase):
    """L'elenco del pacchetto: valido, senza avvisi, con il Codice e tutte le RTV."""

    @classmethod
    def setUpClass(cls):
        cls.ps = formato.leggi(_file_pacchetto())
        cls.elenco = cls.ps.elenchi["antincendio"]
        cls.norme = {n.chiave: n for n in cls.elenco.norme}

    def test_valido_senza_avvisi(self):
        self.assertEqual(self.ps.avvisi, [])
        argomento = next(a for a in self.ps.argomenti if a.codice == "antincendio")
        self.assertEqual(argomento.nome, "Prevenzione incendi")
        self.assertEqual(self.elenco.versione, "2026.12.3")

    def test_codice_e_rtv(self):
        codice = self.norme["dm-2015-08-03"]
        self.assertEqual((codice.stato, codice.fonte), ("vigente", "vvf"))
        self.assertTrue(codice.url.startswith("https://www.vigilfuoco.it/"))
        rtv = {}
        for n in self.elenco.norme:
            for e in n.etichette:
                if e.startswith("rtv_v") and n.stato == "vigente":
                    rtv.setdefault(e, []).append(n.chiave)
        attese = {f"rtv_v{i}" for i in range(1, 16)}
        self.assertEqual(set(rtv) & attese, attese, f"RTV mancanti: {sorted(attese - set(rtv))}")
        self.assertIn("dm-2022-11-22-spettacolo", rtv["rtv_v15"])
        self.assertIn("dm-2021-03-29-sanitarie", rtv["rtv_v11"])
        # le norme superate rimandano a una voce dell'elenco
        for n in self.elenco.norme:
            if n.stato == "abrogato" and n.sostituito_da and n.sostituito_da.startswith(("dm-", "dpr-")):
                self.assertIn(n.sostituito_da, self.norme, n.chiave)
        for chiave in ("dm-1986-02-01", "dm-2002-11-22", "dm-1996-04-12"):
            self.assertEqual(self.norme[chiave].stato, "abrogato", chiave)

    def test_sorveglianza(self):
        sorv = [f for f in self.elenco.fonti_aggiornamento if f.raccoglitore == "vvf_prevenzione"]
        self.assertEqual(len(sorv), 1)
        self.assertTrue(sorv[0].parole_chiave)
        self.assertTrue(all(V.di_vigilfuoco(p) for p in sorv[0].pagine))


class Pagina(unittest.TestCase):
    def test_collegamenti(self):
        voci = V.collegamenti(PAGINA_NORME.replace("{nuove}", NUOVE), NORME + "?page=0")
        url = [u for u, _, _ in voci]
        self.assertIn("https://www.vigilfuoco.it/sites/default/files/rules-docs/DM_22_11_2022.pdf", url)
        self.assertIn(f"{NORME}/nota-20188", url)
        self.assertNotIn(f"{NORME}/menu", url)  # menu escluso
        self.assertFalse(any("logo" in u or "privacy" in u or "example.it" in u or "page=" in u for u in url))
        voce = dict((u, v) for u, _, v in voci)["https://www.vigilfuoco.it/sites/default/files/rules-docs/DM_22_11_2022.pdf"]
        self.assertIn("intrattenimento", voce)

    def test_classifica_ed_estremi(self):
        self.assertEqual(V.classifica("DM 22/11/2022 - Norme tecniche ... Norma"), ("norma", "dm"))
        self.assertEqual(V.classifica("DM 1 set 2021 - Ulteriori indicazioni Circolare"), ("documento", "circolare_vvf"))
        self.assertEqual(V.classifica("Testo coordinato DDMM 01-02-03/09/2021"), ("documento", "prassi"))
        self.assertEqual(V.classifica("D.P.R. 1 agosto 2011, n. 151"), ("norma", "dpr"))
        self.assertEqual(V.estremi_decreto("DM 22/11/2022 - Norme tecniche"), "D.M. Interno 22 novembre 2022")
        self.assertEqual(V.estremi_decreto("Decreto 31 marzo 2026 - Scuole"), "D.M. Interno 31 marzo 2026")
        self.assertEqual(V.estremi_decreto("D.P.R. 1 agosto 2011, n. 151"), "D.P.R. 1 agosto 2011, n. 151")
        self.assertIsNone(V.estremi_decreto("Decreto senza data"))


class Raccogli(unittest.IsolatedAsyncioTestCase):
    async def test_raccogli(self):
        html = {"norme": PAGINA_NORME.replace("{nuove}", ""), "codice": "<main><p>Codice</p></main>"}
        rotta = {"guasta": False}

        def risposta(r: httpx.Request):
            if r.url.path.endswith("/codice-prevenzione-incendi"):
                if rotta["guasta"]:
                    return httpx.Response(503, text="non disponibile")
                return httpx.Response(200, text=html["codice"], headers={"Content-Type": "text/html"})
            return httpx.Response(200, text=html["norme"], headers={"Content-Type": "text/html; charset=utf-8"})

        stato: dict = {}
        with mock.patch.object(rete, "verifica_url", lambda u: u):
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                # prima lettura: solo riferimento
                novita = await V.raccogli(_ctx(http, stato=stato, pagine=[NORME, CODICE]))
                self.assertEqual(novita, [])
                self.assertEqual(len(stato["pagine"][NORME]), 2)
                # secondo giro: le voci nuove con le parole chiave sono novità; una pagina guasta si registra
                html["norme"] = PAGINA_NORME.replace("{nuove}", NUOVE)
                rotta["guasta"] = True
                novita = await V.raccogli(_ctx(http, stato=stato, pagine=[NORME, CODICE]))
                self.assertIn("HTTP 503", stato["ultimi_errori"][0])
                per_url = {n.url.rsplit("/", 1)[1]: n for n in novita}
                self.assertEqual(set(per_url), {"DM_22_09_2026.pdf", "nota-20188", "COORD_DDMM_01-02-03_09_2021.pdf"})
                dm = per_url["DM_22_09_2026.pdf"]
                self.assertEqual((dm.categoria, dm.tipo, dm.estremi, dm.fonte, dm.raccoglitore),
                                 ("norma", "dm", "D.M. Interno 22 settembre 2026", "vvf", "vvf_prevenzione"))  # fmt: skip
                self.assertEqual(dm.data, "2026-09-22")
                self.assertEqual((per_url["nota-20188"].categoria, per_url["nota-20188"].tipo),
                                 ("documento", "circolare_vvf"))  # fmt: skip
                self.assertEqual(per_url["COORD_DDMM_01-02-03_09_2021.pdf"].tipo, "prassi")
                self.assertTrue(all(n.chiave.startswith("nott-vvf-prevenzione-") for n in novita))
                # terzo giro: niente di nuovo; i già noti (url_noti) non tornano
                rotta["guasta"] = False
                self.assertEqual(await V.raccogli(_ctx(http, stato=stato, pagine=[NORME, CODICE])), [])
                self.assertNotIn("ultimi_errori", stato)

    async def test_nessuna_pagina(self):
        def risposta(r: httpx.Request):
            raise httpx.ConnectError("connessione rifiutata", request=r)

        with mock.patch.object(rete, "verifica_url", lambda u: u):
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as http:
                with self.assertRaises(ValueError):
                    await V.raccogli(_ctx(http, pagine=[NORME]))

    def test_registrato(self):
        self.assertIs(R.registro()["vvf_prevenzione"], V.raccogli)
        self.assertIn("vvf_prevenzione", formato.RACCOGLITORI)
        self.assertEqual(V.pagine(_ctx(None)), list(V.PAGINE))


if __name__ == "__main__":
    unittest.main()
