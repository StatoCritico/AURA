"""Caricamento e aggiornamento del vocabolario CPV nella tabella `cpv_codici` (migrazione 0125).

Tre fonti, tutte con lo stesso confronto (`applica`): codici nuovi aggiunti, descrizioni cambiate
aggiornate, codici che la fonte non ha più marcati `valido = 0` (mai cancellati: possono essere già
usati da contratti e proposte), codici tornati ripristinati. Ogni esecuzione lascia una riga in
`cpv_aggiornamenti` (Archivi → Aggiornamenti → Fonti, riquadro «Vocabolario CPV»).

- **seme** incluso in AURA (`dati/cpv_2008_it.tsv.gz`, solo italiano, con accanto `dati/versione.json`:
  versione, data, sha256 e numero di codici): il worker lo carica da solo se la tabella è vuota; a mano:
  `python -m common.cpv.aggiornamento --seme`;
- **repository di AURA** (decisione del 19/12/2026): ogni CPV_AGGIORNA_GIORNI giorni (30; 0 = spento) e
  con «Controlla ora» il worker legge `versione.json` dal repository pubblico di AURA
  (CPV_REPOSITORY_URL, predefinito il ramo v1 su raw.githubusercontent.com) e, se il seme pubblicato è
  più nuovo di quello caricato (sha256 diverso e data non precedente), lo scarica, controlla sha256 e
  numero di codici e lo importa. Il vocabolario cambia di rado (l'ultima revisione è del 2008): quando
  cambia, chi mantiene AURA rigenera il seme e lo pubblica nel repository;
- **file di TED** caricato dall'amministratore. TED (https://ted.europa.eu/it/simap/cpv) pubblica il
  vocabolario principale in XML (`cpv_2008_xml`: elementi `<CPV CODE="03000000-1">` con un
  `<TEXT LANG="IT">` per lingua) e in Excel (`cpv_2008_xls`: colonna `CODE` e una colonna per lingua,
  `BG` … `SV`), anche dentro uno ZIP; si accettano XML, XLSX, XLS, CSV/TSV (colonne CODE e lingue) e ZIP
  che li contiene. TED è dietro un controllo anti-robot (AWS WAF): il file lo scarica una persona con il
  browser.

Solo per chi mantiene il repository: `python -m common.cpv.aggiornamento --sparql` legge il vocabolario
dall'Ufficio delle pubblicazioni UE (SPARQL `https://publications.europa.eu/webapi/rdf/sparql`, schema
`http://data.europa.eu/cpv/cpv`) e **rigenera il seme e `versione.json`** (non tocca il database; il
worker non usa più lo SPARQL). La fonte non ha la cifra di controllo: vale quella del seme, per un
codice nuovo si calcola (common/cpv/codici.py).
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import hashlib
import io
import json
import logging
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, insert, select, update

from common.cpv import codici as C
from common.cpv import vocabolario as V
from common.cpv.modelli import AggiornamentoCpv, CodiceCpv

log = logging.getLogger("common.cpv.aggiornamento")

URL_SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
SCHEMA = "http://data.europa.eu/cpv/cpv"
LINGUE_UE = ("bg", "cs", "da", "de", "el", "en", "es", "et", "fi", "fr", "ga", "hr", "hu", "it", "lt", "lv",
             "mt", "nl", "pl", "pt", "ro", "sk", "sl", "sv")  # fmt: skip
MINIMO_CODICI = 8000  # una fonte con meno codici è incompleta: non si ritira nulla, si segnala l'errore
GIORNI = 30
RIPROVA = timedelta(hours=12)
AGENTE = "AURA-cpv/1.0 (+https://github.com/StatoCritico/AURA; vocabolario CPV)"
MAX_FILE = 60 * 1024 * 1024
# repository pubblico di AURA: cartella del seme (versione.json + file indicato lì)
URL_REPOSITORY = "https://raw.githubusercontent.com/StatoCritico/AURA/v1/common/cpv/dati/"
MAX_SEME = 5 * 1024 * 1024


class ErroreFonte(Exception):
    pass


@dataclass
class Fonte:
    """Il vocabolario letto da una fonte: {codice8: Codice}."""

    codici: dict[str, "CodiceFonte"] = field(default_factory=dict)
    versione: str | None = None
    data: date | None = None
    completa: bool = True  # False: non si ritirano i codici mancanti
    sha256: str | None = None  # del file del seme (seme e repository)

    @property
    def lingue(self) -> list[str]:
        return sorted({lg for c in self.codici.values() for lg in c.descrizioni})


@dataclass
class CodiceFonte:
    controllo: str | None
    descrizioni: dict[str, str]
    padre: str | None = None


# --------------------------------------------------------------------------- lettura delle fonti

def _data(valore: Any) -> date | None:
    try:
        return date.fromisoformat(str(valore or ""))
    except ValueError:
        return None


def _fonte_seme(righe: list[tuple[str, str, str]], manifesto: dict[str, Any], sha: str | None) -> Fonte:
    f = Fonte(versione=str(manifesto.get("versione") or V.VERSIONE_SEME)[:40], data=_data(manifesto.get("data")),
              sha256=sha)  # fmt: skip
    for c, k, d in righe:
        f.codici[c] = CodiceFonte(k, {"it": d})
    return f


def dal_seme() -> Fonte:
    """Il seme incluso in questa versione di AURA (con versione e data di `versione.json`)."""
    sha = hashlib.sha256(V.SEME.read_bytes()).hexdigest()
    return _fonte_seme(V.leggi_seme(), V.leggi_manifesto(), sha)


def _aggiungi(f: Fonte, codice: Any, lingua: str, testo: Any) -> None:
    s = C.separa(str(codice or ""))
    t = " ".join(str(testo or "").split())
    if not s or not t:
        return
    c = f.codici.setdefault(s[0], CodiceFonte(s[1], {}))
    if s[1] is not None and c.controllo is None:
        c.controllo = s[1]
    c.descrizioni[lingua.lower()] = t[:500]


def _da_xml(dati: bytes) -> Fonte:
    from defusedxml import ElementTree as ET  # niente entità esterne né espansioni (file caricato)

    try:
        radice = ET.fromstring(dati)
    except ET.ParseError as e:
        raise ErroreFonte(f"XML non leggibile: {e}") from e
    f = Fonte()
    for el in radice.iter():
        codice = el.attrib.get("CODE") or el.attrib.get("code")
        if not codice:
            continue
        for figlio in el:
            lingua = figlio.attrib.get("LANG") or figlio.attrib.get("lang") or figlio.attrib.get(
                "{http://www.w3.org/XML/1998/namespace}lang")  # fmt: skip
            if lingua:
                _aggiungi(f, codice, lingua, figlio.text)
    return f


def _da_righe(righe: list[list[Any]]) -> Fonte:
    """Tabella con una colonna dei codici (CODE, Codice...) e una per lingua (BG ... SV, o
    Descrizione = italiano)."""
    f = Fonte()
    for i, intest in enumerate(righe[:10]):
        nomi = [str(x or "").strip().lower() for x in intest]
        if any(n in ("code", "codice", "cpv", "codice cpv") for n in nomi):
            break
    else:
        raise ErroreFonte("Colonna dei codici (CODE) non trovata nelle prime righe")
    i_cod = next(j for j, n in enumerate(nomi) if n in ("code", "codice", "cpv", "codice cpv"))
    lingue = {j: n for j, n in enumerate(nomi) if n in LINGUE_UE}
    if not lingue:
        lingue = {j: "it" for j, n in enumerate(nomi) if n.startswith("descri")}
    if not lingue:
        raise ErroreFonte("Nessuna colonna delle descrizioni (BG … SV, IT o Descrizione)")
    for r in righe[i + 1:]:
        if len(r) <= i_cod:
            continue
        for j, lg in lingue.items():
            if j < len(r):
                _aggiungi(f, r[i_cod], lg, r[j])
    return f


def _da_xlsx(dati: bytes) -> Fonte:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(dati), read_only=True, data_only=True)
    try:
        return _da_righe([list(r) for r in wb.worksheets[0].iter_rows(values_only=True)])
    finally:
        wb.close()


def _da_xls(dati: bytes) -> Fonte:
    try:
        import xlrd
    except ImportError as e:  # pragma: no cover - presente con pa-common[fogli]
        raise ErroreFonte("File .xls non leggibile qui: salvarlo in .xlsx o usare il file XML") from e
    foglio = xlrd.open_workbook(file_contents=dati).sheet_by_index(0)
    return _da_righe([foglio.row_values(i) for i in range(foglio.nrows)])


def _da_csv(dati: bytes) -> Fonte:
    testo = dati.decode("utf-8-sig", errors="replace")
    separatore = "\t" if testo.count("\t") > testo.count(";") else (";" if testo.count(";") > testo.count(",") else ",")
    return _da_righe(list(csv.reader(io.StringIO(testo), delimiter=separatore)))


def leggi_file(nome: str, dati: bytes) -> Fonte:
    """Il vocabolario da un file di TED (XML, XLSX, XLS, CSV/TSV, anche in uno ZIP)."""
    if len(dati) > MAX_FILE:
        raise ErroreFonte("File troppo grande")
    est = os.path.splitext(nome.lower())[1]
    if dati[:2] == b"PK" and est != ".xlsx":
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            interni = [n for n in z.namelist() if os.path.splitext(n.lower())[1] in (".xml", ".xlsx", ".xls", ".csv", ".tsv")]
            if not interni:
                raise ErroreFonte("Lo ZIP non contiene un file XML, XLSX, XLS o CSV")
            interni.sort(key=lambda n: (not n.lower().endswith(".xml"), n))  # l'XML ha tutte le lingue
            info = z.getinfo(interni[0])
            if info.file_size > MAX_FILE:
                raise ErroreFonte("File troppo grande dentro lo ZIP")
            return leggi_file(interni[0], z.read(info))
    if est == ".xml" or dati.lstrip()[:5] == b"<?xml":
        f = _da_xml(dati)
    elif est == ".xlsx" or dati[:2] == b"PK":
        f = _da_xlsx(dati)
    elif est == ".xls":
        f = _da_xls(dati)
    elif est in (".csv", ".tsv", ".txt"):
        f = _da_csv(dati)
    else:
        raise ErroreFonte("Formato non riconosciuto: XML, XLSX, XLS, CSV o ZIP")
    f.versione = f"file {os.path.basename(nome)[:28]}"
    return f


async def _sparql(client: httpx.AsyncClient, query: str) -> list[dict]:
    r = await client.get(URL_SPARQL, params={"query": query}, headers={"Accept": "application/sparql-results+json"})
    r.raise_for_status()
    return r.json()["results"]["bindings"]


async def da_sparql(client: httpx.AsyncClient | None = None, lingue: tuple[str, ...] = LINGUE_UE) -> Fonte:
    """Il vocabolario dall'Ufficio delle pubblicazioni UE: una richiesta per i padri e la versione,
    una per lingua (circa 9.500 righe ciascuna)."""
    proprio = client is None
    client = client or httpx.AsyncClient(timeout=180, headers={"User-Agent": AGENTE}, follow_redirects=True)
    try:
        f = Fonte()
        pre = "PREFIX skos: <http://www.w3.org/2004/02/skos/core#> "
        # i padri (skos:broader) non si chiedono: la richiesta impiega più di un minuto e l'albero
        # coincide con quello ricavato dalle cifre (codici.padre_calcolato)
        for lg in lingue:
            for b in await _sparql(client, pre + f"SELECT ?n ?l WHERE {{ ?c skos:inScheme <{SCHEMA}> ; skos:notation ?n ; "
                                                 f'skos:prefLabel ?l FILTER(lang(?l) = "{lg}") }}'):  # fmt: skip
                n = b["n"]["value"]
                if len(n) == 8 and n.isdigit():
                    f.codici.setdefault(n, CodiceFonte(None, {})).descrizioni[lg] = " ".join(b["l"]["value"].split())[:500]
        info = {b["p"]["value"].rsplit("#", 1)[-1].rsplit("/", 1)[-1]: b["o"]["value"] for b in await _sparql(
            client, f"SELECT ?p ?o WHERE {{ <{SCHEMA}> ?p ?o FILTER(isLiteral(?o) && lang(?o) = \"\") }}")}  # fmt: skip
        try:
            f.data = date.fromisoformat(info.get("issued") or info.get("modified") or "")
        except ValueError:
            f.data = None
        f.versione = f"{info.get('versionInfo') or '?'}" + (f" ({f.data.isoformat()})" if f.data else "")
        return f
    finally:
        if proprio:
            await client.aclose()


# --------------------------------------------------------------------------- repository di AURA

def url_repository() -> str:
    u = (os.environ.get("CPV_REPOSITORY_URL") or "").strip() or URL_REPOSITORY
    return u if u.endswith("/") else u + "/"


def _manifesto_valido(m: Any) -> dict[str, Any]:
    if not isinstance(m, dict):
        raise ErroreFonte("versione.json non valido")
    nome, sha = str(m.get("file") or ""), str(m.get("sha256") or "").lower()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}\.tsv\.gz", nome):
        raise ErroreFonte("versione.json: nome del file non valido")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ErroreFonte("versione.json: sha256 non valido")
    if not str(m.get("versione") or "").strip() or _data(m.get("data")) is None:
        raise ErroreFonte("versione.json: versione o data mancanti")
    try:
        n = int(m.get("codici"))
    except (TypeError, ValueError) as e:
        raise ErroreFonte("versione.json: numero di codici mancante") from e
    return {**m, "file": nome, "sha256": sha, "codici": n}


async def leggi_manifesto_remoto(client: httpx.AsyncClient) -> dict[str, Any]:
    r = await client.get(url_repository() + V.MANIFESTO.name)
    r.raise_for_status()
    try:
        return _manifesto_valido(r.json())
    except ValueError as e:
        raise ErroreFonte("versione.json del repository non leggibile") from e


def piu_nuovo(manifesto: dict[str, Any], caricato: dict[str, Any] | None) -> bool:
    """Vero se il seme pubblicato va importato: sha256 diverso da quello caricato e data non precedente."""
    if not caricato or not caricato.get("sha256"):
        return True
    if manifesto["sha256"] == caricato["sha256"]:
        return False
    d, dc = _data(manifesto.get("data")), caricato.get("data")
    return dc is None or d is None or d >= dc


async def da_repository(client: httpx.AsyncClient | None = None, caricato: dict[str, Any] | None = None) -> Fonte | None:
    """Il seme pubblicato nel repository di AURA, se più nuovo di `caricato` ({sha256, data}); None se non
    c'è niente di nuovo. Controlla sha256 e numero di codici prima di restituirlo."""
    proprio = client is None
    client = client or httpx.AsyncClient(timeout=60, headers={"User-Agent": AGENTE}, follow_redirects=True)
    try:
        m = await leggi_manifesto_remoto(client)
        if not piu_nuovo(m, caricato):
            return None
        r = await client.get(url_repository() + m["file"])
        r.raise_for_status()
        dati = r.content
        if len(dati) > MAX_SEME:
            raise ErroreFonte("Seme del repository troppo grande")
        sha = hashlib.sha256(dati).hexdigest()
        if sha != m["sha256"]:
            raise ErroreFonte("Il seme scaricato non corrisponde allo sha256 di versione.json: non importato")
        try:
            righe = V.leggi_seme(dati)
        except (OSError, EOFError, UnicodeDecodeError, StopIteration) as e:
            raise ErroreFonte("Seme del repository non leggibile") from e
        if len(righe) != m["codici"]:
            raise ErroreFonte(f"Il seme scaricato ha {len(righe)} codici, versione.json ne indica {m['codici']}")
        return _fonte_seme(righe, m, sha)
    finally:
        if proprio:
            await client.aclose()


