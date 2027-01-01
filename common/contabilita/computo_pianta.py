"""Computo che segue la pianta (31/12/2026, progettazione/aura_computi_ifc_chat.md): quando arriva una DXF nuova si riconoscono gli stessi
locali, le stesse porte e gli stessi muri, e si vede che cosa cambia nel computo.

planimetria.py numera ciò che legge («L1», «P3») nell'ordine del disegno: quei numeri cambiano da un file all'altro. Qui ogni locale,
apertura e muro ha una **chiave stabile**: la prima volta è piano + nome (con un numero se il nome si ripete), poi la eredita chi le
corrisponde nella pianta nuova: prima per nome, poi per posizione entro `TOLLERANZA`. Se tutta la pianta è stata spostata nel disegno, lo
spostamento si ricava dai locali riconosciuti per nome. Funzioni pure."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from common.contabilita import computo_origini as O
from common.contabilita import planimetria as PL
from common.contabilita.computo_bozza import Lavorazione
from common.contabilita.prezzari_lettura import norma as _norma

LOCALE = "locali"
TOLLERANZA = {LOCALE: 1.0, PL.PORTE: 0.6, PL.FINESTRE: 0.6, PL.DEMOLIZIONI: 0.6, PL.COSTRUZIONI: 0.6}  # m, fra le due posizioni
NOMI = {LOCALE: "Locale", PL.PORTE: "Porta", PL.FINESTRE: "Finestra", PL.DEMOLIZIONI: "Muro da demolire", PL.COSTRUZIONI: "Muro da costruire"}
AREA_SIMILE = 0.5  # un locale riconosciuto dalla sola posizione ha almeno metà della superficie dell'altro
CAMBIO_MINIMO = 0.005  # m o m²: sotto è rumore del disegno
MISURE = {"area": "superficie", "perimetro": "perimetro", "altezza": "altezza", "larghezza": "larghezza", "lunghezza": "lunghezza", "spessore": "spessore"}


@lru_cache(maxsize=20_000)
def norma(t: str) -> str:
    return _norma(t)


def _cose(l: PL.Lettura) -> list[dict[str, Any]]:
    """Ciò che si è letto, uguale per tutti i tipi: id del file, nome, piano, centro e misure."""
    out = [{"tipo": LOCALE, "id": x.id, "nome": x.nome, "piano": x.piano, "centro": list(PL.baricentro(x.punti)) if x.punti else [0.0, 0.0],
            "misure": {"area": x.area, "perimetro": x.perimetro, "altezza": x.altezza}} for x in l.locali]  # fmt: skip
    out += [{"tipo": a.tipo, "id": a.id, "nome": NOMI[a.tipo], "piano": next((x.piano for x in l.locali if x.id in a.locali), ""), "centro": list(a.centro),
             "misure": {"larghezza": a.larghezza, "altezza": a.altezza}} for a in l.aperture]  # fmt: skip
    out += [{"tipo": e.tipo, "id": e.id, "nome": NOMI[e.tipo], "piano": e.piano, "centro": list(e.centro),
             "misure": {"lunghezza": e.lunghezza, "spessore": e.spessore}} for e in l.elementi]  # fmt: skip
    for x in out:
        x["centro"] = [round(v, 3) for v in x["centro"]]
        x["misure"] = {k: None if v is None else round(v, 3) for k, v in x["misure"].items()}
    return out


def _senza_nome(x: dict[str, Any]) -> bool:
    return x["tipo"] != LOCALE or x["nome"] == f"Locale {x['id'][1:]}"


def _piano(x: dict[str, Any]) -> str:
    """Vuoto se il disegno non lo dice: «Pianta 2» è un numero dato da AURA, che cambia da un file all'altro."""
    p = norma(x["piano"])
    return "" if re.fullmatch(r"(?:pianta \d+)?", p) else p


