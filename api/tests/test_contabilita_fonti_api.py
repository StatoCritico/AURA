"""Contabilità → Prezzari → Aggiornamenti via HTTP: scelte, richieste al worker, file, permessi (nessuna rete).

    cd api/tests && python test_contabilita_fonti_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import test_contabilita_prezzari_api as base  # noqa: E402
from common import archivio  # noqa: E402
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario  # noqa: E402
from common.models import Ente  # noqa: E402

B = base.B + "/fonti"
Base = base.PrezzariApi
del base.PrezzariApi  # le sue prove non si ripetono qui


class Fonti(unittest.TestCase):
    setUpClass, tearDownClass, permesso = (classmethod(getattr(Base, n).__func__) for n in ("setUpClass", "tearDownClass", "permesso"))
    setUp, accesso, ok = Base.setUp, Base.accesso, Base.ok

    def nel_db(self, f):
        async def fai():
            motore = create_async_engine(self.url)
            try:
                async with AsyncSession(motore, expire_on_commit=False) as s:
                    r = await f(s)
                    await s.commit()
                    return r
            finally:
                await motore.dispose()

        return asyncio.run(fai())

    def fonte(self, sigla):
        return next(f for f in self.c.get(B, base_url=base.ENTE).json["fonti"] if f["sigla"] == sigla)

    def put(self, sigla, c=None, **dati):
        return (c or self.c).put(f"{B}/{sigla}", base_url=base.ENTE, json=dati)

    def edizione(self, *file, stato="scaricata"):
        async def f(s):
            e_id = (await s.scalars(select(Ente.id).where(Ente.codice == "ausl"))).one()
            dati = []
            for nome, contenuto in file:
                a = archivio.salva(self.cartella.name, contenuto, nome)
                dati.append({"url": "u", "nome": nome, "percorso": a.percorso, "sha256": a.sha256, "byte": a.dimensione, "firma": None})
            e = EdizionePrezzario(ente_id=e_id, sigla="VDA", anno=2026, motivo="prima", stato=stato, trovata_il=datetime(2026, 12, 23), file=dati)
            s.add(e)
            await s.flush()
            return e.id

        return self.nel_db(f)

    def test_scelte_e_controllo(self):
        self.assertEqual(len(self.c.get(B, base_url=base.ENTE).json["fonti"]), 22)
        self.assertFalse(any(f["attiva"] for f in self.c.get(B, base_url=base.ENTE).json["fonti"]))
        self.assertEqual(self.c.post(f"{B}/ER/controlla", base_url=base.ENTE, json={}).status_code, 202)  # spenta: si guarda e si avvisa
        self.assertEqual(self.c.post(f"{B}/MAR/controlla", base_url=base.ENTE, json={}).status_code, 409)
        self.ok(self.put("ER", attiva=True))
        f = self.fonte("ER")
        self.assertEqual((f["attiva"], f["importa"], f["in_corso"]), (True, True, True))

        def stato(**v):
            async def g(s):
                for k, x in v.items():
                    setattr((await s.scalars(select(FontePrezzario).where(FontePrezzario.sigla == "ER"))).one(), k, x)

            self.nel_db(g)

        stato(da_controllare=False, esito="in_corso", ultimo_controllo=datetime.now())
        self.assertTrue(self.fonte("ER")["in_corso"])
        stato(ultimo_controllo=datetime.now() - timedelta(hours=1))
        f = self.fonte("ER")
        self.assertEqual((f["in_corso"], f["esito"]), (False, "errore"))
        self.ok(self.put("ER", attiva=True, importa=False))  # già accesa: nessun controllo in più
        self.assertFalse(self.fonte("ER")["in_corso"])
        self.assertEqual(self.c.post(f"{B}/ER/controlla", base_url=base.ENTE, json={}).status_code, 202)
        self.assertTrue(self.fonte("ER")["in_corso"])
        self.ok(self.put("ER", attiva=False))
        self.assertFalse(self.fonte("ER")["in_corso"])
        self.assertEqual(self.put("LIG", attiva=True).status_code, 422)
        self.assertEqual(self.put("XX", attiva=True).status_code, 404)

    def test_edizioni(self):
        uno, due = self.edizione(("né questo.xlsx", b"1")), self.edizione(("a.xlsx", b"1"), ("b.xlsx", b"2"))
        r = self.c.get(f"{B}/edizioni/{uno}/file", base_url=base.ENTE)
        self.ok(r)
        self.assertEqual(r.data, b"1")
        r = self.c.get(f"{B}/edizioni/{due}/file", base_url=base.ENTE)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(r.data)).namelist(), ["01_a.xlsx", "02_b.xlsx"])
        self.assertLessEqual({uno, due}, {e["id"] for e in self.fonte("VDA")["edizioni"]})
        self.assertEqual(self.c.post(f"{B}/edizioni/{uno}/ignora", base_url=base.ENTE, json={}).json["stato"], "ignorata")
        self.assertEqual(self.c.post(f"{B}/edizioni/{uno}/importa", base_url=base.ENTE, json={}).status_code, 202)
        self.assertEqual(self.c.post(f"{B}/edizioni/{uno}/importa", base_url=base.ENTE, json={}).status_code, 409)
        annunciata = self.edizione(stato="annunciata")
        self.assertEqual(self.c.post(f"{B}/edizioni/{annunciata}/importa", base_url=base.ENTE, json={}).status_code, 409)
        self.assertEqual(self.c.get(f"{B}/edizioni/{annunciata}/file", base_url=base.ENTE).status_code, 404)

    def test_altro_ente_e_sola_consultazione(self):
        e = self.edizione(("a.xlsx", b"1"))
        altro = self.accesso(base.ALTRO)
        self.assertIn(altro.get(f"{B}/edizioni/{e}/file", base_url=base.ALTRO).status_code, (403, 404))
        self.permesso("mostra")
        try:
            c = self.accesso(base.ENTE)
            self.ok(c.get(B, base_url=base.ENTE))
            self.assertEqual(self.put("ER", c, attiva=True).status_code, 403)
            self.assertEqual(c.get(f"{B}/edizioni/{e}/file", base_url=base.ENTE).status_code, 403)
        finally:
            self.permesso("usa")


del Base
if __name__ == "__main__":
    unittest.main()
