"""BIM: correzione dei dati di un IFC da Excel (31/12/2026, progettazione/aura_bim_correzioni_piante.md). Tutto sotto /api/v1/bim/correzioni.

- `POST ""` da una versione e da un filtro di Esplora (o da un elenco di GUID); `POST /da-codici` dagli elementi con il codice mancante o
  errato; il worker legge i dati veri dall'IFC
- `GET ""`, `GET|DELETE /<id>`, `POST /<id>/riprova`
- `GET|POST /<id>/excel`: il foglio da compilare; ricaricarlo dà l'anteprima
- `GET /<id>/righe`, `GET /<id>/righe/esporta`: che cosa cambia, cella per cella
- `POST /<id>/conferma`: il worker scrive l'IFC corretto e crea una versione nuova

«Mostra» legge; esportare, ricaricare e confermare chiedono «Usa» su Modelli, perché il risultato è una versione nuova."""

from __future__ import annotations

import asyncio
import uuid
from http import HTTPStatus
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select, update

from common.bim import archivio as A
from common.bim import codici as CO
from common.bim import codici_controllo as CC
from common.bim import correzioni as K
from common.bim import esplora as E
from common.bim import verifiche as V
from common.bim.modelli import ERRORE, IN_CODA, IN_CORSO, PRONTO, BimModello, BimVersione, adesso
from common.bim.modelli_correzioni import ANTEPRIMA, FATTA, LETTURA, SCRITTURA, BimCorrezione
from common.dati_ente.modelli import Sede
from deps import audit, db, ente_id, utente
from routers import bim as B
from web import ErroreApi, allegato, allegato_foglio, corpo, file_caricato, nessun_contenuto

bp = Blueprint("bim_correzioni", __name__, url_prefix="/api/v1/bim/correzioni")
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)
for _tipo in (K.CorrezioneNonValida, E.RicercaNonValida, V.VerificaNonValida):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

SCHEDA = "modelli"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_EXCEL = 20 * 1024 * 1024
CAMPI = ("id", "modello_id", "versione_id", "titolo", "origine", "richiesta", "elementi", "fase", "nome_file", "riepilogo", "svuota", "nota",
         "versione_nuova_id", "esito", "revisione", "stato", "errore", "creato_da", "creato_il", "confermato_da", "confermato_il", "aggiornato_il")  # fmt: skip
Nota = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


