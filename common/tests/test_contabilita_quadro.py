"""Quadro economico, avanzamento e quadratura: un caso completo calcolato a mano.  python -m unittest common.tests.test_contabilita_quadro

Contratto 100.000 (A1 95.000 + sicurezza 5.000), base 110.000 + 5.000. Variante +20.000 su A1: 120.000.
SAL 1 = 40.000: ritenuta 200, certificato 1 = 39.800. Fattura 1 al netto: 39.800, liquidata e pagata.
SAL 2 = 100.000: ritenuta progressiva 500, certificato 2 = 100.000 - 500 - 39.800 = 59.700. Fattura 2 al lordo: 60.000 (59.700 + 300),
liquidata, pagati 30.000. Nota di credito 1.000 senza certificato, verificata.
Fatturato 39.800 + 60.000 - 1.000 = 98.800; liquidato 99.800; pagato 69.800.
"""

from __future__ import annotations

import unittest
from decimal import Decimal as D

from common.contabilita import quadro as Q


def quadro(fase, voci, vigente=True, **altro):
    return {"id": fase, "nome": fase.title(), "tipo": "lavori", "fase": fase, "vigente": vigente, "importo_atto": None, "voci": voci, **altro}


def voce(codice, importo, contrattuale=False, aliquota="22"):
    return {"codice": codice, "sezione": codice[0], "descrizione": codice, "importo": None if importo is None else D(importo),
            "aliquota_iva": None if aliquota is None else D(aliquota), "contrattuale": contrattuale, "fonte": None, "ordine": 0}  # fmt: skip


def quota(numero, imponibile, *, stato="liquidata", pagato="0", certificato=None, segno=1, tipo="TD01", voce_quadro=None, **altro):
    x = D(imponibile)
    return {"id": numero, "fattura_id": numero, "numero": numero, "ordine_id": None, "certificato_id": certificato, "voce_quadro": voce_quadro,
            "imponibile": x, "iva": x * 22 / 100, "proposta": False, "segno": segno, "tipo_documento": tipo, "stato": stato, "da_confermare": False,
            "netto_a_pagare": x, "riepiloghi": [{"aliquota": "22.00", "imponibile": str(x), "imposta": str(x * 22 / 100)}], "pagato": D(pagato),
            "fattura_imponibile": x, "quote_fattura": x, **altro}  # fmt: skip


def certificato(n, importo, ritenuta, progressiva, **altro):
    return {"id": f"c{n}", "ordine_id": None, "numero": n, "importo": D(importo), "ritenuta": D(ritenuta), "ritenuta_progressiva": D(progressiva),
            "recupero_anticipazione": None, "sal_id": f"s{n}", "calcolo": {}, **altro}  # fmt: skip


def caso(**altro) -> Q.Situazione:
    contratto = {"id": 1, "codice": "26L01", "importo": D(100000), "importo_base": D(110000), "importo_sicurezza": D(5000), "iva_percentuale": D(22),
                 "accordo_quadro": False}  # fmt: skip
    dati = {
        "contratto": contratto,
        "quadri": [quadro("affidamento", [voce("A1", 95000, True), voce("A2", 5000, True), voce("B6", 10000), voce("ECO", 15000)], vigente=False),
                   quadro("variante", [voce("A1", 115000, True), voce("A2", 5000, True), voce("B6", 0), voce("ECO", 5000)], importo_atto=D(152500))],
        "sal": [{"id": f"s{n}", "ordine_id": None, "numero": n, "data": None, "totale": D(t)} for n, t in ((1, 40000), (2, 100000))],
        "certificati": [certificato(1, 39800, 200, 200), certificato(2, 59700, 300, 500)],
        "quote": [quota("F1", 39800, stato="pagata", pagato="39800", certificato="c1", voce_quadro="A1"),
                  quota("F2", 60000, pagato="30000", certificato="c2", voce_quadro="A1"),
                  quota("NC", 1000, stato="verificata", segno=-1, tipo="TD04")],
    }  # fmt: skip
    return Q.Situazione(**{**dati, **altro})


def esiti(s) -> dict[str, str]:
    return {v["codice"]: v["esito"] for v in Q.quadratura(s)}


