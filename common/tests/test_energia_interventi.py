"""Energia: interventi di efficientamento, diagnosi con revisioni, curve orarie e archivi di molti punti (dati inventati)."""

from __future__ import annotations

import io
import re
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import openpyxl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import common.patrimonio.modelli  # noqa: F401
from common.energia import curve as C
from common.energia import curve_archivio as CA
from common.energia import curve_dati as CD
from common.energia import edifici as E
from common.energia import importa_forniture as F
from common.energia import interventi as IN
from common.dati_ente import prova

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql"
POD, POD2 = "IT001E00000001", "IT001E00000002"
TESTATA = ["Azienda", "Struttura sanitaria", "Intervento efficientamento energetico", "Descrizione", "Anno di entrata in esercizio",
           "Stima risparmio energetico kWh termici", "Stima risparmio energetico\nkWh elettrici", "Risparmio energetico prevalente kWh",
           "Stima risparmio economico", "Note"]  # fmt: skip


class Interventi(unittest.IsolatedAsyncioTestCase):
    def test_importatore(self):
        fogli = {"Interventi": [
            TESTATA,
            ["Ente", "OSPEDALE A", "Cogeneratore", "Motore", 2021, -2000.4, 3000, 3000, 400, "Comprende un cogeneratore"],
            ["Ente", "OSPEDALE A", "Pozzo", None, 2022, 0, 0, 0, 76, "Nessun risparmio; risparmio idrico 20.000 m³/anno."],
            ["Ente", "Varie sedi (A, B)", "LED", "x", 2023, 0, 10, 10, 1, None],
            [None, None, None, None, None, None, None, None, None, None],
            [None, None, "Totale", None, None, 1, 2, None, 3, None],
            ["Una nota lunga"]]}  # fmt: skip
        self.assertTrue(IN.IMPORTATORI[0].riconosce(fogli))
        a, b, c = IN._leggi(fogli)
        self.assertEqual((a.valori["sede_codice"], a.valori["anno"], a.valori["risparmio_termico_kwh"]), ("OSPEDALE A", 2021, -2000.4))
        self.assertEqual((b.valori["risparmio_idrico_mc"], b.valori["risparmio_euro"]), (20000, 76))
        self.assertNotIn("sede_codice", c.valori)
        self.assertIn("più sedi", c.avvisi[0])
        fogli["Interventi"][0].append("Codice sede")
        fogli["Interventi"][1].append("1ABC")
        self.assertEqual(IN._leggi(fogli)[0].valori["sede_codice"], "1ABC")

    async def test_prevalente(self):
        async def p(valori, attuale=None):
            return (await IN.prepara(None, "energia_interventi", valori, attuale)).get("risparmio_prevalente_kwh")

        self.assertEqual(await p({"risparmio_termico_kwh": Decimal(-5), "risparmio_elettrico_kwh": Decimal(3)}), 3)
        self.assertIsNone(await p({}))
        r = SimpleNamespace(risparmio_termico_kwh=Decimal(5), risparmio_elettrico_kwh=Decimal(3), risparmio_prevalente_kwh=Decimal(5))
        self.assertEqual(await p({"risparmio_termico_kwh": Decimal(9)}, r), 9)
        self.assertIsNone(await p({"note": "x"}, r))  # non tocca
        r.risparmio_prevalente_kwh = Decimal(4)  # scritto a mano
        self.assertIsNone(await p({"risparmio_termico_kwh": Decimal(9)}, r))

    async def test_riepilogo(self):
        motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(motore)
        async with AsyncSession(motore) as s:
            async with motore.begin() as c:
                await c.run_sync(lambda x: IN.Intervento.__table__.create(x, checkfirst=True))
            for i, (sede, anno, stato, t, e) in enumerate(((9, 2021, "Realizzato", 1000, 2000), (9, 2022, "Realizzato", -500, 0),
                                                           (None, 2022, "Realizzato", None, 100), (9, 2027, "Programmato", 9, 9)), 1):  # fmt: skip
                s.add(IN.Intervento(id=i, sede_id=sede, struttura="S", intervento=f"I{i}", anno=anno, stato=stato, risparmio_termico_kwh=t,
                                    risparmio_elettrico_kwh=e, uuid=str(i), valido_dal=date.today(), origine="prova", creato_il=datetime.now()))  # fmt: skip
            await s.commit()
            r = await IN.riepilogo(s)
            self.assertEqual((r["totale"]["numero"], r["totale"]["termico_kwh"], r["totale"]["elettrico_kwh"], r["da_realizzare"]), (3, 500, 2100, 1))
            self.assertEqual([(a["anno"], a["numero"]) for a in r["anni"]], [(2021, 1), (2022, 2)])
            self.assertEqual([x["sede_id"] for x in r["sedi"]], [9, None])
            self.assertEqual((await IN.riepilogo(s, 2022, 2022))["totale"]["numero"], 2)
        await motore.dispose()
        self.assertAlmostEqual(IN.tep(1000, 1000), 0.273)

    def test_colonne_come_la_migrazione(self):
        for file, tabelle in (("0150_energia_interventi.sql", IN.TABELLE), ("0141_energia_edifici.sql", E.TABELLE)):
            sql = (SQL / file).read_text()
            for nome, t in tabelle.items():
                corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {nome} \((.*?)\n\) ENGINE", sql, re.S)[1]
                colonne = {m[1] for m in re.finditer(r"^  ([a-z_0-9]+) [A-Z]", corpo, re.M)}
                if nome == "energia_interventi":
                    colonne.add("padiglione_id")  # 0152
                self.assertEqual({c.name for c in t.modello.__table__.columns}, colonne, nome)


