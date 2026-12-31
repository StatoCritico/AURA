"""AURA – Garanzie e polizze (31/12/2026, progettazione/aura_garanzie.md): importo dovuto e svincolo, avvisi, bozze delle lettere, esame delle polizze (M7).

Il registro si legge e si scrive con la griglia di Patrimonio (/api/v1/patrimonio/garanzie). Qui i calcoli (common/garanzie), senza IA; l'esame lo fa il worker e
usa solo il modello interno. AURA prepara: non approva, non svincola e non invia niente.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pa_common import ingresso
from pa_common.errori import FileNonValido
from pydantic import BaseModel, Field
from sqlalchemy import select

from auth.gruppi import permesso, richiede_voce
from common import archivio, coda
from common import gruppi as G
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.documenti import DocumentiError
from common.garanzie import avvisi as A
from common.garanzie import calcolo as C
from common.garanzie import dati as D
from common.garanzie import modelli as M
from common.garanzie import testi as T
from common.garanzie.esame import valori_proposti
from common.garanzie.registro import RegolaViolata, prepara
from common.models import StatoVerifica
from common.patrimonio.tabelle import ValoreNonValido, converti, serializza
from common.procedimento import regole as R
from deps import audit, db, db_dati, ente_id, impostazioni, notifica, richiede_ente_dati, risorse, utente
from routers.rapporti import rapporto
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto

bp = Blueprint("garanzie", __name__, url_prefix="/api/v1/garanzie")
VOCE = "contratti.garanzie"
MAX_IN_ATTESA = 10  # esami in coda o in corso per utente
STATI = {StatoVerifica.IN_CODA: "in_coda", StatoVerifica.IN_CORSO: "in_corso", StatoVerifica.COMPLETATA: "completato", StatoVerifica.ERRORE: "errore"}


def _errore(testo: str, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, testo)


async def _leggi(contratti: list[int] | None = None) -> D.Dati:
    richiede_ente_dati()
    return await D.leggi(db(), db_dati(), ente_id(), contratti)


async def _posizione(contratto_id: int) -> tuple[D.Dati, C.Posizione]:
    d = await _leggi([contratto_id])
    if contratto_id not in d.posizioni:
        raise _errore("Contratto non trovato", HTTPStatus.NOT_FOUND)
    return d, d.posizioni[contratto_id]


async def _garanzia(id_: int) -> tuple[D.Dati, C.Posizione, M.Garanzia]:
    richiede_ente_dati()
    g = await scrittura.leggi(db_dati(), M.Garanzia, id_, anche_chiusi=False)
    if g is None:
        raise _errore("Garanzia non trovata", HTTPStatus.NOT_FOUND)
    d, p = await _posizione(g.contratto_id)
    return d, p, g


# --------------------------------------------------------------------------- calcoli e avvisi


def _riga(d: D.Dati, p: C.Posizione, g: M.Garanzia) -> dict[str, Any]:
    x, s = C.dovuto(p, g.tipo, g, d.tassi, oggi=d.oggi), C.svincolo(p, g)
    prestato = None if g.importo_prestato is None else Decimal(str(g.importo_prestato))
    v = x.vista()
    v["note"] = " ".join([*x.note, *p.avvertenze])
    return {"id": g.id, "contratto_id": p.id, "tabella": "garanzie", "contratto": p.nome, "tipo": g.tipo, "stato_garanzia": g.stato, "garante": g.garante, "numero": g.numero, "scadenza": g.scadenza,
            **v, "prestato": prestato, "differenza": None if x.importo is None or prestato is None else prestato - x.importo, "svincolabile": s.svincolabile if s else None,
            "svincolato": g.svincolato, "da_svincolare": s.da_registrare if s else None, "formula_svincolo": s.formula if s else "", "norma_svincolo": s.norma if s else ""}  # fmt: skip


@bp.get("/calcoli")
@richiede_voce("contratti.garanzie", "mostra")
async def calcoli():
    """Per ogni garanzia attiva: importo dovuto con formula e norma, differenza, quanto si può svincolare. `contratto_id`: solo quel contratto."""
    uno = request.args.get("contratto_id", type=int)
    d = await _leggi([uno] if uno else None)
    righe = [_riga(d, d.posizioni[g.contratto_id], g) for g in d.garanzie if g.stato == M.ATTIVA and g.contratto_id in d.posizioni]
    righe.sort(key=lambda r: (r["contratto"], r["tipo"], r["id"]))
    fuori = sum(1 for p in d.posizioni.values() if p.codice_appalti != R.C36)
    return await rapporto("garanzie_calcoli", VOCE, [
        ("contratto", "Contratto", "testo"), ("tipo", "Tipo", "testo"), ("garante", "Garante", "testo"), ("scadenza", "Scadenza", "data"), ("dovuto", "Dovuto", "euro"), ("prestato", "Prestato", "euro"),
        ("differenza", "Differenza", "euro"), ("formula", "Come si calcola", "testo"), ("norma", "Norma", "testo"), ("note", "Note", "testo"), ("svincolabile", "Svincolabile", "euro"),
        ("svincolato", "Svincolato", "euro"), ("da_svincolare", "Da svincolare", "euro"), ("formula_svincolo", "Calcolo dello svincolo", "testo")], righe,
        f"{len(righe)} garanzie attive." + (f" Contratti con regole non calcolate (D.Lgs. 50/2016 o codice non indicato): {fuori}." if fuori else ""))  # fmt: skip


@bp.get("/dovuto")
@richiede_voce("contratti.garanzie", "mostra")
async def dovuto():
    """Quanto si deve per una garanzia di `tipo` sul `contratto_id`, con formula e norma, anche se non è ancora nel registro."""
    tipo = request.args.get("tipo") or M.DEFINITIVA
    if tipo not in M.TIPI:
        raise _errore("Tipo di garanzia non previsto: " + ", ".join(M.TIPI))
    d, p = await _posizione(request.args.get("contratto_id", type=int) or 0)
    x = C.dovuto(p, tipo, None, d.tassi, oggi=d.oggi).vista()
    return {"contratto": p.nome, "tipo": tipo, "importo_contratto": serializza(p.aggiornato), "natura": p.natura, "sotto_soglia": p.sotto_soglia, "avvertenze": p.avvertenze,
            **{k: serializza(v) for k, v in x.items()}}  # fmt: skip


_CODICI_AVVISO = {"insufficiente", "integrazione", "massimale"}


@bp.get("/controlli")
@richiede_voce("contratti.garanzie", "mostra")
async def controlli():
    """Avvisi: importi insufficienti, scadenze prima della fine, contratti aumentati senza integrazione, garanzie che mancano o da valutare.
    `gravita` = alta, media o bassa; `contratto_id`: solo quel contratto."""
    uno, gravita = request.args.get("contratto_id", type=int), request.args.get("gravita") or ""
    d = await _leggi([uno] if uno else None)
    righe = []
    for p in d.posizioni.values():
        for a in A.avvisi(p, d.di(p.id), d.tassi, d.oggi):
            righe.append({"id": a.garanzia_id, "tabella": "garanzie", "contratto_id": p.id, "contratto": p.nome, "gravita": a.gravita, "avviso": a.avviso, "tipo": a.tipo, "dettaglio": a.dettaglio,
                          "mancano": a.mancano, "norma": a.norma, "codice": a.codice, "integrabile": a.codice in _CODICI_AVVISO})  # fmt: skip
    conto = {k: sum(1 for r in righe if r["gravita"] == k) for k in (A.ALTA, A.MEDIA, A.BASSA)}
    ordine = [A.ALTA, A.MEDIA, A.BASSA]
    righe = sorted((r for r in righe if not gravita or r["gravita"] == gravita), key=lambda r: (ordine.index(r["gravita"]), r["contratto"]))
    fuori = sum(1 for p in d.posizioni.values() if p.codice_appalti != R.C36)
    return await rapporto("garanzie_controlli", VOCE, [
        ("gravita", "Gravità", "testo"), ("avviso", "Avviso", "testo"), ("contratto", "Contratto", "testo"), ("tipo", "Tipo", "testo"), ("dettaglio", "Che cosa risulta", "testo"),
        ("mancano", "Mancano", "euro"), ("norma", "Norma", "testo")], righe,
        f"{conto[A.ALTA]} con gravità alta, {conto[A.MEDIA]} media, {conto[A.BASSA]} bassa, su {len(d.posizioni)} contratti."
        + (f" Per {fuori} contratti (D.Lgs. 50/2016 o codice non indicato) AURA non calcola il dovuto." if fuori else "")
        + " AURA avvisa e non cambia niente.")  # fmt: skip


# --------------------------------------------------------------------------- lettere


@bp.get("/<int:garanzia_id>/svincolo")
@richiede_voce("contratti.garanzie", "mostra")
async def bozza_svincolo(garanzia_id: int):
    """Calcolo dello svincolo dall'ultimo SAL (o dal recupero dell'anticipazione) e bozza della comunicazione al garante."""
    _, p, g = await _garanzia(garanzia_id)
    s = C.svincolo(p, g)
    if s is None:
        if p.codice_appalti != R.C36:
            raise _errore("Svincolo non calcolato: il contratto non segue il D.Lgs. 36/2023, o il codice non è indicato", HTTPStatus.CONFLICT)
        raise _errore("Niente da calcolare: serve una garanzia definitiva o di anticipazione attiva, con l'importo prestato e almeno un SAL (o un certificato di pagamento) in Contabilità", HTTPStatus.CONFLICT)
    return {"titolo": f"Svincolo {p.codice}", "testo": T.svincolo(p, g, s), "da_svincolare": serializza(s.da_registrare), "svincolabile": serializza(s.svincolabile), "resta": serializza(s.resta),
            "formula": s.formula, "norma": s.norma}  # fmt: skip


@bp.get("/integrazione")
@richiede_voce("contratti.garanzie", "mostra")
async def bozza_integrazione():
    """Bozza della richiesta all'impresa per il `tipo` di garanzia del `contratto_id`: integrazione se l'importo non basta, garanzia nuova se manca."""
    tipo = request.args.get("tipo") or M.DEFINITIVA
    d, p = await _posizione(request.args.get("contratto_id", type=int) or 0)
    righe = [g for g in d.di(p.id) if g.tipo == tipo and g.stato == M.ATTIVA]
    x = C.dovuto(p, tipo, next((g for g in righe if g.importo_dovuto is not None), righe[0] if righe else None), d.tassi, oggi=d.oggi)
    if x.importo is None:
        raise _errore(" ".join(x.note) or "Importo dovuto non calcolabile", HTTPStatus.CONFLICT)
    prestato = sum((Decimal(str(g.importo_prestato or 0)) for g in righe), Decimal(0))
    if righe and x.importo - prestato <= A.TOLLERANZA:
        raise _errore(f"L'importo basta: dovuti {C.euro(x.importo)}, prestati {C.euro(prestato)}", HTTPStatus.CONFLICT)
    return {"titolo": f"Richiesta garanzia {p.codice}", "testo": T.integrazione(p, tipo, prestato, x, righe), "dovuto": serializza(x.importo), "prestato": serializza(prestato),
            "mancano": serializza(x.importo - prestato), "formula": x.formula, "norma": x.norma, "da_valutare": x.stato == C.DA_VALUTARE}  # fmt: skip


class DocumentoIn(BaseModel):
    titolo: str = Field(min_length=1, max_length=120)
    testo: str = Field(min_length=1, max_length=50_000)
    formato: Literal["docx", "odt"] = "docx"


@bp.post("/documento")
@richiede_voce("contratti.garanzie", "usa")
async def documento():
    """Il testo della bozza, com'è stato corretto, in un documento modificabile (docx o odt). AURA non lo invia."""
    x = corpo(DocumentoIn)
    try:
        contenuto = await risorse().documenti.converti(T.html(x.testo).encode(), "lettera.html", x.formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Documento non preparato: {e}") from e
    nome = "".join(c if c.isalnum() else "_" for c in x.titolo).strip("_") or "lettera"
    return allegato(contenuto, T.FORMATI[x.formato], f"{nome}.{x.formato}")


# --------------------------------------------------------------------------- esame delle polizze (M7)


async def _esame(esame_id: str) -> M.EsameGaranzia:
    richiede_ente_dati()
    e = await db().get(M.EsameGaranzia, esame_id)
    if e is None or e.ente_id != ente_id() or e.eliminato_il is not None:
        raise _errore("Esame non trovato", HTTPStatus.NOT_FOUND)
    return e


async def _nomi(ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    righe = await db_dati().execute(select(Contratto.id, Contratto.codice, Contratto.titolo).where(Contratto.id.in_(ids)))
    return {i: f"{c or 'senza codice'} – {t or ''}"[:120].strip(" –") for i, c, t in righe}


def _vista(e: M.EsameGaranzia, nomi: dict[int, str], *, intera: bool = False) -> dict[str, Any]:
    x = {"id": e.id, "nome": e.nome, "contratto_id": e.contratto_id, "contratto": nomi.get(e.contratto_id, ""), "garanzia_id": e.garanzia_id, "tipo": e.tipo or (e.esito or {}).get("tipo"),
         "stato": STATI.get(e.stato, "in_coda"), "errore": e.errore if e.stato == StatoVerifica.ERRORE else None, "creato_da": e.creato_da, "creato_il": serializza(e.created_at),
         "completato_il": serializza(e.completato_il), **{k: (e.esito or {}).get("conto", {}).get(k) for k in ("verde", "giallo", "rosso", "da_controllare")}}  # fmt: skip
    if intera:
        x["esito"] = e.esito
        x["proposta"] = valori_proposti(e.esito, e.contratto_id, e.tipo, e.nome) if e.esito else None
    return x


@bp.get("/esami")
@richiede_voce("contratti.garanzie", "mostra")
async def elenco_esami():
    """Gli esami fatti, dal più recente: al massimo 300. `garanzia_id` o `contratto_id` per vederne solo una parte."""
    richiede_ente_dati()
    E = M.EsameGaranzia
    q = select(E).where(E.ente_id == ente_id(), E.eliminato_il.is_(None))
    if g := request.args.get("garanzia_id", type=int):
        q = q.where(E.garanzia_id == g)
    if c := request.args.get("contratto_id", type=int):
        q = q.where(E.contratto_id == c)
    righe = (await db().scalars(q.order_by(E.created_at.desc(), E.id).limit(300))).all()
    nomi = await _nomi({e.contratto_id for e in righe})
    return {"esami": [_vista(e, nomi) for e in righe], "tipi": list(M.TIPI), "max_mb": impostazioni().upload_max_mb}


@bp.post("/esami")
@richiede_voce("contratti.garanzie", "usa")
async def nuovo_esame():
    """Carica una polizza (PDF, anche firmato .p7m o scansione) e ne chiede l'esame: `contratto_id`; `tipo` facoltativo; `garanzia_id` se è già nel registro."""
    file, contratto_id, garanzia_id, tipo = file_caricato(), request.form.get("contratto_id", type=int), request.form.get("garanzia_id", type=int), request.form.get("tipo") or None
    if garanzia_id:
        _, p, g = await _garanzia(garanzia_id)
        contratto_id, tipo = p.id, tipo or g.tipo
    else:
        await _posizione(contratto_id or 0)
    if tipo is not None and tipo not in M.TIPI:
        raise _errore("Tipo di garanzia non previsto: " + ", ".join(M.TIPI))
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = await asyncio.to_thread(file.read, limite + 1)
    if len(contenuto) > limite:
        raise _errore("File troppo grande", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    nome = file.filename or "polizza.pdf"
    try:
        await asyncio.to_thread(ingresso.verifica, contenuto, nome, {".pdf"})
    except FileNonValido as x:
        raise _errore(f"Serve un PDF, anche firmato (.p7m): {x}") from x
    E = M.EsameGaranzia
    aperti = len((await db().scalars(select(E.id).where(E.ente_id == ente_id(), E.utente_id == utente().id, E.stato.in_([StatoVerifica.IN_CODA, StatoVerifica.IN_CORSO]), E.eliminato_il.is_(None)))).all())
    if aperti >= MAX_IN_ATTESA:
        raise _errore(f"Hai già {aperti} esami in attesa: aspetta che finiscano", HTTPStatus.TOO_MANY_REQUESTS)
    salvato = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    e = E(ente_id=ente_id(), utente_id=utente().id, contratto_id=contratto_id, garanzia_id=garanzia_id, tipo=tipo, nome=nome[:255], percorso=salvato.percorso, sha256=salvato.sha256,
          stato=StatoVerifica.IN_CODA, tentativi=0, creato_da=utente().username)  # fmt: skip
    db().add(e)
    await db().flush()
    audit(db(), utente(), "garanzia_esame", e.id, "CARICATO", {"contratto_id": contratto_id, "file": nome})
    await db().commit()
    await db().refresh(e)
    await notifica(coda.STRUMENTI, {"esame_garanzia_id": e.id})
    return _vista(e, await _nomi({e.contratto_id})), HTTPStatus.ACCEPTED


@bp.get("/esami/<esame_id>")
@richiede_voce("contratti.garanzie", "mostra")
async def leggi_esame(esame_id: str):
    """L'esito punto per punto, con frasi e pagine, i dati letti e la riga proposta per il registro."""
    e = await _esame(esame_id)
    return _vista(e, await _nomi({e.contratto_id}), intera=True)


@bp.post("/esami/<esame_id>/ripeti")
@richiede_voce("contratti.garanzie", "usa")
async def ripeti_esame(esame_id: str):
    """Rifà l'esame dello stesso file, per esempio dopo aver corretto i dati del contratto. L'esito di prima si sostituisce."""
    e = await _esame(esame_id)
    if e.stato in (StatoVerifica.IN_CODA, StatoVerifica.IN_CORSO):
        raise _errore("L'esame è già in corso", HTTPStatus.CONFLICT)
    e.stato, e.tentativi, e.errore = StatoVerifica.IN_CODA, 0, None
    await db().commit()
    await notifica(coda.STRUMENTI, {"esame_garanzia_id": e.id})
    return _vista(e, await _nomi({e.contratto_id})), HTTPStatus.ACCEPTED


@bp.get("/esami/<esame_id>/file")
@richiede_voce("contratti.garanzie", "mostra")
async def file_esame(esame_id: str):
    """La polizza: il PDF nel browser; con `originale=1` il file com'è stato caricato (serve «Usa»)."""
    e = await _esame(esame_id)
    originale = request.args.get("originale") == "1"
    if originale and not G.basta(await permesso(VOCE), G.USA):
        raise _errore("Per scaricare serve «Usa» su Garanzie e polizze", HTTPStatus.FORBIDDEN)
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, e.percorso)
        if originale:
            return allegato(contenuto, "application/octet-stream", re.sub(r'[^\w.\- ]', "_", e.nome, flags=re.ASCII))
        pdf = await asyncio.to_thread(ingresso.verifica, contenuto, e.nome, {".pdf"})
    except (archivio.FileNonInArchivio, FileNonValido) as x:
        raise _errore("Il file non è più nell'archivio", HTTPStatus.NOT_FOUND) from x
    return allegato(pdf.contenuto, "application/pdf", re.sub(r'[^\w.\- ]', "_", pdf.nome, flags=re.ASCII), in_linea=True)


@bp.get("/esami/<esame_id>/richiesta")
@richiede_voce("contratti.garanzie", "mostra")
async def bozza_modifiche(esame_id: str):
    """Bozza della richiesta di modifiche all'impresa, con i punti rossi e gialli dell'esame."""
    e = await _esame(esame_id)
    if not e.esito:
        raise _errore("L'esame non è ancora finito", HTTPStatus.CONFLICT)
    _, p = await _posizione(e.contratto_id)
    return {"titolo": f"Richiesta modifiche {p.codice}", "testo": T.modifiche(p, e.tipo, e.esito), "modifiche": e.esito.get("modifiche") or []}


class RegistraIn(BaseModel):
    """I valori confermati dalla persona: solo colonne del registro."""

    tipo: str
    forma: str | None = None
    garante: str | None = None
    numero: str | None = None
    importo_prestato: str | float | None = None  # anche «15.000,00»: lo legge converti
    massimale_rct: str | float | None = None
    decorrenza: str | None = None
    scadenza: str | None = None
    documento: str | None = None
    note: str | None = None


@bp.post("/esami/<esame_id>/registra")
@richiede_voce("contratti.garanzie", "usa")
async def registra_esame(esame_id: str):
    """Aggiunge la garanzia al registro con i valori confermati, o aggiorna quella da cui è partito l'esame, e vi collega l'esito."""
    e = await _esame(esame_id)
    if e.stato != StatoVerifica.COMPLETATA:
        raise _errore("L'esame non è ancora finito", HTTPStatus.CONFLICT)
    scelti = corpo(RegistraIn).model_dump(exclude_unset=True)
    s, attuale = db_dati(), None
    if e.garanzia_id:
        attuale = await scrittura.leggi(s, M.Garanzia, e.garanzia_id, anche_chiusi=False)
        if attuale is None:
            raise _errore("La garanzia collegata è stata tolta dal registro", HTTPStatus.CONFLICT)
    try:
        valori = {k: converti("garanzie", k, v) for k, v in scelti.items()}
        if attuale is None:
            valori = {k: v for k, v in valori.items() if v is not None} | {"contratto_id": e.contratto_id, "stato": M.ATTIVA}
        else:
            valori = {k: v for k, v in valori.items() if v is not None}  # un dato non letto non cancella quello del registro
        valori = await prepara(s, "garanzie", valori, attuale)
    except (ValoreNonValido, RegolaViolata) as x:
        raise _errore(str(x)) from x
    if attuale is None:
        e.garanzia_id = await scrittura.inserisci(s, M.Garanzia, utente().username, valori)
    else:
        for k, v in valori.items():
            setattr(attuale, k, v)
        scrittura.segna_modifica(attuale, utente().username)
    audit(db(), utente(), "garanzia", str(e.garanzia_id), "REGISTRATA_DA_ESAME", {"esame": e.id})
    await s.commit()
    await db().commit()
    return {"garanzia_id": e.garanzia_id, "nuova": attuale is None}


@bp.delete("/esami/<esame_id>")
@richiede_voce("contratti.garanzie", "usa")
async def elimina_esame(esame_id: str):
    """Toglie un esame non collegato a una garanzia, con il suo file. Quelli collegati si conservano."""
    e = await _esame(esame_id)
    if e.garanzia_id:
        raise _errore("L'esame è collegato a una garanzia del registro: si conserva", HTTPStatus.CONFLICT)
    e.eliminato_il = datetime.now().replace(microsecond=0)
    audit(db(), utente(), "garanzia_esame", e.id, "ELIMINATO", {"file": e.nome})
    await db().commit()
    await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, e.percorso)
    return nessun_contenuto()