async def caricato(sessione) -> dict[str, Any] | None:
    """Il seme caricato per ultimo (seme incluso o repository): {versione, data, sha256}."""
    r = await sessione.scalar(select(AggiornamentoCpv).where(
        AggiornamentoCpv.stato == "fatto", AggiornamentoCpv.sha256.is_not(None)).order_by(AggiornamentoCpv.id.desc()).limit(1))  # fmt: skip
    return {"versione": r.versione, "data": r.data_fonte, "sha256": r.sha256} if r else None


# --------------------------------------------------------------------------- rigenerazione del seme (manutentori)

def scrivi_seme(righe: list[tuple[str, str, str]], cartella: Path, versione: str, data: date) -> dict[str, Any]:
    """Scrive il seme (TSV compresso riproducibile, ordinato per codice) e `versione.json` in `cartella`."""
    cartella.mkdir(parents=True, exist_ok=True)
    testo = "codice\tdescrizione\n" + "".join(f"{c}-{k}\t{d}\n" for c, k, d in sorted(righe))
    dati = gzip.compress(testo.encode("utf-8"), compresslevel=9, mtime=0)
    (cartella / V.SEME.name).write_bytes(dati)
    m = {"versione": versione, "data": data.isoformat(), "file": V.SEME.name,
         "sha256": hashlib.sha256(dati).hexdigest(), "codici": len(righe),
         "fonte": "Ufficio delle pubblicazioni dell'Unione europea, schema http://data.europa.eu/cpv/cpv"}  # fmt: skip
    (cartella / V.MANIFESTO.name).write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return m


