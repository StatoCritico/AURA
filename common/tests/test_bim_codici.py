"""Codici di locali e asset nei modelli (common/bim/codici.py): formati, spiegazione degli errori, piani, controllo di un
modello, confronto con l'elenco del gestionale. Codici e categorie sono inventati.
    cd common/tests && python test_bim_codici.py
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.bim import codici as C  # noqa: E402
from common.bim import verifiche as V  # noqa: E402
from common.bim.ontologia import Classe, Ontologia  # noqa: E402

ONTO = Ontologia({
    "Unita": Classe("Unita", "Unità", classe_ifc="IfcUnitaryEquipment", tipo_predefinito="AIRHANDLER", codice_categoria="UTA"),
    "Quadro": Classe("Quadro", "Quadro", classe_ifc="IfcElectricDistributionBoard", codice_categoria="QEL"),
    "Vaga": Classe("Vaga", "Senza classe IFC", codice_categoria="VAG"),
})  # fmt: skip
CAT = C.Categorie(ONTO)
CONFIG = C.norma(C.ESEMPIO)
PIANI = [{"id": 1, "guid": "p1", "nome": "Piano terra", "quota": 0}, {"id": 2, "guid": "p2", "nome": "Piano primo", "quota": 4},
         {"id": 3, "guid": "p3", "nome": "Livello tecnico", "quota": 8}]  # fmt: skip


def locale(n, nome, piano=1, **altro):
    return {"id": n, "guid": f"{n:022d}", "classe": "IFCSPACE", "nome": nome, "codice": None, "piano": piano, "pset": {}, "quantita": {}, "box": None, **altro}


def asset(n, codice, classe="IFCUNITARYEQUIPMENT", tipo="AIRHANDLER", piano=1, **altro):
    return {**locale(n, f"Macchina {n}", piano), "classe": classe, "codice": codice, "tipo_predefinito": tipo, **altro}


def modello(*elementi, nome="Uno", schema="IFC4"):
    testata = {"schema": schema, "piani": PIANI}
    return C.Modello(f"v-{nome}", f"m-{nome}", nome, [(testata, e) for e in elementi])


def leggi(codice, formato="Locale"):
    return C.riconosci(CONFIG, [formato] if isinstance(formato, str) else formato, codice, CAT.nomi)


class Formati(unittest.TestCase):
    def test_locale(self):
        r = leggi("1-ABC-X01-P10-02C")
        self.assertTrue(r["valido"], r)
        self.assertEqual(r["letto"], {"ambito": "1", "sede": "ABC", "blocco": "X01", "piano": "P10", "vano": "02C"})
        for buono in ("1-ABC-X01-P00-023", "2-ABC-001-I10-02S", "1-ABC-X01-T30-02Y", "1-ABC-X01-P15-001"):
            self.assertTrue(leggi(buono)["valido"], buono)

    def test_spiega_il_segmento(self):
        for codice, segmento, parola in (
            ("1-ABC-X01-P12-023", "Piano", "l'ultima 0 o 5"), ("1-ABC-X01-Z10-023", "Piano", "P, I, T"), ("1-ABC-X01-P10-02K", "Vano", "C S E A X Y"),
            ("1-AB-X01-P10-023", "Sede", "«AB»"), ("1-ABCD-X01-P10-023", "Sede", "«ABCD»"), ("A-ABC-X01-P10-023", "Ambito", "da 1 a 2 cifre"),
            ("1ABC-X01-P10-023", "Ambito", "«1ABC»"), ("1-ABC-X01-P10", "Piano", "finisce qui"), ("1-ABC_X01-P10-023", "Sede", "«-»"),
            ("1-ABC-X01-P10-0234", "Vano", "«0234»"), ("1-ABC-X01-P10-023 bis", "Vano", "in più"), ("1-abc-X01-P10-023", "Sede", "maiuscole"),
            ("1-ABC-X01--023", "Piano", "manca"), ("", "Ambito", "vuoto"),
        ):  # fmt: skip
            r = leggi(codice)
            self.assertFalse(r["valido"], codice)
            self.assertEqual(r["segmento"], segmento, (codice, r))
            self.assertIn(parola, r["motivo"], codice)

    def test_asset_per_categoria(self):
        tutti = [f["nome"] for f in CONFIG["formati"][1:]]
        for buono, formato in (("1ABC-UTA-001", 1), ("1ABC_UTA_0012", 1), ("1ABC-QEL-AP1003", 2)):
            r = leggi(buono, tutti)
            self.assertTrue(r["valido"], r)
            self.assertEqual(r["formato"], CONFIG["formati"][formato]["nome"])
        r = leggi("1ABC-QEL-AP1303", tutti)
        self.assertEqual((r["formato"], r["segmento"]), ("Asset, edificio, piano e numero", "Piano"), r)
        r = leggi("1ABC-ZZZ-001", tutti)
        self.assertEqual((r["segmento"], r["letto"]["sede"]), ("Categoria", "ABC"), r)
        self.assertIn("ontologia", r["motivo"])

    def test_lunghezze_variabili_e_facoltativi(self):
        f = C.norma({"formati": [{"nome": "F", "ignora_maiuscole": True, "segmenti": [
            {"nome": "A", "regola": "lettere", "minimo": 1, "massimo": 3}, {"nome": "B", "regola": "alfanumerico", "minimo": 2, "massimo": 2, "separatori": "-"},
            {"nome": "C", "regola": "elenco", "valori": ["SUD", "NORD"], "facoltativo": True}]}]})  # fmt: skip
        for buono in ("abc12", "ab", "ABCDE", "abc12-nord"):
            self.assertEqual(C.leggi(f["formati"][0], buono, set())["valido"], buono != "ab", buono)
        self.assertEqual(len(C.avvisi(f, set())), 2)  # ambiguo, e nessuna regola lo usa

    def test_un_formato_enorme_non_blocca(self):
        f = C.norma({"formati": [{"nome": "F", "segmenti": [{"nome": f"S{i}", "regola": "cifre", "minimo": 1, "massimo": 40} for i in range(15)]}]})
        self.assertFalse(C.leggi(f["formati"][0], "1" * 199 + "A", set())["valido"])

    def test_configurazione_sbagliata(self):
        def cambia(percorso, valore):
            c = copy.deepcopy(C.ESEMPIO)
            o = c
            for k in percorso[:-1]:
                o = o[k]
            o[percorso[-1]] = valore
            return c

        for c, parola in (
            (cambia(["formati", 0, "segmenti", 1, "regola"], "altro"), "«Sede»"), (cambia(["formati", 0, "segmenti", 1, "minimo"], 5), "minima supera"),
            (cambia(["formati", 1, "nome"], "locale"), "due formati"), (cambia(["regole", 0, "classi"], ["IfcStanza"]), "IfcStanza"),
            (cambia(["regole", 0, "formati"], ["Boh"]), "formati fra quelli definiti"), (cambia(["regole", 1, "classi"], ["IfcSpace"]), "già nella regola 1"),
            (cambia(["regole", 0, "campo"], "colore"), "Tag"), (cambia(["formati", 0, "segmenti", 3, "lettere"], {}), "lettere del piano"),
            (cambia(["formati", 0, "categorie"], ["UTA"]), "nessun segmento è la categoria"), ("ciao", "non è leggibile"),
            (cambia(["formati", 0, "segmenti", 0, "separatori"], "+"), "separatori"), (cambia(["formati", 0, "segmenti", 0, "minimo"], True), "lunghezze"),
        ):  # fmt: skip
            with self.assertRaises(C.ConfigurazioneNonValida) as e:
                C.norma(c)
            self.assertIn(parola, str(e.exception))
        self.assertEqual(C.norma(CONFIG), CONFIG)
        self.assertIn("nessuna classe", " ".join(C.avvisi(CONFIG, [])))


class Piani(unittest.TestCase):
    def test_nomi(self):
        for nome, atteso in (("Piano terra", 0), ("PT", 0), ("Piano Primo", 1), ("2° piano", 2), ("Piano 3", 3), ("Secondo interrato", -2), ("Seminterrato", -1),
                             ("Piano -1", -1), ("Copertura", "copertura"), ("Livello 1", None), ("Piano rialzato", None), ("Quota +4.50", None),
                             ("Piano 1.5", None), ("Ammezzato piano primo", None)):  # fmt: skip
            self.assertEqual(C.livello_nome(nome), atteso, nome)

    def test_codici(self):
        lettere = {"P": "fuori_terra", "I": "interrato", "T": "copertura"}
        self.assertEqual([C.livello_codice(lettere, x) for x in ("P00", "P10", "P15", "I10", "I15", "T30", "P2")], [0, 1, 1.5, -1, None, "copertura", 2])

    def test_stesso_piano(self):
        def prova(p, n):
            return C.stesso_piano(CONFIG, "Locale", p, n)

        self.assertIs(prova("P10", "Piano primo"), True)
        self.assertIs(prova("P15", "Piano primo"), False)
        self.assertIs(prova("P10", "Livello 7"), None)
        self.assertIs(prova("P10", "P10 – uffici"), True)  # il codice è scritto nel nome
        self.assertIs(prova("P20", "P10 – uffici"), False)
        self.assertIs(prova("T30", "Piano terzo"), None)
        self.assertIs(prova("P10", "piano  TERRA"), False)  # associato a P00 nella configurazione


class Controllo(unittest.TestCase):
    def _controlla(self, *elementi, altri=(), sede="1ABC", config=CONFIG):
        return C.controlla(config, CAT, [modello(*elementi)], list(altri), sede)

    def test_tutti_i_controlli(self):
        r, esiti = self._controlla(
            locale(1, "1-ABC-X01-P00-001"), locale(2, None), locale(3, "Ufficio"), locale(4, "1-ABC-X01-P00-004"), locale(5, "1-ABC-X01-P00-004"),
            locale(6, "2-XYZ-X01-P00-006"), locale(7, "1-ABC-X01-P10-007"), locale(8, "1-ABC-X01-P20-008", piano=3),
            asset(9, "1ABC-UTA-001"), asset(10, "1ABC-QEL-AP0001"), asset(11, "1ABC-VAG-001"), asset(12, None),
            asset(13, "1ABC-UTA-002", tipo="SPLITSYSTEM"), {**locale(14, "Muro"), "classe": "IFCWALL"})  # fmt: skip
        per = {(e["id"], e["tipo"]) for e in esiti}
        self.assertEqual(per, {(2, "codice mancante"), (3, "formato errato"), (4, "codice doppio"), (5, "codice doppio"), (6, "sede diversa"),
                               (7, "piano diverso"), (10, "categoria diversa dalla classe"), (13, "categoria diversa dalla classe")})  # fmt: skip
        self.assertEqual((r["elementi"], r["con_codice"], r["da_correggere"], r["esiti"]), (13, 11, 8, 8))
        self.assertEqual(r["non_confrontati"], {"piani": [{"nome": "Livello tecnico", "elementi": 1}], "categorie": 1, "sede": 0})
        motivi = {e["id"]: e["motivo"] for e in esiti}
        self.assertIn("Ambito", motivi[3])
        self.assertIn("P10", motivi[7])
        self.assertIn("IfcElectricDistributionBoard", motivi[10])
        self.assertEqual(len({e["chiave"] for e in V.con_chiavi(esiti)}), 8)
        self.assertEqual(V.segnalazione(esiti[0], "dati", "Prova")["titolo"], "codice mancante: IfcSpace")

    def test_doppi_fra_modelli(self):
        qui = [asset(1, "1ABC-UTA-001"), asset(2, "1ABC-UTA-002"), locale(3, "1-ABC-X01-P00-003")]
        la = modello(asset(1, "1ABC-UTA-001"), asset(20, "1abc_uta_002"), locale(30, "1-ABC-X01-P00-003"), nome="Due")
        _, esiti = self._controlla(*qui, altri=[la])
        # lo stesso elemento (GUID) in due modelli non è un doppio; i locali si confrontano solo dentro il modello
        self.assertEqual([(e["id"], e["tipo"]) for e in esiti], [(2, "codice doppio")])
        self.assertIn("modello «Due»", esiti[0]["motivo"])

    def test_sede_sconosciuta_e_campo_in_un_pset(self):
        c = copy.deepcopy(C.ESEMPIO)
        c["regole"][0] |= {"campo": "pset.Pset_Prova.Codice", "parte": "prima_parola"}
        r, esiti = self._controlla(locale(1, "Ufficio", pset={"Pset_Prova": {"Codice": "2-XYZ-X01-P00-001 Ufficio"}}), sede=None, config=C.norma(c))
        self.assertEqual((esiti, r["non_confrontati"]["sede"]), ([], 1))
        c["regole"].append({"tipo": "asset", "classi": ["IfcUnitaryEquipment"], "campo": "nome", "formati": [C.ESEMPIO["formati"][1]["nome"]]})
        _, esiti = self._controlla(asset(1, "1ABC-UTA-001"), config=C.norma(c))  # vale la regola più vicina alla classe
        self.assertEqual(esiti[0]["tipo"], "formato errato")

    def test_sede_uguale(self):
        self.assertTrue(C.sede_uguale({"ambito": "1", "sede": "ABC"}, "1ABC"))
        self.assertTrue(C.sede_uguale({"sede": "ABC"}, "1ABC"))
        self.assertFalse(C.sede_uguale({"ambito": "2", "sede": "ABC"}, "1ABC"))


class Confronto(unittest.TestCase):
    TITOLI = ["Codice locale", "Descrizione", "Superficie", "Piano", "Referente"]

    def test_associazione_e_lettura(self):
        p = C.proponi(self.TITOLI, None)
        self.assertEqual((p["codice"], p["descrizione"], p["piano"], p["sede"]), ("Codice locale", "Descrizione", "Piano", None))
        ricordata = C.norma_associazione({"codice": "Codice locale", "dati": [{"colonna": "Superficie", "campo": "quantita.NetFloorArea"}]}, self.TITOLI)
        p = C.proponi(["Altro", *self.TITOLI], ricordata)
        self.assertEqual((p["codice"], p["descrizione"], p["dati"][0]["colonna"]), ("Codice locale", None, "Superficie"))
        righe, vuote = C.estrai(self.TITOLI, [["1-ABC-X01-P00-001", "Ufficio", 12.0, "PT", "Persona"], [None, "x", 1, "", ""]], ricordata)
        self.assertEqual((righe, vuote), ([{"codice": "1-ABC-X01-P00-001", "dati": {"Superficie": 12}}], 1))  # le altre colonne non entrano
        for sbagliata in ({}, {"codice": "Boh"}, {"codice": "Piano", "dati": [{"colonna": "Piano", "campo": "boh"}]}, {"codice": "Piano", "scarto": 90}):
            with self.assertRaises(C.ConfigurazioneNonValida):
                C.norma_associazione(sbagliata, self.TITOLI)

    def test_confronto(self):
        a = C.norma_associazione({"codice": "Codice locale", "descrizione": "Descrizione", "piano": "Piano", "scarto": 2, "dati": [
            {"colonna": "Superficie", "campo": "quantita.NetFloorArea"}, {"colonna": "Descrizione", "campo": "nome_lungo"}]}, self.TITOLI)  # fmt: skip
        elenco, _ = C.estrai(self.TITOLI, [
            ["1-ABC-X01-P00-001", "Ufficio", "12,1", "Piano terra", ""], ["1_ABC_X01_P00_002", "Bagno", 5, "P10", ""], ["1-ABC-X01-P00-009", "Archivio", 9, "", ""],
            ["2-XYZ-X01-P00-001", "Altra sede", 1, "", ""], ["boh", "?", 1, "", ""], ["1-ABC-X01-P00-009", "Ripetuto", 9, "", ""]], a)  # fmt: skip
        m = modello(locale(1, "1-ABC-X01-P00-001", nome_lungo="ufficio", quantita={"NetFloorArea": 12.0}),
                    locale(2, "1-ABC-X01-P00-002", nome_lungo="Bagno", quantita={"NetFloorArea": 7.5}), locale(3, "1-ABC-X01-P00-003"), locale(4, None))  # fmt: skip
        r = C.confronta(CONFIG, CAT, "locali", [m], elenco, a, "1ABC")
        self.assertEqual(r["riepilogo"], {"solo_modello": 1, "solo_gestionale": 1, "diversi": 1, "uguali": 1, "altre_sedi": 1})
        diversa = next(x for x in r["righe"] if x["esito"] == "diversi")
        self.assertEqual(diversa["differenze"], [{"dato": "Superficie", "modello": 7.5, "gestionale": 5}, {"dato": "Piano", "modello": "Piano terra", "gestionale": "P10"}])
        self.assertEqual(diversa["elementi"][0]["guid"], f"{2:022d}")
        self.assertEqual(len(r["note"]), 3, r["note"])
        with self.assertRaises(C.ConfigurazioneNonValida):
            C.confronta(C.norma(C.VUOTA), CAT, "locali", [m], elenco, a, "1ABC")


if __name__ == "__main__":
    unittest.main()
