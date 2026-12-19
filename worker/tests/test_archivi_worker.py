"""Lavori di Archivi nel worker (worker/src/archivi.py): "Aggiorna ora" di Normattiva eseguito come
processo separato (esito dal codice di uscita di normattiva-sync, ultime righe come messaggio,
stato della fonte aggiornato), lavoro preso in carico una sola volta, scaricamento del censimento
MEF dal sito (pagina e ZIP finti) con le sole righe dell'ente, posizioni delle sedi dall'indirizzario
ANNCSU (ZIP finto nel formato reale) con una riga per sede.
    cd worker/tests && python test_archivi_worker.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from archivi import LavoriArchivi  # noqa: E402
from common import rete  # noqa: E402
from common.archivi.modelli import FonteAggiornamento, LavoroArchivi, MefImmobile  # noqa: E402
from common.models import Base, Ente  # noqa: E402

PY = sys.executable
CSV = ("Amministrazione Denominazione;Amministrazione Codice Fiscale;ID bene;Natura del bene;Comune del bene;"
       "Codice Comune del bene;Identificativo catastale\r\n"
       "AZIENDA USL DELLA ROMAGNA;[02483810392];1;FABBRICATO;Forlì;D704;D704:::1:2::3\r\n"
       "ALTRO ENTE;[11111111111];2;TERRENO;Bologna;A944;A944::1:2:::\r\n").encode("cp1252")
PAGINA = ('<a href="/modules/documenti_it/attivo_patrimonio/immobili_2023/opendata_imm/'
          'Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_2023.zip">SSN</a>')


def zip_mef():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("ssn.csv", CSV)
    return b.getvalue()


def sito_mef(req: httpx.Request) -> httpx.Response:
    if req.url.path.endswith(".html"):
        return httpx.Response(200, text=PAGINA)
    if req.url.path.endswith(".zip"):
        return httpx.Response(200, content=zip_mef())
    return httpx.Response(404)


class ArchiviWorker(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/p.db", poolclass=NullPool)
        self.sm = async_sessionmaker(self.motore, expire_on_commit=False)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sm() as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                fonte = FonteAggiornamento(codice="normattiva", nome="Normattiva", tipo="NORMATTIVA", predefinita=True)
                db.add_all([ente, fonte])
                await db.flush()
                self.ente_id, self.fonte_id = ente.id, fonte.id
                await db.commit()

        asyncio.run(prepara())

    def tearDown(self):
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _lavoro(self, **campi):
        async def crea():
            async with self.sm() as db:
                lavoro = LavoroArchivi(**campi)
                db.add(lavoro)
                await db.commit()
                return lavoro.id

        return asyncio.run(crea())

    def _leggi(self, modello, chiave):
        async def leggi():
            async with self.sm() as db:
                return await db.get(modello, chiave)

        return asyncio.run(leggi())

    def _esegui(self, lavori: LavoriArchivi, lavoro_id: str):
        async def esegui():
            await lavori.gestisci({"lavoro_id": lavoro_id})
            await lavori.attendi_tutti()
            # un secondo messaggio per lo stesso lavoro non lo riesegue
            self.assertFalse(await lavori.prendi_in_carico(lavoro_id))

        asyncio.run(esegui())

    def test_aggiorna_ora_parziale(self):
        comando = f"{PY} -c \"print('Aggiornato art. 50'); print('Esito PARZIALE'); raise SystemExit(1)\""
        lid = self._lavoro(tipo="AGGIORNAMENTO", fonte_id=self.fonte_id, ente_id=self.ente_id)
        self._esegui(LavoriArchivi(self.sm, comando_normattiva=comando), lid)
        lavoro = self._leggi(LavoroArchivi, lid)
        self.assertEqual((lavoro.stato, lavoro.risultato["esito"], lavoro.risultato["codice_uscita"]),
                         ("COMPLETATA", "PARZIALE", 1))
        fonte = self._leggi(FonteAggiornamento, self.fonte_id)
        self.assertEqual(fonte.ultimo_esito, "PARZIALE")
        self.assertIn("Esito PARZIALE", fonte.ultimo_messaggio)
        self.assertIsNotNone(fonte.ultimo_avvio)

    def test_aggiorna_ora_errore_bloccante(self):
        lid = self._lavoro(tipo="AGGIORNAMENTO", fonte_id=self.fonte_id)
        self._esegui(LavoriArchivi(self.sm, comando_normattiva=f"{PY} -c \"raise SystemExit(2)\""), lid)
        lavoro = self._leggi(LavoroArchivi, lid)
        self.assertEqual((lavoro.stato, lavoro.risultato["esito"]), ("ERRORE", "ERRORE"))

    def test_scarica_mef(self):
        http = httpx.AsyncClient(transport=httpx.MockTransport(sito_mef), follow_redirects=True)
        # senza codice fiscale (l'API lo mette sempre, dal profilo dell'ente): errore
        senza = self._lavoro(tipo="MEF_SCARICA", ente_id=self.ente_id, richiesta={"anno": 2023})
        self._esegui(LavoriArchivi(self.sm, http=http), senza)
        self.assertIn("Codice fiscale dell'ente non indicato", self._leggi(LavoroArchivi, senza).errore or "")
        lid = self._lavoro(tipo="MEF_SCARICA", ente_id=self.ente_id,
                           richiesta={"anno": 2023, "codice_fiscale": "02483810392"})
        self._esegui(LavoriArchivi(self.sm, http=http), lid)
        lavoro = self._leggi(LavoroArchivi, lid)
        self.assertEqual(lavoro.stato, "COMPLETATA", lavoro.errore)
        self.assertEqual((lavoro.risultato["righe"], lavoro.risultato["righe_file"]), (1, 2))

        async def righe():
            async with self.sm() as db:
                return (await db.scalars(select(MefImmobile))).all()

        (r,) = asyncio.run(righe())
        self.assertEqual((r.id_bene, r.comune_cod, r.anno), ("1", "D704", 2023))


    def test_popola_posizioni_reindirizzamento_interno(self):
        """Indirizzo ANNCSU cambiato dall'utente che reindirizza alla rete interna: bloccato
        prima di contattarla (common/rete.py)."""
        from common.tests.anncsu_finto import SEDI

        chieste = []

        def sito(req: httpx.Request) -> httpx.Response:
            chieste.append(str(req.url))
            return httpx.Response(302, headers={"Location": "http://10.0.0.5/segreto.zip"})

        http = httpx.AsyncClient(transport=httpx.MockTransport(sito))
        richiesta = {"tipologia": "POSIZIONI", "regione": "EMIL", "sedi": SEDI,
                     "url": "https://sito-pubblico.example/indirizzario.zip"}
        lid = self._lavoro(tipo="POPOLA_SCARICA", ente_id=self.ente_id, richiesta=richiesta)
        with mock.patch.object(rete, "_host_pubblico", side_effect=lambda h, p: h == "sito-pubblico.example"):
            self._esegui(LavoriArchivi(self.sm, http=http), lid)
        lavoro = self._leggi(LavoroArchivi, lid)
        self.assertEqual(lavoro.stato, "ERRORE")
        self.assertIn("10.0.0.5", lavoro.errore)
        self.assertEqual(chieste, ["https://sito-pubblico.example/indirizzario.zip"])

    def test_popola_posizioni_anncsu(self):
        from common.archivi.modelli import DatoPopola
        from common.tests.anncsu_finto import SEDI, zip_finto

        chieste = []

        def sito(req: httpx.Request) -> httpx.Response:
            chieste.append(str(req.url))
            return httpx.Response(200, content=zip_finto(),
                                  headers={"content-disposition": 'attachment; filename="indirizzarioEmilia-romagna20261102.zip"'})

        http = httpx.AsyncClient(transport=httpx.MockTransport(sito))
        richiesta = {"tipologia": "POSIZIONI", "regione": "EMIL", "province": ["FC", "RA", "RN"], "sedi": SEDI,
                     "url": "https://anncsu.example/getds.php?INDIR_{regione}"}
        lid = self._lavoro(tipo="POPOLA_SCARICA", ente_id=self.ente_id, richiesta=richiesta)
        with tempfile.TemporaryDirectory() as tmp:
            # anncsu.example non esiste: si considera un sito pubblico (protezione SSRF, common/rete.py)
            with mock.patch.dict(os.environ, {"ARCHIVI_TMP": tmp}), mock.patch.object(rete, "_host_pubblico", return_value=True):
                self._esegui(LavoriArchivi(self.sm, http=http), lid)
            self.assertEqual(list(Path(tmp).iterdir()), [])  # file temporanei tolti
        lavoro = self._leggi(LavoroArchivi, lid)
        self.assertEqual(lavoro.stato, "COMPLETATA", lavoro.errore)
        self.assertEqual(chieste, ["https://anncsu.example/getds.php?INDIR_EMIL"])
        self.assertEqual(lavoro.risultato["conteggi"], {"ESATTO": 3, "VICINO": 1, "VIA": 0, "NON_TROVATA": 0})
        self.assertIn("4 sedi abbinate", lavoro.risultato["messaggio"])
        self.assertEqual(lavoro.richiesta["sedi"], 4)  # l'elenco delle sedi non resta nel lavoro

        async def righe():
            async with self.sm() as db:
                return {d.chiave: d.dati for d in (await db.scalars(select(DatoPopola))).all()}

        dati = asyncio.run(righe())
        self.assertEqual(set(dati), {"8", "9", "50", "100"})
        self.assertEqual((dati["8"]["tipo"], dati["8"]["lat"], dati["8"]["lon"]), ("ESATTO", 44.414364, 12.192637))


if __name__ == "__main__":
    unittest.main()
