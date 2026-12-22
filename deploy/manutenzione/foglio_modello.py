"""AURA, modelli Excel: estrae dal modello il file .xlsx di partenza o lo sostituisce.

    python deploy/manutenzione/foglio_modello.py estrai MODELLO.yaml FILE.xlsx
    python deploy/manutenzione/foglio_modello.py inserisci MODELLO.yaml FILE.xlsx

Dopo «inserisci» il modello si ricontrolla: le celle indicate in `foglio.celle` devono esistere
ancora nel posto giusto (se si aggiungono righe o colonne vanno aggiornate a mano). Il file .xlsx
non deve contenere dati di contratti veri. Descrizione: progettazione/aura_modelli_excel.md.
"""

from __future__ import annotations

import base64
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

import yaml  # noqa: E402

from common.foglio import leggi_base64  # noqa: E402
from common.modelli import ModelloNonValido, leggi_modello  # noqa: E402

_CONTENUTO = re.compile(r"^(  contenuto:).*?(?=^  \w|^\S|\Z)", re.S | re.M)


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] not in ("estrai", "inserisci"):
        print(__doc__)
        return 2
    modello, file = Path(sys.argv[2]), Path(sys.argv[3])
    testo = modello.read_text(encoding="utf-8")
    inizio = testo.find("\nfoglio:")
    if inizio < 0:
        print("Il modello non ha il blocco «foglio»")
        return 1
    if sys.argv[1] == "estrai":
        file.write_bytes(leggi_base64(yaml.safe_load(testo)["foglio"]["contenuto"]))
        print(f"Creato {file}")
        return 0
    codice = base64.b64encode(file.read_bytes()).decode()
    blocco, n = _CONTENUTO.subn(lambda m: f"{m.group(1)} {codice}\n", testo[inizio + 1 :], count=1)
    if n != 1:
        print("Nel blocco «foglio» manca la voce «contenuto»")
        return 1
    nuovo = testo[: inizio + 1] + blocco
    try:
        leggi_modello(nuovo)
    except ModelloNonValido as e:
        print(e)
        return 1
    modello.write_text(nuovo, encoding="utf-8")
    print(f"Aggiornato {modello}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
