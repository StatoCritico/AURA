"""BIM: versioni della libreria (common/bim/aggiornamenti.py), con registro npm e servizio finti.
    python -m unittest common.tests.test_bim_aggiornamenti
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common.bim import aggiornamenti as A  # noqa: E402
from common.models import Base  # noqa: E402
from common.tests import bim_registro_finto as F  # noqa: E402


class Semver(unittest.TestCase):
    def test_ordine(self):
        in_ordine = ["0.0.77", "0.0.81", "0.188.0", "3.6.0-alpha.2", "3.6.0-alpha.10", "3.6.0-beta", "3.6.0", "3.6.10", "3.10.0"]
        self.assertEqual(sorted(reversed(in_ordine), key=A.chiave), in_ordine)
        self.assertTrue(A.piu_nuova("3.10.0", "3.9.9"))
        for a, b in (("3.6.1", "3.6.1"), (None, "1.0.0"), ("1.0.0", None), ("niente", "1.0.0")):
            self.assertFalse(A.piu_nuova(a, b))

    def test_intervalli(self):
        casi = [
            ("3.6.2", "~3.6.0", True), ("3.7.0", "~3.6.0", False), ("3.7.0", "^3.6.0", True), ("4.0.0", "^3.6.0", False),
            ("0.0.81", "^0.0.81", True), ("0.0.82", "^0.0.81", False), ("0.3.0", "^0.2.1", False), ("0.2.9", "^0.2.1", True),
            ("0.188.0", ">=0.182.0", True), ("0.188.0", ">= 0.159.0", True), ("3.6.2", ">=3.4.0 <3.7.0", True),
            ("3.7.0", ">=3.4.0 <3.7.0", False), ("3.7.0", "~3.6.0 || ^3.7.0", True), ("3.6.2", "3.x", True),
            ("4.0.0", "3", False), ("3.6.2", "*", True), ("3.6.2", "", True), ("0.9.9", "0.9.9", True), ("0.10.0", "0.9.9", False),
            ("2.5.0", "1.2.3 - 2.4.0", False), ("2.0.0", "1.2.3 - 2.4.0", True), ("3.7.0", ">3.6", True), ("3.6.9", ">3.6", False),
            ("3.6.9", "<=3.6", True), ("4.0.0-alpha.1", "^3.6.0", False),
        ]  # fmt: skip
        for versione, intervallo, atteso in casi:
            self.assertIs(A.soddisfa(versione, intervallo), atteso, f"{versione} {intervallo}")
        with self.assertRaises(ValueError):
            A.soddisfa("3.6.2", "latest")


class Compatibilita(unittest.TestCase):
    def test_da_sola_insieme_e_incompatibile(self):
        meta = {"@thatopen/components": {"3.6.1": {"peerDependencies": {"@thatopen/fragments": "~3.6.0"}},
                                         "3.7.0": {"peerDependencies": {"@thatopen/fragments": "~3.7.0"}}},
                "@thatopen/fragments": {"3.6.2": {}, "3.7.0": {"peerDependencies": {"three": ">=0.182.0"}}},
                "three": {"0.188.0": {}}}  # fmt: skip
        ora = {"@thatopen/components": "3.6.1", "@thatopen/fragments": "3.6.2", "three": "0.188.0"}
        # escono tutte e due: si aggiornano insieme
        e = A.compatibilita(ora, {**ora, "@thatopen/components": "3.7.0", "@thatopen/fragments": "3.7.0"}, meta)
        self.assertEqual(e, {
            "@thatopen/components": {"incompatibile": [], "insieme": ["@thatopen/fragments"]},
            "@thatopen/fragments": {"incompatibile": [], "insieme": ["@thatopen/components"]}})  # fmt: skip
        # esce solo fragments: components installato non l'accetta e non c'è altro da fare
        e = A.compatibilita(ora, {**ora, "@thatopen/fragments": "3.7.0"}, meta)
        self.assertEqual(list(e), ["@thatopen/fragments"])
        self.assertEqual(e["@thatopen/fragments"]["insieme"], [])
        self.assertIn("@thatopen/components 3.6.1 richiede @thatopen/fragments ~3.6.0", e["@thatopen/fragments"]["incompatibile"][0])
        self.assertEqual(A.compatibilita(ora, ora, meta), {})


class Controllo(unittest.TestCase):
    def esegui(self, prova, **ambiente):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/a.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                    await prova(db)
                await motore.dispose()

        with mock.patch.dict(os.environ, {"BIM_URL": F.URL, **ambiente}), mock.patch.object(A, "_TRASPORTO", None):
            asyncio.run(principale())

    def test_versione_nuova(self):
        async def prova(db):
            rete = F.Rete()
            A._TRASPORTO = rete.trasporto()
            s = await A.controlla(db)
            self.assertEqual((s["errore"], s["da_aggiornare"], len(s["componenti"])), (None, 0, len(A.PACCHETTI)))
            rete.pubblica("@thatopen/fragments", "3.7.0")
            rete.pubblica("@thatopen/fragments", "4.0.0-alpha.1", ultima=False)
            s = await A.controlla(db)
            self.assertEqual(s, await A.stato(db))
            f = next(c for c in s["componenti"] if c["pacchetto"] == "@thatopen/fragments")
            self.assertEqual((f["installata"], f["disponibile"], f["nuova"], f["tipo"]), ("3.6.2", "3.7.0", True, "minore"))
            self.assertEqual(f["note"], "https://github.com/ThatOpen/engine_fragment/blob/main/CHANGELOG.md")
            w = next(c for c in s["componenti"] if c["pacchetto"] == "web-ifc")
            self.assertEqual(w["note"], "https://github.com/ThatOpen/engine_web-ifc/releases")
            self.assertTrue(any("@thatopen/components 3.6.1 richiede" in x for x in f["incompatibile"]))
            self.assertEqual(s["da_aggiornare"], 1)
            self.assertIn("/@thatopen%2Ffragments", rete.richieste)  # la barra del nome va codificata

        self.esegui(prova)

    def test_anteprima_come_latest(self):
        async def prova(db):
            rete = F.Rete()
            rete.pubblica("web-ifc", "0.0.82", ultima=False)
            rete.pubblica("web-ifc", "0.0.84-rc.1")
            rete.pubblica("web-ifc", "0.0.83", ultima=False, deprecated="ritirata")
            A._TRASPORTO = rete.trasporto()
            s = await A.controlla(db)
            self.assertEqual(next(c for c in s["componenti"] if c["pacchetto"] == "web-ifc")["disponibile"], "0.0.82")

        self.esegui(prova)

    def test_three_segue_that_open(self):
        """Una three più recente di quella provata da That Open si dice ma non si propone; quando la provano, sì."""

        async def prova(db):
            rete = F.Rete()
            A._TRASPORTO = rete.trasporto()
            rete.pubblica("three", "0.185.0", ultima=False)
            rete.pubblica("three", "0.188.0")
            s = await A.controlla(db)
            t = next(c for c in s["componenti"] if c["pacchetto"] == "three")
            self.assertEqual((t["disponibile"], t["nuova"], s["da_aggiornare"]), ("0.184.0", False, 0))
            self.assertIn("three 0.188.0 è uscita, ma @thatopen/components-front 3.6.2 è provata con three 0.184.0", t["incompatibile"][0])
            rete.pubblica("@thatopen/components-front", "3.6.3", devDependencies={"three": "0.185.0"})
            t = next(c for c in (await A.controlla(db))["componenti"] if c["pacchetto"] == "three")
            self.assertEqual((t["disponibile"], t["nuova"]), ("0.185.0", True))

        self.esegui(prova)

    def test_guasti(self):
        """Servizio o registro fermi: errore nello stato, i dati di prima restano, niente versioni inventate."""

        async def prova(db):
            rete = F.Rete()
            A._TRASPORTO = rete.trasporto()
            rete.servizio = False
            s = await A.controlla(db)  # primo controllo senza servizio: non si sa che cosa è installato
            self.assertIn("Servizio BIM: non raggiungibile", s["errore"])
            self.assertEqual((s["da_aggiornare"], s["riuscito_il"]), (0, None))
            self.assertTrue(all(c["installata"] is None and c["disponibile"] for c in s["componenti"]))
            rete.servizio = True
            buono = await A.controlla(db)
            self.assertIsNone(buono["errore"])
            rete.guasti = {"web-ifc": 503}
            rete.pubblica("three", "0.189.0")
            s = await A.controlla(db)
            self.assertIn("Registro npm: web-ifc: HTTP 503", s["errore"])
            self.assertEqual(next(c for c in s["componenti"] if c["pacchetto"] == "web-ifc")["disponibile"], "0.0.81")
            rete.risposta_servizio = {"servizio": "1", "componenti": {}}
            self.assertIn("non contiene le versioni", (await A.controlla(db))["errore"])

        self.esegui(prova)

    def test_non_configurato(self):
        async def prova(db):
            rete = F.Rete()
            A._TRASPORTO = rete.trasporto()
            s = await A.controlla(db)
            self.assertEqual((s["configurato"], s["componenti"], rete.richieste), (False, [], []))

        self.esegui(prova, BIM_URL="")


if __name__ == "__main__":
    unittest.main()
