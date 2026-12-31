"""Scadenzario nel worker: finché l'e-mail unica è spenta partono quelle dei moduli; accesa, una sola per persona con dentro lo stesso testo; i
solleciti al responsabile della struttura. Dati inventati.
    cd worker/tests && python test_scadenzario_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import common.contabilita.modelli  # noqa: E402, F401
import common.patrimonio.modelli  # noqa: E402, F401
import common.procedimento.modelli  # noqa: E402, F401
from affitti import LavoriAffitti  # noqa: E402
from common import destinatari_email as DE  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.affitti.modelli import LocazioneAttiva  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.dati_ente.modelli import Contratto  # noqa: E402
from common.models import Base, Ente, NotificaEmail, Struttura, User  # noqa: E402
from common.scadenzario.modelli import Impostazioni, Libera, Seguito  # noqa: E402
from common.trasparenza_sito.modelli import Obbligo  # noqa: E402
from prevenzione_incendi import LavoriPrevenzioneIncendi  # noqa: E402
from scadenzario import LavoriScadenzario  # noqa: E402
from trasparenza_sito import LavoriTrasparenzaSito  # noqa: E402

OGGI = date.today()


class _Lunedi(datetime):
    """Le funzioni dei moduli leggono date.today(): la prova gira oggi, facendo finta che sia lunedì."""

    def weekday(self):
        return 0


class EmailUnica(unittest.TestCase):
    def test_spenta_accesa_solleciti(self):
        async def principale():
            cartella = tempfile.TemporaryDirectory()
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            async with fabbrica() as db:
                ente = Ente(codice="ausl", nome="Ente", dati_json={}, moduli_json=[], smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})
                db.add(ente)
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                uo = Struttura(ente_id=ente.id, codice="U", descrizione="Ufficio", responsabile="Ing. Ada Prova")
                db.add(uo)
                await db.flush()
                persone = {}
                for nome, gruppo in (("Ada Prova", "TECNICI"), ("Ugo Terzi", "TECNICI"), ("Eva Sola", "VISITATORI")):
                    u = User(ente_id=ente.id, username=nome.split()[0].lower(), nome_completo=nome, email=f"{nome.split()[0].lower()}@example.it", origine="LOCALE", ruoli=[], struttura_id=uo.id)
                    G.assegna(u, gruppi[gruppo])
                    persone[u.username] = u
                    db.add(u)
                await db.flush()
                await db.execute(update(Contratto).values(data_fine=None))
                affitto = LocazioneAttiva(sede_id=9, controparte="Bar Prova", data_decorrenza=OGGI - timedelta(days=900), data_scadenza=OGGI + timedelta(days=60))
                passata = Libera(ente_id=ente.id, data=OGGI - timedelta(days=4), titolo="Collaudo da chiudere", voce="contratti.contratti", peso="alto", creata_da_id=persone["ugo"].id)
                db.add_all([affitto, passata])
                db.add(Obbligo(ente_id=ente.id, codice="x", titolo="Patrimonio immobiliare", frequenza="trimestrale", url="https://sito.example.it", ultima_manuale=OGGI - timedelta(days=800),
                               responsabile_email="esterno@example.it", attivo=True))  # fmt: skip
                await db.flush()
                await DE.imposta(db, ente.id, "scadenze_affitti", [persone["ada"].id])
                await db.commit()
            settings = SimpleNamespace(ente_dati="ausl")
            adesso = _Lunedi(OGGI.year, OGGI.month, OGGI.day, 8)

            async def giro():
                """Come il worker: prima i moduli, poi lo scadenzario."""
                moduli = (LavoriPrevenzioneIncendi(fabbrica, settings), LavoriAffitti(fabbrica, settings), LavoriTrasparenzaSito(fabbrica, settings))
                async with fabbrica() as db:
                    await db.execute(NotificaEmail.__table__.delete())
                    await db.commit()
                with mock.patch.object(moduli[2], "_dovuti", mock.AsyncMock(return_value=[])):
                    await moduli[0].controlla(adesso)
                    await moduli[1].controlla(adesso)
                    await moduli[2].manutenzione(adesso)
                s = LavoriScadenzario(fabbrica, settings, moduli=moduli)
                await s.controlla(adesso)
                self.assertEqual(await s.controlla(adesso), 0)
                self.assertEqual(await LavoriScadenzario(fabbrica, settings, moduli=moduli).controlla(adesso), 0)  # dopo un riavvio
                async with fabbrica() as db:
                    return {(e.origine, e.destinatario): e.testo for e in (await db.scalars(select(NotificaEmail))).all()}

            async def imposta(**k):
                async with fabbrica() as db:
                    await db.merge(Impostazioni(ente_id=ente.id, **k))
                    await db.commit()

            spenta = await giro()
            self.assertEqual({o for o, _ in spenta}, {"affitti", "trasparenza_sito"})
            await imposta(email_unica=True, solleciti=False)
            accesa = await giro()
            self.assertEqual(set(accesa), {("scadenzario", f"{x}@example.it") for x in ("ada", "ugo", "esterno")})
            # nessuno perde un avviso: il testo di ogni e-mail di prima c'è, allo stesso indirizzo
            for (_, a), testo in spenta.items():
                self.assertIn(testo.strip(), accesa[("scadenzario", a)])
            self.assertIn("Collaudo da chiudere", accesa[("scadenzario", "ugo@example.it")])
            self.assertIn("PASSATA da 4 giorni", accesa[("scadenzario", "ugo@example.it")])
            self.assertNotIn("Collaudo", accesa[("scadenzario", "ada@example.it")])
            await imposta(email_unica=False, solleciti=True)
            con_solleciti = await giro()  # le e-mail dei moduli restano
            self.assertEqual({k for k in con_solleciti if k[0].startswith("scad")}, {("scadenzario_solleciti", "ada@example.it")})
            self.assertEqual({o for o, _ in con_solleciti}, {"affitti", "trasparenza_sito", "scadenzario_solleciti"})
            self.assertIn("responsabile Ugo Terzi", con_solleciti[("scadenzario_solleciti", "ada@example.it")])
            async with fabbrica() as db:
                db.add(Seguito(ente_id=ente.id, fonte="libere", chiave=passata.id, rinviata_al=OGGI + timedelta(days=9), rinvio_data=passata.data, rinvio_motivo="Prove in corso"))
                await db.commit()
            self.assertNotIn(("scadenzario_solleciti", "ada@example.it"), await giro())  # rinviata: niente sollecito
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
