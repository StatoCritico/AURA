#!/usr/bin/env python3
"""Genera mockup/icone.js con le icone Material usate dal mockup.

Le icone sono quelle di Google (Material Icons, licenza Apache 2.0), dal pacchetto npm
`@material-design-icons/svg` (scaricato e scompattato a mano: `npm pack @material-design-icons/svg`).
I nomi sono quelli di Flutter: `map_outlined` → outlined/map.svg, `help_outline` → outlined/help.svg,
`send` → filled/send.svg. Lo script cerca nei file .js del mockup tutte le stringe tra apici fatte di
minuscole, cifre e trattini bassi e tiene quelle che corrispondono a un'icona.

Uso: python3 genera_icone.py /percorso/del/pacchetto (la cartella con filled/ e outlined/)
"""

import json
import re
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
ALIAS = {
    "copy": "filled/content_copy",
    "edit_document": "filled/drive_file_rename_outline",
    "outgoing_mail": "outlined/forward_to_inbox",
    "warning_amber_rounded": "filled/warning_amber",
    "people_outline": "outlined/people",
    "label_outline": "outlined/label",
}


def file_icona(pacchetto: Path, nome: str) -> Path | None:
    if nome in ALIAS:
        p = pacchetto / f"{ALIAS[nome]}.svg"
        return p if p.exists() else None
    for suffisso, cartella in (("_outlined", "outlined"), ("_outline", "outlined")):
        if nome.endswith(suffisso):
            p = pacchetto / cartella / f"{nome[: -len(suffisso)]}.svg"
            return p if p.exists() else None
    p = pacchetto / "filled" / f"{nome}.svg"
    return p if p.exists() else None


def main() -> None:
    pacchetto = Path(sys.argv[1])
    nomi: set[str] = set()
    for js in QUI.glob("*.js"):
        if js.name == "icone.js":
            continue
        nomi |= set(re.findall(r"'([a-z0-9_]{2,40})'", js.read_text(encoding="utf-8")))
    icone = {}
    for nome in sorted(nomi):
        f = file_icona(pacchetto, nome)
        if f is None:
            continue
        svg = f.read_text(encoding="utf-8")
        interno = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", svg.strip())
        icone[nome] = interno
    testo = ("// Generato da genera_icone.py: icone Material di Google (Apache 2.0). Non modificare a mano.\n"
             "window.ICONE = " + json.dumps(icone, ensure_ascii=False, indent=0) + ";\n")
    (QUI / "icone.js").write_text(testo, encoding="utf-8")
    print(f"{len(icone)} icone scritte in icone.js")


if __name__ == "__main__":
    main()
