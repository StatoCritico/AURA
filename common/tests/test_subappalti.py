"""Subappalti: termini dell'art. 119, somme, controlli, scadenze, lettere (dati inventati)."""

from __future__ import annotations

import re
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as N

from common.modelli import DatiBozza, Valutazione, leggi_modello
from common.pacchetti import da_cartella, leggi_pacchetto
from common.subappalti import analisi as A
from common.subappalti import documenti as DOC
from common.subappalti import norme as R
from common.subappalti import registro
from common.subappalti.modelli import Subappalto, TipoDocumento
from common.energia.registro import RegolaViolata

RADICE = Path(__file__).resolve().parents[2]
CARTELLA = RADICE / "pacchetto" / "aura_subappalti"
OGGI = date(2026, 5, 14)
CONTRATTO = N(id=7, codice="26L99", oggetto_breve="Tetto di prova", titolo="", importo=D(8_000_000), data_avvio_procedura=date(2025, 1, 10), anno=2025)


def riga(id_=1, **k) -> Subappalto:
    return Subappalto(**{"id": id_, "contratto_id": 7, "contratto": "26L99", "impresa": "Prova srl", "tipo": R.SUBAPPALTO, "stato": R.DA_ISTRUIRE,
                         "importo": D(40_000), "data_istanza": date(2026, 5, 4), **k})  # fmt: skip


def dati(*righe, documenti=None, contratto=CONTRATTO) -> A.Dati:
    tipi = [TipoDocumento(id=i, nome=n, momento=m, per_tipo=p, obbligatorio=o) for i, (n, m, p, o, _) in enumerate(R.DOCUMENTI_INIZIALI, 1)]
    return A.Dati(OGGI, righe=list(righe), contratti={7: contratto}, tipi=tipi, documenti=documenti or {})


class Termini(unittest.TestCase):
    def fine(self, contratto=CONTRATTO, **k):
        return A.termine(riga(**k), contratto, OGGI)

    def test_quindici_o_trenta(self):
        t = self.fine()
        self.assertEqual((t["scadenza"], t["rimasti"]), (date(2026, 5, 19), 5))  # l'esempio della descrizione
        self.assertEqual(self.fine(importo=D(150_000))["giorni"], 15)  # sotto il 2% di 8 milioni
        self.assertEqual(self.fine(importo=D(160_000))["scadenza"], date(2026, 6, 3))
        self.assertEqual(self.fine(importo=D(99_999.99), contratto=N(**{**vars(CONTRATTO), "importo": D(200_000)}))["giorni"], 15)
        self.assertEqual(self.fine(importo=D(100_000), contratto=N(**{**vars(CONTRATTO), "importo": D(200_000)}))["giorni"], 30)
        self.assertEqual(self.fine(importo=None)["giorni"], 15)  # prudente

    def test_proroga_e_sospensione(self):
        t = self.fine(proroga_giorni=15, sospeso_dal=date(2026, 5, 6), sospeso_al=date(2026, 5, 16))
        self.assertEqual(t["scadenza"], date(2026, 6, 13))  # sabato: non si sposta
        t = self.fine(sospeso_dal=date(2026, 5, 6))
        self.assertTrue(t["sospeso"] and t["scadenza"] is None)
        self.assertIn("supera 30 giorni", self.fine(sospeso_dal=date(2026, 5, 6), sospeso_al=date(2026, 6, 20))["nota"])

    def test_senza_termine(self):
        self.assertIsNone(self.fine(tipo=R.SUBAFFIDAMENTO)["scadenza"])
        vecchio = N(**{**vars(CONTRATTO), "data_avvio_procedura": date(2023, 6, 30)})
        self.assertEqual(self.fine(contratto=vecchio)["nota"], A.NON_CALCOLATE)
        self.assertEqual(self.fine(contratto=N(**{**vars(CONTRATTO), "data_avvio_procedura": None, "anno": 2022}))["nota"], A.NON_CALCOLATE)
        self.assertIn("ipotizzato", self.fine(contratto=N(**{**vars(CONTRATTO), "data_avvio_procedura": None, "anno": 2023}))["nota"])


class Regole(unittest.IsolatedAsyncioTestCase):
    def test_natura(self):
        c = N(**{**vars(CONTRATTO), "importo": D(1_000_000)})
        prova = lambda **k: A.verifica_tipo(riga(**k), c)  # noqa: E731
        self.assertIn("va autorizzato", prova(tipo=R.SUBAFFIDAMENTO, natura=R.PRESTAZIONI))
        self.assertIn("va autorizzato", prova(tipo=R.SUBAFFIDAMENTO, natura=R.POSA_NOLO, manodopera=D(21_000)))
        self.assertIn("scrivi la manodopera", prova(tipo=R.SUBAFFIDAMENTO, natura=R.POSA_NOLO))
        self.assertIsNone(prova(tipo=R.SUBAFFIDAMENTO, natura=R.POSA_NOLO, manodopera=D(20_000)))  # 50%, non oltre
        self.assertIn("basta la comunicazione", prova(natura=R.POSA_NOLO, importo=D(20_000), manodopera=D(15_000)))  # 2%, non oltre

    async def test_prima_di_salvare(self):
        for sbagliati in ({"proroga_giorni": 10}, {"sospeso_al": OGGI}, {"sospeso_dal": date(2026, 5, 6)}, {"data_atto": date(2026, 5, 1)},
                          {"sicurezza": D(50_000)}, {"data_istanza": date(2999, 1, 1)}):  # fmt: skip
            with self.subTest(sbagliati), self.assertRaises(RegolaViolata):
                await registro.prepara(_Vuota(), "subappalti", dict(sbagliati), riga(impresa_cf="1"))
        with self.assertRaises(RegolaViolata):  # la proroga è una sola
            await registro.prepara(_Vuota(), "subappalti", {"proroga_giorni": 20}, riga(impresa_cf="1", proroga_giorni=10, proroga_motivo="Verifiche"))


