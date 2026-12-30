"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): tavole. Serie per sede, fogli dello spazio carta, cartigli dell'ente, revisioni
emesse, stampe in PDF. Tutto sotto `/api/v1/bim/tavole`:

- `GET|POST /serie`, `GET|PATCH|DELETE /serie/<id>`, `POST /serie/<id>/duplica|ordina|aggiorna-modelli`, `GET|POST /serie/<id>/tavole`
- `GET /` tavole di molte serie e sedi, con i filtri · `GET|PATCH|DELETE /<id>`, `POST /<id>/duplica`, `GET /<id>/miniatura`
- `GET /piani?versioni=` piani e ingombro dei modelli, per la generazione automatica
- `GET|POST /cartigli`, `GET|PATCH|DELETE /cartigli/<id>`
- `GET /<id>/revisioni`, `POST /revisioni` {stampa_id}, `GET /revisioni/<id>/pdf|immagine`, `GET /revisioni/confronto?prima=&dopo=`
- `GET|POST /stampe`, `GET|DELETE /stampe/<id>`, `PUT /stampe/<id>/tavole/<tavola>` (pezzi del PDF), `POST …/errore`,
  `POST /stampe/<id>/componi`, `GET /stampe/<id>/file/<n>`, `GET /stampe/<id>/elenco?formato=`

Il disegno lo fa il visualizzatore; qui si conservano i fogli, si raccolgono i PDF e si uniscono (common/bim/tavole_pdf.py). Un'emissione
passa da una stampa con scopo «emissione»: i PDF arrivano uno per volta e la revisione nasce solo se ci sono tutti."""

from __future__ import annotations

import asyncio
import logging
import shutil
import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any, Literal

from flask import Blueprint, Response, request, send_file
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from common.bim import archivio as A
from common.bim import flussi as F
from common.bim import tavole as T
from common.bim import tavole_pdf as P
from common.bim.modelli import DISCIPLINE, PRONTO, BimModello, BimVersione, adesso
from common.bim.modelli_lenti import BimLente
from common.bim.modelli_tavole import (ANNULLATA, APERTA, DA_FARE, EMESSA, ERRORE, FATTA, IN_CORSO, IN_ERRORE, IN_LAVORAZIONE, PRONTA, STATI_SERIE,
                                       BimCartiglio, BimSerie, BimStampa, BimStampaTavola, BimTavola, BimTavolaRevisione, istante)  # fmt: skip
from common.models import Ruolo
from common.dati_ente.modelli import Comune, Contratto, Sede
from deps import audit, db, ente, ente_id, risorse, utente
from routers.bim import Id, Testo, Titolo, _aggiungi_numerata, _base, _file_versione, _indici, _iso, _leggi_dati, _libera, _righe, _versione, _voce
from web import ErroreApi, allegato_foglio, corpo, formato_foglio, limite_righe, nessun_contenuto

log = logging.getLogger("atti_api.bim_tavole")
bp = Blueprint("bim_tavole", __name__, url_prefix="/api/v1/bim")
S = "tavole"
MAX_TAVOLE = 1000  # in una stampa
MAX_ELENCO = 2000
FERMA = timedelta(minutes=5)  # un'unione senza battito da più tempo si può rifare
_lavori: set[asyncio.Task] = set()

for _tipo in (T.TavolaNonValida, P.PdfNonValido):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))


@bp.errorhandler(A.ErroreArchivio)
def errore_archivio(e: A.ErroreArchivio):
    if e.stato >= 500:
        log.warning("Archivio BIM: %s", e)
    return {"detail": str(e)}, e.stato


def _campi(o: Any, *nomi: str) -> dict[str, Any]:
    return {k: _iso(getattr(o, k)) for k in nomi}


def _troppo_grande(massimo: int) -> None:
    if (request.content_length or 0) > massimo:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"Dati troppo grandi: al massimo {massimo // 1024 // 1024} MB")


# --- letture comuni -----------------------------------------------------------------------------------------------


async def _serie(id_: str) -> BimSerie:
    s = await db().scalar(select(BimSerie).where(BimSerie.id == id_, BimSerie.ente_id == ente_id(), BimSerie.eliminato_il.is_(None)))
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Serie non trovata")
    return s


async def _tavola(id_: str) -> BimTavola:
    t = await db().scalar(select(BimTavola).join(BimSerie, BimSerie.id == BimTavola.serie_id).where(
        BimTavola.id == id_, BimTavola.ente_id == ente_id(), BimTavola.eliminato_il.is_(None), BimSerie.eliminato_il.is_(None)))  # fmt: skip
    if t is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tavola non trovata")
    return t


async def _cambiata(serie_id: str, cosa: str) -> None:
    """Una serie condivisa, in verifica o approvata non lo è più se cambiano le sue tavole (common/bim/flussi.py)."""
    if await F.contenuto_cambiato(db(), ente_id(), "serie", serie_id, utente(), cosa):
        audit(db(), utente(), "bim_serie", serie_id, "APPROVAZIONE_TOLTA", {"motivo": cosa})


async def _stati(ids: Iterable[str]) -> dict[str, str]:
    """Stato di approvazione delle serie (common/bim/modelli_flussi.py): senza riga è «in lavorazione»."""
    ids = set(ids)
    stati = dict.fromkeys(ids, IN_LAVORAZIONE)
    try:
        from common.bim.modelli_flussi import BimApprovazione as Ap
    except ImportError:
        return stati
    if ids:
        for k, v in (await db().execute(select(Ap.oggetto_id, Ap.stato).where(Ap.oggetto_tipo == "serie", Ap.ente_id == ente_id(),
                                                                              Ap.oggetto_id.in_(ids)))).all():  # fmt: skip
            stati[k] = v
    return stati



async def _ultime(ids: Iterable[str]) -> dict[str, BimTavolaRevisione]:
    """L'ultima revisione emessa di ogni tavola."""
    ids = list(set(ids))
    fuori: dict[str, BimTavolaRevisione] = {}
    for i in range(0, len(ids), 500):
        blocco = ids[i : i + 500]
        ultima = select(BimTavolaRevisione.tavola_id, func.max(BimTavolaRevisione.ordine).label("n")).where(
            BimTavolaRevisione.tavola_id.in_(blocco)).group_by(BimTavolaRevisione.tavola_id).subquery()  # fmt: skip
        for r in (await db().scalars(select(BimTavolaRevisione).join(ultima, (ultima.c.tavola_id == BimTavolaRevisione.tavola_id)
                                                                     & (ultima.c.n == BimTavolaRevisione.ordine)))).all():  # fmt: skip
            fuori[r.tavola_id] = r
    return fuori


def _revisione_out(r: BimTavolaRevisione) -> dict[str, Any]:
    return _campi(r, "id", "tavola_id", "indice", "ordine", "descrizione", "data", "autore", "numero", "titolo", "formato", "scale", "stato_serie",
                  "dimensione", "sha256", "emessa_da", "emessa_il")  # fmt: skip


async def _serie_out(elenco: list[BimSerie]) -> list[dict[str, Any]]:
    ids = [s.id for s in elenco]
    conti = dict((await db().execute(select(BimTavola.serie_id, func.count()).where(
        BimTavola.serie_id.in_(ids), BimTavola.eliminato_il.is_(None)).group_by(BimTavola.serie_id))).all()) if ids else {}  # fmt: skip
    sedi = await _righe(Sede, {s.sede_id for s in elenco})
    contratti = await _righe(Contratto, {s.contratto_id for s in elenco if s.contratto_id})
    stati = await _stati(ids)
    fuori = []
    for s in elenco:
        sede, c = sedi.get(s.sede_id), contratti.get(s.contratto_id)
        fuori.append({
            **_campi(s, "id", "sede_id", "contratto_id", "codice", "titolo", "disciplina", "cartiglio_id", "indici", "campi", "note", "creato_da",
                     "creato_il", "aggiornato_il"),
            "sede": f"{sede.codice} – {sede.denominazione}" if sede else None, "contratto": (c.codice or c.titolo) if c else None,
            "stato": stati[s.id], "stato_nome": STATI_SERIE.get(stati[s.id], stati[s.id]), "tavole": conti.get(s.id, 0),
        })  # fmt: skip
    return fuori


async def _tavole_out(tavole: list[BimTavola]) -> list[dict[str, Any]]:
    ids = [t.id for t in tavole]
    ultime = await _ultime(ids)
    serie = {s["id"]: s for s in await _serie_out(list((await db().scalars(select(BimSerie).where(
        BimSerie.id.in_({t.serie_id for t in tavole})))).all()))} if tavole else {}  # fmt: skip
    con_foto = set((await db().scalars(select(BimTavola.id).where(BimTavola.id.in_(ids), BimTavola.miniatura.is_not(None)))).all()) if ids else set()
    fuori = []
    for t in tavole:
        s, r = serie[t.serie_id], ultime.get(t.id)
        fuori.append({
            **_campi(t, "id", "serie_id", "numero", "titolo", "ordine", "formato", "scale", "creato_da", "creato_il", "modificato_da", "aggiornato_il"),
            "serie": s["titolo"], "codice_serie": s["codice"], "disciplina": s["disciplina"], "sede_id": s["sede_id"], "sede": s["sede"],
            "contratto": s["contratto"], "stato": s["stato"], "stato_nome": s["stato_nome"], "ha_miniatura": t.id in con_foto or r is not None,
            "revisione": _revisione_out(r) if r else None,
            # il foglio è cambiato dopo l'ultima emissione: il PDF in archivio non è lo stato di adesso
            "cambiata_dopo": bool(r and t.aggiornato_il > r.emessa_il + timedelta(seconds=1)),
        })  # fmt: skip
    return fuori


