"""Cruscotto: regole dei semafori, letture a blocchi con 500 contratti. Dati inventati.
    python3 -m unittest common.tests.test_cruscotto
"""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import common.patrimonio.modelli  # noqa: F401
from common.contabilita.modelli import Fattura, PagamentoFattura, QuotaFattura, Sal
from common.contratti.modelli import OrdineLavoro
from common.cruscotto import dati as D
from common.cruscotto import regole as R
from common.cruscotto.base import DOCUMENTI, GIALLO, NON_VALUTABILE, ROSSO, VERDE, Segnale
from common.dati_ente import prova
from common.dati_ente.modelli import Contratto
from common.models import Base, Ente
from common.procedimento.modelli import ProcedimentoVoce

OGGI = date(2026, 12, 31)
LIMITI = R.soglie()


def av(**k):
    d = dict.fromkeys(("affidato", "aggiornato", "contabilizzato", "certificato", "fatturato", "revisione_prezzi", "varianti")) | {"affidato": 100, "aggiornato": 100, "varianti": 0} | k
    return {x: None if v is None else Decimal(v) for x, v in d.items()}


class Regole(unittest.TestCase):
    def test_tempi(self):
        def t(stato="esecuzione", fine=None, ultimazione=None):
            return R.tempi(stato, fine, ultimazione, OGGI, 60).livello

        self.assertEqual(t(), NON_VALUTABILE)
        self.assertEqual(t(fine=OGGI - timedelta(days=1)), ROSSO)
        self.assertEqual([t(fine=OGGI), t(fine=OGGI + timedelta(days=60)), t(fine=OGGI + timedelta(days=61))], [GIALLO, GIALLO, VERDE])
        self.assertEqual([t(fine=OGGI, ultimazione=OGGI), t(fine=OGGI - timedelta(days=9), ultimazione=OGGI), t(ultimazione=OGGI)], [VERDE, GIALLO, NON_VALUTABILE])
        self.assertEqual([t("collaudo", OGGI - timedelta(days=9)), t("sospensione", OGGI + timedelta(days=300))], [NON_VALUTABILE, GIALLO])
        # esempio del cronoprogramma: 180 giorni, sospensione di 20, proroga di 30
        self.assertEqual(R.fine_contratto(date(2026, 8, 28), inizio=date(2026, 3, 1), durata=180, sospensione=20, proroga=30), date(2026, 10, 17))
        self.assertIsNone(R.fine_contratto(None, durata=10))

    def test_costi(self):
        def c(**k):
            return R.costi(av(**k), LIMITI).livello

        self.assertEqual([c(affidato=None), c(), c(affidato=0)], [NON_VALUTABILE] * 3)
        self.assertEqual(c(contabilizzato=50), VERDE)
        self.assertEqual([c(varianti=10, aggiornato=110), c(varianti=11, aggiornato=111), c(varianti=20, aggiornato=120), c(varianti=21, aggiornato=121)], [VERDE, GIALLO, GIALLO, ROSSO])
        self.assertEqual([c(contabilizzato=101), c(contabilizzato=102), c(fatturato=105, revisione_prezzi=5), c(fatturato=107, revisione_prezzi=5)], [VERDE, ROSSO, VERDE, ROSSO])

    def test_soglie_e_unione(self):
        self.assertEqual(R.soglie({"giorni_preavviso": 30, "modifiche_giallo": "x", "modifiche_rosso": 9999}), {**LIMITI, "giorni_preavviso": 30})
        self.assertEqual(R.unisci([], DOCUMENTI)["livello"], NON_VALUTABILE)
        v, n = Segnale(DOCUMENTI, VERDE, "ok"), Segnale(DOCUMENTI, NON_VALUTABILE, "boh")
        self.assertEqual([R.unisci([v], DOCUMENTI)["livello"], R.unisci([v, n], DOCUMENTI)["livello"]], [VERDE, NON_VALUTABILE])
        self.assertEqual(R.unisci([v, Segnale(DOCUMENTI, ROSSO, "Polizza scaduta", "contratti.garanzie"), n], DOCUMENTI),
                         {"livello": ROSSO, "motivo": "Polizza scaduta", "voce": "contratti.garanzie"})  # fmt: skip
        self.assertEqual(R.documenti_di_base({"stato": "gara"}), [])
        self.assertEqual(R.documenti_di_base({"stato": "esecuzione", "cig": ["X"], "rup_email": "a"})[0].motivo, "Manca: determina di affidamento")


