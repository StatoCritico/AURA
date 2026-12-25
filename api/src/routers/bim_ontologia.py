"""BIM → Configurazione: classi openBIM e ontologia dell'ente (24/12/2026, progettazione/aura_bim.md, common/bim/).

Classi openBIM (IFC incluso in AURA, dizionari di bSDD, file):
- `GET /classi/sistemi` elenchi disponibili · `GET /classi?sistema=&versione=&q=&padre=&pagina=` · `GET /classi/scheda?sistema=&versione=&codice=`
- `GET /classi/bsdd?q=` ricerca in bSDD · `POST /classi/importa` {uri} | {versione_ifc} o file JSON/CSV (campo `file`)
- `DELETE /classi?sistema=&versione=`

Ontologia dell'ente:
- `GET|POST /classi-ente`, `GET|PATCH|DELETE /classi-ente/<id>`
- `GET /proprieta?classe_id=`, `POST /proprieta`, `PATCH|DELETE /proprieta/<id>`
- `GET|POST /relazioni`, `DELETE /relazioni/<id>`
- `GET /esporta?formato=ttl|json|ids`, `POST /importa` (file JSON o TTL di AURA, CSV, XLSX; `modo`, `prova`)
- `POST /controlla` {versione_id}: elementi non coperti, proprietà mancanti o fuori dai valori

Permessi: scheda BIM → Configurazione, «Mostra» per consultare, «Usa» per modificare, importare ed esportare. Il controllo
di un modello legge soltanto e vale anche per chi vede BIM → Verifica progetto.
"""

from __future__ import annotations

import asyncio
import json
from http import HTTPStatus
from typing import Any, Literal
from urllib.parse import quote

from flask import Blueprint, current_app, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from auth.gruppi import richiede_voce
from common.bim import classi as K
from common.bim import ontologia as O
from common.bim import ontologia_formati as F
from common.bim.modelli_ontologia import BimOntologiaClasse, BimOntologiaProprieta, BimOntologiaRelazione
from common.riservatezza.uscite import UscitaNegata
from deps import audit, db, ente, ente_id, utente
from web import ErroreApi, corpo, file_caricato, nessun_contenuto, parametri

bp = Blueprint("bim_ontologia", __name__, url_prefix="/api/v1/bim/ontologia")

lettura = richiede_voce("bim", "mostra", scheda=lambda _k: "configurazione")
scrittura = richiede_voce("bim", "usa", scheda=lambda _k: "configurazione")
controllo = richiede_voce("bim", "mostra", scheda=lambda _k: ("bim.configurazione", "bim.verifica"))


def _http_bsdd():
    """Client HTTP verso bSDD: None = uno nuovo per richiesta (nei test un trasporto finto)."""
    return current_app.extensions.get("bim_bsdd_http")


def _non_valido(e: Exception) -> ErroreApi:
    stato = HTTPStatus.BAD_GATEWAY if isinstance(e, K.BsddNonRaggiungibile) else HTTPStatus.FORBIDDEN if isinstance(
        e, UscitaNegata) else HTTPStatus.UNPROCESSABLE_ENTITY  # fmt: skip
    return ErroreApi(stato, str(e))


ERRORI = (K.ErroreClassi, O.ErroreOntologia, UscitaNegata)


# --------------------------------------------------------------------------- classi openBIM

class ElencoIn(BaseModel):
    sistema: Literal["ifc", "bsdd", "altro"] = "ifc"
    versione: str | None = Field(None, max_length=120)
    q: str = Field("", max_length=200)
    padre: str | None = Field(None, max_length=150)
    pagina: int = Field(1, ge=1)
    per_pagina: int = Field(200, ge=1, le=1000)


class SchedaIn(BaseModel):
    sistema: Literal["ifc", "bsdd", "altro"] = "ifc"
    versione: str = Field("IFC4X3", max_length=120)
    codice: str = Field(min_length=1, max_length=150)


class ElencoOut(BaseModel):
    sistema: Literal["ifc", "bsdd", "altro"]
    versione: str = Field(min_length=1, max_length=120)


class ImportaClassiIn(BaseModel):
    uri: str | None = Field(None, max_length=500)
    versione_ifc: Literal["IFC4", "IFC4X3"] | None = None


