"""Sedi in costruzione (common/patrimonio/in_costruzione.py): regole pure e guardia sulle rendicontazioni. Le prove con le righe di
ogni area sono in api/tests/test_sedi_costruzione_api.py.

Se la guardia fallisce perché c'è un'uscita nuova: decidere se le sedi in costruzione ne restano fuori, scriverlo in
RENDICONTAZIONI e nella tabella di progettazione/aura_sedi_costruzione.md, poi aggiungerla qui.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from types import SimpleNamespace as N

from common.patrimonio import in_costruzione as IC
from common.patrimonio import tabelle

RADICE = Path(__file__).resolve().parents[2]
ROTTE = RADICE / "api" / "src" / "routers"
# rotte che sembrano un'uscita (riepiloghi, esportazioni, documenti) nelle aree con i dati delle sedi -> nome in RENDICONTAZIONI,
# oppure il motivo per cui non è una rendicontazione
CERCA = re.compile(r"riepilogo|copertura|esporta|trasparenza|fabbisogno|agevolazioni|/word|registro|/zip|squadre|piani|rendicont|quadro|"
                   r"finanziamenti|spese|formazione|interventi|produzioni|immobili|dichiaraz|comunicaz")  # fmt: skip
CONOSCIUTE = {
    "affitti /quadro": "Affitti – quadro, scadenze, morosità, ISTAT, rendimento, indagini",
    "affitti /immobili": "Affitti – quadro, scadenze, morosità, ISTAT, rendimento, indagini",
    "affitti /trasparenza": "Affitti – canoni per Amministrazione trasparente (art. 30)",
    "energia_arera /riepilogo": "Energia – ARERA, potenza e soglia di esonero",
    "energia_arera /produzioni": "Energia – ARERA, dati annuali di produzione",
    "energia_arera /produzioni/esporta": "Energia – ARERA, dati annuali di produzione",
    "energia_edifici /copertura": "Energia – copertura APE e diagnosi",
    "energia_edifici /interventi": "Energia – risparmi degli interventi",
    "energia_forniture /agevolazioni": "Energia – elenco delle agevolazioni (accise e IVA)",
    "energia_gse /cer/riepilogo": "Energia – CER, riepilogo di POD e potenze",
    "energia_portali /curve/copertura": "lavoro: mesi presenti nell'archivio delle curve",
    "manutenzione /fascicolo/zip": "Manutenzione – scadenze, stato e fascicolo della sede",
    "manutenzione_ambiente /emissioni/riepilogo": "Manutenzione – riepilogo delle emissioni (AUA)",
    "manutenzione_legionella /registro": "Manutenzione – registro degli eventi di legionella",
    "patrimonio /mappa/contorni/riepilogo": "lavoro: esito del giro notturno dei contorni",
    "patrimonio /visure/registro": "lavoro: chi ha chiesto le visure",
    "patrimonio /<>/esporta": "lavoro: la tabella così com'è, con la colonna «In costruzione»",
    "prevenzione_documento /edizioni/<int:id_>/word": "Prev. incendi – documento di strategia (SGSA), segnaposto, tabelle e controlli",
    "prevenzione_sgsa /sgsa/squadre": "Prev. incendi – riepilogo delle squadre",
    "prevenzione_sgsa /sgsa/piani": "Prev. incendi – controllo dei piani di emergenza",
    "prevenzione_sgsa /sgsa/formazione": "Prev. incendi – finanziamenti, spese e formazione",
    "prevenzione_sgsa /programma/finanziamenti": "Prev. incendi – finanziamenti, spese e formazione",
    "prevenzione_sgsa /programma/spese": "Prev. incendi – finanziamenti, spese e formazione",
    "prevenzione_strategia /fabbisogno": "Prev. incendi – fabbisogno e confronto con le stime comunicate",
}


def rotte() -> set[str]:
    uscita = set()
    for f in sorted(ROTTE.glob("*.py")):
        if not re.match(r"energia|affitti|prevenzione|manutenzione|patrimonio|siseps", f.stem):
            continue
        for m in re.finditer(r'^@bp\.get\(f?"([^"]+)"\)', f.read_text(encoding="utf-8"), re.M):
            percorso = re.sub(r"<\{.*?\}:\w+>", "<>", m[1])
            if CERCA.search(percorso):
                uscita.add(f"{f.stem} {percorso}")
    return uscita


class Rendicontazioni(unittest.TestCase):
    def test_uscite_conosciute(self):
        self.assertEqual(rotte(), set(CONOSCIUTE), "uscita nuova o tolta: vedi l'inizio di questo file")
        nomi = {r.nome for r in IC.RENDICONTAZIONI}
        self.assertEqual({v for v in CONOSCIUTE.values() if not v.startswith("lavoro: ")} - nomi, set())
        self.assertEqual(len(nomi), len(IC.RENDICONTAZIONI))

    def test_chi_esclude_usa_la_regola_unica(self):
        for r in IC.RENDICONTAZIONI:
            self.assertIn(r.decisione, (IC.ESCLUSA, IC.INCLUSA, IC.NON_PERTINENTE), r.nome)
            modulo, _, funzione = r.funzione.partition(":")
            if modulo == "frontend":
                continue
            base = RADICE.joinpath(*modulo.split("."))
            file = base.with_suffix(".py") if base.with_suffix(".py").exists() else base / "__init__.py"
            self.assertTrue(file.exists(), r.funzione)
            if not funzione:
                continue
            codice = file.read_text(encoding="utf-8")
            nodo = next((n for n in ast.walk(ast.parse(codice)) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == funzione), None)
            self.assertIsNotNone(nodo, r.funzione)
            usa = re.search(r"\bes\.(tiene|filtra)\(|_senza_cantieri\(|condizione\(|rendicontabile\(|in_costruzione\.tiene\(", ast.get_source_segment(codice, nodo))
            self.assertEqual(bool(usa), r.decisione == IC.ESCLUSA, r.funzione)

    def test_tabella_nel_documento(self):
        testo = (RADICE / "progettazione" / "aura_sedi_costruzione.md").read_text(encoding="utf-8")
        for r in IC.RENDICONTAZIONI:
            riga = next((x for x in testo.splitlines() if x.startswith(f"| {r.nome} |")), "")
            self.assertIn(f"| {r.decisione} |", riga, r.nome)


class Regole(unittest.TestCase):
    def test_segno(self):
        self.assertTrue(IC.segnata({"in_costruzione": 1}))
        self.assertTrue(IC.segnata(N(in_costruzione=True)))
        for s in (N(), N(in_costruzione=None), {}, None):
            self.assertTrue(IC.rendicontabile(s))
        self.assertEqual(tabelle.etichetta("sedi", N(codice="4AAA", denominazione="Nuova", in_costruzione=True)), "4AAA – Nuova (in costruzione)")

    def test_non_insieme_a_dismessa(self):
        with self.assertRaises(IC.RegolaViolata):
            IC.controlla({"in_costruzione": True, "dismessa": True})
        with self.assertRaises(IC.RegolaViolata):
            IC.controlla({"in_costruzione": True}, N(dismessa=True))
        with self.assertRaises(IC.RegolaViolata):
            IC.controlla({"dismessa": True}, N(in_costruzione=True, dismessa=False))
        self.assertEqual(IC.controlla({"in_costruzione": None}), {"in_costruzione": False})
        IC.controlla({"in_costruzione": False, "dismessa": True}, N(in_costruzione=True, dismessa=False))
        IC.controlla({"denominazione": "x"}, N(in_costruzione=True, dismessa=False))

    def test_esclusioni(self):
        es = IC.Esclusioni({1: {"id": 1, "codice": "4BBB"}, 2: {"id": 2, "codice": "4AAA"}, 3: {"id": 3, "codice": "4CCC"}})
        self.assertEqual(es.come_dict()["testo"], "")
        self.assertEqual([r.sede_id for r in es.filtra([N(sede_id=1), N(sede_id=9), N(sede_id=None), N(sede_id=2)])], [9, None])
        d = es.come_dict()  # solo quelle tolte davvero, in ordine di codice
        self.assertEqual((d["numero"], d["testo"]), (2, "2 sedi in costruzione escluse: 4AAA, 4BBB"))


if __name__ == "__main__":
    unittest.main()
