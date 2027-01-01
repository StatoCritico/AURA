"""AURA – BIM (24/12/2026, progettazione/aura_bim.md): sedi con modelli, modelli IFC e versioni, caricamento a pezzi,
viste e ricerche salvate, segnalazioni BCF, verifiche, Esplora, giornale dei lavori, configurazione.

Conversioni, clash e confronti li esegue il worker (worker/src/bim.py) con il servizio `bim`: qui si mettono in coda.
L'ontologia ha il suo router (bim_ontologia.py). Tutto è dell'ente della richiesta; si elimina solo in modo logico.
«Mostra» legge; scaricare un IFC, esportare e modificare chiedono «Usa». La lavorazione dei file gira in un thread."""

from __future__ import annotations

import asyncio
import gzip
import importlib
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

from auth.gruppi import richiede_voce
from deps import (
    audit,
    db,
    db_dati,
    db_dati_ente,
    ente,
    ente_id,
    impostazioni,
    richiede_ente_dati,
    risorse,
    utente,
)
from flask import Blueprint, Response, request, send_file
from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)
from sqlalchemy import String, delete, false, func, or_, select, type_coerce, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import undefer
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto, parametri

from common import percorsi
from common.bim import archivio as A
from common.bim import avvisi as AV
from common.bim import bcf as BCF
from common.bim import coordinamento as C
from common.bim import esplora as E
from common.bim import flussi as F
from common.bim import georef as GEO
from common.bim import giornale as G
from common.bim import giornale_segnalazioni as GS
from common.bim import nuvole as N
from common.bim import segnalazioni as SE
from common.bim import verifiche as V
from common.bim.cliente import ErroreBim, crea_cliente
from common.bim.modelli import (BOZZA, CHIUSO, DISCIPLINE, ERRORE, FASI, IMPOSTAZIONI, IN_CODA, IN_CORSO, PRONTO, STATI_ESITO,
                                TIPI_VERIFICA, BimCaricamento, BimCommento, BimEsitoStato, BimGiornale, BimGiornaleAllegato,
                                BimImpostazioni, BimModello, BimPosizione, BimRicerca, BimSegnalazione, BimVerifica, BimVersione, BimVista,
                                adesso, copia_stati, impostazioni_ente)  # fmt: skip
from common.bim.modelli_coordinamento import RICONTROLLO, BimMatrice, BimMatriceProva
from common.bim.modelli_flussi import BimSegnalazioneDocumento
from common.bim.modelli_tavole import BimSerie, BimTavola
from common.bim.piante import MAX_MB as PIANTE_MAX_MB
from common.dati_ente import scrittura
from common.dati_ente.modelli import Ambito, Comune, Contratto, Padiglione, Sede
from common.documenti import DocumentiError
from common.models import Ruolo
from common.patrimonio import mappa as MAPPA
from common.patrimonio.in_costruzione import segnata
from common.relazioni import html_relazione

log = logging.getLogger("atti_api.bim")
bp = Blueprint("bim", __name__, url_prefix="/api/v1/bim")

MAX_CARICAMENTI = 5  # aperti insieme da un utente
MAX_VERSIONI = 20  # modelli in una ricerca o in una verifica
MAX_PAGINE = 400  # pagine del giornale in una stampa
MAX_VISTE_TOPIC = 12 * 1024 * 1024
ALLEGATI = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".heic": "image/heic",
            ".webp": "image/webp", ".p7m": "application/pkcs7-mime", ".zip": "application/zip", ".txt": "text/plain",
            ".dxf": "image/vnd.dxf", ".dwg": "image/vnd.dwg", ".mp4": "video/mp4",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".odt": "application/vnd.oasis.opendocument.text", ".ods": "application/vnd.oasis.opendocument.spreadsheet"}  # fmt: skip
IN_LINEA = ("application/pdf", "image/jpeg", "image/png", "image/webp")
_cache: A.CacheIndici | None = None

for _tipo in (E.RicercaNonValida, BCF.BcfNonValido, V.VerificaNonValida, G.PaginaNonValida, GS.RigaNonTrovata):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))


@bp.errorhandler(A.ErroreArchivio)
def errore_archivio(e: A.ErroreArchivio):
    if e.stato >= 500:
        log.warning("Archivio BIM: %s", e)
    return {"detail": str(e)}, e.stato


def _voce(livello: str, scheda: str | None = None):
    return richiede_voce("bim", livello, scheda=(lambda _kw: scheda) if scheda else None)


def _cambi(o, valori: dict[str, Any]) -> None:
    for k, v in valori.items():
        setattr(o, k, v)


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date | datetime) else float(v) if isinstance(v, Decimal) else v


Testo = Annotated[str, StringConstraints(strip_whitespace=True)]
Titolo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
# gli id delle tabelle dei dati arrivano anche come testo
Id = Annotated[int, Field(gt=0)]


async def _base(scrittura_: bool = False) -> Path:
    """Cartella «bim» dell'ente, controllata."""
    base = await percorsi.percorso_ente(db(), ente_id(), "bim")
    await asyncio.to_thread(A.pronta, percorsi.radice(), base, scrittura_)
    return base


async def _libera() -> None:
    """Nessuna transazione aperta prima di un lavoro lungo sui file: anche una che ha solo letto tiene occupate le tabelle e ferma una
    migrazione (e, dietro di lei, tutte le altre richieste). Gli oggetti già letti restano usabili."""
    await db().commit()
    if (dbn := db_dati_ente()) is not None:
        await dbn.commit()


async def _aggiungi_numerata(o, campo: str, *del_gruppo) -> None:
    """INSERT con il progressivo successivo fra le righe [del_gruppo], senza buchi. Le numerazioni dell'ente si fanno una
    alla volta, bloccando fino al commit la riga delle impostazioni: due richieste insieme non prendono lo stesso numero né
    si bloccano a vicenda (due INSERT con lo stesso numero, in MySQL, possono finire in deadlock)."""
    sessione, id_ente = db(), ente_id()
    if await sessione.scalar(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == id_ente)) is None:
        async with risorse().sessionmaker() as altra:  # subito visibile a tutti
            altra.add(BimImpostazioni(ente_id=id_ente, dati={}))
            try:
                await altra.commit()
            except IntegrityError:  # l'ha creata un'altra richiesta
                pass
    await sessione.execute(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == id_ente).with_for_update())
    # con FOR UPDATE si leggono i dati di adesso, non quelli dell'inizio della transazione
    ultimo = await sessione.scalar(select(func.max(getattr(type(o), campo))).where(*del_gruppo).with_for_update())
    setattr(o, campo, (ultimo or 0) + 1)
    sessione.add(o)
    await sessione.flush()


# --- sedi, contratti ---------------------------------------------------------------------------------


async def _leggi_dati(modello, id_: int | None, cosa: str):
    """Riga di una tabella dei dati (None se non indicata), con le sole colonne presenti."""
    if id_ is None:
        return None
    richiede_ente_dati()
    riga = await scrittura.leggi(db_dati(), modello, id_)
    if riga is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{cosa} inesistente")
    return riga


async def _righe(modello, ids: set[int]) -> dict[int, Any]:
    dbn = db_dati_ente()
    if dbn is None or not ids:
        return {}
    q = (await scrittura.seleziona(dbn, modello, anche_chiusi=True)).where(modello.id.in_(ids))
    return {r.id: r for r in (await dbn.scalars(q)).all()}


LIVELLI_SEDE = ("ospedale", "distretto", "territorio")


@bp.get("/sedi")
@_voce("mostra")
async def sedi():
    """?q=&ambito=<id o nome>&comune=<id>&livelli=ospedale,distretto,territorio&con_modelli=1. `modelli` = modelli BIM non
    eliminati della sede. Livelli come sulla mappa di Patrimonio: «territorio» = tutto ciò che non è ospedale né distretto."""
    dbn = db_dati_ente()
    if dbn is None:
        return []
    conteggi = dict((await db().execute(
        select(BimModello.sede_id, func.count()).where(BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None),
                                                       BimModello.sede_id.is_not(None)).group_by(BimModello.sede_id))).all())  # fmt: skip
    q = await scrittura.seleziona(dbn, Sede)
    if request.args.get("con_modelli") in ("1", "true"):
        if not conteggi:
            return []
        q = q.where(Sede.id.in_(conteggi))
    ambiti = {a.id: a for a in (await dbn.scalars(await scrittura.seleziona(dbn, Ambito, anche_chiusi=True))).all()}
    if ambito := (request.args.get("ambito") or "").strip():
        scelti = [a.id for a in ambiti.values() if a.nome.lower() == ambito.lower()] or ([int(ambito)] if ambito.isdigit() else [])
        q = q.where(Sede.ambito_id.in_(scelti))
    if comune := (request.args.get("comune") or "").strip():
        q = q.where(Sede.comune_id == (int(comune) if comune.isdigit() else -1))
    chiesti = (request.args.get("livelli") or "").strip()
    livelli = {x.strip() for x in chiesti.split(",")} & set(LIVELLI_SEDE)
    if chiesti and livelli != set(LIVELLI_SEDE):
        prove = [false()] + [Sede.categoria == x for x in ("ospedale", "distretto") if x in livelli]
        if "territorio" in livelli:
            prove.append(or_(Sede.categoria.is_(None), Sede.categoria.not_in(("ospedale", "distretto"))))
        q = q.where(or_(*prove))
    if testo := (request.args.get("q") or "").strip():
        for parola in testo.split()[:8]:
            p = "%" + re.sub(r"([%_\\])", r"\\\1", parola) + "%"
            comuni = select(Comune.id).where(Comune.denominazione.ilike(p, escape="\\"))
            q = q.where(or_(Sede.codice.ilike(p, escape="\\"), Sede.denominazione.ilike(p, escape="\\"),
                            Sede.indirizzo.ilike(p, escape="\\"), Sede.localita.ilike(p, escape="\\"), Sede.comune_id.in_(comuni)))  # fmt: skip
    righe = (await dbn.scalars(q.order_by(Sede.codice).limit(2000))).all()
    comuni = await _righe(Comune, {s.comune_id for s in righe if s.comune_id})
    return [{"id": s.id, "codice": s.codice, "nome": s.denominazione, "in_costruzione": segnata(s),
             "comune": comuni[s.comune_id].denominazione if s.comune_id in comuni else None,
             "ambito": ambiti[s.ambito_id].nome if s.ambito_id in ambiti else None, "ambito_id": s.ambito_id,
             "comune_id": s.comune_id, "livello": s.categoria if s.categoria in ("ospedale", "distretto") else "territorio",
             "modelli": conteggi.get(s.id, 0)} for s in righe]  # fmt: skip


# --- modelli e versioni --------------------------------------------------------------------------------


def _versione_out(v: BimVersione) -> dict[str, Any]:
    return {c: _iso(getattr(v, c)) for c in ("id", "modello_id", "numero", "nome_file", "sha256", "dimensione", "stato", "errore",
                                             "schema_ifc", "statistiche", "componenti", "nota", "nota_da", "nota_il", "creato_da", "creato_il",
                                             "convertito_il")}  # fmt: skip


async def _modelli_out(modelli: list[BimModello]) -> list[dict[str, Any]]:
    versioni: dict[str, list] = {}
    if modelli:
        for v in (await db().scalars(select(BimVersione).where(BimVersione.modello_id.in_([m.id for m in modelli]))
                                     .order_by(BimVersione.numero.desc()))).all():  # fmt: skip
            versioni.setdefault(v.modello_id, []).append(_versione_out(v))
    approvazioni = await F.stati(db(), ente_id(), "versione", [v["id"] for x in versioni.values() for v in x])
    for x in versioni.values():
        for v in x:
            v["approvazione"] = approvazioni[v["id"]]
    sedi_ = await _righe(Sede, {m.sede_id for m in modelli if m.sede_id})
    padiglioni = await _righe(Padiglione, {m.padiglione_id for m in modelli if m.padiglione_id})
    contratti = await _righe(Contratto, {m.contratto_id for m in modelli if m.contratto_id})
    fuori = []
    for m in modelli:
        s, p, c = sedi_.get(m.sede_id), padiglioni.get(m.padiglione_id), contratti.get(m.contratto_id)
        fuori.append({
            **{k: _iso(getattr(m, k)) for k in ("id", "sede_id", "padiglione_id", "contratto_id", "titolo", "disciplina", "fase",
                                                "note", "creato_da", "creato_il", "aggiornato_il")},
            "sede": f"{s.codice} – {s.denominazione}" if s else None,
            "padiglione": (p.codice + (f" – {p.nome}" if p.nome else "")) if p else None,
            "contratto": (c.codice or c.titolo) if c else None,
            "versioni": versioni.get(m.id, []), "ultima_versione": (versioni.get(m.id) or [None])[0],
        })  # fmt: skip
    return fuori


