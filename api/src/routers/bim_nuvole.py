"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): rilievi, cioè nuvole di punti sovrapposte ai modelli.

- `GET|POST /nuvole`, `GET|PATCH|DELETE /nuvole/<id>`; `?eliminate=1` = solo quelle eliminate che occupano ancora spazio
- `POST /nuvole/<id>/ripristina|riprepara|libera`; `GET /nuvole/<id>/originale` (con «Usa»)
- `GET /nuvole/<id>/indice/<impronta>` e `GET /nuvole/<id>/blocchi/<impronta>/<da>-<a>`: i punti preparati, a blocchi (byte da
  incluso, a escluso). L'impronta cambia a ogni preparazione: un blocco non cambia mai e il browser lo conserva
- `PUT /nuvole/<id>/allineamento` a mano o con coppie di punti (gli scarti li calcola il server)
- `GET|PUT /nuvole/limiti`, `GET /nuvole/archivio?cartella=`

I file si caricano a pezzi con `/caricamenti` di bim.py (`tipo: "nuvola"`); la preparazione la fa worker/src/bim_nuvole.py."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any, Literal

from flask import Blueprint, Response, request
from pydantic import BaseModel, Field, FiniteFloat, StringConstraints, field_validator, model_validator
from sqlalchemy import select, update

from common import percorsi
from common.bim import archivio as A
from common.bim import nuvole as N
from common.bim.modelli import ERRORE, IN_CODA, IN_CORSO, PRONTO, BimCaricamento, BimImpostazioni, adesso
from common.bim.modelli_nuvole import LIMITI, MASSIMI, MINIMI, BimNuvola, limiti_ente
from common.dati_ente.modelli import Padiglione, Sede
from deps import audit, db, ente_id, richiede_ente_dati, utente
from routers.bim import (Id, Testo, Titolo, _base, _cambi, _caricamento, _controlla_collegamenti, _iso, _libera, _manda, _righe, _voce,
                         errore_archivio)  # fmt: skip
from web import ErroreApi, corpo, nessun_contenuto