@bp.get("/classi/sistemi")
@lettura
async def sistemi():
    return await K.sistemi(db(), ente_id())


@bp.get("/classi")
@lettura
async def classi():
    p = parametri(ElencoIn)
    try:
        return await K.elenca(db(), ente_id(), sistema=p.sistema, versione=p.versione, q=p.q, padre=p.padre, pagina=p.pagina, per_pagina=p.per_pagina)
    except ERRORI as e:
        raise _non_valido(e) from e


@bp.get("/classi/scheda")
@lettura
async def scheda_classe():
    p = parametri(SchedaIn)
    try:
        s = await K.scheda(db(), ente_id(), p.sistema, p.versione, p.codice)
    except ERRORI as e:
        raise _non_valido(e) from e
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Classe non trovata")
    return s


@bp.get("/classi/bsdd")
@lettura
async def cerca_bsdd():
    try:
        async with K.Bsdd(_http_bsdd(), ente_id=ente_id()) as b:
            return {"risultati": await b.cerca(request.args.get("q", ""))}
    except ERRORI as e:
        raise _non_valido(e) from e


@bp.post("/classi/importa")
@scrittura
async def importa_classi():
    s = db()
    try:
        if request.files:
            f = file_caricato("file")
            nome = _nome_file(f.filename)
            elenco = K.leggi_file(f.read(K.MAX_FILE + 1), nome, (request.form.get("versione") or "").strip())
        else:
            dati = corpo(ImportaClassiIn)
            if dati.versione_ifc:
                elenco = K.elenco_ifc(dati.versione_ifc)
            elif dati.uri:
                async with K.Bsdd(_http_bsdd(), ente_id=ente_id()) as b:
                    elenco = await b.importa(dati.uri)
            else:
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare l'URI di bSDD, la versione di IFC o un file")
        esito = await K.salva(s, ente_id(), elenco)
    except ERRORI as e:
        raise _non_valido(e) from e
    audit(s, utente(), "bim_classi", f"{elenco.sistema}:{elenco.versione}"[:255], "IMPORTA", {k: esito[k] for k in ("lette", "aggiunte", "aggiornate", "tolte")})
    await s.commit()
    return esito


@bp.delete("/classi")
@scrittura
async def elimina_classi():
    p, s = parametri(ElencoOut), db()
    n = await K.elimina(s, ente_id(), p.sistema, p.versione)
    if not n:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Elenco di classi non trovato")
    audit(s, utente(), "bim_classi", f"{p.sistema}:{p.versione}"[:255], "ELIMINA", {"classi": n})
    await s.commit()
    return {"tolte": n}


def _nome_file(nome: str | None) -> str:
    return (nome or "file").replace("\\", "/").rsplit("/", 1)[-1][:200]


# --------------------------------------------------------------------------- classi dell'ente

class ClasseIn(BaseModel):
    codice: str = Field(min_length=1, max_length=60)
    nome: str = Field(min_length=1, max_length=255)
    descrizione: str | None = Field(None, max_length=5000)
    padre_id: str | None = Field(None, max_length=36)
    classe_ifc: str | None = Field(None, max_length=100)
    tipo_predefinito: str | None = Field(None, max_length=100)
    codice_categoria: str | None = Field(None, max_length=20)
    colore: str | None = Field(None, max_length=9)


class ClasseModifica(ClasseIn):
    codice: str | None = Field(None, min_length=1, max_length=60)
    nome: str | None = Field(None, min_length=1, max_length=255)


class ProprietaIn(BaseModel):
    classe_id: str = Field(max_length=36)
    pset: str = Field(min_length=1, max_length=150)
    nome: str = Field(min_length=1, max_length=150)
    tipo: str = Field("testo", max_length=60)
    unita: str | None = Field(None, max_length=30)
    obbligatoria: bool = False
    valori: Any = None
    uri: str | None = Field(None, max_length=500)


class ProprietaModifica(BaseModel):
    pset: str | None = Field(None, min_length=1, max_length=150)
    nome: str | None = Field(None, min_length=1, max_length=150)
    tipo: str | None = Field(None, max_length=60)
    unita: str | None = Field(None, max_length=30)
    obbligatoria: bool | None = None
    valori: Any = None
    uri: str | None = Field(None, max_length=500)


