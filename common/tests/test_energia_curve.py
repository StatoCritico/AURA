"""Curve quartorarie (common/energia/curve_dati.py e curve.py): CSV di e-distribuzione, cambio dell'ora (23 e 25 ore),
archivio compresso, unione dei mesi riscaricati, riepilogo e fasce, copertura. Dati inventati.
    python -m unittest common.tests.test_energia_curve
"""

from __future__ import annotations

import gzip
import io
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from common.energia import curve as C
from common.energia import curve_dati as CD
from common.energia import fonti as FO
from common.dati_ente import prova
from common.patrimonio import modelli as _modelli  # noqa: F401 - crea anche le tabelle delle altre aree

POD = "IT001E00000001"
INTESTAZIONE = ";".join(CD.intestazione_giornaliera())


def riga(giorno: str, valori) -> str:
    return f'"{giorno}";' + "".join(f'"{str(v).replace(".", ",")}";' for v in valori)


def csv_giorni(*righe: str) -> bytes:
    return "\n".join([INTESTAZIONE, *righe, ""]).encode()


def mese_intero(mese: str, valore: str = "0.5") -> CD.Serie:
    return {t: Decimal(valore) for t in CD.istanti_mese(mese)}


# tabelle di altre aree, finte
class _Finte(DeclarativeBase):
    pass


class Contatore(_Finte):
    __tablename__ = "finti_contatori"
    id: Mapped[int] = mapped_column(primary_key=True)
    codice: Mapped[str]
    vettore: Mapped[str]
    descrizione: Mapped[str | None]
    sede_id: Mapped[int | None]
    valido_al: Mapped[date | None]


class Impianto(_Finte):
    __tablename__ = "finti_impianti"
    id: Mapped[int] = mapped_column(primary_key=True)
    codice: Mapped[str | None]
    denominazione: Mapped[str]
    tipo: Mapped[str]
    pod: Mapped[str | None]
    sede_id: Mapped[int]
    stato: Mapped[str]
    valido_al: Mapped[date | None]


