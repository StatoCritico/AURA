"""Controllo dei siti dei prezzari regionali (worker/src/prezzari_fonti.py): quando parte, che cosa importa, che cosa avvisa (siti finti).
    cd worker/tests && python test_prezzari_fonti.py
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

import prezzari_fonti as WP  # noqa: E402
from common.contabilita import fonti_prezzari as F  # noqa: E402
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario, Prezzario  # noqa: E402
from common.tests import test_contabilita_fonti_prezzari as B  # noqa: E402

ORA = datetime(2026, 12, 27, 3, 1)  # domenica
FILE = "https://territorio.regione.emilia-romagna.it/osservatorio/2026.xlsx/@@download/file"


class Giro(B.ConSito):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.avvisi = []
        for p in (mock.patch.object(WP.DE, "destinatari", mock.AsyncMock(return_value=[SimpleNamespace(email="a@example.org")])),
                  mock.patch.object(WP.posta, "indirizzo_app", mock.AsyncMock(return_value="https://aura.example.org")),
                  mock.patch.object(WP.posta, "accoda", lambda s, ente, a, oggetto, testo, origine: self.avvisi.append((a, oggetto, testo)) or 1)):  # fmt: skip
            p.start()
            self.addCleanup(p.stop)

    def lavori(self, sito, ora=3):
        return WP.LavoriPrezzari(self.S, SimpleNamespace(archivio_dir=self.cartella.name, prezzari_ora=ora, prezzari_giorno=7), rete=sito.rete())

    async def esegui(self, lavori, adesso):
        partito = lavori.controlla(adesso)
        if lavori._task:
            await lavori._task
        return partito

    async def tutti(self, modello):
        async with self.S() as db:
            return list(await db.scalars(select(modello)))

    async def test_giro_settimanale(self):
        f = await self.fonte("ER")
        f.da_controllare = False
        await self.s.commit()
        sito = B.Sito(**{B.ER: B.pagina_er(2026), FILE: (200, B.prezzario(2026), {"etag": '"a"'})})
        w = self.lavori(sito)
        await self.esegui(w, ORA.replace(hour=2))
        self.assertEqual(sito.richieste, [])
        await self.esegui(w, ORA)
        self.assertFalse(w.controlla(ORA + timedelta(seconds=10)))
        [p] = await self.tutti(Prezzario)
        [e] = await self.tutti(EdizionePrezzario)
        self.assertEqual((p.numero_voci, e.stato, e.prezzario_id), (250, F.IMPORTATA, p.id))
        [(a, _, testo)] = self.avvisi
        self.assertEqual(a, ["a@example.org"])
        self.assertIn("Emilia-Romagna 2026, edizione in linea: aggiunta ai prezzari con 250 voci", testo)
        # tutte le Regioni controllabili sono state guardate, senza accenderle
        fonti = await self.tutti(FontePrezzario)
        self.assertEqual({f.sigla for f in fonti}, {k for k, f in F.catalogo().items() if f.controllabile})
        self.assertEqual(([f.sigla for f in fonti if f.attiva], all(f.ultimo_controllo for f in fonti)), (["ER"], True))
        n = len(sito.richieste)
        for quando in (ORA.replace(hour=12), ORA + timedelta(days=1), ORA + timedelta(days=6)):
            await self.esegui(w, quando)
        self.assertEqual(len(sito.richieste), n)
        await self.esegui(w, ORA + timedelta(days=7))
        self.assertGreater(len(sito.richieste), n)
        self.assertEqual(len(self.avvisi), 1)  # nessuna novità, nessuna e-mail

    async def test_solo_scaricata_poi_importata_dall_utente(self):
        f = await self.fonte("ER")
        f.importa = False
        await self.s.commit()
        w = self.lavori(B.Sito(**{B.ER: B.pagina_er(2026), FILE: B.prezzario(2026, voci=20)}), ora=-1)
        await self.esegui(w, ORA)
        [e] = await self.tutti(EdizionePrezzario)
        self.assertEqual((e.stato, await self.tutti(Prezzario)), (F.SCARICATA, []))
        self.assertIn("scaricata, da importare", self.avvisi[0][2])
        async with self.S() as db:
            (await db.get(EdizionePrezzario, e.id)).stato = F.IN_CODA
            await db.commit()
        await self.esegui(w, ORA + timedelta(minutes=2))
        [e] = await self.tutti(EdizionePrezzario)
        self.assertEqual((e.stato, len(await self.tutti(Prezzario))), (F.IMPORTATA, 1))

    async def test_un_guasto_non_ferma_le_altre_e_si_avvisa_dopo_tre_controlli(self):
        await self.fonte("ABR")
        await self.fonte("ER")
        sito = B.Sito(**{B.ER: B.pagina_er(2026), FILE: B.prezzario(2026)})
        w, vero = self.lavori(sito), F.controlla

        async def rotto(s, f, *a):
            if f.sigla == "ABR" and rompi:
                raise RuntimeError("guasto")
            return await vero(s, f, *a)

        rompi = True
        with mock.patch.object(WP.F, "controlla", rotto), self.assertLogs("worker.prezzari", "ERROR"):
            await self.esegui(w, ORA)
        stati = {f.sigla: f for f in await self.tutti(FontePrezzario)}
        self.assertEqual((stati["ABR"].esito, stati["ABR"].da_controllare, stati["ER"].esito), (F.IN_CORSO, False, F.PRIMA))
        self.assertEqual(len(self.avvisi), 1)
        for g in range(1, 6):
            await self.esegui(w, ORA + timedelta(weeks=g))
        self.assertEqual(len(self.avvisi), 2)
        self.assertIn("Abruzzo: il sito non si legge da 3 controlli", self.avvisi[1][2])

    async def test_fonte_spenta_una_edizione_nuova_si_avvisa(self):
        f = await self.fonte("ER")
        f.attiva = f.da_controllare = False
        await self.s.commit()
        sito = B.Sito(**{B.ER: B.pagina_er(2026)})
        w = self.lavori(sito)
        await self.esegui(w, ORA)
        self.assertEqual(self.avvisi, [])  # l'edizione già in linea non è una novità
        sito.pagine[B.ER] = B.pagina_er(2026, 2027)
        await self.esegui(w, ORA + timedelta(weeks=1))
        self.assertIn("Emilia-Romagna 2027, edizione nuova: sul sito; accendi la fonte per aggiungerla", self.avvisi[0][2])
        self.assertEqual(([e.stato for e in await self.tutti(EdizionePrezzario)], await self.tutti(Prezzario)), ([F.ANNUNCIATA] * 2, []))


del B.Catalogo, B.Controllo  # le prove dell'altro file non si ripetono qui
if __name__ == "__main__":
    unittest.main()
