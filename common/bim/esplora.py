"""BIM → Esplora: ricerche sull'indice degli elementi (indice.json.gz di ogni versione) ed esportazione.

Un filtro è {campo, op, valore}. Campi: classe, nome, tipo, codice, guid, piano, materiale, pset.<Pset>.<proprietà>,
quantita.<nome>; «*» al posto del Pset cerca la proprietà in tutti. Operatori: = != contiene > >= < <= esiste manca.
I testi si confrontano senza maiuscole; i numeri come numeri (anche con la virgola). «!=» comprende chi non ha il
valore. Nessun valore si inventa: una proprietà assente resta vuota."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable, Iterable, Iterator
from typing import Any

SEMPLICI = ("classe", "nome", "tipo", "codice", "guid", "id", "piano", "materiale")
OPERATORI = ("=", "!=", "contiene", ">", ">=", "<", "<=", "esiste", "manca")
COLONNE = ("classe", "nome", "tipo", "codice", "piano", "materiale")
MAX_RIGHE = 200_000
MAX_GRUPPI = 5_000
_NUMERO = re.compile(r"^\s*[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?\s*$")
_NON_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")


class RicercaNonValida(ValueError):
    pass


def controlla_campo(campo: str) -> str:
    campo = (campo or "").strip()
    if campo in SEMPLICI:
        return campo
    if campo.startswith("quantita.") and campo[9:]:
        return campo
    if campo.startswith("pset.") and "." in campo[5:] and campo[5:].split(".", 1)[1]:
        return campo
    raise RicercaNonValida(f"Campo sconosciuto: {campo!r}")


def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str) and _NUMERO.match(v):
        return float(v.replace(",", "."))
    return None


def _testo(v: Any) -> str:
    if v is True:
        return "vero"
    if v is False:
        return "falso"
    if isinstance(v, dict | list):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


_BOOLEANI = {"true": "vero", ".t.": "vero", "si": "vero", "sì": "vero", "false": "falso", ".f.": "falso", "no": "falso"}


def _normale(v: Any) -> str:
    return _testo(v).strip().casefold()


def _piani(testata: dict) -> dict[Any, str]:
    """Il piano dell'elemento può essere scritto con l'id, il GUID o il nome: si mostra sempre il nome."""
    nomi: dict[Any, str] = {}
    for p in testata.get("piani") or []:
        nome = p.get("nome") or p.get("guid") or str(p.get("id"))
        for k in ("id", "guid"):
            if p.get(k) is not None:
                nomi[p[k]] = nome
    return nomi


def _presenti(valori: Iterable[Any]) -> list[Any]:
    return [v for v in valori if v is not None and v != "" and v != []]


def _quantita(e: dict, nome: str) -> list[Any]:
    q = e.get("quantita") or {}
    if nome in q and not isinstance(q[nome], dict):
        return [q[nome]]
    trovati = []
    for gruppo, dentro in q.items():  # {Qto: {nome: valore}}
        if isinstance(dentro, dict):
            if nome in dentro:
                trovati.append(dentro[nome])
            elif nome.startswith(f"{gruppo}.") and nome[len(gruppo) + 1 :] in dentro:
                trovati.append(dentro[nome[len(gruppo) + 1 :]])
    return trovati


def valori(e: dict, campo: str, piani: dict[Any, str]) -> list[Any]:
    """I valori del campo nell'elemento (più d'uno per i materiali); vuoto se manca."""
    if campo == "piano":
        p = e.get("piano")
        if isinstance(p, dict):
            p = p.get("nome") or p.get("guid")
        return _presenti([piani.get(p, p) if not isinstance(p, list) else None])
    if campo == "materiale":
        m = e.get("materiali") or []
        return _presenti([x.get("nome") if isinstance(x, dict) else x for x in (m if isinstance(m, list) else [m])])
    if campo.startswith("pset."):
        resto = campo[5:]
        trovati = []
        for nome, prop in (e.get("pset") or {}).items():
            if not isinstance(prop, dict):
                continue
            for prefisso in (f"{nome}.", "*."):
                if resto.startswith(prefisso) and resto[len(prefisso) :] in prop:
                    trovati.append(prop[resto[len(prefisso) :]])
                    break
        return _presenti(x for v in trovati for x in (v if isinstance(v, list) else [v]))
    if campo.startswith("quantita."):
        return _presenti(_quantita(e, campo[9:]))
    return _presenti([e.get(campo)])


def _condizione(campo: str, op: str, valore: Any) -> Callable[[dict, dict], bool]:
    campo = controlla_campo(campo)
    if op not in OPERATORI:
        raise RicercaNonValida(f"Operatore sconosciuto: {op!r}")
    if op == "esiste":
        return lambda e, p: bool(valori(e, campo, p))
    if op == "manca":
        return lambda e, p: not valori(e, campo, p)
    if valore is None or valore == "" or isinstance(valore, dict | list):
        raise RicercaNonValida(f"Manca il valore da confrontare con {campo}")
    numero = _numero(valore)
    if op in (">", ">=", "<", "<="):
        if numero is None:
            raise RicercaNonValida(f"{campo} {op}: serve un numero")
        prova = {">": lambda n: n > numero, ">=": lambda n: n >= numero, "<": lambda n: n < numero, "<=": lambda n: n <= numero}[op]
        return lambda e, p: any((n := _numero(v)) is not None and prova(n) for v in valori(e, campo, p))
    cercato = _normale(valore)
    if op == "contiene":
        return lambda e, p: any(cercato in _normale(v) for v in valori(e, campo, p))
    logico = _BOOLEANI.get(cercato, cercato)

    def uguale(v: Any) -> bool:
        if isinstance(v, bool):
            return _testo(v) == logico
        if numero is not None and (n := _numero(v)) is not None:
            return abs(n - numero) <= 1e-9 * max(1.0, abs(numero))
        return _normale(v) == cercato

    if op == "=":
        return lambda e, p: any(uguale(v) for v in valori(e, campo, p))
    return lambda e, p: not any(uguale(v) for v in valori(e, campo, p))


def filtro(filtri: list[dict], modo: str = "tutti") -> Callable[[dict, dict], bool]:
    prove = [_condizione(f.get("campo", ""), f.get("op", "="), f.get("valore")) for f in filtri]
    if not prove:
        return lambda e, p: True
    if modo == "uno":
        return lambda e, p: any(c(e, p) for c in prove)
    return lambda e, p: all(c(e, p) for c in prove)


def _colonne(filtri: list[dict], colonne: list[str] | None) -> list[str]:
    scelte = [controlla_campo(c) for c in colonne] if colonne else list(COLONNE)
    if not colonne:
        scelte += [f["campo"] for f in filtri if f["campo"] not in scelte and f["campo"] not in ("guid", "id")]
    return list(dict.fromkeys(scelte))


def _cella(v: list[Any]) -> Any:
    if not v:
        return None
    if len(v) == 1:
        return v[0] if isinstance(v[0], str | int | float | bool) else _testo(v[0])
    return ", ".join(_testo(x) for x in v)


def trova(sorgenti: Iterable[tuple[str, Iterable[tuple[dict, dict]]]], filtri: list[dict], modo: str) -> Iterator[tuple[str, dict, dict]]:
    """(versione, elemento, piani) degli elementi che rispondono. [sorgenti]: (id versione, elementi dell'indice)."""
    prova = filtro(filtri, modo)
    for versione, elementi in sorgenti:
        piani, di = {}, None
        for testata, e in elementi:
            if di is not testata or not piani:
                piani, di = _piani(testata), testata
            if prova(e, piani):
                yield versione, e, piani


def _riga(versione: str, e: dict, piani: dict, colonne: list[str]) -> dict[str, Any]:
    return {"versione": versione, "id": e.get("id"), "guid": e.get("guid"), **{c: _cella(valori(e, c, piani)) for c in colonne if c not in ("id", "guid")}}


def _numeriche(e: dict) -> Iterator[tuple[str, float]]:
    for k, v in (e.get("quantita") or {}).items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if (n := _numero(v2)) is not None:
                    yield k2, n
        elif (n := _numero(v)) is not None:
            yield k, n


def cerca(sorgenti, filtri: list[dict], modo: str = "tutti", raggruppa: str | None = None, pagina: int = 1,
          per_pagina: int = 100, colonne: list[str] | None = None, con_guid: bool = False,
          massimo_guid: int = MAX_RIGHE) -> dict[str, Any]:  # fmt: skip
    """La pagina chiesta, il totale, i gruppi con conteggi e somme delle quantità. Un gruppo vuoto (null) raccoglie
    chi non ha il campo; un elemento con più materiali conta in ciascuno."""
    scelte = _colonne(filtri, colonne)
    if raggruppa:
        controlla_campo(raggruppa)
    inizio, fine = (pagina - 1) * per_pagina, pagina * per_pagina
    totale, righe, guid = 0, [], []
    gruppi: dict[Any, dict] = {}
    altri = False
    for versione, e, piani in trova(sorgenti, filtri, modo):
        if inizio <= totale < fine:
            righe.append(_riga(versione, e, piani, scelte))
        totale += 1
        if con_guid and len(guid) < massimo_guid:
            guid.append({"versione": versione, "guid": e.get("guid")})
        if raggruppa:
            for v in dict.fromkeys(map(_testo, valori(e, raggruppa, piani))) or [None]:
                g = gruppi.get(v)
                if g is None:
                    if len(gruppi) >= MAX_GRUPPI:
                        altri = True
                        continue
                    g = gruppi[v] = {"valore": v, "conteggio": 0, "quantita": {}}
                g["conteggio"] += 1
                for k, n in _numeriche(e):
                    g["quantita"][k] = g["quantita"].get(k, 0.0) + n
    ordinati = sorted(gruppi.values(), key=lambda g: (-g["conteggio"], str(g["valore"] or "")))
    for g in ordinati:
        g["quantita"] = {k: round(n, 6) for k, n in g["quantita"].items()}
    esito = {"totale": totale, "pagina": pagina, "per_pagina": per_pagina, "righe": righe, "gruppi": ordinati, "colonne": scelte}
    if altri:
        esito["gruppi_troncati"] = True
    if con_guid:
        esito["elementi"] = guid
    return esito


def campi(elementi: Iterable[tuple[dict, dict]]) -> dict[str, Any]:
    """Che cosa si può cercare in una versione: classi e piani con i conteggi, materiali, proprietà e quantità."""
    classi: dict[str, int] = {}
    livelli: dict[str, int] = {}
    materiali: dict[str, int] = {}
    pset: dict[str, set[str]] = {}
    quantita: set[str] = set()
    piani, di = {}, None
    for testata, e in elementi:
        if di is not testata:
            piani, di = _piani(testata), testata
        for d, c in ((classi, "classe"), (livelli, "piano"), (materiali, "materiale")):
            for v in valori(e, c, piani):
                d[_testo(v)] = d.get(_testo(v), 0) + 1
        for nome, prop in (e.get("pset") or {}).items():
            if isinstance(prop, dict):
                pset.setdefault(nome, set()).update(prop)
        quantita.update(k for k, _ in _numeriche(e))
    return {"classi": dict(sorted(classi.items())), "piani": livelli, "materiali": dict(sorted(materiali.items())),
            "pset": {k: sorted(v) for k, v in sorted(pset.items())}, "quantita": sorted(quantita)}  # fmt: skip


# --- esportazione ----------------------------------------------------------------------------------


def _righe_esportate(sorgenti, filtri, modo, colonne) -> tuple[list[str], list[dict]]:
    scelte = _colonne(filtri, colonne)
    righe = []
    for versione, e, piani in trova(sorgenti, filtri, modo):
        if len(righe) >= MAX_RIGHE:
            raise RicercaNonValida(f"Troppi elementi da esportare (oltre {MAX_RIGHE}): restringere la ricerca")
        righe.append(_riga(versione, e, piani, scelte))
    return ["guid", *[c for c in scelte if c not in ("guid", "id")]], righe


def esporta_json(sorgenti, filtri, modo, colonne, titoli: dict[str, str]) -> bytes:
    scelte, righe = _righe_esportate(sorgenti, filtri, modo, colonne)
    return json.dumps({"versioni": titoli, "colonne": scelte, "totale": len(righe), "righe": righe}, ensure_ascii=False).encode()


def esporta_csv(sorgenti, filtri, modo, colonne, titoli: dict[str, str]) -> bytes:
    """Punto e virgola, virgola nei decimali e BOM, come lo apre Excel in italiano. Un testo che comincia come una
    formula ha un apostrofo davanti."""
    scelte, righe = _righe_esportate(sorgenti, filtri, modo, colonne)
    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";", lineterminator="\r\n")
    w.writerow(["modello", *scelte])
    for r in righe:
        w.writerow([_csv(x) for x in (titoli.get(r["versione"], r["versione"]), *[r.get(c) for c in scelte])])
    return b"\xef\xbb\xbf" + uscita.getvalue().encode()


