"""Procedimento → Esecuzione → Cronoprogramma (31/12/2026, progettazione/aura_esecuzione_cronoprogramma.md). Tutto sotto
/api/v1/esecuzione/cronoprogramma.

    GET  /<contratto_id>                          versioni, termini del contratto, tipi
    POST /<contratto_id>/versioni                 versione nuova, vuota o copiata (`da`)
    POST /<contratto_id>/importa                  Excel, LibreOffice, CSV o XML di MS Project: anteprima; con `conferma=1` crea la versione
    GET  /<contratto_id>/computi                  file e bozze di computo da cui proporre le attività
    GET, PUT, DELETE /versioni/<id>               una versione con le attività calcolate
    POST /versioni/<id>/vigente                   la rende vigente: quella di prima diventa superata
    POST /versioni/<id>/attivita                  attività nuova; PUT, DELETE /attivita/<id>; POST /attivita/<id>/sposta
    POST /versioni/<id>/computo                   attività dalle categorie di un computo: anteprima; con `conferma` le aggiunge
    GET, POST /versioni/<id>/spostamento          attività non finite spostate dopo una sospensione o una proroga: anteprima e versione nuova
    GET  /versioni/<id>/economia                  curva prevista, SAL, scostamento, pagamenti per mese e per anno
    GET  /versioni/<id>/esporta?formato=          pdf, xml, xlsx, ods, csv; GET /modello il foglio da compilare
    GET, POST /versioni/<id>/documento            il cronoprogramma firmato, nella cartella del contratto

«Mostra» legge tutti i contratti; «Usa» scrive, e solo sui contratti visibili all'utente, come nelle altre schede di Procedimento. Ogni modifica
rifà le date di tutte le attività; `versione` evita che due persone si sovrascrivano (409)."""

from __future__ import annotations

import asyncio
import mimetypes
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import permesso, richiede_voce, verifica_voce
from deps import audit, db, db_dati, db_dati_ente, ente_id, impostazioni, utente
from flask import Blueprint, request
from flask import g as contesto
from pydantic import BaseModel, Field
from routers.contabilita_comune import contratto as leggi_contratto
from routers.contabilita_comune import intestazione
from sqlalchemy import func, select, update
from web import ErroreApi, allegato, allegato_foglio, corpo, nessun_contenuto

from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common.contabilita import computo_bozza as B
from common.contabilita import prospetti as P
from common.contabilita.avanzamento import avanzamento
from common.contabilita.modelli import COMPUTO, VARIANTE, BozzaComputo, FileXpwe, Sal
from common.contabilita.norme import GIORNI_PAGAMENTO
from common.contabilita.numeri import ZERO, cent, d, euro, somma, testo
from common.dati_ente.modelli import Contratto
from common.esecuzione import cronoprogramma as C
from common.esecuzione import cronoprogramma_economia as E
from common.esecuzione import cronoprogramma_file as F
from common.esecuzione import cronoprogramma_pdf as PDF
from common.esecuzione import termini as T
from common.esecuzione.cronoprogramma import Attivita, CronoprogrammaNonValido
from common.esecuzione.modelli_cronoprogramma import AGGIORNATO, PREPARAZIONE, STATI, SUPERATO, TIPI, VIGENTE, AttivitaCronoprogramma, Cronoprogramma
from common.models import nuovo_id
from common.patrimonio import fogli

bp = Blueprint("esecuzione_cronoprogramma", __name__, url_prefix="/api/v1/esecuzione/cronoprogramma")

NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
FASE = "48"  # 48_Esecuzione
ESTENSIONI = ("pdf", "p7m", "docx", "odt", "xlsx", "ods", "xml", "mpp")
CAMPI_RIGA = ("padre_id", "ordine", "codice", "nome", "durata", "vincolo", "fissa", "cardine", "importo", "avanzamento", "inizio", "fine", "margine", "critica")
Numero = str | int | float | None


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _k: "procedimento.esecuzione")


def _prova(funzione: Callable, *a, **k):
    try:
        return funzione(*a, **k)
    except CronoprogrammaNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


async def _visibile(contratto_id: int) -> bool:
    if "permessi_cronoprogramma" not in contesto:  # una volta per richiesta
        contesto.permessi_cronoprogramma = await rd.permessi(db(), db_dati_ente(), utente(), ente_id())
    return contesto.permessi_cronoprogramma.contratto_visibile(str(contratto_id))


async def _contratto(contratto_id: int, *, scrivi: bool = False):
    c = await leggi_contratto(contratto_id)
    if scrivi and not await _visibile(contratto_id):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi modificare solo il cronoprogramma dei tuoi contratti")
    return c


async def _versione(id_: str, *, scrivi: bool = False) -> Cronoprogramma:
    v = await db().get(Cronoprogramma, id_)
    if v is None or v.ente_id != ente_id() or v.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Cronoprogramma non trovato")
    await _contratto(v.contratto_id, scrivi=scrivi)
    if scrivi and v.stato == SUPERATO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa versione è superata e non si modifica più: creane una nuova copiandola")
    return v


async def _dell_attivita(id_: str) -> Cronoprogramma:
    padre = await db().scalar(select(AttivitaCronoprogramma.cronoprogramma_id).where(AttivitaCronoprogramma.id == id_))
    if padre is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Attività non trovata: forse un collega l'ha tolta")
    return await _versione(padre, scrivi=True)


def _iso(v: Any) -> str | None:
    return v.isoformat() if v else None


# --------------------------------------------------------------------------- uscita


def _breve(v: Cronoprogramma) -> dict[str, Any]:
    return {"id": v.id, "contratto_id": v.contratto_id, "numero": v.numero, "nome": v.nome, "tipo": v.tipo, "tipo_nome": TIPI.get(v.tipo, v.tipo), "stato": v.stato,
            "stato_nome": STATI.get(v.stato, v.stato), "inizio": _iso(v.inizio), "data": _iso(v.data), "atto": v.atto, "giorni_termini": v.giorni_termini,
            "documento": v.documento.rsplit("/", 1)[-1] if v.documento else None, "versione": v.versione, "note": v.note, "vigente_dal": _iso(v.vigente_dal),
            "creato_da": v.creato_da, "modificato_il": _iso(v.updated_at)}  # fmt: skip


def _attivita(elenco: list[Attivita]) -> list[dict[str, Any]]:
    codici = {a.id: a.codice for a in elenco}
    return [{"id": a.id, "codice": a.codice, "nome": a.nome, "livello": a.livello, "gruppo": a.gruppo, "padre_id": a.padre_id, "inizio": _iso(a.inizio), "fine": _iso(a.fine),
             "durata": 0 if a.cardine else a.durata, "importo": testo(a.importo), "avanzamento": testo(cent(a.avanzamento)), "predecessori": C.scrivi_legami(a.predecessori, codici),
             "cardine": a.cardine, "fissa": a.fissa, "vincolo": _iso(a.vincolo), "margine": a.margine, "critica": a.critica} for a in elenco]  # fmt: skip


