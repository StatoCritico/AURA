"""Allineamento di un progetto dall'ACDat ad AURA: segnalazioni e versioni nuove dei documenti seguiti. Lo usano il worker
(periodico, con l'account dei lavori automatici) e l'API («Aggiorna dall'ACDat», con l'account della persona)."""

from __future__ import annotations

import asyncio
from typing import Any

from common.acdat import capacita as K
from common.acdat import documenti as D
from common.acdat import segnalazioni as S
from common.acdat.accesso import crea_cliente, utente_da_usare
from common.acdat.modelli import AcdatCollegamento, AcdatProgetto
from common.acdat.rete import ErroreAcdat
from common.bim.modelli import adesso

TEMPO_MASSIMO = 600.0


async def allinea_progetto(sessioni, settings, c: AcdatCollegamento, p: AcdatProgetto, *, user_id: str | None = None, utente: str | None = None,
                           tutto: bool = False, http=None, tempo: float = TEMPO_MASSIMO) -> dict[str, Any]:  # fmt: skip
    """{segnalazioni, documenti, errori}. Una parte che non riesce non ferma l'altra; l'esito resta sul progetto."""
    esito: dict[str, Any] = {"segnalazioni": None, "documenti": None, "errori": []}
    try:
        async with asyncio.timeout(tempo):
            async with sessioni() as db:
                chi = await utente_da_usare(db, c, user_id)
            async with crea_cliente(sessioni, settings, c, chi, http=http) as cliente:
                if p.allinea_segnalazioni and p.esterno_id and (utente or K.usabile(c, "bcf.segnalazioni")):
                    try:
                        esito["segnalazioni"] = await S.allinea(sessioni, cliente, c, p, settings.tz, utente=utente, tutto=tutto)
                    except ErroreAcdat as e:
                        esito["errori"].append(f"Segnalazioni: {e}")
                if K.usabile(c, "documenti.versioni"):
                    try:
                        esito["documenti"] = await D.versioni_nuove(sessioni, cliente, c, p, settings.tz)
                    except ErroreAcdat as e:
                        esito["errori"].append(f"Documenti: {e}")
    except TimeoutError:
        esito["errori"].append(f"L'ACDat è troppo lento: interrotto dopo {tempo:.0f} secondi, il resto al prossimo giro")
    except ErroreAcdat as e:
        esito["errori"].append(str(e))
    async with sessioni() as db:
        riga = await db.get(AcdatProgetto, p.id)
        if riga is not None:
            riga.esito = "; ".join(esito["errori"]) or None
            if not esito["errori"]:
                riga.allineato_il = adesso()
            await db.commit()
    return esito
