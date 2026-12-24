"""SAL, controlli, confronti, prospetti e certificati (common/contabilita): conti verificati a mano su dati inventati.

    /tmp/ve/bin/python -m unittest common.tests.test_contabilita_computi
"""

from __future__ import annotations

import io
import unittest
from datetime import date
from decimal import Decimal as D

from openpyxl import load_workbook

from common.contabilita import certificati as C
from common.contabilita import confronti as F
from common.contabilita import controlli as K
from common.contabilita import documenti, norme
from common.contabilita import prospetti as P
from common.contabilita import sal as S
from common.contabilita import xpwe as X
from common.contabilita.lettere import in_lettere
from common.tests.test_contabilita_xpwe import FILE


def documento(voci, tipo=X.CONTABILITA) -> X.DocumentoXpwe:
    """voci: (codice, quantità, prezzo, categoria, data, manodopera, flags)."""
    doc = X.DocumentoXpwe(tipo)
    for i, (codice, q, prezzo, categoria, giorno, mano, flags) in enumerate(voci, 1):
        e = next((e for e in doc.elenco if e.codice == codice and e.prezzo == (None if prezzo is None else D(prezzo))), None)
        if e is None:
            e = X.VoceElenco(len(doc.elenco) + 1, codice, descrizione=f"Lavorazione {codice}", um="m2", prezzi=[None if prezzo is None else D(prezzo)],
                             manodopera=None if mano is None else D(mano), flags=flags)  # fmt: skip
            doc.elenco.append(e)
        doc.voci.append(X.VoceComputo(i, e.id, D(q), giorno, (categoria, "", ""), numero=i, misure=[X.RigaMisura("m", D(q), parti_testo=q, quantita=D(q))]))
    return doc


SIC = X.SICUREZZA
CONTABILITA = documento([
    ("A1", "100", "12.35", "Opere", date(2026, 3, 1), "40", 0),  # 1235,00
    ("A2", "10", "100", "Impianti", date(2026, 3, 1), "20", 0),  # 1000,00
    ("S1", "1", "250", "Sicurezza", date(2026, 3, 1), None, SIC),  # 250,00
    ("A1", "33.33", "12.35", "Opere", date(2026, 5, 1), "40", 0),  # 411,6255 -> 411,63
    ("A3", "2", "50", "Opere", None, None, 0),  # 100,00
])  # fmt: skip


class SalTest(unittest.TestCase):
    def test_fino_alla_voce(self):
        r = S.ricava(CONTABILITA, {"modo": "voci", "fino_voce": 4, "sicurezza": {"flag": True}, "aliquota": "22"}, D("10"))
        # lavori 1235 + 1000 + 411,63 = 2646,63; ribasso 264,663 -> 264,66
        self.assertEqual((r["lavori_lordo"], r["lavori_netto"], r["sicurezza"], r["totale"], r["lordo_voci"]), (D("2646.63"), D("2381.97"), D("250.00"), D("2631.97"), D("2896.63")))
        self.assertEqual([(x["voce"][:9], x["importo"], x["aliquota_iva"]) for x in r["ripartizione"]], [("Lavori al", D("2381.97"), D(22)), ("Sicurezza", D("250.00"), D(22))])
        with self.assertRaises(ValueError):
            S.ricava(CONTABILITA, {"modo": "voci", "fino_voce": 9}, D(0))

    def test_data_differenza_e_aliquote(self):
        r = S.ricava(CONTABILITA, {"modo": "data", "fino_data": "2026-03-31", "sicurezza": {"categorie": ["Sicurezza"]}, "aliquota": "22", "aliquote": {"Impianti": "10"}}, D("10"))
        self.assertEqual(r["totale"], D("2261.50"))  # 2235 - 223,50 + 250
        self.assertEqual({(x["voce"][:6], x["aliquota_iva"]): x["importo"] for x in r["ripartizione"]},
                         {("Lavori", D(22)): D("1111.50"), ("Sicure", D(22)): D("250.00"), ("Lavori", D(10)): D("900.00")})  # fmt: skip
        self.assertTrue(any("data vecchia" in a for a in r["avvisi"]))
        prima = CONTABILITA.con_voci(CONTABILITA.voci[:3])
        r = S.ricava(CONTABILITA, {"modo": "differenza", "sicurezza": {"flag": True}, "aliquota": "22"}, D(0), prima)
        self.assertEqual((r["lavori_lordo"], r["sicurezza"]), (D("511.63"), D("0.00")))

    def test_manodopera_fuori_dal_ribasso_e_prezzi_netti(self):
        r = S.ricava(CONTABILITA, {"modo": "voci", "fino_voce": 3, "sicurezza": {"flag": True}, "manodopera_esclusa": True}, D("10"))
        # manodopera 494 + 200 = 694; soggetti 1541; netto 1386,90
        self.assertEqual((r["lavori_lordo"], r["lavori_netto"], r["altri_non_ribassabili"], r["totale"]), (D("1541.00"), D("1386.90"), D("694.00"), D("2330.90")))
        self.assertEqual(S.ricava(CONTABILITA, {"modo": "tutto", "prezzi_ribassati": True}, D("10"))["totale"], CONTABILITA.totale())
        self.assertTrue(any("segnate come sicurezza" in a for a in S.ricava(CONTABILITA, {"modo": "tutto"}, D(0))["avvisi"]))


