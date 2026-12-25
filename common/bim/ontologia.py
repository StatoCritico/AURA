"""Ontologia dell'ente: le classi con cui l'ente descrive edifici e impianti, collegate alle classi IFC.

- classi con gerarchia (niente cicli), classe IFC e tipo predefinito corrispondenti, categoria degli asset (codice
  libero dell'ente: AURA non ne ha una propria, si importa da CSV o XLSX);
- proprietà attese per classe (Pset, tipo, unità, obbligatorietà, valori ammessi), ereditate dalle classi figlie;
- relazioni fra classi: parte_di, alimenta, serve, si_trova_in, controllata_da o altre definite dall'ente;
- [controlla]: confronto dell'indice di un modello con l'ontologia (elementi non coperti, proprietà mancanti o fuori
  dai valori, percentuale per classe).

Le funzioni lavorano su [Ontologia], in memoria; [carica] e [salva] la leggono e scrivono nelle tabelle
bim_ontologia_*. Turtle e IDS: common/bim/ontologia_formati.py.
"""

from __future__ import annotations

import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common.bim import classi as K
from common.bim.modelli_ontologia import BimOntologiaClasse, BimOntologiaProprieta, BimOntologiaRelazione

FORMATO, VERSIONE_FORMATO = "aura-ontologia-bim", 1
RELAZIONI: dict[str, tuple[str, str]] = {  # chiave → (nome, nome letto al contrario)
    "parte_di": ("parte di", "composta da"),
    "alimenta": ("alimenta", "alimentata da"),
    "serve": ("serve", "servita da"),
    "si_trova_in": ("si trova in", "contiene"),
    "controllata_da": ("controllata da", "controlla"),
}
TIPI = ("testo", "numero", "intero", "booleano", "data")
RE_CODICE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,59}$")
RE_RELAZIONE = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
RE_COLORE = re.compile(r"^#[0-9A-Fa-f]{6}$")
RE_TIPO_IFC = re.compile(r"^Ifc[A-Za-z]{2,56}$")
MAX_CLASSI, MAX_MANCANZE, MAX_TESTO = 5000, 5000, 500
SENZA = {"synchronize_session": False}


class ErroreOntologia(ValueError):
    """Messaggio per l'utente."""


@dataclass
class Proprieta:
    pset: str
    nome: str
    tipo: str = "testo"
    unita: str | None = None
    obbligatoria: bool = False
    valori: dict[str, Any] | None = None  # ammessi [...], minimo, massimo, modello (espressione regolare)
    uri: str | None = None
    id: str | None = None

    @property
    def chiave(self) -> tuple[str, str]:
        return self.pset, self.nome


@dataclass
class Classe:
    codice: str
    nome: str
    descrizione: str | None = None
    padre: str | None = None
    classe_ifc: str | None = None
    tipo_predefinito: str | None = None
    codice_categoria: str | None = None
    colore: str | None = None
    proprieta: list[Proprieta] = field(default_factory=list)
    id: str | None = None


@dataclass
class Relazione:
    da: str
    tipo: str
    a: str
    id: str | None = None


@dataclass
class Ontologia:
    classi: dict[str, Classe] = field(default_factory=dict)
    relazioni: list[Relazione] = field(default_factory=list)

    def antenate(self, codice: str) -> list[Classe]:
        """La classe e le sue antenate, dalla più vicina."""
        r: list[Classe] = []
        c = self.classi.get(codice)
        while c is not None and c not in r:
            r.append(c)
            c = self.classi.get(c.padre) if c.padre else None
        return r

    def ifc(self, codice: str) -> tuple[str | None, str | None]:
        """Classe IFC e tipo predefinito, propri o della prima antenata che li ha."""
        for c in self.antenate(codice):
            if c.classe_ifc:
                return c.classe_ifc, c.tipo_predefinito
        return None, None

    def proprieta(self, codice: str) -> list[tuple[Proprieta, str]]:
        """Proprietà attese con la classe da cui vengono: quelle della classe prevalgono sulle ereditate."""
        r: dict[tuple[str, str], tuple[Proprieta, str]] = {}
        for c in self.antenate(codice):
            for p in c.proprieta:
                r.setdefault(p.chiave, (p, c.codice))
        return list(r.values())


# --------------------------------------------------------------------------- controlli

def _testo(v: Any, massimo: int) -> str | None:
    return str(v).strip()[:massimo] or None if v is not None else None


def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        n = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except (ValueError, TypeError):
        return None
    return n if n == n and abs(n) != float("inf") else None


