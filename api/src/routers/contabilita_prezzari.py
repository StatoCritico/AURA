"""AURA – Contabilità: prezzari ed elenchi prezzi (23/12/2026, progettazione/aura_contabilita.md).

I file da importare e gli XPWE da verificare arrivano a ogni richiesta (il browser li rimanda alla conferma); si archivia solo il
file di un prezzario importato. Le letture lunghe girano in un altro thread, così le altre richieste non aspettano.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from auth.gruppi import richiede_voce
from deps import audit, db, db_dati_ente, ente, ente_id, impostazioni, utente
from routers import contabilita_comune as comune
from web import ErroreApi, allegato, corpo, file_caricato
from common import archivio
from common.contabilita import analisi_prezzi as A
from common.contabilita import prezzari as P
from common.contabilita import prezzari_documenti as D
from common.contabilita import prezzari_lettura as L
from common.contabilita import prezzari_xpwe as E
from common.contabilita import xpwe as X
from common.contabilita.modelli import Adeguamento, BozzaComputo, FileXpwe, Prezzario, VocePrezzario
from common.contabilita.numeri import d, testo
from common.dati_ente.db import ha_colonna
from common.dati_ente.modelli import Contratto

bp = Blueprint("contabilita_prezzari", __name__, url_prefix="/api/v1/contabilita")
SCHEDA = "contabilita.prezzari"
LETTURA = (SCHEDA, "contabilita.revisione", "procedimento.revisione")  # Revisione prezzi sceglie prezzario e voci
V = VocePrezzario
MAX_PDF = 3000  # voci in un documento da stampare
MAX_SELEZIONE = 5000
MIME_XPWE = "application/xml"
_NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- aiuti


async def _prezzario(id_: str | None) -> Prezzario:
    p = await db().get(Prezzario, id_) if id_ else None
    if p is None or p.ente_id != ente_id() or p.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Prezzario non trovato")
    return p


async def _voce(id_: int) -> tuple[VocePrezzario, Prezzario]:
    v = await db().get(V, id_)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Voce non trovata")
    return v, await _prezzario(v.prezzario_id)


async def _usato(p: Prezzario) -> str | None:
    """Perché il prezzario non si può togliere né riscrivere: serve ai contratti e ai calcoli che lo citano."""
    s = db_dati_ente()
    codici: list[str] = []
    if s is not None and await ha_colonna(s, Contratto, "prezzario_id"):
        codici = [c or "?" for c in (await s.scalars(select(Contratto.codice).where(Contratto.prezzario_id == p.id, Contratto.valido_al.is_(None)).limit(6))).all()]
    if codici:
        return "È il prezzario dei contratti " + ", ".join(codici[:5]) + (" e altri" if len(codici) > 5 else "")
    bozza = (await db().scalars(select(BozzaComputo.titolo).where(
        BozzaComputo.ente_id == ente_id(), BozzaComputo.prezzario_id == p.id, BozzaComputo.eliminato_il.is_(None)).limit(1))).first()  # fmt: skip
    if bozza:
        return f"È il prezzario del computo in preparazione «{bozza}»"
    dati = (await db().scalars(select(Adeguamento.dati).where(Adeguamento.ente_id == ente_id(), Adeguamento.eliminato_il.is_(None)))).all()
    return "È usato in un adeguamento dei prezzi" if any((x or {}).get("prezzario_id") == p.id for x in dati) else None


def _miei():
    return select(Prezzario).where(Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None))


def _leggi_file() -> tuple[bytes, str]:
    f = file_caricato()
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File più grande di {impostazioni().upload_max_mb} MB: comprimilo in .zip")
    return contenuto, (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:255]


def _opzioni(modello: type[BaseModel]) -> Any:
    try:
        return modello.model_validate(json.loads(request.form.get("opzioni") or "{}"))
    except json.JSONDecodeError as e:
        raise ErroreApi(_NON_VALIDO, "Opzioni non valide") from e
    except ValidationError as e:
        raise ErroreApi(_NON_VALIDO, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])) from e


def _nome_file(t: str) -> str:
    return re.sub(r"[^\w.-]+", "_", t, flags=re.ASCII).strip("_.")[:80] or "prezzario"


def validita(p: Prezzario, oggi: date | None = None) -> dict[str, Any]:
    """Stato dell'edizione. Per i prezzari regionali, senza date scritte: valgono fino al 31/12 dell'anno e in via transitoria fino al
    30/6 dell'anno dopo per i progetti approvati entro quella data (d.lgs. 36/2023, all. I.14, art. 4, c. 2)."""
    oggi = oggi or date.today()
    fine = p.valido_al or (date(p.anno, 12, 31) if p.tipo == P.REGIONALE and p.anno else None)
    if p.valido_dal and oggi < p.valido_dal:
        return {"stato": "futuro", "fine": fine, "messaggio": f"In vigore dal {p.valido_dal:%d/%m/%Y}"}
    if fine is None:
        return {"stato": None, "fine": None, "messaggio": None}
    if oggi <= fine:
        return {"stato": "vigente", "fine": fine, "messaggio": f"Valido fino al {fine:%d/%m/%Y}"}
    transitorio = date(fine.year + 1, 6, 30)
    if p.tipo == P.REGIONALE and fine.month == 12 and oggi <= transitorio:
        return {"stato": "transitorio", "fine": fine, "messaggio": f"Edizione scaduta il {fine:%d/%m/%Y}: si usa in via transitoria fino al "
                f"{transitorio:%d/%m/%Y} per i progetti a base di gara approvati entro quella data (d.lgs. 36/2023, all. I.14, art. 4, c. 2)"}  # fmt: skip
    return {"stato": "scaduto", "fine": fine, "messaggio": f"Edizione scaduta il {fine:%d/%m/%Y}: per un nuovo progetto usa quella in vigore"}


