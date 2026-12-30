"""Nuvole di prova: una stanza 6 x 4 x 3 m con rumore, scritta in LAS, LAZ, PLY ed E57. Nessun dato vero."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np


def stanza(n: int = 60_000, origine=(0.0, 0.0, 0.0), rumore=0.002, seme=7) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(xyz, rgb uint8, intensità uint16)"""
    c = np.random.default_rng(seme)
    lati = np.array([6.0, 4.0, 3.0])
    p = c.random((n, 3)) * lati
    faccia = c.integers(0, 6, n)
    asse = faccia // 2
    p[np.arange(n), asse] = np.where(faccia % 2, lati[asse], 0)
    p += c.normal(0, rumore, (n, 3))
    colori = np.array([[200, 40, 40], [220, 60, 60], [40, 200, 40], [60, 220, 60], [90, 90, 90], [240, 240, 240]], np.uint8)
    return p + np.array(origine), colori[faccia], (faccia * 1000 + 500).astype(np.uint16)


def _las(xyz, rgb, intensita, formato, compresso, scala, bit8):
    base = np.floor(xyz.min(axis=0))
    lungo, dove = {2: (26, 20), 3: (34, 28), 7: (36, 30)}[formato]
    r = np.zeros(len(xyz), np.dtype({"names": ["p", "i", "c"], "formats": [("<i4", 3), "<u2", ("<u2", 3)], "offsets": [0, 12, dove], "itemsize": lungo}))
    r["p"], r["i"], r["c"] = np.rint((xyz - base) / scala), intensita, rgb if bit8 else rgb.astype(np.uint16) * 257
    v14 = formato >= 6
    h = bytearray(375 if v14 else 227)
    h[0:4], h[24], h[25], h[104] = b"LASF", 1, 4 if v14 else 2, formato | (0x80 if compresso else 0)
    struct.pack_into("<H", h, 94, len(h))
    struct.pack_into("<HI", h, 105, lungo, 0 if v14 else len(xyz))
    if v14:
        struct.pack_into("<Q", h, 247, len(xyz))
    for k in range(3):
        struct.pack_into("<d", h, 131 + 8 * k, scala)
        struct.pack_into("<d", h, 155 + 8 * k, base[k])
        struct.pack_into("<2d", h, 179 + 16 * k, xyz[:, k].max(), xyz[:, k].min())
    return h, r


def scrivi_las(f: Path, xyz, rgb, intensita, *, formato=2, compresso=False, scala=0.0001, bit8=False) -> Path:
    h, r = _las(xyz, rgb, intensita, formato, compresso, scala, bit8)
    vlr = b""
    if compresso:
        import lazrs

        laz = lazrs.LazVlr.new_for_compression(formato, 0)
        corpo = bytes(laz.record_data())
        vlr = struct.pack("<H16sHH32s", 0, b"laszip encoded", 22204, len(corpo), b"") + corpo
    struct.pack_into("<II", h, 96, len(h) + len(vlr), int(compresso))
    with open(f, "w+b") as u:
        u.write(bytes(h) + vlr)
        if compresso:
            c = lazrs.LasZipCompressor(u, laz)
            c.compress_many(np.frombuffer(r.tobytes(), np.uint8))
            c.done()
        else:
            r.tofile(u)
    return f


def scrivi_ply(f: Path, xyz, rgb, intensita, *, codifica="binary_little_endian", tipo="double") -> Path:
    o = ">" if codifica.endswith("big_endian") else "<"
    t = np.dtype([(a, o + ("f8" if tipo == "double" else "f4")) for a in "xyz"] + [(c, "u1") for c in ("red", "green", "blue")] + [("intensity", o + "f4")])
    r = np.empty(len(xyz), t)
    for k in range(3):
        r["xyz"[k]], r[("red", "green", "blue")[k]] = xyz[:, k], rgb[:, k]
    r["intensity"] = intensita
    testa = ["ply", f"format {codifica} 1.0", "comment prova", f"element vertex {len(xyz)}", *(f"property {tipo} {a}" for a in "xyz"),
             *(f"property uchar {c}" for c in ("red", "green", "blue")), "property float intensity", "end_header", ""]  # fmt: skip
    with open(f, "wb") as u:
        u.write("\n".join(testa).encode())
        if codifica == "ascii":
            np.savetxt(u, np.column_stack([xyz, rgb, intensita]), fmt=["%.5f"] * 3 + ["%d"] * 4)
        else:
            u.write(r.tobytes())
    return f


def scrivi_e57(f: Path, scansioni) -> Path:
    """[scansioni]: (xyz locali, rgb, intensità, quaternione w x y z, traslazione, non validi)"""
    import pye57

    e = pye57.E57(str(f), mode="w")
    for xyz, rgb, intensita, giro, sposta, brutti in scansioni:
        dati = {"cartesianX": xyz[:, 0].copy(), "cartesianY": xyz[:, 1].copy(), "cartesianZ": xyz[:, 2].copy(), "intensity": intensita.astype(np.float32),
                "cartesianInvalidState": brutti.astype(np.int8)}  # fmt: skip
        if rgb is not None:
            dati |= {"colorRed": rgb[:, 0].copy(), "colorGreen": rgb[:, 1].copy(), "colorBlue": rgb[:, 2].copy()}
        e.write_scan_raw(dati, rotation=np.array(giro, float), translation=np.array(sposta, float))
    e.close()
    return f


def leggi_preparata(cartella: Path) -> tuple[dict, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Decodifica indipendente di punti.bin: (indice, xyz del file, rgb, intensità, livello di ogni punto)."""
    import json

    i = json.loads((cartella / "indice.json").read_text())
    b = (cartella / "punti.bin").read_bytes()
    xyz, rgb, inte, liv = [], [], [], []
    for d, x, y, z, da, n in i["nodi"]:
        p = np.frombuffer(b, "<u2", 4 * n, da).reshape(n, 4).astype(np.int64)
        c = np.frombuffer(b, "u1", 4 * n, da + 8 * n).reshape(n, 4)
        lato = i["lato"] / 2**d
        q = np.column_stack([p[:, k] * 4 + ((c[:, 3] >> (2 * k)) & 3) for k in range(3)])
        xyz.append(q / 2**18 * lato + np.array([x, y, z]) * lato + np.array(i["origine"]))
        rgb.append(c[:, :3])
        inte.append(p[:, 3])
        liv.append(np.full(n, d))
    return i, np.concatenate(xyz), np.concatenate(rgb), np.concatenate(inte), np.concatenate(liv)