async def _modello(id_: str) -> BimModello:
    m = await db().scalar(select(BimModello).where(BimModello.id == id_, BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))
    if m is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Modello non trovato")
    return m


async def _versione(id_: str, pronta: bool = False) -> BimVersione:
    v = await db().scalar(select(BimVersione).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id == id_, BimVersione.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))  # fmt: skip
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione non trovata")
    if pronta and v.stato != PRONTO:
        # una riconversione in coda non toglie i file di prima, che però possono mancare se era la prima
        raise ErroreApi(HTTPStatus.CONFLICT, "La versione non è ancora pronta: la conversione è in coda o non è riuscita")
    return v


class ModelloIn(BaseModel):
    titolo: Titolo
    sede_id: Id | None = None
    padiglione_id: Id | None = None
    contratto_id: Id | None = None
    disciplina: Literal[DISCIPLINE] = "altro"
    fase: Literal[FASI] = "stato_di_fatto"
    note: Annotated[Testo, Field(max_length=10_000)] | None = None


class ModelloModifica(ModelloIn):
    titolo: Titolo = "-"
    disciplina: Literal[DISCIPLINE] = "altro"


async def _controlla_collegamenti(sede_id: int | None, padiglione_id: int | None, contratto_id: int | None) -> Sede | None:
    sede = await _leggi_dati(Sede, sede_id, "Sede")
    padiglione = await _leggi_dati(Padiglione, padiglione_id, "Padiglione")
    if padiglione is not None and padiglione.sede_id != sede_id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il padiglione non è della sede scelta")
    await _leggi_dati(Contratto, contratto_id, "Contratto")
    return sede


@bp.get("/modelli")
@_voce("mostra")
async def elenco_modelli():
    q = select(BimModello).where(BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None))
    for campo in ("sede_id", "contratto_id"):
        if (n := request.args.get(campo, type=int)) is not None:
            q = q.where(getattr(BimModello, campo) == n)
    return await _modelli_out(list((await db().scalars(q.order_by(BimModello.titolo, BimModello.creato_il).limit(2000))).all()))


@bp.get("/modelli/<id_>")
@_voce("mostra")
async def leggi_modello(id_: str):
    return (await _modelli_out([await _modello(id_)]))[0]


@bp.post("/modelli")
@_voce("usa", "modelli")
async def nuovo_modello():
    dati = corpo(ModelloIn)
    await _controlla_collegamenti(dati.sede_id, dati.padiglione_id, dati.contratto_id)
    m = BimModello(ente_id=ente_id(), creato_da=utente().username, **dati.model_dump())
    db().add(m)
    await db().flush()
    audit(db(), utente(), "bim_modello", m.id, "CREAZIONE", {"titolo": m.titolo})
    await db().commit()
    return (await _modelli_out([m]))[0], HTTPStatus.CREATED


@bp.patch("/modelli/<id_>")
@_voce("usa", "modelli")
async def modifica_modello(id_: str):
    m = await _modello(id_)
    dati = corpo(ModelloModifica).model_dump(exclude_unset=True)
    finali = {k: dati.get(k, getattr(m, k)) for k in ("sede_id", "padiglione_id", "contratto_id")}
    if any(k in dati for k in finali):
        await _controlla_collegamenti(**finali)
    _cambi(m, dati)
    audit(db(), utente(), "bim_modello", m.id, "MODIFICA", dati)
    await db().commit()
    return (await _modelli_out([m]))[0]


@bp.delete("/modelli/<id_>")
@_voce("usa", "modelli")
async def elimina_modello(id_: str):
    """Eliminazione logica: i file e le versioni restano nell'archivio."""
    m = await _modello(id_)
    m.eliminato_il = adesso()
    audit(db(), utente(), "bim_modello", m.id, "ELIMINAZIONE", {"titolo": m.titolo})
    await db().commit()
    return nessun_contenuto()


# --- caricamento a pezzi ------------------------------------------------------------------------------


class CaricamentoIn(BaseModel):
    tipo: Literal["ifc", "nuvola", "dxf"] = "ifc"  # nuvola: rilievi (bim_nuvole.py); dxf: piante (bim_piante.py), con altri formati e limiti
    nome: Titolo
    dimensione: int = Field(gt=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")

    @field_validator("nome")
    @classmethod
    def _estensione(cls, v: str, info) -> str:
        v = PurePosixPath(v.replace("\\", "/")).name
        if info.data.get("tipo") == "nuvola":
            return v  # lo controlla N.controlla_arrivo, che dice anche la conversione da fare
        if info.data.get("tipo") == "dxf":
            if not v.lower().endswith(".dxf"):
                raise ValueError("serve un file .dxf: un DWG si apre nel CAD e si salva in DXF")
            return v
        if not v.lower().endswith(A.ESTENSIONI):
            raise ValueError("servono file .ifc o .ifczip")
        return v


async def _caricamento(id_: str) -> BimCaricamento:
    """Solo chi l'ha aperto lo usa."""
    c = await db().scalar(select(BimCaricamento).where(BimCaricamento.id == id_, BimCaricamento.ente_id == ente_id(),
                                                       BimCaricamento.creato_da == utente().username))  # fmt: skip
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Caricamento non trovato o scaduto: ricominciare")
    return c


@bp.post("/caricamenti")
@_voce("usa", "modelli")
async def nuovo_caricamento():
    dati = corpo(CaricamentoIn)
    imp = await impostazioni_ente(db(), ente_id())
    massimo = imp["dimensione_massima_mb"] * 1024 * 1024
    if dati.tipo == "ifc" and dati.dimensione > massimo:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: massimo {imp['dimensione_massima_mb']} MB "
                                                                "(si cambia in BIM → Configurazione → Cartelle)")
    if dati.tipo == "dxf" and dati.dimensione > PIANTE_MAX_MB * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: una pianta DXF ha al massimo {PIANTE_MAX_MB} MB. Nel CAD lasciare solo la pianta che serve")
    base = await _base(True)
    miei = (await db().scalars(select(BimCaricamento).where(BimCaricamento.ente_id == ente_id()))).all()
    limite = adesso() - timedelta(hours=imp["ore_caricamenti"])
    for c in [c for c in miei if c.attivita_il < limite and c.stato == "aperto"]:  # abbandonati
        await asyncio.to_thread(A.chiudi_caricamento, base, c.id)
        await db().delete(c)
        miei.remove(c)
    if sum(c.creato_da == utente().username for c in miei) >= MAX_CARICAMENTI:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Ci sono già {MAX_CARICAMENTI} caricamenti aperti: finirli o annullarli")
    # il file si copia una volta nell'archivio: serve il doppio dello spazio, contando quelli già promessi agli altri
    promessi = sum(c.dimensione for c in miei)
    if dati.tipo == "nuvola":  # non si copia: si sposta
        await N.controlla_arrivo(db(), ente_id(), base, dati.nome, dati.dimensione, promessi)
    else:
        await asyncio.to_thread(A.controlla_spazio, base, dati.dimensione * 2 + promessi)
    pezzo = min(A.PEZZO, impostazioni().upload_max_mb * 1024 * 1024)
    c = BimCaricamento(id=str(uuid.uuid4()), ente_id=ente_id(), nome=dati.nome, dimensione=dati.dimensione, pezzo=pezzo,
                       sha256=dati.sha256.lower() if dati.sha256 else None, creato_da=utente().username, attivita_il=adesso())  # fmt: skip
    await asyncio.to_thread(A.apri_caricamento, base, c.id)
    db().add(c)
    await db().commit()
    return {"id": c.id, "pezzo": pezzo, "pezzi": A.numero_pezzi(c.dimensione, pezzo)}, HTTPStatus.CREATED


@bp.get("/caricamenti/<id_>")
@_voce("usa", "modelli")
async def stato_caricamento(id_: str):
    """Pezzi già arrivati: per riprendere un caricamento interrotto."""
    c = await _caricamento(id_)
    ricevuti = await asyncio.to_thread(A.ricevuti, await _base(), c.id)
    return {"id": c.id, "nome": c.nome, "dimensione": c.dimensione, "pezzo": c.pezzo,
            "pezzi": A.numero_pezzi(c.dimensione, c.pezzo), "ricevuti": sorted(ricevuti)}  # fmt: skip


@bp.put("/caricamenti/<id_>/<int:n>")
@_voce("usa", "modelli")
async def carica_pezzo(id_: str, n: int):
    """Corpo binario del pezzo n (da 0). Si può rimandare."""
    c = await _caricamento(id_)
    if c.stato != "aperto":
        raise ErroreApi(HTTPStatus.CONFLICT, "Il caricamento è già in uso")
    base = await _base(True)
    await _libera()
    byte = await asyncio.to_thread(A.scrivi_pezzo, base, c.id, n, c.dimensione, c.pezzo, request.stream)
    c.attivita_il = adesso()
    await db().commit()
    return {"n": n, "byte": byte}


@bp.delete("/caricamenti/<id_>")
@_voce("usa", "modelli")
async def annulla_caricamento(id_: str):
    c = await _caricamento(id_)
    if c.stato != "aperto":
        raise ErroreApi(HTTPStatus.CONFLICT, "Il caricamento è già in uso")
    await asyncio.to_thread(A.chiudi_caricamento, await _base(True), c.id)
    await db().delete(c)
    await db().commit()
    return nessun_contenuto()


@bp.get("/archivio")
@_voce("usa", "modelli")
async def sfoglia_archivio():
    """Sottocartelle e IFC dell'archivio montato (tutta la radice: gli IFC stanno anche nelle cartelle dei contratti)."""
    richiede_ente_dati()  # l'archivio è dell'ente dei dati
    return await asyncio.to_thread(A.naviga, percorsi.radice(), request.args.get("cartella", ""))


class VersioneIn(BaseModel):
    caricamento_id: str | None = None
    percorso: str | None = Field(default=None, max_length=1000)
    nota: Annotated[Testo, Field(max_length=5000)] | None = None  # che cosa cambia rispetto alla versione precedente


@bp.post("/modelli/<id_>/versioni")
@_voce("usa", "modelli")
async def nuova_versione(id_: str):
    """Da un caricamento completo o da un IFC già nell'archivio (se ne fa una copia: l'originale non si tocca)."""
    dati = corpo(VersioneIn)
    if bool(dati.caricamento_id) == bool(dati.percorso):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare caricamento_id oppure percorso")
    m = await _modello(id_)
    base = await _base(True)
    massimo = (await impostazioni_ente(db(), ente_id()))["dimensione_massima_mb"] * 1024 * 1024
    c: BimCaricamento | None = None
    if dati.caricamento_id:
        c = await _caricamento(dati.caricamento_id)
        sorgente, nome, atteso = await asyncio.to_thread(A.file_caricato, base, c.id, c.dimensione, c.pezzo), c.nome, c.sha256
        presa = await db().execute(update(BimCaricamento).where(BimCaricamento.id == c.id, BimCaricamento.stato == "aperto")
                                   .values(stato="in_uso", attivita_il=adesso()))  # fmt: skip
        await db().commit()
        if not presa.rowcount:
            raise ErroreApi(HTTPStatus.CONFLICT, "Il caricamento è già in uso")
    else:
        richiede_ente_dati()
        sorgente = await asyncio.to_thread(A.dentro, percorsi.radice(), dati.percorso)
        nome, atteso = sorgente.name, None
        if not nome.lower().endswith(A.ESTENSIONI) or not await asyncio.to_thread(sorgente.is_file):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "File IFC non trovato nell'archivio")
    try:
        v = await _registra_versione(m, base, sorgente, nome, atteso, massimo, dati.nota or None)
    except BaseException:
        if c is not None:  # si può riprovare o annullare
            await db().rollback()
            await db().execute(update(BimCaricamento).where(BimCaricamento.id == dati.caricamento_id).values(stato="aperto"))
            await db().commit()
        raise
    if c is not None:
        await asyncio.to_thread(A.chiudi_caricamento, base, dati.caricamento_id)
        await db().delete(await db().merge(c))
        await db().commit()
    return _versione_out(v), HTTPStatus.CREATED


