"""Contabilità → Gestionale contabile: confronto e registrazione delle fatture, dal servizio SIMULATO e dalla cartella (SQLite, dati inventati).
    python -m unittest common.tests.test_contabilita_sincronizza
"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.contabilita.gestionale import adattatore as A
from common.contabilita.gestionale import mappatura as MA
from common.contabilita.gestionale import sincronizza as SI
from common.contabilita.gestionale import soap as S
from common.contabilita.gestionale import wsdl as W
from common.contabilita.gestionale.modelli import CollegamentoContabile, Sincronizzazione
from common.contabilita.modelli import Fattura, PagamentoFattura, QuotaFattura
from common.models import Base, Ente
from common.dati_ente import prova
from common.dati_ente.db import azzera_cache
from common.dati_ente.modelli import Contratto
from common.tests import contabilita_gestionale_finto as F

A1, B1 = "A00000000A", "B00000000B"


class Sincronizza(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        azzera_cache()
        S._SESSIONI.clear()
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.s = self.S()
        ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
        self.s.add(ente)
        contratti = list((await self.s.scalars(select(Contratto).order_by(Contratto.id).limit(2))).all())
        contratti[0].cig, contratti[1].cig = A1, B1
        await self.s.commit()
        self.ente, self.contratto = ente.id, contratti[0].id
        self.g = F.Gestionale(
            [("D1", "1", "05/11/2026", A1, "1.220,00", "R"), ("D2", "2", "06/11/2026", B1, "2.440,00", "L"), ("D3", "3", "07/11/2026", "Z99999999Z", "122,00", "R")],
            {"D1": F.fattura_xml("1", "2026-11-05", "1000.00", A1), "D2": F.fattura_xml("2", "2026-11-06", "2000.00", B1), "D3": F.fattura_xml("3", "2026-11-07", "100.00", "Z99999999Z")})  # fmt: skip
        struttura = await W.leggi(file={"finto.wsdl": F.WSDL, "ws": F.XSD_TIPI})
        self.ad = A.AdattatoreSoap(MA.leggi(F.MAPPATURA), struttura, S.ClienteSoap(self.g.http(), F.BASE + "/ws"))

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    async def prepara(self, ad=None, **kw):
        return await SI.prepara(self.s, self.s, self.ente, ad or self.ad, **{"dal": date(2026, 11, 1), "al": date(2026, 12, 1), **kw})

    async def applica(self, piano, confermate=None, ad=None):
        r = await SI.applica(self.s, self.s, self.ente, ad or self.ad, piano, confermate, "tecnico", archivio_dir=self.cartella.name, massimo=5_000_000)
        await self.s.commit()
        return r

    async def fatture(self):
        return {f.numero: f for f in (await self.s.scalars(select(Fattura).where(Fattura.eliminato_il.is_(None)))).all()}

    async def test_ciclo_completo(self):
        p = await self.prepara()
        self.assertEqual({v.chiave: v.esito for v in p.voci}, {"D1": "nuova", "D2": "nuova", "D3": "senza_contratto"})
        self.assertEqual(await self.fatture(), {})  # l'anteprima non scrive
        esito = await self.applica(p, {"D1": p.voci[0].impronta, "D2": "altra-impronta", "D9": "x"})
        self.assertEqual((esito["registrate"], [x["chiave"] for x in esito["non_salvate"]]), (1, ["D2", "D9"]))
        await self.applica(await self.prepara())  # automatico: solo quelle con un contratto
        f = await self.fatture()
        self.assertEqual({k: (x.origine, x.riferimento_esterno, x.stato, x.totale) for k, x in f.items()},
                         {"1": ("nfs", "D1", "ricevuta", Decimal("1220.00")), "2": ("nfs", "D2", "liquidata", Decimal("2440.00"))})  # fmt: skip
        self.assertEqual([q.contratto_id for q in (await self.s.scalars(select(QuotaFattura).where(QuotaFattura.fattura_id == f["1"].id))).all()], [self.contratto])
        self.assertEqual({v.esito for v in (await self.prepara()).voci if v.chiave != "D3"}, {"invariata"})  # idempotente
        # pagata nel gestionale: stato e mandato
        self.g.fatture[0] = (*self.g.fatture[0][:5], "P")
        p = await self.prepara()
        v = next(v for v in p.voci if v.chiave == "D1")
        self.assertEqual((v.esito, v.stato, v.pagamenti[0]["importo"], v.pagamenti[0]["riferimento"]), ("aggiorna", "pagata", Decimal("1000.00"), "M-77"))
        self.assertEqual((await self.applica(p))["aggiornate"], 1)
        self.assertEqual((await self.fatture())["1"].stato, "pagata")
        self.assertEqual(len((await self.s.scalars(select(PagamentoFattura))).all()), 1)
        self.assertEqual({v.esito for v in (await self.prepara()).voci if v.chiave != "D3"}, {"invariata"})
        # tolta in AURA: non rientra
        f = (await self.fatture())["2"]
        f.eliminato_il, f.chiave = datetime.now(), f"{f.chiave}|{f.id}"
        await self.s.commit()
        self.assertEqual({v.chiave: v.esito for v in (await self.prepara()).voci}["D2"], "tolta")

    async def test_per_contratto_e_stati_non_tradotti(self):
        self.g.richieste.clear()
        p = await self.prepara(contratto_id=self.contratto)
        self.assertEqual([v.chiave for v in p.voci], ["D1"])
        self.assertIn(A1.encode(), self.g.richieste[0].content)
        self.g.fatture[0] = (*self.g.fatture[0][:5], "ZZ")
        p = await self.prepara(contratto_id=self.contratto)
        self.assertIsNone(p.voci[0].stato)
        self.assertTrue(any("non tradotto" in a for a in p.avvisi))

    async def test_senza_scaricamento_del_file(self):
        del self.ad.mappa.funzioni["fattura_xml"]
        v = (await self.prepara()).voci[0]
        self.assertEqual(v.esito, "errore")
        self.assertIn("File XML", v.messaggio)

    async def test_file_mancante_non_ferma_gli_altri(self):
        del self.g.file["D1"]
        esito = await self.applica(await self.prepara())
        self.assertEqual((esito["registrate"], esito["non_salvate"][0]["chiave"]), (1, "D1"))
        self.assertIn("inesistente", esito["non_salvate"][0]["messaggio"])

    async def test_servizio_fermo_e_registro(self):
        self.g.guasto = __import__("httpx").Response(503, text="x")
        with self.assertRaises(S.ErroreSoap) as e:
            await self.prepara()
        c = CollegamentoContabile(ente_id=self.ente, tipo="soap")
        SI.annota(self.s, c, None, None, datetime.now(), origine="manuale", utente="tecnico", errore=str(e.exception))
        await self.s.commit()
        r = (await self.s.scalars(select(Sincronizzazione))).one()
        self.assertEqual((r.esito, "503" in r.errori[0]), ("ERRORE", True))

    async def test_cartella(self):
        with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": self.cartella.name}):
            base = Path(self.cartella.name) / "FATTURE"
            base.mkdir()
            (base / "a.xml").write_bytes(self.g.file["D1"])
            (base / "b.xml").write_bytes(self.g.file["D3"])
            (base / "rotto.xml").write_bytes(b"<x>")
            (base / "a_MT_001.xml").write_bytes(b"<MetadatiInvioFile><IdentificativoSdI>1</IdentificativoSdI><NomeFile>a.xml</NomeFile></MetadatiInvioFile>")
            ad = A.AdattatoreCartella(A.cartella("FATTURE"), 5_000_000)
            p = await self.prepara(ad)
            self.assertEqual({v.chiave: v.esito for v in p.voci}, {"a.xml": "nuova", "b.xml": "senza_contratto", "rotto.xml": "errore"})
            self.assertEqual((await self.applica(p, None, ad))["registrate"], 1)
            f = (await self.fatture())["1"]
            self.assertEqual((f.origine, f.riferimento_esterno, f.sha256 is not None), ("xml", None, True))
            self.assertEqual({v.chiave: v.esito for v in (await self.prepara(ad)).voci}["a.xml"], "invariata")
            self.assertEqual((base / "a.xml").read_bytes(), self.g.file["D1"])  # il file non si tocca
            # poi arriva il web service: la stessa fattura si riconosce e si collega, non si duplica
            v = next(v for v in (await self.prepara()).voci if v.chiave == "D1")
            self.assertEqual((v.esito, v.messaggio), ("aggiorna", "collegata al gestionale"))
            self.assertEqual([v.chiave for v in (await self.prepara(ad, contratto_id=self.contratto)).voci if v.esito != "errore"], ["a.xml"])
            self.assertEqual([v.chiave for v in (await self.prepara(ad, dal=date(2026, 11, 7))).voci if v.esito == "senza_contratto"], ["b.xml"])


if __name__ == "__main__":
    unittest.main()
