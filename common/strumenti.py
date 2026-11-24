"""Strumenti (progettazione/strumenti.md): funzioni comuni ad API e worker per i lavori della
tabella strumenti_lavori. Oggi uno strumento: da PDF a documento modificabile (DOCX o ODT).

I file di un lavoro stanno nell'archivio in strumenti/<id>/: il PDF caricato
(originale.pdf) e il documento prodotto (risultato.<formato>)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from common import archivio
from common.models import StrumentoLavoro

PDF_EDITABILE = "PDF_EDITABILE"
FORMATI = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "odt": "application/vnd.oasis.opendocument.text",
}


def cartella_lavoro(lavoro_id: str) -> str:
    return f"strumenti/{lavoro_id}"


def percorso_originale(lavoro_id: str) -> str:
    return f"{cartella_lavoro(lavoro_id)}/originale.pdf"


def percorso_risultato(lavoro_id: str, formato: str) -> str:
    return f"{cartella_lavoro(lavoro_id)}/risultato.{formato}"


def nome_risultato(nome_pdf: str, formato: str) -> str:
    """Nome del documento da scaricare: quello del PDF con l'estensione del formato, in
    caratteri semplici (va nell'intestazione Content-Disposition): "Delibera n° 4.pdf" ->
    "Delibera n 4.docx"."""
    base = unicodedata.normalize("NFKD", Path(nome_pdf).stem).encode("ascii", "ignore").decode()
    base = re.sub(r"\s+", " ", re.sub(r"[^\w.\- ]", "", base)).strip(" .") or "documento"
    return f"{base[:120]}.{formato}"


def elimina_file(cartella: str, lavoro: StrumentoLavoro) -> None:
    """Cancella dall'archivio i file del lavoro e la sua cartella, se vuota."""
    percorsi = [(lavoro.richiesta or {}).get("percorso"), (lavoro.risultato or {}).get("percorso")]
    for percorso in filter(None, percorsi):
        try:
            archivio.elimina(cartella, percorso)
        except archivio.FileNonInArchivio:
            pass
    try:
        (Path(cartella) / cartella_lavoro(lavoro.id)).rmdir()
    except OSError:
        pass  # già tolta o con altri file
