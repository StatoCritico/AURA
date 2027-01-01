"""BIM: piante DXF sotto il modello (31/12/2026, progettazione/aura_bim_correzioni_piante.md). Tutto sotto /api/v1/bim/piante.

- `GET ""?sede_id=`, `POST ""` da un caricamento a pezzi (`/caricamenti`, tipo «dxf») o da un DXF dell'archivio, che si copia
- `GET|PATCH|DELETE /<id>`, `POST /<id>/rileggi`, `GET /<id>/originale` (con «Usa»)
- `GET /<id>/disegno/<impronta>`: le linee pronte per il visualizzatore; l'impronta cambia a ogni lettura
- `PUT /<id>/posizione`: coordinate del file, o due punti del disegno e due del modello (i conti li fa il server)
- `GET /piani?sede_id=` i piani dei modelli della sede, `GET /archivio?cartella=`

La lettura del DXF la fa worker/src/bim_piante.py."""

from __future__ import annotations

import asyncio
import os
import uuid
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, FiniteFloat, model_validator
from sqlalchemy import select, update

from common import percorsi
from common.bim import archivio as A
from common.bim import codici_controllo as CC
from common.bim import piante as P
from common.bim.modelli import ERRORE, IN_CODA, PRONTO, BimCaricamento, adesso
from common.bim.modelli_piante import BimPianta
from common.dati_ente.modelli import Padiglione, Sede
from deps import audit, db, ente_id, richiede_ente_dati, utente
from routers import bim as B
from web import ErroreApi, corpo, nessun_contenuto