def norma_valori(v: Any) -> dict[str, Any] | None:
    """Accetta un elenco, «a|b|c» o {ammessi, minimo, massimo, modello}."""
    if v in (None, "", [], {}):
        return None
    if isinstance(v, str):
        v = [x.strip() for x in v.split("|") if x.strip()]
    if isinstance(v, (list, tuple)):
        v = {"ammessi": list(v)}
    if not isinstance(v, dict) or set(v) - {"ammessi", "minimo", "massimo", "modello"}:
        raise ErroreOntologia("Valori ammessi: un elenco oppure ammessi, minimo, massimo, modello")
    r: dict[str, Any] = {}
    if v.get("ammessi"):
        if not isinstance(v["ammessi"], (list, tuple)) or not all(isinstance(x, (str, int, float)) for x in v["ammessi"]):
            raise ErroreOntologia("I valori ammessi sono un elenco di testi o numeri")
        r["ammessi"] = list(dict.fromkeys(x.strip() if isinstance(x, str) else x for x in v["ammessi"]))[:500]
    for k in ("minimo", "massimo"):
        if v.get(k) not in (None, ""):
            n = _numero(v[k])
            if n is None:
                raise ErroreOntologia(f"Il {k} deve essere un numero")
            r[k] = int(n) if n == int(n) else n
    if "minimo" in r and "massimo" in r and r["minimo"] > r["massimo"]:
        raise ErroreOntologia("Il minimo è maggiore del massimo")
    if v.get("modello"):
        try:
            re.compile(str(v["modello"])[:200])
        except re.error as e:
            raise ErroreOntologia(f"Modello (espressione regolare) non valido: {e}") from e
        r["modello"] = str(v["modello"])[:200]
    return r or None


def norma_classe(c: Classe) -> Classe:
    c.codice = (c.codice or "").strip()
    if not RE_CODICE.match(c.codice):
        raise ErroreOntologia(f"Codice «{c.codice[:60]}» non valido: lettere senza accenti, cifre, punto, trattino, sottolineatura (massimo 60)")
    c.nome = _testo(c.nome, 255) or c.codice
    c.descrizione, c.padre = _testo(c.descrizione, 5000), _testo(c.padre, 60)
    c.codice_categoria = _testo(c.codice_categoria, 20)
    if c.classe_ifc and c.classe_ifc.strip():
        nome = K.nome_ifc(c.classe_ifc)
        if nome is None:
            raise ErroreOntologia(f"{c.codice}: la classe IFC «{c.classe_ifc[:60]}» non esiste in IFC4 né in IFC4X3")
        c.classe_ifc = nome
    else:
        c.classe_ifc = None
    c.tipo_predefinito = _testo(c.tipo_predefinito, 100)
    if c.tipo_predefinito and not c.classe_ifc:
        raise ErroreOntologia(f"{c.codice}: il tipo predefinito vuole la classe IFC")
    if c.colore and not RE_COLORE.match(c.colore.strip()):
        raise ErroreOntologia(f"{c.codice}: colore non valido (esempio #1F77B4)")
    c.colore = c.colore.strip() if c.colore else None
    return c


def norma_proprieta(p: Proprieta) -> Proprieta:
    p.pset, p.nome = (p.pset or "").strip(), (p.nome or "").strip()
    if not p.pset or not p.nome or len(p.pset) > 150 or len(p.nome) > 150:
        raise ErroreOntologia("Ogni proprietà vuole il Pset e il nome (massimo 150 caratteri)")
    p.tipo = (p.tipo or "testo").strip()
    if p.tipo.lower() in TIPI:
        p.tipo = p.tipo.lower()
    elif not RE_TIPO_IFC.match(p.tipo):
        raise ErroreOntologia(f"{p.nome}: tipo «{p.tipo[:60]}» non previsto ({', '.join(TIPI)} o un tipo IFC come IfcLengthMeasure)")
    p.unita, p.uri = _testo(p.unita, 30), _testo(p.uri, 500)
    if p.uri and not re.match(r"^(https?://|urn:)[^\s<>\"{}|\\^`]+$", p.uri):
        raise ErroreOntologia(f"{p.nome}: URI non valido")
    p.valori = norma_valori(p.valori)
    p.obbligatoria = bool(p.obbligatoria)
    return p


