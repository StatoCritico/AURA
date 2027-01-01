"""Qualità dei modelli: mai controllato diverso da zero, versioni superate, andamento, interferenze contate una volta, verifiche su più modelli.
    python -m unittest common.tests.test_bim_qualita"""

from __future__ import annotations

import unittest
from datetime import datetime
from types import SimpleNamespace

from common.bim import qualita as Q


def verifica(id_, tipo="clash", versioni=("v1",), stato="pronto", riepilogo=None, parametri=None, giorno=1, errore=None):
    return SimpleNamespace(id=id_, tipo=tipo, versioni=list(versioni), stato=stato, riepilogo=riepilogo or {}, parametri=parametri or {}, titolo=f"T {id_}",
                           finita_il=datetime(2026, 1, giorno) if stato == "pronto" else None, errore=errore)  # fmt: skip


class Qualita(unittest.TestCase):
    def _versioni(self, *numeri):
        return [SimpleNamespace(id=f"v{n}", numero=n) for n in numeri]

    def test_mai_non_e_zero(self):
        c = Q.controllo(Q.ONTOLOGIA, self._versioni(1), {}, {})
        self.assertEqual((c["stato"], c["valore"], c["andamento"]), (Q.MAI, None, []))
        self.assertEqual(Q.controllo(Q.ONTOLOGIA, [], {}, {})["stato"], Q.MAI)
        x = verifica("a", "dati", riepilogo={"mancanze": 0, "non_coperti": 4})
        c = Q.controllo(Q.ONTOLOGIA, self._versioni(1), {"v1": {"ontologia": [x]}}, {("a", "v1"): Q.valore(Q.ONTOLOGIA, x, "v1", None, set())})
        self.assertEqual((c["stato"], c["valore"], c["verifiche"][0]["id"]), (Q.FATTO, 0, "a"))
        self.assertIn("4 elementi", c["note"][0])

    def test_niente_da_controllare_non_e_zero(self):
        for tipo, x in ((Q.ONTOLOGIA, verifica("a", "dati", riepilogo={"mancanze": 0, "coperti": 0, "non_coperti": 1})), (Q.CODICI, verifica("a", "dati", riepilogo={"da_correggere": 0, "elementi": 0})),
                        (Q.IDS, verifica("a", "ids", riepilogo={"specifiche": [{"nome": "A", "esito": "non_applicabile"}, {"nome": "B", "esito": "non_eseguita"}]}))):  # fmt: skip
            c = Q.controllo(tipo, self._versioni(1), {"v1": {"s": [x]}}, {("a", "v1"): Q.valore(tipo, x, "v1", None, set())})
            self.assertEqual((c["stato"], c["valore"], c["numero"]), (Q.NIENTE, None, 1), tipo)
        # la stessa specifica scritta per un altro schema non è un controllo mancato; una fermata per un altro motivo sì
        fatta, altra = {"nome": "Muri", "esito": "superata"}, {"nome": "Muri", "esito": "non_eseguita", "nota": "Vale per IFC4X3_ADD2: i modelli aperti hanno uno schema diverso."}
        self.assertEqual(Q.valore(Q.IDS, verifica("a", "ids", riepilogo={"specifiche": [fatta, altra]}), "v1", None, set())["note"], [])
        self.assertEqual(len(Q.valore(Q.IDS, verifica("a", "ids", riepilogo={"specifiche": [fatta, {**altra, "nota": "Classe non conservata"}]}), "v1", None, set())["note"]), 1)

    def test_versione_nuova_in_corso_errore(self):
        x = verifica("a", "dati", riepilogo={"mancanze": 3})
        valori = {("a", "v1"): Q.valore(Q.ONTOLOGIA, x, "v1", None, set())}
        per = {"v1": {"ontologia": [x]}}
        c = Q.controllo(Q.ONTOLOGIA, self._versioni(2, 1), per, valori)
        self.assertEqual((c["stato"], c["valore"], c["numero"]), (Q.VECCHIO, 3, 1))
        c = Q.controllo(Q.ONTOLOGIA, self._versioni(2, 1), {**per, "v2": {"ontologia": [verifica("b", "dati", stato="errore", errore="Rotto")]}}, valori)
        self.assertEqual((c["stato"], c["errore"], c["valore"]), (Q.FALLITO, "Rotto", 3))
        self.assertEqual(Q.controllo(Q.ONTOLOGIA, self._versioni(2, 1), {**per, "v2": {"ontologia": [verifica("b", "dati", stato="in_coda")]}}, valori)["stato"], Q.ATTESA)

    def test_andamento(self):
        a, b = verifica("a", "dati", riepilogo={"mancanze": 9}), verifica("b", "dati", ("v2",), riepilogo={"mancanze": 4}, giorno=2)
        valori = {(x.id, v): Q.valore(Q.ONTOLOGIA, x, v, None, set()) for x, v in ((a, "v1"), (b, "v2"))}
        c = Q.controllo(Q.ONTOLOGIA, self._versioni(2, 1), {"v1": {"o": [a]}, "v2": {"o": [b]}}, valori)
        self.assertEqual([(x["numero"], x["valore"]) for x in c["andamento"]], [(2, 4), (1, 9)])

    def test_interferenze(self):
        e = lambda k, a, b: {"chiave": k, "a": {"modello": a}, "b": {"modello": b}}  # noqa: E731
        x = verifica("x", versioni=("v1", "w1", "z1"))
        esiti = [e("1", 0, 1), e("2", 0, 2), e("3", 1, 2), e("4", 0, 0)]
        uno = Q.valore(Q.CLASH, x, "v1", esiti, {"2"})
        self.assertEqual(uno["chiavi"], {"1", "4"})  # la 2 è già guardata, la 3 è fra gli altri due modelli
        due = Q.valore(Q.CLASH, verifica("y"), "v1", [e("4", 0, 0), e("5", 0, 0)], set())
        self.assertEqual(Q.riunisci(Q.CLASH, [(x, uno), (verifica("y"), due)])["valore"], 3)  # la 4 è la stessa
        self.assertTrue(Q.valore(Q.CLASH, verifica("t", riepilogo={"troncato": True}), "v1", [], set())["almeno"])
        completa, parziale = verifica("c"), verifica("p", riepilogo={"parziale": True}, giorno=3)
        self.assertEqual([Q.scelta(x) for x in ([parziale, completa], [parziale], [verifica("e", stato="errore")])], [completa, parziale, None])

    def test_serie(self):
        gruppi = {"gruppi": {"a": {"modelli": [0]}, "b": {"modelli": [1]}}}
        ab, ac, ab2 = (verifica(k, versioni=v, parametri=gruppi) for k, v in (("1", ("a1", "b1")), ("2", ("a1", "c1")), ("3", ("a2", "b1"))))
        modelli = {"a1": "A", "a2": "A", "b1": "B", "c1": "C"}
        s = [Q.serie(x, {}, modelli) for x in (ab, ac, ab2)]
        self.assertTrue(s[0] == s[2] != s[1])
        self.assertEqual(Q.serie(ab, {"1": "m:c"}, modelli), "matrice:m:c")
        self.assertIsNone(Q.tipo_controllo(verifica("r", "ricontrollo")))

    def test_ids_e_codici_su_piu_modelli(self):
        r = {"specifiche": [{"nome": "A", "esito": "non_superata", "falliti": 2}, {"nome": "B", "esito": "non_superata", "falliti": 1}, {"nome": "C", "esito": "non_eseguita"}]}
        self.assertEqual(Q.valore(Q.IDS, verifica("i", "ids", riepilogo=r), "v1", None, set())["valore"], 2)
        due = verifica("i", "ids", ("v1", "w1"), riepilogo=r)
        x = Q.valore(Q.IDS, due, "v1", [{"specifica": "A", "versione": "v1"}, {"specifica": "A", "versione": "v1"}, {"specifica": "B", "versione": "w1"}], set())
        self.assertEqual((x["valore"], "1 specifica non eseguita" in x["note"][0]), (1, True))
        c = verifica("c", "dati", ("v1", "w1"), riepilogo={"controllo": "codici", "da_correggere": 9})
        esiti = [{"versione": "v1", "guid": "g", "id": 1}, {"versione": "v1", "guid": "g", "id": 1}, {"versione": "w1", "guid": "h", "id": 2}]
        self.assertEqual(Q.valore(Q.CODICI, c, "v1", esiti, set())["valore"], 1)  # due difetti dello stesso elemento


if __name__ == "__main__":
    unittest.main()