def _out(p: Prezzario, contratto: str | None = None, superato: bool = False, contratti: int = 0) -> dict[str, Any]:
    return {"id": p.id, "nome": p.nome, "territorio": p.territorio, "anno": p.anno, "valido_dal": p.valido_dal, "valido_al": p.valido_al,
            "tipo": p.tipo, "contratto_id": p.contratto_id, "contratto": contratto, "fonte": p.fonte, "note": p.note, "nome_file": p.nome_file,
            "numero_voci": p.numero_voci, "aggiornato": p.updated_at, "modificabile": p.tipo != P.REGIONALE, "superato": superato, "contratti": contratti, "validita": validita(p)}  # fmt: skip


async def _codici_contratti(ids: set[int]) -> dict[int, str]:
    s = db_dati_ente()
    if s is None or not ids:
        return {}
    return dict((await s.execute(select(Contratto.id, Contratto.codice).where(Contratto.id.in_(ids)))).tuples().all())


class DatiPrezzario(BaseModel):
    nome: str = Field(min_length=1, max_length=255)
    territorio: str | None = Field(default=None, max_length=100)
    anno: int | None = Field(default=None, ge=1990, le=2100)
    valido_dal: date | None = None
    valido_al: date | None = None
    tipo: Literal["regionale", "contratto", "nuovi_prezzi", "altro"] = "regionale"
    contratto_id: int | None = None
    fonte: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=5000)


async def _applica(p: Prezzario, dati: DatiPrezzario) -> None:
    if dati.valido_dal and dati.valido_al and dati.valido_dal > dati.valido_al:
        raise ErroreApi(_NON_VALIDO, "La fine della validità viene prima dell'inizio")
    if dati.tipo in (P.CONTRATTO, P.NUOVI_PREZZI) and not dati.contratto_id:
        raise ErroreApi(_NON_VALIDO, "Scegli il contratto di questo elenco prezzi")
    if dati.contratto_id and dati.contratto_id != p.contratto_id:
        await comune.contratto(dati.contratto_id)
    for k, v in dati.model_dump().items():
        setattr(p, k, (v.strip() or None) if isinstance(v, str) else v)
    if not p.nome:
        raise ErroreApi(_NON_VALIDO, "Scrivi il nome del prezzario")


async def _salva(p: Prezzario, azione: str, dettaglio: dict[str, Any]) -> None:
    audit(db(), utente(), "prezzari", p.id, azione, dettaglio)
    await db().commit()
    await db().refresh(p)


# --------------------------------------------------------------------------- elenco e dati


@bp.get("/prezzari")
@richiede_voce(LETTURA, "mostra")
async def elenco():
    """I prezzari dell'ente, dal più recente, con quelli superati (servono ai lavori precedenti) e quanti contratti li usano.
    `contratto_id`: solo quelli generali e quelli del contratto."""
    q = _miei()
    contratto_id = request.args.get("contratto_id", type=int)
    if contratto_id:
        q = q.where((Prezzario.contratto_id == contratto_id) | Prezzario.contratto_id.is_(None))
    righe = (await db().scalars(q.order_by(Prezzario.anno.desc(), Prezzario.nome))).all()
    nomi = await _codici_contratti({p.contratto_id for p in righe if p.contratto_id})
    recente: dict[str, int] = {}
    for p in righe:
        if p.tipo == P.REGIONALE and p.territorio and p.anno and p.anno <= date.today().year:
            recente[p.territorio] = max(recente.get(p.territorio, 0), p.anno)
    s, usi = db_dati_ente(), {}
    if s is not None and await ha_colonna(s, Contratto, "prezzario_id"):
        q = select(Contratto.prezzario_id, func.count()).where(Contratto.prezzario_id.is_not(None), Contratto.valido_al.is_(None)).group_by(Contratto.prezzario_id)
        usi = dict((await s.execute(q)).tuples().all())
    return {"prezzari": [_out(p, nomi.get(p.contratto_id), p.tipo == P.REGIONALE and bool(p.anno) and p.anno < recente.get(p.territorio, 0), usi.get(p.id, 0)) for p in righe], "tipi": P.TIPI, "campi": L.CAMPI}


@bp.post("/prezzari")
@richiede_voce(SCHEDA, "usa")
async def crea():
    """Un elenco vuoto, da riempire a mano (di solito i nuovi prezzi di un contratto)."""
    p = Prezzario(ente_id=ente_id(), creato_da=utente().username, numero_voci=0)
    await _applica(p, corpo(DatiPrezzario))
    db().add(p)
    await db().flush()
    await _salva(p, "crea", {"nome": p.nome, "tipo": p.tipo})
    return _out(p), HTTPStatus.CREATED