class DiagnosiRevisioni(unittest.TestCase):
    def test_superate_e_da_verificare(self):
        def d(anno, stato, giorno=None):
            return SimpleNamespace(data_redazione=date(anno, 1, 1), stato=stato, data_revisione=giorno)

        oggi = date(2026, 12, 23)
        e = E.esito("diagnosi", 900, [d(2025, "Superata"), d(2025, "Da verificare", date(2026, 12, 18))], oggi)
        self.assertEqual((e["stato"], e["numero"]), ("in_verifica", 1))
        self.assertEqual(E.esito("diagnosi", 900, [d(2025, "Superata")], oggi)["stato"], "mancante")
        self.assertEqual(E.esito("diagnosi", 900, [d(2025, "Vigente")], oggi)["stato"], "presente")

    def test_importatore_con_revisione(self):
        righe = [["cod", "sede", "data redazione", "RT", "professionista", "Stato", "Revisione", "Data revisione", "Consumo termico kWh", "Documento"],
                 ["1ABC", "Sede", datetime(2025, 8, 1), None, "Ing. X", "Superata", "REV01", datetime(2026, 5, 4), 10.5, "Diagnosi/1ABC/superate/a.pdf"],
                 ["1ABC", "Sede", datetime(2025, 8, 1), None, "Ing. X", "Da verificare", "REV01", datetime(2026, 12, 18), 10.5, None]]  # fmt: skip
        a, b = E._leggi_diagnosi({"DE": righe})
        self.assertEqual(a.chiave, ("sede_id", "descrizione", "data_redazione", "revisione", "data_revisione"))
        self.assertEqual((a.valori["stato"], a.valori["consumo_termico_kwh"], b.valori["data_revisione"]), ("Superata", 10.5, date(2026, 12, 18)))
        semplice = E._leggi_diagnosi({"DE": [righe[0][:5], righe[1][:5]]})[0]
        self.assertEqual(semplice.chiave, ("sede_id", "descrizione", "data_redazione"))


def matrice(mesi=("2025-10",), valore=lambda t: 4.0, pod=(POD, POD2)) -> bytes:
    """Un'ora per riga in ora locale senza fuso: a ottobre l'ora 02 contiene le due ore."""
    libro = openpyxl.Workbook()
    f = libro.active
    f.append(["Data_Ora", *("1ABC", "2ABC")[: len(pod)]])
    f.append(["POD", *pod])
    for m in mesi:
        ore: dict[datetime, float] = {}
        for t in CD.istanti_mese(m):
            if t.minute == 0:
                k = t.astimezone(CD.ROMA).replace(tzinfo=None)
                ore[k] = ore.get(k, 0) + valore(k)
        for k, v in ore.items():
            f.append([k, *[v] * len(pod)])
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