def _termini(t: T.Termini) -> dict[str, Any]:
    return {"consegna": _iso(t.consegna), "durata_giorni": t.durata_giorni, "giorni_sospensione": t.giorni_sospensione, "giorni_proroga": t.giorni_proroga,
            "sospeso_dal": _iso(t.sospeso_dal), "scadenza": _iso(t.scadenza), "ultimazione": _iso(t.ultimazione), "avvisi": t.avvisi}  # fmt: skip


async def _leggi_termini(contratto_id: int) -> T.Termini:
    return await T.termini(db(), ente_id(), str(contratto_id))


def _it(g: date) -> str:
    return f"{g:%d/%m/%Y}"


def _avvisi(e: C.Esito, t: T.Termini, importo: Decimal | None) -> list[str]:
    out = [x.messaggio for x in e.violati[:20]]
    if e.senza_durata:
        out.append("Un'attività non ha la durata: la fine dei lavori è incompleta" if e.senza_durata == 1 else f"{e.senza_durata} attività non hanno la durata: la fine dei lavori è incompleta")
    if t.scadenza and e.fine and e.fine > t.scadenza:
        g = (e.fine - t.scadenza).days
        out.append(f"Il cronoprogramma finisce il {_it(e.fine)}, {'un giorno' if g == 1 else f'{g} giorni'} dopo il termine contrattuale del {_it(t.scadenza)}")
    if e.importo is not None and importo is not None and abs(e.importo - importo) >= 1:
        out.append(f"Le attività sommano {euro(e.importo)} €, il contratto vale {euro(importo)} €: per il confronto con i SAL gli importi devono essere netti e con la sicurezza")
    return out


async def _intera(v: Cronoprogramma, messaggi: list[str] | None = None) -> dict[str, Any]:
    att = await C.leggi_attivita(db(), v.id)
    e = await asyncio.to_thread(_prova, C.calcola, att, v.inizio)
    t, a = await _leggi_termini(v.contratto_id), await L.ambito(v.contratto_id, None)
    return {**_breve(v), "attivita": _attivita(e.attivita), "dal": _iso(e.inizio), "al": _iso(e.fine), "durata": e.durata, "importo": testo(e.importo), "avanzamento": testo(e.avanzamento),
            "importo_contratto": testo(a.importo), "avvisi": _avvisi(e, t, a.importo), "termini": _termini(t), "messaggi": messaggi or [],
            "modificabile": v.stato != SUPERATO and await _visibile(v.contratto_id)}  # fmt: skip


# --------------------------------------------------------------------------- scrittura


def _concorrente() -> ErroreApi:
    return ErroreApi(HTTPStatus.CONFLICT, "Il cronoprogramma è stato modificato da un'altra finestra o da un collega: ricaricalo prima di continuare")