bp = Blueprint("bim_piante", __name__, url_prefix="/api/v1/bim/piante")
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)
bp.register_error_handler(P.PiantaNonValida, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

SCHEDA = "modelli"
CAMPI = ("id", "sede_id", "padiglione_id", "titolo", "piano", "quota", "note", "nome_file", "dimensione", "origine_percorso", "unita_file", "unita",
         "layer", "aspetto", "posizione", "statistiche", "impronta", "revisione", "stato", "errore", "creato_da", "creato_il", "modificato_da", "aggiornato_il")  # fmt: skip
Unita = Literal["mm", "cm", "dm", "m", "in", "ft"]
Quota = Annotated[float, Field(ge=-1000, le=10_000, allow_inf_nan=False)]
Punto = Annotated[list[FiniteFloat], Field(min_length=2, max_length=2)]


class Aspetto(BaseModel):
    colore: str = Field(default="disegno", pattern=r"^(disegno|#[0-9a-fA-F]{6})$")
    opacita: float = Field(default=1, ge=0.1, le=1)
    layer_spenti: list[Annotated[str, Field(max_length=255)]] = Field(default_factory=list, max_length=P.MAX_LAYER)
    testi: bool = False
    davanti: bool = False  # anche dietro ai muri e sotto i pavimenti


class PiantaIn(BaseModel):
    titolo: B.Titolo
    sede_id: B.Id
    padiglione_id: B.Id | None = None
    piano: Annotated[B.Testo, Field(max_length=255)] | None = None
    quota: Quota = 0
    unita: Unita | None = None  # None: quella del file
    note: Annotated[B.Testo, Field(max_length=10_000)] | None = None
    caricamento_id: str | None = None
    percorso: str | None = Field(default=None, max_length=1000)


class PiantaModifica(BaseModel):
    revisione: int
    titolo: B.Titolo = "-"
    padiglione_id: B.Id | None = None
    piano: Annotated[B.Testo, Field(max_length=255)] | None = None
    quota: Quota = 0
    unita: Unita = "m"
    note: Annotated[B.Testo, Field(max_length=10_000)] | None = None
    aspetto: Aspetto | None = None


class PosizioneIn(BaseModel):
    """File: coordinate del disegno. Punti: due sul disegno (nella sua unità, coordinate del file) e gli stessi due sul modello (metri)."""

    revisione: int
    modo: Literal["file", "punti"]
    disegno: list[Punto] = []
    modello: list[Punto] = []
    tieni_scala: bool = False

    @model_validator(mode="after")
    def _due(self):
        if self.modo == "punti" and (len(self.disegno) != 2 or len(self.modello) != 2):
            raise ValueError("servono due punti sul disegno e due sul modello")
        return self


async def _pianta(id_: str) -> BimPianta:
    p = await db().scalar(select(BimPianta).where(BimPianta.id == id_, BimPianta.ente_id == ente_id(), BimPianta.eliminato_il.is_(None)))
    if p is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pianta non trovata")
    return p


async def _out(righe: list[BimPianta]) -> list[dict[str, Any]]:
    sedi = await B._righe(Sede, {p.sede_id for p in righe})
    padiglioni = await B._righe(Padiglione, {p.padiglione_id for p in righe if p.padiglione_id})
    fuori = []
    for p in righe:
        s, d = sedi.get(p.sede_id), padiglioni.get(p.padiglione_id)
        k = P.UNITA.get(p.unita or "")
        riquadro = (p.statistiche or {}).get("riquadro")
        fuori.append({**{c: B._iso(getattr(p, c)) for c in CAMPI}, "sede": f"{s.codice} – {s.denominazione}" if s else None,
                      "padiglione": (d.codice + (f" – {d.nome}" if d.nome else "")) if d else None, "metri_per_unita": k,
                      # quanto è grande con l'unità scelta: il modo più semplice per accorgersi che è sbagliata
                      "misura_m": [round((riquadro[2] - riquadro[0]) * k, 2), round((riquadro[3] - riquadro[1]) * k, 2)] if riquadro and k else None,
                      "avviso_scala": P.avviso_scala(p.posizione["scala_trovata"], p.unita) if p.posizione and p.unita else None})  # fmt: skip
    return fuori


@bp.get("/archivio")
@B._voce("usa", SCHEDA)
async def sfoglia():
    richiede_ente_dati()
    return await asyncio.to_thread(A.naviga, percorsi.radice(), request.args.get("cartella", ""), (".dxf",))


@bp.get("/piani")
@B._voce("mostra")
async def piani():
    """I piani dei modelli pronti della sede, con la quota: per associare una pianta senza scriverla a mano."""
    sede = request.args.get("sede_id", type=int)
    if sede is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare la sede")
    scelti, _ = await CC.pronti(db(), ente_id(), sede)
    if not scelti:
        return []
    base = await B._base()
    await B._libera()

    def leggi() -> list[dict[str, Any]]:
        fuori = []
        for m, v in scelti:
            try:
                fuori += [{**p, "modello": m.titolo, "versione": v.id} for p in P.piani_indice(A.dentro(base, f"{v.cartella}/{A.INDICE}"))]
            except (OSError, EOFError):
                continue
        return fuori

    return await asyncio.to_thread(leggi)


@bp.get("")
@B._voce("mostra")
async def elenco():
    """?sede_id="""
    q = select(BimPianta).where(BimPianta.ente_id == ente_id(), BimPianta.eliminato_il.is_(None))
    if (n := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimPianta.sede_id == n)
    return await _out(list((await db().scalars(q.order_by(BimPianta.quota, BimPianta.titolo).limit(1000))).all()))


@bp.get("/<id_>")
@B._voce("mostra")
async def leggi_pianta(id_: str):
    return (await _out([await _pianta(id_)]))[0]


@bp.post("")
@B._voce("usa", SCHEDA)
async def nuova():
    dati = corpo(PiantaIn)
    if bool(dati.caricamento_id) == bool(dati.percorso):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare caricamento_id oppure percorso")
    await B._controlla_collegamenti(dati.sede_id, dati.padiglione_id, None)
    base = await B._base(True)
    id_, c = str(uuid.uuid4()), None
    p = BimPianta(id=id_, ente_id=ente_id(), stato=IN_CODA, revisione=1, cartella=f"{P.CARTELLA}/{id_}", creato_da=utente().username, creato_il=adesso(),
                  **dati.model_dump(exclude={"caricamento_id", "percorso"}))  # fmt: skip
    if dati.percorso:
        richiede_ente_dati()
        sorgente = await asyncio.to_thread(A.dentro, percorsi.radice(), dati.percorso)
        if not sorgente.name.lower().endswith(".dxf") or not await asyncio.to_thread(sorgente.is_file):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "File DXF non trovato nell'archivio")
        nome, atteso = sorgente.name, None
        p.origine_percorso = sorgente.relative_to(percorsi.radice().resolve()).as_posix()
    else:
        c = await B._caricamento(dati.caricamento_id)
        if not c.nome.lower().endswith(".dxf"):  # caricamento aperto per un IFC
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Serve un file .dxf")
        sorgente, nome, atteso = await asyncio.to_thread(A.file_caricato, base, c.id, c.dimensione, c.pezzo), c.nome, c.sha256
        presa = await db().execute(update(BimCaricamento).where(BimCaricamento.id == c.id, BimCaricamento.stato == "aperto").values(stato="in_uso", attivita_il=adesso()))
        await db().commit()
        if not presa.rowcount:
            raise ErroreApi(HTTPStatus.CONFLICT, "Il caricamento è già in uso")
    await B._libera()
    try:
        p.sha256, p.dimensione = await asyncio.to_thread(_copia, base, sorgente, f"{p.cartella}/{P.ORIGINALE}")
        if atteso and p.sha256 != atteso:
            raise A.ErroreArchivio("Il file arrivato non è uguale a quello di partenza (impronta SHA-256 diversa): ricaricarlo", 409)
        p.nome_file = nome[-255:]
        db().add(p)
        audit(db(), utente(), "bim_pianta", p.id, "CREAZIONE", {"titolo": p.titolo, "file": p.nome_file, "piano": p.piano})
        await db().commit()
    except BaseException:
        await db().rollback()
        await asyncio.to_thread(_butta, base, p.cartella)
        if c is not None:  # si può riprovare o annullare
            await db().execute(update(BimCaricamento).where(BimCaricamento.id == dati.caricamento_id).values(stato="aperto"))
            await db().commit()
        raise
    if c is not None:
        await asyncio.to_thread(A.chiudi_caricamento, base, dati.caricamento_id)
        await db().delete(await db().merge(c))
        await db().commit()
    return (await _out([p]))[0], HTTPStatus.CREATED


