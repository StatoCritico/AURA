"""Energia, area CER, GSE, ARERA e rendicontazioni (migrazioni 0145, 0146, 0147): regole delle tabelle, avvisi, controlli
sui dati di produzione, sezioni della scheda della sede. Dati inventati.

Le prove con gli impianti hanno bisogno della tabella energia_impianti (common/energia/produzione.py)."""

from __future__ import annotations

import asyncio
import re
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from common.energia import arera, cer, gse, rendicontazioni
from common.energia import registro as R
from common.energia.riferimenti import sovrapposti
from common.dati_ente.modelli import Sede
from common.patrimonio.modelli import MODELLI

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql"
MIGRAZIONI = {"0145_energia_cer.sql": cer, "0146_energia_gse.sql": gse, "0147_energia_arera.sql": arera}
CON_IMPIANTI = "energia_impianti" in R.tabelle()
CON_CONTATORI = "energia_contatori" in R.tabelle()
POD1, POD2 = "IT001E00000001", "IT001E00000002"


class Migrazioni(unittest.TestCase):
    def test_colonne_come_i_modelli(self):
        tabelle = {}
        for f in MIGRAZIONI:
            testo = (SQL / f).read_text(encoding="utf-8")
            self.assertIn("CALL aura_non_su_nocobase()", testo)
            for nome, corpo in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\) ENGINE", testo, re.S):
                tabelle[nome] = {r.split()[0]: r for r in corpo.strip().split("\n  ")
                                 if r.split()[0] not in ("PRIMARY", "UNIQUE", "KEY", "CONSTRAINT")}  # fmt: skip
        mie = {**cer.TABELLE, **gse.TABELLE, **arera.TABELLE, **rendicontazioni.TABELLE}
        self.assertEqual(set(tabelle), set(mie))
        for nome, t in mie.items():
            colonne = t.modello.__table__.columns
            self.assertEqual(set(tabelle[nome]), {c.name for c in colonne}, nome)
            for c in colonne:
                self.assertEqual(" NOT NULL" in tabelle[nome][c.name], not c.nullable, f"{nome}.{c.name}")
                if c.info.get("tipo") == "scelta":
                    self.assertTrue(all(len(o) <= c.type.length for o in c.info["opzioni"]), f"{nome}.{c.name}")

    def test_scadenze_arera_solo_del_2026(self):
        testo = (SQL / "0147_energia_arera.sql").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^SELECT '([a-z ]+)', 2026, .*?'(\d{4}-\d\d-\d\d)', 'da verificare'", testo, re.M),
                         [(arera.INDAGINE, "2026-04-09"), (arera.CONTRIBUTO, "2026-12-14"), (arera.COMUNICAZIONE, "2027-02-01")])


class Calcoli(unittest.TestCase):
    def test_periodi(self):
        d = date
        self.assertTrue(sovrapposti(None, None, d(2026, 1, 1), None))
        self.assertTrue(sovrapposti(None, d(2026, 1, 1), d(2026, 1, 1), None))
        self.assertFalse(sovrapposti(None, d(2025, 12, 31), d(2026, 1, 1), None))

    def _riga(self, **campi):
        base = {"stato_impianto": "attivo", "potenza_lorda_kw": Decimal(100), "potenza_netta_kw": Decimal(95),
                "generazione_lorda_kwh": Decimal(1000), "generazione_netta_kwh": Decimal(950), "combustibile_quantita": Decimal(300),
                "autoconsumi_kwh": Decimal(900), "immissioni_kwh": Decimal(50)}  # fmt: skip
        return SimpleNamespace(**{**base, **campi})

    def test_controlli(self):
        cogeneratore = SimpleNamespace(tipo="Cogenerazione", potenza_kw=Decimal(100))
        fotovoltaico = SimpleNamespace(tipo="Fotovoltaico", potenza_kw=Decimal(100))
        self.assertEqual(arera.controlla(self._riga(), cogeneratore), [])
        casi = [
            ({"potenza_netta_kw": Decimal(101)}, cogeneratore, "potenza netta maggiore"),
            ({"generazione_netta_kwh": Decimal(1001), "autoconsumi_kwh": Decimal(951)}, cogeneratore, "generazione netta maggiore"),
            ({"immissioni_kwh": Decimal(10)}, cogeneratore, "diversi dalla generazione netta (40 kWh)"),
            ({"generazione_lorda_kwh": Decimal(900000)}, cogeneratore, "superiore a quella possibile"),
            ({"potenza_netta_kw": Decimal(100)}, fotovoltaico, "fotovoltaico con potenza netta"),
            ({"combustibile_quantita": None}, cogeneratore, "quantità di combustibile"),
            ({"potenza_lorda_kw": Decimal(120)}, cogeneratore, "diversa da quella in Autoproduzione"),
            ({"autoconsumi_kwh": None}, cogeneratore, "manca l'autoconsumo"),
            ({"stato_impianto": "fermo"}, cogeneratore, "fermo ma con generazione"),
        ]  # fmt: skip
        for campi, impianto, atteso in casi:
            trovati = arera.controlla(self._riga(**campi), impianto)
            self.assertEqual(len(trovati), 1, (campi, trovati))
            self.assertIn(atteso, trovati[0])
        self.assertEqual(arera.controlla(self._riga(stato_impianto="fermo", generazione_lorda_kwh=None, generazione_netta_kwh=None)), [])