async def _tocca(v: Cronoprogramma, attesa: int, **campi: Any) -> None:
    """Porta avanti `versione` se è ancora quella attesa, altrimenti 409."""
    r = await db().execute(update(Cronoprogramma).where(Cronoprogramma.id == v.id, Cronoprogramma.versione == attesa, Cronoprogramma.eliminato_il.is_(None)).values(
        versione=attesa + 1, updated_at=func.now(), **campi).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        await db().rollback()
        raise _concorrente()


def _valori(a: Attivita) -> dict[str, Any]:
    return {k: getattr(a, k) for k in CAMPI_RIGA} | {"predecessori": [{"da": x.da, "tipo": x.tipo, "ritardo": x.ritardo} for x in a.predecessori] or None}


async def _salva(v: Cronoprogramma, attesa: int, att: list[Attivita], azione: str, dettaglio: dict[str, Any], messaggi: list[str] | None = None,
                 prima: list[Attivita] | None = None, inizio: date | None = None, **campi: Any) -> dict[str, Any]:  # fmt: skip
    """Rifà i conti, scrive le righe cambiate e restituisce la versione intera."""
    if len(att) > C.MAX_ATTIVITA:
        raise ErroreApi(NON_VALIDO, f"Troppe attività: al massimo {C.MAX_ATTIVITA}")
    if inizio is not None and inizio != v.inizio:
        campi["inizio"] = inizio
    messaggi = list(messaggi or [])
    for a in C.non_piu_gruppi(prima or [], att):
        messaggi.append(f"«{a.nome[:60]}» non è più un gruppo: scrivi la sua durata e, se serve, l'importo")
    propri = {a.id: a.importo for a in prima or [] if not a.gruppo and a.importo is not None}
    e = await asyncio.to_thread(_prova, C.calcola, att, inizio or v.inizio)
    await _tocca(v, attesa, **campi)
    righe = {r.id: r for r in await db().scalars(select(AttivitaCronoprogramma).where(AttivitaCronoprogramma.cronoprogramma_id == v.id))}
    for a in e.attivita:
        if a.gruppo and a.id in propri and propri[a.id] != a.importo:
            messaggi.append(f"«{a.nome[:60]}» è diventata un gruppo: al posto del suo importo ({euro(propri[a.id])} €) vale la somma delle sue attività")
        r = righe.pop(a.id, None)
        if r is None:
            db().add(AttivitaCronoprogramma(id=a.id, cronoprogramma_id=v.id, **_valori(a)))
            continue
        for k, x in _valori(a).items():
            if getattr(r, k) != x:
                setattr(r, k, x)
    for r in righe.values():
        await db().delete(r)
    audit(db(), utente(), "esec_cronoprogrammi", v.id, azione, dettaglio)
    await db().commit()
    await db().refresh(v)
    return await _intera(v, messaggi)


def _con_id_nuovi(att: list[Attivita]) -> list[Attivita]:
    nuovi = {a.id: nuovo_id() for a in att}
    return [replace(a, id=nuovi[a.id], padre_id=nuovi.get(a.padre_id), predecessori=[replace(x, da=nuovi[x.da]) for x in a.predecessori if x.da in nuovi]) for a in att]


async def _uno_alla_volta(contratto_id: int) -> None:
    """Tiene la riga del contratto fino al commit: due versioni create o rese vigenti insieme non prendono lo stesso numero e la vigente resta una."""
    await db().execute(select(Contratto.id).where(Contratto.id == contratto_id).with_for_update())


async def _crea(contratto_id: int, att: list[Attivita], *, inizio: date, vigente: bool, azione: str, dettaglio: dict[str, Any], **campi: Any) -> Cronoprogramma:
    e = await asyncio.to_thread(_prova, C.calcola, att, inizio)
    await _uno_alla_volta(contratto_id)
    # FOR UPDATE legge i dati di adesso, non quelli dell'inizio della transazione
    ultimo = await db().scalar(select(Cronoprogramma.numero).where(Cronoprogramma.ente_id == ente_id(), Cronoprogramma.contratto_id == contratto_id)
                               .order_by(Cronoprogramma.numero.desc()).limit(1).with_for_update())  # fmt: skip
    numero = (ultimo or 0) + 1
    campi["nome"] = (campi.get("nome") or "").strip()[:150] or f"Cronoprogramma n. {numero}"
    v = Cronoprogramma(id=nuovo_id(), ente_id=ente_id(), contratto_id=contratto_id, numero=numero, stato=PREPARAZIONE, inizio=inizio, versione=1, creato_da=utente().username, **campi)
    db().add(v)
    await db().flush()
    db().add_all([AttivitaCronoprogramma(id=a.id, cronoprogramma_id=v.id, **_valori(a)) for a in e.attivita])
    audit(db(), utente(), "esec_cronoprogrammi", v.id, azione, {"contratto_id": contratto_id, "numero": numero, "attivita": len(e.attivita), **dettaglio})
    if vigente:
        await _fai_vigente(v)
    await db().commit()
    await db().refresh(v)
    return v


async def _fai_vigente(v: Cronoprogramma) -> None:
    altre = await db().scalars(select(Cronoprogramma).where(Cronoprogramma.ente_id == ente_id(), Cronoprogramma.contratto_id == v.contratto_id, Cronoprogramma.stato == VIGENTE,
                                                            Cronoprogramma.id != v.id, Cronoprogramma.eliminato_il.is_(None)).with_for_update())  # fmt: skip
    for x in altre.all():
        x.stato, x.versione = SUPERATO, x.versione + 1
    v.stato, v.vigente_dal = VIGENTE, datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    audit(db(), utente(), "esec_cronoprogrammi", v.id, "VIGENTE", {"contratto_id": v.contratto_id, "numero": v.numero})


def _giorno_possibile(g: date | None) -> date | None:
    if g is not None and not C.ANNO_MIN <= g.year <= C.ANNO_MAX:
        raise ErroreApi(NON_VALIDO, f"Controlla la data: l'anno {g.year} non è possibile")
    return g


# --------------------------------------------------------------------------- versioni


@bp.get("/<int:contratto_id>")
@_scheda()
async def elenco(contratto_id: int):
    """Le versioni del cronoprogramma di un contratto, dalla più recente, con i termini e l'identificativo di quella vigente."""
    c = await _contratto(contratto_id)
    righe = list(await db().scalars(select(Cronoprogramma).where(Cronoprogramma.ente_id == ente_id(), Cronoprogramma.contratto_id == contratto_id, Cronoprogramma.eliminato_il.is_(None))
                                    .order_by(Cronoprogramma.numero.desc())))  # fmt: skip
    return {"contratto": {"id": c.id, "codice": c.codice, "titolo": c.titolo}, "versioni": [_breve(v) for v in righe], "vigente": next((v.id for v in righe if v.stato == VIGENTE), None),
            "termini": _termini(await _leggi_termini(contratto_id)), "tipi": [{"codice": k, "nome": n} for k, n in TIPI.items()], "modificabile": await _visibile(contratto_id)}  # fmt: skip


class NuovaVersione(BaseModel):
    nome: str | None = Field(None, max_length=150)
    tipo: Literal["progetto", "contrattuale", "aggiornato"] = "contrattuale"
    inizio: date | None = None  # obbligatorio se non si copia
    data: date | None = None
    atto: str | None = Field(None, max_length=255)
    da: str | None = None  # versione da copiare
    vigente: bool = False


@bp.post("/<int:contratto_id>/versioni")
@_scheda(G.USA)
async def nuova_versione(contratto_id: int):
    """Versione nuova: vuota, dalla data di inizio, o copia di un'altra dello stesso contratto."""
    m = corpo(NuovaVersione)
    await _contratto(contratto_id, scrivi=True)
    att, origine = [], None
    if m.da:
        origine = await _versione(m.da)
        if origine.contratto_id != contratto_id:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "La versione da copiare è di un altro contratto")
        att = _con_id_nuovi(await C.leggi_attivita(db(), origine.id))
    inizio = _giorno_possibile(m.inizio) or (origine.inizio if origine else None)
    if inizio is None:
        raise ErroreApi(NON_VALIDO, "Scrivi la data di inizio dei lavori: da lì partono le attività senza una data propria")
    v = await _crea(contratto_id, att, inizio=inizio, vigente=m.vigente, azione="CREATO", dettaglio={"da": m.da}, nome=m.nome, tipo=m.tipo, data=m.data, atto=(m.atto or "").strip() or None,
                    giorni_termini=origine.giorni_termini if origine else 0)  # fmt: skip
    return await _intera(v), HTTPStatus.CREATED


@bp.get("/versioni/<versione_id>")
@_scheda()
async def leggi_versione(versione_id: str):
    """Una versione con tutte le attività, le date calcolate, gli avvisi e i termini del contratto."""
    return await _intera(await _versione(versione_id))


class ModificaVersione(BaseModel):
    versione: int
    nome: str | None = Field(None, max_length=150)
    tipo: Literal["progetto", "contrattuale", "aggiornato"] | None = None
    inizio: date | None = None
    data: date | None = None
    atto: str | None = Field(None, max_length=255)
    giorni_termini: int | None = Field(None, ge=0, le=10000)
    note: str | None = Field(None, max_length=5000)


@bp.put("/versioni/<versione_id>")
@_scheda(G.USA)
async def modifica_versione(versione_id: str):
    """Dati della versione. Cambiando l'inizio si spostano le attività che non hanno una data propria."""
    m = corpo(ModificaVersione)
    v = await _versione(versione_id, scrivi=True)
    campi = {k: getattr(m, k) for k in m.model_fields_set if k != "versione"}
    if "nome" in campi and not (campi["nome"] or "").strip():
        raise ErroreApi(NON_VALIDO, "Scrivi il nome del cronoprogramma")
    for k in ("tipo", "inizio", "giorni_termini"):
        if campi.get(k, 1) is None:
            del campi[k]
    _giorno_possibile(campi.get("inizio"))
    dettaglio = {k: _iso(x) if isinstance(x, date) else x for k, x in campi.items()}
    return await _salva(v, m.versione, await C.leggi_attivita(db(), v.id), "MODIFICATO", dettaglio, inizio=campi.pop("inizio", None), **campi)


