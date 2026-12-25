"""Forme delle particelle del catasto dell'ente dal WFS dell'Agenzia delle Entrate (22/12/2026, migrazione 0133).

Il WFS INSPIRE dell'Agenzia (contorni.WFS_AGE) risponde solo per riquadro: la ricerca per foglio e particella
(filtro su NATIONALCADASTRALREFERENCE) dà errore 500 e i riquadri troppo grandi tornano vuoti (provato il
22/12/2026: 0,05° × 0,10° va, 0,15° × 0,20° no). Per trovare le particelle delle unità del catasto (anche quelle
non ancora associate, che non hanno un punto) si procede per comune:

1. fogli: CadastralZoning a riquadri di PASSO gradi sul riquadro del comune (dati/riquadri_comuni.json, dai confini
   ISTAT): rif del foglio (es. H199A007600) e il suo riquadro, conservati in `catasto_fogli`;
2. particelle: per ogni foglio che serve, le particelle del suo riquadro a pagine (STARTINDEX); si tengono quelle
   delle unità del catasto, in `catasto_particelle` (forma GeoJSON e centro).

Di notte lo fa il worker (contorni.py, dopo i contorni, con la stessa finestra e la stessa pausa), di giorno il
pulsante «Cerca adesso le particelle di questo comune» di Identifica. Con la forma, AURA propone la sede il cui
punto cade nella particella o a pochi metri (`proposte_dalla_posizione`).
"""

from __future__ import annotations

import asyncio
import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import httpx

from common.patrimonio import contorni

PASSO = 0.04  # gradi per lato dei riquadri dei fogli (≈ 4,4 × 3,2 km)
PAGINA = 1000  # particelle per richiesta (STARTINDEX per le pagine successive)
PAGINE_MASSIME = 20
DURATA_FOGLI = timedelta(days=180)  # i fogli di un comune si rileggono dopo sei mesi
DISTANZA_PROPOSTA = 30.0  # metri: punto della sede fino a questa distanza dalla particella → proposta
_GML = "{http://www.opengis.net/gml/3.2}"
_DATI = Path(__file__).with_name("dati") / "riquadri_comuni.json"


@lru_cache(maxsize=1)
def _riquadri() -> dict:
    try:
        return json.loads(_DATI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"comuni": {}, "regioni": {}}


def riquadro_comune(istat: str | None) -> list[float] | None:
    """[ovest, sud, est, nord] del comune (codice ISTAT) o None."""
    v = _riquadri()["comuni"].get(str(istat or ""))
    return [float(x) for x in v[:4]] if v else None


def provincia_e_regione(istat: str | None) -> tuple[str | None, str | None]:
    """(sigla della provincia, nome della regione) del comune dai confini ISTAT."""
    v = _riquadri()["comuni"].get(str(istat or ""))
    if not v:
        return None, None
    return (v[4] or None), _riquadri()["regioni"].get(v[5])


def tessere(r: list[float], passo: float = PASSO) -> list[tuple[float, float, float, float]]:
    """Riquadri (sud, ovest, nord, est) che coprono [ovest, sud, est, nord]."""
    o, s, e, n = r
    uscita = []
    nx, ny = max(1, math.ceil((e - o) / passo)), max(1, math.ceil((n - s) / passo))
    for j in range(ny):
        for i in range(nx):
            uscita.append((round(s + j * passo, 6), round(o + i * passo, 6), round(min(n, s + (j + 1) * passo), 6),
                           round(min(e, o + (i + 1) * passo), 6)))  # fmt: skip
    return uscita


def url_fogli(r: tuple[float, float, float, float], base: str | None = None) -> str:
    s, o, n, e = r
    return (f"{base or contorni.wfs()}?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=CP:CadastralZoning"
            f"&COUNT=1000&BBOX={s:.6f},{o:.6f},{n:.6f},{e:.6f},{contorni.CRS}")