def seme_da_fonte(fonte: Fonte, seme: list[tuple[str, str, str]] | None = None) -> list[tuple[str, str, str]]:
    """Righe del seme dalla fonte SPARQL: cifra di controllo del seme attuale (calcolata per i codici
    nuovi), descrizione italiana (quella del seme se la fonte non l'ha)."""
    vecchi = {c: (k, d) for c, k, d in (seme if seme is not None else V.leggi_seme())}
    righe = []
    for c, x in fonte.codici.items():
        k = x.controllo or (vecchi[c][0] if c in vecchi else C.cifra_controllo(c))
        d = x.descrizioni.get("it") or (vecchi[c][1] if c in vecchi else None)
        if d:
            righe.append((c, k, d))
    return righe


# --------------------------------------------------------------------------- confronto e scrittura

@dataclass
class Esito:
    codici: int = 0
    aggiunti: int = 0
    modificati: int = 0  # descrizione italiana, padre o cifra di controllo (le altre lingue non contano)
    ritirati: int = 0
    ripristinati: int = 0
    controlli_diversi: list[str] = field(default_factory=list)  # cifra della fonte ≠ cifra in tabella

    def come_dict(self) -> dict[str, Any]:
        return {"codici": self.codici, "aggiunti": self.aggiunti, "modificati": self.modificati,
                "ritirati": self.ritirati, "ripristinati": self.ripristinati,
                "controlli_diversi": self.controlli_diversi[:20]}  # fmt: skip


