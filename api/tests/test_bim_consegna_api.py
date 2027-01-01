"""BIM → Consegna as built via HTTP (routers/bim_consegna.py): colonne dell'ente, registro, controllo ed estrazione, confronto con l'elenco del
gestionale, documenti dalla cartella del contratto, uscite, stati, impianti da aprire in Manutenzione, permessi. SQLite.
    cd api/tests && python test_bim_consegna_api.py          (anche BIM_TEST_DB=mysql+aiomysql://… su un MySQL con le migrazioni e senza dati)"""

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
import zipfile
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from bim_modelli_finti import elemento, modello  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.bim.modelli_consegna  # noqa: E402,F401 - tabelle in Base.metadata
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.bim import codici as C  # noqa: E402
from common.bim import verifiche as V  # noqa: E402
from common.bim.modelli import BimModello, BimSegnalazione, BimVerifica  # noqa: E402
from common.bim.modelli_ontologia import BimOntologiaClasse, BimOntologiaProprieta  # noqa: E402
from common.config import Settings  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.modelli import BaseDati, Contratto, Sede  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, Ruolo, User  # noqa: E402
from common.patrimonio import fogli  # noqa: E402

PASSWORD = "Password-di-prova-1"
P = "/api/v1/bim/consegna"
URL_ESTERNO = os.environ.get("BIM_TEST_DB")
SUFFISSO = uuid.uuid4().hex[:6]
ENTE, ALTRO = f"http://con{SUFFISSO}.example.it", f"http://alt{SUFFISSO}.example.it"
CARTELLA = "25/L/25L07_DV_CaldaiaRiccione"  # quella del contratto dei dati di prova (common/dati_ente/prova.py)
ALTRUI = "24/S/24S05_AS_ManutVerde"  # di un altro contratto, con un modello sulla stessa sede
PRODOTTO = {"Pset_ManufacturerTypeInformation": {"Manufacturer": "Marca Uno", "ModelReference": "X100"}, "Pset_ManufacturerOccurrence": {"SerialNumber": "S-1"}}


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
        s = sede.codice
        fuori |= {"sede": sede.id, "codice": s, "contratto": await db.scalar(select(Contratto.id).where(Contratto.codice == "25L07"))}
        for codice, dominio in (("e" + SUFFISSO, ENTE), ("a" + SUFFISSO, ALTRO)):
            ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio=dominio[7:], ente_id=ente.id))
            gruppi = await G.assicura_gruppi(db, ente.id)
            await db.flush()
            for utente, gruppo in (("ufficio", "AMMINISTRATIVI"), ("tecnico", "TECNICI"), ("lettore", "VISITATORI")):
                u = User(ente_id=ente.id, username=utente, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE])
                G.assegna(u, gruppi[gruppo])
                db.add(u)
            for gruppo, voci, permesso in (("AMMINISTRATIVI", ("bim.consegna", "bim.verifica", "bim.modelli", "bim.configurazione", "manutenzione.nuovi_impianti"), "usa"),
                                           ("TECNICI", ("bim.consegna",), "usa"), ("TECNICI", ("manutenzione.nuovi_impianti",), "inattivo"), ("VISITATORI", ("bim.consegna",), "mostra")):  # fmt: skip
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[gruppo].id, GruppoVoce.voce.in_(voci)).values(permesso=permesso))
            if codice.startswith("e"):
                fuori["ente"] = ente.id
                caldaia = BimOntologiaClasse(id=str(uuid.uuid4()), ente_id=ente.id, codice="Caldaia", nome="Caldaia", classe_ifc="IfcBoiler", codice_categoria="UTA")
                db.add(caldaia)
                await db.flush()
                db.add(BimOntologiaProprieta(classe_id=caldaia.id, pset="Pset_Mio", nome="Potenza", tipo="numero", obbligatoria=True))
                a, l3 = s[0], s[1:]
                locali = [elemento(1, "IFCSPACE", f"{a}-{l3}-X01-P00-001", nome_lungo="Ufficio", quantita={"NetFloorArea": 12.0}), elemento(2, "IFCSPACE", "Ripostiglio")]
                fuori["arch"] = modello(db, base, ente.id, sede.id, "Architettonico", [locali[:1], locali])
                fuori["imp"] = modello(db, base, ente.id, sede.id, "Impianti", [[
                    elemento(10, "IFCBOILER", "Caldaia", f"{s}-UTA-001", tipo="Condensazione", pset=PRODOTTO), elemento(11, "IFCPUMP", "Pompa", "P-9"),
                    elemento(12, "IFCPIPESEGMENT", "Tubo")]], "meccanico")  # fmt: skip
                fuori["progetto"] = modello(db, base, ente.id, sede.id, "Di progetto", [locali])
                await db.flush()
                altrui = await db.scalar(select(Contratto.id).where(Contratto.codice == "24S05"))
                await db.execute(update(BimModello).where(BimModello.id == fuori["progetto"][0]).values(contratto_id=altrui))
                await db.execute(update(BimModello).where(BimModello.id.in_([fuori["arch"][0], fuori["imp"][0]])).values(fase="as_built"))
                for m, (_, versioni) in (("arch", fuori["arch"]), ("imp", fuori["imp"])):
                    for n, v in enumerate(versioni, 1):
                        cartella = await db.scalar(text("SELECT cartella FROM bim_versioni WHERE id = :v").bindparams(v=v))
                        (base / cartella / "originale.ifc").write_bytes(f"ISO-10303-21; {m} {n}".encode())
                db.add_all([
                    BimSegnalazione(id=str(uuid.uuid4()), ente_id=ente.id, guid=str(uuid.uuid4()), numero=1, titolo="Manca un foro", tipo="Problema", stato="Aperta", sede_id=sede.id, creato_da="x"),
                    BimSegnalazione(id=str(uuid.uuid4()), ente_id=ente.id, guid=str(uuid.uuid4()), numero=2, titolo="Fatto", tipo="Problema", stato="Chiusa", sede_id=sede.id, creato_da="x"),
                    BimVerifica(id=str(uuid.uuid4()), ente_id=ente.id, tipo="ids", titolo="IDS impianti", versioni=[fuori["imp"][1][0]], parametri={"ids": "k"}, stato="pronto", creato_da="x",
                                riepilogo={"superate": 1, "non_superate": 1, "non_eseguite": 0, "specifiche": [{"nome": "Marca", "esito": "non_superata"}]}, esiti=V.comprimi([])),
                ])  # fmt: skip
        await db.commit()
    await motore.dispose()
    return fuori


class ConsegnaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main

        cls.t = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.t.name) / "archivio"
        (cls.radice / "BIM").mkdir(parents=True)
        docs = cls.radice / CARTELLA / "docs"
        docs.mkdir(parents=True)
        for n in ("manuale.pdf", "dico.pdf", "chiave.key"):
            (docs / n).write_bytes(b"%PDF " + n.encode())
        (cls.radice / ALTRUI).mkdir(parents=True)
        (cls.radice / ALTRUI / "riservato.pdf").write_bytes(b"%PDF")
        (cls.radice / "altro").mkdir()
        (cls.radice / "altro" / "x.pdf").write_bytes(b"%PDF")
        cls.url = URL_ESTERNO or f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        cls.d = asyncio.run(_prepara(cls.url, cls.radice / "BIM"))
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(cls.radice), "AURA_SOTTOCARTELLA_BIM": "BIM", "AURA_SOTTOCARTELLA_CONTRATTI": ""})
        cls.env.start()
        cls.app = main.create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="e" + SUFFISSO,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.t.name))  # fmt: skip
        cls.versioni = [cls.d["arch"][1][1], cls.d["imp"][1][0]]

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def _client(self, utente="ufficio", base=ENTE):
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

    def _nuova(self, c, **altro):
        return self._ok(c.post(P, base_url=ENTE, json={"sede_id": self.d["sede"], "contratto_id": self.d["contratto"], "titolo": "Consegna", "versioni": self.versioni, **altro}), 201)

    def _controllata(self, c):
        x = self._nuova(c)
        return self._ok(c.post(f"{P}/{x['id']}/controlla", base_url=ENTE, json={"versione": x["versione"]}))

    def test_config(self):
        c, l = self._client(), self._client("lettore")
        r = self._ok(l.get(P + "/config", base_url=ENTE))
        self.assertEqual((r["versione"], r["salvata"], r["modificabile"], r["config"]), (0, False, False, r["predefinita"]))
        config = copy.deepcopy(r["config"])
        config["asset"].append({"campo": "potenza", "titolo": "Potenza", "fonti": ["pset.Pset_Mio.Potenza"]})
        self._no(l.put(P + "/config", base_url=ENTE, json={"config": config, "versione": 0}), 403)
        self._no(c.put(P + "/config", base_url=ENTE, json={"config": {"asset": []}, "versione": 0}), 422, "colonne")
        r = self._ok(c.put(P + "/config", base_url=ENTE, json={"config": config, "versione": 0}))
        self.assertEqual((r["versione"], r["config"]["asset"][-1]["campo"], r["modificabile"]), (1, "potenza", True))
        self._no(c.put(P + "/config", base_url=ENTE, json={"config": config, "versione": 0}), 409, "collega")
        self.assertFalse(self._ok(self._client(base=ALTRO).get(P + "/config", base_url=ALTRO))["salvata"])

    def test_registro_e_versioni(self):
        c, l, t, altro = self._client(), self._client("lettore"), self._client("tecnico"), self._client(base=ALTRO)
        m = self._ok(l.get(f"{P}/modelli?sede_id={self.d['sede']}", base_url=ENTE))
        self.assertEqual(([(x["titolo"], [v["numero"] for v in x["versioni"]]) for x in m["modelli"]], m["altre_fasi"]), ([("Architettonico", [2, 1]), ("Impianti", [1])], 1))
        comuni = {"sede_id": self.d["sede"], "contratto_id": self.d["contratto"], "titolo": "X", "versioni": self.versioni}
        self._no(c.post(P, base_url=ENTE, json={**comuni, "versioni": self.d["progetto"][1]}), 422, "as built")
        self._no(c.post(P, base_url=ENTE, json={**comuni, "versioni": self.d["arch"][1]}), 422, "una sola versione")
        self._no(c.post(P, base_url=ENTE, json={**comuni, "versioni": ["x"]}), 422)
        self._no(c.post(P, base_url=ENTE, json={**comuni, "contratto_id": 999999}), 422, "Contratto")
        self._no(l.post(P, base_url=ENTE, json=comuni), 403)
        self._no(t.post(P, base_url=ENTE, json=comuni), 403, "tuoi contratti")  # «Usa», ma il contratto non è suo
        x = self._nuova(c, titolo="Da modificare")
        self.assertEqual((x["stato"], x["modificabile"], x["punti"], x["storico"][0]["chi"]), ("in_preparazione", True, None, "ufficio"))
        letta = self._ok(t.get(f"{P}/{x['id']}", base_url=ENTE))
        self.assertEqual((letta["modificabile"], letta["passaggi"]), (False, []))
        self._no(t.patch(f"{P}/{x['id']}", base_url=ENTE, json={"versione": 1, "titolo": "No"}), 403)
        self._no(c.patch(f"{P}/{x['id']}", base_url=ENTE, json={"versione": 7, "titolo": "No"}), 409, "altro utente")
        y = self._ok(c.patch(f"{P}/{x['id']}", base_url=ENTE, json={"versione": 1, "titolo": "Nuovo titolo", "note": "Prima parte"}))
        self.assertEqual((y["titolo"], y["note"], y["versione"]), ("Nuovo titolo", "Prima parte", 2))
        self.assertIn(x["id"], [r["id"] for r in self._ok(l.get(f"{P}?sede_id={self.d['sede']}&stato=in_preparazione", base_url=ENTE))["consegne"]])
        self.assertEqual(self._ok(altro.get(P, base_url=ALTRO))["consegne"], [])
        self._no(altro.get(f"{P}/{x['id']}", base_url=ALTRO), 404)
        for r in ("excel", "cobie", "pacchetto", "tabella?tipo=asset"):
            self._no(c.get(f"{P}/{x['id']}/{r}", base_url=ENTE), 409, "Controlla ed estrai")
        self._no(c.post(f"{P}/{x['id']}/stato", base_url=ENTE, json={"versione": 2, "stato": "consegnata"}), 409, "Controlla ed estrai")
        self.assertEqual(c.delete(f"{P}/{x['id']}", base_url=ENTE).status_code, 204)
        self._no(c.get(f"{P}/{x['id']}", base_url=ENTE), 404)

    def test_controllo_ed_estrazione(self):
        c, l = self._client(), self._client("lettore")
        x = self._controllata(c)
        punti = {p["chiave"]: p for p in x["punti_controllo"]}
        self.assertEqual({k: p["esito"] for k, p in punti.items()}, {
            "codici": "non_eseguito", "ontologia": "problemi", "ids": "problemi", "segnalazioni": "problemi", "approvazione": "problemi", "dati": "problemi", "documenti": "problemi"})
        self.assertIn("Formati", punti["codici"]["sintesi"])
        self.assertTrue(any("Potenza" in d for d in punti["ontologia"]["dettagli"]), punti["ontologia"])
        self.assertIn("Architettonico (v2): verifica IDS non eseguita", punti["ids"]["dettagli"])
        self.assertEqual(punti["segnalazioni"]["dettagli"], ["n. 1: Manca un foro (Aperta)"])
        self.assertEqual((x["locali"], x["asset"], x["riepilogo"]["asset"]["totale"]), (2, 2, 2))
        r = self._ok(l.get(f"{P}/{x['id']}/righe?tipo=asset", base_url=ENTE))
        self.assertEqual([(y["valori"].get("marca"), y["valori"].get("matricola")) for y in r["righe"]], [("Marca Uno", "S-1"), (None, None)])
        self.assertEqual(self._ok(l.get(f"{P}/{x['id']}/righe?tipo=asset&senza=marca", base_url=ENTE))["totale"], 1)
        self.assertEqual(self._ok(l.get(f"{P}/{x['id']}/righe?tipo=locali&q=uffic", base_url=ENTE))["totale"], 1)
        self._no(l.get(f"{P}/{x['id']}/righe?tipo=boh", base_url=ENTE), 422)
        self._no(c.post(f"{P}/{x['id']}/controlla", base_url=ENTE, json={"versione": 1}), 409)
        k = self._ok(c.get(P + "/config", base_url=ENTE))
        altra = {**k["config"], "asset": k["config"]["asset"][:3]}
        self._ok(c.put(P + "/config", base_url=ENTE, json={"config": altra, "versione": k["versione"]}))
        self.assertTrue(self._ok(c.get(f"{P}/{x['id']}", base_url=ENTE))["colonne_cambiate"])
        self._ok(c.put(P + "/config", base_url=ENTE, json={"config": k["config"], "versione": k["versione"] + 1}))
        # cambiando le versioni il controllo si rifà
        y = self._ok(c.patch(f"{P}/{x['id']}", base_url=ENTE, json={"versione": x["versione"], "versioni": [self.d["arch"][1][1]]}))
        self.assertEqual((y["punti"], y["riepilogo"], y["tipi"]), (None, None, []))

    def test_documenti(self):
        c, l = self._client(), self._client("lettore")
        x = self._controllata(c)
        d, a = f"{P}/{x['id']}/documenti", f"{P}/{x['id']}/archivio"
        self.assertEqual([y["percorso"] for y in self._ok(c.get(a, base_url=ENTE))["cartelle"]], [CARTELLA, ALTRUI])
        self.assertEqual([y["nome"] for y in self._ok(c.get(f"{a}?cartella={CARTELLA}/docs", base_url=ENTE))["file"]], ["dico.pdf", "manuale.pdf"])
        self._no(c.get(a + "?cartella=altro", base_url=ENTE), 403)
        self._no(l.get(a, base_url=ENTE), 403)
        self._no(self._client("tecnico").get(a, base_url=ENTE), 403, "tuoi contratti")  # può scaricare, ma non prepara questa consegna
        # un modello della stessa sede è del contratto di un altro: la sua cartella c'è solo per chi vede quel contratto
        suoi = mock.AsyncMock(return_value=SimpleNamespace(contratto_visibile=lambda k: k == str(self.d["contratto"])))
        with mock.patch("routers.bim_consegna._permessi", suoi):
            self.assertEqual([y["percorso"] for y in self._ok(c.get(a, base_url=ENTE))["cartelle"]], [CARTELLA])
            self._no(c.get(f"{a}?cartella={ALTRUI}", base_url=ENTE), 403)
            self._no(c.post(d, base_url=ENTE, json={"percorsi": [f"{ALTRUI}/riservato.pdf"], "tipo": "manuale", "copre": {"modo": "tutto"}}), 403)
        tutto, tipo = {"modo": "tutto"}, next(t["chiave"] for t in x["tipi"] if t["classe"] == "IfcBoiler")
        for corpo, stato in (({"percorsi": ["altro/x.pdf"], "tipo": "manuale", "copre": tutto}, 403), ({"percorsi": [f"{CARTELLA}/docs/chiave.key"], "tipo": "manuale", "copre": tutto}, 404),
                             ({"percorsi": ["../x"], "tipo": "manuale", "copre": tutto}, 422), ({"percorsi": [f"{CARTELLA}/docs/dico.pdf"], "tipo": "boh", "copre": tutto}, 422),
                             ({"percorsi": [f"{CARTELLA}/docs/dico.pdf"], "tipo": "manuale", "copre": {"modo": "tipi", "valori": ["x"]}}, 422)):  # fmt: skip
            self._no(c.post(d, base_url=ENTE, json=corpo), stato)
        x = self._ok(c.post(d, base_url=ENTE, json={"percorsi": [f"{CARTELLA}/docs/dico.pdf"], "tipo": "conformita", "copre": tutto}), 201)
        x = self._ok(c.post(d, base_url=ENTE, json={"percorsi": [f"{CARTELLA}/docs/manuale.pdf"], "tipo": "manuale", "copre": {"modo": "tipi", "valori": [tipo]}}), 201)
        self._no(c.post(d, base_url=ENTE, json={"percorsi": [f"{CARTELLA}/docs/manuale.pdf"], "tipo": "manuale", "copre": tutto}), 409, "già")
        self.assertEqual([m["tipo"] for m in x["mancanti"] if m["obbligatorio"]], ["Pompa"])
        manuale = next(y for y in x["documenti"] if y["tipo"] == "manuale")
        x = self._ok(c.patch(f"{d}/{manuale['id']}", base_url=ENTE, json={"tipo": "manuale", "copre": tutto}))
        self.assertEqual(next(p["esito"] for p in x["punti_controllo"] if p["chiave"] == "documenti"), "ok")  # rifatto subito
        with c.get(f"{d}/{manuale['id']}", base_url=ENTE) as r:
            self.assertEqual((r.data, r.mimetype), (b"%PDF manuale.pdf", "application/pdf"))
        x = self._ok(c.delete(f"{d}/{manuale['id']}", base_url=ENTE))
        self.assertEqual(len(x["documenti"]), 1)
        self.assertTrue((self.radice / CARTELLA / "docs" / "manuale.pdf").is_file())

    def test_uscite(self):
        c, l = self._client(), self._client("lettore")
        x = self._controllata(c)
        u = f"{P}/{x['id']}"
        self._ok(c.post(u + "/documenti", base_url=ENTE, json={"percorsi": [f"{CARTELLA}/docs/dico.pdf", f"{CARTELLA}/docs/manuale.pdf"], "tipo": "conformita", "copre": {"modo": "tutto"}}), 201)
        for r in ("excel", "cobie", "pacchetto", "tabella?tipo=asset"):
            self._no(l.get(f"{u}/{r}", base_url=ENTE), 403)
        wb = load_workbook(io.BytesIO(c.get(u + "/excel", base_url=ENTE).data))
        self.assertEqual((wb.sheetnames, wb["Asset"].max_row, wb["Locali"].max_row), (["Locali", "Asset"], 3, 3))
        self.assertIn(b"Marca Uno", c.get(u + "/tabella?tipo=asset&formato=csv", base_url=ENTE).data)
        self.assertEqual(c.get(u + "/tabella?tipo=locali&formato=ods", base_url=ENTE).status_code, 200)
        (self.radice / CARTELLA / "docs" / "dico.pdf").rename(self.radice / "via.pdf")
        try:
            r = c.get(u + "/pacchetto", base_url=ENTE)
            self.assertEqual((r.status_code, r.mimetype), (200, "application/zip"))
            z = zipfile.ZipFile(io.BytesIO(r.data))
        finally:
            (self.radice / "via.pdf").rename(self.radice / CARTELLA / "docs" / "dico.pdf")
        self.assertEqual(set(z.namelist()), {"IFC/Architettonico_v02.ifc", "IFC/Impianti_v01.ifc", "Documenti/Dichiarazione di conformità/manuale.pdf",
                                             "Dati/locali_e_asset.xlsx", "Dati/COBie.xlsx", "Dati/consegna.json", "Indice.xlsx"})  # fmt: skip
        self.assertEqual(z.read("IFC/Architettonico_v02.ifc"), b"ISO-10303-21; arch 2")
        indice = {y[0]: y[4] for y in list(load_workbook(io.BytesIO(z.read("Indice.xlsx")))["File"].values)[1:]}
        self.assertTrue(indice["Documenti/Dichiarazione di conformità/dico.pdf"].startswith("MANCA"))
        wb = load_workbook(io.BytesIO(z.read("Dati/COBie.xlsx")))
        self.assertEqual(wb["Facility"]["B2"].value, "ufficio")
        self.assertEqual({(y[6], y[8]) for y in list(wb["Document"].values)[1:]}, {("Facility", "Documenti/Dichiarazione di conformità")})

    def test_confronto_con_il_gestionale(self):
        c = self._client()
        x = self._controllata(c)
        u = f"{P}/{x['id']}"
        self._no(c.get(u + "/confronto?tipo=asset", base_url=ENTE), 409, "formati")
        self._ok(c.put("/api/v1/bim/codici", base_url=ENTE, json={"config": C.ESEMPIO}))
        try:
            self._no(c.get(u + "/confronto?tipo=asset", base_url=ENTE), 409, "Manca l'elenco")
            s = self.d["codice"]
            for tipo, righe in (("asset", [[f"{s}_UTA_001", "Caldaia vecchia", "Altra marca"], [f"{s}-UTA-500", "Non c'è più", ""]]), ("locali", [[f"{s[0]}-{s[1:]}-X01-P00-001", "Ufficio", ""]])):
                self._ok(c.post("/api/v1/bim/codici/elenchi", base_url=ENTE, data={
                    "file": (io.BytesIO(fogli.scrivi("xlsx", ["Codice", "Descrizione", "Marca"], righe)), "e.xlsx"), "tipo": tipo, "associazione": json.dumps({
                        "codice": "Codice", "descrizione": "Descrizione",
                        "dati": [{"colonna": "Marca", "campo": "pset.Pset_ManufacturerTypeInformation.Manufacturer"}] if tipo == "asset" else []})}), 201)  # fmt: skip
            r = self._ok(c.get(u + "/confronto?tipo=asset", base_url=ENTE))
            self.assertEqual((r["nuovi"], r["presenti"], r["diversi"], r["solo_gestionale"]), (1, 0, 1, 1))
            self.assertEqual({y["codice"]: y["esito"] for y in r["righe"]}, {f"{s}-UTA-001": "diverso", "P-9": "nuovo", f"{s}-UTA-500": "solo nel gestionale"})
            righe = {q: [load_workbook(io.BytesIO(c.get(f"{u}/excel?righe={q}", base_url=ENTE).data))[f].max_row - 1 for f in ("Locali", "Asset")] for q in ("tutte", "nuovi", "nuovi_diversi")}
            self.assertEqual(righe, {"tutte": [2, 2], "nuovi": [1, 1], "nuovi_diversi": [1, 2]})
            self._no(c.get(u + "/excel?righe=boh", base_url=ENTE), 422)
            x = self._ok(c.post(u + "/controlla", base_url=ENTE, json={"versione": x["versione"]}))
            codici = next(p for p in x["punti_controllo"] if p["chiave"] == "codici")
            self.assertEqual(codici["esito"], "problemi")  # «Ripostiglio» e «P-9» non rispettano il formato
        finally:
            self._ok(c.put("/api/v1/bim/codici", base_url=ENTE, json={"config": C.VUOTA}))

    def test_stati(self):
        c, t = self._client(), self._client("tecnico")
        x = self._controllata(c)
        u, oggi = f"{P}/{x['id']}", date.today()

        def passa(stato, codice=200, parola="", **altro):
            r = c.post(u + "/stato", base_url=ENTE, json={"versione": x["versione"], "stato": stato, **altro})
            return self._ok(r) if codice == 200 else self._no(r, codice, parola)

        passa("accettata", 409, "non si passa")
        passa("consegnata", 409, "Restano punti da vedere")
        passa("consegnata", 422, "futuro", confermo_problemi=True, data=str(oggi + timedelta(1)))
        self._no(t.post(u + "/stato", base_url=ENTE, json={"versione": x["versione"], "stato": "consegnata", "confermo_problemi": True}), 403)
        x = passa("consegnata", confermo_problemi=True, destinatario="Gestore di prova", data=str(oggi - timedelta(3)))
        self.assertEqual((x["stato"], x["destinatario"], x["modificabile"], x["passaggi"]), ("consegnata", "Gestore di prova", False, ["accettata", "respinta", "in_preparazione"]))
        self._no(c.patch(u, base_url=ENTE, json={"versione": x["versione"], "titolo": "No"}), 409, "riportarla in preparazione")
        self._no(c.post(u + "/controlla", base_url=ENTE, json={"versione": x["versione"]}), 409)
        self._no(c.delete(u, base_url=ENTE), 409)
        passa("respinta", 422, "motivo")
        passa("respinta", 422, "prima della consegna", nota="x", data=str(oggi - timedelta(9)))
        x = passa("respinta", nota="Mancano le matricole")
        self.assertEqual((x["motivo"], x["esito_il"]), ("Mancano le matricole", str(oggi)))
        passa("in_preparazione", 422, "perché")
        x = passa("in_preparazione", nota="Si correggono le matricole")
        self._no(c.delete(u, base_url=ENTE), 409, "registro")  # è già stata al gestore
        x = passa("consegnata", confermo_problemi=True)
        self.assertIsNone(x["motivo"])
        # un file riscaricato è quello consegnato, anche se l'ente cambia le colonne
        k = self._ok(c.get(P + "/config", base_url=ENTE))
        altra = {**k["config"], "locali": [{"campo": "codice", "titolo": "Altro titolo", "fonti": ["nome"]}], "documenti": []}
        self._ok(c.put(P + "/config", base_url=ENTE, json={"config": altra, "versione": k["versione"]}))
        try:
            dopo = self._ok(c.get(u, base_url=ENTE))
            self.assertEqual((dopo["punti_controllo"], dopo["mancanti"], dopo["colonne_cambiate"]), (x["punti_controllo"], x["mancanti"], False))
            wb = load_workbook(io.BytesIO(c.get(u + "/excel", base_url=ENTE).data))
            self.assertEqual(wb["Locali"]["A1"].value, "Codice")
        finally:
            self._ok(c.put(P + "/config", base_url=ENTE, json={"config": k["config"], "versione": k["versione"] + 1}))
        x = passa("accettata")
        self.assertEqual([p["stato"] for p in x["storico"]], ["in_preparazione", "consegnata", "respinta", "in_preparazione", "consegnata", "accettata"])
        self._no(c.post(u + "/stato", base_url=ENTE, json={"versione": 1, "stato": "in_preparazione", "nota": "x"}), 409)

    def test_impianti(self):
        c, t, l = self._client(), self._client("tecnico"), self._client("lettore")
        x = self._controllata(c)
        u = f"{P}/{x['id']}/impianti"
        r = self._ok(c.get(u, base_url=ENTE))
        self.assertEqual([(i["tipo"], i["intervento"], i["codice_impianto"]) for i in r["impianti"]], [("caldaia", None, f"{self.d['codice']}-UTA-001")])
        self.assertTrue(r["puo_aprire"])
        self.assertTrue(any("37/2008" in a["norma"] for a in r["impianti"][0]["adempimenti"]))
        self._no(t.get(u, base_url=ENTE), 409, "non li vede")
        k = r["impianti"][0]["chiave"]
        self._no(l.post(u, base_url=ENTE, json={"versione": x["versione"], "scelti": [{"chiave": k}]}), 403)
        self._no(c.post(u, base_url=ENTE, json={"versione": x["versione"], "scelti": [{"chiave": "asset:boh"}]}), 422)
        r = self._ok(c.post(u, base_url=ENTE, json={"versione": x["versione"], "scelti": [{"chiave": k, "potenza_kw": 150}], "data_fine_lavori": "2026-05-01"}), 201)
        self.assertEqual((r["creati"], bool(r["impianti"][0]["intervento"])), (1, True))
        nuovi = self._ok(c.get(f"/api/v1/manutenzione/nuovi-impianti?contratto_id={self.d['contratto']}", base_url=ENTE))["impianti"]
        self.assertEqual((nuovi[0]["tipo"], nuovi[0]["codice_impianto"], nuovi[0]["descrizione"], nuovi[0]["data_fine_lavori"]),
                         ("caldaia", f"{self.d['codice']}-UTA-001", "Marca Uno X100, matricola S-1", "2026-05-01"))  # fmt: skip
        self.assertGreater(len(nuovi[0]["adempimenti"]), 3)
        self._no(c.post(u, base_url=ENTE, json={"versione": r["versione"], "scelti": [{"chiave": k}]}), 409, "già")
        # un'altra consegna della stessa sede riconosce l'intervento dal codice
        y = self._controllata(c)
        self.assertEqual(self._ok(c.get(f"{P}/{y['id']}/impianti", base_url=ENTE))["impianti"][0]["intervento"], nuovi[0]["id"])

    def test_procedure(self):
        """Le procedure guidate della pagina, per intero e con risposte automatiche (api/tests/prova_procedure.py)."""
        import prova_procedure as PR

        from common.macro import procedure as MP

        c, voci = self._client(), MP.predefinite()
        with mock.patch.object(PR, "HOST", ENTE[7:]):
            for codice, risposte in (("bim.consegna.prepara", {"contratto": "25L07"}), ("bim.consegna.dati_mancanti", {}), ("bim.consegna.scarica", {"cosa": "Pacchetto"}),
                                     ("bim.consegna.esito", {"x": "Consegna as built"}), ("bim.consegna.colonna", {"modello": "Impianti", "insieme": "Occurrence", "campo": "serie", "titolo": "Serie"}),
                                     ("bim.consegna.documento_atteso", {"classi": "IfcBoiler, IfcPump", "chiave": "libretto", "nome": "Libretto"})):  # fmt: skip
                with self.subTest(codice=codice):
                    esito, errore, ponte = PR.prova_procedura(self.app, c, voci[codice].sorgente, risposte)
                    self.assertEqual((esito, errore), ("CONCLUSA", ""), [x[:3] for x in ponte.chiamate[-3:]])
        config = self._ok(c.get(P + "/config", base_url=ENTE))["config"]
        self.assertEqual(config["asset"][-1]["fonti"], ["pset.Pset_ManufacturerOccurrence.SerialNumber"])
        self.assertEqual(config["documenti"][-1]["classi"], ["IfcBoiler", "IfcPump"])
        self.assertIn("consegnata", [x["stato"] for x in self._ok(c.get(P, base_url=ENTE))["consegne"]])


if __name__ == "__main__":
    unittest.main()