def url_particelle(r: tuple[float, float, float, float], inizio: int = 0, base: str | None = None) -> str:
    s, o, n, e = r
    return (f"{base or contorni.wfs()}?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=CP:CadastralParcel"
            f"&COUNT={PAGINA}&STARTINDEX={inizio}&BBOX={s:.6f},{o:.6f},{n:.6f},{e:.6f},{contorni.CRS}")


@dataclass
class Foglio:
    rif: str  # es. H199A007600
    belfiore: str
    sezione: str
    foglio: int
    riquadro: list[float]  # [ovest, sud, est, nord]


def leggi_fogli(testo: str | bytes) -> list[Foglio]:
    """Fogli di una risposta CadastralZoning (rif e riquadro dall'Envelope; EPSG:6706 = lat lon)."""
    radice = ET.fromstring(testo)
    if radice.tag.endswith("ExceptionReport") or radice.tag.endswith("ServiceExceptionReport"):
        raise ValueError("il WFS ha risposto con un errore: " + " ".join(radice.itertext()).strip()[:200])
    uscita = []
    for el in radice.iter():
        if not el.tag.endswith("}CadastralZoning"):
            continue
        rif, basso, alto = "", None, None
        for figlio in el.iter():
            if figlio.tag.endswith("}NATIONALCADASTRALZONINGREFERENCE"):
                rif = (figlio.text or "").strip()
            elif figlio.tag == f"{_GML}lowerCorner" and basso is None:
                basso = [float(x) for x in (figlio.text or "").split()]
            elif figlio.tag == f"{_GML}upperCorner" and alto is None:
                alto = [float(x) for x in (figlio.text or "").split()]
        if len(rif) < 9 or not basso or not alto or not rif[5:9].isdigit():
            continue
        uscita.append(Foglio(rif=rif, belfiore=rif[:4], sezione=rif[4].strip("_"), foglio=int(rif[5:9]),
                             riquadro=[basso[1], basso[0], alto[1], alto[0]]))  # fmt: skip
    return uscita


def geometria(p: contorni.Particella) -> dict:
    return {"type": "Polygon", "coordinates": p.anelli}


def centro(p: contorni.Particella) -> tuple[float, float]:
    """(lat, lon) del baricentro dei vertici dell'anello esterno (basta per volare e per le distanze)."""
    a = p.anelli[0] if p.anelli else [[0.0, 0.0]]
    pt = a[:-1] if len(a) > 1 and a[0] == a[-1] else a
    return sum(x[1] for x in pt) / len(pt), sum(x[0] for x in pt) / len(pt)


def distanza_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lat2 - lat1) * 111_320, (lon2 - lon1) * 111_320 * k)


def _dentro(lon: float, lat: float, geometria_: dict | None) -> bool:
    anelli = (geometria_ or {}).get("coordinates") or []
    if not anelli:
        return False
    p = contorni.Particella(rif="", anelli=anelli)
    return contorni.contiene(p, lon, lat)


def _distanza_bordo(lat: float, lon: float, geometria_: dict | None) -> float:
    """Distanza (m) dal punto al bordo della particella (0 se dentro), in metri locali."""
    if _dentro(lon, lat, geometria_):
        return 0.0
    k = math.cos(math.radians(lat))
    minima = math.inf
    for anello in (geometria_ or {}).get("coordinates") or []:
        pt = [((v[0] - lon) * 111_320 * k, (v[1] - lat) * 111_320) for v in anello]
        for (x1, y1), (x2, y2) in zip(pt, pt[1:]):
            dx, dy = x2 - x1, y2 - y1
            lung = dx * dx + dy * dy
            u = 0.0 if lung == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / lung))
            minima = min(minima, math.hypot(x1 + u * dx, y1 + u * dy))
    return minima


@dataclass
class PuntoSede:
    id: int
    lat: float
    lon: float
    descrizione: str