class SoloVersione(BaseModel):
    versione: int


@bp.post("/versioni/<versione_id>/vigente")
@_scheda(G.USA)
async def rendi_vigente(versione_id: str):
    """La versione diventa quella vigente; la vigente di prima diventa superata e non si modifica più."""
    m = corpo(SoloVersione)
    v = await _versione(versione_id, scrivi=True)
    if v.stato == VIGENTE:
        raise ErroreApi(HTTPStatus.CONFLICT, "È già la versione vigente")
    await _uno_alla_volta(v.contratto_id)
    await _tocca(v, m.versione)
    await db().refresh(v)
    await _fai_vigente(v)
    await db().commit()
    await db().refresh(v)
    return await _intera(v)


@bp.delete("/versioni/<versione_id>")
@_scheda(G.USA)
async def elimina_versione(versione_id: str):
    """Toglie una versione in preparazione o vigente. Una versione superata non si tocca, e non torna vigente da sola."""
    v = await _versione(versione_id, scrivi=True)
    v.eliminato_il = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    audit(db(), utente(), "esec_cronoprogrammi", v.id, "ELIMINATO", {"contratto_id": v.contratto_id, "numero": v.numero, "stato": v.stato})
    await db().commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- attività


class DatiAttivita(BaseModel):
    versione: int  # della versione del cronoprogramma, come l'ha letta l'app
    codice: str | None = Field(None, max_length=40)
    nome: str | None = Field(None, max_length=500)
    inizio: date | None = None  # «non prima del»; vuoto: la decidono i legami
    fine: date | None = None  # cambia la durata
    durata: int | None = Field(None, ge=0, le=C.MAX_DURATA)
    importo: Numero = None
    avanzamento: Numero = None
    predecessori: str | None = Field(None, max_length=2000)  # «3; 5II+10»
    cardine: bool | None = None
    fissa: bool | None = None


class NuovaAttivita(DatiAttivita):
    dopo_id: str | None = None  # subito dopo questa, nello stesso gruppo
    padre_id: str | None = None  # in fondo a questo gruppo


def _numero(v: Any, nome: str) -> Decimal | None:
    try:
        n = d(str(v)) if isinstance(v, float) else d(v)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{nome}: {e}") from e
    if n is not None and abs(n) >= 10**14:
        raise ErroreApi(NON_VALIDO, f"{nome}: il numero è troppo grande")
    return cent(n)


def _scrivi_campi(a: Attivita, m: DatiAttivita, att: list[Attivita]) -> None:
    """I campi mandati dall'app sull'attività; ciò che non torna è un 422 con il motivo."""
    dati = m.model_fields_set - {"versione", "dopo_id", "padre_id"}
    if a.gruppo and (vietati := dati - {"codice", "nome", "predecessori"}):
        nomi = {"cardine": "attività cardine", "fissa": "data fissa"}
        raise ErroreApi(NON_VALIDO, f"«{a.nome[:60]}» è un gruppo: {', '.join(sorted(nomi.get(x, x) for x in vietati))} si ricava dalle sue attività")
    if "codice" in dati:
        codice = (m.codice or "").strip()
        if not codice or any(x in codice for x in ";,\n"):
            raise ErroreApi(NON_VALIDO, "Il codice serve per i legami: non può essere vuoto né contenere virgole o punti e virgola")
        if any(x.codice.casefold() == codice.casefold() for x in att if x.id != a.id):
            raise ErroreApi(NON_VALIDO, f"Il codice «{codice}» è già di un'altra attività")
        a.codice = codice
    if "nome" in dati:
        a.nome = (m.nome or "").strip()
        if not a.nome:
            raise ErroreApi(NON_VALIDO, "Scrivi il nome dell'attività")
    if "cardine" in dati:
        a.cardine = bool(m.cardine)
        a.durata = 0 if a.cardine else a.durata or None
    if "durata" in dati and not (m.cardine and not m.durata):
        a.durata, a.cardine = m.durata, m.durata == 0
    if "inizio" in dati:
        a.vincolo = _giorno_possibile(m.inizio)
        a.fissa = a.fissa and a.vincolo is not None
    if "fissa" in dati:
        a.fissa = bool(m.fissa)
        if a.fissa and a.vincolo is None:
            a.vincolo = a.inizio
        if a.fissa and a.vincolo is None:
            raise ErroreApi(NON_VALIDO, "Per una data fissa scrivi anche l'inizio")
    if "fine" in dati:
        parte = m.inizio if "inizio" in dati and m.inizio else a.inizio
        if m.fine is None:
            a.durata, a.cardine = None, False
        elif a.cardine:
            a.vincolo = _giorno_possibile(m.fine)
        elif parte is None or _giorno_possibile(m.fine) < parte:
            raise ErroreApi(NON_VALIDO, "La fine non può essere prima dell'inizio")
        else:
            a.durata = (m.fine - parte).days + 1
    if "importo" in dati:
        a.importo = _numero(m.importo, "Importo")
        if a.importo is not None and a.importo < 0:
            raise ErroreApi(NON_VALIDO, "L'importo non può essere negativo")
    if "avanzamento" in dati:
        a.avanzamento = _numero(m.avanzamento, "Avanzamento") or ZERO
        if not 0 <= a.avanzamento <= 100:
            raise ErroreApi(NON_VALIDO, "L'avanzamento va da 0 a 100")
    if "predecessori" in dati:
        a.predecessori = _prova(C.leggi_legami, m.predecessori, {x.codice.casefold(): x.id for x in att})


@bp.post("/versioni/<versione_id>/attivita")
@_scheda(G.USA)
async def nuova_attivita(versione_id: str):
    """Attività nuova: dopo un'altra (`dopo_id`), dentro un gruppo (`padre_id`) o in fondo."""
    m = corpo(NuovaAttivita)
    v = await _versione(versione_id, scrivi=True)
    att = await C.leggi_attivita(db(), v.id)
    ids = {a.id for a in att}
    if any(x and x not in ids for x in (m.dopo_id, m.padre_id)):
        raise _concorrente()
    a = Attivita(nuovo_id(), C.codice_nuovo(att), "Nuova attività", padre_id=m.padre_id)
    prima = [replace(x) for x in att]
    att = C.inserisci(att, a, m.dopo_id)
    nuova = next(x for x in att if x.id == a.id)
    _scrivi_campi(nuova, m, att)
    return {**await _salva(v, m.versione, att, "ATTIVITA_NUOVA", {"attivita": a.id, "nome": nuova.nome[:100]}, prima=prima), "nuova": a.id}, HTTPStatus.CREATED


