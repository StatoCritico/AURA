"""Computi: quantità dal modello IFC (31/12/2026, progettazione/aura_computi_ifc_chat.md). Tutto sotto /api/v1/contabilita/computi-ifc.

- `/regole`: regole dell'ente (filtri di Esplora, voce, misura, raggruppamento);
- `/modelli`, `/campi`: i modelli pronti e che cosa contengono;
- `/anteprima`, `/applica`: le misure di una versione del modello in un computo in preparazione;
- `/confronto`, `/aggiorna`: che cosa cambia con una versione nuova; si applica solo ciò che si è visto (`firma`);
- `/elementi`, `/dove`: dalla misura all'elemento nel visualizzatore e dall'elemento alle righe dei computi.

Conta il permesso di Contabilità → Computi e SAL («Mostra» legge, «Usa» scrive) e, per leggere i modelli, anche «Mostra» su BIM → Esplora o
Visualizzatore. Le quantità sono quelle scritte nel modello: i conti stanno in common/contabilita/computo_ifc.py."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Literal

from auth.gruppi import richiede_voce, verifica_voce
from deps import audit, db, db_dati_ente, ente_id, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from routers import bim as BIM
from routers.contabilita_bozze import NON_VALIDO, SCHEDA, _bozza, _intera
from sqlalchemy import String, cast, func, select, update
from web import ErroreApi, corpo, limite_righe, nessun_contenuto

from common.bim import archivio as A
from common.bim import esplora as X
from common.bim import modelli as M
from common.contabilita import computo_bozza as B
from common.contabilita import computo_ifc as C
from common.contabilita import computo_origini as O
from common.contabilita.modelli import BozzaComputo, Prezzario, VocePrezzario
from common.contabilita.modelli_origini import RegolaComputo
from common.contabilita.numeri import testo
from common.contabilita.prezzari_lettura import INCIDENZE

bp = Blueprint("computi_ifc", __name__, url_prefix="/api/v1/contabilita/computi-ifc")

VEDE_BIM = ("bim.esplora", "bim.visualizzatore")
MAX_REGOLE = 500
MAX_COMPUTI = 300  # computi letti per trovare un elemento
CAMBIATO = "Il computo è stato salvato da un'altra finestra o da un collega: riaprilo prima di modificarlo"
RIVEDI = "Nel frattempo sono cambiati i dati o le regole: rileggi le differenze prima di confermare"

for _tipo in (C.RegolaNonValida, X.RicercaNonValida, B.BozzaNonValida):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, NON_VALIDO))
bp.register_error_handler(A.ErroreArchivio, BIM.errore_archivio)


class Filtro(BaseModel):
    campo: str = Field(max_length=300)
    op: Literal[X.OPERATORI] = "="
    valore: str | float | int | bool | None = None


class MisuraIn(BaseModel):
    tipo: Literal["quantita", "conteggio"] = "quantita"
    campo: str | None = Field(None, max_length=300)
    grandezza: str | None = Field(None, max_length=20)
    fattore: str | None = Field(None, max_length=60)
    fattore_um: str | None = Field(None, max_length=10)
    percentuale: str | None = Field(None, max_length=30)
    detrazione: bool = False


class RegolaIn(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    filtri: list[Filtro] = Field(min_length=1, max_length=20)
    modo: Literal["tutti", "uno"] = "tutti"
    misura: MisuraIn
    raggruppa: Literal["elemento", "piano", "tipo"] = "elemento"
    categoria: str | None = Field(None, max_length=255)
    voce_id: int | None = None  # prezzari_voci.id: codice, testo e unità li rilegge l'API; in una modifica, vuoto: resta la voce di prima
    note: str | None = Field(None, max_length=2000)
    versione: int | None = None  # per la modifica


class Scelta(BaseModel):
    bozza_id: str = Field(max_length=36)
    versione: str = Field(max_length=36)  # bim_versioni.id
    regole: list[str] = Field(default_factory=list, max_length=MAX_REGOLE)  # vuoto: tutte
    versione_bozza: int | None = None
    firma: str | None = Field(None, max_length=64)


class Elementi(BaseModel):
    versione: str = Field(max_length=36)
    guid: list[str] = Field(min_length=1, max_length=O.MAX_ELEMENTI)


# ------------------------------------------------------------------ regole


def _regola(r: RegolaComputo) -> dict[str, Any]:
    return {k: getattr(r, k) for k in ("id", "nome", "filtri", "modo", "misura", "raggruppa", "categoria", "prezzario_id", "voce_codice", "voce_descrizione",
                                       "voce_um", "versione", "note", "creato_da")} | {"modificata_il": r.updated_at.isoformat() if r.updated_at else None}  # fmt: skip


async def _regole(ids: list[str] | None = None) -> list[RegolaComputo]:
    q = select(RegolaComputo).where(RegolaComputo.ente_id == ente_id(), RegolaComputo.eliminato_il.is_(None))
    if ids:
        q = q.where(RegolaComputo.id.in_(ids))
    return list((await db().scalars(q.order_by(RegolaComputo.nome, RegolaComputo.id).limit(MAX_REGOLE))).all())


async def _voce(voce_id: int | None, prima: RegolaComputo | None) -> dict[str, Any]:
    if voce_id is None and prima is not None:
        return {k: getattr(prima, k) for k in ("prezzario_id", "voce_codice", "voce_chiave", "voce_descrizione", "voce_um")}
    v = (await db().scalars(select(VocePrezzario).join(Prezzario, Prezzario.id == VocePrezzario.prezzario_id).where(
        VocePrezzario.id == voce_id, Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None)))).first()  # fmt: skip
    if v is None:
        raise ErroreApi(NON_VALIDO, "Scegli la voce da un prezzario dell'ente")
    return {"prezzario_id": v.prezzario_id, "voce_codice": v.codice, "voce_chiave": v.chiave, "voce_descrizione": (v.descrizione or "")[:500], "voce_um": v.um}


async def _valori(m: RegolaIn, prima: RegolaComputo | None = None) -> dict[str, Any]:
    valori = {"nome": m.nome.strip(), "filtri": [f.model_dump() for f in m.filtri], "modo": m.modo, "misura": m.misura.model_dump(exclude_none=True),
              "raggruppa": m.raggruppa, "categoria": (m.categoria or "").strip() or None, "note": (m.note or "").strip() or None, **await _voce(m.voce_id, prima)}  # fmt: skip
    C.controlla(C.Regola.da(valori | {"id": "nuova"})).scala(valori["voce_um"])
    return valori


@bp.get("/regole")
@richiede_voce(SCHEDA, "mostra")
async def regole():
    return {"regole": [_regola(r) for r in await _regole()], "grandezze": C.GRANDEZZE, "raggruppa": C.RAGGRUPPA, "fattori": list(C.FATTORI), "operatori": list(X.OPERATORI)}


@bp.post("/regole")
@richiede_voce(SCHEDA, "usa")
async def nuova_regola():
    m = corpo(RegolaIn)
    if (await db().scalar(select(func.count()).select_from(RegolaComputo).where(RegolaComputo.ente_id == ente_id(), RegolaComputo.eliminato_il.is_(None)))) >= MAX_REGOLE:
        raise ErroreApi(NON_VALIDO, f"Le regole sono già {MAX_REGOLE}: elimina quelle che non servono")
    r = RegolaComputo(ente_id=ente_id(), versione=1, creato_da=utente().username, **await _valori(m))
    db().add(r)
    await db().flush()
    audit(db(), utente(), "contab_computi_regole", r.id, "CREATA", {"nome": r.nome, "voce": r.voce_codice})
    await db().commit()
    await db().refresh(r)
    return _regola(r), HTTPStatus.CREATED


async def _una_regola(id_: str) -> RegolaComputo:
    r = await db().get(RegolaComputo, id_)
    if r is None or r.ente_id != ente_id() or r.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Regola non trovata")
    return r


@bp.put("/regole/<regola_id>")
@richiede_voce(SCHEDA, "usa")
async def salva_regola(regola_id: str):
    r, m = await _una_regola(regola_id), corpo(RegolaIn)
    fatto = await db().execute(update(RegolaComputo).where(RegolaComputo.id == r.id, RegolaComputo.versione == (m.versione or 0)).values(
        **await _valori(m, r), versione=RegolaComputo.versione + 1, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not fatto.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "La regola è stata cambiata da un collega: riaprila prima di modificarla")
    audit(db(), utente(), "contab_computi_regole", r.id, "MODIFICATA", {"nome": m.nome})
    await db().commit()
    await db().refresh(r)
    return _regola(r)


@bp.delete("/regole/<regola_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_regola(regola_id: str):
    r = await _una_regola(regola_id)
    r.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_computi_regole", r.id, "ELIMINATA", {"nome": r.nome})
    await db().commit()
    return nessun_contenuto()


# ------------------------------------------------------------------ modelli


@bp.get("/modelli")
@richiede_voce(SCHEDA, "mostra")
async def modelli():
    """I modelli con una versione pronta; prima quelli del contratto del computo. Con `bozza_id` anche quali il computo usa già."""
    await verifica_voce(VEDE_BIM, "mostra")
    b = await _bozza(request.args["bozza_id"]) if request.args.get("bozza_id") else None
    righe = (await db().execute(select(M.BimModello, M.BimVersione).join(M.BimVersione, M.BimVersione.modello_id == M.BimModello.id).where(
        M.BimModello.ente_id == ente_id(), M.BimModello.eliminato_il.is_(None), M.BimVersione.stato == M.PRONTO)
        .order_by(M.BimModello.titolo, M.BimModello.id, M.BimVersione.numero.desc()))).all()  # fmt: skip
    usate = await asyncio.to_thread(O.fonti, b.dati, O.IFC) if b else {}
    sedi = await _sedi({m.sede_id for m, _ in righe} - {None})
    out: dict[str, dict[str, Any]] = {}
    for m, v in righe:
        x = out.setdefault(m.id, {"id": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "fase": m.fase, "sede": (sedi.get(m.sede_id) or {}).get("codice"),
                                  "del_contratto": bool(b and b.contratto_id and b.contratto_id == m.contratto_id), "versioni": [], "righe": 0, "versioni_usate": []})  # fmt: skip
        x["versioni"].append({"id": v.id, "numero": v.numero, "nome_file": v.nome_file, "convertita_il": v.convertito_il.isoformat() if v.convertito_il else None,
                              "elementi": (v.statistiche or {}).get("elementi")})  # fmt: skip
        if n := usate.get(v.id):
            x["righe"] += n
            x["versioni_usate"].append(v.numero)
    return {"modelli": sorted(out.values(), key=lambda x: (not x["righe"], not x["del_contratto"], x["titolo"].casefold()))}


async def _sedi(ids: set[int]) -> dict[int, dict[str, Any]]:
    if not ids or (dbn := db_dati_ente()) is None:
        return {}
    from common.dati_ente.modelli import Sede

    return {i: {"id": i, "codice": c, "nome": n} for i, c, n in (await dbn.execute(select(Sede.id, Sede.codice, Sede.denominazione).where(Sede.id.in_(ids)))).all()}


async def _percorso(versione: str) -> tuple[M.BimVersione, Any]:
    await verifica_voce(VEDE_BIM, "mostra")
    v = await BIM._versione(versione, pronta=True)
    return v, await BIM._file_versione(v, A.INDICE)


@bp.get("/campi")
@richiede_voce(SCHEDA, "mostra")
async def campi():
    """Classi, piani, materiali, proprietà e quantità di una versione; di ogni quantità la grandezza (`certa` se è un nome dello standard)."""
    _, percorso = await _percorso(request.args.get("versione") or "")
    await BIM._libera()
    r = await asyncio.to_thread(lambda: X.campi(BIM._indici().elementi(percorso)))
    r["quantita"] = [dict(zip(("nome", "grandezza", "certa"), (q, *C.grandezza_campo(q)), strict=True)) for q in r["quantita"]]
    return r


# ------------------------------------------------------------------ anteprima e applicazione


async def _voci(regole_: list[RegolaComputo], prezzario_id: str) -> dict[str, dict[str, Any] | None]:
    """La voce di ogni regola nel prezzario del computo, ritrovata con il codice senza edizione. Due voci con la stessa chiave: nessuna."""
    chiavi = {r.voce_chiave for r in regole_}
    trovate: dict[str, list[VocePrezzario]] = {}
    for v in (await db().scalars(select(VocePrezzario).where(VocePrezzario.prezzario_id == prezzario_id, VocePrezzario.chiave.in_(chiavi)))).all() if chiavi else []:
        trovate.setdefault(v.chiave, []).append(v)
    out: dict[str, dict[str, Any] | None] = {}
    for r in regole_:
        stesse = trovate.get(r.voce_chiave) or []
        v = next((x for x in stesse if x.codice == r.voce_codice), stesse[0] if len(stesse) == 1 else None)
        out[r.id] = None if v is None else {
            "voce_id": v.id, "codice": v.codice, "descrizione": v.descrizione, "descrizione_ridotta": v.descrizione_ridotta, "um": v.um, "prezzo": testo(v.prezzo),
            "incidenze": {k: testo(getattr(v, k)) for k in INCIDENZE}, "capitolo": v.capitolo}  # fmt: skip
    return out


async def _calcola(s: Scelta) -> tuple[BozzaComputo, M.BimVersione, C.Lettura, dict[str, dict[str, Any] | None]]:
    b, (v, percorso) = await _bozza(s.bozza_id), await _percorso(s.versione)
    righe = await _regole(s.regole)
    if not righe or s.regole and len(righe) != len(set(s.regole)):
        raise ErroreApi(NON_VALIDO, "Prima scrivi almeno una regola" if not s.regole else "Una delle regole scelte non c'è più: riapri l'elenco")
    voci = await _voci(righe, b.prezzario_id)
    da_leggere = [C.Regola.da(_regola(r)) for r in righe]
    await BIM._libera()  # un modello grande si legge in qualche secondo: niente transazioni aperte
    return b, v, await asyncio.to_thread(lambda: C.leggi(da_leggere, BIM._indici().elementi(percorso))), voci


async def _versioni_del_modello(modello_id: str) -> set[str]:
    return set((await db().scalars(select(M.BimVersione.id).where(M.BimVersione.modello_id == modello_id, M.BimVersione.ente_id == ente_id()))).all())


async def _limite(visibili: int) -> int:
    """Le righe intere sono per chi scarica: serve «Usa»."""
    n = limite_righe(visibili)
    if n != visibili:
        await verifica_voce(SCHEDA, "usa")
    return n


@bp.post("/anteprima")
@richiede_voce(SCHEDA, "mostra")
async def anteprima():
    """Che cosa prendono le regole: quantità, elementi senza quantità, presi due volte, non presi. Non salva nulla. Con `?righe=tutte` (chi
    scarica) gli elenchi sono interi."""
    s, limite = corpo(Scelta), await _limite(C.MOSTRATI)
    b, v, lettura, voci = await _calcola(s)
    r = await asyncio.to_thread(C.anteprima, lettura, voci, v.id, limite)
    usate = {o.get("regola") for _, _, _, o in O.con_origine(b.dati) if o["tipo"] == O.IFC and o.get("versione") in await _versioni_del_modello(v.modello_id)}
    for x in r["regole"]:
        x["gia_nel_computo"] = x["id"] in usate
    return {**r, "versione_bozza": b.versione}


async def salva(b: BozzaComputo, versione: int | None, dati: dict[str, Any], azione: str, dettagli: dict[str, Any]) -> BozzaComputo:
    """Salva i dati della bozza se nessuno l'ha cambiata (409). La usano anche le piante e la Chat AI."""
    doc = await asyncio.to_thread(B.documento, dati, b.oggetto or b.titolo)
    r = await db().execute(update(BozzaComputo).where(BozzaComputo.id == b.id, BozzaComputo.versione == (versione or 0), BozzaComputo.eliminato_il.is_(None)).values(
        dati=dati, totale=doc.totale(), versione=BozzaComputo.versione + 1, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO)
    audit(db(), utente(), "contab_bozze", b.id, azione, dettagli | {"totale": testo(doc.totale())})
    await db().commit()
    await db().refresh(b)
    return b


@bp.post("/applica")
@richiede_voce(SCHEDA, "usa")
async def applica():
    """Mette nel computo le misure delle regole scelte (`regole` obbligatorio), con la loro origine."""
    s = corpo(Scelta)
    if not s.regole:
        raise ErroreApi(NON_VALIDO, "Scegli le regole da applicare")
    b, v, lettura, voci = await _calcola(s)
    if b.versione != s.versione_bozza:
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO)
    dati = await asyncio.to_thread(C.applica, b.dati, lettura, voci, v.id, v.modello_id, await _versioni_del_modello(v.modello_id))
    return await _intera(await salva(b, s.versione_bozza, dati, "MISURE_DA_IFC", {"versione_modello": v.id, "regole": len(s.regole)}))


