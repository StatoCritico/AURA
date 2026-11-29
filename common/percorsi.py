"""Percorsi dell'archivio dei file di AURA (cartella montata CONTRATTI).

La radice è la cartella montata indicata da `AURA_ARCHIVIO_CONTRATTI` (es. la condivisione
di rete CONTRATTI montata nel container). Ogni funzione archivia in una sua sottocartella,
configurabile per ente in Amministrazione -> Percorsi (tabella `percorsi`); senza
configurazione valgono le variabili `AURA_SOTTOCARTELLA_<CHIAVE>` e poi i nomi predefiniti.

Uso dagli altri moduli:

    from common.percorsi import percorso, percorso_ente
    cartella = percorso("gare")                              # solo ambiente/predefiniti
    cartella = await percorso_ente(sessione, ente_id, "gare")  # con la configurazione dell'ente
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

AMBIENTE_RADICE = "AURA_ARCHIVIO_CONTRATTI"
RADICE_PREDEFINITA = "/mnt/CONTRATTI"

# chiave -> (etichetta, sottocartella predefinita)
SOTTOCARTELLE: dict[str, tuple[str, str]] = {
    "affidamenti_diretti": ("Affidamenti diretti", "AFFIDAMENTI_DIRETTI"),
    "accordi_quadro": ("Accordi quadro", "ACCORDI_QUADRO"),
    "gare": ("Gare", "GARE"),
    "catasto": ("Catasto (visure)", "CATASTO"),
    "energia": ("Energia", "ENERGIA"),
}

# segmenti ammessi: lettere, cifre, spazio, punto, trattino, trattino basso (niente "..")
_SEGMENTO = re.compile(r"^[A-Za-z0-9À-ÿ _.\-]{1,100}$")


class PercorsoNonValido(ValueError):
    pass


def radice() -> Path:
    return Path(os.environ.get(AMBIENTE_RADICE) or RADICE_PREDEFINITA)


def predefinita(chiave: str) -> str:
    if chiave not in SOTTOCARTELLE:
        raise KeyError(f"Percorso sconosciuto: {chiave}")
    return os.environ.get(f"AURA_SOTTOCARTELLA_{chiave.upper()}") or SOTTOCARTELLE[chiave][1]


def normalizza(sottocartella: str) -> str:
    """Sottocartella relativa alla radice, con "/" tra i livelli; rifiuta percorsi assoluti,
    ".." e caratteri strani (la cartella è montata da una condivisione Windows)."""
    testo = (sottocartella or "").strip().replace("\\", "/").strip("/")
    if not testo:
        raise PercorsoNonValido("Indica il nome della sottocartella")
    parti = PurePosixPath(testo).parts
    if len(parti) > 5:
        raise PercorsoNonValido("Al massimo 5 livelli di sottocartelle")
    for p in parti:
        if p in (".", "..") or not _SEGMENTO.match(p) or p != p.strip():
            raise PercorsoNonValido(f"Nome di cartella non ammesso: {p!r}")
    return "/".join(parti)


def percorso(chiave: str, configurate: dict[str, str] | None = None) -> Path:
    """Cartella della funzione `chiave` (affidamenti_diretti, accordi_quadro, gare, catasto,
    energia): radice + sottocartella configurata (o predefinita)."""
    sotto = (configurate or {}).get(chiave) or predefinita(chiave)
    return radice() / normalizza(sotto)


async def sottocartelle(sessione, ente_id: str) -> dict[str, str]:
    """Sottocartella di ogni chiave per l'ente (configurata o predefinita)."""
    from sqlalchemy import select

    from common.models import Percorso

    righe = (await sessione.scalars(select(Percorso).where(Percorso.ente_id == ente_id))).all()
    salvate = {r.chiave: r.percorso for r in righe if r.chiave in SOTTOCARTELLE}
    return {k: salvate.get(k) or predefinita(k) for k in SOTTOCARTELLE}


async def percorso_ente(sessione, ente_id: str, chiave: str) -> Path:
    return percorso(chiave, await sottocartelle(sessione, ente_id))
