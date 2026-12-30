"""AURA – Prev. incendi, Documento di strategia (23/12/2026): edizioni, anteprima, controlli prima della firma, Word, firma.

I testi e i dati dell'edizione si modificano con la griglia di Patrimonio (/api/v1/patrimonio/pi_testi, pi_edizioni...);
qui si compongono (common/prevenzione_incendi/documento.py). Un'edizione firmata esce sempre dall'istantanea salvata alla
firma: i dati cambiati dopo non la toccano. Si riapre solo con /riapri. Firma e riapertura vanno nel registro (audit).

Permesso: scheda «documento», «Mostra» per leggere, «Usa» per creare, firmare e scaricare il Word (come le esportazioni
di Patrimonio).
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import date, timedelta
from http import HTTPStatus
from typing import Any

from flask import Blueprint
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from auth.gruppi import richiede_voce
from common.documenti import DocumentiError
from common.models import Ente
from common.dati_ente import scrittura
from common.patrimonio.in_costruzione import Esclusioni
from common.prevenzione_incendi import documento as D
from common.prevenzione_incendi import documento_controlli as C
from common.prevenzione_incendi import documento_docx as W
from common.prevenzione_incendi import regole as R
from common.prevenzione_incendi import strategia as S
from deps import audit, db, db_dati, ente, richiede_ente_dati, risorse, utente
from web import ErroreApi, allegato, corpo

log = logging.getLogger("atti_api.prevenzione_documento")
bp = Blueprint("prevenzione_documento", __name__, url_prefix="/api/v1/prevenzione-incendi/strategia")

BOZZA, FIRMATA = S.STATI_EDIZIONE[0], S.STATI_EDIZIONE[-1]


def _accesso(livello: str):
    return richiede_voce("prevenzione_incendi", livello, scheda=lambda _: "prevenzione_incendi.documento")


lettura, modifica = _accesso("mostra"), _accesso("usa")


class NuovaEdizione(BaseModel):
    anno: int | None = Field(None, ge=2000, le=2100)
    da: int | None = None  # edizione da cui copiare i testi; vuoto: capitoli predefiniti


class Firma(BaseModel):
    data: date | None = None
    nonostante_errori: bool = False


async def _edizione(id_: int) -> S.Edizione:
    richiede_ente_dati()
    e = await db_dati().scalar(select(S.Edizione).where(S.Edizione.id == id_, S.Edizione.valido_al.is_(None)))
    if e is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Edizione non trovata")
    return e


def _congelata(e: S.Edizione) -> bool:
    """Firmata da AURA: con lo stato «Firmata» scritto a mano nella griglia l'istantanea non c'è."""
    return e.stato == FIRMATA and bool(e.istantanea)


def _vista(e: S.Edizione) -> dict[str, Any]:
    return {"id": e.id, "anno": e.anno, "codice": e.codice, "revisione": e.revisione, "data_revisione": e.data_revisione,
            "titolo": e.titolo or D.TITOLO, "responsabile": e.responsabile, "stato": e.stato, "data_firma": e.data_firma,
            "congelata": _congelata(e)}  # fmt: skip


async def _solo_rta() -> None:
    if not await R.puo_firmare(db_dati(), utente().username, utente().email):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Firma e riapre solo il responsabile tecnico antincendio in carica. L'amministratore indica il suo "
                        "utente in Riferimenti → Gruppo di lavoro")  # fmt: skip


def _successiva(revisione: str | None) -> str:
    """Revisione dell'edizione nuova: 00 → 01."""
    r = (revisione or "").strip()
    return str(int(r) + 1).zfill(len(r)) if r.isdigit() else "00"


def _testata() -> dict[str, Any]:
    """Nome dell'ente e direzione per l'intestazione: la direzione è il valore «direzione» in Dati per gli atti, se c'è."""
    dati = ente().dati_json or {}
    return {"ente": ente().nome, "direzione": dati.get("direzione") or None}