async def applica(sessione, fonte: Fonte, adesso: datetime | None = None) -> Esito:
    """Confronta la fonte con la tabella e la aggiorna (commit a carico di chi chiama)."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    fonte.codici = {c: x for c, x in fonte.codici.items() if x.descrizioni}
    if not fonte.codici:
        raise ErroreFonte("La fonte non contiene codici")
    if fonte.completa and len(fonte.codici) < MINIMO_CODICI:
        raise ErroreFonte(f"La fonte ha solo {len(fonte.codici)} codici (attesi almeno {MINIMO_CODICI}): "
                          "file incompleto o di un altro vocabolario")  # fmt: skip
    esistenti = {r.codice: r for r in (await sessione.execute(select(CodiceCpv))).scalars().all()}
    tutti = set(esistenti) | set(fonte.codici)
    validi = set(fonte.codici) | ({c for c, r in esistenti.items() if r.valido} if not fonte.completa else set())
    # padri e foglie sul vocabolario che risulterà
    padri: dict[str, str | None] = {}
    for c in tutti:
        p = fonte.codici[c].padre if c in fonte.codici else None
        padri[c] = p if p in tutti and p != c else C.padre_calcolato(c, tutti)
    con_figli_validi = {padri[c] for c in validi if padri.get(c)}
    esito = Esito()
    nuovi = []
    modifiche: list[dict[str, Any]] = []  # aggiornamenti per chiave primaria, eseguiti a blocchi
    for c, x in fonte.codici.items():
        r = esistenti.get(c)
        foglia = c not in con_figli_validi
        if r is None:
            controllo = x.controllo or C.cifra_controllo(c)
            it = x.descrizioni.get("it") or next(iter(x.descrizioni.values()))
            nuovi.append({
                "codice": c, "controllo": controllo, "controllo_calcolato": x.controllo is None,
                "livello": C.livello(c), "padre": padri[c], "divisione": c[:2], "natura": C.natura_divisione(c),
                "proponibile": C.proponibile(c, controllo, foglia=foglia), "descrizione_it": it,
                "descrizioni": dict(sorted(x.descrizioni.items())), "valido": True, "versione": fonte.versione,
                "aggiunto_il": adesso, "modificato_il": adesso,
            })  # fmt: skip
            continue
        cambi: dict[str, Any] = {}
        if x.controllo is not None and x.controllo != r.controllo:
            if r.controllo_calcolato:
                cambi.update(controllo=x.controllo, controllo_calcolato=False)
            else:
                esito.controlli_diversi.append(f"{c}: {r.controllo} → {x.controllo}")
        descrizioni = dict(sorted({**(r.descrizioni or {}), **x.descrizioni}.items()))
        if descrizioni != (r.descrizioni or {}):
            cambi["descrizioni"] = descrizioni
        it = x.descrizioni.get("it")
        if it and it != r.descrizione_it:
            cambi["descrizione_it"] = it
        if padri[c] != r.padre:
            cambi["padre"] = padri[c]
        if not r.valido:
            cambi.update(valido=True, ritirato_il=None)
            esito.ripristinati += 1
        controllo = cambi.get("controllo", r.controllo)
        prop = C.proponibile(c, controllo, foglia=foglia)
        if prop != bool(r.proponibile):
            cambi["proponibile"] = prop
        if cambi:
            if any(k in cambi for k in ("descrizione_it", "padre", "controllo")) and r.valido:
                esito.modificati += 1
            cambi.update(versione=fonte.versione, modificato_il=adesso)
            modifiche.append({"codice": c, **cambi})
    for c, r in esistenti.items():
        if c in fonte.codici:
            continue
        if fonte.completa and r.valido:
            modifiche.append({"codice": c, "valido": False, "proponibile": False, "ritirato_il": adesso,
                              "modificato_il": adesso})  # fmt: skip
            esito.ritirati += 1
        elif r.valido:  # fonte parziale: si aggiorna solo il calcolo di «proponibile»
            prop = C.proponibile(c, r.controllo, foglia=c not in con_figli_validi)
            if prop != bool(r.proponibile):
                modifiche.append({"codice": c, "proponibile": prop})
    # stesse colonne nello stesso blocco (aggiornamento a blocchi per chiave primaria)
    per_colonne: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for m in modifiche:
        per_colonne.setdefault(tuple(sorted(m)), []).append(m)
    for gruppo in per_colonne.values():
        for i in range(0, len(gruppo), 1000):
            await sessione.execute(update(CodiceCpv), gruppo[i:i + 1000])
    for i in range(0, len(nuovi), 1000):
        await sessione.execute(insert(CodiceCpv), nuovi[i:i + 1000])
    esito.aggiunti = len(nuovi)
    esito.codici = len(validi)
    return esito


async def esegui(sessionmaker, aggiornamento_id: int, *, fonte: Fonte | None = None, client=None) -> AggiornamentoCpv:
    """Esegue l'aggiornamento `aggiornamento_id` (in coda): legge la fonte (se non data), applica,
    registra l'esito e rinfresca la copia in memoria."""
    async with sessionmaker() as s:
        a = await s.get(AggiornamentoCpv, aggiornamento_id)
        a.stato, a.iniziato_il = "in_corso", datetime.now().replace(microsecond=0)
        await s.commit()
        tipo = a.fonte
    try:
        if fonte is None:
            if tipo == "repository":
                async with sessionmaker() as s:
                    gia = await caricato(s)
                fonte = await da_repository(client, gia)
                if fonte is None:  # niente di nuovo: si registra il controllo
                    async with sessionmaker() as s:
                        validi = await s.scalar(select(func.count()).where(CodiceCpv.valido.is_(True)))
                        a = await s.get(AggiornamentoCpv, aggiornamento_id)
                        a.stato, a.codici = "fatto", int(validi or 0)
                        a.versione, a.data_fonte = (gia or {}).get("versione"), (gia or {}).get("data")
                        a.aggiunti = a.modificati = a.ritirati = a.ripristinati = 0
                        a.messaggio = "Nessuna versione nuova nel repository di AURA"
                        a.concluso_il = datetime.now().replace(microsecond=0)
                        await s.commit()
                    log.info("Vocabolario CPV: nessuna versione nuova nel repository")
                    return a
            elif tipo == "seme":
                fonte = dal_seme()
            else:
                raise ErroreFonte("Il file caricato non è più disponibile: ricaricarlo")
        async with sessionmaker() as s:
            esito = await applica(s, fonte)
            a = await s.get(AggiornamentoCpv, aggiornamento_id)
            a.stato = "fatto"
            a.versione, a.data_fonte = (fonte.versione or "")[:40] or None, fonte.data
            a.sha256 = fonte.sha256
            a.lingue = ",".join(fonte.lingue)[:120]
            a.codici, a.aggiunti, a.modificati = esito.codici, esito.aggiunti, esito.modificati
            a.ritirati, a.ripristinati = esito.ritirati, esito.ripristinati
            a.messaggio = (("Cifre di controllo diverse da quelle in tabella (tenute quelle in tabella): "
                            + "; ".join(esito.controlli_diversi[:10])) if esito.controlli_diversi else None)
            a.concluso_il = datetime.now().replace(microsecond=0)
            await s.commit()
        V.imposta(None)  # la copia in memoria si rilegge alla prossima richiesta
        log.info("Vocabolario CPV aggiornato (%s, %s): %s", tipo, fonte.versione, esito.come_dict())
        return a
    except Exception as e:  # noqa: BLE001 - l'errore resta nello storico
        if not isinstance(e, (ErroreFonte, httpx.HTTPError)):
            log.exception("Errore nell'aggiornamento del vocabolario CPV")
        else:
            log.warning("Vocabolario CPV non aggiornato (%s): %s", tipo, e)
        async with sessionmaker() as s:
            a = await s.get(AggiornamentoCpv, aggiornamento_id)
            a.stato, a.concluso_il = "errore", datetime.now().replace(microsecond=0)
            a.messaggio = (f"{type(e).__name__}: {e}" if not isinstance(e, ErroreFonte) else str(e))[:1000]
            await s.commit()
        return a