async def _registra_versione(m: BimModello, base: Path, sorgente: Path, nome: str, atteso: str | None, massimo: int, nota: str | None = None) -> BimVersione:
    """Prima la copia del file (può durare, senza tenere bloccato il database), poi numero, cartella definitiva e riga."""
    sede = (await _righe(Sede, {m.sede_id} if m.sede_id else set())).get(m.sede_id)
    codice = sede.codice if sede else None
    dove = A.cartella_arrivo(codice, m.id)
    await _libera()
    try:
        sha, dimensione = await asyncio.to_thread(A.deposita, base, sorgente, dove, massimo, atteso)
        uguale = await db().scalar(select(BimVersione.numero).where(
            BimVersione.modello_id == m.id, BimVersione.sha256 == sha, BimVersione.stato != ERRORE).limit(1))  # fmt: skip
        if uguale is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Questo file è già la versione {uguale} del modello")
        v = BimVersione(id=str(uuid.uuid4()), ente_id=ente_id(), modello_id=m.id, nome_file=str(Path(nome).with_suffix(".ifc"))[-255:],
                        sha256=sha, dimensione=dimensione, stato=IN_CODA, cartella=dove, creato_da=utente().username, creato_il=adesso(),
                        **({"nota": nota, "nota_da": utente().username, "nota_il": adesso()} if nota else {}))  # fmt: skip
        await _aggiungi_numerata(v, "numero", BimVersione.modello_id == m.id)
        v.cartella = A.cartella_versione(codice, m.id, v.numero)
        await asyncio.to_thread(A.sposta, base, dove, v.cartella)
        dove = v.cartella
        m.aggiornato_il = adesso()
        audit(db(), utente(), "bim_versione", v.id, "CREAZIONE", {"modello": m.titolo, "numero": v.numero, "file": v.nome_file})
        await db().commit()
    except BaseException:
        await db().rollback()
        await asyncio.to_thread(A.butta, base, dove)
        raise
    return v


@bp.get("/versioni/<id_>")
@_voce("mostra")
async def leggi_versione(id_: str):
    v = await _versione(id_)
    m = await _modello(v.modello_id)
    return {**_versione_out(v), "titolo": m.titolo, "disciplina": m.disciplina, "sede_id": m.sede_id}


async def _file_versione(v: BimVersione, nome: str) -> Path:
    base = await _base()

    def cerca() -> Path:
        p = A.dentro(base, f"{v.cartella}/{nome}")
        if not p.is_file():
            raise A.ErroreArchivio(f"Il file della versione {v.numero} non è più nell'archivio", 404)
        return p

    return await asyncio.to_thread(cerca)


def _manda(percorso: Path, etag: str, mime: str, nome: str | None = None) -> Response:
    r = send_file(percorso, mimetype=mime, as_attachment=nome is not None, download_name=nome, conditional=True, etag=etag)
    r.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    return r


def _etag(v: BimVersione, cosa: str) -> str:
    return f"{v.id}-{v.convertito_il:%Y%m%d%H%M%S}-{cosa}" if v.convertito_il else f"{v.id}-{cosa}"


@bp.get("/versioni/<id_>/frag")
@_voce("mostra")
async def file_frag(id_: str):
    v = await _versione(id_, pronta=True)
    return _manda(await _file_versione(v, A.FRAG), _etag(v, "frag"), "application/octet-stream")


@bp.get("/versioni/<id_>/ifc")
@_voce("usa", "modelli")
async def file_ifc(id_: str):
    v = await _versione(id_)
    return _manda(await _file_versione(v, A.ORIGINALE), v.sha256, "application/x-step", v.nome_file)


@bp.get("/versioni/<id_>/indice")
@_voce("mostra")
async def file_indice(id_: str):
    v = await _versione(id_, pronta=True)
    percorso = await _file_versione(v, A.INDICE)
    if "gzip" in request.accept_encodings:
        r = _manda(percorso, _etag(v, "indice-gz"), "application/json")
        r.headers["Content-Encoding"] = "gzip"
    else:

        def righe():
            with gzip.open(percorso, "rb") as f:
                while blocco := f.read(A.BLOCCO):
                    yield blocco

        r = Response(righe(), mimetype="application/json", headers={"Cache-Control": "private, max-age=0, must-revalidate"})
        r.set_etag(_etag(v, "indice"))
        r = r.make_conditional(request)
    r.headers["Vary"] = "Accept-Encoding"
    return r


@bp.get("/versioni/<id_>/campi")
@_voce("mostra")
async def campi_versione(id_: str):
    """Classi, piani, materiali, proprietà e quantità presenti: per comporre i filtri di Esplora."""
    v = await _versione(id_, pronta=True)
    percorso = await _file_versione(v, A.INDICE)
    await _libera()
    return await asyncio.to_thread(lambda: E.campi(_indici().elementi(percorso)))


@bp.post("/versioni/<id_>/riconverti")
@_voce("usa", "modelli")
async def riconverti(id_: str):
    v = await _versione(id_)
    await _file_versione(v, A.ORIGINALE)
    # condizione nell'UPDATE: il worker può averla presa nel frattempo
    r = await db().execute(update(BimVersione).where(BimVersione.id == v.id, BimVersione.stato.in_((PRONTO, ERRORE, IN_CODA))).values(
        stato=IN_CODA, errore=None, tentativi=0, prossimo_il=None))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "La conversione è già in corso")
    audit(db(), utente(), "bim_versione", v.id, "RICONVERSIONE", {})
    await db().commit()
    await db().refresh(v)
    return _versione_out(v)


# --- contesto: i dintorni della sede (26/12/2026, progettazione/aura_bim.md) ------------------------------

VICINO = 2000  # metri: una georeferenziazione più lontana dalla sede non si usa (spesso è quella del programma)
_georef: dict[tuple[str, str], dict[str, Any]] = {}  # (versione, sha256) → common/bim/georef.py: il file non cambia


async def _coordinate_sede(sede_id: int | None) -> dict[str, Any] | None:
    dbn = db_dati_ente()
    if dbn is None or not sede_id:
        return None
    # lette come testo e interpretate come sulla mappa di Patrimonio (virgola, lat e lon scambiate)
    q = await scrittura.seleziona(dbn, Sede, anche_chiusi=True)
    s = await dbn.scalar(q.where(Sede.id == sede_id))
    if s is None or not MAPPA.ha_posizione(s.tipo):
        return None
    grezze = (await dbn.execute(select(type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String))
                                .where(Sede.id == sede_id))).one()  # fmt: skip
    lat, lon, _ = MAPPA.coordinate(*grezze)
    return None if lat is None else {"id": s.id, "nome": s.denominazione, "lat": lat, "lon": lon}


async def _georef_versione(v: BimVersione) -> dict[str, Any]:
    chiave = (v.id, v.sha256)
    if chiave not in _georef:
        try:
            percorso = await _file_versione(v, A.ORIGINALE)
        except A.ErroreArchivio:
            return {}
        if len(_georef) > 500:
            _georef.clear()
        _georef[chiave] = await asyncio.to_thread(GEO.leggi, percorso)
    return _georef[chiave]


async def _posizioni(modelli: set[str]) -> dict[str, BimPosizione] | None:
    """None se manca la tabella (migrazione 0223): il contesto si vede lo stesso, ma la posizione non si salva."""
    try:
        async with db().begin_nested():
            righe = (await db().scalars(select(BimPosizione).where(BimPosizione.ente_id == ente_id(),
                                                                   BimPosizione.modello_id.in_(modelli)))).all()  # fmt: skip
    except DBAPIError as e:
        log.warning("Posizioni dei modelli BIM non leggibili (migrazione 0223?): %s", e.orig)
        return None
    return {r.modello_id: r for r in righe}


def _elenco_versioni(testo: str | None) -> list[str]:
    ids = list(dict.fromkeys(x for x in (testo or "").split(",") if x))
    if not ids or len(ids) > MAX_VERSIONI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Indicare da 1 a {MAX_VERSIONI} versioni")
    return ids


@bp.get("/contesto")
@_voce("mostra")
async def contesto():
    """?versioni=a,b&centro=x,y (centro del modello in coordinate dell'IFC, metri). Coordinate della sede e posizione del
    modello nel mondo, in quest'ordine: salvata a mano; IfcMapConversion; coordinate UTM usate direttamente nel modello;
    IfcSite; altrimenti `origine` «sede»: il visualizzatore mette il centro del modello sulle coordinate della sede.
    `x` e `y` sono il punto del modello che sta a `lat` e `lon`; `quota` è la quota Z del modello che sta a terra.
    I modelli aperti insieme hanno le stesse coordinate, quindi la posizione è una."""
    versioni = [await _versione(x) for x in _elenco_versioni(request.args.get("versioni"))]
    modelli = [await _modello(v.modello_id) for v in versioni]
    sede = None
    for m in modelli:
        if sede := await _coordinate_sede(m.sede_id):
            break
    esito: dict[str, Any] = {"sede": sede, "salvabile": False, "posizione": None, "avviso": None}
    if sede is None:
        return esito
    salvate = await _posizioni({m.id for m in modelli})
    esito["salvabile"] = salvate is not None
    for m in modelli:
        if p := (salvate or {}).get(m.id):
            esito["posizione"] = {"origine": "salvata", "x": p.x, "y": p.y, "lat": p.lat, "lon": p.lon, "rotazione": p.rotazione, "quota": p.quota,
                                  "da": p.aggiornato_da, "il": _iso(p.aggiornato_il)}  # fmt: skip
            return esito

    def vicina(x: dict[str, Any]) -> bool:
        return "lat" in x and GEO.distanza(x["lat"], x["lon"], sede["lat"], sede["lon"]) <= VICINO

    lette = [await _georef_versione(v) for v in versioni]
    dirette = []
    try:
        x, y = (float(c) for c in (request.args.get("centro") or "").split(","))
    except ValueError:
        pass
    else:
        dirette = [d for d in GEO.da_coordinate(x, y) if vicina(d)]
    scelta = (next((g for g in lette if g.get("origine") == "crs" and vicina(g)), None) or next(iter(dirette), None)
              or next((g for g in lette if g.get("origine") == "sito" and vicina(g)), None))  # fmt: skip
    if scelta:
        esito["posizione"] = {"x": 0.0, "y": 0.0, **{k: scelta[k] for k in ("origine", "x", "y", "lat", "lon", "rotazione") if k in scelta}}
        return esito
    # lontana dalla sede: le coordinate non valgono, il nord dichiarato sì
    esito["posizione"] = {"origine": "sede", "rotazione": next((g["rotazione"] for g in lette if "rotazione" in g), 0.0)}
    esito["avviso"] = next((g["avviso"] for g in lette if g.get("avviso")), None) or (
        "Le coordinate scritte nel modello sono lontane dalla sede: non si usano." if any("lat" in g for g in lette) else None)
    return esito


class PosizioneIn(BaseModel):
    versioni: list[str] = Field(min_length=1, max_length=MAX_VERSIONI)
    x: float = Field(ge=-1e8, le=1e8, allow_inf_nan=False)
    y: float = Field(ge=-1e8, le=1e8, allow_inf_nan=False)
    lat: float = Field(ge=-85, le=85, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    rotazione: float = Field(ge=-360, le=360, allow_inf_nan=False)
    quota: float = Field(ge=-10_000, le=10_000, allow_inf_nan=False)


async def _modelli_da_posizionare(versioni: list[str]) -> list[str]:
    ids = sorted({(await _versione(x)).modello_id for x in versioni})
    if await _posizioni(set(ids)) is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "La posizione non si può salvare: manca la migrazione 0223")
    return ids


@bp.put("/posizione")
@_voce("usa", "modelli")
async def salva_posizione():
    """Posizione dei modelli aperti insieme, per tutti gli utenti."""
    dati = corpo(PosizioneIn)
    valori = {**dati.model_dump(exclude={"versioni"}), "aggiornato_da": utente().username, "aggiornato_il": adesso()}
    ids = await _modelli_da_posizionare(dati.versioni)
    await db().execute(delete(BimPosizione).where(BimPosizione.ente_id == ente_id(), BimPosizione.modello_id.in_(ids)))
    for i in ids:
        db().add(BimPosizione(modello_id=i, ente_id=ente_id(), **valori))
        audit(db(), utente(), "bim_modello", i, "POSIZIONE", {k: valori[k] for k in ("x", "y", "lat", "lon", "rotazione", "quota")})
    await db().commit()
    return nessun_contenuto()