@bp.put("/attivita/<attivita_id>")
@_scheda(G.USA)
async def modifica_attivita(attivita_id: str):
    """Cambia i campi mandati e rifà le date di tutto il cronoprogramma."""
    m = corpo(DatiAttivita)
    v = await _dell_attivita(attivita_id)
    att = await C.leggi_attivita(db(), v.id)
    a = next(x for x in att if x.id == attivita_id)
    _scrivi_campi(a, m, att)
    cambiati = sorted(m.model_fields_set - {"versione"})
    r = await _salva(v, m.versione, att, "ATTIVITA_MODIFICATA", {"attivita": a.id, "nome": a.nome[:100], "campi": cambiati})
    if m.inizio and not a.gruppo:
        vera = next(x for x in r["attivita"] if x["id"] == a.id)["inizio"]
        if vera and vera > m.inizio.isoformat():
            r["messaggi"].append(f"I legami fanno cominciare «{a.nome[:60]}» il {_it(date.fromisoformat(vera))}. Per tenere la tua data segna «Data fissa»")
    return r


class Sposta(BaseModel):
    versione: int
    verso: Literal["su", "giu", "dentro", "fuori"]


@bp.post("/attivita/<attivita_id>/sposta")
@_scheda(G.USA)
async def sposta_attivita(attivita_id: str):
    """Su, giù, dentro il gruppo dell'attività che sta sopra, fuori dal suo gruppo; ciò che contiene la segue."""
    m = corpo(Sposta)
    v = await _dell_attivita(attivita_id)
    att = await C.leggi_attivita(db(), v.id)
    return await _salva(v, m.versione, _prova(C.muovi, att, attivita_id, m.verso), "ATTIVITA_SPOSTATA", {"attivita": attivita_id, "verso": m.verso}, prima=att)


@bp.delete("/attivita/<attivita_id>")
@_scheda(G.USA)
async def elimina_attivita(attivita_id: str):
    """Toglie l'attività, ciò che contiene e i legami delle altre con lei. `versione` nell'indirizzo."""
    grezza = request.args.get("versione") or ""
    if not grezza.isdecimal():
        raise ErroreApi(NON_VALIDO, "Manca la versione del cronoprogramma")
    v = await _dell_attivita(attivita_id)
    prima = await C.leggi_attivita(db(), v.id)
    resto, via, legami = C.togli(prima, attivita_id)
    messaggi = [f"Attività tolte: {len(via)}" + (f". Tolt{'o anche un legame' if legami == 1 else f'i anche {legami} legami'}: controlla le date delle altre" if legami else "")]
    return await _salva(v, int(grezza), resto, "ATTIVITA_TOLTA", {"attivita": attivita_id, "tolte": len(via), "legami": legami}, messaggi, prima=prima)


# --------------------------------------------------------------------------- dal computo


async def _ribasso_proposto(contratto_id: int) -> Decimal | None:
    return await L.ribasso_proposto(await leggi_contratto(contratto_id))


COMPUTI, CERTIFICATI = "contabilita.computi", "contabilita.certificati"  # gli importi di Contabilità li vede chi ha quelle schede


async def _vede(scheda: str) -> bool:
    return G.basta(await permesso(scheda), G.MOSTRA)


@bp.get("/<int:contratto_id>/computi")
@_scheda()
async def computi(contratto_id: int):
    """File di computo o di variante e computi in preparazione del contratto, con il ribasso scritto nel modulo di affidamento, se c'è. Il totale
    solo a chi vede Computi e SAL."""
    await _contratto(contratto_id)
    totali = await _vede(COMPUTI)
    file = await db().scalars(select(FileXpwe).where(FileXpwe.ente_id == ente_id(), FileXpwe.contratto_id == contratto_id, FileXpwe.eliminato_il.is_(None),
                                                     FileXpwe.tipo.in_((COMPUTO, VARIANTE))).order_by(FileXpwe.created_at.desc()))  # fmt: skip
    bozze = await db().scalars(select(BozzaComputo).where(BozzaComputo.ente_id == ente_id(), BozzaComputo.contratto_id == contratto_id, BozzaComputo.eliminato_il.is_(None))
                               .order_by(BozzaComputo.updated_at.desc()))  # fmt: skip
    return {"computi": [*({"origine": "file", "id": f.id, "titolo": f.titolo or f.nome_file, "tipo": f.tipo, "totale": testo(f.totale) if totali else None, "data": _iso(f.data_documento)} for f in file),
                        *({"origine": "bozza", "id": b.id, "titolo": b.titolo, "tipo": "in preparazione", "totale": testo(b.totale) if totali else None, "data": _iso(b.updated_at)} for b in bozze)],
            "ribasso": testo(await _ribasso_proposto(contratto_id))}  # fmt: skip


class DalComputo(BaseModel):
    versione: int
    origine: Literal["file", "bozza"]
    id: str
    per: Literal["categorie", "capitoli"] = "categorie"
    ribasso: Numero = None  # per cento; la sicurezza non si ribassa
    conferma: bool = False