# --------------------------------------------------------------------------- pianificazione (worker)

def giorni() -> float:
    try:
        return float(os.environ.get("CPV_AGGIORNA_GIORNI", "") or GIORNI)
    except ValueError:
        return GIORNI


async def stato(sessione) -> dict[str, Any]:
    """Per il riquadro di Archivi → Aggiornamenti e GET /api/v1/cpv/stato."""
    n, ultima = (await sessione.execute(select(func.count(), func.max(CodiceCpv.modificato_il)))).one()
    validi = await sessione.scalar(select(func.count()).where(CodiceCpv.valido.is_(True)))
    righe = (await sessione.execute(select(AggiornamentoCpv).order_by(AggiornamentoCpv.id.desc()).limit(10))).scalars().all()
    fatto = next((r for r in righe if r.stato == "fatto"), None)
    in_corso = next((r for r in righe if r.stato in ("in_coda", "in_corso")), None)

    def riga(r: AggiornamentoCpv | None) -> dict | None:
        if r is None:
            return None
        return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in {
            "id": r.id, "fonte": r.fonte, "stato": r.stato, "richiesto_da": r.richiesto_da, "file_nome": r.file_nome,
            "versione": r.versione, "data_fonte": r.data_fonte, "sha256": r.sha256, "lingue": r.lingue, "codici": r.codici,
            "aggiunti": r.aggiunti, "modificati": r.modificati, "ritirati": r.ritirati, "ripristinati": r.ripristinati,
            "messaggio": r.messaggio, "creato_il": r.creato_il, "concluso_il": r.concluso_il}.items()}  # fmt: skip

    proponibili = await sessione.scalar(select(func.count()).where(CodiceCpv.proponibile.is_(True)))
    return {
        "codici": int(n or 0), "validi": int(validi or 0), "proponibili": int(proponibili or 0),
        "modificato_il": ultima.isoformat() if ultima else None,
        "versione": fatto.versione if fatto else (V.VERSIONE_SEME + ", non ancora caricato" if not n else None),
        "data_fonte": fatto.data_fonte.isoformat() if fatto and fatto.data_fonte else None,
        "ultimo": riga(righe[0] if righe else None), "in_corso": riga(in_corso), "storico": [riga(r) for r in righe],
        "giorni": giorni(), "fonte_repository": url_repository(),
        "fonte_ted": "https://ted.europa.eu/it/simap/cpv",
    }  # fmt: skip