def _csv(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return _testo(v)
    if isinstance(v, float):
        return repr(v).replace(".", ",")
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and _numero(v) is None:
        return "'" + v
    return v


def esporta_xlsx(sorgenti, filtri, modo, colonne, titoli: dict[str, str]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font

    scelte, righe = _righe_esportate(sorgenti, filtri, modo, colonne)
    libro = Workbook(write_only=True)
    foglio = libro.create_sheet("Elementi")
    foglio.freeze_panes = "A2"

    def cella(v: Any, grassetto: bool = False):
        if isinstance(v, str):
            v = _NON_XML.sub("", v)[:32767]
        elif isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
            v = str(v)
        c = WriteOnlyCell(foglio, value=v)
        if isinstance(v, str):
            c.data_type = "s"  # un testo che comincia con «=» resta testo, non diventa una formula
        if grassetto:
            c.font = Font(bold=True)
        return c

    foglio.append([cella(x, True) for x in ("modello", *scelte)])
    for r in righe:
        foglio.append([cella(x) for x in (titoli.get(r["versione"], r["versione"]), *[r.get(c) for c in scelte])])
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


ESPORTA = {"json": (esporta_json, "application/json"), "csv": (esporta_csv, "text/csv; charset=utf-8"),
           "xlsx": (esporta_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}  # fmt: skip
