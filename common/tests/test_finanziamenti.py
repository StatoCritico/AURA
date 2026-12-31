"""Finanziamenti: impegnato, liquidato, fonte delle fatture, avvisi, rendicontazione, migrazione (dati inventati)."""

from __future__ import annotations

import re
import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as X

import common.patrimonio.modelli  # noqa: F401
from common.contabilita.quadro import Situazione
from common.finanziamenti import analisi as A
from common.finanziamenti import modelli as M

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql" / "0240_finanziamenti.sql"
OGGI = date(2026, 12, 31)


def fattura(n, contratto=1, imponibile=1000, iva=220, stato="liquidata", **k):
    return {"id": f"q{n}", "fattura_id": f"f{n}", "contratto_id": contratto, "ordine_id": None, "certificato_id": None, "imponibile": D(imponibile), "iva": iva if iva is None else D(iva),
            "numero": str(n), "data": OGGI, "segno": 1, "stato": stato, "da_confermare": False, "netto_a_pagare": D(imponibile), "pagato": D(0), "fornitore": "Impresa Prova", **k}  # fmt: skip


def dati(*fonti, quote=(), importo=100_000, stato="esecuzione", iva=22, **k) -> A.Dati:
    """Un contratto da [importo] con le [fonti] (id, assegnato, quota)."""
    d = A.Dati(OGGI)
    for i, assegnato, quota in fonti:
        d.finanziamenti[i] = M.Finanziamento(id=i, nome=f"Fondo {i}", fonte="Stato", importo=None if assegnato is None else D(assegnato), iva=M.IVA_ESCLUSA, stato=M.ASSEGNATO, **k)
        d.riparti.append(M.Riparto(id=i, finanziamento_id=i, contratto_id=1, importo=None if quota is None else D(quota)))
    d.contratti[1] = X(id=1, codice="26L01", titolo="Lavori", stato=stato, determina_numero=None, determina_data=None)
    c = {"id": 1, "codice": "26L01", "importo": D(importo), "iva_percentuale": D(iva) if iva is not None else None, "cig": ["B000000001"], "cup": []}
    d.situazioni[1] = Situazione(contratto=c, quote=list(quote))
    return d


class Conti(unittest.TestCase):
    def test_una_fonte(self):
        d = dati((1, 120_000, None), quote=[fattura(1), fattura(2, stato="pagata", pagato=D(1000)), fattura(3, stato="ricevuta"), fattura(4, stato="rifiutata")])
        r = A.quadro(d)[0]
        self.assertEqual((r["ripartito"], r["impegnato"], r["liquidato"], r["pagato"], r["residuo"]), (D(100_000), D(100_000), D(2000), D(1000), D(20_000)))

    def test_iva_compresa(self):
        d = dati((1, 150_000, None), quote=[fattura(1), fattura(2, iva=None)])
        d.finanziamenti[1].iva = M.IVA_COMPRESA
        r = A.contratti(d)[0]
        self.assertEqual((r["costo"], r["liquidato"]), (D(122_000), D(2440)))
        d.situazioni[1].contratto["iva_percentuale"] = None
        self.assertIn("aliquota IVA", A.contratti(d)[0]["note"])

    def test_due_fonti(self):
        d = dati((1, 60_000, 60_000), (2, 60_000, 60_000), quote=[fattura(1), fattura(2)])
        self.assertEqual([r["impegnato"] for r in A.contratti(d)], [D(50_000), D(50_000)])  # il contratto costa meno delle quote
        self.assertEqual(len(A.fatture(d, senza_fonte=True)), 2)
        self.assertEqual({r["liquidato"] for r in A.contratti(d)}, {D(0)})
        d.scelte[("f1", 1)] = 2
        self.assertEqual([r["liquidato"] for r in A.contratti(d)], [D(0), D(1000)])
        tipi = [a["controllo"] for a in A.avvisi(d)]
        self.assertEqual((tipi.count("Fattura senza fonte"), tipi.count("Quote oltre il contratto")), (1, 1))

    def test_non_affidato(self):
        self.assertEqual(A.quadro(dati((1, 120_000, 50_000), stato="gara"))[0]["impegnato"], 0)

    def test_avvisi(self):
        d = dati((1, 80_000, 100_000), cup="J91B25000010005")
        d.situazioni[1].contratto["cup"] = ["J91B25000010006"]
        d.scadenze = [M.Termine(id=1, finanziamento_id=1, tipo=M.IMPEGNO, data=OGGI - timedelta(3)), M.Termine(id=2, finanziamento_id=1, tipo=M.SPESA, data=OGGI + timedelta(400)),
                      M.Termine(id=3, finanziamento_id=1, tipo=M.SPESA, data=OGGI + timedelta(20), fatto_il=OGGI)]  # fmt: skip
        a = {x["controllo"]: x for x in A.avvisi(d)}
        self.assertEqual(set(a), {"Riparto oltre l'assegnato", "Termine di impegno", "CUP diverso"})
        self.assertIn("scaduto da 3 giorni", a["Termine di impegno"]["dettaglio"])
        self.assertEqual([s.id for s in A.in_scadenza(d, 30)], [1])

    def test_rendicontazione(self):
        d = dati((1, 120_000, None), quote=[fattura(1), fattura(2, stato="pagata", pagato=D(1000))])
        d.pagamenti = {"f2": [X(riferimento="77", data=OGGI, importo=D(1000))]}
        d.situazioni[1].sal = [{"id": "s1", "ordine_id": None, "numero": 1, "data": OGGI, "totale": D(5000)}]
        d.documenti = [M.DocumentoRichiesto(id=1, finanziamento_id=1, documento="Collaudo", quando=M.OGNI_CONTRATTO)]
        manca = [(r["documento"], r["estremi"]) for r in A.rendicontazione(d, 1) if r["esito"] == A.MANCA]
        for x in (("Certificato di pagamento", "del SAL n. 1"), ("Pagamento", "della fattura n. 1"), ("Collaudo", ""), ("CUP", ""), ("Determina", "")):
            self.assertIn(x, manca)
        self.assertNotIn("CIG", [x[0] for x in manca])

    def test_fonte_dal_testo(self):
        self.assertEqual([A.fonte_da(x) for x in ("PNRR M6", "Stato/Regione", "Regione", "fondi di manutenzione", "Que serà", None)],
                         ["Unione europea", "Stato", "Regione", "Azienda", "Altro", "Altro"])  # fmt: skip


class Migrazione(unittest.TestCase):
    def test_colonne_come_i_modelli(self):
        sql = SQL.read_text(encoding="utf-8")
        for m in (*(t.modello for t in M.TABELLE.values()), M.FonteFattura):
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {m.__tablename__} \((.*?)\n\) ENGINE", sql, re.S)[1]
            self.assertEqual({c.name for c in m.__table__.columns}, {x[1] for x in re.finditer(r"^  ([a-z_0-9]+) [A-Z]", corpo, re.M)}, m.__tablename__)


if __name__ == "__main__":
    unittest.main()
