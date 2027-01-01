"""Computi: lettura da PDF. Tutto sotto /api/v1/contabilita/computi-pdf (progettazione/aura_computi_documenti.md).

    GET  ""                       letture del contratto (o senza contratto)
    POST ""                       carica un PDF (`file`, `contratto_id`, `ordine_id`): un PDF breve con testo si legge subito, gli altri nel worker
    GET  /<id>                    stato, voci lette, conti rifatti e segnalazioni
    PUT  /<id>                    le voci corrette e il totale scritto nel PDF; 409 se un altro ha salvato
    GET  /<id>/pagina/<n>         la pagina in PNG, da guardare accanto alle voci
    GET  /<id>/originale, /<id>/esporta?formato=xlsx|ods|csv|xpwe
    POST /<id>/bozza, /<id>/archivia   il risultato confermato diventa un computo in preparazione o un file di Computi e SAL
    DELETE /<id>

Lettura e conti sono in common/contabilita/computo_pdf.py, senza modelli di IA. Se il totale non coincide con quello del PDF o restano voci
dubbie, la conferma vuole `accetta`: lo scarto resta scritto nelle note del computo."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import computi_documenti as CD
import contabilita_lavori as L
from auth.gruppi import richiede_voce
from computi_documenti import NON_VALIDO, SCHEDA
from deps import audit, db, ente_id, impostazioni, notifica, risorse, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from web import ErroreApi, allegato, allegato_foglio, corpo, nessun_contenuto

from common import archivio, coda
from common.contabilita import computo_bozza as B
from common.contabilita import computo_pdf as C
from common.contabilita import computo_pdf_lavoro as J
from common.contabilita import computo_pdf_pagine as G
from common.contabilita import controlli as K
from common.contabilita import prospetti as P
from common.contabilita.certificati import per_json
from common.contabilita.modelli import COMPUTO, TIPI_FILE, BozzaComputo, FileXpwe, VocePrezzario
from common.contabilita.modelli_documenti import ERRORE, IN_CODA, PRONTO, ComputoPdf
from common.contabilita.numeri import ZERO, d, testo
from common.contabilita.prezzari_lettura import chiave, um_confronto
from common.contabilita.xpwe import LISTINO, scrivi

bp = Blueprint("computi_pdf", __name__, url_prefix="/api/v1/contabilita/computi-pdf")
Testo = str | None


class MisuraIn(BaseModel):
    descrizione: Testo = Field(None, max_length=500)
    parti: Testo = Field(None, max_length=200)
    lunghezza: Testo = Field(None, max_length=200)
    larghezza: Testo = Field(None, max_length=200)
    altezza: Testo = Field(None, max_length=200)
    quantita: Testo = Field(None, max_length=30)
    detrazione: bool = False
    pagina: int | None = None
    y0: float | None = None
    y1: float | None = None
    solo_quantita: bool = False
    certezza: float | None = None


class VoceIn(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    numero: Testo = Field(None, max_length=20)
    codice: Testo = Field(None, max_length=80)
    descrizione: Testo = Field(None, max_length=20000)
    um: Testo = Field(None, max_length=30)
    categoria: Testo = Field(None, max_length=255)
    quantita: Testo = Field(None, max_length=30)
    prezzo: Testo = Field(None, max_length=30)
    importo: Testo = Field(None, max_length=30)
    misure: list[MisuraIn] = Field(default_factory=list, max_length=B.MAX_MISURE)
    parziali: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    pagina: int = 1
    pagina_fine: int | None = None
    y0: float = 0
    y1: float = 0
    certezza: float = 100
    controllata: bool = False


class Salva(BaseModel):
    versione: int
    totale_pdf: Testo = Field(None, max_length=30)
    voci: list[VoceIn] = Field(max_length=C.MAX_VOCI)


class Conferma(BaseModel):
    versione: int
    titolo: str = Field(min_length=1, max_length=255)
    accetta: bool = False


class ConfermaBozza(Conferma):
    prezzario_id: str
    oggetto: Testo = Field(None, max_length=1000)


class ConfermaFile(Conferma):
    tipo: str = COMPUTO
    data_documento: date | None = None


async def _riga(id_: str, scrivi_: bool = False) -> ComputoPdf:
    return await CD.riga(ComputoPdf, id_, "PDF", scrivi=scrivi_)


def _breve(r: ComputoPdf) -> dict[str, Any]:
    return {"id": r.id, "nome_file": r.nome_file, "contratto_id": r.contratto_id, "ordine_id": r.ordine_id, "stato": r.stato, "pagine": r.pagine, "lette": r.lette,
            "messaggio": r.messaggio, "versione": r.versione, "tipo": (r.dati or {}).get("tipo"), "numero_voci": len((r.dati or {}).get("voci") or []),
            "totale_pdf": (r.dati or {}).get("totale_pdf"), "creato_da": r.creato_da, "caricato_il": r.created_at.isoformat() if r.created_at else None,
            "esito_tipo": r.esito_tipo, "esito_id": r.esito_id}  # fmt: skip


async def _verificata(dati: dict[str, Any]) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(C.verifica, dati)
    except C.PdfNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


async def _intera(r: ComputoPdf) -> dict[str, Any]:
    if r.stato != PRONTO or not r.dati:
        return _breve(r)
    x = r.dati
    return {**_breve(r), "colonne": x.get("colonne"), "scansioni": x.get("scansioni"), "avvisi": x.get("avvisi") or [], "voci": x["voci"], "totali": x.get("totali") or [],
            "verifica": await _verificata(x)}  # fmt: skip


@bp.get("")
@richiede_voce(SCHEDA, "mostra")
async def elenco():
    contratto_id = request.args.get("contratto_id", type=int)
    righe = (await db().scalars(select(ComputoPdf).where(*CD.di_chi(ComputoPdf, contratto_id, request.args.get("ordine_id"))).order_by(ComputoPdf.created_at.desc()).limit(200))).all()
    return {"pdf": [_breve(r) for r in righe]}


@bp.post("")
@richiede_voce(SCHEDA, "usa")
async def carica():
    contenuto, nome = CD.caricato((".pdf",), "un file PDF")
    contratto_id = request.form.get("contratto_id", type=int)
    a = await L.ambito(contratto_id, request.form.get("ordine_id")) if contratto_id is not None else None
    try:
        pagine, scansioni = await asyncio.to_thread(G.esame, contenuto)
    except C.PdfNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    if pagine > G.MAX_PAGINE:
        raise ErroreApi(NON_VALIDO, f"Il PDF ha {pagine} pagine: al massimo {G.MAX_PAGINE}. Dividilo")
    arch = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    r = ComputoPdf(ente_id=ente_id(), contratto_id=a.contratto.id if a else None, ordine_id=a.ordine_id if a else None, nome_file=nome, percorso=arch.percorso, sha256=arch.sha256,
                   dimensione=arch.dimensione, stato=IN_CODA, pagine=pagine, creato_da=utente().username)  # fmt: skip
    db().add(r)
    await db().flush()
    audit(db(), utente(), "contab_computi_pdf", r.id, "CARICATO", {"nome": nome, "contratto_id": r.contratto_id, "pagine": pagine, "scansioni": scansioni})
    id_ = r.id
    await db().commit()
    if pagine <= J.SUBITO and not scansioni:
        await J.esegui(risorse().sessionmaker, impostazioni().archivio_dir, id_, passo=30)
    else:
        await notifica(coda.ARCHIVI, {"computo_pdf_id": id_})
    r = await _riga(id_)
    await db().refresh(r)
    return await _intera(r), HTTPStatus.CREATED if r.stato in (PRONTO, ERRORE) else HTTPStatus.ACCEPTED


@bp.get("/<pdf_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi(pdf_id: str):
    return await _intera(await _riga(pdf_id))


def _numero(v: str | None, dove: str) -> str | None:
    try:
        return testo(d(v))
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{dove}: {e}") from e


def _pulite(voci: list[VoceIn]) -> list[dict[str, Any]]:
    fuori, visti = [], set()
    for n, v in enumerate(voci, 1):
        nome = f"Voce {v.numero or v.codice or n}"
        if v.id in visti:
            raise ErroreApi(NON_VALIDO, f"{nome}: identificativo ripetuto")
        visti.add(v.id)
        x = v.model_dump()
        x |= {k: (x[k] or "").strip() for k in ("numero", "codice", "descrizione", "um", "categoria")}
        x |= {k: _numero(x[k], f"{nome}, {C.CAMPI[k].lower()}") for k in ("quantita", "prezzo", "importo")}
        x["pagina_fine"] = max(v.pagina_fine or v.pagina, v.pagina)
        for i, m in enumerate(x["misure"], 1):
            m |= {k: (m[k] or "").strip().replace(",", ".") for k in C.FATTORI}
            m["descrizione"] = (m["descrizione"] or "").strip()
            m["quantita"] = _numero(m["quantita"], f"{nome}, riga {i}")
        fuori.append(x)
    return fuori


@bp.put("/<pdf_id>")
@richiede_voce(SCHEDA, "usa")
async def salva(pdf_id: str):
    """Salva le voci corrette e rifà i conti. Le righe del PDF che servono ai controlli (riporti e totali stampati) restano quelle lette."""
    r, m = await _riga(pdf_id, True), corpo(Salva)
    if r.stato != PRONTO:
        raise ErroreApi(HTTPStatus.CONFLICT, "La lettura del PDF non è finita")
    dati = {**r.dati, "voci": await asyncio.to_thread(_pulite, m.voci), "totale_pdf": _numero(m.totale_pdf, "Totale del PDF")}
    await _verificata(dati)
    fatto = await db().execute(update(ComputoPdf).where(ComputoPdf.id == r.id, ComputoPdf.versione == m.versione).values(
        dati=dati, versione=m.versione + 1, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not fatto.rowcount:
        raise CD.conflitto("Il computo letto")
    audit(db(), utente(), "contab_computi_pdf", r.id, "MODIFICATO", {"voci": len(dati["voci"])})
    await db().commit()
    await db().refresh(r)
    return await _intera(r)


async def _originale(r: ComputoPdf) -> bytes:
    try:
        return await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, r.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e


@bp.get("/<pdf_id>/pagina/<int:numero>")
@richiede_voce(SCHEDA, "mostra")
async def pagina(pdf_id: str, numero: int):
    contenuto = await _originale(await _riga(pdf_id))
    try:
        immagine = await asyncio.to_thread(G.immagine, contenuto, numero)
    except C.PdfNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    if immagine is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pagina non trovata")
    risposta = allegato(immagine, "image/png", f"pagina_{numero}.png", in_linea=True)
    risposta.headers["Cache-Control"] = "private, max-age=3600"
    return risposta


@bp.get("/<pdf_id>/originale")
@richiede_voce(SCHEDA, "usa")
async def originale(pdf_id: str):
    r = await _riga(pdf_id)
    return allegato(await _originale(r), "application/pdf", L.nome_sicuro(r.nome_file))


def _pronto(r: ComputoPdf) -> dict[str, Any]:
    if r.stato != PRONTO or not (r.dati or {}).get("voci"):
        raise ErroreApi(HTTPStatus.CONFLICT, "Il PDF non ha voci lette")
    return r.dati


async def _documento(dati: dict[str, Any], esito: dict[str, Any], oggetto: str):
    """Il documento XPWE delle voci lette, con i decimali delle quantità stampate."""
    voci, _ = C.per_bozza(dati, esito)
    try:
        return await asyncio.to_thread(B.documento, {"voci": voci}, oggetto)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


@bp.get("/<pdf_id>/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta(pdf_id: str):
    r = await _riga(pdf_id)
    dati, base = _pronto(r), L.nome_sicuro(r.nome_file.rsplit(".", 1)[0])
    esito = await _verificata(dati)
    if request.args.get("formato") == "xpwe":
        doc = await _documento(dati, esito, r.nome_file)
        if dati["tipo"] == C.ELENCO:
            doc.tipo, doc.voci = LISTINO, []
        return allegato(await asyncio.to_thread(scrivi, doc), "application/xml", f"{base}.xpwe")
    conti = {c["id"]: c for c in esito["voci"]}
    note = C.dubbi(esito)
    righe = []
    for v in dati["voci"]:
        c = conti[v["id"]]
        righe.append([v["categoria"], v["numero"], v["codice"], v["descrizione"], v["um"], *(d(v[k]) for k in ("quantita", "prezzo", "importo")), d(c["quantita"]), d(c["importo"]),
                      v["pagina"], note.get(v["id"], "")])  # fmt: skip
    return allegato_foglio(["Categoria", "Numero", "Codice", "Descrizione", "Unità di misura", "Quantità", "Prezzo", "Importo", "Quantità ricalcolata", "Importo ricalcolato", "Pagina",
                            "Da controllare"], righe, f"{base}_voci", request.args.get("formato") or "xlsx", "Voci")  # fmt: skip


async def _da_confermare(pdf_id: str, m: Conferma) -> tuple[ComputoPdf, dict[str, Any], dict[str, Any]]:
    r = await _riga(pdf_id, True)
    dati = _pronto(r)
    if r.versione != m.versione:
        raise CD.conflitto("Il computo letto")
    esito = await _verificata(dati)
    if not m.accetta and (esito["dubbie"] or (dati["tipo"] == COMPUTO and esito["uguale"] is not True)):
        n = len(esito["dubbie"])
        voci = f" {'Resta 1 voce' if n == 1 else f'Restano {n} voci'} da controllare." if n else ""
        raise ErroreApi(NON_VALIDO, f"{esito['messaggio']}.{voci} Correggi, oppure conferma che va bene così")
    return r, dati, esito


@bp.post("/<pdf_id>/bozza")
@richiede_voce(SCHEDA, "usa")
async def in_bozza(pdf_id: str):
    """Il computo letto diventa un computo in preparazione. Il totale resta quello delle voci del PDF: vedi [C.per_bozza]."""
    from routers.contabilita_bozze import VoceIn as VoceBozza
    from routers.contabilita_bozze import _completa, _intera as bozza_intera
    from routers.contabilita_prezzari import _prezzario

    m = corpo(ConfermaBozza)
    r, dati, esito = await _da_confermare(pdf_id, m)
    p = await _prezzario(m.prezzario_id)
    if not p.numero_voci:
        raise ErroreApi(NON_VALIDO, "Il prezzario scelto non ha voci")
    chiavi = sorted({chiave(v["codice"]) for v in dati["voci"] if v["codice"]})
    trovate: dict[str, list[VocePrezzario]] = {}
    for i in range(0, len(chiavi), 500):
        for x in (await db().scalars(select(VocePrezzario).where(VocePrezzario.prezzario_id == p.id, VocePrezzario.chiave.in_(chiavi[i : i + 500])))).all():
            trovate.setdefault(x.chiave, []).append(x)
    prezzi = {(chiave(v["codice"]), d(v["prezzo"])) for v in dati["voci"]}
    for k, x in trovate.items():  # se il prezzario ha due voci con lo stesso codice, prima quella con il prezzo del PDF
        x.sort(key=lambda y: ((k, y.prezzo) not in prezzi, y.id))

    def cerca(codice: str, um: str) -> tuple[int, Decimal | None, bool] | None:
        x = trovate.get(chiave(codice))
        return (x[0].id, x[0].prezzo, um_confronto(um) == um_confronto(x[0].um)) if x else None

    voci, conti = C.per_bozza(dati, esito, cerca)
    completi = await _completa([VoceBozza.model_validate(v) for v in voci], p.id)
    try:
        doc = await asyncio.to_thread(B.documento, completi, m.oggetto)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    totale = doc.totale()
    b = BozzaComputo(ente_id=ente_id(), contratto_id=r.contratto_id, ordine_id=r.ordine_id, prezzario_id=p.id, titolo=m.titolo.strip(), oggetto=(m.oggetto or "").strip() or None,
                     dati=completi, totale=totale, versione=1, creato_da=utente().username, note=C.nota(r.nome_file, esito, totale))  # fmt: skip
    db().add(b)
    await db().flush()
    r.esito_tipo, r.esito_id = CD.BOZZA, b.id
    audit(db(), utente(), "contab_bozze", b.id, "CREATA", {"titolo": b.titolo, "da_pdf": r.id, "totale": testo(totale), "totale_pdf": esito["totale_pdf"], "accettato": m.accetta})
    await db().commit()
    await db().refresh(b)
    return {"bozza": await bozza_intera(b), "voci": conti, "nota": b.note, **_confronto(totale, esito)}, HTTPStatus.CREATED


def _confronto(totale: Decimal, esito: dict[str, Any]) -> dict[str, Any]:
    pdf = d(esito["totale_pdf"])
    return {"totale": testo(totale), "totale_pdf": esito["totale_pdf"], "differenza": testo(totale - pdf) if pdf is not None else None}


@bp.post("/<pdf_id>/archivia")
@richiede_voce(SCHEDA, "usa")
async def in_file(pdf_id: str):
    """Il computo letto diventa un file XPWE di Computi e SAL."""
    m = corpo(ConfermaFile)
    if m.tipo not in TIPI_FILE:
        raise ErroreApi(NON_VALIDO, "Tipo di file non previsto: computo, contabilita o variante")
    r, dati, esito = await _da_confermare(pdf_id, m)
    if dati["tipo"] == C.ELENCO:
        raise ErroreApi(NON_VALIDO, "È un elenco prezzi, senza quantità: scaricalo in Excel o XPWE e importalo in Prezzari, oppure fanne un computo in preparazione")
    doc = await _documento(dati, esito, m.titolo.strip())
    avvisi = K.ordina(await asyncio.to_thread(K.file, doc))
    if errori := [a for a in avvisi if a["gravita"] == K.ERRORE and a["controllo"] in ("prezzo", "quantita")]:
        raise ErroreApi(NON_VALIDO, f"Prima correggi: voce {errori[0]['voce'] or '–'}, {errori[0]['messaggio']}")
    contenuto = await asyncio.to_thread(scrivi, doc)
    nome = f"{L.nome_sicuro(m.titolo)}.xpwe"
    riepilogo = await asyncio.to_thread(P.riepilogo, doc)
    totale = riepilogo["totale"] if riepilogo["totale"] is not None else ZERO
    arch = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    f = FileXpwe(ente_id=ente_id(), contratto_id=r.contratto_id, ordine_id=r.ordine_id, tipo=m.tipo, titolo=m.titolo.strip(), nome_file=nome, percorso=arch.percorso,
                 sha256=arch.sha256, dimensione=arch.dimensione, data_documento=m.data_documento, totale=totale, riepilogo=per_json(riepilogo), avvisi=per_json(avvisi),
                 creato_da=utente().username, note=C.nota(r.nome_file, esito, totale))  # fmt: skip
    db().add(f)
    await db().flush()
    r.esito_tipo, r.esito_id = CD.FILE, f.id
    audit(db(), utente(), "contab_file", f.id, "CARICATO", {"nome": nome, "contratto_id": f.contratto_id, "da_pdf": r.id, "totale": testo(totale), "totale_pdf": esito["totale_pdf"],
                                                            "accettato": m.accetta})  # fmt: skip
    await db().commit()
    return {"file_id": f.id, "nota": f.note, **_confronto(totale, esito)}, HTTPStatus.CREATED


@bp.delete("/<pdf_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(pdf_id: str):
    r = await _riga(pdf_id, True)
    r.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_computi_pdf", r.id, "ELIMINATO", {"nome": r.nome_file})
    await db().commit()
    return nessun_contenuto()
