"""Rilievi (nuvole di punti): formati ammessi, lettura delle intestazioni, allineamento con il modello, file nell'archivio.

    <bim>/_nuvole/<id>/{originale.<ext>, punti.bin, indice.json}

Qui non serve numpy: lo usa anche l'API. La preparazione dei punti sta in nuvole_prepara.py (processo a parte del worker),
la lettura dei file in nuvole_lettori.py. Come archivio.py, le funzioni sui file sono sincrone: asyncio.to_thread."""

from __future__ import annotations

import asyncio
import math
import os
import re
import shutil
import struct
from pathlib import Path
from typing import Any

from common.bim import archivio as A

NUVOLE, PUNTI, INDICE = "_nuvole", "punti.bin", "indice.json"
ESTENSIONI = (".las", ".laz", ".ply", ".e57")
UNITA = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048}
MASSIMO_BLOCCO = 8 * 1024 * 1024
BYTE_PUNTO = 12
MAX_XML_E57 = 256 * 1024 * 1024

_TESTO = "non dice da solo unità e colonne: aprirlo con CloudCompare (gratuito) e salvarlo come LAS, LAZ o E57"
CONVERSIONI = {
    ".rcp": "è un progetto di Autodesk ReCap, formato chiuso: aprirlo in ReCap ed esportarlo in E57",
    ".rcs": "è una scansione di Autodesk ReCap, formato chiuso: aprirla in ReCap ed esportarla in E57",
    ".xyz": _TESTO, ".pts": _TESTO, ".ptx": _TESTO, ".txt": _TESTO, ".asc": _TESTO, ".csv": _TESTO,
    ".pcd": "va salvato come LAS, LAZ, PLY o E57 con CloudCompare (gratuito)",
    ".fls": "è una scansione FARO: esportarla in E57 da FARO SCENE",
    ".lsproj": "è un progetto FARO SCENE: esportarlo in E57 da SCENE",
    ".zfs": "è una scansione Z+F: esportarla in E57 da LaserControl",
    ".imp": "è un progetto Leica Cyclone: esportarlo in E57 da Cyclone",
    ".pod": "è una nuvola Bentley: esportarla in LAS o E57 da Pointools",
    ".zip": "è un archivio compresso: estrarre il file della nuvola e caricare quello",
    ".splat": "contiene gaussian splat, non punti misurati: serve la nuvola di punti del rilievo",
    ".spz": "contiene gaussian splat, non punti misurati: serve la nuvola di punti del rilievo",
}  # fmt: skip


class NuvolaNonValida(Exception):
    """Il file o i dati non vanno: messaggio per l'utente, ritentare non serve."""


def rifiuta_formato(nome: str) -> str | None:
    """Perché un file con questo nome non si carica, con la conversione da fare; None se il formato va bene."""
    est = Path(nome).suffix.lower()
    if est in ESTENSIONI:
        return None
    perche = CONVERSIONI.get(est, "non è un formato di nuvola di punti riconosciuto: servono LAS, LAZ, PLY o E57")
    return f"Il file {est or 'senza estensione'} {perche}"


# --- intestazioni ----------------------------------------------------------------------------------

_LAS_LUNGHEZZE = {0: 20, 1: 28, 2: 26, 3: 34, 4: 57, 5: 63, 6: 30, 7: 36, 8: 38, 9: 59, 10: 67}
LAS_COLORE = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}


