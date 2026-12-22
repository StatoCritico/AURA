"""Banca Dati Nazionale dei Contratti Pubblici (BDNCP) di ANAC, open data, per Archivi → Popola da
banche dati → Contratti e Operatori (common/archivi/popola.py).

Fonti (portale CKAN https://dati.anticorruzione.it/opendata, verificato il 30/11/2026):
- dataset `cig-<anno>`: un file al mese, `cig_csv_<anno>_<mm>.zip` (30–120 MB compressi ciascuno),
  con una riga per CIG (e per CPV) e il codice fiscale della stazione appaltante
  (`cf_amministrazione_appaltante`);
- dataset `aggiudicatari`: `aggiudicatari_csv.zip` (tutti gli anni, circa 760 MB) e gli
  aggiornamenti mensili `AAAAMM01-aggiudicatari_csv.zip`, con CIG, codice fiscale, denominazione,
  ruolo e tipo di soggetto.
Licenza dichiarata nel portale: Creative Commons Attribution Share-Alike 4.0 (CC BY-SA 4.0).

I file sono grandi: li scarica il worker su file temporanei, li legge riga per riga dentro lo ZIP e
tiene solo le righe della stazione appaltante (codice fiscale dell'ente, configurabile) e
dell'anno. L'elenco dei file si chiede alle API CKAN (`package_show`); se non risponde si usano i
nomi abituali.
"""

from __future__ import annotations

import csv
import io
import os
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx

BASE = os.environ.get("POPOLA_URL_ANAC") or "https://dati.anticorruzione.it/opendata"
ATTRIBUZIONE = "Fonte: ANAC, Banca Dati Nazionale dei Contratti Pubblici (open data), CC BY-SA 4.0"
INTESTAZIONI = {"User-Agent": "AURA open data (Archivi, Popola da banche dati)"}
csv.field_size_limit(10 * 1024 * 1024)


class ErroreAnac(Exception):
    pass


def url_cig(anno: int, mese: int) -> str:
    return f"{BASE}/download/dataset/cig-{anno}/filesystem/cig_csv_{anno}_{mese:02d}.zip"


def url_aggiudicatari() -> str:
    return f"{BASE}/download/dataset/aggiudicatari/filesystem/aggiudicatari_csv.zip"


def norma_cf(valore: Any) -> str:
    """Codice fiscale o partita IVA confrontabile: maiuscole, solo lettere e cifre, senza "IT"
    davanti a una partita IVA, 11 cifre per le partite IVA scritte senza zeri iniziali."""
    t = re.sub(r"[^A-Z0-9]", "", str(valore or "").upper())
    if re.fullmatch(r"IT\d{11}", t):
        t = t[2:]
    if t.isdigit() and 8 <= len(t) < 11:
        t = t.zfill(11)
    return t