@bp.delete("/posizione")
@_voce("usa", "modelli")
async def togli_posizione():
    """?versioni=a,b: si torna alla posizione automatica."""
    ids = await _modelli_da_posizionare(_elenco_versioni(request.args.get("versioni")))
    tolte = await db().execute(delete(BimPosizione).where(BimPosizione.ente_id == ente_id(), BimPosizione.modello_id.in_(ids)))
    if tolte.rowcount:
        for i in ids:
            audit(db(), utente(), "bim_modello", i, "POSIZIONE_TOLTA", {})
        await db().commit()
    return nessun_contenuto()


# --- viste e ricerche salvate ----------------------------------------------------------------------------


class VistaIn(BaseModel):
    titolo: Titolo
    dati: dict[str, Any]
    condivisa: bool = False
    sede_id: Id | None = None


class RicercaIn(BaseModel):
    titolo: Titolo
    dati: dict[str, Any]
    condivisa: bool = False


def _salvata_out(o) -> dict[str, Any]:
    d = {k: _iso(getattr(o, k)) for k in ("id", "titolo", "dati", "condivisa", "creato_da", "creato_il")}
    return {**d, "sede_id": o.sede_id, "mia": o.creato_da == utente().username} if isinstance(o, BimVista) else {**d, "mia": o.creato_da == utente().username}


def _salvate(classe, schema, percorso: str, scheda: str) -> None:
    """GET, POST e DELETE di viste e ricerche: le proprie e quelle condivise dell'ente."""

    @bp.get(percorso, endpoint=f"elenco_{classe.__tablename__}")
    @_voce("mostra")
    async def elenco():
        q = select(classe).where(classe.ente_id == ente_id(), classe.eliminato_il.is_(None),
                                 or_(classe.condivisa.is_(True), classe.creato_da == utente().username))  # fmt: skip
        if classe is BimVista and (sede := request.args.get("sede_id", type=int)) is not None:
            q = q.where(classe.sede_id == sede)
        return [_salvata_out(o) for o in (await db().scalars(q.order_by(classe.titolo).limit(500))).all()]

    @bp.post(percorso, endpoint=f"nuova_{classe.__tablename__}")
    @_voce("usa", scheda)
    async def nuova():
        if (request.content_length or 0) > 5 * 1024 * 1024:
            raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Dati troppo grandi")
        dati = corpo(schema)
        await _leggi_dati(Sede, getattr(dati, "sede_id", None), "Sede")
        o = classe(ente_id=ente_id(), creato_da=utente().username, creato_il=adesso(), **dati.model_dump())
        db().add(o)
        await db().commit()
        return _salvata_out(o), HTTPStatus.CREATED

    @bp.delete(f"{percorso}/<id_>", endpoint=f"elimina_{classe.__tablename__}")
    @_voce("usa", scheda)
    async def elimina(id_: str):
        o = await db().scalar(select(classe).where(classe.id == id_, classe.ente_id == ente_id(), classe.eliminato_il.is_(None)))
        if o is None or (o.creato_da != utente().username and not o.condivisa):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Non trovata")
        if o.creato_da != utente().username and not utente().ha_ruolo(Ruolo.ADMIN):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "La può eliminare solo chi l'ha salvata")
        o.eliminato_il = adesso()
        await db().commit()
        return nessun_contenuto()


_salvate(BimVista, VistaIn, "/viste", "visualizzatore")
_salvate(BimRicerca, RicercaIn, "/ricerche", "esplora")


# --- esplora ------------------------------------------------------------------------------------------------


class FiltroIn(BaseModel):
    campo: str = Field(max_length=500)
    op: str = "="
    valore: str | int | float | bool | None = None


class EsploraIn(BaseModel):
    versioni: list[str] = Field(min_length=1, max_length=MAX_VERSIONI)
    filtri: list[FiltroIn] = Field(default_factory=list, max_length=30)
    modo: Literal["tutti", "uno"] = "tutti"
    raggruppa: str | None = None
    pagina: int = Field(default=1, ge=1)
    per_pagina: int = Field(default=100, ge=1, le=1000)
    colonne: list[str] | None = Field(default=None, max_length=60)
    con_guid: bool = False  # anche i GUID di tutti gli elementi trovati, per evidenziarli


def _indici() -> A.CacheIndici:
    global _cache
    if _cache is None:
        _cache = A.CacheIndici(max(1, impostazioni().bim_cache_mb) * 1024 * 1024)
    return _cache


async def _sorgenti(ids: list[str]) -> tuple[list[tuple[str, Path]], dict[str, str]]:
    """(versione, percorso dell'indice) e titolo di ogni versione."""
    sorgenti, titoli = [], {}
    for id_ in dict.fromkeys(ids):
        v = await _versione(id_, pronta=True)
        titoli[v.id] = f"{(await _modello(v.modello_id)).titolo} (v{v.numero})"
        sorgenti.append((v.id, await _file_versione(v, A.INDICE)))
    await _libera()
    return sorgenti, titoli


@bp.post("/esplora")
@_voce("mostra", "esplora")
async def esplora():
    dati = corpo(EsploraIn)
    sorgenti, _ = await _sorgenti(dati.versioni)
    filtri = [f.model_dump() for f in dati.filtri]
    return await asyncio.to_thread(lambda: E.cerca(
        ((v, _indici().elementi(p)) for v, p in sorgenti), filtri, dati.modo, dati.raggruppa or None, dati.pagina,
        dati.per_pagina, dati.colonne, dati.con_guid))  # fmt: skip


@bp.post("/esplora/esporta")
@_voce("usa", "esplora")
async def esporta_ricerca():
    formato = request.args.get("formato", "csv")
    if formato not in E.ESPORTA:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "formato: csv, xlsx o json")
    dati = corpo(EsploraIn)
    sorgenti, titoli = await _sorgenti(dati.versioni)
    funzione, mime = E.ESPORTA[formato]
    contenuto = await asyncio.to_thread(lambda: funzione(
        ((v, _indici().elementi(p)) for v, p in sorgenti), [f.model_dump() for f in dati.filtri], dati.modo, dati.colonne, titoli))  # fmt: skip
    return allegato(contenuto, mime, f"elementi_bim.{formato}")


# --- segnalazioni BCF ---------------------------------------------------------------------------------------


class SegnoTavola(BaseModel):
    """Il punto di una tavola (progettazione/aura_bim_2.md): x e y in millimetri di carta."""

    tavola_id: Annotated[str, Field(min_length=1, max_length=36)]
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


