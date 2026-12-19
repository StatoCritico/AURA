"""SISEPS (common/siseps): lettura delle risposte di ReportER (celle, discipline, tabelle gerarchiche, anagrafe
Ospedali), azienda dell'ente, giro notturno su ReportER finto con le risposte vere registrate (filtro
sull'azienda, strutture e distretti, controllo leggero, variazione, scaricamento settimanale, rete giù) e
proposte di abbinamento alle sedi.
    python -m unittest common.tests.test_siseps
"""

from __future__ import annotations

import copy
import json
import unittest
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.models import Base, Ente
from common.siseps import abbinamento as AB
from common.siseps import aggiorna as A
from common.siseps import modelli as M
from common.siseps import reporter as R
from common.tests.siseps_finti import ADESSO, ReporterFinto, client_finto, impostazioni_prova, registrazione


def _risposte(dati, **filtro):
    """Risposte registrate i cui corpi contengono i valori indicati."""
    for k, v in dati.items():
        corpo = k.split(" ", 2)[2]
        if corpo and all(json.dumps(x, ensure_ascii=False)[1:-1] in corpo for x in filtro.values()):
            yield k, v


class Lettura(unittest.TestCase):
    def test_valori(self):
        self.assertEqual([R.numero(x) for x in ("1.012", ".", "", None, "16.145", 7, "12,5")], [1012, 0, 0, 0, 16145, 7, 12])
        self.assertEqual(R.disciplina("008 - CARDIOLOGIA                   "), ("008", "CARDIOLOGIA"))
        self.assertEqual(R.disciplina("26 - MEDICINA GENERALE"), ("026", "MEDICINA GENERALE"))
        self.assertEqual(R.disciplina("TOTALE"), ("", "TOTALE"))
        self.assertEqual(R.anno_da_etichetta("2026", "30/11/2026"), 2026)
        self.assertEqual(R.anno_da_etichetta("2026", "2026 (provvisorio)"), 2026)
        self.assertTrue(R.pubblica("OSPEDALE CATTOLICA"))
        self.assertFalse(R.pubblica("OSP. PRIVATO VILLA MARIA - RN"))
        self.assertFalse(R.pubblica("I.R.S.T. SRL IRCCS", "Casa di cura (privato accreditato)"))
        self.assertTrue(R.pubblica("I.R.S.T. SRL IRCCS", "Istituto di ricovero e cura a carattere scientifico (pubblico)"))

    def test_tabella_gerarchica_vera(self):
        dati = registrazione()
        k, v = next(_risposte(dati, righe=R.RIGHE_PL_DETTAGLIO))
        colonne, righe = R.tabella(v["json"]["content"])
        self.assertEqual(colonne, ["DAY-HOSPITAL", "ORDINARIO", "DAY-SURGERY", "TOTALE"])
        percorsi = [p for p, _c in righe]
        self.assertTrue(all(len(p) == 3 for p in percorsi))
        self.assertIn(["PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA", "OSPEDALE CATTOLICA", "009 - CHIRURGIA GENERALE"], percorsi)
        self.assertTrue(any(p[0] == "PRESIDIO UNICO PIACENZA" for p in percorsi))  # la regione intera (ridotta)
        incoerente = copy.deepcopy(v["json"]["content"])
        incoerente["content"]["content"][0]["data"].pop()
        with self.assertRaises(R.ErroreReporter):
            R.tabella(incoerente)

    def test_anagrafe_ospedali(self):
        dati = registrazione()
        filtri = next(v for k, v in dati.items() if "ViewerWizard" in k)["json"]["content"]
        aziende = R.aziende_e_distretti(filtri)
        self.assertEqual(aziende["ROMAGNA"]["codice"], "080114")
        self.assertEqual(aziende["ROMAGNA"]["distretti"]["041"], "DISTR. RICCIONE")
        voce = next(o for k, v in dati.items() if "ViewerResult" in k for o in v["json"]["content"]
                    if o["title"] == "OSPEDALE CATTOLICA")  # fmt: skip
        o = R.ospedale(voce)
        self.assertEqual((o["indirizzo"], o["cap"], o["comune"], o["provincia"], o["pubblica"]),
                         ("VIA BEETHOVEN L.V. 1", "47841", "CATTOLICA", "RN", True))  # fmt: skip


