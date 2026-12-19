"""Codici Belfiore (codici catastali) dei comuni, dall'elenco ufficiale dei comuni dell'ISTAT (18/12/2026).

Il catasto e il WFS delle particelle dell'Agenzia delle Entrate indicano il comune con il **codice
Belfiore** (una lettera e tre cifre, es. H501 = Roma, lo stesso del codice fiscale), la tabella
`comuni` di NocoBase con il **codice ISTAT** (sei cifre). I due codici sono diversi: l'ISTAT cambia
quando un comune passa a un'altra provincia (Novafeltria nel 2009), il Belfiore no; una fusione di
comuni dà un Belfiore nuovo. L'elenco dei comuni italiani dell'ISTAT li ha entrambi, riga per riga
(colonne «Codice Comune formato alfanumerico» e «Codice Catastale del comune»):

    https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.csv

(CC BY 3.0 IT; testo separato da «;», codifica Windows-1252). Decisione dell'utente del 18/12/2026:
il codice si prende dall'ISTAT e **il worker lo aggiorna a intervalli regolari**
(PATRIMONIO_ISTAT_GIORNI, 7 giorni; worker/src/belfiore.py) nel file
`<ARCHIVIO_DIR>/istat/comuni_belfiore.json`, che API e worker leggono. Finché il file non c'è (primo
avvio, sito dell'ISTAT irraggiungibile) vale la copia inclusa in AURA, `dati/comuni_belfiore.json`,
ricavata dallo stesso elenco (si rigenera con
`python -m common.patrimonio.belfiore <file.csv>`).

Formato del file: {"versione": 1, "aggiornato": ISO, "fonte": url, "comuni": {istat: [belfiore, nome, sigla]}}.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

log = logging.getLogger("patrimonio.belfiore")

URL_ISTAT = "https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.csv"
CARTELLA = "istat"  # nella cartella dell'archivio (ARCHIVIO_DIR), condivisa da API e worker
FILE = "comuni_belfiore.json"
INCLUSO = Path(__file__).with_name("dati") / FILE
GIORNI = 7  # ogni quanti giorni il worker riscarica l'elenco
RIPROVA = 6 * 3600  # secondi: dopo un errore si riprova
MINIMO = 7000  # comuni attesi almeno (7.896 al 2026): un elenco più corto è un errore del sito
AGENTE = "AURA-patrimonio/1.0 (+https://github.com/StatoCritico/AURA; codici catastali dei comuni)"
VERSIONE = 1


def url() -> str:
    return os.environ.get("PATRIMONIO_ISTAT_COMUNI_URL", URL_ISTAT).strip()


def giorni() -> float:
    try:
        return float(os.environ.get("PATRIMONIO_ISTAT_GIORNI", "") or GIORNI)
    except ValueError:
        return GIORNI


def cartella(archivio_dir: str | Path) -> Path:
    return Path(archivio_dir) / CARTELLA


def percorso(archivio_dir: str | Path | None) -> Path | None:
    return cartella(archivio_dir) / FILE if archivio_dir else None


# --------------------------------------------------------------------------- lettura dell'elenco ISTAT

def _testo(dati: bytes | str) -> str:
    if isinstance(dati, str):
        return dati
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            return dati.decode(codifica)
        except UnicodeDecodeError:
            continue
    return dati.decode("latin-1")


def _colonna(titoli: list[str], *parole: str) -> int:
    norm = [" ".join(t.lower().split()) for t in titoli]
    for i, t in enumerate(norm):
        if all(p in t for p in parole):
            return i
    raise ValueError(f"colonna con «{' '.join(parole)}» non trovata nell'elenco dei comuni")


def leggi_csv(dati: bytes | str) -> dict[str, list[str]]:
    """{istat: [belfiore, nome, sigla]} dall'elenco dei comuni italiani dell'ISTAT (CSV con «;»)."""
    righe = list(csv.reader(io.StringIO(_testo(dati)), delimiter=";"))
    if not righe:
        raise ValueError("elenco dei comuni vuoto")
    t = righe[0]
    i_istat = _colonna(t, "codice comune", "alfanumerico")
    i_bel = _colonna(t, "codice catastale")
    i_nome = _colonna(t, "denominazione in italiano")
    try:
        i_sigla = _colonna(t, "sigla automobilistica")
    except ValueError:
        i_sigla = None
    uscita: dict[str, list[str]] = {}
    for r in righe[1:]:
        if len(r) <= max(i_istat, i_bel, i_nome):
            continue
        istat, bel = r[i_istat].strip(), r[i_bel].strip().upper()
        if len(istat) == 6 and istat.isdigit() and len(bel) == 4 and bel[0].isalpha() and bel[1:].isdigit():
            uscita[istat] = [bel, r[i_nome].strip(), (r[i_sigla].strip().upper() if i_sigla is not None else "")]
    return uscita


# --------------------------------------------------------------------------- tabella in memoria

class Tabella:
    def __init__(self, comuni: dict[str, list[str]], aggiornato: str | None, fonte: str):
        self.comuni = comuni
        self.aggiornato = aggiornato
        self.fonte = fonte
        self.per_belfiore = {v[0]: k for k, v in comuni.items()}

    def belfiore(self, istat: str | None) -> str | None:
        v = self.comuni.get(str(istat or "").strip().zfill(6)) if istat else None
        return v[0] if v else None

    def istat(self, belfiore: str | None) -> str | None:
        return self.per_belfiore.get(str(belfiore or "").strip().upper())

    def nome(self, belfiore: str | None) -> str | None:
        i = self.istat(belfiore)
        return self.comuni[i][1] if i else None

    def info(self) -> dict:
        return {"comuni": len(self.comuni), "aggiornato": self.aggiornato, "fonte": self.fonte}


_cache: dict[str, tuple[float, Tabella]] = {}


def _leggi_file(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("comuni"), dict) and len(d["comuni"]) >= MINIMO else None


def tabella(archivio_dir: str | Path | None = None) -> Tabella:
    """Tabella dei codici: il file aggiornato dal worker se c'è (riletto quando cambia), altrimenti
    la copia inclusa."""
    for p, incluso in ((percorso(archivio_dir), False), (INCLUSO, True)):
        if p is None:
            continue
        try:
            mtime = p.stat().st_mtime
        except OSError:
            continue
        chiave = str(p)
        c = _cache.get(chiave)
        if c and c[0] == mtime:
            return c[1]
        d = _leggi_file(p)
        if d is None:
            continue
        t = Tabella(d["comuni"], d.get("aggiornato"), "copia inclusa in AURA" if incluso else d.get("fonte") or "ISTAT")
        _cache[chiave] = (mtime, t)
        return t
    return Tabella({}, None, "nessuna")


# --------------------------------------------------------------------------- aggiornamento (worker)

def stato(archivio_dir: str | Path) -> dict:
    p = cartella(archivio_dir) / "stato.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _scrivi(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


def dovuto(archivio_dir: str | Path, adesso: float | None = None) -> bool:
    """Vero se l'elenco va riscaricato: mai scaricato, più vecchio di PATRIMONIO_ISTAT_GIORNI, ultimo
    tentativo fallito da più di RIPROVA secondi. 0 giorni = aggiornamento spento."""
    if not archivio_dir or giorni() <= 0 or not url():
        return False
    adesso = time.time() if adesso is None else adesso
    s = stato(archivio_dir)
    ultimo_ok = float(s.get("ok_il") or 0)
    if s.get("errore") and adesso - float(s.get("tentato_il") or 0) < RIPROVA:
        return False
    return adesso - ultimo_ok >= giorni() * 86400


async def aggiorna(archivio_dir: str | Path, client: httpx.AsyncClient | None = None) -> dict:
    """Scarica l'elenco dell'ISTAT e riscrive il file dei codici; esito in `istat/stato.json`."""
    adesso = time.time()
    esito: dict = {"tentato_il": adesso, "quando": datetime.now().isoformat(timespec="seconds"), "fonte": url()}
    proprio = client is None
    client = client or httpx.AsyncClient(timeout=60, follow_redirects=True, headers={"User-Agent": AGENTE})
    try:
        r = await client.get(url())
        if r.status_code != 200:
            raise ValueError(f"l'ISTAT risponde {r.status_code}")
        comuni = leggi_csv(r.content)
        if len(comuni) < MINIMO:
            raise ValueError(f"elenco troppo corto ({len(comuni)} comuni): tenuto quello di prima")
        vecchio = _leggi_file(cartella(archivio_dir) / FILE) or {}
        cambiati = sum(1 for k, v in comuni.items() if (vecchio.get("comuni") or {}).get(k) != v)
        _scrivi(cartella(archivio_dir) / FILE, {"versione": VERSIONE, "aggiornato": esito["quando"], "fonte": url(),
                                                "comuni": comuni})  # fmt: skip
        esito |= {"ok_il": adesso, "comuni": len(comuni), "cambiati": cambiati, "errore": None}
    except (httpx.HTTPError, ValueError, OSError) as e:
        prima = stato(archivio_dir)
        esito |= {"ok_il": prima.get("ok_il"), "comuni": prima.get("comuni"), "errore": f"{type(e).__name__}: {e}"[:300]}
    finally:
        if proprio:
            await client.aclose()
    try:
        _scrivi(cartella(archivio_dir) / "stato.json", esito)
    except OSError:
        log.warning("Codici Belfiore: impossibile scrivere %s", cartella(archivio_dir))
    return esito


def scrivi_incluso(sorgente: str | Path, destinazione: Path = INCLUSO) -> int:
    """Rigenera la copia inclusa da un elenco ISTAT scaricato (uso: python -m common.patrimonio.belfiore file.csv)."""
    comuni = leggi_csv(Path(sorgente).read_bytes())
    if len(comuni) < MINIMO:
        raise ValueError(f"elenco troppo corto ({len(comuni)} comuni)")
    _scrivi(destinazione, {"versione": VERSIONE, "aggiornato": datetime.now().isoformat(timespec="seconds"),
                           "fonte": URL_ISTAT, "comuni": dict(sorted(comuni.items()))})  # fmt: skip
    return len(comuni)


if __name__ == "__main__":  # pragma: no cover
    print(scrivi_incluso(sys.argv[1]), "comuni")