# ------------------------------------------------------------------ aggiornamento


async def _confronto(s: Scelta) -> tuple[BozzaComputo, M.BimVersione, O.Confronto, list[str]]:
    b, (v, percorso) = await _bozza(s.bozza_id), await _percorso(s.versione)
    versioni = await _versioni_del_modello(v.modello_id)
    usate = {o.get("regola") for _, _, _, o in O.con_origine(b.dati) if o["tipo"] == O.IFC and o.get("versione") in versioni} - {None}
    if not usate:
        raise ErroreApi(NON_VALIDO, "Il computo non ha misure di questo modello")
    definizioni = {r.id: C.Regola.da(_regola(r)) for r in await _regole(sorted(usate))}
    avvisi = []
    for x in C.registro(b.dati):  # una regola eliminata resta com'era quando si è applicata
        if x["regola"] in usate - definizioni.keys() and x.get("modello") == v.modello_id and x.get("definizione"):
            definizioni[x["regola"]] = C.Regola.da(x["definizione"])
            avvisi.append(f"La regola «{x['definizione'].get('nome')}» è stata eliminata: si usa com'era")
    dati = b.dati
    await BIM._libera()
    lettura = await asyncio.to_thread(lambda: C.leggi(list(definizioni.values()), BIM._indici().elementi(percorso)))
    c, altri = await asyncio.to_thread(C.aggiorna, dati, lettura, v.id, v.modello_id, versioni)
    return b, v, c, avvisi + altri


