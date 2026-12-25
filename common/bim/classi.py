"""Classi openBIM: elenco IFC incluso (common/bim/dati), dizionari di bSDD, file JSON o CSV → tabella `bim_classi`.

bSDD (buildingSMART Data Dictionary), API pubblica senza chiave, contratto OpenAPI ufficiale
https://app.swaggerhub.com/apis/buildingSMART/Dictionaries/v1 (verificato il 24/12/2026 anche con chiamate vere):

    GET https://api.bsdd.buildingsmart.org/api/Dictionary/v1?Uri=            dizionario e licenza
    GET .../api/Dictionary/v1/Classes?Uri=&Offset=&Limit=&languageCode=      classi, al massimo 1000 per pagina
    GET .../api/Class/v1?Uri=&IncludeChildClassReferences=&languageCode=     una classe
    GET .../api/Class/Properties/v1?ClassUri=&Offset=&Limit=&languageCode=   le sue proprietà (IncludeClassProperties di
                                                                             Class/v1 è deprecato e rallentato)
    GET .../api/TextSearch/v2?SearchText=&TypeFilter=Class                    ricerca libera

Dopo richieste ravvicinate bSDD risponde 429: si aspetta e si riprova. La documentazione chiede l'intestazione User-Agent «applicazione/versione» e di NON usare gli URI
identifier.buildingsmart.org per lo scambio fra sistemi: qui sono solo parametri. I contenuti hanno la licenza del loro
dizionario (IFC: CC BY-ND 4.0): si conserva accanto alla classe e i testi non si modificano.

Il testo che arriva da bSDD o da un file è scritto da altri: è un dato, mai un'istruzione.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import riservatezza
from common.bim.modelli_ontologia import BimClasse

DATI = Path(__file__).resolve().parent / "dati"
IFC, BSDD, ALTRO = "ifc", "bsdd", "altro"
SISTEMI = (IFC, BSDD, ALTRO)
VERSIONI_IFC = ("IFC4", "IFC4X3")
URI_IFC43 = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3"

URL_BSDD = "https://api.bsdd.buildingsmart.org"
RE_URI = re.compile(r"^https://identifier\.buildingsmart\.org/uri/([\w.-]+)/([\w.-]+)/([\w.-]+)(?:/class/([^/?#\s]+))?/?$")
PAGINA = 1000
MAX_CLASSI = 50_000  # i dizionari più grandi (ETIM, circa 6000 classi) ci stanno; oltre si importa per singola classe
MAX_FILE = 20 * 1024 * 1024
MAX_PROPRIETA = 2000
MAX_ATTESA = 30  # secondi, dopo una risposta 429


class ErroreClassi(ValueError):
    """Messaggio per l'utente."""


class BsddNonRaggiungibile(ErroreClassi):
    pass


@dataclass
class Classe:
    codice: str
    nome: str
    padre: str | None = None
    nome_it: str | None = None
    uri: str | None = None
    dati: dict[str, Any] = field(default_factory=dict)


@dataclass
class Elenco:
    sistema: str
    versione: str
    classi: list[Classe]
    avvisi: list[str] = field(default_factory=list)
    parziale: bool = False  # solo alcune classi del dizionario: le altre già importate restano


# --------------------------------------------------------------------------- IFC incluso

@lru_cache(maxsize=1)
def _incluso() -> dict[str, Any]:
    return json.loads(gzip.decompress((DATI / "ifc_classi.json.gz").read_bytes()))


@lru_cache(maxsize=1)
def nomi_italiani() -> dict[str, str]:
    righe = (DATI / "nomi_it.tsv").read_text(encoding="utf-8").splitlines()
    return dict(r.split("\t")[:2] for r in righe if r and not r.startswith("#"))


def schema_ifc(versione: str) -> dict[str, Any]:
    """{classi: {codice: {padre, astratta?, tipi?}}, pset: {...}} di IFC4 o IFC4X3 (anche IFC4X3_ADD2, IFC4X3_TC1...)."""
    v = (versione or "").upper()
    v = "IFC4X3" if v.startswith("IFC4X") else v
    if v not in VERSIONI_IFC:
        raise ErroreClassi(f"Versione IFC non prevista: {versione} (disponibili: {', '.join(VERSIONI_IFC)})")
    return _incluso()["schemi"][v]