class Regole(unittest.TestCase):
    def _esegui(self, corpo):
        async def principale():
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from common.dati_ente import prova

            motore = create_async_engine("sqlite+aiosqlite://")
            await prova.prepara(motore)
            async with AsyncSession(motore, expire_on_commit=False) as s:
                await corpo(s, (await s.scalars(select(Sede).limit(1))).first())
            await motore.dispose()

        asyncio.run(principale())

    async def _crea(self, s, tabella, **valori):
        """Come la griglia: regole, riga, aggiornamenti."""
        o = MODELLI[tabella](**await R.prepara(s, tabella, valori))
        s.add(o)
        await s.flush()
        await R.dopo(s, tabella, o)
        return o

    def test_cer(self):
        async def corpo(s, sede):
            a = await self._crea(s, "energia_cer", denominazione="CER Prova A", atto_link="https://esempio.it/atto")
            b = await self._crea(s, "energia_cer", denominazione="CER Prova B")
            ca = await self._crea(s, "energia_cer_cabine", cer_id=a.id, codice_ac="AC000E00001")
            with self.assertRaisesRegex(R.RegolaViolata, "già registrata"):
                await self._crea(s, "energia_cer_cabine", cer_id=a.id, codice_ac="AC000E00001")
            await self._crea(s, "energia_cer_ruoli", cer_id=a.id, ruolo="prosumer")
            await self._crea(s, "energia_cer_ruoli", cer_id=a.id, ruolo="socio fondatore")
            with self.assertRaisesRegex(R.RegolaViolata, "prosumer"):
                await self._crea(s, "energia_cer_ruoli", cer_id=a.id, ruolo="prosumer", dal=date(2026, 1, 1))
            p = await self._crea(s, "energia_cer_pod", cer_id=a.id, pod="it001e 00000001", ruolo="prosumer", cabina_id=ca.id,
                                 sede_id=sede.id, potenza_kw=Decimal(50))  # fmt: skip
            self.assertEqual(p.pod, POD1)
            with self.assertRaisesRegex(R.RegolaViolata, "già in questa CER"):
                await self._crea(s, "energia_cer_pod", cer_id=a.id, pod=POD1, ruolo="consumer")
            with self.assertRaisesRegex(R.RegolaViolata, "non è di questa CER"):
                await self._crea(s, "energia_cer_pod", cer_id=b.id, pod=POD2, ruolo="consumer", cabina_id=ca.id)
            with self.assertRaisesRegex(R.RegolaViolata, "POD non valido"):
                await self._crea(s, "energia_cer_pod", cer_id=b.id, pod="IT1", ruolo="consumer")
            with self.assertRaisesRegex(R.RegolaViolata, "Dal"):
                await R.prepara(s, "energia_cer_pod", {"dal": date(2026, 2, 1), "al": date(2026, 1, 1)}, p)
            # stesso POD in un'altra CER: si salva e si segnala
            doppio = await self._crea(s, "energia_cer_pod", cer_id=b.id, pod=POD1, ruolo="consumer", dal=date(2026, 1, 1))
            self.assertEqual(await cer.pod_in_piu_cer(s), {POD1: ["CER Prova A", "CER Prova B"]})
            r = await cer.riepilogo(s, oggi=date(2026, 6, 1))
            self.assertEqual([c["denominazione"] for c in r["cer"]], ["CER Prova A", "CER Prova B"])
            self.assertEqual((r["cer"][0]["ruoli"], r["cer"][0]["pod_per_ruolo"], r["cer"][0]["potenza_kw"], r["cer"][0]["cabine"]),
                             (["socio fondatore", "prosumer"], {"prosumer": 1}, 50.0, ["AC000E00001"]))  # fmt: skip
            self.assertEqual(len(r["avvisi"]), 2)  # POD doppio e POD senza cabina
            z = (await cer.scheda_sede(s, sede))[0]
            self.assertEqual((z.stato, z.righe[0][:4]), ("attenzione", ["CER Prova A", POD1, "prosumer", "AC000E00001"]))
            # chiuso il primo periodo, l'avviso cade
            p.al = date(2025, 12, 31)
            await s.flush()
            self.assertEqual(await cer.pod_in_piu_cer(s), {})
            doppio.valido_al = p.valido_al = date.today()
            await s.flush()
            self.assertEqual(await cer.scheda_sede(s, sede), [])

        self._esegui(corpo)

    def test_gse_senza_impianti(self):
        async def corpo(s, sede):
            c = await self._crea(s, "energia_gse_convenzioni", tipo="RID", numero="RID000001", sede_id=sede.id, pod=POD1.lower(),
                                 stato="attiva", decorrenza=date(2010, 1, 1), scadenza=date(2020, 1, 1))  # fmt: skip
            self.assertEqual(c.pod, POD1)
            with self.assertRaisesRegex(R.RegolaViolata, "scadenza"):
                await R.prepara(s, "energia_gse_convenzioni", {"scadenza": date(2009, 1, 1)}, c)
            await self._crea(s, "energia_gse_conto_termico", sede_id=sede.id, intervento="Pompa di calore", versione="3.0",
                             stato="ammessa", attivita="istituzionale", incentivo_riconosciuto=Decimal("1234.50"))  # fmt: skip
            z = await gse.scheda_sede(s, sede)
            self.assertEqual([(x.titolo, x.stato) for x in z], [("Convenzioni GSE", "attenzione"), ("Conto termico", "informazione")])
            self.assertIn("scadenza passata", z[0].messaggio)
            self.assertIn("istituzionale/commerciale", z[0].messaggio)

        self._esegui(corpo)

    def test_arera_anagrafica_e_adempimenti(self):
        async def corpo(s, sede):
            a = await self._crea(s, "energia_arera_anagrafica", sezione="legale rappresentante", denominazione="Mario Rossi",
                                 data_variazione=date(2026, 12, 20))  # fmt: skip
            self.assertEqual(a.termine_comunicazione, date(2027, 1, 4))
            r = await arera.riepilogo(s, oggi=date(2026, 12, 30))
            self.assertEqual(r["variazioni"][0]["giorni"], 5)
            a.data_comunicazione = date(2026, 12, 28)
            v = await R.prepara(s, "energia_arera_anagrafica", {"data_variazione": date(2027, 3, 1)}, a)
            self.assertEqual((v["termine_comunicazione"], v["data_comunicazione"]), (date(2027, 3, 16), None))
            for campo in ("denominazione", "note"):
                with self.assertRaisesRegex(R.RegolaViolata, "codici fiscali"):
                    await R.prepara(s, "energia_arera_anagrafica", {campo: "Mario Rossi rssmra80a01h501u"}, a)
            c = await self._crea(s, "energia_arera_adempimenti", tipo=arera.CONTRIBUTO, anno=2026, stato="da fare", importo=None,
                                 scadenza=date(2026, 12, 14), ricavi_a1=Decimal(300000))  # fmt: skip
            self.assertIsNone(c.importo)  # il contributo lo calcola il portale di ARERA
            r = await arera.riepilogo(s, oggi=date(2026, 12, 16))
            self.assertEqual((r["scadenze"][0]["giorni"], r["scadenze"][0]["importo"]), (-2, None))
            v = await R.prepara(s, "energia_arera_adempimenti", {"data_invio": date(2026, 12, 14)}, c)
            self.assertEqual(v["stato"], "inviato")

        self._esegui(corpo)

    def test_rendicontazione_inviata(self):
        async def corpo(s, sede):
            o = await self._crea(s, "energia_rendicontazioni", anno=2026, oggetto="Consumi energetici")
            self.assertEqual((o.destinatario, o.stato), ("Regione", "da preparare"))
            self.assertEqual((await R.prepara(s, "energia_rendicontazioni", {"data_invio": date(2027, 1, 1)}, o))["stato"], "inviata")

        self._esegui(corpo)

    @unittest.skipUnless(CON_IMPIANTI, "tabella energia_impianti non ancora presente")
    def test_con_gli_impianti(self):
        async def corpo(s, sede):
            Impianto = MODELLI["energia_impianti"]
            chp = Impianto(sede_id=sede.id, denominazione="Cogeneratore 1", tipo="Cogenerazione", potenza_kw=Decimal(200),
                           stato="esercizio", data_esercizio=date(2020, 5, 1), anno_pratica_cb=2021, pod=POD1, combustibile="Metano")  # fmt: skip
            nuovo = Impianto(sede_id=sede.id, denominazione="FV 2", tipo="Fotovoltaico", potenza_kw=Decimal(30), stato="esercizio",
                             data_esercizio=date(2026, 3, 1))  # fmt: skip
            s.add_all([chp, nuovo, Impianto(sede_id=sede.id, denominazione="FV studio", tipo="Fotovoltaico", stato="studio")])
            await s.flush()
            c = await self._crea(s, "energia_gse_convenzioni", tipo="SSP", impianto_id=chp.id, attivita="commerciale", stato="attiva")
            self.assertEqual((c.sede_id, c.pod), (sede.id, POD1))
            car = await self._crea(s, "energia_gse_car", impianto_id=chp.id, anno=2025, car=True, pes=Decimal("12.5"), stato="riconosciuta")
            self.assertEqual(car.anno_avvio_pratica, 2021)
            with self.assertRaisesRegex(R.RegolaViolata, "c'è già"):
                await self._crea(s, "energia_gse_car", impianto_id=chp.id, anno=2025)
            z = await gse.scheda_sede(s, sede)
            self.assertEqual([(x.titolo, x.stato) for x in z], [("Convenzioni GSE", "ok"), ("Cogenerazione ad Alto Rendimento", "informazione")])
            self.assertEqual(z[0].come_dict()["righe"][0][6], "–")
            # CER: impianto e sede dal POD
            comunita = await self._crea(s, "energia_cer", denominazione="CER Prova")
            p = await self._crea(s, "energia_cer_pod", cer_id=comunita.id, pod=POD1, ruolo="prosumer")
            self.assertEqual((p.impianto_id, p.sede_id), (chp.id, sede.id))
            # ARERA: nel 2025 il secondo impianto non c'era ancora; quello in studio non conta
            d = await arera.produzioni(s, 2025)
            self.assertEqual([o.id for o in d["mancanti"]], [chp.id])
            r = await arera.riepilogo(s)
            self.assertEqual((r["potenza_kw"], r["impianti"], r["oltre_soglia"]), (230.0, 2, True))
            await self._crea(s, "energia_arera_produzioni", anno=2025, impianto_id=chp.id, generazione_netta_kwh=Decimal(10))
            with self.assertRaisesRegex(R.RegolaViolata, "ci sono già"):
                await self._crea(s, "energia_arera_produzioni", anno=2025, impianto_id=chp.id)
            with self.assertRaisesRegex(R.RegolaViolata, "negative"):
                await self._crea(s, "energia_arera_produzioni", anno=2024, impianto_id=chp.id, autoconsumi_kwh=Decimal(-1))
            d = await arera.produzioni(s, 2025)
            self.assertEqual((d["mancanti"], d["totali"]["generazione_netta_kwh"]), ([], Decimal(10)))
            self.assertEqual((await arera.scheda_sede(s, sede))[0].stato, "attenzione")

        self._esegui(corpo)

    @unittest.skipUnless(CON_CONTATORI, "tabella energia_contatori non ancora presente")
    def test_con_i_contatori(self):
        async def corpo(s, sede):
            k = MODELLI["energia_contatori"](vettore="Energia elettrica", codice=POD2, sede_id=sede.id)
            s.add(k)
            await s.flush()
            comunita = await self._crea(s, "energia_cer", denominazione="CER Prova")
            p = await self._crea(s, "energia_cer_pod", cer_id=comunita.id, pod=POD2, ruolo="consumer")
            self.assertEqual((p.contatore_id, p.sede_id), (k.id, sede.id))

        self._esegui(corpo)


if __name__ == "__main__":
    unittest.main()
