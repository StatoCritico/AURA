"""Indirizzi delle pagine di AURA, da mettere nelle e-mail (28/12/2026).

Ogni voce del menu, sottomenu e scheda ha il suo:

    pagina("https://aura.ente.it", "patrimonio", "Sedi", "Terreni")   https://aura.ente.it/vai/patrimonio/sedi/terreni
    pagina(indirizzo, "patrimonio", "Sedi", id=12)                    …/vai/patrimonio/sedi?id=12  (la scheda della sede 12)

Dopo la chiave della voce (`common/gruppi.py`) si scrivono i nomi delle schede come si leggono nel menu. L'app li riconosce da
sola (`frontend/src/lib/stato/percorso.dart`, che ha la stessa [pezzo]); chi non ha ancora fatto l'accesso lo fa e arriva alla
pagina, chi non ha il permesso legge perché non la vede. L'elenco completo è in `progettazione/aura_collegamenti.md`.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

from common import gruppi

# schede che ne raccolgono altre, senza un permesso proprio (frontend: gruppi_schede.dart e manutenzione_page.dart)
GRUPPI = {
    "amministrazione": ("Organizzazione", "Configurazione"),
    "manutenzione": ("Impianti elettrici", "Impianti meccanici", "Sanità"),
}


def pezzo(etichetta: str) -> str:
    """«Attività soggette» → «attivita-soggette»; il conteggio in fondo («Modelli di atto (12)») non conta."""
    s = unicodedata.normalize("NFD", re.sub(r"\s*\(\d+\)$", "", etichetta).lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub("[^a-z0-9]+", "-", s).strip("-")


def percorso(voce: str, *schede: str, id: int | str | None = None, oggetto: str | None = None) -> str:
    """Il percorso senza il nome del server; [oggetto] è la segnalazione o l'approvazione del BIM da aprire. Una voce o una prima scheda che non esiste è un errore di chi scrive il codice."""
    if voce not in gruppi.PRINCIPALI:
        raise ValueError(f"Voce del menu sconosciuta: {voce}")
    note = {pezzo(e) for k, e, p in gruppi.VOCI_MENU if p == voce and k not in gruppi.RIGHE_MACRO} | {pezzo(g) for g in GRUPPI.get(voce, ())}
    if schede and note and pezzo(schede[0]) not in note:
        raise ValueError(f"Scheda sconosciuta in {voce}: {schede[0]}")
    base = "/vai/" + "/".join([pezzo(voce), *(pezzo(s) for s in schede)])
    if oggetto:
        return f"{base}?oggetto={quote(oggetto, safe='')}"
    return base if id is None else f"{base}?id={id}"


def pagina(indirizzo: str | None, voce: str, *schede: str, id: int | str | None = None, oggetto: str | None = None) -> str | None:
    """L'indirizzo completo; None se l'ente non ha un dominio (`posta.indirizzo_app`): nell'e-mail resta il nome della pagina."""
    p = percorso(voce, *schede, id=id, oggetto=oggetto)
    return f"{indirizzo.rstrip('/')}{p}" if indirizzo else None