@bp.put("/prezzari/<prezzario_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica(prezzario_id: str):
    p = await _prezzario(prezzario_id)
    await _applica(p, corpo(DatiPrezzario))
    await _salva(p, "modifica", {"nome": p.nome})
    return _out(p)


@bp.delete("/prezzari/<prezzario_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(prezzario_id: str):
    """Toglie il prezzario dagli elenchi; le voci e il file restano nel database e nell'archivio."""
    p = await _prezzario(prezzario_id)
    if motivo := await _usato(p):
        raise ErroreApi(HTTPStatus.CONFLICT, f"{motivo}: resta fra i prezzari")
    p.eliminato_il = datetime.now(timezone.utc).replace(tzinfo=None)
    await _salva(p, "elimina", {"nome": p.nome, "voci": p.numero_voci})
    return "", HTTPStatus.NO_CONTENT


@bp.get("/prezzari/<prezzario_id>/file")
@richiede_voce(SCHEDA, "usa")
async def file_originale(prezzario_id: str):
    p = await _prezzario(prezzario_id)
    if not p.percorso:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Questo prezzario non viene da un file")
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, p.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio") from e
    base, _, estensione = (p.nome_file or "prezzario").rpartition(".")
    return allegato(contenuto, "application/octet-stream", f"{_nome_file(base)}.{_nome_file(estensione)}")


@bp.get("/prezzari/<prezzario_id>/capitoli")
@richiede_voce(LETTURA, "mostra")
async def capitoli(prezzario_id: str):
    p = await _prezzario(prezzario_id)
    um = (await db().execute(select(V.um, func.count()).where(V.prezzario_id == p.id, V.um.is_not(None)).group_by(V.um).order_by(func.count().desc()))).all()
    return {"capitoli": await P.capitoli(db(), p.id), "um": [{"um": u, "voci": n} for u, n in um]}


# --------------------------------------------------------------------------- importazione


class Importazione(BaseModel):
    modo: Literal["nuovo", "aggiorna", "sostituisci"] = "nuovo"
    prezzario_id: str | None = None
    dati: DatiPrezzario | None = None
    mappa: dict[str, str | None] | None = None
    fogli: list[str] | None = Field(default=None, max_length=200)
    scala: Literal["auto", "percento", "frazione"] = "auto"
    doppi: Literal["prima", "ultima"] = "prima"
    controllato: bool = False  # l'utente ha confrontato i prezzi: serve se la lettura è incerta


def _proposta(letto: L.Prezzario, nome: str) -> dict[str, Any]:
    """Nome e anno ricavati dal titolo o dal nome del file: l'utente li conferma."""
    base = re.sub(r"[_-]+", " ", nome.rsplit(".", 1)[0]).strip()
    anni = re.findall(r"(?<!\d)(20[1-4]\d)(?!\d)", f"{letto.titolo or ''} {base}")
    return {"nome": (letto.titolo or base)[:255], "anno": int(anni[0]) if anni else None}


def _riga_anteprima(v: L.Voce) -> dict[str, Any]:
    return {"codice": v.codice, "descrizione": v.descrizione[:600], "um": v.um, "prezzo": testo(v.prezzo), "manodopera": testo(v.manodopera),
            "sicurezza": testo(v.sicurezza), "capitolo": v.capitolo}  # fmt: skip


@bp.post("/prezzari/importa")
@richiede_voce(SCHEDA, "usa")
async def importa():
    """Anteprima di un file (`file`, `opzioni` JSON); con `conferma=1` scrive il prezzario e archivia il file."""
    contenuto, nome = _leggi_file()
    o: Importazione = _opzioni(Importazione)
    mappa = {k: v for k, v in o.mappa.items() if v} if o.mappa is not None else None
    try:
        letto = await asyncio.to_thread(L.leggi, contenuto, nome, mappa, o.fogli, o.scala, o.doppi)
    except L.PrezzarioNonValido as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e
    p = await _prezzario(o.prezzario_id) if o.modo != P.NUOVO else None
    if p is not None and p.tipo == P.REGIONALE and (motivo := await _usato(p)):
        raise ErroreApi(HTTPStatus.CONFLICT, f"{motivo}: non si riscrive. Importa il file come edizione nuova")
    conteggi: dict[str, int] = {}
    for x in letto.problemi:
        conteggi[x["tipo"]] = conteggi.get(x["tipo"], 0) + 1
    esito = {
        "applicata": False, "incerto": letto.incerto, "formato": letto.formato, "voci": len(letto.voci), "proposta": _proposta(letto, nome), "avvisi": letto.avvisi[:50],
        "problemi": letto.problemi[:200], "conteggi": conteggi, "scala": letto.scala, "fogli": letto.fogli,
        "colonne": [{"titolo": c.titolo, "esempi": c.esempi, "campo": c.campo, "righe": c.piena} for c in letto.colonne],
        "esempio": [_riga_anteprima(v) for v in letto.voci[:20]], "righe_saltate": letto.righe_saltate,
    }  # fmt: skip
    if request.form.get("conferma") != "1":
        if p is not None:
            esito["differenze"] = await P.differenze(db(), p.id, letto.voci)
        return esito
    if not letto.voci:
        raise ErroreApi(_NON_VALIDO, "Nessuna voce da importare: controlla l'abbinamento delle colonne")
    if letto.incerto and not o.controllato:
        raise ErroreApi(_NON_VALIDO, "La lettura è incerta: confronta alcuni prezzi con il prezzario pubblicato e conferma")
    if p is None:
        if o.dati is None:
            raise ErroreApi(_NON_VALIDO, "Scrivi il nome del prezzario")
        p = Prezzario(ente_id=ente_id(), creato_da=utente().username, numero_voci=0)
        await _applica(p, o.dati)
        db().add(p)
        await db().flush()
    try:
        fatto = await P.importa(db(), p, letto.voci, o.modo)
    except P.ImportazioneNonValida as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    except IntegrityError as e:  # codici che il database considera uguali (accenti)
        raise ErroreApi(_NON_VALIDO, "Due codici del file sono uguali per il database (maiuscole o accenti): correggi il file") from e
    f = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    p.nome_file, p.percorso, p.sha256 = nome, f.percorso, f.sha256
    await _salva(p, "importa", {"file": nome, "modo": o.modo, **fatto})
    return {**esito, "applicata": True, "fatto": fatto, "prezzario": _out(p)}


class DaFile(BaseModel):
    file_id: str
    nome: str | None = Field(default=None, max_length=255)
    solo_usate: bool = False


@bp.get("/prezzari/file-computi")
@richiede_voce(SCHEDA, "mostra")
async def file_computi():
    """XPWE già caricati in Computi e SAL per un contratto: sorgenti dell'elenco prezzi e delle verifiche."""
    contratto_id = request.args.get("contratto_id", type=int)
    if not contratto_id:
        return {"file": []}
    await comune.contratto(contratto_id)
    righe = (await db().scalars(select(FileXpwe).where(FileXpwe.ente_id == ente_id(), FileXpwe.contratto_id == contratto_id, FileXpwe.eliminato_il.is_(None))
                                .order_by(FileXpwe.created_at.desc()))).all()  # fmt: skip
    return {"file": [{"id": f.id, "nome_file": f.nome_file, "titolo": f.titolo, "tipo": f.tipo, "totale": testo(f.totale)} for f in righe]}


async def _file_computi(id_: str) -> tuple[FileXpwe, bytes]:
    f = await db().get(FileXpwe, id_)
    if f is None or f.ente_id != ente_id() or f.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "File non trovato in Computi e SAL")
    try:
        return f, await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio") from e


async def _xpwe(contenuto: bytes) -> X.DocumentoXpwe:
    try:
        return await asyncio.to_thread(X.leggi, contenuto)
    except X.XpweNonValido as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e


@bp.post("/prezzari/da-file")
@richiede_voce(SCHEDA, "usa")
async def da_file():
    """Elenco prezzi del contratto dalle voci di un XPWE già in Computi e SAL."""
    dati = corpo(DaFile)
    f, contenuto = await _file_computi(dati.file_id)
    if not f.contratto_id:
        raise ErroreApi(_NON_VALIDO, "Il file non è collegato a un contratto")
    doc = await _xpwe(contenuto)
    if dati.solo_usate:
        usate = {v.voce_id for v in doc.voci}
        doc.elenco = [e for e in doc.elenco if e.id in usate or e.tipo or e.flags & X.SOLO_DESCRIZIONE]
    letto = L.controlla(L.da_xpwe(doc))
    if not letto.voci:
        raise ErroreApi(_NON_VALIDO, "Il file non contiene voci di elenco prezzi")
    p = Prezzario(ente_id=ente_id(), creato_da=utente().username, numero_voci=0, tipo=P.CONTRATTO, contratto_id=f.contratto_id,
                  nome=(dati.nome or "").strip() or f"Elenco prezzi da {f.titolo or f.nome_file}"[:255], fonte=f"File XPWE «{f.nome_file}»"[:500],
                  nome_file=f.nome_file, percorso=f.percorso, sha256=f.sha256)  # fmt: skip
    db().add(p)
    await db().flush()
    fatto = await P.importa(db(), p, letto.voci, P.NUOVO)
    await _salva(p, "crea_da_xpwe", {"file": f.id, **fatto})
    return {"prezzario": _out(p), "fatto": fatto, "problemi": letto.problemi[:100]}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- voci


@bp.get("/prezzari/voci")
@richiede_voce(LETTURA, "mostra")
async def cerca():
    """Ricerca: `q` parole o codice, `prezzario` (anche più d'uno), `capitolo`, `um`, `ordina`=prezzo, `da`, `n` (massimo 100)."""
    ids = [x for x in request.args.getlist("prezzario") if x]
    q = select(V).join(Prezzario, Prezzario.id == V.prezzario_id).where(Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None))
    if ids:
        q = q.where(V.prezzario_id.in_(ids))
    if c := request.args.get("capitolo"):
        q = q.where(P.nel_capitolo(c))
    if u := request.args.get("um"):
        q = q.where(V.um == u)
    n, da = min(max(request.args.get("n", 50, type=int), 1), 100), max(request.args.get("da", 0, type=int), 0)
    voci, conteggio = P.ricerca(q, request.args.get("q") or "", request.args.get("ordina") == "prezzo")
    scelte = (await db().scalars(voci.offset(da).limit(n))).all()
    per_id = {v.id: v for v in (await db().scalars(select(V).where(V.id.in_(scelte)))).all()}
    righe = [per_id[i] for i in scelte]
    nomi = {p.id: p.nome for p in (await db().scalars(_miei().where(Prezzario.id.in_({v.prezzario_id for v in righe})))).all()}
    return {"totale": await db().scalar(conteggio), "voci": [{**P.voce_out(v, False), "prezzario": nomi.get(v.prezzario_id)} for v in righe]}


