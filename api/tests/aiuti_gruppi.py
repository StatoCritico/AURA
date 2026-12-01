"""Aiuto per i test delle aree AURA: mette gli utenti nel gruppo Tecnici con "usa" sulle voci."""

from __future__ import annotations

from sqlalchemy import select

from common import gruppi as G
from common.models import GruppoVoce, User


async def abilita_tecnici(db, voci: tuple[str, ...]) -> None:
    utenti = (await db.execute(select(User))).scalars().all()
    for u in utenti:
        gruppi = await G.assicura_gruppi(db, u.ente_id)
        tecnici = gruppi["TECNICI"]
        for voce in (f for v in voci for f in G.foglie_di(v)):  # una principale: tutte le schede
            gv = await db.get(GruppoVoce, (tecnici.id, voce))
            if gv is None:
                db.add(GruppoVoce(gruppo_id=tecnici.id, voce=voce, permesso=G.USA))
            else:
                gv.permesso = G.USA
        G.assegna(u, tecnici)
        if "REDATTORE" not in (u.ruoli or []):
            u.ruoli = [*(u.ruoli or []), "REDATTORE"]
    await db.commit()