async def _documento(e: S.Edizione) -> tuple[dict[str, Any], D.Dati | None, D.Documento | None]:
    """L'istantanea della firma, oppure il documento composto adesso con i suoi dati."""
    if _congelata(e):
        return e.istantanea, None, None
    dati = await D.carica(db_dati(), e.id)
    composto = D.componi(dati)
    composto.intestazione.update(_testata())
    return composto.istantanea(), dati, composto


@bp.get("/vocabolario")
@lettura
async def vocabolario():
    """Segnaposto e tabelle che si possono usare nei testi, con la descrizione."""
    return D.vocabolario()


@bp.get("/edizioni")
@lettura
async def edizioni():
    richiede_ente_dati()
    righe = (await db_dati().scalars(select(S.Edizione).where(S.Edizione.valido_al.is_(None))
                                         .order_by(S.Edizione.anno.desc(), S.Edizione.id.desc()))).all()  # fmt: skip
    return {"edizioni": [_vista(e) for e in righe],
            "puo_firmare": await R.puo_firmare(db_dati(), utente().username, utente().email)}


@bp.post("/edizioni")
@modifica
async def nuova():
    """Edizione nuova in bozza, con i capitoli predefiniti o con i testi di un'altra (`da`)."""
    dati = corpo(NuovaEdizione)
    precedente = await _edizione(dati.da) if dati.da is not None else None
    richiede_ente_dati()
    s = db_dati()
    anno = dati.anno
    if anno is None:
        ultimo = await s.scalar(select(func.max(S.Edizione.anno)).where(S.Edizione.valido_al.is_(None)))
        anno = ultimo + 1 if ultimo else date.today().year
    campi: dict[str, Any] = {"anno": anno, "stato": BOZZA, "revisione": "00"}
    if precedente is not None:
        campi |= {k: getattr(precedente, k) for k in ("codice", "titolo", "responsabile")}
        campi["revisione"] = _successiva(precedente.revisione)  # la data si mette alla firma, se non l'ha scritta l'ufficio
    esistenti = (await s.scalars(select(S.Edizione).where(S.Edizione.valido_al.is_(None), S.Edizione.anno == anno))).all()
    if any((x.revisione or "") == (campi.get("revisione") or "") for x in esistenti):
        raise ErroreApi(HTTPStatus.CONFLICT, f"C'è già un'edizione {anno} con la stessa revisione")
    if precedente is not None:
        testi = [{k: getattr(t, k) for k in ("codice", "titolo", "livello", "testo", "ordine")} for t in (await s.scalars(
            select(S.TestoEdizione).where(S.TestoEdizione.edizione_id == precedente.id, S.TestoEdizione.valido_al.is_(None))
            .order_by(S.TestoEdizione.id))).all()]  # fmt: skip
    else:
        testi = D.capitoli_predefiniti()
    chi = utente().username
    id_ = await scrittura.inserisci(s, S.Edizione, chi, campi)
    for t in testi:
        await scrittura.inserisci(s, S.TestoEdizione, chi, {**t, "edizione_id": id_})
    await s.commit()
    return _vista(await _edizione(id_)), HTTPStatus.CREATED


@bp.get("/edizioni/<int:id_>/anteprima")
@lettura
async def anteprima(id_: int):
    e = await _edizione(id_)
    documento, dati, _ = await _documento(e)
    # le sedi in costruzione rimaste fuori si dicono a video; di un'edizione firmata non si sa più niente (e non cambia)
    fuori = (dati.in_costruzione if dati is not None else Esclusioni()).come_dict()
    return {"edizione": _vista(e), "intestazione": documento["intestazione"], "blocchi": documento["blocchi"], "in_costruzione": fuori}


@bp.get("/edizioni/<int:id_>/controlli")
@lettura
async def controlli(id_: int):
    """Che cosa sistemare prima della firma. Un'edizione firmata non si controlla più: elenco vuoto."""
    e = await _edizione(id_)
    _, dati, composto = await _documento(e)
    trovati = C.controlla(dati, composto) if dati is not None else []
    return {"edizione": _vista(e), "controlli": trovati, "errori": sum(c["gravita"] == D.ERRORE for c in trovati)}