@bp.get("/prezzari/voci/<int:voce_id>")
@richiede_voce(LETTURA, "mostra")
async def leggi_voce(voce_id: int):
    """La voce intera e la stessa voce (stesso codice, senza il prefisso dell'edizione) negli altri prezzari."""
    v, p = await _voce(voce_id)
    altre = (await db().execute(select(V, Prezzario).join(Prezzario, Prezzario.id == V.prezzario_id).where(
        V.chiave == v.chiave, V.id != v.id, Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None))
        .order_by(Prezzario.anno.desc(), Prezzario.nome).limit(50))).all()  # fmt: skip

    def confronto(x: VocePrezzario, y: Prezzario) -> dict[str, Any]:
        um = L.um_confronto(x.um) == L.um_confronto(v.um)
        variazione = ((v.prezzo - x.prezzo) * 100 / x.prezzo).quantize(Decimal("0.01")) if um and v.prezzo is not None and x.prezzo else None
        return {"id": x.id, "codice": x.codice, "prezzario": y.nome, "anno": y.anno, "um": x.um, "prezzo": testo(x.prezzo), "manodopera": testo(x.manodopera),
                "variazione": testo(variazione), "um_diversa": not um,
                "descrizione_diversa": L.testo_confronto(x.descrizione) != L.testo_confronto(v.descrizione)}  # fmt: skip

    return {**P.voce_out(v), "prezzario": _out(p), "altri": [confronto(x, y) for x, y in altre]}