bp = Blueprint("bim_nuvole", __name__, url_prefix="/api/v1/bim")
bp.register_error_handler(A.ErroreArchivio, errore_archivio)
bp.register_error_handler(N.NuvolaNonValida, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

SCHEDA = "modelli"
CAMPI = ("id", "sede_id", "padiglione_id", "titolo", "data_rilievo", "eseguito_da", "note", "nome_file", "formato", "dimensione",
         "conserva_originale", "unita", "asse_su", "passo_mm", "punti_originali", "punti", "spazio_originale", "spazio_dati", "avanzamento",
         "statistiche", "allineamento", "impronta", "stato", "errore", "creato_da", "creato_il", "preparata_il", "aggiornato_il",
         "eliminato_il", "liberata_il")  # fmt: skip


async def _out(righe: list[BimNuvola]) -> list[dict[str, Any]]:
    sedi = await _righe(Sede, {v.sede_id for v in righe if v.sede_id})
    padiglioni = await _righe(Padiglione, {v.padiglione_id for v in righe if v.padiglione_id})
    fuori = []
    for v in righe:
        s, p = sedi.get(v.sede_id), padiglioni.get(v.padiglione_id)
        # dove sta il file di partenza: fra i file dei rilievi, in un'altra cartella dell'archivio, o da nessuna parte
        originale = "archivio" if v.origine_percorso else "copia" if v.spazio_originale else None
        fuori.append({**{k: _iso(getattr(v, k)) for k in CAMPI}, "sede": f"{s.codice} – {s.denominazione}" if s else None,
                      "padiglione": (p.codice + (f" – {p.nome}" if p.nome else "")) if p else None,
                      "originale": originale, "spazio": v.spazio_originale + v.spazio_dati, "visibile": v.impronta is not None})  # fmt: skip
    return fuori


async def _nuvola(id_: str, eliminata: bool = False) -> BimNuvola:
    v = await db().scalar(select(BimNuvola).where(BimNuvola.id == id_, BimNuvola.ente_id == ente_id(),
                                                  BimNuvola.eliminato_il.is_not(None) if eliminata else BimNuvola.eliminato_il.is_(None)))  # fmt: skip
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Rilievo non trovato")
    return v


class _Dati(BaseModel):
    titolo: Titolo
    sede_id: Id | None = None
    padiglione_id: Id | None = None
    data_rilievo: date | None = None
    eseguito_da: Annotated[Testo, Field(max_length=255)] | None = None
    note: Annotated[Testo, Field(max_length=10_000)] | None = None

    @field_validator("data_rilievo")
    @classmethod
    def _non_futura(cls, v: date | None) -> date | None:
        if v is not None and v > date.today():
            raise ValueError("la data del rilievo è nel futuro")
        return v


class NuvolaIn(_Dati):
    caricamento_id: str | None = None
    percorso: str | None = Field(default=None, max_length=1000)
    conserva_originale: bool = True
    unita: Literal["m", "cm", "mm", "ft"] = "m"
    asse_su: Literal["z", "y"] = "z"
    passo_mm: float = Field(default=LIMITI["passo_mm"], ge=0, le=1000)


class NuvolaModifica(_Dati):
    titolo: Titolo = "-"
    conserva_originale: bool = True


class PreparaIn(BaseModel):
    passo_mm: float | None = Field(default=None, ge=0, le=1000)
    unita: Literal["m", "cm", "mm", "ft"] | None = None
    asse_su: Literal["z", "y"] | None = None


Punto = Annotated[list[FiniteFloat], Field(min_length=3, max_length=3)]


class Coppia(BaseModel):
    nuvola: Punto
    modello: Punto


class AllineamentoIn(BaseModel):
    """File: nessuno spostamento. Mano: rotazione (gradi, attorno a Z nel perno) e traslazione (metri). Punti: coppie."""

    modo: Literal["file", "mano", "punti"]
    rotazione: FiniteFloat = Field(default=0, ge=-360, le=360)
    perno: Punto = [0.0, 0.0, 0.0]
    traslazione: Punto = [0.0, 0.0, 0.0]
    coppie: list[Coppia] = Field(default=[], max_length=50)

    @model_validator(mode="after")
    def _coppie(self):
        if self.modo == "punti" and len(self.coppie) < 2:
            raise ValueError("servono almeno due coppie di punti")
        return self


class LimitiIn(BaseModel):
    dimensione_massima_mb: int | None = None
    punti_letti_massimi: int | None = None
    punti_massimi: int | None = None
    spazio_totale_mb: int | None = None
    passo_mm: int | None = None
    memoria_mb: int | None = None

    @model_validator(mode="after")
    def _fra(self):
        for k, v in self.model_dump(exclude_none=True).items():
            if not MINIMI[k] <= v <= MASSIMI[k]:
                raise ValueError(f"{k}: fra {MINIMI[k]} e {MASSIMI[k]}")
        return self


class LiberaIn(BaseModel):
    cosa: Literal["originale", "tutto"]
    conferma: Annotated[str, StringConstraints(strip_whitespace=True)]


# --- limiti e archivio (prima delle rotte con l'id) -------------------------------------------------------


@bp.get("/nuvole/limiti")
@_voce("mostra")
async def limiti():
    base = await percorsi.percorso_ente(db(), ente_id(), "bim")
    stato = await asyncio.to_thread(A.stato_cartella, percorsi.radice(), base)
    return {"limiti": await limiti_ente(db(), ente_id()), "predefiniti": LIMITI, "minimi": MINIMI, "massimi": MASSIMI,
            "occupato": await N.occupato(db(), ente_id()), "libero": stato["spazio_libero"], "formati": [e[1:] for e in N.ESTENSIONI]}  # fmt: skip


@bp.put("/nuvole/limiti")
@_voce("usa", "configurazione")
async def salva_limiti():
    dati = corpo(LimitiIn).model_dump(exclude_none=True)
    riga = await db().get(BimImpostazioni, ente_id(), with_for_update=True)
    if riga is None:
        riga = BimImpostazioni(ente_id=ente_id(), dati={})
        db().add(riga)
    prima = (riga.dati or {}).get("nuvole") or {}
    riga.dati, riga.modificato_da = {**(riga.dati or {}), "nuvole": {**prima, **dati}}, utente().username
    audit(db(), utente(), "bim_impostazioni", ente_id(), "MODIFICA", {"nuvole": dati})
    await db().commit()
    return await limiti_ente(db(), ente_id())


@bp.get("/nuvole/archivio")
@_voce("usa", SCHEDA)
async def sfoglia():
    richiede_ente_dati()
    return await asyncio.to_thread(A.naviga, percorsi.radice(), request.args.get("cartella", ""), N.ESTENSIONI)


# --- elenco e dati -----------------------------------------------------------------------------------------


@bp.get("/nuvole")
@_voce("mostra")
async def elenco():
    """?sede_id=&eliminate=1"""
    q = select(BimNuvola).where(BimNuvola.ente_id == ente_id())
    if request.args.get("eliminate") in ("1", "true"):
        q = q.where(BimNuvola.eliminato_il.is_not(None), BimNuvola.liberata_il.is_(None))
    else:
        q = q.where(BimNuvola.eliminato_il.is_(None))
    if (n := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimNuvola.sede_id == n)
    return await _out(list((await db().scalars(q.order_by(BimNuvola.titolo, BimNuvola.creato_il).limit(1000))).all()))


@bp.get("/nuvole/<id_>")
@_voce("mostra")
async def leggi(id_: str):
    return (await _out([await _nuvola(id_)]))[0]


@bp.post("/nuvole")
@_voce("usa", SCHEDA)
async def nuova():
    """Da un caricamento completo (il file si sposta, senza copia) o da un file già in archivio, che resta dov'è."""
    dati = corpo(NuvolaIn)
    if bool(dati.caricamento_id) == bool(dati.percorso):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare caricamento_id oppure percorso")
    await _controlla_collegamenti(dati.sede_id, dati.padiglione_id, None)
    base = await _base(True)
    id_, c = str(uuid.uuid4()), None
    comuni = dati.model_dump(exclude={"caricamento_id", "percorso"})
    v = BimNuvola(id=id_, ente_id=ente_id(), stato=IN_CODA, cartella=N.cartella_di(id_), creato_da=utente().username, creato_il=adesso(), **comuni)
    if dati.percorso:
        richiede_ente_dati()
        sorgente = await asyncio.to_thread(A.dentro, percorsi.radice(), dati.percorso)
        if not await asyncio.to_thread(sorgente.is_file):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "File non trovato nell'archivio")
        dimensione = (await asyncio.to_thread(sorgente.stat)).st_size
        limiti_ = await N.controlla_arrivo(db(), ente_id(), base, sorgente.name, dimensione, copia=False)
        testa = await asyncio.to_thread(_esamina, sorgente, limiti_)
        v.nome_file, v.formato, v.dimensione = sorgente.name[-255:], testa["formato"], dimensione
        v.origine_percorso, v.conserva_originale = sorgente.relative_to(percorsi.radice().resolve()).as_posix(), True
    else:
        c = await _caricamento(dati.caricamento_id)
        if perche := N.rifiuta_formato(c.nome):  # caricamento aperto per un IFC
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, perche)
        sorgente = await asyncio.to_thread(A.file_caricato, base, c.id, c.dimensione, c.pezzo)
        await _libera()  # l'impronta di un file da qualche GB dura
        if c.sha256 and await asyncio.to_thread(A.impronta, sorgente) != c.sha256:
            raise ErroreApi(HTTPStatus.CONFLICT, "Il file arrivato non è uguale a quello di partenza (impronta SHA-256 diversa): ricaricarlo")
        testa = await asyncio.to_thread(_esamina, sorgente, await limiti_ente(db(), ente_id()))
        v.nome_file, v.formato, v.dimensione, v.spazio_originale = c.nome[-255:], testa["formato"], c.dimensione, c.dimensione
        presa = await db().execute(update(BimCaricamento).where(BimCaricamento.id == c.id, BimCaricamento.stato == "aperto")
                                   .values(stato="in_uso", attivita_il=adesso()))  # fmt: skip
        await db().commit()
        if not presa.rowcount:
            raise ErroreApi(HTTPStatus.CONFLICT, "Il caricamento è già in uso")
    v.punti_originali = testa["punti"]
    try:
        if dati.caricamento_id:
            await asyncio.to_thread(N.deposita, base, sorgente, v.cartella, v.formato)
        db().add(v)
        audit(db(), utente(), "bim_nuvola", v.id, "CREAZIONE", {"titolo": v.titolo, "file": v.nome_file, "dimensione": v.dimensione})
        await db().commit()
    except BaseException:
        await db().rollback()
        if dati.caricamento_id:  # il file torna al suo posto: si può riprovare o annullare
            await asyncio.to_thread(N.restituisci, base, N.cartella_di(id_), testa["formato"], sorgente)
            await db().execute(update(BimCaricamento).where(BimCaricamento.id == dati.caricamento_id).values(stato="aperto"))
            await db().commit()
        raise
    if c is not None:
        await asyncio.to_thread(A.chiudi_caricamento, base, dati.caricamento_id)
        await db().delete(await db().merge(c))
        await db().commit()
    return (await _out([v]))[0], HTTPStatus.CREATED