@lru_cache(maxsize=4)
def _figlie(versione: str) -> dict[str, list[str]]:
    r: dict[str, list[str]] = {}
    for codice, c in schema_ifc(versione)["classi"].items():
        r.setdefault(c["padre"], []).append(codice)
    return r


def antenate(codice: str, versione: str = "IFC4X3") -> list[str]:
    """La classe e le sue antenate fino a IfcRoot; vuoto se la classe non c'è."""
    classi, r = schema_ifc(versione)["classi"], []
    while codice in classi:
        r.append(codice)
        codice = classi[codice]["padre"]
    return r


def discendenti(codice: str, versione: str = "IFC4X3") -> list[str]:
    """La classe e tutte le sue discendenti; vuoto se la classe non c'è."""
    if codice not in schema_ifc(versione)["classi"]:
        return []
    figlie, r, coda = _figlie(versione), [], [codice]
    while coda:
        c = coda.pop(0)
        r.append(c)
        coda.extend(figlie.get(c, []))
    return r


@lru_cache(maxsize=1)
def _per_minuscole() -> dict[str, str]:
    return {c.lower(): c for v in VERSIONI_IFC for c in schema_ifc(v)["classi"]}


def nome_ifc(testo: str | None) -> str | None:
    """Il nome esatto della classe IFC («IFCPUMP», «ifcpump» → «IfcPump»), None se non esiste."""
    return _per_minuscole().get((testo or "").strip().lower())


def tipi_predefiniti(codice: str) -> list[str]:
    return list(dict.fromkeys(t for v in VERSIONI_IFC for t in schema_ifc(v)["classi"].get(codice, {}).get("tipi", ())))


@lru_cache(maxsize=4)
def _pset_per_classe(versione: str) -> dict[str, list[tuple[str, str | None]]]:
    r: dict[str, list[tuple[str, str | None]]] = {}
    for nome, p in schema_ifc(versione)["pset"].items():
        for a in p["classi"]:
            classe, _, tipo = a.partition("/")
            r.setdefault(classe, []).append((nome, tipo or None))
    return r


def pset_di(codice: str, versione: str = "IFC4X3", *, ereditati: bool = True) -> list[dict[str, Any]]:
    """Pset e Qto standard applicabili alla classe, con le proprietà; `da` = classe da cui viene, `tipo` = tipo
    predefinito a cui è limitato."""
    pset, per_classe = schema_ifc(versione)["pset"], _pset_per_classe(versione)
    classi = antenate(codice, versione) if ereditati else [codice]
    return [{"nome": n, "da": c, "tipo": t, "proprieta": pset[n]["proprieta"]} for c in classi for n, t in per_classe.get(c, ())]


def elenco_ifc(versione: str) -> Elenco:
    s, it = schema_ifc(versione), nomi_italiani()
    v = "IFC4X3" if versione.upper().startswith("IFC4X") else versione.upper()
    per_classe = _pset_per_classe(v)
    classi = [
        Classe(codice, codice, c["padre"], it.get(codice), f"{URI_IFC43}/class/{codice}" if v == "IFC4X3" else None,
               {k: x for k, x in {"astratta": c.get("astratta"), "tipi": c.get("tipi"),
                                  "pset": [n for n, _ in per_classe.get(codice, ())]}.items() if x})
        for codice, c in s["classi"].items()]  # fmt: skip
    return Elenco(IFC, v, classi)


# --------------------------------------------------------------------------- bSDD

def riconosci_uri(uri: str) -> tuple[str, str, str | None]:
    """(URI del dizionario, versione per AURA «organizzazione/dizionario/versione», codice della classe o None)."""
    m = RE_URI.match((uri or "").strip())
    if m is None:
        raise ErroreClassi("Serve un URI di bSDD, per esempio https://identifier.buildingsmart.org/uri/etim/etim/10.1 "
                           "(dizionario) o .../class/<codice> (una classe)")  # fmt: skip
    org, diz, ver, classe = m.groups()
    return f"https://identifier.buildingsmart.org/uri/{org}/{diz}/{ver}", f"{org}/{diz}/{ver}"[:120], classe