class CertificatiTest(unittest.TestCase):
    BASE = {"importo_contratto": "200000", "anticipazione": {"importo": "40000"}, "data": "2026-12-01"}

    def calcola(self, netto, emessi=(), **scelte):
        quote = netto if isinstance(netto, list) else [{"voce": "Lavori", "importo": netto, "aliquota_iva": "22"}]
        r = C.calcola(C.componi_dati({**self.BASE, **scelte}, quote, None, list(emessi)))
        return r, {"numero": len(emessi) + 1, "data": date(2026, 12, 1), "importo": r["credito"], "imponibili": r["imponibili"],
                   "recupero_anticipazione": r["recupero"], "detrazioni": r["detrazioni"]}  # fmt: skip

    def test_certificati_consecutivi_con_anticipazione(self):
        r1, c1 = self.calcola("60000")  # ritenuta 300; recupero 40000 x 60000 / 200000 = 12000
        self.assertEqual((r1["ritenuta"], r1["recupero"], r1["credito"], r1["iva"], r1["totale"]), (D("300.00"), D("12000.00"), D("47700.00"), D("10494.00"), D("58194.00")))
        r2, c2 = self.calcola("95000", [c1])  # 95000 - 475 - 19000 - 47700
        self.assertEqual((r2["credito"], r2["iva"]), (D("27825.00"), D("6121.50")))
        r3, c3 = self.calcola("210000", [c1, c2])  # recupero fermo a 40000; 210000 - 1050 - 40000 - 75525
        self.assertEqual((r3["recupero"], r3["credito"]), (D("40000.00"), D("93425.00")))
        self.assertTrue(any("supera l'importo del contratto" in a for a in r3["avvisi"]))
        r4, _ = self.calcola("210000", [c1, c2, c3], tipo="saldo")  # si svincola la ritenuta
        self.assertEqual((r4["credito"], r4["ritenuta"]), (D("1050.00"), D("0")))
        # quanto pagato, più l'anticipazione, è il netto dei lavori
        self.assertEqual(sum(c["importo"] for c in (c1, c2, c3)) + r4["credito"] + 40000, D("210000.00"))

    def test_esempio_della_nota(self):
        quote = [{"voce": "Lavori", "importo": "90000", "aliquota_iva": "22"}, {"voce": "Sicurezza", "importo": "5000", "aliquota_iva": "22"}]
        r, _ = self.calcola(quote, precedenti_a_mano=[{"numero": 1, "importo": "30000"}])
        self.assertEqual((r["credito"], r["importo_in_lettere"]), (D("45525.00"), "quarantacinquemilacinquecentoventicinque/00"))

    def test_recupero_modi(self):
        a = {"importo": "40000"}
        self.assertEqual(self.calcola("50000", anticipazione={**a, "modo": "percentuale", "percentuale": "30"})[0]["recupero"], D("15000.00"))
        self.assertEqual(self.calcola("50000", anticipazione={**a, "modo": "importo", "importo_progressivo": "99999"})[0]["recupero"], D("40000.00"))
        r, _ = self.calcola("50000", anticipazione={**a, "modo": "sospeso", "gia_recuperato": "2000"}, data="2027-01-15")
        self.assertEqual(r["recupero"], D("2000.00"))
        self.assertTrue(any("31/12/2026" in x for x in r["avvisi"]))
        with self.assertRaises(ValueError):
            self.calcola("50000", importo_contratto=None)

    def test_due_aliquote(self):
        senza = {"anticipazione": {}}
        q1 = [{"voce": "a", "importo": "10000", "aliquota_iva": "22"}, {"voce": "b", "importo": "5000", "aliquota_iva": "10"}]
        r1, c1 = self.calcola(q1, **senza)  # ritenuta 75 dalla quota al 22
        self.assertEqual({x["aliquota"]: (x["imponibile"], x["iva"]) for x in r1["iva_righe"]}, {D(22): (D("9925.00"), D("2183.50")), D(10): (D("5000.00"), D("500.00"))})
        q2 = [{**q1[0], "importo": "20000"}, {**q1[1], "importo": "10000"}]
        r2, _ = self.calcola(q2, [c1], **senza)  # decisione dell'ufficio: 150 + 14925 tutti dalla quota al 22
        self.assertEqual({x["aliquota"]: x["imponibile"] for x in r2["iva_righe"]}, {D(22): D("4925.00"), D(10): D("10000.00")})
        self.assertTrue(any("al 10% arrivano a 15.000,00" in a for a in r2["avvisi"]))  # maturati 10000
        r2b, _ = self.calcola(q2, [c1], criterio_iva="per_aliquota", **senza)
        self.assertEqual({x["aliquota"]: x["imponibile"] for x in r2b["iva_righe"]}, {D(22): D("9925.00"), D(10): D("5000.00")})
        self.assertEqual(r2["credito"], r2b["credito"])
        q3 = [{**q1[0], "importo": "1000"}, {**q1[1], "importo": "5000"}]
        r3, _ = self.calcola(q3, precedenti_a_mano=[{"numero": 1, "importo": "2000"}], **senza)  # il resto va sul 10
        self.assertEqual([(x["aliquota"], x["imponibile"]) for x in r3["iva_righe"]], [(D(10), D("3970.00"))])
        self.assertTrue(any("non basta" in a for a in r3["avvisi"]))

    def test_detrazioni_subappaltatori_e_regimi(self):
        r, c = self.calcola("10000", anticipazione={}, detrazioni=[{"descrizione": "Penale", "importo": "100"}, {"descrizione": "Danni", "importo": "50", "riduce_imponibile": True}],
                            subappaltatori=[{"nome": "Impresa Beta", "importo": "3000"}])  # fmt: skip
        self.assertEqual((r["credito"], r["impresa"]), (D("9900.00"), D("6800.00")))
        r2, _ = self.calcola("20000", [c], anticipazione={})  # la detrazione di 50 non si restituisce: 20000 - 100 - 50 - 9900
        self.assertEqual(r2["credito"], D("9950.00"))
        r, _ = self.calcola("10000", anticipazione={}, regime_iva="inversione")
        self.assertEqual((r["iva"], r["totale"]), (D("0"), D("9950.00")))
        with self.assertRaises(ValueError):
            self.calcola([{"voce": "x", "importo": "10"}])
        self.assertFalse(self.calcola("100", precedenti_a_mano=[{"importo": "500"}])[0]["emettibile"])

    def test_norme_termini_e_lettere(self):
        self.assertIn("48-bis", norme.norma("verifica", date(2026, 12, 31)))
        self.assertTrue(norme.norma("scissione", date(2027, 1, 1)).startswith("art. 65 D.Lgs. 10/2026"))
        r, _ = self.calcola("60000", data_riferimento="2026-11-20")
        self.assertEqual(r["termini"], {"certificato": date(2026, 11, 27), "pagamento": date(2026, 12, 20)})
        self.assertTrue(any("entro il 27/11/2026" in a for a in r["avvisi"]))
        for v, atteso in (("1.01", "uno/01"), ("1983", "millenovecentottantatré/00"), ("2000000", "duemilioni/00"), ("21108.50", "ventunomilacentootto/50"), ("0.4", "zero/40")):
            self.assertEqual(in_lettere(D(v)), atteso)


