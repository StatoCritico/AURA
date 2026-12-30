"""Controlli automatici del BIM nel worker (worker/src/bim_automazioni.py, common/bim/automazioni.py) con il servizio finto: tutti i
passi a ogni versione nuova, una volta sola anche dopo riconversioni e riavvii, errori che non toccano la conversione, problemi
nuovi, segnalazioni per gruppo, avvisi a chi segue. Le matrici del lavoro «coordinamento» sono un sostituto.
    cd worker/tests && python test_bim_automazioni_worker.py
"""

from __future__ import annotations

import asyncio
import gzip
import json
import types
import unittest
import uuid
from datetime import datetime, timedelta
from unittest import mock

from test_bim_worker import SETTINGS, BimWorker

import bim as W
import bim_automazioni as BA
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError

from common.bim import automazioni as AU
from common.bim import codici as C
from common.bim import ids as I
from common.bim import modelli as M
from common.bim import modelli_automazioni as MA
from common.bim import ontologia as O
from common.bim.modelli_codici import BimCodici
from common.models import User
from common.tests.bim_finti import INDICE
from common.tests.bim_finto import MURO, PORTA, SOLAIO
from common.tests.bim_ids_finto import IDS, ServizioConIds


class Automazioni(BimWorker):
    """Eredita la preparazione; le prove di test_bim_worker non si ripetono (load_tests)."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.servizio = ServizioConIds()
        self.w = W.LavoriBim(self.S, SETTINGS, self.servizio.cliente())
        BA._prossimo_recupero, BA._fermo_fino = datetime.max, datetime.min
        async with self.S() as db:
            await db.execute(update(M.BimModello).values(sede_id=7))
            self.ids = str(uuid.uuid4())
            db.add(MA.BimIds(id=self.ids, ente_id=self.ente, titolo="Fuoco"))
            await db.flush()
            db.add(I.versione_nuova(self.ids, 1, "fuoco.ids", IDS, "io"))
            await db.commit()
        # il lavoro «coordinamento» finto: una matrice, una verifica per chiamata
        self.chiamate: list[dict] = []
        self.verifica_prima: str | None = None

        async def avvia_matrice(db, *, ente_id, matrice_id, versioni=None, cambiate_da=None, origine="utente", creato_da=None):
            self.chiamate.append({"matrice": matrice_id, "versioni": versioni, "cambiate_da": cambiate_da, "origine": origine})
            v = M.BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo="clash", titolo="Matrice: a / b", versioni=versioni, stato="in_coda", creato_da=creato_da,
                              sede_id=7, parametri={"tipo": "rigido", **({"riprende": self.verifica_prima} if self.verifica_prima else {})})  # fmt: skip
            db.add(v)
            await db.flush()
            self.verifica_prima = v.id
            return [v.id]

        async def titoli(db, ente_id, passi, vero=AU.titoli):
            fuori = await vero(db, ente_id, passi)
            fuori["matrici"] = {"mat-1": "Impianti e strutture"}
            return fuori

        for p in (mock.patch.object(AU, "coordinamento", types.SimpleNamespace(avvia_matrice=avvia_matrice)), mock.patch.object(AU, "raggruppa", None),
                  mock.patch.object(AU, "titoli", titoli)):  # fmt: skip
            p.start()
            self.addCleanup(p.stop)
        self.avvisi: list[dict] = []

        async def accoda(db, **k):
            self.avvisi.append(k)
            return len(k["destinatari"])

        p = mock.patch.object(AU.avvisi, "accoda", accoda)
        p.start()
        self.addCleanup(p.stop)

    async def _automazione(self, passi, **k) -> str:
        async with self.S() as db:
            a = MA.BimAutomazione(ente_id=self.ente, titolo="Controlli", passi=passi, **{"attiva_dal": M.adesso() - timedelta(minutes=5), **k})
            db.add(a)
            await db.commit()
            return a.id

    async def _finisci(self, giri=8):
        for _ in range(giri):
            await self._giro()
        async with self.S() as db:  # le date hanno i secondi: fra una versione e l'altra delle prove ne passano meno di uno
            for classe in (M.BimVerifica, MA.BimAutomazioneEsecuzione):
                for r in (await db.scalars(select(classe))).all():
                    r.creato_il -= timedelta(hours=1)
                    r.finita_il = r.finita_il and r.finita_il - timedelta(hours=1)
            await db.commit()

    async def _esecuzioni(self, aut=None):
        async with self.S() as db:
            q = select(MA.BimAutomazioneEsecuzione).order_by(MA.BimAutomazioneEsecuzione.creato_il, MA.BimAutomazioneEsecuzione.id)
            return list((await db.scalars(q.where(MA.BimAutomazioneEsecuzione.automazione_id == aut) if aut else q)).all())

    async def _ontologia(self):
        async with self.S() as db:
            await O.salva(db, self.ente, O.da_json({"formato": O.FORMATO, "versione": 1, "classi": [
                {"codice": "MUR", "nome": "Muri", "classe_ifc": "IfcWall", "proprieta": [{"pset": "Ente", "nome": "Codice", "obbligatoria": True}]}]}))  # fmt: skip
            await db.commit()

    async def test_tutti_i_passi(self):
        await self._ontologia()
        a = await self._automazione({"confronto": True, "matrici": ["mat-1"], "solo_cambiati": True, "ids": [self.ids, "ontologia"], "ontologia": True}, sede_id=7)
        uno = await self._versione(1)
        await self._finisci()
        e = (await self._esecuzioni(a))[0]
        self.assertEqual((e.stato, e.versione_id, e.origine), ("finita", uno, "versione"))
        self.assertEqual([(p["tipo"], p["stato"]) for p in e.passi], [("confronto", "saltato"), ("matrice", "fatto"), ("ids", "fatto"), ("ids", "fatto"), ("ontologia", "fatto")])
        self.assertIn("prima versione", e.passi[0]["esito"])
        self.assertIsNone(self.chiamate[0]["cambiate_da"])
        # un'interferenza, un muro per ciascuno dei due IDS, una proprietà dell'ontologia: la prima volta sono nuovi tutti
        self.assertEqual((e.problemi, e.nuovi), (4, 4), [p["esito"] for p in e.passi])

        due = await self._versione(2)
        await self._finisci()
        e = (await self._esecuzioni(a))[1]
        self.assertEqual((e.stato, e.versione_id, [p["stato"] for p in e.passi]), ("finita", due, ["fatto"] * 5), [p["esito"] for p in e.passi])
        self.assertEqual(self.chiamate[1], {"matrice": "mat-1", "versioni": [due], "cambiate_da": {due: uno}, "origine": "automazione"})
        self.assertEqual(e.passi[0]["esito"], "1 aggiunti, 1 tolti, 1 modificati")
        self.assertEqual((e.problemi, e.nuovi), (4, 0), [p["esito"] for p in e.passi])  # gli stessi di prima
        async with self.S() as db:
            v = await db.get(M.BimVerifica, e.passi[2]["verifiche"][0])
            self.assertEqual((v.tipo, v.stato, v.versioni, v.riepilogo["ids"]["versione"], v.riepilogo["file"]), ("ids", "pronto", [due], 1, "fuoco.ids"))
            self.assertEqual((v.riepilogo["nuovi"], v.riepilogo["confermati"], v.creato_da), (0, 1, "automazione «Controlli»"))
        self.assertEqual(self.servizio.ids_ricevuti[-1][1]["versioni"], [due])
        self.assertEqual(len(await self._esecuzioni()), 2)

    async def test_idempotente(self):
        await self._automazione({"ids": [self.ids]})
        id_ = await self._versione()
        await self._finisci(3)
        async with self.S() as db:  # riconversione
            await db.execute(update(M.BimVersione).values(stato="in_coda"))
            await db.commit()
        await self._finisci(3)
        await BA.dopo_conversione(self.S, id_)
        await asyncio.gather(*(BA.dopo_conversione(self.S, id_) for _ in range(3)))
        # riavvio: il recupero guarda le versioni convertite di recente e non trova niente di nuovo
        BA._prossimo_recupero = datetime.min
        await BA.giro(self.S)
        self.assertEqual(len(await self._esecuzioni()), 1)
        async with self.S() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(M.BimVerifica)), 1)

    async def test_recupero_dopo_un_arresto(self):
        await self._automazione({"ids": [self.ids]})
        with mock.patch.object(BA, "dopo_conversione", mock.AsyncMock()):  # il worker si ferma fra la conversione e il gancio
            await self._versione()
            await self._giro()
        self.assertEqual(await self._esecuzioni(), [])
        BA._prossimo_recupero = datetime.min
        await self._finisci(4)
        self.assertEqual([e.stato for e in await self._esecuzioni()], ["finita"])

    async def test_quali_versioni(self):
        spenta = await self._automazione({"ids": [self.ids]}, attiva=False)
        altra_sede = await self._automazione({"ids": [self.ids]}, sede_id=8)
        dopo = await self._automazione({"ids": [self.ids]}, attiva_dal=M.adesso() + timedelta(hours=1))
        del_modello = await self._automazione({"ids": [self.ids]}, modello_id=self.modello, sede_id=99)
        eliminata = await self._automazione({"ids": [self.ids]}, eliminato_il=M.adesso())
        await self._versione()
        await self._finisci(3)
        self.assertEqual({e.automazione_id for e in await self._esecuzioni()}, {del_modello}, (spenta, altra_sede, dopo, eliminata))

    async def test_un_errore_non_tocca_la_conversione(self):
        a = await self._automazione({"confronto": True, "ids": [self.ids]})
        with mock.patch.object(AU, "per_versione", side_effect=RuntimeError("x")), self.assertLogs("worker.bim_automazioni", "ERROR"):
            uno = await self._versione(1)
            await self._giro()
        self.assertEqual((await self._leggi(uno)).stato, "pronto")
        # un passo che si rompe non ferma gli altri; un avvio che si rompe chiude l'esecuzione con un errore
        with mock.patch.object(AU.I, "avvia", side_effect=RuntimeError("x")), self.assertLogs("common.bim.automazioni", "ERROR"):
            await self._versione(2)
            await self._finisci(4)
        e = (await self._esecuzioni(a))[0]
        self.assertEqual((e.stato, [p["stato"] for p in e.passi]), ("errore", ["fatto", "errore"]))
        with mock.patch.object(AU, "avvia", side_effect=RuntimeError("x")), self.assertLogs("worker.bim_automazioni", "ERROR"):
            tre = await self._versione(3)
            await self._finisci(3)
        self.assertEqual((await self._leggi(tre)).stato, "pronto")
        self.assertEqual({e.versione_id: e.stato for e in await self._esecuzioni(a)}[tre], "errore")

    async def test_giro_che_si_rompe_aspetta(self):
        with mock.patch.object(AU, "da_seguire", side_effect=RuntimeError("tabella mancante")) as m, self.assertLogs("worker.bim_automazioni", "ERROR"):
            await BA.giro(self.S)
            await BA.giro(self.S)
            self.assertEqual(m.call_count, 1)

    async def test_problemi_nuovi_e_specifiche_senza_elemento(self):
        a = await self._automazione({"ids": [self.ids]})
        self.servizio.scala = False
        await self._versione(1)
        await self._finisci(3)
        self.servizio.falliti = [PORTA, SOLAIO]  # il muro è a posto, due elementi nuovi; la scala manca ancora
        await self._versione(2)
        await self._finisci(3)
        self.servizio.falliti, self.servizio.scala = [PORTA], True
        await self._versione(3)
        await self._finisci(3)
        self.assertEqual([(e.problemi, e.nuovi) for e in await self._esecuzioni(a)], [(2, 2), (3, 2), (1, 0)])
        # un'altra versione dell'IDS: le specifiche possono avere un altro posto, il confronto con prima non si fa
        async with self.S() as db:
            db.add(I.versione_nuova(self.ids, 2, "fuoco2.ids", IDS.replace(b"Muri REI", b"Pareti REI"), "io"))
            await db.commit()
        await self._versione(4)
        await self._finisci(3)
        self.assertEqual((await self._esecuzioni(a))[3].nuovi, 1)

    async def test_ids_tolto_e_verifica_non_riuscita(self):
        a = await self._automazione({"ids": [self.ids, "ontologia"], "matrici": ["mat-1", "mat-9"], "ontologia": True})
        async with self.S() as db:
            await db.execute(update(MA.BimIds).values(eliminato_il=M.adesso()))
            await db.commit()
        await self._versione()
        await self._finisci()
        e = (await self._esecuzioni(a))[0]
        esiti = [(p["tipo"], p["stato"], p["esito"]) for p in e.passi]
        self.assertEqual(e.stato, "errore")
        self.assertEqual([x[:2] for x in esiti], [("matrice", "fatto"), ("matrice", "saltato"), ("ids", "saltato"), ("ids", "errore"), ("ontologia", "errore")])
        self.assertIn("eliminata", esiti[1][2])
        self.assertIn("tolto dall'archivio", esiti[2][2])
        self.assertIn("vuota", esiti[4][2])

    async def test_servizio_senza_ids(self):
        a = await self._automazione({"ids": [self.ids]})
        await self._versione()
        await self._giro()
        self.servizio.guasti = [(404, "Indirizzo sconosciuto")]
        await self._finisci(3)
        e = (await self._esecuzioni(a))[0]
        self.assertEqual(e.stato, "errore")
        self.assertIn("aggiornarlo", e.passi[0]["esito"])

    async def test_aspetta_senza_transazioni_e_si_riprende(self):
        a = await self._automazione({"ids": [self.ids]})
        id_ = await self._versione()
        self.servizio.in_corso = 0
        await self._giro()
        self.servizio.guasti = [(503, "riavvio")]
        await self._giro()  # la verifica torna in coda
        e = (await self._esecuzioni(a))[0]
        self.assertEqual(e.stato, "in_corso")
        async with self.S() as db:
            await db.execute(update(M.BimVerifica).values(prossimo_il=None))
            await db.commit()
        nuovo = W.LavoriBim(self.S, SETTINGS, self.servizio.cliente())  # un altro worker
        for _ in range(3):
            await self._giro(nuovo)
        e = (await self._esecuzioni(a))[0]
        self.assertEqual((e.stato, e.versione_id), ("finita", id_))
        await nuovo.ferma()

    async def test_segnalazioni_per_gruppo(self):
        a = await self._automazione({"matrici": ["mat-1"]}, segnalazioni=True)
        base = self.servizio.clash["esiti"][0]
        self.servizio.clash["esiti"] = [{**base, "chiave": f"c{i}", "b": {**base["b"], "guid": g}} for i, g in enumerate((PORTA, SOLAIO))]
        self.servizio.clash["esiti"].append({**base, "chiave": "c9", "a": {**base["a"], "guid": SOLAIO, "nome": "Solaio"}})
        self.servizio.clash["riepilogo"]["trovati"] = 3
        await self._versione(1)
        await self._finisci(3)
        e = (await self._esecuzioni(a))[0]
        self.assertEqual([(s["numero"], s["interferenze"]) for s in e.segnalazioni], [(1, 2), (2, 1)])
        async with self.S() as db:
            s = (await db.scalars(select(M.BimSegnalazione).order_by(M.BimSegnalazione.numero))).all()
            self.assertEqual([(x.titolo[:16], x.origine, x.sede_id, x.creato_da) for x in s][0], ("2 interferenze: ", "clash", 7, "automazione «Controlli»"))
            stati = (await db.scalars(select(M.BimEsitoStato))).all()
            self.assertEqual({x.chiave: x.segnalazione_id for x in stati}, {"c0": s[0].id, "c1": s[0].id, "c9": s[1].id})
        # la versione dopo ha le stesse interferenze più una: una segnalazione sola
        self.servizio.clash["esiti"].append({**base, "chiave": "nuova"})
        self.servizio.clash["riepilogo"]["trovati"] = 4
        await self._versione(2)
        await self._finisci(3)
        e = (await self._esecuzioni(a))[1]
        self.assertEqual(([s["numero"] for s in e.segnalazioni], e.problemi, e.nuovi), ([3], 4, 1))

    async def test_una_che_si_guasta_non_ferma_le_altre(self):
        a = [await self._automazione({"confronto": True, "ontologia": True}) for _ in range(2)]
        await self._versione()
        vera, viste = AU.chiudi, []

        async def guasta(db, id_):
            viste.append(id_)
            if id_ == viste[0]:
                raise ValueError("dati strani")
            return await vera(db, id_)

        with mock.patch.object(AU, "chiudi", guasta):
            await self._finisci(3)
        self.assertEqual(sorted([(await self._esecuzioni(x))[0].errore is None for x in a]), [False, True])
        # il database occupato non è un errore dell'automazione: resta in coda e parte al giro dopo
        async with self.S() as db:
            await db.execute(update(MA.BimAutomazioneEsecuzione).values(stato="in_coda", passi=None, errore=None))
            await db.commit()
        with mock.patch.object(AU, "avvia", side_effect=OperationalError("x", {}, Exception("Lock wait timeout"))):
            await self._giro()
        self.assertEqual({(await self._esecuzioni(x))[0].stato for x in a}, {"in_coda"})
        await self._finisci(3)
        self.assertFalse({(await self._esecuzioni(x))[0].stato for x in a} & {"in_coda", "in_corso"})

    async def test_senza_consenso_niente_segnalazioni(self):
        a = await self._automazione({"matrici": ["mat-1"]})
        await self._versione()
        await self._finisci(3)
        self.assertIsNone((await self._esecuzioni(a))[0].segnalazioni)
        async with self.S() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(M.BimSegnalazione)), 0)

    async def test_avvisi(self):
        a = await self._automazione({"ids": [self.ids]})
        async with self.S() as db:
            chi = [User(ente_id=self.ente, username=u, ruoli=[]) for u in ("sempre", "problemi")]
            db.add_all(chi)
            await db.flush()
            sempre, problemi = (u.id for u in chi)
            db.add_all([MA.BimAutomazioneSeguace(automazione_id=a, user_id=u, quando=q) for u, q in ((sempre, "tutte"), (problemi, "problemi"))])
            await db.commit()
        for n in (1, 2):
            await self._versione(n)
            await self._finisci(3)
        self.assertEqual([set(x["destinatari"]) for x in self.avvisi], [{sempre, problemi}, {sempre}])
        self.assertEqual([x["titolo"] for x in self.avvisi], ["M (v1): 1 problema nuovo", "M (v2): nessun problema nuovo"])
        self.assertIn("- IDS: Fuoco: 1 specifica superata, 1 non superate, 1 elemento da correggere", self.avvisi[0]["testo"])
        self.assertEqual((self.avvisi[0]["scheda"], self.avvisi[0]["tipo"]), ("Verifica progetto", "automazione"))
        # un avviso che non parte non riapre l'esecuzione
        with mock.patch.object(AU.avvisi, "accoda", side_effect=RuntimeError("x")), self.assertLogs("common.bim.automazioni", "ERROR"):
            await self._versione(3)
            await self._finisci(3)
        self.assertEqual((await self._esecuzioni(a))[2].stato, "finita")

    async def test_codici_di_locali_e_asset(self):
        a = await self._automazione({"codici": True})
        await self._versione(1)
        await self._finisci(3)
        p = (await self._esecuzioni(a))[0].passi[0]
        self.assertEqual((p["tipo"], p["stato"], p["verifiche"]), ("codici", "saltato", []))
        self.assertIn("non sono ancora configurati", p["esito"])
        config = C.norma({"formati": [{"nome": "Porta", "segmenti": [{"nome": "Sigla", "regola": "lettere", "minimo": 1, "massimo": 1},
                                                                     {"nome": "Numero", "significato": "numero", "regola": "cifre", "minimo": 3, "massimo": 3}]}],
                          "regole": [{"tipo": "asset", "classi": ["IfcDoor"], "campo": "codice", "formati": ["Porta"]}]})  # fmt: skip
        async with self.S() as db:
            db.add(BimCodici(ente_id=self.ente, dati=config))
            await db.commit()
        for n in (2, 3):  # la porta ha il codice «P1»: sbagliato, ma alla seconda volta non è un problema nuovo
            await self._versione(n)
            await self._finisci(3)
        due, tre = (await self._esecuzioni(a))[1:]
        self.assertEqual([(e.stato, e.problemi, e.nuovi) for e in (due, tre)], [("finita", 1, 1), ("finita", 1, 0)], due.passi)
        self.assertIn("1 elemento da correggere su 1 da codificare, formato errato: 1", due.passi[0]["esito"])
        self.assertIn("codice della sede non disponibile", due.passi[0]["esito"])  # qui le tabelle dei dati non ci sono
        async with self.S() as db:
            v = await db.get(M.BimVerifica, tre.passi[0]["verifiche"][0])
            self.assertEqual((v.tipo, v.sede_id, v.riepilogo["controllo"], v.parametri["riprende"]), ("dati", 7, "codici", due.passi[0]["verifiche"][0]))
            await db.execute(update(M.BimModello).values(sede_id=None))
            await db.commit()
        await self._versione(4)
        await self._finisci(3)
        self.assertIn("non ha una sede", (await self._esecuzioni(a))[3].passi[0]["esito"])

    async def test_controllo_dell_ontologia_in_coda(self):
        """Lo stesso esito del controllo chiesto dall'interfaccia, con chiavi che non dipendono dal valore sbagliato."""
        o = O.da_json({"formato": O.FORMATO, "versione": 1, "classi": [{"codice": "P", "nome": "P", "classe_ifc": "IfcPump", "proprieta": [
            {"pset": "Ente_Asset", "nome": "Codice", "obbligatoria": True, "valori": {"modello": "PMP-[0-9]{3}"}}]}]})  # fmt: skip
        async with self.S() as db:
            await O.salva(db, self.ente, o)
            await db.commit()
        with mock.patch("common.tests.bim_finto.indice", lambda: INDICE), mock.patch("bim_finto.indice", lambda: INDICE, create=True):
            id_ = await self._versione()
            await self._giro()
        async with self.S() as db:
            v = M.BimVerifica(ente_id=self.ente, tipo="dati", titolo="x", versioni=[id_], parametri={"controllo": "ontologia"})
            db.add(v)
            await db.commit()
        await self._giro()
        v = await self._leggi(v.id, M.BimVerifica)
        cartella = self.radice / "BIM" / f"_senza_sede/{self.modello}/v01/indice.json.gz"
        atteso = O.controlla(json.loads(gzip.decompress(cartella.read_bytes())), o)
        self.assertEqual((v.stato, v.riepilogo), ("pronto", atteso["riepilogo"]))
        self.assertTrue(atteso["mancanze"])
        m = atteso["mancanze"][0]
        self.assertEqual(BA._chiave(m), BA._chiave({**m, "id": 999, "valore": "altro"}))


def load_tests(loader, _tests, _pattern):
    return unittest.TestSuite(Automazioni(n) for n in vars(Automazioni) if n.startswith("test_"))


assert MURO
if __name__ == "__main__":
    unittest.main()
