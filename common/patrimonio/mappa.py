"""Sfondi e dati della mappa del Patrimonio (pagina web/mappa3d mostrata dall'app in un iframe).

Dal 01/12/2026 la mappa è la pagina statica `frontend/src/web/mappa3d/` (MapLibre GL, codice ripreso
dalla pagina «Modelli 3D» di EuGEnio, stesso autore, AGPL-3.0): la app Flutter le passa con
postMessage la configurazione (`/mappa/config`) e le sedi (`/mappa/sedi`), la pagina chiede le
tessere direttamente alle fonti (CORS aperto, domini nella CSP della location /mappa3d/ di
frontend/nginx.conf e nginx-locale.conf) e, se non arrivano, al proxy dell'API qui sotto.

Fonti (variabili d'ambiente, per esempio un server di tessere interno dell'ente):

  PATRIMONIO_TESSERE_MAPPA   XYZ della mappa di base (predefinito OpenStreetMap: rispettare la
                             tile usage policy, oppure indicare un server proprio; vuoto = spenta)
  PATRIMONIO_ORTOFOTO_TESSERE  XYZ delle ortofoto con `{anno}` (predefinito: ortofoto RGB AGEA del
                             Geoportale AGEA, tessere già pronte degli ImageServer AgEA/Ortofoto_AgEA_<anno>,
                             tutta Italia, 20 cm, CC BY 4.0; vuoto = spenta)
  PATRIMONIO_ORTOFOTO_ANNI   anni dal più recente (predefinito 2024,2023,2022): ogni anno AGEA vola un
                             terzo d'Italia per regioni intere e dove non ha volato dà una tessera
                             trasparente, quindi la pagina sovrappone gli anni (il più recente sopra),
                             come il proxy di EuGEnio (fase4-server/servizio/ortofoto.py) compone le tessere
  PATRIMONIO_ORTOFOTO_ATTRIBUZIONE
  PATRIMONIO_CATASTO_WMS     WMS INSPIRE della cartografia catastale (AdE, CC BY 4.0): particelle e
                             contorni dei fabbricati (né EPSG:3857 né CORS: sempre dal server)
  PATRIMONIO_CATASTO_WFS     WFS INSPIRE delle particelle (AdE, CC BY 4.0) per i contorni delle sedi
                             (common/patrimonio/contorni.py, GET /mappa/contorni; vuoto = contorni spenti)
  PATRIMONIO_EDIFICI3D       sito con gli archivi degli edifici 3D di EuGEnio (`/edifici3d/archivi.json` e
                             i PMTiles dei corpi, CORS aperto; predefinito https://eugenio.statocritico.it;
                             vuoto = vista 3D senza edifici)
  PATRIMONIO_TESSERE_DAL_BROWSER  1 (predefinito) = mappa e ortofoto si chiedono dal browser, con
                             ripiego sul server se non rispondono; 0 = sempre dal server

Il contenitore api può non uscire su Internet (sfondo grigio in produzione, 30/11/2026): il proxy
risponde 502 con il motivo e /mappa/prova-tessere dice cosa vede il server.

Coordinate delle sedi: colonne `latitudine`/`longitudine` di `sedi` (NocoBase). La lettura è
tollerante (testo con la virgola, lat/lon scambiate, zeri, valori fuori dall'Italia) e la mappa
riceve un riepilogo (`diagnosi`) che spiega perché una sede non compare.
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Fonte:
    id: str
    nome: str
    tipo: str  # xyz | wms
    url: str
    attribuzione: str
    zoom_min: int = 0
    zoom_max: int = 19
    livello: str = ""
    crs: str = "EPSG:3857"
    formato: str = "image/png"
    trasparente: bool = False
    sovrapposta: bool = False  # strato sopra lo sfondo (catasto)
    browser: bool = False  # il browser può chiederla direttamente (EPSG:3857 e CORS aperto)
    anni: tuple[int, ...] = ()  # fonti con più anni (`{anno}` nell'URL), dal più recente
    scheda: str = ""  # pagina con la licenza della fonte

    def pubblica(self) -> dict:
        d = {
            "id": self.id, "nome": self.nome, "attribuzione": self.attribuzione, "zoom_min": self.zoom_min,
            "zoom_max": self.zoom_max, "sovrapposta": self.sovrapposta, "tipo": self.tipo,
        }  # fmt: skip
        if self.anni:
            d["anni"] = list(self.anni)
        if self.scheda:
            d["scheda"] = self.scheda
        if self.browser and dal_browser():
            d["diretta"] = {"url": self.url} if self.tipo == "xyz" else {
                "url": self.url, "livello": self.livello, "formato": self.formato, "versione": "1.3.0",
                "trasparente": self.trasparente,
            }  # fmt: skip
        return d


def dal_browser() -> bool:
    return os.environ.get("PATRIMONIO_TESSERE_DAL_BROWSER", "1").strip().lower() not in ("0", "no", "false", "")


# domini chiesti dal browser con le fonti predefinite: devono stare in connect-src della CSP della
# location /mappa3d/ di frontend/nginx.conf e nginx-locale.conf (controllato dalle prove)
DOMINI_BROWSER = ("https://tile.openstreetmap.org", "https://geoportale.agea.gov.it", "https://eugenio.statocritico.it")
ORTOFOTO_AGEA = "https://geoportale.agea.gov.it/image/rest/services/AgEA/Ortofoto_AgEA_{anno}/ImageServer/tile/{z}/{y}/{x}"
ANNI_AGEA = (2024, 2023, 2022)
EDIFICI3D_EUGENIO = "https://eugenio.statocritico.it"
# vista d'apertura predefinita, [[sud, ovest], [nord, est]]: l'Italia intera. Ogni ente imposta la
# propria in Amministrazione → Organizzazione → Profilo dell'ente (enti.mappa_riquadro_json, migrazione 0118)
RIQUADRO_ITALIA = [[36.6, 6.6], [47.1, 18.6]]
TERRITORIO_PREDEFINITO = "Territorio"
# User-Agent delle richieste alle fonti esterne (tessere, WFS, Nominatim...): nome del programma e
# indirizzo del progetto, come chiedono le policy d'uso
AGENTE = "AURA-patrimonio/1.0 (+https://github.com/StatoCritico/AURA)"  # pulsante che torna alla vista d'apertura (enti.territorio)


def riquadro_ente(e: Any) -> list[list[float]]:
    """Vista d'apertura della mappa dell'ente (profilo dell'ente), altrimenti l'Italia."""
    r = getattr(e, "mappa_riquadro_json", None)
    try:
        if isinstance(r, list) and len(r) == 2 and all(len(p) == 2 for p in r):
            return [[float(r[0][0]), float(r[0][1])], [float(r[1][0]), float(r[1][1])]]
    except (TypeError, ValueError):
        pass
    return RIQUADRO_ITALIA


def territorio_ente(e: Any) -> str:
    """Nome breve del territorio dell'ente (profilo dell'ente), altrimenti «Territorio»."""
    return (getattr(e, "territorio", None) or "").strip() or TERRITORIO_PREDEFINITO
ZOOM_DETTAGLIO = 16  # particelle e contorni dei fabbricati: da qui in su


def fonti() -> dict[str, Fonte]:
    elenco = []
    mappa = os.environ.get("PATRIMONIO_TESSERE_MAPPA", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
    if mappa:
        elenco.append(Fonte("mappa", "Mappa", "xyz", mappa, os.environ.get(
            "PATRIMONIO_TESSERE_MAPPA_ATTRIBUZIONE", "© contributori OpenStreetMap (ODbL)"), browser=True))
    ortofoto = os.environ.get("PATRIMONIO_ORTOFOTO_TESSERE", ORTOFOTO_AGEA)
    if ortofoto:
        elenco.append(Fonte(
            "ortofoto", "Ortofoto AGEA", "xyz", ortofoto,
            os.environ.get("PATRIMONIO_ORTOFOTO_ATTRIBUZIONE",
                           "AGEA – Agenzia per le Erogazioni in Agricoltura, ortofoto RGB {anni} (CC BY 4.0)"),
            # sotto lo zoom 10 il servizio dà le panoramiche (PNG), dal 19 risponde 404 (e l'exportImage dà
            # scacchiere: EuGEnio, 19/11/2026): oltre il 18 la mappa ingrandisce le tessere del 18
            zoom_min=6, zoom_max=18, formato="image/jpeg", browser=True,
            anni=anni_ortofoto() if "{anno}" in ortofoto else (), scheda="https://geoportale.agea.gov.it/legal-notes",
        ))  # fmt: skip
    catasto = os.environ.get("PATRIMONIO_CATASTO_WMS", "https://wms.cartografia.agenziaentrate.gov.it/inspire/wms/ows01.php")
    if catasto:
        elenco.append(Fonte(
            "catasto", "Particelle catastali", "wms", catasto,
            "Agenzia delle Entrate – Cartografia catastale (CC BY 4.0)",
            zoom_min=ZOOM_DETTAGLIO, zoom_max=19, livello="CP.CadastralParcel,codice_plla", crs="EPSG:4258",
            trasparente=True, sovrapposta=True,
        ))  # fmt: skip
        # contorni dei fabbricati del catasto (stesso WMS, strato "fabbricati"): né EPSG:3857 né CORS
        elenco.append(Fonte(
            "fabbricati", "Contorni degli edifici", "wms", catasto,
            "Agenzia delle Entrate – Cartografia catastale (CC BY 4.0)",
            zoom_min=ZOOM_DETTAGLIO, zoom_max=19, livello="fabbricati", crs="EPSG:4258",
            trasparente=True, sovrapposta=True,
        ))  # fmt: skip
    return {f.id: f for f in elenco}


def anni_ortofoto() -> tuple[int, ...]:
    """Anni delle ortofoto, dal più recente (PATRIMONIO_ORTOFOTO_ANNI, predefiniti quelli AGEA)."""
    testo = os.environ.get("PATRIMONIO_ORTOFOTO_ANNI", "")
    anni = tuple(sorted({int(a) for a in re.findall(r"\d{4}", testo)}, reverse=True))
    return anni or ANNI_AGEA


def edifici3d() -> str:
    """Sito con gli archivi degli edifici 3D (EuGEnio); vuoto = vista 3D senza edifici."""
    return os.environ.get("PATRIMONIO_EDIFICI3D", EDIFICI3D_EUGENIO).strip().rstrip("/")


def riquadro_tessera(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """(ovest, sud, est, nord) in gradi della tessera XYZ (web mercator)."""
    n = 2**z

    def lat(yy: float) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))

    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def riquadro_mercatore(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """(minx, miny, maxx, maxy) in metri EPSG:3857."""
    r = 20037508.342789244
    lato = 2 * r / 2**z
    return -r + x * lato, r - (y + 1) * lato, -r + (x + 1) * lato, r - y * lato


def url_tessera(f: Fonte, z: int, x: int, y: int, anno: int | None = None) -> str:
    if f.tipo == "xyz":
        if f.anni and anno not in f.anni:
            anno = f.anni[0]
        return f.url.replace("{anno}", str(anno or "")).format(z=z, x=x, y=y)
    if f.crs == "EPSG:3857":
        bbox = ",".join(f"{v:.3f}" for v in riquadro_mercatore(z, x, y))
    else:  # geografiche: nel WMS 1.3.0 EPSG:4258/4326/6706 vogliono lat,lon. Su una tessera dallo
        # zoom 16 la differenza tra lat lineare e mercatore è sotto il pixel (EuGEnio riproietta riga per riga)
        o, s, e, n = riquadro_tessera(z, x, y)
        bbox = f"{s:.8f},{o:.8f},{n:.8f},{e:.8f}"
    sep = "&" if "?" in f.url else "?"
    return (
        f"{f.url}{sep}SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={f.livello}&STYLES=&CRS={f.crs}"
        f"&BBOX={bbox}&WIDTH=256&HEIGHT=256&FORMAT={f.formato}&TRANSPARENT={'TRUE' if f.trasparente else 'FALSE'}"
    )


class Copia:
    """Copia in memoria delle tessere (LRU), per processo."""

    def __init__(self, massimo: int = 3000):
        self.massimo = massimo
        self._dati: OrderedDict[str, tuple[bytes, str]] = OrderedDict()

    def get(self, chiave: str) -> tuple[bytes, str] | None:
        v = self._dati.get(chiave)
        if v is not None:
            self._dati.move_to_end(chiave)
        return v

    def put(self, chiave: str, valore: tuple[bytes, str]) -> None:
        self._dati[chiave] = valore
        self._dati.move_to_end(chiave)
        while len(self._dati) > self.massimo:
            self._dati.popitem(last=False)


# --------------------------------------------------------------------------- coordinate delle sedi

# Italia con un po' di margine: fuori da qui una coordinata è sbagliata
_LAT_ITALIA = (35.0, 48.0)
_LON_ITALIA = (6.0, 19.0)


def numero(v) -> float | None:
    """Coordinata da numero, Decimal o testo («44,1234», « 44.1 », «12°…» no): None se vuota o illeggibile."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        try:
            f = float(v)
        except (InvalidOperation, ValueError):
            return None
        return f if math.isfinite(f) else None
    t = str(v).strip().replace("\u00a0", "").replace(" ", "")
    if not t:
        return None
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    try:
        f = float(t)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _in_italia(lat: float, lon: float) -> bool:
    return _LAT_ITALIA[0] <= lat <= _LAT_ITALIA[1] and _LON_ITALIA[0] <= lon <= _LON_ITALIA[1]


