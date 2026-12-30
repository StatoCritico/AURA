"""Vista tabellare generica delle tabelle del Patrimonio (dei dati e di AURA): descrizione
delle colonne (per la griglia e la scheda singola), conversione dei valori scritti dall'utente o
letti da un foglio di calcolo, filtri, ricerca e ordinamento.

Le colonne si ricavano dai modelli ORM (`info` di ogni colonna): la griglia mostra tutte le
colonne reali; quelle di sistema (uuid, valido_dal, creato_il, bitrix_id...) in fondo e in sola
lettura; le colonne facoltative (common/dati_ente/modelli.py) solo se esistono nello schema reale
(`presenti`, letto da information_schema).
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Double, Float, Integer, Numeric, String, Text, exists, false, func, or_, select
from sqlalchemy.sql import Select

from common.manutenzione.registri import REGISTRI as REGISTRI_MT
from common.dati_ente.modelli import Padiglione, Sede
from common.patrimonio import in_costruzione as IC
from common.patrimonio import suggerimenti as SUG
from common.patrimonio.modelli import MODELLI, REGISTRI, STRATEGIA, TABELLE_SOLA_LETTURA

# colonne di sistema delle tabelle di AURA, in fondo alla griglia
_IN_FONDO = ("note", "extra", "created_at", "updated_at")
# filtri della query string: f.<campo>=valore (più valori separati da "|"); questo valore = nullo
VUOTO = "_vuoto"
# filtri calcolati (non sono colonne): sedi divise in padiglioni
# piu_padiglioni (21/12/2026): sedi con almeno due padiglioni validi (Manutenzione → Padiglioni)
FILTRI_VIRTUALI = {"sedi": ("con_padiglioni", "piu_padiglioni")}


class ValoreNonValido(ValueError):
    """Valore che non si può convertire nel tipo della colonna (messaggio per l'utente)."""


def modello(tabella: str):
    try:
        return MODELLI[tabella]
    except KeyError:
        raise KeyError(tabella) from None


# Elenchi del database per le colonne `scelta` con info `elenco` (es. le U.O. degli ambiti): nome -> {id: etichetta}. Nel
# database c'è l'id, nella griglia e nei fogli l'etichetta. Li carica chi legge la tabella (routers/patrimonio.py).
ELENCHI: ContextVar[dict[str, dict[str, str]]] = ContextVar("elenchi_patrimonio", default={})


def elenchi_di(tabella: str) -> set[str]:
    return {_info(c)["elenco"] for c in modello(tabella).__table__.columns if _info(c).get("elenco")}


def _elenco(col) -> dict[str, str] | None:
    nome = _info(col).get("elenco")
    return None if nome is None else ELENCHI.get().get(nome, {})


def leggibile(tabella: str, campo: str, valore: Any) -> Any:
    """Valore pronto per il JSON e per i fogli: per le colonne con `elenco`, l'etichetta al posto dell'id."""
    e = _elenco(modello(tabella).__table__.columns[campo])
    return serializza(valore) if e is None or valore is None else e.get(str(valore), str(valore))


def _info(col) -> dict[str, Any]:
    return col.info or {}


def _tipo(col) -> str:
    info = _info(col)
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


def visibile(col, presenti: set[str] | None) -> bool:
    info = _info(col)
    if info.get("nascosta"):
        return False
    return not (info.get("facoltativa") and presenti is not None and col.name not in presenti)


def colonne_tabella(tabella: str, presenti: set[str] | None = None) -> list:
    """Colonne SQL visibili, nell'ordine della griglia: id, colonne proprie, note, colonne di sistema."""
    cols = [c for c in modello(tabella).__table__.columns if visibile(c, presenti)]
    primo = [c for c in cols if c.name == "id"]
    sistema = [c for c in cols if c.name != "id" and (_info(c).get("sistema") or c.name in _IN_FONDO)]
    note = [c for c in sistema if c.name == "note"]
    sistema = [c for c in sistema if c.name != "note"]
    proprie = [c for c in cols if c.name != "id" and c not in sistema and c not in note]
    return primo + proprie + note + sistema


def _obbligatoria(c) -> bool:
    info = _info(c)
    return (not c.nullable and c.default is None and c.server_default is None and c.name != "id"
            and not info.get("sistema") and not info.get("sola_lettura"))  # fmt: skip


def descrivi(tabella: str, presenti: set[str] | None = None) -> list[dict[str, Any]]:
    """Descrizione delle colonne per il frontend."""
    uscita = []
    for c in colonne_tabella(tabella, presenti):
        info = _info(c)
        tipo = _tipo(c)
        d: dict[str, Any] = {
            "campo": c.name,
            "etichetta": info.get("etichetta", c.name),
            "tipo": tipo,
            "sola_lettura": bool(info.get("sola_lettura") or info.get("sistema") or info.get("fisso")) or tipo == "json"
            or tabella in TABELLE_SOLA_LETTURA,
            "obbligatoria": _obbligatoria(c),
            "sistema": bool(info.get("sistema")),
        }
        if tipo == "testo" and (e := SUG.elenco_di(tabella, c.name)) in SUG.DI_PERSONE:
            d["elenco"] = e  # si sceglie da una tendina, per cognome
        if info.get("aiuto"):
            d["aiuto"] = info["aiuto"]
        if tipo == "scelta":
            e = _elenco(c)
            d["opzioni"] = list(info.get("opzioni", [])) if e is None else list(e.values())
        if tipo == "rif":
            d["rif"] = info["rif"]
        uscita.append(d)
    return uscita


def campi_modificabili(tabella: str, presenti: set[str] | None = None, *, nuova: bool = False) -> set[str]:
    """Colonne che l'utente può scrivere; in una riga nuova anche quelle fisse dalla creazione."""
    campi = {d["campo"] for d in descrivi(tabella, presenti) if not d["sola_lettura"]}
    if nuova:
        campi |= {c.name for c in colonne_tabella(tabella, presenti) if _info(c).get("fisso")}
    return campi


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
    CSV. Stringa vuota = nullo. Controlla anche i vincoli CHECK (valori ammessi,
    formato dei codici, intervalli). ValoreNonValido con un messaggio per l'utente."""
    col = modello(tabella).__table__.columns.get(campo)
    if col is None:
        raise ValoreNonValido(f"Colonna sconosciuta: {campo}")
    if isinstance(valore, str):
        valore = valore.strip()
        if valore == "":
            valore = None
    if valore is None:
        return None
    info = _info(col)
    tipo = _tipo(col)
    etichetta = info.get("etichetta", campo)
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
                n = valore
            else:
                f = valore if isinstance(valore, float) else numero_italiano(str(valore))
                if not float(f).is_integer():
                    raise ValoreNonValido(f"«{valore}» non è un numero intero")
                n = int(f)
            if info.get("minimo") is not None and n < info["minimo"] or info.get("massimo") is not None and n > info["massimo"]:
                raise ValoreNonValido(f"{n} fuori dall'intervallo {info.get('minimo')}–{info.get('massimo')}")
            return n
        if tipo == "numero":
            if isinstance(valore, bool):
                raise ValoreNonValido(f"«{valore}» non è un numero")
            n = float(valore) if isinstance(valore, int | float | Decimal) else numero_italiano(str(valore))
            if isinstance(col.type, Numeric) and not isinstance(col.type, Double | Float):
                scala = col.type.scale or 0
                try:
                    return Decimal(str(round(n, scala)))
                except InvalidOperation:
                    raise ValoreNonValido(f"«{valore}» non è un numero") from None
            return n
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
            t = str(valore).strip()
            e = _elenco(col)
            if e is not None:
                for k, nome in e.items():  # id, etichetta intera o solo il codice
                    if t == k or t.lower() in (nome.lower(), nome.split(" – ")[0].lower()):
                        return k
                raise ValoreNonValido(f"«{valore}» non è nell'elenco")
            opzioni = info.get("opzioni", [])
            for o in opzioni:  # anche maiuscole/minuscole
                if t.lower() == o.lower():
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
        if info.get("formato") and not re.fullmatch(info["formato"], testo):
            raise ValoreNonValido(f"«{testo}» non rispetta il formato ({info.get('aiuto') or info['formato']})")
        return testo
    except ValoreNonValido as e:
        raise ValoreNonValido(f"{etichetta}: {e}") from None


def serializza(valore: Any) -> Any:
    if isinstance(valore, datetime):
        return valore.isoformat(timespec="seconds")
    if isinstance(valore, date):
        return valore.isoformat()
    if isinstance(valore, Decimal):
        return float(valore)
    return valore


def nome_tabella(oggetto) -> str:
    return next(k for k, m in MODELLI.items() if isinstance(oggetto, m))


def riga(oggetto, presenti: set[str] | None = None) -> dict[str, Any]:
    """Tutte le colonne visibili di un oggetto, pronte per il JSON."""
    tabella = nome_tabella(oggetto)
    return {c.name: leggibile(tabella, c.name, getattr(oggetto, c.name)) for c in colonne_tabella(tabella, presenti)}


def etichetta(tabella: str, o) -> str:
    """Nome breve di un oggetto, per i selettori, i riferimenti e "Vai a scheda…"."""
    if o is None:
        return ""
    if tabella == "ambiti":
        return f"{o.numero} – {o.nome}"
    if tabella == "comuni":
        return f"{o.denominazione} ({o.provincia})" if o.provincia else o.denominazione
    if tabella == "sedi":
        return f"{o.codice} – {o.denominazione}{IC.SUFFISSO if IC.segnata(o) else ''}"
    if tabella == "padiglioni":
        return (f"{o.codice} – {o.nome}" if o.nome else o.codice) + (IC.SUFFISSO if IC.segnata(o) else "")
    if tabella == "catasto":
        sub = f" sub {o.subalterno}" if o.subalterno else ""
        return f"fg {o.foglio} part {o.particella}{sub}"
    if tabella == "visure":
        return f"{o.tipo} {o.catasto or ''} {o.comune or ''} fg {o.foglio} part {o.particella}".replace("  ", " ")
    if tabella == "catasto_visure":
        return f"{o.tipo_catasto or ''} {o.comune or ''} unità {o.catasto_id}".strip()
    if tabella == "pi_attivita":
        testo = o.soglia if o.soglia and o.soglia.lower() not in ("tutti", "tutte") else o.descrizione
        return f"{o.codice} – {(testo or '')[:90]}"
    if tabella == "sedi_attivita_pi":
        return f"att. {o.numero or '?'} – {o.descrizione or o.tipo_permesso or ''}".strip(" –")
    if tabella == "contratti":
        return f"{o.codice or 'senza codice'} – {o.titolo or o.oggetto_breve or ''}"[:120].strip(" –")
    if tabella == "pi_pratiche":
        return f"{o.tipo} del {o.data:%d/%m/%Y}" if o.data else o.tipo
    if tabella == "pi_fasi_2015":
        return f"{o.articolo} lett. {o.fase}"
    if tabella in REGISTRI:
        return REGISTRI[tabella].etichetta(o)
    if tabella in REGISTRI_MT:
        return REGISTRI_MT[tabella].etichetta(o) or str(o.id)
    if tabella in STRATEGIA:
        return STRATEGIA[tabella].etichetta(o)
    return str(o.id)


# campo usato per ordinare i selettori e le liste
ORDINE_PREDEFINITO = {
    "ambiti": "numero", "comuni": "denominazione", "sedi": "codice", "padiglioni": "codice",
    "catasto": "foglio", "visure": "id", "catasto_visure": "id",
    "pi_attivita": "numero", "sedi_attivita_pi": "numero", "pi_pratiche": "data", "pi_fasi_2015": "scadenza",
    **{t.nome: t.ordine for t in REGISTRI_MT.values()},
}  # fmt: skip
ORDINE_PREDEFINITO.update({nome: t.ordine for nome, t in {**REGISTRI, **STRATEGIA}.items()})


# --------------------------------------------------------------------------- filtri

def applica_filtri(query: Select, tabella: str, filtri: dict[str, str], q: str | None = None,
                   presenti: set[str] | None = None) -> Select:  # fmt: skip
    """Filtri per uguaglianza (più valori separati da "|", `_vuoto` = nullo) e ricerca a parole
    sulle colonne di testo (tutte le parole, in qualunque colonna)."""
    m = modello(tabella)
    colonne = m.__table__.columns
    for campo, valore in filtri.items():
        if campo in FILTRI_VIRTUALI.get(tabella, ()):
            if campo == "con_padiglioni":
                c = exists(select(Padiglione.id).where(Padiglione.sede_id == Sede.id, Padiglione.valido_al.is_(None)))
                query = query.where(c if converti("sedi", "dismessa", valore) else ~c)
            elif campo == "piu_padiglioni":
                n = (select(func.count(Padiglione.id)).where(Padiglione.sede_id == Sede.id, Padiglione.valido_al.is_(None))
                     .scalar_subquery())  # fmt: skip
                query = query.where(n >= 2 if converti("sedi", "dismessa", valore) else n < 2)
            continue
        col = colonne.get(campo)
        if col is not None and _info(col).get("facoltativa") and not _info(col).get("nascosta") \
                and presenti is not None and col.name not in presenti:
            # colonna facoltativa non ancora nello schema reale (es. sedi.da_reddito prima della v10):
            # nessuna riga la soddisfa, invece di un errore. Senza la 0231 e la 0232 niente è in costruzione: «no» le prende tutte
            if col.name == IC.CAMPO and converti(tabella, campo, valore) is False:
                continue
            query = query.where(false())
            continue
        if col is None or not visibile(col, presenti):
            raise ValoreNonValido(f"Filtro su una colonna sconosciuta: {campo}")
        condizioni = []
        for pezzo in str(valore).split("|"):
            if pezzo == VUOTO:
                condizioni.append(col.is_(None))
            else:
                condizioni.append(col == converti(tabella, campo, pezzo))
        query = query.where(or_(*condizioni))
    if q:
        testuali = [c for c in colonne_tabella(tabella, presenti) if _tipo(c) in ("testo", "testo_lungo", "scelta")]
        for parola in q.split():
            query = query.where(or_(*[c.ilike(f"%{parola}%") for c in testuali]))
    return query


def in_evidenza_prima(oggetti: list) -> list[dict[str, Any]]:
    """Voci dei selettori dell'archivio delle attività soggette (21/12/2026): quelle in evidenza ripetute in cima,
    segnate con ★, nell'ordine di ATTIVITA_FREQUENTI (68, 5, 49, 74, 34, 71, 72, 75, poi le altre scelte
    dall'amministratore per numero), e poi l'elenco completo nell'ordine dell'Allegato I (come le SOA frequenti)."""
    from common.prevenzione_incendi.modelli import ATTIVITA_FREQUENTI

    def posto(o) -> tuple:
        i = ATTIVITA_FREQUENTI.index(o.numero) if o.numero in ATTIVITA_FREQUENTI else len(ATTIVITA_FREQUENTI)
        return (i, o.numero, o.sottoclasse, o.id)

    cima = sorted((o for o in oggetti if o.in_evidenza), key=posto)
    return ([{"id": o.id, "etichetta": f"★ {etichetta('pi_attivita', o)}", "in_evidenza": True} for o in cima]
            + [{"id": o.id, "etichetta": etichetta("pi_attivita", o)} for o in oggetti])


def ordina(query: Select, tabella: str, campo: str | None, verso: str | None, presenti: set[str] | None = None) -> Select:
    m = modello(tabella)
    col = m.__table__.columns.get(campo or ORDINE_PREDEFINITO.get(tabella, "id"))
    if col is None or not visibile(col, presenti):
        raise ValoreNonValido(f"Ordinamento su una colonna sconosciuta: {campo}")
    if tabella == "pi_attivita" and not campo:  # nell'ordine dell'Allegato I (quelle in evidenza: in_evidenza_prima)
        return query.order_by(m.numero, m.sottoclasse, m.id)
    if tabella == "pi_pratiche" and not campo:  # le più recenti in cima
        return query.order_by(m.data.desc(), m.id.desc())
    if tabella in REGISTRI_MT and not campo and REGISTRI_MT[tabella].decrescente:
        return query.order_by(col.desc(), m.id.desc())
    return query.order_by(col.desc() if (verso or "").lower() == "desc" else col.asc(), m.id)


def norma(v: Any) -> str:
    """Forma normalizzata di foglio, particella, subalterno (zeri iniziali tolti)."""
    t = str(v or "").strip().upper()
    return (t.lstrip("0") or "0") if t.isdigit() else t


def norma_comune(nome: Any) -> str:
    """Nome del comune confrontabile: maiuscole, senza accenti, apostrofi e codici tra parentesi
    ("Forli'" = "FORLÌ" = "FORLI (D704)")."""
    import unicodedata

    t = re.sub(r"\(.*?\)", " ", str(nome or ""))
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", " ", t).strip()


def chiave_catasto(u) -> tuple[str, str, str, str, str]:
    """Chiave di un'unità catastale (oggetto o dict): comune (nome normalizzato), sezione,
    foglio, particella, subalterno. Il catasto F/T non ne fa parte: la tabella reale non lo ha."""
    get = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))
    return (
        norma_comune(get("comune")),
        str(get("sezione") or "").upper(),
        norma(get("foglio")),
        norma(get("particella")),
        norma(get("subalterno")) if get("subalterno") not in (None, "") else "",
    )


__all__ = [
    "VUOTO", "ValoreNonValido", "applica_filtri", "campi_modificabili", "chiave_catasto", "colonne_tabella",
    "converti", "descrivi", "etichetta", "modello", "norma", "norma_comune", "numero_italiano", "ordina", "riga",
    "serializza",
]  # fmt: skip