class _Vuota:
    async def execute(self, *_):
        return self

    def all(self):
        return []


class Rapporti(unittest.TestCase):
    def test_somme(self):
        d = dati(riga(1, stato=R.AUTORIZZATO, categoria="OG1", dimensione=R.MICRO, importo=D(100_000)), riga(2, stato=R.SILENZIO, categoria="OS28", importo=D(300_000)),
                 riga(3, stato=R.AUTORIZZATO, tipo=R.CASCATA, importo=D(50_000)), riga(4), riga(5, stato=R.NEGATO))  # fmt: skip
        righe = {r["voce"]: r for r in A.somme(d)}
        self.assertEqual(list(righe), ["Subappalti, totale", "Categoria OG1", "Categoria OS28", "A cascata, già compresi nei subappalti"])
        tot = righe["Subappalti, totale"]
        self.assertEqual((tot["importo"], tot["quota"], tot["pmi_quota"]), (D(400_000), D("5.00"), D("25.00")))

    def test_controlli_e_pagamenti(self):
        doc = {i: N(id=i, tipo_id=i, scadenza=None) for i in range(1, 11)}
        d = dati(riga(1, stato=R.AUTORIZZATO, dimensione=R.MICRO, data_atto=OGGI), riga(2, stato=R.AUTORIZZATO, pagamento_diretto=False), documenti={1: doc})
        gravi = [r["id"] for r in A.controlli(d) if r["controllo"] == "Documenti prima del pagamento"]
        self.assertEqual(gravi, [2])
        doc[10] = N(id=10, tipo_id=10, scadenza=date(2026, 5, 1))
        (p,) = A.pagamenti(d, 7)
        self.assertEqual((p["nome"], p["manca"]), ("Prova srl", ["DURC del subappaltatore (scaduto il 01/05/2026)"]))

    def test_istanze(self):
        d = dati(riga(1), riga(2, data_istanza=date(2026, 4, 1)), riga(3, sospeso_dal=date(2026, 5, 6)), riga(4, stato=R.AUTORIZZATO))
        righe = A.istanze(d)
        self.assertEqual([r["id"] for r in righe], [2, 1, 3])
        self.assertIn("silenzio-assenso", righe[0]["esito"])
        self.assertIn("Contratto di subappalto", righe[1]["manca"])
        self.assertNotIn("DURC", righe[1]["manca"])


class Documenti(unittest.TestCase):
    def test_pacchetto_e_lettere(self):
        p = leggi_pacchetto(da_cartella(CARTELLA))
        modelli = {m.d.codice: m for m in (leggi_modello(f.read_text(encoding="utf-8")) for f in sorted((CARTELLA / "modelli").glob("*.yaml")))}
        self.assertEqual({o.codice for o in p.oggetti}, set(DOC.DOCUMENTI))
        self.assertEqual(set(modelli), set(DOC.DOCUMENTI))
        s = riga(lavorazioni="Lattoneria", categoria="OG1")
        for codice, m in modelli.items():
            with self.subTest(codice):
                v = DOC.compila(m.d.model_dump(), dati(s), s)
                self.assertLessEqual(set(v), set(m.d.campi))
                val = Valutazione(m, DatiBozza(risposte={}, valori=v))
                self.assertEqual({n: e for n in v if (e := val.campo(n)["errore"])}, {})
                self.assertNotIn("{{", val.testo())
                self.assertIn("Prova srl", val.testo())
        self.assertIn("- Contratto di subappalto;", Valutazione(modelli["SUBAPPALTI_INTEGRAZIONE"], DatiBozza(
            risposte={}, valori=DOC.compila(modelli["SUBAPPALTI_INTEGRAZIONE"].d.model_dump(), dati(s), s))).testo())  # fmt: skip

    def test_migrazione(self):
        """La migrazione ha le colonne dei modelli e lo stesso elenco iniziale di documenti."""
        sql = (RADICE / "deploy/k8s/sql/0242_subappalti.sql").read_text(encoding="utf-8")
        from common.subappalti.modelli import TABELLE

        for nome, t in TABELLE.items():
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {nome} \((.*?)\n\) ENGINE", sql, re.S)[1]
            colonne = set(re.findall(r"^  ([a-z_]+) [A-Z]", corpo, re.M)) - {"PRIMARY", "KEY"}
            self.assertEqual(colonne, {c.name for c in t.modello.__table__.columns}, nome)
        for n, momento, per, _, norma in R.DOCUMENTI_INIZIALI:
            self.assertIn(", ".join(f"'{x}'" for x in (n, momento, per)) if n != R.DOCUMENTI_INIZIALI[0][0] else f"'{n}' AS nome", sql)
            self.assertIn(norma.replace("'", "''"), sql)


if __name__ == "__main__":
    unittest.main()