class RelazioneIn(BaseModel):
    da_id: str = Field(max_length=36)
    tipo: str = Field(max_length=60)
    a_id: str = Field(max_length=36)


def _proprieta(p: O.Proprieta, da: str | None = None) -> dict[str, Any]:
    return {"id": p.id, "pset": p.pset, "nome": p.nome, "tipo": p.tipo, "unita": p.unita, "obbligatoria": p.obbligatoria,
            "valori": p.valori, "uri": p.uri} | ({"da": da} if da else {})  # fmt: skip


def _classe(o: O.Ontologia, c: O.Classe) -> dict[str, Any]:
    ifc, tipo = o.ifc(c.codice)
    return {"id": c.id, "codice": c.codice, "nome": c.nome, "descrizione": c.descrizione, "padre": c.padre,
            "padre_id": o.classi[c.padre].id if c.padre else None, "classe_ifc": c.classe_ifc, "tipo_predefinito": c.tipo_predefinito,
            "codice_categoria": c.codice_categoria, "colore": c.colore, "classe_ifc_effettiva": ifc, "tipo_predefinito_effettivo": tipo,
            "proprieta": [_proprieta(p) for p in c.proprieta],
            "ereditate": [_proprieta(p, da) for p, da in o.proprieta(c.codice) if da != c.codice]}  # fmt: skip


def _relazione(r: O.Relazione) -> dict[str, Any]:
    return {"id": r.id, "da": r.da, "tipo": r.tipo, "nome": O.nome_relazione(r.tipo), "a": r.a}


async def _riga_classe(id_: str) -> BimOntologiaClasse:
    r = await db().get(BimOntologiaClasse, id_)
    if r is None or r.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Classe non trovata")
    return r


async def _codice_libero(codice: str, tranne: str | None = None) -> None:
    X = BimOntologiaClasse
    r = await db().scalar(select(X).where(X.ente_id == ente_id(), func.lower(X.codice) == codice.lower(), X.id != (tranne or "")))
    if r is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già la classe {r.codice} ({r.nome})")


async def _aggiungi(riga: Any, messaggio: str) -> str:
    s = db()
    s.add(riga)
    try:
        await s.flush()
    except IntegrityError as e:  # due richieste insieme: decide il vincolo del database
        await s.rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, messaggio) from e
    return riga.id


async def _figlio(tabella: type, colonna: Any, id_: str, messaggio: str) -> Any:
    """Riga di proprietà o relazione, solo se la sua classe è dell'ente."""
    r = await db().scalar(select(tabella).join(BimOntologiaClasse, BimOntologiaClasse.id == colonna)
                          .where(tabella.id == id_, BimOntologiaClasse.ente_id == ente_id()))  # fmt: skip
    if r is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, messaggio)
    return r


async def _conferma(entita: str, id_: str, azione: str, dettaglio: dict[str, Any]) -> list[str]:
    """Dopo una modifica: rilegge e controlla tutta l'ontologia (cicli, riferimenti, doppioni); se va bene salva."""
    s = db()
    try:
        await s.flush()
        avvisi = O.valida(await O.carica(s, ente_id()))
    except IntegrityError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già una voce con gli stessi dati") from e
    except ERRORI as e:
        await s.rollback()
        raise _non_valido(e) from e
    audit(s, utente(), entita, id_, azione, dettaglio)
    await s.commit()
    return avvisi


async def _scheda_ente(id_: str) -> dict[str, Any]:
    o = await O.carica(db(), ente_id())
    c = next((x for x in o.classi.values() if x.id == id_), None)
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Classe non trovata")
    return _classe(o, c) | {"figlie": [x.codice for x in o.classi.values() if x.padre == c.codice],
                            "relazioni": [_relazione(r) for r in o.relazioni if c.codice in (r.da, r.a)]}  # fmt: skip


@bp.get("/classi-ente")
@lettura
async def classi_ente():
    o = await O.carica(db(), ente_id())
    return {"classi": [_classe(o, c) for c in o.classi.values()], "relazioni": [_relazione(r) for r in o.relazioni],
            "tipi_relazione": _tipi(o), "riepilogo": O.riepilogo_ontologia(o)}  # fmt: skip


