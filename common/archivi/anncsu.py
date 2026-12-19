"""Indirizzario dell'ANNCSU (Archivio Nazionale dei Numeri Civici delle Strade Urbane, Agenzia delle
Entrate e ISTAT) per Archivi → Popola da banche dati → Posizioni (common/archivi/popola.py): le
coordinate dei civici danno la posizione (latitudine/longitudine) delle sedi già presenti, partendo
dal loro indirizzo. L'elenco delle sedi resta del censimento MEF: qui non si crea nessuna sede.

Fonte (verificata il 01/12/2026):
- pagina: https://www.anncsu.gov.it/it/consultazione-dellarchivio/open-data/ (servizi di download
  massivo); scheda del catalogo nazionale dati.gov.it «Stradari ed indirizzari regionali e nazionali
  da ANNCSU» (titolare Agenzia delle Entrate, aggiornamento mensile, licenza CC BY 4.0);
- file: un indirizzario per regione (o nazionale) a
  https://anncsu.open.agenziaentrate.gov.it/age-inspire/opendata/anncsu/getds.php?INDIR_<REGIONE>
  (EMIL = Emilia-Romagna: ZIP di ~29 MB con un CSV di ~170 MB, «INDIR_EMIL_<aaaammgg>.csv»);
- CSV con separatore «;», intestazione CODICE_COMUNE (Belfiore); CODICE_ISTAT; PROGRESSIVO_NAZIONALE;
  CODICE_COMUNALE; ODONIMO (DUG + DUF, es. «VIALE VINCENZO RANDI»); LOCALITA'; DIZIONE_LINGUA1/2;
  PROGRESSIVO_ACCESSO; CODICE_COMUNALE_ACCESSO; CIVICO; ESPONENTE; SPECIFICITA; METRICO;
  PROGRESSIVO_SNC; COORD_X_COMUNE (longitudine); COORD_Y_COMUNE (latitudine); QUOTA; METODO;
  decimali con la virgola, accenti scritti come apostrofo («LIBERTA'»);
- coordinate: gradi decimali nel sistema geodetico nazionale ETRF2000 (epoca 2008.0), realizzazione
  di ETRS89 (metadati dell'indirizzario, metadata_indirizzario.json del sito ANNCSU). Fra ETRS89 e
  WGS84 la trasformazione dell'EPSG (EPSG:1149, «ETRS89 to WGS 84 (1)») ha parametri nulli con
  accuratezza di 1 m, ed è quella che usa PROJ fra EPSG:6706 (RDN2008) e EPSG:4326: le coordinate
  si usano quindi così come sono, senza formule (vedi `a_wgs84`). Niente pyproj.

L'indirizzo è configurabile (POPOLA_URL_ANNCSU, con «{regione}», e il campo nella pagina).
"""

from __future__ import annotations

import csv
import difflib
import io
import math
import os
import re
import tempfile
import unicodedata
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

URL_ANNCSU = os.environ.get("POPOLA_URL_ANNCSU") or (
    "https://anncsu.open.agenziaentrate.gov.it/age-inspire/opendata/anncsu/getds.php?INDIR_{regione}")
# regione e province dell'ente proposte nella pagina (es. POPOLA_ANNCSU_REGIONE=LAZI,
# POPOLA_ANNCSU_PROVINCE=RM,LT); vuote = da scegliere
REGIONE_PREDEFINITA = (os.environ.get("POPOLA_ANNCSU_REGIONE") or "").strip().upper()
PROVINCE_PREDEFINITE = tuple(p.strip().upper() for p in os.environ.get("POPOLA_ANNCSU_PROVINCE", "").split(",")
                             if p.strip())
PAGINA_ANNCSU = "https://www.anncsu.gov.it/it/consultazione-dellarchivio/open-data/"
ATTRIBUZIONE = ("Fonte: ANNCSU – Archivio Nazionale dei Numeri Civici delle Strade Urbane (Agenzia delle Entrate e "
                "ISTAT), indirizzario open data, CC BY 4.0")
