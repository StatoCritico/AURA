"""Assistente specialistico, argomento «Sanità» (decisione dell'utente del 19/12/2026): elenco nazionale
`sanita` e regionale dell'Emilia-Romagna (autorizzazione e accreditamento) del pacchetto, cartella
dell'archivio NORMATIVA e lettura delle pagine regionali con il raccoglitore `portali`. Dati del
pacchetto e pagine finte, senza rete.
    python -m pytest common/tests/test_specialistica_sanita.py
"""

from __future__ import annotations

import unittest
from pathlib import Path

from common.specialistica import archivio, formato
from common.specialistica import modelli as M
from common.specialistica.raccoglitori import portali as P

PACCHETTO = Path(__file__).resolve().parents[2] / "pacchetto"
ASSR = "https://assr.regione.emilia-romagna.it/leggi-atti-bandi/normativa/autorizzazione-accreditamento"

# estratto della pagina «Normativa regionale» dell'Agenzia sanitaria e sociale regionale (19/12/2026)
PAGINA_ASSR = """
<html><body><nav><a href="/">Home</a></nav><main><div id="content">
<p><a href="https://demetra.regione.emilia-romagna.it/al/articolo?urn=er:assemblealegislativa:legge:2019;22">Legge
regionale n. 22 del 6 novembre 2019</a> Nuove norme in materia di autorizzazione ed accreditamento delle strutture sanitarie</p>
<ul>
<li><a href="https://servizissiir.regione.emilia-romagna.it/deliberegiunta/servlet/AdapterHTTP?action_name=ACTIONRICERCADELIBERE&amp;operation=leggi&amp;cod_protocollo=GPG/2024/284&amp;ENTE=1">Delibera
di Giunta regionale n. 1314/2024</a> Attuazione del D.M. del Ministro della Salute 19 dicembre 2022. Approvazione requisiti
generali di accreditamento delle strutture sanitarie pubbliche e private.</li>
<li><a href="https://servizissiir.regione.emilia-romagna.it/deliberegiunta/servlet/AdapterHTTP?action_name=ACTIONRICERCADELIBERE&amp;operation=leggi&amp;cod_protocollo=GPG/2021/2150&amp;ENTE=1">Delibera
di Giunta regionale n. 886/2022</a> Nuove disposizioni operative in materia di accreditamento</li>
</ul></div></main><footer><a href="/privacy">Privacy</a></footer></body></html>
"""


def _file_pacchetto() -> dict[str, str]:
    cartella = PACCHETTO / "specialistica"
    return {f"specialistica/{p.relative_to(cartella).as_posix()}": p.read_text(encoding="utf-8")
            for p in cartella.rglob("*.yaml")}  # fmt: skip


class Elenchi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps = formato.leggi(_file_pacchetto())
        cls.nazionale = {n.chiave: n for n in cls.ps.elenchi["sanita"].norme}
        cls.regionale = {n.chiave: n for n in cls.ps.regionali[("emilia_romagna", "sanita")].norme}

    def test_argomento(self):
        self.assertEqual(self.ps.avvisi, [])
        a = self.ps.argomento("sanita")
        self.assertEqual((a.nome, a.ordine), ("Sanità", 80))
        self.assertEqual(self.ps.elenchi["sanita"].versione, self.ps.versione)

    def test_norme_nazionali(self):
        for chiave in ("dlgs-1992-502", "dpr-1997-01-14", "dm-2015-04-02-70", "dm-2022-05-23-77", "dm-2022-12-19",
                       "dm-2002-09-18", "dm-2015-03-19", "dm-2021-03-29-sanitarie", "dlgs-2020-101", "l-1988-67"):
            self.assertIn(chiave, self.nazionale)
        # stessa voce degli altri argomenti (duplicazioni ammesse, stessa chiave)
        self.assertIn("dm-2002-09-18", {n.chiave for n in self.ps.elenchi["antincendio"].norme})
        self.assertEqual(self.nazionale["dlgs-1997-46"].stato, "abrogato")
        # le norme tecniche sono solo riferimento
        self.assertTrue(all(n.urn is None and n.url is None for n in self.nazionale.values() if n.tipo == "norma_tecnica"))

    def test_autorizzazione_e_accreditamento_er(self):
        r = self.regionale
        self.assertEqual(r["lr-er-2019-22"].stato, "vigente")
        self.assertEqual(r["lr-er-1998-34"].stato, "abrogato")
        for chiave in ("dgr-er-2004-327", "dgr-er-2023-1919", "dgr-er-2024-1314", "dgr-er-2025-691", "dgr-er-2022-886",
                       "dgr-er-2009-514", "dgr-er-2000-564", "det-er-2020-10165"):
            self.assertIn(chiave, r)
        self.assertEqual(r["dgr-er-2017-1943"].stato, "abrogato")
        self.assertEqual(r["dgr-er-2017-1943"].sostituito_da, "dgr-er-2024-1314")
        specifici = [n for n in r.values() if "requisiti_specifici" in n.etichette]
        self.assertGreaterEqual(len(specifici), 20)
        # le pagine del portale sono sorvegliate dal raccoglitore portali
        pagine = [p for f in self.ps.regionali[("emilia_romagna", "sanita")].fonti_aggiornamento
                  if f.raccoglitore == "portali" for p in f.pagine]
        self.assertIn(f"{ASSR}/normativa-regionale", pagine)

    def test_cartella_archivio(self):
        self.assertEqual(archivio.cartella_argomento(M.SpecArgomento(codice="sanita", nome="Sanità", ordine=80)),
                         "08_Sanità")


class Portale(unittest.TestCase):
    def test_pagina_assr(self):
        pagina = f"{ASSR}/normativa-regionale"
        novita = P.novita_da(P.voci_html(PAGINA_ASSR, pagina), pagina, set())
        trovati = {(n.tipo, n.estremi) for _, n in novita}
        self.assertIn(("legge_regionale", "L.R. 6 novembre 2019, n. 22"), trovati)
        self.assertIn(("dgr", "D.G.R. n. 1314/2024"), trovati)
        self.assertIn(("dgr", "D.G.R. n. 886/2022"), trovati)
        self.assertFalse(any("privacy" in (n.url or "") for _, n in novita))


if __name__ == "__main__":
    unittest.main()
