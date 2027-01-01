"""Correzione dei dati IFC da Excel, dal filtro alla versione nuova (api/src/routers/bim_correzioni.py, worker/src/bim_correzioni.py), con il
servizio `bim` vero se c'è; permessi, enti, 409, file sbagliati, controlli che fermano la scrittura.
    cd api/tests && python test_bim_correzioni_api.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bim_api as T  # noqa: E402 - intero: importando la classe se ne ripeterebbero le prove

ALTRO, ENTE, RADICE, B = T.ALTRO, T.ENTE, T.RADICE, T.B

sys.path.append(str(RADICE / "common" / "tests"))
import bim_vero  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.bim.correzioni as K  # noqa: E402

URL = B + "/correzioni"
MURO, PORTA = "0ptC4ay7HORRONSjvYg4sM", "31eBV14YLVHRSNJtuldl1t"
DATI = (RADICE / "bim" / "tests" / "ifc" / "dati.ifc").read_bytes()


def carica_worker(*nomi: str) -> list:
    """I moduli del worker, che fra loro si importano con il nome semplice («bim»)."""
    tutti = ("bim", *nomi)
    prima = {n: sys.modules.get(n) for n in tutti}
    for nome in tutti:
        spec = importlib.util.spec_from_file_location(nome, RADICE / "worker" / "src" / f"{nome}.py")
        sys.modules[nome] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[nome])
    fuori = [sys.modules.pop(n) for n in tutti]
    sys.modules.update({n: m for n, m in prima.items() if m is not None})
    return fuori


WB, W = carica_worker("bim_correzioni")


@unittest.skipUnless(bim_vero.disponibile, bim_vero.PERCHE)
class CorrezioniApi(unittest.TestCase):
    _sql, _client = classmethod(T.BimApi._sql.__func__), classmethod(T.BimApi._client.__func__)
    _ok, _no, _carica = T.BimApi._ok, T.BimApi._no, T.BimApi._carica

    @classmethod
    def setUpClass(cls):
        T.BimApi.setUpClass.__func__(cls)
        cls.vero = bim_vero.ServizioVero().__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.vero.__exit__()
        T.BimApi.tearDownClass.__func__(cls)

    def _coda(self, classe=None, cambia=None) -> None:
        async def giro():
            motore = create_async_engine(self.url)
            for tipo in [classe] if classe else [WB.LavoriBim, W.LavoriCorrezioni]:
                lavori = tipo(async_sessionmaker(motore, expire_on_commit=False), self.settings, self.vero.cliente())
                if cambia:
                    cambia(lavori)
                while await lavori.giro():
                    await lavori.attendi()
                await lavori.cliente.close()
            await motore.dispose()

        asyncio.run(giro())

    def _modello(self, c, titolo="M", dati=DATI) -> tuple[str, str]:
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": titolo, "sede_id": self.sede["id"]}), 201)["id"]
        v = self._ok(self._carica(c, m, dati, nome="muri.ifc"), 201)["id"]
        self._coda()
        return m, v

    def _nuova(self, c, v, colonne=None, **k) -> dict:
        r = self._ok(c.post(URL, base_url=ENTE, json={"versione_id": v, "colonne": colonne or [{"attributo": "Name"}, {"pset": "Pset_WallCommon", "nome": "FireRating"}], **k}), 201)
        self._coda()
        return self._ok(c.get(f"{URL}/{r['id']}", base_url=ENTE))

    def _compila(self, c, id_, celle: dict, stato=200):
        """celle: {(guid, intestazione): valore}"""
        r = c.get(f"{URL}/{id_}/excel", base_url=ENTE)
        self.assertEqual(r.status_code, 200)
        libro = load_workbook(io.BytesIO(r.data))
        f = libro[K.NOME_FOGLIO]
        testa = [x.value for x in f[1]]
        for (guid, campo), v in celle.items():
            if campo not in testa:
                testa.append(campo)
                f.cell(1, len(testa), campo)
            next(r for r in f.iter_rows(min_row=2) if r[0].value == guid)[0].offset(0, testa.index(campo)).value = v
        u = io.BytesIO()
        libro.save(u)
        return self._ok(c.post(f"{URL}/{id_}/excel", base_url=ENTE, data={"file": (io.BytesIO(u.getvalue()), "x.xlsx")}), stato)

    def test_giro_completo(self):
        c, let = self._client(), self._client("lettore")
        m, v = self._modello(c, "Architettonico")
        prima = c.get(f"{B}/versioni/{v}/ifc", base_url=ENTE).data
        x = self._nuova(c, v, titolo="Muri", filtri=[{"campo": "classe", "op": "=", "valore": "IfcWall"}, {"campo": "classe", "op": "=", "valore": "IfcDoor"}], modo="uno")
        self.assertEqual((x["fase"], x["stato"], x["elementi"], x["numero"], x["modello"], x["superata"]), ("da_compilare", "pronto", 2, 1, "Architettonico", False))
        self._no(c.get(f"{URL}/{x['id']}/righe", base_url=ENTE), 409, "non è ancora stato ricaricato")
        self._no(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"]}), 409, "ricarica")
        x = self._compila(c, x["id"], {(MURO, "Nome [Name]"): "Parete è l'1", (MURO, "Pset_WallCommon.FireRating"): None, (PORTA, "Gestione.Reparto"): "R1", (PORTA, "Pset_WallCommon.FireRating"): 60})
        self.assertEqual((x["fase"], x["riepilogo"]["cambiano"], x["riepilogo"]["svuotate"], x["riepilogo"]["errori"]), ("anteprima", 3, 1, 0))
        r = self._ok(let.get(f"{URL}/{x['id']}/righe?esito=cambia&q=parete", base_url=ENTE))
        self.assertEqual(r["totale"], 0)
        r = self._ok(let.get(f"{URL}/{x['id']}/righe?q=muro", base_url=ENTE))
        self.assertEqual([(y["prima"], y["dopo"], y["esito"]) for y in r["righe"]], [("Muro 1", "Parete è l'1", "cambia"), ("REI 120", None, "svuota")])
        self.assertIn("cella svuotata", c.get(f"{URL}/{x['id']}/righe/esporta?formato=csv", base_url=ENTE).get_data(as_text=True))
        # permessi, altro ente, revisione
        for metodo, percorso, corpo in (("post", "", {}), ("post", "/da-codici", {}), ("get", f"/{x['id']}/excel", None), ("post", f"/{x['id']}/excel", {}),
                                        ("post", f"/{x['id']}/conferma", {}), ("delete", f"/{x['id']}", None), ("get", f"/{x['id']}/righe/esporta", None), ("post", f"/{x['id']}/riprova", {})):  # fmt: skip
            self._no(getattr(let, metodo)(URL + percorso, base_url=ENTE, json=corpo), 403)
        self._no(self._client(base=ALTRO).get(f"{URL}/{x['id']}", base_url=ALTRO), 404)
        self._no(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"] - 1}), 409, "anteprima è cambiata")
        y = self._ok(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"], "nota": "Dopo il sopralluogo"}))
        self.assertEqual((y["fase"], y["stato"]), ("scrittura", "in_coda"))
        self._no(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": y["revisione"]}), 409, "in preparazione")
        self._coda()
        y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
        self.assertEqual((y["fase"], y["stato"], y["errore"], y["numero_nuovo"], y["esito"]["valori"]), ("fatta", "pronto", None, 2, 3))
        versioni = self._ok(c.get(f"{B}/modelli/{m}", base_url=ENTE))["versioni"]
        nuova = versioni[0]
        self.assertEqual((nuova["numero"], nuova["stato"], nuova["nome_file"], nuova["creato_da"]), (2, "pronto", "muri_corretto.ifc", "tecnico"))
        self.assertIn("3 valori di 2 elementi", nuova["nota"])
        self.assertIn("Dopo il sopralluogo", nuova["nota"])
        # l'originale non si tocca; la versione nuova ha i valori, la cella svuotata non ha cancellato niente
        self.assertEqual(c.get(f"{B}/versioni/{v}/ifc", base_url=ENTE).data, prima)
        e = {z["guid"]: z for z in self._ok(c.get(f"{B}/versioni/{nuova['id']}/indice", base_url=ENTE))["elementi"]}
        self.assertEqual((e[MURO]["nome"], e[MURO]["pset"]["Pset_WallCommon"]["FireRating"]), ("Parete è l'1", "REI 120"))
        self.assertEqual((e[PORTA]["pset"]["Gestione"], e[PORTA]["pset"]["Pset_WallCommon"]), ({"Reparto": "R1"}, {"FireRating": "60"}))
        self.assertGreater(len(c.get(f"{B}/versioni/{nuova['id']}/frag", base_url=ENTE).data), 1000)
        # niente cartelle a metà
        cartella = self.radice / "BIM" / self.sede["codice"] / m
        self.assertEqual(sorted(p.name for p in cartella.iterdir()), ["v01", "v02"])
        self._no(c.post(f"{URL}/{x['id']}/excel", base_url=ENTE, data={"file": (io.BytesIO(b"x"), "x.xlsx")}), 409, "già diventata")
        self._no(c.post(URL, base_url=ENTE, json={"versione_id": v, "colonne": [{"attributo": "Name"}]}), 409, "versione 2")
        self.assertEqual([z["id"] for z in self._ok(let.get(f"{URL}?sede_id={self.sede['id']}&modello_id={m}", base_url=ENTE))], [x["id"]])
        self.assertEqual(c.delete(f"{URL}/{x['id']}", base_url=ENTE).status_code, 204)
        self._no(c.get(f"{URL}/{x['id']}", base_url=ENTE), 404)

    def test_svuota_per_scelta(self):
        c = self._client()
        _, v = self._modello(c)
        x = self._nuova(c, v, guid=[MURO])
        self.assertEqual(x["elementi"], 1)
        x = self._compila(c, x["id"], {(MURO, "Pset_WallCommon.FireRating"): None})
        self._no(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"]}), 422, "non cancellano niente")
        self._ok(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"], "svuota": True}))
        self._coda()
        y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
        self.assertEqual((y["fase"], y["errore"]), ("fatta", None))
        e = next(z for z in self._ok(c.get(f"{B}/versioni/{y['versione_nuova_id']}/indice", base_url=ENTE))["elementi"] if z["guid"] == MURO)
        self.assertIsNone(e["pset"]["Pset_WallCommon"]["FireRating"])

    def test_richieste_sbagliate(self):
        c = self._client()
        _, v = self._modello(c)
        for corpo, stato, parola in (({"colonne": []}, 422, "almeno una colonna"), ({"colonne": [{"attributo": "GlobalId"}]}, 422, "GlobalId"),
                                     ({"colonne": [{"attributo": "Name"}], "filtri": [{"campo": "classe", "op": "=", "valore": "IfcRoof"}]}, 422, "Nessun elemento"),
                                     ({"colonne": [{"attributo": "Name"}], "filtri": [{"campo": "boh"}]}, 422, "Campo sconosciuto"), ({"colonne": [{"attributo": "Name"}], "versione_id": "x"}, 404, "")):  # fmt: skip
            self._no(c.post(URL, base_url=ENTE, json={"versione_id": v, **corpo}), stato, parola)
        x = self._ok(c.post(URL, base_url=ENTE, json={"versione_id": v, "campi": ["codice", "piano", "pset.Pset_WallCommon.IsExternal"]}), 201)
        self.assertEqual(x["richiesta"]["colonne"], [{"attributo": "Tag"}, {"pset": "Pset_WallCommon", "nome": "IsExternal", "tipo": None}])
        self._no(c.get(f"{URL}/{x['id']}/excel", base_url=ENTE), 409, "sta ancora leggendo")
        self._coda()
        manda = lambda dati, nome: c.post(f"{URL}/{x['id']}/excel", base_url=ENTE, data={"file": (io.BytesIO(dati), nome)})  # noqa: E731
        self._no(manda(b"x", "x.csv"), 422, "Excel")
        self._no(manda(b"x", "x.xlsx"), 422, "leggibile")
        self._no(c.post(f"{URL}/{x['id']}/excel", base_url=ENTE, data={}), 422, "File mancante")
        self._no(c.post(f"{URL}/{x['id']}/riprova", base_url=ENTE), 409, "niente da riprovare")

    def _compilata(self, c, v) -> dict:
        x = self._nuova(c, v)
        return self._compila(c, x["id"], {(MURO, "Nome [Name]"): "Nuovo"})

    def _confermata(self, c, v, x=None) -> dict:
        x = x or self._compilata(c, v)
        return self._ok(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": x["revisione"]}))

    def test_differenza_non_chiesta_ferma_tutto(self):
        """Il servizio scrive bene; qui si finge che nella conversione sia cambiato altro, o che un valore non sia stato scritto."""
        c = self._client()
        m, v = self._modello(c)
        for falso, parola in (("confronta", "cose non chieste"), ("leggi_dati", "non sono quelli chiesti")):
            x = self._confermata(c, v)

            def cambia(lavori, falso=falso):
                vera = getattr(lavori.cliente, falso)

                async def altra(*a):
                    r = await vera(*a)
                    if falso == "confronta":
                        r["modificati"].append({"guid": PORTA, "classe": "IfcDoor", "nome": "Porta 1", "modifiche": [{"campo": "box"}]})
                    else:
                        r["elementi"][MURO]["attributi"]["Name"] = "altro"
                    return r

                setattr(lavori.cliente, falso, altra)

            self._coda(W.LavoriCorrezioni, cambia)
            y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
            self.assertEqual((y["fase"], y["stato"], y["versione_nuova_id"]), ("scrittura", "errore", None))
            self.assertIn(parola, y["errore"])
            self.assertEqual(len(self._ok(c.get(f"{B}/modelli/{m}", base_url=ENTE))["versioni"]), 1)
            self.assertEqual([p.name for p in (self.radice / "BIM" / self.sede["codice"] / m).iterdir()], ["v01"])
        # dopo l'errore si può riprovare, e questa volta va
        self._ok(c.post(f"{URL}/{y['id']}/riprova", base_url=ENTE))
        self._coda()
        self.assertEqual(self._ok(c.get(f"{URL}/{y['id']}", base_url=ENTE))["fase"], "fatta")

    def test_versione_nuova_nel_frattempo_ed_eliminazione(self):
        c = self._client()
        m, v = self._modello(c)
        x, z = [self._confermata(c, v, x) for x in [self._compilata(c, v), self._compilata(c, v)]]
        self.assertEqual(c.delete(f"{URL}/{z['id']}", base_url=ENTE).status_code, 204)
        self._ok(self._carica(c, m, DATI.replace(b"'Porta 1'", b"'Porta 9'"), nome="muri2.ifc"), 201)
        self._coda()
        y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
        self.assertEqual((y["stato"], y["superata"]), ("errore", True))
        self.assertIn("versione 2", y["errore"])
        self.assertEqual(len(self._ok(c.get(f"{B}/modelli/{m}", base_url=ENTE))["versioni"]), 2)
        self._no(c.post(f"{URL}/{x['id']}/riprova", base_url=ENTE), 409, "versione 2")

    def test_dopo_una_versione_non_convertita(self):
        """Una versione 2 andata in errore non ferma la correzione della 1; il numero nuovo è 3."""
        c = self._client()
        m, v = self._modello(c)
        self._ok(self._carica(c, m, b"ISO-10303-21;\nrovinato", nome="rotto.ifc"), 201)
        self._coda()
        self.assertEqual([x["stato"] for x in self._ok(c.get(f"{B}/modelli/{m}", base_url=ENTE))["versioni"]], ["errore", "pronto"])
        x = self._confermata(c, v)
        self.assertFalse(x["superata"])
        self._coda()
        y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
        self.assertEqual((y["fase"], y["errore"], y["numero_nuovo"]), ("fatta", None, 3))

    def test_indice_di_un_altra_versione_della_libreria(self):
        """L'indice di partenza vecchio si rifà: le sue differenze non sono della correzione."""
        c = self._client()
        _, v = self._modello(c)
        x = self._confermata(c, v)
        self._sql(f"UPDATE bim_versioni SET componenti = '{{\"web-ifc\": \"0.0.1\"}}' WHERE id = '{v}'")
        conversioni = []

        def cambia(lavori):
            vera = lavori.cliente.converti

            async def conta(ifc, uscita):
                conversioni.append(ifc.name)
                return await vera(ifc, uscita)

            lavori.cliente.converti = conta

        self._coda(W.LavoriCorrezioni, cambia)
        self.assertEqual(conversioni, ["corretto.ifc", "originale.ifc"])
        self.assertEqual(self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))["fase"], "fatta")

    def test_da_codici(self):
        c = self._client()
        _, v = self._modello(c)
        self._no(c.post(URL + "/da-codici", base_url=ENTE, json={"versione_id": v}), 422, "Formati")
        formato = {"nome": "Asset", "segmenti": [{"nome": "Lettera", "regola": "lettere", "minimo": 1, "massimo": 1, "separatori": "-"}, {"nome": "Numero", "regola": "cifre", "minimo": 3, "massimo": 3}]}
        base = {"formati": ["Asset"], "parte": "tutto", "obbligatorio": True, "unico": "no", "tipo": "asset"}
        self._ok(c.put(B + "/codici", base_url=ENTE, json={"config": {"formati": [formato], "piani": [], "regole": [
            {"classi": ["IfcWall"], "campo": "codice", **base}, {"classi": ["IfcDoor"], "campo": "pset.Gestione.Codice", **base}, {"classi": ["IfcFurniture"], "campo": "tipo", **base}]}}))  # fmt: skip
        x = self._ok(c.post(URL + "/da-codici", base_url=ENTE, json={"versione_id": v}), 201)
        # il muro ha un codice giusto (M-001); l'armadio ha il codice nel nome del tipo, che da qui non si cambia
        self.assertEqual((x["origine"], x["elementi"], x["richiesta"]["non_modificabili"], x["richiesta"]["colonne"]), ("codici", 1, 1, [{"pset": "Gestione", "nome": "Codice", "tipo": None}]))
        self._coda()
        f = load_workbook(io.BytesIO(c.get(f"{URL}/{x['id']}/excel", base_url=ENTE).data))[K.NOME_FOGLIO]
        self.assertEqual([y.value for y in f[1]], ["GUID", "Classe", "Elemento", "Piano", "Problema", "Gestione.Codice"])
        self.assertIn("codice mancante", f["E2"].value)
        y = self._compila(c, x["id"], {(PORTA, "Gestione.Codice"): "P-001"})
        self._ok(c.post(f"{URL}/{x['id']}/conferma", base_url=ENTE, json={"revisione": y["revisione"]}))
        self._coda()
        y = self._ok(c.get(f"{URL}/{x['id']}", base_url=ENTE))
        self.assertEqual((y["fase"], y["errore"]), ("fatta", None))
        self._no(c.post(URL + "/da-codici", base_url=ENTE, json={"versione_id": y["versione_nuova_id"]}), 409, "non si modifica")


if __name__ == "__main__":
    unittest.main()