class Giro(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            ente = Ente(codice="ausl", nome="Azienda USL della Romagna", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            db.add(M.SisepsImpostazioni(ente_id=ente.id, attivo=True, anni=1, stato={}))
            await db.commit()
            self.ente_id = ente.id
        self.trasporto = ReporterFinto()
        self.client, _ = client_finto(self.trasporto)

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def giro(self, quando):
        return await A.giro(self.sessioni, impostazioni_prova(), client=self.client, adesso=lambda: quando)

    async def conta(self, modello, *condizioni):
        async with self.sessioni() as db:
            return await db.scalar(select(func.count()).select_from(modello).where(*condizioni))

    async def versioni(self):
        async with self.sessioni() as db:
            return [(v.fonte, v.esito, v.motivo) for v in (await db.scalars(select(M.SisepsVersione).order_by(M.SisepsVersione.id))).all()]

    async def test_primo_giro_e_controlli(self):
        esito = await self.giro(ADESSO)
        self.assertEqual((esito.enti, esito.scaricate, esito.errori), (1, 3, 0), esito.dettagli)
        self.assertEqual(await self.versioni(), [("posti_letto", "SCARICATO", "primo"), ("degenze", "SCARICATO", "primo"),
                                                 ("ospedali", "SCARICATO", "primo")])  # fmt: skip
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, self.ente_id)
            self.assertEqual((imp.azienda, imp.azienda_codice, imp.esito), ("ROMAGNA", "080114", "SCARICATO"))
            self.assertTrue(imp.stato["posti_letto"]["data_aggiornamento"])
            # filtro sull'azienda: niente Piacenza
            presidi = set((await db.scalars(select(M.SisepsPostiLetto.presidio).distinct())).all())
            self.assertIn("PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA", presidi)
            self.assertNotIn("PRESIDIO UNICO PIACENZA", presidi)
            anni = sorted(set((await db.scalars(select(M.SisepsPostiLetto.anno))).all()))
            self.assertEqual(len(anni), 1)
            catt = await db.scalar(select(M.SisepsStruttura).where(M.SisepsStruttura.nome == "OSPEDALE CATTOLICA"))
            self.assertEqual((catt.livello, catt.presidio, catt.comune, catt.distretto, catt.pubblica),
                             ("stabilimento", "PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA", "CATTOLICA", "DISTR. RICCIONE", True))  # fmt: skip
            # le SDO danno gli stessi stabilimenti
            dg = (await db.scalars(select(M.SisepsDegenza).where(M.SisepsDegenza.stabilimento == "OSPEDALE CATTOLICA"))).all()
            self.assertTrue(dg and all(d.presidio == "PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA" for d in dg))
            self.assertGreater(sum(d.giornate_ordinario for d in dg), 0)
            self.assertGreater(sum(d.dimessi_ordinario for d in dg), 0)
            # totale dei posti letto per riga = somma dei regimi
            for r in (await db.scalars(select(M.SisepsPostiLetto))).all():
                self.assertEqual(r.totale, r.day_hospital + r.ordinario + r.day_surgery)
        # lo stesso giorno non si ripete
        self.trasporto.richieste.clear()
        self.assertEqual((await self.giro(ADESSO + timedelta(hours=1))).enti, 0)
        self.assertEqual(self.trasporto.richieste, [])
        # la notte dopo: solo il controllo leggero, nessuno scaricamento
        esito = await self.giro(ADESSO + timedelta(days=1))
        self.assertEqual((esito.scaricate, esito.errori), (0, 0), esito.dettagli)
        self.assertLess(len(self.trasporto.richieste), 20)
        self.assertEqual([v[1] for v in (await self.versioni())[3:]], ["INVARIATO"] * 3)

    async def test_variazione_settimana_e_rete_giu(self):
        await self.giro(ADESSO)
        # ReportER pubblica dati nuovi: cambia la data di aggiornamento del report dei posti letto per azienda
        for k, v in self.trasporto.dati.items():
            corpo = k.split(" ", 2)[2]
            if '"flowId": 13' in corpo and '"rowDrillStatus": null' in corpo and R.RIGHE_PL_DETTAGLIO not in corpo:
                v["json"]["content"]["metadata"]["lastUpdateDate"] = "18/12/2026"
        esito = await self.giro(ADESSO + timedelta(days=1))
        self.assertEqual(esito.scaricate, 2, esito.dettagli)
        # con i posti letto si rilegge anche l'anagrafe Ospedali (dettagli di eventuali stabilimenti nuovi)
        self.assertEqual((await self.versioni())[3:], [("posti_letto", "SCARICATO", "variato"),
                                                      ("degenze", "INVARIATO", None), ("ospedali", "SCARICATO", "strutture")])  # fmt: skip
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, self.ente_id)
            self.assertEqual(imp.stato["posti_letto"]["data_aggiornamento"], "18/12/2026")
            self.assertIsNotNone(imp.ultima_variazione)
        # dopo 7 giorni dall'ultimo scaricamento: tutto di nuovo (settimanale)
        esito = await self.giro(ADESSO + timedelta(days=8))
        self.assertEqual(esito.scaricate, 3, esito.dettagli)
        self.assertEqual({v[2] for v in (await self.versioni())[6:]}, {"settimanale"})
        righe = await self.conta(M.SisepsPostiLetto)
        # rete giù: errori registrati, dati di prima intatti, il giro non si rompe
        self.trasporto.guasto = True
        esito = await self.giro(ADESSO + timedelta(days=9))
        self.assertEqual((esito.scaricate, esito.errori), (0, 1))  # l'azienda non si riconosce: un errore solo
        self.assertEqual(await self.conta(M.SisepsPostiLetto), righe)
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, self.ente_id)
            self.assertEqual(imp.esito, "ERRORE")
            self.assertIn("non raggiungibile", imp.messaggio)
            self.assertIsNone(imp.in_corso_dal)

    async def test_aggiorna_ora_e_spento(self):
        await self.giro(ADESSO)
        async with self.sessioni() as db:
            (await M.impostazioni(db, self.ente_id)).richiesto_il = ADESSO
            await db.commit()
        esito = await self.giro(ADESSO + timedelta(hours=2))  # stesso giorno: parte lo stesso
        self.assertEqual(esito.scaricate, 3)
        self.assertEqual({v[2] for v in (await self.versioni())[3:]}, {"richiesto"})
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, self.ente_id)
            self.assertIsNone(imp.richiesto_il)
            imp.attivo = False
            await db.commit()
        self.assertEqual((await self.giro(ADESSO + timedelta(days=3))).enti, 0)
        # SISEPS_GIORNI=0: spento
        self.assertEqual((await A.giro(self.sessioni, impostazioni_prova(siseps_giorni=0), client=self.client)).enti, 0)

    async def test_azienda(self):
        async with self.sessioni() as db:
            ente = await db.get(Ente, self.ente_id)
            imp = await M.impostazioni(db, self.ente_id)
        self.assertEqual(await A.risolvi_azienda(self.client, ente, imp), ("ROMAGNA", "080114"))
        self.assertEqual(await A.risolvi_azienda(self.client, ente, imp, "080114"), ("ROMAGNA", "080114"))
        self.assertEqual(await A.risolvi_azienda(self.client, ente, imp, "romagna"), ("ROMAGNA", "080114"))
        self.assertEqual(await A.risolvi_azienda(self.client, ente, imp, "AOSPU Parma"), ("AOSPU PARMA", None))
        ente.nome, ente.codice = "Comune di Atlantide", "atlantide"
        with self.assertRaises(R.ErroreReporter):
            await A.risolvi_azienda(self.client, ente, imp)

    def test_dovuto(self):
        imp = M.SisepsImpostazioni(attivo=True, ultima_verifica=ADESSO - timedelta(days=1))
        self.assertFalse(A.dovuto(imp, ADESSO.replace(hour=1), 2))
        self.assertTrue(A.dovuto(imp, ADESSO, 2))
        imp.ultima_verifica = ADESSO
        self.assertFalse(A.dovuto(imp, ADESSO + timedelta(hours=1), 2))
        imp.richiesto_il = ADESSO
        self.assertTrue(A.dovuto(imp, ADESSO.replace(hour=0), 2))
        imp.attivo = False
        self.assertFalse(A.dovuto(imp, ADESSO, 2))
        self.assertTrue(A.dovuto(None, ADESSO, 2))


