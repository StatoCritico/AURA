"""BIM → Gestione informativa (31/12/2026, progettazione/aura_bim_informativa.md). Tutto sotto /api/v1/bim/informativa.

- `GET|POST /` · `GET|PATCH|DELETE /<id>`: la gestione informativa di un contratto o di un intervento senza contratto, con l'esito dell'obbligo
- `GET /riferimenti` · `GET /contratti?q=` · `GET /modelli?q=`
- `GET /adempimenti` · `PUT /adempimenti/<codice>` e `POST /adempimenti/<codice>/documento`: dell'ente; con `?informativa=<id>` dell'intervento
- `POST /<id>/capitolati` · `GET|PATCH|DELETE /capitolati/<id>` · `POST /capitolati/<id>/livelli` (classi nuove dell'ontologia) ·
  `PUT /capitolati/<id>/ids` · `POST /capitolati/<id>/stato` · `GET /capitolati/<id>/word` · `GET /capitolati/<id>/livelli?formato=`
- `GET|POST /<id>/offerte` · `GET /<id>/offerte/esporta?formato=` · `PATCH|DELETE /offerte/<id>` · `POST /offerte/<id>/documento` ·
  `POST /offerte/<id>/note` · `PATCH|DELETE /note/<id>`. Nessun punteggio.
- `GET|POST /<id>/piani` · `PATCH|DELETE /piani/<id>`; l'approvazione è in bim_flussi.py (/bim/approvazioni/piano/<id>)
- `GET|POST /<id>/consegne` · `PATCH|DELETE /consegne/<id>`
- `GET /documenti/<id>`

Letture con «Mostra»; scritture, Word, fogli e file con «Usa», e solo sui contratti visibili all'utente come in Procedimento."""

from __future__ import annotations

import asyncio
import io
import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from auth.gruppi import permesso
from deps import audit, db, db_dati_ente, ente, ente_id, impostazioni, richiede_ente_dati, utente
from flask import Blueprint, Response, request, send_file
from pydantic import BaseModel, Field, field_validator
from routers import bim as B
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from web import ErroreApi, allegato, allegato_foglio, corpo, file_caricato, nessun_contenuto

from common import gruppi as GR
from common import ricerca_documenti as rd
from common.bim import archivio as A
from common.bim import flussi as F
from common.bim import ids as I
from common.bim import informativa as N
from common.bim import ontologia as O
from common.bim.modelli import BimModello, BimVersione, adesso
from common.bim.modelli_informativa import (ENTE, BimAdempimento, BimCapitolato, BimConsegna, BimInformativa, BimInformativaDocumento, BimOfferta,
                                            BimOffertaNota, BimPiano)  # fmt: skip
from common.contabilita.numeri import testo as importo_testo
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.procedimento import regole as R

bp = Blueprint("bim_informativa", __name__, url_prefix="/api/v1/bim/informativa")
CARTELLA = "_informativa"
TIPO_IDS = "application/xml"

for _tipo in (N.InformativaNonValida, I.IdsNonValido, O.ErroreOntologia):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)

mostra, usa = B._voce("mostra", "informativa"), B._voce("usa", "informativa")
Breve = Annotated[B.Testo, Field(max_length=255)]
Lungo = Annotated[B.Testo, Field(max_length=20_000)]


def _conflitto(messaggio: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.CONFLICT, messaggio)


