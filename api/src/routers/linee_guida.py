"""Atti → Linee guida: le regole dell'ufficio e i documenti controllati con quelle regole (31/12/2026, progettazione/aura_linee_guida.md).

Le linee guida sono di tutto l'ente; si usano solo quelle approvate da una persona, e ogni modifica le riporta in bozza (le versioni approvate
restano). La revisione di un documento la vede solo chi l'ha chiesta."""

from __future__ import annotations

import asyncio
import re
from http import HTTPStatus
from pathlib import PurePath
from typing import Any

from flask import Blueprint, request
from pa_common import ingresso
from pa_common.errori import FileNonValido
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from auth.gruppi import richiede_voce
from common import archivio, coda, formati, letture
from common import gruppi as G
from common.linee_guida import lavoro, word
from common.linee_guida import regole as R
from common.linee_guida.modelli import (
    ANNULLATA, APPROVATA, BOZZA, COMPLETATA, ERRORE, ESITI, IN_CODA, IN_LETTURA, LineaGuida, Revisione, VersioneLinea,
)  # fmt: skip
from common.models import User
from deps import audit, db, ente_id, impostazioni, notifica, utente
from web import ErroreApi, allegato, allegato_foglio, corpo, formato_foglio, modulo, nessun_contenuto

bp = Blueprint("linee_guida", __name__, url_prefix="/api/v1/linee-guida")

VOCE = "atti.linee_guida"


def _422(testo: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, testo)


async def _linea(linea_id: str, *, ferma: bool = False) -> LineaGuida:
    x = await db().get(LineaGuida, linea_id)
    if x is None or x.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Linea guida non trovata")
    if ferma and x.stato == IN_LETTURA:
        raise ErroreApi(HTTPStatus.CONFLICT, "AURA sta ancora leggendo il documento: aspetta che finisca")
    return x


async def _nomi(ids: set[str | None]) -> dict[str, str]:
    ids.discard(None)
    return {u.id: u.nome_completo or u.username for u in (await db().scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}


def _sintesi(x: LineaGuida, nomi: dict[str, str]) -> dict[str, Any]:
    return {"id": x.id, "titolo": x.titolo, "descrizione": x.descrizione, "stato": x.stato, "regole": len(x.regole), "versione": x.versione,
            "documento": x.file_nome, "avanzamento": [x.pezzi_fatti, x.pezzi_totali] if x.stato == IN_LETTURA else None, "errore": x.errore,
            "approvata_da": nomi.get(x.approvata_da or ""), "approvata_il": x.approvata_il}  # fmt: skip


async def _vista(x: LineaGuida) -> dict[str, Any]:
    versioni = (await db().scalars(select(VersioneLinea).where(VersioneLinea.linea_guida_id == x.id).order_by(VersioneLinea.numero.desc()))).all()
    nomi = await _nomi({x.approvata_da, *(v.approvata_da for v in versioni)})
    return _sintesi(x, nomi) | {
        "regole": x.regole,
        "versioni": [{"numero": v.numero, "approvata_da": nomi.get(v.approvata_da or ""), "approvata_il": v.approvata_il, "regole": len(v.regole)}
                     for v in versioni],
    }  # fmt: skip


async def _file(ammesse: set[str]) -> tuple[str, str]:
    """(nome, percorso nell'archivio) del file caricato."""
    f = request.files.get("file")
    if f is None:
        raise _422("File mancante nel campo 'file'")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande")
    try:
        letto = await asyncio.to_thread(ingresso.verifica, contenuto, f.filename or "documento", ammesse)
    except FileNonValido as e:
        raise _422(str(e)) from e
    salvato = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, letto.contenuto, letto.nome)
    return letto.nome[:255], salvato.percorso


# --- linee guida --------------------------------------------------------------------------------------------


class LineaIn(BaseModel):
    titolo: str = Field(min_length=3, max_length=200)
    descrizione: str | None = Field(default=None, max_length=1000)


class LineaModifica(BaseModel):
    titolo: str | None = Field(default=None, min_length=3, max_length=200)
    descrizione: str | None = Field(default=None, max_length=1000)
    regole: list[dict[str, Any]] | None = None


@bp.get("")
@richiede_voce(VOCE, G.MOSTRA)
async def elenco():
    """Le linee guida dell'ente. Si usano solo quelle con stato `approvata`."""
    linee = (await db().scalars(select(LineaGuida).where(LineaGuida.ente_id == ente_id()).order_by(LineaGuida.titolo))).all()
    nomi = await _nomi({x.approvata_da for x in linee})
    return {"linee": [_sintesi(x, nomi) for x in linee], "limiti": {"regole": R.MAX_REGOLE}}


