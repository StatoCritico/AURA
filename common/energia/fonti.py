"""Energia – fonte prevalente quando Elyx, Ento, il distributore o un file danno valori diversi per lo stesso dato.

Decisione dell'ufficio (23/12/2026): curve da Ento, consumi e bollette da Elyx; l'amministratore può cambiare l'ordine
in Energia → Collegamenti → Impostazioni. Tabella `energia_fonti_ordine` (migrazione 0148), una riga per ambito: finché
la riga, o la tabella, non c'è vale l'ordine predefinito. L'ordine si applica alla registrazione delle curve (curve.py),
ai volumi dei contatori (consumi.py), alla sincronizzazione (collegamenti.py) e a mcp-energia (strumenti.py).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.registro import RegolaViolata
from common.nocobase import scrittura
from common.nocobase.db import colonne_tabella
from common.nocobase.modelli import BaseNocobase, _i, _id, _Sistema

CURVE, CONSUMI = "curve", "consumi"
NOMI = {"elyx": "Elyx", "ento": "Ento", "e_distribuzione": "e-distribuzione", "acquirente_unico": "Portale Consumi",
        "distributore": "Distributore", "file": "File caricato a mano", "foglio": "Foglio Excel"}  # fmt: skip
AMBITI = {CURVE: "Curve di carico", CONSUMI: "Consumi, bollette e contatori"}
PREDEFINITI: dict[str, tuple[str, ...]] = {
    CURVE: ("ento", "e_distribuzione", "acquirente_unico", "elyx", "file"),
    CONSUMI: ("elyx", "distributore", "ento", "foglio"),
}


class OrdineFonti(_Sistema, BaseNocobase):
    """Ordine delle fonti di un ambito: la prima prevale."""

    __tablename__ = "energia_fonti_ordine"
    __table_args__ = (UniqueConstraint("ambito", name="uq_energia_fonti_ordine"),)

    id: Mapped[int] = _id()
    ambito: Mapped[str] = mapped_column(String(10), info=_i("Ambito", tipo="scelta", opzioni=list(AMBITI)))
    ordine: Mapped[str] = mapped_column(String(200), info=_i("Fonti", aiuto="Separate da virgole, prima quella che prevale"))


def completa(ambito: str, scelte: list[str] | tuple[str, ...]) -> list[str]:
    """Le fonti scelte, poi quelle mancanti nell'ordine predefinito; i nomi sconosciuti si ignorano."""
    noti = PREDEFINITI[ambito]
    return list(dict.fromkeys([*(f for f in scelte if f in noti), *noti]))


async def ordine(s, ambito: str) -> list[str]:
    riga = None
    if await colonne_tabella(s, OrdineFonti.__tablename__) is not None:
        riga = await s.scalar(select(OrdineFonti.ordine).where(OrdineFonti.ambito == ambito, OrdineFonti.valido_al.is_(None)))
    return completa(ambito, (riga or "").split(","))


def posto(fonti: list[str], fonte: str | None) -> int:
    """Posizione nell'ordine: più bassa = prevale; una fonte fuori elenco viene per ultima."""
    return fonti.index(fonte) if fonte in fonti else len(fonti)


async def imposta(s, ambito: str, scelte: list[str], utente: str) -> bool:
    """Salva l'ordine; True se è cambiato. Il commit lo fa il chiamante."""
    if ambito not in AMBITI:
        raise RegolaViolata("Ambito non previsto")
    if len(set(scelte)) != len(scelte) or set(scelte) != set(PREDEFINITI[ambito]):
        raise RegolaViolata(f"{AMBITI[ambito]}: indica una volta ognuna di queste fonti: {', '.join(PREDEFINITI[ambito])}")
    if scelte == await ordine(s, ambito):
        return False
    r = await s.scalar(select(OrdineFonti).where(OrdineFonti.ambito == ambito))
    if r is None:
        await scrittura.inserisci(s, OrdineFonti, utente, {"ambito": ambito, "ordine": ",".join(scelte)})
        return True
    r.ordine, r.valido_al = ",".join(scelte), None
    scrittura.segna_modifica(r, utente)
    await s.flush()
    return True


async def vista(s) -> list[dict[str, Any]]:
    return [{"ambito": a, "etichetta": e, "fonti": [{"chiave": f, "etichetta": NOMI[f]} for f in await ordine(s, a)],
             "predefinito": list(PREDEFINITI[a])} for a, e in AMBITI.items()]  # fmt: skip
