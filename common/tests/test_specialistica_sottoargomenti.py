"""Sottoargomenti dell'assistente specialistico: regole di appartenenza, importazione, recupero (prima
le fonti del sottoargomento, poi il resto), strumenti MCP e coerenza degli elenchi del pacchetto.
    python -m pytest common/tests/test_specialistica_sottoargomenti.py
"""

from __future__ import annotations

import copy
import unittest
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.models import Base, Ente
from common.pacchetti import importa, leggi_pacchetto
from common.specialistica import contesto, formato, recupero, strumenti
from common.specialistica import modelli as M
from common.specialistica import sottoargomenti as SA
from common.specialistica.indicizza import Indicizzatore
from common.tests.specialistica_finti import ARGOMENTI, NormattivaFinta, elenco_energia, file_pacchetto

CARTELLA = Path(__file__).resolve().parents[2] / "pacchetto" / "specialistica"
PRESTAZIONE = {"codice": "prestazione", "nome": "Prestazione energetica", "parole": ["rendimento energetico"]}
ALTRO = {"codice": "incentivi", "nome": "Incentivi", "parole": ["conto termico"], "sempre": []}


def argomenti(sotto: list[dict]) -> dict:
    d = copy.deepcopy(ARGOMENTI)
    next(a for a in d["argomenti"] if a["codice"] == "energia")["sottoargomenti"] = sotto
    return d


def fonte(titolo: str, **altro) -> SimpleNamespace:
    return SimpleNamespace(**{"chiave": "x", "estremi": "D.M. 1", "titolo": titolo, "breve": None, "etichette": [], **altro})


class Regole(unittest.TestCase):
    def test_parole(self):
        s = {"parole": ["aia", "cantier", "qualità dell'aria"]}
        self.assertTrue(SA.appartiene(fonte("Nei CANTIERI mobili"), s))
        self.assertTrue(SA.appartiene(fonte("Rilascio dell'AIA"), s))
        self.assertTrue(SA.appartiene(fonte("Qualita dell'aria"), s))
        self.assertFalse(SA.appartiene(fonte("Aiazzone"), s))  # sigla: solo la parola intera
        self.assertFalse(SA.appartiene(fonte("Scantieri"), s))  # solo a inizio di parola
        self.assertTrue(SA.appartiene(fonte("Altro", etichette=["cantieri_edili"]), s))
        self.assertTrue(SA.appartiene(fonte("Altro", tecnodb=["Sicurezza/cantieri/DM.pdf"]), s))
        self.assertTrue(SA.appartiene(fonte("Altro", chiave="base"), {**s, "sempre": ["base"]}))

    def test_formato(self):
        formato.leggi(file_pacchetto(argomenti=argomenti([PRESTAZIONE])))
        for sbagliato in ([PRESTAZIONE, PRESTAZIONE], [{**PRESTAZIONE, "codice": "Con Spazi"}], [{**PRESTAZIONE, "parole": []}]):
            with self.assertRaises(formato.SpecialisticaNonValida):
                formato.leggi(file_pacchetto(argomenti=argomenti(sbagliato)))


class Pacchetto(unittest.TestCase):
    """Gli elenchi veri: ogni argomento ha i sottoargomenti, le norme di base esistono, nessuno è vuoto."""

    def test_elenchi(self):
        files = {f"specialistica/{p.relative_to(CARTELLA).as_posix()}": p.read_text("utf-8") for p in CARTELLA.rglob("*.yaml")}
        ps = formato.leggi(files)
        for a in ps.argomenti:
            voci = [*ps.elenchi[a.codice].norme, *ps.elenchi[a.codice].documenti]
            voci += [v for (_, c), e in ps.regionali.items() if c == a.codice for v in (*e.norme, *e.documenti)]
            chiavi = {v.chiave for v in ps.elenchi[a.codice].norme}
            self.assertGreaterEqual(len(a.sottoargomenti), 8, a.codice)
            coperte = 0
            regole = [{"parole": s.parole} for s in a.sottoargomenti]
            coperte = sum(any(SA.appartiene(v, r) for r in regole) for v in voci)
            self.assertGreater(coperte / len(voci), 0.75, a.codice)
            for s, r in zip(a.sottoargomenti, regole):
                self.assertLessEqual(set(s.sempre), chiavi, f"{a.codice}/{s.codice}: norme di base non in elenco")
                self.assertTrue(any(SA.appartiene(v, r) for v in voci), f"{a.codice}/{s.codice} senza fonti")