def _esamina(percorso: Path, limiti_: dict[str, int]) -> dict[str, Any]:
    testa = N.esamina(percorso)
    if (testa["punti"] or 0) > limiti_["punti_letti_massimi"]:
        raise N.NuvolaNonValida(f"Il file ha {testa['punti'] // 1_000_000} milioni di punti, il massimo è {limiti_['punti_letti_massimi'] // 1_000_000}: "
                                "sfoltirlo prima, o alzare il limite in Rilievi → Limiti")  # fmt: skip
    return testa


@bp.patch("/nuvole/<id_>")
@_voce("usa", SCHEDA)
async def modifica(id_: str):
    v = await _nuvola(id_)
    dati = corpo(NuvolaModifica).model_dump(exclude_unset=True, mode="python")
    if "sede_id" in dati or "padiglione_id" in dati:
        await _controlla_collegamenti(dati.get("sede_id", v.sede_id), dati.get("padiglione_id", v.padiglione_id), None)
    _cambi(v, dati)
    audit(db(), utente(), "bim_nuvola", v.id, "MODIFICA", {k: _iso(x) for k, x in dati.items()})
    await db().commit()
    return (await _out([v]))[0]


@bp.delete("/nuvole/<id_>")
@_voce("usa", SCHEDA)
async def elimina(id_: str):
    """Eliminazione logica: i file restano finché non si libera lo spazio, e fino ad allora si può ripristinare."""
    v = await _nuvola(id_)
    v.eliminato_il = adesso()
    audit(db(), utente(), "bim_nuvola", v.id, "ELIMINAZIONE", {"titolo": v.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/nuvole/<id_>/ripristina")
@_voce("usa", SCHEDA)
async def ripristina(id_: str):
    v = await _nuvola(id_, eliminata=True)
    if v.liberata_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "I file di questo rilievo sono già stati tolti: va caricato di nuovo")
    v.eliminato_il = None
    audit(db(), utente(), "bim_nuvola", v.id, "RIPRISTINO", {"titolo": v.titolo})
    await db().commit()
    return (await _out([v]))[0]


@bp.post("/nuvole/<id_>/libera")
@_voce("usa", SCHEDA)
async def libera(id_: str):
    """Toglie i file, senza ritorno: l'originale di un rilievo in uso, o tutto di uno già eliminato. [conferma] = il titolo."""
    dati = corpo(LiberaIn)
    v = await _nuvola(id_, eliminata=dati.cosa == "tutto")
    if dati.conferma != v.titolo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per confermare serve il titolo del rilievo, scritto uguale")
    if v.stato == IN_CORSO or (v.stato != PRONTO and dati.cosa == "originale"):
        raise ErroreApi(HTTPStatus.CONFLICT, "La preparazione non è finita: attendere e riprovare")
    base = await _base(True)
    prima = v.spazio_originale + v.spazio_dati
    if dati.cosa == "originale":
        if not v.spazio_originale:
            raise ErroreApi(HTTPStatus.CONFLICT, "L'originale non occupa spazio fra i rilievi" + (": è un file dell'archivio, che non si tocca" if v.origine_percorso else ""))
        await asyncio.to_thread(N.togli_originale, base, v.cartella, v.formato)
        v.spazio_originale, v.conserva_originale = 0, False
    else:
        await asyncio.to_thread(N.svuota, base, v.cartella)
        v.spazio_originale = v.spazio_dati = 0
        v.impronta, v.liberata_il = None, adesso()
    liberati = prima - v.spazio_originale - v.spazio_dati
    audit(db(), utente(), "bim_nuvola", v.id, "LIBERA_SPAZIO", {"titolo": v.titolo, "cosa": dati.cosa, "byte": liberati})
    await db().commit()
    return {"liberati": liberati}


@bp.post("/nuvole/<id_>/riprepara")
@_voce("usa", SCHEDA)
async def riprepara(id_: str):
    """Di nuovo in coda, anche con un altro passo o un'altra unità; intanto si vedono i punti di prima."""
    v = await _nuvola(id_)
    dati = corpo(PreparaIn).model_dump(exclude_none=True)
    await _originale(v)
    r = await db().execute(update(BimNuvola).where(BimNuvola.id == v.id, BimNuvola.stato.in_((PRONTO, ERRORE, IN_CODA))).values(
        stato=IN_CODA, errore=None, tentativi=0, prossimo_il=None, avanzamento=0, **dati))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "La preparazione è già in corso")
    audit(db(), utente(), "bim_nuvola", v.id, "RIPREPARAZIONE", dati)
    await db().commit()
    await db().refresh(v)
    return (await _out([v]))[0]