def _non_trovato(cosa: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non trovat{'a' if cosa.split()[0] in ('Gestione', 'Offerta', 'Nota', 'Consegna') else 'o'}")


# --- contratti e permessi ------------------------------------------------------------------------------------------


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


async def _contratti(ids: set[int]) -> dict[int, dict[str, Any]]:
    dbn = db_dati_ente()
    if not ids or dbn is None:
        return {}
    q = (await scrittura.seleziona(dbn, Contratto)).where(Contratto.id.in_(ids))
    return {c.id: {"id": c.id, "codice": c.codice, "titolo": c.titolo} for c in (await dbn.scalars(q)).all()}


async def _scrivibile(contratto_id: int | None) -> None:
    if contratto_id is not None and not (await _permessi()).contratto_visibile(str(contratto_id)):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi modificare solo la gestione informativa dei tuoi contratti")


async def _trova(classe, id_: str, cosa: str, *, scrivi: bool = False, blocca: bool = False):
    """La riga dell'ente non eliminata, con la sua gestione informativa ancora presente. [scrivi]: su un contratto visibile."""
    q = select(classe).where(classe.id == id_, classe.ente_id == ente_id(), classe.eliminato_il.is_(None))
    if blocca:
        q = q.with_for_update().execution_options(populate_existing=True)
    x = await db().scalar(q)
    i = x if classe is BimInformativa or x is None else await db().scalar(
        select(BimInformativa).where(BimInformativa.id == x.informativa_id, BimInformativa.eliminato_il.is_(None)))  # fmt: skip
    if x is None or i is None:
        raise _non_trovato(cosa)
    if scrivi:
        await _scrivibile(i.contratto_id)
    return x


async def _informativa(id_: str, *, scrivi: bool = False, blocca: bool = False) -> BimInformativa:
    return await _trova(BimInformativa, id_, "Gestione informativa", scrivi=scrivi, blocca=blocca)


def _revisione(x: Any, attesa: int) -> None:
    if x.revisione != attesa:
        raise _conflitto(f"Nel frattempo {x.modificato_da or 'un altro utente'} ha salvato altre modifiche: ricaricare prima di salvare")


def _salvato(x: Any) -> None:
    x.revisione += 1
    x.modificato_da, x.aggiornato_il = utente().username, adesso()


def _elimina(x: Any, entita: str) -> None:
    x.eliminato_il, x.modificato_da = adesso(), utente().username
    audit(db(), utente(), entita, x.id, "ELIMINAZIONE", {"informativa": getattr(x, "informativa_id", None)})


def _out(x: Any, *campi: str) -> dict[str, Any]:
    return {"id": x.id, **{k: B._iso(getattr(x, k)) for k in (*campi, "revisione", "creato_da", "creato_il", "modificato_da", "aggiornato_il")}}


# --- documenti -----------------------------------------------------------------------------------------------------


async def _salva_documento(di: str, informativa_id: str | None, nome: str, tipo: str, flusso, massimo: int) -> BimInformativaDocumento:
    estensione = PurePosixPath(nome).suffix.lower()
    base = await B._base(True)
    relativo = f"{CARTELLA}/{informativa_id or f'{ENTE}/{ente_id()}'}/{uuid.uuid4()}{estensione}"
    percorso, dimensione, sha = await asyncio.to_thread(A.salva_file, base, relativo, flusso, massimo)
    d = BimInformativaDocumento(id=str(uuid.uuid4()), ente_id=ente_id(), informativa_id=informativa_id, di=di, nome=nome[-255:], tipo=tipo, dimensione=dimensione, sha256=sha,
                                percorso=percorso, creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(d)
    await db().flush()
    return d


async def _documento_caricato(di: str, informativa_id: str | None, file=None) -> BimInformativaDocumento:
    file = file or file_caricato()
    nome = PurePosixPath((file.filename or "").replace("\\", "/")).name
    tipo = B.ALLEGATI.get(PurePosixPath(nome).suffix.lower())
    if tipo is None:
        raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"Formato non ammesso: {', '.join(x[1:] for x in B.ALLEGATI)}")
    return await _salva_documento(di, informativa_id, nome, tipo, file.stream, impostazioni().upload_max_mb * 1024 * 1024)


async def _documenti(ids: set[str | None]) -> dict[str, dict[str, Any]]:
    ids = {x for x in ids if x}
    if not ids:
        return {}
    q = select(BimInformativaDocumento).where(BimInformativaDocumento.id.in_(ids), BimInformativaDocumento.ente_id == ente_id())
    return {d.id: {k: B._iso(getattr(d, k)) for k in ("id", "nome", "dimensione", "creato_da", "creato_il")} for d in (await db().scalars(q)).all()}


@bp.get("/documenti/<id_>")
@usa
async def scarica_documento(id_: str):
    d = await db().get(BimInformativaDocumento, id_)
    if d is None or d.ente_id != ente_id():
        raise _non_trovato("Documento")
    base = await B._base()
    percorso = await asyncio.to_thread(A.dentro, base, d.percorso)
    if not await asyncio.to_thread(percorso.is_file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio")
    r: Response = send_file(percorso, mimetype=d.tipo, as_attachment=d.tipo not in B.IN_LINEA, download_name=d.nome, conditional=True, etag=d.sha256)
    r.headers["Cache-Control"], r.headers["X-Content-Type-Options"] = "private, max-age=0, must-revalidate", "nosniff"
    return r


# --- elenco e testata ------------------------------------------------------------------------------------------------

CAMPI = ("contratto_id", "oggetto", "cup", "tipo_intervento", "data_avvio", "bene_culturale", "gia_digitale", "docfap_2024", "volontaria", "note")


def _obbligo(i: BimInformativa) -> dict[str, Any]:
    return N.obbligo(N.Caso(i.tipo_intervento, i.importo_lavori, i.data_avvio, i.bene_culturale, i.gia_digitale, i.docfap_2024))


def _informativa_out(i: BimInformativa, contratti: dict[int, dict[str, Any]], p: rd.Permessi) -> dict[str, Any]:
    return {**_out(i, *CAMPI), "importo_lavori": importo_testo(i.importo_lavori), "obbligo": _obbligo(i),
            "contratto": contratti.get(i.contratto_id), "modificabile": i.contratto_id is None or p.contratto_visibile(str(i.contratto_id))}  # fmt: skip


@bp.get("/riferimenti")
@mostra
async def riferimenti():
    """I vocabolari della pagina e le soglie in uso, con la fonte."""
    m = N.modello()
    return {"tipi": N.TIPI, "fasi": m["fasi"], "geometria": m["geometria"], "differenze": N.DIFFERENZE, "stati_adempimento": N.STATI_ADEMPIMENTO,
            "obbligo": {"dal": B._iso(m["obbligo"]["dal"]), "soglia": m["obbligo"]["soglia"],
                        "soglie_ue": [{**s, "dal": B._iso(s["dal"]), "al": B._iso(s["al"])} for s in m["obbligo"]["soglie_ue"]]}}  # fmt: skip


@bp.get("")
@mostra
async def elenco():
    righe = (await db().scalars(select(BimInformativa).where(BimInformativa.ente_id == ente_id(), BimInformativa.eliminato_il.is_(None))
                                .order_by(BimInformativa.aggiornato_il.desc(), BimInformativa.id))).all()  # fmt: skip
    ids = [i.id for i in righe]
    contratti, p = await _contratti({i.contratto_id for i in righe if i.contratto_id}), await _permessi()
    capitolati, piani, offerte = {}, {}, {}
    if ids:
        q = select(BimCapitolato.informativa_id, BimCapitolato.numero, BimCapitolato.stato)
        for i, n, s in (await db().execute(q.where(BimCapitolato.informativa_id.in_(ids), BimCapitolato.eliminato_il.is_(None)).order_by(BimCapitolato.numero))).all():
            capitolati[i] = {"numero": n, "stato": s}
        q = select(BimPiano.informativa_id, BimPiano.id, BimPiano.numero).where(BimPiano.informativa_id.in_(ids), BimPiano.eliminato_il.is_(None)).order_by(BimPiano.numero)
        for i, x, n in (await db().execute(q)).all():
            piani[i] = {"id": x, "numero": n}
        q = select(BimOfferta.informativa_id, func.count()).where(BimOfferta.informativa_id.in_(ids), BimOfferta.eliminato_il.is_(None))
        offerte = dict((await db().execute(q.group_by(BimOfferta.informativa_id))).all())
    stati, usa_ = await F.stati(db(), ente_id(), "piano", [x["id"] for x in piani.values()]), GR.basta(await permesso("bim.informativa"), GR.USA)
    return [{**_informativa_out(i, contratti, p), "capitolato": capitolati.get(i.id), "offerte": offerte.get(i.id, 0) if usa_ else None,  # quante sono è riservato come le offerte
            
             "piano": {"numero": x["numero"], "stato": stati[x["id"]]} if (x := piani.get(i.id)) else None} for i in righe]  # fmt: skip


class InformativaIn(BaseModel):
    contratto_id: B.Id | None = None
    oggetto: Annotated[B.Testo, Field(min_length=1, max_length=500)]
    cup: Annotated[B.Testo, Field(max_length=15)] | None = None
    tipo_intervento: Literal[tuple(N.TIPI)] | None = None
    importo_lavori: Decimal | None = Field(None, ge=0, max_digits=15, decimal_places=2)
    data_avvio: date | None = None
    bene_culturale: bool | None = None
    gia_digitale: bool | None = None
    docfap_2024: bool | None = None
    volontaria: bool = False
    note: Lungo | None = None


class InformativaModifica(InformativaIn):
    revisione: int


async def _contratto_giusto(contratto_id: int | None) -> None:
    if contratto_id is None:
        return
    richiede_ente_dati()
    await B._leggi_dati(Contratto, contratto_id, "Contratto")
    await _scrivibile(contratto_id)


@bp.post("")
@usa
async def nuova():
    dati = corpo(InformativaIn)
    await _contratto_giusto(dati.contratto_id)
    if dati.contratto_id is not None and await db().scalar(select(BimInformativa.id).where(
            BimInformativa.ente_id == ente_id(), BimInformativa.contratto_id == dati.contratto_id, BimInformativa.eliminato_il.is_(None))):  # fmt: skip
        raise _conflitto("Questo contratto ha già la sua gestione informativa: aprirla dall'elenco")
    i = BimInformativa(id=str(uuid.uuid4()), ente_id=ente_id(), creato_da=utente().username, creato_il=adesso(), **dati.model_dump())
    i.cup, i.note = (dati.cup or "").upper() or None, dati.note or None
    db().add(i)
    await db().flush()
    audit(db(), utente(), "bim_informativa", i.id, "CREAZIONE", {"oggetto": i.oggetto, "contratto_id": i.contratto_id})
    await db().commit()
    return await _intera(i), HTTPStatus.CREATED


async def _intera(i: BimInformativa) -> dict[str, Any]:
    p = await _permessi()
    capitolati = (await db().scalars(select(BimCapitolato).where(BimCapitolato.informativa_id == i.id, BimCapitolato.eliminato_il.is_(None))
                                     .order_by(BimCapitolato.numero.desc()))).all()  # fmt: skip
    return {**_informativa_out(i, await _contratti({i.contratto_id} if i.contratto_id else set()), p), "adempimenti": await _adempimenti(i.id),
            "capitolati": [{**_out(c, "numero", "titolo", "stato", "nota", "approvato_da", "approvato_il"), "da_completare": len(N.da_completare(c.sezioni, c.livelli))}
                           for c in capitolati]}  # fmt: skip


@bp.get("/<id_>")
@mostra
async def leggi(id_: str):
    return await _intera(await _informativa(id_))


@bp.patch("/<id_>")
@usa
async def modifica(id_: str):
    i = await _informativa(id_, scrivi=True, blocca=True)
    dati = corpo(InformativaModifica)
    _revisione(i, dati.revisione)
    if dati.contratto_id != i.contratto_id:
        await _contratto_giusto(dati.contratto_id)
        if dati.contratto_id is not None and await db().scalar(select(BimInformativa.id).where(
                BimInformativa.ente_id == ente_id(), BimInformativa.contratto_id == dati.contratto_id, BimInformativa.eliminato_il.is_(None))):  # fmt: skip
            raise _conflitto("Questo contratto ha già la sua gestione informativa")
    valori = dati.model_dump(exclude={"revisione"})
    prima = {k: getattr(i, k) for k in valori}
    B._cambi(i, {**valori, "cup": (dati.cup or "").upper() or None, "note": dati.note or None})
    _salvato(i)
    audit(db(), utente(), "bim_informativa", i.id, "MODIFICA", {k: str(v) if v is not None else None for k, v in valori.items() if v != prima[k] and k != "note"})
    await db().commit()
    return await _intera(i)


@bp.delete("/<id_>")
@usa
async def elimina(id_: str):
    _elimina(await _informativa(id_, scrivi=True), "bim_informativa")
    await db().commit()
    return nessun_contenuto()


@bp.get("/contratti")
@mostra
async def contratti():
    """?q=: contratti per codice, titolo o CIG (al massimo 30), con i dati che si possono proporre. L'importo è solo di quelli di lavori: per
    un incarico di progettazione il costo dei lavori non è l'importo del contratto. E solo per chi vede i contratti."""
    dbn = db_dati_ente()
    if dbn is None:
        return []
    q = await scrittura.seleziona(dbn, Contratto)
    for parola in (request.args.get("q") or "").split()[:6]:
        x = f"%{parola}%"
        q = q.where(or_(Contratto.codice.like(x), Contratto.titolo.like(x), Contratto.cig.like(x)))
    p, importi = await _permessi(), GR.basta(await permesso("contratti.contratti"), GR.MOSTRA)
    fuori = []
    for c in (await dbn.scalars(q.where(Contratto.valido_al.is_(None)).order_by(Contratto.anno.desc(), Contratto.codice).limit(30))).all():
        presenti = c.__dict__  # le colonne facoltative che non ci sono non si leggono
        lavori = R.natura_da(presenti.get("natura"), c.categoria) == R.LAVORI
        importo = presenti.get("importo_base") if presenti.get("importo_base") is not None else c.importo
        fuori.append({"id": c.id, "codice": c.codice, "titolo": c.titolo, "cup": c.cup, "lavori": lavori, "importo_lavori": importo_testo(importo) if lavori and importi else None,
                      "data_avvio": B._iso(presenti.get("data_avvio_procedura")), "modificabile": p.contratto_visibile(str(c.id))})  # fmt: skip
    return fuori


# --- adempimenti --------------------------------------------------------------------------------------------------------


async def _adempimenti(ambito: str) -> list[dict[str, Any]]:
    """[ambito]: «ente» o l'id della gestione informativa. Chi non ha una riga è «da fare»."""
    righe = {a.codice: a for a in (await db().scalars(select(BimAdempimento).where(BimAdempimento.ente_id == ente_id(), BimAdempimento.ambito == ambito))).all()}
    documenti = await _documenti({a.documento_id for a in righe.values()})
    fuori = []
    for x in N.adempimenti(ENTE if ambito == ENTE else "intervento"):
        a = righe.get(x["codice"])
        fuori.append({**{k: x[k] for k in ("codice", "nome", "spiegazione", "riferimento")}, "con_persona": bool(x.get("persona")),
                      **{k: B._iso(getattr(a, k)) if a else None for k in ("data", "estremi", "persona", "nota", "modificato_da", "aggiornato_il")},
                      "stato": a.stato if a else "da_fare", "revisione": a.revisione if a else 0, "documento": documenti.get(a.documento_id) if a else None})  # fmt: skip
    return fuori


async def _ambito() -> str:
    """Da ?informativa=: quale elenco si legge."""
    return (await _informativa(i)).id if (i := request.args.get("informativa")) else ENTE


async def _adempimento(codice: str) -> tuple[str, BimAdempimento]:
    """(ambito, riga da scrivere), creata se non c'è."""
    if i := request.args.get("informativa"):
        ambito = (await _informativa(i, scrivi=True)).id
    else:
        ambito = ENTE
    if codice not in {x["codice"] for x in N.adempimenti(ENTE if ambito == ENTE else "intervento")}:
        raise _non_trovato("Adempimento")
    a = await db().scalar(select(BimAdempimento).where(BimAdempimento.ente_id == ente_id(), BimAdempimento.ambito == ambito, BimAdempimento.codice == codice).with_for_update())
    if a is None:
        a = BimAdempimento(id=str(uuid.uuid4()), ente_id=ente_id(), ambito=ambito, codice=codice, stato="da_fare", revisione=0)
        db().add(a)
        try:
            await db().flush()
        except IntegrityError as e:  # due primi salvataggi insieme
            raise _conflitto("Un altro utente sta salvando questo adempimento: ricaricare") from e
    return ambito, a


@bp.get("/adempimenti")
@mostra
async def adempimenti():
    return await _adempimenti(await _ambito())


class AdempimentoIn(BaseModel):
    stato: Literal[tuple(N.STATI_ADEMPIMENTO)]
    data: date | None = None
    estremi: Breve | None = None
    persona: Annotated[B.Testo, Field(max_length=500)] | None = None
    nota: Lungo | None = None
    senza_documento: bool = False  # toglie il documento collegato
    revisione: int = 0


@bp.put("/adempimenti/<codice>")
@usa
async def salva_adempimento(codice: str):
    dati = corpo(AdempimentoIn)
    ambito, a = await _adempimento(codice)
    _revisione(a, dati.revisione)
    if dati.stato == "non_dovuto" and not dati.nota:
        raise N.InformativaNonValida("Per «Non dovuto» scrivere il motivo nella nota")
    B._cambi(a, {"stato": dati.stato, "data": dati.data, "estremi": dati.estremi or None, "persona": dati.persona or None, "nota": dati.nota or None})
    if dati.senza_documento:
        a.documento_id = None
    _salvato(a)
    audit(db(), utente(), "bim_adempimento", a.id, "MODIFICA", {"codice": codice, "ambito": ambito, "stato": a.stato})
    await db().commit()
    return await _adempimenti(ambito)


@bp.post("/adempimenti/<codice>/documento")
@usa
async def documento_adempimento(codice: str):
    """L'atto o la nomina: sostituisce il file collegato, che resta nell'archivio."""
    ambito, a = await _adempimento(codice)
    d = await _documento_caricato("adempimento", None if ambito == ENTE else ambito)
    a.documento_id = d.id
    _salvato(a)
    audit(db(), utente(), "bim_adempimento", a.id, "DOCUMENTO", {"codice": codice, "ambito": ambito, "file": d.nome})
    await db().commit()
    return await _adempimenti(ambito), HTTPStatus.CREATED


# --- capitolato ------------------------------------------------------------------------------------------------------------


async def _capitolato(id_: str, *, scrivi: bool = False) -> BimCapitolato:
    """[scrivi]: solo una bozza si cambia."""
    c = await _trova(BimCapitolato, id_, "Capitolato", scrivi=scrivi, blocca=scrivi)
    if scrivi and c.stato != N.BOZZA:
        raise _conflitto(f"Il capitolato è {N.STATI_CAPITOLATO[c.stato].lower()}: per cambiarlo creare una nuova versione")
    return c


async def _capitolato_out(c: BimCapitolato) -> dict[str, Any]:
    return {**_out(c, "informativa_id", "numero", "titolo", "stato", "nota", "approvato_da", "approvato_il"), "sezioni": c.sezioni, "livelli": c.livelli, "ids": c.ids,
            "da_completare": N.da_completare(c.sezioni, c.livelli)}  # fmt: skip


async def _capitolato_valido(informativa_id: str) -> BimCapitolato | None:
    """Quello approvato; se non c'è, l'ultima bozza."""
    tutti = (await db().scalars(select(BimCapitolato).where(BimCapitolato.informativa_id == informativa_id, BimCapitolato.eliminato_il.is_(None))
                                .order_by(BimCapitolato.numero.desc()))).all()  # fmt: skip
    return next((c for c in tutti if c.stato == N.APPROVATO), None) or (tutti[0] if tutti else None)


class NuovoCapitolatoIn(BaseModel):
    da: str | None = Field(None, max_length=36)  # la versione da copiare; senza, il modello generico


@bp.post("/<id_>/capitolati")
@usa
async def nuovo_capitolato(id_: str):
    dati = corpo(NuovoCapitolatoIn)
    i = await _informativa(id_, scrivi=True, blocca=True)  # bloccata: due versioni insieme non prendono lo stesso numero
    numero = (await db().scalar(select(func.max(BimCapitolato.numero)).where(BimCapitolato.informativa_id == i.id)) or 0) + 1
    if dati.da:
        da = await _capitolato(dati.da)
        if da.informativa_id != i.id:
            raise _non_trovato("Capitolato")
        sezioni, livelli, ids, titolo = da.sezioni, da.livelli, da.ids, da.titolo
    else:
        sezioni = N.sezioni_iniziali(oggetto=i.oggetto, ente=ente().nome, cup=i.cup)
        livelli, _ = N.livelli_da_ontologia(await O.carica(db(), ente_id()))
        ids, titolo = None, "Capitolato informativo"
    c = BimCapitolato(id=str(uuid.uuid4()), ente_id=ente_id(), informativa_id=i.id, numero=numero, titolo=titolo, stato=N.BOZZA, sezioni=sezioni, livelli=livelli, ids=ids,
                      creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(c)
    await db().flush()
    audit(db(), utente(), "bim_capitolato", c.id, "CREAZIONE", {"informativa": i.id, "numero": numero, "da": dati.da})
    await db().commit()
    return await _capitolato_out(c), HTTPStatus.CREATED


@bp.get("/capitolati/<id_>")
@mostra
async def leggi_capitolato(id_: str):
    return await _capitolato_out(await _capitolato(id_))


class SezioneIn(BaseModel):
    codice: Annotated[B.Testo, Field(max_length=40, pattern=r"^[a-z0-9_]*$")] | None = None
    titolo: Annotated[B.Testo, Field(min_length=1, max_length=255)]
    riferimento: Annotated[B.Testo, Field(max_length=500)] | None = None
    risposta: bool = False
    testo: Annotated[B.Testo, Field(max_length=50_000)] = ""


class CapitolatoModifica(BaseModel):
    revisione: int
    titolo: B.Titolo | None = None
    nota: Lungo | None = None
    sezioni: list[SezioneIn] | None = Field(None, max_length=100)
    livelli: list[dict[str, Any]] | None = Field(None, max_length=N.MAX_LIVELLI)

    @field_validator("livelli")
    @classmethod
    def _testi(cls, v):
        if v is not None and any(not isinstance(x, str | None) for r in v for x in r.values()):
            raise ValueError("Nella tabella dei livelli ci sono solo testi")
        return v


@bp.patch("/capitolati/<id_>")
@usa
async def modifica_capitolato(id_: str):
    c, dati = await _capitolato(id_, scrivi=True), corpo(CapitolatoModifica)
    _revisione(c, dati.revisione)
    if dati.titolo:
        c.titolo = dati.titolo
    if "nota" in dati.model_fields_set:
        c.nota = dati.nota or None
    if dati.sezioni is not None:
        c.sezioni = N.norma_sezioni([s.model_dump() for s in dati.sezioni])
    if dati.livelli is not None:
        c.livelli = N.norma_livelli(dati.livelli)
    _salvato(c)
    audit(db(), utente(), "bim_capitolato", c.id, "MODIFICA", {"campi": sorted(dati.model_fields_set - {"revisione"})})
    await db().commit()
    return await _capitolato_out(c)


@bp.delete("/capitolati/<id_>")
@usa
async def elimina_capitolato(id_: str):
    _elimina(await _capitolato(id_, scrivi=True), "bim_capitolato")
    await db().commit()
    return nessun_contenuto()


class RevisioneIn(BaseModel):
    revisione: int


@bp.post("/capitolati/<id_>/livelli")
@usa
async def aggiorna_livelli(id_: str):
    """Aggiunge le classi dell'ontologia che mancano nella tabella; le righe già scritte non cambiano."""
    c = await _capitolato(id_, scrivi=True)
    _revisione(c, corpo(RevisioneIn).revisione)
    o = await O.carica(db(), ente_id())
    if not o.classi:
        raise _conflitto("L'ontologia dell'ente è vuota: aggiungere le classi in BIM → Configurazione → Ontologia")
    c.livelli, conti = N.livelli_da_ontologia(o, c.livelli)
    _salvato(c)
    audit(db(), utente(), "bim_capitolato", c.id, "LIVELLI", conti)
    await db().commit()
    return {**await _capitolato_out(c), **conti}


class IdsIn(BaseModel):
    revisione: int
    ids: str | None = Field(None, max_length=36)  # «ontologia», l'id di un IDS dell'archivio, o niente per toglierlo


@bp.put("/capitolati/<id_>/ids")
@usa
async def allega_ids(id_: str):
    """Il capitolato tiene una copia del file com'è adesso: l'ontologia e l'archivio possono cambiare, il documento di gara no."""
    c = await _capitolato(id_, scrivi=True)
    dati = corpo(IdsIn)
    _revisione(c, dati.revisione)
    if not dati.ids:
        c.ids = None
    else:
        if dati.ids == I.ONTOLOGIA:
            contenuto, avvisi = await I.dall_ontologia(db(), ente_id())
            titolo, nome, versione = I.TITOLO_ONTOLOGIA, I.FILE_ONTOLOGIA, None
        else:
            x = await I.trova(db(), ente_id(), dati.ids)
            v = await I.ultima_versione(db(), x.id, con_file=True) if x is not None else None
            if v is None:
                raise ErroreApi(HTTPStatus.NOT_FOUND, "IDS non trovato nell'archivio")
            contenuto, avvisi = await asyncio.to_thread(I.contenuto, v), []
            titolo, nome, versione = x.titolo, I.nome_scaricato(x.titolo, v.numero), v.numero
        specifiche = (await asyncio.to_thread(I.leggi, contenuto))["specifiche"]
        d = await _salva_documento("ids", c.informativa_id, nome, TIPO_IDS, io.BytesIO(contenuto), I.MAX_FILE)
        c.ids = {"ids": dati.ids, "titolo": titolo, "versione": versione, "nome_file": nome, "documento_id": d.id, "sha256": d.sha256, "specifiche": len(specifiche),
                 "elenco": list(dict.fromkeys(s["nome"][:300] for s in specifiche))[:200], "avvisi": avvisi[:50], "allegato_il": B._iso(adesso())}  # fmt: skip
    _salvato(c)
    audit(db(), utente(), "bim_capitolato", c.id, "IDS", {"ids": dati.ids, "sha256": c.ids["sha256"] if c.ids else None})
    await db().commit()
    return await _capitolato_out(c)


class StatoIn(BaseModel):
    revisione: int
    stato: Literal["approvato"]


@bp.post("/capitolati/<id_>/stato")
@usa
async def stato_capitolato(id_: str):
    """Approvare: registro interno, non una firma. La versione approvata prima diventa «superato»."""
    c = await _capitolato(id_, scrivi=True)
    dati = corpo(StatoIn)
    _revisione(c, dati.revisione)
    if mancano := N.da_completare(c.sezioni, c.livelli):
        raise N.InformativaNonValida(f"Restano {len(mancano)} parti da completare. La prima è in «{mancano[0]['titolo']}»: {mancano[0]['testo']}")
    await db().execute(update(BimCapitolato).where(BimCapitolato.informativa_id == c.informativa_id, BimCapitolato.stato == N.APPROVATO)
                       .values(stato=N.SUPERATO, revisione=BimCapitolato.revisione + 1))  # fmt: skip
    c.stato, c.approvato_da, c.approvato_il = N.APPROVATO, F.nome(utente()), adesso()
    _salvato(c)
    audit(db(), utente(), "bim_capitolato", c.id, "APPROVAZIONE", {"numero": c.numero})
    await db().commit()
    return await _capitolato_out(c)


@bp.get("/capitolati/<id_>/word")
@usa
async def word_capitolato(id_: str):
    c = await _capitolato(id_)
    giorno = (c.approvato_il or c.aggiornato_il).date()
    contenuto = await asyncio.to_thread(N.word, titolo=c.titolo, ente=ente().nome, numero=c.numero, stato=c.stato, giorno=giorno, sezioni=c.sezioni, livelli=c.livelli, ids=c.ids)
    return allegato(contenuto, N.W.MIME, f"capitolato_informativo_v{c.numero}{'' if c.stato == N.APPROVATO else '_' + c.stato}.docx")


@bp.get("/capitolati/<id_>/livelli")
@usa
async def esporta_livelli(id_: str):
    c = await _capitolato(id_)
    titoli, righe = N.tabella_livelli(c.livelli)
    return allegato_foglio(titoli, righe, f"livelli_informativi_v{c.numero}", foglio="Livelli")


# --- offerte ------------------------------------------------------------------------------------------------------------------


async def _offerte(i: BimInformativa) -> dict[str, Any]:
    righe = (await db().scalars(select(BimOfferta).where(BimOfferta.informativa_id == i.id, BimOfferta.eliminato_il.is_(None))
                                .order_by(BimOfferta.concorrente, BimOfferta.creato_il, BimOfferta.id))).all()  # fmt: skip
    documenti = await _documenti({o.documento_id for o in righe})
    offerte = [{**_out(o, "concorrente", "risposte", "affidatario"), "documento": documenti.get(o.documento_id)} for o in righe]
    q = select(BimOffertaNota).where(BimOffertaNota.offerta_id.in_([o.id for o in righe])).order_by(BimOffertaNota.creato_il, BimOffertaNota.id)
    note = [{"id": n.id, "offerta_id": n.offerta_id, "sezione": n.sezione, "commissario": n.commissario, "testo": n.testo, "aggiornato_il": B._iso(n.aggiornato_il),
             "mia": n.utente == utente().username} for n in ((await db().scalars(q)).all() if righe else [])]  # fmt: skip
    c = await _capitolato_valido(i.id)
    return {"capitolato": {"id": c.id, "numero": c.numero, "stato": c.stato} if c else None, "offerte": offerte, "note": note,
            "confronto": N.confronto(c.sezioni if c else [], offerte)}  # fmt: skip


@bp.get("/<id_>/offerte")
@usa  # durante la gara sono riservate: chi ha solo «Mostra» non le legge
async def offerte(id_: str):
    return await _offerte(await _informativa(id_))


@bp.get("/<id_>/offerte/esporta")
@usa
async def esporta_offerte(id_: str):
    d = await _offerte(await _informativa(id_))
    note: dict[tuple[str, str], list[str]] = {}
    for n in d["note"]:
        note.setdefault((n["offerta_id"], n["sezione"]), []).append(f"{n['commissario']}: {n['testo']}")
    righe = [[r["titolo"], o["concorrente"], r["risposte"][o["id"]] or "Non risponde", "\n".join(note.get((o["id"], r["sezione"]), []))]
             for r in d["confronto"] for o in d["offerte"]]  # fmt: skip
    return allegato_foglio(["Sezione", "Concorrente", "Risposta", "Note dei commissari"], righe, "offerte_gestione_informativa", foglio="Confronto")


class RispostaIn(BaseModel):
    sezione: Annotated[str, Field(max_length=40)]
    testo: Annotated[B.Testo, Field(max_length=50_000)]


class OffertaIn(BaseModel):
    concorrente: B.Titolo
    risposte: list[RispostaIn] = Field(default_factory=list, max_length=200)


class OffertaModifica(BaseModel):
    revisione: int
    concorrente: B.Titolo | None = None
    risposte: dict[Annotated[str, Field(max_length=40)], Annotated[B.Testo, Field(max_length=50_000)]] | None = Field(None, max_length=200)
    affidatario: bool | None = None


@bp.post("/<id_>/offerte")
@usa
async def nuova_offerta(id_: str):
    dati = corpo(OffertaIn)
    i = await _informativa(id_, scrivi=True)
    o = BimOfferta(id=str(uuid.uuid4()), ente_id=ente_id(), informativa_id=i.id, concorrente=dati.concorrente, risposte={r.sezione: r.testo for r in dati.risposte if r.testo},
                   creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(o)
    await db().flush()
    audit(db(), utente(), "bim_offerta", o.id, "CREAZIONE", {"informativa": i.id, "concorrente": o.concorrente})
    await db().commit()
    return await _offerte(i), HTTPStatus.CREATED


@bp.patch("/offerte/<id_>")
@usa
async def modifica_offerta(id_: str):
    o, dati = await _trova(BimOfferta, id_, "Offerta", scrivi=True, blocca=True), corpo(OffertaModifica)
    _revisione(o, dati.revisione)
    if dati.concorrente:
        o.concorrente = dati.concorrente
    if dati.risposte is not None:
        o.risposte = {k: v for k, v in dati.risposte.items() if v}
    if dati.affidatario is not None:
        if dati.affidatario:  # uno solo
            await db().execute(update(BimOfferta).where(BimOfferta.informativa_id == o.informativa_id, BimOfferta.id != o.id, BimOfferta.affidatario.is_(True))
                               .values(affidatario=False, revisione=BimOfferta.revisione + 1))  # fmt: skip
        o.affidatario = dati.affidatario
    _salvato(o)
    audit(db(), utente(), "bim_offerta", o.id, "MODIFICA", {"campi": sorted(dati.model_fields_set - {"revisione"})})
    await db().commit()
    return await _offerte(await _informativa(o.informativa_id))


@bp.delete("/offerte/<id_>")
@usa
async def elimina_offerta(id_: str):
    _elimina(await _trova(BimOfferta, id_, "Offerta", scrivi=True), "bim_offerta")
    await db().commit()
    return nessun_contenuto()


@bp.post("/offerte/<id_>/documento")
@usa
async def documento_offerta(id_: str):
    o = await _trova(BimOfferta, id_, "Offerta", scrivi=True, blocca=True)
    d = await _documento_caricato("offerta", o.informativa_id)
    o.documento_id = d.id
    _salvato(o)
    audit(db(), utente(), "bim_offerta", o.id, "DOCUMENTO", {"file": d.nome})
    await db().commit()
    return await _offerte(await _informativa(o.informativa_id)), HTTPStatus.CREATED


class NotaIn(BaseModel):
    sezione: Annotated[B.Testo, Field(min_length=1, max_length=40)]
    commissario: B.Titolo
    testo: Annotated[B.Testo, Field(min_length=1, max_length=20_000)]


class NotaModifica(BaseModel):
    commissario: B.Titolo
    testo: Annotated[B.Testo, Field(min_length=1, max_length=20_000)]


@bp.post("/offerte/<id_>/note")
@usa
async def nuova_nota(id_: str):
    dati = corpo(NotaIn)
    o = await _trova(BimOfferta, id_, "Offerta", scrivi=True)
    c = await _capitolato_valido(o.informativa_id)
    if dati.sezione not in {s["codice"] for s in (c.sezioni if c else [])} | set(o.risposte):
        raise N.InformativaNonValida("La sezione non è nel capitolato: ricaricare la pagina")
    db().add(BimOffertaNota(id=str(uuid.uuid4()), ente_id=ente_id(), offerta_id=o.id, utente=utente().username, creato_il=adesso(), **dati.model_dump()))
    audit(db(), utente(), "bim_offerta", o.id, "NOTA", {"sezione": dati.sezione, "commissario": dati.commissario})
    await db().commit()
    return await _offerte(await _informativa(o.informativa_id)), HTTPStatus.CREATED


async def _nota(id_: str) -> tuple[BimOffertaNota, BimOfferta]:
    n = await db().get(BimOffertaNota, id_)
    if n is None or n.ente_id != ente_id():
        raise _non_trovato("Nota")
    o = await _trova(BimOfferta, n.offerta_id, "Offerta", scrivi=True)
    if n.utente != utente().username:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi cambiare solo le note che hai scritto tu")
    return n, o


@bp.patch("/note/<id_>")
@usa
async def modifica_nota(id_: str):
    n, o = await _nota(id_)
    dati = corpo(NotaModifica)
    n.commissario, n.testo, n.aggiornato_il = dati.commissario, dati.testo, adesso()
    audit(db(), utente(), "bim_offerta", o.id, "NOTA_MODIFICATA", {"sezione": n.sezione, "commissario": n.commissario})
    await db().commit()
    return await _offerte(await _informativa(o.informativa_id))


@bp.delete("/note/<id_>")
@usa
async def elimina_nota(id_: str):
    n, o = await _nota(id_)
    audit(db(), utente(), "bim_offerta", o.id, "NOTA_ELIMINATA", {"sezione": n.sezione, "commissario": n.commissario, "testo": n.testo[:2000]})
    await db().delete(n)
    await db().commit()
    return nessun_contenuto()


# --- piano ---------------------------------------------------------------------------------------------------------------------


async def _piani(i: BimInformativa) -> dict[str, Any]:
    righe = (await db().scalars(select(BimPiano).where(BimPiano.informativa_id == i.id, BimPiano.eliminato_il.is_(None)).order_by(BimPiano.numero.desc()))).all()
    documenti, stati = await _documenti({p.documento_id for p in righe}), await F.stati(db(), ente_id(), "piano", [p.id for p in righe])
    c = await _capitolato_valido(i.id)
    sezioni = c.sezioni if c else []
    scelta = await db().scalar(select(BimOfferta).where(BimOfferta.informativa_id == i.id, BimOfferta.affidatario.is_(True), BimOfferta.eliminato_il.is_(None)))
    risposte = scelta.risposte if scelta else {}
    return {"piani": [{**_out(p, "numero", "data", "nota", "differenze"), "stato": stati[p.id], "nome_stato": F.NOMI[stati[p.id]], "documento": documenti.get(p.documento_id),
                       "conti": N.conta_differenze(p.differenze, sezioni, scelta is not None)} for p in righe],
            "capitolato": {"id": c.id, "numero": c.numero, "stato": c.stato} if c else None, "affidatario": scelta.concorrente if scelta else None,
            "sezioni": [{"codice": s["codice"], "titolo": s["titolo"], "capitolato": s["testo"], "chiesta": s["risposta"], "offerta": risposte.get(s["codice"])}
                        for s in sezioni]}  # fmt: skip


@bp.get("/<id_>/piani")
@mostra
async def piani(id_: str):
    """Le versioni del piano e, sezione per sezione, che cosa chiede il capitolato e che cosa ha offerto l'affidatario."""
    return await _piani(await _informativa(id_))


@bp.post("/<id_>/piani")
@usa
async def nuovo_piano(id_: str):
    """Multipart: `file`, `data`, `nota`. Le differenze già segnate non si copiano: il piano nuovo va riletto."""
    i = await _informativa(id_, scrivi=True, blocca=True)
    try:
        giorno = date.fromisoformat(x) if (x := (request.form.get("data") or "").strip()) else None
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Data non valida") from e
    d = await _documento_caricato("piano", i.id)
    ultimo = await db().scalar(select(BimPiano).where(BimPiano.informativa_id == i.id, BimPiano.eliminato_il.is_(None)).order_by(BimPiano.numero.desc()).limit(1))
    if ultimo is not None:
        vecchio = await db().get(BimInformativaDocumento, ultimo.documento_id) if ultimo.documento_id else None
        if vecchio is not None and vecchio.sha256 == d.sha256:
            await asyncio.to_thread(A.dentro(await B._base(), d.percorso).unlink, missing_ok=True)
            raise _conflitto(f"È lo stesso file della versione {ultimo.numero}")
    numero = (await db().scalar(select(func.max(BimPiano.numero)).where(BimPiano.informativa_id == i.id)) or 0) + 1
    p = BimPiano(id=str(uuid.uuid4()), ente_id=ente_id(), informativa_id=i.id, numero=numero, data=giorno, nota=(request.form.get("nota") or "").strip()[:20_000] or None,
                 differenze={}, documento_id=d.id, creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(p)
    await db().flush()
    audit(db(), utente(), "bim_piano", p.id, "CREAZIONE", {"informativa": i.id, "numero": numero, "file": d.nome})
    await db().commit()
    return await _piani(i), HTTPStatus.CREATED


async def _piano(id_: str) -> BimPiano:
    """Una versione del piano ancora da approvare."""
    p = await _trova(BimPiano, id_, "Piano", scrivi=True, blocca=True)
    if (stato := (await F.stati(db(), ente_id(), "piano", [p.id]))[p.id]) in (F.APPROVATA, F.SUPERATA):
        raise _conflitto(f"Questa versione del piano è {F.NOMI[stato].lower()}: caricarne una nuova")
    return p


class DifferenzaIn(BaseModel):
    capitolato: Literal[tuple(N.DIFFERENZE)] = "da_vedere"
    offerta: Literal[tuple(N.DIFFERENZE)] = "da_vedere"
    nota: Annotated[B.Testo, Field(max_length=5000)] | None = None


class PianoModifica(BaseModel):
    revisione: int
    data: date | None = None
    nota: Lungo | None = None
    differenze: dict[Annotated[str, Field(max_length=40)], DifferenzaIn] | None = Field(None, max_length=200)


@bp.patch("/piani/<id_>")
@usa
async def modifica_piano(id_: str):
    p, dati = await _piano(id_), corpo(PianoModifica)
    _revisione(p, dati.revisione)
    for k in ("data", "nota"):
        if k in dati.model_fields_set:
            setattr(p, k, getattr(dati, k) or None)
    if dati.differenze is not None:
        c = await _capitolato_valido(p.informativa_id)
        p.differenze = N.norma_differenze({k: v.model_dump() for k, v in dati.differenze.items()}, c.sezioni if c else [])
    _salvato(p)
    audit(db(), utente(), "bim_piano", p.id, "MODIFICA", {"campi": sorted(dati.model_fields_set - {"revisione"})})
    await db().commit()
    return await _piani(await _informativa(p.informativa_id))


@bp.delete("/piani/<id_>")
@usa
async def elimina_piano(id_: str):
    _elimina(await _piano(id_), "bim_piano")
    await db().commit()
    return nessun_contenuto()


# --- consegne -------------------------------------------------------------------------------------------------------------------


@bp.get("/modelli")
@mostra
async def modelli():
    """?q=: i modelli dell'ente da collegare a una consegna, con le loro versioni (al massimo 50 modelli)."""
    q = select(BimModello).where(BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None))
    for parola in (request.args.get("q") or "").split()[:6]:
        q = q.where(BimModello.titolo.like(f"%{parola}%"))
    righe = (await db().scalars(q.order_by(BimModello.titolo).limit(50))).all()
    versioni = await _versioni({m.id for m in righe})
    return [{"id": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "fase": m.fase, "contratto_id": m.contratto_id,
             "versioni": [{**v, "data": B._iso(v["data"])} for v in versioni.get(m.id, [])]} for m in righe]  # fmt: skip


async def _versioni(modelli_: set[str]) -> dict[str, list[dict[str, Any]]]:
    """modello → versioni {id, numero, data, stato} dalla prima; tutti i modelli chiesti che ci sono ancora."""
    if not modelli_:
        return {}
    vivi = (await db().scalars(select(BimModello.id).where(BimModello.id.in_(modelli_), BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))).all()
    fuori: dict[str, list[dict[str, Any]]] = {m: [] for m in vivi}
    q = select(BimVersione.id, BimVersione.modello_id, BimVersione.numero, BimVersione.creato_il, BimVersione.stato).where(BimVersione.modello_id.in_(vivi))
    for id_, m, n, quando, stato in (await db().execute(q.order_by(BimVersione.numero))).all() if vivi else ():
        fuori[m].append({"id": id_, "numero": n, "data": quando.date(), "stato": stato})
    return fuori


async def _consegne(i: BimInformativa) -> list[dict[str, Any]]:
    righe = (await db().scalars(select(BimConsegna).where(BimConsegna.informativa_id == i.id, BimConsegna.eliminato_il.is_(None))
                                .order_by(BimConsegna.scadenza, BimConsegna.creato_il, BimConsegna.id))).all()  # fmt: skip
    modelli_ = {r.modello_id for r in righe if r.modello_id}
    versioni = await _versioni(modelli_)
    titoli = dict((await db().execute(select(BimModello.id, BimModello.titolo).where(BimModello.id.in_(versioni)))).all()) if versioni else {}
    esiti = N.consegne([{"id": r.id, "scadenza": r.scadenza, "modello_id": r.modello_id, "versione_id": r.versione_id} for r in righe], versioni, date.today())
    fuori = []
    for r in righe:
        e = esiti[r.id]
        v = {**e["versione"], "data": B._iso(e["versione"]["data"])} if e["versione"] else None
        fuori.append({**_out(r, "titolo", "scadenza", "modello_id", "versione_id", "nota"), "modello": titoli.get(r.modello_id), "stato": e["stato"],
                      "nome_stato": N.CONSEGNE[e["stato"]], "giorni": e["giorni"], "motivo": e["motivo"], "versione": v})  # fmt: skip
    return fuori


@bp.get("/<id_>/consegne")
@mostra
async def consegne(id_: str):
    return await _consegne(await _informativa(id_))


class ConsegnaIn(BaseModel):
    titolo: B.Titolo
    scadenza: date
    modello_id: str | None = Field(None, max_length=36)
    versione_id: str | None = Field(None, max_length=36)
    nota: Lungo | None = None


class ConsegnaModifica(ConsegnaIn):
    revisione: int


async def _controlla_consegna(dati: ConsegnaIn) -> dict[str, Any]:
    if dati.modello_id:
        versioni = (await _versioni({dati.modello_id})).get(dati.modello_id)
        if versioni is None:
            raise _non_trovato("Modello")
        if dati.versione_id and dati.versione_id not in {v["id"] for v in versioni}:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La versione scelta non è di questo modello")
    elif dati.versione_id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per scegliere una versione serve il modello")
    return {"titolo": dati.titolo, "scadenza": dati.scadenza, "modello_id": dati.modello_id or None, "versione_id": dati.versione_id or None, "nota": dati.nota or None}


@bp.post("/<id_>/consegne")
@usa
async def nuova_consegna(id_: str):
    dati = corpo(ConsegnaIn)
    i = await _informativa(id_, scrivi=True)
    c = BimConsegna(id=str(uuid.uuid4()), ente_id=ente_id(), informativa_id=i.id, creato_da=utente().username, creato_il=adesso(), **await _controlla_consegna(dati))
    db().add(c)
    await db().flush()
    audit(db(), utente(), "bim_consegna", c.id, "CREAZIONE", {"informativa": i.id, "titolo": c.titolo, "scadenza": c.scadenza.isoformat()})
    await db().commit()
    return await _consegne(i), HTTPStatus.CREATED


@bp.patch("/consegne/<id_>")
@usa
async def modifica_consegna(id_: str):
    c, dati = await _trova(BimConsegna, id_, "Consegna", scrivi=True, blocca=True), corpo(ConsegnaModifica)
    _revisione(c, dati.revisione)
    B._cambi(c, await _controlla_consegna(dati))
    _salvato(c)
    audit(db(), utente(), "bim_consegna", c.id, "MODIFICA", {"titolo": c.titolo, "scadenza": c.scadenza.isoformat(), "versione": c.versione_id})
    await db().commit()
    return await _consegne(await _informativa(c.informativa_id))


@bp.delete("/consegne/<id_>")
@usa
async def elimina_consegna(id_: str):
    _elimina(await _trova(BimConsegna, id_, "Consegna", scrivi=True), "bim_consegna")
    await db().commit()
    return nessun_contenuto()