class Recupero(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(self.motore, expire_on_commit=False)
        ente = Ente(codice="prova", nome="Ente", dati_json={})
        self.db.add(ente)
        await self.db.commit()
        self.ente = ente.id
        recupero.svuota_cache()
        await self._importa([PRESTAZIONE, ALTRO])
        ind = Indicizzatore(NormattivaFinta())
        for f in (await self.db.scalars(select(M.SpecFonte))).all():
            await ind.indicizza(self.db, f)
        await self.db.commit()

    async def asyncTearDown(self):
        await self.db.close()
        await self.motore.dispose()

    async def _importa(self, sotto):
        await importa(self.db, self.ente, leggi_pacchetto(file_pacchetto({"energia": elenco_energia()}, argomenti=argomenti(sotto))))
        await self.db.commit()

    async def test_importazione(self):
        a = await recupero.argomento(self.db, self.ente, "energia")
        self.assertEqual(SA.pubblico(a), [{"codice": "prestazione", "nome": "Prestazione energetica"},
                                          {"codice": "incentivi", "nome": "Incentivi"}])  # fmt: skip
        altro = await recupero.argomento(self.db, self.ente, "ambiente")
        self.assertEqual(SA.pubblico(altro), [])
        await self._importa([PRESTAZIONE])  # elenco cambiato: si aggiorna
        await self.db.refresh(a)
        self.assertEqual([s["codice"] for s in SA.elenco(a)], ["prestazione"])

    async def test_prima_il_sottoargomento_poi_il_resto(self):
        domanda = "edifici a energia quasi zero"
        tutto = await recupero.cerca(self.db, self.ente, "energia", domanda, quanti=30)
        a = await recupero.argomento(self.db, self.ente, "energia")
        for codice in ("prestazione", "incentivi"):
            s = SA.trova(a, codice)
            trovati = await recupero.cerca(self.db, self.ente, "energia", domanda, quanti=30, sottoargomento=codice)
            self.assertTrue(trovati)  # anche se il sottoargomento non ha passaggi: resta l'argomento
            dentro = [SA.appartiene(t.fonte, s) for t in trovati]
            self.assertEqual(dentro, sorted(dentro, reverse=True))
            self.assertGreaterEqual({t.passaggio_id for t in trovati}, {t.passaggio_id for t in tutto})
        sconosciuto = await recupero.cerca(self.db, self.ente, "energia", domanda, quanti=30, sottoargomento="boh")
        self.assertEqual([t.passaggio_id for t in sconosciuto], [t.passaggio_id for t in tutto])

    async def test_strumenti_mcp(self):
        amb = strumenti.Ambito(self.ente, "prova")
        r = await strumenti.esegui(self.db, amb, "elenca_argomenti", {})
        energia = next(a for a in r["argomenti"] if a["codice"] == "energia")
        self.assertEqual([s["codice"] for s in energia["sottoargomenti"]], ["prestazione", "incentivi"])
        r = await strumenti.esegui(self.db, amb, "cerca_fonti", {"domanda": "energia quasi zero", "argomento": "energia",
                                                                "sottoargomento": "prestazione"})  # fmt: skip
        self.assertEqual(r["sottoargomento"], {"codice": "prestazione", "nome": "Prestazione energetica"})
        r = await strumenti.esegui(self.db, amb, "fonti_argomento", {"argomento": "energia", "sottoargomento": "incentivi"})
        self.assertEqual([f["titolo"] for f in r["fonti"] if "onto termico" not in str(f).replace("_", " ")], [])
        with self.assertRaises(strumenti.ErroreStrumento):
            await strumenti.esegui(self.db, amb, "cerca_fonti", {"domanda": "x", "argomento": "energia", "sottoargomento": "boh"})

    async def test_contesto(self):
        imp = SimpleNamespace(specialistica_quota_ufficiali=0.6, specialistica_passaggi=5)
        c = await contesto.costruisci(self.db, ente_id=self.ente, argomento="energia", domanda="energia quasi zero",
                                      fonti=contesto.Fonti(), budget=5000, settings=imp, sottoargomento="prestazione")  # fmt: skip
        self.assertEqual(c.nota_argomento(), "energia, in particolare Prestazione energetica")
        c = await contesto.costruisci(self.db, ente_id=self.ente, argomento="energia", domanda="energia quasi zero",
                                      fonti=contesto.Fonti(), budget=5000, settings=imp)  # fmt: skip
        self.assertEqual(c.nota_argomento(), "energia")


if __name__ == "__main__":
    unittest.main()
