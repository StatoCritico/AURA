"""Vista tabellare generica delle tabelle del Patrimonio: descrizione delle colonne (per la
griglia e la scheda singola), conversione dei valori scritti dall'utente o letti da un foglio
di calcolo, filtri, ricerca e ordinamento.

Le colonne si ricavano dai modelli ORM (modelli.py, `info` di ogni colonna): una colonna nuova
nel modello compare da sola nella griglia, nell'esportazione e nell'importazione.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Double, Float, Integer, Numeric, String, Text, and_, or_
from sqlalchemy.sql import Select

from common.patrimonio.modelli import MODELLI, TIPOLOGIE_ETICHETTE

# colonne di sistema in fondo alla griglia, in quest'ordine
_IN_FONDO = ("note", "nocobase_id", "extra", "created_at", "updated_at")
# filtri della query string: f.<campo>=valore (più valori separati da "|"); questo valore = nullo
VUOTO = "_vuoto"


class ValoreNonValido(ValueError):
    """Valore che non si può convertire nel tipo della colonna (messaggio per l'utente)."""


def modello(tabella: str):
    try:
        return MODELLI[tabella]
    except KeyError:
        raise KeyError(tabella) from None


def _tipo(col) -> str:
    info = col.info or {}
    if info.get("tipo") in ("scelta", "rif"):
        return info["tipo"]
    t = col.type
    if isinstance(t, Boolean):
        return "booleano"
    if isinstance(t, Integer):
        return "intero"
    if isinstance(t, Double | Float | Numeric):
        return "numero"
    if isinstance(t, DateTime):
        return "dataora"
    if isinstance(t, Date):
        return "data"
    if info.get("tipo") == "testo_lungo" or isinstance(t, Text):
        return "testo_lungo"
    if isinstance(t, String):
        return "testo"
    return "json"


def colonne_tabella(tabella: str) -> list:
    """Colonne SQL visibili, nell'ordine della griglia: id, colonne proprie, colonne di sistema."""
    cols = [c for c in modello(tabella).__table__.columns if not (c.info or {}).get("nascosta")]
    primo = [c for c in cols if c.name == "id"]
    fondo = sorted((c for c in cols if c.name in _IN_FONDO), key=lambda c: _IN_FONDO.index(c.name))
    proprie = [c for c in cols if c.name != "id" and c.name not in _IN_FONDO]
    return primo + proprie + fondo


def descrivi(tabella: str) -> list[dict[str, Any]]:
    """Descrizione delle colonne per il frontend."""
    uscita = []
    for c in colonne_tabella(tabella):
        info = c.info or {}
        tipo = _tipo(c)
        d: dict[str, Any] = {
            "campo": c.name,
            "etichetta": info.get("etichetta", c.name),
            "tipo": tipo,
            "sola_lettura": bool(info.get("sola_lettura")) or tipo == "json",
            "obbligatoria": not c.nullable and c.default is None and c.server_default is None and c.name != "id",
        }
        if tipo == "scelta":
            d["opzioni"] = list(info.get("opzioni", []))
        if tipo == "rif":
            d["rif"] = info["rif"]
        uscita.append(d)
    return uscita


def campi_modificabili(tabella: str) -> set[str]:
    return {d["campo"] for d in descrivi(tabella) if not d["sola_lettura"]}


# --------------------------------------------------------------------------- conversioni

_VERI = {"1", "si", "sì", "s", "x", "true", "vero", "yes", "y", "t"}
_FALSI = {"0", "no", "n", "false", "falso", "f", ""}


def numero_italiano(testo: str) -> float:
    """"1.234,5" → 1234.5; "6,5" → 6.5; "1234.5" → 1234.5; "€ 1.250" → 1250."""
    t = re.sub(r"[^\d.,\-]", "", testo.strip())
    if not t or not re.search(r"\d", t):
        raise ValoreNonValido(f"«{testo}» non è un numero")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        raise ValoreNonValido(f"«{testo}» non è un numero") from None


def _data(testo: str) -> date:
    t = testo.strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t[:10] if formato == "%Y-%m-%d" else t, formato).date()
        except ValueError:
            continue
    raise ValoreNonValido(f"«{testo}» non è una data (gg/mm/aaaa)")


def converti(tabella: str, campo: str, valore: Any) -> Any:
    """Valore per la colonna: dal JSON della griglia, da una cella di foglio di calcolo o da un
    CSV. Stringa vuota = nullo. ValoreNonValido con un messaggio per l'utente."""
    col = modello(tabella).__table__.columns.get(campo)
    if col is None:
        raise ValoreNonValido(f"Colonna sconosciuta: {campo}")
    if isinstance(valore, str):
        valore = valore.strip()
        if valore == "":
            valore = None
    if valore is None:
        return None
    tipo = _tipo(col)
    etichetta = (col.info or {}).get("etichetta", campo)
    try:
        if tipo == "booleano":
            if isinstance(valore, bool):
                return valore
            if isinstance(valore, int | float):
                return bool(valore)
            t = str(valore).strip().lower()
            if t in _VERI:
                return True
            if t in _FALSI:
                return False
            raise ValoreNonValido(f"«{valore}» non è sì/no")
        if tipo in ("intero", "rif"):
            if isinstance(valore, bool):
                raise ValoreNonValido(f"«{valore}» non è un numero intero")
            if isinstance(valore, int):
                return valore
            n = valore if isinstance(valore, float) else numero_italiano(str(valore))
            if not float(n).is_integer():
                raise ValoreNonValido(f"«{valore}» non è un numero intero")
            return int(n)
        if tipo == "numero":
            if isinstance(valore, bool):
                raise ValoreNonValido(f"«{valore}» non è un numero")
            return float(valore) if isinstance(valore, int | float) else numero_italiano(str(valore))
        if tipo == "data":
            if isinstance(valore, datetime):
                return valore.date()
            if isinstance(valore, date):
                return valore
            return _data(str(valore))
        if tipo == "dataora":
            if isinstance(valore, datetime):
                return valore
            return datetime.fromisoformat(str(valore))
        if tipo == "scelta":
            opzioni = (col.info or {}).get("opzioni", [])
            t = str(valore).strip()
            for o in opzioni:  # anche maiuscole/minuscole ed etichette ("Immobile da reddito")
                if t.lower() in (o.lower(), TIPOLOGIE_ETICHETTE.get(o, o).lower()):
                    return o
            raise ValoreNonValido(f"«{valore}» non è tra i valori ammessi ({', '.join(opzioni)})")
        if tipo == "json":
            return valore
        testo = str(valore)
        if isinstance(valore, float) and valore.is_integer():
            testo = str(int(valore))  # foglio 12 letto da Excel come 12.0
        lunghezza = getattr(col.type, "length", None)
        if lunghezza and len(testo) > lunghezza:
            raise ValoreNonValido(f"testo più lungo di {lunghezza} caratteri")
        return testo
    except ValoreNonValido as e:
        raise ValoreNonValido(f"{etichetta}: {e}") from None


