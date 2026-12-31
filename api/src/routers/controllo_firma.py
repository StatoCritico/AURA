"""Controllo dell'atto prima della firma (31/12/2026, progettazione/aura_controllo_firma.md): da un atto di «I miei atti» o da un file caricato.

I controlli li fa il worker (common/controllo_firma/lavoro.py). Chi vede l'atto vede i suoi controlli; quelli su un file solo chi li ha chiesti.
Le correzioni accettate si applicano dopo una conferma, con la versione precedente del documento conservata. AURA non firma e non approva."""

from __future__ import annotations

import asyncio
from datetime import datetime
from http import HTTPStatus
from pathlib import PurePath
from typing import Any, Literal

from flask import Blueprint, request
from pa_common import ingresso
from pa_common.errori import FileNonValido
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import undefer

import ambito_bozze as ab
from auth.gruppi import richiede_voce
from common import archivio, coda, formati, letture
from common import atti_aura as aa
from common import gruppi as G
from common import versioni as V
from common.controllo_firma import correzioni
from common.controllo_firma import esito as E
from common.controllo_firma.modelli import COMPLETATO, IN_CODA, ControlloFirma
from common.linee_guida import word
from common.models import Bozza, TipologiaAtto
from composizione import aggiorna_bozza, carta_intestata, data_riferimento, documento_odt, struttura_atto, valuta
from deps import audit, db, db_dati_ente, ente_id, impostazioni, notifica, utente
from routers.verifiche import schede_applicabili
from routers.versioni import cartella as cartella_versioni
from web import ErroreApi, allegato, allegato_foglio, corpo, formato_foglio, modulo, nessun_contenuto

bp = Blueprint("controllo_firma", __name__, url_prefix="/api/v1/controllo-firma")

VOCE = "atti.miei_atti"


def _422(testo: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, testo)


async def _bozza(bozza_id: str) -> Bozza:
    b = await db().get(Bozza, bozza_id)
    if b is None or b.ente_id != ente_id() or not await ab.accessibile(db(), b):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Atto non trovato")
    return b


async def _controllo(ident: str, *, pronto: bool = False) -> ControlloFirma:
    r = await db().get(ControlloFirma, ident)
    if r is None or r.ente_id != ente_id() or (r.bozza_id is None and r.utente_id != utente().id):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Controllo non trovato")
    if r.bozza_id:
        await _bozza(r.bozza_id)
    if pronto and r.stato != COMPLETATO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il controllo non è ancora finito")
    return r


def _sintesi(r: ControlloFirma) -> dict[str, Any]:
    esito = E.esito(r.controlli, r.rilievi, r.superato) if r.stato == COMPLETATO else None
    return {
        "id": r.id, "titolo": r.titolo, "bozza_id": r.bozza_id, "documento": r.file_nome, "stato": r.stato, "passo": r.passo, "passi": 4, "errore": r.errore,
        "esito": esito, "esito_testo": E.ESITI.get(esito or ""), "nota": E.NOTA, "atto_cambiato": r.superato,
        "aperti": sum(x["decisione"] == E.APERTO for x in r.rilievi), "ignorati": sum(x["decisione"] == E.IGNORATO for x in r.rilievi),
        "da_applicare": sum(x["decisione"] == E.ACCETTATO and x["a"] is not None and not x["applicato"] for x in r.rilievi),
        "non_fatti": [c["titolo"] for c in r.controlli if c["stato"] == E.NON_FATTO],
        "word": bool(r.file_nome) and PurePath(r.file_nome or "").suffix.lower() == ".docx", "creato_il": r.creato_il, "completato_il": r.completato_il,
    }  # fmt: skip


def _vista(r: ControlloFirma) -> dict[str, Any]:
    return _sintesi(r) | {"controlli": r.controlli, "rilievi": r.rilievi, "gravita": E.GRAVITA}


# --- avvio -----------------------------------------------------------------------------------------------


class AttoIn(BaseModel):
    bozza_id: str
    allegati: list[str] = Field(default=[], max_length=50)  # allegati che accompagnano l'atto, se non sono nella cartella del contratto


class FileIn(BaseModel):
    contratto_id: str | None = None
    tipologia_atto: str | None = None
    allegati: str = ""  # uno per riga


