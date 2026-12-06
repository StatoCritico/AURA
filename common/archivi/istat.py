"""Elenco ufficiale dei comuni italiani dell'ISTAT («Codici statistici delle unità amministrative
territoriali»), per Archivi → Popola da banche dati → Comuni (common/archivi/popola.py).

Fonte: https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/
Il collegamento permanente al file xlsx resta lo stesso a ogni aggiornamento (verificato il
30/11/2026: file aggiornato al 21/02/2026, 7.894 comuni). Il vecchio CSV allo stesso indirizzo
non è più aggiornato (gennaio 2024): si usa l'xlsx; il CSV resta leggibile (file caricato).
Licenza dei dati ISTAT: CC BY 4.0. L'indirizzo è configurabile (POPOLA_URL_ISTAT o richiesta).
"""

from __future__ import annotations

import csv
import io
import os
import re
import unicodedata
from typing import Any

import httpx

URL_ISTAT = os.environ.get("POPOLA_URL_ISTAT") or (
    "https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.xlsx")
PAGINA_ISTAT = "https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/"
ATTRIBUZIONE = "Fonte: ISTAT, «Elenco dei comuni italiani» (codici statistici delle unità amministrative), CC BY 4.0"
MAX_BYTE = 30 * 1024 * 1024

# campo -> inizi possibili dell'intestazione normalizzata (la più specifica prima)
COLONNE = {
    "codice_istat": ("codice_comune_formato_alfanumerico",),
    "denominazione": ("denominazione_in_italiano",),
    "denominazione_completa": ("denominazione_italiana_e_straniera",),
    "codice_regione": ("codice_regione",),
    "regione": ("denominazione_regione",),
    "provincia_nome": ("denominazione_dell_unita_territoriale_sovracomunale",),
    "provincia": ("sigla_automobilistica",),
    "codice_catastale": ("codice_catastale_del_comune",),
}


class FileIstatNonValido(ValueError):
    pass


def _norma_intestazione(testo: Any) -> str:
    t = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


def _mappa(intestazioni: list[Any]) -> dict[str, int]:
    norme = [_norma_intestazione(h) for h in intestazioni]
    mappa: dict[str, int] = {}
    for campo, inizi in COLONNE.items():
        for i, n in enumerate(norme):
            if any(n.startswith(x) for x in inizi):
                mappa[campo] = i
                break
    mancanti = [c for c in ("codice_istat", "denominazione", "provincia", "regione") if c not in mappa]
    if mancanti:
        raise FileIstatNonValido(f"Il file non sembra l'elenco dei comuni ISTAT: mancano le colonne {', '.join(mancanti)}")
    return mappa


def _testo(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _righe(tabella: list[list[Any]]) -> list[dict[str, Any]]:
    if not tabella:
        raise FileIstatNonValido("File vuoto")
    mappa = _mappa(tabella[0])
    righe = []
    for r in tabella[1:]:
        valori = {c: _testo(r[i]) if i < len(r) else "" for c, i in mappa.items()}
        codice = re.sub(r"\D", "", valori["codice_istat"])
        if not codice:
            continue
        valori["codice_istat"] = codice.zfill(6)
        valori["codice_regione"] = re.sub(r"\D", "", valori.get("codice_regione", "")).zfill(2)
        valori["provincia"] = valori["provincia"].upper()
        righe.append(valori)
    if not righe:
        raise FileIstatNonValido("Nessun comune nel file")
    return righe


def leggi_elenco(nome: str, dati: bytes) -> list[dict[str, Any]]:
    """Righe dell'elenco (xlsx del collegamento permanente o CSV con «;» in Windows-1252)."""
    if len(dati) > MAX_BYTE:
        raise FileIstatNonValido("File troppo grande per l'elenco dei comuni")
    if dati[:2] == b"PK":  # xlsx (ZIP); altrimenti CSV
        from openpyxl import load_workbook

        try:
            libro = load_workbook(io.BytesIO(dati), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001 - file non xlsx
            raise FileIstatNonValido(f"File xlsx non leggibile: {e}") from e
        foglio = libro.worksheets[0]
        tabella = [list(r) for r in foglio.iter_rows(values_only=True)]
        libro.close()
        return _righe(tabella)
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            testo = dati.decode(codifica)
            break
        except UnicodeDecodeError:
            continue
    else:
        testo = dati.decode("latin-1")
    return _righe([list(r) for r in csv.reader(io.StringIO(testo), delimiter=";")])


async def scarica(http, url: str | None = None) -> tuple[str, bytes]:
    """Scarica l'elenco; restituisce il nome del file e il contenuto. L'indirizzo si può cambiare
    nella pagina: passa dalla protezione SSRF di common/rete.py (solo siti pubblici, anche dopo i
    reindirizzamenti)."""
    from common import rete

    url = url or URL_ISTAT
    try:
        r = await rete.scarica(http, url, timeout=httpx.USE_CLIENT_DEFAULT, max_byte=MAX_BYTE,
                               intestazioni={"User-Agent": "AURA open data (Archivi, Popola da banche dati)"})  # fmt: skip
    except rete.UrlNonConsentito as e:
        if "limite" in str(e) or "grande" in str(e):
            raise FileIstatNonValido("File troppo grande per l'elenco dei comuni") from e
        raise
    if r.stato >= 400:
        raise FileIstatNonValido(f"L'elenco dei comuni non è stato scaricato: {url} ha risposto HTTP {r.stato}")
    return url.rsplit("/", 1)[-1] or "elenco.xlsx", r.contenuto


def regioni_province(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Regioni (in ordine di codice) con le loro province (sigla, nome, numero di comuni)."""
    regioni: dict[str, dict[str, Any]] = {}
    for r in righe:
        reg = regioni.setdefault(r.get("regione") or "—", {"regione": r.get("regione") or "—",
                                                            "codice": r.get("codice_regione") or "", "province": {}})
        p = reg["province"].setdefault(r.get("provincia") or "", {"sigla": r.get("provincia") or "",
                                                                   "nome": r.get("provincia_nome") or "", "comuni": 0})
        p["comuni"] += 1
    return [
        {**reg, "province": sorted(reg["province"].values(), key=lambda p: p["nome"])}
        for reg in sorted(regioni.values(), key=lambda x: (x["codice"], x["regione"]))
    ]