class Abbinamento(unittest.IsolatedAsyncioTestCase):
    SEDI = [
        AB.Sede(1, "5CAT", "Ospedale Cervesi", comune="Cattolica", indirizzo="Via Beethoven 1", categoria="ospedale"),
        AB.Sede(2, "5CDS", "Casa della salute Cattolica", comune="Cattolica", indirizzo="Via Carducci 5"),
        AB.Sede(3, "5RIC", "Ospedale Ceccarini", comune="Riccione", indirizzo="Viale Frosinone", categoria="ospedale"),
        AB.Sede(4, "5VEC", "Vecchio ospedale di Cattolica", comune="Cattolica", dismessa=True),
    ]

    def test_proposte(self):
        st = M.SisepsStruttura(nome="OSPEDALE CATTOLICA", comune="CATTOLICA", indirizzo="VIA BEETHOVEN L.V. 1")
        proposte = AB.proposte(st, self.SEDI)
        self.assertEqual(proposte[0][0].codice, "5CAT")
        self.assertIn("stessa via", proposte[0][2])
        self.assertNotIn("5RIC", [p[0].codice for p in proposte])  # altro comune
        self.assertNotIn("5VEC", [p[0].codice for p in proposte])  # dismessa
        self.assertEqual(AB.punteggio(st, self.SEDI[2]), (0.0, "comune diverso"))

    async def test_proponi_e_rivista(self):
        motore = create_async_engine("sqlite+aiosqlite://")
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        sessioni = async_sessionmaker(motore, expire_on_commit=False)
        async with sessioni() as db:
            ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            for nome, comune, via, pubblica in (("OSPEDALE CATTOLICA", "CATTOLICA", "VIA BEETHOVEN L.V. 1", True),
                                                ("OSPEDALE RICCIONE", "RICCIONE", "VIALE FROSINONE", True),
                                                ("OSP. PRIVATO VILLA MARIA - RN", "RIMINI", "VIALE MATTEOTTI 24", False)):  # fmt: skip
                db.add(M.SisepsStruttura(ente_id=ente.id, livello=M.STABILIMENTO, nome=nome, comune=comune,
                                         indirizzo=via, pubblica=pubblica))  # fmt: skip
            await db.flush()
            # 5CAT e 5RIC; non la casa della salute (stesso comune, ma non ospedale né stessa via), non il privato
            self.assertEqual(await AB.proponi(db, ente.id, self.SEDI), 2)
            await db.commit()
            self.assertEqual(await AB.proponi(db, ente.id, self.SEDI), 0)  # già abbinati
            ric = await db.scalar(select(M.SisepsStruttura).where(M.SisepsStruttura.nome == "OSPEDALE RICCIONE"))
            for a in (await db.scalars(select(M.SisepsAbbinamento).where(M.SisepsAbbinamento.struttura_id == ric.id))).all():
                await db.delete(a)
            ric.rivista = True
            await db.flush()
            self.assertEqual(await AB.proponi(db, ente.id, self.SEDI), 0)  # rivista dall'utente: niente proposte
        await motore.dispose()


if __name__ == "__main__":
    unittest.main()