def _stesso_piano(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return _piano(a) == _piano(b) or not _piano(a) or not _piano(b)


def _stesso_nome(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return norma(a["nome"]) == norma(b["nome"]) and _stesso_piano(a, b)


def _distanza(a: dict[str, Any], b: dict[str, Any], sposta: tuple[float, float]) -> float:
    return math.dist((a["centro"][0] + sposta[0], a["centro"][1] + sposta[1]), b["centro"])


def _spostamento(vecchi: list[dict[str, Any]], nuovi: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    """Di quanto si è spostata ogni pianta (piano) nel disegno: la mediana dei locali con lo stesso nome, unico nei due file."""

    def unici(elenco):
        conta: dict[tuple, list] = {}
        for x in elenco:
            if x["tipo"] == LOCALE and not _senza_nome(x):
                conta.setdefault((_piano(x), norma(x["nome"])), []).append(x)
        return {k: v[0] for k, v in conta.items() if len(v) == 1}

    a, b = unici(vecchi), unici(nuovi)
    delta: dict[str, list[tuple[float, float]]] = {}
    for k in a.keys() & b.keys():
        delta.setdefault(k[0], []).append((b[k]["centro"][0] - a[k]["centro"][0], b[k]["centro"][1] - a[k]["centro"][1]))

    def mediana(v: list[float]) -> float:
        v = sorted(v)
        return (v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2

    # con due soli locali che non si muovono insieme non si sa chi dei due è cambiato: meglio non spostare
    out = {}
    for piano, v in delta.items():
        m = mediana([x for x, _ in v]), mediana([y for _, y in v])
        if sum(math.dist(m, x) <= 0.5 for x in v) * 2 > len(v):
            out[piano] = m
    return out


@dataclass
class Riconosciute:
    chiavi: dict[str, str]  # id nel file -> chiave stabile
    elementi: list[dict[str, Any]]  # con la chiave: si salvano con la pianta
    nuovi: list[dict[str, Any]] = field(default_factory=list)
    tolti: list[dict[str, Any]] = field(default_factory=list)
    cambiati: list[dict[str, Any]] = field(default_factory=list)

    def json(self) -> dict[str, Any]:
        def breve(x):
            return {"tipo": NOMI[x["tipo"]], "nome": x["nome"], "piano": x["piano"], "misure": x["misure"]}

        return {"nuovi": [breve(x) for x in self.nuovi], "tolti": [breve(x) for x in self.tolti], "cambiati": self.cambiati}


def riconosci(l: PL.Lettura, precedenti: list[dict[str, Any]] | None = None) -> Riconosciute:
    """Le chiavi di ciò che si è letto. `precedenti`: gli `elementi` salvati con la versione prima della stessa pianta."""
    nuovi = _cose(l)
    vecchi = [x for x in precedenti or [] if isinstance(x, dict) and x.get("chiave")]
    originali = {x["chiave"]: x for x in vecchi}
    if len({x["piano"] for x in vecchi}) <= 1 and len({x["piano"] for x in nuovi}) <= 1:  # una pianta sola: il titolo può cambiare o mancare
        unico = nuovi[0]["piano"] if nuovi else ""
        vecchi = [x | {"piano": unico} for x in vecchi]
    sposta = _spostamento(vecchi, nuovi)
    libere, abbinate = {x["chiave"]: x for x in vecchi}, {}

    def abbina(vale: Callable[[dict, dict], bool]) -> None:
        coppie = sorted(((_distanza(v, n, sposta.get(_piano(v), (0.0, 0.0))), v["chiave"], i) for v in libere.values() for i, n in enumerate(nuovi)
                         if i not in abbinate and v["tipo"] == n["tipo"] and vale(v, n)), key=lambda t: t)  # fmt: skip
        for _, chiave, i in coppie:
            if chiave in libere and i not in abbinate:
                abbinate[i] = libere.pop(chiave)

    def vicini(v: dict, n: dict) -> bool:
        if _distanza(v, n, sposta.get(_piano(v), (0.0, 0.0))) > TOLLERANZA[n["tipo"]]:
            return False
        a, b = v["misure"].get("area"), n["misure"].get("area")
        return _stesso_piano(v, n) and (not a or not b or min(a, b) / max(a, b) >= AREA_SIMILE)

    abbina(lambda v, n: not _senza_nome(n) and _stesso_nome(v, n) and vicini(v, n))  # stesso nome e stesso posto
    abbina(lambda v, n: not _senza_nome(n) and _stesso_nome(v, n))  # stesso nome, spostato
    abbina(vicini)  # stesso posto, nome nuovo o senza nome

    usate = {x["chiave"] for x in vecchi}
    r = Riconosciute({}, [])
    for i, n in enumerate(nuovi):
        v = abbinate.get(i)
        if v is None:
            base = "|".join((norma(n["piano"]), "senza nome" if n["tipo"] == LOCALE and _senza_nome(n) else norma(n["nome"])))
            base = base[:150] if n["tipo"] == LOCALE else f"{n['tipo']}|{base[:130]}"
            k = 1
            while (chiave := base if k == 1 else f"{base}#{k}") in usate:
                k += 1
            usate.add(chiave)
            r.nuovi.append(n)
        else:
            chiave = v["chiave"]
            cambi = [{"che": MISURE[k], "prima": v["misure"].get(k), "dopo": x} for k, x in n["misure"].items()
                     if (x is None) != (v["misure"].get(k) is None) or x is not None and abs(x - v["misure"][k]) > CAMBIO_MINIMO]  # fmt: skip
            nome = v["nome"] if n["tipo"] == LOCALE and not (_senza_nome(n) and _senza_nome(v)) and norma(v["nome"]) != norma(n["nome"]) else None
            if cambi or nome:
                r.cambiati.append({"tipo": NOMI[n["tipo"]], "nome": n["nome"], "nome_prima": nome, "piano": n["piano"], "misure": cambi})
        r.chiavi[n["id"]] = chiave
        r.elementi.append(n | {"chiave": chiave})
    r.tolti = [originali[k] for k in libere]
    return r


def per_chiave(correzioni: dict[str, dict[str, Any]], chiavi: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Le correzioni dell'utente (nome, altezza, bagno, escluso) dagli id del file alle chiavi stabili, per salvarle."""
    return {chiavi[k]: v for k, v in correzioni.items() if k in chiavi and v}


def per_id(correzioni: dict[str, dict[str, Any]], chiavi: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Le correzioni salvate, sugli id del file nuovo."""
    return {i: correzioni[k] for i, k in chiavi.items() if k in correzioni}


def lavorazioni(l: PL.Lettura, chiavi: dict[str, str], lavori: list[str], par: PL.Parametri, locali: dict[str, dict[str, Any]],
                aperture: dict[str, dict[str, Any]], ricerche: dict[str, str] | None, pianta: str) -> dict[str, tuple[Lavorazione, list[O.Attesa]]]:  # fmt: skip
    """{lavoro: (lavorazione con le misure già con l'origine, righe attese)}. `locali` e `aperture`: correzioni per chiave stabile."""
    out = {}
    for lavoro in dict.fromkeys(lavori):
        for x in PL.quantita(l, [lavoro], par, per_id(locali, chiavi), per_id(aperture, chiavi), ricerche, provenienza=True):
            righe, viste = [], {}
            for m in x.misure:
                che, id_, *altro = m["da"]
                chiave = "|".join([che, chiavi.get(id_, id_), *(chiavi.get(a, a) for a in altro)]).replace("||", "|")
                viste[chiave] = n = viste.get(chiave, 0) + 1  # due pilastri uguali nello stesso locale
                chiave = chiave if n == 1 else f"{chiave}#{n}"
                righe.append(O.Attesa({k: v for k, v in m.items() if k != "da"}, {"tipo": O.DXF, "pianta": pianta, "chiave": chiave[: O.MAX_TESTO], "lavoro": lavoro}))
            x.misure = [a.riga for a in righe]
            out[lavoro] = (x, righe)
    return out


def aggiorna(dati: dict[str, Any], righe: dict[str, list[O.Attesa]], lavori: set[str], piante: set[str], gia: dict[str, set[str]]) -> O.Confronto:
    """La bozza con le righe della pianta nuova. `piante`: id di tutte le versioni della stessa pianta."""
    return O.confronta(dati, [a for x in righe.values() for a in x], lambda o: o["tipo"] == O.DXF and o.get("pianta") in piante, lavori, gia)