@bp.post("")
@richiede_voce(VOCE)
async def crea():
    """Una linea guida vuota, da scrivere a mano."""
    dati = corpo(LineaIn)
    x = LineaGuida(ente_id=ente_id(), creata_da=utente().id, titolo=dati.titolo.strip(), descrizione=dati.descrizione, stato=BOZZA)
    db().add(x)
    await db().flush()
    audit(db(), utente(), "linea_guida", x.id, "CREATA")
    await db().commit()
    return await _vista(x), HTTPStatus.CREATED


@bp.post("/da-documento")
@richiede_voce(VOCE)
async def crea_da_documento():
    """Da una procedura o da un documento tipo (campo `file`): il modello propone le regole, restano in bozza finché una persona le approva."""
    dati = modulo(LineaIn)
    nome, percorso = await _file(letture.FORMATI)
    x = LineaGuida(ente_id=ente_id(), creata_da=utente().id, titolo=dati.titolo.strip(), descrizione=dati.descrizione, stato=IN_LETTURA,
                   file_nome=nome, file_percorso=percorso, toccata_il=letture.ora())  # fmt: skip
    db().add(x)
    await db().flush()
    audit(db(), utente(), "linea_guida", x.id, "CREATA", {"da_documento": True})
    await db().commit()
    await notifica(coda.ASSISTENTE, {"documentale": "linee", "id": x.id})
    return await _vista(x), HTTPStatus.ACCEPTED


@bp.get("/<linea_id>")
@richiede_voce(VOCE, G.MOSTRA)
async def dettaglio(linea_id: str):
    return await _vista(await _linea(linea_id))


@bp.put("/<linea_id>")
@richiede_voce(VOCE)
async def modifica(linea_id: str):
    """Corregge la linea guida. Se cambiano le regole torna in bozza e va approvata di nuovo."""
    dati = corpo(LineaModifica)
    x = await _linea(linea_id, ferma=True)
    if dati.titolo:
        x.titolo = dati.titolo.strip()
    if "descrizione" in dati.model_fields_set:
        x.descrizione = dati.descrizione
    if dati.regole is not None:
        try:
            nuove = R.controlla(dati.regole, x.regole)
        except R.RegoleNonValide as e:
            raise _422(str(e)) from e
        if nuove != x.regole:
            x.regole, x.stato, x.errore, x.approvata_da, x.approvata_il = nuove, BOZZA, None, None, None
            audit(db(), utente(), "linea_guida", x.id, "MODIFICATA")
    await db().commit()
    return await _vista(x)


@bp.post("/<linea_id>/approva")
@richiede_voce(VOCE)
async def approva(linea_id: str):
    """Una persona approva le regole com'è scritto adesso: nasce una versione che non cambia più."""
    x = await _linea(linea_id, ferma=True)
    if x.stato == APPROVATA:
        raise ErroreApi(HTTPStatus.CONFLICT, "La linea guida è già approvata")
    if not x.regole:
        raise _422("Serve almeno una regola")
    x.versione += 1
    x.stato, x.approvata_da, x.approvata_il, x.errore = APPROVATA, utente().id, letture.ora(), None
    db().add(VersioneLinea(linea_guida_id=x.id, numero=x.versione, regole=x.regole, approvata_da=utente().id, approvata_il=x.approvata_il))
    audit(db(), utente(), "linea_guida", x.id, "APPROVATA", {"versione": x.versione})
    await db().commit()
    return await _vista(x)


@bp.post("/<linea_id>/versioni/<int:numero>/riprendi")
@richiede_voce(VOCE)
async def riprendi_versione(linea_id: str, numero: int):
    """Riporta le regole a quelle di una versione approvata, in bozza."""
    x = await _linea(linea_id, ferma=True)
    v = await db().scalar(select(VersioneLinea).where(VersioneLinea.linea_guida_id == x.id, VersioneLinea.numero == numero))
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione non trovata")
    x.regole, x.stato, x.approvata_da, x.approvata_il = v.regole, BOZZA, None, None
    audit(db(), utente(), "linea_guida", x.id, "VERSIONE_RIPRESA", {"versione": numero})
    await db().commit()
    return await _vista(x)


@bp.delete("/<linea_id>")
@richiede_voce(VOCE)
async def elimina(linea_id: str):
    """Elimina la linea guida con le sue versioni; le revisioni già fatte restano."""
    x = await _linea(linea_id)
    percorso = x.file_percorso
    for v in (await db().scalars(select(VersioneLinea).where(VersioneLinea.linea_guida_id == x.id))).all():
        await db().delete(v)
    for r in (await db().scalars(select(Revisione).where(Revisione.linea_guida_id == x.id))).all():
        r.linea_guida_id = None
    await db().flush()
    await db().delete(x)
    audit(db(), utente(), "linea_guida", linea_id, "ELIMINATA")
    await db().commit()
    if percorso:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, percorso)
    return nessun_contenuto()


