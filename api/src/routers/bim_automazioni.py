"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): archivio degli IDS dell'ente e controlli automatici.

Archivio degli IDS (common/bim/ids.py). L'id «ontologia» è l'IDS ricavato dall'ontologia dell'ente, sempre aggiornato:
- `GET /ids` elenco · `POST /ids` (multipart: file, titolo, note) · `GET|PATCH|DELETE /ids/<id>` (`?versione=` per una versione vecchia)
- `POST /ids/<id>/versioni` (file, nota) · `GET /ids/<id>/file?versione=` scarica («Usa») · `GET /ids/<id>/xml` per il visualizzatore («Mostra»)
- `POST /ids/esegui` {ids:[…], versioni:[…], sede_id?} una bim_verifica per IDS, eseguita dal worker con il servizio `bim`

Automazioni (common/bim/automazioni.py): le esegue il worker quando una versione nuova è pronta.
- `GET|POST /automazioni`, `GET|PATCH|DELETE /automazioni/<id>` · `PUT /automazioni/<id>/segui` {quando: tutte|problemi|null}
- `POST /automazioni/<id>/esegui` {versioni?: […]} «Esegui adesso» · `GET /automazioni/<id>/esecuzioni` · `GET /esecuzioni?sede_id=`

Permessi: scheda BIM → Verifica progetto; «Mostra» legge e segue, «Usa» carica, scarica, modifica ed esegue."""

from __future__ import annotations

import asyncio
import uuid
from http import HTTPStatus
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from common.bim import automazioni as AU
from common.bim import ids as I
from common.bim.modelli import BimModello, BimVersione, adesso
from common.bim.modelli_automazioni import (QUANDO, BimAutomazione, BimAutomazioneEsecuzione, BimAutomazioneSeguace, BimIds,
                                            BimIdsVersione)  # fmt: skip
from common.bim.modelli_coordinamento import BimMatrice
from common.bim.verifiche import VerificaNonValida
from common.dati_ente.modelli import Sede
from deps import audit, db, ente_id, utente
from routers.bim import MAX_VERSIONI, Id, Titolo, _iso, _leggi_dati, _righe, _voce
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto

bp = Blueprint("bim_automazioni", __name__, url_prefix="/api/v1/bim")

for _tipo in (VerificaNonValida, AU.AutomazioneNonValida):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

Nota = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)]
MASSIMO_ESECUZIONI = 200


# --- archivio degli IDS --------------------------------------------------------------------------------


def _versione_ids(v: BimIdsVersione) -> dict[str, Any]:
    r = v.riassunto or {}
    return {**{k: _iso(getattr(v, k)) for k in ("numero", "nome_file", "sha256", "dimensione", "nota", "creato_da", "creato_il")},
            **{k: r.get(k) for k in ("specifiche", "con_problemi", "autore", "data", "versioni_ifc")}, "titolo_file": r.get("titolo")}  # fmt: skip


def _ids_out(x: BimIds, ultima: BimIdsVersione | None, versioni: int = 1) -> dict[str, Any]:
    u = _versione_ids(ultima) if ultima else {}
    return {**{k: _iso(getattr(x, k)) for k in ("id", "titolo", "note", "creato_da", "creato_il", "aggiornato_il")}, "versioni": versioni,
            **{k: u.get(k) for k in ("numero", "nome_file", "dimensione", "specifiche", "con_problemi", "versioni_ifc")},
            "caricato_il": u.get("creato_il"), "ontologia": False}  # fmt: skip


async def _ids(id_: str) -> BimIds:
    x = await I.trova(db(), ente_id(), id_)
    if x is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "IDS non trovato")
    return x


async def _versione(x: BimIds, con_file: bool = False) -> BimIdsVersione:
    v = await I.ultima_versione(db(), x.id, request.args.get("versione", type=int), con_file)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione dell'IDS non trovata")
    return v


def _contenuto() -> tuple[bytes, str]:
    f = file_caricato("file")
    nome = PurePosixPath((f.filename or "requisiti.ids").replace("\\", "/")).name[:255]
    if not nome.lower().endswith((".ids", ".xml")):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Serve un file .ids")
    return f.read(I.MAX_FILE + 1), nome


@bp.get("/ids")
@_voce("mostra", "verifica")
async def elenco_ids():
    """Prima quello ricavato dall'ontologia, se ha qualcosa da chiedere; poi l'archivio."""
    righe = (await db().scalars(select(BimIds).where(BimIds.ente_id == ente_id(), BimIds.eliminato_il.is_(None)).order_by(BimIds.titolo))).all()
    ultime, quante = {}, {}
    if righe:
        q = select(BimIdsVersione).where(BimIdsVersione.ids_id.in_([x.id for x in righe])).options(I.defer(BimIdsVersione.contenuto, raiseload=True))
        for v in (await db().scalars(q.order_by(BimIdsVersione.numero))).all():
            ultime[v.ids_id], quante[v.ids_id] = v, quante.get(v.ids_id, 0) + 1
    fuori = [_ids_out(x, ultime.get(x.id), quante.get(x.id, 0)) for x in righe]
    try:
        dati, avvisi = await I.dall_ontologia(db(), ente_id())
    except I.IdsNonValido:
        return fuori
    r = I.riassunto(await asyncio.to_thread(I.leggi, dati))
    return [{"id": I.ONTOLOGIA, "titolo": I.TITOLO_ONTOLOGIA, "note": None, "numero": None, "nome_file": I.FILE_ONTOLOGIA, "dimensione": len(dati),
             "specifiche": r["specifiche"], "con_problemi": r["con_problemi"], "versioni_ifc": r["versioni_ifc"], "versioni": 0, "ontologia": True,
             "nota": "sempre aggiornato con l'ontologia", "avvisi": len(avvisi), "creato_da": None, "creato_il": None, "aggiornato_il": None,
             "caricato_il": None}, *fuori]  # fmt: skip


@bp.post("/ids")
@_voce("usa", "verifica")
async def nuovo_ids():
    dati, nome = _contenuto()
    x = BimIds(id=str(uuid.uuid4()), ente_id=ente_id(), titolo="-", note=(request.form.get("note") or "").strip()[:10_000] or None,
               creato_da=utente().username, creato_il=adesso())  # fmt: skip
    v = await asyncio.to_thread(I.versione_nuova, x.id, 1, nome, dati, utente().username)
    x.titolo = ((request.form.get("titolo") or "").strip() or v.riassunto["titolo"] or nome.rsplit(".", 1)[0])[:255]
    db().add(x)
    await db().flush()
    db().add(v)
    audit(db(), utente(), "bim_ids", x.id, "CREAZIONE", {"titolo": x.titolo, "file": nome})
    await db().commit()
    return await _ids_intero(x), HTTPStatus.CREATED


async def _ids_intero(x: BimIds) -> dict[str, Any]:
    v = await _versione(x, con_file=True)
    letto = await asyncio.to_thread(lambda: I.leggi(I.contenuto(v)))
    q = select(BimIdsVersione).where(BimIdsVersione.ids_id == x.id).options(I.defer(BimIdsVersione.contenuto)).order_by(BimIdsVersione.numero.desc())
    versioni = [_versione_ids(r) for r in (await db().scalars(q)).all()]
    return {**_ids_out(x, v, len(versioni)), "elenco_versioni": versioni, "info": {k: letto[k] for k in ("titolo", "descrizione", "autore", "data", "versione", "scopo")},
            "elenco_specifiche": I.in_italiano(letto)}  # fmt: skip


@bp.get("/ids/<id_>")
@_voce("mostra", "verifica")
async def leggi_ids(id_: str):
    if id_ == I.ONTOLOGIA:
        dati, avvisi = await I.dall_ontologia(db(), ente_id())
        letto = await asyncio.to_thread(I.leggi, dati)
        return {"id": id_, "titolo": I.TITOLO_ONTOLOGIA, "ontologia": True, "numero": None, "nome_file": I.FILE_ONTOLOGIA, "specifiche": len(letto["specifiche"]),
                "versioni": 0, "elenco_versioni": [], "avvisi": avvisi, "elenco_specifiche": I.in_italiano(letto),
                "info": {k: letto[k] for k in ("titolo", "descrizione", "autore", "data", "versione", "scopo")}}  # fmt: skip
    return await _ids_intero(await _ids(id_))


class IdsModifica(BaseModel):
    titolo: Titolo | None = None
    note: Nota | None = None


@bp.patch("/ids/<id_>")
@_voce("usa", "verifica")
async def modifica_ids(id_: str):
    x, dati = await _ids(id_), corpo(IdsModifica).model_dump(exclude_unset=True)
    if dati.get("titolo"):
        x.titolo = dati["titolo"]
    if "note" in dati:
        x.note = dati["note"] or None
    x.aggiornato_il = adesso()
    audit(db(), utente(), "bim_ids", x.id, "MODIFICA", dati)
    await db().commit()
    return await _ids_intero(x)


@bp.delete("/ids/<id_>")
@_voce("usa", "verifica")
async def elimina_ids(id_: str):
    """Eliminazione logica: le verifiche già fatte restano leggibili. Le automazioni che lo usano saltano il passo e lo dicono."""
    x = await _ids(id_)
    x.eliminato_il = adesso()
    audit(db(), utente(), "bim_ids", x.id, "ELIMINAZIONE", {"titolo": x.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/ids/<id_>/versioni")
@_voce("usa", "verifica")
async def nuova_versione_ids(id_: str):
    x = await _ids(id_)
    dati, nome = _contenuto()
    v = await asyncio.to_thread(I.versione_nuova, x.id, 0, nome, dati, utente().username, (request.form.get("nota") or "").strip()[:10_000] or None)
    v.numero = await I.numero_successivo(db(), x.id)
    ultima = await I.ultima_versione(db(), x.id)
    if ultima is not None and ultima.sha256 == v.sha256:
        raise ErroreApi(HTTPStatus.CONFLICT, f"È lo stesso file della versione {ultima.numero}")
    db().add(v)
    x.aggiornato_il = adesso()
    audit(db(), utente(), "bim_ids", x.id, "VERSIONE", {"numero": v.numero, "file": nome})
    await db().commit()
    return await _ids_intero(x), HTTPStatus.CREATED


async def _file_ids(id_: str) -> tuple[bytes, str]:
    if id_ == I.ONTOLOGIA:
        return (await I.dall_ontologia(db(), ente_id()))[0], I.FILE_ONTOLOGIA
    x = await _ids(id_)
    v = await _versione(x, con_file=True)
    return await asyncio.to_thread(I.contenuto, v), I.nome_scaricato(x.titolo, v.numero)


@bp.get("/ids/<id_>/file")
@_voce("usa", "verifica")
async def scarica_ids(id_: str):
    dati, nome = await _file_ids(id_)
    return allegato(dati, "application/xml", nome)


@bp.get("/ids/<id_>/xml")
@_voce("mostra", "verifica")
async def xml_ids(id_: str):
    """Per eseguirlo nel visualizzatore. `nosniff` e testo semplice: il file di un utente non diventa mai una pagina."""
    dati, _ = await _file_ids(id_)
    return await asyncio.to_thread(I.in_utf8, dati), HTTPStatus.OK, {
        "Content-Type": "text/plain; charset=utf-8", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}  # fmt: skip


class EseguiIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=AU.MAX_IDS)
    versioni: list[str] = Field(min_length=1, max_length=MAX_VERSIONI)
    sede_id: Id | None = None


@bp.post("/ids/esegui")
@_voce("usa", "verifica")
async def esegui_ids():
    dati = corpo(EseguiIds)
    await _leggi_dati(Sede, dati.sede_id, "Sede")
    verifiche = [await I.avvia(db(), ente_id=ente_id(), ids_id=i, versioni=dati.versioni, sede_id=dati.sede_id, creato_da=utente().username)
                 for i in dict.fromkeys(dati.ids)]  # fmt: skip
    for v in verifiche:
        audit(db(), utente(), "bim_verifica", v, "CREAZIONE", {"tipo": "ids"})
    await db().commit()
    return {"verifiche": verifiche}, HTTPStatus.ACCEPTED


# --- automazioni ---------------------------------------------------------------------------------------------


class PassiIn(BaseModel):
    confronto: bool = False
    ontologia: bool = False
    codici: bool = False
    solo_cambiati: bool = False
    matrici: list[str] = Field(default_factory=list, max_length=AU.MAX_MATRICI)
    ids: list[str] = Field(default_factory=list, max_length=AU.MAX_IDS)


class AutomazioneIn(BaseModel):
    titolo: Titolo
    sede_id: Id | None = None
    modello_id: str | None = Field(None, max_length=36)
    passi: PassiIn
    segnalazioni: bool = False
    attiva: bool = True


class AutomazioneModifica(AutomazioneIn):
    titolo: Titolo = "-"
    passi: PassiIn = Field(default_factory=PassiIn)


async def _automazione(id_: str) -> BimAutomazione:
    a = await db().scalar(select(BimAutomazione).where(BimAutomazione.id == id_, BimAutomazione.ente_id == ente_id(), BimAutomazione.eliminato_il.is_(None)))
    if a is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Automazione non trovata")
    return a


async def _controlla(dati: dict[str, Any], prima: BimAutomazione | None = None) -> None:
    """Modello, sede, matrici e IDS dell'ente. Quelli eliminati dopo si tengono, così una modifica al titolo non li perde."""
    if prima and dati.get("modello_id", prima.modello_id) == prima.modello_id and dati.get("sede_id", prima.sede_id) == prima.sede_id:
        dati.pop("modello_id", None)  # non cambia: un'automazione di un modello eliminato si può ancora spegnere o rinominare
        dati.pop("sede_id", None)
        modello_id = None
    else:
        modello_id = dati.get("modello_id", prima.modello_id if prima else None)
    if modello_id:
        m = await db().scalar(select(BimModello).where(BimModello.id == modello_id, BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))
        if m is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il modello non c'è più")
        dati["sede_id"] = m.sede_id
    elif "sede_id" in dati:
        await _leggi_dati(Sede, dati["sede_id"], "Sede")
    if "passi" in dati:
        dati["passi"] = p = AU.norma_passi(dati["passi"])
        nomi = await AU.titoli(db(), ente_id(), [p])
        for k, cosa in (("matrici", "Una matrice"), ("ids", "Un IDS")):
            if any(x not in nomi[k] and x not in ((prima.passi or {}).get(k) or [] if prima else []) for x in p[k]):
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{cosa} dell'automazione non c'è più")
        nuove = set(p["matrici"]) - set((prima.passi or {}).get("matrici") or [] if prima else [])
        if nuove and await db().scalar(select(BimMatrice.id).where(BimMatrice.id.in_(nuove), BimMatrice.condivisa.is_(False),
                                                                   BimMatrice.creato_da != utente().username).limit(1)) is not None:  # fmt: skip
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una matrice dell'automazione non è condivisa con te")
    if dati.get("segnalazioni", prima.segnalazioni if prima else False) and not (dati.get("passi") or (prima.passi if prima else {})).get("matrici"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Le segnalazioni automatiche nascono dalle interferenze: scegliere almeno una matrice")


def _esecuzione_out(e: BimAutomazioneEsecuzione, v: BimVersione | None, m: BimModello | None, titolo: str | None = None) -> dict[str, Any]:
    return {**{k: _iso(getattr(e, k)) for k in ("id", "automazione_id", "versione_id", "origine", "stato", "problemi", "nuovi", "errore", "creato_da",
                                                "creato_il", "finita_il")},
            "passi": e.passi or [], "segnalazioni": e.segnalazioni or [], "automazione": titolo, "modello_id": m.id if m else None,
            "modello": m.titolo if m else None, "versione": v.numero if v else None}  # fmt: skip


async def _esecuzioni(*filtri, limite: int = MASSIMO_ESECUZIONI) -> list[dict[str, Any]]:
    q = select(BimAutomazioneEsecuzione, BimVersione, BimModello, BimAutomazione.titolo).join(
        BimAutomazione, BimAutomazione.id == BimAutomazioneEsecuzione.automazione_id).outerjoin(
        BimVersione, BimVersione.id == BimAutomazioneEsecuzione.versione_id).outerjoin(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimAutomazioneEsecuzione.ente_id == ente_id(), *filtri)  # fmt: skip
    return [_esecuzione_out(*r) for r in (await db().execute(q.order_by(BimAutomazioneEsecuzione.creato_il.desc()).limit(limite))).all()]


async def _automazioni_out(righe: list[BimAutomazione]) -> list[dict[str, Any]]:
    if not righe:
        return []
    ids = [a.id for a in righe]
    nomi = await AU.titoli(db(), ente_id(), [a.passi for a in righe])
    segue = dict((await db().execute(select(BimAutomazioneSeguace.automazione_id, BimAutomazioneSeguace.quando).where(
        BimAutomazioneSeguace.user_id == utente().id, BimAutomazioneSeguace.automazione_id.in_(ids)))).all())  # fmt: skip
    quanti = dict((await db().execute(select(BimAutomazioneSeguace.automazione_id, func.count()).where(
        BimAutomazioneSeguace.automazione_id.in_(ids)).group_by(BimAutomazioneSeguace.automazione_id))).all())  # fmt: skip
    ultime = select(BimAutomazioneEsecuzione.automazione_id, func.max(BimAutomazioneEsecuzione.creato_il).label("quando")).where(
        BimAutomazioneEsecuzione.automazione_id.in_(ids)).group_by(BimAutomazioneEsecuzione.automazione_id).subquery()  # fmt: skip
    ultima = {}
    for e in await _esecuzioni(BimAutomazioneEsecuzione.automazione_id == ultime.c.automazione_id, BimAutomazioneEsecuzione.creato_il == ultime.c.quando):
        ultima.setdefault(e["automazione_id"], e)
    modelli = dict((await db().execute(select(BimModello.id, BimModello.titolo).where(BimModello.id.in_({a.modello_id for a in righe if a.modello_id})))).all())
    sedi = await _righe(Sede, {a.sede_id for a in righe if a.sede_id})
    fuori = []
    for a in righe:
        p, s = AU.norma_passi(a.passi), sedi.get(a.sede_id)
        fuori.append({
            **{k: _iso(getattr(a, k)) for k in ("id", "titolo", "sede_id", "modello_id", "segnalazioni", "attiva", "attiva_dal", "creato_da", "creato_il",
                                                "modificato_da", "aggiornato_il")},
            "passi": p, "sede": f"{s.codice} – {s.denominazione}" if s else None, "modello": modelli.get(a.modello_id),
            "nomi": {k: [{"id": x, "titolo": nomi[k].get(x)} for x in p[k]] for k in ("matrici", "ids")},
            "segui": segue.get(a.id), "seguaci": quanti.get(a.id, 0), "ultima": ultima.get(a.id),
        })  # fmt: skip
    return fuori


@bp.get("/automazioni")
@_voce("mostra", "verifica")
async def elenco_automazioni():
    """?sede_id=: quelle della sede e quelle che valgono per tutto l'ente."""
    q = select(BimAutomazione).where(BimAutomazione.ente_id == ente_id(), BimAutomazione.eliminato_il.is_(None))
    if (sede := request.args.get("sede_id", type=int)) is not None:
        della_sede = select(BimModello.id).where(BimModello.sede_id == sede, BimModello.ente_id == ente_id())
        q = q.where(or_(BimAutomazione.modello_id.in_(della_sede), BimAutomazione.modello_id.is_(None) & or_(
            BimAutomazione.sede_id == sede, BimAutomazione.sede_id.is_(None))))  # fmt: skip
    return await _automazioni_out(list((await db().scalars(q.order_by(BimAutomazione.titolo).limit(500))).all()))


@bp.post("/automazioni")
@_voce("usa", "verifica")
async def nuova_automazione():
    dati = corpo(AutomazioneIn).model_dump()
    await _controlla(dati)
    a = BimAutomazione(id=str(uuid.uuid4()), ente_id=ente_id(), creato_da=utente().username, creato_il=adesso(), attiva_dal=adesso(), **dati)
    db().add(a)
    audit(db(), utente(), "bim_automazione", a.id, "CREAZIONE", {"titolo": a.titolo})
    await db().commit()
    return (await _automazioni_out([a]))[0], HTTPStatus.CREATED


@bp.get("/automazioni/<id_>")
@_voce("mostra", "verifica")
async def leggi_automazione(id_: str):
    return (await _automazioni_out([await _automazione(id_)]))[0]


@bp.patch("/automazioni/<id_>")
@_voce("usa", "verifica")
async def modifica_automazione(id_: str):
    a, dati = await _automazione(id_), corpo(AutomazioneModifica).model_dump(exclude_unset=True)
    await _controlla(dati, a)
    if dati.get("attiva") and not a.attiva:
        a.attiva_dal = adesso()  # le versioni arrivate mentre era spenta non si controllano da sole
    for k, x in dati.items():
        setattr(a, k, x)
    a.modificato_da, a.aggiornato_il = utente().username, adesso()
    audit(db(), utente(), "bim_automazione", a.id, "MODIFICA", dati)
    await db().commit()
    return (await _automazioni_out([a]))[0]


@bp.delete("/automazioni/<id_>")
@_voce("usa", "verifica")
async def elimina_automazione(id_: str):
    a = await _automazione(id_)
    a.eliminato_il, a.attiva = adesso(), False
    audit(db(), utente(), "bim_automazione", a.id, "ELIMINAZIONE", {"titolo": a.titolo})
    await db().commit()
    return nessun_contenuto()


class SeguiIn(BaseModel):
    quando: Literal[QUANDO] | None = None


@bp.put("/automazioni/<id_>/segui")
@_voce("mostra", "verifica")
async def segui(id_: str):
    """Ognuno per sé: avviso a ogni esecuzione, solo se ci sono problemi nuovi (o un controllo non riuscito), o mai."""
    a, quando = await _automazione(id_), corpo(SeguiIn).quando
    s = await db().get(BimAutomazioneSeguace, (a.id, utente().id))
    if quando is None:
        if s is not None:
            await db().delete(s)
    elif s is None:
        db().add(BimAutomazioneSeguace(automazione_id=a.id, user_id=utente().id, quando=quando))
    else:
        s.quando = quando
    try:
        await db().commit()
    except IntegrityError:  # due clic insieme
        await db().rollback()
    return {"segui": quando}


class EseguiIn(BaseModel):
    versioni: list[str] | None = Field(None, min_length=1, max_length=MAX_VERSIONI)


@bp.post("/automazioni/<id_>/esegui")
@_voce("usa", "verifica")
async def esegui_adesso(id_: str):
    """Sull'ultima versione pronta di ogni modello che l'automazione guarda, o sulle versioni indicate. Anche se è spenta."""
    a, scelte = await _automazione(id_), corpo(EseguiIn).versioni
    possibili = await AU.ultime_versioni(db(), a)
    if scelte is not None:
        valide = set((await db().scalars(select(BimVersione.id).join(BimModello, BimModello.id == BimVersione.modello_id).where(
            BimVersione.id.in_(scelte), BimVersione.ente_id == ente_id(), BimVersione.stato == "pronto", BimModello.eliminato_il.is_(None)))).all())  # fmt: skip
        if valide != set(scelte):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una versione scelta non c'è più o non è pronta")
        possibili = list(dict.fromkeys(scelte))
    if not possibili:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessun modello pronto da controllare")
    if len(possibili) > MAX_VERSIONI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"L'automazione guarda {len(possibili)} modelli: sceglierne al massimo {MAX_VERSIONI} per volta")
    in_corso = set((await db().scalars(select(BimAutomazioneEsecuzione.versione_id).where(
        BimAutomazioneEsecuzione.automazione_id == a.id, BimAutomazioneEsecuzione.stato.in_(("in_coda", "in_corso"))))).all())  # fmt: skip
    nuove = [v for v in possibili if v not in in_corso]
    if not nuove:
        raise ErroreApi(HTTPStatus.CONFLICT, "I controlli sono già in corso")
    audit(db(), utente(), "bim_automazione", a.id, "ESECUZIONE", {"versioni": nuove})
    chi, automazione = utente().username, a.id
    ids = [await AU.crea(db(), ente_id=ente_id(), automazione_id=automazione, versione_id=v, chiave=f"utente:{uuid.uuid4()}", origine="utente", creato_da=chi)
           for v in nuove]  # fmt: skip
    return {"esecuzioni": [i for i in ids if i]}, HTTPStatus.ACCEPTED


@bp.get("/automazioni/<id_>/esecuzioni")
@_voce("mostra", "verifica")
async def registro(id_: str):
    a = await _automazione(id_)
    return await _esecuzioni(BimAutomazioneEsecuzione.automazione_id == a.id)


@bp.get("/esecuzioni")
@_voce("mostra", "verifica")
async def esecuzioni_sede():
    """Il registro di tutte le automazioni, anche eliminate: ?sede_id= quelle sui modelli della sede, ?id= una sola."""
    filtri = []
    if (sede := request.args.get("sede_id", type=int)) is not None:
        filtri.append(BimModello.sede_id == sede)
    if id_ := request.args.get("id"):
        filtri.append(BimAutomazioneEsecuzione.id == id_)
    return await _esecuzioni(*filtri)