class Bsdd:
    """Client dell'API di bSDD. [http]: client httpx (nei test un trasporto finto)."""

    def __init__(self, http: httpx.AsyncClient | None = None, *, base: str = URL_BSDD, lingua: str = "it-IT", ente_id: str | None = None,
                 sessione: AsyncSession | None = None):  # fmt: skip
        self._proprio = http is None
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(20, read=90))
        self.base, self.lingua, self.ente_id, self.sessione = base, lingua, ente_id, sessione
        self.attese: tuple[float, ...] = (2, 5, 10)

    async def __aenter__(self) -> Bsdd:
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._proprio:
            await self.http.aclose()

    async def _leggi(self, percorso: str, **parametri: Any) -> dict[str, Any]:
        await riservatezza.richiedi_uscita(riservatezza.Destinazione("bSDD (buildingSMART)", url=self.base),
                                           str(parametri.get("SearchText") or parametri.get("Uri") or ""),
                                           ente=self.ente_id, sessione=self.sessione)  # fmt: skip
        for attesa in (*self.attese, None):
            try:
                r = await self.http.get(self.base + percorso, params={k: v for k, v in parametri.items() if v is not None},
                                        headers={"User-Agent": "AURA/1.0", "Accept": "application/json"})
            except httpx.HTTPError as e:
                raise BsddNonRaggiungibile(f"bSDD non raggiungibile ({type(e).__name__}): riprovare più tardi o importare un file") from e
            if r.status_code != 429 or attesa is None:
                break
            # troppe richieste in poco tempo: si aspetta quanto chiede bSDD, se è poco
            chiesta = r.headers.get("Retry-After", "")
            attesa = int(chiesta) if chiesta.isdigit() else attesa
            if attesa > MAX_ATTESA:
                break
            await asyncio.sleep(attesa)
        if r.status_code == 429:
            raise BsddNonRaggiungibile("bSDD chiede di rallentare (troppe richieste): riprovare fra qualche minuto")
        if r.status_code >= 500:
            raise BsddNonRaggiungibile(f"bSDD ha risposto {r.status_code}: riprovare più tardi")
        try:
            dati = r.json()
        except ValueError as e:
            raise BsddNonRaggiungibile(f"Risposta di bSDD non leggibile (HTTP {r.status_code})") from e
        if r.status_code >= 400:  # un URI sconosciuto dà 400 con {"message", "statusCode"}
            raise ErroreClassi(f"bSDD: {str(dati.get('message') if isinstance(dati, dict) else dati)[:300]}")
        if not isinstance(dati, dict):
            raise BsddNonRaggiungibile("Risposta di bSDD in un formato non previsto")
        return dati

    async def cerca(self, testo: str, limite: int = 30) -> list[dict[str, Any]]:
        if len(testo.strip()) < 2:
            raise ErroreClassi("Scrivere almeno due caratteri")
        r = await self._leggi("/api/TextSearch/v2", SearchText=testo.strip()[:100], TypeFilter="Class", OnlyLatestVersion="true",
                              Limit=min(max(limite, 1), 100), languageCode=self.lingua)  # fmt: skip
        nomi = {d.get("uri"): f"{d.get('name')} {d.get('version')}" for d in r.get("dictionaries") or []}
        return [{"uri": c.get("uri"), "codice": c.get("code") or c.get("referenceCode"), "nome": c.get("name"),
                 "descrizione": c.get("description"), "padre": c.get("parentClassName"),
                 "dizionario": nomi.get(c.get("dictionaryUri"), c.get("dictionaryUri"))} for c in r.get("classes") or []]  # fmt: skip

    async def importa(self, uri: str) -> Elenco:
        """Un dizionario intero o, con l'URI di una classe, quella classe con le proprietà e le figlie dirette."""
        dizionario, versione, classe = riconosci_uri(uri)
        return await (self._classe(uri.strip(), dizionario, versione) if classe else self._dizionario(dizionario, versione))

    async def _dizionario(self, uri: str, versione: str) -> Elenco:
        classi: dict[str, Classe] = {}
        totale, letti = 1, 0
        licenza: dict[str, Any] = {}
        while letti < totale:
            r = await self._leggi("/api/Dictionary/v1/Classes", Uri=uri, Offset=letti, Limit=PAGINA, languageCode=self.lingua)
            totale = int(r.get("classesTotalCount") or 0)
            if totale > MAX_CLASSI:
                raise ErroreClassi(f"Il dizionario ha {totale} classi (massimo {MAX_CLASSI}): importare le singole classi")
            licenza = _licenza(r)
            pagina = r.get("classes") or []
            for c in pagina:
                if (c.get("classType") or "Class") != "Class" or not c.get("code"):
                    continue  # gruppi di proprietà e materiali non sono classi di elementi
                classi[c["code"]] = Classe(c["code"], c.get("name") or c["code"], c.get("parentClassCode") or None, None, c.get("uri"),
                                           _senza_vuoti({"descrizione_breve": c.get("descriptionPart"), **licenza}))  # fmt: skip - bSDD la tronca
            letti += len(pagina)
            if not pagina:
                break
        if not classi:
            raise ErroreClassi("Il dizionario non ha classi")
        avvisi = [] if letti >= totale else [f"bSDD ha dato {letti} voci su {totale}: importazione incompleta"]
        return Elenco(BSDD, versione, list(classi.values()), avvisi, parziale=bool(avvisi))

    async def _classe(self, uri: str, dizionario: str, versione: str) -> Elenco:
        c = await self._leggi("/api/Class/v1", Uri=uri, IncludeChildClassReferences="true", languageCode=self.lingua)
        lette: list[dict[str, Any]] = []
        while len(lette) < MAX_PROPRIETA:
            r = await self._leggi("/api/Class/Properties/v1", ClassUri=uri, Offset=len(lette), Limit=PAGINA, languageCode=self.lingua)
            lette += r.get("classProperties") or []
            if not r.get("classProperties") or len(lette) >= int(r.get("totalCount") or 0):
                break
        d = ((await self._leggi("/api/Dictionary/v1", Uri=dizionario)).get("dictionaries") or [{}])[0]
        licenza, padre = _licenza(d), c.get("parentClassReference") or {}
        codice = c.get("code") or c.get("referenceCode")
        if not codice:
            raise BsddNonRaggiungibile("Risposta di bSDD senza il codice della classe")
        proprieta = [_senza_vuoti({
            "pset": p.get("propertySet"), "nome": p.get("propertyCode") or p.get("name"), "etichetta": p.get("name"),
            "tipo": p.get("dataType"), "tipo_ifc": p.get("ifcDataType"), "unita": p.get("units"),
            "valori": [v.get("value") for v in p.get("allowedValues") or [] if v.get("value")], "uri": p.get("propertyUri") or p.get("uri"),
        }) for p in lette[:MAX_PROPRIETA]]  # fmt: skip
        classi = [Classe(codice, c.get("name") or codice, padre.get("code") or None, None, c.get("uri") or uri,
                         _senza_vuoti({"descrizione": c.get("definition") or c.get("description"), "proprieta": proprieta,
                                       "ifc": c.get("relatedIfcEntityNames"), **licenza}))]  # fmt: skip
        classi += [Classe(f["code"], f.get("name") or f["code"], codice, None, f.get("uri"), dict(licenza))
                   for f in c.get("childClassReferences") or [] if f.get("code")]  # fmt: skip
        avvisi = [f"Lette solo le prime {MAX_PROPRIETA} proprietà della classe"] if len(lette) > MAX_PROPRIETA else []
        return Elenco(BSDD, versione, classi, avvisi, parziale=True)