def coordinate(lat_grezza, lon_grezza) -> tuple[float | None, float | None, str]:
    """(lat, lon, esito): esito "ok", "invertite" (scambiate e corrette), "vuote", "parziali"
    (una sola delle due), "zero" (0/0, segnaposto) o "non_valide" (illeggibili o fuori dall'Italia)."""
    lat, lon = numero(lat_grezza), numero(lon_grezza)
    vuota_lat = lat_grezza is None or str(lat_grezza).strip() == ""
    vuota_lon = lon_grezza is None or str(lon_grezza).strip() == ""
    if vuota_lat and vuota_lon:
        return None, None, "vuote"
    if vuota_lat or vuota_lon:
        return None, None, "parziali"
    if lat is None or lon is None:
        return None, None, "non_valide"
    if lat == 0 and lon == 0:
        return None, None, "zero"
    if _in_italia(lat, lon):
        return lat, lon, "ok"
    if _in_italia(lon, lat):
        return lon, lat, "invertite"
    return None, None, "non_valide"


_SINONIMI_TIPO = {
    "edificio": "edificio", "edifici": "edificio", "fabbricato": "edificio", "fabbricati": "edificio",
    "immobile": "edificio", "stabile": "edificio", "terreno": "terreno", "terreni": "terreno",
    "area": "terreno", "raggruppamento": "raggruppamento", "raggruppamenti": "raggruppamento",
    "comprensorio": "raggruppamento",
}  # fmt: skip