class DatiVoce(BaseModel):
    codice: str = Field(min_length=1, max_length=80)
    descrizione: str = Field(min_length=1, max_length=20000)
    um: str | None = Field(default=None, max_length=30)
    prezzo: str | None = None
    manodopera: str | None = None
    sicurezza: str | None = None
    capitolo: str | None = Field(default=None, max_length=500)


def _numero(v: str | None, nome: str, massimo: Decimal | None = None) -> Decimal | None:
    try:
        n = d(v)
    except ValueError as e:
        raise ErroreApi(_NON_VALIDO, f"{nome}: {e}") from e
    if n is not None and (n < 0 or n > (massimo or Decimal(10) ** 9)):
        raise ErroreApi(_NON_VALIDO, f"{nome}: valore fuori misura")
    return n


async def _scrivi_voce(p: Prezzario, v: VocePrezzario, dati: DatiVoce) -> None:
    if p.tipo == P.REGIONALE:
        raise ErroreApi(HTTPStatus.CONFLICT, "Le voci di un prezzario regionale non si modificano: crea un elenco del contratto o di nuovi prezzi")
    codice = " ".join(dati.codice.split())
    if not codice or not dati.descrizione.strip():
        raise ErroreApi(_NON_VALIDO, "Servono il codice e la descrizione")
    if await db().scalar(select(V.id).where(V.prezzario_id == p.id, func.lower(V.codice) == codice.lower(), V.id != (v.id or 0))):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il codice «{codice}» c'è già in questo elenco")
    v.codice, v.chiave, v.descrizione = codice, L.chiave(codice), dati.descrizione.strip()
    v.um, v.capitolo = (dati.um or "").strip() or None, (dati.capitolo or "").strip() or None
    v.prezzo = _numero(dati.prezzo, "Prezzo")
    v.manodopera, v.sicurezza = _numero(dati.manodopera, "Manodopera", Decimal(100)), _numero(dati.sicurezza, "Sicurezza", Decimal(100))


async def _nuova_voce(p: Prezzario) -> VocePrezzario:
    ordine = await db().scalar(select(func.max(V.ordine)).where(V.prezzario_id == p.id))
    return VocePrezzario(prezzario_id=p.id, ordine=0 if ordine is None else ordine + 1)


@bp.post("/prezzari/<prezzario_id>/voci")
@richiede_voce(SCHEDA, "usa")
async def aggiungi_voce(prezzario_id: str):
    p = await _prezzario(prezzario_id)
    v = await _nuova_voce(p)
    await _scrivi_voce(p, v, corpo(DatiVoce))
    db().add(v)
    await P.conta_voci(db(), p)
    await _salva(p, "aggiungi_voce", {"codice": v.codice})
    return P.voce_out(v), HTTPStatus.CREATED