def _senza_vuoti(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


def _licenza(d: dict[str, Any]) -> dict[str, Any]:
    return _senza_vuoti({"licenza": d.get("license"), "licenza_url": d.get("licenseUrl"), "titolare": d.get("organizationNameOwner")})


# --------------------------------------------------------------------------- file

def testo_file(contenuto: bytes) -> str:
    if len(contenuto) > MAX_FILE:
        raise ErroreClassi(f"File troppo grande (massimo {MAX_FILE // 1024 // 1024} MB)")
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            return contenuto.decode(codifica)
        except UnicodeDecodeError:
            continue
    raise ErroreClassi("Codifica del file non riconosciuta: salvarlo in UTF-8")


def righe_csv(testo: str) -> list[dict[str, str]]:
    """Righe con le intestazioni in minuscolo; separatore punto e virgola, virgola o tabulazione."""
    prima = testo.partition("\n")[0]
    separatore = max(";,\t", key=prima.count)
    lettore = csv.DictReader(io.StringIO(testo, newline=""), delimiter=separatore)
    try:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str) or v is None}
                for r in lettore]  # fmt: skip
    except csv.Error as e:
        raise ErroreClassi(f"CSV non leggibile: {e}") from e


def leggi_file(contenuto: bytes, nome: str, versione: str = "") -> Elenco:
    """JSON (`[...]`, `{"classi": [...]}` o un dizionario nel formato di importazione di bSDD, `{"Classes": [...]}`) o CSV
    con le colonne codice, nome, nome_it, padre, uri."""
    testo = testo_file(contenuto)
    avvisi: list[str] = []
    if nome.lower().endswith(".json"):
        try:
            dati = json.loads(testo)
        except (ValueError, RecursionError) as e:
            raise ErroreClassi(f"JSON non leggibile: {e}") from e
        if isinstance(dati, dict) and isinstance(dati.get("Classes"), list):
            versione = versione or "/".join(str(dati.get(k) or "") for k in ("OrganizationCode", "DictionaryCode", "DictionaryVersion")).strip("/")
            righe = [{"codice": c.get("Code"), "nome": c.get("Name"), "padre": c.get("ParentClassCode"), "uri": c.get("OwnedUri"),
                      "descrizione": c.get("Definition")} for c in dati["Classes"] if isinstance(c, dict)]  # fmt: skip
        else:
            if isinstance(dati, dict):
                versione = versione or str(dati.get("versione") or "")
                dati = dati.get("classi")
            if not isinstance(dati, list):
                raise ErroreClassi("Il JSON deve avere un elenco di classi (campo «classi»)")
            righe = [r for r in dati if isinstance(r, dict)]
    elif nome.lower().endswith((".csv", ".tsv", ".txt")):
        righe = righe_csv(testo)
        if righe and "codice" not in righe[0]:
            raise ErroreClassi("Nel CSV manca la colonna «codice» (colonne: codice, nome, nome_it, padre, uri)")
    else:
        raise ErroreClassi("Formato non previsto: serve un file JSON o CSV")
    classi: dict[str, Classe] = {}
    for n, r in enumerate(righe, 1):
        codice = str(r.get("codice") or "").strip()
        if not codice or len(codice) > 150:
            avvisi.append(f"Riga {n} saltata: codice mancante o più lungo di 150 caratteri")
            continue
        if codice in classi:
            avvisi.append(f"Riga {n}: codice {codice} ripetuto, vale l'ultima riga")
        dati_r = r.get("dati") if isinstance(r.get("dati"), dict) else {}
        classi[codice] = Classe(codice, str(r.get("nome") or codice).strip()[:400], str(r.get("padre") or "").strip() or None,
                                str(r.get("nome_it") or "").strip()[:400] or None, str(r.get("uri") or "").strip()[:500] or None,
                                _senza_vuoti({**dati_r, "descrizione": r.get("descrizione")}))  # fmt: skip
    if not classi:
        raise ErroreClassi("Nessuna classe nel file")
    return Elenco(ALTRO, (versione or Path(nome).stem or "file")[:120], list(classi.values()), avvisi)


