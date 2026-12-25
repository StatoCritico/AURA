"""Registrazione delle fatture su SQLite con il campione dell'archivio: idempotenza, abbinamento, pagamenti, XML dopo il PDF.
python -m unittest common.tests.test_contabilita_registra"""

from __future__ import annotations

import asyncio
import re
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common import archivio
from common.contabilita import fatture as F
from common.contabilita.modelli import (
    Certificato,
    Fattura,
    PagamentoFattura,
    RigaFattura,
    Sal,
)
from common.models import Base, Ente
from common.dati_ente import prova, scrittura
from common.dati_ente.modelli import Cig, Contratto, Operatore
from common.tests import fatture_finte as X


class Registra(unittest.TestCase):
    def _con_db(self, lavoro):
        async def esegui():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/p.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                await prova.prepara(motore)
                async with AsyncSession(motore, expire_on_commit=False) as s:
                    ente = Ente(codice="e", nome="e", dati_json={}, moduli_json=[])
                    impresa = Operatore(denominazione="Impresa Esempio S.r.l.", tipo="impresa", partita_iva=X.PIVA_IMPRESA)
                    s.add_all([ente, impresa])
                    await s.flush()
                    contratti = (await s.scalars((await scrittura.seleziona(s, Contratto)).where(Contratto.padre_id.is_(None)).order_by(Contratto.id).limit(2))).all()
                    for c, codice in zip(contratti, (X.CIG1, X.CIG2), strict=True):
                        c.operatore_id, c.cig = impresa.id, None
                        s.add(Cig(contratto_id=c.id, cig=codice, stato="attivo"))
                    contratti[0].cup = X.CUP1
                    await s.commit()

                    async def registra(contenuto, nome="f.xml", origine="file", **k):
                        r = await F.registra(s, ente.id, contenuto, nome, origine, "tecnico", archivio_dir=cartella, piva_ente=X.PIVA_ENTE, **k)
                        await s.commit()
                        return r

                    await lavoro(s, ente.id, contratti, registra, cartella)
                await motore.dispose()

        asyncio.run(esegui())

    def test_nuova_idempotente_e_pagamenti(self):
        async def lavoro(s, ente, contratti, registra, cartella):
            r = (await registra(X.semplice(), data_ricezione=date(2026, 3, 12)))[0]
            self.assertEqual((r.esito, r.contratti, r.numero), ("nuova", [contratti[0].id], "12/PA"))
            f = await s.get(Fattura, r.fattura_id)
            self.assertEqual(archivio.leggi(cartella, f.percorso), X.semplice())
            self.assertEqual((f.origine, f.operatore_id, f.stato, f.data_scadenza), ("xml", contratti[0].operatore_id, "ricevuta", date(2026, 5, 31)))
            q = (await F.quote_di(s, f.id))[0]
            self.assertEqual((q.imponibile, q.iva, q.proposta), (D("10000.00"), D("2200.00"), False))
            self.assertEqual({v["codice"] for v in f.avvisi if v["livello"] in ("attenzione", "errore")}, set())
            # la stessa fattura dal gestionale, firmata: niente doppione, solo stato e pagamenti
            for atteso in ("aggiornata", "invariata"):
                r2 = (await registra(X.firma(X.semplice()), "f.xml.p7m", "nfs", riferimento_esterno="NFS-1", stato="liquidata",
                                     pagamenti=[{"data": "2026-04-30", "importo": "4000.00", "riferimento": "M1"}]))[0]  # fmt: skip
                self.assertEqual((r2.esito, r2.fattura_id), (atteso, f.id))
            self.assertEqual((f.stato, f.riferimento_esterno, f.origine), ("liquidata", "NFS-1", "xml"))
            await registra(X.semplice(), origine="nfs", pagamenti=[{"data": "2026-05-05", "importo": "6000.00", "riferimento": "M2"}])
            self.assertEqual(f.stato, "pagata")
            self.assertEqual(await s.scalar(select(func.count()).select_from(PagamentoFattura)), 2)
            self.assertEqual(await s.scalar(select(func.count()).select_from(Fattura)), 1)
            self.assertEqual(await s.scalar(select(func.count()).select_from(RigaFattura)), 1)
            await registra(X.semplice(), origine="nfs", stato="ricevuta")
            self.assertEqual(f.stato, "pagata")  # non si torna indietro
            self.assertEqual(await F.conta_riferimento(s, ente, "NFS-1"), 1)

        self._con_db(lavoro)

    def test_lotto_errori_e_senza_contratto(self):
        async def lavoro(s, ente, contratti, registra, _):
            r = await registra(X.lotto(), "lotto.xml", stato="pagata")  # lo stato di un file con più fatture non vale
            self.assertEqual([(e.esito, e.contratti) for e in r], [("nuova", [contratti[0].id]), ("nuova", [contratti[1].id])])
            self.assertEqual({f.stato for f in (await s.scalars(select(Fattura))).all()}, {"ricevuta"})
            self.assertEqual((await registra(b"boh", "x.xml"))[0].esito, "scartata")
            self.assertEqual((await registra(X.metadati("a.xml", "1"), "a_MT.xml"))[0].esito, "scartata")
            r = (await registra(X.parcella(), "p.xml"))[0]
            self.assertEqual((r.esito, r.contratti), ("nuova", []))
            f = await s.get(Fattura, r.fattura_id)
            self.assertIn("contratto", {v["codice"] for v in f.avvisi})
            self.assertEqual((f.data_scadenza, f.dati["scadenza_fonte"]), (date(2026, 4, 30), "60 giorni dalla data della fattura, fine mese"))
            r = (await registra(X.semplice("9", cig_=None, cup=None, scadenza=None), contratto_id=contratti[1].id))[0]
            self.assertEqual(r.contratti, [contratti[1].id])
            self.assertFalse((await F.quote_di(s, r.fattura_id))[0].proposta)

        self._con_db(lavoro)

    def test_cup_e_piu_contratti(self):
        async def lavoro(s, ente, contratti, registra, _):
            r = (await registra(X.semplice("C1", cig_=None)))[0]
            f = await s.get(Fattura, r.fattura_id)
            self.assertEqual((r.contratti, f.dati["abbinamento"]), ([contratti[0].id], "cup_piva"))

            def due(righe1, righe2):
                return X.fattura(X.corpo(f"D{len(righe1)}", "2026-05-01", [X.riga(1, "a", "100.00"), X.riga(2, "b", "50.00")], [X.riepilogo("150.00", "33.00")],
                                         totale="183.00", altri=X.contratto(X.CIG1, righe=righe1) + X.contratto(X.CIG2, righe=righe2)))  # fmt: skip

            r = (await registra(due((1,), (2,))))[0]
            self.assertEqual({q.contratto_id: (q.imponibile, q.iva) for q in await F.quote_di(s, r.fattura_id)},
                             {contratti[0].id: (D("100.00"), D("22.00")), contratti[1].id: (D("50.00"), D("11.00"))})  # fmt: skip
            r = (await registra(due((), ())))[0]
            self.assertEqual(r.contratti, [])
            f = await s.get(Fattura, r.fattura_id)
            self.assertEqual(sorted(f.dati["contratti_possibili"]), sorted(c.id for c in contratti))

        self._con_db(lavoro)

    def test_pdf_poi_xml(self):
        async def lavoro(s, ente, contratti, registra, _):
            r = (await registra(X.pdf(X.PDF_COMPLETO), "copia.pdf"))[0]
            self.assertEqual((r.esito, r.da_confermare, r.numero, r.contratti), ("nuova", True, "45/2026", [contratti[0].id]))
            self.assertEqual((await registra(X.pdf(X.PDF_COMPLETO), "copia.pdf"))[0].esito, "invariata")
            r2 = (await registra(X.semplice("45/2026", "2026-04-15", "2000.00")))[0]
            self.assertEqual((r2.esito, r2.fattura_id), ("aggiornata", r.fattura_id))
            f = await s.get(Fattura, r.fattura_id)
            self.assertEqual((f.origine, f.da_confermare, f.percorso_pdf is not None, f.split_payment), ("xml", False, True, True))
            self.assertEqual(len(await F.quote_di(s, f.id)), 1)
            vuoto = (await registra(X.pdf(""), "scansione.pdf"))[0]
            self.assertIn("scansione", vuoto.messaggio)
            self.assertEqual((await registra(X.pdf(""), "scansione.pdf"))[0].fattura_id, vuoto.fattura_id)

        self._con_db(lavoro)

    def test_certificato_proposto(self):
        async def lavoro(s, ente, contratti, registra, _):
            c = contratti[0].id
            for n, importo, ritenuta in ((1, "9950.00", "50.00"), (2, "19900.00", "150.00")):  # ritenuta progressiva
                sal = Sal(ente_id=ente, contratto_id=c, numero=n, data=date(2026, n, 1), totale=D(n * 10000))
                s.add(sal)
                await s.flush()
                s.add(Certificato(ente_id=ente, contratto_id=c, sal_id=sal.id, numero=n, stato="emesso", importo=D(importo), ritenuta=D(ritenuta)))
            await s.commit()
            per_numero = {x["numero"]: k for k, x in (await F.certificati_di(s, ente, [c])).items()}
            r = (await registra(X.semplice("S1", imponibile="20000.00")))[0]  # lordo del secondo: 19.900 + 100
            self.assertEqual((await F.quote_di(s, r.fattura_id))[0].certificato_id, per_numero[2])
            f = await s.get(Fattura, r.fattura_id)
            tutte = await F.rivedi(s, s, f)
            self.assertIn("al lordo", next(v["messaggio"] for v in tutte if v["codice"] == "certificato"))
            r = (await registra(X.semplice("S2", imponibile="9000.00", sal=1)))[0]  # importo diverso, ma dice il SAL
            self.assertEqual((await F.quote_di(s, r.fattura_id))[0].certificato_id, per_numero[1])
            f = await s.get(Fattura, r.fattura_id)
            v = next(v for v in f.avvisi if v["codice"] == "certificato")
            self.assertEqual((v["livello"], v["differenza"]), ("attenzione", "-950.00"))
            self.assertIn("non è una causa di rifiuto", v["messaggio"])

        self._con_db(lavoro)