def valida(o: Ontologia) -> list[str]:
    """Normalizza e controlla tutto; restituisce gli avvisi, solleva [ErroreOntologia] per gli errori."""
    avvisi: list[str] = []
    if len(o.classi) > MAX_CLASSI:
        raise ErroreOntologia(f"Troppe classi (massimo {MAX_CLASSI})")
    minuscole: dict[str, str] = {}
    for c in o.classi.values():
        norma_classe(c)
        if minuscole.setdefault(c.codice.lower(), c.codice) != c.codice:
            raise ErroreOntologia(f"Codici {minuscole[c.codice.lower()]} e {c.codice}: cambiano solo le maiuscole")
        viste = set()
        for p in c.proprieta:
            norma_proprieta(p)
            if p.chiave in viste:
                raise ErroreOntologia(f"{c.codice}: proprietà {p.pset}.{p.nome} ripetuta")
            viste.add(p.chiave)
        if c.tipo_predefinito and c.tipo_predefinito.upper() not in K.tipi_predefiniti(c.classe_ifc):
            avvisi.append(f"{c.codice}: {c.tipo_predefinito} non è un tipo predefinito di {c.classe_ifc}; vale come tipo definito dall'utente")
    for c in o.classi.values():
        if c.padre and c.padre not in o.classi:
            raise ErroreOntologia(f"{c.codice}: la classe padre «{c.padre}» non esiste")
    for c in o.classi.values():
        visti, x = [c.codice], c
        while x.padre:
            if x.padre in visti:
                raise ErroreOntologia(f"Gerarchia circolare: {' → '.join([*visti, x.padre])}")
            visti.append(x.padre)
            x = o.classi[x.padre]
    uniche: dict[tuple[str, str, str], Relazione] = {}
    for r in o.relazioni:
        if not RE_RELAZIONE.match(r.tipo or ""):
            raise ErroreOntologia(f"Tipo di relazione «{(r.tipo or '')[:60]}» non valido: minuscole, cifre e _ (esempio: alimenta)")
        for k in (r.da, r.a):
            if k not in o.classi:
                raise ErroreOntologia(f"Relazione {r.da} {r.tipo} {r.a}: la classe «{k}» non esiste")
        uniche[(r.da, r.tipo, r.a)] = r
    o.relazioni = list(uniche.values())
    return avvisi


def nome_relazione(tipo: str) -> str:
    return RELAZIONI[tipo][0] if tipo in RELAZIONI else tipo.replace("_", " ")


# --------------------------------------------------------------------------- JSON

def _pieno(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v not in (None, "", [], {}, False)}


def a_json(o: Ontologia) -> dict[str, Any]:
    return {
        "formato": FORMATO, "versione": VERSIONE_FORMATO,
        "classi": [_pieno({
            "codice": c.codice, "nome": c.nome, "descrizione": c.descrizione, "padre": c.padre, "classe_ifc": c.classe_ifc,
            "tipo_predefinito": c.tipo_predefinito, "codice_categoria": c.codice_categoria, "colore": c.colore,
            "proprieta": [_pieno({"pset": p.pset, "nome": p.nome, "tipo": p.tipo, "unita": p.unita, "obbligatoria": p.obbligatoria,
                                  "valori": p.valori, "uri": p.uri}) for p in sorted(c.proprieta, key=lambda p: p.chiave)],
        }) for _, c in sorted(o.classi.items())],
        "relazioni": [{"da": r.da, "tipo": r.tipo, "a": r.a} for r in sorted(o.relazioni, key=lambda r: (r.da, r.tipo, r.a))],
    }  # fmt: skip


def da_json(dati: Any) -> Ontologia:
    if not isinstance(dati, dict) or not isinstance(dati.get("classi"), list):
        raise ErroreOntologia("Il file non è un'ontologia di AURA: manca l'elenco «classi»")
    if dati.get("formato", FORMATO) != FORMATO or dati.get("versione", 1) != VERSIONE_FORMATO:
        raise ErroreOntologia(f"Formato non previsto: {str(dati.get('formato'))[:60]} {str(dati.get('versione'))[:10]}")
    o = Ontologia()
    campi_c = ("codice", "nome", "descrizione", "padre", "classe_ifc", "tipo_predefinito", "codice_categoria", "colore")
    campi_p = ("pset", "nome", "tipo", "unita", "obbligatoria", "valori", "uri")
    try:
        for r in dati["classi"]:
            c = Classe(**{k: r[k] for k in campi_c if r.get(k) is not None} | {"codice": str(r.get("codice") or ""), "nome": str(r.get("nome") or "")},
                       proprieta=[Proprieta(**{k: p[k] for k in campi_p if p.get(k) is not None} | {"pset": str(p.get("pset") or ""),
                                                                                                "nome": str(p.get("nome") or "")})
                                  for p in r.get("proprieta") or []])  # fmt: skip
            if c.codice in o.classi:
                raise ErroreOntologia(f"Classe {c.codice} ripetuta")
            o.classi[c.codice] = c
        o.relazioni = [Relazione(str(r.get("da") or ""), str(r.get("tipo") or ""), str(r.get("a") or "")) for r in dati.get("relazioni") or []]
        valida(o)
    except (AttributeError, TypeError) as e:
        raise ErroreOntologia("Il file JSON ha campi del tipo sbagliato") from e
    return o