# --------------------------------------------------------------------------- database

def _controlla_gerarchia(classi: Iterable[Classe]) -> list[str]:
    """Toglie i legami che formano un cerchio (l'albero dell'interfaccia non finirebbe mai)."""
    padri, tolti = {c.codice: c for c in classi}, []
    for c in list(padri.values()):
        visti, x = {c.codice}, c
        while x.padre and x.padre in padri:
            if x.padre in visti:
                tolti.append(f"{x.codice}: tolto il padre {x.padre}, la gerarchia era circolare")
                x.padre = None
                break
            visti.add(x.padre)
            x = padri[x.padre]
    return tolti


async def salva(db: AsyncSession, ente_id: str, elenco: Elenco) -> dict[str, Any]:
    """Aggiunge e aggiorna (senza commit). Se l'elenco è completo, le classi che non ci sono più si tolgono."""
    lunghe = [c for c in elenco.classi if len(c.codice) > 150 or len(c.uri or "") > 500]
    if lunghe:
        elenco.classi = [c for c in elenco.classi if len(c.codice) <= 150 and len(c.uri or "") <= 500]
    avvisi = elenco.avvisi + [f"Classe saltata, codice o URI troppo lungo: {c.codice[:60]}..." for c in lunghe[:5]] + _controlla_gerarchia(elenco.classi)
    presenti = {c.codice: c for c in (await db.scalars(select(BimClasse).where(
        BimClasse.ente_id == ente_id, BimClasse.sistema == elenco.sistema, BimClasse.versione == elenco.versione))).all()}  # fmt: skip
    aggiunte = aggiornate = tolte = 0
    for c in elenco.classi:
        valori = {"nome": c.nome[:400], "nome_it": c.nome_it, "padre": c.padre[:150] if c.padre else None, "uri": c.uri,
                  "dati": c.dati or None}
        riga = presenti.pop(c.codice, None)
        if riga is None:
            db.add(BimClasse(ente_id=ente_id, sistema=elenco.sistema, versione=elenco.versione, codice=c.codice, **valori))
            aggiunte += 1
            continue
        if elenco.parziale:  # i riferimenti alle figlie non cancellano le proprietà già lette
            valori["dati"] = {**(riga.dati or {}), **(c.dati or {})} or None
        cambiati = {k: v for k, v in valori.items() if getattr(riga, k) != v}
        for k, v in cambiati.items():
            setattr(riga, k, v)
        aggiornate += bool(cambiati)
    if not elenco.parziale:
        for riga in presenti.values():
            await db.delete(riga)
            tolte += 1
    await db.flush()
    return {"sistema": elenco.sistema, "versione": elenco.versione, "lette": len(elenco.classi), "aggiunte": aggiunte,
            "aggiornate": aggiornate, "tolte": tolte, "parziale": elenco.parziale, "avvisi": avvisi[:50]}  # fmt: skip