# --- serie ----------------------------------------------------------------------------------------------------------


class SerieIn(BaseModel):
    titolo: Titolo
    sede_id: Id
    contratto_id: Id | None = None
    codice: Annotated[Testo, Field(max_length=40)] | None = None
    disciplina: Literal[DISCIPLINE] = "altro"
    cartiglio_id: str | None = Field(default=None, max_length=36)
    indici: Literal["numeri", "lettere"] = "numeri"
    campi: dict[str, str] = {}
    note: Annotated[Testo, Field(max_length=10_000)] | None = None

    @field_validator("campi")
    @classmethod
    def _campi(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 40:
            raise ValueError("troppi campi")
        for k, x in v.items():
            if len(k) > 60 or len(x) > 500:
                raise ValueError(f"campo troppo lungo: {k[:60]}")
            T._pulito(k + x)
        return v


class SerieModifica(SerieIn):
    titolo: Titolo = "-"
    sede_id: Id = 1


async def _collegamenti(dati: dict[str, Any]) -> None:
    if "sede_id" in dati:
        await _leggi_dati(Sede, dati["sede_id"], "Sede")
    if dati.get("contratto_id"):
        await _leggi_dati(Contratto, dati["contratto_id"], "Contratto")
    if "cartiglio_id" in dati:
        dati["cartiglio_id"] = await _cartiglio_noto(dati["cartiglio_id"])


@bp.get("/tavole/serie")
@_voce("mostra", S)
async def elenco_serie():
    q = select(BimSerie).where(BimSerie.ente_id == ente_id(), BimSerie.eliminato_il.is_(None))
    for campo in ("sede_id", "contratto_id"):
        if (n := request.args.get(campo, type=int)) is not None:
            q = q.where(getattr(BimSerie, campo) == n)
    return await _serie_out(list((await db().scalars(q.order_by(BimSerie.codice, BimSerie.titolo).limit(MAX_ELENCO))).all()))


@bp.post("/tavole/serie")
@_voce("usa", S)
async def nuova_serie():
    dati = corpo(SerieIn).model_dump()
    await _collegamenti(dati)
    if dati["cartiglio_id"] is None:
        dati["cartiglio_id"] = await db().scalar(select(BimCartiglio.id).where(
            BimCartiglio.ente_id == ente_id(), BimCartiglio.predefinito.is_(True), BimCartiglio.eliminato_il.is_(None)).limit(1))  # fmt: skip
    s = BimSerie(ente_id=ente_id(), creato_da=utente().username, **dati)
    db().add(s)
    await db().flush()
    audit(db(), utente(), "bim_serie", s.id, "CREAZIONE", {"titolo": s.titolo})
    await db().commit()
    return (await _serie_out([s]))[0], HTTPStatus.CREATED


@bp.get("/tavole/serie/<id_>")
@_voce("mostra", S)
async def leggi_serie(id_: str):
    return (await _serie_out([await _serie(id_)]))[0]


@bp.patch("/tavole/serie/<id_>")
@_voce("usa", S)
async def modifica_serie(id_: str):
    s = await _serie(id_)
    dati = corpo(SerieModifica).model_dump(exclude_unset=True)
    await _collegamenti(dati)
    nel_cartiglio = any(getattr(s, k) != v for k, v in dati.items() if k in ("titolo", "codice", "sede_id", "contratto_id", "disciplina", "campi"))
    for k, v in dati.items():
        setattr(s, k, v)
    if nel_cartiglio:
        await _cambiata(s.id, "cambiati i dati della serie che stanno nel cartiglio")
    audit(db(), utente(), "bim_serie", s.id, "MODIFICA", dati)
    await db().commit()
    return (await _serie_out([s]))[0]


@bp.delete("/tavole/serie/<id_>")
@_voce("usa", S)
async def elimina_serie(id_: str):
    """Eliminazione logica: tavole, revisioni e PDF restano nel database e nell'archivio."""
    s = await _serie(id_)
    s.eliminato_il = adesso()
    audit(db(), utente(), "bim_serie", s.id, "ELIMINAZIONE", {"titolo": s.titolo})
    await db().commit()
    return nessun_contenuto()


async def _tavole_di(serie_id: str, con_foglio: bool = False) -> list[BimTavola]:
    from sqlalchemy.orm import undefer

    q = select(BimTavola).where(BimTavola.serie_id == serie_id, BimTavola.eliminato_il.is_(None)).order_by(BimTavola.ordine, BimTavola.numero)
    return list((await db().scalars(q.options(undefer(BimTavola.foglio)) if con_foglio else q)).all())


class DuplicaSerieIn(BaseModel):
    titolo: Titolo
    codice: Annotated[Testo, Field(max_length=40)] | None = None
    sede_id: Id | None = None
    contratto_id: Id | None = None


@bp.post("/tavole/serie/<id_>/duplica")
@_voce("usa", S)
async def duplica_serie(id_: str):
    """Serie nuova con gli stessi fogli e numeri; le revisioni emesse restano della serie di partenza."""
    s = await _serie(id_)
    dati = corpo(DuplicaSerieIn)
    if dati.sede_id:
        await _leggi_dati(Sede, dati.sede_id, "Sede")
    if dati.contratto_id:
        await _leggi_dati(Contratto, dati.contratto_id, "Contratto")
    nuova = BimSerie(id=str(uuid.uuid4()), ente_id=ente_id(), creato_da=utente().username, titolo=dati.titolo, codice=dati.codice or s.codice,
                     sede_id=dati.sede_id or s.sede_id, contratto_id=dati.contratto_id or (None if dati.sede_id else s.contratto_id),
                     disciplina=s.disciplina, cartiglio_id=s.cartiglio_id, indici=s.indici, campi=s.campi, note=s.note)  # fmt: skip
    db().add(nuova)
    await db().flush()
    for t in await _tavole_di(s.id, True):
        db().add(BimTavola(ente_id=ente_id(), serie_id=nuova.id, numero=t.numero, numero_vivo=t.numero, titolo=t.titolo, ordine=t.ordine,
                           formato=t.formato, scale=t.scale, foglio=t.foglio, creato_da=utente().username))  # fmt: skip
    audit(db(), utente(), "bim_serie", nuova.id, "DUPLICAZIONE", {"da": s.id, "titolo": nuova.titolo})
    await db().commit()
    return (await _serie_out([nuova]))[0], HTTPStatus.CREATED


class OrdinaIn(BaseModel):
    tavole: list[str] = Field(min_length=1, max_length=MAX_ELENCO)


@bp.post("/tavole/serie/<id_>/ordina")
@_voce("usa", S)
async def ordina_serie(id_: str):
    s = await _serie(id_)
    voluto = corpo(OrdinaIn).tavole
    tavole = {t.id: t for t in await _tavole_di(s.id)}
    if len(voluto) != len(set(voluto)) or set(voluto) != set(tavole):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'elenco delle tavole è cambiato: rileggerlo e riprovare")
    for i, t in enumerate(voluto, start=1):
        tavole[t].ordine = i
    await db().commit()
    return await _tavole_out([tavole[t] for t in voluto])


@bp.post("/tavole/serie/<id_>/aggiorna-modelli")
@_voce("usa", S)
async def aggiorna_modelli(id_: str):
    """Le finestre delle tavole passano all'ultima versione pronta dei loro modelli."""
    s = await _serie(id_)
    tavole = await _tavole_di(s.id, True)
    citate = {v for t in tavole for v in T.versioni_foglio(t.foglio)}
    if not citate:
        return {"tavole": 0, "versioni": 0}
    modelli = dict((await db().execute(select(BimVersione.id, BimVersione.modello_id).where(
        BimVersione.id.in_(citate), BimVersione.ente_id == ente_id()))).all())  # fmt: skip
    ultime: dict[str, tuple[int, str]] = {}
    for modello, numero, vid in (await db().execute(select(BimVersione.modello_id, BimVersione.numero, BimVersione.id).join(
        BimModello, BimModello.id == BimVersione.modello_id).where(BimVersione.modello_id.in_(set(modelli.values())), BimVersione.stato == PRONTO,
                                                                   BimModello.eliminato_il.is_(None)))).all():  # fmt: skip
        ultime[modello] = max(ultime.get(modello, (0, "")), (numero, vid))
    cambi = {v: ultime[m][1] for v, m in modelli.items() if m in ultime and ultime[m][1] != v}
    n = 0
    for t in tavole:
        if not cambi.keys() & set(T.versioni_foglio(t.foglio)):
            continue
        foglio = {**t.foglio, "finestre": [{**f, "versioni": list(dict.fromkeys(cambi.get(v, v) for v in f["versioni"]))} for f in t.foglio["finestre"]]}
        t.foglio, t.aggiornato_il, t.modificato_da, t.miniatura = foglio, istante(), utente().username, None
        n += 1
    if n:
        await _cambiata(s.id, f"modelli aggiornati in {n} tavole")
    audit(db(), utente(), "bim_serie", s.id, "MODELLI_AGGIORNATI", {"tavole": n, "versioni": cambi})
    await db().commit()
    return {"tavole": n, "versioni": len(cambi)}


# --- tavole ---------------------------------------------------------------------------------------------------------


class TavolaIn(BaseModel):
    titolo: Titolo
    numero: Annotated[Testo, Field(min_length=1, max_length=40)] | None = None
    foglio: dict[str, Any] | None = None
    formato: Literal["A4", "A3", "A2", "A1", "A0"] = "A3"  # del foglio vuoto, se non c'è `foglio`
    miniatura: str | None = None


class TavolaModifica(BaseModel):
    titolo: Titolo = "-"
    numero: Annotated[Testo, Field(min_length=1, max_length=40)] = "-"
    foglio: dict[str, Any] = {}
    miniatura: str | None = None
    aggiornato_il: datetime | None = None


async def _foglio_buono(dati: dict[str, Any], prima: dict[str, Any] | None = None) -> dict[str, Any]:
    foglio = await asyncio.to_thread(T.controlla_foglio, dati)
    if citate := T.versioni_foglio(foglio):
        note = set((await db().scalars(select(BimVersione.id).where(BimVersione.id.in_(citate), BimVersione.ente_id == ente_id()))).all())
        if len(note) != len(citate):
            raise T.TavolaNonValida("Il foglio inquadra una versione di modello che non esiste")
    foglio["cartiglio"] = await _cartiglio_noto(foglio.get("cartiglio"))
    if lenti := _lenti_foglio(foglio) - _lenti_foglio(prima or {}):  # la legenda la vedono tutti: niente lenti personali di altri
        altrui = select(BimLente.id).where(BimLente.id.in_(lenti), or_(BimLente.ente_id != ente_id(), BimLente.condivisa.is_(False) & (
            BimLente.creato_da != utente().username)))  # fmt: skip
        if await db().scalar(altrui.limit(1)) is not None:
            raise T.TavolaNonValida("Una lente del foglio è personale di un altro utente: usarne una condivisa")
    return foglio


def _lenti_foglio(foglio: dict[str, Any]) -> set[str]:
    return {a["lente"] for a in foglio.get("annotazioni") or [] if a["tipo"] == "legenda"} | {f["lente"] for f in foglio.get("finestre") or [] if f.get("lente")}


def _testata(t: BimTavola, foglio: dict[str, Any]) -> dict[str, str]:
    return {"formato": foglio["carta"]["nome"][:40], "scale": T.scale_foglio(foglio)}


async def _numeri(serie_id: str) -> list[str]:
    return list((await db().scalars(select(BimTavola.numero).where(BimTavola.serie_id == serie_id, BimTavola.eliminato_il.is_(None))
                                    .order_by(BimTavola.ordine))).all())  # fmt: skip


async def _salva_nuova(t: BimTavola) -> None:
    try:
        await _aggiungi_numerata(t, "ordine", BimTavola.serie_id == t.serie_id)
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, f"Nella serie c'è già la tavola {t.numero}") from e


