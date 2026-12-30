"""BIM, coordinamento via HTTP con il servizio Node VERO e il worker vero: gruppi di elementi, matrici, interferenze
raggruppate, una segnalazione per gruppo, ricontrollo, solo ciò che è cambiato. IFC generati (common/tests/ifc_di_prova.py) e
quelli di bim/tests/ifc. Servono node e bim/node_modules: altrimenti si salta.
    cd api/tests && python test_bim_coordinamento_api.py
Su MySQL: BIM_TEST_DB=mysql+aiomysql://... come test_bim_api.py.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request
import uuid
from pathlib import Path
from unittest import mock

import test_bim_api as T
from ifc_di_prova import guid, scatole
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import common.bim.modelli_coordinamento  # noqa: F401 - tabelle in Base.metadata
from common.bim import coordinamento as C
from common.bim.cliente import ClienteBim
from common.config import Settings

B, ENTE, ALTRO = T.B, T.ENTE, T.ALTRO
BIM = T.RADICE / "bim"
CHIAVE = "chiave-di-prova"


def muri(n=12, sposta=None):
    """Dodici muri in fila (i pari REI 120), uno spostato di [sposta] = (indice, metri)."""
    fuori = []
    for i in range(n):
        dx = sposta[1] if sposta and sposta[0] == i else 0
        fuori.append(("IfcWall", f"Muro {i}", (i + dx, -1, 0, i + 0.1 + dx, 1, 3), {"Pset_WallCommon": {"FireRating": "REI 120" if i % 2 == 0 else "REI 60"}}))
    return [*fuori, ("IfcSpace", "Locale", (-0.5, -1, 0, 12, 1, 3), {"Pset_WallCommon": {"FireRating": "REI 120"}})]


def tubo(nome, x0, x1, y, z=1.0):
    return ("IfcPipeSegment", nome, (x0, y, z, x1, y + 0.1, z + 0.1), {})


# T1 attraversa i 12 muri, T2 i primi 2; T3 incrocia T2 (stessa quota)
IMPIANTI = [tubo("T1", -0.5, 11.5, 0), tubo("T2", -0.5, 1.5, 0.5), ("IfcPipeSegment", "T3", (0.5, 0.3, 1.02, 0.6, 0.9, 1.12), {})]


class _Servizio:
    def __init__(self, url):
        self.url = url

    def cliente(self):
        return ClienteBim(self.url, CHIAVE, timeout=120)


@unittest.skipUnless(shutil.which("node") and (BIM / "node_modules").is_dir(), "servono node e bim/node_modules")
class Coordinamento(unittest.TestCase):
    _ok, _no, _coda, _carica = T.BimApi._ok, T.BimApi._no, T.BimApi._coda, T.BimApi._carica
    _client, _sql = T.BimApi.__dict__["_client"], T.BimApi.__dict__["_sql"]
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        import main

        cls.t = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.t.cleanup)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        cls.node = subprocess.Popen(["node", "src/server/index.js"], cwd=BIM, stdout=subprocess.DEVNULL, env={  # noqa: S603, S607
            **os.environ, "BIM_PORTA": str(porta), "BIM_API_KEY": CHIAVE, "BIM_MEMORIA_MB": "2048", "BIM_TMP": cls.t.name})  # fmt: skip
        cls.addClassCleanup(cls.node.wait)
        cls.addClassCleanup(cls.node.terminate)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{porta}/healthz", timeout=1).close()  # noqa: S310
                break
            except OSError:
                time.sleep(0.1)
        cls.servizio = _Servizio(f"http://127.0.0.1:{porta}")
        radice = Path(cls.t.name) / "archivio"
        radice.mkdir()
        cls.url = T.URL_ESTERNO or f"sqlite+aiosqlite:///{cls.t.name}/prova.db"
        asyncio.run(T._prepara(cls.url))
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(radice), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        env.start()
        cls.addClassCleanup(env.stop)
        cls.settings = Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="e" + T.SUFFISSO,
                                llm_provider="ollama", llm_model="prova", archivio_dir=cls.t.name, upload_max_mb=5)  # fmt: skip
        cls.app = main.create_app(cls.settings)
        cls.sede = cls._client().get(B + "/sedi", base_url=ENTE).get_json()[0]

    # --- aiuti ----------------------------------------------------------------------------------------------

    def _modello(self, c, titolo):
        return self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": titolo, "sede_id": self.sede["id"]}), 201)["id"]

    def _versione(self, c, modello, elementi, nome="m"):
        dati = elementi if isinstance(elementi, bytes) else scatole(nome, elementi)
        v = self._ok(self._carica(c, modello, dati), 201)
        self._coda()
        d = self._ok(c.get(f"{B}/versioni/{v['id']}", base_url=ENTE))
        self.assertEqual(d["stato"], "pronto", d["errore"])
        return v["id"]

    def _gruppo(self, c, titolo, modelli, *filtri, **k):
        return self._ok(c.post(B + "/gruppi", base_url=ENTE, json={"titolo": titolo, "modelli": modelli, "sede_id": self.sede["id"], "condivisa": True,
            "filtri": [dict(zip(("campo", "op", "valore"), f, strict=True)) for f in filtri], **k}), 201)["id"]  # fmt: skip

    def _controlla(self, c, matrice, **k):
        r = self._ok(c.post(f"{B}/matrici/{matrice}/controlla", base_url=ENTE, json=k), 202)
        self._coda()
        m = self._ok(c.get(f"{B}/matrici/{matrice}", base_url=ENTE))
        for x in m["coppie"]:
            self.assertIsNone((x["controllo"] or {}).get("errore"), x)
        return r, {f"{x['titolo_a']}/{x['titolo_b']}": (x["controllo"] or {}).get("ultimo") for x in m["coppie"]}

    def _get(self, c, p):
        return self._ok(c.get(B + p, base_url=ENTE))

    # --- prove -----------------------------------------------------------------------------------------------

    def test_dal_gruppo_alla_chiusura(self):
        c = self._client()
        arch, imp = self._modello(c, "Architettonico"), self._modello(c, "Impianti")
        a1 = self._versione(c, arch, muri(), "arch")
        i1 = self._versione(c, imp, IMPIANTI, "imp")

        # anteprima: il filtro per proprietà, i locali solo se nominati
        rei = {"campo": "pset.Pset_WallCommon.FireRating", "op": "=", "valore": "REI 120"}
        ant = lambda *f, **k: self._ok(c.post(B + "/gruppi/anteprima", base_url=ENTE, json={"modelli": [arch], "filtri": list(f), **k}))  # noqa: E731
        self.assertEqual((ant(rei)["totale"], ant(rei)["classi"]), (6, [{"classe": "IfcWall", "conteggio": 6}]))
        self.assertEqual(ant()["totale"], 12)
        self.assertEqual(ant({"campo": "classe", "op": "=", "valore": "IfcSpace"})["totale"], 1)
        self.assertEqual(ant(rei, {"campo": "nome", "op": "=", "valore": "Muro 1"}, modo="uno")["totale"], 7)
        self.assertEqual((ant()["modelli"][0]["versione"], ant()["modelli"][0]["numero"]), (a1, 1))
        self._no(c.post(B + "/gruppi/anteprima", base_url=ENTE, json={"modelli": [arch], "filtri": [{"campo": "boh"}]}), 422, "Campo")

        tutti = self._gruppo(c, "Muri", [arch], ("classe", "=", "IfcWall"))
        g120 = self._gruppo(c, "Muri REI 120", [arch], ("pset.Pset_WallCommon.FireRating", "=", "REI 120"))
        tubi = self._gruppo(c, "Tubi", [imp])
        corpo = {"titolo": "Coordinamento", "sede_id": self.sede["id"], "condivisa": True, "tipo": "rigido", "tolleranza_mm": 10, "coppie": [
            {"a": tutti, "b": tubi}, {"a": g120, "b": tubi}, {"a": tubi, "b": tubi}, {"a": tutti, "b": tutti, "tipo": "duplicati"}]}  # fmt: skip
        self._no(c.post(B + "/matrici", base_url=ENTE, json={**corpo, "coppie": [{"a": tubi, "b": tubi, "tipo": "distanza"}]}), 422, "distanza")
        self._no(c.post(B + "/matrici", base_url=ENTE, json={**corpo, "coppie": [{"a": tubi, "b": tutti}, {"a": tutti, "b": tubi}]}), 422, "due volte")
        self._no(c.post(B + "/matrici", base_url=ENTE, json={**corpo, "coppie": [{"a": tubi, "b": "zzz"}]}), 422, "gruppo")
        m = self._ok(c.post(B + "/matrici", base_url=ENTE, json=corpo), 201)
        self.assertEqual([x["controllo"] for x in m["coppie"]], [None] * 4)
        r = self._ok(c.post(f"{B}/matrici/{m['id']}/controlla", base_url=ENTE, json={}), 202)
        self.assertEqual((len(r["verifiche"]), r["saltate"]), (4, []))
        r = self._ok(c.post(f"{B}/matrici/{m['id']}/controlla", base_url=ENTE, json={}), 202)  # premuto due volte
        self.assertEqual((r["verifiche"], {x["motivo"] for x in r["saltate"]}), ([], {"già in coda"}))
        r, celle = self._controlla(c, m["id"])
        numeri = lambda celle: {k: (u["trovati"], u["nuovi"], u["da_guardare"]) for k, u in celle.items()}  # noqa: E731
        self.assertEqual(numeri(celle), {"Muri/Tubi": (14, 14, 14), "Muri REI 120/Tubi": (7, 7, 7), "Tubi/Tubi": (1, 1, 1), "Muri/Muri": (0, 0, 0)})
        # le verifiche delle matrici non riempiono l'elenco della sede
        ids = {u["verifica_id"] for u in celle.values()}
        self.assertFalse(ids & {v["id"] for v in self._get(c, "/verifiche")})
        self.assertTrue(ids <= {v["id"] for v in self._get(c, "/verifiche?matrici=1")})
        self._no(c.delete(f"{B}/gruppi/{tubi}", base_url=ENTE), 409, "Coordinamento")

        # raggruppate per elemento: il tubo T1 con i suoi 12 muri è una cosa sola
        p = f"/verifiche/{celle['Muri/Tubi']['verifica_id']}"
        g = self._get(c, p + "/gruppi?criterio=elemento")["gruppi"]
        self.assertEqual([(x["titolo"], x["conteggio"]) for x in g], [("Tratto di tubazione T1", 12), ("Tratto di tubazione T2", 2)])
        self.assertEqual(g[0]["elemento"]["versione"], i1)
        self.assertEqual([x["titolo"] for x in self._get(c, p + "/gruppi?criterio=piano")["gruppi"]], ["Piano terra"])
        self.assertEqual([x["conteggio"] for x in self._get(c, p + "/gruppi?criterio=vicinanza&distanza_m=0,8")["gruppi"]], [2, 2] + [1] * 10)  # muri a 1 m, tubi a 0,5
        self._no(c.get(B + p + "/gruppi?criterio=vicinanza&distanza_m=x", base_url=ENTE), 422, "numero")

        # UNA segnalazione per il gruppo, con tutte le interferenze legate; ripetuta non ne crea altre
        r = self._ok(c.post(B + p + "/segnalazioni", base_url=ENTE, json={"gruppi": [{"titolo": g[0]["titolo"], "chiavi": g[0]["chiavi"]}]}), 201)
        self.assertEqual((len(r["create"]), len(r["create"][0]["chiavi"]), r["gia_presenti"]), (1, 12, []))
        ripetuta = self._ok(c.post(B + p + "/segnalazioni", base_url=ENTE, json={"gruppi": [{"titolo": "x", "chiavi": g[0]["chiavi"]}]}), 201)
        self.assertEqual((ripetuta["create"], len(ripetuta["gia_presenti"])), ([], 12))
        self._no(c.post(B + p + "/segnalazioni", base_url=ENTE, json={}), 422, "chiavi")
        s = self._get(c, f"/segnalazioni/{r['create'][0]['id']}")
        self.assertEqual((s["titolo"], s["origine"], s["descrizione"].count("Muro")), ("12 interferenze: Tratto di tubazione T1", "clash", 12))
        self.assertEqual(len(s["viste"][0]["components"]["selection"]), 13)
        self.assertEqual(sum(e["segnalazione_id"] == s["id"] for e in self._get(c, p)["esiti"]), 12)
        # stato di un gruppo intero
        self.assertEqual(self._ok(c.put(B + p + "/esiti", base_url=ENTE, json={"chiavi": g[1]["chiavi"], "stato": "accettato", "nota": "foro previsto"}))["aggiornati"], 2)
        self._no(c.put(B + p + "/esiti", base_url=ENTE, json={"chiavi": ["zz"], "stato": "accettato"}), 404)
        self.assertEqual([x["conteggio"] for x in self._get(c, p + "/gruppi?stato=nuovo")["gruppi"]], [12])
        self.assertEqual(self._get(c, f"/matrici/{m['id']}")["coppie"][0]["controllo"]["ultimo"]["da_guardare"], 12)

        # ricontrollo sulla stessa versione: ci sono ancora tutte
        ric = f"/segnalazioni/{s['id']}/ricontrolla"
        self.assertEqual(self._get(c, ric), {"interferenze": 12, "ultimo": None})
        self._ok(c.post(B + ric, base_url=ENTE), 202)
        self.assertEqual(self._get(c, ric)["ultimo"]["stato"], "in_coda")
        self._coda()
        u = self._get(c, ric)["ultimo"]
        self.assertEqual((u["riepilogo"]["presenti"], u["riepilogo"]["versioni_nuove"], u["riepilogo"]["proposta"]), (12, False, None))
        self.assertIn("c'è ancora: si compenetrano di 100 mm", u["esiti"][0]["testo"])

        # versione 2 degli impianti: T1 accorciato (resta su 3 muri), T4 nuovo su un muro
        i2 = self._versione(c, imp, [tubo("T1", -0.5, 2.5, 0), IMPIANTI[1], IMPIANTI[2], tubo("T4", 4.8, 5.4, 0.5)], "imp")
        self._ok(c.post(B + ric, base_url=ENTE), 202)
        self._coda()
        u = self._get(c, ric)["ultimo"]
        self.assertEqual({k: u["riepilogo"][k] for k in ("risolte", "presenti", "assenti", "proposta")}, {"risolte": 9, "presenti": 3, "assenti": 0, "proposta": None})
        self.assertEqual([(x["titolo"], x["da"], x["a"]) for x in u["riepilogo"]["modelli"] if x["da"] != x["a"]], [("Impianti", 1, 2)])
        self.assertEqual({e["b"]["versione"] for e in u["esiti"]}, {i2})
        self.assertNotIn("ricontrollo", {v["tipo"] for v in self._get(c, "/verifiche?matrici=1")})
        self.assertEqual(self._get(c, f"/segnalazioni/{s['id']}")["stato"], s["stato"])  # non si chiude da sola

        # solo ciò che è cambiato: si riprovano T1 e T4; le 2 di T2 si riportano con il loro stato
        r, celle = self._controlla(c, m["id"], cambiate=True)
        self.assertEqual((len(r["verifiche"]), [x["motivo"] for x in r["saltate"]]), (3, ["niente di cambiato dall'ultimo controllo"]))
        u = celle["Muri/Tubi"]
        self.assertEqual((u["trovati"], u["nuovi"], u["spariti"], u["da_guardare"], u["solo_cambiati"], u["parziale"]), (6, 1, 9, 4, True, False))
        v = self._get(c, f"/verifiche/{u['verifica_id']}")
        self.assertEqual((v["riepilogo"]["riprovate"], v["riepilogo"]["riportate"], v["riepilogo"]["elementi_cambiati"]), (4, 2, 2))
        riportate = [e for e in v["esiti"] if e.get("riportata")]
        self.assertEqual({(e["stato"], e["nota"], e["b"]["nome"], e["b"]["versione"]) for e in riportate}, {("accettato", "foro previsto", "T2", i2)})
        id_t2 = next(e["id"] for e in self._get(c, f"/versioni/{i2}/indice")["elementi"] if e["nome"] == "T2")
        self.assertEqual({e["b"]["id"] for e in riportate}, {id_t2})
        # un controllo completo sulle stesse versioni dà le stesse interferenze
        _, celle = self._controlla(c, m["id"])
        w = self._get(c, f"/verifiche/{celle['Muri/Tubi']['verifica_id']}")
        self.assertEqual({e["chiave"]: (e["stato"], e["distanza_mm"]) for e in w["esiti"]}, {e["chiave"]: (e["stato"], e["distanza_mm"]) for e in v["esiti"]})
        self.assertEqual((celle["Muri/Tubi"]["nuovi"], celle["Muri/Tubi"]["spariti"]), (0, 0))
        self.assertEqual(len(self._get(c, f"/matrici/{m['id']}/coppie/{m['coppie'][0]['id']}/controlli")), 3)

        # versione 3: T1 spostato in alto, sopra i muri. Le interferenze della segnalazione non ci sono più
        self._versione(c, imp, [tubo("T1", -0.5, 2.5, 0, 3.5), IMPIANTI[1], IMPIANTI[2]], "imp")
        self._ok(c.post(B + ric, base_url=ENTE), 202)
        self._coda()
        u = self._get(c, ric)["ultimo"]
        self.assertEqual((u["riepilogo"]["risolte"], u["riepilogo"]["proposta"], u["esiti"][0]["testo"]), (12, "chiudi", "non c'è più"))
        # versione 4: T1 non c'è proprio: si dice, e si propone di guardare prima di chiudere
        self._versione(c, imp, [IMPIANTI[1], IMPIANTI[2]], "imp")
        r = self._ok(c.post(f"{B}/verifiche/{w['id']}/ricontrolla", base_url=ENTE, json={"chiavi": [e["chiave"] for e in w["esiti"]]}), 202)
        self._coda()
        u = self._get(c, f"/ricontrolli/{r['id']}")
        self.assertEqual({k: u["riepilogo"][k] for k in ("risolte", "presenti", "assenti", "proposta")}, {"risolte": 0, "presenti": 2, "assenti": 4, "proposta": None})
        self.assertIn("elemento non più presente: Tratto di tubazione T1", {e["testo"] for e in u["esiti"]})
        # modello eliminato: non verificabile, non «risolta»
        self._ok(c.post(B + ric, base_url=ENTE), 202)
        self._coda()
        self.assertEqual(self._get(c, ric)["ultimo"]["riepilogo"]["proposta"], "controlla")
        self.assertEqual(c.delete(f"{B}/modelli/{imp}", base_url=ENTE).status_code, 204)
        self._ok(c.post(B + ric, base_url=ENTE), 202)
        self._coda()
        u = self._get(c, ric)["ultimo"]
        self.assertEqual((u["stato"], u["riepilogo"]["non_verificabili"], u["riepilogo"]["proposta"]), ("pronto", 12, None))
        r = self._ok(c.post(f"{B}/matrici/{m['id']}/controlla", base_url=ENTE, json={"coppie": [m["coppie"][0]["id"]]}), 202)
        self.assertEqual((r["verifiche"], r["saltate"][0]["motivo"]), ([], "nessun modello del gruppo «Tubi» ha una versione pronta"))

    def test_solo_cambiati_verifica_normale_e_avvia_matrice(self):
        c = self._client()
        arch, imp = self._modello(c, "A"), self._modello(c, "I")
        a1, i1 = self._versione(c, arch, muri(), "arch2"), self._versione(c, imp, IMPIANTI, "imp2")
        # il muro 5 spostato di 30 cm; stesso nome, stesse proprietà
        a2 = self._versione(c, arch, muri(sposta=(5, 0.3)), "arch2")
        nuova = {"tipo": "clash", "titolo": "Solo cambiati", "versioni": [a2, i1], "sede_id": self.sede["id"],
                 "parametri": {"gruppi": {"a": {"modelli": [0]}, "b": {"modelli": [1]}}, "tolleranza_mm": 10, "cambiate_da": {a2: a1}}}  # fmt: skip
        v = self._ok(c.post(B + "/verifiche", base_url=ENTE, json=nuova), 201)
        self._no(c.post(B + "/verifiche", base_url=ENTE, json={**nuova, "parametri": {"cambiate_da": {a2: i1}}}), 422, "stesso modello")
        self._no(c.post(B + "/verifiche", base_url=ENTE, json={**nuova, "parametri": {"cambiate_da": {a1: a2}}}), 422, "cambiate_da")
        self._coda()
        d = self._get(c, f"/verifiche/{v['id']}")
        self.assertEqual([(e["a"]["nome"], e["b"]["nome"]) for e in d["esiti"]], [("Muro 5", "T1")], d)
        self.assertEqual((d["riepilogo"]["parziale"], d["riepilogo"]["elementi_cambiati"]), (True, 1))

        muri_, tubi = self._gruppo(c, "M", [arch], ("classe", "contiene", "wall")), self._gruppo(c, "T", [imp])
        m = self._ok(c.post(B + "/matrici", base_url=ENTE, json={"titolo": "X", "coppie": [{"a": muri_, "b": tubi}, {"a": tubi, "b": tubi}]}), 201)

        def avvia(**k):
            async def fai():
                motore = create_async_engine(self.url)
                async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                    ente = await db.scalar(T.select(T.Ente.id).where(T.Ente.codice == "e" + T.SUFFISSO))
                    ids = await C.avvia_matrice(db, ente_id=ente, matrice_id=k.pop("matrice_id", m["id"]), origine="automazione", **k)
                    await db.commit()
                await motore.dispose()
                return ids

            return asyncio.run(fai())

        # come il lavoro delle automazioni: una versione nuova, solo le coppie che la riguardano. Senza un controllo prima è parziale
        ids = avvia(versioni=[a2], cambiate_da={a2: a1})
        self.assertEqual(len(ids), 1)
        self._coda()
        d = self._get(c, f"/verifiche/{ids[0]}")
        self.assertEqual((d["riepilogo"]["trovati"], d["riepilogo"]["parziale"]), (1, True))
        self._ok(c.put(f"{B}/verifiche/{ids[0]}/esiti", base_url=ENTE, json={"chiavi": [d["esiti"][0]["chiave"]], "stato": "ignorato"}))
        # il controllo completo dopo un parziale ne tiene gli stati
        ids = avvia()
        self.assertEqual(len(ids), 2)
        self._coda()
        d = next(x for x in (self._get(c, f"/verifiche/{i}") for i in ids) if x["riepilogo"]["trovati"] > 1)
        self.assertEqual((d["conteggi"], d["riepilogo"]["nuovi"]), ({"nuovo": 13, "ignorato": 1}, 13))
        # versione 3 dei muri, tornata come la 1: cambiate_da dice la 2, da cui parte anche l'ultimo controllo
        a3 = self._versione(c, arch, muri(), "arch3")
        ids = avvia(versioni=[a3], cambiate_da={a3: a2})
        self._coda()
        d = self._get(c, f"/verifiche/{ids[0]}")
        self.assertEqual((d["riepilogo"]["riprovate"], d["riepilogo"]["riportate"], d["riepilogo"]["trovati"], d["conteggi"]), (1, 13, 14, {"nuovo": 13, "ignorato": 1}))
        self.assertEqual({e["a"]["versione"] for e in d["esiti"]}, {a3})
        self.assertEqual(avvia(matrice_id=str(uuid.uuid4())), [])
        self.assertEqual(avvia(versioni=[a3], cambiate_da={a3: a2}), [])  # niente di nuovo dall'ultimo controllo

    def test_ifc_del_servizio(self):
        """clash.ifc e impianto.ifc: l'interferenza nota, e quelle interne a un modello raggruppate per piano."""
        c = self._client()
        s, i = self._modello(c, "Strutture"), self._modello(c, "Tubi")
        self._versione(c, s, (BIM / "tests/ifc/clash.ifc").read_bytes())
        self._versione(c, i, (BIM / "tests/ifc/impianto.ifc").read_bytes())
        travi, tubi, tutto = self._gruppo(c, "Travi", [s], ("classe", "=", "IfcBeam")), self._gruppo(c, "Tubi", [i]), self._gruppo(c, "Tutto", [s])
        m = self._ok(c.post(B + "/matrici", base_url=ENTE, json={"titolo": "IFC", "coppie": [{"a": travi, "b": tubi}, {"a": tutto, "b": tutto}]}), 201)
        _, celle = self._controlla(c, m["id"])
        self.assertEqual([celle["Travi/Tubi"]["trovati"], celle["Tutto/Tutto"]["trovati"]], [1, 5])
        e = self._get(c, f"/verifiche/{celle['Travi/Tubi']['verifica_id']}")["esiti"][0]
        self.assertEqual((e["a"]["nome"], e["b"]["nome"], e["a"]["piano"], e["distanza_mm"]), ("Trave X", "Tubo", "Piano terra", -200))
        g = self._get(c, f"/verifiche/{celle['Tutto/Tutto']['verifica_id']}/gruppi?criterio=piano")["gruppi"]
        self.assertEqual([(x["titolo"], x["conteggio"]) for x in g], [("Piano terra", 4), ("Piano primo", 1)])
        # la stessa coppia con due controlli: i pilastri a 50 mm si vedono solo a distanza; ognuno ha il suo storico
        pilastri = self._gruppo(c, "Pilastri", [s], ("classe", "=", "IfcColumn"))
        m = self._ok(c.post(B + "/matrici", base_url=ENTE, json={"titolo": "Due", "coppie": [
            {"a": pilastri, "b": pilastri}, {"a": pilastri, "b": pilastri, "tipo": "distanza", "distanza_mm": 60}]}), 201)  # fmt: skip
        self._controlla(c, m["id"])
        storici = [self._get(c, f"/matrici/{m['id']}/coppie/{x['id']}/controlli") for x in m["coppie"]]
        self.assertEqual([[v["riepilogo"]["trovati"] for v in x] for x in storici], [[0], [1]])
        # verifica normale con un gruppo salvato da un lato (come la manda il modulo)
        g = self._get(c, "/gruppi")
        g = next(x for x in g if x["id"] == travi)
        v1, v2 = (self._get(c, f"/modelli/{x}")["ultima_versione"]["id"] for x in (s, i))
        v = self._ok(c.post(B + "/verifiche", base_url=ENTE, json={"tipo": "clash", "titolo": "G", "versioni": [v1, v2], "parametri": {"gruppi": {
            "a": {"modelli": [0], "filtro": {"classi": []}, "gruppo_id": g["id"], "titolo": g["titolo"], "filtri": g["filtri"], "modo": g["modo"]},
            "b": {"modelli": [1], "filtro": {"classi": []}}}}}), 201)  # fmt: skip
        self._coda()
        d = self._get(c, f"/verifiche/{v['id']}")
        self.assertEqual((d["riepilogo"]["trovati"], d["riepilogo"]["elementi_a"], d["parametri"]["gruppi"]["a"]["titolo"]), (1, 3, "Travi"))

    def test_permessi(self):
        c, collega, lettore, altro = self._client(), self._client("collega"), self._client("lettore"), self._client(base=ALTRO)
        m = self._modello(c, "P")
        corpo = {"titolo": "Mio", "modelli": [m], "filtri": []}
        g = self._ok(c.post(B + "/gruppi", base_url=ENTE, json=corpo), 201)
        self.assertTrue(g["mia"] and g["modificabile"])
        self.assertEqual(g["titoli_modelli"], ["P"])
        vede = lambda x, base=ENTE: g["id"] in {y["id"] for y in self._ok(x.get(B + "/gruppi", base_url=base))}  # noqa: E731
        self.assertEqual([vede(c), vede(collega), vede(altro, ALTRO)], [True, False, False])
        self._no(collega.patch(f"{B}/gruppi/{g['id']}", base_url=ENTE, json=corpo), 404)
        self._ok(c.patch(f"{B}/gruppi/{g['id']}", base_url=ENTE, json={**corpo, "condivisa": True}))
        self.assertEqual([vede(collega), vede(lettore), vede(altro, ALTRO)], [True, True, False])
        self._no(collega.patch(f"{B}/gruppi/{g['id']}", base_url=ENTE, json=corpo), 403)
        self._no(lettore.post(B + "/gruppi", base_url=ENTE, json=corpo), 403)
        self._no(altro.post(B + "/gruppi", base_url=ALTRO, json=corpo), 422, "modello")
        x = self._ok(c.post(B + "/matrici", base_url=ENTE, json={"titolo": "M", "coppie": [{"a": g["id"], "b": g["id"]}]}), 201)
        self._no(altro.get(f"{B}/matrici/{x['id']}", base_url=ALTRO), 404)
        self._no(collega.post(f"{B}/matrici/{x['id']}/controlla", base_url=ENTE, json={}), 404)
        self._ok(c.patch(f"{B}/matrici/{x['id']}", base_url=ENTE, json={"titolo": "M2", "condivisa": True, "coppie": x["coppie"]}))
        self.assertEqual(self._get(c, f"/matrici/{x['id']}")["coppie"][0]["id"], x["coppie"][0]["id"])
        self._no(lettore.post(f"{B}/matrici/{x['id']}/controlla", base_url=ENTE, json={}), 403)
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "A mano"}), 201)
        self.assertEqual(self._ok(lettore.get(f"{B}/segnalazioni/{s['id']}/ricontrolla", base_url=ENTE)), {"interferenze": 0, "ultimo": None})
        self._no(lettore.post(f"{B}/segnalazioni/{s['id']}/ricontrolla", base_url=ENTE), 403)
        self._no(c.post(f"{B}/segnalazioni/{s['id']}/ricontrolla", base_url=ENTE), 409, "non viene da un controllo")
        self.assertEqual(c.delete(f"{B}/matrici/{x['id']}", base_url=ENTE).status_code, 204)
        self.assertEqual(c.delete(f"{B}/gruppi/{g['id']}", base_url=ENTE).status_code, 204)
        self._no(c.get(f"{B}/matrici/{x['id']}", base_url=ENTE), 404)
        self.assertEqual(len(guid("x")), 22)


if __name__ == "__main__":
    unittest.main()
