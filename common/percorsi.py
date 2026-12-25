r"""Percorsi dell'archivio dei file di AURA (cartella montata CONTRATTI).

La radice è la cartella montata indicata da `AURA_ARCHIVIO_CONTRATTI` (la condivisione di rete
CONTRATTI montata nel container). I contratti seguono la struttura delle regole v04
(12_CONTRATTI/regole_cartelle_contratti_v04.md, D108), unica per tutte le categorie:

    CONTRATTI \ AA \ X \ AAXNN_SIGLA_OggettoBreve \ NN_Fase
    CONTRATTI \ AQNN_OggettoBreve \ NN_Fase                            (accordo quadro)
    CONTRATTI \ AQNN_OggettoBreve \ AQNNCANN_OggettoBreve \ NN_Fase   (contratto applicativo)
    CONTRATTI \ GSNN_OggettoBreve \ NN_Fase                            (global service, come gli AQ: 0109)
    CONTRATTI \ AA \ G \ AAGNN_SIGLA_OggettoBreve \ NN_Fase          (gara, come gli AAXNN: 0109)

e la cartella di ciascuno è `contratti.percorso_cartella` di NocoBase: la chiave "contratti" è
quindi la radice stessa (sottocartella "."). Catasto (visure), energia, normativa (archivio degli
atti dell'assistente specialistico), visure (SISTER e Consultazione personale, per ambito e sede) e bim (modelli IFC) hanno una sottocartella
configurabile per ente in Amministrazione -> Configurazione -> Percorsi (tabella `percorsi`); senza configurazione
valgono le variabili `AURA_SOTTOCARTELLA_<CHIAVE>` e poi i nomi predefiniti.

Uso dagli altri moduli:

    from common.percorsi import percorso, percorso_ente
    cartella = percorso("catasto")                              # solo ambiente/predefiniti
    cartella = await percorso_ente(sessione, ente_id, "catasto")  # con la configurazione dell'ente
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

AMBIENTE_RADICE = "AURA_ARCHIVIO_CONTRATTI"
RADICE_PREDEFINITA = "/mnt/CONTRATTI"

# chiave -> (etichetta, sottocartella predefinita)
# "." = la radice stessa (i contratti: AA\X\AAXNN_SIGLA_OggettoBreve sotto CONTRATTI)
RADICE_STESSA = "."
SOTTOCARTELLE: dict[str, tuple[str, str]] = {
    "contratti": ("Contratti (anno\\categoria\\AAXNN_SIGLA_Oggetto, AQ e GS nella radice, regole v04)", RADICE_STESSA),
    "catasto": ("Catasto (visure)", "CATASTO"),
    "energia": ("Energia", "ENERGIA"),
    # archivio degli atti dell'assistente specialistico (common/specialistica/archivio.py, 18/12/2026)
    "normativa": ("Normativa (archivio degli atti dell'assistente specialistico, per argomento)", "NORMATIVA"),
    # visure e mappe scaricate da SISTER o dalla Consultazione personale (common/patrimonio/cartelle_visure.py,
    # progettazione/aura_visure_sister.md, 19/12/2026): <ambito>\<sede>\aggiornata|storica|mappe
    "visure": ("Visure (per ambito e sede: aggiornata, storica, mappe)", "VISURE"),
    # modelli IFC, indici, allegati del giornale dei lavori (common/bim/archivio.py, 24/12/2026)
    "bim": ("BIM (modelli IFC per sede, giornale dei lavori)", "BIM"),
    # Contabilità → Liquidazione (common/contabilita/liquidazione.py, 23/12/2026)
    "fatture": ("Fatture in arrivo (Contabilità → Liquidazione le legge da qui e non le modifica)", "FATTURE"),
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
    if testo == RADICE_STESSA:
        return RADICE_STESSA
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
    """Cartella della funzione `chiave` (contratti, catasto, energia): radice + sottocartella
    configurata (o predefinita); "." è la radice stessa."""
    sotto = normalizza((configurate or {}).get(chiave) or predefinita(chiave))
    return radice() if sotto == RADICE_STESSA else radice() / sotto


async def sottocartelle(sessione, ente_id: str) -> dict[str, str]:
    """Sottocartella di ogni chiave per l'ente (configurata o predefinita)."""
    from sqlalchemy import select

    from common.models import Percorso

    righe = (await sessione.scalars(select(Percorso).where(Percorso.ente_id == ente_id))).all()
    salvate = {r.chiave: r.percorso for r in righe if r.chiave in SOTTOCARTELLE}
    return {k: salvate.get(k) or predefinita(k) for k in SOTTOCARTELLE}


async def percorso_ente(sessione, ente_id: str, chiave: str) -> Path:
    return percorso(chiave, await sottocartelle(sessione, ente_id))