class SegnalazioneIn(BaseModel):
    titolo: Annotated[Testo, Field(min_length=1, max_length=500)]
    descrizione: Annotated[Testo, Field(max_length=20_000)] | None = None
    tipo: Annotated[Testo, Field(min_length=1, max_length=100)] = BCF.TIPO
    stato: Annotated[Testo, Field(min_length=1, max_length=100)] = BCF.STATO
    priorita: Annotated[Testo, Field(max_length=100)] | None = None
    assegnato_a: Annotated[Testo, Field(max_length=255)] | None = None  # un nome qualunque, se non è un utente di AURA
    assegnato_id: Annotated[str, Field(max_length=36)] | None = None  # utente di AURA: assegnato_a diventa il suo nome
    tavola: SegnoTavola | None = None
    scadenza: date | None = None
    etichette: list[Annotated[Testo, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=50)
    sede_id: Id | None = None
    contratto_id: Id | None = None
    versioni: list[str] = Field(default_factory=list, max_length=50)
    viste: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class SegnalazioneModifica(SegnalazioneIn):
    titolo: Annotated[Testo, Field(min_length=1, max_length=500)] = "-"


class CommentoIn(BaseModel):
    testo: Annotated[Testo, Field(min_length=1, max_length=20_000)]
    vista_guid: str | None = None


def _viste(testo: str | None) -> list[dict[str, Any]]:
    return json.loads(testo) if testo else []


def _viste_testo(viste: list[dict[str, Any]]) -> str | None:
    if not viste:
        return None
    testo = json.dumps(viste, ensure_ascii=False)
    if len(testo) > MAX_VISTE_TOPIC:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Le immagini delle viste sono troppo grandi")
    return testo


_CAMPI_SEGNALAZIONE = ("id", "guid", "numero", "sede_id", "contratto_id", "titolo", "descrizione", "tipo", "stato", "priorita", "assegnato_a",
                       "assegnato_id", "tavola", "scadenza", "etichette", "versioni", "origine", "creato_da", "creato_il", "modificato_da", "aggiornato_il")  # fmt: skip


def _segnalazione_out(s: BimSegnalazione, commenti: int = 0) -> dict[str, Any]:
    return {**{c: _iso(getattr(s, c)) for c in _CAMPI_SEGNALAZIONE}, "etichette": s.etichette or [], "versioni": s.versioni or [],
            "commenti": commenti}  # fmt: skip


def _commento_out(c: BimCommento) -> dict[str, Any]:
    return {k: _iso(getattr(c, k)) for k in ("id", "guid", "testo", "vista_guid", "autore", "data")} | {"mio": c.autore == utente().username}


async def _segnalazione(id_: str) -> BimSegnalazione:
    s = await db().scalar(select(BimSegnalazione).options(undefer(BimSegnalazione.viste)).where(
        BimSegnalazione.id == id_, BimSegnalazione.ente_id == ente_id(), BimSegnalazione.eliminato_il.is_(None)))  # fmt: skip
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Segnalazione non trovata")
    return s


async def _commenti(ids: list[str]) -> dict[str, list[BimCommento]]:
    per: dict[str, list[BimCommento]] = {}
    if ids:
        for c in (await db().scalars(select(BimCommento).where(BimCommento.segnalazione_id.in_(ids)).order_by(BimCommento.data))).all():
            per.setdefault(c.segnalazione_id, []).append(c)
    return per


async def _segnalazione_intera(s: BimSegnalazione) -> dict[str, Any]:
    commenti = (await _commenti([s.id])).get(s.id, [])
    c = (await _righe(Contratto, {s.contratto_id} if s.contratto_id else set())).get(s.contratto_id)
    sede = (await _righe(Sede, {s.sede_id} if s.sede_id else set())).get(s.sede_id)
    giornale = await GS.origine(db(), ente_id(), s.id) if s.origine == GS.ORIGINE else None
    if giornale:  # il contratto della pagina, che può non essere più quello della segnalazione
        k = (await _righe(Contratto, {giornale["contratto_id"]})).get(giornale["contratto_id"])
        giornale["contratto"] = {"id": k.id, "codice": k.codice, "titolo": k.titolo} if k else None
    return {**_segnalazione_out(s), **await F.corredo(db(), s.id), "giornale": giornale, "sede": {"id": sede.id, "codice": sede.codice, "nome": sede.denominazione} if sede else None,
            "contratto": (c.codice or c.titolo) if c else None, "commenti": [_commento_out(c) for c in commenti], "viste": _viste(s.viste), "extra": s.extra or {}}


async def _controlla_segnalazione(dati: dict[str, Any], prima: BimSegnalazione | None = None) -> None:
    await _leggi_dati(Sede, dati.get("sede_id"), "Sede")
    await _leggi_dati(Contratto, dati.get("contratto_id"), "Contratto")
    ids = set(dati.get("versioni") or [])
    if ids and await db().scalar(select(func.count()).select_from(BimVersione).where(BimVersione.id.in_(ids), BimVersione.ente_id == ente_id())) != len(ids):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Versione di un modello inesistente")
    if (segno := dati.get("tavola")) and (prima is None or segno["tavola_id"] != (prima.tavola or {}).get("tavola_id")):
        if await db().scalar(select(BimTavola.id).join(BimSerie, BimSerie.id == BimTavola.serie_id).where(
                BimTavola.id == segno["tavola_id"], BimTavola.ente_id == ente_id(), BimTavola.eliminato_il.is_(None), BimSerie.eliminato_il.is_(None))) is None:  # fmt: skip
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La tavola della segnalazione non c'è più")
    if (scelto := dati.get("assegnato_id")) and (prima is None or scelto != prima.assegnato_id):
        if (u := await F.utente_attivo(db(), ente_id(), scelto)) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La persona scelta non è un utente attivo di AURA")
        dati["assegnato_a"] = F.nome(u)[:255]


async def _nuova_segnalazione(origine: str, **campi) -> BimSegnalazione:
    """Numero, avvisi e storico come quelle create dal worker (common/bim/segnalazioni.py)."""
    return await SE.crea(db(), ente_id=ente_id(), origine=origine, autore=utente(), **campi)


def _filtra_segnalazioni():
    q = select(BimSegnalazione).where(BimSegnalazione.ente_id == ente_id(), BimSegnalazione.eliminato_il.is_(None))
    for campo in ("sede_id", "contratto_id"):
        if (n := request.args.get(campo, type=int)) is not None:
            q = q.where(getattr(BimSegnalazione, campo) == n)
    for campo in ("stato", "tipo", "priorita", "assegnato_a", "assegnato_id", "origine"):
        if testo := (request.args.get(campo) or "").strip():
            q = q.where(getattr(BimSegnalazione, campo) == testo)
    if tavola := (request.args.get("tavola_id") or "").strip():
        q = q.where(BimSegnalazione.tavola["tavola_id"].as_string() == tavola)
    if testo := (request.args.get("q") or "").strip():
        p = "%" + re.sub(r"([%_\\])", r"\\\1", testo) + "%"
        q = q.where(or_(BimSegnalazione.titolo.ilike(p, escape="\\"), BimSegnalazione.descrizione.ilike(p, escape="\\")))
    if ids := [x for x in (request.args.get("id") or "").split(",") if x]:
        q = q.where(BimSegnalazione.id.in_(ids[:1000]))
    return q


@bp.get("/segnalazioni")
@_voce("mostra")
async def elenco_segnalazioni():
    righe = (await db().scalars(_filtra_segnalazioni().order_by(BimSegnalazione.numero.desc()).limit(2000))).all()
    conti = dict((await db().execute(select(BimCommento.segnalazione_id, func.count()).where(
        BimCommento.segnalazione_id.in_([s.id for s in righe])).group_by(BimCommento.segnalazione_id))).all()) if righe else {}  # fmt: skip
    return [_segnalazione_out(s, conti.get(s.id, 0)) for s in righe]


@bp.post("/segnalazioni")
@_voce("usa", "cantiere")
async def crea_segnalazione():
    dati = corpo(SegnalazioneIn).model_dump()
    await _controlla_segnalazione(dati)
    dati["viste"] = _viste_testo([BCF.normalizza_vista(v) for v in dati["viste"]])
    s = await _nuova_segnalazione("utente", **dati)
    audit(db(), utente(), "bim_segnalazione", s.id, "CREAZIONE", {"numero": s.numero, "titolo": s.titolo})
    await db().commit()
    return await _segnalazione_intera(s), HTTPStatus.CREATED


@bp.get("/segnalazioni/<id_>")
@_voce("mostra")
async def leggi_segnalazione(id_: str):
    return await _segnalazione_intera(await _segnalazione(id_))


@bp.patch("/segnalazioni/<id_>")
@_voce("usa", "cantiere")
async def modifica_segnalazione(id_: str):
    s = await _segnalazione(id_)
    dati = corpo(SegnalazioneModifica).model_dump(exclude_unset=True)
    await _controlla_segnalazione(dati, s)
    assegnato_prima, stato_prima = s.assegnato_id, s.stato
    if "viste" in dati:
        dati["viste"] = _viste_testo([BCF.normalizza_vista(v) for v in dati["viste"]])
    _cambi(s, dati)
    s.modificato_da, s.aggiornato_il = utente().username, adesso()
    audit(db(), utente(), "bim_segnalazione", s.id, "MODIFICA", {k: _iso(v) for k, v in dati.items() if k != "viste"})
    await db().flush()  # qui si scrive lo storico (common/bim/modelli_flussi.py)
    await AV.segnalazione_cambiata(db(), s, utente(), assegnato_prima=assegnato_prima, stato_prima=stato_prima)
    await db().commit()
    return await _segnalazione_intera(s)


@bp.delete("/segnalazioni/<id_>")
@_voce("usa", "cantiere")
async def elimina_segnalazione(id_: str):
    s = await _segnalazione(id_)
    s.eliminato_il = adesso()
    audit(db(), utente(), "bim_segnalazione", s.id, "ELIMINAZIONE", {"numero": s.numero, "titolo": s.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/segnalazioni/<id_>/commenti")
@_voce("usa", "cantiere")
async def commenta(id_: str):
    s = await _segnalazione(id_)
    dati = corpo(CommentoIn)
    vista = BCF.guid_valido(dati.vista_guid)
    if dati.vista_guid and vista not in {v["guid"] for v in _viste(s.viste)}:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La vista del commento non è della segnalazione")
    c = BimCommento(segnalazione_id=s.id, guid=str(uuid.uuid4()), testo=dati.testo, vista_guid=vista, autore=utente().username, data=adesso())
    db().add(c)
    s.modificato_da, s.aggiornato_il = utente().username, adesso()
    await AV.commentata(db(), s, c, utente())
    await db().commit()
    return _commento_out(c), HTTPStatus.CREATED


@bp.post("/segnalazioni/importa")
@_voce("usa", "cantiere")
async def importa_bcf():
    """Un .bcfzip (o .bcf) 2.1 o 3.0 nel campo `file`; sede_id e contratto_id facoltativi. Una segnalazione già presente
    (stesso GUID) si aggiorna se quella del file è più recente; i commenti e le viste nuovi si aggiungono sempre."""
    contenuto = file_caricato().read()
    collegati = {k: request.form.get(k, type=int) for k in ("sede_id", "contratto_id")}
    await _controlla_segnalazione(collegati)
    letto = await asyncio.to_thread(BCF.leggi, contenuto, impostazioni().tz)
    conti = {"create": 0, "aggiornate": 0, "invariate": 0}
    guid = [t["guid"] for t in letto["topic"]]
    presenti = {}
    for i in range(0, len(guid), 500):
        q = select(BimSegnalazione).options(undefer(BimSegnalazione.viste)).where(BimSegnalazione.ente_id == ente_id(), BimSegnalazione.guid.in_(guid[i : i + 500]))
        presenti.update({s.guid: s for s in (await db().scalars(q)).all()})
    commenti = await _commenti([s.id for s in presenti.values()])
    ids = []
    for t in letto["topic"]:
        campi = {"titolo": t["titolo"][:500], "descrizione": t["descrizione"], "tipo": (t["tipo"] or BCF.TIPO)[:100],
                 "stato": (t["stato"] or BCF.STATO)[:100], "priorita": (t["priorita"] or "")[:100] or None,
                 "assegnato_a": (t["assegnato_a"] or "")[:255] or None, "scadenza": t["scadenza"],
                 "etichette": [x[:100] for x in t["etichette"]], "extra": t["extra"] or None}  # fmt: skip
        s = presenti.get(t["guid"])
        if s is None:
            s = await _nuova_segnalazione(
                "bcf", guid=t["guid"], **campi, **{k: v for k, v in collegati.items() if v}, viste=_viste_testo(t["viste"]),
                creato_da=(t["creato_da"] or BCF.AUTORE)[:255], creato_il=t["creato_il"] or adesso(),
                modificato_da=(t["modificato_da"] or "")[:255] or None, aggiornato_il=t["modificato_il"])  # fmt: skip
            nuovi, esito = t["commenti"], "create"
        else:
            esito = "invariate"
            if automazione := (s.extra or {}).get(SE.AUTOMAZIONE):  # nel file non c'è: chi segue l'automazione resta avvisato
                campi["extra"] = {**(campi["extra"] or {}), SE.AUTOMAZIONE: automazione}
            ultima = t["modificato_il"] or t["creato_il"]
            if s.eliminato_il is not None:  # torna con il file
                s.eliminato_il, esito = None, "aggiornate"
            if ultima and ultima > (s.aggiornato_il or s.creato_il):
                _cambi(s, campi)
                s.modificato_da, s.aggiornato_il, esito = (t["modificato_da"] or BCF.AUTORE)[:255], ultima, "aggiornate"
            viste = _viste(s.viste)
            if altre := [v for v in t["viste"] if v["guid"] not in {x["guid"] for x in viste}]:
                s.viste, esito = _viste_testo([*viste, *altre]), "aggiornate"
            gia = {c.guid for c in commenti.get(s.id, [])}
            nuovi = [c for c in t["commenti"] if c["guid"] not in gia]
            if nuovi:
                esito = "aggiornate"
        for c in {c["guid"]: c for c in nuovi}.values():
            db().add(BimCommento(segnalazione_id=s.id, guid=c["guid"], testo=c["testo"], vista_guid=c["vista_guid"],
                                 autore=c["autore"][:255], data=c["data"] or s.creato_il))  # fmt: skip
        conti[esito] += 1
        ids.append(s.id)
    audit(db(), utente(), "bim_segnalazione", "importazione", "IMPORTAZIONE_BCF", {**conti, "versione": letto["versione"]})
    await db().commit()
    return {**conti, "versione": letto["versione"], "avvisi": letto["avvisi"], "segnalazioni": ids}


@bp.get("/segnalazioni/esporta")
@_voce("usa", "cantiere")
async def esporta_bcf():
    """?versione=2.1|3.0 con gli stessi filtri dell'elenco (o id=…,…)."""
    versione = request.args.get("versione") or "2.1"
    if versione not in BCF.VERSIONI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "versione: 2.1 o 3.0")
    righe = (await db().scalars(_filtra_segnalazioni().options(undefer(BimSegnalazione.viste)).order_by(BimSegnalazione.numero).limit(1001))).all()
    if len(righe) > 1000:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Più di 1000 segnalazioni: restringere la scelta")
    if not righe:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Nessuna segnalazione da esportare")
    commenti = await _commenti([s.id for s in righe])
    ids = {v for s in righe for v in s.versioni or []}
    nomi = dict((await db().execute(select(BimVersione.id, BimVersione.nome_file).where(BimVersione.id.in_(ids)))).all()) if ids else {}
    topic = []
    for s in righe:
        extra = dict(s.extra or {})
        extra.setdefault("indice", s.numero)
        if not extra.get("file") and s.versioni:
            extra["file"] = [{"nome": nomi[v], "esterno": True} for v in s.versioni if v in nomi]
        topic.append({**{k: getattr(s, k) for k in ("guid", "titolo", "descrizione", "tipo", "stato", "priorita", "assegnato_a", "scadenza",
                                                    "etichette", "creato_il", "creato_da", "modificato_da")},
                      "modificato_il": s.aggiornato_il, "extra": extra, "viste": _viste(s.viste),
                      "commenti": [{"guid": c.guid, "data": c.data, "autore": c.autore, "testo": c.testo, "vista_guid": c.vista_guid}
                                   for c in commenti.get(s.id, [])]})  # fmt: skip
    contenuto = await asyncio.to_thread(BCF.scrivi, topic, versione, ente().nome, ente_id(), impostazioni().tz)
    return allegato(contenuto, "application/octet-stream", f"segnalazioni_bcf_{versione.replace('.', '_')}.bcfzip")


# --- verifiche ------------------------------------------------------------------------------------------------


class VerificaIn(BaseModel):
    tipo: Literal[TIPI_VERIFICA]
    titolo: Titolo
    sede_id: Id | None = None
    versioni: list[str] = Field(min_length=1, max_length=MAX_VERSIONI)
    parametri: dict[str, Any] | None = None
    riepilogo: dict[str, Any] | None = None
    esiti: list[dict[str, Any]] | None = None
    riprende: str | None = None  # verifica precedente di cui tenere gli stati degli esiti


def _verifica_out(v: BimVerifica) -> dict[str, Any]:
    return {k: _iso(getattr(v, k)) for k in ("id", "tipo", "titolo", "sede_id", "versioni", "parametri", "stato", "errore", "riepilogo",
                                             "creato_da", "creato_il", "finita_il")}  # fmt: skip


async def _verifica(id_: str, esiti: bool = False) -> BimVerifica:
    q = select(BimVerifica).where(BimVerifica.id == id_, BimVerifica.ente_id == ente_id(), BimVerifica.eliminato_il.is_(None))
    v = await db().scalar(q.options(undefer(BimVerifica.esiti)) if esiti else q)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Verifica non trovata")
    return v


@bp.get("/verifiche")
@_voce("mostra", "verifica")
async def elenco_verifiche():
    """Senza i ricontrolli, e senza quelle delle matrici (hanno la loro pagina) salvo ?matrici=1."""
    q = select(BimVerifica).where(BimVerifica.ente_id == ente_id(), BimVerifica.eliminato_il.is_(None), BimVerifica.tipo != RICONTROLLO)
    if request.args.get("matrici") not in ("1", "true"):
        q = q.where(BimVerifica.id.not_in(select(BimMatriceProva.verifica_id)))
    else:  # titolo e filtri di una matrice personale li vede solo chi l'ha fatta
        q = q.where(BimVerifica.id.not_in(select(BimMatriceProva.verifica_id).join(BimMatrice, BimMatrice.id == BimMatriceProva.matrice_id).where(
            BimMatrice.condivisa.is_(False), BimMatrice.creato_da != utente().username)))  # fmt: skip
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimVerifica.sede_id == sede)
    if tipo := request.args.get("tipo"):
        q = q.where(BimVerifica.tipo == tipo)
    return [_verifica_out(v) for v in (await db().scalars(q.order_by(BimVerifica.creato_il.desc()).limit(500))).all()]


@bp.post("/verifiche")
@_voce("usa", "verifica")
async def nuova_verifica():
    """clash e confronto vanno in coda; ids e dati arrivano già eseguiti, con riepilogo ed esiti."""
    dati = corpo(VerificaIn)
    await _leggi_dati(Sede, dati.sede_id, "Sede")
    in_coda = dati.tipo in ("clash", "confronto")
    versioni = list(dict.fromkeys(dati.versioni))
    for id_ in versioni:
        await _versione(id_, pronta=in_coda)
    v = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id(), tipo=dati.tipo, titolo=dati.titolo, sede_id=dati.sede_id, versioni=versioni,
                    parametri=dati.parametri, creato_da=utente().username, creato_il=adesso())  # fmt: skip
    if dati.tipo == "clash":
        v.parametri = V.parametri_clash(dati.parametri, versioni)
        for nuova, vecchia in (v.parametri.get("cambiate_da") or {}).items():
            prima, dopo = await _versione(vecchia, pronta=True), await _versione(nuova)
            if prima.modello_id != dopo.modello_id:
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La versione precedente deve essere dello stesso modello")
    elif dati.tipo == "confronto" and len(versioni) != 2:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il confronto è fra due versioni diverse: prima quella vecchia, poi la nuova")
    precedente = await _verifica(dati.riprende, esiti=True) if dati.riprende else None
    if precedente is not None:
        if precedente.tipo != dati.tipo or precedente.stato != PRONTO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La verifica da riprendere deve essere finita e dello stesso tipo")
        v.parametri = {**(v.parametri or {}), "riprende": precedente.id}
    if not in_coda:
        if dati.esiti is None and dati.riepilogo is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Mancano riepilogo ed esiti: una verifica non eseguita non si salva")
        esiti = V.con_chiavi(dati.esiti or [])
        v.stato, v.riepilogo, v.esiti, v.finita_il = PRONTO, dati.riepilogo or {}, V.comprimi(esiti), adesso()
    else:
        v.stato = IN_CODA
    db().add(v)
    await db().flush()
    if precedente is not None and not in_coda:
        v.riepilogo = {**v.riepilogo, **await copia_stati(db(), v.id, precedente, {e["chiave"] for e in esiti})}
    audit(db(), utente(), "bim_verifica", v.id, "CREAZIONE", {"tipo": v.tipo, "titolo": v.titolo})
    await db().commit()
    return _verifica_out(v), HTTPStatus.CREATED


