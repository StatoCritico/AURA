"""Chat AI sui modelli BIM (api/src/strumenti_chat_bim.py): scelta di sede e versione sempre dichiarata, conti fatti da AURA,
elementi da aprire nel visualizzatore, permessi delle schede, limiti di righe, modelli e tempo. Il modello di IA è finto:
decide solo quali strumenti chiamare. Il modello vero non è provato qui.
    cd api/tests && python test_chat_bim_api.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from bim_modelli_finti import elemento, modello  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_chat_ai_api import LlmFinto, chiama  # noqa: E402

from auth import password as pw  # noqa: E402
from common import chat_dati as D  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.bim import verifiche as V  # noqa: E402
from common.bim.modelli import BimSegnalazione, BimVerifica  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.modelli import Sede  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://chatbim.example.it"
STRUMENTI = {"bim_elementi", "bim_quantita", "bim_elemento", "bim_segnalazioni", "bim_verifiche"}


async def _prepara(url: str, base: Path) -> dict:
    motore = create_async_engine(url)
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    await prova.prepara(motore)
    d: dict = {}
    async with AsyncSession(motore, expire_on_commit=False) as db:
        una, due = (await db.scalars(select(Sede).order_by(Sede.id).limit(2))).all()
        d["una"], d["due"] = una.codice, due.codice
        ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=["redazione", "assistente"])
        db.add(ente)
        await db.flush()
        db.add(EnteDominio(dominio="chatbim.example.it", ente_id=ente.id))
        gruppi = await G.assicura_gruppi(db, ente.id)
        await db.flush()
        for nome, gruppo in (("admin", "ADMIN"), ("ospite", "VISITATORI")):
            u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=[])
            G.assegna(u, gruppi[gruppo])
            db.add(u)
        d["ente"], d["visitatori"] = ente.id, gruppi["VISITATORI"].id
        await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == d["visitatori"]).values(permesso="inattivo"))
        await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == d["visitatori"], GruppoVoce.voce == "atti.assistente").values(permesso="usa"))
        porte = [elemento(i, "IFCDOOR", f"Porta {i}", f"P-{i:03d}", piano=1 + i % 2, pset={"Pset_DoorCommon": {"FireRating": "EI 60" if i < 5 else "EI 30"}},
                          quantita={"Area": 2.0}) for i in range(1, 41)]  # fmt: skip
        muri = [elemento(100 + i, "IFCWALLSTANDARDCASE", f"Muro {i}", quantita={"NetVolume": 1.5}) for i in range(3)]
        d["arch"] = modello(db, base, ente.id, una.id, "Architettonico", [[elemento(1, "IFCDOOR", "Vecchia")], porte + muri, None])
        d["imp"] = modello(db, base, ente.id, una.id, "Impianti", [[elemento(200, "IFCPUMP", "Pompa", "P-001")]], "meccanico")
        d["altra"] = modello(db, base, ente.id, due.id, "Palazzina", [[elemento(300, "IFCDOOR", "Unica")]])
        db.add(BimSegnalazione(ente_id=ente.id, guid="g", numero=4, sede_id=una.id, titolo="Porta da spostare", tipo="Problema", stato="Aperta",
                               assegnato_a="Persona Riservata", creato_il=datetime(2026, 12, 1)))  # fmt: skip
        v = BimVerifica(ente_id=ente.id, tipo="clash", titolo="Porte e pompe", sede_id=una.id, versioni=[d["arch"][1][1], d["imp"][1][0]], stato="pronto",
                        riepilogo={"trovati": 1}, esiti=V.comprimi([{"chiave": "k", "tipo": "rigido", "box": [0, 0, 0, 1, 1, 1],
                                                                     "a": {"modello": 0, "guid": f"{1:022d}"}, "b": {"modello": 1, "guid": f"{200:022d}"}}]))  # fmt: skip
        db.add(v)
        await db.commit()
        d["verifica"] = v.id
    await motore.dispose()
    return d


class ChatBim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.t = tempfile.TemporaryDirectory()
        radice = Path(cls.t.name) / "archivio"
        (radice / "BIM").mkdir(parents=True)
        cls.url = f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        cls.d = asyncio.run(_prepara(cls.url, radice / "BIM"))
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        cls.env.start()
        cls.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.t.name, rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.t.cleanup()

    def _chiedi(self, *passi, utente="admin"):
        """(risposta all'app, risultati degli strumenti visti dal modello, llm)."""
        llm = self.app.state.llm = LlmFinto(*passi, "Ecco.")
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD}).status_code, 200)
        r = c.post("/api/v1/chat-ai/messaggi", base_url=ENTE, json={"messaggi": [{"role": "user", "content": "Domanda"}]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json(), llm.risultati(), llm

    def _uno(self, nome, **argomenti):
        r, risultati, _ = self._chiedi(chiama(nome, **argomenti))
        return r["dati"][0] if r["dati"] else None, risultati[0]

    def test_elementi_con_versione_dichiarata(self):
        dato, r = self._uno("bim_elementi", sede=self.d["una"], classe="porte", modello="Architettonico")
        self.assertEqual((r["trovati"], r["mostrati"]), (40, 15))  # il totale è vero, le righe sono limitate
        self.assertEqual(len(r["modelli_letti"]), 1)
        self.assertRegex(r["modelli_letti"][0], r"^Architettonico, versione 2 del \d\d/\d\d/\d{4} \(stato di fatto\): la versione 3 non è ancora pronta$")
        self.assertNotIn("_per_app", r)
        self.assertEqual((dato["righe"], dato["fonte"]), (40, r["modelli_letti"]))
        self.assertEqual((dato["bim"]["sede"]["codice"], len(dato["bim"]["elementi"])), (self.d["una"], 40))
        self.assertEqual([(m["titolo"], m["numero"], m["versione"]) for m in dato["bim"]["modelli"]], [("Architettonico", 2, self.d["arch"][1][1])])
        self.assertEqual(dato["bim"]["elementi"][0], {"versione": self.d["arch"][1][1], "guid": f"{1:022d}"})

    def test_filtri(self):
        for argomenti, atteso in ((dict(classe="IfcDoor", campo="FireRating", operatore="=", valore="EI 60"), 4), (dict(classe="muri"), 3),
                                  (dict(classe="IfcWall"), 3), (dict(testo="pompa"), 1), (dict(classe="Porta", piano="primo"), 20),
                                  (dict(campo="FireRating", operatore="manca"), 4)):  # fmt: skip
            self.assertEqual(self._uno("bim_elementi", sede=self.d["una"], **argomenti)[1]["trovati"], atteso, argomenti)

    def test_quantita_le_calcola_aura(self):
        dato, r = self._uno("bim_quantita", sede=self.d["una"], raggruppa_per="FireRating", classe="porta")
        self.assertEqual({g["valore"]: (g["conteggio"], g["somme"]["Area"]) for g in r["gruppi"]}, {"EI 60": (4, 8.0), "EI 30": (36, 72.0)})
        self.assertEqual((r["elementi"], len(r["modelli_letti"]), dato["righe"]), (40, 2, 40))
        self.assertTrue(any("scritte nei modelli" in a for a in r["avvisi"]))

    def test_sede_da_chiarire(self):
        _, r = self._uno("bim_elementi", classe="porta")
        self.assertIn("Indica la sede", r["errore"])
        self.assertIn(self.d["due"], r["errore"])
        # il titolo di un modello basta, se è di una sede sola
        self.assertEqual(self._uno("bim_elementi", modello="Palazzina")[1]["trovati"], 1)
        self.assertIn("Nessun modello", self._uno("bim_elementi", modello="Altro")[1]["errore"])
        r = self._uno("bim_elementi", sede=self.d["una"], classe="astronave")[1]
        self.assertIn("non è una classe IFC", r["errore"])

    def test_scheda_per_codice(self):
        dato, r = self._uno("bim_elemento", sede=self.d["una"], codice="p_002")
        self.assertEqual(r["elementi"][0]["pset"]["Pset_DoorCommon"]["FireRating"], "EI 60")
        self.assertEqual((dato["filtri"], len(dato["bim"]["elementi"]), len(r["modelli_letti"])), (["p_002"], 1, 1))
        dato, r = self._uno("bim_elemento", sede=self.d["una"], codice="P-001")  # in due modelli: li elenca, non ne sceglie uno
        self.assertEqual((r["elementi_con_questo_codice"], len(dato["bim"]["modelli"])), (2, 2))
        self.assertIn("Nessun elemento", self._uno("bim_elemento", sede=self.d["una"], codice="ZZZ")[1]["errore"])

    def test_segnalazioni_e_verifiche(self):
        _, r = self._uno("bim_segnalazioni", sede=self.d["una"])
        self.assertEqual(r["segnalazioni"][0]["numero"], 4)
        self.assertNotIn("Riservata", json.dumps(r))
        _, r = self._uno("bim_verifiche")
        self.assertEqual(r["verifiche"][0]["verifica"], self.d["verifica"])
        dato, r = self._uno("bim_verifiche", verifica=self.d["verifica"])
        self.assertEqual((r["trovati"], len(r["modelli_verificati"])), (1, 2))
        self.assertEqual(dato["bim"]["elementi"], [{"versione": self.d["arch"][1][1], "guid": f"{1:022d}"}, {"versione": self.d["imp"][1][0], "guid": f"{200:022d}"}])

    def _permesso(self, voce, permesso):
        async def cambia():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == self.d["visitatori"], GruppoVoce.voce == voce).values(permesso=permesso))
                await db.commit()
            await motore.dispose()

        asyncio.run(cambia())

    def test_permessi(self):
        """Una scheda non permessa risponde come se strumento e tabella non esistessero."""
        r, risultati, llm = self._chiedi(chiama("bim_elementi", sede=self.d["una"]), chiama("bim_inventato"), chiama("interroga_dati", tabella="bim_modelli"),
                                         utente="ospite")  # fmt: skip
        self.assertEqual([x["errore"].split(":")[0] for x in risultati[:2]], ["Strumento sconosciuto"] * 2)
        self.assertIn("non disponibile", risultati[2]["errore"])
        self.assertEqual(r["dati"], [])
        nomi = {s["function"]["name"] for s in llm.ricevuti[0][2]}
        self.assertFalse(nomi & STRUMENTI)
        self.assertNotIn("bim_", llm.ricevuti[0][0])
        self._permesso("bim.verifica", "mostra")
        try:
            r, risultati, llm = self._chiedi(chiama("bim_verifiche", verifica=self.d["verifica"]), chiama("bim_elementi", sede=self.d["una"]), utente="ospite")
            self.assertEqual({s["function"]["name"] for s in llm.ricevuti[0][2]} & STRUMENTI, {"bim_verifiche"})
            self.assertEqual(risultati[0]["trovati"], 1)
            self.assertIn("sconosciuto", risultati[1]["errore"])
            self.assertIn("- bim_verifiche:", llm.ricevuti[0][0])
            self.assertNotIn("- bim_modelli:", llm.ricevuti[0][0])
        finally:
            self._permesso("bim.verifica", "inattivo")

    def test_limiti(self):
        import strumenti_chat_bim as SB

        with mock.patch.object(SB, "SECONDI", -1):
            self.assertIn("dura troppo", self._uno("bim_elementi", sede=self.d["una"])[1]["errore"])
        with mock.patch.object(SB, "MAX_MODELLI", 1), mock.patch.object(SB, "MAX_GUID", 7):
            dato, r = self._uno("bim_elementi", sede=self.d["una"])
            self.assertEqual((r["trovati"], len(r["modelli_letti"]), len(dato["bim"]["elementi"])), (43, 1, 7))
            self.assertTrue(any("Letti solo i primi 1 modelli su 2" in a for a in r["avvisi"]))
        self.assertIn("al massimo", self._uno("bim_elementi", sede=self.d["una"], limite=500)[1]["errore"])
        # descrizioni corte: tutti gli strumenti BIM insieme
        from routers.chat_ai import ISTRUZIONI_BIM, _descrittore

        self.assertLess(len(json.dumps([_descrittore(s) for s in SB.STRUMENTI], ensure_ascii=False)) + len(ISTRUZIONI_BIM), 4500)

    def test_catalogo_senza_i_moduli_degli_altri(self):
        prima = dict(D.CATALOGO)
        try:
            D._aggiungi_bim({"bim_x": ("common.bim.modelli_che_non_c_e", "X", ("bim.modelli",), ("titolo",)),
                             "bim_y": ("common.bim.modelli", "Y", ("bim.modelli",), ("titolo",)),
                             "bim_viste": ("common.bim.modelli", "Viste", ("bim.visualizzatore",), ("titolo", "colonna_che_non_c_e"))})  # fmt: skip
            self.assertNotIn("bim_x", D.CATALOGO)
            self.assertNotIn("bim_y", D.CATALOGO)
            self.assertEqual([c["campo"] for c in self._uno("struttura_dati", tabella="bim_viste")[1]["campi"]], ["titolo"])
        finally:
            D.CATALOGO.clear()
            D.CATALOGO.update(prima)
        for nome in ("bim_modelli", "bim_versioni", "bim_segnalazioni", "bim_verifiche", "bim_giornale", "bim_codici_elenchi"):
            campi = {c["campo"] for c in self._uno("struttura_dati", tabella=nome)[1]["campi"]}
            self.assertFalse(campi & {"assegnato_a", "compilato_da", "chiuso_da", "dl_nome", "cartella", "worker", "righe", "esiti", "viste", "creato_da"}, nome)


if __name__ == "__main__":
    unittest.main()
