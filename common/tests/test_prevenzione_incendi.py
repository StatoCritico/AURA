"""Prev. incendi (21/12/2026): squadra antincendio delle strutture sanitarie (D.M. 19/3/2015, Titolo V), classi
della RTV V.11, rinnovi periodici (D.P.R. 151/2011, art. 5), archivio dell'Allegato I, regole delle attività
soggette delle sedi e storico delle pratiche."""

from __future__ import annotations

import asyncio
import csv
import re
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from common.prevenzione_incendi import calcoli as C

RADICE = Path(__file__).resolve().parents[2]
TSV = RADICE / "common" / "prevenzione_incendi" / "dati" / "attivita_dpr151.tsv"


class Squadra(unittest.TestCase):
    def test_esempio_completo(self):
        # 6000 m2 → A = 2; 30 m con scale non protette → B = 2; 300 posti letto → C = 4; rivelazione parziale → D = 1
        s = C.squadra(altezza_ai=30, scale_protette=False, max_comparto=6000, posti_letto=300, irai_full=False)
        self.assertEqual((s.a, s.b, s.c, s.d, s.componenti, s.mancanti), (2.0, 2.0, 4.0, 1.0, 8, []))
        # rivelazione in tutti i locali: D = 0,5
        s = C.squadra(altezza_ai=30, scale_protette=False, max_comparto=6000, posti_letto=300, irai_full=True)
        self.assertEqual(s.componenti, 4)

    def test_scale_protette_valori_dell_utente(self):
        # 0 fino a 24 m, 0,3 fino a 32 m, 1 oltre 32 m
        for h, b in ((10, 0.0), (24, 0.0), (24.5, 0.3), (32, 0.3), (33, 1.0), (60, 1.0)):
            self.assertEqual(C.squadra(altezza_ai=h, scale_protette=True).b, b, h)
        for h, b in ((8, 0.5), (12, 1.0), (24, 1.0), (32, 2.0), (40, 3.0)):
            self.assertEqual(C.squadra(altezza_ai=h, scale_protette=False).b, b, h)
        self.assertEqual(C.squadra(altezza_ai=0).b, 0.0)  # monopiano

    def test_arrotondamento_per_eccesso(self):
        # (1 + 0,3 + 1) × 0,5 = 1,15 → 2
        s = C.squadra(altezza_ai=30, scale_protette=True, max_comparto=3000, posti_letto=80, irai_full=True)
        self.assertEqual(s.componenti, 2)
        # (0 + 0 + 2) × 0,5 = 1 esatto → 1
        s = C.squadra(altezza_ai=10, scale_protette=True, max_comparto=1000, posti_letto=150, irai_full=True)
        self.assertEqual(s.componenti, 1)

    def test_fasce_c_e_decimali(self):
        for pl, c in ((25, 0.0), (26, 1.0), (100, 1.0), (101, 2.0), (500, 4.0), (1000, 6.0), (1500, 8.0), (1501, 10.0)):
            self.assertEqual(C.squadra(posti_letto=pl).c, c, pl)
        s = C.squadra(altezza_ai=Decimal("12.50"), scale_protette=False, max_comparto=Decimal("2000.00"),
                      posti_letto=40, irai_full=True)  # fmt: skip
        self.assertEqual((s.a, s.b, s.componenti), (0.0, 1.0, 1))

    def test_dati_mancanti(self):
        s = C.squadra(altezza_ai=20)
        self.assertIsNone(s.componenti)
        self.assertEqual(set(s.mancanti), {"max_comparto", "scale_protette", "posti_letto", "irai_full"})
        self.assertIn("formula", s.come_dict())