class Quadro(unittest.TestCase):
    def test_voci_predefinite_e_ordine(self):
        lavori = Q.voci_predefinite("lavori")
        self.assertEqual((len(lavori), sum(v["importo"] is not None for v in lavori)), (22, 0))
        voci = [voce(c, 1) for c in ("ECO", "B10", "B9.1", "B9", "A2", "B2")]
        voci[0]["sezione"] = "B"
        self.assertEqual([v["codice"] for v in Q.riordina(voci)], ["A2", "B2", "B9", "B9.1", "B10", "ECO"])

    def test_precompila(self):
        c = {"importo": D(100000), "importo_sicurezza": D(5000), "importo_base": D(110000), "iva_percentuale": D(22), "importo_incentivi": D(2000)}
        v = {x["codice"]: x for x in Q.precompila(c, None, "lavori", "affidamento")}
        self.assertEqual((v["A1"]["importo"], v["A2"]["importo"], v["ECO"]["importo"], v["B8.1"]["importo"], v["B5"]["importo"]),
                         (D(95000), D(5000), D(15000), D(2000), None))  # fmt: skip
        self.assertEqual(v["A1"]["fonte"], "Contratto: importo contrattuale meno la sicurezza")
        v = {x["codice"]: x for x in Q.precompila(c, None, "lavori", "iniziale")}
        self.assertEqual((v["A1"]["importo"], "ECO" in v), (D(110000), False))
        v = {x["codice"]: x for x in Q.precompila({}, {"importo_contrattuale": D(10), "importo_opzioni": D(3)}, "servizi_forniture", "affidamento")}
        self.assertEqual((v["A1"]["importo"], v["A1"]["fonte"], v["B1"]["importo"], v["A1"]["aliquota_iva"]),
                         (D(10), "Modulo del RUP: importo contrattuale, oneri della sicurezza non indicati", D(3), None))  # fmt: skip
        self.assertTrue(all(x["importo"] is None for x in Q.precompila({}, None, "lavori", "affidamento")))

    def test_totali_e_confronto(self):
        t = Q.totali([voce("A1", "100.10", True), voce("A2", None, True), voce("B1", 50, aliquota="10"), voce("B2", 7, aliquota=None)])
        self.assertEqual((t["imponibile"], t["iva"], t["totale"], t["contrattuale"], t["senza_importo"], t["senza_aliquota"]),
                         (D("157.10"), D("27.02"), D("184.12"), D("100.10"), 1, 1))  # fmt: skip
        s = caso()
        differenze = {x["codice"]: x["differenza"] for x in Q.confronta(s.quadri[0]["voci"], s.quadri[1]["voci"])}
        self.assertEqual(differenze, {"A1": D(20000), "A2": D(0), "B6": D(-10000), "ECO": D(-10000)})