async def richiedi(sessione, fonte: str, utente: str | None = None, file_nome: str | None = None) -> AggiornamentoCpv:
    """Mette in coda un aggiornamento (se ce n'è già uno in coda o in corso per la stessa fonte, lo
    restituisce)."""
    esistente = await sessione.scalar(select(AggiornamentoCpv).where(
        AggiornamentoCpv.fonte == fonte, AggiornamentoCpv.stato.in_(("in_coda", "in_corso"))).limit(1))  # fmt: skip
    if esistente is not None and fonte != "file":
        return esistente
    a = AggiornamentoCpv(fonte=fonte, stato="in_coda", richiesto_da=utente, file_nome=file_nome)
    sessione.add(a)
    await sessione.flush()
    return a


async def dovuti(sessione, adesso: datetime | None = None) -> list[int]:
    """Aggiornamenti da eseguire ora: quelli in coda; il seme se la tabella è vuota; il controllo sul
    repository di AURA se l'ultimo riuscito è più vecchio di CPV_AGGIORNA_GIORNI (dopo un errore si
    riprova fra 12 ore). Crea le righe che mancano (commit a carico di chi chiama)."""
    adesso = adesso or datetime.now()
    in_coda = list((await sessione.scalars(select(AggiornamentoCpv.id).where(
        AggiornamentoCpv.stato == "in_coda", AggiornamentoCpv.fonte != "file").order_by(AggiornamentoCpv.id))).all())  # fmt: skip
    vuota = not await sessione.scalar(select(func.count()).select_from(CodiceCpv))
    if vuota and not await sessione.scalar(select(AggiornamentoCpv.id).where(
            AggiornamentoCpv.fonte == "seme", AggiornamentoCpv.stato.in_(("in_coda", "in_corso"))).limit(1)):  # fmt: skip
        in_coda.insert(0, (await richiedi(sessione, "seme")).id)
    g = giorni()
    if g > 0 and not vuota:
        ultimo = await sessione.scalar(select(AggiornamentoCpv).where(AggiornamentoCpv.fonte == "repository")
                                       .order_by(AggiornamentoCpv.id.desc()).limit(1))  # fmt: skip
        quando = (ultimo.concluso_il or ultimo.creato_il) if ultimo else None
        dovuto = ultimo is None or (ultimo.stato == "fatto" and quando and adesso - quando > timedelta(days=g)) or (
            ultimo.stato == "errore" and quando and adesso - quando > RIPROVA)  # fmt: skip
        if dovuto:
            in_coda.append((await richiedi(sessione, "repository")).id)
    return list(dict.fromkeys(in_coda))


