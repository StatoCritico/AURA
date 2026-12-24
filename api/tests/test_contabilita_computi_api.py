"""Contabilità via HTTP: file XPWE, SAL, prospetti, confronti, certificati (23/12/2026), sul campione di NocoBase in SQLite.

    cd api/tests && python test_contabilita_computi_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.contabilita import xpwe as X  # noqa: E402
from common.tests.test_contabilita_computi import documento  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

K = "/api/v1/contabilita"
CONTRATTO = 1
COMPUTO = X.scrivi(documento([("A1", "1000", "50", "Opere", date(2026, 1, 10), "40", 0), ("A2", "500", "100", "Impianti", date(2026, 1, 10), "20", 0),
                              ("S1", "1", "5000", "Sicurezza", date(2026, 1, 10), None, X.SICUREZZA)], X.COMPUTO))  # fmt: skip
LAVORI = X.scrivi(documento([("A1", "400", "50", "Opere", date(2026, 3, 1), "40", 0), ("A2", "100", "100", "Impianti", date(2026, 3, 5), "20", 0),
                             ("S1", "0.5", "5000", "Sicurezza", date(2026, 3, 5), None, X.SICUREZZA), ("A1", "500", "50", "Opere", date(2026, 5, 1), "40", 0),
                             ("N1", "10", "20", "Opere", date(2026, 5, 2), None, 0)]))  # fmt: skip


class ContabilitaLavori(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        base = Path(cls.cartella.name)
        cls.url = f"sqlite+aiosqlite:///{base}/prova.db"
        prepara_db(cls.url)
        cls.permesso("usa")
        cls.archivio = base / "CONTRATTI"
        cls.archivio.mkdir()
        cls.env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(cls.archivio)})
        cls.env.start()
        cls.app = create_app(Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=str(base / "app"), upload_max_mb=2,
        ))  # fmt: skip
        cls.sql("UPDATE contratti SET importo = 95000 WHERE id = 1")

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    @classmethod
    def sql(cls, comando: str, **valori):
        async def esegui():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                r = await c.execute(text(comando), valori)
                righe = r.all() if r.returns_rows else None
            await motore.dispose()
            return righe

        return asyncio.run(esegui())

    @classmethod
    def permesso(cls, livello: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("contabilita",))
                await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE 'contabilita%'"), {"p": livello})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def setUp(self):
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def ok(self, metodo: str, percorso: str, stato=200, **altro):
        r = getattr(self.c, metodo)(K + percorso, base_url=ENTE, **altro)
        self.assertEqual(r.status_code, stato, r.get_data()[:500].decode(errors="replace"))
        return r.get_json() if r.is_json else r.get_data()

    def carica(self, contenuto: bytes, nome: str, stato=200, **campi):
        return self.ok("post", "/file", stato, data={"file": (io.BytesIO(contenuto), nome), **campi})

    def test_1_file(self):
        r = self.carica(COMPUTO, "computo.xpwe", contratto_id=1, totale_atteso="105.000,00")
        self.assertEqual((r["tipo"], r["riepilogo"]["totale"], r["confronto"]["uguale"], r["salvato"]), ("computo", "105000.00", True, False))
        self.assertEqual(self.ok("get", "/lavori?contratto_id=1")["file"], [])
        self.carica(COMPUTO, "computo.xpwe", 201, contratto_id=1, conferma=1, titolo="Computo di contratto", data_documento="2026-01-10")
        self.carica(COMPUTO, "computo.xpwe", 409, contratto_id=1, conferma=1)
        r = self.carica(LAVORI, "contabilità.xpwe", 201, contratto_id=1, conferma=1)
        f = r["file"]["id"]
        self.assertEqual((r["tipo"], r["file"]["totale"]), ("contabilita", "57700.00"))
        self.assertIn("nuova", {a["controllo"] for a in r["avvisi"]})
        self.carica(b"non xml", "x.xpwe", 422, contratto_id=1)
        self.carica(b"x" * (2 * 1024 * 1024 + 1), "x.xpwe", 413, contratto_id=1)
        v = self.ok("get", f"/file/{f}/voci?categoria=Opere&q=a1")
        self.assertEqual((v["totale_voci"], v["importo"], v["voci"][0]["quantita"]), (2, "45000.00", "400"))
        self.assertEqual(self.ok("get", f"/file/{f}/voci?dal=2026-05-01")["totale_voci"], 2)
        self.assertEqual(self.ok("get", f"/file/{f}/progressivi")["voci"][2]["progressivo"], "32500.00")
        self.assertEqual(self.ok("get", f"/file/{f}/voci/4")["misure"][0]["quantita"], "500.00")
        self.ok("get", f"/file/{f}/voci/99", 404)
        self.assertEqual(self.ok("get", f"/file/{f}/originale"), LAVORI)
        rifatto = X.leggi(self.ok("get", f"/file/{f}/esporta?formato=xpwe&categoria=Opere"))
        self.assertEqual((len(rifatto.voci), rifatto.totale()), (3, D("45200.00")))
        self.assertIn("Lavorazione A1", self.ok("get", f"/file/{f}/esporta?formato=csv").decode("utf-8-sig"))
        self.assertEqual(load_workbook(io.BytesIO(self.ok("get", f"/file/{f}/esporta?formato=xlsx"))).sheetnames, ["Voci"])
        for nome in ("libretto", "registro", "sommario", "elenco_prezzi", "computo", "situazione", "manodopera"):
            self.assertEqual(self.ok("get", f"/file/{f}/documenti/{nome}?formato=xlsx")[:2], b"PK")
        self.assertEqual(self.ok("put", f"/file/{f}", json={"titolo": "Lavori"})["titolo"], "Lavori")
        senza = self.carica(LAVORI, "libero.xpwe", 201, conferma=1)["file"]["id"]  # senza contratto
        self.assertEqual([x["id"] for x in self.ok("get", "/lavori")["file"]], [senza])
        self.ok("delete", f"/file/{senza}", 204)
        self.ok("get", f"/file/{senza}", 404)

    def _sal(self, file_id, numero, fino, stato=201, **altro):
        criterio = {"modo": "voci", "fino_voce": fino, "prezzi_ribassati": False, "sicurezza": {"flag": True}, "aliquota": "22", **altro}
        return self.ok("post", "/sal", stato, json={"contratto_id": 1, "numero": numero, "data": f"2026-0{numero * 2 + 1}-31", "file_id": file_id, "ribasso": "10", "criterio": criterio})

    def test_2_sal_e_certificati(self):
        lavori = self.ok("get", "/lavori?contratto_id=1")
        f = next(x["id"] for x in lavori["file"] if x["tipo"] == "contabilita")
        computo = next(x["id"] for x in lavori["file"] if x["tipo"] == "computo")
        self._sal(f, 1, 3, 422, prezzi_ribassati=None)
        # SAL 1: 30000 - 10% + 2500 = 29500; SAL 2: 55200 - 5520 + 2500 = 52180
        s1 = self._sal(f, 1, 3, totale_stampa="32500")
        self.assertEqual((s1["totale"], s1["criterio"]["riscontro"]["uguale"]), ("29500.00", True))
        self._sal(f, 1, 3, 409)
        s2 = self._sal(f, 2, 5)
        self.assertEqual(s2["totale"], "52180.00")
        self.assertIn("riscontro", {a["controllo"] for a in s2["avvisi"]})
        self.ok("delete", f"/file/{f}", 409)

        proposta = self.ok("get", "/certificati?contratto_id=1")["proposta"]
        self.assertEqual((proposta["numero"], proposta["sal_id"]), (1, s2["id"]))
        scelte = {**proposta["scelte"], "anticipazione": {"importo": "19000", "modo": "proporzionale"}}
        dati = {"sal_id": s1["id"], "numero": 1, "data": "2026-04-02", "scelte": scelte}
        # ritenuta 147,50; recupero 19000 x 29500 / 95000 = 5900; credito 23452,50
        k = self.ok("post", "/certificati/calcola", json=dati)["calcolo"]
        self.assertEqual((k["ritenuta"], k["recupero"], k["credito"], k["iva"]), ("147.50", "5900.00", "23452.50", "5159.55"))
        c1 = self.ok("post", "/certificati", 201, json=dati)
        self.ok("post", "/certificati", 409, json=dati)
        self.ok("delete", f"/sal/{s1['id']}", 409)
        self.assertEqual(self.ok("post", f"/certificati/{c1['id']}/emetti")["stato"], "emesso")
        self.ok("put", f"/certificati/{c1['id']}", 409, json=dati)
        self.ok("put", f"/sal/{s1['id']}", 409, json={"contratto_id": 1, "numero": 1, "file_id": f, "ribasso": "0", "criterio": {"modo": "tutto", "prezzi_ribassati": False}})
        proposta = self.ok("get", "/certificati?contratto_id=1")["proposta"]
        self.assertEqual((proposta["numero"], proposta["sal_id"], proposta["scelte"]["anticipazione"]["importo"]), (2, s2["id"], "19000"))
        # ritenuta 260,90; recupero 10436; 52180 - 260,90 - 10436 - 23452,50 = 18030,60
        c2 = self.ok("post", "/certificati", 201, json={"sal_id": s2["id"], "numero": 2, "data": "2026-06-05", "scelte": proposta["scelte"]})
        self.assertEqual((c2["importo"], c2["iva"], c2["recupero_anticipazione"] if "recupero_anticipazione" in c2 else c2["calcolo"]["recupero"]), ("18030.60", "3966.73", "10436.00"))
        self.assertTrue(any("stampa di PriMus" in a for a in c2["calcolo"]["avvisi"]))
        self.ok("post", f"/certificati/{c2['id']}/emetti")
        self.ok("post", f"/certificati/{c1['id']}/annulla", 409, json={"motivo": "prova"})
        a = self.ok("get", "/avanzamento?contratto_id=1")
        self.assertEqual((a["progressivo"], a["certificato"], a["residuo"], len(a["certificati"])), ("52180.00", "41483.10", "42820.00", 2))
        self.assertEqual(self.ok("post", f"/certificati/{c2['id']}/annulla", json={"motivo": "Errore di data"})["stato"], "annullato")
        self.assertEqual(self.ok("get", "/avanzamento?contratto_id=1")["certificato"], "23452.50")
        self.assertEqual(self.ok("get", "/certificati?contratto_id=1")["proposta"]["numero"], 2)
        # dopo una variante vale l'importo aggiornato, anche se il certificato di prima ne aveva un altro
        [(ente,)] = self.sql("SELECT ente_id FROM contab_certificati LIMIT 1")
        for n, (fase, importo) in enumerate((("affidamento", 95000), ("variante", 101000)), 1):
            self.sql("INSERT INTO quadri_economici (id, ente_id, contratto_id, versione, nome, tipo, fase, vigente, created_at, updated_at) "
                     "VALUES (:i, :e, 1, :n, 'Prova', 'lavori', :f, :v, '2026-07-01', '2026-07-01')", i=f"q{n}", e=ente, n=n, f=fase, v=n == 2)  # fmt: skip
            self.sql("INSERT INTO quadri_voci (id, quadro_id, codice, sezione, descrizione, importo, contrattuale, ordine) "
                     "VALUES (:i, :q, 'A1', 'A', 'Lavori', :x, 1, 1)", i=f"v{n}", q=f"q{n}", x=importo)  # fmt: skip
        r = self.ok("get", "/certificati?contratto_id=1")
        self.assertEqual((r["importo"], r["proposta"]["scelte"]["importo_contratto"]), ("101000.00", None))
        self.sql("DELETE FROM quadri_voci")
        self.sql("DELETE FROM quadri_economici")
        valori = self.ok("get", f"/certificati/{c1['id']}/valori")
        self.assertIn("Credito, IVA esclusa\t23.452,50", valori["testo"])
        self.assertIn("Importo cumulato, IVA esclusa\t29.500,00", valori["testo_sa1"])

        # documenti, fascicolo e cartella del contratto
        for nome in ("sal", "libretto", "registro", "sommario", "situazione", "manodopera", "conto_finale"):
            self.assertEqual(self.ok("get", f"/sal/{s1['id']}/documenti/{nome}?formato=xlsx")[:2], b"PK")
        with zipfile.ZipFile(io.BytesIO(self.ok("get", f"/sal/{s1['id']}/fascicolo?formato=xlsx"))) as z:
            self.assertEqual(len(z.namelist()), 9)
        self.ok("post", f"/certificati/{c1['id']}/archivia?formato=xlsx", 409)  # la cartella non c'è
        relativa = self.sql("SELECT percorso_cartella, codice FROM contratti WHERE id = 1")[0]
        import common.atti_aura as aa

        cartella = self.archivio / (aa.relativa_contratti(relativa[0]) or "x") / "49_Contab"
        cartella.mkdir(parents=True)
        for _ in range(2):  # la seconda volta non sovrascrive
            self.assertTrue(self.ok("post", f"/certificati/{c1['id']}/archivia?formato=xlsx")["percorso"].startswith("49_Contab/"))
        self.assertEqual(len(list(cartella.iterdir())), 2)
        self.ok("post", f"/sal/{s1['id']}/documenti/registro/archivia?formato=xlsx")

        r = self.ok("get", f"/raffronto?a={computo}&b={f}")
        self.assertEqual((r["totali"]["prima"], r["totali"]["dopo"], r["totali"]["conteggi"]["nuova"]), ("105000.00", "57700.00", 1))
        self.assertEqual(self.ok("get", f"/raffronto?sal_a={s1['id']}&sal_b={s2['id']}&solo_differenze=1")["totali"]["differenza"], "25200.00")
        self.assertEqual(self.ok("get", f"/raffronto/documento?a={computo}&b={f}&formato=xlsx")[:2], b"PK")

    def test_3_sal_a_mano_e_odl(self):
        self.sql("INSERT INTO ordini_lavoro (id, ente_id, contratto_id, numero, stato, importo, created_at) SELECT 'odl-1', id, 1, 1, 'emesso', 20000, '2026-01-01' FROM enti WHERE codice = 'ausl'")
        base = {"contratto_id": 1, "ordine_id": "odl-1", "numero": 1, "data": "2026-02-01", "lavori_lordo": "10000", "ribasso": "5", "sicurezza": "500", "criterio": {"aliquota": "22"}}
        s = self.ok("post", "/sal", 201, json=base)
        self.assertEqual((s["totale"], s["file_id"]), ("10000.00", None))
        self.ok("post", "/sal/calcola", 422, json={**base, "numero": 2, "ripartizione": [{"voce": "x", "importo": "1", "aliquota_iva": "22"}]})
        self.ok("get", f"/sal/{s['id']}/documenti/libretto?formato=xlsx", 422)
        self.assertEqual(self.ok("get", f"/sal/{s['id']}/documenti/sal?formato=xlsx")[:2], b"PK")
        a = self.ok("get", "/avanzamento?contratto_id=1")  # contratto più OdL
        self.assertEqual((a["progressivo"], len(a["per_ordine"])), ("62180.00", 2))
        self.assertEqual(self.ok("get", "/avanzamento?contratto_id=1&ordine_id=odl-1")["progressivo"], "10000.00")

    def test_4_permessi_ed_ente(self):
        f = self.ok("get", "/lavori?contratto_id=1")["file"][0]["id"]
        self.permesso("mostra")
        self.addCleanup(self.permesso, "usa")
        self.ok("get", f"/file/{f}")
        self.ok("get", f"/file/{f}/esporta", 403)
        self.ok("get", f"/file/{f}/documenti/libretto?formato=xlsx", 403)
        self.carica(LAVORI, "x.xpwe", 403)
        self.sql("UPDATE contab_file SET ente_id = (SELECT id FROM enti WHERE codice = 'altro') WHERE id = :f", f=f)
        self.ok("get", f"/file/{f}", 404)


if __name__ == "__main__":
    unittest.main()