class Migrazione(unittest.TestCase):
    def test_colonne_uguali_al_modello(self):
        """0172 e modelli.py: stesse colonne, stesso tipo di massima, stessa obbligatorietà."""
        from common.contabilita import modelli as M

        sql = (Path(__file__).resolve().parents[2] / "deploy/k8s/sql/0172_fatture_quadro_economico.sql").read_text(encoding="utf-8")
        tipi = {"String": "CHAR", "Text": "TEXT", "Date": "DATE", "DateTime": "DATETIME", "Boolean": "TINYINT", "SmallInteger": "SMALLINT", "Integer": "INT",
                "BigInteger": "BIGINT", "JSON": "JSON", "Numeric": "DECIMAL"}  # fmt: skip
        for m in (M.Fattura, M.RigaFattura, M.QuotaFattura, M.PagamentoFattura, M.ImpostazioniFatture, M.QuadroEconomico, M.VoceQuadro):
            tabella = m.__table__
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {tabella.name} \((.*?)\n\) ENGINE", sql, re.S).group(1)
            colonne = {n: (tipo, resto) for n, tipo, resto in re.findall(r"^    ([a-z0-9_]+)\s+([A-Z]+(?:\([\d,]+\))?)([^\n]*)", corpo, re.M)}
            # la 0178 aggiunge oggetto e CUP ai quadri e toglie l'obbligo del contratto
            dopo = {"oggetto", "cup", "contratto_id"} if m is M.QuadroEconomico else set()
            self.assertEqual(set(colonne) | dopo, {c.name for c in tabella.columns}, tabella.name)
            for c in tabella.columns:
                if c.name in dopo:
                    continue
                tipo, resto = colonne[c.name]
                with self.subTest(f"{tabella.name}.{c.name}"):
                    self.assertIn(tipi[type(c.type).__name__], tipo)
                    if type(c.type).__name__ == "Numeric":
                        self.assertEqual(tipo, f"DECIMAL({c.type.precision},{c.type.scale})")
                    elif type(c.type).__name__ == "String":
                        self.assertIn(f"({c.type.length})", tipo)
                    self.assertEqual("NOT NULL" in resto or "PRIMARY KEY" in resto, not c.nullable)


if __name__ == "__main__":
    unittest.main()