def testa_las(percorso: Path) -> dict[str, Any]:
    with open(percorso, "rb") as f:
        b = f.read(375)
        if len(b) < 227 or b[:4] != b"LASF":
            raise NuvolaNonValida("Il file non è un LAS o LAZ leggibile: l'intestazione manca o è rovinata")
        minore = b[25]
        lunga, dati, vlr = struct.unpack_from("<HII", b, 94)
        formato, record = struct.unpack_from("<BH", b, 104)
        punti = struct.unpack_from("<I", b, 107)[0]
        if minore >= 4 and lunga >= 375 and len(b) >= 255:
            punti = struct.unpack_from("<Q", b, 247)[0] or punti
        scala, origine = struct.unpack_from("<3d", b, 131), struct.unpack_from("<3d", b, 155)
        compresso, formato = bool(formato & 0xC0), formato & 0x3F
        if formato not in _LAS_LUNGHEZZE or record < _LAS_LUNGHEZZE[formato]:
            raise NuvolaNonValida(f"Formato dei punti LAS {formato} non previsto: salvare di nuovo il file con CloudCompare")
        if not all(math.isfinite(x) for x in (*scala, *origine)) or not all(scala):
            raise NuvolaNonValida("L'intestazione del file LAS ha una scala non valida")
        laszip = None
        if compresso:
            f.seek(lunga)
            for _ in range(min(vlr, 1000)):
                t = f.read(54)
                if len(t) < 54:
                    break
                utente, numero, lungo = t[2:18].rstrip(b"\0"), *struct.unpack_from("<HH", t, 18)
                corpo = f.read(lungo)
                if utente == b"laszip encoded" and numero == 22204:
                    laszip = corpo
            if laszip is None:
                raise NuvolaNonValida("Il file è compresso ma manca la descrizione LASzip: salvarlo di nuovo come LAS")
    if not compresso and dati + punti * record > os.path.getsize(percorso):
        raise NuvolaNonValida("Il file LAS è incompleto: dichiara più punti di quelli che contiene. Copiarlo o caricarlo di nuovo")
    return {"formato": "laz" if compresso else "las", "punti": punti, "dati": dati, "tipo": formato, "record": record, "scala": scala,
            "origine": origine, "laszip": laszip, "colore": formato in LAS_COLORE}  # fmt: skip


_PLY_TIPI = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
             "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}  # fmt: skip


def testa_ply(percorso: Path) -> dict[str, Any]:
    with open(percorso, "rb") as f:
        testa = f.read(64 * 1024)
    m = re.search(rb"end_header[ \t]*(\r\n|\n|\r)", testa)
    if not testa.startswith(b"ply") or m is None:
        raise NuvolaNonValida("Il file non è un PLY leggibile: l'intestazione manca o è rovinata")
    codifica, elementi = None, []
    for riga in testa[: m.start()].decode("latin-1").splitlines():
        p = riga.split()
        if not p:
            continue
        if p[0] == "format" and len(p) > 1:
            codifica = p[1]
        elif p[0] == "element" and len(p) == 3 and p[2].isdigit():
            elementi.append((p[1], int(p[2]), []))
        elif p[0] == "property" and elementi and len(p) >= 3:
            elementi[-1][2].append((p[-1], None if p[1] == "list" else _PLY_TIPI.get(p[1])))
    if codifica not in ("ascii", "binary_little_endian", "binary_big_endian") or not elementi:
        raise NuvolaNonValida("L'intestazione del file PLY non è completa")
    nome, punti, campi = elementi[0]
    if nome != "vertex" or any(t is None for _, t in campi):
        raise NuvolaNonValida("Nel file PLY i punti non vengono per primi o hanno campi a lunghezza variabile: salvarlo di nuovo con CloudCompare")
    nomi = [n for n, _ in campi]
    if not {"x", "y", "z"} <= set(nomi):
        raise NuvolaNonValida("Nel file PLY mancano le coordinate x, y, z")
    if "f_dc_0" in nomi:
        raise NuvolaNonValida("Il file PLY contiene gaussian splat, non punti misurati: serve la nuvola di punti del rilievo")
    terne = (("red", "green", "blue"), ("diffuse_red", "diffuse_green", "diffuse_blue"), ("r", "g", "b"))
    colore = next((t for t in terne if set(t) <= set(nomi)), None)
    intensita = next((n for n in nomi if n.lower() in ("intensity", "scalar_intensity", "reflectance", "scalar_reflectance")), None)
    dim = sum(int(t[1]) for _, t in campi)
    if codifica != "ascii" and m.end() + punti * dim > os.path.getsize(percorso):
        raise NuvolaNonValida("Il file PLY è incompleto: dichiara più punti di quelli che contiene. Copiarlo o caricarlo di nuovo")
    return {"formato": "ply", "punti": punti, "dati": m.end(), "codifica": codifica, "campi": campi, "colore": colore, "intensita": intensita,
            "maglia": any(n == "face" and k for n, k, _ in elementi)}  # fmt: skip


