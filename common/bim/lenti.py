"""BIM → Lenti: controllo di una lente salvata (progettazione/aura_bim_2.md).

`dati` = {formato: 1, regole: [{nome, filtri, modo, colore, opacita, spenta?}], altri: {colore, opacita}}. Vince la prima
regola che vale; `altri` è l'aspetto di chi non risponde a nessuna (colore null = il suo, opacità 0 = non si vede).
I filtri sono quelli di Esplora (common/bim/esplora.py), più i campi che esistono solo con i modelli aperti nel
visualizzatore (CAMPI). I colori li calcola il browser: bim/src/web/dati/{filtri,lenti}.ts, con gli stessi controlli."""

from __future__ import annotations

import re
from typing import Any

from common.bim import esplora as E

FORMATO = 1
MAX_REGOLE = 60
MAX_FILTRI = 30
# valori presi dal modello aperto e dalle verifiche salvate, non dall'indice degli elementi
CAMPI = ("disciplina", "modello", "verifica.ids", "verifica.interferenze")
_COLORE = re.compile(r"#[0-9a-fA-F]{6}")


class LenteNonValida(ValueError):
    pass


def _colore(v: Any, dove: str) -> str:
    if not isinstance(v, str) or not _COLORE.fullmatch(v):
        raise LenteNonValida(f"{dove}: il colore deve essere come #1f4e79")
    return v.lower()


def _opacita(v: Any, dove: str) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 1:
        raise LenteNonValida(f"{dove}: l'opacità va da 0 a 1")
    return v


def _filtro(f: Any, dove: str) -> dict[str, Any]:
    if not isinstance(f, dict) or not isinstance(f.get("campo"), str):
        raise LenteNonValida(f"{dove}: i filtri non si leggono")
    campo, op, valore = f["campo"].strip(), f.get("op") or "=", f.get("valore")
    if len(campo) > 500 or (isinstance(valore, str) and len(valore) > 1000):
        raise LenteNonValida(f"{dove}: filtro troppo lungo")
    try:  # i campi delle lenti hanno gli stessi confronti: si controllano come «nome»
        E.filtro([{"campo": "nome" if campo in CAMPI else campo, "op": op, "valore": valore}])
    except (E.RicercaNonValida, TypeError) as e:
        raise LenteNonValida(f"{dove}: {str(e).replace('nome', campo) if campo in CAMPI else e}") from e
    return {"campo": campo, "op": op} if op in ("esiste", "manca") else {"campo": campo, "op": op, "valore": valore}


def controlla(dati: Any) -> dict[str, Any]:
    """La lente in ordine, senza campi in più; LenteNonValida se non si può usare."""
    if not isinstance(dati, dict) or dati.get("formato") != FORMATO or not isinstance(dati.get("regole"), list):
        raise LenteNonValida("Non è una lente di AURA, o è di una versione più nuova")
    if not 1 <= len(dati["regole"]) <= MAX_REGOLE:
        raise LenteNonValida(f"Una lente ha da 1 a {MAX_REGOLE} regole")
    regole = []
    for n, r in enumerate(dati["regole"], 1):
        if not isinstance(r, dict) or not isinstance(r.get("filtri"), list) or len(r["filtri"]) > MAX_FILTRI:
            raise LenteNonValida(f"Regola {n}: i filtri non si leggono")
        nome = str(r.get("nome") or "").strip()[:200] or f"Regola {n}"
        if r.get("modo", "tutti") not in ("tutti", "uno"):
            raise LenteNonValida(f"{nome}: i filtri valgono «tutti» o «uno»")
        regole.append({"nome": nome, "filtri": [_filtro(f, nome) for f in r["filtri"]], "modo": r.get("modo", "tutti"),
                       "colore": _colore(r.get("colore"), nome), "opacita": _opacita(r.get("opacita", 1), nome),
                       **({"spenta": True} if r.get("spenta") is True else {})})  # fmt: skip
    altri = dati.get("altri") or {}
    if not isinstance(altri, dict):
        raise LenteNonValida("Altri elementi: non si leggono")
    colore = altri.get("colore")
    return {"formato": FORMATO, "regole": regole,
            "altri": {"colore": None if colore is None else _colore(colore, "Altri elementi"),
                      "opacita": _opacita(altri.get("opacita", 1), "Altri elementi")}}  # fmt: skip


def nel_viewpoint(x: Any) -> dict[str, Any] | None:
    """La lente di una vista BCF: titolo, nomi delle voci di `coloring` nello stesso ordine e aspetto degli altri. Serve a
    mostrare la legenda: ciò che non si legge si lascia cadere, perché i colori stanno comunque nel `coloring`."""
    if not isinstance(x, dict) or not str(x.get("titolo") or "").strip():
        return None
    voci = [{"nome": str(v.get("nome") or "")[:200], "colore": v["colore"].lower()} for v in x.get("voci") or []
            if isinstance(v, dict) and isinstance(v.get("colore"), str) and _COLORE.fullmatch(v["colore"])]  # fmt: skip
    try:
        a = x.get("altri")
        altri = None if a is None else {"colore": None if a.get("colore") is None else _colore(a["colore"], ""), "opacita": _opacita(a.get("opacita", 1), "")}
    except (LenteNonValida, AttributeError):
        altri = None
    id_ = x.get("id")
    return {"id": id_[:300] if isinstance(id_, str) else None, "titolo": str(x["titolo"]).strip()[:255], "voci": voci[: MAX_REGOLE + 1], "altri": altri}