@bp.post("/confronto")
@richiede_voce(SCHEDA, "mostra")
async def confronto():
    """Che cosa cambia nel computo con questa versione del modello. Non salva nulla."""
    limite = await _limite(O.MAX_RIGHE)
    b, v, c, avvisi = await _confronto(corpo(Scelta))
    return {**await asyncio.to_thread(c.json, limite), "avvisi": avvisi, "versione_bozza": b.versione, "numero": v.numero}


@bp.post("/aggiorna")
@richiede_voce(SCHEDA, "usa")
async def aggiorna():
    """Applica il confronto confermato (`firma`): se nel frattempo il risultato è cambiato, 409. Le righe corrette a mano restano."""
    s = corpo(Scelta)
    b, v, c, _ = await _confronto(s)
    if b.versione != s.versione_bozza:
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO)
    if c.firma != s.firma:
        raise ErroreApi(HTTPStatus.CONFLICT, RIVEDI)
    conteggi = {k: n for k, n in c.conteggi.items() if n}
    return await _intera(await salva(b, s.versione_bozza, c.dati, "AGGIORNATA_DA_IFC", {"versione_modello": v.id, **conteggi}))


# ------------------------------------------------------------------ dalla misura all'elemento e viceversa


@bp.post("/elementi")
@richiede_voce(SCHEDA, "mostra")
async def elementi():
    """Ciò che serve al visualizzatore BIM per aprire gli elementi di una misura."""
    await verifica_voce("bim.visualizzatore", "mostra")
    s = corpo(Elementi)
    v = await BIM._versione(s.versione, pronta=True)
    m = await BIM._modello(v.modello_id)
    sede = (await _sedi({m.sede_id} - {None})).get(m.sede_id)
    if sede is None:
        raise ErroreApi(NON_VALIDO, f"Il modello «{m.titolo}» non ha una sede: assegnala in BIM → Modelli, il visualizzatore si apre da lì")
    return {"sede": sede, "modelli": [{"versione": v.id, "modello": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "numero": v.numero}],
            "elementi": [{"versione": v.id, "guid": g} for g in dict.fromkeys(s.guid)]}  # fmt: skip