def serializza(valore: Any) -> Any:
    if isinstance(valore, datetime):
        return valore.isoformat(timespec="seconds")
    if isinstance(valore, date):
        return valore.isoformat()
    return valore


def riga(oggetto) -> dict[str, Any]:
    """Tutte le colonne visibili di un oggetto, pronte per il JSON."""
    tabella = next(k for k, m in MODELLI.items() if isinstance(oggetto, m))
    return {c.name: serializza(getattr(oggetto, c.name)) for c in colonne_tabella(tabella)}


def etichetta(tabella: str, o) -> str:
    """Nome breve di un oggetto, per i selettori, i riferimenti e "Vai a scheda…"."""
    if o is None:
        return ""
    if tabella in ("ambiti", "comuni"):
        return o.nome
    if tabella in ("sedi", "padiglioni"):
        return f"{o.codice} – {o.denominazione}" if o.codice else o.denominazione
    if tabella == "catasto":
        sub = f" sub {o.subalterno}" if o.subalterno else ""
        return f"{o.catasto} {o.codice_comune} fg {o.foglio} part {o.particella}{sub}".replace("  ", " ")
    if tabella == "visure":
        return f"{o.tipo} {o.catasto or ''} {o.comune or ''} fg {o.foglio} part {o.particella}".replace("  ", " ")
    return str(o.id)


# campo usato per ordinare i selettori e le liste
ORDINE_PREDEFINITO = {
    "ambiti": "nome", "comuni": "nome", "sedi": "denominazione", "padiglioni": "denominazione",
    "catasto": "foglio", "visure": "id",
}  # fmt: skip


# --------------------------------------------------------------------------- filtri

def applica_filtri(query: Select, tabella: str, filtri: dict[str, str], q: str | None = None) -> Select:
    """Filtri per uguaglianza (più valori separati da "|", `_vuoto` = nullo) e ricerca a parole
    sulle colonne di testo (tutte le parole, in qualunque colonna)."""
    m = modello(tabella)
    colonne = m.__table__.columns
    for campo, valore in filtri.items():
        col = colonne.get(campo)
        if col is None or (col.info or {}).get("nascosta"):
            raise ValoreNonValido(f"Filtro su una colonna sconosciuta: {campo}")
        condizioni = []
        for pezzo in str(valore).split("|"):
            if pezzo == VUOTO:
                condizioni.append(col.is_(None))
            else:
                condizioni.append(col == converti(tabella, campo, pezzo))
        query = query.where(or_(*condizioni))
    if q:
        testuali = [c for c in colonne_tabella(tabella) if _tipo(c) in ("testo", "testo_lungo", "scelta")]
        for parola in q.split():
            query = query.where(or_(*[c.ilike(f"%{parola}%") for c in testuali]))
    return query


def ordina(query: Select, tabella: str, campo: str | None, verso: str | None) -> Select:
    m = modello(tabella)
    col = m.__table__.columns.get(campo or ORDINE_PREDEFINITO.get(tabella, "id"))
    if col is None or (col.info or {}).get("nascosta"):
        raise ValoreNonValido(f"Ordinamento su una colonna sconosciuta: {campo}")
    return query.order_by(col.desc() if (verso or "").lower() == "desc" else col.asc(), m.id)


def chiave_catasto(u) -> tuple[str, str, str, str, str, str]:
    """Chiave di un'unità catastale (oggetto o dict): catasto, comune, sezione, foglio,
    particella, subalterno, con le forme normalizzate (zeri iniziali tolti)."""
    get = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))

    def n(v) -> str:
        t = str(v or "").strip().upper()
        return (t.lstrip("0") or "0") if t.isdigit() else t

    return (
        str(get("catasto") or "F").upper()[:1],
        str(get("codice_comune") or "").upper(),
        str(get("sezione") or "").upper(),
        n(get("foglio")),
        n(get("particella")),
        n(get("subalterno")) if get("subalterno") not in (None, "") else "",
    )


__all__ = [
    "VUOTO", "ValoreNonValido", "applica_filtri", "campi_modificabili", "chiave_catasto", "colonne_tabella",
    "converti", "descrivi", "etichetta", "modello", "numero_italiano", "ordina", "riga", "serializza",
]  # fmt: skip