# --------------------------------------------------------------------------- CSV e XLSX (es. categorie degli asset)

COLONNE: dict[str, tuple[str, ...]] = {  # campo → intestazioni accettate
    "codice": ("codice", "codice classe", "classe"),
    "codice_categoria": ("codice_categoria", "codice categoria", "categoria", "sigla", "categoria asset"),
    "nome": ("nome", "nome classe", "denominazione"),
    "descrizione": ("descrizione", "note"),
    "padre": ("padre", "codice padre", "classe padre"),
    "classe_ifc": ("classe_ifc", "classe ifc", "ifc"),
    "tipo_predefinito": ("tipo_predefinito", "tipo predefinito", "tipo ifc"),
    "colore": ("colore",),
    "pset": ("pset", "insieme di proprietà"),
    "proprieta": ("proprieta", "proprietà"),
    "tipo": ("tipo",),
    "unita": ("unita", "unità", "unità di misura"),
    "obbligatoria": ("obbligatoria", "obbligatorio"),
    "valori": ("valori", "valori ammessi"),
}
MAX_RIGHE = 50_000


def _righe_xlsx(contenuto: bytes) -> list[dict[str, str]]:
    import zipfile

    import openpyxl

    if len(contenuto) > K.MAX_FILE:
        raise ErroreOntologia("File troppo grande")
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
                raise ErroreOntologia("File XLSX troppo grande una volta estratto")
        foglio = openpyxl.load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True).worksheets[0]
        righe = foglio.iter_rows(values_only=True)
        intestazioni = [str(x or "").strip().lower() for x in next(righe, ())]
        r = []
        for n, riga in enumerate(righe):
            if n >= MAX_RIGHE:
                raise ErroreOntologia(f"Troppe righe (massimo {MAX_RIGHE})")
            r.append({k: "" if v is None else str(int(v)) if isinstance(v, float) and v == int(v) else str(v).strip()
                      for k, v in zip(intestazioni, riga, strict=False) if k})  # fmt: skip
        return r
    except ErroreOntologia:
        raise
    except Exception as e:  # noqa: BLE001 - file rovinato o non XLSX: openpyxl solleva di tutto
        raise ErroreOntologia("Il file XLSX non si legge") from e


def da_tabella(contenuto: bytes, nome: str) -> Ontologia:
    """Una riga per classe o, con le colonne `pset` e `proprietà`, una riga per proprietà (la classe si ripete). Basta la
    colonna del codice o quella della categoria; con la sola categoria il codice della classe è la categoria."""
    if nome.lower().endswith(".xlsx"):
        righe = _righe_xlsx(contenuto)
    elif nome.lower().endswith((".csv", ".tsv", ".txt")):
        try:
            righe = K.righe_csv(K.testo_file(contenuto))
        except K.ErroreClassi as e:
            raise ErroreOntologia(str(e)) from e
    else:
        raise ErroreOntologia("Formato non previsto: serve CSV o XLSX")
    if not righe:
        raise ErroreOntologia("Il file non ha righe")
    colonne = {campo: next((n for n in nomi if n in righe[0]), None) for campo, nomi in COLONNE.items()}
    if not colonne["codice"] and not colonne["codice_categoria"]:
        raise ErroreOntologia("Manca la colonna «codice» o «categoria»")
    o = Ontologia()
    for n, riga in enumerate(righe, 2):
        v = {campo: (riga.get(k) or "").strip() for campo, k in colonne.items() if k}
        if not any(v.values()):
            continue
        codice = v.get("codice") or re.sub(r"[^A-Za-z0-9_.-]+", "_", v.get("codice_categoria", "")).strip("_.-")
        if not codice:
            raise ErroreOntologia(f"Riga {n}: manca il codice")
        # senza colonna «nome» vale la descrizione (le tabelle delle categorie hanno spesso solo sigla e descrizione)
        nome_c = v.get("nome") or v.get("descrizione") or codice
        c = o.classi.get(codice)
        if c is None:
            c = o.classi[codice] = Classe(codice, nome_c)
        elif not v.get("proprieta"):
            raise ErroreOntologia(f"Riga {n}: classe {codice} ripetuta")
        for campo in ("descrizione", "padre", "classe_ifc", "tipo_predefinito", "codice_categoria", "colore"):
            if v.get(campo) and not getattr(c, campo):
                setattr(c, campo, v[campo])
        if v.get("proprieta"):
            c.proprieta.append(Proprieta(v.get("pset", ""), v["proprieta"], v.get("tipo") or "testo", v.get("unita"),
                                         v.get("obbligatoria", "").lower() in ("si", "sì", "x", "1", "true", "vero"), v.get("valori")))  # fmt: skip
    if not o.classi:
        raise ErroreOntologia("Il file non ha classi")
    return o