@bp.get("/edizioni/<int:id_>/word")
@modifica
async def word(id_: int):
    e = await _edizione(id_)
    documento, _, _ = await _documento(e)
    riga = await db().scalar(select(Ente).where(Ente.id == ente().id).options(undefer(Ente.logo)))
    logo = riga.logo if riga is not None else None
    contenuto = await asyncio.to_thread(W.scrivi, documento, logo)
    try:  # numeri di pagina del sommario, dal PDF dello stesso documento
        pdf = await risorse().documenti.converti(contenuto, "strategia.docx", "pdf")
        pagine = await asyncio.to_thread(_pagine, pdf, documento["blocchi"])
    except (DocumentiError, OSError) as errore:
        log.warning("Sommario senza numeri di pagina, li calcola Word all'apertura: %s", errore)
        pagine = {}
    if pagine:
        contenuto = await asyncio.to_thread(W.scrivi, documento, logo, pagine)
    return allegato(contenuto, W.MIME, f"documento_strategia_antincendio_{e.anno}{'' if e.stato == FIRMATA else '_bozza'}.docx")


def _pagine(pdf: bytes, blocchi: list[dict[str, Any]]) -> dict[int, int]:
    try:
        return W.pagine_dei_titoli([p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages], blocchi)
    except Exception as e:  # noqa: BLE001 - un PDF che non si legge non deve impedire lo scarico del Word
        log.warning("PDF del documento non leggibile: %s", e)
        return {}


@bp.post("/edizioni/<int:id_>/firma")
@modifica
async def firma(id_: int):
    """Segna l'edizione firmata e ne congela i blocchi. Con errori nei controlli serve `nonostante_errori`."""
    dati = corpo(Firma)
    e = await _edizione(id_)
    await _solo_rta()
    if _congelata(e):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'edizione è già firmata")
    giorno = dati.data or e.data_firma or date.today()
    if giorno > date.today() + timedelta(days=1):  # il server può essere un giorno indietro (ora UTC)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data della firma è nel futuro")
    fonti = await D.carica(db_dati(), e.id)
    errori = [c for c in C.controlla(fonti) if c["gravita"] == D.ERRORE]
    if errori and not dati.nonostante_errori:
        raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": f"Ci sono {len(errori)} errori da correggere: vedi Controlli" if len(errori) > 1
                                              else "C'è un errore da correggere: vedi Controlli", "errori": len(errori)})  # fmt: skip
    e.data_firma = giorno
    e.data_revisione = e.data_revisione or giorno
    composto = D.componi(fonti)
    composto.intestazione.update(_testata())
    e.istantanea, e.stato = composto.istantanea(), FIRMATA
    scrittura.segna_modifica(e, utente().username)
    audit(db(), utente(), "pi_edizione", str(e.id), "FIRMATA", {"anno": e.anno, "data": giorno.isoformat(), "errori_accettati": len(errori)})
    await db_dati().commit()
    await db().commit()
    return _vista(await _edizione(id_))


@bp.post("/edizioni/<int:id_>/riapri")
@modifica
async def riapri(id_: int):
    """Riporta in bozza un'edizione firmata: anteprima e Word tornano a seguire i dati."""
    e = await _edizione(id_)
    await _solo_rta()
    if e.stato != FIRMATA:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'edizione non è firmata")
    audit(db(), utente(), "pi_edizione", str(e.id), "RIAPERTA", {"anno": e.anno, "data_firma": e.data_firma.isoformat() if e.data_firma else None})
    e.stato, e.data_firma, e.istantanea = BOZZA, None, None
    scrittura.segna_modifica(e, utente().username)
    await db_dati().commit()
    await db().commit()
    return _vista(await _edizione(id_))