# --- file ----------------------------------------------------------------------------------------------------


async def _originale(v: BimNuvola) -> Path:
    if v.origine_percorso:
        p = await asyncio.to_thread(A.dentro, percorsi.radice(), v.origine_percorso)
    else:
        p = await asyncio.to_thread(A.dentro, await _base(), f"{v.cartella}/{N.nome_originale(v.formato)}")
    if not await asyncio.to_thread(p.is_file):
        raise A.ErroreArchivio("Il file di partenza non è stato conservato" if not v.conserva_originale else
                               "Il file di partenza non è più nell'archivio", 409)  # fmt: skip
    return p


@bp.get("/nuvole/<id_>/originale")
@_voce("usa", SCHEDA)
async def originale(id_: str):
    v = await _nuvola(id_)
    return _manda(await _originale(v), f"{v.id}-{v.dimensione}", "application/octet-stream", v.nome_file)


def _stabile(r: Response) -> Response:
    """L'indirizzo contiene l'impronta della preparazione: il contenuto non cambia più."""
    r.headers["Cache-Control"] = "private, max-age=604800, immutable"
    return r


async def _dati(id_: str, impronta: str, nome: str) -> Path:
    v = await _nuvola(id_)
    if v.impronta is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il rilievo non è ancora pronto: la preparazione è in coda, in corso o non è riuscita")
    if v.impronta != impronta:
        raise ErroreApi(HTTPStatus.GONE, "Il rilievo è stato preparato di nuovo: riaprirlo")
    return await asyncio.to_thread(A.dentro, await _base(), f"{v.cartella}/{v.impronta}/{nome}")