@bp.get("/tavole/serie/<id_>/tavole")
@_voce("mostra", S)
async def tavole_serie(id_: str):
    return await _tavole_out(await _tavole_di((await _serie(id_)).id))


@bp.post("/tavole/serie/<id_>/tavole")
@_voce("usa", S)
async def nuova_tavola(id_: str):
    _troppo_grande(T.MAX_FOGLIO + T.MAX_MINIATURA * 2)
    s = await _serie(id_)
    dati = corpo(TavolaIn)
    foglio = await _foglio_buono(dati.foglio if dati.foglio is not None else T.foglio_vuoto(dati.formato, s.cartiglio_id))
    if dati.numero:
        numero = dati.numero
        if numero.casefold() in {n.casefold() for n in await _numeri(s.id)}:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Nella serie c'è già la tavola {numero}")
    else:
        numeri = await _numeri(s.id)
        numero = T.numero_libero(T.numero_dopo(numeri[-1]) if numeri else "101", numeri)
    t = BimTavola(id=str(uuid.uuid4()), ente_id=ente_id(), serie_id=s.id, numero=numero, numero_vivo=numero, titolo=dati.titolo, foglio=foglio,
                  creato_da=utente().username, aggiornato_il=istante(),
                  miniatura=T.controlla_miniatura(dati.miniatura) if dati.miniatura else None)  # fmt: skip
    for k, v in _testata(t, foglio).items():
        setattr(t, k, v)
    await _salva_nuova(t)
    await _cambiata(s.id, f"aggiunta la tavola {numero}")
    audit(db(), utente(), "bim_tavola", t.id, "CREAZIONE", {"serie": s.titolo, "numero": numero, "titolo": t.titolo})
    await db().commit()
    return await _tavola_intera(t.id), HTTPStatus.CREATED


async def _elenco_filtrato(massimo: int) -> list[dict[str, Any]]:
    """Filtri di «Stampe»: sede_id (anche più d'una), serie_id, disciplina, formato, revisione (con|senza|<indice>|cambiate), stato, q."""
    a = request.args
    q = select(BimTavola).join(BimSerie, BimSerie.id == BimTavola.serie_id).where(
        BimTavola.ente_id == ente_id(), BimTavola.eliminato_il.is_(None), BimSerie.eliminato_il.is_(None))  # fmt: skip
    lista = lambda k: [x for v in a.getlist(k) for x in v.split(",") if x.strip()]
    if sedi := [int(x) for x in lista("sede_id") if x.strip().isdigit()]:
        q = q.where(BimSerie.sede_id.in_(sedi))
    if serie := lista("serie_id"):
        q = q.where(BimTavola.serie_id.in_(serie[:500]))
    if discipline := lista("disciplina"):
        q = q.where(BimSerie.disciplina.in_(discipline))
    if formati := lista("formato"):
        q = q.where(BimTavola.formato.in_(formati))
    for parola in (a.get("q") or "").split()[:8]:
        p = "%" + parola.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(or_(*(c.ilike(p, escape="\\") for c in (BimTavola.numero, BimTavola.titolo, BimSerie.titolo, BimSerie.codice))))
    q = q.order_by(BimSerie.sede_id, BimSerie.codice, BimSerie.titolo, BimTavola.serie_id, BimTavola.ordine).limit(massimo)
    righe = await _tavole_out(list((await db().scalars(q)).all()))
    if stato := lista("stato"):
        righe = [r for r in righe if r["stato"] in stato]
    if rev := (a.get("revisione") or "").strip():
        righe = [r for r in righe if (r["revisione"] is not None if rev == "con" else r["revisione"] is None if rev == "senza" else
                                      r["cambiata_dopo"] if rev == "cambiate" else bool(r["revisione"]) and r["revisione"]["indice"] == rev)]  # fmt: skip
    return righe


@bp.get("/tavole")
@_voce("mostra", S)
async def tavole_filtrate():
    return await _elenco_filtrato(MAX_ELENCO)


@bp.get("/tavole/esporta")
@_voce("usa", S)
async def esporta_tavole():
    righe = await _elenco_filtrato(limite_righe(MAX_ELENCO))
    return allegato_foglio(
        ["Sede", "Serie", "Codice", "Numero", "Titolo", "Disciplina", "Formato", "Scala", "Revisione", "Data", "Stato", "Modificata il"],
        [[r["sede"], r["serie"], r["codice_serie"], r["numero"], r["titolo"], r["disciplina"], r["formato"], r["scale"],
          r["revisione"]["indice"] if r["revisione"] else None, date.fromisoformat(r["revisione"]["data"]) if r["revisione"] else None, r["stato_nome"],
          datetime.fromisoformat(r["aggiornato_il"]).replace(microsecond=0)] for r in righe], "tavole", formato_foglio("xlsx"), "Tavole")  # fmt: skip


async def _lenti(foglio: dict[str, Any]) -> dict[str, Any]:
    """Le lenti delle legende: {id: {titolo, regole}} (common/bim/modelli_lenti.py)."""
    if not (ids := _lenti_foglio(foglio)):
        return {}
    fuori = {}
    for x in (await db().scalars(select(BimLente).where(BimLente.id.in_(ids), BimLente.ente_id == ente_id()))).all():
        fuori[x.id] = {"titolo": getattr(x, "titolo", None) or getattr(x, "nome", ""), "regole": [
            {"nome": str(r.get("nome") or ""), "colore": str(r.get("colore") or "#808080")} for r in (x.dati or {}).get("regole", []) if isinstance(r, dict)]}  # fmt: skip
    return fuori


