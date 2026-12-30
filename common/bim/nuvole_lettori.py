"""Lettura a flusso delle nuvole LAS, LAZ, PLY ed E57 (numpy; lazrs per i LAZ, pye57 per gli E57: solo nel worker).

`apri(percorso)` restituisce un lettore con `punti` (dichiarati), `blocchi()` (ripetibile) e `avvisi`. Ogni blocco è
(xyz float64 [n,3], rgb [n,3] o None, intensità o None); i valori sono quelli del file, senza conversioni."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np

from common.bim.nuvole import LAS_COLORE, NuvolaNonValida, esamina, testa_las, testa_ply

QUANTI = 1_000_000
ROVINATO = "Il file LAZ è incompleto o rovinato: copiarlo o caricarlo di nuovo"
Blocco = tuple[np.ndarray, np.ndarray | None, np.ndarray | None]


class _Lettore:
    punti = 0
    # valore del colore pieno; None: si ricava dal massimo trovato (nei LAS c'è chi scrive 8 bit in un campo da 16)
    colore_pieno: float | None = 255.0

    def __init__(self, percorso: Path):
        self.percorso = percorso
        self.avvisi: list[str] = []

    def blocchi(self) -> Iterator[Blocco]:
        raise NotImplementedError


class LettoreLas(_Lettore):
    colore_pieno = None

    def __init__(self, percorso: Path):
        super().__init__(percorso)
        self.t = t = testa_las(percorso)
        self.punti = t["punti"]
        campi = {"names": ["xyz", "i"], "formats": [("<i4", 3), "<u2"], "offsets": [0, 12], "itemsize": t["record"]}
        if t["colore"]:
            campi["names"].append("rgb")
            campi["formats"].append(("<u2", 3))
            campi["offsets"].append(LAS_COLORE[t["tipo"]])
        self.tipo = np.dtype(campi)

    def blocchi(self) -> Iterator[Blocco]:
        t = self.t
        scala, origine = np.array(t["scala"]), np.array(t["origine"])
        with open(self.percorso, "rb", buffering=1024 * 1024) as f:
            f.seek(t["dati"])
            laz = None
            if t["laszip"] is not None:
                import lazrs

                try:
                    laz = lazrs.LasZipDecompressor(f, t["laszip"])
                except Exception as e:
                    raise NuvolaNonValida(ROVINATO) from e
            mancano = self.punti
            while mancano:
                n = min(QUANTI, mancano)
                b = np.empty(n * t["record"], np.uint8)
                if laz is not None:
                    try:
                        laz.decompress_many(b)
                    except Exception as e:  # lazrs.LazrsError o OSError: file tronco o rovinato
                        raise NuvolaNonValida(ROVINATO) from e
                elif f.readinto(memoryview(b)) != len(b):
                    raise NuvolaNonValida("Il file LAS è incompleto: copiarlo o caricarlo di nuovo")
                mancano -= n
                r = b.view(self.tipo)
                yield r["xyz"] * scala + origine, r["rgb"] if t["colore"] else None, r["i"]


class LettorePly(_Lettore):
    def __init__(self, percorso: Path):
        super().__init__(percorso)
        self.t = t = testa_ply(percorso)
        self.punti = t["punti"]
        ordine = ">" if t["codifica"] == "binary_big_endian" else "<"
        self.tipo = np.dtype([(f"c{i}", ordine + tipo) for i, (_, tipo) in enumerate(t["campi"])])
        self.dove = {}
        for i, (nome, _) in enumerate(t["campi"]):
            self.dove.setdefault(nome, f"c{i}")
        if t["colore"]:
            tipo = self.tipo[self.dove[t["colore"][0]]]
            self.colore_pieno = 1.0 if tipo.kind == "f" else float(np.iinfo(tipo).max)
        self.singola = self.tipo[self.dove["x"]].itemsize == 4
        if t["maglia"]:
            self.avvisi.append("Il file contiene una mesh: si usano solo i suoi vertici")

    def blocchi(self) -> Iterator[Blocco]:
        t, mancano = self.t, self.punti
        with open(self.percorso, "rb", buffering=1024 * 1024) as f:
            f.seek(t["dati"])
            while mancano:
                n = min(QUANTI, mancano)
                if t["codifica"] == "ascii":
                    try:
                        m = np.loadtxt(f, max_rows=n, ndmin=2, comments=None)
                    except ValueError as e:
                        raise NuvolaNonValida("Nel file PLY c'è una riga che non si legge") from e
                    if m.shape != (n, len(t["campi"])):
                        raise NuvolaNonValida("Il file PLY è incompleto: copiarlo o caricarlo di nuovo")
                    leggi = lambda nome, m=m: m[:, int(self.dove[nome][1:])]  # noqa: E731
                else:
                    r = np.empty(n, self.tipo)
                    if f.readinto(memoryview(r).cast("B")) != r.nbytes:
                        raise NuvolaNonValida("Il file PLY è incompleto: copiarlo o caricarlo di nuovo")
                    leggi = lambda nome, r=r: r[self.dove[nome]]  # noqa: E731
                mancano -= n
                xyz = np.column_stack([leggi(c) for c in "xyz"]).astype(np.float64)
                yield (xyz, np.column_stack([leggi(c) for c in t["colore"]]) if t["colore"] else None,
                       leggi(t["intensita"]) if t["intensita"] else None)  # fmt: skip


class LettoreE57(_Lettore):
    """Tutte le scansioni del file, ognuna con la sua posizione, nelle coordinate comuni del file."""

    def __init__(self, percorso: Path):
        super().__init__(percorso)
        import pye57

        try:
            self.e = pye57.E57(str(percorso))
            teste = [self.e.get_header(i) for i in range(self.e.scan_count)]
            self.scansioni = [(t, set(t.point_fields)) for t in teste if t.point_count]
        except Exception as e:  # E57Exception, KeyError
            raise NuvolaNonValida("Il file E57 non si legge: è incompleto o non rispetta lo standard ASTM E2807") from e
        self.punti = sum(t.point_count for t, _ in self.scansioni)
        if not self.punti:
            raise NuvolaNonValida("Il file E57 non contiene punti (solo immagini o scansioni vuote)")
        # si promette il colore solo se ce l'hanno tutte le scansioni; chi non ce l'ha resta grigio
        senza = sum("colorRed" not in c for _, c in self.scansioni)
        if 0 < senza < len(self.scansioni):
            self.avvisi.append(f"{senza} scansioni su {len(self.scansioni)} sono senza colore: i loro punti sono grigi")
        self.colore = senza < len(self.scansioni)
        self.intensita = any("intensity" in c for _, c in self.scansioni)

    def blocchi(self) -> Iterator[Blocco]:
        for t, campi in self.scansioni:
            sferiche = "cartesianX" not in campi
            assi = ["sphericalRange", "sphericalAzimuth", "sphericalElevation"] if sferiche else ["cartesianX", "cartesianY", "cartesianZ"]
            if not set(assi) <= campi:
                raise NuvolaNonValida("Una scansione del file E57 è senza coordinate")
            stato = "sphericalInvalidState" if sferiche else "cartesianInvalidState"
            colori = ["colorRed", "colorGreen", "colorBlue"] if "colorRed" in campi else []
            nomi = [*assi, *colori, *[c for c in ("intensity", stato) if c in campi]]
            dati, buffer = self.e.make_buffers(nomi, QUANTI)
            pieno = _colore_pieno(t) if colori else 255.0
            giro = _rotazione(t.rotation) if t.has_pose() else None
            lettore = t.points.reader(buffer)
            try:
                while n := lettore.read():
                    v = {k: d[:n] for k, d in dati.items()}
                    buoni = v[stato] == 0 if stato in v else np.ones(n, bool)
                    p = np.column_stack([v[a][buoni] for a in assi]).astype(np.float64)
                    if sferiche:
                        r, az, el = p.T
                        p = np.column_stack([r * np.cos(el) * np.cos(az), r * np.cos(el) * np.sin(az), r * np.sin(el)])
                    if giro is not None:
                        p = p @ giro.T + np.asarray(t.translation, np.float64)
                    rgb = i = None
                    if self.colore:
                        rgb = np.column_stack([v[c][buoni] for c in colori]) * (255.0 / pieno) if colori else np.full((len(p), 3), 160.0)
                    if self.intensita:
                        i = v["intensity"][buoni].astype(np.float32) if "intensity" in v else np.zeros(len(p), np.float32)
                    yield p, rgb, i
            except NuvolaNonValida:
                raise
            except Exception as e:  # E57Exception: pagina con il controllo sbagliato, file tronco
                raise NuvolaNonValida("Il file E57 è incompleto o rovinato: copiarlo o caricarlo di nuovo") from e
            finally:
                lettore.close()


def _colore_pieno(t) -> float:
    try:
        return float(t.scan_node["colorLimits"]["colorRedMaximum"].value()) or 255.0
    except Exception:  # noqa: BLE001 - i limiti sono facoltativi
        return 255.0


def _rotazione(q) -> np.ndarray:
    w, x, y, z = np.asarray(q, np.float64) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])  # fmt: skip


def apri(percorso: Path) -> _Lettore:
    formato = esamina(percorso)["formato"]
    return {"las": LettoreLas, "laz": LettoreLas, "ply": LettorePly, "e57": LettoreE57}[formato](percorso)
