"""Contorni catastali delle sedi per la mappa del Patrimonio (01/12/2026).

Da vicino la mappa disegna, oltre al simbolo, il contorno della sede con un retino colorato: per i
terreni il confine catastale delle particelle, per gli edifici il contorno dei corpi di fabbrica
(i corpi degli archivi 3D di EuGEnio, DBTR, scelti nella pagina per foglio e numero di particella;
dove l'archivio non c'è, il confine della particella). Le particelle vengono dal WFS INSPIRE della
cartografia catastale dell'Agenzia delle Entrate (CC BY 4.0, senza CORS: sempre dal server):

    <PATRIMONIO_CATASTO_WFS>?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=CP:CadastralParcel
        &COUNT=…&BBOX=sud,ovest,nord,est,urn:ogc:def:crs:EPSG::6706

Il servizio accetta solo il riquadro (i filtri FES rispondono 500) e risponde in 5-12 secondi: per
ogni sede il risultato si conserva in un file (cartella dell'archivio, `mappa_contorni/<id>.json`:
i dati di NocoBase sono di un solo ente) e si ricalcola solo se cambiano il punto o le particelle
della tabella `catasto`. Dal 17/12/2026 i file li prepara di notte il worker per tutte le sedi
(contorni_notte.py), con una richiesta alla volta e una pausa tra l'una e l'altra; la pagina li legge
già pronti e il server chiede al WFS solo quelli che mancano ancora.

Scelta delle particelle: quelle della tabella `catasto` della sede (foglio + particella) che stanno
nel riquadro attorno al punto (±250 m); se la sede non ne ha o nessuna è lì, la particella che
contiene il punto. Il riferimento nazionale AdE è `CCCC S FFFF A D . particella` (Belfiore, sezione,
foglio a 4 cifre, allegato, sviluppo).

Dal 18/12/2026 (Patrimonio → Identifica, VERSIONE 3):
- il comune delle particelle della tabella `catasto` è il **codice Belfiore** del comune catastale della
  riga (o, se manca, del comune della sede), dal codice ISTAT con l'elenco dei comuni (belfiore.py): una
  particella con lo stesso foglio e numero in un altro comune non si prende più;
- le particelle **scelte sulla mappa** (tabella `catasto_mappa`, identifica.py) hanno la geometria salvata:
  si disegnano sempre, anche lontane dal punto, senza chiedere il WFS; quelle **escluse** non si
  disegnano mai (neanche come particella del punto);
- l'esito «parziale» dice che alcune particelle della tabella catasto non si sono trovate entro 250 m
  dal punto (elenco in `mancanti`): sono quelle da sistemare con Identifica.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import httpx

WFS_AGE = "https://wfs.cartografia.agenziaentrate.gov.it/inspire/wfs/owfs01.php"
CRS = "urn:ogc:def:crs:EPSG::6706"
RAGGIO_CATASTO = 250  # metri attorno al punto in cui cercare le particelle della tabella catasto
RAGGIO_PUNTO = 8  # metri: la particella che contiene il punto
MASSIMO = 2000  # particelle chieste al WFS per riquadro
VERSIONE = 3  # cambia → i risultati conservati si ricalcolano (2: cartella unica, giro notturno; 3: Belfiore e Identifica)
DURATA_OK = 180 * 86400  # secondi: contorno trovato
DURATA_VUOTO = 86400  # nessuna particella: si riprova dopo un giorno
CARTELLA = "mappa_contorni"  # nella cartella dell'archivio (ARCHIVIO_DIR), condivisa da API e worker
ATTRIBUZIONE = "Agenzia delle Entrate – Cartografia catastale (CC BY 4.0)"

_RIF = re.compile(r"^([A-Z0-9]{4})([A-Z0-9_])(\d{4})([A-Z0-9_])([A-Z0-9_])\.(.+)$")
_GML = "{http://www.opengis.net/gml/3.2}"


def wfs() -> str:
    """Indirizzo del WFS delle particelle (PATRIMONIO_CATASTO_WFS; vuoto = contorni spenti)."""
    return os.environ.get("PATRIMONIO_CATASTO_WFS", WFS_AGE).strip()


@dataclass
class Particella:
    rif: str  # riferimento nazionale AdE, es. H199A012400.308
    comune: str = ""  # codice Belfiore
    sezione: str = ""
    foglio: int | None = None
    numero: str = ""
    anelli: list[list[list[float]]] = field(default_factory=list)  # [[lon, lat], …] per anello

    @property
    def chiave(self) -> tuple[int | None, str]:
        return self.foglio, self.numero


def normalizza_foglio(v) -> int | None:
    t = re.sub(r"\D", "", str(v or ""))
    return int(t) if t else None


def normalizza_numero(v) -> str:
    t = str(v or "").strip().upper()
    return (t.lstrip("0") or "0") if t.isdigit() else t


def riferimenti(coppie) -> list[tuple]:
    """(foglio, particella[, belfiore]) della tabella catasto, normalizzati e senza doppioni:
    tuple (foglio, numero, belfiore) con belfiore "" se il comune catastale non è noto."""
    uscita: list[tuple] = []
    for c in coppie:
        foglio, numero = c[0], c[1]
        bel = str(c[2] or "").strip().upper() if len(c) > 2 else ""
        k = (normalizza_foglio(foglio), normalizza_numero(numero), bel)
        if k[0] is not None and k[1] and k not in uscita:
            uscita.append(k)
    return uscita


def _chiave_rif(r) -> tuple:
    return (r[0], r[1], (r[2] if len(r) > 2 else "") or "")


def riquadro(lat: float, lon: float, metri: float) -> tuple[float, float, float, float]:
    """(sud, ovest, nord, est) in gradi attorno al punto."""
    dlat = metri / 111_320
    dlon = metri / (111_320 * max(0.2, math.cos(math.radians(lat))))
    return lat - dlat, lon - dlon, lat + dlat, lon + dlon


def url(r: tuple[float, float, float, float], base: str | None = None) -> str:
    s, o, n, e = r
    return (f"{base or wfs()}?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=CP:CadastralParcel"
            f"&COUNT={MASSIMO}&BBOX={s:.6f},{o:.6f},{n:.6f},{e:.6f},{CRS}")


def _anello(testo: str) -> list[list[float]]:
    v = [float(x) for x in testo.split()]
    # EPSG:6706 nel WFS 2.0: lat lon
    pt = [[round(v[i + 1], 7), round(v[i], 7)] for i in range(0, len(v) - 1, 2)]
    if len(pt) >= 3 and pt[0] != pt[-1]:
        pt.append(pt[0])
    return pt if len(pt) >= 4 else []


def leggi_gml(testo: str | bytes) -> list[Particella]:
    """Particelle di una risposta GetFeature (GML 3.2): poligoni e multisuperfici, buchi compresi."""
    radice = ET.fromstring(testo)
    if radice.tag.endswith("ExceptionReport") or radice.tag.endswith("ServiceExceptionReport"):
        raise ValueError("il WFS ha risposto con un errore: " + " ".join(radice.itertext()).strip()[:200])
    uscita = []
    for el in radice.iter():
        if not el.tag.endswith("}CadastralParcel"):
            continue
        rif = ""
        for figlio in el:
            if figlio.tag.endswith("}NATIONALCADASTRALREFERENCE"):
                rif = (figlio.text or "").strip()
        p = Particella(rif=rif)
        m = _RIF.match(rif)
        if m:
            p.comune, p.sezione = m.group(1), m.group(2).strip("_")
            p.foglio, p.numero = int(m.group(3)), normalizza_numero(m.group(6))
        for pos in el.iter(f"{_GML}posList"):
            a = _anello(pos.text or "")
            if a:
                p.anelli.append(a)
        if p.anelli:
            uscita.append(p)
    return uscita


def _dentro(lon: float, lat: float, anello: list[list[float]]) -> bool:
    d = False
    j = len(anello) - 1
    for i in range(len(anello)):
        xi, yi = anello[i]
        xj, yj = anello[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            d = not d
        j = i
    return d


def contiene(p: Particella, lon: float, lat: float) -> bool:
    # pari-dispari su tutti gli anelli: i buchi (anelli interni) escludono il punto
    return sum(_dentro(lon, lat, a) for a in p.anelli) % 2 == 1


def da_geometria(rif: str, geometria: dict | None) -> Particella | None:
    """Particella da una geometria GeoJSON salvata (Polygon o MultiPolygon, lon/lat)."""
    if not geometria:
        return None
    coord = geometria.get("coordinates") or []
    poligoni = [coord] if geometria.get("type") == "Polygon" else coord
    p = Particella(rif=rif)
    m = _RIF.match(rif or "")
    if m:
        p.comune, p.sezione = m.group(1), m.group(2).strip("_")
        p.foglio, p.numero = int(m.group(3)), normalizza_numero(m.group(6))
    for poli in poligoni:
        for anello in poli or []:
            pt = [[float(x), float(y)] for x, y, *_ in anello]
            if len(pt) >= 4:
                p.anelli.append(pt)
    return p if p.anelli else None


def scegli(particelle: list[Particella], lat: float, lon: float, rif: list[tuple],
           identificate: list[dict] | None = None) -> tuple[list[Particella], str, list[str]]:
    """Particelle della sede, esito e particelle della tabella catasto non trovate.

    Esiti: "catasto" (tutte quelle della tabella catasto e di Identifica), "parziale" (alcune della
    tabella catasto non trovate: `mancanti`, «fg 12 part 34»), "punto" (nessuna in tabella: quella che
    contiene il punto), "nessuna". `identificate`: righe di catasto_mappa della sede ({rif, stato,
    geometria, belfiore, foglio, numero}): le incluse con la geometria si prendono così come sono, le
    escluse non si prendono mai."""
    identificate = identificate or []
    esclusi = {d["rif"] for d in identificate if d.get("stato") == "esclusa"}
    chiave_esclusa = {(normalizza_foglio(d.get("foglio")), normalizza_numero(d.get("numero")), str(d.get("belfiore") or "").upper())
                      for d in identificate if d.get("stato") == "esclusa"}  # fmt: skip
    scelte: list[Particella] = []
    coperte: set[tuple] = set()  # (foglio, numero, belfiore) già prese da Identifica
    for d in identificate:
        if d.get("stato") != "inclusa":
            continue
        p = da_geometria(d["rif"], d.get("geometria"))
        if p is None:
            continue
        p.foglio = p.foglio if p.foglio is not None else normalizza_foglio(d.get("foglio"))
        p.numero = p.numero or normalizza_numero(d.get("numero"))
        p.comune = p.comune or str(d.get("belfiore") or "").upper()
        scelte.append(p)
        coperte.add((p.foglio, p.numero, p.comune))
    candidate = [p for p in particelle if p.rif not in esclusi]
    nel_punto = [p for p in candidate if contiene(p, lon, lat)]
    mancanti: list[str] = []
    if rif:
        comuni_punto = {p.comune for p in nel_punto}
        senza_comune: list[Particella] = []
        for r in rif:
            foglio, numero, bel = _chiave_rif(r)
            if (foglio, numero, bel) in chiave_esclusa:
                continue
            if any(k[0] == foglio and k[1] == numero and (not bel or k[2] == bel) for k in coperte):
                continue
            trovate = [p for p in candidate if p.chiave == (foglio, numero) and (not bel or p.comune == bel)]
            if trovate:
                (scelte if bel else senza_comune).extend(trovate)
            else:
                mancanti.append(f"fg {foglio} part {numero}" + (f" ({bel})" if bel else ""))
        # comune catastale non noto: stesso foglio e numero in un comune vicino, si tengono quelle del comune del punto
        if comuni_punto and any(p.comune in comuni_punto for p in senza_comune):
            senza_comune = [p for p in senza_comune if p.comune in comuni_punto]
        scelte.extend(senza_comune)
        if scelte:
            return _uniche(scelte), ("parziale" if mancanti else "catasto"), mancanti
        if mancanti and not nel_punto:
            return [], "nessuna", mancanti
    elif scelte:
        return _uniche(scelte), "catasto", []
    if nel_punto:
        return _uniche(nel_punto[:1]), "punto", mancanti
    return [], "nessuna", mancanti


def _uniche(particelle: list[Particella]) -> list[Particella]:
    viste, uscita = set(), []
    for p in particelle:
        if p.rif and p.rif in viste:
            continue
        viste.add(p.rif)
        uscita.append(p)
    return uscita


def risultato(scelte: list[Particella], esito: str, mancanti: list[str] | tuple = ()) -> dict:
    """Contorno per la pagina: GeoJSON (MultiPolygon, un poligono per anello: il retino non
    distingue i buchi, che restano disegnati dal bordo), particelle (foglio e numero per scegliere i
    corpi degli edifici) e particelle della tabella catasto non trovate."""
    return {
        "esito": esito,
        "geometria": {"type": "MultiPolygon", "coordinates": [[a] for p in scelte for a in p.anelli]} if scelte else None,
        "particelle": [{"rif": p.rif, "comune": p.comune, "foglio": p.foglio, "numero": p.numero} for p in scelte],
        "mancanti": list(mancanti),
    }


def firma_identificate(identificate: list[dict] | None) -> list:
    """Parte della chiave dei file: cambia se si sceglie, toglie o rinnova una particella."""
    return sorted([str(d.get("rif")), str(d.get("stato")), str(d.get("geometria_il") or "")] for d in identificate or [])


def chiave_cache(lat: float, lon: float, rif: list[tuple], identificate: list[dict] | None = None) -> str:
    t = json.dumps([VERSIONE, round(lat, 6), round(lon, 6), sorted([str(x) for x in _chiave_rif(r)] for r in rif),
                    firma_identificate(identificate), wfs()])  # fmt: skip
    return hashlib.sha256(t.encode()).hexdigest()[:24]


def cartella(archivio_dir: str | Path) -> Path:
    return Path(archivio_dir) / CARTELLA


def leggi_file(cartella: Path, sede_id: int) -> dict | None:
    """Contenuto grezzo del file di una sede ({chiave, quando, risultato}) o None."""
    try:
        d = json.loads((cartella / f"{int(sede_id)}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def leggi_cache(cartella: Path, sede_id: int, chiave: str) -> dict | None:
    d = leggi_file(cartella, sede_id)
    if d is None or d.get("chiave") != chiave:
        return None
    durata = DURATA_OK if (d.get("risultato") or {}).get("geometria") else DURATA_VUOTO
    return d.get("risultato") if time.time() - float(d.get("quando") or 0) < durata else None


def scrivi_cache(cartella: Path, sede_id: int, chiave: str, ris: dict) -> None:
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        tmp = cartella / f".{int(sede_id)}.json.tmp"
        tmp.write_text(json.dumps({"chiave": chiave, "quando": time.time(), "risultato": ris}), encoding="utf-8")
        tmp.replace(cartella / f"{int(sede_id)}.json")
    except OSError:
        pass  # senza cartella scrivibile si ricalcola alla prossima richiesta


async def scarica(client: httpx.AsyncClient, r: tuple[float, float, float, float]) -> list[Particella]:
    risposta = await client.get(url(r))
    if risposta.status_code != 200:
        raise ValueError(f"il WFS risponde {risposta.status_code}")
    return leggi_gml(risposta.content)


def basta_identifica(rif: list[tuple], identificate: list[dict] | None) -> bool:
    """Vero se Identifica copre tutte le particelle della sede: niente richiesta al WFS."""
    incluse = [d for d in identificate or [] if d.get("stato") == "inclusa" and d.get("geometria")]
    if not incluse:
        return False
    prese = {(normalizza_foglio(d.get("foglio")), normalizza_numero(d.get("numero")), str(d.get("belfiore") or "").upper())
             for d in identificate or []}  # fmt: skip
    for r in rif:
        f, n, b = _chiave_rif(r)
        if not any(k[0] == f and k[1] == n and (not b or k[2] == b) for k in prese):
            return False
    return True


async def contorno(client: httpx.AsyncClient, lat: float, lon: float, rif: list[tuple],
                   identificate: list[dict] | None = None) -> dict:
    """Contorno di una sede (senza cache): un riquadro largo se la sede ha particelle in catasto
    (si cercano tra quelle vicine), altrimenti uno stretto attorno al punto; nessuna richiesta se le
    particelle scelte con Identifica coprono tutto."""
    if basta_identifica(rif, identificate):
        return risultato(*scegli([], lat, lon, rif, identificate))
    particelle = await scarica(client, riquadro(lat, lon, RAGGIO_CATASTO if rif else RAGGIO_PUNTO))
    return risultato(*scegli(particelle, lat, lon, rif, identificate))