async def _contorni(tavole: list[BimTavola], nuove: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Ciò che il disegno prende da fuori del foglio: cartiglio, valori, revisioni, lenti. [nuove]: la revisione che si sta per
    emettere, tavola per tavola."""
    if not tavole:
        return {}
    serie = {s.id: s for s in (await db().scalars(select(BimSerie).where(BimSerie.id.in_({t.serie_id for t in tavole})))).all()}
    sedi = await _righe(Sede, {s.sede_id for s in serie.values()})
    comuni = await _righe(Comune, {s.comune_id for s in sedi.values() if s.comune_id})
    contratti = await _righe(Contratto, {s.contratto_id for s in serie.values() if s.contratto_id})
    stati = await _stati(serie)
    posti = {sid: list((await db().scalars(select(BimTavola.id).where(BimTavola.serie_id == sid, BimTavola.eliminato_il.is_(None))
                                           .order_by(BimTavola.ordine, BimTavola.numero))).all()) for sid in serie}  # fmt: skip
    revisioni: dict[str, list[BimTavolaRevisione]] = {}
    for r in (await db().scalars(select(BimTavolaRevisione).where(BimTavolaRevisione.tavola_id.in_([t.id for t in tavole]))
                                 .order_by(BimTavolaRevisione.ordine))).all():  # fmt: skip
        revisioni.setdefault(r.tavola_id, []).append(r)
    cartigli = {c.id: c for c in (await db().scalars(select(BimCartiglio).where(BimCartiglio.ente_id == ente_id(), BimCartiglio.id.in_(
        {t.foglio.get("cartiglio") for t in tavole if t.foglio.get("cartiglio")})))).all()}  # fmt: skip
    aura = T.cartiglio_aura()
    fuori = {}
    for t in tavole:
        s = serie[t.serie_id]
        sede = sedi.get(s.sede_id)
        comune = comuni.get(sede.comune_id) if sede else None
        c = cartigli.get(t.foglio.get("cartiglio") or "")
        righe = revisioni.get(t.id, [])
        valori = T.valori_cartiglio(
            ente=ente().nome, serie=s, stato=STATI_SERIE.get(stati[s.id], stati[s.id]), tavola=t, posizione=posti[s.id].index(t.id) + 1 if t.id in posti[s.id] else 0,
            totale=len(posti[s.id]), sede=sede, comune=comune.denominazione if comune else None, contratto=contratti.get(s.contratto_id),
            revisione=righe[-1] if righe else None, oggi=date.today())  # fmt: skip
        elenco = [{"indice": r.indice, "descrizione": r.descrizione, "data": T.data_it(r.data), "autore": r.autore} for r in righe]
        if (n := (nuove or {}).get(t.id)) is not None:
            elenco.append(n)
            valori |= {"revisione": n["indice"], "data": n["data"], "descrizione_revisione": n["descrizione"]}
        fuori[t.id] = {"cartiglio": {"id": c.id, "nome": c.nome, **c.dati} if c else aura, "valori": valori, "revisioni": elenco,
                       "lenti": await _lenti(t.foglio)}  # fmt: skip
    return fuori


async def _tavola_intera(id_: str, stampa: BimStampa | None = None) -> dict[str, Any]:
    from sqlalchemy.orm import undefer

    t = await db().scalar(select(BimTavola).where(BimTavola.id == id_).options(undefer(BimTavola.foglio)).execution_options(populate_existing=True))
    nuove = {}
    if stampa is not None and stampa.scopo == "emissione":
        riga = await db().get(BimStampaTavola, (stampa.id, t.id))
        if riga is not None:
            nuove[t.id] = _revisione_nuova(stampa, riga)
    return {**(await _tavole_out([t]))[0], "foglio": t.foglio, "contorno": (await _contorni([t], nuove))[t.id]}


def _revisione_nuova(stampa: BimStampa, riga: BimStampaTavola) -> dict[str, str]:
    r = stampa.opzioni["revisione"]
    return {"indice": riga.indice, "descrizione": r["descrizione"], "data": T.data_it(date.fromisoformat(r["data"])), "autore": r["autore"]}


@bp.get("/tavole/<id_>")
@_voce("mostra", S)
async def leggi_tavola(id_: str):
    """Il foglio con il suo `contorno`. Con `?stampa=<id>` di un'emissione il contorno ha già la revisione che si sta per emettere."""
    t = await _tavola(id_)
    stampa = await _stampa(request.args["stampa"]) if request.args.get("stampa") else None
    return await _tavola_intera(t.id, stampa)


@bp.patch("/tavole/<id_>")
@_voce("usa", S)
async def modifica_tavola(id_: str):
    _troppo_grande(T.MAX_FOGLIO + T.MAX_MINIATURA * 2)
    t = await _tavola(id_)
    dati = corpo(TavolaModifica)
    dati_dati = dati.model_dump(exclude_unset=True)
    visto = dati_dati.pop("aggiornato_il", None)
    if visto is not None and visto.tzinfo is not None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "aggiornato_il: rimandare il valore ricevuto")
    foto = "miniatura" in dati_dati
    miniatura = dati_dati.pop("miniatura", None)
    if miniatura:
        T.controlla_miniatura(miniatura)
    valori: dict[str, Any] = {}
    if "foglio" in dati_dati:
        if visto is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per salvare il foglio serve aggiornato_il, quello ricevuto leggendo la tavola")
        foglio = await _foglio_buono(dati.foglio, await db().scalar(select(BimTavola.foglio).where(BimTavola.id == t.id)))
        valori |= {"foglio": foglio, "miniatura": None, **_testata(t, foglio)}
    if "titolo" in dati_dati:
        valori["titolo"] = dati.titolo
    if "numero" in dati_dati:
        valori |= {"numero": dati.numero, "numero_vivo": dati.numero}
    if foto:
        valori["miniatura"] = miniatura
    if not valori:
        return await _tavola_intera(t.id)
    q = update(BimTavola).where(BimTavola.id == t.id, BimTavola.eliminato_il.is_(None))
    if set(valori) != {"miniatura"}:  # la sola miniatura non è una modifica del disegno
        valori |= {"aggiornato_il": istante(), "modificato_da": utente().username}
        if visto is not None:
            q = q.where(BimTavola.aggiornato_il == visto)
    elif visto is not None:  # la miniatura di un foglio che intanto è cambiato non serve
        q = q.where(BimTavola.aggiornato_il == visto)
    try:
        r = await db().execute(q.values(**valori).execution_options(synchronize_session=False))
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, f"Nella serie c'è già la tavola {dati.numero}") from e
    if not r.rowcount:
        await db().rollback()
        chi, quando = (await db().execute(select(BimTavola.modificato_da, BimTavola.aggiornato_il).where(BimTavola.id == id_))).one()
        raise ErroreApi(HTTPStatus.CONFLICT, f"La tavola è stata cambiata nel frattempo{f' da {chi}' if chi else ''} ({quando:%d/%m/%Y %H:%M}): "
                                             "riaprirla per vedere le modifiche, oppure salvare la propria come copia")  # fmt: skip
    if "aggiornato_il" in valori:
        await _cambiata(t.serie_id, f"modificata la tavola {valori.get('numero') or t.numero}")
        audit(db(), utente(), "bim_tavola", t.id, "MODIFICA", {k: v for k, v in valori.items() if k in ("titolo", "numero")} | {"foglio": "foglio" in valori})
    await db().commit()
    return await _tavola_intera(id_)


@bp.delete("/tavole/<id_>")
@_voce("usa", S)
async def elimina_tavola(id_: str):
    """Eliminazione logica: il numero torna libero, le revisioni emesse e i loro PDF restano."""
    t = await _tavola(id_)
    t.eliminato_il, t.numero_vivo = adesso(), None
    await _cambiata(t.serie_id, f"eliminata la tavola {t.numero}")
    audit(db(), utente(), "bim_tavola", t.id, "ELIMINAZIONE", {"numero": t.numero, "titolo": t.titolo})
    await db().commit()
    return nessun_contenuto()


class DuplicaTavolaIn(BaseModel):
    titolo: Titolo | None = None
    numero: Annotated[Testo, Field(min_length=1, max_length=40)] | None = None
    serie_id: str | None = None


@bp.post("/tavole/<id_>/duplica")
@_voce("usa", S)
async def duplica_tavola(id_: str):
    t = await _tavola(id_)
    dati = corpo(DuplicaTavolaIn)
    serie = await _serie(dati.serie_id or t.serie_id)
    foglio = await db().scalar(select(BimTavola.foglio).where(BimTavola.id == t.id))
    numeri = await _numeri(serie.id)
    if dati.numero and dati.numero.casefold() in {n.casefold() for n in numeri}:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Nella serie c'è già la tavola {dati.numero}")
    numero = dati.numero or T.numero_libero(t.numero, numeri)
    n = BimTavola(id=str(uuid.uuid4()), ente_id=ente_id(), serie_id=serie.id, numero=numero, numero_vivo=numero,
                  titolo=dati.titolo or f"{t.titolo} (copia)"[:255], formato=t.formato, scale=t.scale, foglio=foglio, creato_da=utente().username,
                  aggiornato_il=istante())  # fmt: skip
    await _salva_nuova(n)
    await _cambiata(serie.id, f"aggiunta la tavola {numero}")
    audit(db(), utente(), "bim_tavola", n.id, "DUPLICAZIONE", {"da": t.id, "numero": numero})
    await db().commit()
    return await _tavola_intera(n.id), HTTPStatus.CREATED


def _immagine(dati: bytes, etag: str) -> Response:
    r = Response(dati, mimetype="image/png", headers={"Cache-Control": "private, max-age=0, must-revalidate", "X-Content-Type-Options": "nosniff"})
    r.set_etag(etag)
    return r.make_conditional(request)


@bp.get("/tavole/<id_>/miniatura")
@_voce("mostra", S)
async def miniatura(id_: str):
    """La miniatura data dal visualizzatore o, se manca, quella dell'ultima revisione emessa."""
    t = await _tavola(id_)
    if dati := await db().scalar(select(BimTavola.miniatura).where(BimTavola.id == t.id)):
        return _immagine(T.immagine(dati, T.MAX_MINIATURA)[1], f"{t.id}-{t.aggiornato_il:%Y%m%d%H%M%S%f}")
    r = (await _ultime([t.id])).get(t.id)
    if r is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Miniatura non ancora disegnata")
    base = await _base()
    return _immagine(await asyncio.to_thread(lambda: P.immagine(T.pdf_revisione(base, r.percorso, r.sha256), 420)), f"{r.id}-min")