_COLONNE = ("Tema", "Si vuole", "Si può accettare", "Non si accetta", "Perché", "Pagina", "Frase del documento di partenza")


@bp.get("/<linea_id>/esporta")
@richiede_voce(VOCE)
async def esporta(linea_id: str):
    """Le regole in Excel, LibreOffice o CSV."""
    x = await _linea(linea_id)
    righe = [[r["tema"], r["posizione"], r["accettabile"], r["inaccettabile"], r["perche"], r["pagina"], r["frase"]] for r in x.regole]
    return allegato_foglio(list(_COLONNE), righe, _nome(x.titolo), formato_foglio("xlsx"), x.titolo)


def _nome(titolo: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", titolo).strip("_")[:60] or "linea_guida"


# --- revisioni ----------------------------------------------------------------------------------------------------


class EsitoIn(BaseModel):
    """`testo_proposto` corregge la proposta; `scartata` la toglie dalla copia Word."""

    testo_proposto: str | None = Field(default=None, max_length=3000)
    scartata: bool | None = None


async def _revisione(revisione_id: str, *, pronta: bool = False) -> Revisione:
    r = await db().get(Revisione, revisione_id)
    if r is None or r.ente_id != ente_id() or r.utente_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Revisione non trovata")
    if pronta and r.stato == IN_CODA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il controllo non è ancora finito")
    return r


def _sintesi_revisione(r: Revisione) -> dict[str, Any]:
    conteggi = {k: sum(e["esito"] == k for e in r.esiti) for k in ESITI}
    return {"id": r.id, "documento": r.file_nome, "linea_guida": r.titolo_linea, "versione": r.versione, "stato": r.stato, "errore": r.errore,
            "fatte": sum(e["stato"] != "da_fare" for e in r.esiti), "regole": len(r.esiti), "conteggi": conteggi, "creata_il": r.creata_il,
            "word": PurePath(r.file_nome).suffix.lower() == ".docx"}  # fmt: skip


@bp.get("/revisioni")
@richiede_voce(VOCE, G.MOSTRA)
async def revisioni():
    """I documenti controllati dall'utente, dal più recente."""
    elenco_ = (await db().scalars(select(Revisione).where(Revisione.ente_id == ente_id(), Revisione.utente_id == utente().id)
                                  .order_by(Revisione.creata_il.desc(), Revisione.id).limit(200))).all()  # fmt: skip
    return {"revisioni": [_sintesi_revisione(r) for r in elenco_], "esiti": ESITI}


@bp.post("/<linea_id>/revisioni")
@richiede_voce(VOCE)
async def controlla_documento(linea_id: str):
    """Controlla un documento (campo `file`) con la linea guida approvata."""
    x = await _linea(linea_id)
    if x.stato != APPROVATA:
        raise ErroreApi(HTTPStatus.CONFLICT, "La linea guida non è approvata: prima una persona deve rileggerla e approvarla")
    in_corso = await db().scalar(select(func.count(Revisione.id)).where(Revisione.utente_id == utente().id, Revisione.stato == IN_CODA))
    if in_corso >= 5:
        raise ErroreApi(HTTPStatus.TOO_MANY_REQUESTS, "Hai già 5 controlli in corso: aspetta che finiscano")
    nome, percorso = await _file(letture.FORMATI)
    r = Revisione(ente_id=ente_id(), utente_id=utente().id, linea_guida_id=x.id, titolo_linea=x.titolo, versione=x.versione, file_nome=nome,
                  file_percorso=percorso, stato=IN_CODA, esiti=[R.da_fare(y) for y in x.regole], toccata_il=letture.ora())  # fmt: skip
    db().add(r)
    await db().flush()
    audit(db(), utente(), "linea_guida", x.id, "REVISIONE", {"versione": x.versione})
    await db().commit()
    await notifica(coda.ASSISTENTE, {"documentale": "revisioni", "id": r.id})
    return _sintesi_revisione(r) | {"esiti": r.esiti}, HTTPStatus.ACCEPTED


@bp.get("/revisioni/<revisione_id>")
@richiede_voce(VOCE, G.MOSTRA)
async def dettaglio_revisione(revisione_id: str):
    r = await _revisione(revisione_id)
    return _sintesi_revisione(r) | {"esiti": r.esiti}


@bp.get("/revisioni/<revisione_id>/esiti/<regola_id>/estratto")
@richiede_voce(VOCE, G.MOSTRA)
async def estratto_esito(revisione_id: str, regola_id: str):
    """Il punto del documento da cui viene l'esito."""
    await _revisione(revisione_id)
    r = await db().scalar(select(Revisione).where(Revisione.id == revisione_id).options(undefer(Revisione.testo)))
    e = next((e for e in r.esiti if e["regola"]["id"] == regola_id), None)
    if e is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Regola non trovata")
    return {"pagina": e["pagina"], **letture.estratto(r.testo or "", e["inizio"], e["fine"])}


@bp.put("/revisioni/<revisione_id>/esiti/<regola_id>")
@richiede_voce(VOCE)
async def modifica_esito(revisione_id: str, regola_id: str):
    """Corregge il testo proposto o scarta la proposta."""
    dati = corpo(EsitoIn)
    r = await _revisione(revisione_id, pronta=True)
    if not any(e["regola"]["id"] == regola_id for e in r.esiti):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Regola non trovata")
    nuovi = []
    for e in r.esiti:
        if e["regola"]["id"] == regola_id:
            e = dict(e)
            if "testo_proposto" in dati.model_fields_set:
                e["testo_proposto"] = (dati.testo_proposto or "").strip() or None
            if dati.scartata is not None:
                e["scartata"] = dati.scartata
        nuovi.append(e)
    r.esiti = nuovi
    await db().commit()
    return _sintesi_revisione(r) | {"esiti": r.esiti}


@bp.post("/revisioni/<revisione_id>/annulla")
@richiede_voce(VOCE)
async def annulla_revisione(revisione_id: str):
    r = await _revisione(revisione_id)
    if r.stato == IN_CODA:
        r.stato = ANNULLATA
        await db().commit()
    return _sintesi_revisione(r) | {"esiti": r.esiti}


@bp.post("/revisioni/<revisione_id>/riprendi")
@richiede_voce(VOCE)
async def riprendi_revisione(revisione_id: str):
    """Riprende un controllo annullato o rifà le regole non riuscite."""
    r = await _revisione(revisione_id, pronta=True)
    if r.stato == COMPLETATA and not any(e["stato"] == "errore" for e in r.esiti):
        raise ErroreApi(HTTPStatus.CONFLICT, "Non c'è niente da riprendere")
    r.esiti = [R.da_fare(e["regola"]) if e["stato"] == "errore" else e for e in r.esiti]
    r.stato, r.tentativi, r.toccata_il, r.errore = IN_CODA, 0, letture.ora(), None if r.stato == ERRORE else r.errore
    await db().commit()
    await notifica(coda.ASSISTENTE, {"documentale": "revisioni", "id": r.id})
    return _sintesi_revisione(r) | {"esiti": r.esiti}, HTTPStatus.ACCEPTED


@bp.delete("/revisioni/<revisione_id>")
@richiede_voce(VOCE)
async def elimina_revisione(revisione_id: str):
    """Elimina il controllo e il file caricato."""
    r = await _revisione(revisione_id)
    percorso = r.file_percorso
    await db().delete(r)
    await db().commit()
    if percorso:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, percorso)
    return nessun_contenuto()


