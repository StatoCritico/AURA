"""Energia, area edifici e produzione (23/12/2026): soglie e situazione di APE e diagnosi, importatori dei fogli
dell'ufficio (dati inventati), stato iniziale degli impianti, colonne dei modelli uguali a quelle delle migrazioni."""

from __future__ import annotations

import re
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from common.energia import edifici as E
from common.energia import produzione as P
from common.patrimonio import tabelle as T

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql"
OGGI = date(2026, 12, 23)


def ape(scadenza=None, stato="Valido", redazione=None):
    return SimpleNamespace(data_scadenza=scadenza, data_redazione=redazione, stato=stato)


class Copertura(unittest.TestCase):
    def test_soglie(self):
        self.assertEqual([E.obbligo(x, E.SOGLIA_APE_MQ) for x in (249.99, 250, Decimal("250.00"), None, 0)],
                         ["no", "si", "si", "da_verificare", "da_verificare"])  # fmt: skip
        self.assertEqual([E.obbligo(x, E.SOGLIA_DIAGNOSI_MQ) for x in (499.99, 500)], ["no", "si"])

    def test_stato_ape(self):
        casi = ((ape(date(2030, 1, 1)), "valido"), (ape(date(2027, 12, 23)), "in_scadenza"), (ape(date(2027, 12, 24)), "valido"),
                (ape(date(2026, 12, 23)), "in_scadenza"), (ape(date(2026, 12, 22)), "scaduto"), (ape(), "senza_data"),
                (ape(date(2030, 1, 1), "Da aggiornare"), "da_aggiornare"), (ape(date(2020, 1, 1), "Da aggiornare"), "scaduto"),
                (ape(date(2035, 1, 1), "Redazione"), "redazione"), (ape(date(2035, 1, 1), "Annullato"), None))  # fmt: skip
        for a, atteso in casi:
            self.assertEqual(E.stato_ape(a, OGGI), atteso, a)

    def test_esito(self):
        nuovo, vecchio = ape(date(2033, 1, 1)), ape(date(2024, 1, 1))
        e = E.esito("ape", 1000, [vecchio, nuovo], OGGI)
        self.assertEqual((e["obbligo"], e["stato"], e["numero"], e["altri_da_aggiornare"]), ("si", "valido", 2, 1))
        self.assertEqual(e["data_scadenza"], date(2033, 1, 1))
        self.assertEqual(E.esito("ape", 1000, [ape(date(2033, 1, 1), "Annullato")], OGGI)["stato"], "mancante")
        self.assertEqual(E.esito("ape", 100, [], OGGI)["stato"], "non_dovuto")
        self.assertEqual(E.esito("ape", None, [], OGGI)["stato"], "da_verificare")
        d = E.esito("diagnosi", 500, [SimpleNamespace(data_redazione=None), SimpleNamespace(data_redazione=date(2023, 1, 1))])
        self.assertEqual((d["stato"], d["numero"], d["data_redazione"], d["data_scadenza"]), ("presente", 2, date(2023, 1, 1), None))
        self.assertEqual(E.esito("diagnosi", 500, [SimpleNamespace(data_redazione=date(2010, 1, 1))], OGGI)["stato"], "oltre_10_anni")

    def test_superficie(self):
        def sede(i, lorda):
            return SimpleNamespace(superficie_interna_mq=i, superficie_lorda_mq=lorda)

        self.assertEqual([E.superficie_di(sede(*x)) for x in ((300, 900), (None, 900), (0, 900), (None, None))],
                         [(300.0, "interna"), (900.0, "lorda"), (900.0, "lorda"), (None, None)])  # fmt: skip

    def test_anni(self):
        self.assertEqual(E.aggiungi_anni(date(2024, 2, 29), 10), date(2034, 2, 28))


FOGLIO_APE = {
    "APE": [["COD", "Sede", "Data redazione", "Data scadenza", "Stato", "Codice_SACE", "Professionista"],
            ["1ABC", " Sede  A", datetime(2020, 1, 2), datetime(2030, 1, 2), "Valido", "00001-000001-2020", "ING. PROVA"],
            ["1ABC", None, datetime(2021, 1, 2), None, "redazione", None, None],
            [None, None, None, None, None, None, None]],
    "DE": [["COD", "Sede", "Data redazione", "Professionista", "RT"],
           ["1ABC", "Sede A", "30/08/20219", "ING. PROVA", "SI"],
           ["2DEF", "Sede B", "05/04/2023", "ING. PROVA", "no"]],
}  # fmt: skip