@bp.get("/tavole/piani")
@_voce("mostra", S)
async def piani_modelli():
    """Piani con la quota e ingombro (coordinate dell'IFC) di alcuni modelli aperti insieme."""
    ids = [x for x in (request.args.get("versioni") or "").split(",") if x][:20]
    if not ids:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare le versioni dei modelli")
    percorsi_ = [await _file_versione(await _versione(v, pronta=True), A.INDICE) for v in ids]
    await _libera()

    def leggi():
        piani: dict[tuple[str, float], dict[str, Any]] = {}
        box: list[float] | None = None
        for p in percorsi_:
            testata: dict[str, Any] = {}
            for testata, e in _indici().elementi(p):
                b = e.get("box")
                if isinstance(b, list) and len(b) == 6:
                    box = [*b] if box is None else [*(min(x, y) for x, y in zip(box[:3], b[:3], strict=True)),
                                                    *(max(x, y) for x, y in zip(box[3:], b[3:], strict=True))]  # fmt: skip
            for x in testata.get("piani") or []:
                if isinstance(x.get("quota"), int | float):
                    piani.setdefault((str(x.get("nome") or ""), round(x["quota"], 2)), {"nome": str(x.get("nome") or ""), "quota": x["quota"]})
        return {"piani": sorted(piani.values(), key=lambda x: x["quota"]), "riquadro": box}

    return await asyncio.to_thread(leggi)


# --- cartigli -------------------------------------------------------------------------------------------------------

CAMPI_CARTIGLIO = {
    "ente": "Ente", "sede": "Sede (codice e nome)", "sede_codice": "Codice della sede", "sede_nome": "Nome della sede", "indirizzo": "Indirizzo",
    "comune": "Comune", "contratto": "Codice del contratto", "oggetto": "Oggetto del contratto", "cig": "CIG", "cup": "CUP", "serie": "Serie",
    "codice_serie": "Codice della serie", "disciplina": "Disciplina", "titolo": "Titolo della tavola", "numero": "Numero della tavola",
    "foglio_di": "Foglio … di …", "scala": "Scala", "formato": "Formato", "data": "Data", "revisione": "Revisione",
    "descrizione_revisione": "Descrizione della revisione", "stato": "Stato della serie", "progettista": "Progettista", "disegnatore": "Disegnatore",
    "verificatore": "Verificatore", "approvato_da": "Approvato da"}  # fmt: skip


class CartiglioIn(BaseModel):
    nome: Titolo
    dati: dict[str, Any]
    predefinito: bool = False


class CartiglioModifica(BaseModel):
    nome: Titolo = "-"
    dati: dict[str, Any] = {}
    predefinito: bool = False
    aggiornato_il: datetime | None = None


async def _cartiglio(id_: str) -> BimCartiglio:
    c = await db().scalar(select(BimCartiglio).where(BimCartiglio.id == id_, BimCartiglio.ente_id == ente_id(), BimCartiglio.eliminato_il.is_(None)))
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Cartiglio non trovato")
    return c


async def _cartiglio_noto(id_: str | None) -> str | None:
    """L'id se è un cartiglio dell'ente (anche eliminato: i fogli che lo usano restano com'erano); null per quello di AURA."""
    if not id_ or id_ == "aura":
        return None
    if await db().scalar(select(BimCartiglio.id).where(BimCartiglio.id == id_, BimCartiglio.ente_id == ente_id())) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Cartiglio inesistente")
    return id_


def _cartiglio_out(c: BimCartiglio) -> dict[str, Any]:
    return {**_campi(c, "id", "nome", "dati", "predefinito", "creato_da", "creato_il", "aggiornato_il"), "di_aura": False}


@bp.get("/tavole/cartigli")
@_voce("mostra", S)
async def elenco_cartigli():
    """Quelli dell'ente e, per primo, quello di AURA (non si modifica: si duplica)."""
    righe = (await db().scalars(select(BimCartiglio).where(BimCartiglio.ente_id == ente_id(), BimCartiglio.eliminato_il.is_(None))
                                .order_by(BimCartiglio.nome))).all()  # fmt: skip
    aura = T.cartiglio_aura()
    return [{"id": "aura", "nome": aura["nome"], "dati": aura, "predefinito": not any(c.predefinito for c in righe), "di_aura": True},
            *map(_cartiglio_out, righe)]  # fmt: skip


@bp.get("/tavole/cartigli/campi")
@_voce("mostra", S)
async def campi_cartiglio():
    return CAMPI_CARTIGLIO


async def _uno_predefinito(id_: str) -> None:
    await db().execute(update(BimCartiglio).where(BimCartiglio.ente_id == ente_id(), BimCartiglio.id != id_).values(predefinito=False))


@bp.post("/tavole/cartigli")
@_voce("usa", S)
async def nuovo_cartiglio():
    dati = corpo(CartiglioIn)
    c = BimCartiglio(id=str(uuid.uuid4()), ente_id=ente_id(), nome=dati.nome, dati=T.controlla_cartiglio(_solo_cartiglio(dati.dati)),
                     predefinito=dati.predefinito, creato_da=utente().username, aggiornato_il=istante())  # fmt: skip
    db().add(c)
    await db().flush()
    if c.predefinito:
        await _uno_predefinito(c.id)
    audit(db(), utente(), "bim_cartiglio", c.id, "CREAZIONE", {"nome": c.nome})
    await db().commit()
    return _cartiglio_out(c), HTTPStatus.CREATED


def _solo_cartiglio(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if k not in ("id", "nome")}


@bp.get("/tavole/cartigli/<id_>")
@_voce("mostra", S)
async def leggi_cartiglio(id_: str):
    return _cartiglio_out(await _cartiglio(id_))


@bp.patch("/tavole/cartigli/<id_>")
@_voce("usa", S)
async def modifica_cartiglio(id_: str):
    c = await _cartiglio(id_)
    dati = corpo(CartiglioModifica)
    messi = dati.model_fields_set
    if dati.aggiornato_il is not None and dati.aggiornato_il != c.aggiornato_il:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il cartiglio è stato cambiato nel frattempo da un altro utente: riaprirlo")
    if "nome" in messi:
        c.nome = dati.nome
    if "dati" in messi:
        c.dati = T.controlla_cartiglio(_solo_cartiglio(dati.dati))
    if "predefinito" in messi:
        c.predefinito = dati.predefinito
    c.aggiornato_il = istante()
    await db().flush()
    if c.predefinito:
        await _uno_predefinito(c.id)
    audit(db(), utente(), "bim_cartiglio", c.id, "MODIFICA", {"nome": c.nome})
    await db().commit()
    return _cartiglio_out(c)


@bp.delete("/tavole/cartigli/<id_>")
@_voce("usa", S)
async def elimina_cartiglio(id_: str):
    """Eliminazione logica: le tavole che lo usano continuano a mostrarlo; le serie nuove non lo propongono più."""
    c = await _cartiglio(id_)
    c.eliminato_il, c.predefinito = adesso(), False
    audit(db(), utente(), "bim_cartiglio", c.id, "ELIMINAZIONE", {"nome": c.nome})
    await db().commit()
    return nessun_contenuto()


# --- revisioni ------------------------------------------------------------------------------------------------------


async def _revisione(id_: str | None) -> BimTavolaRevisione:
    """Anche di una tavola poi eliminata: ciò che è stato emesso si può sempre rivedere."""
    r = await db().scalar(select(BimTavolaRevisione).where(BimTavolaRevisione.id == id_, BimTavolaRevisione.ente_id == ente_id())) if id_ else None
    if r is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Revisione non trovata")
    return r


@bp.get("/tavole/<id_>/revisioni")
@_voce("mostra", S)
async def revisioni_tavola(id_: str):
    t = await _tavola(id_)
    return [_revisione_out(r) for r in (await db().scalars(select(BimTavolaRevisione).where(BimTavolaRevisione.tavola_id == t.id)
                                                           .order_by(BimTavolaRevisione.ordine.desc()))).all()]  # fmt: skip


@bp.get("/tavole/revisioni/<id_>")
@_voce("mostra", S)
async def leggi_revisione(id_: str):
    """Con il foglio e il contorno di allora."""
    from sqlalchemy.orm import undefer

    r = await _revisione(id_)
    r = await db().scalar(select(BimTavolaRevisione).where(BimTavolaRevisione.id == r.id).options(
        undefer(BimTavolaRevisione.foglio), undefer(BimTavolaRevisione.contorno)).execution_options(populate_existing=True))  # fmt: skip
    return {**_revisione_out(r), "foglio": r.foglio, "contorno": r.contorno}


@bp.get("/tavole/revisioni/<id_>/pdf")
@_voce("usa", S)
async def pdf_revisione(id_: str):
    r = await _revisione(id_)
    base = await _base()
    p = await asyncio.to_thread(T.pdf_revisione, base, r.percorso, r.sha256)
    f = send_file(p, mimetype="application/pdf", as_attachment=request.args.get("scarica") in ("1", "true"),
                  download_name=T.ripulisci(f"{r.numero}_{r.titolo}_rev{r.indice}") + ".pdf", conditional=True, etag=r.sha256)  # fmt: skip
    f.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    f.headers["X-Content-Type-Options"] = "nosniff"
    return f