@bp.post("/versioni/<versione_id>/computo")
@_scheda(G.USA)
async def dal_computo(versione_id: str):
    """Un'attività per ogni categoria (o capitolo) del computo, con l'importo netto; le durate le scrive l'utente. Senza `conferma` è un'anteprima."""
    await verifica_voce(COMPUTI, G.MOSTRA)
    m = corpo(DalComputo)
    v = await _versione(versione_id, scrivi=True)
    r = await db().get(FileXpwe if m.origine == "file" else BozzaComputo, m.id)
    if r is None or r.ente_id != ente_id() or r.contratto_id != v.contratto_id or r.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Computo non trovato in questo contratto")
    if m.origine == "file":
        doc = await L.documento(r)
    else:
        try:
            doc = await asyncio.to_thread(B.documento, r.dati, r.oggetto or r.titolo)
        except B.BozzaNonValida as e:
            raise ErroreApi(NON_VALIDO, f"Il computo ha una misura da correggere: {e}") from e
    ribasso = _numero_libero(m.ribasso)
    if m.conferma and ribasso is None:
        raise ErroreApi(NON_VALIDO, "Scrivi il ribasso del contratto (0 se gli importi sono già netti)")
    if ribasso is not None and not 0 <= ribasso < 100:
        raise ErroreApi(NON_VALIDO, "Il ribasso va da 0 a meno di 100")

    def raggruppa() -> list[dict[str, Any]]:
        tutte = P.per_gruppo(P.Contesto(doc, doc.voci), m.per)
        sicurezza = {g["nome"]: g["importo"] for g in P.per_gruppo(P.Contesto(doc, [x for x in doc.voci if doc.di_sicurezza(x)]), m.per)}
        out = []
        for g in tutte:
            s = sicurezza.get(g["nome"], ZERO)
            out.append({"nome": g["nome"] or "Senza categoria", "voci": g["voci"], "lordo": g["importo"], "sicurezza": s, "importo": cent((g["importo"] - s) * (100 - (ribasso or ZERO)) / 100 + s)})
        return out

    gruppi = await asyncio.to_thread(raggruppa)
    if not gruppi:
        raise ErroreApi(NON_VALIDO, "Il computo non ha voci")
    avvisi = [] if ribasso is not None else ["Senza il ribasso gli importi sono lordi e non si confrontano con i SAL: scrivilo prima di confermare"]
    if any(not g["importo"] for g in gruppi):
        avvisi.append("Ci sono categorie con importo zero")
    if any(x.importo for x in await C.leggi_attivita(db(), v.id)):
        avvisi.append("Il cronoprogramma ha già attività con un importo: quelle del computo si aggiungono")
    anteprima = {"gruppi": [{k: testo(x) if isinstance(x, Decimal) else x for k, x in g.items()} for g in gruppi], "lordo": testo(somma(g["lordo"] for g in gruppi)),
                 "importo": testo(somma(g["importo"] for g in gruppi)), "ribasso": testo(ribasso), "avvisi": avvisi, "salvato": False}  # fmt: skip
    if not m.conferma:
        return anteprima
    att = C.dai_gruppi(gruppi, await C.leggi_attivita(db(), v.id), nuovo_id)
    fatto = await _salva(v, m.versione, att, "DAL_COMPUTO", {"origine": m.origine, "id": m.id, "per": m.per, "ribasso": str(ribasso), "gruppi": len(gruppi)},
                         [f"Aggiunte {len(gruppi)} attività dal computo: ora scrivi le durate e i legami"])  # fmt: skip
    return {**anteprima, "salvato": True, "cronoprogramma": fatto}


def _numero_libero(v: Any) -> Decimal | None:
    try:
        return d(str(v)) if isinstance(v, float) else d(v)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"Ribasso: {e}") from e


# --------------------------------------------------------------------------- sospensioni e proroghe


async def _spostamento(v: Cronoprogramma, giorni: int | None) -> tuple[dict[str, Any], C.Spostamento | None, int]:
    t = await _leggi_termini(v.contratto_id)
    nei_termini = t.giorni_sospensione + t.giorni_proroga
    proposti = max(0, nei_termini - v.giorni_termini)
    usati = proposti if giorni is None else giorni
    avvisi = list(t.avvisi)
    if t.sospeso_dal:
        avvisi.append(f"I lavori sono sospesi dal {_it(t.sospeso_dal)}: i giorni della sospensione in corso si sanno alla ripresa")
    fuori = {"proposti": proposti, "giorni": usati, "giorni_sospensione": t.giorni_sospensione, "giorni_proroga": t.giorni_proroga, "gia_compresi": v.giorni_termini,
             "scadenza": _iso(t.scadenza), "righe": [], "finite": 0, "fine_prima": None, "fine": None}  # fmt: skip
    att = await C.leggi_attivita(db(), v.id)
    if not att:
        return {**fuori, "avvisi": [*avvisi, "Questa versione non ha attività"]}, None, 0
    prima = await asyncio.to_thread(_prova, C.calcola, att, v.inizio)
    fuori["fine_prima"] = _iso(prima.fine)
    if not usati:
        avvisi.append("Dai verbali non risultano giorni di sospensione o di proroga che questa versione non abbia già" if giorni is None else "Scrivi di quanti giorni spostare le attività")
        return {**fuori, "avvisi": avvisi}, None, 0
    s = await asyncio.to_thread(_prova, C.sposta_non_finite, att, v.inizio, usati)
    ferme = [a for a in prima.attivita if not a.gruppo and a.avanzamento == 0 and a.fine and a.fine < date.today()]
    if ferme:
        avvisi.append(f"{len(ferme)} attività dovevano essere già finite ma hanno avanzamento zero: aggiornalo prima, altrimenti si spostano anche loro")
    if t.scadenza and s.esito.fine and s.esito.fine > t.scadenza:
        avvisi.append(f"Anche così il cronoprogramma finisce il {_it(s.esito.fine)}, dopo il termine contrattuale del {_it(t.scadenza)}")
    righe = [{k: _iso(x) if isinstance(x, date) else x for k, x in r.items()} for r in s.righe]
    return {**fuori, "righe": righe, "finite": s.finite, "fine": _iso(s.esito.fine), "avvisi": avvisi}, s, usati


@bp.get("/versioni/<versione_id>/spostamento")
@_scheda()
async def anteprima_spostamento(versione_id: str):
    """Che cosa cambia spostando le attività non finite. Senza `giorni`: quelli di sospensione e proroga che la versione non comprende ancora."""
    grezzi = request.args.get("giorni") or ""
    if grezzi and (not grezzi.isdecimal() or len(grezzi) > 5):
        raise ErroreApi(NON_VALIDO, "I giorni sono un numero intero")
    return (await _spostamento(await _versione(versione_id), int(grezzi) if grezzi else None))[0]


class Spostamento(BaseModel):
    giorni: int = Field(ge=1, le=C.MAX_DURATA)
    nome: str | None = Field(None, max_length=150)
    atto: str | None = Field(None, max_length=255)


@bp.post("/versioni/<versione_id>/spostamento")
@_scheda(G.USA)
async def sposta_dopo_sospensione(versione_id: str):
    """Crea una versione aggiornata, in preparazione, con le attività non finite spostate: quella di partenza non cambia."""
    m = corpo(Spostamento)
    v = await _versione(versione_id)
    await _contratto(v.contratto_id, scrivi=True)
    _, s, giorni = await _spostamento(v, m.giorni)
    if s is None:
        raise ErroreApi(NON_VALIDO, "Questa versione non ha attività da spostare")
    nuova = await _crea(v.contratto_id, _con_id_nuovi(s.attivita), inizio=v.inizio, vigente=False, azione="SPOSTATO", dettaglio={"da": v.id, "giorni": giorni},
                        nome=m.nome or f"Aggiornato di {giorni} giorni", tipo=AGGIORNATO, atto=(m.atto or "").strip() or None, giorni_termini=v.giorni_termini + giorni)  # fmt: skip
    return await _intera(nuova), HTTPStatus.CREATED


# --------------------------------------------------------------------------- economia


def _parametro(nome: str, etichetta: str, minimo: int, massimo: int) -> Decimal | None:
    try:
        n = d(request.args.get(nome))
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{etichetta}: {e}") from e
    if n is not None and not minimo <= n <= massimo:
        raise ErroreApi(NON_VALIDO, f"{etichetta}: da {minimo} a {massimo}")
    return n