class Padiglioni(unittest.TestCase):
    def test_situazioni(self):
        def pad(i, **k):
            return SimpleNamespace(**{"id": i, "codice": f"1ABC00{i}", "energia_autonoma": None, "superficie_interna_mq": None,
                                      "superficie_lorda_mq": None, **k})  # fmt: skip

        def doc(p=None):
            return SimpleNamespace(padiglione_id=p, data_redazione=date(2025, 1, 1), stato="Vigente", data_revisione=None)

        sede = SimpleNamespace(superficie_interna_mq=5000, superficie_lorda_mq=None)
        csm, altro = pad(1, energia_autonoma=True, superficie_interna_mq=700), pad(2)

        def stati(righe, padiglioni):
            return [(p.id if p else None, e["stato"]) for p, _, _, e in E.situazioni("diagnosi", sede, righe, padiglioni, OGGI)]

        # la diagnosi del padiglione non vale per la sede, e viceversa
        self.assertEqual(stati([doc(1)], [csm, altro]), [(None, "mancante"), (1, "presente")])
        self.assertEqual(stati([doc()], [csm, altro]), [(None, "presente"), (1, "mancante")])
        # senza la spunta basta un documento proprio; la superficie non indicata non diventa un'ipotesi
        self.assertEqual(stati([doc(), doc(2)], [altro]), [(None, "presente"), (2, "presente")])
        self.assertEqual(stati([doc()], [altro]), [(None, "presente")])
        self.assertEqual(stati([], [pad(3, energia_autonoma=True)]), [(None, "per_padiglioni"), (3, "da_verificare")])


class ImportatoriEdifici(unittest.TestCase):
    def test_ape_e_diagnosi_dallo_stesso_file(self):
        per = {x.codice: x for x in E.IMPORTATORI}
        self.assertTrue(per["ape"].riconosce(FOGLIO_APE) and per["diagnosi"].riconosce(FOGLIO_APE))
        self.assertFalse(per["clienti_nascosti"].riconosce(FOGLIO_APE))
        a, b = per["ape"].leggi(FOGLIO_APE)
        self.assertEqual((a.valori["sede_codice"], a.valori["descrizione"], a.valori["data_redazione"], a.chiave, a.origine),
                         ("1ABC", "Sede A", date(2020, 1, 2), ("codice_sace",), "APE riga 2"))  # fmt: skip
        self.assertEqual(b.chiave, ("sede_id", "descrizione", "data_redazione"))
        d, e = per["diagnosi"].leggi(FOGLIO_APE)
        self.assertIsNone(d.valori["data_redazione"])  # data illeggibile: non si inventa
        self.assertIn("illeggibile", d.avvisi[0])
        self.assertIn("«30/08/20219»", d.avvisi[0])  # il testo del file, per ritrovarla
        self.assertEqual((e.valori["data_redazione"], e.avvisi), (date(2023, 4, 5), []))

    def test_clienti_nascosti(self):
        intest = ["COD", "OK", "Uso", "Destinatario", "Comune", "Indirizzo", "Fornitore", "Pot\nkW", "Data\nAllacciam", "lettura\nkWh",
                  "POD", "codice contat", "Data\nVoltura", "Foglio", "Partic", "Sub", "Cat", "Classe", "Rendita", "In corso / da fare",
                  "Stima\ncosti", "Riferim", "Note"]  # fmt: skip
        righe = [["Sede"] + [None] * 22, intest,
                 ["1ABC", "x", "Bar", "", "Comune", "Via Prova, 1", "Fornitore", 15.0, datetime(2018, 2, 27), 100.5, "it001e00000001",
                  "123 456", "ok", 34.0, 622.0, 5.0, "C01", 4.0, 1354.41, "nessuna", "", "", ""],
                 ["1ABC", "", "Bar", "", "Comune", "", "", "non necessario", "", "", "POD dedicato", "", datetime(2020, 1, 1), "", "",
                  "", "A/10", "", "", "lavori", 1000.0, "Rossi", "nota"],
                 ["XX", "x", "CUP", "", "Altro", "", "", 15.0] + [""] * 15]  # fmt: skip
        a, b, c = E.IMPORTATORI[2].leggi({"adeguam": righe, "altro": [["x"]]})
        self.assertEqual((a.valori["pod"], a.valori["pod_note"], a.valori["categoria"], a.valori["foglio"], a.valori["potenza_kw"]),
                         ("IT001E00000001", None, "C/1", "34", 15.0))  # fmt: skip
        self.assertEqual((a.valori["data_voltura"], a.valori["voltura_stato"], a.valori["separato"]), (None, "ok", "x"))
        self.assertEqual((b.valori["pod"], b.valori["pod_note"], b.valori["potenza_kw"], b.valori["data_voltura"]),
                         (None, "POD dedicato; separazione: non necessario", None, date(2020, 1, 1)))  # fmt: skip
        self.assertEqual(b.valori["uso"], "Bar (2)")  # non si sovrappone alla prima riga
        self.assertNotIn("separato", b.valori)
        self.assertNotIn("sede_codice", c.valori)
        self.assertEqual(c.valori["riferimento_sede"], "XX")


