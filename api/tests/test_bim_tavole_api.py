"""BIM → Tavole via HTTP: serie, fogli con il conflitto di modifica, cartigli, stampe a pezzi, emissioni, confronto, permessi, enti.
    cd api/tests && python test_bim_tavole_api.py
Su un MySQL di prova con le migrazioni eseguite, una sede e un contratto: BIM_TEST_DB=mysql+aiomysql://... (come test_bim_api.py)"""

from __future__ import annotations

import asyncio
import hashlib
import io
import sys
import time
import unittest
import uuid
import zipfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests"), str(RADICE / "common" / "tests")]

import test_bim_api as Base  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_bim_tavole import finestra, linea, pdf  # noqa: E402

import common.bim.modelli_tavole  # noqa: E402,F401 - tabelle in Base.metadata
from common.bim import tavole as T  # noqa: E402

B, ENTE, ALTRO = Base.B + "/tavole", Base.ENTE, Base.ALTRO


class Tavole(Base.BimApi):
    """Riusa la preparazione di test_bim_api (utenti, sedi, archivio), non le sue prove."""

    def setUp(self):
        self.c = self._client()
        self.pdf_dir = Path(self.t.name)

    def chiama(self, metodo, percorso, atteso=200, c=None, base=ENTE, **kw):
        r = getattr(c or self.c, metodo)(B + percorso, base_url=base, **kw)
        self.assertEqual(r.status_code, atteso, r.get_data()[:500])
        return r.get_json() if r.is_json else r

    def serie(self, **altro):
        return self.chiama("post", "/serie", 201, json={"titolo": "Architettonico", "codice": "PE-A", "sede_id": self.sede["id"], "contratto_id": self.contratto[0],
                                                        "campi": {"progettista": "Studio di prova"}, **altro})  # fmt: skip

    def tavola(self, serie, numero=None, **altro):
        return self.chiama("post", f"/serie/{serie['id']}/tavole", 201, json={"titolo": "Pianta piano terra", **({"numero": numero} if numero else {}), **altro})

    def carica(self, stampa, tavola, percorso, foglio_del=None, atteso=200, pezzo=10**9):
        dati = percorso.read_bytes()
        sha = hashlib.sha256(dati).hexdigest()
        for da in range(0, len(dati), pezzo):
            ultimo = da + pezzo >= len(dati)
            r = self.chiama("put", f"/stampe/{stampa['id']}/tavole/{tavola['id']}", atteso if ultimo else 200, data=dati[da : da + pezzo], query_string={
                "da": da, "totale": len(dati), "sha256": sha, "foglio_del": foglio_del or tavola["aggiornato_il"]})  # fmt: skip
        return r

    def pronta(self, stampa, atteso="pronta"):
        for _ in range(100):
            s = self.chiama("get", f"/stampe/{stampa['id']}")
            if s["stato"] != "in_corso":
                self.assertEqual(s["stato"], atteso, s["errore"])
                return s
            time.sleep(0.1)
        self.fail("unione non finita")

    # --------------------------------------------------------------------------------------------------------------

    def test_serie_e_tavole(self):
        s = self.serie()
        self.assertEqual((s["stato"], s["tavole"], s["sede_id"]), ("in_lavorazione", 0, self.sede["id"]))
        t = [self.tavola(s, "A-101"), self.tavola(s), self.tavola(s)]
        self.assertEqual([x["numero"] for x in t], ["A-101", "A-102", "A-103"])
        self.assertEqual(t[0]["contorno"]["valori"]["progettista"], "Studio di prova")
        self.assertEqual(t[0]["contorno"]["valori"]["sede_codice"], self.sede["codice"])
        self.assertEqual(self.chiama("get", f"/{t[2]['id']}")["contorno"]["valori"]["foglio_di"], "3 di 3")
        self.assertEqual(t[0]["contorno"]["cartiglio"]["id"], "aura")
        self.chiama("post", f"/serie/{s['id']}/tavole", 409, json={"titolo": "x", "numero": "a-101"})
        r = self.chiama("post", f"/serie/{s['id']}/ordina", json={"tavole": [t[2]["id"], t[0]["id"], t[1]["id"]]})
        self.assertEqual([x["numero"] for x in r], ["A-103", "A-101", "A-102"])
        self.chiama("post", f"/serie/{s['id']}/ordina", 409, json={"tavole": [t[2]["id"]]})
        d = self.chiama("post", f"/{t[0]['id']}/duplica", 201, json={})
        self.assertEqual((d["numero"], d["titolo"]), ("A-104", "Pianta piano terra (copia)"))
        self.chiama("delete", f"/{t[0]['id']}", 204)
        self.chiama("get", f"/{t[0]['id']}", 404)
        self.tavola(s, "A-101")  # il numero è di nuovo libero
        copia = self.chiama("post", f"/serie/{s['id']}/duplica", 201, json={"titolo": "Copia"})
        self.assertEqual(copia["tavole"], 4)
        self.assertEqual(self.chiama("patch", f"/serie/{copia['id']}", json={"titolo": "Copia 2", "contratto_id": None})["contratto"], None)
        tutte = self.chiama("get", "", query_string={"serie_id": f"{s['id']},{copia['id']}", "q": "terra A-102"})
        self.assertEqual([x["numero"] for x in tutte], ["A-102", "A-102"])
        self.assertTrue(self.chiama("get", "/esporta", query_string={"formato": "xlsx"}).data.startswith(b"PK"))
        self.chiama("delete", f"/serie/{copia['id']}", 204)
        self.chiama("get", f"/serie/{copia['id']}", 404)

    def test_conflitto_e_validazione(self):
        t = self.tavola(self.serie())
        foglio = t["foglio"] | {"campi": {"disegnatore": "à"}}
        self.chiama("patch", f"/{t['id']}", 422, json={"foglio": foglio})  # senza aggiornato_il
        n = self.chiama("patch", f"/{t['id']}", json={"foglio": foglio, "aggiornato_il": t["aggiornato_il"]})
        self.assertNotEqual(n["aggiornato_il"], t["aggiornato_il"])
        r = self.chiama("patch", f"/{t['id']}", 409, json={"foglio": foglio, "aggiornato_il": t["aggiornato_il"]})
        self.assertIn("tecnico", r["detail"])
        self.chiama("patch", f"/{t['id']}", 422, json={"foglio": {**foglio, "finestre": [finestra()]}, "aggiornato_il": n["aggiornato_il"]})  # versione ignota
        self.chiama("patch", f"/{t['id']}", 422, json={"foglio": {**foglio, "cartiglio": "x"}, "aggiornato_il": n["aggiornato_il"]})
        from test_bim_tavole import PNG

        self.chiama("get", f"/{t['id']}/miniatura", 404)
        m = self.chiama("patch", f"/{t['id']}", json={"miniatura": PNG, "aggiornato_il": n["aggiornato_il"]})
        self.assertEqual(m["aggiornato_il"], n["aggiornato_il"])  # la miniatura non è una modifica
        self.assertTrue(self.chiama("get", f"/{t['id']}/miniatura").data.startswith(b"\x89PNG"))

    def test_cartigli(self):
        aura = self.chiama("get", "/cartigli")[0]
        self.assertTrue(aura["di_aura"])
        c = self.chiama("post", "/cartigli", 201, json={"nome": "Dell'ente", "dati": aura["dati"], "predefinito": True})
        self.chiama("post", "/cartigli", 422, json={"nome": "x", "dati": {**aura["dati"], "larga": -1}})
        s = self.serie()
        self.assertEqual(s["cartiglio_id"], c["id"])
        t = self.tavola(s)
        self.assertEqual(t["contorno"]["cartiglio"]["nome"], "Dell'ente")
        self.assertFalse(self.chiama("get", "/cartigli")[0]["predefinito"])
        self.chiama("patch", f"/cartigli/{c['id']}", 409, json={"nome": "y", "aggiornato_il": "2020-01-01T00:00:00"})
        self.chiama("delete", f"/cartigli/{c['id']}", 204)
        self.assertEqual(self.chiama("get", f"/{t['id']}")["contorno"]["cartiglio"]["nome"], "Dell'ente")  # i fogli restano com'erano
        self.chiama("get", "/cartigli/campi")

    def test_emissione_e_revisioni(self):
        s = self.serie()
        a, b = self.tavola(s, "A-1"), self.tavola(s, "A-2")
        x = pdf(self.pdf_dir / "x.pdf", 420, 297, linea(50, 100, 150, 100))
        y = pdf(self.pdf_dir / "y.pdf", 420, 297, linea(50, 100, 150, 100) + "\n" + linea(50, 150, 150, 150))
        em = {"tavole": [a["id"], b["id"]], "scopo": "emissione", "revisione": {"descrizione": "Prima emissione"}}
        self.chiama("post", "/stampe", 422, json={**em, "revisione": None})
        e = self.chiama("post", "/stampe", 201, json=em)
        self.assertEqual([r["indice"] for r in e["tavole"]], ["00", "00"])
        k = self.chiama("get", f"/{a['id']}", query_string={"stampa": e["id"]})["contorno"]
        self.assertEqual((k["valori"]["revisione"], k["revisioni"][-1]["descrizione"]), ("00", "Prima emissione"))
        self.carica(e, a, x, pezzo=200)
        self.chiama("post", "/revisioni", 409, json={"stampa_id": e["id"]})  # manca una tavola: niente a metà
        self.assertEqual(self.chiama("get", f"/{a['id']}/revisioni"), [])
        # la tavola cambia mentre si disegna
        b2 = self.chiama("patch", f"/{b['id']}", json={"titolo": "Pianta primo piano"})
        self.carica(e, b, x, atteso=409)
        self.carica(e, b2, x)
        r = self.chiama("post", "/revisioni", 201, json={"stampa_id": e["id"]})
        self.assertEqual([(i["numero"], i["indice"], i["titolo"]) for i in r], [("A-1", "00", "Pianta piano terra"), ("A-2", "00", "Pianta primo piano")])
        self.chiama("post", "/revisioni", 409, json={"stampa_id": e["id"]})
        f = self.chiama("get", f"/revisioni/{r[0]['id']}/pdf")
        self.assertEqual(f.data, x.read_bytes())
        self.assertTrue(self.chiama("get", f"/revisioni/{r[0]['id']}/immagine").data.startswith(b"\x89PNG"))
        self.assertTrue(self.chiama("get", f"/{a['id']}/miniatura").data.startswith(b"\x89PNG"))
        self.chiama("post", "/stampe", 409, json={**em, "revisione": {"descrizione": "x", "indice": "00"}})
        # la seconda, e il confronto
        e = self.chiama("post", "/stampe", 201, json={**em, "tavole": [a["id"]], "revisione": {"descrizione": "Seconda", "data": "2026-12-26"}})
        self.carica(e, a, y)
        n = self.chiama("post", "/revisioni", 201, json={"stampa_id": e["id"]})[0]
        self.assertEqual((n["indice"], n["data"]), ("01", "2026-12-26"))
        img = self.chiama("get", "/revisioni/confronto", query_string={"prima": r[0]["id"], "dopo": n["id"]})
        self.assertGreater(float(img.headers["X-Diversi"]), 0)
        self.chiama("get", "/revisioni/confronto", 422, query_string={"prima": r[1]["id"], "dopo": n["id"]})
        self.assertEqual([q["indice"] for q in self.chiama("get", f"/{a['id']}/revisioni")], ["01", "00"])
        intera = self.chiama("get", f"/revisioni/{n['id']}")
        self.assertEqual(intera["contorno"]["revisioni"][-1]["indice"], "01")
        # il PDF manomesso si riconosce
        p = next((self.radice / "BIM" / "_tavole" / "revisioni" / a["id"]).glob("001_*.pdf"))
        p.chmod(0o644)
        p.write_bytes(b"%PDF-altro")
        self.chiama("get", f"/revisioni/{r[0]['id']}/pdf", 409)
        # stampa dalle revisioni emesse: senza ridisegnare niente
        g = self.chiama("post", "/stampe", 201, json={"tavole": [b["id"], a["id"]], "sorgente": "emessa", "opzioni": {"formato": "A4", "titolo": "Emesse"}})
        self.assertEqual([q["stato"] for q in g["tavole"]], ["fatta", "fatta"])
        self.chiama("post", f"/stampe/{g['id']}/componi", 202, json={})
        fine = self.pronta(g)
        self.assertEqual((fine["file"][0]["nome"], fine["file"][0]["pagine"]), ("Emesse.pdf", 3))
        self.assertTrue(self.chiama("get", f"/stampe/{g['id']}/file/0").data.startswith(b"%PDF"))
        self.assertIn("A-1", self.chiama("get", f"/stampe/{g['id']}/elenco", query_string={"formato": "csv"}).data.decode("utf-8-sig"))

    def test_non_approvata_solo_dove_manca_l_approvazione(self):
        """La scritta segue l'approvazione della serie: sparisce quando è approvata, torna se una tavola cambia o se si riapre."""
        from pypdf import PdfReader

        s, altra = self.serie(codice="S-APP"), self.serie(codice="S-NO")
        a, b, c = self.tavola(s, "C-1"), self.tavola(s, "C-2"), self.tavola(altra, "C-3")
        disegno = pdf(self.pdf_dir / "app.pdf", 841, 594, linea(50, 100, 150, 100))

        def scritte(**altro) -> list[bool]:
            g = self.chiama("post", "/stampe", 201, json={"tavole": [a["id"], b["id"], c["id"]], "opzioni": {"elenco": False, "non_approvata": True, **altro}})
            for t in (a, b, c):
                self.carica(g, t, disegno)
            self.chiama("post", f"/stampe/{g['id']}/componi", 202, json={})
            self.pronta(g)
            return ["NON APPROVATA" in p.extract_text() for p in PdfReader(io.BytesIO(self.chiama("get", f"/stampe/{g['id']}/file/0").data)).pages]

        def passa(azione, chi=None, **altro):
            r = (chi or self.c).post(f"/api/v1/bim/approvazioni/serie/{s['id']}", base_url=ENTE, json={"azione": azione, **altro})
            self.assertEqual(r.status_code, 200, r.get_data()[:500])
            return r.get_json()

        self.assertEqual(scritte(), [True, True, True])
        self.assertEqual(scritte(non_approvata=False), [False, False, False])
        collega = self._client("collega")
        chi = self.c.get("/api/v1/bim/utenti?per=serie&q=collega", base_url=ENTE).get_json()[0]
        self.assertEqual(passa("manda", approva_id=chi["id"])["stato"], "in_verifica")
        self.assertEqual(scritte(), [True, True, True])  # in verifica non è approvata
        self.assertEqual(passa("approva", collega)["stato"], "approvata")
        self.assertEqual(self.chiama("get", f"/serie/{s['id']}")["stato"], "approvata")
        self.assertEqual(scritte(), [False, False, True])
        intera = self.chiama("get", f"/{b['id']}")
        b = self.chiama("patch", f"/{b['id']}", json={"titolo": "Cambiata", "foglio": intera["foglio"], "aggiornato_il": intera["aggiornato_il"]})
        self.assertEqual(b["stato"], "in_lavorazione")  # l'editor lo legge nella risposta e avvisa
        self.assertEqual(scritte(), [True, True, True])  # un cambio toglie l'approvazione a tutta la serie
        passa("manda", approva_id=chi["id"])
        passa("approva", collega)
        self.assertEqual(scritte(), [False, False, True])
        self.assertEqual(passa("riapri", collega, nota="Da rifare")["stato"], "in_lavorazione")
        self.assertEqual(scritte(), [True, True, True])

    def test_stampa_con_errori_e_ripresa(self):
        s = self.serie(codice="S2")
        tt = [self.tavola(s, f"B-{i}") for i in range(3)]
        x = pdf(self.pdf_dir / "z.pdf", 841, 594, linea(50, 100, 150, 100))
        g = self.chiama("post", "/stampe", 201, json={"tavole": [t["id"] for t in tt], "opzioni": {"uscita": "zip", "nome": "{numero}", "non_approvata": True}})
        self.chiama("post", f"/stampe/{g['id']}/componi", 409, json={"incompleta": True})  # niente è riuscito
        self.carica(g, tt[0], x)
        self.carica(g, tt[1], x)
        self.chiama("post", f"/stampe/{g['id']}/tavole/{tt[2]['id']}/errore", json={"messaggio": "Il modello non si apre"})
        falso = self.pdf_dir / "f.pdf"
        falso.write_bytes(b"ciao")
        self.carica(g, tt[2], falso, atteso=422)
        r = self.chiama("post", f"/stampe/{g['id']}/componi", 409, json={})
        self.assertIn("Mancano 1 tavole su 3: B-2", r["detail"])
        self.chiama("post", f"/stampe/{g['id']}/componi", 202, json={"incompleta": True})
        f = self.pronta(g)["file"][0]
        self.assertEqual(f["nome"], "Tavole_INCOMPLETO.zip")
        with zipfile.ZipFile(io.BytesIO(self.chiama("get", f"/stampe/{g['id']}/file/0").data)) as z:
            self.assertIn("_INCOMPLETO - tavole non riuscite.txt", z.namelist())
            self.assertIn("Il modello non si apre", z.read("_INCOMPLETO - tavole non riuscite.txt").decode("utf-8-sig"))
        self.carica(g, tt[2], x)  # si riprova solo quella
        self.chiama("post", f"/stampe/{g['id']}/componi", 202, json={})
        self.assertEqual(self.pronta(g)["file"][0]["nome"], "Tavole.zip")
        self.assertEqual(self.chiama("get", "/stampe")[0]["riuscite"], 3)
        self.chiama("delete", f"/stampe/{g['id']}", 204)
        self.chiama("get", f"/stampe/{g['id']}/file/0", 404)
        self.chiama("post", "/stampe", 422, json={"tavole": [tt[0]["id"]], "opzioni": {"nome": "{pippo}"}})

    def test_versioni_e_piani(self):
        """Piani e ingombro dall'indice; le tavole passano all'ultima versione pronta del modello."""
        import gzip
        import json

        from bim_finto import indice

        from common.bim.modelli import BimModello, BimVersione

        async def semina():
            m = create_async_engine(self.url)
            async with AsyncSession(m) as s:
                e = (await s.execute(text("SELECT id FROM enti WHERE codice = :c"), {"c": "e" + Base.SUFFISSO})).scalar_one()
                modello = BimModello(id=str(uuid.uuid4()), ente_id=e, sede_id=self.sede["id"], titolo="M")
                s.add(modello)
                await s.flush()
                fuori = []
                for n, stato in ((1, "pronto"), (2, "pronto"), (3, "errore")):
                    v = BimVersione(id=str(uuid.uuid4()), ente_id=e, modello_id=modello.id, numero=n, nome_file="a.ifc", sha256="0" * 64, dimensione=1,
                                    stato=stato, cartella=f"prova/{modello.id}/v{n:02d}")  # fmt: skip
                    s.add(v)
                    fuori.append((v.id, v.cartella))
                await s.commit()
            await m.dispose()
            return fuori

        versioni = asyncio.run(semina())
        for _, cartella in versioni:
            d = self.radice / "BIM" / cartella
            d.mkdir(parents=True)
            (d / "indice.json.gz").write_bytes(gzip.compress(json.dumps(indice()).encode()))
        r = self.chiama("get", "/piani", query_string={"versioni": versioni[0][0]})
        self.assertEqual(r, {"piani": [{"nome": "Terra", "quota": 0}, {"nome": "Primo", "quota": 3}], "riquadro": [0, 0, 0, 5, 5, 3.3]})
        s = self.serie()
        f = {**T.foglio_vuoto("A3"), "finestre": [finestra(versioni=[versioni[0][0]])]}
        t = self.tavola(s, foglio=f)
        self.assertEqual((t["scale"], t["formato"]), ("1:100", "A3"))
        self.assertEqual(self.chiama("post", f"/serie/{s['id']}/aggiorna-modelli", json={}), {"tavole": 1, "versioni": 1})
        self.assertEqual(self.chiama("get", f"/{t['id']}")["foglio"]["finestre"][0]["versioni"], [versioni[1][0]])
        self.assertEqual(self.chiama("post", f"/serie/{s['id']}/aggiorna-modelli", json={})["tavole"], 0)

    def test_permessi_ed_enti(self):
        s = self.serie()
        t = self.tavola(s)
        lettore = self._client("lettore")
        self.chiama("get", f"/{t['id']}", c=lettore)
        self.chiama("get", "/stampe", c=lettore)
        for metodo, percorso in (("post", "/serie"), ("patch", f"/{t['id']}"), ("post", "/stampe"), ("post", "/cartigli"), ("get", "/esporta")):
            self.chiama(metodo, percorso, 403, c=lettore, **({"json": {}} if metodo != "get" else {}))
        altro = self._client(base=ALTRO)
        for p in (f"/{t['id']}", f"/serie/{s['id']}"):
            self.chiama("get", p, 404, c=altro, base=ALTRO)
        g = self.chiama("post", "/stampe", 201, json={"tavole": [t["id"]]})
        collega = self._client("collega")
        self.chiama("post", f"/stampe/{g['id']}/tavole/{t['id']}/errore", 403, c=collega, json={})
        self.chiama("put", f"/stampe/{g['id']}/tavole/{uuid.uuid4()}", 404, data=b"x")

    def test_immutabili(self):
        if not Base.URL_ESTERNO:
            self.skipTest("i trigger ci sono solo su MySQL")
        self.test_emissione_e_revisioni()

        async def prova(sql):
            m = create_async_engine(self.url)
            try:
                async with m.begin() as c:
                    await c.execute(text(sql))
            finally:
                await m.dispose()

        for sql in ("UPDATE bim_tavole_revisioni SET descrizione = 'x'", "DELETE FROM bim_tavole_revisioni"):
            with self.assertRaisesRegex(Exception, "revisioni emesse"):
                asyncio.run(prova(sql))


# le prove di BimApi restano nel loro file
for _nome in [n for n in dir(Base.BimApi) if n.startswith("test_") and n not in Tavole.__dict__]:
    setattr(Tavole, _nome, None)
del Base.BimApi

if __name__ == "__main__":
    assert T
    unittest.main()