class Lettura(unittest.TestCase):
    def test_intestazione(self):
        self.assertTrue(INTESTAZIONE.startswith("Giorno;00:00-00:15;00:15-00:30"))
        self.assertTrue(INTESTAZIONE.endswith(";23:45-00:00"))

    def test_giorno_normale(self):
        letta = CD.leggi_csv(csv_giorni(riga("05/05/2026", [i / 10 for i in range(96)])))
        self.assertEqual(len(letta.serie), 96)
        self.assertEqual(letta.serie[datetime(2026, 5, 4, 22, 15, tzinfo=UTC)], Decimal("0.1"))  # 00:15 ora legale
        self.assertEqual(sum(letta.serie.values()), Decimal("456.0"))
        self.assertEqual(list(letta.per_mese()), ["2026-05"])

    def test_ottobre_due_righe(self):
        """25/10/2026: prima riga in ora legale fino alle 03, seconda in ora solare dalle 02: 100 intervalli."""
        prima = [1] * 12 + [0] * 84
        seconda = [0] * 8 + [2] * 88
        letta = CD.leggi_csv(csv_giorni(riga("25/10/2026", prima), riga("25/10/2026", seconda)))
        self.assertEqual((len(letta.serie), sum(letta.serie.values()), letta.avvisi), (100, 12 + 176, []))
        self.assertEqual(letta.serie[datetime(2026, 10, 25, 0, 0, tzinfo=UTC)], 1)  # 02:00 legale
        self.assertEqual(letta.serie[datetime(2026, 10, 25, 1, 0, tzinfo=UTC)], 2)  # 02:00 solare
        # riesportato nel formato del portale: le due ore 02 sommate, stesso totale
        g = CD.righe_giornaliere(letta.serie)
        self.assertEqual((len(g), g[0][1 + 8], sum(g[0][1:])), (1, 3, 188))

    def test_ottobre_zero_vero_non_si_perde(self):
        """Uno zero misurato nella prima ora 02 è un intervallo presente."""
        letta = CD.leggi_csv(csv_giorni(riga("25/10/2026", [0] * 96), riga("25/10/2026", [0] * 96)))
        self.assertEqual(len(letta.serie), 100)

    def test_ottobre_forma_inattesa_totale_conservato(self):
        letta = CD.leggi_csv(csv_giorni(riga("25/10/2026", [1] * 96), riga("25/10/2026", [1] * 96)))
        self.assertEqual((len(letta.serie), sum(letta.serie.values())), (100, 192))
        self.assertIn("valore inatteso", letta.avvisi[0])
        una = CD.leggi_csv(csv_giorni(riga("25/10/2026", [1] * 96)))
        self.assertEqual(len(una.serie), 96)
        self.assertIn("una sola riga", una.avvisi[0])

    def test_marzo(self):
        """29/03/2026: dalle 02 alle 03 non esiste; gli zeri del portale non sono misure."""
        letta = CD.leggi_csv(csv_giorni(riga("29/03/2026", [1] * 8 + [0] * 4 + [1] * 84)))
        self.assertEqual((len(letta.serie), sum(letta.serie.values()), letta.avvisi), (92, 92, []))

    def test_buchi_ed_errori(self):
        letta = CD.leggi_csv(csv_giorni(riga("05/05/2026", ["1"] * 90 + [""] * 6)))
        self.assertEqual(len(letta.serie), 90)  # vuoto = manca, non zero
        for dati, atteso in ((b"<!DOCTYPE html><html>errore</html>", "pagina web"), (b"a;b\nc;d\n", "attesa"), (b"", "non ci sono"),
                             (csv_giorni(riga("05/05/2026", ["x"] * 96)), "non numerico"),
                             (csv_giorni(riga("05/05/2026", [1] * 96), riga("05/05/2026", [1] * 96)), "compare 2 volte")):  # fmt: skip
            with self.assertRaises(CD.CurvaNonValida) as e:
                CD.leggi_csv(dati)
            self.assertIn(atteso, str(e.exception))

    def test_elenco_data_ora(self):
        letta = CD.leggi_csv(b"Data;kWh\n05/05/2026 10:00;1.234,5\n05/05/2026 10:15;2\n")
        self.assertEqual(letta.serie[datetime(2026, 5, 5, 8, 0, tzinfo=UTC)], Decimal("1234.5"))
        due = CD.leggi_csv(b"Data;kWh\n25/10/2026 02:30;2\n25/10/2026 02:45;1\n25/10/2026 02:45;4\n")
        self.assertEqual(due.serie[datetime(2026, 10, 25, 1, 45, tzinfo=UTC)], 4)  # la seconda 02:45 è solare
        with self.assertRaisesRegex(CD.CurvaNonValida, "non sono quartorarie"):
            CD.leggi_csv(b"Data;kWh\n05/05/2026 10:00;1\n05/05/2026 11:00;2\n")

    def test_andata_e_ritorno(self):
        for mese in ("2026-10", "2026-03", "2026-02"):
            serie = mese_intero(mese)
            self.assertEqual(CD.leggi_csv(CD.esporta_csv(serie, "csv")).serie, serie)