def proposte_dalla_posizione(particelle: dict[str, dict], sedi: list[PuntoSede],
                             distanza: float = DISTANZA_PROPOSTA) -> dict[str, dict]:  # fmt: skip
    """rif → {sede_id, motivo} per le particelle (rif → {geometria, lat, lon}) che contengono il punto di una sede o
    gli sono entro `distanza` metri (la più vicina)."""
    uscita = {}
    for rif, p in particelle.items():
        if p.get("lat") is None:
            continue
        vicine = [s for s in sedi if distanza_m(p["lat"], p["lon"], s.lat, s.lon) < 3000]
        migliore, d_min = None, math.inf
        for s in vicine:
            d = _distanza_bordo(s.lat, s.lon, p.get("geometria"))
            if d < d_min:
                migliore, d_min = s, d
        if migliore is not None and d_min <= distanza:
            uscita[rif] = {"sede_id": migliore.id, "motivo": ("il punto della sede è nella particella" if d_min == 0 else
                                                              f"il punto della sede è a {d_min:.0f} m dalla particella")
                           + f" ({migliore.descrizione})"}  # fmt: skip
    return uscita


# --------------------------------------------------------------------------- ricerca di un comune

Richiesta = Callable[[str], Awaitable[bytes]]


async def fogli_del_comune(richiedi: Richiesta, riquadro: list[float], pausa: float = 0.0,
                           avanzamento: Callable[[int, int], None] | None = None) -> list[Foglio]:  # fmt: skip
    """Tutti i fogli nel riquadro del comune (senza doppioni), a tessere."""
    visti: dict[str, Foglio] = {}
    tt = tessere(riquadro)

    async def leggi(t: tuple[float, float, float, float], livello: int = 0) -> list[Foglio]:
        # 22/12/2026: per alcune tessere il WFS risponde sempre «Richiesta non valida» (visto su un comune piccolo,
        # tessera ai margini): si divide in quattro, due volte al più; poi la tessera si salta
        try:
            return leggi_fogli(await richiedi(url_fogli(t)))
        except ValueError as e:
            if "non valida" not in str(e) or livello >= 2:
                if "non valida" in str(e):
                    return []
                raise
        s, o, n, e_ = t
        ms, mo = (s + n) / 2, (o + e_) / 2
        uscita: list[Foglio] = []
        for q in ((s, o, ms, mo), (s, mo, ms, e_), (ms, o, n, mo), (ms, mo, n, e_)):
            uscita += await leggi(q, livello + 1)
        return uscita

    for i, t in enumerate(tt):
        for f in await leggi(t):
            if f.rif not in visti:
                visti[f.rif] = f
            else:  # lo stesso foglio in più tessere: riquadro unito
                r = visti[f.rif].riquadro
                visti[f.rif].riquadro = [min(r[0], f.riquadro[0]), min(r[1], f.riquadro[1]),
                                         max(r[2], f.riquadro[2]), max(r[3], f.riquadro[3])]  # fmt: skip
        if avanzamento:
            avanzamento(i + 1, len(tt))
        if pausa and i + 1 < len(tt):
            await asyncio.sleep(pausa)
    return list(visti.values())


async def particelle_del_foglio(richiedi: Richiesta, f: Foglio, numeri: set[str], pausa: float = 0.0) -> list[contorni.Particella]:
    """Le particelle `numeri` (normalizzati) del foglio, a pagine; si ferma quando le ha trovate tutte. Se il WFS
    risponde «Richiesta non valida» (succede con i riquadri che hanno troppe particelle) il riquadro si divide in
    quattro, fino a tre volte."""
    o, s, e, n = f.riquadro
    trovate: dict[str, contorni.Particella] = {}

    async def cerca(r: tuple[float, float, float, float], livello: int) -> None:
        for pagina in range(PAGINE_MASSIME):
            try:
                lette = contorni.leggi_gml(await richiedi(url_particelle(r, pagina * PAGINA)))
            except ValueError as err:
                if "non valida" not in str(err):
                    raise
                if livello >= 3:
                    return
                a, b, c, d = r
                ma, mb = (a + c) / 2, (b + d) / 2
                for q in ((a, b, ma, mb), (a, mb, ma, d), (ma, b, c, mb), (ma, mb, c, d)):
                    if set(trovate) >= numeri:
                        return
                    await cerca(q, livello + 1)
                return
            for p in lette:
                if p.rif[:11] == f.rif[:11] and p.numero in numeri:
                    trovate.setdefault(p.numero, p)
            if len(lette) < PAGINA or set(trovate) >= numeri:
                return
            if pausa:
                await asyncio.sleep(pausa)

    await cerca((s, o, n, e), 0)
    return list(trovate.values())