class ControlliTest(unittest.TestCase):
    def test_file(self):
        doc = documento([("A1", "10", "5", "", date(2030, 1, 1), None, 0), ("A2", "0", "0", "", None, None, 0), ("A3", "-2", None, "", None, None, 0), ("A1", "1", "6", "", None, None, 0)])
        doc.voci[0].quantita = D("11")
        doc.voci.append(X.VoceComputo(9, 99, D(1), numero=5))
        trovati = {(a["controllo"], a["voce"]) for a in K.file(doc, date(2026, 12, 23))}
        self.assertLessEqual({("misure", 1), ("data", 1), ("prezzo", 2), ("quantita", 2), ("prezzo", 3), ("negativa", 3), ("orfana", 5), ("codice", None), ("sicurezza", None)}, trovati)
        self.assertEqual(K.riepilogo(K.file(X.leggi(FILE), date(2026, 12, 23)))["errore"], 0)

    def test_totale_atteso_e_contro_computo(self):
        self.assertTrue(K.totale_atteso(CONTABILITA, D("2996.63"))["uguale"])
        self.assertIn("1,00 euro in più", K.totale_atteso(CONTABILITA, D("2995.63"))["messaggio"])
        computo = documento([("A1", "100", "12.35", "", None, None, 0), ("A2", "20", "99", "", None, None, 0)], X.COMPUTO)
        trovati = {(a["controllo"], a["codice"]) for a in K.contro_computo(CONTABILITA, computo)}
        self.assertEqual(trovati, {("oltre_computo", "A1"), ("prezzo_diverso", "A2"), ("nuova", "S1"), ("nuova", "A3")})
        self.assertEqual([a["controllo"] for a in K.sal(2, D(5), (1, D(10)), D(4))], ["minore", "oltre_contratto"])

    def test_raffronto(self):
        computo = documento([("A1", "100", "12.35", "", None, None, 0), ("Z9", "1", "10", "", None, None, 0)], X.COMPUTO)
        righe = {r.codice: r for r in F.raffronta(computo, CONTABILITA)}
        self.assertEqual((righe["A1"].stato, righe["A1"].differenza_quantita, righe["A1"].differenza, righe["A1"].scostamento), (F.VARIATA, D("33.33"), D("411.63"), D("33.33")))
        self.assertEqual((righe["Z9"].stato, righe["A2"].stato), (F.TOLTA, F.NUOVA))
        t = F.totali(list(righe.values()))
        self.assertEqual(t["differenza"], t["in_piu"] - t["in_meno"])
        self.assertEqual((t["prima"], t["dopo"]), (computo.totale(), CONTABILITA.totale()))


