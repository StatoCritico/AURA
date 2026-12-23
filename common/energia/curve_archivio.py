"""Curve di molti punti in un file solo: ZIP di CSV (il POD è nel nome del file o della sua cartella) oppure Excel con
un'ora per riga e un POD per colonna. Qui solo la lettura; la registrazione è quella di curve.py, un punto alla volta."""

from __future__ import annotations

import io
import zipfile
from pathlib import PurePosixPath

from common.energia import curve_dati as CD
from common.energia import importa as I

MAX_FILE, MAX_BYTE, MAX_BYTE_FILE = 5000, 300 * 1024 * 1024, 5 * 1024 * 1024


def leggi(contenuto: bytes, nome: str) -> tuple[dict[str, CD.Letta], list[dict[str, str]]]:
    """Misure per POD e file scartati con il motivo ({file, motivo})."""
    if nome.lower().endswith((".xlsx", ".xlsm", ".xls", ".csv")):
        try:
            fogli = I.leggi_fogli(contenuto, nome)
        except Exception as e:
            raise CD.CurvaNonValida("Il file non si legge come foglio di calcolo") from e
        errore = None
        for righe in fogli.values():
            try:
                return CD.leggi_matrice(righe), []
            except CD.CurvaNonValida as e:
                errore = errore or e
        raise errore or CD.CurvaNonValida("Il foglio di calcolo è vuoto")
    try:
        archivio = zipfile.ZipFile(io.BytesIO(contenuto))
    except zipfile.BadZipFile as e:
        raise CD.CurvaNonValida("Serve un file .zip con i CSV oppure un Excel o un CSV con un POD per colonna") from e
    return _leggi_zip(archivio)


def _leggi_zip(archivio: zipfile.ZipFile) -> tuple[dict[str, CD.Letta], list[dict[str, str]]]:
    file = [i for i in archivio.infolist() if i.filename.lower().endswith(".csv")]
    if not file:
        raise CD.CurvaNonValida("Nell'archivio non ci sono file CSV")
    if len(file) > MAX_FILE:
        raise CD.CurvaNonValida(f"Nell'archivio ci sono {len(file)} CSV: al massimo {MAX_FILE} per volta")
    uscita: dict[str, CD.Letta] = {}
    scartati: list[dict[str, str]] = []
    letti = 0
    for i in sorted(file, key=lambda x: (x.date_time, x.filename)):  # a parità di misura vale il file più recente
        try:
            if i.file_size > MAX_BYTE_FILE:
                raise CD.CurvaNonValida("troppo grande per essere la curva di un punto")
            if (letti := letti + i.file_size) > MAX_BYTE:
                raise CD.CurvaNonValida("archivio troppo grande: dividilo")
            pod = next((p for parte in reversed(PurePosixPath(i.filename).parts) if (p := CD.pod_dal_nome(parte))), None)
            if pod is None:
                raise CD.CurvaNonValida("nel nome del file e delle cartelle non c'è il POD")
            letta = CD.leggi_csv(archivio.read(i), orarie=True)
        except CD.CurvaNonValida as e:
            scartati.append({"file": i.filename, "motivo": str(e)})
            continue
        except (RuntimeError, zipfile.BadZipFile, NotImplementedError):  # protetto da password o rovinato
            scartati.append({"file": i.filename, "motivo": "non si apre: protetto da password o rovinato"})
            continue
        insieme = uscita.setdefault(pod, CD.Letta())
        for tutte, nuove in ((insieme.serie, letta.serie), (insieme.oraria, letta.oraria)):
            if diversi := sum(1 for t, v in nuove.items() if t in tutte and tutte[t] != v):
                insieme.avvisi.append(f"{PurePosixPath(i.filename).name}: {diversi} valori diversi da un altro file, vale il più recente")
            tutte.update(nuove)
        insieme.avvisi += letta.avvisi
    for l in uscita.values():
        l.avvisi = list(dict.fromkeys(l.avvisi))
    return uscita, scartati
