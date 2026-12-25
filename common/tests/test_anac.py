"""Copia locale dei contratti ANAC (common/anac): lettura dei file, giro, ripresa, confronto con i contratti di AURA,
importazione, servizio in linea. Portale finto (common/tests/anac_finti.py), nessuna rete.
    python -m unittest common.tests.test_anac
"""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import rete
from common.anac import aggiorna as A
from common.anac import confronto as C
from common.anac import in_linea, lettura
from common.anac import modelli as M
from common.archivi import anac as popola_anac
from common.archivi import popola
from common.cpv.modelli import CodiceCpv
from common.models import Base, Ente
from common.dati_ente import prova
from common.dati_ente.modelli import Cig, Contratto
from common.tests import anac_finti as F

ADESSO = datetime(2026, 12, 22, 10, 0)


class Anac(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        p = mock.patch.object(rete, "verifica_url", lambda u: u)
        p.start()
        self.addCleanup(p.stop)
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.S() as db:
            ente = Ente(codice="ausl", nome="Azienda di prova", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            self.ente = ente.id
            db.add(M.AnacImpostazioni(ente_id=ente.id, codice_fiscale=F.CF, dal_anno=2023, richiesto_il=ADESSO))
            await db.commit()

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def giro(self, file=None, adesso=ADESSO, chieste=None, altri=("B0000AD5AA",)):
        async def cig_aura(_codice):
            return set(altri)

        return await A.giro(self.S, http=F.client(file, chieste), altri_cig=cig_aura, pausa=0, adesso=lambda: adesso)

    async def test_giro(self):
        e = await self.giro()
        self.assertEqual((e.file, e.errori), (len(F.FILE), []))
        async with self.S() as db:
            cig = {x.cig: x for x in (await db.scalars(select(M.AnacCig))).all()}
            self.assertEqual(sorted(cig), ["B000000002", "B123456789", "Z000000001"])  # non quello dell'altro ente
            x = cig["B123456789"]
            self.assertEqual((x.cpv, x.importo, x.importo_sicurezza, x.anno), ("45331110", Decimal("40000.00"), Decimal("1200.50"), 2025))
            self.assertEqual([c["codice"] for c in x.dati["cpv"]], ["45331000", "45331110"])
            self.assertTrue(cig["Z000000001"].smartcig)
            schede = await C.schede_di(db, self.ente, ["B123456789", "B0000AD5AA", "BFFFFFFFFF"])
            # l'aggiornamento di novembre sostituisce la riga di gennaio, non la raddoppia
            self.assertEqual([a["data_inizio_effettiva"] for a in schede["B123456789"]["avvio-contratto"]], ["2025-03-10"])
            self.assertIn("cup", schede["B0000AD5AA"])  # CIG di AURA che manca dall'anagrafica di ANAC
            self.assertNotIn("BFFFFFFFFF", schede)
            imp = await M.impostazioni(db, self.ente)
            self.assertEqual((imp.esito, imp.in_corso_dal, imp.richiesto_il), (M.COMPLETATO, None, None))
        # niente di nuovo: dopo tre notti si controlla, ma non si scarica nulla
        chieste = []
        self.assertEqual((await self.giro(adesso=ADESSO + timedelta(days=1))).enti, 0)
        self.assertEqual((await self.giro(adesso=ADESSO + timedelta(days=3), chieste=chieste)).enti, 1)
        self.assertEqual(chieste, [])

    async def test_errore_e_ripresa(self):
        rotto = F.FILE | {"cup_csv": (F.NOVEMBRE, None)}
        e = await self.giro(rotto)
        self.assertEqual((e.file, len(e.errori)), (len(F.FILE) - 1, 1))
        async with self.S() as db:
            self.assertEqual((await M.impostazioni(db, self.ente)).esito, M.PARZIALE)
        chieste = []
        await self.giro(adesso=ADESSO + timedelta(days=1), chieste=chieste)  # la notte dopo, solo quello che manca
        self.assertEqual(chieste, ["cup_csv"])

    async def test_primo_giro_solo_a_richiesta(self):
        imp = M.AnacImpostazioni(attivo=True, codice_fiscale=F.CF)
        self.assertFalse(A.dovuto(imp, ADESSO, 4))
        imp.richiesto_il = ADESSO
        self.assertTrue(A.dovuto(imp, ADESSO, 4))
        imp.in_corso_dal = ADESSO
        self.assertFalse(A.dovuto(imp, ADESSO + timedelta(hours=1), 4))

    async def test_a_capo_nel_testo(self):
        """Un a capo prima del codice fiscale spezza la riga di testo: si legge il file per intero."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.zip"
            p.write_bytes(F.FILE["cig_csv_2025_02"][1])
            righe = list(lettura.righe(p, "cf_amministrazione_appaltante", {F.CF}))
            self.assertEqual([r["cod_cpv"] for r in righe], ["45331000", "45331110"])

    async def test_confronto_e_importazione(self):
        await self.giro()
        async with self.S() as db:
            r = await popola.confronta(popola.CONTRATTI, db, db, self.ente, {})
            senza = {v["chiave"]: v["differenze"] for v in r["mancanti"]}["B123456789"]
            self.assertNotIn("CPV", senza)  # cifra di controllo ignota: non si inventa
            db.add(CodiceCpv(codice="45331110", controllo="0", livello=5, divisione="45", natura="lavori", descrizione_it="Caldaie"))
            await db.flush()
            r = await popola.confronta(popola.CONTRATTI, db, db, self.ente, {})
            self.assertEqual(r["nuovi"], [])
            mancanti = {v["chiave"]: v["differenze"] for v in r["mancanti"]}["B123456789"]
            self.assertEqual(mancanti["data di stipula"], [None, "2025-03-01"])
            self.assertNotIn("data di fine", {k for k, v in mancanti.items() if v[1] == "0202-12-31"})  # anno impossibile
            diversi = {v["chiave"]: v for v in r["diversi"]}
            self.assertEqual(diversi["B123456789|importo"]["differenze"], {"importo contrattuale €": [38500.0, 39000.0]})
            self.assertIn("IMPIANTI NUOVI SPA", " ".join(diversi["B123456789|importo"]["note"]))
            self.assertNotIn("B123456789|cup", diversi)
            # solo i dati mancanti: l'importo resta quello di AURA
            e = await popola.applica_contratti(db, db, self.ente, "prova", {"aggiorna": ["B123456789"]})
            self.assertEqual(e["aggiornati"], 1)
            await db.commit()
        async with self.S() as db:
            c = await db.scalar(select(Contratto).where(Contratto.cig == "B123456789"))
            self.assertEqual((c.importo, c.data_stipula, c.cpv), (Decimal("38500.00"), date(2025, 3, 1), "45331110-0"))
            self.assertIn("Da ANAC (CIG B123456789", c.note)
            # poi l'importo, scelto a parte
            await popola.applica_contratti(db, db, self.ente, "prova", {"aggiorna": ["B123456789|importo"]})
            self.assertEqual(c.importo, Decimal("39000.00"))
            with self.assertRaises(ValueError):
                await popola.applica_contratti(db, db, self.ente, "prova", {"aggiorna": "tutti"})
            # CIG che AURA non ha: solo con l'anno, filtrati per oggetto, con la riga nella tabella cig
            r = await popola.confronta(popola.CONTRATTI, db, db, self.ente, {"anno": 2026, "testo": "porte"})
            self.assertEqual([v["chiave"] for v in r["nuovi"]], ["B000000002"])
            e = await popola.applica_contratti(db, db, self.ente, "prova", {"anno": 2026, "nuovi": ["B000000002"]})
            self.assertEqual(e["inseriti"], 1)
            await db.commit()
            nuovo = await db.scalar(select(Contratto).where(Contratto.cig == "B000000002"))
            self.assertEqual((nuovo.categoria, nuovo.importo), ("L", Decimal("90000.00")))
            self.assertEqual((await db.scalar(select(Cig).where(Cig.cig == "B000000002"))).contratto_id, nuovo.id)
            # operatori: l'aggiudicatario ANAC del contratto di AURA
            o = await popola.confronta(popola.OPERATORI, db, db, self.ente, {})
            self.assertEqual([v["chiave"] for v in o["nuovi"]], ["09876543210"])

    async def test_piu_aggiudicazioni_o_piu_cig(self):
        a = [{"id_aggiudicazione": "1", "importo_aggiudicazione": "10"}, {"id_aggiudicazione": "2", "importo_aggiudicazione": "20"}]
        r = C.riassunto(None, {"aggiudicazioni": a, "aggiudicatari": [{"codice_fiscale": "09876543210"}]})
        self.assertNotIn("aggiudicato", r)
        self.assertNotIn("aggiudicatari", r)
        self.assertIn("2 aggiudicazioni", r["note"][0])
        await self.giro()
        async with self.S() as db:
            c = await db.scalar(select(Contratto).where(Contratto.cig == "B123456789"))
            db.add(Cig(contratto_id=c.id, cig="B000000002", tipo="integrativo", stato="attivo", valido_dal=date(2025, 1, 1)))
            await db.commit()
            v = {x.cig: x for x in await C.confronta(db, db, self.ente)}["B123456789"]
            self.assertFalse(v.unico)
            self.assertEqual(v.differenze, {})
            self.assertTrue(all(k.startswith("cig.") for k in v.mancanti))

    async def test_in_linea(self):
        risposta = {"codice_risposta": "NOKSN", "stazione_appaltante": {"CF_AMMINISTRAZIONE_APPALTANTE": F.CF},
                    "bando": {"CIG": "B045474B19", "IMPORTO_LOTTO": 2764.0, "OGGETTO_LOTTO": "Calcoli", "CPV": [{"COD_CPV": "99999999"}]},
                    "incaricati": [{"DESCRIZIONE_RUOLO": "RUP", "NOME": "MARIA", "COGNOME": "BIANCHI",
                                    "CODICE_FISCALE": "BNCMRA80A41H294X"}]}  # fmt: skip
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=risposta)))
        r = await in_linea.cerca("b045474b19", http)
        self.assertEqual((r["importo"], r["incaricati"]), (2764.0, [{"ruolo": "RUP", "nome": "MARIA BIANCHI"}]))
        self.assertNotIn("BNCMRA80A41H294X", json.dumps(r))
        self.assertNotIn("cpv", r)
        rifiuta = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>Request Rejected")))
        with self.assertRaises(in_linea.NonRaggiungibile):
            await in_linea.cerca("B045474B19", rifiuta)

    async def test_popola_anno_in_corso(self):
        """Scaricamento di un anno senza copia: il 2026 non ha `cig-2026`, si leggono gli aggiornamenti mensili."""
        contratti, letti = await popola_anac.scarica_anno(F.client(), 2026, F.CF)
        self.assertEqual(sorted(contratti), ["B000000002"])
        self.assertTrue(any("20261101-cig_csv" in u for u in letti))


if __name__ == "__main__":
    unittest.main()