SISTEMA = "ETRF2000 (epoca 2008.0), gradi decimali: equivalente a WGS84 entro 1 m"
INTESTAZIONI = {"User-Agent": "AURA open data (Archivi, Popola da banche dati)"}
# codici dei file regionali (getds.php?INDIR_<codice>) come nella pagina del download massivo
REGIONI = {
    "ABRU": "Abruzzo", "BASI": "Basilicata", "CALA": "Calabria", "CAMP": "Campania", "EMIL": "Emilia-Romagna",
    "FRIU": "Friuli Venezia Giulia", "LAZI": "Lazio", "LIGU": "Liguria", "LOMB": "Lombardia", "MARC": "Marche",
    "MOLI": "Molise", "PIEM": "Piemonte", "PUGL": "Puglia", "SARD": "Sardegna", "SICI": "Sicilia",
    "TOSC": "Toscana", "TREN": "Trentino-Alto Adige", "UMBR": "Umbria", "VALL": "Valle d'Aosta", "VENE": "Veneto",
    "ITA": "Italia (file nazionale)",
}  # fmt: skip

# tipi di abbinamento, dal più affidabile
ESATTO, VICINO, VIA, NON_TROVATA = "ESATTO", "VICINO", "VIA", "NON_TROVATA"
TIPI = {ESATTO: "civico esatto", VICINO: "stessa via, civico più vicino", VIA: "solo via (centro dei civici)",
        NON_TROVATA: "non trovata"}  # fmt: skip

# Italia con un po' di margine (come common/patrimonio/mappa.py): fuori da qui il civico si scarta
_LAT_ITALIA = (35.0, 48.0)
_LON_ITALIA = (6.0, 19.0)
_RAGGIO_MINIMO = 3000.0  # metri attorno al centro dei civici del comune


class ErroreAnncsu(Exception):
    pass


def url_regione(url: str | None, regione: str | None) -> str:
    """Indirizzo del file: «{regione}» sostituito dal codice (EMIL...), se c'è."""
    u = (url or URL_ANNCSU).strip()
    return u.replace("{regione}", (regione or REGIONE_PREDEFINITA).upper())


# --- coordinate --------------------------------------------------------------------------------


def a_wgs84(lon: float, lat: float) -> tuple[float, float]:
    """(lat, lon) WGS84 da longitudine e latitudine ETRF2000 dell'ANNCSU. ETRF2000 è una
    realizzazione di ETRS89 e la trasformazione EPSG:1149 ETRS89 → WGS84 ha parametri nulli
    (accuratezza 1 m, quella usata da PROJ per EPSG:6706 → EPSG:4326): i valori restano gli stessi.
    Arrotondate a 6 decimali (~0,1 m), come le colonne NUMERIC(9,6) di sedi."""
    return round(lat, 6), round(lon, 6)


def numero(v: Any) -> float | None:
    """Numero dal CSV (virgola decimale); None se vuoto o illeggibile."""
    t = str(v or "").strip().replace(",", ".")
    if not t:
        return None
    try:
        f = float(t)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def in_italia(lat: float, lon: float) -> bool:
    return _LAT_ITALIA[0] <= lat <= _LAT_ITALIA[1] and _LON_ITALIA[0] <= lon <= _LON_ITALIA[1]


