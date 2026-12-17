"""Giro notturno dei contorni catastali delle sedi (17/12/2026).

Il worker prepara di notte, per tutte le sedi con le coordinate, i file dei contorni che la mappa del
Patrimonio legge (contorni.py, `<ARCHIVIO_DIR>/mappa_contorni/<id>.json`): così di giorno la pagina li
trova già pronti, anche per il doppio clic che inquadra la particella, e non aspetta i 5-20 secondi
del WFS dell'Agenzia delle Entrate.

Rispetto del servizio gratuito (licenza CC BY 4.0, nessun limite dichiarato, ma un unico servizio
pubblico per tutta Italia dietro Akamai):
- una richiesta alla volta e una pausa tra l'una e l'altra (PATRIMONIO_CONTORNI_PAUSA, 3 secondi);
- solo nella finestra notturna (PATRIMONIO_CONTORNI_NOTTE, «01:30-05:30»; vuota o «spento» = giro
  spento), al più PATRIMONIO_CONTORNI_MASSIMO richieste a notte (1500);
- solo le sedi che non hanno il file, quelle cambiate (punto o particelle della tabella catasto:
  cambia la chiave) e quelle più vecchie di RINNOVO giorni (60: le mappe catastali cambiano poco),
  dalle più vecchie; le sedi non riuscite si riprovano la notte dopo;
- al primo 429, 503 o 403 (il servizio chiede di rallentare o rifiuta) il giro si ferma fino alla
  notte seguente;
- User-Agent riconoscibile; le richieste sono gli stessi riquadri di ±250 m (o ±8 m) che fa la pagina.

Con circa 600 sedi il primo giro dura un paio d'ore; poi una decina di richieste a notte.
Esiti in `mappa_contorni/riepilogo.json` (letto da GET /mappa/contorni/riepilogo) e gli errori in
`mappa_contorni/errori.json`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, time as ora_del_giorno
from pathlib import Path

import httpx
from sqlalchemy import String, select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.nocobase import scrittura
from common.nocobase.modelli import Catasto, Sede
from common.patrimonio import contorni, mappa

log = logging.getLogger("patrimonio.contorni_notte")

FINESTRA = "01:30-05:30"
PAUSA = 3.0  # secondi tra due richieste al WFS
MASSIMO = 1500  # richieste per notte
RINNOVO = 60 * 86400  # secondi: un contorno trovato si riscarica dopo 60 giorni
AGENTE = "AURA-patrimonio/1.0 (AUSL della Romagna; giro notturno dei contorni, una richiesta alla volta)"
FERMA = {403, 429, 503}


@dataclass
class Voce:
    sede_id: int
    lat: float
    lon: float
    rif: list
    chiave: str
    eta: float  # secondi dall'ultimo scaricamento (inf = mai)


def finestra(testo: str | None = None) -> tuple[ora_del_giorno, ora_del_giorno] | None:
    """(inizio, fine) della finestra notturna o None se il giro è spento."""
    t = (os.environ.get("PATRIMONIO_CONTORNI_NOTTE", FINESTRA) if testo is None else testo).strip().lower()
    if not t or t in {"spento", "no", "0", "off"}:
        return None
    try:
        a, b = (x.strip() for x in t.split("-"))
        return ora_del_giorno.fromisoformat(a), ora_del_giorno.fromisoformat(b)
    except ValueError:
        log.warning("PATRIMONIO_CONTORNI_NOTTE non valida (%r): uso %s", t, FINESTRA)
        return finestra(FINESTRA)


def dentro(f: tuple[ora_del_giorno, ora_del_giorno], adesso: datetime) -> bool:
    a, b, t = f[0], f[1], adesso.time()
    return a <= t < b if a <= b else (t >= a or t < b)  # finestra a cavallo della mezzanotte


def _numero_env(nome: str, predefinito: float) -> float:
    try:
        return float(os.environ.get(nome, "") or predefinito)
    except ValueError:
        return predefinito


def _leggi_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _scrivi_json(p: Path, d: dict) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        log.warning("Contorni: impossibile scrivere %s", p)


def riepilogo(cartella: Path) -> dict:
    return _leggi_json(cartella / "riepilogo.json")


async def elenco(sessione: AsyncSession, cartella: Path, adesso: float | None = None) -> list[Voce]:
    """Sedi da scaricare: senza file o con la chiave cambiata prima (età infinita), poi quelle più
    vecchie di RINNOVO, dalle più vecchie."""
    adesso = time.time() if adesso is None else adesso
    q = await scrittura.seleziona(sessione, Sede)
    sedi = [s for s in (await sessione.scalars(q)).all() if mappa.ha_posizione(s.tipo)]
    if not sedi:
        return []
    ids = [s.id for s in sedi]
    grezze = {r[0]: (r[1], r[2]) for r in await sessione.execute(select(
        Sede.id, type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String),
    ).where(Sede.id.in_(ids)))}  # fmt: skip
    qc = (await scrittura.seleziona(sessione, Catasto)).where(Catasto.sede_id.in_(ids))
    unita = list((await sessione.scalars(qc)).all())
    uscita: list[Voce] = []
    for s in sedi:
        lat, lon, _ = mappa.coordinate(*grezze.get(s.id, (None, None)))
        if lat is None:
            continue
        rif = contorni.riferimenti((u.foglio, u.particella) for u in unita if u.sede_id == s.id)
        chiave = contorni.chiave_cache(lat, lon, rif)
        d = contorni.leggi_file(cartella, s.id)
        if d is None or d.get("chiave") != chiave:
            eta = float("inf")
        else:
            eta = adesso - float(d.get("quando") or 0)
            durata = RINNOVO if (d.get("risultato") or {}).get("geometria") else contorni.DURATA_VUOTO
            if eta < durata:
                continue
        uscita.append(Voce(s.id, lat, lon, rif, chiave, eta))
    uscita.sort(key=lambda v: -v.eta)
    return uscita


async def giro(sessionmaker: async_sessionmaker[AsyncSession], archivio_dir: str | Path, *,
               fine: datetime | None = None, http: httpx.AsyncClient | None = None,
               pausa: float | None = None, massimo: int | None = None) -> dict:
    """Un giro: scarica i contorni dovuti fino a `fine` (ora di chiusura della finestra) o a `massimo`
    richieste. Restituisce e scrive il riepilogo."""
    cartella = contorni.cartella(archivio_dir)
    pausa = _numero_env("PATRIMONIO_CONTORNI_PAUSA", PAUSA) if pausa is None else pausa
    massimo = int(_numero_env("PATRIMONIO_CONTORNI_MASSIMO", MASSIMO)) if massimo is None else massimo
    inizio = datetime.now()
    esito = {"inizio": inizio.isoformat(timespec="seconds"), "fine": None, "sedi_da_scaricare": 0, "scaricate": 0,
             "trovate": 0, "senza_particella": 0, "errori": 0, "fermato": "", "wfs": contorni.wfs()}
    if not contorni.wfs():
        esito["fermato"] = "PATRIMONIO_CATASTO_WFS vuota: contorni spenti"
        return esito
    async with sessionmaker() as sessione:
        voci = await elenco(sessione, cartella)
    esito["sedi_da_scaricare"] = len(voci)
    errori = _leggi_json(cartella / "errori.json")
    proprio = http is None
    client = http or httpx.AsyncClient(timeout=60, follow_redirects=True, headers={"User-Agent": AGENTE})
    try:
        for n, v in enumerate(voci):
            if n >= massimo:
                esito["fermato"] = f"raggiunto il massimo di {massimo} richieste per notte"
                break
            if fine is not None and datetime.now() >= fine:
                esito["fermato"] = "fine della finestra notturna"
                break
            if n:
                await asyncio.sleep(pausa)
            try:
                r = await contorni.contorno(client, v.lat, v.lon, v.rif)
            except ValueError as e:
                codice = next((c for c in FERMA if f"risponde {c}" in str(e)), None)
                errori[str(v.sede_id)] = {"motivo": str(e)[:300], "quando": datetime.now().isoformat(timespec="seconds")}
                esito["errori"] += 1
                if codice:
                    esito["fermato"] = f"il WFS risponde {codice}: giro sospeso fino alla prossima notte"
                    break
                continue
            except (httpx.HTTPError, ET.ParseError) as e:
                errori[str(v.sede_id)] = {"motivo": f"{type(e).__name__}: {e}"[:300],
                                          "quando": datetime.now().isoformat(timespec="seconds")}
                esito["errori"] += 1
                continue
            contorni.scrivi_cache(cartella, v.sede_id, v.chiave, r)
            errori.pop(str(v.sede_id), None)
            esito["scaricate"] += 1
            esito["trovate" if r.get("geometria") else "senza_particella"] += 1
    finally:
        if proprio:
            await client.aclose()
        esito["fine"] = datetime.now().isoformat(timespec="seconds")
        _scrivi_json(cartella / "errori.json", errori)
        _scrivi_json(cartella / "riepilogo.json", esito)
    return esito