@bp.get("/tavole/revisioni/<id_>/immagine")
@_voce("mostra", S)
async def immagine_revisione(id_: str):
    r = await _revisione(id_)
    base, larga = await _base(), min(4000, max(200, request.args.get("larga", 1600, type=int)))
    return _immagine(await asyncio.to_thread(lambda: P.immagine(T.pdf_revisione(base, r.percorso, r.sha256), larga)), f"{r.id}-{larga}")


@bp.get("/tavole/revisioni/confronto")
@_voce("mostra", S)
async def confronto_revisioni():
    """PNG con le due revisioni sovrapposte: rosso = tolto, blu = aggiunto, nero = uguale. `X-Diversi`: quota di punti diversi."""
    prima, dopo = await _revisione(request.args.get("prima")), await _revisione(request.args.get("dopo"))
    if prima.tavola_id != dopo.tavola_id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Si confrontano due revisioni della stessa tavola")
    base, larga = await _base(), min(5000, max(400, request.args.get("larga", 2400, type=int)))
    png, diversi = await asyncio.to_thread(lambda: P.confronto(
        T.pdf_revisione(base, prima.percorso, prima.sha256), T.pdf_revisione(base, dopo.percorso, dopo.sha256), larga))  # fmt: skip
    r = _immagine(png, f"{prima.id}-{dopo.id}-{larga}")
    r.headers["X-Diversi"] = f"{diversi:.6f}"
    return r


class EmetteIn(BaseModel):
    stampa_id: str


@bp.post("/tavole/revisioni")
@_voce("usa", S)
async def emetti():
    """Chiude un'emissione (stampa con scopo «emissione»): tutte le tavole insieme o nessuna."""
    from sqlalchemy.orm import undefer

    s = _mia(await _stampa(corpo(EmetteIn).stampa_id))
    if s.scopo != "emissione" or s.stato != APERTA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa emissione è già chiusa" if s.scopo == "emissione" else "Questa stampa non è un'emissione")
    righe = await _righe_stampa(s.id)
    if mancano := [r.numero for r in righe if r.stato != FATTA]:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Non tutte le tavole hanno il loro PDF ({', '.join(mancano[:10])}): non è stato emesso niente")
    base, dati, fatte, messi = await _base(True), s.opzioni["revisione"], [], {}

    def annulla() -> None:
        for relativo, _, _ in messi.values():
            T.togli_revisione(base, relativo)

    ordini = {t: r.ordine + 1 for t, r in (await _ultime([r.tavola_id for r in righe])).items()}  # solo per il nome del file
    # prima i file, che su una condivisione di rete possono durare minuti: in quel tempo nessuna transazione e nessun blocco
    await db().commit()
    try:
        for r in righe:
            messi[r.tavola_id] = await asyncio.to_thread(T.archivia_revisione, base, s.id, r.tavola_id, ordini.get(r.tavola_id, 1), r.sha256)
        # chi chiude l'emissione è uno solo, anche con due richieste insieme
        presa = await db().execute(update(BimStampa).where(BimStampa.id == s.id, BimStampa.stato == APERTA).values(stato=EMESSA)
                                   .execution_options(synchronize_session=False))  # fmt: skip
        if not presa.rowcount:
            raise ErroreApi(HTTPStatus.CONFLICT, "Questa emissione è già chiusa")
        tavole = {t.id: t for t in (await db().scalars(select(BimTavola).where(BimTavola.id.in_([r.tavola_id for r in righe]), BimTavola.eliminato_il.is_(None))
                                                       .options(undefer(BimTavola.foglio)).order_by(BimTavola.id).with_for_update()
                                                       .execution_options(populate_existing=True))).all()}  # fmt: skip
        if cambiate := [r.numero for r in righe if r.tavola_id not in tavole or tavole[r.tavola_id].aggiornato_il != r.foglio_del]:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Tavole cambiate mentre si preparavano i PDF: {', '.join(cambiate[:10])}. Rifare l'emissione")
        ultime = await _ultime(tavole)
        contorni = await _contorni(list(tavole.values()), {r.tavola_id: _revisione_nuova(s, r) for r in righe})
        stati = await _stati({t.serie_id for t in tavole.values()})
        for r in righe:
            t = tavole[r.tavola_id]
            relativo, dimensione, sha = messi[t.id]
            nuova = BimTavolaRevisione(
                id=str(uuid.uuid4()), ente_id=ente_id(), tavola_id=t.id, indice=r.indice, ordine=ultime[t.id].ordine + 1 if t.id in ultime else 1,
                descrizione=dati["descrizione"], data=date.fromisoformat(dati["data"]), autore=dati["autore"], numero=t.numero, titolo=t.titolo,
                formato=t.formato, scale=t.scale, stato_serie=stati[t.serie_id], foglio=t.foglio, contorno=contorni[t.id], percorso=relativo,
                dimensione=dimensione, sha256=sha, stampa_id=s.id, emessa_da=utente().username, emessa_il=adesso())  # fmt: skip
            db().add(nuova)
            r.revisione_id = nuova.id
            fatte.append(nuova)
        s.stato, s.finita_il, s.riuscite = EMESSA, adesso(), len(fatte)
        audit(db(), utente(), "bim_stampa", s.id, "EMISSIONE", {"tavole": [f"{x.numero} rev. {x.indice}" for x in fatte], "descrizione": dati["descrizione"]})
        await db().commit()
    except BaseException as e:
        await db().rollback()
        await asyncio.to_thread(annulla)
        if isinstance(e, IntegrityError):
            raise ErroreApi(HTTPStatus.CONFLICT, "Un'altra emissione ha già usato questo indice: rifare l'emissione") from e
        raise
    await asyncio.to_thread(T.togli_stampa, base, s.id)  # i PDF ora stanno fra le revisioni
    return [_revisione_out(x) for x in fatte], HTTPStatus.CREATED


# --- stampe ---------------------------------------------------------------------------------------------------------


class RevisioneNuova(BaseModel):
    indice: Annotated[Testo, Field(pattern=r"^[A-Za-z0-9.]{1,10}$")] | None = None  # None: il successivo di ogni tavola
    descrizione: Annotated[Testo, Field(min_length=1, max_length=500)]
    data: date | None = None
    autore: Annotated[Testo, Field(max_length=255)] | None = None


class OpzioniIn(BaseModel):
    uscita: Literal["unico", "serie", "zip"] = "unico"
    nome: Annotated[Testo, Field(max_length=200)] = T.NOME_PREDEFINITO
    titolo: Annotated[Testo, Field(min_length=1, max_length=200)] = "Tavole"
    formato: Literal["A4", "A3", "A2", "A1", "A0"] | None = None
    colori: Literal["colori", "grigi", "nero"] = "colori"
    spessori: float = Field(default=1, ge=0.25, le=4)
    senza_segnalazioni: bool = False
    filigrana: Annotated[Testo, Field(max_length=40)] = ""
    non_approvata: bool = False  # scrive «NON APPROVATA» sulle tavole delle serie non approvate
    elenco: bool = True

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str) -> str:
        return T.controlla_modello_nome(v or T.NOME_PREDEFINITO)


class StampaIn(BaseModel):
    tavole: list[str] = Field(min_length=1, max_length=MAX_TAVOLE)
    scopo: Literal["stampa", "emissione"] = "stampa"
    sorgente: Literal["attuale", "emessa"] = "attuale"
    opzioni: OpzioniIn = OpzioniIn()
    revisione: RevisioneNuova | None = None


async def _stampa(id_: str) -> BimStampa:
    s = await db().scalar(select(BimStampa).where(BimStampa.id == id_, BimStampa.ente_id == ente_id()))
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Stampa non trovata")
    return s


def _mia(s: BimStampa) -> BimStampa:
    if s.creato_da != utente().username:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La stampa è di un altro utente")
    return s


async def _righe_stampa(id_: str) -> list[BimStampaTavola]:
    return list((await db().scalars(select(BimStampaTavola).where(BimStampaTavola.stampa_id == id_).order_by(BimStampaTavola.posizione)
                                    .execution_options(populate_existing=True))).all())  # fmt: skip


def _stampa_out(s: BimStampa, righe: list[BimStampaTavola] | None = None) -> dict[str, Any]:
    fuori = _campi(s, "id", "scopo", "sorgente", "opzioni", "stato", "totale", "riuscite", "errore", "creato_da", "creato_il", "finita_il")
    fuori["file"] = [{k: f.get(k) for k in ("nome", "dimensione", "pagine")} for f in s.file or []]
    fuori["file_disponibili"] = bool(s.file) and s.file_tolti_il is None
    if righe is not None:
        fuori["tavole"] = [_campi(r, "tavola_id", "posizione", "numero", "titolo", "indice", "stato", "errore", "dimensione") for r in righe]
    return fuori


async def _stampa_intera(s: BimStampa, righe: list[BimStampaTavola]) -> dict[str, Any]:
    """Con le tavole e la loro serie: in una stampa di più serie «101» da solo non dice quale."""
    fuori = _stampa_out(s, righe)
    q = select(BimTavola.id, BimSerie.codice, BimSerie.titolo).join(BimSerie, BimSerie.id == BimTavola.serie_id).where(BimTavola.id.in_([r.tavola_id for r in righe]))
    nomi = {i: codice or titolo for i, codice, titolo in (await db().execute(q)).all()}
    for t in fuori["tavole"]:
        t["serie"] = nomi.get(t["tavola_id"])
    return fuori