@bp.post("")
@richiede_voce(VOCE)
async def avvia():
    """Avvia il controllo di un atto di «I miei atti», con il testo com'è adesso."""
    dati = corpo(AttoIn)
    b = await _bozza(dati.bozza_id)
    valutazione = await valuta(db(), b, ab.profilo(b))
    if valutazione.m.d.foglio is not None:
        raise _422("Questo modello produce un foglio di calcolo: il controllo prima della firma vale per i testi")
    aggiorna_bozza(b, valutazione)
    stato = valutazione.riepilogo()
    mancanze = [f"{f['titolo']}: {c['etichetta']}" for f in stato["fasi"] for c in f["campi"] if c["mancante"] or c["errore"]]
    mancanze += [f"Domanda iniziale: {q['testo']}" for q in stato["domande"] if q["mancante"]] + stato["blocchi"]
    schede = await schede_applicabili(db(), ente_id(), b.tipologia_atto, b.modello.codice, valutazione.moduli_attivi())
    r = ControlloFirma(
        ente_id=ente_id(), utente_id=utente().id, bozza_id=b.id, contratto_id=b.contratto_id, titolo=(b.oggetto or b.modello.titolo)[:300],
        data_riferimento=data_riferimento(b, datetime.now(impostazioni().tz).date()), testo=valutazione.testo(), stato=IN_CODA, toccato_il=letture.ora(),
        richiesta={"checklist": schede, "allegati": _allegati(dati.allegati), "mancanze": mancanze})  # fmt: skip
    return await _accoda(r)


@bp.post("/file")
@richiede_voce(VOCE)
async def avvia_file():
    """Avvia il controllo di un file caricato (campo `file`), con il contratto e il tipo di atto se si conoscono."""
    dati = modulo(FileIn)
    if dati.contratto_id:
        ambito = await ab.ambito(db())
        dbd = db_dati_ente()
        c = await aa.contratto(db(), ente_id(), dati.contratto_id, dbn=dbd) if dbd is not None else None
        permesso = ambito.modalita == aa.AMBITO_TUTTI or (ambito.rup_email and dati.contratto_id in await aa.contratti_del_rup(dbd, ambito.rup_email))
        if c is None or not permesso:
            raise _422("Contratto non trovato fra quelli che vedi")
    if dati.tipologia_atto and await db().get(TipologiaAtto, dati.tipologia_atto) is None:
        raise _422("Tipo di atto sconosciuto")
    f = request.files.get("file")
    if f is None:
        raise _422("File mancante nel campo 'file'")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande")
    try:
        letto = await asyncio.to_thread(ingresso.verifica, contenuto, f.filename or "atto", {".pdf", ".docx", ".doc", ".odt", ".rtf"})
    except FileNonValido as e:
        raise _422(str(e)) from e
    salvato = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, letto.contenuto, letto.nome)
    schede = await schede_applicabili(db(), ente_id(), dati.tipologia_atto)
    r = ControlloFirma(
        ente_id=ente_id(), utente_id=utente().id, contratto_id=dati.contratto_id or None, titolo=letto.nome[:300], file_nome=letto.nome[:255],
        file_percorso=salvato.percorso, data_riferimento=datetime.now(impostazioni().tz).date(), stato=IN_CODA, toccato_il=letture.ora(),
        richiesta={"checklist": schede, "allegati": _allegati(dati.allegati.splitlines()), "mancanze": []})  # fmt: skip
    return await _accoda(r)


def _allegati(nomi: list[str]) -> list[str]:
    return [n.strip()[:200] for n in nomi if n.strip()][:50]


async def _accoda(r: ControlloFirma):
    db().add(r)
    await db().flush()
    audit(db(), utente(), "bozza" if r.bozza_id else "controllo_firma", r.bozza_id or r.id, "CONTROLLO_FIRMA")
    await db().commit()
    await notifica(coda.ASSISTENTE, {"documentale": "controllo_firma", "id": r.id})
    return _vista(r), HTTPStatus.ACCEPTED


# --- lettura ------------------------------------------------------------------------------------------------


@bp.get("")
@richiede_voce(VOCE, G.MOSTRA)
async def elenco():
    """I controlli di un atto (`bozza_id`), o quelli dei propri file caricati."""
    q = select(ControlloFirma).where(ControlloFirma.ente_id == ente_id())
    if bozza_id := request.args.get("bozza_id"):
        q = q.where(ControlloFirma.bozza_id == (await _bozza(bozza_id)).id)
    else:
        q = q.where(ControlloFirma.bozza_id.is_(None), ControlloFirma.utente_id == utente().id)
    return {"controlli": [_sintesi(r) for r in (await db().scalars(q.order_by(ControlloFirma.creato_il.desc(), ControlloFirma.id).limit(50))).all()]}


@bp.get("/<controllo_id>")
@richiede_voce(VOCE, G.MOSTRA)
async def dettaglio(controllo_id: str):
    return _vista(await _controllo(controllo_id))