class Letture(unittest.TestCase):
    def test_500_contratti_a_blocchi(self):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/x.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                await prova.prepara(motore)
                sessioni = async_sessionmaker(motore, expire_on_commit=False)
                async with sessioni() as s:
                    ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
                    s.add(ente)
                    await s.flush()
                    s.add_all(Contratto(id=10_000 + i, anno=2000 + i // 90, categoria="L", sigla_operatore="XX", oggetto_breve=f"Lavoro {i}", titolo=f"Lavoro di prova {i}", stato="esecuzione",
                                        importo=Decimal(1000), data_fine=OGGI + timedelta(days=i - 100), cig=f"T{i:09d}") for i in range(500))  # fmt: skip
                    await s.flush()
                    for i in range(500):
                        s.add_all([Sal(ente_id=ente.id, contratto_id=10_000 + i, numero=1, totale=Decimal(500)),
                                   Fattura(id=f"f{i}", ente_id=ente.id, chiave=f"k{i}", numero=str(i), segno=1, imponibile=Decimal(400), netto_a_pagare=Decimal(400), stato="pagata", origine="xml", da_confermare=False),
                                   QuotaFattura(fattura_id=f"f{i}", contratto_id=10_000 + i, imponibile=Decimal(400)), PagamentoFattura(fattura_id=f"f{i}", importo=Decimal(400), riferimento="1"),
                                   OrdineLavoro(ente_id=ente.id, contratto_id=10_000 + i, numero=1, sede_id=9 if i % 2 else 50),
                                   ProcedimentoVoce(ente_id=ente.id, contratto_id=str(10_000 + i), tipo="variante", importo=Decimal(150))])  # fmt: skip
                    await s.commit()
                n = 0

                def conta(*_):
                    nonlocal n
                    n += 1

                event.listen(motore.sync_engine, "before_cursor_execute", conta)
                da = time.monotonic()
                x = await D.leggi(sessioni, ente.id)
                durata = time.monotonic() - da
                print(f"\n{len(x.contratti)} contratti: {n} interrogazioni, {durata:.2f} s")
                self.assertGreaterEqual(len(x.contratti), 500)
                self.assertLess(n, 120)  # non una per contratto
                self.assertLess(durata, 20)
                da = time.monotonic()
                righe = [r for r in D.con_semafori(x.contratti, LIMITI, OGGI) if r["id"] >= 10_000]
                self.assertLess(time.monotonic() - da, 3)
                i = D.indicatori(righe)
                self.assertEqual((i["contratti"], i["importo"], i["contabilizzato"], i["pagato"], i["in_ritardo"]), (500, 575_000, 250_000, 200_000, 100))
                self.assertEqual(i["semafori"]["costi"][GIALLO], 500)  # modifiche al 15%
                self.assertEqual(i["semafori"]["documenti"][VERDE], 0)  # nessuna garanzia: mai verde
                self.assertEqual(len(D.filtra(righe, {"sede": "50"})), 250)
                self.assertEqual(len(D.filtra(righe, {"semaforo": "tempi:rosso", "ambito": "1"})), 50)
                self.assertEqual(len(D.filtra(righe, {"q": "prova 499"})), 1)
                self.assertEqual([v["valore"] for v in D.scelte(righe)["sede"]], ["9", "50"] if D.scelte(righe)["sede"][0]["valore"] == "9" else ["50", "9"])
                await motore.dispose()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
