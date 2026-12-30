"""Affitti: rate, scadenze, ISTAT, interessi, indagini, colonne della migrazione (dati inventati)."""

from __future__ import annotations

import re
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import common.patrimonio.modelli  # noqa: F401
from common.affitti import analisi as A
from common.affitti import calcoli as C
from common.affitti import modelli as M
from common.affitti import registro as R
from common.dati_ente import prova

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql" / "0200_affitti.sql"
OGGI = date(2026, 12, 23)


def attiva(**k):
    base = {"id": 1, "sede_id": 9, "controparte": "Rossi srl", "tipo": M.USO_DIVERSO, "stato": M.IN_CORSO, "data_decorrenza": date(2023, 3, 1),
            "data_scadenza": date(2029, 2, 28), "canone_annuo": D(12000), "periodicita": "Trimestrale"}  # fmt: skip
    return M.LocazioneAttiva(**{**base, **k})


class Calcoli(unittest.TestCase):
    def test_date(self):
        self.assertEqual(C.piu_mesi(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(C.piu_mesi(date(2024, 2, 29), -12), date(2023, 2, 28))
        self.assertEqual(C.ricorrenza(date(2024, 2, 29), date(2027, 2, 27)), date(2026, 2, 28))
        self.assertEqual(C.ricorrenza(date(2024, 2, 29), date(2028, 2, 29)), date(2028, 2, 29))
        self.assertEqual(C.ricorrenza(date(2027, 5, 1), OGGI), date(2027, 5, 1))  # non ancora iniziato

    def test_scadenza_e_disdetta(self):
        c = attiva(data_scadenza=date(2020, 2, 29), rinnovo=M.TACITO, rinnovo_anni=6)
        self.assertEqual(C.scadenza_effettiva(c, OGGI), date(2032, 2, 29))
        self.assertEqual(C.termine_disdetta(c, OGGI), date(2031, 2, 28))
        c.data_disdetta = date(2019, 1, 1)
        self.assertEqual((C.scadenza_effettiva(c, OGGI), C.termine_disdetta(c, OGGI)), (date(2020, 2, 29), None))
        self.assertIsNone(C.termine_disdetta(attiva(), OGGI))  # senza rinnovo tacito non serve

    def test_rate(self):
        r = C.rate(attiva(aliquota_iva=D(22)), 2026, OGGI)
        self.assertEqual([x["periodo_dal"].month for x in r], [3, 6, 9, 12])
        self.assertEqual((r[0]["importo"], r[0]["scadenza"], r[3]["periodo_al"]), (D("3660.00"), date(2026, 3, 5), date(2027, 2, 28)))
        ultima = C.rate(attiva(data_scadenza=date(2027, 4, 15)), 2027, OGGI)  # 46 giorni su 92
        self.assertEqual([(x["periodo_al"], x["importo"]) for x in ultima], [(date(2027, 4, 15), D("1500.00"))])
        self.assertEqual(C.rate(attiva(data_scadenza=date(2025, 2, 28)), 2026, OGGI), [])
        tacito = attiva(data_scadenza=date(2026, 2, 28), rinnovo=M.TACITO, rinnovo_anni=6)
        self.assertEqual(len(C.rate(tacito, 2026, date(2026, 1, 10))), 4)  # anche dopo la scadenza che si rinnova
        self.assertEqual(sum(x["importo"] for x in C.rate(attiva(periodicita="Mensile", canone_annuo=D(1000)), 2026, OGGI)), D("999.96"))
        self.assertEqual(C.rate(attiva(data_decorrenza=date(2026, 1, 31), periodicita="Mensile"), 2026, OGGI)[1]["periodo_dal"], date(2026, 2, 28))

    def test_interessi(self):
        tassi = {2025: D(2), 2026: D("1.6")}
        self.assertEqual(C.interessi(D(10000), date(2025, 12, 31), date(2026, 12, 31), tassi), (D("160.00"), []))
        self.assertEqual(C.interessi(D(10000), date(2024, 12, 31), date(2026, 12, 31), tassi), (D("360.00"), []))
        self.assertEqual(C.interessi(D(10000), date(2023, 12, 31), date(2025, 12, 31), tassi), (D("200.00"), [2024]))

    def test_istat(self):
        c = attiva(istat_percentuale=D(75), data_decorrenza=date(2024, 12, 1), ultimo_aggiornamento=date(2025, 12, 1))
        p = C.istat(c, {(2026, 10): D("5.4")}, OGGI)
        self.assertEqual((p["stato"], p["indice"], p["canone_dopo"], p["avvisi"]), ("da_applicare", "2026-10", D("12486.00"), []))
        self.assertEqual(C.istat(c, {}, OGGI)["stato"], "manca_indice")
        self.assertEqual(C.istat(c, {(2026, 10): D(-1)}, OGGI)["canone_dopo"], D(12000))
        c.istat_mese = 12  # il mese della ricorrenza non è ancora uscito: quello dell'anno prima
        self.assertEqual(C.istat(c, {}, OGGI)["indice"], "2025-12")
        c.ultimo_aggiornamento = date(2026, 12, 1)
        self.assertIsNone(C.istat(c, {}, OGGI))
        self.assertIsNone(C.istat(attiva(istat_percentuale=D(75), data_decorrenza=date(2026, 5, 1)), {}, OGGI))  # primo anno
        finito = attiva(istat_percentuale=D(75), data_decorrenza=date(2020, 12, 1), data_scadenza=date(2026, 11, 30), ultimo_aggiornamento=date(2025, 12, 1))
        self.assertIsNone(C.istat(finito, {(2026, 10): D(5)}, OGGI))
        self.assertEqual(len(C.istat(attiva(istat_percentuale=D(100)), {}, OGGI)["avvisi"]), 2)


class SulDatabase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(self.motore)
        async with self.motore.begin() as c:
            await c.run_sync(lambda x: [t.modello.__table__.create(x, checkfirst=True) for t in M.TABELLE.values()])

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def dati(self, *righe):
        async with AsyncSession(self.motore, expire_on_commit=False) as s:
            s.add_all(righe)
            await s.commit()
            return await A.leggi(s, OGGI)

    async def test_vuoto(self):
        d = await self.dati()
        self.assertEqual((A.scadenze(d), A.morosita(d), A.aste(d), A.trasparenza(d, 2026)), ([], [], [], []))
        self.assertEqual(len(A.quadro(d)), 8)
        A.indagini(d)

    async def test_morosita_e_scadenze(self):
        d = await self.dati(
            attiva(registro_modo="Annuale", deposito_forma="Fideiussione", deposito_scadenza=date(2026, 12, 1)),
            M.Incasso(contratto_id=1, scadenza=date(2021, 12, 31), importo=D(1000), pagato=D(400), data_pagamento=date(2022, 1, 3)),
            M.Incasso(contratto_id=1, scadenza=date(2027, 1, 5), importo=D(1000)),
            M.TassoLegale(anno=2026, tasso=D("1.6")))  # fmt: skip
        (m,) = A.morosita(d)
        self.assertEqual((m["dovuto"], m["rate"], m["prescrizione"]), (D(600), 1, date(2026, 12, 31)))
        self.assertIn("2025", m["note"])
        tipi = {x["tipo"]: x for x in A.scadenze(d, 120)}
        self.assertEqual(tipi["Imposta di registro"]["data"], date(2027, 3, 31))
        self.assertEqual(tipi["Scadenza della garanzia"]["giorni"], -22)
        controlli = {x["controllo"] for x in A.indagini(d)}
        self.assertLessEqual({"Morosità", "Prescrizione vicina", "Garanzia scaduta"}, controlli)
        self.assertNotIn("Contratto scaduto", controlli)

    async def test_rendimento_e_sotto_mercato(self):
        d = await self.dati(
            attiva(), M.Stima(sede_id=9, data=date(2025, 1, 1), metodo="Perizia interna", valore=D(200000), canone=D(15000)),
            M.Stima(sede_id=9, data=date(2010, 1, 1), metodo="Perizia interna", valore=D(1), canone=D(1)),
            M.Costo(sede_id=9, anno=2026, voce="IMU", importo=D(1500)), M.Condominio(id=1, denominazione="Condominio A", sede_id=9),
            M.SpesaCondominiale(condominio_id=1, esercizio=2026, fase="Preventivo", natura="Ordinaria", importo=D(1000), locazione_id=1,
                                quota_conduttore=D(80), rimborsato=D(500)))  # fmt: skip
        x = next(i for i in A.immobili(d) if i["id"] == 9)
        self.assertEqual((x["costi"], x["lordo"], x["netto"], x["scostamento"]), (D(2000), 6.0, 5.0, -20.0))
        self.assertEqual(A.da_recuperare(d)[0]["resta"], D(300))
        self.assertIn("Canone sotto mercato", {i["controllo"] for i in A.indagini(d)})

    async def test_comodato_fuori_dal_confronto(self):
        stima = M.Stima(sede_id=9, data=date(2025, 1, 1), metodo="Perizia interna", valore=D(200000), canone=D(15000))
        d = await self.dati(attiva(tipo=M.COMODATO, canone_annuo=None), stima)
        x = next(i for i in A.immobili(d) if i["id"] == 9)
        self.assertEqual((x["stato"], x["scostamento"], x["mercato"]), ("in comodato", None, D(15000)))
        self.assertIn("nullo per titolo", x["nota"])
        self.assertNotIn("Canone sotto mercato", {i["controllo"] for i in A.indagini(d)})

    async def test_asta(self):
        d = await self.dati(
            M.Asta(id=1, oggetto="Alloggio", sede_id=9, stato="Pubblicata", base=D(100), pubblicazione=date(2026, 12, 20), termine_offerte=date(2026, 12, 30)),
            M.Offerta(asta_id=1, offerente="A", importo=D(120), ammessa=True), M.Offerta(asta_id=1, offerente="B", importo=D(120), ammessa=True),
            M.Offerta(asta_id=1, offerente="C", importo=D(500), ammessa=False))  # fmt: skip
        (a,) = A.aste(d)
        self.assertEqual((a["offerte"], a["ammesse"], a["migliore"]), (3, 2, D(120)))
        self.assertIn("autorizzazione regionale", a["manca"])
        self.assertIn("Meno di 15 giorni", a["note"])
        self.assertIn("Offerte uguali", a["note"])

    async def test_regole(self):
        async with AsyncSession(self.motore) as s:
            v = await R.prepara(s, "affitti_incassi", {"importo": D(5), "data_pagamento": date(2026, 1, 1)})
            self.assertEqual(v["pagato"], D(5))
            for tabella, valori in (("affitti_incassi", {"importo": D(5), "pagato": D(5)}), ("affitti_spese", {"quota_conduttore": D(5)}),
                                    ("affitti_attive", {"data_decorrenza": date(2026, 1, 2), "data_scadenza": date(2026, 1, 1)})):  # fmt: skip
                with self.assertRaises(R.RegolaViolata):
                    await R.prepara(s, tabella, valori)


class Migrazione(unittest.TestCase):
    def test_colonne_come_i_modelli(self):
        sql = SQL.read_text(encoding="utf-8")
        for m in (*(t.modello for t in M.TABELLE.values()), M.Aggiornamento):
            nome = m.__tablename__
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {nome} \((.*?)\n\) ENGINE", sql, re.S)[1]
            colonne = {x[1] for x in re.finditer(r"^  ([a-z_0-9]+) [A-Z]", corpo, re.M)}
            self.assertEqual({c.name for c in m.__table__.columns}, colonne, nome)