def da_file(contenuto: bytes, nome: str) -> Ontologia:
    """JSON o Turtle esportati da AURA, CSV o XLSX. Non controlla i padri: [unisci] li cerca anche nell'ontologia attuale."""
    from common.bim import ontologia_formati as F

    basso = nome.lower()
    try:
        if basso.endswith(".json"):
            return da_json(json.loads(K.testo_file(contenuto)))
        if basso.endswith(".ttl"):
            return F.da_turtle(K.testo_file(contenuto))
    except K.ErroreClassi as e:
        raise ErroreOntologia(str(e)) from e
    except (ValueError, RecursionError) as e:
        if isinstance(e, ErroreOntologia):
            raise
        raise ErroreOntologia(f"File non leggibile: {str(e)[:200]}") from e
    return da_tabella(contenuto, nome)


def unisci(attuale: Ontologia, nuova: Ontologia, *, tabella: bool = False) -> tuple[Ontologia, dict[str, int]]:
    """Aggiunge le classi nuove e aggiorna quelle con lo stesso codice. Da una [tabella] i campi vuoti non cancellano e le
    proprietà si aggiungono; da JSON e Turtle la classe del file sostituisce quella attuale."""
    r = Ontologia(dict(attuale.classi), list(attuale.relazioni))
    esistenti = {k.lower(): k for k in r.classi}
    conta = Counter(aggiunte=0, aggiornate=0)
    uguale = lambda codice: esistenti.get(codice.lower(), codice)  # noqa: E731 - «uta» del file è la «UTA» che c'è già
    for x in nuova.relazioni:
        x.da, x.a = uguale(x.da), uguale(x.a)
    for c in nuova.classi.values():
        c.codice, c.padre = uguale(c.codice), uguale(c.padre) if c.padre else None
        vecchia = r.classi.get(c.codice)
        conta["aggiornate" if vecchia else "aggiunte"] += 1
        if vecchia is not None and tabella:
            for campo in ("descrizione", "padre", "classe_ifc", "tipo_predefinito", "codice_categoria", "colore"):
                setattr(c, campo, getattr(c, campo) or getattr(vecchia, campo))
            nuove = {p.chiave for p in c.proprieta}
            c.proprieta = [p for p in vecchia.proprieta if p.chiave not in nuove] + c.proprieta
        r.classi[c.codice] = c
    r.relazioni += nuova.relazioni
    return r, dict(conta)


# --------------------------------------------------------------------------- database

async def carica(db: AsyncSession, ente_id: str) -> Ontologia:
    righe = (await db.scalars(select(BimOntologiaClasse).where(BimOntologiaClasse.ente_id == ente_id).order_by(BimOntologiaClasse.codice))).all()
    codici = {r.id: r.codice for r in righe}
    o = Ontologia({r.codice: Classe(r.codice, r.nome, r.descrizione, codici.get(r.padre_id), r.classe_ifc, r.tipo_predefinito,
                                    r.codice_categoria, r.colore, id=r.id) for r in righe})  # fmt: skip
    dell_ente = select(BimOntologiaClasse.id).where(BimOntologiaClasse.ente_id == ente_id)
    for p in (await db.scalars(select(BimOntologiaProprieta).where(BimOntologiaProprieta.classe_id.in_(dell_ente))
                               .order_by(BimOntologiaProprieta.pset, BimOntologiaProprieta.nome))).all():  # fmt: skip
        o.classi[codici[p.classe_id]].proprieta.append(
            Proprieta(p.pset, p.nome, p.tipo, p.unita, bool(p.obbligatoria), p.valori or None, p.uri, p.id))
    for r in (await db.scalars(select(BimOntologiaRelazione).where(BimOntologiaRelazione.da_id.in_(dell_ente)))).all():
        o.relazioni.append(Relazione(codici[r.da_id], r.tipo, codici[r.a_id], r.id))
    return o