def quarti(mese: str) -> bytes:
    return "\n".join(["inizio;valore", *[f"{t.astimezone(CD.ROMA).isoformat(timespec='minutes')};1" for t in CD.istanti_mese(mese)]]).encode()


class CurveOrarie(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.radice = Path(self._t.name)
        self.motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(self.motore)
        self.s = AsyncSession(self.motore, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()
        self._t.cleanup()

    async def registra(self, serie, passo, **kw):
        return (await C.registra(self.s, self.radice, C.Punto(POD, "pod", sede_id=1), "attiva_prelevata", serie, "file", "prova", passo=passo, **kw))[0]

    def test_matrice(self):
        lette, scartati = CA.leggi(matrice(("2025-03", "2025-10")), "curve.xlsx")
        self.assertEqual((sorted(lette), scartati), ([POD, POD2], []))
        o = CD.per_mese(lette[POD].oraria)
        self.assertEqual((len(o["2025-03"]), CD.attesi_mese("2025-03", 60)), (743, 743))
        self.assertEqual((len(o["2025-10"]), CD.attesi_mese("2025-10", 60), sum(o["2025-10"].values())), (744, 744, 745 * 4))
        r = CD.riepiloga(o["2025-10"], "2025-10", 60)
        self.assertEqual((r.presenti, r.attesi, r.massimo), (744, 744, 4))  # le due ore sommate non sono la punta
        for g, ore in ((date(2025, 10, 26), 24), (date(2025, 3, 30), 23)):
            self.assertEqual(len([v for _k, v in CD.raggruppa(o[f"{g:%Y-%m}"], g, g, "ora") if v is not None]), ore)
            self.assertEqual(CD.attesi_periodo(o[f"{g:%Y-%m}"], g, g), ore)
        self.assertEqual(CD.raggruppa(o["2025-10"], date(2025, 10, 26), date(2025, 10, 26), "giorno")[0][1], 100)
        with self.assertRaisesRegex(CD.CurvaNonValida, "96 colonne"):
            CD.esporta_csv(o["2025-10"], "giornaliero")
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(CD.esporta_xlsx(o["2025-10"], "x", "kWh")))["Riepilogo"][3][1].value, 744)

    def test_errori_tipici(self):
        persa = CA.leggi(matrice(valore=lambda t: 0 if t.day == 26 and t.hour >= 3 else 4.0), "a.xlsx")[0][POD]
        self.assertEqual(len(persa.oraria), 744 - 21)
        self.assertIn("cambio dell'ora", persa.avvisi[0])
        poche = CD._scarta_dubbi({t: Decimal(9) for t in CD.istanti_mese("2025-05") if t.minute == 0 and t.astimezone(CD.ROMA).hour < 6}, a := [])
        self.assertEqual(poche, {})
        self.assertIn("poche ore fisse", a[0])
        alta = CA.leggi(matrice(("2025-05",), lambda t: 99.0 if (t.day, t.hour) == (7, 9) else 4.0), "a.xlsx")[0][POD]
        self.assertIn("07/05/2025 09:00", alta.avvisi[0])
        self.assertEqual(len(alta.oraria), 744)

    def test_zip(self):
        riga = lambda g, v: f"{g}/02/2025;;103;ATTIVA;{24 * v};" + ";".join([str(v)] * 24) + ";"  # noqa: E731
        misto = "\n".join(["Giorno;" + ";".join(f"q{i}" for i in range(96)), "01/01/2025;" + ";".join(["1"] * 96),
                           "Giorno;x;matricola;tipo;totale", riga("01", 4), riga("02", 4)])  # fmt: skip
        ore = "data;ORA;kWh\n" + "\n".join(f"0{g}/05/2025 00:00;{h};2,5" for g in (1, 2) for h in range(1, 25))
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(f"download/curva_{POD}_2025-06.csv", quarti("2025-06"))
            z.writestr(f"COMUNE {POD}/2025/curva.csv", misto)
            z.writestr(f"1ABC_{POD2}.csv", ore)
            z.writestr("senza/ExportData_agosto.csv", quarti("2025-08"))
            z.writestr(f"{POD}/letture.csv", "DATA LETTURA;CODICE MISURATORE;F1\n01/01/2025;A;1")
            z.writestr(f"{POD}/rotto.csv", riga("01", 4).replace(";96;", ";50;"))
            z.writestr("config.json", "{}")
        lette, scartati = CA.leggi(b.getvalue(), "archivio.zip")
        self.assertEqual({k: (len(l.serie), len(l.oraria)) for k, l in lette.items()}, {POD: (2880 + 96, 48), POD2: (0, 48)})
        self.assertEqual(lette[POD].avvisi, [])
        self.assertEqual(sorted(x["motivo"][:26] for x in scartati), ["01/02/2025: i 24 valori no", "Il file contiene le lettur", "nel nome del file e delle "])
        self.assertEqual(min(lette[POD2].oraria).astimezone(CD.ROMA).hour, 0)
        for dati, nome in ((b"x", "a.zip"), (b"x", "a.xlsx"), (matrice(pod=("A", "B")), "a.xlsx"), (matrice(pod=(POD, POD)), "a.xlsx")):
            with self.assertRaises(CD.CurvaNonValida):
                CA.leggi(dati, nome)

    async def test_quarti_e_ore_non_si_mescolano(self):
        ore = CA.leggi(matrice(("2025-05",)), "a.xlsx")[0][POD].oraria
        q = {t: Decimal(1) for t in CD.istanti_mese("2025-05")}
        self.assertEqual((await self.registra(ore, 60))["presenti"], 744)
        [r] = (await self.s.scalars(select(C.Curva))).all()
        self.assertEqual((r.passo_minuti, r.intervalli_attesi, C.copertura([r], "2025-05", "2025-05")[0]["potenza"]), (60, 744, 4))
        # pochi quarti d'ora non cancellano un mese intero di ore
        e = await self.registra(dict(list(q.items())[:96]), 15)
        self.assertEqual((e["esito"], e["passo"], r.passo_minuti), ("invariato", 60, 60))
        e = await self.registra(q, 15, prova=True)
        self.assertEqual((e["esito"], r.passo_minuti), ("aggiornato", 60))
        e = await self.registra(q, 15)
        self.assertEqual((e["presenti"], r.passo_minuti, r.intervalli_presenti, C.copertura([r], "2025-05", "2025-05")[0]["potenza"]), (2976, 15, 2976, 4))
        self.assertEqual(CD.leggi_mese(self.radice, POD, "attiva_prelevata", "2025-05"), q)
        e = await self.registra(ore, 60)
        self.assertEqual((e["esito"], e["passo"]), ("invariato", 15))
        self.assertIn("quartorarie", e["avviso"])


class ElencoPod(unittest.TestCase):
    def test_tensione_e_potenza(self):
        righe = [["CODICE", "POD", "Indirizzo forn", "Sede", "Comune Fornitura", "kWh annui", "Tensione", "Potenza disponibile (kW)"],
                 ["1ABC", POD, "VIA A, 1", "Ospedale A", "Comune", 10, "MT", 3000], ["2ABC", POD2, "VIA B, 2", None, "Comune", 10, "bT", 50]]  # fmt: skip
        a, b = F._leggi_consumi_anagrafica({"Foglio1": righe})
        self.assertEqual((a.valori["sede_codice"], a.valori["descrizione"], a.valori["classe_tensione"], a.valori["potenza_disponibile_kw"]),
                         ("1ABC", "Ospedale A", "MT", 3000))  # fmt: skip
        self.assertEqual((b.valori["classe_tensione"], "descrizione" in b.valori), ("BT", False))


if __name__ == "__main__":
    unittest.main()