@bp.put("/prezzari/voci/<int:voce_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica_voce(voce_id: int):
    v, p = await _voce(voce_id)
    if v.analisi:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il prezzo viene da un'analisi: modifica l'analisi")
    await _scrivi_voce(p, v, corpo(DatiVoce))
    await _salva(p, "modifica_voce", {"codice": v.codice})
    return P.voce_out(v)


@bp.delete("/prezzari/voci/<int:voce_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_voce(voce_id: int):
    v, p = await _voce(voce_id)
    if p.tipo == P.REGIONALE:
        raise ErroreApi(HTTPStatus.CONFLICT, "Le voci di un prezzario regionale non si tolgono")
    tolta = P.voce_out(v)
    await db().delete(v)
    await P.conta_voci(db(), p)
    await _salva(p, "elimina_voce", tolta)  # nel registro resta la voce intera
    return "", HTTPStatus.NO_CONTENT


# --------------------------------------------------------------------------- esportazione


class Esportazione(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=MAX_SELEZIONE)
    titolo: str = Field(default="Voci scelte", max_length=255)


async def _file_voci(voci: list[VocePrezzario], titolo: str, dati: list[tuple[str, Any]], formato: str):
    if not voci:
        raise ErroreApi(_NON_VALIDO, "Nessuna voce da esportare")
    nome = _nome_file(titolo)
    if formato == "xpwe":
        return allegato(await asyncio.to_thread(E.esporta, voci, titolo, ente().nome), MIME_XPWE, f"{nome}.xpwe")
    if formato == "csv":
        return allegato(await asyncio.to_thread(D.voci_csv, voci), "text/csv; charset=utf-8", f"{nome}.csv")
    if formato == "xlsx":
        return allegato(await asyncio.to_thread(D.voci_xlsx, voci), comune.D.FORMATI["xlsx"], f"{nome}.xlsx")
    if len(voci) > MAX_PDF:
        raise ErroreApi(_NON_VALIDO, f"Un documento da stampare può avere {MAX_PDF} voci (qui sono {len(voci)}): scegli un capitolo, oppure XPWE, Excel o CSV")
    return await comune.rispondi(D.elenco(voci, titolo, dati, comune.intestazione()), nome)


def _formato() -> str:
    f = (request.args.get("formato") or "xpwe").lower()
    if f not in ("xpwe", "xlsx", "csv", "pdf"):
        raise ErroreApi(_NON_VALIDO, "Formato non previsto: xpwe, xlsx, csv o pdf")
    return f


async def _registra(id_: str, azione: str, dettaglio: dict[str, Any]) -> None:
    audit(db(), utente(), "prezzari", id_, azione, dettaglio)
    await db().commit()


@bp.post("/prezzari/voci/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_selezione():
    """Le voci scelte, nell'ordine di scelta."""
    dati, formato = corpo(Esportazione), _formato()
    righe = {v.id: v for v in (await db().scalars(select(V).join(Prezzario, Prezzario.id == V.prezzario_id).where(
        V.id.in_(dati.ids), Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None)))).all()}  # fmt: skip
    voci = [righe[i] for i in dict.fromkeys(dati.ids) if i in righe]
    codici = [v.codice.casefold() for v in voci]
    if formato == "xpwe" and len(set(codici)) < len(codici):
        doppi = sorted({v.codice for v in voci if codici.count(v.codice.casefold()) > 1})
        raise ErroreApi(_NON_VALIDO, f"Codici scelti da più prezzari: {', '.join(doppi[:5])}. In un XPWE ogni codice compare una volta: tienine uno")
    for v in voci:
        db().sync_session.expunge(v)  # si leggono in un altro thread
    await _registra("voci", "esporta", {"voci": len(voci), "formato": formato})
    return await _file_voci(voci, dati.titolo.strip() or "Voci scelte", [("Voci", len(voci))], formato)


@bp.get("/prezzari/<prezzario_id>/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_prezzario(prezzario_id: str):
    """Tutto il prezzario o un `capitolo`: in XPWE si apre in PriMus come listino."""
    p, formato, capitolo = await _prezzario(prezzario_id), _formato(), request.args.get("capitolo")
    q = select(V).where(V.prezzario_id == p.id)
    if capitolo:
        q = q.where(P.nel_capitolo(capitolo))
    voci = list((await db().scalars(q.order_by(V.ordine, V.id))).all())
    for v in voci:
        db().sync_session.expunge(v)  # si leggono in un altro thread
    titolo, fonte = p.nome + (f" - {capitolo.split(L.SEPARATORE)[-1]}" if capitolo else ""), p.fonte
    await _registra(p.id, "esporta", {"voci": len(voci), "formato": formato, "capitolo": capitolo})
    return await _file_voci(voci, titolo, [("Fonte", fonte or "–"), ("Voci", len(voci))], formato)


# --------------------------------------------------------------------------- confronto fra prezzari


async def _confronto() -> tuple[P.Confronto, Prezzario, Prezzario]:
    prima, dopo = await _prezzario(request.args.get("prima")), await _prezzario(request.args.get("dopo"))
    if prima.id == dopo.id:
        raise ErroreApi(_NON_VALIDO, "Scegli due prezzari diversi")
    return await P.confronta(db(), prima.id, dopo.id), prima, dopo


@bp.get("/prezzari/confronto")
@richiede_voce(SCHEDA, "mostra")
async def confronto():
    """`prima`, `dopo`: prezzari; `stato` e `q` filtrano le righe; `da`, `n`."""
    c, prima, dopo = await _confronto()
    righe = P.filtra(c, request.args.get("stato"), request.args.get("q"))
    n, da = min(max(request.args.get("n", 50, type=int), 1), 200), max(request.args.get("da", 0, type=int), 0)
    pagina = righe[da : da + n]
    testi = await P.descrizioni(db(), [x.id for r in pagina for x in (r.prima, r.dopo) if x is not None])

    def lato(x: Any) -> dict[str, Any] | None:
        return None if x is None else {"id": x.id, "codice": x.codice, "um": x.um, "prezzo": testo(x.prezzo), "descrizione": testi[x.id][0]}

    return {"prima": _out(prima), "dopo": _out(dopo), "conteggi": c.conteggi, "media": testo(c.media), "capitoli": c.capitoli, "totale": len(righe),
            "righe": [{"stato": r.stato, "variazione": testo(r.variazione), "um_diversa": r.um_diversa, "descrizione_diversa": r.descrizione_diversa,
                       "prima": lato(r.prima), "dopo": lato(r.dopo)} for r in pagina]}  # fmt: skip


@bp.get("/prezzari/confronto/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_confronto():
    c, prima, dopo = await _confronto()
    righe = P.filtra(c, request.args.get("stato"), request.args.get("q"))
    if request.args.get("formato") != "xlsx" and len(righe) > MAX_PDF:
        raise ErroreApi(_NON_VALIDO, f"Un documento da stampare può avere {MAX_PDF} righe (qui sono {len(righe)}): filtra il confronto o usa Excel")
    testi = await P.descrizioni(db(), [(r.dopo or r.prima).id for r in righe])
    return await comune.rispondi(D.confronto(righe, testi, c, prima, dopo, comune.intestazione()), "confronto_prezzari")


# --------------------------------------------------------------------------- XPWE contro prezzario


class Esame(BaseModel):
    prezzario_id: str
    file_id: str | None = None  # XPWE già in Computi e SAL, al posto del file caricato
    solo_usate: bool = True


class Aggiorna(Esame):
    scelte: dict[int, bool] = Field(default_factory=dict, max_length=100_000)
    prezzi: bool = True
    descrizioni: bool = False
    codici: bool = False


class SalvaNuovi(Esame):
    destinazione_id: str
    ids: list[int] | None = Field(default=None, max_length=20_000)


async def _esamina(o: Esame) -> tuple[X.DocumentoXpwe, list[E.RigaEsame], Prezzario, str]:
    p = await _prezzario(o.prezzario_id)
    if o.file_id:
        f, contenuto = await _file_computi(o.file_id)
        nome = f.nome_file
    else:
        contenuto, nome = _leggi_file()
    doc = await _xpwe(contenuto)
    indice = await P.indice(db(), p.id, E.codici(doc))
    # un listino non ha voci di computo: si esamina tutto l'elenco
    return doc, E.esamina(doc, indice, o.solo_usate and bool(doc.voci)), p, nome


@bp.post("/prezzari/xpwe/esame")
@richiede_voce(SCHEDA, "mostra")
async def esame():
    """Confronta un XPWE (`file` o `file_id` nelle `opzioni`) con un prezzario, voce per voce."""
    doc, righe, p, nome = await _esamina(_opzioni(Esame))
    return {"file": nome, "prezzario": _out(p), "riepilogo": E.riepilogo(doc, righe), "righe": [E.riga_out(r) for r in righe]}


@bp.post("/prezzari/xpwe/aggiorna")
@richiede_voce(SCHEDA, "usa")
async def aggiorna_xpwe():
    """XPWE nuovo con i prezzi (e i testi, se richiesto) del prezzario per le voci scelte. Il file di partenza non cambia."""
    o: Aggiorna = _opzioni(Aggiorna)
    if not (o.prezzi or o.descrizioni or o.codici):
        raise ErroreApi(_NON_VALIDO, "Scegli che cosa aggiornare: prezzi, descrizioni o codici")
    doc, righe, p, nome = await _esamina(o)
    a = E.aggiorna(doc, righe, o.scelte, o.prezzi, o.descrizioni, o.codici)
    if not (a.prezzi or a.descrizioni or a.codici):
        raise ErroreApi(HTTPStatus.CONFLICT, "Con queste scelte non cambia nulla: il file sarebbe uguale all'originale")
    await _registra(p.id, "aggiorna_xpwe", {"file": nome, "prezzi": a.prezzi, "descrizioni": a.descrizioni, "codici": a.codici,
                                            "totale_prima": testo(a.totale_prima), "totale_dopo": testo(a.totale_dopo)})  # fmt: skip
    return allegato(a.contenuto, MIME_XPWE, f"{_nome_file(nome.rsplit('.', 1)[0])}_aggiornato.xpwe")


@bp.post("/prezzari/xpwe/rapporto")
@richiede_voce(SCHEDA, "usa")
async def rapporto():
    """Rapporto della verifica con l'elenco dei nuovi prezzi, in PDF o Excel (`formato`)."""
    doc, righe, p, nome = await _esamina(_opzioni(Esame))
    documenti = D.rapporto(righe, E.riepilogo(doc, righe), nome, p, comune.intestazione())
    return await comune.rispondi(documenti, f"verifica_{_nome_file(nome.rsplit('.', 1)[0])}")


@bp.post("/prezzari/xpwe/nuovi")
@richiede_voce(SCHEDA, "usa")
async def salva_nuovi():
    """Le voci del file che non sono nel prezzario, in un elenco di nuovi prezzi."""
    o: SalvaNuovi = _opzioni(SalvaNuovi)
    destinazione = await _prezzario(o.destinazione_id)
    if destinazione.tipo == P.REGIONALE:
        raise ErroreApi(HTTPStatus.CONFLICT, "I nuovi prezzi non si aggiungono a un prezzario regionale")
    _, righe, _, nome = await _esamina(o)
    voci = E.voci_assenti(righe, set(o.ids) if o.ids is not None else None)
    presenti = {c.casefold() for c in (await db().scalars(select(V.codice).where(V.prezzario_id == destinazione.id))).all()}
    nuove = [v for v in voci if v.codice.casefold() not in presenti]  # quelle già nell'elenco (magari con l'analisi) restano come sono
    if not nuove:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessuna voce da aggiungere: sono già nell'elenco o non hanno un codice")
    fatto = await P.importa(db(), destinazione, nuove, P.AGGIORNA)
    await _salva(destinazione, "nuovi_prezzi_da_xpwe", {"file": nome, **fatto})
    return {"aggiunte": fatto["nuove"], "gia_presenti": len(voci) - len(nuove), "prezzario_id": destinazione.id}


# --------------------------------------------------------------------------- analisi di un nuovo prezzo


class RigaAnalisi(BaseModel):
    tipo: Literal["manodopera", "materiali", "noli", "trasporti"]
    codice: str | None = Field(default=None, max_length=80)
    descrizione: str = Field(min_length=1, max_length=2000)
    um: str = Field(default="", max_length=30)
    quantita: str
    prezzo: str
    fonte: str | None = Field(default=None, max_length=300)


class Analisi(BaseModel):
    righe: list[RigaAnalisi] = Field(max_length=200)
    spese_percento: str | None = None
    utile_percento: str | None = None
    decimali: int = Field(default=2, ge=0, le=5)
    di_sicurezza: bool = False
    motivazione: str | None = Field(default=None, max_length=3000)
    fonte_percentuali: str | None = Field(default=None, max_length=500)


class SalvaAnalisi(Analisi):
    prezzario_id: str
    voce_id: int | None = None
    codice: str = Field(min_length=1, max_length=80)
    descrizione: str = Field(min_length=1, max_length=20000)
    um: str = Field(min_length=1, max_length=30)
    capitolo: str | None = Field(default=None, max_length=500)


def _calcola(a: Analisi) -> tuple[dict[str, Any], list[A.Riga]]:
    righe = []
    for n, r in enumerate(a.righe, 1):
        q, p = _numero(r.quantita, f"Riga {n}, quantità"), _numero(r.prezzo, f"Riga {n}, prezzo")
        if q is None or p is None:
            raise ErroreApi(_NON_VALIDO, f"Riga {n}: servono la quantità e il prezzo")
        righe.append(A.Riga(r.tipo, r.descrizione.strip(), r.um.strip(), q, p, (r.codice or "").strip(), (r.fonte or "").strip()))
    spese, utile = _numero(a.spese_percento, "Spese generali", Decimal(100)), _numero(a.utile_percento, "Utile", Decimal(100))
    try:
        return A.calcola(righe, spese, utile, a.decimali, a.di_sicurezza), righe
    except A.AnalisiNonValida as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e


def _calcolo_out(c: dict[str, Any], righe: list[A.Riga]) -> dict[str, Any]:
    out = {k: testo(v) if isinstance(v, Decimal) else v for k, v in c.items()}
    return {**out, "parti": {k: testo(v) for k, v in c["parti"].items()}, "importi": [testo(r.importo) for r in righe]}


@bp.get("/prezzari/analisi/parametri")
@richiede_voce(SCHEDA, "mostra")
async def parametri_analisi():
    """Percentuali di partenza: utile 10%; spese generali dell'ultima analisi del contratto, altrimenti 16%."""
    contratto_id, ultima = request.args.get("contratto_id", type=int), None
    if contratto_id:
        ultima = await db().scalar(select(V.analisi).join(Prezzario, Prezzario.id == V.prezzario_id).where(
            Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None), Prezzario.contratto_id == contratto_id, V.analisi.is_not(None))
            .order_by(V.id.desc()).limit(1))  # fmt: skip
    return {"spese_percento": (ultima or {}).get("spese_percento") or testo(A.SPESE_PREDEFINITE), "utile_percento": testo(A.UTILE), "spese_minime": testo(A.SPESE_MINIME),
            "spese_massime": testo(A.SPESE_MASSIME), "fonte": A.FONTE, "fonte_nuovi_prezzi": A.FONTE_NUOVI_PREZZI, "tipi": A.TIPI}  # fmt: skip


@bp.post("/prezzari/analisi/calcola")
@richiede_voce(SCHEDA, "mostra")
async def calcola_analisi():
    return _calcolo_out(*_calcola(corpo(Analisi)))


@bp.post("/prezzari/analisi")
@richiede_voce(SCHEDA, "usa")
async def salva_analisi():
    """Salva il prezzo con la sua analisi in un elenco del contratto (nuovo, o `voce_id` da correggere)."""
    dati = corpo(SalvaAnalisi)
    p = await _prezzario(dati.prezzario_id)
    c, righe = _calcola(dati)
    if dati.voce_id:
        v, suo = await _voce(dati.voce_id)
        if suo.id != p.id:
            raise ErroreApi(_NON_VALIDO, "La voce è in un altro elenco")
    else:
        v = await _nuova_voce(p)
    await _scrivi_voce(p, v, DatiVoce(codice=dati.codice, descrizione=dati.descrizione, um=dati.um, prezzo=testo(c["prezzo"]),
                                      manodopera=testo(min(c["manodopera"], Decimal(100))), sicurezza="100" if dati.di_sicurezza else None,
                                      capitolo=dati.capitolo))  # fmt: skip
    v.materiali, v.attrezzature = min(c["materiali"], Decimal(100)), min(c["attrezzature"], Decimal(100))
    v.analisi = {
        "righe": [{"tipo": r.tipo, "codice": r.codice, "descrizione": r.descrizione, "um": r.um, "quantita": testo(r.quantita), "prezzo": testo(r.prezzo),
                   "fonte": r.fonte} for r in righe],
        "spese_percento": testo(c["spese_percento"]), "utile_percento": testo(c["utile_percento"]), "decimali": dati.decimali, "di_sicurezza": dati.di_sicurezza,
        "motivazione": dati.motivazione, "fonte_percentuali": dati.fonte_percentuali, "autore": utente().username, "data": date.today().isoformat(),
    }  # fmt: skip
    if v.id is None:
        db().add(v)
    await P.conta_voci(db(), p)
    await _salva(p, "analisi_prezzo", {"codice": v.codice, "prezzo": testo(v.prezzo)})
    return {**P.voce_out(v), "calcolo": _calcolo_out(c, righe)}, HTTPStatus.OK if dati.voce_id else HTTPStatus.CREATED


@bp.get("/prezzari/voci/<int:voce_id>/analisi/documento")
@richiede_voce(SCHEDA, "usa")
async def documento_analisi(voce_id: int):
    v, p = await _voce(voce_id)
    if not v.analisi:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Questa voce non ha un'analisi")
    righe = E.righe_analisi(v.analisi)
    c = A.calcola(righe, d(v.analisi["spese_percento"]), d(v.analisi["utile_percento"]), v.analisi.get("decimali", 2), bool(v.analisi.get("di_sicurezza")))
    dati: list[tuple[str, Any]] = []
    if p.contratto_id:
        k = await comune.contratto(p.contratto_id)
        cig, cup = await comune.codici_contratto(k)
        dati = [("Contratto", " – ".join(x for x in (k.codice, k.titolo) if x))]
        dati += [("CIG", ", ".join(cig))] if cig else []
        dati += [("CUP", ", ".join(cup))] if cup else []
    return await comune.rispondi(D.analisi(v, c, righe, dati, comune.intestazione()), f"analisi_{_nome_file(v.codice)}")