class ClassiRinnovi(unittest.TestCase):
    def test_classi_rtv_v11(self):
        self.assertEqual(C.classe_quota(12), "HA")
        self.assertEqual(C.classe_quota(12, -3), "HB")
        self.assertEqual(C.classe_quota(30, -4), "HC")
        self.assertEqual(C.classe_quota(30, -12), "HD")
        self.assertEqual(C.classe_quota(60), "HE")
        self.assertIsNone(C.classe_quota(None))
        self.assertEqual([C.classe_posti_letto(n) for n in (20, 40, 90, 400, 900, 1200)],
                         [None, "PA", "PB", "PC", "PD", "PE"])  # fmt: skip

    def test_rinnovi(self):
        self.assertEqual(C.anni_rinnovo(68), 5)
        self.assertEqual([C.anni_rinnovo(n) for n in (6, 7, 8, 64, 71, 72, 77)], [10] * 7)
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2022, 3, 1), data_rinnovo=None, anni=5), date(2027, 3, 1))
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2016, 3, 1), data_rinnovo=date(2021, 2, 10), anni=5),
                         date(2026, 2, 10))  # fmt: skip
        self.assertEqual(C.aggiungi_anni(date(2024, 2, 29), 5), date(2029, 2, 28))
        # in ritardo: dalla scadenza che aveva; anche se in mezzo manca un rinnovo registrato
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2016, 3, 1), data_rinnovo=date(2021, 9, 10), anni=5), date(2026, 3, 1))
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2011, 3, 1), data_rinnovo=date(2021, 9, 10), anni=5), date(2026, 3, 1))
        # con i rinnovi intermedi: 2016 in anticipo (10/1), 2021 in ritardo → dalla scadenza del 10/1/2021
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2011, 3, 1), data_rinnovo=date(2021, 9, 10), anni=5,
                                            altri=[date(2016, 1, 10)]), date(2026, 1, 10))  # fmt: skip
        # una SCIA nuova fa ripartire il termine
        self.assertEqual(C.prossimo_rinnovo(data_scia=date(2026, 3, 1), data_rinnovo=date(2022, 5, 1), anni=5), date(2031, 3, 1))
        self.assertEqual(C.prossimo_rinnovo(data_scia=None, data_rinnovo=date(2022, 5, 1), anni=5), date(2027, 5, 1))
        self.assertIsNone(C.prossimo_rinnovo(data_scia=None, data_rinnovo=None, anni=5))
        self.assertEqual(C.comando_vvf("fc"), "Comando provinciale VVF (FC)")


class Archivio(unittest.TestCase):
    def setUp(self):
        with TSV.open(encoding="utf-8") as f:
            self.righe = list(csv.DictReader(f, delimiter="\t"))

    def test_allegato_I(self):
        self.assertEqual(len(self.righe), 172)
        self.assertEqual({int(r["numero"]) for r in self.righe}, set(range(1, 81)))
        codici = [r["codice"] for r in self.righe]
        self.assertEqual(len(codici), len(set(codici)))
        for r in self.righe:
            self.assertRegex(r["codice"], r"^\d{1,2}\.\d{1,2}\.[ABC]$")
            self.assertEqual(r["codice"], f"{r['numero']}.{r['sottoclasse']}.{r['categoria']}")
            self.assertEqual(int(r["rinnovo_anni"]), C.anni_rinnovo(int(r["numero"])))
            self.assertTrue(r["descrizione"].strip())

    def test_strutture_sanitarie(self):
        sanitarie = [r["codice"] for r in self.righe if r["numero"] == "68"]
        self.assertEqual(sanitarie, ["68.1.A", "68.2.A", "68.3.B", "68.4.B", "68.5.C"])

    def test_migrazione_con_lo_stesso_archivio(self):
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0132_prevenzione_incendi.sql").read_text(encoding="utf-8")
        codici = re.findall(r"^  \('(\d+\.\d+\.[ABC])', ", sql, re.M)
        self.assertEqual(codici, [r["codice"] for r in self.righe])
        evidenza = {int(n) for n in re.findall(r"^  \('(\d+)\.\d+\.[ABC]', .*, 1, 'import'\)", sql, re.M)}
        self.assertEqual(evidenza, {68, 5, 49, 74, 34, 71, 72, 75})
        self.assertIn("2027-04-24", sql)
        self.assertIn("2029-04-24", sql)