@bp.get("/versioni/<versione_id>/economia")
@_scheda()
async def economia(versione_id: str):
    """Curva degli importi previsti, SAL registrati, scostamento all'ultimo SAL e pagamenti per mese e per anno. `giorni` fra la fine del mese dei lavori
    e il pagamento, `iva` e `anticipazione` in percentuale."""
    v = await _versione(versione_id)
    giorni, iva, anticipo = _parametro("giorni", "Giorni per il pagamento", 0, 365), _parametro("iva", "IVA", 0, 100), _parametro("anticipazione", "Anticipazione", 0, 30)
    a = await L.ambito(v.contratto_id, None)
    if iva is None and request.args.get("iva") is None:
        iva = d(a.contratto.__dict__.get("iva_percentuale"))
    e = await asyncio.to_thread(_prova, C.calcola, await C.leggi_attivita(db(), v.id), v.inizio)
    vede_sal, vede_certificati = await _vede(COMPUTI), await _vede(CERTIFICATI)
    sal = (await db().execute(select(Sal.ordine_id, Sal.data, Sal.numero, Sal.totale).where(Sal.ente_id == ente_id(), Sal.contratto_id == v.contratto_id, Sal.eliminato_il.is_(None)))).all() if vede_sal else []
    punti, fuori = E.serie_sal([tuple(r) for r in sal])
    certificati = (await avanzamento(db(), ente_id(), v.contratto_id))["certificati"] if vede_certificati else []
    t = await _leggi_termini(v.contratto_id)
    quando = int(giorni) if giorni is not None else GIORNI_PAGAMENTO

    def conti():
        mesi = E.piano(e.attivita, inizio=t.consegna or e.inizio or v.inizio, giorni=quando, iva=iva, anticipazione=anticipo or ZERO, certificati=certificati)
        return E.curva(e.attivita), E.scostamento(e.attivita, punti[-1]["data"], punti[-1]["importo"]) if punti else None, mesi, E.per_anno(mesi)

    curva, s, mesi, anni = await asyncio.to_thread(conti)
    avvisi = []
    if not vede_certificati:  # «non li vedi» non è «zero»
        for x in (*mesi, *anni):
            x["certificato"] = None
    if nascosti := [n for n, si in (("i SAL", vede_sal), ("i certificati", vede_certificati)) if not si]:
        avvisi.append(f"Qui mancano {' e '.join(nascosti)}: li vede chi ha il permesso sulla loro scheda di Contabilità")
    if resto := E.esclusi(e.attivita):
        avvisi.append(f"Attività senza durata per {euro(resto)} €: non sono nella curva né nei pagamenti")
    if not curva:
        avvisi.append("Nessuna attività ha insieme durata e importo: scrivili nella scheda Attività")
    if fuori:
        avvisi.append(f"{fuori} SAL senza data o senza importo: non sono nel confronto")
    if curva and a.importo is not None and abs(curva[-1]["importo"] - a.importo) >= 1:
        avvisi.append(f"La curva arriva a {euro(curva[-1]['importo'])} €, il contratto vale {euro(a.importo)} €: controlla che gli importi siano netti e con la sicurezza")

    def fuori_json(r: dict[str, Any]) -> dict[str, Any]:
        return {k: testo(x) if isinstance(x, Decimal) else _iso(x) if isinstance(x, date) else x for k, x in r.items()}

    return {"curva": [fuori_json(x) for x in curva], "sal": [fuori_json(x) for x in punti], "scostamento": fuori_json(vars(s)) if s else None, "mesi": [fuori_json(x) for x in mesi],
            "anni": [fuori_json(x) for x in anni], "parametri": {"giorni": quando, "iva": testo(iva), "anticipazione": testo(anticipo or ZERO)}, "avvisi": avvisi,
            "riferimento": E.RIFERIMENTO, "termini": _termini(t)}  # fmt: skip


# --------------------------------------------------------------------------- file


@bp.get("/versioni/<versione_id>/esporta")
@_scheda(G.USA)
async def esporta(versione_id: str):
    """Il cronoprogramma da scaricare. `formato`: pdf (diagramma di Gantt, `foglio` a3 o a4), xml (MS Project), xlsx, ods o csv (stesse colonne del modello)."""
    v = await _versione(versione_id)
    formato = (request.args.get("formato") or "pdf").lower()
    foglio = (request.args.get("foglio") or "a3").lower()
    if formato not in ("pdf", "xml", *fogli.FORMATI) or foglio not in PDF.FOGLI:
        raise ErroreApi(NON_VALIDO, "Formato non previsto: pdf (a3 o a4), xml, xlsx, ods o csv")
    c = await leggi_contratto(v.contratto_id)
    e = await asyncio.to_thread(_prova, C.calcola, await C.leggi_attivita(db(), v.id), v.inizio)
    nome = L.nome_sicuro("Cronoprogramma", c.codice or c.id, f"n{v.numero}")
    if formato == "pdf":
        t = await _leggi_termini(v.contratto_id)
        dati = [("Contratto", " – ".join(x for x in (c.codice, c.titolo) if x)), ("Versione", f"n. {v.numero}, {v.nome} ({TIPI[v.tipo].lower()}, {STATI[v.stato].lower()})"),
                ("Data e atto", " – ".join(x for x in (_it(v.data) if v.data else None, v.atto) if x)), ("Lavori", f"dal {_it(e.inizio)} al {_it(e.fine)}, {e.durata} giorni" if e.inizio and e.fine else ""),
                ("Importo, IVA esclusa", f"{euro(e.importo)} €" if e.importo is not None else "")]  # fmt: skip
        contenuto = await asyncio.to_thread(PDF.gantt, e, "Cronoprogramma dei lavori", dati, scadenza=t.scadenza, oggi=date.today(), note=_avvisi(e, t, None),
                                            intestazione=intestazione(), foglio=foglio)  # fmt: skip
        return allegato(contenuto, "application/pdf", f"{nome}.pdf")
    if formato == "xml":
        return allegato(await asyncio.to_thread(F.scrivi_mspdi, e.attivita, v.inizio, nome), "application/xml", f"{nome}.xml")
    return allegato_foglio(list(F.COLONNE), F.righe_foglio(e.attivita), nome, formato, "Cronoprogramma")


@bp.get("/modello")
@_scheda(G.USA)
async def modello():
    """Il foglio da compilare, con cinque righe di esempio."""
    return allegato_foglio(list(F.COLONNE), F.ESEMPIO, "Modello_cronoprogramma", request.args.get("formato") or "xlsx", "Cronoprogramma")