async def _stati(id_: str, blocca: bool = False) -> dict[str, BimEsitoStato]:
    """[blocca]: per scriverli. Chi cambia gli esiti di una verifica lo fa uno alla volta: due richieste insieme non creano due
    segnalazioni per lo stesso esito."""
    q = select(BimEsitoStato).where(BimEsitoStato.verifica_id == id_)
    if blocca:
        await db().execute(select(BimVerifica.id).where(BimVerifica.id == id_).with_for_update())
        q = q.with_for_update().execution_options(populate_existing=True)
    return {s.chiave: s for s in (await db().scalars(q)).all()}


def _esito_out(e: dict[str, Any], s: BimEsitoStato | None, versioni: list[str]) -> dict[str, Any]:
    fuori = {**e, "stato": s.stato if s else "nuovo", "nota": s.nota if s else None, "segnalazione_id": s.segnalazione_id if s else None}
    for lato in ("a", "b"):  # il servizio numera i modelli: qui anche l'id della versione
        x = e.get(lato)
        if isinstance(x, dict) and isinstance(x.get("modello"), int) and 0 <= x["modello"] < len(versioni):
            fuori[lato] = {**x, "versione": versioni[x["modello"]]}
    return fuori


@bp.get("/verifiche/<id_>")
@_voce("mostra", "verifica")
async def leggi_verifica(id_: str):
    """Con tutti gli esiti e il loro stato; ?stato= li filtra, ?pagina= e ?per_pagina= li dividono."""
    v = await _verifica(id_, esiti=True)
    stati = await _stati(v.id)
    esiti = [_esito_out(e, stati.get(e["chiave"]), v.versioni) for e in await asyncio.to_thread(V.decomprimi, v.esiti)]
    conti: dict[str, int] = {}
    for e in esiti:
        conti[e["stato"]] = conti.get(e["stato"], 0) + 1
    if stato := request.args.get("stato"):
        esiti = [e for e in esiti if e["stato"] == stato]
    totale = len(esiti)
    if (pagina := request.args.get("pagina", type=int)) is not None:
        per = min(1000, max(1, request.args.get("per_pagina", 100, type=int)))
        esiti = esiti[(max(1, pagina) - 1) * per :][:per]
    return {**_verifica_out(v), "esiti": esiti, "totale": totale, "conteggi": conti}


@bp.delete("/verifiche/<id_>")
@_voce("usa", "verifica")
async def elimina_verifica(id_: str):
    v = await _verifica(id_)
    v.eliminato_il = adesso()
    audit(db(), utente(), "bim_verifica", v.id, "ELIMINAZIONE", {"titolo": v.titolo})
    await db().commit()
    return nessun_contenuto()


class EsitoIn(BaseModel):
    stato: Literal[STATI_ESITO]
    nota: Annotated[Testo, Field(max_length=5000)] | None = None


async def _esiti_scelti(v: BimVerifica, chiavi: list[str]) -> dict[str, dict]:
    tutti = {e["chiave"]: e for e in await asyncio.to_thread(V.decomprimi, v.esiti)}
    if mancano := [c for c in chiavi if c not in tutti]:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"Esito non trovato: {mancano[0]}")
    return {c: tutti[c] for c in chiavi}


@bp.put("/verifiche/<id_>/esiti/<chiave>")
@_voce("usa", "verifica")
async def stato_esito(id_: str, chiave: str):
    v = await _verifica(id_, esiti=True)
    esito = (await _esiti_scelti(v, [chiave]))[chiave]
    dati = corpo(EsitoIn)
    s = (await _stati(v.id, blocca=True)).get(chiave)
    if s is None:
        s = BimEsitoStato(verifica_id=v.id, chiave=chiave)
        db().add(s)
    s.stato, s.modificato_da = dati.stato, utente().username
    if "nota" in dati.model_fields_set:
        s.nota = dati.nota or None
    await db().commit()
    return _esito_out(esito, s, v.versioni)


class GruppoEsitiIn(BaseModel):
    titolo: Titolo
    chiavi: list[str] = Field(min_length=1, max_length=5000)


class ChiaviIn(BaseModel):
    """Una segnalazione per ognuna delle [chiavi] oppure una per ognuno dei [gruppi]."""

    chiavi: list[str] = Field(default_factory=list, max_length=200)
    gruppi: list[GruppoEsitiIn] = Field(default_factory=list, max_length=200)
    contratto_id: Id | None = None
    assegnato_a: Annotated[Testo, Field(max_length=255)] | None = None
    priorita: Annotated[Testo, Field(max_length=100)] | None = None


@bp.post("/verifiche/<id_>/segnalazioni")
@_voce("usa", "verifica")
async def segnala_esiti(id_: str):
    """Una segnalazione per esito (o per gruppo di interferenze), con la vista BCF sugli elementi. Un esito già segnalato non si
    ripete; tutti gli esiti di un gruppo restano legati alla sua segnalazione."""
    dati = corpo(ChiaviIn)
    if bool(dati.chiavi) == bool(dati.gruppi):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare chiavi oppure gruppi")
    v = await _verifica(id_, esiti=True)
    await _leggi_dati(Contratto, dati.contratto_id, "Contratto")
    if dati.gruppi and v.tipo != "clash":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Si raggruppano solo le interferenze")
    gruppi = [(g.titolo, list(dict.fromkeys(g.chiavi))) for g in dati.gruppi] or [(None, [c]) for c in dict.fromkeys(dati.chiavi)]
    scelti = await _esiti_scelti(v, list(dict.fromkeys(c for _, chiavi in gruppi for c in chiavi)))
    stati = await _stati(v.id, blocca=True)
    create, presenti = [], []
    for titolo, chiavi in gruppi:
        libere = []
        for chiave in chiavi:
            s = stati.get(chiave)
            if s is not None and s.segnalazione_id:
                presenti.append({"chiave": chiave, "id": s.segnalazione_id})
            else:
                libere.append(chiave)
        if not libere:
            continue
        esiti = [scelti[c] for c in libere]
        campi = V.segnalazione(esiti[0], v.tipo, v.titolo) if titolo is None else C.segnalazione_gruppo(titolo, esiti, v.titolo)
        nuova = await _nuova_segnalazione(
            v.tipo if v.tipo in ("clash", "ids") else "utente", **{**campi, "viste": _viste_testo(campi["viste"])}, sede_id=v.sede_id,
            contratto_id=dati.contratto_id, assegnato_a=dati.assegnato_a, priorita=dati.priorita, versioni=v.versioni, etichette=[v.titolo[:100]])  # fmt: skip
        for chiave in libere:
            if (s := stati.get(chiave)) is None:
                s = stati[chiave] = BimEsitoStato(verifica_id=v.id, chiave=chiave, stato="nuovo")
                db().add(s)
            s.segnalazione_id, s.modificato_da = nuova.id, utente().username
        create.append({"chiave": libere[0], "id": nuova.id, "numero": nuova.numero, **({} if titolo is None else {"titolo": titolo, "chiavi": libere})})
    audit(db(), utente(), "bim_verifica", v.id, "SEGNALAZIONI", {"create": len(create)})
    await db().commit()
    return {"create": create, "gia_presenti": presenti}, HTTPStatus.CREATED


# --- giornale dei lavori (common/bim/giornale.py: norma e scelte) -------------------------------------------------

Nota = Annotated[Testo, Field(max_length=20_000)]


class OperaiIn(BaseModel):
    impresa: Annotated[Testo, Field(max_length=255)] | None = None
    qualifica: Annotated[Testo, Field(min_length=1, max_length=255)]
    numero: int = Field(ge=1, le=9999, validation_alias=AliasChoices("numero", "n"))


class MezzoIn(BaseModel):
    impresa: Annotated[Testo, Field(max_length=255)] | None = None
    descrizione: Annotated[Testo, Field(min_length=1, max_length=255)] = Field(validation_alias=AliasChoices("descrizione", "mezzo", "tipo", "nome"))
    numero: int = Field(default=1, ge=1, le=9999, validation_alias=AliasChoices("numero", "n"))


class ElementoIn(BaseModel):
    guid: str = Field(pattern=r"^[0-9A-Za-z_$]{22}$")
    versione: str | None = Field(default=None, max_length=36)
    classe: str | None = Field(default=None, max_length=100)
    nome: str | None = Field(default=None, max_length=255)


class LavorazioneIn(BaseModel):
    testo: Annotated[Testo, Field(min_length=1, max_length=10_000)]
    luogo: Annotated[Testo, Field(max_length=255)] | None = None
    elementi: list[Annotated[ElementoIn, BeforeValidator(lambda v: {"guid": v} if isinstance(v, str) else v)]] = Field(
        default_factory=list, max_length=2000, validation_alias=AliasChoices("elementi", "riferimenti"))  # fmt: skip