def richiesta_httpx(client: httpx.AsyncClient, tentativi: int = 3, attesa: float = 3.0) -> Richiesta:
    """GET al WFS. Il server a volte risponde «Richiesta non valida» a una richiesta che un attimo dopo va
    (visto il 22/12/2026): si riprova fino a `tentativi` volte."""
    async def richiedi(url: str) -> bytes:
        for n in range(tentativi):
            r = await client.get(url)
            if r.status_code in (403, 429, 503):
                raise PermissionError(f"il WFS dell'Agenzia rifiuta le richieste ({r.status_code}): si riprova più tardi")
            r.raise_for_status()
            if b"Richiesta non valida" not in r.content[:600] or n + 1 == tentativi:
                return r.content
            await asyncio.sleep(attesa * (n + 1))
        return b""

    return richiedi


def adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


# --------------------------------------------------------------------------- con il database

def _norm_num(v) -> str:
    return contorni.normalizza_numero(v)


async def unita_da_cercare(s_nb, tab) -> dict[str, dict[tuple[int, str], list[int]]]:
    """Codice del comune → (foglio, numero) → id delle righe valide della tabella catasto (anche quelle di prima della
    0133, col comune catastale o quello della sede)."""
    from common.dati_ente import scrittura
    from common.dati_ente.db import colonne_presenti
    from common.dati_ente.modelli import Catasto, Comune, Sede

    righe = list((await s_nb.scalars(await scrittura.seleziona(s_nb, Catasto))).all())
    comuni = {c.id: c for c in (await s_nb.scalars(await scrittura.seleziona(s_nb, Comune, anche_chiusi=True))).all()}
    sedi = {s.id: s for s in (await s_nb.scalars(await scrittura.seleziona(s_nb, Sede, anche_chiusi=True))).all()}
    con_bel = "belfiore" in await colonne_presenti(s_nb, Catasto)
    uscita: dict[str, dict[tuple[int, str], list[int]]] = {}
    for u in righe:
        bel = (u.belfiore or "").upper() if con_bel else ""
        if not bel:
            c = comuni.get(u.comune_catastale_id or getattr(sedi.get(u.sede_id), "comune_id", None) or 0)
            bel = (tab.belfiore(c.codice_istat) or "") if c is not None else ""
        fg = contorni.normalizza_foglio(u.foglio)
        num = _norm_num(u.particella)
        if len(bel) == 4 and fg is not None and num:
            uscita.setdefault(bel, {}).setdefault((fg, num), []).append(u.id)
    return uscita


async def stato_ricerche(s_aura, ente_id: str) -> dict[str, dict]:
    from sqlalchemy import select

    from common.patrimonio.modelli import CatastoRicerca

    righe = (await s_aura.scalars(select(CatastoRicerca).where(CatastoRicerca.ente_id == ente_id))).all()
    return {r.belfiore: {"stato": r.stato, "riquadri_fatti": r.riquadri_fatti, "riquadri_totali": r.riquadri_totali,
                         "trovate": r.trovate, "mancanti": r.mancanti,
                         "iniziata_il": r.iniziata_il.isoformat() if r.iniziata_il else None,
                         "finita_il": r.finita_il.isoformat() if r.finita_il else None, "errore": r.errore}
            for r in righe}  # fmt: skip


