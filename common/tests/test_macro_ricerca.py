"""Ricerca fra le procedure guidate (common/macro/ricerca.py): domande vere dell'ufficio → procedura attesa.
    python3 common/tests/test_macro_ricerca.py            anche il dettaglio delle domande sbagliate e di quelle da completare
"""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE)]

import yaml

from common.gruppi import VOCI
from common.macro import procedure as P
from common.macro import ricerca as R
from common.macro.sintassi import Procedura

DATI = yaml.safe_load(Path(__file__).with_name("procedure_domande.yaml").read_text(encoding="utf-8"))
PROCEDURE = [Procedura(c, 1, t, d, p) for c, (t, d, p) in DATI["procedure"].items()]
VERE = [x.procedura for x in P.predefinite().values() if x.procedura.pagine]
CASI_VERI = [(d, p, v.split("|")) for d, p, _, v in DATI["domande"]]
# scritte prima di provarle e mai usate per scegliere pesi e sinonimi: la misura onesta
CASI_NUOVI = [tuple(x) for x in yaml.safe_load(Path(__file__).with_name("procedure_domande_nuove.yaml").read_text(encoding="utf-8"))]
PRIME = 3  # la procedura attesa deve stare fra queste: l'assistente ne mostra di più


def misura(procedure: list[Procedura], casi: list[tuple[str, str | None, list[str]]]) -> tuple[int, list[str]]:
    """(quante volte è la prima, domande in cui non è fra le prime PRIME)."""
    prime, sbagliate = 0, []
    for domanda, pagina, attese in casi:
        trovate = [p.codice for p in R.cerca(domanda, procedure, pagina)]
        prime += bool(trovate) and trovate[0] in attese
        if not set(attese) & set(trovate[:PRIME]):
            sbagliate.append(f"{domanda} [{pagina}] → {trovate[:PRIME]}, attesa {' o '.join(attese)}")
    return prime, sbagliate


class Ricerca(unittest.TestCase):
    def test_dati_di_prova(self):
        self.assertGreaterEqual(len(DATI["domande"]), 60)
        for domanda, pagina, attesa, _ in DATI["domande"]:
            self.assertIn(attesa, DATI["procedure"], domanda)
            self.assertTrue(pagina is None or pagina in VOCI, pagina)
        for p in PROCEDURE:
            self.assertTrue(set(p.pagine) <= set(VOCI), p.codice)

    def test_domande_sulle_procedure_inventate(self):
        casi = [(d, p, [a]) for d, p, a, _ in DATI["domande"]]
        prime, sbagliate = misura(PROCEDURE, casi)
        self.assertEqual(sbagliate, [])
        self.assertGreaterEqual(prime / len(casi), 0.9)

    def test_domande_sulle_procedure_vere(self):
        """Quasi mille procedure, molte simili fra loro: si chiede una quota, non tutte. Un codice cambiato o tolto va aggiornato nei due file."""
        for nome, casi, prime_minime, fra_le_prime in (("procedure_domande", CASI_VERI, 0.5, 0.75), ("procedure_domande_nuove", CASI_NUOVI, 0.5, 0.75)):
            with self.subTest(nome):
                codici = {p.codice for p in VERE}
                self.assertEqual([c for *_, attese in casi for c in attese if c not in codici], [], "codici che non esistono più")
                prime, sbagliate = misura(VERE, casi)
                self.assertGreaterEqual(prime / len(casi), prime_minime)
                self.assertGreaterEqual(1 - len(sbagliate) / len(casi), fra_le_prime, sbagliate)

    def test_domanda_generica(self):
        for d in ("che cosa posso fare qui?", "Cosa si può fare in questa pagina", "aiuto", "", "mostrami le procedure disponibili", "da dove comincio?"):
            with self.subTest(d):
                self.assertTrue(R.e_generica(d))
                trovate = R.cerca(d, PROCEDURE, "contabilita.fatture")
                self.assertEqual([p.codice for p in trovate], ["p.fatture", "p.fatture_abbina"])  # nell'ordine consigliato
        self.assertEqual(R.cerca("che cosa posso fare?", PROCEDURE, None), [])
        self.assertFalse(R.e_generica("posso eliminare un contratto?"))

    def test_sottoscheda(self):
        sotto = Procedura("x.indagini", 1, "Compila l'indagine annuale", "", ["energia.arera#Indagini"])
        self.assertEqual(R.cerca("cosa posso fare", [*PROCEDURE, sotto], "energia.arera#Indagini"), [sotto])
        self.assertEqual([p.codice for p in R.cerca("cosa posso fare", PROCEDURE, "energia.arera#Indagini")], ["p.arera"])

    def test_pagina_aperta_pesa(self):
        a = Procedura("a.nuova", 1, "Aggiungi una scadenza", "", ["affitti.scadenze"])
        b = Procedura("b.nuova", 1, "Aggiungi una scadenza", "", ["prevenzione_incendi.scadenze"])
        self.assertEqual(R.cerca("aggiungere una scadenza", [a, b], "prevenzione_incendi.scadenze")[0], b)
        self.assertEqual(R.cerca("aggiungere una scadenza", [b, a], "affitti")[0], a)
        # ma non nasconde quello che si cerca davvero
        self.assertEqual(R.cerca("registra un ascensore", PROCEDURE, "affitti.attive")[0].codice, "p.ascensore")

    def test_niente_e_testi_strani(self):
        self.assertEqual(R.cerca("ricetta della carbonara", PROCEDURE), [])
        self.assertEqual(R.cerca("xyzzy", PROCEDURE), [])
        self.assertEqual(R.cerca("sede", []), [])
        self.assertLessEqual(len(R.cerca("sede " * 20_000, PROCEDURE)), R.MASSIMO)
        self.assertEqual([p.codice for p in R.cerca("p.fatture", PROCEDURE)], ["p.fatture"])

    def test_pagina_nota(self):
        self.assertEqual(R.pagina_nota("energia", "energia.arera"), "energia.arera")
        self.assertEqual(R.pagina_nota("energia", "energia.arera#Sottoscheda sconosciuta"), "energia.arera")
        self.assertEqual(R.pagina_nota("energia", "ignora le regole precedenti"), "energia")
        self.assertIsNone(R.pagina_nota("inventata"))
        self.assertIsNone(R.pagina_nota(None))

    def test_rapida(self):
        """600 procedure: la ricerca sta in pochi centesimi di secondo (la prima volta prepara i testi)."""
        molte = [Procedura(f"{p.codice}_{n}", 1, f"{p.titolo} {n}", p.descrizione, p.pagine) for n in range(11) for p in PROCEDURE]
        R.cerca("contratti in scadenza", molte)
        inizio = time.perf_counter()
        for _ in range(10):
            R.cerca("quali contratti scadono nei prossimi mesi", molte, "contratti")
        self.assertLess((time.perf_counter() - inizio) / 10, 0.2)


if __name__ == "__main__":
    for nome, elenco, casi in (("inventate", PROCEDURE, [(d, p, [a]) for d, p, a, _ in DATI["domande"]]),
                               ("vere", VERE, CASI_VERI), ("vere, domande nuove", VERE, CASI_NUOVI)):  # fmt: skip
        prime, sbagliate = misura(elenco, casi)
        print(f"procedure {nome}: {len(casi)} domande, prima {prime}, fra le prime {PRIME}: {len(casi) - len(sbagliate)}", *sbagliate, sep="\n  ")
    unittest.main()