async def salva(db: AsyncSession, ente_id: str, o: Ontologia) -> list[str]:
    """Porta il database allo stato di [o] (senza commit): gli id delle righe che restano non cambiano. Restituisce gli
    avvisi di [valida]."""
    avvisi = valida(o)
    X, P, R = BimOntologiaClasse, BimOntologiaProprieta, BimOntologiaRelazione
    righe = {r.codice: r for r in (await db.scalars(select(X).where(X.ente_id == ente_id))).all()}
    dell_ente = select(X.id).where(X.ente_id == ente_id)
    tolte = [r.id for k, r in righe.items() if k not in o.classi]
    if tolte:
        await db.execute(update(X).where(X.padre_id.in_(tolte)).values(padre_id=None), execution_options=SENZA)
        for tabella in (P.classe_id, R.da_id, R.a_id):
            await db.execute(delete(tabella.class_).where(tabella.in_(tolte)), execution_options=SENZA)
        await db.execute(delete(X).where(X.id.in_(tolte)), execution_options=SENZA)
        await db.flush()
        for r in [r for k, r in righe.items() if k not in o.classi]:
            db.expunge(r)
    for c in o.classi.values():
        r = righe.get(c.codice)
        if r is None:
            r = righe[c.codice] = X(ente_id=ente_id, codice=c.codice, nome=c.nome)
            db.add(r)
        r.nome, r.descrizione, r.classe_ifc, r.tipo_predefinito = c.nome, c.descrizione, c.classe_ifc, c.tipo_predefinito
        r.codice_categoria, r.colore = c.codice_categoria, c.colore
    await db.flush()
    for c in o.classi.values():
        c.id = righe[c.codice].id
        righe[c.codice].padre_id = righe[c.padre].id if c.padre else None
    await db.flush()
    presenti = {(p.classe_id, p.pset, p.nome): p for p in (await db.scalars(select(P).where(P.classe_id.in_(dell_ente)))).all()}
    for c in o.classi.values():
        for p in c.proprieta:
            riga = presenti.pop((c.id, p.pset, p.nome), None)
            if riga is None:
                riga = P(classe_id=c.id, pset=p.pset, nome=p.nome)
                db.add(riga)
            riga.tipo, riga.unita, riga.obbligatoria, riga.valori, riga.uri = p.tipo, p.unita, p.obbligatoria, p.valori, p.uri
    legami = {(r.da_id, r.tipo, r.a_id): r for r in (await db.scalars(select(R).where(R.da_id.in_(dell_ente)))).all()}
    for r in o.relazioni:
        chiave = (o.classi[r.da].id, r.tipo, o.classi[r.a].id)
        if legami.pop(chiave, None) is None:
            db.add(R(da_id=chiave[0], tipo=chiave[1], a_id=chiave[2]))
    for riga in [*presenti.values(), *legami.values()]:
        await db.delete(riga)
    await db.flush()
    return avvisi


# --------------------------------------------------------------------------- controllo di un modello

def famiglia(tipo: str) -> str:
    """Il tipo semplice (testo, numero, intero, booleano, data) di un tipo IFC."""
    if tipo in TIPI:
        return tipo
    if tipo in ("IfcBoolean", "IfcLogical"):
        return "booleano"
    if tipo == "IfcDate":
        return "data"
    if tipo in ("IfcInteger", "IfcPositiveInteger", "IfcCountMeasure"):
        return "intero"
    return "numero" if tipo == "IfcReal" or tipo.endswith("Measure") else "testo"


_VERO, _FALSO = {"true", ".t.", "vero", "si", "sì"}, {"false", ".f.", "falso", "no"}


