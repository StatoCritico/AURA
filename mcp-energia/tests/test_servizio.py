"""mcp-energia: protocollo, chiave, ente e strumenti di sola lettura su SQLite, con dati inventati. Nessuna rete.
    cd mcp-energia/tests && python test_servizio.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "mcp-energia" / "src")]

import httpx  # noqa: E402
from sqlalchemy import event, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import servizio as SV  # noqa: E402
from common.energia import fonti as FO  # noqa: E402
from common.energia import registro  # noqa: E402
from common.energia import strumenti as ST  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.db import azzera_cache  # noqa: E402
from common.dati_ente.modelli import Sede  # noqa: E402
from common.tests import energia_collegamenti_finti as F  # noqa: E402

NOMI = ["cerca_sedi", "scheda_energetica", "impianti", "consumi", "copertura_certificazioni", "comunita_energetiche", "pratiche_gse"]


class Servizio(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        azzera_cache()
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.sessioni = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.sessioni() as db:
            db.add(Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[]))
            tutte = await F.sedi_di_prova(db, 20)
            self.a, self.b = [s for s in tutte if s.tipo == "edificio" and not s.dismessa][:2]
            self.a.superficie_interna_mq, self.b.superficie_interna_mq = 600, 100
            oggi = date.today()
            db.add_all([
                F.Impianto(sede_id=self.a.id, denominazione="FV di prova", tipo="Fotovoltaico", potenza_kw=50, stato="esercizio", rup="Mario Rossi"),
                F.Impianto(sede_id=self.b.id, denominazione="CHP di prova", tipo="Cogenerazione", stato="studio"),
                F.Ape(sede_id=self.a.id, data_redazione=oggi, data_scadenza=oggi + timedelta(days=30), stato="Valido", professionista="Mario Rossi"),
            ])  # fmt: skip
            luce = F.Contatore(vettore="Energia elettrica", codice="IT001E00000001", sede_id=self.a.id)
            gas = F.Contatore(vettore="Gas", codice="00000000000001", sede_id=self.b.id)
            db.add_all([luce, gas])
            await db.flush()
            db.add_all([F.Consumo(contatore_id=luce.id, anno=2025, mese=m, consumo=10, unita="kWh", fonte="elyx") for m in range(1, 13)])
            # stesso anno da un'altra fonte: non si somma
            db.add_all([F.Consumo(contatore_id=luce.id, anno=2025, mese=1, consumo=999, unita="kWh", fonte="foglio"),
                        F.Consumo(contatore_id=gas.id, anno=2025, mese=1, consumo=5, unita="Smc", fonte="foglio")])  # fmt: skip
            await db.commit()
        self.scritture = []
        event.listen(self.motore.sync_engine, "before_cursor_execute", self._sorveglia)
        self.http = self._client(SV.Servizio(self.sessioni, ente="prova"))

    def _sorveglia(self, _c, _k, sql, *_):
        if not sql.lstrip().upper().startswith(("SELECT", "PRAGMA")):
            self.scritture.append(sql)

    async def asyncTearDown(self):
        await self.http.aclose()
        await self.motore.dispose()
        self.cartella.cleanup()

    def _client(self, servizio):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=SV.App(servizio)), base_url="http://mcp-energia:8000")

    async def _chiama(self, nome, **argomenti):
        r = await self.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": nome, "arguments": argomenti}})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("Mario Rossi", r.text)
        self.assertEqual(self.scritture, [])
        ris = r.json()["result"]
        return ris["isError"], ris["structuredContent"]

    async def ok(self, nome, **argomenti):
        errore, dati = await self._chiama(nome, **argomenti)
        self.assertFalse(errore, dati)
        self.assertEqual(dati["ente"], "prova")
        return dati

    async def test_protocollo_chiave_ente(self):
        r = await self.http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        strumenti = r.json()["result"]["tools"]
        self.assertEqual([s["name"] for s in strumenti], NOMI)
        self.assertTrue(all(s["annotations"]["readOnlyHint"] and not s["annotations"]["openWorldHint"] for s in strumenti))
        pronto = await self.http.get("/ready")
        self.assertEqual((pronto.status_code, pronto.json()["ente"]), (200, "prova"))
        async with self._client(SV.Servizio(self.sessioni, ente="prova", chiave="segreta")) as h:
            corpo = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
            self.assertEqual((await h.post("/mcp", json=corpo)).status_code, 401)
            self.assertEqual((await h.post("/mcp", json=corpo, headers={"Authorization": "Bearer segreta"})).status_code, 200)
        for argomenti in ({"ente": "nessuno"}, {"ente": "prova", "ente_dati": "altro"}):  # dati di un altro ente: niente
            async with self._client(SV.Servizio(self.sessioni, **argomenti)) as h:
                self.assertEqual((await h.get("/ready")).status_code, 503)

    async def test_sedi_e_scheda(self):
        r = await self.ok("cerca_sedi", testo=self.a.codice)
        self.assertEqual([s["codice"] for s in r["sedi"]], [self.a.codice])
        self.assertEqual((await self.ok("scheda_energetica", sede=self.a.codice))["superficie_interna_mq"], 600)
        self.assertTrue((await self._chiama("scheda_energetica", sede="inesistente"))[0])
        self.assertTrue((await self._chiama("scheda_energetica"))[0])

    async def test_scheda_senza_nomi_e_area_guasta(self):
        async def area_buona(_s, _sede):
            return [registro.Sezione("APE", "ape", campi=[("Professionista", "Mario Rossi"), ("Classe", "B")], colonne=["RUP", "Stato"],
                                     righe=[["Mario Rossi", "Valido"]]), registro.Sezione("Terzi", "clienti_nascosti", messaggio="Mario Rossi")]  # fmt: skip

        async def area_guasta(s, _sede):
            await s.execute(text("SELECT * FROM tabella_che_non_c_e"))

        aree = [mock.Mock(scheda_sede=f, __name__=f"common.energia.{n}") for n, f in (("guasta", area_guasta), ("edifici", area_buona))]
        with mock.patch.object(registro, "aree", return_value=aree):
            r = await self.ok("scheda_energetica", sede=self.a.codice)
        self.assertEqual(r["sezioni"], [{"titolo": "APE", "stato": "informazione", "messaggio": None, "campi": {"Classe": "B"},
                                         "colonne": ["Stato"], "righe": [["Valido"]]}])  # fmt: skip
        self.assertEqual(len(r["avvisi"]), 2)

    async def test_impianti(self):
        r = await self.ok("impianti")
        self.assertEqual({(t["tipo"], t["stato"]): t["potenza_kw"] for t in r["totali"]}, {("Fotovoltaico", "esercizio"): 50, ("Cogenerazione", "studio"): 0})
        r = await self.ok("impianti", stato="studio")
        self.assertEqual([i["denominazione"] for i in r["impianti"]], ["CHP di prova"])

    async def test_consumi(self):
        r = await self.ok("consumi")
        self.assertEqual({(x["vettore"], x["unita"]): x["consumo"] for x in r["righe"]}, {("Energia elettrica", "kWh"): 120, ("Gas", "Smc"): 5})
        self.assertTrue(any("incomplete" in a for a in r["avvisi"]))
        r = await self.ok("consumi", vettore="energia", dettaglio="contatore")
        self.assertEqual([(x["codice"], x["fonte"], x["consumo"]) for x in r["righe"]], [("IT001E00000001", "elyx", 120)])
        self.assertEqual(len((await self.ok("consumi", sede=self.a.codice, dettaglio="mese"))["righe"]), 12)
        self.assertEqual((await self.ok("consumi", anni=[1999]))["righe"], [])

    async def test_consumi_dalla_fonte_che_prevale(self):
        """Due serie complete dello stesso anno: vale quella scelta dall'amministratore (predefinita Elyx)."""
        async with self.sessioni() as db:
            luce = await db.scalar(select(F.Contatore).where(F.Contatore.codice == "IT001E00000001"))
            db.add(F.Consumo(contatore_id=luce.id, anno=2025, mese=0, consumo=500, unita="kWh", fonte="ento"))
            await db.commit()
        self.scritture.clear()
        self.assertEqual((await self.ok("consumi", vettore="energia"))["righe"][0]["consumo"], 120)
        async with self.sessioni() as db:
            await FO.imposta(db, FO.CONSUMI, ["ento", "elyx", "distributore", "foglio"], "prova")
            await db.commit()
        self.scritture.clear()
        self.assertEqual((await self.ok("consumi", vettore="energia"))["righe"][0]["consumo"], 500)

    async def test_copertura(self):
        from common.energia import edifici

        if hasattr(edifici, "copertura"):  # con l'area edifici: soglie e stati veri
            r = await self.ok("copertura_certificazioni")
            per_sede = {x["codice"]: (x["obbligo"], x["stato"]) for x in r["sedi"]}
            self.assertEqual(per_sede[self.a.codice], ("si", "in_scadenza"))
            self.assertEqual(per_sede[self.b.codice], ("no", "non_dovuto"))
            r = await self.ok("copertura_certificazioni", tipo="diagnosi", obbligo="si")
            self.assertIn((self.a.codice, "mancante"), [(x["codice"], x["stato"]) for x in r["sedi"]])
            async with self.sessioni() as db:  # la diagnosi non scade: dopo 10 anni si segnala; superficie lorda se manca l'interna
                a = await db.get(Sede, self.a.id)
                a.superficie_interna_mq, a.superficie_lorda_mq = None, 5000
                db.add(edifici.Diagnosi(sede_id=a.id, data_redazione=date.today() - timedelta(days=11 * 366)))
                await db.commit()
            self.scritture.clear()
            r = await self.ok("copertura_certificazioni", tipo="diagnosi")
            x = next(x for x in r["sedi"] if x["codice"] == self.a.codice)
            self.assertEqual((x["stato"], x["superficie_mq"], x["superficie_tipo"]), ("oltre_10_anni", 5000, "lorda"))
            self.assertTrue(any("non scade" in y for y in r["avvisi"]))
        else:
            errore, dati = await self._chiama("copertura_certificazioni")
            self.assertTrue(errore)
            self.assertIn("non è ancora disponibile", dati["errore"])

        async def finta(_db, _tipo, es=None):
            return [{"codice": c, "denominazione": "x", "obbligo": o, "stato": s} for c, o, s in
                    (("1AAA", "si", "mancante"), ("1BBB", "si", "valido"), ("1CCC", "no", "non_dovuto"))]  # fmt: skip

        with mock.patch.object(edifici, "copertura", finta, create=True):
            r = await self.ok("copertura_certificazioni", solo_da_fare=True)
        self.assertEqual([x["codice"] for x in r["sedi"]], ["1AAA"])
        self.assertEqual(r["conteggi"], {"obbligo si: mancante": 1, "obbligo si: valido": 1, "obbligo no: non dovuto": 1})

    async def test_archivio_assente(self):
        async with self.motore.begin() as c:
            await c.execute(text("DROP TABLE energia_impianti"))
        self.scritture.clear()
        azzera_cache()
        errore, dati = await self._chiama("impianti")
        self.assertTrue(errore)
        self.assertIn("non è ancora disponibile", dati["errore"])

    async def test_cer_e_gse(self):
        """Con le aree CER e GSE escono i dati senza referenti né POD di altri membri; senza, lo si dice."""
        T = registro.tabelle()
        if "energia_cer" not in T:
            errore, dati = await self._chiama("comunita_energetiche")
            self.assertTrue(errore)
            self.assertIn("non è ancora disponibile", dati["errore"])
            self.assertEqual(len((await self.ok("pratiche_gse"))["avvisi"]), 3)
            return
        async with self.sessioni() as db:
            cer = T["energia_cer"].modello(denominazione="CER di prova", referente="Mario Rossi")
            db.add(cer)
            await db.flush()
            db.add_all([T["energia_cer_ruoli"].modello(cer_id=cer.id, ruolo="prosumer"),
                        T["energia_cer_cabine"].modello(cer_id=cer.id, codice_ac="AC001E00001"),
                        T["energia_cer_pod"].modello(cer_id=cer.id, pod="IT001E00000001", ruolo="consumer", sede_id=self.a.id),
                        T["energia_cer_pod"].modello(cer_id=cer.id, pod="IT001E99999999", ruolo="consumer"),
                        T["energia_gse_convenzioni"].modello(tipo="RID", numero="N1", sede_id=self.a.id, attivita="commerciale"),
                        T["energia_gse_convenzioni"].modello(tipo="SSP", numero="N2", sede_id=self.b.id, attivita="istituzionale")])  # fmt: skip
            await db.commit()
        self.scritture.clear()
        [c] = (await self.ok("comunita_energetiche"))["cer"]
        self.assertEqual(([x["ruolo"] for x in c["ruoli_dell_ente"]], c["cabine_primarie"][0]["codice_ac"]), (["prosumer"], "AC001E00001"))
        self.assertEqual(([p["pod"] for p in c["pod"]], c["pod_senza_sede"]), (["IT001E00000001"], 1))
        self.assertNotIn("referente", c)
        r = await self.ok("pratiche_gse", archivio="convenzioni", sede=self.a.codice)
        self.assertEqual([x["numero"] for x in r["convenzioni"]["righe"]], ["N1"])
        r = await self.ok("pratiche_gse", attivita="istituzionale", archivio="convenzioni")
        self.assertEqual([x["numero"] for x in r["convenzioni"]["righe"]], ["N2"])

    async def test_colonne_esistono(self):
        """Le colonne elencate esistono nelle tabelle vere delle altre aree (quando ci sono): altrimenti il dato
        sparirebbe in silenzio dalle risposte."""
        for tabella, colonne in ST.COLONNE.items():
            t = registro.tabelle().get(tabella)
            if t is not None and not t.modello.__module__.endswith("_finti"):
                self.assertEqual([c for c in colonne if c not in t.modello.__table__.columns], [], tabella)
        self.assertIn("sede_id", Sede.metadata.tables["energia_impianti"].columns)


if __name__ == "__main__":
    unittest.main()
