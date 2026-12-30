"""Dati inventati per l'insieme di prova: un ente su `localhost`, due sedi, un contratto e quattro utenti.

    DATABASE_URL=... python dati.py      (database vuoto con tutte le migrazioni; si può ripetere)

Utenti (password in PROVA_PASSWORD, predefinita quella dei test): admin; tecnico e collega («Usa» su BIM e Manutenzione); lettore («Mostra»)."""

import asyncio
import os
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select, text  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import get_settings  # noqa: E402
from common.db import crea_engine, crea_sessionmaker  # noqa: E402
from common.models import Ente, EnteDominio, GruppoVoce, Ruolo, User  # noqa: E402

PASSWORD = os.environ.get("PROVA_PASSWORD", "Password-di-prova-1")
SQL = """
INSERT IGNORE INTO ambiti (id, numero, nome) VALUES (1, 1, 'Ambito di prova');
INSERT IGNORE INTO comuni (id, codice_istat, denominazione, provincia, ambito_id) VALUES (1, '099999', 'Comune di prova', 'XX', 1);
INSERT IGNORE INTO sedi (id, codice, denominazione, tipo, ambito_id, comune_id, categoria, indirizzo)
  VALUES (1, '1ABC', 'Edificio di prova', 'edificio', 1, 1, 'ospedale', 'Via Inventata 1'),
         (2, '1DEF', 'Ambulatorio di prova', 'edificio', 1, 1, 'territorio', 'Via Inventata 2');
INSERT INTO contratti (anno, categoria, oggetto_breve, titolo, stato)
  SELECT 2026, 'L', 'ProvaBIM', 'Lavori di prova sull''edificio', 'esecuzione' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM contratti)
"""


async def main() -> None:
    motore = crea_engine(get_settings().database_url)
    async with crea_sessionmaker(motore)() as db:
        for s in SQL.split(";\n"):
            await db.execute(text(s))
        ente = await db.scalar(select(Ente).where(Ente.codice == "prova"))
        if ente is None:
            ente = Ente(codice="prova", nome="Azienda di prova", dati_json={}, moduli_json=["assistente"])
            db.add(ente)
            await db.flush()
            db.add(EnteDominio(dominio="localhost", ente_id=ente.id))
            for nome, completo in (("admin", "Ada Amministra"), ("tecnico", "Tito Tecnico"), ("collega", "Carla Collega"), ("lettore", "Lea Lettrice")):
                db.add(User(ente_id=ente.id, username=nome, nome_completo=completo, email=f"{nome}@example.it", origine="LOCALE",
                            password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.ADMIN if nome == "admin" else Ruolo.REDATTORE]))  # fmt: skip
            await db.commit()
        gruppi = await G.assicura_gruppi(db, ente.id)
        voci = [f for v in ("bim", "manutenzione") for f in G.foglie_di(v)]
        for gruppo, permesso in (("TECNICI", G.USA), ("VISITATORI", G.MOSTRA)):
            for voce in voci:
                riga = await db.get(GruppoVoce, (gruppi[gruppo].id, voce))
                if riga is None:
                    db.add(GruppoVoce(gruppo_id=gruppi[gruppo].id, voce=voce, permesso=permesso))
                else:
                    riga.permesso = permesso
        for u in (await db.scalars(select(User).where(User.ente_id == ente.id))).all():
            G.assegna(u, gruppi[{"admin": "ADMIN", "lettore": "VISITATORI"}.get(u.username, "TECNICI")])
        await db.commit()
    await motore.dispose()
    print("Dati di prova pronti")


asyncio.run(main())
