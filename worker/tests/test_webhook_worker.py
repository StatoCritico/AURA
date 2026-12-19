"""Giri dei webhook nel worker (worker/src/webhook.py): messaggio della coda «archivi» smistato ai
webhook, giro rimasto in coda (messaggio perso) eseguito dalla manutenzione una sola volta, giro
interrotto chiuso con errore; portale Bitrix24 finto, nessuna attesa vera.
    cd worker/tests && python test_webhook_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from common.cifratura import cifra  # noqa: E402
from common.models import Base, Ente  # noqa: E402
from common.nocobase import prova  # noqa: E402
from common.nocobase.modelli import Contratto  # noqa: E402
from common.riservatezza import modelli as _riservatezza  # noqa: E402,F401
from common.tests.bitrix24_finto import URL, Bitrix24Finto  # noqa: E402
from common.webhook import modelli as M  # noqa: E402
from webhook import LavoriWebhook  # noqa: E402

CHIAVE = "chiave-di-prova"


class WebhookWorker(unittest.TestCase):
    def test_giri(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        finto = Bitrix24Finto(utenti=[{"ID": "11", "EMAIL": "paolo.bianco@ausl.example.it", "ACTIVE": True}],
                              elementi={101: {"id": 101, "ufCrm13Rup": 1, "assignedById": 1}})  # fmt: skip

        async def prova_():
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            async with fabbrica() as db:
                await db.execute(update(Contratto).where(Contratto.id == 1).values(bitrix_id=101))
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                w = M.Webhook(id=M.nuovo_id(), ente_id=ente.id, nome="Portale", url_cifrato=cifra(URL, CHIAVE),
                              url_mascherato=M.maschera_url(URL), attivo=True, esterno=False,
                              mappatura=M.mappatura_predefinita())  # fmt: skip
                db.add(w)
                vecchio = datetime.now() - timedelta(minutes=10)
                perso = M.GiroWebhook(id="perso", webhook_id=w.id, ente_id=ente.id, modalita=M.APPLICA, origine=M.DA_RUP,
                                      stato=M.IN_CODA, richiesta={"email": ["paolo.bianco@ausl.example.it"]},
                                      created_at=vecchio)  # fmt: skip
                fermo = M.GiroWebhook(id="fermo", webhook_id=w.id, ente_id=ente.id, modalita=M.APPLICA, origine=M.MANUALE,
                                      stato=M.IN_CORSO, avviato_il=vecchio - timedelta(hours=2), created_at=vecchio)  # fmt: skip
                nuovo = M.GiroWebhook(id="nuovo", webhook_id=w.id, ente_id=ente.id, modalita=M.ANTEPRIMA,
                                      origine=M.MANUALE, stato=M.IN_CODA, created_at=datetime.now())  # fmt: skip
                db.add_all([perso, fermo, nuovo])
                await db.commit()
            settings = SimpleNamespace(chiave_cifratura=CHIAVE, nocobase_ente="ausl", nocobase_database_url="")
            lavori = LavoriWebhook(fabbrica, settings, sessionmaker_nocobase=fabbrica, http=finto.client())
            await lavori.manutenzione()  # esegue «perso», chiude «fermo», lascia «nuovo» (appena accodato)
            await lavori.manutenzione()  # nulla da rifare
            await lavori.gestisci({"giro_webhook_id": "nuovo"})
            await lavori.attendi_tutti()
            async with fabbrica() as db:
                stati = {i: (await db.get(M.GiroWebhook, i)) for i in ("perso", "fermo", "nuovo")}
            await motore.dispose()
            return stati

        stati = asyncio.run(prova_())
        self.assertEqual(stati["perso"].stato, M.COMPLETATO, stati["perso"].messaggio)
        self.assertEqual(stati["perso"].conteggi["aggiornato"], 1)
        self.assertEqual(stati["fermo"].stato, M.ERRORE)
        self.assertEqual(stati["nuovo"].stato, M.COMPLETATO)
        self.assertEqual(stati["nuovo"].conteggi["allineato"], 1)
        self.assertEqual(finto.elementi[101], {"id": 101, "ufCrm13Rup": 11, "assignedById": 11})
        self.assertEqual(len(finto.metodi("crm.item.update")), 1)


if __name__ == "__main__":
    unittest.main()
