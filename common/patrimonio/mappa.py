"""Sfondi della mappa del Patrimonio, serviti dall'API come tessere (proxy con copia in memoria).

La pagina dell'app ha la Content-Security-Policy `connect-src 'self'` e il WMS catastale
dell'Agenzia delle Entrate non ha né EPSG:3857 né CORS: per questo, come in EuGEnio
(fase4-server/servizio/strati.py), le tessere passano dal server. Le fonti si cambiano con
le variabili d'ambiente (un server di tessere interno dell'AUSL, per esempio):

  PATRIMONIO_TESSERE_MAPPA   XYZ della mappa di base (predefinito OpenStreetMap: rispettare la
                             tile usage policy, oppure indicare un server proprio; vuoto = spenta)
  PATRIMONIO_ORTOFOTO_WMS    WMS delle ortofoto (predefinito Regione Emilia-Romagna 2023-24)
  PATRIMONIO_ORTOFOTO_LIVELLO
  PATRIMONIO_CATASTO_WMS     WMS INSPIRE della cartografia catastale (AdE, CC BY 4.0): particelle e
                             contorni dei fabbricati
  PATRIMONIO_TESSERE_DAL_BROWSER  1 (predefinito) = mappa e ortofoto si chiedono dal browser
                             (OSM e Regione hanno il CORS aperto e sono nella CSP di nginx), con
                             ripiego sul server se non rispondono; 0 = sempre dal server

Dal 30/11/2026 (sfondo grigio su datitec) le fonti con EPSG:3857 e CORS aperto si chiedono
direttamente dal browser del PC dell'utente: il contenitore api può non uscire su Internet (o
uscire attraverso un'ispezione TLS con un certificato che non riconosce), e il proxy restituiva
una tessera trasparente senza dirlo. Ora il proxy risponde 502 con il motivo e la pagina passa
al server solo se il browser non riceve le tessere; /mappa/prova-tessere dice cosa vede il server.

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

    def pubblica(self) -> dict:
        d = {
            "id": self.id, "nome": self.nome, "attribuzione": self.attribuzione, "zoom_min": self.zoom_min,
            "zoom_max": self.zoom_max, "sovrapposta": self.sovrapposta, "tipo": self.tipo,
        }  # fmt: skip
        if self.browser and dal_browser():
            d["diretta"] = {"url": self.url} if self.tipo == "xyz" else {
                "url": self.url, "livello": self.livello, "formato": self.formato, "versione": "1.3.0",
                "trasparente": self.trasparente,
            }  # fmt: skip
        return d


def dal_browser() -> bool:
    return os.environ.get("PATRIMONIO_TESSERE_DAL_BROWSER", "1").strip().lower() not in ("0", "no", "false", "")


# domini delle fonti predefinite chieste dal browser: devono stare in img-src e connect-src della
# CSP di frontend/nginx.conf e nginx-locale.conf (controllato dalle prove)
DOMINI_BROWSER = ("https://tile.openstreetmap.org", "https://servizigis.regione.emilia-romagna.it")
# vista d'apertura: le tre province romagnole (Ravenna, Forlì-Cesena, Rimini), [[sud, ovest], [nord, est]]
RIQUADRO_ROMAGNA = [[43.70, 11.40], [44.80, 12.85]]
ZOOM_DETTAGLIO = 16  # particelle e contorni dei fabbricati: da qui in su


def fonti() -> dict[str, Fonte]:
    elenco = []
    mappa = os.environ.get("PATRIMONIO_TESSERE_MAPPA", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
    if mappa:
        elenco.append(Fonte("mappa", "Mappa", "xyz", mappa, os.environ.get(
            "PATRIMONIO_TESSERE_MAPPA_ATTRIBUZIONE", "© contributori OpenStreetMap (ODbL)"), browser=True))
    ortofoto = os.environ.get("PATRIMONIO_ORTOFOTO_WMS", "https://servizigis.regione.emilia-romagna.it/wms/rer2023_24_rgb")
    if ortofoto:
        elenco.append(Fonte(
            "ortofoto", "Ortofoto", "wms", ortofoto,
            os.environ.get("PATRIMONIO_ORTOFOTO_ATTRIBUZIONE", "Regione Emilia-Romagna – Ortofoto RER 2023-24 (CC BY 4.0)"),
            zoom_min=8, zoom_max=19, livello=os.environ.get("PATRIMONIO_ORTOFOTO_LIVELLO", "RER2023_24_RGB"),
            formato="image/jpeg", browser=True,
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


def url_tessera(f: Fonte, z: int, x: int, y: int) -> str:
    if f.tipo == "xyz":
        return f.url.format(z=z, x=x, y=y)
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
                      " a mano nella scheda della sede o con Archivi → censimento MEF (proposte delle coordinate)")
    return {"totale": totale, "con_coordinate": con, "esiti": esiti, "messaggio": messaggio}