@bp.get("/classi-ente/<id_>")
@lettura
async def classe_ente(id_: str):
    return await _scheda_ente(id_)


@bp.post("/classi-ente")
@scrittura
async def crea_classe():
    dati = corpo(ClasseIn)
    if dati.padre_id:
        await _riga_classe(dati.padre_id)
    campi = _pulita(dati.model_dump())
    await _codice_libero(campi["codice"])
    id_ = await _aggiungi(BimOntologiaClasse(ente_id=ente_id(), **campi), f"Esiste già la classe {campi['codice']}")
    avvisi = await _conferma("bim_ontologia_classi", id_, "CREA", {"codice": campi["codice"]})
    return await _scheda_ente(id_) | {"avvisi": avvisi}, HTTPStatus.CREATED


def _pulita(d: dict[str, Any]) -> dict[str, Any]:
    """I campi come li vuole l'ontologia (nome esatto della classe IFC, vuoti a null)."""
    try:
        c = O.norma_classe(O.Classe(**{k: v for k, v in d.items() if k != "padre_id"}))
    except ERRORI as e:
        raise _non_valido(e) from e
    return {k: getattr(c, k) for k in d if k != "padre_id"} | {"padre_id": d.get("padre_id") or None}


@bp.patch("/classi-ente/<id_>")
@scrittura
async def modifica_classe(id_: str):
    r, cambi = await _riga_classe(id_), corpo(ClasseModifica).model_dump(exclude_unset=True)
    if cambi.get("padre_id"):
        await _riga_classe(cambi["padre_id"])
    attuali = {k: getattr(r, k) for k in ClasseIn.model_fields}
    for k in ("codice", "nome"):
        if k in cambi and cambi[k] is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il campo «{k}» non può essere vuoto")
    if "classe_ifc" in cambi and not cambi["classe_ifc"] and "tipo_predefinito" not in cambi:
        cambi["tipo_predefinito"] = None  # il tipo predefinito vive con la classe IFC
    campi = _pulita(attuali | cambi)
    if "codice" in cambi:
        await _codice_libero(campi["codice"], id_)
    for k, v in campi.items():
        setattr(r, k, v)
    avvisi = await _conferma("bim_ontologia_classi", id_, "MODIFICA", {"campi": sorted(cambi)})
    return await _scheda_ente(id_) | {"avvisi": avvisi}


@bp.delete("/classi-ente/<id_>")
@scrittura
async def elimina_classe(id_: str):
    r, s = await _riga_classe(id_), db()
    figlie = (await s.scalars(select(BimOntologiaClasse.codice).where(BimOntologiaClasse.padre_id == id_))).all()
    if figlie:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La classe ha {len(figlie)} classi figlie ({', '.join(figlie[:5])}): spostarle o eliminarle prima")
    o = await O.carica(s, ente_id())
    codice = r.codice
    del o.classi[codice]
    o.relazioni = [x for x in o.relazioni if codice not in (x.da, x.a)]
    await O.salva(s, ente_id(), o)
    audit(s, utente(), "bim_ontologia_classi", id_, "ELIMINA", {"codice": codice})
    await s.commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- proprietà e relazioni

@bp.get("/proprieta")
@lettura
async def proprieta():
    s = await _scheda_ente(request.args.get("classe_id", ""))
    return {"classe": s["codice"], "proprieta": s["proprieta"], "ereditate": s["ereditate"]}


def _norma(p: O.Proprieta) -> O.Proprieta:
    try:
        return O.norma_proprieta(p)
    except ERRORI as e:
        raise _non_valido(e) from e


CAMPI_PROPRIETA = ("pset", "nome", "tipo", "unita", "obbligatoria", "valori", "uri")