@bp.get("/<controllo_id>/rilievi/<rilievo_id>/estratto")
@richiede_voce(VOCE, G.MOSTRA)
async def estratto(controllo_id: str, rilievo_id: str):
    """Il punto del testo di un rilievo."""
    await _controllo(controllo_id)
    r = await db().scalar(select(ControlloFirma).where(ControlloFirma.id == controllo_id).options(undefer(ControlloFirma.testo)))
    x = _rilievo(r, rilievo_id)
    return {"pagina": x["pagina"], **letture.estratto(r.testo or "", x["inizio"], x["fine"], 300)}


@bp.delete("/<controllo_id>")
@richiede_voce(VOCE)
async def elimina(controllo_id: str):
    """Elimina il controllo di un file, con il file caricato. Quelli di un atto restano con l'atto."""
    r = await _controllo(controllo_id)
    if r.bozza_id:
        raise ErroreApi(HTTPStatus.CONFLICT, "I controlli di un atto restano nella sua storia")
    percorso = r.file_percorso
    await db().delete(r)
    await db().commit()
    if percorso:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, percorso)
    return nessun_contenuto()


def _rilievo(r: ControlloFirma, rilievo_id: str) -> dict[str, Any]:
    x = next((x for x in r.rilievi if x["id"] == rilievo_id), None)
    if x is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Rilievo non trovato")
    return x


# --- decisioni ------------------------------------------------------------------------------------------------


class DecisioneIn(BaseModel):
    decisione: Literal["aperto", "accettato", "ignorato"]
    motivo: str | None = Field(default=None, max_length=500)
    a: str | None = Field(default=None, max_length=500)  # correzione cambiata dalla persona


@bp.put("/<controllo_id>/rilievi/<rilievo_id>")
@richiede_voce(VOCE)
async def decidi(controllo_id: str, rilievo_id: str):
    """Accetta o ignora un rilievo. Per ignorarlo serve il motivo."""
    dati = corpo(DecisioneIn)
    r = await _controllo(controllo_id, pronto=True)
    x = dict(_rilievo(r, rilievo_id))
    if x["applicato"]:
        raise ErroreApi(HTTPStatus.CONFLICT, "La correzione è già nell'atto")
    motivo = (dati.motivo or "").strip()
    if dati.decisione == E.IGNORATO and len(motivo) < 5:
        raise _422("Scrivi perché il rilievo si può ignorare")
    x["decisione"], x["motivo"] = dati.decisione, motivo or None
    if dati.a is not None and x["da"]:
        x["a"] = dati.a.strip() or None
    r.rilievi = [x if y["id"] == rilievo_id else y for y in r.rilievi]
    audit(db(), utente(), "bozza" if r.bozza_id else "controllo_firma", r.bozza_id or r.id, "RILIEVO", {"controllo": x["controllo"], "decisione": dati.decisione})
    await db().commit()
    return _vista(r)


class ApplicaIn(BaseModel):
    conferma: bool = False


@bp.post("/<controllo_id>/applica")
@richiede_voce(VOCE)
async def applica(controllo_id: str):
    """Le correzioni accettate nel testo dell'atto. Senza `conferma` mostra solo che cosa cambierebbe; con la conferma prima conserva la versione
    com'è adesso, poi cambia l'atto e segna il controllo come da rifare."""
    dati = corpo(ApplicaIn)
    r = await _controllo(controllo_id, pronto=True)
    if not r.bozza_id:
        raise _422("Su un file caricato le correzioni si scaricano nella copia Word: l'originale non cambia")
    b = await _bozza(r.bozza_id)
    accettati = [x for x in r.rilievi if x["decisione"] == E.ACCETTATO and x["a"] is not None and not x["applicato"]]
    if not accettati:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessuna correzione accettata da applicare")
    testo_del_controllo = await db().scalar(select(ControlloFirma.testo).where(ControlloFirma.id == r.id))
    prima = await valuta(db(), b, ab.profilo(b))
    if prima.testo() != testo_del_controllo:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'atto è cambiato dopo il controllo: ripeti il controllo prima di applicare le correzioni")
    cambi, a_mano, valori, testi = [], [], dict(b.valori_json or {}), dict((b.personalizzazioni_json or {}).get("testi") or {})
    fatti = set()
    for x in accettati:
        trovati = correzioni.trova(prima, x["da"], x["a"])
        for c in trovati:
            attuale = (valori if c.tipo == "campo" else testi).get(c.chiave, c.prima)
            nuovo = c.dopo if c.tipo == "campo" else str(attuale).replace(x["da"], x["a"])
            (valori if c.tipo == "campo" else testi)[c.chiave] = nuovo
            cambi.append({"rilievo": x["titolo"], "dove": c.etichetta, "prima": x["da"], "dopo": x["a"]})
        if trovati:
            fatti.add(x["id"])
        else:
            a_mano.append({"rilievo": x["titolo"], "prima": x["da"], "dopo": x["a"]})
    if not dati.conferma or not fatti:
        return {"applicato": False, "cambi": cambi, "a_mano": a_mano}
    odt = await _odt(b, prima)
    versione = await V.registra_versione(db(), ente_id=ente_id(), oggetto="bozza", oggetto_id=b.id, contenuto=odt, nome_file="atto.odt", formato="odt",
                                         autore_id=utente().id, nota="prima delle correzioni del controllo", cartella=cartella_versioni())  # fmt: skip
    if not versione.percorso_copia:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "La versione com'è adesso non si è potuta conservare: l'atto non è stato cambiato")
    b.valori_json = valori
    b.personalizzazioni_json = {**(b.personalizzazioni_json or {}), "testi": testi}
    dopo = await valuta(db(), b, ab.profilo(b))
    aggiorna_bozza(b, dopo)
    await V.registra_versione(db(), ente_id=ente_id(), oggetto="bozza", oggetto_id=b.id, contenuto=await _odt(b, dopo), nome_file="atto.odt", formato="odt",
                              autore_id=utente().id, nota="correzioni del controllo prima della firma", cartella=cartella_versioni())  # fmt: skip
    r.rilievi = [{**x, "applicato": True} if x["id"] in fatti else x for x in r.rilievi]
    r.superato = True
    audit(db(), utente(), "bozza", b.id, "CORREZIONI_APPLICATE", {"controllo": r.id, "correzioni": len(fatti)})
    await db().commit()
    return {"applicato": True, "cambi": cambi, "a_mano": a_mano, "versione": versione.numero}


