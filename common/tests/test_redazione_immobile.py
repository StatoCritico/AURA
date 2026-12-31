"""Dossier dell'immobile (common/redazione/immobile.py): regole, ordine secondo lo scopo, permessi, dati personali.

    python -m unittest common.tests.test_redazione_immobile
"""

from __future__ import annotations

import json
import unittest
from datetime import date

from common.redazione import immobile as I
from common.redazione import progetto as P
from common.redazione import schede_sede as SC
from common.redazione.dati_sede import DatiSede, leggi
from common.redazione.immobile_regole import rilievi
from common.tests import redazione_sede_finta as F

OGGI = date(2026, 12, 31)


class Dossier(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore, self.s = await F.prepara()

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    async def dati(self, senza=(), sede=5) -> DatiSede:
        return await leggi(F.contesto(self.s, senza), sede, OGGI)

    def codici(self, d: DatiSede, scopo: str = "vendita") -> list[str]:
        return [x.codice for x in rilievi(d, scopo, OGGI, I.configurazione())]

    async def test_regole(self):
        d = await self.dati()
        codici = self.codici(d)
        for atteso in ("intestatario_diverso", "senza_visura", "visura_vecchia", "scarto_interna", "scarto_catastale", "locazione_scaduta", "non_registrata", "occupata",
                       "rinnovo_scaduto", "non_adeguata", "ape_non_valido", "scaduto_aua", "contratti_oltre_fine"):  # fmt: skip
            self.assertIn(atteso, codici)
        self.assertNotIn("occupata", self.codici(d, "lavori"))
        d.sede["possesso"] = "locazione"
        self.assertIn("locazione_senza_contratto", self.codici(d))
        vuota = self.codici(await self.dati(sede=6))
        for atteso in ("sede_senza_titolo", "senza_catasto", "senza_ape", "senza_posizione"):
            self.assertIn(atteso, vuota)

    async def test_ordine_secondo_lo_scopo(self):
        d = await self.dati()
        self.assertEqual(self.codici(d, "vendita")[0], "intestatario_diverso")
        self.assertIn(self.codici(d, "ispezione")[0], ("rinnovo_scaduto", "non_adeguata"))
        for scopo, s in I.configurazione()["scopi"].items():
            with self.subTest(scopo=scopo):
                r = I.componi(P.Risposte(I.elenco_domande(), {"scopo": scopo}), d, OGGI)
                capitoli = [x.id for x in r.sezioni if x.id in SC.SCHEDE]
                self.assertEqual(capitoli, [k for k, _ in s["capitoli"]])
                self.assertEqual(I.verifica(r), [])

    async def test_documento(self):
        c = F.contesto(self.s)
        r = await I.TIPO.raccogli(c, {"sede_id": 5}, await F.rispondi(I.TIPO, c, {"sede_id": 5}, scopo="vendita", documenti="Titoli edilizi e agibilità"))
        testo = F.assembla(r)
        self.assertIn(F.CONDUTTORE, testo)
        self.assertNotIn(F.CF, testo)
        self.assertNotIn("ugo@example.it", testo)
        self.assertNotIn(F.CONDUTTORE, json.dumps([s.dati for s in r.sezioni], default=str))  # al modello niente nomi
        self.assertTrue(I.TIPO.riservata)
        self.assertIn("Non stima il valore di mercato", testo)
        self.assertFalse(any("Titoli edilizi" in x for x in r.mancanti))
        self.assertTrue(any("Atto di provenienza" in x for x in r.mancanti))
        eta = next(s for s in r.sezioni if s.id == "eta").tabelle[0].righe
        self.assertIn("vecchio", next(x for x in eta if x[0].startswith("Visura"))[3])

    async def test_permessi(self):
        d = await self.dati(("affitti", "patrimonio.catasto", "patrimonio.visure", "energia.ape"))
        r = I.componi(P.Risposte(I.elenco_domande(), {"scopo": "vendita"}), d, OGGI)
        testo = F.assembla(r)
        for parola in (F.CONDUTTORE, "particella 345", "1.200,00", "Data in locazione"):
            self.assertNotIn(parola, testo)
        self.assertFalse({"locazione_scaduta", "senza_catasto", "senza_ape", "intestatario_diverso"} & set(self.codici(d)))
        for nome in ("Locazioni attive", "Catasto", "Visure", "APE"):
            self.assertIn(f"{nome}: non visibile con i tuoi permessi", r.mancanti)

    async def test_senza_scopo_e_senza_sede(self):
        r = I.componi(P.Risposte(I.elenco_domande(), {"scopo": None}), await self.dati(sede=6), OGGI)
        self.assertTrue(r.sezioni[0].da_verificare)
        self.assertEqual(I.verifica(r), [])
        with self.assertRaises(LookupError):
            await I.TIPO.raccogli(F.contesto(self.s), {}, {})
        with self.assertRaises(LookupError):
            await self.dati(sede=99)


if __name__ == "__main__":
    unittest.main()