async def _pulisci_vecchie() -> None:
    """I file delle stampe vecchie (la riga del registro resta)."""
    limite = adesso() - timedelta(days=T.GIORNI_STAMPE)
    vecchie = (await db().scalars(select(BimStampa).where(BimStampa.ente_id == ente_id(), BimStampa.creato_il < limite, BimStampa.file_tolti_il.is_(None),
                                                          BimStampa.stato != IN_CORSO).limit(50))).all()  # fmt: skip
    if vecchie:
        base = await _base()
        for s in vecchie:
            await asyncio.to_thread(T.togli_stampa, base, s.id)
            s.file_tolti_il = adesso()
            if s.stato == APERTA:
                s.stato = ANNULLATA


@bp.post("/tavole/stampe")
@_voce("usa", S)
async def nuova_stampa():
    """Apre una stampa o un'emissione. Con la sorgente «emessa» le tavole sono già pronte (o segnate in errore): basta `componi`."""
    dati = corpo(StampaIn)
    ids = list(dict.fromkeys(dati.tavole))
    trovate = {t.id: t for t in (await db().scalars(select(BimTavola).join(BimSerie, BimSerie.id == BimTavola.serie_id).where(
        BimTavola.id.in_(ids), BimTavola.ente_id == ente_id(), BimTavola.eliminato_il.is_(None), BimSerie.eliminato_il.is_(None)))).all()}  # fmt: skip
    if len(trovate) != len(ids):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Alcune tavole scelte non ci sono più: rileggere l'elenco")
    ultime = await _ultime(ids)
    opzioni = dati.opzioni.model_dump()
    indici: dict[str, str | None] = {t: r.indice for t, r in ultime.items()}
    emissione = dati.scopo == "emissione"
    if emissione:
        if dati.revisione is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per emettere servono indice e descrizione della revisione")
        modi = dict((await db().execute(select(BimSerie.id, BimSerie.indici).where(BimSerie.id.in_({t.serie_id for t in trovate.values()})))).all())
        usati: dict[str, set[str]] = {}
        for t, i in (await db().execute(select(BimTavolaRevisione.tavola_id, BimTavolaRevisione.indice).where(BimTavolaRevisione.tavola_id.in_(ids)))).all():
            usati.setdefault(t, set()).add(i.casefold())
        for t in ids:
            indici[t] = dati.revisione.indice or T.indice_dopo(indici.get(t), modi[trovate[t].serie_id])
            if indici[t].casefold() in usati.get(t, set()):
                raise ErroreApi(HTTPStatus.CONFLICT, f"La tavola {trovate[t].numero} ha già la revisione {indici[t]}")
        opzioni["revisione"] = {"indice": dati.revisione.indice, "descrizione": T._pulito(dati.revisione.descrizione),
                                "data": (dati.revisione.data or date.today()).isoformat(),
                                "autore": dati.revisione.autore or utente().nome_completo or utente().username}  # fmt: skip
        # ciò che si emette è la tavola com'è: niente filigrane, riduzioni o colori cambiati
        opzioni |= {"formato": None, "colori": "colori", "spessori": 1, "filigrana": "", "non_approvata": False}
    await _base(True)
    await _pulisci_vecchie()
    emessa = dati.sorgente == "emessa" and not emissione
    s = BimStampa(id=str(uuid.uuid4()), ente_id=ente_id(), scopo=dati.scopo, sorgente="emessa" if emessa else "attuale", opzioni=opzioni,
                  totale=len(ids), creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(s)
    await db().flush()
    righe = []
    for i, id_ in enumerate(ids):
        r = BimStampaTavola(stampa_id=s.id, tavola_id=id_, posizione=i, numero=trovate[id_].numero, titolo=trovate[id_].titolo, indice=indici.get(id_),
                            stato=DA_FARE)  # fmt: skip
        if emessa:
            u = ultime.get(id_)
            r.stato, r.errore, r.revisione_id = (FATTA, None, u.id) if u else (IN_ERRORE, "Nessuna revisione emessa", None)
        righe.append(r)
        db().add(r)
    s.riuscite = sum(r.stato == FATTA for r in righe)
    audit(db(), utente(), "bim_stampa", s.id, "CREAZIONE", {"scopo": s.scopo, "sorgente": s.sorgente, "tavole": len(ids)})
    await db().commit()
    return await _stampa_intera(s, righe), HTTPStatus.CREATED


@bp.get("/tavole/stampe")
@_voce("mostra", S)
async def registro_stampe():
    righe = (await db().scalars(select(BimStampa).where(BimStampa.ente_id == ente_id()).order_by(BimStampa.creato_il.desc()).limit(limite_righe(200)))).all()
    return [_stampa_out(s) for s in righe]


@bp.get("/tavole/stampe/<id_>")
@_voce("mostra", S)
async def leggi_stampa(id_: str):
    s = await _stampa(id_)
    return await _stampa_intera(s, await _righe_stampa(s.id))


async def _riga_aperta(id_: str, tavola_id: str) -> tuple[BimStampa, BimStampaTavola]:
    s = await _stampa(id_)
    r = await db().get(BimStampaTavola, (s.id, tavola_id))
    if r is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "La tavola non è in questa stampa")
    _mia(s)
    if s.stato in (EMESSA, ANNULLATA, IN_CORSO) or s.sorgente == "emessa" or s.file_tolti_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "La stampa è chiusa: aprirne una nuova")
    return s, r


@bp.put("/tavole/stampe/<id_>/tavole/<tavola_id>")
@_voce("usa", S)
async def carica_pdf(id_: str, tavola_id: str):
    """Un pezzo del PDF di una tavola: `da` = primo byte del pezzo, `totale` e `sha256` del file intero, `foglio_del` = aggiornato_il del
    foglio disegnato. Con l'ultimo pezzo il PDF si controlla e la tavola è fatta."""
    s, r = await _riga_aperta(id_, tavola_id)
    a = request.args
    da, totale, sha = a.get("da", 0, type=int), a.get("totale", type=int), (a.get("sha256") or "").lower()
    if totale is None or not 0 < totale <= T.MAX_PDF or da < 0 or len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Servono da, totale e sha256 del PDF")
    try:
        foglio_del = datetime.fromisoformat(a["foglio_del"]) if a.get("foglio_del") else None
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "foglio_del non valido") from e
    base = await _base(True)
    await _libera()
    arrivati = await asyncio.to_thread(T.scrivi_pezzo, base, s.id, tavola_id, da, request.stream, totale)
    if arrivati < totale:
        return {"arrivati": arrivati}
    ora = await db().scalar(select(BimTavola.aggiornato_il).where(BimTavola.id == tavola_id, BimTavola.eliminato_il.is_(None)))
    if s.scopo == "emissione" and (foglio_del is None or foglio_del != ora):
        raise ErroreApi(HTTPStatus.CONFLICT, "La tavola è cambiata mentre si disegnava: riprovare")
    await asyncio.to_thread(T.chiudi_pdf, base, s.id, tavola_id, totale, sha)
    r.stato, r.errore, r.dimensione, r.sha256, r.foglio_del = FATTA, None, totale, sha, foglio_del
    await _conta(s)
    return {"arrivati": arrivati, "stato": FATTA}


async def _conta(s: BimStampa) -> None:
    await db().flush()
    s.riuscite = await db().scalar(select(func.count()).select_from(BimStampaTavola).where(BimStampaTavola.stampa_id == s.id, BimStampaTavola.stato == FATTA))
    await db().commit()


class ErroreIn(BaseModel):
    messaggio: Annotated[Testo, Field(max_length=2000)] = "Errore senza spiegazione"


@bp.post("/tavole/stampe/<id_>/tavole/<tavola_id>/errore")
@_voce("usa", S)
async def tavola_non_riuscita(id_: str, tavola_id: str):
    s, r = await _riga_aperta(id_, tavola_id)
    r.stato, r.errore, r.dimensione, r.sha256 = IN_ERRORE, corpo(ErroreIn).messaggio, None, None
    await _conta(s)
    return {"stato": IN_ERRORE}


@bp.delete("/tavole/stampe/<id_>")
@_voce("usa", S)
async def annulla_stampa(id_: str):
    """Toglie i file; la riga resta nel registro come annullata (o com'era, se la stampa era finita)."""
    s = await _stampa(id_)
    if s.stato == APERTA and not utente().ha_ruolo(Ruolo.ADMIN):  # il lavoro in corso di un altro non si butta via
        _mia(s)
    if s.stato == IN_CORSO and s.battito_il and s.battito_il > adesso() - FERMA:
        raise ErroreApi(HTTPStatus.CONFLICT, "I file si stanno unendo: attendere la fine")
    await asyncio.to_thread(T.togli_stampa, await _base(), s.id)
    s.file_tolti_il = adesso()
    if s.stato in (APERTA, ERRORE, IN_CORSO):
        s.stato = ANNULLATA
    await db().commit()
    return nessun_contenuto()


