"""Scadenze per lo scadenzario unico (common/scadenzario/base.py)."""

from __future__ import annotations

from common.scadenzario.base import Scadenza
from common.subappalti import analisi as A
from common.subappalti import norme as N
from common.subappalti.modelli import SCHEDA

PERCORSO = ("Subappalti", "Registro")


async def scadenze(sessione, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    """Termini delle istanze senza risposta e documenti con scadenza (DURC) dei subappalti in corso."""
    d = await A.leggi(dbd)
    limite, uscita = A.fra(d.oggi, entro), []
    nomi = {t.id: t.nome for t in d.tipi}
    for s in d.righe:
        c = d.contratto(s)
        comune = {"voce": SCHEDA, "oggetto": d.nome(s), "percorso": PERCORSO, "id": s.id, "contratto_id": s.contratto_id,
                  "responsabile": A.dato(c, "rup_email") if c is not None else None}  # fmt: skip
        if s.stato == N.DA_ISTRUIRE:
            t = A.termine(s, c, d.oggi)
            if t["scadenza"] and t["scadenza"] <= limite:
                uscita.append(Scadenza("subappalti", f"istanza:{s.id}:termine", t["scadenza"], "Risposta all'istanza di subappalto",
                                       dettaglio=f"{s.impresa}. Dopo il termine vale il silenzio-assenso", peso="alto", **comune))  # fmt: skip
        elif s.stato in N.IN_CORSO:
            for x in d.documenti.get(s.id, {}).values():
                if x.scadenza and x.scadenza <= limite:
                    uscita.append(Scadenza("subappalti", f"documento:{x.id}:scadenza", x.scadenza, f"{nomi.get(x.tipo_id, 'Documento')} in scadenza",
                                           dettaglio=s.impresa, **comune))  # fmt: skip
    return uscita