async def cerca_comune(s_aura, ente_id: str, bel: str, istat: str | None, cercate: set[tuple[int, str]],
                       richiedi: Richiesta, *, pausa: float = 3.0, forza_fogli: bool = False) -> dict:  # fmt: skip
    """Fogli del comune (a tessere, se non già letti negli ultimi sei mesi) e particelle `cercate` ((foglio, numero))
    non ancora trovate; scrive catasto_fogli, catasto_particelle e catasto_ricerche. Dà il riepilogo."""
    from sqlalchemy import select

    from common.patrimonio.modelli import CatastoFoglio, CatastoParticella, CatastoRicerca

    bel = bel.upper()
    ric = (await s_aura.scalars(select(CatastoRicerca).where(CatastoRicerca.ente_id == ente_id,
                                                              CatastoRicerca.belfiore == bel))).first()  # fmt: skip
    if ric is None:
        ric = CatastoRicerca(ente_id=ente_id, belfiore=bel)
        s_aura.add(ric)
    ric.stato, ric.iniziata_il, ric.finita_il, ric.errore = "in_corso", adesso(), None, None
    ric.riquadri_fatti = 0
    await s_aura.commit()
    try:
        async def leggi_fogli_db() -> list[Foglio]:
            righe = (await s_aura.scalars(select(CatastoFoglio).where(CatastoFoglio.ente_id == ente_id,
                                                                       CatastoFoglio.belfiore == bel))).all()  # fmt: skip
            return [Foglio(x.rif, bel, x.rif[4].strip("_"), x.foglio, list(x.riquadro)) for x in righe], \
                min((x.letto_il for x in righe), default=None)

        fogli, letti_il = await leggi_fogli_db()
        vecchi = not fogli or forza_fogli or letti_il is None or letti_il < adesso() - DURATA_FOGLI
        if vecchi:
            r = riquadro_comune(istat)
            if r is None:
                raise ValueError(f"comune {bel}: riquadro sconosciuto (codice ISTAT {istat or '?'})")
            ric.riquadri_totali = len(tessere(r))

            def avanza(i: int, n: int) -> None:
                ric.riquadri_fatti, ric.riquadri_totali = i, n

            letti = await fogli_del_comune(richiedi, r, pausa, avanza)
            per_rif = {x.rif: x for x in (await s_aura.scalars(select(CatastoFoglio).where(
                CatastoFoglio.ente_id == ente_id, CatastoFoglio.belfiore == bel))).all()}  # fmt: skip
            for f in letti:
                if f.belfiore != bel:
                    continue
                x = per_rif.get(f.rif)
                if x is None:
                    x = CatastoFoglio(ente_id=ente_id, rif=f.rif)
                    s_aura.add(x)
                    per_rif[f.rif] = x
                x.belfiore, x.foglio, x.riquadro, x.letto_il = bel, f.foglio, f.riquadro, adesso()
            await s_aura.commit()
            fogli, _ = await leggi_fogli_db()
        gia = {(p.foglio, p.numero) for p in (await s_aura.scalars(select(CatastoParticella).where(
            CatastoParticella.ente_id == ente_id, CatastoParticella.belfiore == bel))).all()}  # fmt: skip
        mancano = {c for c in cercate if c not in gia}
        per_foglio: dict[int, set[str]] = {}
        for fg, num in mancano:
            per_foglio.setdefault(fg, set()).add(num)
        trovate = 0
        for fg, numeri in sorted(per_foglio.items()):
            for f in [x for x in fogli if x.foglio == fg]:
                ancora = numeri - {n for (g, n) in gia if g == fg}
                if not ancora:
                    break
                ps = await particelle_del_foglio(richiedi, f, ancora, pausa)
                for p in ps:
                    lat, lon = centro(p)
                    s_aura.add(CatastoParticella(ente_id=ente_id, rif=p.rif, belfiore=bel, foglio=fg, numero=p.numero,
                                                 geometria=geometria(p), lat=lat, lon=lon, letta_il=adesso()))  # fmt: skip
                    gia.add((fg, p.numero))
                    trovate += 1
                await s_aura.commit()
                if pausa:
                    await asyncio.sleep(pausa)
        n_trovate = len([c for c in cercate if c in gia])
        ric = (await s_aura.scalars(select(CatastoRicerca).where(CatastoRicerca.ente_id == ente_id,
                                                                  CatastoRicerca.belfiore == bel))).one()  # fmt: skip
        ric.trovate, ric.mancanti = n_trovate, len(cercate) - n_trovate
        ric.stato, ric.finita_il = "fatta", adesso()
        await s_aura.commit()
        return {"belfiore": bel, "fogli": len(fogli), "nuove": trovate, "trovate": n_trovate, "mancanti": len(cercate) - n_trovate}
    except Exception as e:
        await s_aura.rollback()
        ric = (await s_aura.scalars(select(CatastoRicerca).where(CatastoRicerca.ente_id == ente_id,
                                                                  CatastoRicerca.belfiore == bel))).first()  # fmt: skip
        if ric is not None:
            ric.stato, ric.finita_il, ric.errore = "errore", adesso(), f"{type(e).__name__}: {e}"[:500]
            await s_aura.commit()
        raise