def _norma_intestazione(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")


def _numero(v: Any) -> float | None:
    t = str(v or "").strip()
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        return float(Decimal(t))
    except InvalidOperation:
        return None


async def risorse(http: httpx.AsyncClient, dataset: str) -> list[dict[str, str]]:
    """Risorse CSV di un dataset del portale (nome, url); [] se le API non rispondono."""
    try:
        r = await http.get(f"{BASE}/api/3/action/package_show", params={"id": dataset}, headers=INTESTAZIONI)
        r.raise_for_status()
        ris = (r.json().get("result") or {}).get("resources") or []
    except (httpx.HTTPError, ValueError):
        return []
    return [{"nome": x.get("name") or "", "url": x.get("url") or ""} for x in ris
            if (x.get("url") or "").lower().endswith("_csv.zip") or re.search(r"cig_csv_\d{4}_\d{2}\.zip$", x.get("url") or "")]


async def file_cig(http: httpx.AsyncClient, anno: int, mesi: list[int] | None = None) -> list[str]:
    """Indirizzi dei file mensili dei CIG dell'anno (filtrati per mese se richiesto)."""
    mesi = mesi or list(range(1, 13))
    trovati = {}
    for x in await risorse(http, f"cig-{anno}"):
        m = re.search(rf"cig_csv_{anno}_(\d{{2}})\.zip$", x["url"])
        if m:
            trovati[int(m.group(1))] = x["url"]
    if not trovati:
        trovati = {m: url_cig(anno, m) for m in range(1, 13)}
    return [trovati[m] for m in sorted(trovati) if m in mesi]


def file_cig_aggiornamenti(anno: int) -> list[str]:
    """Aggiornamenti mensili del dataset `cig`: per l'anno in corso `cig-<anno>` non esiste ancora (nasce ad
    anno finito) e i CIG stanno solo qui, da quello di febbraio a quello del gennaio dopo."""
    etichette = [f"{anno}{m:02d}01" for m in range(2, 13)] + [f"{anno + 1}0101"]
    return [f"{BASE}/download/dataset/cig/filesystem/{x}-cig_csv.zip" for x in etichette]


async def file_aggiudicatari(http: httpx.AsyncClient, anno: int) -> list[str]:
    """Il file completo e gli aggiornamenti mensili dall'anno indicato in poi."""
    url = [x["url"] for x in await risorse(http, "aggiudicatari")]
    completo = [u for u in url if u.endswith("/aggiudicatari_csv.zip")] or [url_aggiudicatari()]
    aggiornamenti = sorted(u for u in url if (m := re.search(r"/(\d{4})\d{4}-aggiudicatari_csv\.zip$", u))
                           and int(m.group(1)) >= anno)
    if not aggiornamenti:  # elenco non disponibile (le API del portale rispondono spesso «Request Rejected»)
        oggi = date.today()
        aggiornamenti = [f"{BASE}/download/dataset/aggiudicatari/filesystem/{a}{m:02d}01-aggiudicatari_csv.zip"
                         for a in range(max(anno, oggi.year - 1), oggi.year + 1) for m in range(1, 13)
                         if (a, m) <= (oggi.year, oggi.month)]
    return completo + aggiornamenti


async def scarica_su_file(http: httpx.AsyncClient, url: str, cartella: str) -> Path | None:
    """Scarica in streaming su un file della cartella; None se il file non esiste (404).
    Gli indirizzi dei file vengono dalle API del portale: passano dalla protezione SSRF di
    common/rete.py (solo siti pubblici, reindirizzamenti verificati uno per uno)."""
    from common import rete

    percorso = Path(cartella) / (url.rsplit("/", 1)[-1] or "file.zip")
    async with rete.flusso(http, url, intestazioni=INTESTAZIONI) as r:
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise ErroreAnac(f"{url}: HTTP {r.status_code}")
        with percorso.open("wb") as f:
            async for pezzo in r.aiter_bytes(1024 * 1024):
                f.write(pezzo)
    if not zipfile.is_zipfile(percorso):
        percorso.unlink(missing_ok=True)
        raise ErroreAnac(f"{url}: la risposta di ANAC non è uno ZIP completo")
    return percorso


def _righe_zip(percorso: Path) -> Iterator[dict[str, str]]:
    """Righe dei CSV dentro lo ZIP (separatore riconosciuto dalla prima riga), con le intestazioni
    normalizzate, senza caricare il file in memoria."""
    with zipfile.ZipFile(percorso) as z:
        for nome in z.namelist():
            if not nome.lower().endswith(".csv"):
                continue
            with z.open(nome) as grezzo:
                testo = io.TextIOWrapper(grezzo, encoding="utf-8-sig", errors="replace", newline="")
                prima = testo.readline()
                sep = max((";", ",", "\t", "|"), key=prima.count)
                intestazioni = [_norma_intestazione(h) for h in next(csv.reader([prima], delimiter=sep))]
                for valori in csv.reader(testo, delimiter=sep):
                    yield dict(zip(intestazioni, valori, strict=False))


def _primo(r: dict[str, str], *nomi: str) -> str:
    for n in nomi:
        if r.get(n):
            return r[n].strip()
    return ""


def leggi_cig(percorso: Path, cf: str, anno: int | None = None) -> dict[str, dict[str, Any]]:
    """CIG della stazione appaltante con codice fiscale `cf` (e dell'anno di pubblicazione, se
    dato): {cig: dati}. Più righe dello stesso CIG (una per CPV): si tiene la CPV prevalente."""
    cf = norma_cf(cf)
    trovati: dict[str, dict[str, Any]] = {}
    for r in _righe_zip(percorso):
        if norma_cf(r.get("cf_amministrazione_appaltante")) != cf:
            continue
        cig = _primo(r, "cig").upper()
        if not cig:
            continue
        anno_pub = _primo(r, "anno_pubblicazione")
        data = _primo(r, "data_pubblicazione")
        if anno and anno_pub and anno_pub.isdigit() and int(anno_pub) != anno:
            continue
        voce = {
            "cig": cig,
            "oggetto": _primo(r, "oggetto_lotto", "oggetto_gara"),
            "oggetto_gara": _primo(r, "oggetto_gara"),
            "importo": _numero(_primo(r, "importo_lotto", "importo_complessivo_gara")),
            "oggetto_principale": _primo(r, "oggetto_principale_contratto").upper(),
            "data_pubblicazione": data[:10] or None,
            "anno": int(anno_pub) if anno_pub.isdigit() else (int(data[:4]) if data[:4].isdigit() else anno),
            "procedura": _primo(r, "tipo_scelta_contraente"),
            "stato": _primo(r, "stato"),
            "esito": _primo(r, "esito"),
            "numero_gara": _primo(r, "numero_gara"),
            "centro_costo": _primo(r, "denominazione_centro_costo"),
            "cpv": _primo(r, "cod_cpv"),
            "cpv_descrizione": _primo(r, "descrizione_cpv"),
            "stazione_appaltante": _primo(r, "denominazione_amministrazione_appaltante"),
        }
        if cig not in trovati or _primo(r, "flag_prevalente") in ("1", "S", "SI", "true"):
            trovati[cig] = voce
    return trovati


def leggi_aggiudicatari(percorso: Path, cig: set[str]) -> dict[str, list[dict[str, str]]]:
    """Aggiudicatari dei CIG indicati: {cig: [{codice_fiscale, denominazione, ruolo, tipo_soggetto}]}."""
    trovati: dict[str, list[dict[str, str]]] = {}
    for r in _righe_zip(percorso):
        c = _primo(r, "cig").upper()
        if c not in cig:
            continue
        voce = {"codice_fiscale": norma_cf(_primo(r, "codice_fiscale", "cf_aggiudicatario")),
                "denominazione": _primo(r, "denominazione", "aggiudicatario"),
                "ruolo": _primo(r, "ruolo"), "tipo_soggetto": _primo(r, "tipo_soggetto")}  # fmt: skip
        elenco = trovati.setdefault(c, [])
        if voce["codice_fiscale"] and all(v["codice_fiscale"] != voce["codice_fiscale"] for v in elenco):
            elenco.append(voce)
    return trovati


def operatori_da_contratti(contratti: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Operatori economici aggiudicatari dei contratti: {codice fiscale normalizzato: dati}."""
    operatori: dict[str, dict[str, Any]] = {}
    for c in contratti.values():
        for a in c.get("aggiudicatari") or []:
            cf = a["codice_fiscale"]
            o = operatori.setdefault(cf, {
                "codice_fiscale": cf, "partita_iva": cf if re.fullmatch(r"\d{11}", cf) else None,
                "denominazione": a["denominazione"], "tipo_soggetto": a.get("tipo_soggetto") or "",
                "tipo": "professionista" if re.fullmatch(r"[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]", cf) else "impresa",
                "cig": [],
            })  # fmt: skip
            o["cig"].append(c["cig"])
    return operatori


async def scarica_anno(http: httpx.AsyncClient, anno: int, cf: str, mesi: list[int] | None = None,
                       avanzamento: Callable[[str], Any] | None = None, cartella: str | None = None,
                       ) -> tuple[dict[str, dict[str, Any]], list[str]]:  # fmt: skip
    """CIG dell'anno della stazione appaltante con i loro aggiudicatari; restituisce anche i file letti."""
    import asyncio

    async def avvisa(testo: str) -> None:
        if avanzamento is not None:
            esito = avanzamento(testo)
            if asyncio.iscoroutine(esito):
                await esito

    letti: list[str] = []
    contratti: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(dir=cartella) as tmp:
        url_mesi = await file_cig(http, anno, mesi)
        for i, url in enumerate(url_mesi, 1):
            await avvisa(f"CIG {anno}: file {i} di {len(url_mesi)} ({url.rsplit('/', 1)[-1]})")
            percorso = await scarica_su_file(http, url, tmp)
            if percorso is None:
                continue
            letti.append(url)
            contratti |= await asyncio.to_thread(leggi_cig, percorso, cf, anno)
            percorso.unlink(missing_ok=True)
        if not letti:
            for url in file_cig_aggiornamenti(anno):
                percorso = await scarica_su_file(http, url, tmp)
                if percorso is None:
                    continue
                await avvisa(f"CIG {anno}: aggiornamento mensile {url.rsplit('/', 1)[-1]}")
                letti.append(url)
                nuovi = await asyncio.to_thread(leggi_cig, percorso, cf, anno)
                contratti |= {c: v for c, v in nuovi.items()
                              if not mesi or int((v["data_pubblicazione"] or "0000-00")[5:7]) in mesi}
                percorso.unlink(missing_ok=True)
        if not letti:
            raise ErroreAnac(f"Nessun file dei CIG trovato per il {anno}")
        if contratti:
            for i, url in enumerate(await file_aggiudicatari(http, anno), 1):
                await avvisa(f"Aggiudicatari: file {i} ({url.rsplit('/', 1)[-1]})")
                percorso = await scarica_su_file(http, url, tmp)
                if percorso is None:
                    continue
                letti.append(url)
                for c, elenco in (await asyncio.to_thread(leggi_aggiudicatari, percorso, set(contratti))).items():
                    attuali = contratti[c].setdefault("aggiudicatari", [])
                    for a in elenco:  # gli aggiornamenti si aggiungono senza doppioni
                        if all(x["codice_fiscale"] != a["codice_fiscale"] for x in attuali):
                            attuali.append(a)
                percorso.unlink(missing_ok=True)
    for c in contratti.values():
        c.setdefault("aggiudicatari", [])
    return contratti, letti
