"""Avvisi del BIM nel worker (worker/src/bim_avvisi.py): una e-mail per persona, niente doppioni, scadenze una volta sola, chi non
li riceve, posta dell'ente non configurata, invio con la posta comune.
    cd worker/tests && python test_bim_avvisi_worker.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import bim_avvisi as W  # noqa: E402
from common import posta  # noqa: E402
from common.bim import avvisi as AV  # noqa: E402
from common.bim import modelli_flussi as M  # noqa: E402
from common.bim.modelli import BimSegnalazione, adesso  # noqa: E402
from common.models import Base, Ente, EnteDominio, NotificaEmail, User  # noqa: E402

SMTP = {"host": "smtp.example.it", "mittente": "aura@example.it"}


class AvvisiBim(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.t.name}/x.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.w = W.LavoriAvvisiBim(self.S)
        async with self.S() as db:
            ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[], smtp_json=SMTP)
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio="aura.example.it", ente_id=ente.id))
            self.ente, self.u = ente.id, {}
            for n in ("anna", "bruno", "senza"):
                u = User(ente_id=ente.id, username=n, origine="LOCALE", ruoli=[], email=None if n == "senza" else f"{n}@example.it")
                db.add(u)
                await db.flush()
                self.u[n] = u.id
            await db.commit()

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def _accoda(self, *chi, minuti=5, **k) -> int:
        async with self.S() as db:
            n = await AV.accoda(db, ente_id=self.ente, destinatari=[self.u[c] for c in chi], **{"tipo": "stato", "titolo": "T", "testo": "x", **k})
            await db.commit()
            await db.execute(update(M.BimAvviso).where(M.BimAvviso.stato == "in_coda", M.BimAvviso.creato_il > adesso() - timedelta(minutes=1))
                             .values(creato_il=adesso() - timedelta(minutes=minuti)))  # fmt: skip
            await db.commit()
        return n

    async def _email(self) -> list[tuple[str, str]]:
        async with self.S() as db:
            return [(n.destinatario, n.oggetto) for n in (await db.scalars(select(NotificaEmail).order_by(NotificaEmail.destinatario))).all()]

    async def _stati(self) -> list[str]:
        async with self.S() as db:
            return list((await db.scalars(select(M.BimAvviso.stato).order_by(M.BimAvviso.id))).all())

    async def test_raggruppa_e_non_rimanda(self):
        self.assertEqual(await self._accoda("anna", "bruno", titolo="Primo"), 2)
        await self._accoda("anna", titolo="Secondo")
        self.assertEqual(await self.w.controlla(), {"email": 2, "avvisi": 3, "non_inviati": 0})
        self.assertEqual(await self._email(), [("anna@example.it", "AURA – BIM: 2 avvisi"), ("bruno@example.it", "AURA – BIM: Primo")])
        self.assertEqual((await self.w.controlla())["email"], 0)
        self.assertEqual(len(await self._email()), 2)
        # la spedizione è quella comune, con le sue attese
        mandate = []
        self.assertEqual(await posta.invia_in_sospeso(self.S, "s", invio=lambda _c, _s, a, o, t, _to: mandate.append((a, t))), (2, 0))
        self.assertIn("https://aura.example.it/vai/bim", mandate[0][1])

    async def test_aspetta_quelli_ravvicinati_ma_non_all_infinito(self):
        await self._accoda("anna", minuti=0)
        self.assertEqual((await self.w.controlla())["email"], 0)
        await self._accoda("anna", minuti=11)  # uno vecchio: si parte anche se ne arrivano ancora
        await self._accoda("anna", minuti=0)
        self.assertEqual(await self.w.controlla(), {"email": 1, "avvisi": 3, "non_inviati": 0})

    async def test_chi_non_riceve(self):
        async with self.S() as db:
            db.add(M.BimAvvisoPreferenza(user_id=self.u["bruno"], attivi=False))
            await db.commit()
        self.assertEqual(await self._accoda("anna", "bruno", autore=self.u["anna"]), 0)  # chi ha fatto l'azione, chi li ha spenti
        self.assertEqual(await self._accoda("senza"), 1)
        await self._accoda("anna")
        async with self.S() as db:  # disattivato dopo
            await db.execute(update(User).where(User.username == "anna").values(attivo=False))
            await db.commit()
        self.assertEqual(await self.w.controlla(), {"email": 0, "avvisi": 0, "non_inviati": 2})
        self.assertEqual(await self._accoda("anna"), 0)
        self.assertEqual(await self._stati(), ["non_inviato", "non_inviato"])

    async def test_posta_non_configurata(self):
        async with self.S() as db:
            await db.execute(update(Ente).values(smtp_json=None))
            await db.commit()
        await self._accoda("anna")
        self.assertEqual((await self.w.controlla())["email"], 0)
        self.assertEqual(await self._stati(), ["in_coda"])
        async with self.S() as db:
            await db.execute(update(Ente).values(smtp_json=SMTP))
            await db.commit()
        self.assertEqual((await self.w.controlla())["email"], 0)  # si riprova dopo un'ora
        async with self.S() as db:
            await db.execute(update(M.BimAvviso).values(prossimo_il=adesso() - timedelta(minutes=1)))
            await db.commit()
        self.assertEqual((await self.w.controlla())["email"], 1)
        async with self.S() as db:
            await db.execute(update(Ente).values(smtp_json=None))
            await db.commit()
        await self._accoda("anna", minuti=4 * 24 * 60)  # più di tre giorni: non parte più
        self.assertEqual((await self.w.controlla())["non_inviati"], 1)

    async def test_scadenze_una_volta_sola(self):
        oggi = adesso().date()
        async with self.S() as db:
            for n, (giorni, stato, chi, titolo) in enumerate(((2, "Aperta", "anna", "Vicina"), (30, "Aperta", "anna", "Lontana"), (1, "Chiusa", "anna", "Chiusa"),
                                                              (-1, "Aperta", "anna", "Passata"), (0, "In corso", None, "Di chi l'ha creata")), 1):  # fmt: skip
                db.add(BimSegnalazione(ente_id=self.ente, guid=str(n), numero=n, titolo=titolo, tipo="Problema", stato=stato, creato_da="bruno",
                                       assegnato_id=self.u[chi] if chi else None, scadenza=oggi + timedelta(days=giorni)))  # fmt: skip
            await db.commit()
        for _ in range(2):
            self.w._scadenze = self.w._scadenze.min
            await self.w.controlla()
        async with self.S() as db:
            avvisi = (await db.scalars(select(M.BimAvviso).order_by(M.BimAvviso.id))).all()
        self.assertEqual({(a.user_id, a.titolo) for a in avvisi}, {(self.u["anna"], "Scade fra 2 giorni la segnalazione n. 1 «Vicina»"),
                                                                  (self.u["bruno"], "Scade oggi la segnalazione n. 5 «Di chi l'ha creata»")})  # fmt: skip
        self.assertEqual(len(avvisi), 2)
        async with self.S() as db:  # scadenza spostata: vale di nuovo
            await db.execute(update(BimSegnalazione).where(BimSegnalazione.numero == 1).values(scadenza=oggi + timedelta(days=3)))
            await db.commit()
        self.w._scadenze = self.w._scadenze.min
        await self.w.controlla()
        self.assertEqual(len(await self._stati()), 3)


if __name__ == "__main__":
    unittest.main()
