"""BIM → Configurazione: classi openBIM e ontologia via HTTP (api/src/routers/bim_ontologia.py): permessi, importazioni
(bSDD finto), classi, proprietà, relazioni, esportazioni, controllo di una versione.

    cd api/tests && python test_bim_ontologia_api.py
"""

from __future__ import annotations

import asyncio
import gzip
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.bim.modelli_ontologia  # noqa: E402,F401 - tabelle in Base.metadata
from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.riservatezza import uscite  # noqa: E402
from common.tests.bim_finti import DIZIONARIO, INDICE, ONTOLOGIA, FintoBsdd  # noqa: E402

CON_VOCE = "bim.configurazione" in G.VOCI  # la voce «BIM» del menu (common/gruppi.py)
CON_MODELLI = bool(importlib.util.find_spec("common.bim.modelli"))
if CON_MODELLI:
    import common.bim.modelli  # noqa: F401 - tabelle dei modelli in Base.metadata
PASSWORD = "Password-di-prova-1"
URL = {"uno": "http://uno.example.it", "due": "http://due.example.it"}
P = "/api/v1/bim/ontologia"


@unittest.skipUnless(CON_VOCE, "la voce «bim» non è ancora in common/gruppi.py")
class BimOntologiaApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.ambiente = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": cls.cartella.name})
        cls.ambiente.start()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        settings = Settings(secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
                            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, chiave_cifratura="c" * 40)  # fmt: skip
        cls.app = create_app(settings)

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                for codice in URL:
                    ente = Ente(codice=codice, nome=f"Ente {codice}", dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    db.add(EnteDominio(dominio=f"{codice}.example.it", ente_id=ente.id))
                    utenti = {n: User(ente_id=ente.id, username=n, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                                      ruoli=["ADMIN"] if n == "admin" else []) for n in ("admin", "lettore", "verificatore", "ospite")}  # fmt: skip
                    db.add_all(utenti.values())
                    await db.commit()
                    gruppi = await G.assicura_gruppi(db, ente.id)
                    await db.commit()
                    for nome, gruppo, permessi in (("admin", "ADMIN", {}), ("lettore", "TECNICI", {"bim.configurazione": G.MOSTRA, "bim.verifica": G.INATTIVO}),
                                                   ("verificatore", "RUP", {"bim.configurazione": G.INATTIVO, "bim.verifica": G.MOSTRA}),
                                                   ("ospite", "VISITATORI", {"bim.configurazione": G.INATTIVO, "bim.verifica": G.INATTIVO})):  # fmt: skip
                        G.assegna(utenti[nome], gruppi[gruppo])
                        for voce, permesso in permessi.items():
                            gv = await db.get(GruppoVoce, (gruppi[gruppo].id, voce))
                            if gv is None:
                                db.add(GruppoVoce(gruppo_id=gruppi[gruppo].id, voce=voce, permesso=permesso))
                            else:
                                gv.permesso = permesso
                    await db.commit()
            await motore.dispose()

        asyncio.run(dati())

    @classmethod
    def tearDownClass(cls):
        uscite.reimposta_configurazione()
        cls.ambiente.stop()
        cls.cartella.cleanup()

    def setUp(self):
        self.bsdd = FintoBsdd()
        self.app.extensions["bim_bsdd_http"] = self.bsdd.http()
        self.client = {}
        for nome in ("admin", "lettore", "verificatore", "ospite"):
            self.client[nome] = self.accedi("uno", nome)
        self.altro = self.accedi("due", "admin")
        self.importa({"formato": "aura-ontologia-bim", "classi": []} | ONTOLOGIA, modo="sostituisci")

    def accedi(self, ente, nome):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", json={"username": nome, "password": PASSWORD}, base_url=URL[ente])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def chiama(self, metodo, percorso, chi="admin", stato=200, ente="uno", client=None, **kw):
        r = getattr(client or self.client[chi], metodo)(P + percorso, base_url=URL[ente], **kw)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:500])
        return r

    def importa(self, dati, nome="o.json", stato=200, **campi):
        contenuto = json.dumps(dati).encode() if isinstance(dati, dict) else dati
        return self.chiama("post", "/importa", stato=stato, data={"file": (io.BytesIO(contenuto), nome)} | campi).json

    def id_di(self, codice):
        return next(c["id"] for c in self.chiama("get", "/classi-ente").json["classi"] if c["codice"] == codice)

    def test_permessi(self):
        self.chiama("get", "/classi-ente", chi="lettore")
        self.chiama("get", "/classi", chi="lettore")
        for chi in ("ospite", "verificatore"):
            self.chiama("get", "/classi-ente", chi=chi, stato=403)
        id_ = self.id_di("MUR")
        for metodo, percorso, kw in (("post", "/classi-ente", {"json": {"codice": "A", "nome": "A"}}), ("patch", f"/classi-ente/{id_}", {"json": {"nome": "B"}}),
                                     ("delete", f"/classi-ente/{id_}", {}), ("post", "/proprieta", {"json": {"classe_id": id_, "pset": "a", "nome": "b"}}),
                                     ("post", "/classi/importa", {"json": {"versione_ifc": "IFC4"}}), ("get", "/esporta?formato=json", {}),
                                     ("post", "/importa", {}), ("delete", "/classi?sistema=ifc&versione=IFC4", {})):  # fmt: skip
            self.chiama(metodo, percorso, chi="lettore", stato=403, **kw)

    def test_un_altro_ente_non_vede(self):
        id_ = self.id_di("PMP")
        self.assertEqual(self.chiama("get", "/classi-ente", client=self.altro, ente="due").json["classi"], [])
        for metodo, percorso, kw in (("get", f"/classi-ente/{id_}", {}), ("patch", f"/classi-ente/{id_}", {"json": {"nome": "x"}}), ("delete", f"/classi-ente/{id_}", {}),
                                     ("post", "/proprieta", {"json": {"classe_id": id_, "pset": "a", "nome": "b"}}),
                                     ("post", "/relazioni", {"json": {"da_id": id_, "tipo": "serve", "a_id": id_}}),
                                     ("post", "/classi-ente", {"json": {"codice": "A", "nome": "A", "padre_id": id_}})):  # fmt: skip
            self.chiama(metodo, percorso, client=self.altro, ente="due", stato=404, **kw)
        prop = self.chiama("get", f"/proprieta?classe_id={id_}").json["proprieta"][0]["id"]
        self.chiama("delete", f"/proprieta/{prop}", client=self.altro, ente="due", stato=404)

    def test_classi_dell_ente(self):
        imp = self.id_di("IMP")
        c = self.chiama("post", "/classi-ente", stato=201, json={"codice": "VEN", "nome": "Ventilatori", "padre_id": imp, "classe_ifc": "IFCFAN"}).json
        self.assertEqual((c["classe_ifc"], c["padre"]), ("IfcFan", "IMP"))
        self.chiama("post", "/classi-ente", stato=409, json={"codice": "ven", "nome": "Doppio"})  # solo le maiuscole cambiano
        self.chiama("post", "/classi-ente", stato=409, json={"codice": "VEN", "nome": "Doppio"})
        self.assertIn("circolare", self.chiama("patch", f"/classi-ente/{imp}", stato=422, json={"padre_id": self.id_di("PMP.CIR")}).json["detail"])
        self.assertIsNone(self.chiama("get", f"/classi-ente/{imp}").json["padre"])  # la modifica rifiutata non resta
        self.assertIn("figlie", self.chiama("delete", f"/classi-ente/{imp}", stato=409).json["detail"])
        r = self.chiama("patch", f"/classi-ente/{c['id']}", json={"codice": "VNT", "classe_ifc": None}).json
        self.assertEqual((r["codice"], r["classe_ifc"], r["nome"], r["id"]), ("VNT", None, "Ventilatori", c["id"]))
        self.chiama("patch", f"/classi-ente/{c['id']}", stato=422, json={"nome": None})
        self.chiama("patch", f"/classi-ente/{c['id']}", stato=409, json={"codice": "pmp"})
        self.chiama("delete", f"/classi-ente/{c['id']}", stato=204)
        self.chiama("get", f"/classi-ente/{c['id']}", stato=404)
        self.chiama("delete", f"/classi-ente/{self.id_di('QDR')}", stato=204)  # con le sue relazioni
        self.assertEqual(len(self.chiama("get", "/relazioni").json["relazioni"]), 2)

    def test_proprieta_e_relazioni(self):
        pmp, imp = self.id_di("PMP"), self.id_di("IMP")
        p = self.chiama("post", "/proprieta", stato=201, json={"classe_id": pmp, "pset": "Ente_Asset", "nome": "Marca", "valori": ["A", "B"]}).json
        self.assertEqual(p["valori"], {"ammessi": ["A", "B"]})
        self.chiama("post", "/proprieta", stato=409, json={"classe_id": pmp, "pset": "Ente_Asset", "nome": "Marca"})
        self.chiama("post", "/proprieta", stato=422, json={"classe_id": pmp, "pset": "Ente_Asset", "nome": "X", "tipo": "boh"})
        p = self.chiama("patch", f"/proprieta/{p['id']}", json={"obbligatoria": True, "valori": None}).json
        self.assertEqual((p["obbligatoria"], p["valori"], p["nome"]), (True, None, "Marca"))
        self.assertIn("Marca", [x["nome"] for x in self.chiama("get", f"/classi-ente/{self.id_di('PMP.CIR')}").json["ereditate"]])
        self.chiama("delete", f"/proprieta/{p['id']}", stato=204)
        r = self.chiama("post", "/relazioni", stato=201, json={"da_id": pmp, "tipo": "serve", "a_id": imp}).json
        self.assertEqual((r["da"], r["nome"], r["a"]), ("PMP", "serve", "IMP"))
        self.chiama("post", "/relazioni", stato=409, json={"da_id": pmp, "tipo": "serve", "a_id": imp})
        self.chiama("post", "/relazioni", stato=422, json={"da_id": pmp, "tipo": "Non Valida", "a_id": imp})
        self.chiama("delete", f"/relazioni/{r['id']}", stato=204)

    def test_esporta_e_reimporta(self):
        prima = self.chiama("get", "/esporta?formato=json").json
        ttl = self.chiama("get", "/esporta?formato=ttl")
        self.assertEqual(ttl.mimetype, "text/turtle")
        r = self.importa(ttl.data, "o.ttl", modo="sostituisci", prova="1")
        self.assertEqual((r["prova"], r["aggiornate"], r["tolte"]), (True, 5, 0))
        self.importa(ttl.data, "o.ttl", modo="sostituisci")
        self.assertEqual(self.chiama("get", "/esporta?formato=json").json, prima)
        self.assertIn(b"<ids xmlns=", self.chiama("get", "/esporta?formato=ids").data)
        self.chiama("get", "/esporta?formato=boh", stato=422)
        self.importa(b"categoria;descrizione\nNUO;Nuova categoria\n", "categorie.csv")
        self.assertEqual(len(self.chiama("get", "/classi-ente").json["classi"]), 6)
        r = self.importa(b"codice;classe ifc\nNUO;IfcFan\n", "categorie.csv", modo="sostituisci", prova="1")
        self.assertEqual((r["tolte"], len(self.chiama("get", "/classi-ente").json["classi"])), (5, 6))  # una prova non cambia niente
        self.importa(b"codice;padre\nZ;BOH\n", "x.csv", stato=422)
        self.importa(b"codice;nome\nSEN;Senza IFC\n", "x.csv")
        self.chiama("post", "/proprieta", stato=201, json={"classe_id": self.id_di("SEN"), "pset": "P", "nome": "a", "obbligatoria": True})
        avvisi = json.loads(unquote(self.chiama("get", "/esporta?formato=ids").headers["X-Avvisi"]))
        self.assertIn("SEN: senza classe IFC", avvisi[0])

    def test_classi_openbim(self):
        s = {(x["sistema"], x["versione"]): x["origine"] for x in self.chiama("get", "/classi/sistemi").json}
        self.assertEqual(s[("ifc", "IFC4X3")], "incluso")
        self.assertEqual(self.chiama("get", "/classi?q=pompa&versione=IFC4").json["classi"][0]["codice"], "IfcPump")
        self.assertIn("Pset_PumpOccurrence", [p["nome"] for p in self.chiama("get", "/classi/scheda?versione=IFC4&codice=ifcpump").json["pset"]])
        self.chiama("get", "/classi/scheda?codice=IfcBoh", stato=404)
        self.chiama("get", "/classi?sistema=ifc&versione=IFC1", stato=422)
        self.assertEqual(self.chiama("get", "/classi/bsdd?q=machine").json["risultati"][0]["codice"], "Macchina")
        r = self.chiama("post", "/classi/importa", json={"uri": DIZIONARIO}).json
        self.assertEqual((r["sistema"], r["aggiunte"]), ("bsdd", 3))
        self.assertEqual(self.chiama("get", "/classi?sistema=bsdd&padre=Macchina").json["totale"], 2)
        self.chiama("post", "/classi/importa", stato=422, json={"uri": "https://example.org"})
        self.chiama("post", "/classi/importa", stato=422, json={})
        self.bsdd.guasto = 503
        self.chiama("post", "/classi/importa", stato=502, json={"uri": DIZIONARIO})
        r = self.chiama("post", "/classi/importa", data={"file": (io.BytesIO(b"codice,nome\nA,Uno\n"), "mie.csv")}).json
        self.assertEqual((r["sistema"], r["versione"]), ("altro", "mie"))
        self.assertEqual(self.chiama("delete", "/classi?sistema=altro&versione=mie").json, {"tolte": 1})
        self.chiama("delete", "/classi?sistema=altro&versione=mie", stato=404)

        async def azioni():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                r = (await db.scalars(select(AuditLog.azione).where(AuditLog.entita == "bim_classi"))).all()
            await motore.dispose()
            return r

        self.assertGreaterEqual(set(asyncio.run(azioni())), {"IMPORTA", "ELIMINA"})

    @unittest.skipUnless(CON_MODELLI, "common/bim/modelli.py non c'è ancora")
    def test_controlla(self):
        from common.bim import archivio as A
        from common.bim import modelli as M

        async def dati():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = await db.scalar(select(Ente.id).where(Ente.codice == "uno"))
                m = M.BimModello(ente_id=ente, titolo="Prova")
                db.add(m)
                await db.flush()
                versioni = [M.BimVersione(ente_id=ente, modello_id=m.id, numero=n, nome_file="a.ifc", sha256="0" * 64, dimensione=1, schema_ifc="IFC4",
                                          stato=stato, cartella=A.cartella_versione(None, m.id, n)) for n, stato in ((1, M.PRONTO), (2, M.IN_CODA), (3, M.PRONTO))]  # fmt: skip
                db.add_all(versioni)
                await db.commit()
            await motore.dispose()
            return versioni

        v1, v2, v3 = asyncio.run(dati())
        cartella = Path(self.cartella.name) / "BIM" / v1.cartella
        cartella.mkdir(parents=True)
        (cartella / A.INDICE).write_bytes(gzip.compress(json.dumps(INDICE).encode()))
        for chi in ("admin", "lettore", "verificatore"):
            r = self.chiama("post", "/controlla", chi=chi, json={"versione_id": v1.id}).json
        self.assertEqual((r["riepilogo"]["elementi"], r["riepilogo"]["coperti"], r["versione"]["titolo"]), (6, 5, "Prova"))
        self.chiama("post", "/controlla", chi="ospite", stato=403, json={"versione_id": v1.id})
        self.chiama("post", "/controlla", stato=409, json={"versione_id": v2.id})  # non pronta
        self.chiama("post", "/controlla", stato=409, json={"versione_id": v3.id})  # manca l'indice
        self.chiama("post", "/controlla", client=self.altro, ente="due", stato=404, json={"versione_id": v1.id})


if __name__ == "__main__":
    unittest.main()