class Archivio(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.radice = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def test_scrive_unisce_e_non_riscrive(self):
        serie = mese_intero("2026-05")
        meta = dict(list(serie.items())[:1000])
        self.assertTrue(CD.scrivi_mese(self.radice, POD, "attiva_prelevata", "2026-05", meta)[2])
        completa, impronta, cambiata = CD.scrivi_mese(self.radice, POD, "attiva_prelevata", "2026-05", serie)
        self.assertEqual((len(completa), cambiata), (2976, True))
        self.assertEqual(CD.scrivi_mese(self.radice, POD, "attiva_prelevata", "2026-05", serie)[1:], (impronta, False))
        rettifica = {next(iter(serie)): Decimal(9)}
        completa = CD.scrivi_mese(self.radice, POD, "attiva_prelevata", "2026-05", rettifica)[0]
        self.assertEqual((len(completa), completa[next(iter(serie))]), (2976, 9))
        p = self.radice / "curve" / POD / "attiva_prelevata" / "2026-05.csv.gz"
        self.assertTrue(gzip.decompress(p.read_bytes()).startswith(b"inizio;valore\n2026-05-01T00:00+02:00;9\n"))
        self.assertEqual([x.name for x in p.parent.iterdir()], ["2026-05.csv.gz"])  # nessun file temporaneo

    def test_codici_confinati(self):
        for codice in ("../x", "A/B", "", "ab c/", "..", "X" * 50):
            with self.assertRaises(CD.CurvaNonValida):
                CD.percorso_relativo(codice, "attiva_prelevata", "2026-05")
        with self.assertRaises(CD.CurvaNonValida):
            CD.percorso_relativo(POD, "altro", "2026-05")

    def test_riepilogo_e_fasce(self):
        r = CD.riepiloga(mese_intero("2026-10"), "2026-10")
        self.assertEqual((r.attesi, r.presenti, r.totale), (31 * 96 + 4, 31 * 96 + 4, Decimal("1490.0")))
        self.assertEqual(sum(r.fasce.values()), r.totale)
        sparse = dict(list(mese_intero("2026-05").items())[::8])  # un mese con molti buchi si rilegge
        CD.scrivi_mese(self.radice, POD, "produzione", "2026-05", sparse)
        self.assertEqual(CD.leggi_mese(self.radice, POD, "produzione", "2026-05"), sparse)
        self.assertEqual(CD.riepiloga(mese_intero("2026-03"), "2026-03").attesi, 31 * 96 - 4)
        # martedì 5/5/2026 alle 10:00 è F1
        r = CD.riepiloga({datetime(2026, 5, 5, 8, 0, tzinfo=UTC): Decimal(3)}, "2026-05")
        self.assertEqual((r.fasce["F1"], r.massimo_il), (3, datetime(2026, 5, 5, 10, 0)))

    def test_raggruppa_mostra_i_buchi(self):
        serie = mese_intero("2026-05")
        del serie[datetime(2026, 5, 5, 8, 0, tzinfo=UTC)]
        ore = dict(CD.raggruppa(serie, date(2026, 5, 5), date(2026, 5, 5), "ora"))
        self.assertEqual((len(ore), ore["2026-05-05T10:00+02:00"], ore["2026-05-05T11:00+02:00"]), (24, None, 2.0))
        ottobre = CD.raggruppa(mese_intero("2026-10"), date(2026, 10, 25), date(2026, 10, 25), "ora")
        self.assertEqual((len(ottobre), sum(v for _k, v in ottobre)), (25, 50.0))

    def test_excel(self):
        import openpyxl

        libro = openpyxl.load_workbook(io.BytesIO(CD.esporta_xlsx(mese_intero("2026-10"), "prova", "kWh")))
        self.assertEqual(libro["Quartorario"].max_row, 1 + 31 * 96 + 4)
        self.assertEqual([c.value for c in libro["Riepilogo"][3]][:4], ["2026-10", 2980, 2980, 1490])


class Indice(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.radice = Path(self._t.name)
        self.motore = create_async_engine("sqlite+aiosqlite://")
        await prova.prepara(self.motore)
        self.s = AsyncSession(self.motore, expire_on_commit=False)
        self.punto = C.Punto(POD, "pod", sede_id=1)

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()
        self._t.cleanup()

    async def _registra(self, serie, **kw):
        return await C.registra(self.s, self.radice, self.punto, "attiva_prelevata", serie, "file", "prova", **kw)

    async def test_registra_anteprima_e_rilancio(self):
        due = {**mese_intero("2026-04"), **mese_intero("2026-05")}
        self.assertEqual([e["esito"] for e in await self._registra(due, prova=True)], ["nuovo", "nuovo"])
        self.assertFalse((self.radice / "curve").exists())
        await self._registra(due)
        self.assertEqual([e["esito"] for e in await self._registra(due)], ["invariato", "invariato"])
        # il file c'è ma l'indice no (database ripristinato): l'anteprima dice che c'è da registrare
        riga = (await self.s.scalars(select(C.Curva).where(C.Curva.mese == "2026-04"))).one()
        await self.s.delete(riga)
        await self.s.flush()
        self.assertEqual([e["esito"] for e in await self._registra(due, prova=True)], ["da registrare", "invariato"])
        self.assertEqual([e["esito"] for e in await self._registra(due)], ["registrato", "invariato"])
        self.assertEqual([e["esito"] for e in await self._registra(due, prova=True)], ["invariato", "invariato"])
        e = await self._registra({next(iter(mese_intero("2026-05"))): Decimal(7)})
        self.assertEqual((e[0]["esito"], e[0]["rettificati"], e[0]["presenti"]), ("aggiornato", 1, 2976))
        punti = await C.punti(self.s)
        self.assertEqual(punti[POD].grandezze["attiva_prelevata"],
                         {"primo": "2026-04", "ultimo": "2026-05", "mesi": 2, "incompleti": 0})  # fmt: skip

    async def test_fonte_che_prevale(self):
        """Ento prevale su e-distribuzione, che completa soltanto; il file caricato a mano sostituisce."""
        mese, istanti = "2026-05", CD.istanti_mese("2026-05")

        async def scrivi(fonte, serie, **kw):
            [e] = await C.registra(self.s, self.radice, self.punto, "attiva_prelevata", serie, fonte, "prova", **kw)
            [riga] = (await self.s.scalars(select(C.Curva))).all()
            return e, riga

        await scrivi("e_distribuzione", mese_intero(mese, "1"))
        e, riga = await scrivi("ento", {t: Decimal(2) for t in istanti[:10]})
        self.assertEqual((e["rettificati"], e["conservati"], riga.fonte), (10, 0, "ento"))
        e, riga = await scrivi("e_distribuzione", mese_intero(mese, "3"))
        self.assertEqual((e["esito"], e["conservati"], riga.fonte), ("invariato", 2976, "ento"))
        self.assertIn("in archivio c'è Ento, fonte che prevale: 2976 valori diversi non sostituiti", e["avviso"])
        e, _ = await scrivi("file", {istanti[0]: Decimal(9)}, prova=True, sostituisci=True)
        self.assertEqual((e["rettificati"], CD.leggi_mese(self.radice, POD, "attiva_prelevata", mese)[istanti[0]]), (1, 2))
        self.assertIn("1 valori diversi sostituiti", e["avviso"])
        e, riga = await scrivi("file", {istanti[0]: Decimal(9)}, sostituisci=True)
        self.assertEqual((e["avviso"] != "", riga.fonte), (True, "file"))
        # con gli stessi valori la fonte che prevale diventa quella del mese; un intervallo mancante si aggiunge
        e, riga = await scrivi("ento", {istanti[0]: Decimal(9)})
        self.assertEqual((e["esito"], riga.fonte), ("invariato", "ento"))
        parziale = {t: Decimal(1) for t in CD.istanti_mese("2026-04")[:5]}
        await C.registra(self.s, self.radice, self.punto, "attiva_prelevata", parziale, "ento", "prova")
        [e] = await C.registra(self.s, self.radice, self.punto, "attiva_prelevata", mese_intero("2026-04", "3"), "e_distribuzione", "prova")
        self.assertEqual((e["esito"], e["presenti"], e["conservati"], e["totale"]), ("aggiornato", 2880, 5, 5 + 2875 * 3))
        await FO.imposta(self.s, FO.CURVE, ["e_distribuzione", "ento", "elyx", "acquirente_unico", "file"], "prova")
        [e] = await C.registra(self.s, self.radice, self.punto, "attiva_prelevata", mese_intero("2026-04", "3"), "e_distribuzione", "prova")
        self.assertEqual((e["rettificati"], e["totale"]), (5, 2880 * 3))

    async def test_punti_da_contatori_e_impianti(self):
        """Le tabelle di altre aree: contatori elettrici (POD a 14 caratteri) e impianti, che danno il punto IMP."""
        async with self.motore.begin() as c:
            await c.run_sync(_Finte.metadata.create_all)
        self.s.add_all([Contatore(codice=POD + "X", vettore="Energia elettrica", sede_id=1), Contatore(codice="1", vettore="Gas"),
                        Impianto(id=7, denominazione="Tetto", tipo="Fotovoltaico", pod="IT001E00000005", sede_id=2, stato="esercizio")])  # fmt: skip
        await self.s.flush()
        modelli = {"energia_contatori": Contatore, "energia_impianti": Impianto}
        with mock.patch.object(C, "_modello", modelli.get):
            punti = await C.punti(self.s)
            self.assertEqual(list(await C.punti(self.s, sede_id=1)), [POD])
        self.assertEqual({k: (p.tipo, p.sede_id, p.impianto_id) for k, p in punti.items()},
                         {POD: ("pod", 1, None), "IT001E00000005": ("pod", 2, None), "IMP7": ("impianto", 2, 7)})  # fmt: skip
        self.assertEqual([k for k, p in punti.items() if p.immette], ["IT001E00000005"])  # solo il POD della sede con l'impianto

    async def test_scheda_sede(self):
        sede = type("S", (), {"id": 1})()
        self.assertEqual(await C.scheda_sede(self.s, sede), [])
        ultimo = C.ultimo_mese_chiuso()
        await self._registra({**mese_intero(ultimo), **dict(list(mese_intero(CD.sposta_mese(ultimo, -1)).items())[:50])})
        z = (await C.scheda_sede(self.s, sede))[0]
        self.assertEqual((z.scheda, z.stato, z.righe[0][0], z.righe[0][4]), ("curve", "attenzione", POD, 11))

    async def test_copertura(self):
        await self._registra({**mese_intero("2026-04"), **dict(list(mese_intero("2026-05").items())[:96])})
        righe = (await self.s.scalars(select(C.Curva))).all()
        self.assertEqual([x["stato"] for x in C.copertura(righe, "2026-03", "2026-05")], ["mancante", "completo", "incompleto"])
        self.assertEqual(C.ultimo_mese_chiuso(date(2026, 1, 15)), "2025-12")


if __name__ == "__main__":
    unittest.main()