class PaginaModifica(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: date | None = None
    sede_id: Id | None = None
    meteo: Annotated[Testo, Field(max_length=255)] | None = None
    temperatura_min: float | None = Field(default=None, ge=-60, le=60)
    temperatura_max: float | None = Field(default=None, ge=-60, le=60)
    operai: list[OperaiIn] = Field(default_factory=list, max_length=200)
    mezzi: list[MezzoIn] = Field(default_factory=list, max_length=200)
    lavorazioni: list[LavorazioneIn] = Field(default_factory=list, max_length=200)
    forniture: Nota | None = None
    disposizioni: Nota | None = None
    osservazioni: Nota | None = None
    annotazioni: dict[Literal[tuple(G.ANNOTAZIONI)], Nota | None] = Field(default_factory=dict)
    compilato_da: Annotated[Testo, Field(max_length=255)] | None = None
    ruolo_compilatore: Literal[tuple(G.RUOLI)] | None = None


class PaginaIn(PaginaModifica):
    contratto_id: Id
    data: date
    copia_precedente: bool = False  # operai e mezzi dell'ultima pagina, se non indicati


def _pagina_dati(dati: BaseModel) -> dict[str, Any]:
    # solo i campi mandati, ma con i valori predefiniti dentro gli elenchi (exclude_unset toglierebbe anche quelli)
    d = {k: v for k, v in dati.model_dump(exclude={"contratto_id", "copia_precedente"}).items() if k in dati.model_fields_set}
    for k in ("temperatura_min", "temperatura_max"):
        if d.get(k) is not None:
            d[k] = Decimal(str(d[k])).quantize(Decimal("0.1"))
    if "annotazioni" in d:
        d["annotazioni"] = {k: v for k, v in d["annotazioni"].items() if v} or None
    return d


def _controlla_pagina(p: BimGiornale) -> None:
    if p.data > date.today():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data non può essere futura: il giornale si compila giorno per giorno")
    if p.temperatura_min is not None and p.temperatura_max is not None and p.temperatura_min > p.temperatura_max:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La temperatura minima supera la massima")


async def _allegati(ids: list[str]) -> dict[str, list[BimGiornaleAllegato]]:
    per: dict[str, list] = {}
    if ids:
        for a in (await db().scalars(select(BimGiornaleAllegato).where(BimGiornaleAllegato.giornale_id.in_(ids), BimGiornaleAllegato.eliminato_il.is_(None))
                                     .order_by(BimGiornaleAllegato.creato_il, BimGiornaleAllegato.nome))).all():  # fmt: skip
            per.setdefault(a.giornale_id, []).append(a)
    return per


def _allegato_out(a: BimGiornaleAllegato) -> dict[str, Any]:
    return {k: _iso(getattr(a, k)) for k in ("id", "nome", "tipo", "dimensione", "sha256", "creato_da", "creato_il")}


def _pagina_out(p: BimGiornale, allegati: list | None = None) -> dict[str, Any]:
    d = {k: _iso(getattr(p, k)) for k in ("id", "contratto_id", "progressivo", *G.CAMPI, "stato", "chiuso_da", "chiuso_il", "impronta", "rettifica_di",
                                          "motivo_rettifica", "dl_nome", "dl_osservazioni", "dl_verificato_da", "dl_verificato_il", "creato_da",
                                          "creato_il", "modificato_da", "aggiornato_il")}  # fmt: skip
    for k in ("operai", "mezzi", "lavorazioni"):
        d[k] = d[k] or []
    d["annotazioni"] = d["annotazioni"] or {}
    d["da_verificare_dl"] = p.stato == CHIUSO and p.ruolo_compilatore in G.DELEGATI and p.dl_verificato_il is None
    d["allegati"] = [_allegato_out(a) for a in allegati or []]
    return d


async def _pagina(id_: str, blocca: bool = False, bozza: bool = False) -> BimGiornale:
    """[blocca]: la riga resta bloccata fino al commit, così una pagina non cambia mentre qualcuno la chiude."""
    q = select(BimGiornale).where(BimGiornale.id == id_, BimGiornale.ente_id == ente_id())
    p = await db().scalar(q.with_for_update() if blocca else q)
    if p is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pagina del giornale non trovata")
    if bozza and p.stato != BOZZA:
        raise ErroreApi(HTTPStatus.CONFLICT, "La pagina è chiusa e non si cambia: aggiungere una rettifica")
    return p


async def _pagina_intera(p: BimGiornale) -> dict[str, Any]:
    allegati = (await _allegati([p.id])).get(p.id, [])
    d = _pagina_out(p, allegati)
    d["segnalazioni"] = (await GS.di_pagine(db(), ente_id(), [p.id])).get(p.id, [])
    altre = select(BimGiornale.id, BimGiornale.progressivo, BimGiornale.stato)
    d["rettifiche"] = [{"id": i, "progressivo": n, "stato": s} for i, n, s in (await db().execute(
        altre.where(BimGiornale.rettifica_di == p.id, BimGiornale.ente_id == ente_id()).order_by(BimGiornale.progressivo))).all()]  # fmt: skip
    if p.stato == CHIUSO:
        d["integra"] = G.impronta(p, allegati) == p.impronta
    else:
        ultima = await db().scalar(select(func.max(BimGiornale.data)).where(BimGiornale.ente_id == ente_id(), BimGiornale.contratto_id == p.contratto_id,
                                                                            BimGiornale.progressivo < p.progressivo))  # fmt: skip
        d["avvisi"], d["da_completare"] = G.avvisi(p, ultima), G.da_completare(p)
    return d


async def _crea_pagina(p: BimGiornale) -> None:
    try:
        await _aggiungi_numerata(p, "progressivo", BimGiornale.ente_id == ente_id(), BimGiornale.contratto_id == p.contratto_id)
    except IntegrityError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, f"C'è già la pagina del {p.data:%d/%m/%Y} per questo contratto: modificarla o, se è chiusa, "
                                             "aggiungere una rettifica") from e


def _filtra_giornale():
    q = select(BimGiornale).where(BimGiornale.ente_id == ente_id())
    for campo in ("contratto_id", "sede_id"):
        if (n := request.args.get(campo, type=int)) is not None:
            q = q.where(getattr(BimGiornale, campo) == n)
    try:
        if dal := request.args.get("dal"):
            q = q.where(BimGiornale.data >= date.fromisoformat(dal))
        if al := request.args.get("al"):
            q = q.where(BimGiornale.data <= date.fromisoformat(al))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "dal, al: date AAAA-MM-GG") from e
    return q


@bp.get("/giornale")
@_voce("mostra", "cantiere")
async def elenco_giornale():
    righe = (await db().scalars(_filtra_giornale().order_by(BimGiornale.contratto_id, BimGiornale.progressivo.desc()).limit(2000))).all()
    allegati = await _allegati([p.id for p in righe])
    return [_pagina_out(p, allegati.get(p.id)) for p in righe]


async def _ultima_pagina(contratto_id: int, prima_di: date | None = None) -> BimGiornale | None:
    q = select(BimGiornale).where(BimGiornale.ente_id == ente_id(), BimGiornale.contratto_id == contratto_id)
    if prima_di is not None:
        q = q.where(BimGiornale.data < prima_di)
    return await db().scalar(q.order_by(BimGiornale.data.desc(), BimGiornale.progressivo.desc()).limit(1))


@bp.get("/giornale/proposta")
@_voce("mostra", "cantiere")
async def proposta_giornale():
    """?contratto_id=&data=: operai e mezzi del giorno prima (dell'ultima pagina), da confermare."""

    class Q(BaseModel):
        contratto_id: Id
        data: date = Field(default_factory=date.today)

    q = parametri(Q)
    return G.proposta(await _ultima_pagina(q.contratto_id, q.data))


@bp.post("/giornale")
@_voce("usa", "cantiere")
async def nuova_pagina():
    dati = corpo(PaginaIn)
    await _leggi_dati(Contratto, dati.contratto_id, "Contratto")
    await _leggi_dati(Sede, dati.sede_id, "Sede")
    campi = _pagina_dati(dati)
    if dati.copia_precedente:
        proposta = G.proposta(await _ultima_pagina(dati.contratto_id, dati.data))
        for k in ("operai", "mezzi", "compilato_da", "ruolo_compilatore", "sede_id"):
            if k not in campi and proposta[k]:
                campi[k] = proposta[k]
    p = BimGiornale(id=str(uuid.uuid4()), ente_id=ente_id(), contratto_id=dati.contratto_id, giorno=f"{dati.contratto_id}|{dati.data}", stato=BOZZA,
                    creato_da=utente().username, creato_il=adesso(), **campi)  # fmt: skip
    _controlla_pagina(p)
    await _crea_pagina(p)
    audit(db(), utente(), "bim_giornale", p.id, "CREAZIONE", {"contratto_id": p.contratto_id, "progressivo": p.progressivo, "data": str(p.data)})
    await db().commit()
    return await _pagina_intera(p), HTTPStatus.CREATED


@bp.get("/giornale/<id_>")
@_voce("mostra", "cantiere")
async def leggi_pagina(id_: str):
    return await _pagina_intera(await _pagina(id_))


@bp.patch("/giornale/<id_>")
@_voce("usa", "cantiere")
async def modifica_pagina(id_: str):
    dati = corpo(PaginaModifica)
    p = await _pagina(id_, blocca=True, bozza=True)
    await _leggi_dati(Sede, dati.sede_id, "Sede")
    campi = _pagina_dati(dati)
    if "data" in campi:
        if campi["data"] is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data è obbligatoria")
        if p.rettifica_di and campi["data"] != p.data:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La rettifica ha la data della pagina che corregge")
    _cambi(p, campi)
    _controlla_pagina(p)
    if not p.rettifica_di:
        p.giorno = f"{p.contratto_id}|{p.data}"
    p.modificato_da, p.aggiornato_il = utente().username, adesso()
    try:
        await db().flush()
    except IntegrityError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "C'è già una pagina per quel giorno in questo contratto") from e
    audit(db(), utente(), "bim_giornale", p.id, "MODIFICA", {"campi": sorted(campi)})
    await db().commit()
    return await _pagina_intera(p)


@bp.post("/giornale/<id_>/chiudi")
@_voce("usa", "cantiere")
async def chiudi_pagina(id_: str):
    """Da qui la pagina non cambia più. Non è una firma digitale (art. 12, c. 1: la firma è sul documento)."""
    p = await _pagina(id_, blocca=True, bozza=True)
    if mancano := G.da_completare(p):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Per chiudere la pagina mancano: {'; '.join(mancano)}")
    p.stato, p.chiuso_da, p.chiuso_il = CHIUSO, utente().username, adesso()
    p.impronta = G.impronta(p, (await _allegati([p.id])).get(p.id, []))
    audit(db(), utente(), "bim_giornale", p.id, "CHIUSURA", {"progressivo": p.progressivo, "impronta": p.impronta})
    await db().commit()
    return await _pagina_intera(p)


class RettificaIn(BaseModel):
    motivo: Annotated[Testo, Field(min_length=3, max_length=5000)]


@bp.post("/giornale/<id_>/rettifica")
@_voce("usa", "cantiere")
async def rettifica_pagina(id_: str):
    """Pagina nuova in bozza, con il contenuto di quella chiusa da correggere e il motivo; l'originale resta."""
    dati = corpo(RettificaIn)
    originale = await _pagina(id_, blocca=True)
    if originale.stato != CHIUSO:
        raise ErroreApi(HTTPStatus.CONFLICT, "La pagina è ancora in bozza: si può modificare direttamente")
    aperta = await db().scalar(select(BimGiornale.progressivo).where(BimGiornale.rettifica_di == originale.id, BimGiornale.stato == BOZZA).limit(1))
    if aperta is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"C'è già una rettifica in bozza (pagina n. {aperta}): completarla")
    p = BimGiornale(id=str(uuid.uuid4()), ente_id=ente_id(), contratto_id=originale.contratto_id, stato=BOZZA, rettifica_di=originale.id,
                    motivo_rettifica=dati.motivo, creato_da=utente().username, creato_il=adesso(),
                    **{k: getattr(originale, k) for k in G.CAMPI})  # fmt: skip
    await _crea_pagina(p)
    audit(db(), utente(), "bim_giornale", p.id, "RETTIFICA", {"di": originale.progressivo, "progressivo": p.progressivo, "motivo": dati.motivo})
    await db().commit()
    return await _pagina_intera(p), HTTPStatus.CREATED


class VerificaDlIn(BaseModel):
    nome: Annotated[Testo, Field(min_length=1, max_length=255)]  # il direttore dei lavori
    osservazioni: Nota | None = None


