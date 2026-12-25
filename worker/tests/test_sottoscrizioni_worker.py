"""Richieste programmate di sottoscrizione dei locali medici nel worker (25/12/2026): partono solo alla data scritta, una volta, con il PDF;
al più due solleciti; alla firma le planimetrie che non sono cambiate risultano sottoscritte.
    cd worker/tests && python test_sottoscrizioni_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import posta  # noqa: E402
from common.documenti import DocumentiError  # noqa: E402
from common.manutenzione import referenti as R  # noqa: E402
from common.manutenzione.documenti import Documento  # noqa: E402
from common.manutenzione.locali_medici import DocumentoLocali  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.nocobase.modelli import Sede  # noqa: E402
from sottoscrizioni import LavoriSottoscrizioni  # noqa: E402

OGGI = datetime(2031, 12, 1, 8, 0)


class Convertitore:
    errore = False

    async def converti(self, contenuto, nome, formato):
        if self.errore:
            raise DocumentiError("fermo")
        self.pagina = contenuto.decode()
        return b"%PDF-1.4"


class Sottoscrizioni(unittest.TestCase):
    def esegui(self, prova_):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                archivio = Path(cartella) / "archivio"
                self.enterContext(patch.dict("os.environ", {"AURA_ARCHIVIO_CONTRATTI": str(archivio)}))
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                await prova.prepara(motore)
                fabbrica = async_sessionmaker(motore, expire_on_commit=False)
                async with fabbrica() as db:
                    db.add(Ente(codice="ausl", nome="Ente", dati_json={}, moduli_json=[],
                                smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"}))  # fmt: skip
                    sede = await db.scalar(select(Sede.id).limit(1))
                    r = R.Referente(sede_id=sede, nome="Prova Uno", email="uno@example.it", prossima_richiesta=OGGI.date(), ogni_mesi=12)
                    ieri = OGGI - timedelta(days=9)
                    pl = lambda n, **k: DocumentoLocali(sede_id=sede, riferimento=n, data=ieri.date(), creato_il=ieri, **({"tipo": "planimetria", "superato": False} | k))
                    a1 = pl("T1")
                    db.add_all([r, a1, pl("T2"), pl("T0", superato=True), pl("V1", tipo="verbale di verifica")])
                    await db.flush()
                    archivio.mkdir()
                    (archivio / "t1.pdf").write_bytes(b"%PDF-1.4 T1")
                    db.add(Documento(tabella="mt_locali_medici", riga_id=a1.id, sede_id=sede, materia="locali_medici", tipo="progetto o disegno", nome="t1.pdf",
                                     percorso="t1.pdf", sha256="0" * 64, byte=11, collegato=True))
                    await db.commit()
                self.mandate, self.guasto = [], None

                def invio(config, segreto, destinatari, oggetto, testo, **k):
                    if self.guasto:
                        raise self.guasto
                    self.mandate.append((destinatari, oggetto, testo, k["allegati"]))

                self.conv = Convertitore()
                nuovo = lambda: LavoriSottoscrizioni(fabbrica, SimpleNamespace(nocobase_ente="ausl", chiave_cifratura="x"), self.conv, invio=invio)
                await prova_(nuovo, fabbrica, r.id)
                await motore.dispose()

        asyncio.run(principale())

    def test_invio_solleciti_e_firma(self):
        async def prova_(nuovo, fabbrica, rid):
            self.assertEqual(await nuovo().controlla(OGGI - timedelta(days=1)), 0)  # non è ancora il giorno
            self.assertEqual(await nuovo().controlla(OGGI.replace(hour=6)), 0)
            lavori = nuovo()
            self.assertEqual(await lavori.controlla(OGGI), 1)
            self.assertEqual(await lavori.controlla(OGGI + timedelta(minutes=5)), 0)
            self.assertEqual(await nuovo().controlla(OGGI + timedelta(hours=1)), 0)  # riavviato: non rimanda
            a, oggetto, testo, allegati = self.mandate[0]
            self.assertEqual((a, allegati[0].mime), (["uno@example.it"], "application/pdf"))
            self.assertIn("nelle planimetrie: 2,", testo)
            self.assertIn("Una è allegata", testo)
            self.assertEqual([x.nome for x in allegati][1:], ["t1.pdf"])
            self.assertIn("T1", self.conv.pagina)
            self.assertNotIn("T0", self.conv.pagina)
            self.assertNotIn("V1", self.conv.pagina)
            for giorni, attese in ((14, 1), (15, 2), (29, 2), (30, 3), (45, 3), (90, 3)):
                await nuovo().controlla(OGGI + timedelta(days=giorni))
                self.assertEqual(len(self.mandate), attese, giorni)
            self.assertTrue(self.mandate[1][1].startswith("Sollecito"))
            async with fabbrica() as db:
                r = await db.get(R.Referente, rid)
                self.assertEqual(r.prossima_richiesta, date(2032, 12, 1))
                o = await db.scalar(select(R.Sottoscrizione))
                valori = await R.prepara_sottoscrizione(db, {"sottoscritta_il": date.today(), "protocollo": "P1", "stato": "sottoscritta"}, SimpleNamespace(
                    stato=o.stato, sottoscritta_il=None, protocollo=None, inviata_il=None, referente_id=rid))  # fmt: skip
                for k, v in valori.items():
                    setattr(o, k, v)
                await R.dopo_sottoscrizione(db, o)
                await db.commit()
                self.assertEqual((o.stato, o.confermati, o.sollecito_il), ("sottoscritta", 2, None))
                firme = {x.riferimento: x.sottoscritto_da for x in (await db.scalars(select(DocumentoLocali))).all()}
                self.assertEqual(firme, {"T1": "Prova Uno", "T2": "Prova Uno", "T0": None, "V1": None})

        self.esegui(prova_)

    def test_errori(self):
        async def prova_(nuovo, fabbrica, rid):
            lavori = nuovo()
            self.conv.errore = True
            self.assertEqual(await lavori.controlla(OGGI), 0)
            self.conv.errore, self.guasto = False, posta.ErrorePosta("server fermo")
            self.assertEqual(await lavori.controlla(OGGI + timedelta(minutes=10)), 0)  # aspetta mezz'ora
            await lavori.controlla(OGGI + timedelta(minutes=31))
            self.guasto = posta.ErrorePosta("indirizzo rifiutato", definitivo=True)
            await lavori.controlla(OGGI + timedelta(minutes=62))
            async with fabbrica() as db:
                o = await db.scalar(select(R.Sottoscrizione))
                self.assertEqual((o.stato, o.errore, o.inviata_il), ("non inviata", "indirizzo rifiutato", None))
            self.assertEqual(self.mandate, [])

        self.esegui(prova_)


if __name__ == "__main__":
    unittest.main()