def _vista(c: Any, figlie: int) -> dict[str, Any]:
    return {"codice": c.codice, "nome": c.nome, "nome_it": c.nome_it, "padre": c.padre, "uri": c.uri, "dati": c.dati or {}, "figlie": figlie}


async def sistemi(db: AsyncSession, ente_id: str) -> list[dict[str, Any]]:
    """Elenchi disponibili: quelli importati e, se non importati, quelli IFC inclusi in AURA."""
    X = BimClasse
    righe = (await db.execute(select(X.sistema, X.versione, func.count(), func.max(X.aggiornato_il)).where(X.ente_id == ente_id)
                              .group_by(X.sistema, X.versione).order_by(X.sistema, X.versione))).all()  # fmt: skip
    r = [{"sistema": s, "versione": v, "classi": n, "aggiornato_il": quando.isoformat() if quando else None, "origine": "importato"}
         for s, v, n, quando in righe]  # fmt: skip
    presenti = {(x["sistema"], x["versione"]) for x in r}
    return [{"sistema": IFC, "versione": v, "classi": len(schema_ifc(v)["classi"]), "aggiornato_il": None, "origine": "incluso"}
            for v in VERSIONI_IFC if (IFC, v) not in presenti] + r  # fmt: skip


async def elenca(db: AsyncSession, ente_id: str, *, sistema: str = IFC, versione: str | None = None, q: str = "", padre: str | None = None,
                 pagina: int = 1, per_pagina: int = 200) -> dict[str, Any]:  # fmt: skip
    """Con [q] cerca in codice e nomi; altrimenti le figlie di [padre] (senza padre: le radici)."""
    if sistema not in SISTEMI:
        raise ErroreClassi(f"Sistema non previsto: {sistema}")
    X = BimClasse
    if not versione:
        versione = "IFC4X3" if sistema == IFC else await db.scalar(
            select(X.versione).where(X.ente_id == ente_id, X.sistema == sistema).order_by(X.aggiornato_il.desc()).limit(1))  # fmt: skip
    base = select(X).where(X.ente_id == ente_id, X.sistema == sistema, X.versione == (versione or ""))
    importato = await db.scalar(select(func.count()).select_from(base.subquery()))
    inizio = (max(pagina, 1) - 1) * per_pagina
    parole = q.lower().split()
    if importato:
        if parole:
            for p in parole:
                base = base.where(or_(*(func.lower(k).contains(p, autoescape=True) for k in (X.codice, X.nome, X.nome_it))))
        else:
            codici = select(X.codice).where(X.ente_id == ente_id, X.sistema == sistema, X.versione == versione)
            # radici: senza padre, o con un padre che non è stato importato
            base = base.where(X.padre == padre) if padre else base.where(or_(X.padre.is_(None), X.padre.not_in(codici)))
        totale = await db.scalar(select(func.count()).select_from(base.subquery()))
        righe = (await db.scalars(base.order_by(X.codice).offset(inizio).limit(per_pagina))).all()
        conta = dict((await db.execute(select(X.padre, func.count()).where(
            X.ente_id == ente_id, X.sistema == sistema, X.versione == versione, X.padre.in_([r.codice for r in righe]))
            .group_by(X.padre))).all()) if righe else {}  # fmt: skip
        origine = "importato"
    elif sistema == IFC:
        tutte = elenco_ifc(versione).classi
        versione = elenco_ifc(versione).versione
        trovate = [c for c in tutte if all(p in f"{c.codice} {c.nome_it or ''}".lower() for p in parole)] if parole else [
            c for c in tutte if c.padre == (padre or None)]  # fmt: skip
        totale, righe, origine = len(trovate), trovate[inizio:inizio + per_pagina], "incluso"
        conta = {c.codice: len(_figlie(versione).get(c.codice, ())) for c in righe}
    else:
        totale, righe, conta, origine = 0, [], {}, "importato"
    return {"sistema": sistema, "versione": versione, "origine": origine, "totale": totale, "pagina": max(pagina, 1),
            "per_pagina": per_pagina, "classi": [_vista(c, conta.get(c.codice, 0)) for c in righe]}  # fmt: skip