class ProspettiTest(unittest.TestCase):
    def test_tutti(self):
        r = S.ricava(CONTABILITA, {"modo": "tutto", "sicurezza": {"flag": True}, "aliquota": "22"}, D("10"))
        sal = {"numero": 2, "data": date(2026, 5, 31), "criterio": {"modo": "tutto"}, **r}
        c = P.Contesto(CONTABILITA, CONTABILITA.voci, [("Contratto", "26L01 – Prova"), ("Oggetto", "=1+1")], "Ente di prova", "prova.xpwe", sal,
                       documento([("A1", "100", "12.35", "", None, None, 0)], X.COMPUTO), [{"numero": 1, "data": date(2026, 4, 1), "importo": D("1000")}], D("10000"))  # fmt: skip
        for nome, costruisci in P.COSTRUTTORI.items():
            foglio = load_workbook(io.BytesIO(documenti.xlsx(costruisci(c)))).active
            testo = " ".join(str(x) for riga in foglio.iter_rows(values_only=True) for x in riga if x is not None)
            self.assertIn(P.TITOLI[nome], testo)
            self.assertIn("non sostituisce", testo)
        self.assertEqual(P.registro(c).tabelle[0].righe[-1][-1], CONTABILITA.totale())
        self.assertEqual(P.incidenze(c)["manodopera"], D("858.65"))  # 40% di 1646,63 (658,65) + 20% di 1000
        self.assertIsNone(P.incidenze(P.Contesto(CONTABILITA, [CONTABILITA.voci[4]]))["manodopera"])

    def test_certificato(self):
        k = C.per_json(C.calcola({"ripartizione": [{"voce": "Lavori", "importo": "95000", "aliquota_iva": "22"}], "data": "2026-12-01"}))
        elenco = C.verifiche({"data": "2026-12-01", "verifiche": {"durc": {"fatta": True, "data": "2026-11-30"}}}, k)
        doc = P.certificato(1, date(2026, 12, 1), True, [], k, elenco, None, "Ente", "Rossi")
        self.assertTrue(doc.bozza)
        self.assertTrue(any("verifiche non spuntate" in n and "DURC regolare" not in n for n in doc.note))


if __name__ == "__main__":
    unittest.main()