#: Tipi di sede senza un luogo fisico (entità di area, come i raggruppamenti territoriali nTTT):
#: non vanno sulla mappa né si posizionano con l'ANNCSU.
SENZA_POSIZIONE = frozenset({"raggruppamento"})


def ha_posizione(v) -> bool:
    """Vero se la sede (dal suo tipo grezzo) è un luogo fisico da mettere sulla mappa."""
    return tipo_sede(v) not in SENZA_POSIZIONE


def tipo_sede(v) -> str:
    """Tipo della sede normalizzato (edificio, terreno, raggruppamento); "altro" se assente o ignoto."""
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().strip().lower()
    t = re.sub(r"\s+", " ", t)
    if t in _SINONIMI_TIPO:
        return _SINONIMI_TIPO[t]
    for parola in t.split(" "):
        if parola in _SINONIMI_TIPO:
            return _SINONIMI_TIPO[parola]
    return "altro"


_SPIEGAZIONI = {
    "vuote": "latitudine e longitudine vuote",
    "parziali": "solo una delle due coordinate",
    "zero": "coordinate a zero",
    "non_valide": "coordinate illeggibili o fuori dall'Italia",
}


def diagnosi(esiti: dict[str, int], totale: int) -> dict:
    """Riepilogo per la pagina: quante sedi (con i filtri) e perché alcune non sono sulla mappa."""
    con = esiti.get("ok", 0) + esiti.get("invertite", 0)
    parti = [f"{n} con {_SPIEGAZIONI[k]}" for k in ("vuote", "parziali", "zero", "non_valide") if (n := esiti.get(k, 0))]
    messaggio = f"{totale} sedi, {con} con coordinate"
    if parti:
        messaggio += " (" + "; ".join(parti) + ")"
    if esiti.get("invertite"):
        messaggio += f"; {esiti['invertite']} con latitudine e longitudine scambiate (corrette sulla mappa)"
    if totale and not con:
        messaggio += (". Le colonne latitudine e longitudine della tabella sedi in archivio sono da compilare:"
                      " a mano nella scheda della sede o con Archivi → Popola da banche dati → Posizioni (ANNCSU),"
                      " che le ricava dall'indirizzo")
    elif con < totale:
        messaggio += ". Le posizioni mancanti: Archivi → Popola da banche dati → Posizioni (ANNCSU), dall'indirizzo"
    return {"totale": totale, "con_coordinate": con, "esiti": esiti, "messaggio": messaggio}