def _xml_e57(percorso: Path) -> None:
    """L'intestazione XML di un E57 la legge una libreria che segue le entità esterne: con un DTD (che lo standard non usa) il file potrebbe
    farle aprire altri file o indirizzi, o moltiplicare il testo. Le pagine sono di 1024 byte, gli ultimi 4 di controllo."""
    with open(percorso, "rb") as f:
        testa = f.read(48)
        if len(testa) < 48:
            raise NuvolaNonValida("Il file E57 è incompleto")
        dove, lungo, pagina = struct.unpack_from("<QQQ", testa, 24)
        if not 64 <= pagina <= 1 << 20 or not 0 < lungo <= MAX_XML_E57 or dove >= os.path.getsize(percorso):
            raise NuvolaNonValida("L'intestazione del file E57 non è valida")
        f.seek(dove - dove % pagina)
        grezzo = f.read((lungo // (pagina - 4) + 3) * pagina)
    xml = b"".join(grezzo[i : i + pagina - 4] for i in range(0, len(grezzo), pagina))[dove % pagina :][:lungo]
    # anche scritto con due byte per carattere (UTF-16)
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", xml.replace(b"\0", b""), re.I):
        raise NuvolaNonValida("Il file E57 contiene un DTD (DOCTYPE): non è ammesso")


def esamina(percorso: Path) -> dict[str, Any]:
    """Formato e numero di punti dall'intestazione (None per gli E57, che lo dicono dopo). NuvolaNonValida se non si legge."""
    with open(percorso, "rb") as f:
        firma = f.read(8)
    if firma[:4] == b"LASF":
        t = testa_las(percorso)
    elif firma[:3] == b"ply":
        t = testa_ply(percorso)
    elif firma == b"ASTM-E57":
        _xml_e57(percorso)
        t = {"formato": "e57", "punti": None}
    else:
        raise NuvolaNonValida("Il contenuto del file non è una nuvola LAS, LAZ, PLY o E57")
    if t["punti"] == 0:
        raise NuvolaNonValida("Il file non contiene punti")
    return t


# --- allineamento -----------------------------------------------------------------------------------
# p_modello = Rz(rotazione) · (p_file − perno) + perno + traslazione      (metri, Z in alto, coordinate dell'IFC)


def applica(a: dict[str, Any] | None, p: list[float]) -> list[float]:
    if not a:
        return list(p)
    r = math.radians(a.get("rotazione") or 0)
    c, s = math.cos(r), math.sin(r)
    k, t = a["perno"], a["traslazione"]
    x, y = p[0] - k[0], p[1] - k[1]
    return [c * x - s * y + k[0] + t[0], s * x + c * y + k[1] + t[1], p[2] + t[2]]


def allinea(coppie: list[dict[str, list[float]]]) -> dict[str, Any]:
    """Traslazione e rotazione attorno a Z che portano i punti della nuvola su quelli del modello (minimi quadrati), con lo
    scarto di ogni coppia in mm. Le differenze di scala non si correggono: si vedono negli scarti."""
    if len(coppie) < 2:
        raise NuvolaNonValida("Servono almeno due coppie di punti")
    n = len(coppie)
    da, a = [c["nuvola"] for c in coppie], [c["modello"] for c in coppie]
    g = [math.fsum(p[i] for p in da) / n for i in range(3)]
    h = [math.fsum(p[i] for p in a) / n for i in range(3)]
    seno = coseno = largo = 0.0
    for p, q in zip(da, a, strict=True):
        x, y, u, v = p[0] - g[0], p[1] - g[1], q[0] - h[0], q[1] - h[1]
        coseno += x * u + y * v
        seno += x * v - y * u
        largo = max(largo, math.hypot(x, y), math.hypot(u, v))
    if largo < 0.05 or math.hypot(seno, coseno) < 1e-9:
        raise NuvolaNonValida("I punti sono uno sopra l'altro: per trovare la rotazione servono punti lontani fra loro in pianta")
    r = {"modo": "punti", "rotazione": math.degrees(math.atan2(seno, coseno)), "perno": g,
         "traslazione": [h[i] - g[i] for i in range(3)], "coppie": [{"nuvola": p, "modello": q} for p, q in zip(da, a, strict=True)]}  # fmt: skip
    scarti = [1000 * math.dist(applica(r, p), q) for p, q in zip(da, a, strict=True)]
    return {**r, "scarti_mm": [round(s, 1) for s in scarti], "errore_mm": round(math.sqrt(math.fsum(s * s for s in scarti) / n), 1)}


# --- limiti --------------------------------------------------------------------------------------------


async def occupato(db, ente_id: str) -> int:
    """Byte occupati ora da tutti i rilievi dell'ente, eliminati compresi finché non si libera lo spazio."""
    from sqlalchemy import func, select

    from common.bim.modelli_nuvole import BimNuvola

    return int(await db.scalar(select(func.sum(BimNuvola.spazio_originale + BimNuvola.spazio_dati)).where(BimNuvola.ente_id == ente_id)) or 0)


async def controlla_arrivo(db, ente_id: str, base: Path, nome: str, dimensione: int, promessi: int = 0, copia: bool = True) -> dict[str, int]:
    """Prima di ricevere (o prendere dall'archivio, senza [copia]) il file di un rilievo: formato, dimensione, spazio dell'ente
    e del disco, contando i punti preparati. Restituisce i limiti dell'ente."""
    from common.bim.modelli_nuvole import limiti_ente

    if perche := rifiuta_formato(nome):
        raise A.ErroreArchivio(perche)
    limiti = await limiti_ente(db, ente_id)
    if dimensione > limiti["dimensione_massima_mb"] * 1024 * 1024:
        raise A.ErroreArchivio(f"File troppo grande: {A._mb(dimensione)} MB, il massimo per un rilievo è {limiti['dimensione_massima_mb']} MB "
                               "(si cambia in Rilievi → Limiti)", 413)  # fmt: skip
    piena = dimensione * (6 if nome.lower().endswith((".laz", ".e57")) else 1)  # questi arrivano compressi
    serve = (dimensione if copia else 0) + min(piena, limiti["punti_massimi"] * BYTE_PUNTO)
    if totale := limiti["spazio_totale_mb"] * 1024 * 1024:
        gia = await occupato(db, ente_id)
        if gia + serve + promessi > totale:
            raise A.ErroreArchivio(f"I rilievi occupano già {A._mb(gia)} MB dei {limiti['spazio_totale_mb']} concessi e questo ne chiede fino a {A._mb(serve)}: "
                                   "liberare lo spazio di quelli che non servono o alzare il limite (Rilievi → Limiti)", 507)  # fmt: skip
    await asyncio.to_thread(A.controlla_spazio, base, serve + promessi)
    return limiti


# --- file ------------------------------------------------------------------------------------------


def cartella_di(id_: str) -> str:
    return f"{NUVOLE}/{id_}"


def nome_originale(formato: str) -> str:
    return f"originale.{formato}"


def deposita(base: Path, sorgente: Path, cartella: str, formato: str) -> int:
    """Sposta (stesso disco: nessuna copia, nessuno spazio in più) il file caricato nella cartella del rilievo."""
    try:
        dove = A.dentro(base, cartella)
        dove.mkdir(parents=True, exist_ok=True)
        os.rename(sorgente, dove / nome_originale(formato))
        return (dove / nome_originale(formato)).stat().st_size
    except OSError as e:
        raise A.spiega(e, base) from e


def restituisci(base: Path, cartella: str, formato: str, dove: Path) -> None:
    """Dopo una registrazione non riuscita il file torna fra i caricamenti, così si può riprovare."""
    try:
        c = A.dentro(base, cartella)
        os.rename(c / nome_originale(formato), dove)
        c.rmdir()
    except (OSError, A.ErroreArchivio):
        pass


def togli_originale(base: Path, cartella: str, formato: str) -> None:
    try:
        (A.dentro(base, cartella) / nome_originale(formato)).unlink(missing_ok=True)
    except OSError as e:
        raise A.spiega(e, base) from e


def svuota(base: Path, cartella: str) -> None:
    """Toglie i file di un rilievo eliminato."""
    if not cartella.startswith(f"{NUVOLE}/") or not A._ID.match(cartella[len(NUVOLE) + 1 :]):
        raise A.ErroreArchivio("Cartella del rilievo non valida")
    dove = A.dentro(base, cartella)
    if dove.is_dir():
        try:
            shutil.rmtree(dove)
        except OSError as e:
            raise A.spiega(e, base) from e


def leggi_blocco(percorso: Path, da: int, a: int) -> bytes:
    """Byte [da, a) dei punti preparati."""
    try:
        with open(percorso, "rb") as f:
            f.seek(da)
            b = f.read(a - da)
    except FileNotFoundError as e:
        raise A.ErroreArchivio("I punti del rilievo non sono più nell'archivio", 404) from e
    except OSError as e:
        raise A.spiega(e, percorso.parent) from e
    if len(b) != a - da:
        raise A.ErroreArchivio("Blocco fuori dal file dei punti", 416)
    return b