async def aggiorna_unita(s_nb, s_aura, ente_id: str, tab, utente: str = "aura") -> dict:
    """Dopo la ricerca: riferimento della particella sulle righe del catasto che non l'hanno e proposta della sede
    (punto della sede nella particella o vicino) per le unità non associate che non hanno già una proposta."""
    from sqlalchemy import select

    from common.dati_ente import scrittura
    from common.dati_ente.db import colonne_presenti
    from common.dati_ente.modelli import Catasto, Sede
    from common.patrimonio import catasto_agenzia as CA
    from common.patrimonio.modelli import CatastoParticella

    colonne = set(await colonne_presenti(s_nb, Catasto))
    if "rif_particella" not in colonne:
        return {"riferimenti": 0, "proposte": 0}
    per_chiave = {(p.belfiore, p.foglio, p.numero): p for p in (await s_aura.scalars(select(CatastoParticella).where(
        CatastoParticella.ente_id == ente_id))).all()}  # fmt: skip
    cercate = await unita_da_cercare(s_nb, tab)
    righe = {u.id: u for u in (await s_nb.scalars(await scrittura.seleziona(s_nb, Catasto))).all()}
    sedi = [s for s in (await s_nb.scalars(await scrittura.seleziona(s_nb, Sede))).all()
            if s.latitudine is not None and s.longitudine is not None and not CA.e_sede_ambito(s.codice)]  # fmt: skip
    punti = [PuntoSede(s.id, float(s.latitudine), float(s.longitudine), f"{s.codice} – {s.denominazione}") for s in sedi]
    rif_n = proposte_n = 0
    geometrie = {p.rif: {"geometria": p.geometria, "lat": p.lat, "lon": p.lon} for p in per_chiave.values()}
    proposte = proposte_dalla_posizione(geometrie, punti)
    for bel, per in cercate.items():
        for (fg, num), ids in per.items():
            p = per_chiave.get((bel, fg, num))
            if p is None:
                continue
            for i in ids:
                u = righe.get(i)
                if u is None:
                    continue
                campi = {}
                if u.rif_particella != p.rif:
                    campi["rif_particella"] = p.rif
                    rif_n += 1
                if u.associata is False and not u.sede_proposta_id and p.rif in proposte:
                    campi["sede_proposta_id"] = proposte[p.rif]["sede_id"]
                    campi["proposta_motivo"] = proposte[p.rif]["motivo"][:200]
                    proposte_n += 1
                if campi:
                    await scrittura.aggiorna_campi(s_nb, Catasto, i, utente, campi)
    await s_nb.commit()
    return {"riferimenti": rif_n, "proposte": proposte_n}