RIEPILOGO = {"FV": [
    ["IMPIANTI FOTOVOLTAICI", None, None, None, None, 1800, None],
    ["Edificio", "ubicazione", "Pot\n(kWp)", "Tipologia", "anno costruzione", "valore", "Note"],
    ["OSPEDALE DI PROVA", "VIA PROVA 1", 34, "Tetto piano", datetime(2023, 6, 19), 61200, None],
    ["SEDE B", "VIA B", "38,44", "Tetto a falda - lamiera", datetime(2020, 11, 5), 100, "non di proprietà dell'Azienda"],
    ["SEDE C", "VIA C", 218, "Pensilina", 2019, 100, None],
    ["SEDE D", "VIA D", 16, "Facciata", datetime(2024, 9, 30), 100, "in corso di completamento"],
    [None, None, None, None, "TOTALE", 3612492, None],
    ["IMPIANTI COGENERAZIONE", None, None, None, None, None, None],
    ["Edificio", "ubicazione", "Pot\n(kWp)", "Tipologia", "anno costruzione", "valore", None],
    [None, None, None, None, None, 2500, None],
    ["OSPEDALE DI PROVA", "VIA PROVA 1", 1127, "CENTRALE TERMICA", datetime(2012, 10, 6), 1690500, None],
    ["SEDE B", "VIA B", 50, "CENTRALE TERMICA", datetime(2024, 9, 30), 125000, "in corso di completamento"],
], "CAR": []}


