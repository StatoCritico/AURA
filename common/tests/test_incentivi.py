"""Incentivi tecnici: fondo, riduzioni, quote, limite individuale, regole delle righe, migrazione, persone fuori dalla Chat AI (dati inventati)."""

from __future__ import annotations

import re
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as X

import common.patrimonio.modelli  # noqa: F401
from common import chat_dati
from common.incentivi import analisi as A
from common.incentivi import calcoli as C
from common.incentivi import modelli as M
from common.incentivi import norme as N
from common.macro import sicurezza as S

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql" / "0243_incentivi.sql"
REG = X(**N.PROVA["regolamento"], soglia_minima=None)
FASCE = [X(oltre=a, fino=b, aliquota=x) for s, a, b, x in N.PROVA["aliquote"] if s == N.LAVORI]
TAGLI = [X(causa=c, oltre=a, fino=b, riduzione=x) for c, a, b, x in N.PROVA["riduzioni"]]
OGGI = date(2026, 12, 31)


def calcola(base, **k):
    return C.calcola(base, k.pop("regolamento", REG), k.pop("fasce", FASCE), TAGLI, avvio=OGGI, **k)


class Conti(unittest.TestCase):
    def test_esempio(self):
        f = calcola(D(500_000))
        self.assertEqual((f.fondo, f.personale, f.innovazione, f.ripartibile, f.aliquota), (D(10_000), D(8_000), D(2_000), D(8_000), D("2.000")))

    def test_scaglioni_e_importo_intero(self):
        self.assertEqual(calcola(D(1_500_000)).fondo, D(29_000))  # 20.000 + 1,8% di 500.000
        self.assertEqual(calcola(D(1_500_000), regolamento=X(**{**vars(REG), "calcolo": M.INTERO})).fondo, D(27_000))
        self.assertIn("non coprono", calcola(D(1_500_000), fasce=FASCE[:1]).motivo)
        self.assertEqual(calcola(D(1000), fasce=[X(oltre=D(0), fino=None, aliquota=D(3))]).fondo, D(20))  # mai oltre il 2%

    def test_riduzioni_e_fondi_vincolati(self):
        f = calcola(D(500_000), ritardo=D(25), aumento=D(5), vincolato=True)
        self.assertEqual((f.riduzione, f.ripartibile, f.innovazione), (D(30), D(5_600), D(0)))
        self.assertEqual(C.riduzione(TAGLI, D(20), None), D(10))
        self.assertIn("base di gara", calcola(None).motivo)

    def test_quote(self):
        self.assertEqual(C.quota(D(8000), D(30), D(100)), D("2400.00"))
        self.assertEqual(C.quota(D(8000), D(30), D(50), D(80)), D("960.00"))
        for costo in (D("2400"), D("0.07"), D("1234.56")):
            lordo, oneri, irap = C.scomponi(costo, D("23.8"), D("8.5"))
            self.assertLessEqual(lordo + oneri + irap, costo)
            self.assertLess(costo - lordo - oneri - irap, D("0.05"))

    def test_limite(self):
        riga = X(importo=D(30_000), altri_incentivi=D(5_000), dichiara_verificato=None)
        self.assertEqual(C.limite(D(10_000), riga, bim=False, anno=2026), (C.OK, D(30_000)))
        self.assertEqual(C.limite(D(20_000), riga, bim=False, anno=2026)[0], C.VICINO)
        self.assertEqual(C.limite(D(26_000), riga, bim=False, anno=2026)[0], C.OLTRE)
        self.assertEqual(C.limite(D(26_000), riga, bim=True, anno=2026), (C.VICINO, D(34_500)))
        self.assertEqual(C.limite(D(1), X(importo=None, dichiara_verificato=True), bim=False, anno=2026)[0], C.OK)
        self.assertEqual(C.limite(D(1), None, bim=False, anno=2026)[0], C.DA_VERIFICARE)


class Regole(unittest.TestCase):
    def test_valori_di_prova(self):
        for settore, quote in N.PROVA["funzioni"].items():
            self.assertEqual(sum(quote.values()), 100, settore)
            self.assertLessEqual(set(quote), set(N.FUNZIONI))
        self.assertIn("da sostituire", N.PROVA["regolamento"]["nome"])

    def test_quale_codice(self):
        def contratto(**k):
            return X(**{"anno": 2024, "determina_data": None, "data_inizio": None, "data_avvio_procedura": None, "codice_appalti_id": None, **k})

        self.assertEqual(A.avvio(contratto(data_avvio_procedura=date(2023, 6, 30)), None, {}), (None, A.VECCHIO))
        self.assertEqual(A.avvio(contratto(), date(2023, 7, 1), {})[0], date(2023, 7, 1))
        self.assertEqual(A.avvio(contratto(codice_appalti_id=1), None, {1: "50/2016"})[1], A.VECCHIO)
        self.assertEqual(A.avvio(contratto(codice_appalti_id=2, determina_data=date(2024, 5, 1)), None, {2: "36/2023"})[0], date(2024, 5, 1))
        self.assertIn("indica la data", A.avvio(contratto(), None, {})[1])
        self.assertEqual(A.avvio(contratto(anno=2022), None, {})[1], A.VECCHIO)

    def test_dirigenti(self):
        capo = X(dirigente=True)
        self.assertIsNone(A.controllo_dirigente(capo, date(2025, 1, 1), date(2025, 6, 1)))
        self.assertIsNotNone(A.controllo_dirigente(capo, date(2024, 5, 1), date(2025, 6, 1)))
        self.assertIsNotNone(A.controllo_dirigente(capo, None, date(2025, 6, 1)))
        self.assertIsNone(A.controllo_dirigente(X(dirigente=False), None, None))

    def test_persone_mai_in_chat_e_attestazione_a_mano(self):
        self.assertFalse(set(M.CON_PERSONE) & set(chat_dati.CATALOGO))
        for nome in ("attesta", "annulla_attestazione"):
            self.assertEqual(S.classe(f"incentivi.{nome}", "POST"), S.A_MANO)
        self.assertEqual(S.classe("incentivi.crea_prospetto", "POST"), S.CONFERMA)
        self.assertTrue(S.dichiarazioni_in({"dichiara_verificato": True}))  # il limite verificato non lo scrive una macro


class Migrazione(unittest.TestCase):
    def test_colonne_come_i_modelli(self):
        sql = SQL.read_text(encoding="utf-8")
        for t in M.TABELLE.values():
            nome = t.modello.__tablename__
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {nome} \((.*?)\n\) ENGINE", sql, re.S)[1]
            self.assertEqual({c.name for c in t.modello.__table__.columns}, {x[1] for x in re.finditer(r"^  ([a-z_0-9]+) [A-Z]", corpo, re.M)}, nome)


if __name__ == "__main__":
    unittest.main()
