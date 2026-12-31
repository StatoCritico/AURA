"""Segnali per il cruscotto (common/cruscotto/base.py)."""

from __future__ import annotations

from common.cruscotto.base import DOCUMENTI, GIALLO, ROSSO, TEMPI, VERDE, Segnale
from common.subappalti import analisi as A
from common.subappalti import norme as N
from common.subappalti.modelli import SCHEDA

GIORNI_AVVISO = 5


async def segnali(sessione, dbd, ente_id: str, contratti: list[int]) -> dict[int, list[Segnale]]:
    """Solo i contratti con almeno un subappalto: per gli altri il modulo non dice niente."""
    if not contratti:
        return {}
    d = await A.leggi(dbd, contratti=contratti)
    uscita: dict[int, list[Segnale]] = {}
    for s in d.righe:
        voci = uscita.setdefault(s.contratto_id, [])
        if s.stato == N.DA_ISTRUIRE:
            rimasti = A.termine(s, d.contratto(s), d.oggi)["rimasti"]
            if rimasti is not None and rimasti <= GIORNI_AVVISO:
                voci.append(Segnale(TEMPI, ROSSO if rimasti < 0 else GIALLO, f"Istanza di subappalto di {s.impresa}: "
                                    + ("termine passato" if rimasti < 0 else f"{rimasti} giorni per rispondere"), SCHEDA))  # fmt: skip
        elif s.stato in N.IN_CORSO:
            mancano, scaduti = A.mancanti(d, s)
            if mancano or scaduti:
                voci.append(Segnale(DOCUMENTI, ROSSO, f"Subappalto {s.impresa}: {'; '.join(mancano + scaduti)}", SCHEDA))
    for voci in uscita.values():
        if not voci:
            voci.append(Segnale(DOCUMENTI, VERDE, "Subappalti con i documenti in ordine", SCHEDA))
    return uscita