@bp.post("/giornale/<id_>/verifica-dl")
@_voce("usa", "cantiere")
async def verifica_dl(id_: str):
    """Art. 12, c. 4: il direttore dei lavori che ha delegato verifica le annotazioni e aggiunge, una volta sola e di
    seguito, le sue osservazioni. Il contenuto della pagina non cambia."""
    dati = corpo(VerificaDlIn)
    p = await _pagina(id_, blocca=True)
    if p.stato != CHIUSO or p.ruolo_compilatore not in G.DELEGATI:
        raise ErroreApi(HTTPStatus.CONFLICT, "La verifica riguarda le pagine chiuse compilate da un delegato del direttore dei lavori")
    if p.dl_verificato_il is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "La pagina è già stata verificata")
    p.dl_nome, p.dl_osservazioni, p.dl_verificato_da, p.dl_verificato_il = dati.nome, dati.osservazioni or None, utente().username, adesso()
    audit(db(), utente(), "bim_giornale", p.id, "VERIFICA_DL", {"progressivo": p.progressivo})
    await db().commit()
    return await _pagina_intera(p)


@bp.post("/giornale/<id_>/allegati")
@_voce("usa", "cantiere")
async def nuovo_allegato(id_: str):
    file = file_caricato()
    nome = PurePosixPath((file.filename or "").replace("\\", "/")).name[-255:]
    estensione = Path(nome).suffix.lower()
    if estensione not in ALLEGATI:
        raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"Formato non ammesso: {', '.join(x[1:] for x in ALLEGATI)}")
    p = await _pagina(id_, blocca=True, bozza=True)
    base = await _base(True)
    percorso, dimensione, sha = await asyncio.to_thread(
        A.salva_allegato, base, p.contratto_id, p.id, estensione, file.stream, impostazioni().upload_max_mb * 1024 * 1024)  # fmt: skip
    a = BimGiornaleAllegato(giornale_id=p.id, nome=nome, tipo=ALLEGATI[estensione], dimensione=dimensione, sha256=sha, percorso=percorso,
                            creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(a)
    await db().commit()
    return _allegato_out(a), HTTPStatus.CREATED


async def _allegato(id_: str, allegato_id: str, bozza: bool = False) -> tuple[BimGiornale, BimGiornaleAllegato]:
    p = await _pagina(id_, blocca=bozza, bozza=bozza)
    a = await db().get(BimGiornaleAllegato, allegato_id)
    if a is None or a.giornale_id != p.id or a.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Allegato non trovato")
    return p, a


@bp.get("/giornale/<id_>/allegati/<allegato_id>")
@_voce("mostra", "cantiere")
async def scarica_allegato(id_: str, allegato_id: str):
    _, a = await _allegato(id_, allegato_id)
    base = await _base()
    percorso = await asyncio.to_thread(A.dentro, base, a.percorso)
    if not await asyncio.to_thread(percorso.is_file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file dell'allegato non è più nell'archivio")
    r = send_file(percorso, mimetype=a.tipo, as_attachment=a.tipo not in IN_LINEA, download_name=a.nome, conditional=True, etag=a.sha256)
    r.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@bp.delete("/giornale/<id_>/allegati/<allegato_id>")
@_voce("usa", "cantiere")
async def elimina_allegato(id_: str, allegato_id: str):
    _, a = await _allegato(id_, allegato_id, bozza=True)
    a.eliminato_il = adesso()
    await db().commit()
    return nessun_contenuto()


# --- dal giornale a una segnalazione (common/bim/giornale_segnalazioni.py) ------------------------------------------


@bp.get("/giornale/<id_>/segnalazioni/proposta")
@_voce("usa", "cantiere")
async def proposta_segnalazione(id_: str):
    """?parte=lavorazioni&riga=0 | disposizioni | osservazioni | annotazioni.<chiave> | allegato&allegato_id=: la segnalazione già
    compilata, da confermare. Non scrive nulla. Vale anche per le pagine chiuse."""
    p = await _pagina(id_)
    allegati = (await _allegati([p.id])).get(p.id, [])
    r = GS.proposta(p, allegati, request.args.get("parte") or "", request.args.get("riga", type=int), request.args.get("allegato_id"))
    c = (await _righe(Contratto, {p.contratto_id})).get(p.contratto_id)
    sede = (await _righe(Sede, {p.sede_id} if p.sede_id else set())).get(p.sede_id)
    if r["versioni"]:  # una versione tolta dopo non impedisce di segnalare
        r["versioni"] = list((await db().scalars(select(BimVersione.id).where(BimVersione.id.in_(r["versioni"]), BimVersione.ente_id == ente_id())
                                                 .order_by(BimVersione.id))).all())  # fmt: skip
    return {**r, "data": _iso(p.data), "progressivo": p.progressivo, "contratto": (c.codice or c.titolo) if c else None,
            "sede": {"id": sede.id, "codice": sede.codice, "nome": sede.denominazione} if sede else None}  # fmt: skip


class SegnalazioneGiornaleIn(SegnalazioneIn):
    parte: str = Field(max_length=40)
    riga: int | None = Field(default=None, ge=0)
    allegato_id: str | None = Field(default=None, max_length=36)
    foto: list[str] = Field(default_factory=list, max_length=100)  # allegati della pagina da collegare


@bp.post("/giornale/<id_>/segnalazioni")
@_voce("usa", "cantiere")
async def segnala_dal_giornale(id_: str):
    """Contratto e giorno sono quelli della pagina; la sede è quella della pagina o, se non ne ha una, quella mandata."""
    dati = corpo(SegnalazioneGiornaleIn)
    # la pagina si blocca: in una bozza la riga non cambia mentre si crea la segnalazione, ed è la riga scelta
    p = await _pagina(id_, blocca=True)
    allegati = {a.id: a for a in (await _allegati([p.id])).get(p.id, [])}
    riga = GS.proposta(p, list(allegati.values()), dati.parte, dati.riga, dati.allegato_id)
    if any(f not in allegati for f in dati.foto):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una foto scelta non è più nella pagina")
    campi = dati.model_dump(exclude={"parte", "riga", "allegato_id", "foto"})
    campi |= {"contratto_id": p.contratto_id, "sede_id": p.sede_id or dati.sede_id}
    await _controlla_segnalazione(campi)
    campi["viste"] = _viste_testo([BCF.normalizza_vista(v) for v in campi["viste"]])
    s = await _nuova_segnalazione(GS.ORIGINE, **campi)
    db().add(GS.BimGiornaleSegnalazione(id=str(uuid.uuid4()), ente_id=ente_id(), giornale_id=p.id, segnalazione_id=s.id, parte=riga["parte"], riga=riga["riga"],
                                        allegato_id=riga["allegato_id"], testo=riga["testo"], creato_da=utente().username, creato_il=adesso()))  # fmt: skip
    for f in dict.fromkeys(dati.foto):  # lo stesso file, senza copiarlo: gli allegati del giornale non si cancellano mai dal disco
        a = allegati[f]
        db().add(BimSegnalazioneDocumento(id=str(uuid.uuid4()), segnalazione_id=s.id, origine="allegato", nome=a.nome, tipo=a.tipo, dimensione=a.dimensione,
                                          sha256=a.sha256, percorso=a.percorso, creato_da=utente().username, creato_il=adesso()))  # fmt: skip
    audit(db(), utente(), "bim_segnalazione", s.id, "CREAZIONE", {"numero": s.numero, "titolo": s.titolo, "giornale": p.id, "pagina": p.progressivo, "parte": dati.parte})
    await db().commit()
    return await _segnalazione_intera(s), HTTPStatus.CREATED


@bp.get("/giornale/esporta")
@_voce("usa", "cantiere")
async def esporta_giornale():
    """PDF o DOCX delle pagine del contratto in ordine di numero, bozze comprese (segnate) salvo solo_chiuse=1. Con segnalazioni=1 anche
    numero e stato delle segnalazioni nate da ogni pagina."""
    formato = request.args.get("formato", "pdf")
    if formato not in ("pdf", "docx"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "formato: pdf o docx")
    contratto = await _leggi_dati(Contratto, request.args.get("contratto_id", type=int), "Contratto")
    if contratto is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare contratto_id")
    q = _filtra_giornale()
    if request.args.get("solo_chiuse") in ("1", "true"):
        q = q.where(BimGiornale.stato == CHIUSO)
    pagine = (await db().scalars(q.order_by(BimGiornale.progressivo).limit(MAX_PAGINE + 1))).all()
    if not pagine:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Nessuna pagina nel periodo scelto")
    if len(pagine) > MAX_PAGINE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Più di {MAX_PAGINE} pagine: scegliere un periodo più breve")
    allegati = await _allegati([p.id for p in pagine])
    numeri = dict((await db().execute(select(BimGiornale.id, BimGiornale.progressivo).where(
        BimGiornale.id.in_([p.rettifica_di for p in pagine if p.rettifica_di])))).all())  # fmt: skip
    nate = await GS.di_pagine(db(), ente_id(), [p.id for p in pagine]) if request.args.get("segnalazioni") in ("1", "true") else None
    sezioni = G.sezioni([(p, allegati.get(p.id, []), numeri.get(p.rettifica_di)) for p in pagine], nate)
    codice = contratto.codice or str(contratto.id)
    html = html_relazione("Giornale dei lavori", f"{ente().nome} – contratto {codice}: {contratto.titolo} – {G.NORMA}", sezioni)
    try:
        contenuto = await risorse().documenti.converti(html.encode(), "giornale.html", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    mime = "application/pdf" if formato == "pdf" else ALLEGATI[".docx"]
    return allegato(contenuto, mime, f"giornale_lavori_{re.sub(r'[^A-Za-z0-9_-]', '_', codice)}.{formato}")


# --- configurazione ------------------------------------------------------------------------------------------------


class ImpostazioniIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversioni_parallele: int | None = Field(default=None, ge=1, le=4)
    dimensione_massima_mb: int | None = Field(default=None, ge=1, le=10_240)
    ore_caricamenti: int | None = Field(default=None, ge=1, le=168)
    avviso_aggiornamenti: bool | None = None


async def _servizio() -> dict[str, Any]:
    cliente = crea_cliente(impostazioni())
    dati: dict[str, Any] = {"configurato": cliente.configurato, "raggiungibile": False, "errore": None, "componenti": {}}
    if not cliente.configurato:
        dati["errore"] = "Servizio BIM non configurato (BIM_URL)"
        return dati
    try:
        v = await cliente.versione()
        dati.update(raggiungibile=True, versione=v.get("servizio"), node=v.get("node"), componenti=v.get("componenti") or {})
    except ErroreBim as e:
        dati["errore"] = str(e)
    finally:
        await cliente.close()
    return dati


@bp.get("/configurazione")
@_voce("mostra", "configurazione")
async def configurazione():
    base = await percorsi.percorso_ente(db(), ente_id(), "bim")
    coda = dict((await db().execute(select(BimVersione.stato, func.count()).where(BimVersione.ente_id == ente_id())
                                    .group_by(BimVersione.stato))).all())  # fmt: skip
    return {"impostazioni": await impostazioni_ente(db(), ente_id()), "predefinite": IMPOSTAZIONI, "servizio": await _servizio(),
            "percorsi": await asyncio.to_thread(A.stato_cartella, percorsi.radice(), base),
            "conversioni": {s: coda.get(s, 0) for s in (IN_CODA, IN_CORSO, PRONTO, ERRORE)}}  # fmt: skip


@bp.put("/configurazione")
@_voce("usa", "configurazione")
async def salva_configurazione():
    dati = corpo(ImpostazioniIn).model_dump(exclude_none=True)
    riga = await db().get(BimImpostazioni, ente_id(), with_for_update=True)
    if riga is None:
        riga = BimImpostazioni(ente_id=ente_id(), dati={})
        db().add(riga)
    riga.dati, riga.modificato_da = {**(riga.dati or {}), **dati}, utente().username
    audit(db(), utente(), "bim_impostazioni", ente_id(), "MODIFICA", dati)
    await db().commit()
    return {"impostazioni": await impostazioni_ente(db(), ente_id())}


def _aggiornamenti():
    """Modulo dell'installazione: se manca la voce funziona lo stesso."""
    try:
        return importlib.import_module("common.bim.aggiornamenti")
    except ModuleNotFoundError as e:
        if e.name != "common.bim.aggiornamenti":
            raise
        return None


@bp.get("/configurazione/aggiornamenti")
@_voce("mostra", "configurazione")
async def stato_aggiornamenti():
    modulo = _aggiornamenti()
    if modulo is None:
        return {"disponibile": False, "errore": "Controllo degli aggiornamenti non installato"}
    return await modulo.stato(db())


@bp.post("/configurazione/aggiornamenti/controlla")
@_voce("usa", "configurazione")
async def controlla_aggiornamenti():
    modulo = _aggiornamenti()
    if modulo is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Controllo degli aggiornamenti non installato")
    return await modulo.controlla(db())
