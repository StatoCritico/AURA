"""Il controllo dei codici di locali e asset sui modelli di una sede: ciò che serve sia all'API (routers/bim_codici.py, che lo fa
nella richiesta) sia alle automazioni (worker/src/bim_automazioni.py, dalla coda delle verifiche). Le regole stanno in codici.py."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import select

from common.bim import archivio as A
from common.bim import codici as C
from common.bim import ids as I
from common.bim import ontologia as O
from common.bim.modelli import PRONTO, BimModello, BimVerifica, BimVersione, adesso
from common.bim.modelli_codici import BimCodici
from common.bim.verifiche import VerificaNonValida
from common.models import Ente

CONTROLLO = "codici"
Scelti = list[tuple[BimModello, BimVersione]]


class SenzaFormati(VerificaNonValida):
    """L'ente non ha ancora scritto i formati dei suoi codici."""

    def __init__(self):
        super().__init__("I formati dei codici non sono ancora configurati: BIM → Verifica progetto → Codici → Formati")


async def configurazione(db, ente_id: str) -> dict[str, Any]:
    riga = await db.get(BimCodici, ente_id)
    return riga.dati if riga else C.VUOTA


async def configurazione_usabile(db, ente_id: str) -> dict[str, Any]:
    c = await configurazione(db, ente_id)
    if not c["regole"]:
        raise SenzaFormati
    return c


async def categorie(db, ente_id: str) -> C.Categorie:
    return C.Categorie(await O.carica(db, ente_id))


async def pronti(db, ente_id: str, sede_id: int, versioni: list[str] | None = None) -> tuple[Scelti, Scelti]:
    """(da leggere, gli altri) della sede con l'ultima versione pronta. Con [versioni] si leggono quelle; degli stessi modelli non
    si prendono altre versioni."""
    righe = (await db.execute(select(BimModello, BimVersione).join(BimVersione, BimVersione.modello_id == BimModello.id).where(
        BimModello.ente_id == ente_id, BimModello.eliminato_il.is_(None), BimModello.sede_id == sede_id, BimVersione.stato == PRONTO)
        .order_by(BimModello.titolo, BimVersione.numero))).all()  # fmt: skip
    ultime = {m.id: (m, v) for m, v in righe}
    if versioni is None:
        return list(ultime.values()), []
    scelte = {v.id: (m, v) for m, v in righe if v.id in versioni}
    if len(scelte) < len(set(versioni)):
        raise VerificaNonValida("Una versione scelta non è di questa sede o non è pronta")
    if len({m.id for m, _ in scelte.values()}) < len(scelte):
        raise VerificaNonValida("Scegliere una sola versione per ogni modello")
    presi = {m.id for m, _ in scelte.values()}
    return list(scelte.values()), [c for i, c in ultime.items() if i not in presi]


def da_leggere(base: Path, scelti: Scelti, elementi: Callable[[Path], Iterable[tuple[dict, dict]]]) -> list[C.Modello]:
    return [C.Modello(v.id, m.id, f"{m.titolo} (v{v.numero})", elementi(A.dentro(base, f"{v.cartella}/{A.INDICE}"))) for m, v in scelti]


async def nuova_verifica(db, *, ente_id: str, sede_id: int, scelti: Scelti, stato: str, creato_da: str | None, titolo: str | None = None) -> BimVerifica:
    """La riga di bim_verifiche del controllo, non ancora aggiunta alla sessione. `riprende`: l'ultimo controllo degli stessi modelli."""
    parametri: dict[str, Any] = {"controllo": CONTROLLO, "modelli": sorted(m.id for m, _ in scelti)}
    if prima := await I.precedente_di(db, ente_id, "dati", parametri):
        parametri["riprende"] = prima
    titolo = titolo or "Codici: " + ", ".join(f"{m.titolo} (v{v.numero})" for m, v in scelti)
    return BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo="dati", titolo=titolo[:255], sede_id=sede_id, versioni=[v.id for _, v in scelti],
                       parametri=parametri, stato=stato, creato_da=creato_da, creato_il=adesso())  # fmt: skip


async def codice_sede(db, dbn, ente_id: str, sede_id: int, ente_dati: str = "") -> str | None:
    """Il codice della sede nelle tabelle dei dati ([dbn]); None se l'ente non le vede o la sede non c'è."""
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Sede

    if (codice := ente_dati.strip()) and await db.scalar(select(Ente.codice).where(Ente.id == ente_id)) != codice:
        return None
    sede = await scrittura.leggi(dbn, Sede, sede_id)
    return sede.codice if sede is not None else None