NEL_WORD = {word.REVISIONE: "Revisione nel punto", word.COMMENTO: "Commento sul capoverso", word.ELENCO: "In fondo al documento"}


@bp.get("/revisioni/<revisione_id>/esporta")
@richiede_voce(VOCE)
async def esporta_revisione(revisione_id: str):
    """L'elenco degli esiti in Excel, LibreOffice o CSV."""
    r = await _revisione(revisione_id)
    righe = [[e["regola"]["tema"], ESITI.get(e["esito"] or "", "Non controllata"), e["pagina"], e["frase"], e["motivo"], e["testo_proposto"],
              "Sì" if e["scartata"] else "No", e["regola"]["posizione"], NEL_WORD.get(e["nel_word"] or "")] for e in r.esiti]  # fmt: skip
    titoli = ["Regola", "Esito", "Pagina", "Frase del documento", "Motivo", "Testo proposto", "Proposta scartata", "Che cosa si vuole", "Nella copia Word"]
    return allegato_foglio(titoli, righe, f"revisione_{_nome(PurePath(r.file_nome).stem)}", formato_foglio("xlsx"), "Revisione")


@bp.get("/revisioni/<revisione_id>/word")
@richiede_voce(VOCE)
async def scarica_word(revisione_id: str):
    """Una copia del .docx con le proposte come revisioni da accettare o rifiutare. L'originale non cambia."""
    r = await _revisione(revisione_id, pronta=True)
    if PurePath(r.file_nome).suffix.lower() != ".docx":
        raise _422("Le revisioni di Word si fanno solo sui file .docx: per gli altri formati c'è l'elenco")
    try:
        originale = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, r.file_percorso)
        contenuto, _ = await asyncio.to_thread(word.con_proposte, originale, lavoro.proposte(r.esiti))
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.GONE, "Il file caricato non è più disponibile") from e
    except word.WordNonValido as e:
        raise _422(str(e)) from e
    audit(db(), utente(), "linea_guida", r.linea_guida_id or r.id, "REVISIONE_WORD")
    await db().commit()
    return allegato(contenuto, formati.mime("docx"), f"{_nome(PurePath(r.file_nome).stem)}_proposte_AURA.docx")