# --------------------------------------------------------------------------- riga di comando

def _main() -> None:  # pragma: no cover - uso manuale sul server o nel repository
    import argparse

    p = argparse.ArgumentParser(description="Carica o aggiorna il vocabolario CPV di AURA")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--seme", action="store_true", help="carica nel database il seme incluso in AURA (solo italiano)")
    g.add_argument("--repository", action="store_true",
                   help="controlla ora il repository di AURA (CPV_REPOSITORY_URL) e importa il seme se è più nuovo")
    g.add_argument("--file", help="carica nel database un file di TED (XML, XLSX, XLS, CSV, ZIP)")
    g.add_argument("--sparql", action="store_true",
                   help="per chi mantiene il repository: rigenera seme e versione.json dall'Ufficio delle "
                        "pubblicazioni UE (non tocca il database)")
    p.add_argument("--cartella", default=str(V.SEME.parent), help="con --sparql: dove scrivere seme e versione.json")
    a = p.parse_args()

    async def rigenera():
        fonte = await da_sparql(lingue=("it",))  # il seme è solo in italiano
        righe = seme_da_fonte(fonte)
        if len(righe) < MINIMO_CODICI:
            raise SystemExit(f"Fonte incompleta: {len(righe)} codici")
        m = scrivi_seme(righe, Path(a.cartella), (fonte.versione or "?")[:40], fonte.data or date.today())
        print(f"Seme rigenerato in {a.cartella}: versione {m['versione']}, {m['codici']} codici, sha256 {m['sha256']}")

    async def principale():
        from common.db import crea_engine, crea_sessionmaker

        motore = crea_engine()
        sm = crea_sessionmaker(motore)
        fonte = None
        nome = None
        if a.file:
            nome = os.path.basename(a.file)
            with open(a.file, "rb") as fh:
                fonte = leggi_file(nome, fh.read())
        async with sm() as s:
            r = await richiedi(s, "seme" if a.seme else "repository" if a.repository else "file", "riga di comando", nome)
            await s.commit()
        r = await esegui(sm, r.id, fonte=fonte)
        print(f"{r.stato}: versione {r.versione}, {r.codici} codici validi, {r.aggiunti} aggiunti, "
              f"{r.modificati} modificati, {r.ritirati} ritirati{'; ' + r.messaggio if r.messaggio else ''}")
        await motore.dispose()

    logging.basicConfig(level=logging.INFO)
    asyncio.run(rigenera() if a.sparql else principale())


if __name__ == "__main__":  # pragma: no cover
    _main()