def _booleano(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in _VERO else False if s in _FALSO else None


def _semplice(v: Any) -> Any:
    """Il valore dell'indice; di una proprietà con limiti ({min, max, valore}) il valore, o i limiti se non c'è."""
    if isinstance(v, dict):
        return v["valore"] if not _vuoto(v.get("valore")) else [x for x in (v.get("min"), v.get("max")) if not _vuoto(x)]
    return v


def _vuoto(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == []


def leggi_proprieta(elemento: dict[str, Any], p: Proprieta) -> Any:
    """Il valore nel Pset indicato, None se manca. Le quantità (Qto_*) nell'indice stanno in `quantita`, con il solo nome o
    come «Insieme.nome» se due insiemi hanno lo stesso nome."""
    insieme, quantita = (elemento.get("pset") or {}).get(p.pset), elemento.get("quantita") or {}
    candidati = [insieme.get(p.nome)] if isinstance(insieme, dict) else []
    if isinstance(gruppo := quantita.get(p.pset), dict):
        candidati.append(gruppo.get(p.nome))
    candidati.append(quantita.get(f"{p.pset}.{p.nome}"))
    if p.pset.startswith("Qto_"):
        candidati.append(quantita.get(p.nome))
    return next((v for x in candidati if not _vuoto(v := _semplice(x))), None)


def difetto(v: Any, p: Proprieta) -> str | None:
    """Perché il valore non va bene, None se va bene. Un valore ripetuto (lista) è ammesso se almeno uno è fra gli ammessi
    e se tutti stanno fra minimo e massimo (la stessa regola di IDS)."""
    valori = [x for x in (v if isinstance(v, list) else [v]) if not _vuoto(x)]
    f = famiglia(p.tipo)
    for x in valori:
        if f in ("numero", "intero") and ((n := _numero(x)) is None or (f == "intero" and n != int(n))):
            return f"non è un {'numero intero' if f == 'intero' else 'numero'}"
        if f == "booleano" and _booleano(x) is None:
            return "non è un vero/falso"
        if f == "data":
            try:
                date.fromisoformat(str(x)[:10])
            except ValueError:
                return "non è una data (AAAA-MM-GG)"
    r = p.valori or {}
    if r.get("ammessi"):
        def uguale(x: Any, a: Any) -> bool:
            if f == "booleano":
                return _booleano(x) == _booleano(a)
            nx, na = _numero(x), _numero(a)
            if f in ("numero", "intero") and nx is not None and na is not None:
                return abs(nx - na) <= 1e-6 * max(1.0, abs(na))
            return str(x).strip() == str(a).strip()

        if not any(uguale(x, a) for x in valori for a in r["ammessi"]):
            return "non è fra i valori ammessi"
    numeri = [_numero(x) for x in valori]
    if "minimo" in r and any(n is None or n < r["minimo"] for n in numeri):
        return f"è sotto il minimo {r['minimo']}"
    if "massimo" in r and any(n is None or n > r["massimo"] for n in numeri):
        return f"è sopra il massimo {r['massimo']}"
    if r.get("modello") and not all(len(str(x)) <= MAX_TESTO and re.fullmatch(r["modello"], str(x)) for x in valori):
        return "non rispetta il modello previsto"
    return None


class Riconoscitore:
    """Quale classe dell'ontologia descrive un elemento. Conta prima la categoria degli asset (nel codice dell'elemento,
    in una sua classificazione o all'inizio del nome seguita da un numero: UTA-01), poi il tipo predefinito, poi la classe IFC più vicina."""

    def __init__(self, o: Ontologia, versione: str):
        self.o, self.versione = o, versione
        self.candidate = [(c.codice, *o.ifc(c.codice), (c.codice_categoria or "").upper()) for c in o.classi.values()]
        self.categorie = {x[3] for x in self.candidate if x[3]}
        self.memoria: dict[Any, tuple[str | None, list[str]]] = {}

    def _categorie_di(self, e: dict[str, Any]) -> frozenset[str]:
        codici = [e.get("codice"), *(c.get("codice") for c in e.get("classificazioni") or [] if isinstance(c, dict))]
        trovate = {t if t in self.categorie else t.rstrip("0123456789")
                   for c in codici for t in re.split(r"[^A-Z0-9]+", str(c or "").upper())}  # fmt: skip
        if m := re.match(r"([A-Z]+(?:[A-Z0-9]*[A-Z])?)[-_. ]?\d", str(e.get("nome") or "").upper()):
            trovate.add(m.group(1))
        return frozenset(trovate & self.categorie)

    def __call__(self, e: dict[str, Any]) -> tuple[str | None, list[str]]:
        """(codice della classe, []) oppure (None, classi alla pari) oppure (None, [])."""
        classe = K.nome_ifc(e.get("classe")) or str(e.get("classe") or "")
        tipo = e.get("tipo_predefinito") if "tipo_predefinito" in e else e.get("tipo")
        chiave = (classe, str(tipo or "").upper(), self._categorie_di(e))
        if chiave not in self.memoria:
            self.memoria[chiave] = self._scegli(*chiave)
        return self.memoria[chiave]

    def _scegli(self, classe: str, tipo: str, categorie: frozenset[str]) -> tuple[str | None, list[str]]:
        antenate = K.antenate(classe, self.versione) or [classe]
        punteggi: dict[str, tuple[int, int, int]] = {}
        for codice, ifc, predefinito, categoria in self.candidate:
            con_categoria = bool(categoria) and categoria in categorie
            coincide = ifc in antenate and (not predefinito or predefinito.upper() == tipo)
            if con_categoria or coincide:
                punteggi[codice] = (con_categoria, bool(coincide and predefinito), -antenate.index(ifc) if coincide else -99)
        if not punteggi:
            return None, []
        massimo = max(punteggi.values())
        pari = [k for k, v in punteggi.items() if v == massimo]
        if len(pari) > 1:  # una classe e le sue figlie che ne ereditano la classe IFC: vale la più generale
            generali = [k for k in pari if all(k in {a.codice for a in self.o.antenate(x)} for x in pari)]
            pari = generali or pari
        return (pari[0], []) if len(pari) == 1 else (None, sorted(pari))


def controlla(indice: dict[str, Any], o: Ontologia, *, massimo: int = MAX_MANCANZE) -> dict[str, Any]:
    """Confronta gli elementi dell'indice di un modello (indice.json del servizio `bim`) con l'ontologia.

    Un elemento è «conforme» se tutte le proprietà obbligatorie ci sono e quelle presenti rispettano tipo e valori. I
    numeri si confrontano come sono scritti nel modello: l'unità dell'ontologia è solo dichiarata."""
    schema = str(indice.get("schema") or "")
    versione = "IFC4X3" if schema.upper().startswith("IFC4X") else "IFC4"  # IFC2X3: si usa la gerarchia di IFC4
    riconosci = Riconoscitore(o, versione)
    attese = {k: o.proprieta(k) for k in o.classi}
    per_classe: dict[str, dict[str, Any]] = {}
    scoperti: dict[str, dict[str, Any]] = {}
    ambigui: dict[str, dict[str, Any]] = {}
    mancanze: list[dict[str, Any]] = []
    totale = coperti = conformi = trovate = 0
    for e in indice.get("elementi") or []:
        totale += 1
        chi = {"guid": e.get("guid"), "id": e.get("id"), "nome": e.get("nome"), "classe": e.get("classe")}
        codice, pari = riconosci(e)
        if codice is None:
            gruppo = ambigui if pari else scoperti
            chiave = " / ".join(pari) if pari else str(e.get("classe") or "(senza classe)")
            g = gruppo.setdefault(chiave, {"elementi": 0, "esempi": []} | ({"classi": pari} if pari else {"classe": chiave}))
            g["elementi"] += 1
            if len(g["esempi"]) < 5:
                g["esempi"].append(chi)
            continue
        coperti += 1
        s = per_classe.setdefault(codice, {"elementi": 0, "conformi": 0, "attese": 0, "corrette": 0, "problemi": Counter()})
        s["elementi"] += 1
        problemi = []
        ifc, _ = o.ifc(codice)
        if ifc and ifc not in (K.antenate(K.nome_ifc(e.get("classe")) or "", versione) or [e.get("classe")]):
            problemi.append({"problema": "classe_ifc", "attesa": ifc, "valore": e.get("classe"), "motivo": f"classe IFC diversa da {ifc}"})
        for p, _da in attese[codice]:
            v = leggi_proprieta(e, p)
            if v is None and not p.obbligatoria:
                continue
            s["attese"] += 1
            nome = {"pset": p.pset, "proprieta": p.nome}
            if v is None:
                problemi.append({**nome, "problema": "manca", "motivo": "proprietà obbligatoria assente"})
            elif motivo := difetto(v, p):
                problemi.append({**nome, "problema": "fuori_valori", "valore": str(v)[:200], "motivo": motivo})
            else:
                s["corrette"] += 1
        if not problemi:
            s["conformi"] += 1
            conformi += 1
        for x in problemi:
            s["problemi"][(x["problema"], x.get("pset") or "", x.get("proprieta") or "")] += 1
            trovate += 1
            if len(mancanze) < massimo:
                mancanze.append({**chi, "classe_ente": codice, **x})
    percento = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    return {
        "schema": schema or None,
        "riepilogo": {"elementi": totale, "coperti": coperti, "percentuale_coperti": percento(coperti, totale),
                      "non_coperti": sum(g["elementi"] for g in scoperti.values()), "ambigui": sum(g["elementi"] for g in ambigui.values()),
                      "conformi": conformi, "percentuale_conformi": percento(conformi, coperti), "mancanze": trovate,
                      "troncato": trovate > len(mancanze)},
        "classi": [{"codice": k, "nome": o.classi[k].nome, "colore": o.classi[k].colore, "elementi": s["elementi"], "conformi": s["conformi"],
                    "percentuale": percento(s["conformi"], s["elementi"]), "percentuale_proprieta": percento(s["corrette"], s["attese"]),
                    "problemi": [{"problema": a, "pset": b or None, "proprieta": c or None, "elementi": n} for (a, b, c), n in s["problemi"].most_common()]}
                   for k, s in sorted(per_classe.items())],
        "non_coperti": sorted(scoperti.values(), key=lambda g: -g["elementi"]),
        "ambigui": sorted(ambigui.values(), key=lambda g: -g["elementi"]),
        "mancanze": mancanze,
        "avviso": "I numeri sono confrontati come sono scritti nel modello, senza convertire le unità di misura.",
    }  # fmt: skip


def riepilogo_ontologia(o: Ontologia) -> dict[str, int]:
    return {"classi": len(o.classi), "proprieta": sum(len(c.proprieta) for c in o.classi.values()),
            "obbligatorie": sum(p.obbligatoria for c in o.classi.values() for p in c.proprieta), "relazioni": len(o.relazioni),
            "senza_classe_ifc": sum(o.ifc(k)[0] is None for k in o.classi)}  # fmt: skip