def _caricato() -> tuple[bytes, str]:
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(NON_VALIDO, "Scegli un file")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: il massimo è {impostazioni().upload_max_mb} MB")
    if not contenuto:
        raise ErroreApi(NON_VALIDO, "Il file è vuoto")
    return contenuto, f.filename.replace("\\", "/").rsplit("/", 1)[-1][-200:]


def _leggi_file(contenuto: bytes, nome: str) -> F.Letto:
    estensione = nome.rsplit(".", 1)[-1].lower()
    if estensione in ("xlsx", "ods", "csv"):
        if len(contenuto) > F.MASSIMO_BYTE:
            raise CronoprogrammaNonValido("File troppo grande")
        try:
            return F.leggi_foglio(*fogli.leggi(contenuto, nome), nuovo_id)
        except fogli.FoglioNonValido as e:
            raise CronoprogrammaNonValido(str(e)) from e
    if estensione in ("xml", "mpp"):
        return F.leggi_mspdi(contenuto, nuovo_id)
    raise CronoprogrammaNonValido("Formato non previsto: scegli un file XML di MS Project, oppure xlsx, ods o csv")


@bp.post("/<int:contratto_id>/importa")
@_scheda(G.USA)
async def importa(contratto_id: int):
    """Un file (`file`): anteprima con attività, avvisi ed errori. Con `conferma=1` crea una versione nuova. Campi: `nome`, `tipo`, `inizio`, `vigente`."""
    f = request.form
    await _contratto(contratto_id, scrivi=True)
    tipo, inizio = f.get("tipo") or "contrattuale", f.get("inizio") or ""
    if tipo not in TIPI:
        raise ErroreApi(NON_VALIDO, "Tipo non previsto: progetto, contrattuale o aggiornato")
    contenuto, nome_file = _caricato()
    letto = await asyncio.to_thread(_prova, _leggi_file, contenuto, nome_file)
    try:
        scelto = _giorno_possibile(date.fromisoformat(inizio)) if inizio else None
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, "Data di inizio non valida") from e
    parte = scelto or letto.inizio
    out: dict[str, Any] = {"salvato": False, "nome": f.get("nome") or letto.nome or nome_file.rsplit(".", 1)[0], "inizio": _iso(parte), "avvisi": letto.avvisi, "errori": letto.errori, "attivita": []}
    if not letto.errori:
        e = await asyncio.to_thread(_prova, C.calcola, letto.attivita, parte or date.today())
        out |= {"attivita": _attivita(e.attivita), "importo": testo(e.importo), "dal": _iso(e.inizio) if parte else None, "al": _iso(e.fine) if parte else None}
        if parte is None:
            out["avvisi"] = [*letto.avvisi, "Il file non ha date: scrivi l'inizio dei lavori"]
    if f.get("conferma") != "1":
        return out
    if letto.errori:
        raise ErroreApi(NON_VALIDO, "Il file ha errori da correggere: " + "; ".join(letto.errori[:5]))
    if parte is None:
        raise ErroreApi(NON_VALIDO, "Il file non ha date: scrivi l'inizio dei lavori")
    v = await _crea(contratto_id, letto.attivita, inizio=parte, vigente=f.get("vigente") == "1", azione="IMPORTATO", dettaglio={"file": nome_file}, nome=out["nome"], tipo=tipo)
    return {**out, "salvato": True, "cronoprogramma": await _intera(v)}, HTTPStatus.CREATED


async def _cartella(contratto_id: int) -> Path:
    """La cartella del contratto, che deve esistere già."""
    c = await aa.contratto(db(), ente_id(), str(contratto_id), dbn=db_dati())
    try:
        cartella = await aa.cartella_contratto(db(), c, ente_id()) if c else None
    except aa.CartellaNonValida:
        cartella = None
    if cartella is None or not aa.dentro(cartella, await aa.radici_consentite(db(), ente_id())) or not await asyncio.to_thread(cartella.is_dir):
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella del contratto non c'è nell'archivio dei file: creala, poi carica il documento")
    return cartella


@bp.post("/versioni/<versione_id>/documento")
@_scheda(G.USA)
async def carica_documento(versione_id: str):
    """Il cronoprogramma ricevuto o firmato (`file`), salvato nella cartella 48_Esecuzione del contratto. Uno nuovo si aggiunge senza cancellare il precedente."""
    v = await _versione(versione_id, scrivi=True)
    contenuto, nome = _caricato()
    base, _, estensione = nome.rpartition(".")
    estensione = estensione.lower()
    if not base or estensione not in ESTENSIONI:
        raise ErroreApi(NON_VALIDO, f"Formato non previsto: {', '.join(ESTENSIONI)}")
    if estensione == "pdf" and b"%PDF-" not in contenuto[:1024]:
        raise ErroreApi(NON_VALIDO, "Il file non è un PDF")
    fase = next((f.nome_sottocartella for f in await aa.fasi_ente(db(), ente_id()) if f.codice == FASE), "48_Esecuzione")
    cartella = await _cartella(v.contratto_id)
    dove = cartella / aa.sottocartella_sicura(fase)
    if not aa.dentro(dove, [cartella]):
        raise ErroreApi(NON_VALIDO, "La cartella è fuori dall'archivio")
    if base.lower().endswith(".pdf") and estensione == "p7m":
        base, estensione = base[:-4], "pdf.p7m"
    try:
        p = await asyncio.to_thread(aa.salva_documento, dove, aa.nome_file(base, v.data or date.today(), estensione), contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
    v.documento, v.versione = p.relative_to(cartella).as_posix()[:500], v.versione + 1
    audit(db(), utente(), "esec_cronoprogrammi", v.id, "DOCUMENTO", {"nome": p.name})
    await db().commit()
    await db().refresh(v)
    return await _intera(v), HTTPStatus.CREATED


@bp.get("/versioni/<versione_id>/documento")
@_scheda()
async def documento(versione_id: str):
    """Il documento caricato: un PDF si apre con «Mostra», gli altri formati si scaricano con «Usa»."""
    v = await _versione(versione_id)
    pieno = None
    if v.documento:
        cartella = await _cartella(v.contratto_id)
        pieno = cartella / aa.sottocartella_sicura(v.documento)
    if pieno is None or not await asyncio.to_thread(pieno.is_file) or pieno.is_symlink() or not aa.dentro(pieno, [cartella]):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato nella cartella del contratto")
    pdf = pieno.suffix.lower() == ".pdf"
    if not pdf:
        await verifica_voce("procedimento.esecuzione", G.USA)
    contenuto = await asyncio.to_thread(pieno.read_bytes)
    return allegato(contenuto, "application/pdf" if pdf else mimetypes.guess_type(pieno.name)[0] or "application/octet-stream", L.nome_sicuro(pieno.name), in_linea=pdf)