@bp.get("/nuvole/<id_>/indice/<impronta>")
@_voce("mostra")
async def indice(id_: str, impronta: str):
    p = await _dati(id_, impronta, N.INDICE)
    if not await asyncio.to_thread(p.is_file):
        raise A.ErroreArchivio("I punti del rilievo non sono più nell'archivio", 404)
    return _stabile(_manda(p, f"{impronta}-indice", "application/json"))


@bp.get("/nuvole/<id_>/blocchi/<impronta>/<int:da>-<int:a>")
@_voce("mostra")
async def blocco(id_: str, impronta: str, da: int, a: int):
    if not 0 < a - da <= N.MASSIMO_BLOCCO:
        raise ErroreApi(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, "Blocco troppo grande o vuoto")
    p = await _dati(id_, impronta, N.PUNTI)
    etag = f"{impronta}-{da}-{a}"
    if etag in request.if_none_match:
        r = Response(status=HTTPStatus.NOT_MODIFIED)
    else:
        r = Response(await asyncio.to_thread(N.leggi_blocco, p, da, a), mimetype="application/octet-stream")
    r.set_etag(etag)
    return _stabile(r)


# --- allineamento ----------------------------------------------------------------------------------------------


@bp.put("/nuvole/<id_>/allineamento")
@_voce("usa", SCHEDA)
async def allineamento(id_: str):
    v = await _nuvola(id_)
    dati = corpo(AllineamentoIn)
    if dati.modo == "file":
        v.allineamento = None
    elif dati.modo == "punti":
        v.allineamento = N.allinea([c.model_dump() for c in dati.coppie])
    else:
        v.allineamento = dati.model_dump(include={"modo", "rotazione", "perno", "traslazione"})
    audit(db(), utente(), "bim_nuvola", v.id, "ALLINEAMENTO", {
        "modo": dati.modo, **{k: (v.allineamento or {}).get(k) for k in ("rotazione", "traslazione", "errore_mm")}})  # fmt: skip
    await db().commit()
    return (await _out([v]))[0]
