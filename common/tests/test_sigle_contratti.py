"""Sigle per i contratti: iniziali di nome e cognome, senza doppioni (nomi inventati)."""

from __future__ import annotations

import unittest

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.contratti import sigle as S
from common.models import Base, Ente, User


class Iniziali(unittest.TestCase):
    def test_ordine_del_nome(self):
        casi = (
            (("Mario Rossi", None), "MR"), (("Rossi Mario", "mario.rossi@esempio.it"), "MR"), (("ROSSI Mario", None), "MR"),
            (("Mario ROSSI", None), "MR"), (("MARIO ROSSI", None), "MR"), (("Ing. Mario Rossi", None), "MR"),
            (("Anna De Luca", None), "AD"), (("De Luca Anna", "anna.deluca@esempio.it"), "AD"), (("Maria Grazia Bianchi", None), "MB"),
            (("Bianchi Maria Grazia", "mariagrazia.bianchi@esempio.it"), "MB"), (("Àngela D'Amico", None), "AD"),
            (("Mario Rossi", "ufficio.tecnico@esempio.it"), "MR"), (("Mario Rossi", "m.rossi2@esempio.it"), "MR"),
            ((None, "mario.rossi@esempio.it"), "MR"), (("Rossi", None), None), ((None, None), None), (("Xeno Xanti", None), None),
        )  # fmt: skip
        for (nome, email), atteso in casi:
            self.assertEqual(S.iniziali(nome, email), atteso, (nome, email))


class Compila(unittest.IsolatedAsyncioTestCase):
    async def test_doppioni_vuoti_e_sigle_scritte(self):
        motore = create_async_engine("sqlite+aiosqlite://")
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        async with AsyncSession(motore, expire_on_commit=False) as s:
            ente = Ente(codice="e", nome="e", dati_json={}, moduli_json=[])
            s.add(ente)
            await s.flush()
            def u(nome, sigla=None):
                return User(ente_id=ente.id, username=nome, nome_completo=nome, sigla_contratti=sigla, ruoli=[])

            tutti = [u("Mario Rossi"), u("Marta Ricci"), u("Anna Bianchi"), u("Carlo Verdi"), u("Paolo Neri", "ZZ")]
            tecnico = u("Clara Villa", "CV")
            s.add_all([*tutti, tecnico])
            await s.commit()
            nuove = await S.compila(s, tutti)
            await s.commit()
            self.assertEqual(sorted(nuove.values()), ["AB"])  # MR doppia, CV già presa, ZZ non cambia
            sigle = dict((await s.execute(select(User.username, User.sigla_contratti))).all())
            self.assertEqual(sigle, {"Mario Rossi": None, "Marta Ricci": None, "Anna Bianchi": "AB", "Carlo Verdi": None,
                                     "Paolo Neri": "ZZ", "Clara Villa": "CV"})  # fmt: skip
            self.assertEqual(await S.compila(s, tutti), {})
        await motore.dispose()


if __name__ == "__main__":
    unittest.main()
