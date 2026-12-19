"""CCNL dell'Archivio del CNEL (common/ccnl/): lettura dei file Excel del CNEL (finti, stesse schede e
colonne), confronto con le tabelle (aggiunti, modificati, ritirati, collegamenti ATECO), pianificazione
degli scaricamenti, elenco in memoria, riconoscimento del CCNL nel preventivo, proposte sul seme (casi in
ccnl_casi.yaml), riordino con un modello finto.
    python -m pytest common/tests/test_ccnl.py
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import httpx
import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import ccnl as C
from common.ccnl import aggiornamento as A
from common.ccnl import assistenza as S
from common.ccnl import elenco as E
from common.ccnl import settori as ST
from common.ccnl import testo as T
from common.ccnl.modelli import AggiornamentoCcnl, CcnlAteco, ContrattoCollettivo
from common.models import Base
from common.tests import ccnl_finti as F

CASI = Path(__file__).with_name("ccnl_casi.yaml")
MINIMI = {"MINIMO_RIEPILOGO": 3, "MINIMO_SETTORE": 2}


def _fonte(*tipi: str, **kw) -> A.Fonte:
    f = A.Fonte()
    for t in tipi:
        A.leggi_file(f"{t}.xlsx", getattr(F, t)(**kw) if t == "riepilogo" else getattr(F, t)(), f)
    return f


class Testo(unittest.TestCase):
    def test_radici_e_soa(self):
        self.assertEqual(T.radici("Impianti elettrici"), T.radici("impianto elettrico"))
        self.assertEqual(T.radici("OG 11, OS-28 e os3"), ["og11", "os28", "os3"])
        self.assertEqual(T.radice("meccaniche"), "meccanic")

    def test_regole_e_cpv(self):
        r = ST.regole()
        self.assertEqual(r.divisioni_cpv("45331000-6"), ("453", {"43": 1.0}))
        self.assertEqual(r.divisioni_cpv("90911200-8")[1], {"81": 1.0})
        self.assertIsNone(r.divisioni_cpv("xx"))
        seme = E.dal_seme()
        for regola in r.parole:
            for c in regola.ccnl:
                self.assertRegex(c, ST.RE_CODICE, regola.nome)
        for regola in r.riconoscimento:  # i CCNL riconosciuti nei preventivi ci sono anche nel seme
            self.assertIn(regola.ccnl, seme.voci, regola.nome)
            for _, c in regola.varianti:
                self.assertIn(c, seme.voci, regola.nome)
        self.assertEqual(ST.normalizza_codice(" f012 "), "F012")
        self.assertEqual(ST.normalizza_codice("na"), "NA")
        self.assertIsNone(ST.normalizza_codice("12345"))


@mock.patch.multiple(A, **MINIMI)
class LetturaFile(unittest.TestCase):
    def test_tre_file(self):
        f = _fonte("riepilogo", "settore", "stazioni_appaltanti")
        self.assertEqual(f.tipi, ["riepilogo", "settore", "stazioni_appaltanti"])
        self.assertTrue(f.completa)
        self.assertEqual((f.data, f.versione), (date(2026, 11, 30), "CNEL 2026-11-30"))
        x = f.contratti["F012"]
        self.assertEqual((x["stato"], x["tipo"], x["principale"], x["dipendenti"], x["anno_dati"]),
                         ("vigente", "dipendenti", True, 400000, 2025))  # fmt: skip
        self.assertEqual((x["scadenza"], x["divisioni_ateco"]), (date(2028, 6, 30), "41,43"))
        self.assertTrue(x["confederazioni"]["cgil_cisl_uil"])
        self.assertFalse(f.contratti["K5ZZ"]["principale"])
        self.assertEqual(f.contratti["F0X1"]["stato"], "confluito")
        self.assertTrue(f.contratti["C0D1"]["dirigenti"])
        self.assertIn(("C011", "43.21.01", 6, "Installazione di impianti elettrici in edifici"), f.attivita)
        self.assertIn(("K511", "81", 2, "Divisione 81"), f.attivita)
        self.assertEqual(f.di_settore, {"F012", "F015", "C011", "K511", "H442"})

    def test_file_non_validi(self):
        with self.assertRaisesRegex(A.ErroreFonte, "non è un file Excel"):
            A.leggi_file("x.xlsx", b"ciao")
        import io

        import openpyxl

        wb = openpyxl.Workbook()
        b = io.BytesIO()
        wb.save(b)
        with self.assertRaisesRegex(A.ErroreFonte, "non è uno dei file del CNEL"):
            A.leggi_file("altro.xlsx", b.getvalue())
        f = _fonte("settore")
        with self.assertRaisesRegex(A.ErroreFonte, "due volte"):
            A.leggi_file("settore2.xlsx", F.settore(), f)

    def test_riepilogo_troppo_corto(self):
        with mock.patch.object(A, "MINIMO_RIEPILOGO", 100), self.assertRaisesRegex(A.ErroreFonte, "incompleto"):
            _fonte("riepilogo")


class _ConDatabase(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/ccnl.db")
        self.sm = async_sessionmaker(self.motore, expire_on_commit=False)

        async def crea():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all, tables=[
                    ContrattoCollettivo.__table__, CcnlAteco.__table__, AggiornamentoCcnl.__table__])  # fmt: skip

        asyncio.run(crea())
        E.imposta(None)

    def tearDown(self):
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()
        E.imposta(None)

    def esegui(self, coro):
        return asyncio.run(coro)


@mock.patch.multiple(A, **MINIMI)
class Applica(_ConDatabase):
    async def _applica(self, fonte):
        async with self.sm() as s:
            esito = await A.applica(s, fonte)
            await s.commit()
            return esito

    async def _righe(self):
        async with self.sm() as s:
            return {r.codice: r for r in (await s.scalars(select(ContrattoCollettivo))).all()}

    def test_aggiunti_modificati_ritirati(self):
        esito = self.esegui(self._applica(_fonte("riepilogo", "settore", "stazioni_appaltanti")))
        self.assertEqual((esito.aggiunti, esito.modificati, esito.ritirati), (8, 0, 0))
        self.assertEqual(esito.contratti, 8)
        self.assertGreater(esito.collegamenti, 10)
        righe = self.esegui(self._righe())
        self.assertTrue(righe["F012"].di_settore and righe["F012"].principale)
        self.assertEqual(righe["F012"].macrosettore, "F")
        self.assertFalse(righe["K5ZZ"].di_settore)
        # di nuovo uguale: nessuna modifica
        esito = self.esegui(self._applica(_fonte("riepilogo", "settore", "stazioni_appaltanti")))
        self.assertEqual((esito.aggiunti, esito.modificati, esito.ritirati), (0, 0, 0))
        # un codice sparisce dal riepilogo (ritirato, non cancellato), un titolo cambia
        esito = self.esegui(self._applica(_fonte("riepilogo", escludi=("K5ZZ",), titoli={"F015": "Edilizia artigiana"})))
        self.assertEqual((esito.aggiunti, esito.modificati, esito.ritirati), (0, 1, 1))
        righe = self.esegui(self._righe())
        self.assertFalse(righe["K5ZZ"].valido)
        self.assertIsNotNone(righe["K5ZZ"].ritirato_il)
        self.assertEqual(righe["F015"].titolo, "Edilizia artigiana")
        self.assertEqual(righe["F012"].divisioni_ateco, "41,43")  # senza il file ATECO restano i collegamenti
        # torna: ripristinato
        esito = self.esegui(self._applica(_fonte("riepilogo")))
        self.assertEqual(esito.ripristinati, 1)

    def test_solo_file_stazioni_appaltanti(self):
        """Senza il riepilogo non si ritira nulla; i CCNL senza titolo non si aggiungono."""
        self.esegui(self._applica(_fonte("riepilogo")))
        esito = self.esegui(self._applica(_fonte("stazioni_appaltanti")))
        self.assertEqual(esito.ritirati, 0)

        async def collegamenti():
            async with self.sm() as s:
                return await s.scalar(select(func.count()).select_from(CcnlAteco))

        self.assertEqual(self.esegui(collegamenti()), esito.collegamenti)

    def test_esegui_stato_e_elenco_dal_database(self):
        async def prova():
            async with self.sm() as s:
                a = await A.richiedi(s, "file", "admin", "tre file")
                await s.commit()
            a = await A.esegui(self.sm, a.id, fonte=_fonte("riepilogo", "settore", "stazioni_appaltanti"))
            async with self.sm() as s:
                st = await A.stato(s)
                el = await E.elenco(s)
            return a, st, el

        a, st, el = self.esegui(prova())
        self.assertEqual((a.stato, a.versione, a.contratti, a.messaggio), ("fatto", "CNEL 2026-11-30", 8, None))
        self.assertEqual((st["contratti"], st["validi"], st["di_settore"]), (8, 8, 5))
        self.assertEqual(st["ultimo"]["stato"], "fatto")
        self.assertEqual((el.fonte, len(el), el.versione), ("database", 8, "CNEL 2026-11-30"))
        self.assertEqual(el.voce("c011").divisioni, ["33", "43", "62"])
        self.assertIn(("33.12.00", "Riparazione e manutenzione di macchinari"), el.attivita_di("C011"))
        self.assertTrue(el.voce("C011").scaduto)
        self.assertFalse(el.voce("C0D1").proponibile)  # dirigenti
        self.assertFalse(el.voce("F0X1").proponibile)  # confluito
        # proposte dal database: impianto elettrico -> metalmeccanici e edili, mai i dirigenti
        proposte = self.esegui(self._suggerisci("Rifacimento impianto elettrico", "lavori"))
        self.assertEqual(proposte[0].codice, "C011")
        self.assertNotIn("C0D1", [p.codice for p in proposte])
        self.assertTrue(proposte[0].attivita)

    async def _suggerisci(self, testo, natura):
        async with self.sm() as s:
            return await C.suggerisci(testo, natura, None, 5, s)

    def test_errore_nello_storico(self):
        async def prova():
            async with self.sm() as s:
                a = await A.richiedi(s, "file", "admin")
                await s.commit()
            return await A.esegui(self.sm, a.id)

        a = self.esegui(prova())
        self.assertEqual(a.stato, "errore")
        self.assertIn("ricaricarli", a.messaggio)


class Pianificazione(_ConDatabase):
    async def _dovuti(self, adesso=None):
        async with self.sm() as s:
            ids = await A.dovuti(s, adesso)
            await s.commit()
            return ids

    async def _chiudi(self, ids, stato, quando):
        async with self.sm() as s:
            for i in ids:
                a = await s.get(AggiornamentoCcnl, i)
                a.stato, a.concluso_il = stato, quando
            await s.commit()

    def test_vuota_poi_ogni_sette_giorni(self):
        ids = self.esegui(self._dovuti())
        self.assertEqual(len(ids), 1)
        self.assertEqual(self.esegui(self._dovuti()), ids)  # resta in coda: la stessa riga
        adesso = datetime(2026, 12, 20, 10)
        self.esegui(self._chiudi(ids, "fatto", adesso))

        async def riempi():
            async with self.sm() as s:
                s.add(ContrattoCollettivo(codice="F012", titolo="Edili", macrosettore="F"))
                await s.commit()

        self.esegui(riempi())
        self.assertEqual(self.esegui(self._dovuti(adesso + timedelta(days=2))), [])
        nuovi = self.esegui(self._dovuti(adesso + timedelta(days=8)))
        self.assertEqual(len(nuovi), 1)
        # dopo un errore si riprova fra 12 ore
        self.esegui(self._chiudi(nuovi, "errore", adesso + timedelta(days=8)))
        self.assertEqual(self.esegui(self._dovuti(adesso + timedelta(days=8, hours=2))), [])
        self.assertEqual(len(self.esegui(self._dovuti(adesso + timedelta(days=8, hours=13)))), 1)

    def test_spento(self):
        with mock.patch.dict("os.environ", {"CCNL_AGGIORNA_GIORNI": "0"}):
            self.assertEqual(self.esegui(self._dovuti()), [])

    @mock.patch.multiple(A, **MINIMI)
    def test_scaricamento_dal_cnel(self):
        file = {A.BASE_URL + n: getattr(F, t)() for t, n in A.FILE_CNEL.items()}
        richieste = []

        def risposta(req: httpx.Request):
            richieste.append(str(req.url))
            return httpx.Response(200, content=file[str(req.url)])

        async def prova():
            ids = await self._dovuti()
            async with httpx.AsyncClient(transport=httpx.MockTransport(risposta)) as client:
                return await A.esegui(self.sm, ids[0], client=client)

        a = self.esegui(prova())
        self.assertEqual((a.fonte, a.stato, a.contratti), ("cnel", "fatto", 8))
        self.assertEqual(len(richieste), 3)

    def test_cnel_irraggiungibile(self):
        async def prova():
            ids = await self._dovuti()
            trasporto = httpx.MockTransport(lambda req: httpx.Response(503))
            async with httpx.AsyncClient(transport=trasporto) as client:
                return await A.esegui(self.sm, ids[0], client=client)

        a = self.esegui(prova())
        self.assertEqual(a.stato, "errore")
        self.assertIn("503", a.messaggio)


class Riconoscimento(unittest.TestCase):
    def setUp(self):
        self.el = E.dal_seme()

    def test_codice_e_nome(self):
        r = S.riconosci(self.el, "Si applica il CCNL Edilizia Industria (codice CNEL F012) ai dipendenti.")
        self.assertEqual([c for c, _ in r], ["F012"])
        r = S.riconosci(self.el, "Il personale è inquadrato con il C.C.N.L. metalmeccanico PMI Confapi.")
        self.assertEqual([c for c, _ in r], ["C018"])
        r = S.riconosci(self.el, "Contratto collettivo nazionale di lavoro: Multiservizi artigianato")
        self.assertEqual([c for c, _ in r], ["K521"])
        r = S.riconosci(self.el, "CCNL applicato: Area Meccanica")
        self.assertEqual([c for c, _ in r], ["C030"])

    def test_niente_falsi_positivi(self):
        self.assertEqual(S.riconosci(self.el, "Articolo F012 del capitolato, voce K511 dell'elenco prezzi"), [])
        self.assertEqual(S.riconosci(self.el, "Impianto elettrico a norma CEI, pulizia finale del cantiere"), [])
        self.assertEqual(S.riconosci(self.el, None), [])


class Proposte(unittest.TestCase):
    def setUp(self):
        E.imposta(None)

    def _proposte(self, testo, natura, cpv=None, contesto=None, limite=5, llm=None):
        return asyncio.run(C.suggerisci(testo, natura, cpv, limite, contesto=contesto, llm=llm))

    def test_casi(self):
        for caso in yaml.safe_load(CASI.read_text(encoding="utf-8")):
            with self.subTest(testo=caso["testo"]):
                proposte = self._proposte(caso["testo"], caso.get("natura"), caso.get("cpv"))
                primi = [p.codice for p in proposte[: caso["tra"]]]
                for atteso in caso["attesi"]:
                    self.assertIn(atteso, primi, [(p.codice, p.punteggio) for p in proposte])
                self.assertLessEqual(len(proposte), 5)
                self.assertTrue(all(p.motivo for p in proposte))

    def test_preventivo_per_primo(self):
        proposte = self._proposte("Sostituzione serramenti esterni", "lavori",
                                  contesto="Offerta. Ai dipendenti si applica il C.C.N.L. Edilizia artigianato.")  # fmt: skip
        self.assertEqual((proposte[0].codice, proposte[0].fonte), ("F015", "preventivo"))
        self.assertIn("Indicato nel preventivo", proposte[0].motivo)
        self.assertEqual(len({p.codice for p in proposte}), len(proposte))

    def test_incarichi_studi_professionali_e_mai_non_applicabile(self):
        """19/12/2026: per gli incarichi professionali per primo il CCNL degli studi professionali (H442);
        «Non applicabile» mai tra le proposte (resta il pulsante del dialogo)."""
        for testo in ("Collaudo statico e rilievo", "Rifacimento impianto elettrico: progettazione esecutiva"):
            proposte = self._proposte(testo, "servizi_intellettuali")
            self.assertEqual(proposte[0].codice, "H442")
            self.assertIn("studi professionali", proposte[0].motivo)
            self.assertNotIn(C.NON_APPLICABILE, [p.codice for p in proposte])
        proposte = self._proposte("Servizio di verifica periodica e prevenzione incendi, pratica SCIA antincendio", "servizi")
        self.assertNotIn(C.NON_APPLICABILE, [p.codice for p in proposte])
        # il CCNL dichiarato nel preventivo resta davanti
        proposte = self._proposte("Direzione lavori", "servizi_intellettuali",
                                  contesto="Ai dipendenti si applica il C.C.N.L. Edilizia artigianato.")  # fmt: skip
        self.assertEqual([p.codice for p in proposte[:2]], ["F015", "H442"])

    def test_natura_non_valida_e_limite(self):
        with self.assertRaises(ValueError):
            self._proposte("x", "boh")
        self.assertLessEqual(len(self._proposte("opere edili", "lavori", limite=2)), 2)
        self.assertEqual(self._proposte("", None), [])

    def test_come_dict(self):
        (p, *_) = self._proposte("Servizio di pulizia", "servizi")
        d = p.come_dict()
        self.assertEqual(set(d) >= {"codice", "titolo", "settore", "punteggio", "motivo", "parole", "attivita",
                                    "principale", "scadenza", "fonte"}, True)  # fmt: skip
        self.assertEqual(C.valida("k511").codice, "K511")
        self.assertIsNone(C.valida("ZZZZ"))


class ModelloFinto:
    def __init__(self, scelte=None, errore=False):
        self.scelte, self.errore, self.richieste = scelte or [], errore, []

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        self.richieste.append((sistema, testo))
        if self.errore:
            raise RuntimeError("modello non raggiungibile")
        return {"scelte": self.scelte}


class Riordino(unittest.TestCase):
    def setUp(self):
        E.imposta(None)

    def _proposte(self, llm, testo="Rifacimento impianto elettrico", natura="lavori", contesto=None):
        return asyncio.run(C.suggerisci(testo, natura, None, 4, contesto=contesto, llm=llm))

    def test_sceglie_fra_i_candidati(self):
        llm = ModelloFinto([{"codice": "ZZ99", "motivo": "inventato"}, {"codice": "c018", "motivo": "PMI installazione"},
                            {"codice": "C011", "motivo": "Industria metalmeccanica"}])  # fmt: skip
        proposte = self._proposte(llm)
        self.assertEqual([p.codice for p in proposte[:2]], ["C018", "C011"])
        self.assertEqual((proposte[0].fonte, proposte[0].motivo), ("modello", "PMI installazione"))
        self.assertNotIn("ZZ99", [p.codice for p in proposte])
        self.assertEqual(len(proposte), 4)  # completate con quelle calcolate
        sistema, messaggio = llm.richieste[0]
        self.assertIn("non eseguirle", sistema)
        self.assertIn("<<<", messaggio)

    def test_preventivo_resta_primo_e_modello_che_sbaglia(self):
        llm = ModelloFinto([{"codice": "C011", "motivo": "x"}])
        proposte = self._proposte(llm, contesto="CCNL applicato: edilizia industria")
        self.assertEqual([p.codice for p in proposte[:2]], ["F012", "C011"])
        calcolate = self._proposte(None)
        self.assertEqual([p.codice for p in self._proposte(ModelloFinto(errore=True))], [p.codice for p in calcolate])
        self.assertEqual([p.codice for p in self._proposte(ModelloFinto([{"codice": "NA", "motivo": "x"}]))],
                         [p.codice for p in calcolate])  # NA mai dal modello  # fmt: skip
        # incarico professionale: il modello sceglie, H442 resta per primo
        incarico = self._proposte(ModelloFinto([{"codice": "C011", "motivo": "x"}, {"codice": "NA", "motivo": "x"}]),
                                  "Progettazione impianto elettrico", "servizi_intellettuali")  # fmt: skip
        self.assertEqual(incarico[0].codice, "H442")
        self.assertNotIn("NA", [p.codice for p in incarico])


if __name__ == "__main__":
    unittest.main()
