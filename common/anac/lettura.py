"""Lettura dei file open data di ANAC (https://dati.anticorruzione.it/opendata, CC BY-SA 4.0).

Che cosa pubblica ANAC (verificato il 22/12/2026):
- `cig-<anno>` e `smartcig-<anno>`: un file al mese per gli anni chiusi (`cig_csv_2025_08.zip`);
- `cig` e `smartcig`: aggiornamenti mensili `AAAAMM01-cig_csv.zip`. L'anno in corso sta SOLO qui: il
  dataset `cig-<anno>` nasce dopo la fine dell'anno;
- un dataset per ogni tipo di scheda (aggiudicazioni, aggiudicatari, avvio-contratto...): un file completo
  e gli aggiornamenti mensili. `cup` ha solo il file completo, rifatto ogni mese.

Non c'è ricerca lato server. Le API CKAN dell'elenco dei file rispondono spesso «Request Rejected» con
HTTP 200: i nomi sono regolari, quindi si chiedono direttamente i file. Con `Range: bytes=0-0` il portale dà
dimensione e data di modifica senza scaricare (HEAD invece è rifiutato).
"""

from __future__ import annotations

import csv
import io
import os
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from common import rete
from common.anac.modelli import TIPI_SCHEDA

BASE = os.environ.get("POPOLA_URL_ANAC") or "https://dati.anticorruzione.it/opendata"
INTESTAZIONI = {"User-Agent": "AURA open data (copia dei contratti dell'ente)"}
CIG, SMARTCIG = "cig", "smartcig"
SOLO_COMPLETO = {"cup"}
csv.field_size_limit(10 * 1024 * 1024)


class ErroreAnac(Exception):
    pass


@dataclass(frozen=True)
class FileAnac:
    dataset: str  # cig, smartcig o tipo di scheda
    nome: str
    cartella: str  # dataset del portale (cig-2025)
    data: date | None = None
    byte: int | None = None

    @property
    def url(self) -> str:
        return f"{BASE}/download/dataset/{self.cartella}/filesystem/{self.nome}.zip"


def mesi_recenti(oggi: date, quanti: int = 13) -> list[str]:
    """Etichette AAAAMM01 degli ultimi mesi, dalla più vecchia."""
    mesi, a, m = [], oggi.year, oggi.month
    for _ in range(quanti):
        mesi.append(f"{a}{m:02d}01")
        a, m = (a, m - 1) if m > 1 else (a - 1, 12)
    return mesi[::-1]


def candidati(dal_anno: int, oggi: date) -> list[FileAnac]:
    """File da chiedere, nell'ordine di lettura: prima i CIG (le schede si filtrano sui CIG dell'ente),
    per ogni dataset prima i file completi e poi gli aggiornamenti."""
    elenco = []
    for ds in (CIG, SMARTCIG):
        elenco += [FileAnac(ds, f"{ds}_csv_{a}_{m:02d}", f"{ds}-{a}")
                   for a in range(dal_anno, oggi.year + 1) for m in range(1, 13)]  # fmt: skip
        elenco += [FileAnac(ds, f"{x}-{ds}_csv", ds) for x in mesi_recenti(oggi)]
    for ds in TIPI_SCHEDA:
        elenco.append(FileAnac(ds, f"{ds}_csv", ds))
        if ds not in SOLO_COMPLETO:
            elenco += [FileAnac(ds, f"{x}-{ds}_csv", ds) for x in mesi_recenti(oggi)]
    return elenco


async def sonda(http: httpx.AsyncClient, f: FileAnac) -> FileAnac | None:
    """Dimensione e data del file senza scaricarlo; None se non esiste."""
    async with rete.flusso(http, f.url, intestazioni=INTESTAZIONI | {"Range": "bytes=0-0"}) as r:
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise ErroreAnac(f"{f.nome}: HTTP {r.status_code}")
        if "zip" not in r.headers.get("Content-Type", ""):
            raise ErroreAnac(f"{f.nome}: il portale di ANAC ha rifiutato la richiesta")
        intervallo = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
        lunghezza = intervallo.group(1) if intervallo else r.headers.get("Content-Length")
        try:
            data = parsedate_to_datetime(r.headers["Last-Modified"]).date()
        except (KeyError, ValueError, TypeError):
            data = None
        return FileAnac(f.dataset, f.nome, f.cartella, data, int(lunghezza) if lunghezza else None)


async def scarica(http: httpx.AsyncClient, f: FileAnac, cartella: str) -> Path:
    percorso = Path(cartella) / f"{f.nome}.zip"
    async with rete.flusso(http, f.url, intestazioni=INTESTAZIONI) as r:
        if r.status_code >= 400:
            raise ErroreAnac(f"{f.nome}: HTTP {r.status_code}")
        with percorso.open("wb") as uscita:
            async for pezzo in r.aiter_bytes(1024 * 1024):
                uscita.write(pezzo)
    if not zipfile.is_zipfile(percorso):
        percorso.unlink(missing_ok=True)
        raise ErroreAnac(f"{f.nome}: il file ricevuto non è uno ZIP completo")
    return percorso


def _righe_csv(testo, colonna: str, ammessi: set[str], nome: str) -> Iterator[dict[str, str]]:
    lettore = csv.reader(testo, delimiter=";")
    intestazioni = [h.strip().lower() for h in next(lettore, [])]
    if colonna not in intestazioni:
        raise ErroreAnac(f"{nome}: manca la colonna {colonna} (formato di ANAC cambiato?)")
    i = intestazioni.index(colonna)
    for valori in lettore:
        if len(valori) > i and valori[i].strip().upper() in ammessi:
            yield {h: v.strip() for h, v in zip(intestazioni, valori, strict=False)}


def _righe_con(grezzo, valore: bytes) -> list[bytes] | None:
    """Intestazione e righe di testo che contengono [valore]; None se una di queste è solo un pezzo di un record
    con un a capo dentro (virgolette dispari): allora il file va letto per intero con il modulo csv."""
    trovate = [grezzo.readline()]
    for riga in grezzo:
        if valore in riga:
            if riga.count(b'"') % 2:
                return None
            trovate.append(riga)
    return trovate


def righe(percorso: Path, colonna: str, ammessi: set[str]) -> Iterator[dict[str, str]]:
    """Righe del CSV con il valore di [colonna] fra gli [ammessi], come dizionari con le intestazioni minuscole.
    Una riga alla volta: i file aperti arrivano a 1 GB. Con un solo valore ammesso (il codice fiscale dell'ente)
    prima si scartano le righe di testo che non lo contengono: molto più veloce."""
    with zipfile.ZipFile(percorso) as z:
        for nome in z.namelist():
            if not nome.lower().endswith(".csv"):
                continue
            scelte = None
            if len(ammessi) == 1:
                with z.open(nome) as grezzo:
                    scelte = _righe_con(grezzo, next(iter(ammessi)).encode())
            if scelte is not None:
                testo = io.StringIO(b"".join(scelte).decode("utf-8-sig", errors="replace"), newline="")
                yield from _righe_csv(testo, colonna, ammessi, nome)
                continue
            with z.open(nome) as grezzo:
                testo = io.TextIOWrapper(grezzo, encoding="utf-8-sig", errors="replace", newline="")
                yield from _righe_csv(testo, colonna, ammessi, nome)
