"""Codici di locali e asset via HTTP (routers/bim_codici.py): configurazione, prova di un codice, controllo dei modelli come
verifica, elenco del gestionale (Excel, ODS, CSV), confronto e scaricamento, impianti censiti e documenti, permessi. SQLite.
    cd api/tests && python test_bim_codici_api.py
Su un MySQL di prova con le migrazioni eseguite e senza dati: BIM_TEST_DB=mysql+aiomysql://... python test_bim_codici_api.py
"""

from __future__ import annotations

import asyncio
import copy
import io
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from bim_modelli_finti import elemento, modello  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.bim.modelli_codici  # noqa: E402,F401 - tabelle in Base.metadata
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.bim import codici as C  # noqa: E402
from common.bim.modelli_ontologia import BimOntologiaClasse  # noqa: E402
from common.config import Settings  # noqa: E402
from common.manutenzione.documenti import Documento  # noqa: E402
from common.manutenzione.registri import REGISTRI  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.modelli import BaseDati, Sede  # noqa: E402
from common.patrimonio import fogli  # noqa: E402

PASSWORD = "Password-di-prova-1"
P = "/api/v1/bim"
URL_ESTERNO = os.environ.get("BIM_TEST_DB")
SUFFISSO = uuid.uuid4().hex[:6]
ENTE, ALTRO = f"http://cod{SUFFISSO}.example.it", f"http://alt{SUFFISSO}.example.it"


async def _prepara(url: str, base: Path) -> dict:
    motore = create_async_engine(url)
    if not URL_ESTERNO:
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
        async with motore.begin() as c:
            await c.run_sync(BaseDati.metadata.create_all)
    fuori: dict = {}
    async with AsyncSession(motore, expire_on_commit=False) as db:
        sede = (await db.scalars(select(Sede).order_by(Sede.id).limit(1))).one()
        fuori["sede"], s = {"id": sede.id, "codice": sede.codice}, sede.codice
        for codice, dominio in (("e" + SUFFISSO, ENTE), ("a" + SUFFISSO, ALTRO)):
            ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio=dominio[7:], ente_id=ente.id))
            gruppi = await G.assicura_gruppi(db, ente.id)
            await db.flush()
            for utente, gruppo, ruoli in (("admin", "ADMIN", [Ruolo.ADMIN]), ("tecnico", "TECNICI", [Ruolo.REDATTORE]), ("lettore", "VISITATORI", [])):
                u = User(ente_id=ente.id, username=utente, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=ruoli)
                G.assegna(u, gruppi[gruppo])
                db.add(u)
            for gruppo, voci, permesso in (("TECNICI", ("bim.verifica", "bim.visualizzatore", "manutenzione.uta"), "usa"), ("TECNICI", ("manutenzione.quadri",), "inattivo"),
                                           ("VISITATORI", ("bim.verifica",), "mostra"), ("VISITATORI", ("bim.visualizzatore",), "inattivo")):  # fmt: skip
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[gruppo].id, GruppoVoce.voce.in_(voci)).values(permesso=permesso))
            if codice.startswith("e"):
                fuori["ente"] = ente.id
                db.add(BimOntologiaClasse(ente_id=ente.id, codice="Unita", nome="Unità", classe_ifc="IfcUnitaryEquipment", codice_categoria="UTA"))
                db.add(BimOntologiaClasse(ente_id=ente.id, codice="Quadro", nome="Quadro", classe_ifc="IfcElectricDistributionBoard", codice_categoria="QEL"))
                a, l3 = s[0], s[1:]
                fuori["arch"] = modello(db, base, ente.id, sede.id, "Architettonico", [
                    [elemento(1, "IFCSPACE", "vecchio")],
                    [elemento(1, "IFCSPACE", f"{a}-{l3}-X01-P00-001", quantita={"NetFloorArea": 12.0}), elemento(2, "IFCSPACE", "Ripostiglio"),
                     elemento(3, "IFCSPACE", f"{a}-{l3}-X01-P10-003"), elemento(4, "IFCWALL", "Muro")], None])  # fmt: skip
                fuori["imp"] = modello(db, base, ente.id, sede.id, "Impianti", [
                    [elemento(10, "IFCUNITARYEQUIPMENT", "Macchina", f"{s}-UTA-001"), elemento(11, "IFCUNITARYEQUIPMENT", "Macchina 2", f"{s}-UTA-001"),
                     elemento(12, "IFCELECTRICDISTRIBUTIONBOARD", "Quadro", f"{s}-UTA-009"), elemento(13, "IFCUNITARYEQUIPMENT", "Macchina 3", f"{s}-UTA-777")]], "meccanico")  # fmt: skip
        for tabella, codice in (("mt_uta", f"{s}_UTA_001"), ("mt_quadri", f"{s}-UTA-001")):
            r = REGISTRI[tabella].modello(sede_id=sede.id, codice_impianto=codice, descrizione="Prova")
            db.add(r)
            await db.flush()
            fuori[tabella] = r.id
            for n in ((f"libretto {tabella}.pdf",) if tabella == "mt_quadri" else (f"libretto {tabella}.pdf", f"verbale {s}-UTA-777.pdf")):
                db.add(Documento(tabella=tabella, riga_id=r.id, sede_id=sede.id, materia="uta", tipo="libretto", nome=n, percorso=n, sha256="0" * 64, byte=1))
        await db.commit()
    await motore.dispose()
    return fuori


class CodiciApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main

        cls.t = tempfile.TemporaryDirectory()
        radice = Path(cls.t.name) / "archivio"
        (radice / "BIM").mkdir(parents=True)
        cls.url = URL_ESTERNO or f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        cls.d = asyncio.run(_prepara(cls.url, radice / "BIM"))
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        cls.env.start()
        cls.app = main.create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="e" + SUFFISSO,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.t.name))  # fmt: skip
        cls.sede, cls.s = cls.d["sede"]["id"], cls.d["sede"]["codice"]
        cls.locale = f"{cls.s[0]}-{cls.s[1:]}-X01-"

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def _client(self, utente="tecnico", base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:1500])
        return r.get_json()

    def _no(self, r, stato, parola=""):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:1500])
        self.assertIn(parola, str(r.get_json()["detail"]))

    def _configura(self):
        return self._ok(self._client("admin").put(f"{P}/codici", base_url=ENTE, json={"config": C.ESEMPIO}))

    def test_1_configurazione_e_prova(self):
        c = self._client()
        r = self._ok(c.get(f"{P}/codici", base_url=ENTE))
        self.assertEqual((r["config"]["formati"], r["categorie"], r["configurabile"]), ([], ["QEL", "UTA"], False))
        self._no(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede}), 409, "non sono ancora configurati")
        self._no(c.put(f"{P}/codici", base_url=ENTE, json={"config": C.ESEMPIO}), 403)
        # la bozza si prova prima di salvarla
        r = self._ok(c.post(f"{P}/codici/prova", base_url=ENTE, json={"codice": "1-ABC-X01-P12-001", "tipo": "locali", "config": C.ESEMPIO}))
        self.assertEqual((r["valido"], r["prove"][0]["segmento"], len(r["prove"][0]["attesi"])), (False, "Piano", 5))
        rotta = copy.deepcopy(C.ESEMPIO)
        rotta["formati"][0]["segmenti"][1]["regola"] = "boh"
        self._no(c.post(f"{P}/codici/prova", base_url=ENTE, json={"codice": "x", "config": rotta}), 422, "«Sede»")
        self._no(self._client("admin").put(f"{P}/codici", base_url=ENTE, json={"config": rotta}), 422, "«Sede»")
        r = self._configura()
        self.assertEqual((len(r["config"]["formati"]), r["configurabile"], r["avvisi"]), (3, True, []))
        self.assertTrue(self._ok(c.post(f"{P}/codici/prova", base_url=ENTE, json={"codice": "1ABC-UTA-001"}))["valido"])
        self.assertEqual(self._ok(self._client("lettore", ALTRO).get(f"{P}/codici", base_url=ALTRO))["config"]["formati"], [])  # l'altro ente ha la sua

    def test_2_controllo(self):
        self._configura()
        c = self._client()
        v = self._ok(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede}), 201)
        self.assertEqual([(m["titolo"], m["numero"]) for m in v["modelli"]], [("Architettonico", 2), ("Impianti", 1)])  # l'ultima versione pronta
        r = v["riepilogo"]
        self.assertEqual((r["controllo"], r["elementi"], r["da_correggere"]), ("codici", 7, 5), r)
        self.assertEqual(r["per_tipo"], {"formato errato": 1, "codice doppio": 2, "piano diverso": 1, "categoria diversa dalla classe": 1})
        letta = self._ok(c.get(f"{P}/verifiche/{v['id']}", base_url=ENTE))
        esito = next(e for e in letta["esiti"] if e["tipo"] == "formato errato")
        self.assertEqual((esito["versione"], esito["guid"], esito["nome"]), (self.d["arch"][1][1], f"{2:022d}", "Ripostiglio"))
        # stato e segnalazione come le altre verifiche; un nuovo controllo li riprende
        self._ok(c.put(f"{P}/verifiche/{v['id']}/esiti/{esito['chiave']}", base_url=ENTE, json={"stato": "ignorato", "nota": "n"}))
        self._ok(c.post(f"{P}/verifiche/{v['id']}/segnalazioni", base_url=ENTE, json={"chiavi": [esito["chiave"]]}), 201)
        w = self._ok(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede, "titolo": "Ancora"}), 201)
        self.assertEqual((w["riepilogo"]["nuovi"], w["riepilogo"]["confermati"], w["parametri"]["riprende"]), (0, 5, v["id"]))
        self.assertEqual(self._ok(c.get(f"{P}/verifiche/{w['id']}?stato=ignorato", base_url=ENTE))["totale"], 1)
        # un modello solo: i doppi con gli altri si guardano lo stesso
        una = self._ok(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede, "versioni": self.d["imp"][1]}), 201)
        self.assertEqual(una["riepilogo"]["elementi"], 4)
        self._no(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede, "versioni": [self.d["arch"][1][2]]}), 422, "non è pronta")
        self._no(c.post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede, "versioni": self.d["arch"][1][:2]}), 422, "una sola versione")
        self._no(self._client("lettore").post(f"{P}/codici/controllo", base_url=ENTE, json={"sede_id": self.sede}), 403)

    def test_3_elenco_e_confronto(self):
        self._configura()
        c = self._client()
        self._no(c.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali", base_url=ENTE), 409, "Manca l'elenco")
        titoli = ["Codice", "Nome locale", "Superficie", "Telefono"]
        righe = [[self.locale + "P00-001", "Ufficio", 20, "000"], [self.locale + "P00-050", "=Archivio", 5, "000"], ["9-XYZ-X01-P00-001", "Altrove", 5, ""]]

        def invia(rotta, formato="xlsx", **campi):
            return c.post(f"{P}/codici/elenchi{rotta}", base_url=ENTE, data={
                "file": (io.BytesIO(fogli.scrivi(formato, titoli, righe)), f"locali.{formato}"), "tipo": "locali", **campi})  # fmt: skip

        for formato in ("xlsx", "ods", "csv"):
            r = self._ok(invia("/leggi", formato))
            self.assertEqual((r["titoli"], r["totale"], r["associazione"]["codice"]), (titoli, 3, "Codice"), formato)
        associazione = {"codice": "Codice", "descrizione": "Nome locale", "dati": [{"colonna": "Superficie", "campo": "quantita.NetFloorArea"}]}
        self._no(invia("", associazione=json.dumps({"codice": "Boh"})), 422, "Boh")
        self._no(invia("", associazione=json.dumps(associazione), estratto_il="2999-01-01"), 422, "futuro")
        self._ok(invia("", associazione=json.dumps(associazione)), 201)
        r = self._ok(invia("", associazione=json.dumps(associazione), estratto_il="2026-12-01"), 201)
        self.assertEqual((r["numero_righe"], r["estratto_il"], r["senza_codice"]), (3, "2026-12-01", 0))
        # quello di prima è superato e senza righe; il telefono non è mai entrato
        async def righe_salvate():
            motore = create_async_engine(self.url)
            async with motore.connect() as x:
                dati = (await x.execute(text("SELECT eliminato_il, righe FROM bim_codici_elenchi WHERE tipo = 'locali' ORDER BY eliminato_il IS NULL"))).all()
            await motore.dispose()
            return dati

        vecchio, nuovo = asyncio.run(righe_salvate())
        self.assertIsNotNone(vecchio[0])
        self.assertIsNone(vecchio[1])
        self.assertNotIn("Telefono", nuovo[1])
        self.assertEqual(self._ok(invia("/leggi"))["associazione"]["dati"], associazione["dati"])  # ricordate
        r = self._ok(c.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali", base_url=ENTE))
        self.assertEqual(r["riepilogo"], {"solo_modello": 2, "solo_gestionale": 1, "diversi": 1, "uguali": 0, "altre_sedi": 1})
        self.assertEqual((r["elenco"]["estratto_il"], len(r["modelli"])), ("2026-12-01", 2))
        f = c.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali&formato=csv", base_url=ENTE)
        self.assertEqual(f.status_code, 200)
        scaricato = f.data.decode("utf-8-sig")
        self.assertIn("Dati diversi", scaricato)
        self.assertIn("'=Archivio", scaricato)  # mai una formula
        for formato in ("xlsx", "ods"):
            _, lette = fogli.leggi(c.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali&formato={formato}&esito=diversi", base_url=ENTE).data, f"x.{formato}")
            self.assertEqual([x[:2] + x[4:7] for x in lette], [["Dati diversi", self.locale + "P00-001", "Superficie", 12, 20]])
        lettore = self._client("lettore")
        self._ok(lettore.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali", base_url=ENTE))
        self._no(lettore.get(f"{P}/codici/confronto?sede_id={self.sede}&tipo=locali&formato=csv", base_url=ENTE), 403)
        self.assertEqual(c.delete(f"{P}/codici/elenchi/locali", base_url=ENTE).status_code, 204)
        self._no(c.delete(f"{P}/codici/elenchi/locali", base_url=ENTE), 404)

    def test_4_impianti_e_documenti(self):
        self._configura()
        c = self._client()
        r = self._ok(c.get(f"{P}/codici/cerca?sede_id={self.sede}&guid={10:022d}", base_url=ENTE))
        self.assertEqual((r["codice"], len(r["elementi"])), (f"{self.s}-UTA-001", 1))
        # il tecnico non vede Quadri elettrici: quella riga e i suoi documenti non compaiono
        self.assertEqual([(i["tabella"], [d["nome"] for d in i["documenti"]]) for i in r["impianti"]],
                         [("mt_uta", ["libretto mt_uta.pdf", f"verbale {self.s}-UTA-777.pdf"])])  # fmt: skip
        self.assertTrue(r["impianti"][0]["documenti"][0]["apribile"])
        admin = self._ok(self._client("admin").get(f"{P}/codici/cerca?sede_id={self.sede}&guid={10:022d}", base_url=ENTE))
        self.assertEqual({i["tabella"] for i in admin["impianti"]}, {"mt_uta", "mt_quadri"})
        r = self._ok(c.get(f"{P}/codici/cerca?sede_id={self.sede}&codice={self.s}_uta_777", base_url=ENTE))  # solo un documento ha il codice nel nome
        self.assertEqual([d["nome"] for d in r["impianti"][0]["documenti"]], [f"verbale {self.s}-UTA-777.pdf"])
        r = self._ok(c.get(f"{P}/codici/cerca?sede_id={self.sede}&codice=UTA", base_url=ENTE))
        self.assertEqual((len(r["elementi"]), r["codice"], r["impianti_cercati"]), (4, None, False))
        self._no(c.get(f"{P}/codici/cerca?sede_id={self.sede}&codice=U", base_url=ENTE), 422, "tre caratteri")
        r = self._ok(c.get(f"{P}/codici/impianto?tabella=mt_uta&riga_id={self.d['mt_uta']}", base_url=ENTE))
        self.assertEqual((r["sede"]["codice"], len(r["elementi"]), [m["titolo"] for m in r["modelli"]]), (self.s, 2, ["Impianti"]))
        self._no(c.get(f"{P}/codici/impianto?tabella=mt_quadri&riga_id={self.d['mt_quadri']}", base_url=ENTE), 403)
        self._no(self._client("lettore").get(f"{P}/codici/impianto?tabella=mt_uta&riga_id={self.d['mt_uta']}", base_url=ENTE), 403)


if __name__ == "__main__":
    unittest.main()