class Avanzamento(unittest.TestCase):
    def test_caso_completo(self):
        a = Q.avanzamento(caso())
        self.assertEqual({k: a[k] for k in ("affidato", "varianti", "aggiornato", "contabilizzato", "certificato", "fatturato", "liquidato", "pagato")},
                         {"affidato": D(100000), "varianti": D(20000), "aggiornato": D(120000), "contabilizzato": D(100000), "certificato": D(99500),
                          "fatturato": D(98800), "liquidato": D(99800), "pagato": D(69800)})  # fmt: skip
        # da fatturare: 99.500 + 300 di ritenuta già fatturata - 98.800 = 1.000 (la nota di credito)
        self.assertEqual(a["residui"], {"da_contabilizzare": D(20000), "da_fatturare": D(1000), "da_liquidare": D(-1000), "da_pagare": D(30000),
                                        "contrattuale": D(21200)})  # fmt: skip
        self.assertEqual((a["percentuali"]["contabilizzato"], a["percentuali"]["pagato"]), (D("83.33"), D("58.17")))
        voci = {x["codice"]: x for x in Q.per_voce(caso())}
        self.assertEqual((voci["A1"]["speso"], voci["A1"]["residuo"], voci[None]["speso"]), (D(99800), D(15200), D(-1000)))

    def test_quadratura_del_caso(self):
        v = {x["codice"] + (x["titolo"][-1] if x["codice"] == "certificato_fattura" else ""): x for x in Q.quadratura(caso())}
        # voci con IVA: 125.000 x 1,22 = 152.500
        attesi = {"quadro": "ok", "affidato": "ok", "sal": "ok", "certificati": "ok", "certificato_fattura1": "ok", "certificato_fattura2": "ok",
                  "fatturato": "ok", "liquidato": "errore", "pagato": "ok", "certificati_senza": "ok", "fatture_senza": "ok", "quote": "ok", "iva": "ok"}  # fmt: skip
        self.assertEqual({k: x["esito"] for k, x in v.items()}, attesi)
        self.assertIn("al netto", v["certificato_fattura1"]["spiegazione"])
        self.assertIn("al lordo della ritenuta di 300,00", v["certificato_fattura2"]["spiegazione"])
        self.assertEqual((v["liquidato"]["differenza"], v["certificati"]["differenza"]), (D("1000.00"), D("0.00")))
        s = caso()
        s.quote[2]["stato"] = "liquidata"  # la nota di credito compensata
        self.assertEqual((esiti(s)["liquidato"], Q.semaforo(Q.quadratura(s))), ("ok", "ok"))

    def test_errori(self):
        s = caso()
        s.contratto["importo"] = D(120000)  # l'archivio comprende già la variante: non si conta due volte
        self.assertEqual(Q.varianti(s), (D(100000), D(120000), D(20000)))
        s = caso()
        s.contratto["importo"] = D(90000)
        self.assertEqual(esiti(s)["affidato"], "errore")
        s = caso()
        s.sal[1]["totale"] = D(130000)
        self.assertEqual((esiti(s)["sal"], esiti(s)["certificati"]), ("errore", "errore"))
        s = caso()
        s.quote[1].update(imponibile=D(50000), fattura_imponibile=D(60000), quote_fattura=D(50000), certificato_id=None)
        e = esiti(s)
        self.assertEqual((e["quote"], e["certificati_senza"], e["fatture_senza"]), ("errore", "attenzione", "attenzione"))
        s = caso()
        s.quote[0]["riepiloghi"][0]["aliquota"] = "10.00"
        self.assertEqual((esiti(s)["iva"], esiti(s)["iva_calcolo"]), ("attenzione", "errore"))

    def test_pdf_rifiutate_e_proposte(self):
        s = caso()
        s.quote[0]["da_confermare"], s.quote[1]["stato"], s.quote[2]["proposta"] = True, "rifiutata", True
        a = Q.avanzamento(s)
        self.assertEqual((a["fatturato"], a["da_confermare"]), (D(-1000), D(39800)))
        self.assertEqual((esiti(s)["da_confermare"], esiti(s)["proposte"]), ("attenzione", "attenzione"))

    def test_pagamenti_con_iva_o_ritenuta(self):
        q = quota("P", 1040, pagato="534.40", netto_a_pagare=D("1068.80"))  # parcella pagata a metà
        self.assertEqual(Q.pagato_quota(q), D("520.00"))
        self.assertEqual(Q.pagato_quota({**q, "pagato": D("1068.80")}), D(1040))
        self.assertIsNone(Q.pagato_quota({**q, "netto_a_pagare": None}))
        self.assertEqual(Q.pagato_quota({**q, "pagato": D(0), "stato": "pagata"}), D(1040))

    def test_odl_atti_anticipazione_e_revisione(self):
        ordini = [{"id": x, "numero": n, "oggetto": x, "importo": D(1000), "stato": "in corso"} for n, x in ((1, "a"), (2, "b"))]
        s = Q.Situazione(contratto={"importo": D(5000), "accordo_quadro": False}, ordini=ordini,
                         sal=[{"id": "s", "ordine_id": "a", "numero": 1, "data": None, "totale": D(400)}],
                         atti={"b": [{"importo_progressivo": "1.234,50", "importo_pagamento": "1.200,00"}]},
                         revisioni=[{"ordine_id": "a", "importo": D(30)}, {"ordine_id": None, "importo": D(-10)}])  # fmt: skip
        a = Q.avanzamento(s)
        self.assertEqual((a["contabilizzato"], a["liquidato"], a["fatturato"], a["revisione_prezzi"]), (D("1634.50"), D(1200), None, D(20)))
        self.assertEqual((Q.avanzamento(s, "a")["contabilizzato"], Q.avanzamento(s, "a")["affidato"], Q.avanzamento(s, "b")["fonti"]["contabilizzato"]),
                         (D(400), D(1000), "atti contabili di AURA o importi a mano"))  # fmt: skip
        # anticipazione 20.000 recuperata per 8.000 nel SAL 1: certificato 40.000 - 200 - 8.000
        s = caso(sal=[{"id": "s1", "ordine_id": None, "numero": 1, "data": None, "totale": D(40000)}],
                 certificati=[certificato(1, 31800, 200, 200, recupero_anticipazione=D(8000))],
                 quote=[quota("ANT", 20000, tipo="TD02"), quota("F1", 31800, certificato="c1")])  # fmt: skip
        a = Q.avanzamento(s)
        self.assertEqual((a["fatturato"], a["residui"]["da_fatturare"]), (D(51800), D(0)))
        self.assertEqual((esiti(s)["certificati"], esiti(s)["fatture_senza"]), ("ok", "ok"))

    def test_accordo_quadro_e_vuoto(self):
        s = Q.Situazione(contratto={"importo": D(1000), "accordo_quadro": True}, applicativi=[{"codice": "x", "importo": D(700)}, {"codice": "y", "importo": D(400)}])
        v = next(x for x in Q.quadratura(s) if x["codice"] == "accordo")
        self.assertEqual((v["esito"], v["differenza"]), ("errore", D("100.00")))
        s = Q.Situazione(contratto={"importo": None, "accordo_quadro": False})
        self.assertEqual(Q.semaforo(Q.quadratura(s)), "non_verificabile")
        self.assertIsNone(Q.avanzamento(s)["residui"]["da_fatturare"])
        i = Q.Situazione(contratto={"importo": None, "accordo_quadro": False}, quadri=[quadro("iniziale", [voce("A1", 1000, True), voce("B1", 60), voce("B5", 60), voce("A4", 30)])])
        self.assertEqual((esiti(i)["imprevisti"], esiti(i)["mitigazione"]), ("attenzione", "attenzione"))  # 12% e 2,6%
        i.quadri[0]["voci"][1]["importo"] = D(20)
        self.assertEqual(esiti(i)["imprevisti"], "ok")


if __name__ == "__main__":
    unittest.main()