@bp.post("/proprieta")
@scrittura
async def crea_proprieta():
    dati = corpo(ProprietaIn)
    await _riga_classe(dati.classe_id)
    p = _norma(O.Proprieta(**{k: getattr(dati, k) for k in CAMPI_PROPRIETA}))
    p.id = await _aggiungi(BimOntologiaProprieta(classe_id=dati.classe_id, **{k: getattr(p, k) for k in CAMPI_PROPRIETA}),
                           f"La classe ha già la proprietà {p.pset}.{p.nome}")  # fmt: skip
    await _conferma("bim_ontologia_proprieta", p.id, "CREA", {"pset": p.pset, "nome": p.nome})
    return _proprieta(p), HTTPStatus.CREATED


@bp.patch("/proprieta/<id_>")
@scrittura
async def modifica_proprieta(id_: str):
    r = await _figlio(BimOntologiaProprieta, BimOntologiaProprieta.classe_id, id_, "Proprietà non trovata")
    cambi = corpo(ProprietaModifica).model_dump(exclude_unset=True)
    p = _norma(O.Proprieta(**{k: cambi.get(k, getattr(r, k)) for k in CAMPI_PROPRIETA}, id=id_))
    for k in CAMPI_PROPRIETA:
        setattr(r, k, getattr(p, k))
    await _conferma("bim_ontologia_proprieta", id_, "MODIFICA", {"campi": sorted(cambi)})
    return _proprieta(p)


@bp.delete("/proprieta/<id_>")
@scrittura
async def elimina_proprieta(id_: str):
    r, s = await _figlio(BimOntologiaProprieta, BimOntologiaProprieta.classe_id, id_, "Proprietà non trovata"), db()
    audit(s, utente(), "bim_ontologia_proprieta", id_, "ELIMINA", {"pset": r.pset, "nome": r.nome})
    await s.delete(r)
    await s.commit()
    return nessun_contenuto()


def _tipi(o: O.Ontologia) -> list[dict[str, Any]]:
    altri = sorted({r.tipo for r in o.relazioni} - set(O.RELAZIONI))
    return [{"tipo": t, "nome": n, "inverso": i, "predefinito": True} for t, (n, i) in O.RELAZIONI.items()] + [
        {"tipo": t, "nome": O.nome_relazione(t), "inverso": None, "predefinito": False} for t in altri]  # fmt: skip


@bp.get("/relazioni")
@lettura
async def relazioni():
    o = await O.carica(db(), ente_id())
    return {"relazioni": [_relazione(r) for r in o.relazioni], "tipi": _tipi(o)}


@bp.post("/relazioni")
@scrittura
async def crea_relazione():
    dati = corpo(RelazioneIn)
    da, a = await _riga_classe(dati.da_id), await _riga_classe(dati.a_id)
    esito = {"da": da.codice, "tipo": dati.tipo, "nome": O.nome_relazione(dati.tipo), "a": a.codice}
    id_ = await _aggiungi(BimOntologiaRelazione(da_id=da.id, tipo=dati.tipo, a_id=a.id), "La relazione c'è già")
    await _conferma("bim_ontologia_relazioni", id_, "CREA", esito)
    return esito | {"id": id_}, HTTPStatus.CREATED


@bp.delete("/relazioni/<id_>")
@scrittura
async def elimina_relazione(id_: str):
    r, s = await _figlio(BimOntologiaRelazione, BimOntologiaRelazione.da_id, id_, "Relazione non trovata"), db()
    audit(s, utente(), "bim_ontologia_relazioni", id_, "ELIMINA", {"tipo": r.tipo})
    await s.delete(r)
    await s.commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- scambio e controllo

@bp.get("/esporta")
@scrittura
async def esporta():
    """Il file; gli avvisi (ciò che IDS non può dire) sono nell'intestazione X-Avvisi, JSON codificato per URL."""
    formato, e = request.args.get("formato", "json"), ente()
    o = await O.carica(db(), e.id)
    avvisi: list[str] = []
    try:
        if formato == "json":
            dati, mime = json.dumps(O.a_json(o), ensure_ascii=False, indent=2).encode(), "application/json"
        elif formato == "ttl":
            dati, mime = F.a_turtle(o, f"Ontologia BIM - {e.nome}").encode(), "text/turtle; charset=utf-8"
        elif formato == "ids":
            dati, avvisi = F.a_ids(o, f"Requisiti informativi BIM - {e.nome}")
            mime = "application/xml"
        else:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non previsto: ttl, json o ids")
    except ERRORI as err:
        raise _non_valido(err) from err
    audit(db(), utente(), "bim_ontologia_classi", e.id, "ESPORTA", {"formato": formato})
    await db().commit()
    r = current_app.response_class(dati, content_type=mime)
    r.headers["Content-Disposition"] = f'attachment; filename="ontologia_bim.{formato}"'
    if avvisi:
        # le intestazioni hanno un limite di lunghezza: si mandano i primi, con il numero di quelli esclusi
        primi = avvisi[:15] + ([f"... e altri {len(avvisi) - 15} avvisi"] if len(avvisi) > 15 else [])
        r.headers["X-Avvisi"] = quote(json.dumps(primi, ensure_ascii=False))[:7000]
    return r