async def scheda(db: AsyncSession, ente_id: str, sistema: str, versione: str, codice: str) -> dict[str, Any] | None:
    """La classe con antenate, figlie e, per IFC, i Pset standard con le proprietà."""
    X = BimClasse
    if sistema == IFC:
        codice, versione = nome_ifc(codice) or codice, "IFC4X3" if versione.upper().startswith("IFC4X") else versione.upper()
        c = next((x for x in elenco_ifc(versione).classi if x.codice == codice), None)
        if c is None:
            return None
        return _vista(c, len(_figlie(versione).get(codice, ()))) | {
            "sistema": sistema, "versione": versione, "antenate": antenate(codice, versione)[1:],
            "elenco_figlie": _figlie(versione).get(codice, []), "pset": pset_di(codice, versione)}  # fmt: skip
    dove = (X.ente_id == ente_id, X.sistema == sistema, X.versione == versione)
    c = await db.scalar(select(X).where(*dove, X.codice == codice))
    if c is None:
        return None
    figlie = (await db.scalars(select(X.codice).where(*dove, X.padre == codice).order_by(X.codice))).all()
    antenati, x = [], c
    while x is not None and x.padre and x.padre not in antenati and len(antenati) < 50:
        antenati.append(x.padre)
        x = await db.scalar(select(X).where(*dove, X.codice == x.padre))
    return _vista(c, len(figlie)) | {"sistema": sistema, "versione": versione, "antenate": antenati, "elenco_figlie": list(figlie), "pset": []}


async def elimina(db: AsyncSession, ente_id: str, sistema: str, versione: str) -> int:
    righe = (await db.scalars(select(BimClasse).where(BimClasse.ente_id == ente_id, BimClasse.sistema == sistema,
                                                      BimClasse.versione == versione))).all()  # fmt: skip
    for r in righe:
        await db.delete(r)
    return len(righe)


__all__ = ["ALTRO", "BSDD", "IFC", "Bsdd", "BsddNonRaggiungibile", "Classe", "Elenco", "ErroreClassi", "antenate", "discendenti",
           "elenca", "elenco_ifc", "elimina", "leggi_file", "nome_ifc", "pset_di", "salva", "scheda", "sistemi", "tipi_predefiniti"]  # fmt: skip