async def _voci(s: BimStampa, righe: list[BimStampaTavola], base: Path) -> list[P.Voce]:
    """Le tavole della stampa con i loro dati, anche quelle che nel frattempo sono state eliminate."""
    ids = [r.tavola_id for r in righe]
    tavole = {t.id: t for t in (await db().scalars(select(BimTavola).where(BimTavola.id.in_(ids)))).all()}
    serie = {x["id"]: x for x in await _serie_out(list((await db().scalars(select(BimSerie).where(BimSerie.id.in_({t.serie_id for t in tavole.values()})))).all()))}
    revisioni = {x.id: x for x in (await db().scalars(select(BimTavolaRevisione).where(BimTavolaRevisione.id.in_(
        [r.revisione_id for r in righe if r.revisione_id])))).all()}  # fmt: skip
    ultime = await _ultime(ids)
    contratti = await _righe(Contratto, {x["contratto_id"] for x in serie.values() if x["contratto_id"]})
    sedi = await _righe(Sede, {x["sede_id"] for x in serie.values()})
    o, voci = s.opzioni, []
    await _libera()  # qui sotto si rileggono tutti i PDF per controllarne l'impronta
    for r in righe:
        t = tavole[r.tavola_id]
        x = serie[t.serie_id]
        ultima = ultime.get(t.id)
        rev = revisioni.get(r.revisione_id) if s.sorgente == "emessa" else ultima
        c, sede = contratti.get(x["contratto_id"]), sedi.get(x["sede_id"])
        formato = rev.formato if s.sorgente == "emessa" and rev else t.formato
        scala = rev.scale if s.sorgente == "emessa" and rev else t.scale
        titolo, numero = (rev.titolo, rev.numero) if s.sorgente == "emessa" and rev else (r.titolo, r.numero)
        quando = T.data_it(rev.data) if rev else ""
        percorso, errore = None, r.errore or ("" if r.stato == FATTA else "Non disegnata")
        if r.stato == FATTA:
            try:
                percorso = await asyncio.to_thread(T.pdf_revisione, base, rev.percorso, rev.sha256) if s.sorgente == "emessa" else await asyncio.to_thread(
                    _pdf_pronto, base, s.id, t.id, r.sha256)  # fmt: skip
            except A.ErroreArchivio as e:
                errore = r.errore = str(e)
                r.stato = IN_ERRORE
        if s.sorgente == "emessa" and rev:  # vale lo stato del disegno emesso: allora, o adesso se da allora non è cambiato
            approvata = rev.stato_serie == "approvata" or (x["stato"] == "approvata" and ultima is not None and rev.id == ultima.id and t.aggiornato_il <= rev.emessa_il + timedelta(seconds=1))
        else:  # un PDF disegnato prima dell'ultima modifica non è quello approvato
            approvata = x["stato"] == "approvata" and r.foglio_del in (None, t.aggiornato_il)
        filigrana = "NON APPROVATA" if o.get("non_approvata") and not approvata else o.get("filigrana") or ""
        voci.append(P.Voce(
            percorso=percorso, numero=numero, titolo=titolo, sede=x["sede"] or "", serie=" ".join(y for y in (x["codice"], x["titolo"]) if y),
            serie_id=t.serie_id, formato=formato, scala=scala, revisione=rev.indice if rev else "", data=quando, stato=x["stato_nome"], errore=errore,
            filigrana=filigrana, valori={
                "numero": numero, "titolo": titolo, "revisione": rev.indice if rev else "", "serie": x["titolo"], "codice_serie": x["codice"],
                "sede": sede.denominazione if sede else "", "sede_codice": sede.codice if sede else "", "formato": formato, "scala": scala, "data": quando,
                "contratto": c.codice if c else "", "cig": c.cig if c else "", "posizione": f"{r.posizione + 1:03d}"}))  # fmt: skip
    return voci


def _pdf_pronto(base: Path, stampa_id: str, tavola_id: str, sha256: str | None) -> Path:
    p = T.pdf_stampa(base, stampa_id, tavola_id)
    if not p.is_file() or A.impronta(p) != sha256:
        raise A.ErroreArchivio("Il PDF della tavola non è più nell'archivio: ridisegnarla", 409)
    return p


class ComponiIn(BaseModel):
    incompleta: bool = False  # si fa lo stesso, con scritto che cosa manca


@bp.post("/tavole/stampe/<id_>/componi")
@_voce("usa", S)
async def componi(id_: str):
    """Unisce i PDF in un lavoro a parte (202): lo stato si legge con `GET /tavole/stampe/<id>`."""
    dati, s = corpo(ComponiIn), await _stampa(id_)
    if s.scopo != "stampa" or s.file_tolti_il is not None or s.stato == ANNULLATA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa stampa non si può comporre: aprirne una nuova")
    righe = await _righe_stampa(s.id)
    base = await _base(True)
    voci = await _voci(s, righe, base)
    s.riuscite = sum(v.percorso is not None for v in voci)
    await db().commit()
    mancano = [v for v in voci if v.percorso is None]
    if len(mancano) == len(voci):
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessuna tavola è riuscita: non c'è niente da stampare")
    if mancano and not dati.incompleta:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Mancano {len(mancano)} tavole su {len(voci)}: {', '.join(v.numero for v in mancano[:10])}"
                                             f"{'…' if len(mancano) > 10 else ''}. Riprovarle, oppure comporre un file dichiarato incompleto")  # fmt: skip
    presa = await db().execute(update(BimStampa).where(BimStampa.id == s.id, or_(BimStampa.stato != IN_CORSO, BimStampa.battito_il < adesso() - FERMA)).values(
        stato=IN_CORSO, errore=None, battito_il=adesso(), file=None).execution_options(synchronize_session=False))  # fmt: skip
    await db().commit()
    if not presa.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "I file si stanno già unendo")
    o = s.opzioni
    opzioni = P.Opzioni(uscita=o["uscita"], nome=o["nome"], titolo=o["titolo"], elenco=o["elenco"], lavora=s.sorgente == "emessa", formato=o["formato"],
                        colori=o["colori"], spessori=o["spessori"], autore=ente().nome)  # fmt: skip
    lavoro = asyncio.create_task(_componi(risorse().sessionmaker, s.id, voci, opzioni, base))
    _lavori.add(lavoro)
    lavoro.add_done_callback(_lavori.discard)
    await db().refresh(s)
    return await _stampa_intera(s, righe), HTTPStatus.ACCEPTED


async def _componi(crea_sessione: Any, stampa_id: str, voci: list[P.Voce], o: P.Opzioni, base: Path) -> None:
    async def segna(**valori: Any) -> None:
        async with crea_sessione() as sessione:
            await sessione.execute(update(BimStampa).where(BimStampa.id == stampa_id).values(**valori))
            await sessione.commit()

    try:
        lavoro = asyncio.create_task(asyncio.to_thread(_unisci, voci, o, base, stampa_id))
        while not (await asyncio.wait({lavoro}, timeout=15))[0]:
            await segna(battito_il=adesso())
        await segna(stato=PRONTA, file=lavoro.result(), finita_il=adesso())
    except Exception as e:
        log.warning("Unione della stampa %s non riuscita", stampa_id, exc_info=not isinstance(e, A.ErroreArchivio | P.PdfNonValido))
        spiegato = str(e) if isinstance(e, A.ErroreArchivio | P.PdfNonValido) else str(A.spiega(e, base)) if isinstance(e, OSError) else "Errore interno"
        await segna(stato=ERRORE, errore=f"I PDF non si sono uniti: {spiegato}", finita_il=adesso())


def _unisci(voci: list[P.Voce], o: P.Opzioni, base: Path, stampa_id: str) -> list[dict[str, Any]]:
    cartella = T.cartella_stampa(base, stampa_id) / "file"
    shutil.rmtree(cartella, ignore_errors=True)  # i file di una composizione precedente
    A.controlla_spazio(base, 2 * sum(v.percorso.stat().st_size for v in voci if v.percorso))
    return P.componi(voci, o, cartella)


@bp.get("/tavole/stampe/<id_>/file/<int:n>")
@_voce("usa", S)
async def file_stampa(id_: str, n: int):
    s = await _stampa(id_)
    if s.stato != PRONTA or not s.file or not 0 <= n < len(s.file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è pronto")
    f = s.file[n]
    base = await _base()
    p = await asyncio.to_thread(lambda: A.dentro(T.cartella_stampa(base, s.id), f"file/{f['file']}"))
    if s.file_tolti_il is not None or not await asyncio.to_thread(p.is_file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"I file delle stampe si tengono {T.GIORNI_STAMPE} giorni: rifare la stampa")
    r = send_file(p, mimetype="application/zip" if f["nome"].endswith(".zip") else "application/pdf", as_attachment=True, download_name=f["nome"],
                  conditional=True, etag=f["sha256"])  # fmt: skip
    r.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@bp.get("/tavole/stampe/<id_>/elenco")
@_voce("usa", S)
async def elenco_elaborati(id_: str):
    """L'elenco degli elaborati di una stampa come foglio (?formato=xlsx|ods|csv), con le tavole non riuscite e il motivo."""
    s = await _stampa(id_)
    righe = await _righe_stampa(s.id)
    tolti = s.file_tolti_il is not None or s.scopo == "emissione"
    voci = await _voci(s, righe, await _base())
    await db().rollback()  # qui si legge soltanto
    tabella = P.righe_elenco(voci)
    if tolti:  # senza più i file conta com'era andata
        for r, riga in zip(righe, tabella, strict=True):
            riga[-2], riga[-1] = ("sì", "") if r.stato == FATTA else ("no", r.errore or "")
    return allegato_foglio(P.TITOLI_ELENCO, tabella, "elenco_elaborati", formato_foglio("xlsx"), "Elaborati")