@bp.post("/importa")
@scrittura
async def importa():
    """`modo` = aggiungi (predefinito: aggiunge e aggiorna) o sostituisci; `prova` = 1 dice che cosa cambierebbe."""
    f, s = file_caricato("file"), db()
    nome, modo = _nome_file(f.filename), request.form.get("modo", "aggiungi")
    prova = request.form.get("prova") in ("1", "true")
    if modo not in ("aggiungi", "sostituisci"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Modo non previsto: aggiungi o sostituisci")
    try:
        nuova = await asyncio.to_thread(O.da_file, f.read(K.MAX_FILE + 1), nome)
        attuale = await O.carica(s, ente_id())
        tolte = sorted(set(attuale.classi) - set(nuova.classi)) if modo == "sostituisci" else []
        tabella = not nome.lower().endswith((".json", ".ttl"))
        lette = len(nuova.classi)
        unita, conta = O.unisci(attuale, nuova, tabella=tabella and modo == "aggiungi")
        if modo == "sostituisci":
            unita = O.Ontologia({c.codice: c for c in nuova.classi.values()}, nuova.relazioni)
            tolte = sorted(set(attuale.classi) - set(unita.classi))
        avvisi = O.valida(unita) if prova else await O.salva(s, ente_id(), unita)
    except ERRORI as e:
        await s.rollback()
        raise _non_valido(e) from e
    esito = {"prova": prova, "modo": modo, "lette": lette, **conta, "tolte": len(tolte), "classi_tolte": tolte[:100],
             "avvisi": avvisi[:50], "riepilogo": O.riepilogo_ontologia(unita)}  # fmt: skip
    if prova:
        await s.rollback()
        return esito
    audit(s, utente(), "bim_ontologia_classi", ente_id(), "IMPORTA", {"file": nome, "modo": modo, "tolte": len(tolte), **conta})
    await s.commit()
    return esito


class ControllaIn(BaseModel):
    versione_id: str = Field(max_length=36)


@bp.post("/controlla")
@controllo
async def controlla():
    from common.bim import archivio as A
    from common.bim.modelli import PRONTO, BimModello, BimVersione
    from common.percorsi import percorso_ente

    s, id_ = db(), corpo(ControllaIn).versione_id
    riga = (await s.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id == id_, BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))).first()  # fmt: skip
    if riga is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione non trovata")
    v, m = riga
    if v.stato != PRONTO:
        raise ErroreApi(HTTPStatus.CONFLICT, "La versione non è ancora pronta: la conversione non è finita o non è riuscita")
    o = await O.carica(s, ente_id())
    if not o.classi:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'ontologia dell'ente è vuota: aggiungere o importare le classi")
    base, schema, relativo = await percorso_ente(s, ente_id(), "bim"), v.schema_ifc, f"{v.cartella}/{A.INDICE}"
    chi = {"id": v.id, "numero": v.numero, "modello_id": m.id, "titolo": m.titolo}

    def esegui() -> dict[str, Any]:
        # massimo 0: gli elementi si leggono uno alla volta, senza tenere l'indice in memoria
        return O.controlla({"schema": schema, "elementi": (e for _, e in A.CacheIndici(0).elementi(A.dentro(base, relativo)))}, o)

    try:
        return {"versione": chi, **await asyncio.to_thread(esegui)}
    except A.ErroreArchivio as e:
        raise ErroreApi(e.stato, str(e)) from e