class Regole(unittest.TestCase):
    """Regole delle attività soggette delle sedi e delle pratiche (SQLite)."""

    def _esegui(self, corpo):
        async def principale():
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from common.dati_ente import prova
            from common.prevenzione_incendi.modelli import AttivitaPI

            motore = create_async_engine("sqlite+aiosqlite://")
            await prova.prepara(motore)
            async with AsyncSession(motore, expire_on_commit=False) as s:
                from common.dati_ente.modelli import Sede
                from sqlalchemy import select

                sede = (await s.scalars(select(Sede).limit(1))).first()
                s.add_all([AttivitaPI(codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Strutture sanitarie",
                                      rinnovo_anni=5),
                           AttivitaPI(codice="74.1.A", numero=74, sottoclasse=1, categoria="A", descrizione="Impianti termici",
                                      rinnovo_anni=5),
                           AttivitaPI(codice="64.1.A", numero=64, sottoclasse=1, categoria="A", descrizione="Gruppi elettrogeni",
                                      rinnovo_anni=10)])  # fmt: skip
                await s.flush()
                ids = {a.codice: a.id for a in (await s.scalars(select(AttivitaPI))).all()}
                await corpo(s, sede, ids)
            await motore.dispose()

        asyncio.run(principale())

    def test_attivita_e_pratiche(self):
        async def corpo(s, sede, ids):
            from common.prevenzione_incendi import attivita as A
            from common.prevenzione_incendi.modelli import SedeAttivitaPI

            v = await A.prepara_attivita_sede(s, {"sede_id": sede.id, "attivita_id": ids["68.3.B"], "data_scia": "2022-05-10"})
            self.assertEqual((v["numero"], v["prossimo_rinnovo"]), (68, date(2027, 5, 10)))
            sa = SedeAttivitaPI(sede_id=sede.id, attivita_id=ids["68.3.B"], numero=68, stato="attiva",
                                data_scia=date(2022, 5, 10), prossimo_rinnovo=v["prossimo_rinnovo"])  # fmt: skip
            s.add(sa)
            await s.flush()
            # stesso numero: rifiutata se uguale, ammessa se la descrizione dice che è un altro impianto
            await A.prepara_attivita_sede(s, {"sede_id": sede.id, "attivita_id": ids["68.3.B"], "descrizione": "Palazzina B"})
            with self.assertRaises(A.RegolaViolata):
                await A.prepara_attivita_sede(s, {"sede_id": sede.id, "attivita_id": ids["68.3.B"]})
            # un'attività di altro numero sì; gruppi elettrogeni: rinnovo ogni 10 anni
            v = await A.prepara_attivita_sede(s, {"sede_id": sede.id, "attivita_id": ids["64.1.A"], "data_scia": "2020-01-15"})
            self.assertEqual(v["prossimo_rinnovo"], date(2030, 1, 15))
            # la stessa riga si può correggere
            v = await A.prepara_attivita_sede(s, {"riferimenti": "prot. 1"}, attuale=sa)
            self.assertNotIn("prossimo_rinnovo", v)
            # pratica: sottoclasse e categoria di allora; il rinnovo aggiorna l'attività
            p = await A.prepara_pratica(s, {"sede_attivita_id": sa.id, "tipo": "Rinnovo periodico", "data": "2027-04-01"})
            self.assertEqual((p["codice_attivita"], p["categoria"]), ("68.3.B", "B"))
            await A.dopo_pratica(s, p)
            self.assertEqual((sa.data_rinnovo, sa.prossimo_rinnovo), (date(2027, 4, 1), date(2032, 4, 1)))
            # una pratica più vecchia non torna indietro
            await A.dopo_pratica(s, {"sede_attivita_id": sa.id, "tipo": "Rinnovo periodico", "data": "2021-01-01"})
            self.assertEqual(sa.data_rinnovo, date(2027, 4, 1))
            with self.assertRaises(A.RegolaViolata):
                await A.prepara_pratica(s, {"tipo": "SCIA", "data": "2027-01-01"})
            # scadenze: entro un anno dal 1/1/2032 c'è il rinnovo del 1/4/2032
            await s.flush()
            righe = await A.scadenze(s, 365, oggi=date(2032, 1, 1))
            self.assertEqual([(r["codice"], r["giorni"]) for r in righe], [("68.3.B", 91)])
            self.assertEqual(await A.scadenze(s, 30, oggi=date(2032, 1, 1)), [])
            # cessazione: niente più scadenze
            await A.dopo_pratica(s, {"sede_attivita_id": sa.id, "tipo": "Cessazione", "data": "2028-01-01"})
            await s.flush()
            self.assertEqual(await A.scadenze(s, None, oggi=date(2032, 1, 1)), [])

        self._esegui(corpo)


if __name__ == "__main__":
    unittest.main()
