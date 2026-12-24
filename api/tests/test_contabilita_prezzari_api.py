"""Contabilità, prezzari via HTTP: importazione, ricerca, confronto, esportazioni, XPWE, nuovi prezzi, permessi (dati inventati).

    cd api/tests && python test_contabilita_prezzari_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.contabilita import prezzari_lettura as L  # noqa: E402
from common.contabilita import xpwe as X  # noqa: E402
from common.tests.test_contabilita_prezzari import foglio  # noqa: E402
from test_patrimonio_api import PASSWORD, prepara_db  # noqa: E402

ENTE, ALTRO = "http://aura.example.it", "http://altro.example.it"
B = "/api/v1/contabilita/prezzari"
TITOLI = ["Codice", "Descrizione", "U.M.", "Prezzo", "Manodopera %", "Capitolo"]
A25 = foglio(TITOLI, ["RER25-A01.001", "Scavo di sbancamento in terra", "mc", 5, 35, "Scavi"], ["RER25-B01.001", "Muratura in mattoni pieni", "mc", 200, 50, "Murature"],
             ["RER25-B01.002", "Tubazione in rame per l'acqua calda", "m", 20, 40, "Impianti"], ["RER25-Z01.001", "Voce tolta", "m", 1, 10, "Impianti"])  # fmt: skip
A26 = foglio(TITOLI, ["RER26-A01.001", "Scavo di sbancamento in terra", "m³", 5.5, 35, "Scavi"], ["RER26-B01.001", "Muratura in mattoni pieni, compresi i ponteggi", "m³", 190, 50, "Murature"],
             ["RER26-B01.002", "Tubazione in rame per l'acqua calda", "m", 20, 40, "Impianti"], ["RER26-C01.001", "Intonaco civile per murature", "m²", 18, 60, "Finiture"])  # fmt: skip


def computo() -> bytes:
    def e(n, codice, testo, um, prezzo):
        return X.VoceElenco(n, codice, descrizione=testo, um=um, prezzi=[Decimal(prezzo), None, None, None, None])

    return X.scrivi(X.DocumentoXpwe(dati_generali={"oggetto": "Lavori di prova"}, elenco=[
        e(1, "RER25-A01.001", "Scavo di sbancamento in terra", "mc", "5"), e(2, "RER25-B01.002", "Tubazione in rame per l'acqua calda", "m", "20"),
        e(3, "NP.01", "Voce non prevista", "cad", "50"), e(4, "RER25-B01.001", "Muratura in mattoni pieni", "mc", "200")],
        voci=[X.VoceComputo(1, 1, Decimal(100), numero=1), X.VoceComputo(2, 2, Decimal(10), numero=2), X.VoceComputo(3, 3, Decimal(2), numero=3)]))  # fmt: skip


class PrezzariApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls.permesso("usa")
        cls.app = create_app(Settings(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
                                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=20))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def permesso(cls, livello: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("contabilita",))
                await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE 'contabilita.%'"), {"p": livello})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def setUp(self):
        self.c = self.accesso(ENTE)

    def accesso(self, base):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", base_url=base, json={"username": "tecnico", "password": PASSWORD}).status_code, 200)
        return c

    def ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.data[:500].decode("utf-8", "replace"))
        return r.get_json() if r.is_json else r.data

    def get(self, percorso, atteso=200, **q):
        return self.ok(self.c.get(B + percorso, base_url=ENTE, query_string=q), atteso)

    def post(self, percorso, corpo, stato=200, **q):
        return self.ok(self.c.post(B + percorso, base_url=ENTE, json=corpo, query_string=q), stato)

    def file(self, percorso, contenuto, nome, stato=200, query=None, conferma=None, **opzioni):
        dati = {"file": (io.BytesIO(contenuto), nome), "opzioni": json.dumps(opzioni)}
        if conferma:
            dati["conferma"] = "1"
        return self.ok(self.c.post(B + percorso, base_url=ENTE, data=dati, query_string=query), stato)

    def contratto(self) -> dict:
        r = self.ok(self.c.get("/api/v1/contabilita/contratti", base_url=ENTE))
        return r["contratti"][0]

    def test_1_importazione_ricerca_confronto(self):
        r = self.file("/importa", A25, "prezzario_2025.xlsx")
        self.assertFalse(r["applicata"])
        self.assertEqual((r["voci"], r["proposta"]["anno"], r["problemi"]), (4, 2025, []))
        self.assertEqual([c["campo"] for c in r["colonne"]], ["codice", "descrizione", "um", "prezzo", "manodopera", "capitolo"])
        self.assertEqual(self.get("")["prezzari"], [])  # l'anteprima non scrive
        # lettura incerta (due colonne di prezzo): si importa solo dopo la conferma dell'utente
        dubbio = foglio(["Codice", "Descrizione", "Prezzo A", "Prezzo B"], *([f"K.{i}", "Cavo unipolare flessibile", i, i + 1] for i in range(1, 9)))
        self.assertTrue(self.file("/importa", dubbio, "d.xlsx")["incerto"])
        self.file("/importa", dubbio, "d.xlsx", 422, conferma=True, dati={"nome": "Dubbio"})
        self.assertEqual(self.get("")["prezzari"], [])
        d = self.file("/importa", dubbio, "d.xlsx", conferma=True, dati={"nome": "Dubbio"}, controllato=True)["prezzario"]
        self.ok(self.c.delete(f"{B}/{d['id']}", base_url=ENTE), 204)
        a = self.file("/importa", A25, "a.xlsx", conferma=True, dati={"nome": "Prezzario 2025", "anno": 2025})["prezzario"]
        b = self.file("/importa", A26, "b.xlsx", conferma=True, dati={"nome": "Prezzario 2026", "anno": 2026})["prezzario"]
        self.assertEqual((a["numero_voci"], a["validita"]["fine"], b["modificabile"]), (4, "2025-12-31", False))
        # ricerca: più parole anche parziali, codice, filtri
        self.assertEqual(self.get("/voci", q="tubazioni rame", prezzario=b["id"])["voci"][0]["codice"], "RER26-B01.002")
        self.assertEqual(self.get("/voci", q="b01.0", prezzario=b["id"])["totale"], 2)
        muri = self.get("/voci", q="muratura", prezzario=b["id"])
        self.assertEqual([v["codice"] for v in muri["voci"]], ["RER26-B01.001", "RER26-C01.001"])  # prima chi comincia con la parola
        self.assertEqual(self.get("/voci", q="100%", prezzario=b["id"])["totale"], 0)
        self.assertEqual(self.get("/voci", capitolo="Scavi", prezzario=b["id"])["totale"], 1)
        self.assertEqual([c["nome"] for c in self.get(f"/{b['id']}/capitoli")["capitoli"]], ["Scavi", "Murature", "Impianti", "Finiture"])
        v = self.get(f"/voci/{self.get('/voci', q='RER26-A01.001')['voci'][0]['id']}")
        self.assertEqual([(x["prezzario"], x["variazione"], x["um_diversa"]) for x in v["altri"]], [("Prezzario 2025", "10.00", False)])
        # confronto
        c = self.get("/confronto", prima=a["id"], dopo=b["id"])
        self.assertEqual({k: n for k, n in c["conteggi"].items() if n}, {"aumentato": 1, "diminuito": 1, "uguale": 1, "nuova": 1, "tolta": 1, "descrizione_diversa": 1})
        self.assertEqual(c["media"], "1.67")
        self.assertEqual(self.get("/confronto", prima=a["id"], dopo=b["id"], stato="nuova")["righe"][0]["dopo"]["codice"], "RER26-C01.001")
        ws = load_workbook(io.BytesIO(self.get("/confronto/esporta", prima=a["id"], dopo=b["id"], formato="xlsx"))).active
        self.assertIn("Confronto tra prezzari", str(ws["A2"].value) + str(ws["A1"].value))
        self.get("/confronto", 422, prima=a["id"], dopo=a["id"])
        type(self).ids = (a["id"], b["id"])

    def test_2_aggiorna_sostituisci_ed_esporta(self):
        _, b = self.ids
        nuovo = foglio(TITOLI, ["RER26-A01.001", "Scavo di sbancamento in terra", "m³", 6, 35, "Scavi"], ["RER26-D01.001", "Voce aggiunta", "m", 3, 10, "Scavi"])
        r = self.file("/importa", nuovo, "n.xlsx", modo="aggiorna", prezzario_id=b)
        self.assertEqual(r["differenze"], {"nuove": 1, "modificate": 1, "uguali": 0, "prezzo_cambiato": 1, "assenti": 3})
        r = self.file("/importa", nuovo, "n.xlsx", modo="aggiorna", prezzario_id=b, conferma=True)
        self.assertEqual((r["fatto"], r["prezzario"]["numero_voci"]), ({"nuove": 1, "modificate": 1, "uguali": 0, "tolte": 0}, 5))
        r = self.file("/importa", A26, "b.xlsx", modo="sostituisci", prezzario_id=b, conferma=True)
        self.assertEqual((r["fatto"]["tolte"], r["prezzario"]["numero_voci"]), (5, 4))
        doc = X.leggi(self.get(f"/{b}/esporta", formato="xpwe"))
        self.assertEqual((doc.tipo, [e.codice for e in doc.elenco]), (X.LISTINO, ["RER26-A01.001", "RER26-B01.001", "RER26-B01.002", "RER26-C01.001"]))
        self.assertEqual(len(X.leggi(self.get(f"/{b}/esporta", formato="xpwe", capitolo="Scavi")).elenco), 1)
        self.assertEqual(self.get(f"/{b}/file"), A26)
        ids = [v["id"] for v in self.get("/voci", prezzario=b)["voci"]][:2]
        for formato in ("xpwe", "xlsx", "csv"):
            self.assertEqual(len(L.leggi(self.post("/voci/esporta", {"ids": ids[::-1]}, formato=formato), f"e.{formato}").voci), 2)
        self.post("/voci/esporta", {"ids": ids}, 422, formato="docx")

    def test_3_xpwe(self):
        _, b = self.ids
        r = self.file("/xpwe/esame", computo(), "c.xpwe", prezzario_id=b)
        s = r["riepilogo"]
        self.assertEqual((s["totale"], s["totale_aggiornato"], s["conteggi"]["assente"], s["voci"]), ("800.00", "850.00", 1, 3))
        self.assertEqual(len(self.file("/xpwe/esame", computo(), "c.xpwe", prezzario_id=b, solo_usate=False)["righe"]), 4)
        doc = X.leggi(self.file("/xpwe/aggiorna", computo(), "c.xpwe", prezzario_id=b, scelte={}))
        self.assertEqual(doc.totale(), Decimal("850.00"))
        self.file("/xpwe/aggiorna", computo(), "c.xpwe", 409, prezzario_id=b, scelte={"1": False})
        self.assertTrue(self.file("/xpwe/rapporto", computo(), "c.xpwe", query={"formato": "xlsx"}, prezzario_id=b).startswith(b"PK"))
        self.file("/xpwe/esame", b"<a/>", "c.xpwe", 422, prezzario_id=b)
        k = self.contratto()
        np = self.post("", {"nome": "Nuovi prezzi", "tipo": "nuovi_prezzi", "contratto_id": k["id"]}, 201)
        self.assertEqual(self.file("/xpwe/nuovi", computo(), "c.xpwe", prezzario_id=b, destinazione_id=np["id"])["aggiunte"], 1)
        self.file("/xpwe/nuovi", computo(), "c.xpwe", 409, prezzario_id=b, destinazione_id=np["id"])
        self.file("/xpwe/nuovi", computo(), "c.xpwe", 409, prezzario_id=b, destinazione_id=b)
        self.post("", {"nome": "Senza contratto", "tipo": "nuovi_prezzi"}, 422)
        type(self).np, type(self).contratto_id = np["id"], k["id"]

    def test_4_analisi_e_voci(self):
        self.assertEqual((self.get("/analisi/parametri")["spese_percento"], self.get("/analisi/parametri")["utile_percento"]), ("16", "10"))
        analisi = {"righe": [{"tipo": "manodopera", "descrizione": "Operaio", "um": "h", "quantita": "0.5", "prezzo": "38.90"},
                             {"tipo": "materiali", "descrizione": "Tubo", "um": "m", "quantita": "1.05", "prezzo": "20"}], "utile_percento": "10"}  # fmt: skip
        self.post("/analisi/calcola", analisi, 422)  # le spese generali si scelgono
        analisi["spese_percento"] = "16"
        self.assertEqual(self.post("/analisi/calcola", analisi)["prezzo"], "51.61")
        dati = {**analisi, "prezzario_id": self.np, "codice": "NP.02", "descrizione": "Tubo posato", "um": "m", "motivazione": "Non presente nel prezzario"}
        v = self.post("/analisi", dati, 201)
        self.assertEqual((v["prezzo"], v["manodopera"], v["analisi"]["spese_percento"]), ("51.61", "37.686", "16"))
        self.post("/analisi", dati, 409)  # codice già presente
        self.assertEqual(self.post("/analisi", {**dati, "voce_id": v["id"], "spese_percento": "15"})["prezzo"], "51.17")
        self.assertEqual(self.get("/analisi/parametri", contratto_id=self.contratto_id)["spese_percento"], "15")
        ws = load_workbook(io.BytesIO(self.get(f"/voci/{v['id']}/analisi/documento", formato="xlsx"))).active
        valori = [c.value for r in ws.iter_rows() for c in r if c.value is not None]
        self.assertTrue(any("BOZZA" in str(x) for x in valori) and "CIG" in valori or "Contratto" in valori)
        self.assertEqual(X.leggi(self.get(f"/{self.np}/esporta", formato="xpwe")).elenco[1].analisi["dati"]["Spese"], "15")
        self.assertEqual(self.file("/importa", A26, "b.xlsx", 409, modo="sostituisci", prezzario_id=self.np, conferma=True)["detail"][:6], "Questo")
        # voci scritte a mano
        n = self.post(f"/{self.np}/voci", {"codice": "NP.03", "descrizione": "Altra voce", "prezzo": "12.5"}, 201)
        r = self.c.put(f"{B}/voci/{n['id']}", base_url=ENTE, json={"codice": "NP.03", "descrizione": "Altra voce", "prezzo": "13"})
        self.assertEqual(self.ok(r)["prezzo"], "13")
        self.assertEqual(self.c.delete(f"{B}/voci/{n['id']}", base_url=ENTE).status_code, 204)
        self.post(f"/{self.ids[1]}/voci", {"codice": "X", "descrizione": "Y"}, 409)

    def test_5_elenco_da_computi(self):
        from common import archivio
        from common.contabilita.modelli import FileXpwe
        from common.models import Ente

        async def scrivi():
            f = archivio.salva(self.cartella.name, computo(), "c.xpwe")
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                ente = (await db.execute(text("SELECT id FROM enti WHERE codice = 'ausl'"))).scalar()
                x = FileXpwe(ente_id=(await db.get(Ente, ente)).id, contratto_id=self.contratto_id, nome_file="c.xpwe", percorso=f.percorso, sha256=f.sha256, dimensione=1)
                db.add(x)
                await db.flush()
                id_ = x.id
                await db.commit()
            await motore.dispose()
            return id_

        id_ = asyncio.run(scrivi())
        self.assertEqual([f["id"] for f in self.get("/file-computi", contratto_id=self.contratto_id)["file"]], [id_])
        r = self.post("/da-file", {"file_id": id_, "solo_usate": True}, 201)
        self.assertEqual((r["prezzario"]["tipo"], r["prezzario"]["numero_voci"]), ("contratto", 3))
        e = self.ok(self.c.post(f"{B}/xpwe/esame", base_url=ENTE, data={"opzioni": json.dumps({"prezzario_id": self.ids[1], "file_id": id_})}))
        self.assertEqual(e["riepilogo"]["totale"], "800.00")

    def test_6_permessi_ed_enti(self):
        a, b = self.ids
        altro = self.accesso(ALTRO)
        self.assertEqual(self.ok(altro.get(B, base_url=ALTRO))["prezzari"], [])
        self.assertEqual(altro.get(f"{B}/{b}/capitoli", base_url=ALTRO).status_code, 404)
        self.assertEqual(self.ok(altro.get(f"{B}/voci", base_url=ALTRO, query_string={"prezzario": b}))["totale"], 0)
        voce = self.get("/voci", prezzario=b)["voci"][0]["id"]
        self.assertEqual(altro.get(f"{B}/voci/{voce}", base_url=ALTRO).status_code, 404)
        self.permesso("mostra")
        try:
            self.get("/voci", q="scavo")
            self.file("/xpwe/esame", computo(), "c.xpwe", prezzario_id=b)
            self.get(f"/{b}/esporta", 403)
            self.file("/importa", A26, "b.xlsx", 403)
            self.file("/xpwe/aggiorna", computo(), "c.xpwe", 403, prezzario_id=b)
            self.assertEqual(self.c.delete(f"{B}/{a}", base_url=ENTE).status_code, 403)
        finally:
            self.permesso("usa")
        self.assertEqual(self.c.delete(f"{B}/{a}", base_url=ENTE).status_code, 204)
        self.assertNotIn(a, [p["id"] for p in self.get("")["prezzari"]])
        self.get("/confronto", 404, prima=a, dopo=b)

    def test_7_validita(self):
        from routers.contabilita_prezzari import validita

        p = SimpleNamespace(valido_dal=None, valido_al=None, anno=2026, tipo="regionale")
        for oggi, stato in ((date(2026, 12, 31), "vigente"), (date(2027, 1, 1), "transitorio"), (date(2027, 6, 30), "transitorio"), (date(2027, 7, 1), "scaduto")):
            self.assertEqual(validita(p, oggi)["stato"], stato)
        p.tipo = "contratto"
        self.assertIsNone(validita(p, date(2030, 1, 1))["stato"])


if __name__ == "__main__":
    unittest.main()