def distanza_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distanza sulla sfera (formula dell'emisenoverso, raggio medio 6371 km), in metri."""
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


# --- normalizzazione degli indirizzi ----------------------------------------------------------

# DUG (denominazioni urbanistiche generiche) abbreviate -> per esteso (chiave senza punti)
DUG_ABBREVIATE = {
    "V": "VIA", "VLE": "VIALE", "VL": "VIALE", "PZZA": "PIAZZA", "PZA": "PIAZZA", "PIAZ": "PIAZZA", "PZ": "PIAZZA",
    "PZZALE": "PIAZZALE", "PLE": "PIAZZALE", "PZLE": "PIAZZALE", "PTTA": "PIAZZETTA", "CSO": "CORSO", "CS": "CORSO",
    "LGO": "LARGO", "VLO": "VICOLO", "VCOLO": "VICOLO", "STR": "STRADA", "SDA": "STRADA", "BGO": "BORGO",
    "CDA": "CONTRADA", "CTRADA": "CONTRADA", "LOC": "LOCALITA", "FRAZ": "FRAZIONE", "FRZ": "FRAZIONE",
    "CIRC": "CIRCONVALLAZIONE", "CIRCNE": "CIRCONVALLAZIONE", "LUNGOM": "LUNGOMARE", "LMARE": "LUNGOMARE",
    "GALL": "GALLERIA", "TRAV": "TRAVERSA", "VTTO": "VIALETTO", "SAL": "SALITA", "VILL": "VILLAGGIO",
}  # fmt: skip
DUG = {"VIA", "VIALE", "PIAZZA", "PIAZZALE", "PIAZZETTA", "CORSO", "LARGO", "VICOLO", "STRADA", "BORGO", "CONTRADA",
       "LOCALITA", "FRAZIONE", "CIRCONVALLAZIONE", "LUNGOMARE", "GALLERIA", "TRAVERSA", "VIALETTO", "SALITA",
       "VILLAGGIO", "PODERE", "CARRAIA", "SUBBORGO", "FORESE", "CARRARA", "BORGHETTO", "STRADONE", "STRADELLO",
       "STRADELLA", "CORTE", "ROTONDA", "VIOTTOLO", "DARSENA", "PASSO", "FORO", "PASSEGGIATA", "ARCO",
       "CARRARONE", "CARRARETTO", "CASE", "TRONCO", "SDRUCCIOLO", "VOLTONE", "RACCORDO", "SENTIERO", "PARCO",
       "LUNGOFIUME", "LUNGOCANALE", "ANGIPORTO", "CALATA", "RAMPA", "SCALINATA", "VICOLETTO", "GIARDINO"}  # fmt: skip
# abbreviazioni dentro il nome (chiave senza punti)
ALTRE_ABBREVIATE = {"FLLI": "FRATELLI", "FLLO": "FRATELLO", "MONS": "MONSIGNORE", "SS": "SANTISSIMI"}
PAROLE_VUOTE = {"DI", "DEL", "DELLA", "DELLE", "DEI", "DEGLI", "DELL", "DELLO", "D", "DA", "E", "ED", "LA", "IL", "LO",
                "GLI", "LE", "L", "AL", "ALLA", "ALLE", "AI", "AGLI", "ALL", "IN"}  # fmt: skip
_ROMANI = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _romano(t: str) -> int | None:
    """Valore di un numero romano di almeno due lettere (XX, IV, XXV...), altrimenti None."""
    if len(t) < 2 or any(c not in _ROMANI for c in t):
        return None
    totale = 0
    for i, c in enumerate(t):
        v = _ROMANI[c]
        totale += -v if i + 1 < len(t) and _ROMANI[t[i + 1]] > v else v
    return totale if 0 < totale <= 100 and _scrivi_romano(totale) == t else None


def _scrivi_romano(n: int) -> str:
    esito = ""
    for valore, lettere in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= valore:
            esito, n = esito + lettere, n - valore
    return esito


def _ascii(testo: Any) -> str:
    t = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[’`'´]", " ", t)


def parole_via(testo: Any) -> list[str]:
    """Parole del nome della via: maiuscole senza accenti, apostrofi come spazi, DUG e abbreviazioni
    per esteso («V.le» → VIALE, «P.zza» → PIAZZA, «F.lli» → FRATELLI), numeri romani in cifre."""
    parole = []
    for i, grezza in enumerate(re.findall(r"[A-Z0-9.]+", _ascii(testo))):
        p = grezza.replace(".", "")
        if not p:
            continue
        if i == 0 and p in DUG_ABBREVIATE:
            p = DUG_ABBREVIATE[p]
        elif p in ALTRE_ABBREVIATE:
            p = ALTRE_ABBREVIATE[p]
        elif i > 0 and (r := _romano(p)) is not None:
            p = str(r)
        parole.append(p)
    return parole


def chiave_via(testo_o_parole: Any) -> str:
    """Chiave di confronto esatto: parole per esteso unite senza spazi."""
    parole = testo_o_parole if isinstance(testo_o_parole, list) else parole_via(testo_o_parole)
    return "".join(parole)


def norma_esponente(v: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", _ascii(v))


_SNC = re.compile(r"(?:\bS\.?\s*N\.?\s*C\b\.?|\bS\.\s*N\b\.?|\bSNC\b|\bSENZA\s+NUMERO\b|\bSN\s*$)")
_ESPONENTE = r"(?:\s*/\s*([A-Z]{1,3}|\d{1,3})|\s*(BIS|TER|QUATER)\b|\s*-?\s*([A-Z])\b(?!\.))?"
_CIVICO = re.compile(r"(?:\b(?:N|NR|NUM|CIV|N°)\.?\s*)?(\d{1,5})" + _ESPONENTE)


@dataclass
class Indirizzo:
    via: list[str]  # parole per esteso (parole_via)
    civico: int | None
    esponente: str
    snc: bool

    @property
    def chiave(self) -> str:
        return chiave_via(self.via)

    def testo_civico(self) -> str:
        if self.civico is None:
            return "snc" if self.snc else ""
        return f"{self.civico}/{self.esponente}" if self.esponente else str(self.civico)


def leggi_indirizzo(testo: Any) -> Indirizzo:
    """Via e civico da un indirizzo libero: «Viale Vincenzo Randi, 5», «V.le Randi 5/A», «Via Roma n. 12 bis»,
    «P.zza del Popolo, 10», «Via Missiroli snc», «Via Asili Baldini, 23/a». Il civico è il primo numero
    dopo la virgola, oppure l'ultimo numero in fondo all'indirizzo (così «Via XX Settembre» e
    «Via 2 Giugno» non hanno civico); gli intervalli «10-12» danno il primo numero."""
    t = re.sub(r"\(.*?\)", " ", _ascii(testo))
    t = re.sub(r"\s+", " ", t).strip(" ,;-")
    snc = bool(_SNC.search(t))
    if snc:
        t = _SNC.sub(" ", t).strip(" ,;-")
    t = re.sub(r"(\d{1,5})\s*(?:-|\bE\b|\bED\b)\s*\d{1,5}\s*$", r"\1", t)  # intervallo: il primo
    via, civico, esponente = t, None, ""
    if "," in t:
        prima, dopo = t.split(",", 1)
        via = prima
        if m := _CIVICO.match(dopo.strip()):
            civico, esponente = int(m.group(1)), next((g for g in m.groups()[1:] if g), "")
    if civico is None and not snc:
        ultimo = None
        for m in _CIVICO.finditer(via):
            ultimo = m
        if ultimo is not None and ultimo.start() > 0 and not via[ultimo.end():].strip(" ,;-"):
            civico, esponente = int(ultimo.group(1)), next((g for g in ultimo.groups()[1:] if g), "")
            via = via[: ultimo.start()]
    via = re.sub(r"\b(?:N|NR|NUM|CIV)\.?\s*$", "", via.strip(" ,;-"))
    return Indirizzo(parole_via(via), civico, norma_esponente(esponente), snc and civico is None)


# --- lettura dell'indirizzario -------------------------------------------------------------------


@dataclass
class Civico:
    numero: int | None
    esponente: str
    lat: float
    lon: float
    testo: str
    metodo: str = ""


@dataclass
class Via:
    odonimo: str
    parole: list[str]
    civici: list[Civico] = field(default_factory=list)


@dataclass
class Comune:
    vie: dict[str, Via] = field(default_factory=dict)  # chiave_via -> Via
    lat: list[float] = field(default_factory=list)
    lon: list[float] = field(default_factory=list)
    centro: tuple[float, float] | None = None  # mediana dei civici
    raggio_m: float = 0.0

    def chiudi(self) -> None:
        """Centro (mediana) e raggio del comune: il doppio della distanza entro cui sta il 95% dei
        civici, almeno _RAGGIO_MINIMO; un punto più lontano è da controllare (civico sbagliato)."""
        if not self.lat:
            return
        la, lo = sorted(self.lat), sorted(self.lon)
        self.centro = (la[len(la) // 2], lo[len(lo) // 2])
        distanze = sorted(distanza_m(*self.centro, a, b) for a, b in zip(self.lat, self.lon, strict=True))
        self.raggio_m = max(_RAGGIO_MINIMO, 2 * distanze[int(0.95 * (len(distanze) - 1))])
        self.lat, self.lon = [], []

    def contiene(self, lat: float, lon: float) -> bool:
        return self.centro is None or distanza_m(*self.centro, lat, lon) <= self.raggio_m


@dataclass
class Indice:
    comuni: dict[str, Comune] = field(default_factory=dict)  # codice ISTAT -> Comune
    righe: int = 0  # righe lette del file
    civici: int = 0  # civici tenuti (dei comuni richiesti, con coordinate valide)
    senza_coordinate: int = 0
    file: str = ""


def _norma_intestazione(h: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", _ascii(h)).strip("_")


def _righe_csv(testo: io.TextIOBase) -> Iterator[dict[str, str]]:
    prima = testo.readline()
    sep = max((";", ",", "\t", "|"), key=prima.count)
    intestazioni = [_norma_intestazione(h) for h in next(csv.reader([prima], delimiter=sep))]
    if "CODICE_ISTAT" not in intestazioni or "ODONIMO" not in intestazioni:
        raise ErroreAnncsu("Il file non sembra l'indirizzario ANNCSU: mancano CODICE_ISTAT o ODONIMO")
    for valori in csv.reader(testo, delimiter=sep):
        yield dict(zip(intestazioni, valori, strict=False))


def righe_file(percorso: Path) -> Iterator[dict[str, str]]:
    """Righe dell'indirizzario (ZIP con il CSV, o CSV), senza caricare il file in memoria."""
    if zipfile.is_zipfile(percorso):
        with zipfile.ZipFile(percorso) as z:
            nomi = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if not nomi:
                raise ErroreAnncsu("Nello ZIP non c'è il CSV dell'indirizzario")
            for nome in nomi:
                with z.open(nome) as grezzo:
                    yield from _righe_csv(io.TextIOWrapper(grezzo, encoding="utf-8-sig", errors="replace", newline=""))
        return
    with percorso.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        yield from _righe_csv(f)


def leggi_indice(righe: Iterable[dict[str, str]], comuni: set[str] | None = None) -> Indice:
    """Indice per comune (codice ISTAT) e via dei civici con coordinate valide in Italia; con
    `comuni`, solo quelli. Le coordinate sono già convertite in WGS84 (a_wgs84)."""
    indice = Indice()
    for r in righe:
        indice.righe += 1
        istat = re.sub(r"\D", "", r.get("CODICE_ISTAT") or "").zfill(6)
        if comuni is not None and istat not in comuni:
            continue
        lon, lat = numero(r.get("COORD_X_COMUNE")), numero(r.get("COORD_Y_COMUNE"))
        if lat is None or lon is None or not in_italia(lat, lon):
            indice.senza_coordinate += 1
            continue
        lat, lon = a_wgs84(lon, lat)
        odonimo = (r.get("ODONIMO") or "").strip()
        parole = parole_via(odonimo)
        if not parole:
            continue
        comune = indice.comuni.setdefault(istat, Comune())
        via = comune.vie.setdefault(chiave_via(parole), Via(odonimo, parole))
        civico = (r.get("CIVICO") or "").strip()
        esponente = norma_esponente(r.get("ESPONENTE"))
        num = int(civico) if civico.isdigit() else None
        if num is None and (r.get("METRICO") or "").strip():
            testo = f"km/m {r['METRICO'].strip()}"
        elif num is None:
            testo = "snc"
        else:
            testo = f"{num}/{esponente}" if esponente else str(num)
        via.civici.append(Civico(num, esponente, lat, lon, testo, (r.get("METODO") or "").strip()))
        comune.lat.append(lat)
        comune.lon.append(lon)
        indice.civici += 1
    for c in indice.comuni.values():
        c.chiudi()
    return indice


# --- abbinamento ---------------------------------------------------------------------------------


def _significative(parole: list[str]) -> list[str]:
    return [p for p in parole if p not in PAROLE_VUOTE]


def _parola_compatibile(s: str, a: str) -> bool:
    """Parola dell'indirizzo della sede contro parola dell'ANNCSU: uguale, iniziale («G» = GIUSEPPE,
    «S» = SANT/SAN/SANTA) o abbreviazione di almeno 3 lettere («GIUS» = GIUSEPPE)."""
    return s == a or (len(s) == 1 and a.startswith(s)) or (len(s) >= 3 and a.startswith(s) and not s.isdigit())


def _sottoinsieme(sede: list[str], anncsu: list[str]) -> bool:
    """Ogni parola significativa della sede trova una parola diversa dell'ANNCSU, nell'ordine, e
    l'ultima coincide (cognome o nome principale: «Asili Baldini» = «ASILI ALESSANDRO BALDINI»)."""
    s, a = _significative(sede), _significative(anncsu)
    if not s or not a or s[-1] != a[-1]:
        return False
    j = 0
    for p in s:
        while j < len(a) and not _parola_compatibile(p, a[j]):
            j += 1
        if j == len(a):
            return False
        j += 1
    return True


def cerca_via(indirizzo: Indirizzo, comune: Comune) -> tuple[Via | None, str, list[str]]:
    """(via, modo, alternative): modo "esatta" (stessa chiave), "parziale" (parole compatibili, una sola
    via possibile), "simile" (nome quasi uguale o DUG diversa: da controllare), "" se non trovata;
    `alternative`: le vie possibili quando sono più di una."""
    if not indirizzo.via:
        return None, "", []
    k = indirizzo.chiave
    if k in comune.vie:
        return comune.vie[k], "esatta", []
    dug = indirizzo.via[0] if indirizzo.via[0] in DUG else None
    resto = indirizzo.via[1:] if dug else indirizzo.via
    candidate = [v for v in comune.vie.values()
                 if (dug is None or v.parole[0] == dug) and _sottoinsieme(resto, v.parole[1:] if v.parole[0] in DUG else v.parole)]
    if len(candidate) > 1:  # la più corta, se è una sola
        minimo = min(len(v.parole) for v in candidate)
        corte = [v for v in candidate if len(v.parole) == minimo]
        if len(corte) == 1:
            return corte[0], "parziale", []
        return None, "", sorted(v.odonimo for v in candidate)[:5]
    if candidate:
        return candidate[0], "parziale", []
    # stesso nome con un'altra DUG (via/viale) o nome quasi uguale (errori di battitura)
    nome = chiave_via(resto)
    altre_dug = [v for v in comune.vie.values() if v.parole[0] in DUG and chiave_via(v.parole[1:]) == nome]
    if len(altre_dug) == 1:
        return altre_dug[0], "simile", []
    if dug is not None and not altre_dug:  # «Via Randi» = «VIALE VINCENZO RANDI», se è l'unica
        altre_dug = [v for v in comune.vie.values() if v.parole[0] in DUG and v.parole[0] != dug
                     and _sottoinsieme(resto, v.parole[1:])]  # fmt: skip
        if len(altre_dug) == 1:
            return altre_dug[0], "simile", []
    per_chiave = {chiave_via(v.parole): v for v in comune.vie.values() if dug is None or v.parole[0] == dug}
    vicine = difflib.get_close_matches(k, list(per_chiave), n=2, cutoff=0.9)
    if len(vicine) == 1 or (len(vicine) == 2 and difflib.SequenceMatcher(None, k, vicine[0]).ratio()
                            > difflib.SequenceMatcher(None, k, vicine[1]).ratio() + 0.03):  # fmt: skip
        return per_chiave[vicine[0]], "simile", []
    return None, "", sorted({v.odonimo for v in altre_dug} | {per_chiave[x].odonimo for x in vicine})[:5]


def _centro(civici: list[Civico]) -> tuple[float, float]:
    return round(sum(c.lat for c in civici) / len(civici), 6), round(sum(c.lon for c in civici) / len(civici), 6)


def abbina(sede: dict[str, Any], indice: Indice) -> dict[str, Any]:
    """Posizione proposta per una sede {id, codice, denominazione, indirizzo, comune, istat}:
    tipo ESATTO (civico ed esponente uguali), VICINO (stessa via, civico più vicino: `differenza` fra i
    numeri, 0 se cambia solo l'esponente; a pari distanza lo stesso lato della strada), VIA (senza civico
    o snc: centro dei civici della via), NON_TROVATA (con il motivo in `nota`)."""
    esito: dict[str, Any] = {k: sede.get(k) for k in ("id", "codice", "denominazione", "indirizzo", "comune", "istat")}
    esito |= {"tipo": NON_TROVATA, "via": None, "odonimo": None, "civico": None, "differenza": None, "lat": None,
              "lon": None, "metodo": None, "civici_via": 0, "avviso": None, "nota": None}  # fmt: skip
    ind = leggi_indirizzo(sede.get("indirizzo"))
    esito["civico_sede"] = ind.testo_civico()
    istat = sede.get("istat")
    if not istat:
        return esito | {"nota": "il comune della sede non ha il codice ISTAT"}
    comune = indice.comuni.get(istat)
    if comune is None:
        return esito | {"nota": "nessun civico con coordinate per il comune nel file ANNCSU (altra regione?)"}
    if not ind.via:
        return esito | {"nota": "indirizzo della sede senza nome della via"}
    via, modo, alternative = cerca_via(ind, comune)
    if via is None:
        nota = f"via non trovata nel comune ({' '.join(ind.via)})"
        if alternative:
            nota += f"; possibili: {', '.join(alternative)}"
        return esito | {"nota": nota}
    esito |= {"via": modo, "odonimo": via.odonimo, "civici_via": len(via.civici)}
    numerati = [c for c in via.civici if c.numero is not None]
    if ind.civico is None or not numerati:
        lat, lon = _centro(via.civici)
        esito |= {"tipo": VIA, "lat": lat, "lon": lon,
                  "nota": f"centro dei {len(via.civici)} civici della via"
                  + (" (la sede non ha civico)" if ind.civico is None else " (nessun civico numerato)")}  # fmt: skip
    else:
        esatti = [c for c in numerati if c.numero == ind.civico and c.esponente == ind.esponente]
        if esatti:
            c = esatti[0]
            esito |= {"tipo": ESATTO, "differenza": 0}
        else:
            c = min(numerati, key=lambda x: (abs(x.numero - ind.civico), (x.numero - ind.civico) % 2 != 0,
                                             x.esponente != "", x.esponente))  # fmt: skip
            esito |= {"tipo": VICINO, "differenza": c.numero - ind.civico,
                      "nota": f"civico {c.testo} invece di {ind.testo_civico()}"}  # fmt: skip
        esito |= {"civico": c.testo, "lat": c.lat, "lon": c.lon, "metodo": c.metodo}
    if not comune.contiene(esito["lat"], esito["lon"]):
        esito["avviso"] = "punto lontano dagli altri civici del comune: da controllare"
    if modo == "simile":
        esito["avviso"] = "; ".join(x for x in (esito["avviso"], f"via abbinata per somiglianza: {via.odonimo}") if x)
    return esito


def riepilogo(esiti: Iterable[dict[str, Any]]) -> dict[str, int]:
    conta = {t: 0 for t in TIPI}
    for e in esiti:
        conta[e["tipo"]] = conta.get(e["tipo"], 0) + 1
    return conta


# --- scaricamento ----------------------------------------------------------------------------------


async def scarica_su_file(http: httpx.AsyncClient, url: str, cartella: str,
                          avanzamento: Callable[[int], Any] | None = None) -> Path:  # fmt: skip
    """Scarica in streaming il file (ZIP) nella cartella. L'indirizzo si può cambiare nella
    pagina: passa dalla protezione SSRF di common/rete.py (solo siti pubblici, reindirizzamenti
    verificati uno per uno)."""
    from common import rete

    percorso = Path(cartella) / "anncsu_indirizzario.zip"
    async with rete.flusso(http, url, intestazioni=INTESTAZIONI) as r:
        if r.status_code >= 400:
            raise ErroreAnncsu(f"{url}: HTTP {r.status_code}")
        letti = 0
        with percorso.open("wb") as f:
            async for pezzo in r.aiter_bytes(1024 * 1024):
                f.write(pezzo)
                letti += len(pezzo)
                if avanzamento is not None and letti % (10 * 1024 * 1024) < len(pezzo):
                    esito = avanzamento(letti)
                    if hasattr(esito, "__await__"):
                        await esito
        nome = r.headers.get("content-disposition", "")
    m = re.search(r'filename="?([^";]+)', nome)
    if m:
        percorso.rename(nuovo := percorso.with_name(Path(m.group(1)).name))
        percorso = nuovo
    return percorso


async def scarica_e_abbina(http: httpx.AsyncClient, url: str, sedi: list[dict[str, Any]],
                           avanzamento: Callable[[str], Any] | None = None,
                           cartella: str | None = None) -> tuple[dict[str, dict[str, Any]], Indice]:  # fmt: skip
    """Scarica l'indirizzario (file temporaneo in `cartella`, es. ARCHIVI_TMP), legge i soli civici dei
    comuni delle sedi e abbina ogni sede: {str(id): esito}."""
    import asyncio

    async def avvisa(testo: str) -> None:
        if avanzamento is not None:
            esito = avanzamento(testo)
            if asyncio.iscoroutine(esito):
                await esito

    comuni = {s["istat"] for s in sedi if s.get("istat")}
    with tempfile.TemporaryDirectory(dir=cartella) as tmp:
        await avvisa(f"Scaricamento dell'indirizzario ANNCSU ({url.rsplit('?', 1)[-1]})")
        percorso = await scarica_su_file(http, url, tmp, lambda n: avvisa(f"Scaricati {n // (1024 * 1024)} MB"))
        await avvisa(f"Lettura dei civici di {len(comuni)} comuni da {percorso.name}")
        indice = await asyncio.to_thread(lambda: leggi_indice(righe_file(percorso), comuni))
        indice.file = percorso.name
    if indice.righe == 0:
        raise ErroreAnncsu("Il file dell'indirizzario è vuoto")
    return {str(s["id"]): abbina(s, indice) for s in sedi}, indice
