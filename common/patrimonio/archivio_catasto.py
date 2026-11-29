"""Cartella del catasto (visure in PDF e risultati di visura-api), dentro l'archivio dei file.

Il percorso si imposta in Archivi → Percorsi (chiave "catasto") e si legge con
`common/percorsi.py` dell'agente amministrazione. Finché quel modulo non c'è, o non ha la
chiave, vale in ordine:
  1. AURA_CATASTO_DIR (percorso assoluto);
  2. AURA_ARCHIVIO_CONTRATTI/catasto (cartella montata CONTRATTI);
  3. <ARCHIVIO_DIR>/catasto (archivio dell'app).

Interfaccia attesa da common/percorsi.py (da confermare, DOMANDE_patrimonio.md):
    percorso(chiave: str, *, sessione=None, ente_id=None) -> str | Path | None   (anche async)
"""

from __future__ import annotations

import hashlib
import inspect
import logging
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

log = logging.getLogger("aura.patrimonio")

CHIAVE = "catasto"
ESTENSIONI = {".pdf", ".json"}


async def _da_percorsi(sessione, ente_id: str | None) -> Path | None:
    try:
        from common import percorsi  # type: ignore[attr-defined]
    except ImportError:
        return None
    funzione = getattr(percorsi, "percorso", None)
    if funzione is None:
        log.warning("common/percorsi.py senza la funzione percorso(chiave): uso le variabili d'ambiente")
        return None
    try:
        try:
            valore = funzione(CHIAVE, sessione=sessione, ente_id=ente_id)
        except TypeError:
            valore = funzione(CHIAVE)
        if inspect.isawaitable(valore):
            valore = await valore
    except Exception as e:  # noqa: BLE001 - percorso non configurato: si ripiega
        log.warning("Percorso '%s' non disponibile da common/percorsi.py: %s", CHIAVE, e)
        return None
    return Path(valore) if valore else None


async def cartella_catasto(sessione=None, ente_id: str | None = None, archivio_dir: str | None = None) -> Path:
    """Cartella delle visure (creata se manca)."""
    # AURA_CATASTO_DIR esplicita vince sui Percorsi (installazioni particolari e test)
    cartella = Path(os.environ["AURA_CATASTO_DIR"]) if os.environ.get("AURA_CATASTO_DIR") else None
    if cartella is None:
        cartella = await _da_percorsi(sessione, ente_id)
    if cartella is None:
        if os.environ.get("AURA_ARCHIVIO_CONTRATTI"):
            cartella = Path(os.environ["AURA_ARCHIVIO_CONTRATTI"]) / "catasto"
        else:
            cartella = Path(archivio_dir or os.environ.get("ARCHIVIO_DIR") or "/var/lib/atti-pa/archivio") / "catasto"
    cartella.mkdir(parents=True, exist_ok=True)
    return cartella


def _pulito(testo: str) -> str:
    t = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_").upper() or "X"


def nome_file(
    comune: str, foglio: str, particella: str, subalterno: str | None, catasto: str | None, tipo: str,
    estensione: str, quando: datetime | None = None,
) -> str:
    """<COMUNE>/<COMUNE>_F<fg>_P<part>[_S<sub>]_<F|T>_<attuale|storica>_<aaaammgg-hhmmss>.<est>"""
    quando = quando or datetime.now()
    c = _pulito(comune)
    parti = [c, f"F{_pulito(foglio)}", f"P{_pulito(particella)}"]
    if subalterno:
        parti.append(f"S{_pulito(subalterno)}")
    parti += [(catasto or "FT").upper(), tipo, quando.strftime("%Y%m%d-%H%M%S")]
    return f"{c}/{'_'.join(parti)}.{estensione.lstrip('.')}"


def salva(cartella: Path, relativo: str, contenuto: bytes) -> tuple[Path, str]:
    """Scrive il file (senza sovrascrivere: aggiunge un numero) e ne dà percorso e impronta."""
    destinazione = (cartella / relativo).resolve()
    if cartella.resolve() not in destinazione.parents:
        raise ValueError("Percorso fuori dalla cartella del catasto")
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    finale, n = destinazione, 1
    while finale.exists():
        finale = destinazione.with_name(f"{destinazione.stem}_{n}{destinazione.suffix}")
        n += 1
    temporaneo = finale.with_suffix(finale.suffix + ".tmp")
    temporaneo.write_bytes(contenuto)
    temporaneo.replace(finale)
    return finale, hashlib.sha256(contenuto).hexdigest()


def elenca(cartella: Path) -> list[Path]:
    """File di visura nella cartella (anche nelle sottocartelle), dal più vecchio."""
    trovati = [p for p in cartella.rglob("*") if p.is_file() and p.suffix.lower() in ESTENSIONI]
    return sorted(trovati, key=lambda p: (p.stat().st_mtime, str(p)))


def impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with percorso.open("rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()