@bp.get("/dove")
@richiede_voce(SCHEDA, "mostra")
async def dove():
    """Le righe dei computi in preparazione che vengono da un elemento del modello (`guid`)."""
    await verifica_voce(VEDE_BIM, "mostra")
    guid = (request.args.get("guid") or "").strip()
    if not guid.replace("_", "").replace("$", "").isalnum() or len(guid) > 64:
        raise ErroreApi(NON_VALIDO, "GUID non valido")
    P = BozzaComputo
    righe = (await db().scalars(select(P).where(P.ente_id == ente_id(), P.eliminato_il.is_(None), cast(P.dati, String).contains(guid, autoescape=True))
                                .order_by(P.updated_at.desc()).limit(MAX_COMPUTI))).all()  # fmt: skip

    def cerca() -> list[dict[str, Any]]:
        out = []
        for b in righe:
            for i, _, m, o in O.con_origine(b.dati):
                if o["tipo"] == O.IFC and guid in O.elementi(o):
                    v = b.dati["voci"][i]
                    out.append({"computo": b.titolo, "bozza_id": b.id, "voce": i + 1, "codice": v.get("codice"), "descrizione": v["descrizione"], "um": v.get("um"),
                                "misura": m.get("descrizione"), "formula": O.formula_di(m), "a_mano": O.corretta(m)})  # fmt: skip
        return out

    return {"righe": await asyncio.to_thread(cerca)}
