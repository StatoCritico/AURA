"""Sfondi della mappa del Patrimonio, serviti dall'API come tessere (proxy con copia in memoria).

La pagina dell'app ha la Content-Security-Policy `connect-src 'self'` e il WMS catastale
dell'Agenzia delle Entrate non ha né EPSG:3857 né CORS: per questo, come in EuGEnio
(fase4-server/servizio/strati.py), le tessere passano dal server. Le fonti si cambiano con
le variabili d'ambiente (un server di tessere interno dell'AUSL, per esempio):

  PATRIMONIO_TESSERE_MAPPA   XYZ della mappa di base (predefinito OpenStreetMap: rispettare la
                             tile usage policy, oppure indicare un server proprio; vuoto = spenta)
  PATRIMONIO_ORTOFOTO_WMS    WMS delle ortofoto (predefinito Regione Emilia-Romagna 2023-24)
  PATRIMONIO_ORTOFOTO_LIVELLO
  PATRIMONIO_CATASTO_WMS     WMS INSPIRE della cartografia catastale (AdE, CC BY 4.0)
"""

from __future__ import annotations

import math
import os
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

    def pubblica(self) -> dict:
        return {
            "id": self.id, "nome": self.nome, "attribuzione": self.attribuzione, "zoom_min": self.zoom_min,
            "zoom_max": self.zoom_max, "sovrapposta": self.sovrapposta,
        }  # fmt: skip


def fonti() -> dict[str, Fonte]:
    elenco = []
    mappa = os.environ.get("PATRIMONIO_TESSERE_MAPPA", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
    if mappa:
        elenco.append(Fonte("mappa", "Mappa", "xyz", mappa, os.environ.get(
            "PATRIMONIO_TESSERE_MAPPA_ATTRIBUZIONE", "© contributori OpenStreetMap (ODbL)")))
    ortofoto = os.environ.get("PATRIMONIO_ORTOFOTO_WMS", "https://servizigis.regione.emilia-romagna.it/wms/rer2023_24_rgb")
    if ortofoto:
        elenco.append(Fonte(
            "ortofoto", "Ortofoto", "wms", ortofoto,
            os.environ.get("PATRIMONIO_ORTOFOTO_ATTRIBUZIONE", "Regione Emilia-Romagna – Ortofoto RER 2023-24 (CC BY 4.0)"),
            zoom_min=8, zoom_max=19, livello=os.environ.get("PATRIMONIO_ORTOFOTO_LIVELLO", "RER2023_24_RGB"),
            formato="image/jpeg",
        ))  # fmt: skip
    catasto = os.environ.get("PATRIMONIO_CATASTO_WMS", "https://wms.cartografia.agenziaentrate.gov.it/inspire/wms/ows01.php")
    if catasto:
        elenco.append(Fonte(
            "catasto", "Particelle catastali", "wms", catasto,
            "Agenzia delle Entrate – Cartografia catastale (CC BY 4.0)",
            zoom_min=16, zoom_max=19, livello="CP.CadastralParcel,codice_plla", crs="EPSG:4258",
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