async def _odt(b: Bozza, valutazione) -> bytes:
    return documento_odt(await carta_intestata(db(), b.ente_id), valutazione, struttura=await struttura_atto(db(), b))


# --- scarico -----------------------------------------------------------------------------------------------------


@bp.get("/<controllo_id>/esporta")
@richiede_voce(VOCE)
async def esporta(controllo_id: str):
    """I rilievi in Excel, LibreOffice o CSV, con i controlli non fatti in fondo."""
    r = await _controllo(controllo_id, pronto=True)
    decisioni = {E.APERTO: "Da decidere", E.ACCETTATO: "Accettato", E.IGNORATO: "Ignorato"}
    righe = [[E.GRAVITA[x["gravita"]], E.CONTROLLI[x["controllo"]], x["titolo"], x["dettaglio"], x["pagina"], x["frase"], x["atteso"],
              decisioni[x["decisione"]], x["motivo"]] for x in r.rilievi]  # fmt: skip
    righe += [["Controllo non fatto", c["titolo"], "", c["nota"], None, None, None, "", ""] for c in r.controlli if c["stato"] == E.NON_FATTO]
    titoli = ["Gravità", "Controllo", "Rilievo", "Dettaglio", "Pagina", "Punto del testo", "Valore atteso", "Decisione", "Motivo"]
    return allegato_foglio(titoli, righe, "controllo_prima_della_firma", formato_foglio("xlsx"), "Rilievi")


@bp.get("/<controllo_id>/word")
@richiede_voce(VOCE)
async def scarica_word(controllo_id: str):
    """Per un .docx caricato: una copia con le correzioni accettate come revisioni di Word. L'originale non cambia."""
    r = await _controllo(controllo_id, pronto=True)
    if PurePath(r.file_nome or "").suffix.lower() != ".docx":
        raise _422("Le revisioni di Word si fanno solo sui file .docx caricati")
    testo = await db().scalar(select(ControlloFirma.testo).where(ControlloFirma.id == r.id)) or ""
    proposte = []
    for x in r.rilievi:
        if x["decisione"] == E.ACCETTATO and x["inizio"] is not None:
            a, b = _riga(testo, x["inizio"], x["fine"])  # tutto il capoverso: la stessa cifra può comparire altrove
            nuovo = testo[a : x["inizio"]] + x["a"] + testo[x["fine"] : b] if x["a"] else ""
            proposte.append(word.Proposta(x["id"], testo[a:b], nuovo, f"{x['titolo']}: {x['dettaglio']}"))
    try:
        originale = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, r.file_percorso)
        contenuto, _ = await asyncio.to_thread(word.con_proposte, originale, proposte)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.GONE, "Il file caricato non è più disponibile") from e
    except word.WordNonValido as e:
        raise _422(str(e)) from e
    audit(db(), utente(), "controllo_firma", r.id, "WORD")
    await db().commit()
    return allegato(contenuto, formati.mime("docx"), "atto_correzioni_AURA.docx")


def _riga(testo: str, inizio: int, fine: int) -> tuple[int, int]:
    a = testo.rfind("\n", 0, inizio) + 1
    b = testo.find("\n", fine)
    return a, b if b >= 0 else len(testo)