def _copia(base: Path, sorgente: Path, relativo: str) -> tuple[str, int]:
    try:
        dimensione = sorgente.stat().st_size
        if dimensione > P.MAX_MB * 1024 * 1024:
            raise A.ErroreArchivio(f"File troppo grande: una pianta DXF ha al massimo {P.MAX_MB} MB. Nel CAD lasciare solo la pianta che serve", 413)
        A.controlla_spazio(base, dimensione)
        with open(sorgente, "rb") as f:
            P.controlla(f.read(64))
            f.seek(0)
            _, n, sha = A.salva_file(base, relativo, f, P.MAX_MB * 1024 * 1024)
        return sha, n
    except OSError as e:
        raise A.spiega(e, base) from e


def _butta(base: Path, cartella: str) -> None:
    try:
        c = A.dentro(base, cartella)
        (c / P.ORIGINALE).unlink(missing_ok=True)
        os.rmdir(c)
    except (OSError, A.ErroreArchivio):
        pass


async def _cambia(p: BimPianta, revisione: int, valori: dict[str, Any]) -> dict[str, Any]:
    r = await db().execute(update(BimPianta).where(BimPianta.id == p.id, BimPianta.revisione == revisione).values(
        **valori, revisione=BimPianta.revisione + 1, modificato_da=utente().username, aggiornato_il=adesso()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, "Intanto un altro utente ha cambiato questa pianta: riaprirla e riprovare")
    await db().commit()
    await db().refresh(p)
    return (await _out([p]))[0]


@bp.patch("/<id_>")
@B._voce("usa", SCHEDA)
async def modifica(id_: str):
    p = await _pianta(id_)
    dati = corpo(PiantaModifica)
    valori = dati.model_dump(exclude_unset=True, exclude={"revisione"})
    if "padiglione_id" in valori:
        await B._controlla_collegamenti(p.sede_id, valori["padiglione_id"], None)
    if "unita" in valori and p.posizione and valori["unita"] != p.unita:
        # i due punti restano gli stessi: con un'altra unità cambia la scala trovata
        valori["posizione"] = _posizione(p.posizione["disegno"], p.posizione["modello"], valori["unita"], p.posizione["tieni_scala"])
    if not valori:
        return (await _out([p]))[0]
    audit(db(), utente(), "bim_pianta", p.id, "MODIFICA", {k: v for k, v in valori.items() if k != "aspetto"})
    return await _cambia(p, dati.revisione, valori)


def _posizione(disegno: list, modello: list, unita: str, tieni: bool) -> dict[str, Any]:
    return {**P.due_punti(disegno, modello, P.UNITA[unita], tieni), "disegno": disegno, "modello": modello, "tieni_scala": tieni}


@bp.put("/<id_>/posizione")
@B._voce("usa", SCHEDA)
async def posizione(id_: str):
    p = await _pianta(id_)
    dati = corpo(PosizioneIn)
    if p.unita is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "La pianta non è ancora pronta: la lettura è in coda, in corso o non è riuscita")
    nuova_ = None if dati.modo == "file" else _posizione(dati.disegno, dati.modello, p.unita, dati.tieni_scala)
    audit(db(), utente(), "bim_pianta", p.id, "POSIZIONE", nuova_ or {"modo": "file"})
    return await _cambia(p, dati.revisione, {"posizione": nuova_})