def _no(messaggio: str, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


class ColonnaIn(BaseModel):
    attributo: str | None = None
    pset: str | None = Field(default=None, max_length=300)
    nome: str | None = Field(default=None, max_length=300)
    tipo: str | None = None


class CorrezioneIn(BaseModel):
    versione_id: str = Field(max_length=36)
    titolo: B.Titolo | None = None
    filtri: list[B.FiltroIn] = Field(default_factory=list, max_length=30)
    modo: Literal["tutti", "uno"] = "tutti"
    guid: list[Annotated[str, StringConstraints(max_length=36)]] | None = Field(default=None, min_length=1, max_length=K.MAX_ELEMENTI)  # solo questi, fra i trovati
    colonne: list[ColonnaIn] = Field(default_factory=list, max_length=K.MAX_COLONNE)
    campi: list[str] = Field(default_factory=list, max_length=K.MAX_COLONNE)  # colonne scritte come i campi di Esplora


class DaCodiciIn(BaseModel):
    versione_id: str = Field(max_length=36)
    titolo: B.Titolo | None = None
    controlli: list[Literal["mancante", "formato", "doppio", "sede", "piano", "categoria"]] = Field(default=["mancante", "formato"], min_length=1)
    tipo: Literal["locali", "asset"] | None = None


class ConfermaIn(BaseModel):
    revisione: int
    svuota: bool = False
    nota: Nota | None = None


async def _correzione(id_: str) -> BimCorrezione:
    c = await db().scalar(select(BimCorrezione).join(BimModello, BimModello.id == BimCorrezione.modello_id).where(
        BimCorrezione.id == id_, BimCorrezione.ente_id == ente_id(), BimCorrezione.eliminato_il.is_(None), BimModello.eliminato_il.is_(None)))  # fmt: skip
    if c is None:
        raise _no("Correzione non trovata", HTTPStatus.NOT_FOUND)
    return c


async def _out(righe: list[BimCorrezione]) -> list[dict[str, Any]]:
    ids = {c.versione_id for c in righe} | {c.versione_nuova_id for c in righe if c.versione_nuova_id}
    numeri = dict((await db().execute(select(BimVersione.id, BimVersione.numero).where(BimVersione.id.in_(ids)))).all()) if ids else {}
    modelli = {m.id: m for m in (await db().scalars(select(BimModello).where(BimModello.id.in_({c.modello_id for c in righe})))).all()} if righe else {}
    ultime = dict((await db().execute(select(BimVersione.modello_id, func.max(BimVersione.numero)).where(BimVersione.modello_id.in_(modelli), BimVersione.stato != ERRORE)
                                      .group_by(BimVersione.modello_id))).all()) if modelli else {}  # fmt: skip
    return [{**{k: B._iso(getattr(c, k)) for k in CAMPI}, "modello": modelli[c.modello_id].titolo, "sede_id": modelli[c.modello_id].sede_id,
             "numero": numeri.get(c.versione_id), "numero_nuovo": numeri.get(c.versione_nuova_id),
             "superata": c.fase != FATTA and ultime.get(c.modello_id) != numeri.get(c.versione_id)} for c in righe]  # fmt: skip


async def _ultima(v: BimVersione) -> None:
    """Si corregge solo l'ultima versione (quelle non convertite non contano): da una vecchia si perderebbero le modifiche venute dopo."""
    ultimo = await db().scalar(select(func.max(BimVersione.numero)).where(BimVersione.modello_id == v.modello_id, BimVersione.stato != ERRORE))
    if (ultimo or 0) > v.numero:
        raise _no(f"Il modello è alla versione {ultimo}: si corregge quella, non la {v.numero}", HTTPStatus.CONFLICT)


async def _crea(v: BimVersione, m: BimModello, titolo: str, origine: str, colonne: list[dict[str, Any]], elementi: list[dict[str, Any]], richiesta: dict[str, Any]) -> BimCorrezione:
    base = await B._base(True)
    id_ = str(uuid.uuid4())
    c = BimCorrezione(id=id_, ente_id=ente_id(), modello_id=m.id, versione_id=v.id, titolo=titolo[:255], origine=origine, richiesta={**richiesta, "colonne": colonne},
                      elementi=len(elementi), cartella=K.cartella_di(id_), fase=LETTURA, stato=IN_CODA, revisione=1, creato_da=utente().username, creato_il=adesso())  # fmt: skip
    await B._libera()
    await asyncio.to_thread(K.salva_json, base, c.cartella, K.RICHIESTA, elementi)
    db().add(c)
    audit(db(), utente(), "bim_correzione", c.id, "CREAZIONE", {"modello": m.titolo, "versione": v.numero, "elementi": len(elementi), "colonne": [K.titolo(x) for x in colonne]})
    await db().commit()
    return c


def _troppi(n: int) -> None:
    if n > K.MAX_ELEMENTI:
        raise _no(f"Sono {n} elementi, al massimo {K.MAX_ELEMENTI} per volta: restringere la ricerca")


@bp.post("")
@B._voce("usa", SCHEDA)
async def nuova():
    dati = corpo(CorrezioneIn)
    v = await B._versione(dati.versione_id, pronta=True)
    m = await B._modello(v.modello_id)
    await _ultima(v)
    percorso = await B._file_versione(v, A.INDICE)
    filtri = [f.model_dump() for f in dati.filtri]
    E.filtro(filtri, dati.modo)  # subito gli errori del filtro
    await B._libera()
    soli = set(dati.guid) if dati.guid else None

    def trova() -> tuple[list[dict[str, Any]], int, set[str]]:
        fuori, senza, gruppi = {}, 0, set()
        for _, e, piani in E.trova([(v.id, B._indici().elementi(percorso))], filtri, dati.modo):
            gruppi |= (e.get("pset") or {}).keys()
            if not e.get("guid"):
                senza += 1
            elif soli is None or e["guid"] in soli:
                fuori[e["guid"]] = {"guid": e["guid"], "classe": e.get("classe"), "nome": e.get("nome"), "piano": E._cella(E.valori(e, "piano", piani))}
        return list(fuori.values()), senza, gruppi

    elementi, senza, gruppi = await asyncio.to_thread(trova)
    if not elementi:
        raise _no("Nessun elemento da correggere con questa ricerca" + (f": {senza} elementi non hanno il GUID, che serve per riconoscerli" if senza else ""))
    _troppi(len(elementi))
    colonne = K.norma_colonne([c.model_dump() for c in dati.colonne] + [x for x in (K.da_campo(f, gruppi) for f in dati.campi) if x])
    c = await _crea(v, m, dati.titolo or f"{m.titolo} (v{v.numero})", "filtro", colonne, elementi, {"filtri": filtri, "modo": dati.modo, "senza_guid": senza})
    return (await _out([c]))[0], HTTPStatus.CREATED


@bp.post("/da-codici")
@B._voce("usa", SCHEDA)
async def da_codici():
    """Gli elementi il cui codice di locale o di asset manca o è sbagliato, con la colonna dove sta il codice e il problema trovato."""
    dati = corpo(DaCodiciIn)
    v = await B._versione(dati.versione_id, pronta=True)
    m = await B._modello(v.modello_id)
    await _ultima(v)
    config, categorie = await CC.configurazione_usabile(db(), ente_id()), await CC.categorie(db(), ente_id())
    sede = await B._leggi_dati(Sede, m.sede_id, "Sede")
    scelti, altri = await CC.pronti(db(), ente_id(), m.sede_id, [v.id]) if m.sede_id else ([(m, v)], [])
    base = await B._base()
    await B._libera()

    def cerca() -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        leggi = lambda x: CC.da_leggere(base, x, B._indici().elementi)  # noqa: E731
        _, esiti = CO.controlla(config, categorie, leggi(scelti), leggi(altri), sede.codice if sede is not None else None)
        voluti = {CO.CONTROLLI[k] for k in dati.controlli}
        problemi: dict[str, list[str]] = {}
        for x in esiti:
            if x["tipo"] in voluti and x.get("guid"):
                problemi.setdefault(x["guid"], []).append(f"{x['tipo']}: {x['motivo']}")
        colonne, elementi, fuori = [], {}, 0
        for x in CO.scorri(config, leggi(scelti), dati.tipo):
            g = x.e.get("guid")
            if g not in problemi or g in elementi:
                continue
            colonna = K.da_campo(x.regola["campo"], (x.e.get("pset") or {}).keys())
            if colonna is None:
                fuori += 1
                continue
            if colonna not in colonne:
                colonne.append(colonna)
            prima = "; il codice è la prima parola" if x.regola["parte"] == "prima_parola" else ""
            elementi[g] = {"guid": g, "classe": x.classe, "nome": x.e.get("nome"), "piano": x.piano, "problema": "; ".join(problemi[g]) + prima}
        return colonne, list(elementi.values()), fuori

    colonne, elementi, fuori = await asyncio.to_thread(cerca)
    if not elementi:
        raise _no("I codici da correggere stanno in un dato che da qui non si modifica (per esempio il nome del tipo)" if fuori else
                  "Nessun elemento con questi problemi: i codici di questo modello sono a posto", HTTPStatus.CONFLICT)  # fmt: skip
    _troppi(len(elementi))
    c = await _crea(v, m, dati.titolo or f"Codici: {m.titolo} (v{v.numero})", "codici", K.norma_colonne(colonne), elementi, {"controlli": dati.controlli, "non_modificabili": fuori})
    return (await _out([c]))[0], HTTPStatus.CREATED


@bp.get("")
@B._voce("mostra")
async def elenco():
    """?sede_id=&modello_id=&versione_id="""
    q = select(BimCorrezione).join(BimModello, BimModello.id == BimCorrezione.modello_id).where(
        BimCorrezione.ente_id == ente_id(), BimCorrezione.eliminato_il.is_(None), BimModello.eliminato_il.is_(None))  # fmt: skip
    if (n := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimModello.sede_id == n)
    for campo in ("modello_id", "versione_id"):
        if x := request.args.get(campo):
            q = q.where(getattr(BimCorrezione, campo) == x)
    return await _out(list((await db().scalars(q.order_by(BimCorrezione.creato_il.desc()).limit(500))).all()))


@bp.get("/<id_>")
@B._voce("mostra")
async def leggi(id_: str):
    return (await _out([await _correzione(id_)]))[0]


@bp.delete("/<id_>")
@B._voce("usa", SCHEDA)
async def elimina(id_: str):
    """La versione già creata resta."""
    c = await _correzione(id_)
    c.eliminato_il = adesso()
    audit(db(), utente(), "bim_correzione", c.id, "ELIMINAZIONE", {"titolo": c.titolo})
    await db().commit()
    return nessun_contenuto()


def _aperta(c: BimCorrezione) -> None:
    """L'Excel è pronto e la versione nuova non è ancora stata chiesta (o non è riuscita)."""
    if c.fase == FATTA:
        raise _no("Questa correzione è già diventata una versione nuova: per altre modifiche cominciarne un'altra", HTTPStatus.CONFLICT)
    if c.fase == LETTURA:
        raise _no(c.errore if c.stato == ERRORE and c.errore else "AURA sta ancora leggendo i dati dal modello: riprovare fra poco", HTTPStatus.CONFLICT)
    if c.stato in (IN_CODA, IN_CORSO):
        raise _no("La versione nuova è in preparazione: attendere", HTTPStatus.CONFLICT)


@bp.get("/<id_>/excel")
@B._voce("usa", SCHEDA)
async def scarica(id_: str):
    c = await _correzione(id_)
    if c.fase == LETTURA:
        _aperta(c)
    v = await db().get(BimVersione, c.versione_id)
    base = await B._base()
    await B._libera()
    contenuto = await asyncio.to_thread(lambda: K.scrivi_excel(
        K.leggi_json(base, c.cartella, K.RICHIESTA), c.richiesta["colonne"], K.leggi_json(base, c.cartella, K.LETTURA), f"{c.titolo} – versione {v.numero}"))  # fmt: skip
    return allegato(contenuto, XLSX, f"correzioni_v{v.numero}.xlsx")


@bp.post("/<id_>/excel")
@B._voce("usa", SCHEDA)
async def ricarica(id_: str):
    """L'Excel compilato (campo `file`): si confronta con i dati letti e si salva l'anteprima. Non scrive niente nel modello."""
    c = await _correzione(id_)
    _aperta(c)
    file = file_caricato()
    contenuto = file.read(MAX_EXCEL + 1)
    if len(contenuto) > MAX_EXCEL:
        raise _no("File troppo grande: al massimo 20 MB", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    nome = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1][-255:]
    if not nome.lower().endswith((".xlsx", ".ods")):
        raise _no("Serve il file Excel (.xlsx) scaricato da questa correzione, anche salvato in .ods")
    prima, base = c.revisione, await B._base(True)
    await B._libera()

    def confronta() -> dict[str, Any]:
        riepilogo, righe = K.confronta_foglio(contenuto, nome, K.leggi_json(base, c.cartella, K.RICHIESTA), c.richiesta["colonne"], K.leggi_json(base, c.cartella, K.LETTURA))
        riepilogo["file"] = f"anteprima-{uuid.uuid4().hex}.json.gz"  # due caricamenti insieme non si mescolano
        K.salva_json(base, c.cartella, riepilogo["file"], righe)
        return riepilogo

    riepilogo = await asyncio.to_thread(confronta)
    await _passa(c, prima, fase=ANTEPRIMA, stato=PRONTO, errore=None, nome_file=nome, riepilogo=riepilogo)
    audit(db(), utente(), "bim_correzione", c.id, "ANTEPRIMA", {"file": nome, "cambiano": riepilogo["cambiano"], "errori": riepilogo["errori"]})
    await db().commit()
    await db().refresh(c)
    return (await _out([c]))[0]


async def _passa(c: BimCorrezione, revisione: int, **valori) -> None:
    """Aggiorna solo se intanto nessun altro l'ha cambiata e il worker non ci sta lavorando."""
    r = await db().execute(update(BimCorrezione).where(BimCorrezione.id == c.id, BimCorrezione.revisione == revisione, BimCorrezione.stato != IN_CORSO).values(
        revisione=BimCorrezione.revisione + 1, **valori).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        await db().rollback()
        raise _no("Intanto un altro utente ha cambiato questa correzione: riaprirla e controllare di nuovo", HTTPStatus.CONFLICT)


async def _righe(c: BimCorrezione) -> list[dict[str, Any]]:
    if c.riepilogo is None:
        raise _no("L'Excel compilato non è ancora stato ricaricato", HTTPStatus.CONFLICT)
    base = await B._base()
    await B._libera()
    return await asyncio.to_thread(K.leggi_json, base, c.cartella, c.riepilogo["file"])


@bp.get("/<id_>/righe")
@B._voce("mostra")
async def righe(id_: str):
    """?esito=cambia|svuota|errore&q=&pagina=1&per_pagina=100"""
    trovate = _filtra(await _righe(await _correzione(id_)))
    pagina, per = max(1, request.args.get("pagina", 1, type=int)), min(1000, max(1, request.args.get("per_pagina", 100, type=int)))
    return {"totale": len(trovate), "pagina": pagina, "per_pagina": per, "righe": trovate[(pagina - 1) * per : pagina * per]}


def _filtra(tutte: list[dict[str, Any]]) -> list[dict[str, Any]]:
    esito, testo = request.args.get("esito"), (request.args.get("q") or "").strip().casefold()
    return [r for r in tutte if (not esito or r["esito"] == esito) and (not testo or testo in f"{r['elemento'] or ''} {r['guid']} {r['campo']} {r['classe'] or ''}".casefold())]


@bp.get("/<id_>/righe/esporta")
@B._voce("usa", SCHEDA)
async def esporta_righe(id_: str):
    nomi = {K.CAMBIA: "cambia", K.SVUOTA: "cella svuotata", K.ERRORE: "non si applica"}
    dati = _filtra(await _righe(await _correzione(id_)))
    return allegato_foglio(["GUID", "Classe", "Elemento", "Piano", "Dato", "Prima", "Dopo", "Esito", "Nota"], [
        [r["guid"], r["classe"], r["elemento"], r.get("piano"), r["campo"], K._cella(r["prima"]), K._cella(r["dopo"]), nomi[r["esito"]], r.get("motivo")] for r in dati],
        "anteprima_correzioni")  # fmt: skip


@bp.post("/<id_>/conferma")
@B._voce("usa", SCHEDA)
async def conferma(id_: str):
    """Mette in coda la scrittura dell'IFC corretto. [revisione]: quella dell'anteprima che si è guardata."""
    c = await _correzione(id_)
    dati = corpo(ConfermaIn)
    _aperta(c)
    if c.revisione != dati.revisione:
        raise _no("L'anteprima è cambiata: guardarla di nuovo prima di confermare", HTTPStatus.CONFLICT)
    if c.riepilogo is None:
        raise _no("Prima si ricarica l'Excel compilato e si guarda che cosa cambia", HTTPStatus.CONFLICT)
    if not c.riepilogo["cambiano"] and not (dati.svuota and c.riepilogo["svuotate"]):
        raise _no("Non c'è nessuna modifica da scrivere" + (": le celle svuotate non cancellano niente, se non lo si sceglie" if c.riepilogo["svuotate"] else ""))
    v = await B._versione(c.versione_id)
    await _ultima(v)
    await _passa(c, dati.revisione, fase=SCRITTURA, stato=IN_CODA, errore=None, tentativi=0, prossimo_il=None, svuota=dati.svuota, nota=dati.nota or None,
                 confermato_da=utente().username, confermato_il=adesso())  # fmt: skip
    audit(db(), utente(), "bim_correzione", c.id, "CONFERMA", {"cambiano": c.riepilogo["cambiano"], "svuota": dati.svuota, "versione": v.numero})
    await db().commit()
    await db().refresh(c)
    return (await _out([c]))[0]


@bp.post("/<id_>/riprova")
@B._voce("usa", SCHEDA)
async def riprova(id_: str):
    """Rimette in coda una lettura o una scrittura non riuscita."""
    c = await _correzione(id_)
    if c.stato != ERRORE or c.fase not in (LETTURA, SCRITTURA):
        raise _no("Non c'è niente da riprovare", HTTPStatus.CONFLICT)
    await _ultima(await B._versione(c.versione_id))
    await _passa(c, c.revisione, stato=IN_CODA, errore=None, tentativi=0, prossimo_il=None)
    await db().commit()
    await db().refresh(c)
    return (await _out([c]))[0]