async def installata(s_aura) -> bool:
    """Vero se il database ha le tabelle della migrazione 0133."""
    from sqlalchemy import inspect

    c = await s_aura.connection()
    return await c.run_sync(lambda x: inspect(x).has_table("catasto_particelle"))


async def ente_unico(s_aura, codice: str | None = None) -> str | None:
    """L'ente delle tabelle dei dati (ENTE_DATI, o il primo ente attivo: i dati delle sedi sono di un solo ente)."""
    from sqlalchemy import select

    from common.models import Ente

    enti = [e for e in (await s_aura.scalars(select(Ente).where(Ente.attivo.is_(True)).order_by(Ente.codice))).all()
            if not codice or e.codice == codice]  # fmt: skip
    return enti[0].id if enti else None


async def giro_notturno(sessionmaker_nb, sessionmaker_aura, archivio_dir, *, fine: datetime | None = None,
                        pausa: float = 3.0, http: httpx.AsyncClient | None = None, ente_codice: str | None = None) -> dict:  # fmt: skip
    """Ricerca delle particelle che mancano, comune per comune (prima quelli mai cercati), fino a `fine`; poi i
    riferimenti e le proposte sulle righe del catasto. Dopo i contorni delle sedi, nella stessa finestra notturna."""
    from common.patrimonio import belfiore as B

    esito = {"comuni": 0, "nuove": 0, "errori": [], "fermato": "", "aggiornate": {}}
    if not contorni.wfs():
        esito["fermato"] = "PATRIMONIO_CATASTO_WFS vuota"
        return esito
    tab = B.tabella(archivio_dir)
    proprio = http is None
    client = http or httpx.AsyncClient(timeout=90, follow_redirects=True, headers={"User-Agent": "AURA catasto"})
    try:
        async with sessionmaker_nb() as s_nb, sessionmaker_aura() as s_aura:
            if not await installata(s_aura):
                esito["fermato"] = "manca la migrazione 0133 (tabelle catasto_particelle e catasto_fogli)"
                return esito
            ente = await ente_unico(s_aura, ente_codice)
            if ente is None:
                esito["fermato"] = "nessun ente"
                return esito
            cercate = await unita_da_cercare(s_nb, tab)
            stati = await stato_ricerche(s_aura, ente)
            from sqlalchemy import select

            from common.patrimonio.modelli import CatastoParticella

            trovate = {(p.belfiore, p.foglio, p.numero) for p in (await s_aura.scalars(select(CatastoParticella).where(
                CatastoParticella.ente_id == ente))).all()}  # fmt: skip
            da_fare = [(bel, set(per)) for bel, per in cercate.items()
                       if any((bel, fg, n) not in trovate for fg, n in per)]  # fmt: skip
            # prima i comuni mai cercati, poi quelli cercati da più tempo
            da_fare.sort(key=lambda x: (stati.get(x[0], {}).get("finita_il") or "", x[0]))
            richiedi = richiesta_httpx(client)
            for bel, per in da_fare:
                if fine is not None and datetime.now() >= fine:
                    esito["fermato"] = "fine della finestra notturna"
                    break
                try:
                    r = await cerca_comune(s_aura, ente, bel, tab.istat(bel), per, richiedi, pausa=pausa)
                    esito["comuni"] += 1
                    esito["nuove"] += r["nuove"]
                except PermissionError as e:
                    esito["fermato"] = str(e)
                    break
                except (httpx.HTTPError, ValueError, ET.ParseError) as e:
                    esito["errori"].append(f"{bel}: {type(e).__name__}: {e}"[:300])
            esito["aggiornate"] = await aggiorna_unita(s_nb, s_aura, ente, tab)
    finally:
        if proprio:
            await client.aclose()
    return esito