@bp.post("/<id_>/rileggi")
@B._voce("usa", SCHEDA)
async def rileggi(id_: str):
    """Di nuovo in coda, dopo un errore o un aggiornamento di AURA; intanto si vede il disegno di prima."""
    p = await _pianta(id_)
    r = await db().execute(update(BimPianta).where(BimPianta.id == p.id, BimPianta.stato.in_((PRONTO, ERRORE, IN_CODA))).values(
        stato=IN_CODA, errore=None, tentativi=0, prossimo_il=None).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "La lettura è già in corso")
    await db().commit()
    await db().refresh(p)
    return (await _out([p]))[0]


@bp.delete("/<id_>")
@B._voce("usa", SCHEDA)
async def elimina(id_: str):
    """Eliminazione logica: il file resta nell'archivio."""
    p = await _pianta(id_)
    p.eliminato_il = adesso()
    audit(db(), utente(), "bim_pianta", p.id, "ELIMINAZIONE", {"titolo": p.titolo})
    await db().commit()
    return nessun_contenuto()


async def _file(p: BimPianta, nome: str) -> Path:
    percorso = await asyncio.to_thread(A.dentro, await B._base(), f"{p.cartella}/{nome}")
    if not await asyncio.to_thread(percorso.is_file):
        raise A.ErroreArchivio("Il file della pianta non è più nell'archivio", 404)
    return percorso


@bp.get("/<id_>/disegno/<impronta>")
@B._voce("mostra")
async def disegno(id_: str, impronta: str):
    p = await _pianta(id_)
    if p.impronta is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "La pianta non è ancora pronta: la lettura è in coda, in corso o non è riuscita")
    if p.impronta != impronta:
        raise ErroreApi(HTTPStatus.GONE, "La pianta è stata letta di nuovo: riaprirla")
    r = B._manda(await _file(p, f"{impronta}/{P.DISEGNO}"), impronta, "application/octet-stream")
    r.headers["Cache-Control"] = "private, max-age=604800, immutable"
    return r


@bp.get("/<id_>/originale")
@B._voce("usa", SCHEDA)
async def originale(id_: str):
    p = await _pianta(id_)
    return B._manda(await _file(p, P.ORIGINALE), p.sha256, "image/vnd.dxf", p.nome_file)