class ImportatoriImpianti(unittest.TestCase):
    def test_riepilogo_a_due_blocchi(self):
        x = P.IMPORTATORI[0]
        self.assertTrue(x.riconosce(RIEPILOGO))
        righe = x.leggi(RIEPILOGO)
        self.assertEqual([r.valori["tipo"] for r in righe], ["Fotovoltaico"] * 4 + ["Cogenerazione"] * 2)
        a, b, c, d, e, f = (r.valori for r in righe)
        self.assertEqual((a["fv_tipologia"], a["copertura"], a["data_esercizio"], a["sede_codice"]),
                         ("tetto", "piano", date(2023, 6, 19), "OSPEDALE DI PROVA"))  # fmt: skip
        self.assertEqual((b["copertura"], b["proprieta"], b["potenza_kw"]), ("falda - lamiera", "Terzi", 38.44))
        self.assertEqual((c["fv_tipologia"], c.get("data_esercizio")), ("pensilina", None))  # solo l'anno: niente data inventata
        self.assertIsNone(d["fv_tipologia"])
        self.assertEqual(len(righe[3].avvisi), 2)
        self.assertEqual(e["ubicazione"], "CENTRALE TERMICA – VIA PROVA 1")
        # le note del secondo blocco non hanno intestazione: «in corso» si legge lo stesso
        self.assertEqual((f["note"], f.get("data_esercizio")), ("in corso di completamento", date(2024, 9, 30)))
        self.assertEqual([P.stato_iniziale(v.get("data_esercizio"), v["note"]) for v in (a, c, d, e, f)],
                         ["esercizio", "progetto", "esercizio", "esercizio", "esercizio"])  # fmt: skip

    def test_progetti(self):
        righe = [["N", "TIPO", "CUP", "RUP", " Intervento", "luogo", "Ambito", "Potenza kWp", "POD", "Officina ADM"],
                 [1, "CDC", "A00B00000000001", "ing. Prova", "Casa  \nnuova ", "LUOGO", "XX", 55.2, "IT001E00000001", "esistente"],
                 [2, "AZ", None, "ing. Prova", "II lotto - Cogenerazione", "ALTRO", "XX", 990, "IT001E00000001", "nuova"],
                 [3, "AZ", None, None, "Impianto a celle a combustibile", None, None, 100, "da chiedere", None]]  # fmt: skip
        x = P.IMPORTATORI[1]
        self.assertTrue(x.riconosce({"F": righe}))
        self.assertFalse(x.riconosce(RIEPILOGO))
        a, b, c = x.leggi({"F": righe})
        self.assertEqual((a.valori["denominazione"], a.valori["tipo"], a.valori["ubicazione"]), ("Casa nuova", "Fotovoltaico", "LUOGO (XX)"))
        self.assertEqual([b.valori["tipo"], c.valori["tipo"], c.valori["pod"]], ["Cogenerazione", "Fuel cell", None])
        self.assertTrue(all(any("luoghi diversi" in y for y in r.avvisi) for r in (a, b)))
        # lo stato non è nel file: non si scrive, così un impianto andato avanti non torna indietro
        self.assertFalse(any("stato" in r.valori for r in (a, b, c)))

    def test_senza_officina(self):
        def i(**k):
            return SimpleNamespace(**{"tipo": "Fotovoltaico", "stato": "esercizio", "officina_id": None, "potenza_kw": Decimal(21), **k})

        self.assertTrue(P.senza_officina(i()))
        self.assertTrue(P.senza_officina(i(tipo="Cogenerazione", potenza_kw=None)))
        for k in ({"potenza_kw": Decimal(20)}, {"stato": "lavori"}, {"officina_id": 1}, {"tipo": "Solare termico"}):
            self.assertFalse(P.senza_officina(i(**k)), k)


class Tabelle(unittest.TestCase):
    def test_colonne_delle_migrazioni(self):
        for file, tabelle in (("0141_energia_edifici.sql", E.TABELLE), ("0142_energia_produzione.sql", P.TABELLE)):
            sql = (SQL / file).read_text()
            for nome, t in tabelle.items():
                corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {nome} \((.*?)\n\) ENGINE", sql, re.DOTALL)[1]
                colonne = {m[1]: m[2] for m in re.finditer(r"^  ([a-z_]+) ([A-Z]+(?:\([\d,]+\))?)", corpo, re.MULTILINE)}
                self.assertEqual(set(colonne), {c.name for c in t.modello.__table__.columns}, nome)
                for c in t.modello.__table__.columns:  # lunghezze dei testi uguali: niente troncamenti
                    lung = getattr(c.type, "length", None)
                    if lung and c.name not in ("uuid", "origine", "creato_da", "modificato_da"):
                        self.assertIn(f"({lung})", colonne[c.name], f"{nome}.{c.name}")

    def test_conversioni(self):
        self.assertEqual(T.converti("energia_officine", "codice_ditta", "IT00ABE00000X"), "IT00ABE00000X")
        self.assertEqual(T.converti("energia_officine", "codice_ditta", "ABE00000X"), "ABE00000X")
        for tab, campo, v in (("energia_officine", "codice_ditta", "123"), ("energia_impianti", "cartella_documenti", "a/../b"),
                              ("energia_impianti", "stato", "boh")):  # fmt: skip
            with self.assertRaises(T.ValoreNonValido):
                T.converti(tab, campo, v)
        self.assertEqual(T.converti("energia_impianti", "stato", "Studio"), "studio")
        self.assertNotIn("geometria", {c["campo"] for c in T.descrivi("energia_impianti")})


if __name__ == "__main__":
    unittest.main()
