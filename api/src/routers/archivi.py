"""Archivi di AURA (progettazione/aura_pacchetti.md, pagina ArchiviPage).

- **Aggiornamenti**: fonti esterne da tenere aggiornate (di predefinito Normattiva, aggiornata ogni
  notte dal CronJob normattiva-sync), stato dell'ultimo aggiornamento e "Aggiorna ora", che accoda
  un lavoro per il worker (coda "archivi") invece di aspettare la notte;
- **Censimento MEF**: righe del censimento «Patrimonio della PA» dell'ente, caricate da file o
  scaricate dal sito del MEF (worker), e pulsanti per confrontarle con le sedi e il catasto REALI
  di NocoBase (common/archivi/mef.py): anteprima delle proposte (dati mancanti delle sedi
  abbinate, unità catastali nuove) e conferma; il censimento non crea sedi;
- la scheda **Pacchetti** usa le API esistenti (/api/v1/pacchetti); **Percorsi** sono dell'agente
  amministrazione (common/percorsi.py).

Permessi: voce di menu `archivi` della matrice dei Gruppi (`richiede_voce`, agente amministrazione):
le letture chiedono «Mostra» sulla voce, le modifiche e gli avvii (aggiorna ora, carica, scarica,
popola, controlla ora, prova) «Usa» sulla scheda della richiesta (Aggiornamenti, Censimento MEF,
Popola da banche dati, Monitor convenzioni, Server MCP); finché non esiste vale l'amministratore
dell'ente.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from http import HTTPStatus

from common import coda
from common.archivi import mef
from common.archivi.modelli import (
    FonteAggiornamento,
    LavoroArchivi,
    TipoFonte,
    TipoLavoroArchivi,
)
from common.models import NormattivaSync
from common.nocobase.db import messaggio_errore
from common.patrimonio import allinea, import_mef
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from deps import (
    amministratore_ente,
    audit,
    db,
    db_nocobase_ente,
    ente,
    ente_id,
    impostazioni,
    notifica,
    utente,
)
from schemas import Schema
from web import ErroreApi, corpo, file_caricato, limite_righe, modulo, nessun_contenuto, out

try:  # matrice dei permessi per voce di menu (agente amministrazione, api/src/auth/gruppi.py)
    from auth.gruppi import richiede_voce  # type: ignore[import-not-found]

    # scheda di Archivi dal primo pezzo del percorso (chiavi di common/gruppi.py VOCI_MENU)
    _SCHEDE = {"fonti": "aggiornamenti", "lavori": "aggiornamenti", "mef": "censimento_mef",
               "monitor": "monitor_convenzioni", "mcp": "server_mcp", "popola": "popola"}  # fmt: skip

    def _scheda(_kwargs: dict) -> str | None:
        return _SCHEDE.get(request.path.split("/api/v1/archivi/", 1)[-1].split("/")[0])

    puo_usare = richiede_voce("archivi", "usa", scheda=_scheda)
    puo_vedere = richiede_voce("archivi", "mostra")
except ImportError:  # TODO: togliere quando auth/gruppi.py è nel ramo principale
    puo_usare = puo_vedere = amministratore_ente

bp = Blueprint("archivi", __name__, url_prefix="/api/v1/archivi")

TIPI_FONTE = {TipoFonte.NORMATTIVA: "Normattiva (job normattiva-sync)", "ALTRO": "Altro (solo promemoria)"}


# --- schemi -------------------------------------------------------------------------------


class LavoroOut(Schema):
    id: str
    tipo: str
    fonte_id: str | None
    stato: str
    richiesta: dict | None
    risultato: dict | None
    errore: str | None
    avviato_il: datetime | None
    completato_il: datetime | None
    created_at: datetime | None


class FonteIn(BaseModel):
    codice: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_-]+$")
    nome: str = Field(min_length=2, max_length=200)
    url: str | None = Field(None, max_length=500)
    tipo: str = "ALTRO"
    descrizione: str | None = None
    pianificazione: str | None = Field(None, max_length=200)


class FonteModifica(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=200)
    url: str | None = Field(None, max_length=500)
    descrizione: str | None = None
    pianificazione: str | None = Field(None, max_length=200)
    attiva: bool | None = None


class MefCaricaIn(BaseModel):
    anno: int = Field(import_mef.ANNO_PREDEFINITO, ge=2015, le=2100)
    codice_fiscale: str | None = None
    nome_ente: str | None = None


class MefScaricaIn(BaseModel):
    anno: int = Field(import_mef.ANNO_PREDEFINITO, ge=2015, le=2100)
    codice_fiscale: str | None = Field(None, max_length=16, pattern=r"^[0-9A-Za-z]*$")  # vuoto = quello dell'ente
    file: str | None = Field(None, max_length=200, pattern=r"^[\w.{}-]+\.zip$")


def _cf_ente(obbligatorio: bool = False) -> str:
    """Codice fiscale dell'ente proposto negli import (Profilo dell'ente o PATRIMONIO_CF_ENTE)."""
    cf = allinea.cf_predefinito(ente())
    if not cf and obbligatorio:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il codice fiscale dell'ente (oppure impostarlo in "
                        "Amministrazione → Organizzazione → Profilo dell'ente)")
    return cf


class MefPopolaIn(BaseModel):
    anno: int | None = None
    conferma: bool = False
    scelte: list[str] | str | None = None  # chiavi delle voci da applicare, o "tutte"


def _lavoro(tipo: str, fonte_id: str | None = None, richiesta: dict | None = None, stato: str = "IN_CODA",
            risultato: dict | None = None) -> LavoroArchivi:
    adesso = datetime.now().replace(microsecond=0)
    concluso = stato != "IN_CODA"
    return LavoroArchivi(ente_id=ente_id(), utente_id=utente().id, tipo=tipo, fonte_id=fonte_id, stato=stato,
                         richiesta=richiesta or {}, risultato=risultato, avviato_il=adesso if concluso else None,
                         completato_il=adesso if concluso else None,
                         # impostata qui: con MySQL (senza RETURNING) il valore predefinito del server
                         # resterebbe da rileggere e la risposta fallirebbe (errore 500 in produzione)
                         created_at=adesso)


# --- Aggiornamenti --------------------------------------------------------------------------


async def _stato_fonte(f: FonteAggiornamento) -> dict:
    sessione = db()
    dati = {
        "id": f.id, "codice": f.codice, "nome": f.nome, "url": f.url, "tipo": f.tipo,
        "descrizione": f.descrizione, "pianificazione": f.pianificazione, "attiva": f.attiva,
        "predefinita": f.predefinita, "aggiornabile": f.tipo in (TipoFonte.NORMATTIVA,),
        "ultimo_avvio": f.ultimo_avvio.isoformat() if f.ultimo_avvio else None,
        "ultimo_esito": f.ultimo_esito, "ultimo_messaggio": f.ultimo_messaggio,
    }
    if f.tipo == TipoFonte.NORMATTIVA:
        # ultima esecuzione registrata da normattiva-sync (notturna o immediata)
        s = await sessione.scalar(select(NormattivaSync).order_by(NormattivaSync.id.desc()).limit(1))
        if s is not None:
            dati["ultima_esecuzione"] = {
                "eseguito_il": s.eseguito_il.isoformat() if s.eseguito_il else None, "esito": s.esito,
                "atti_modificati": s.atti_modificati, "articoli_aggiornati": s.articoli_aggiornati,
                "dettaglio": s.dettaglio,
            }
    in_corso = await sessione.scalar(
        select(LavoroArchivi).where(LavoroArchivi.fonte_id == f.id, LavoroArchivi.stato.in_(("IN_CODA", "IN_CORSO")))
        .order_by(LavoroArchivi.created_at.desc()).limit(1))
    dati["lavoro_in_corso"] = out(LavoroOut, in_corso) if in_corso else None
    return dati


@bp.get("/fonti")
@puo_vedere
async def fonti():
    righe = (await db().scalars(select(FonteAggiornamento).order_by(FonteAggiornamento.predefinita.desc(),
                                                                     FonteAggiornamento.nome))).all()
    return {"fonti": [await _stato_fonte(f) for f in righe], "tipi": TIPI_FONTE}


@bp.post("/fonti")
@puo_usare
async def aggiungi_fonte():
    dati = corpo(FonteIn)
    if dati.tipo not in TIPI_FONTE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Tipo di fonte non previsto: {dati.tipo}")
    sessione = db()
    if await sessione.scalar(select(FonteAggiornamento).where(FonteAggiornamento.codice == dati.codice)):
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già una fonte con questo codice")
    f = FonteAggiornamento(**dati.model_dump(), predefinita=False, attiva=True)
    sessione.add(f)
    await sessione.flush()
    audit(sessione, utente(), "fonte_aggiornamento", f.id, "CREATA", {"codice": f.codice})
    await sessione.commit()
    return await _stato_fonte(f), HTTPStatus.CREATED


async def _fonte(fonte_id: str) -> FonteAggiornamento:
    f = await db().get(FonteAggiornamento, fonte_id)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte non trovata")
    return f


@bp.route("/fonti/<fonte_id>", methods=["PATCH", "PUT"])  # PUT: il client Flutter non ha patch
@puo_usare
async def modifica_fonte(fonte_id: str):
    f = await _fonte(fonte_id)
    for campo, valore in corpo(FonteModifica).model_dump(exclude_unset=True).items():
        setattr(f, campo, valore)
    await db().commit()
    return await _stato_fonte(f)


@bp.delete("/fonti/<fonte_id>")
@puo_usare
async def elimina_fonte(fonte_id: str):
    f = await _fonte(fonte_id)
    if f.predefinita:
        raise ErroreApi(HTTPStatus.CONFLICT, "La fonte predefinita non si elimina: si può disattivare")
    sessione = db()
    audit(sessione, utente(), "fonte_aggiornamento", f.id, "ELIMINATA", {"codice": f.codice})
    await sessione.delete(f)
    await sessione.commit()
    return nessun_contenuto()


@bp.post("/fonti/<fonte_id>/aggiorna")
@puo_usare
async def aggiorna_ora(fonte_id: str):
    """Accoda subito l'aggiornamento della fonte. Se ce n'è già uno in coda o in corso lo
    restituisce (e, se in coda, rinvia l'avviso al worker: il messaggio può essersi perso)."""
    f = await _fonte(fonte_id)
    if not f.attiva:
        raise ErroreApi(HTTPStatus.CONFLICT, "La fonte è disattivata")
    if f.tipo not in (TipoFonte.NORMATTIVA,):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per questa fonte non c'è un aggiornamento automatico")
    sessione = db()
    esistente = await sessione.scalar(
        select(LavoroArchivi).where(LavoroArchivi.fonte_id == f.id, LavoroArchivi.stato.in_(("IN_CODA", "IN_CORSO")))
        .order_by(LavoroArchivi.created_at.desc()).limit(1))
    if esistente is not None:
        if esistente.stato == "IN_CODA":
            await notifica(coda.ARCHIVI, {"lavoro_id": esistente.id})
        return out(LavoroOut, esistente), HTTPStatus.ACCEPTED
    lavoro = _lavoro(TipoLavoroArchivi.AGGIORNAMENTO, f.id, {"fonte": f.codice})
    sessione.add(lavoro)
    await sessione.flush()
    audit(sessione, utente(), "fonte_aggiornamento", f.id, "AGGIORNA_ORA", {"lavoro": lavoro.id})
    await sessione.commit()
    await notifica(coda.ARCHIVI, {"lavoro_id": lavoro.id})
    return out(LavoroOut, lavoro), HTTPStatus.ACCEPTED


@bp.get("/lavori")
@puo_vedere
async def lavori():
    q = (select(LavoroArchivi).where((LavoroArchivi.ente_id == ente_id()) | (LavoroArchivi.ente_id.is_(None)))
         .order_by(LavoroArchivi.created_at.desc()).limit(limite_righe(50)))
    return out(LavoroOut, (await db().scalars(q)).all())


@bp.get("/lavori/<lavoro_id>")
@puo_vedere
async def lavoro(lavoro_id: str):
    riga = await db().get(LavoroArchivi, lavoro_id)
    if riga is None or riga.ente_id not in (None, ente_id()):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Lavoro non trovato")
    return out(LavoroOut, riga)


# --- Censimento MEF -------------------------------------------------------------------------


@bp.get("/mef")
@puo_vedere
async def stato_mef():
    sessione = db()
    ultimo = await sessione.scalar(
        select(LavoroArchivi).where(LavoroArchivi.ente_id == ente_id(),
                                    LavoroArchivi.tipo == TipoLavoroArchivi.MEF_SCARICA)
        .order_by(LavoroArchivi.created_at.desc()).limit(1))
    return (await mef.riepilogo(sessione, ente_id())) | {
        "tabelle": await mef.stato_tabelle(db_nocobase_ente()),
        "predefiniti": {"anno": import_mef.ANNO_PREDEFINITO, "codice_fiscale": _cf_ente(),
                        "file": import_mef.FILE_SANITA.format(anno=import_mef.ANNO_PREDEFINITO),
                        "pagina": import_mef.MEF_PAGINA.format(anno=import_mef.ANNO_PREDEFINITO)},
        "ultimo_scaricamento": out(LavoroOut, ultimo) if ultimo else None,
        "attribuzione": import_mef.ATTRIBUZIONE.format(anno=import_mef.ANNO_PREDEFINITO),
    }


@bp.post("/mef/carica")
@puo_usare
async def carica_mef():
    """CSV o ZIP scaricato dal MEF: si tengono le righe dell'ente (codice fiscale o nome)."""
    parametri = modulo(MefCaricaIn)
    file = file_caricato()
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = file.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande: caricare lo ZIP del MEF")
    try:
        righe = import_mef.leggi_file(file.filename or "mef.csv", contenuto)
        cf = parametri.codice_fiscale if parametri.codice_fiscale or parametri.nome_ente else _cf_ente(obbligatorio=True)
        dell_ente = import_mef.filtra_ente(righe, cf=cf, nome=parametri.nome_ente)
    except (import_mef.FileMefNonValido, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if not dell_ente:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Nessuna riga dell'ente nel file ({len(righe)} righe lette): controllare il codice fiscale")
    sessione = db()
    n = await mef.salva_censimento(sessione, ente_id(), parametri.anno, dell_ente)
    risultato = {"messaggio": f"{n} righe dell'ente da {file.filename}", "righe": n, "righe_file": len(righe),
                 "anno": parametri.anno, "file": file.filename, "esito": "OK"}
    lavoro = _lavoro(TipoLavoroArchivi.MEF_CARICA, richiesta=parametri.model_dump(), stato="COMPLETATA",
                     risultato=risultato)
    sessione.add(lavoro)
    audit(sessione, utente(), "censimento_mef", ente_id(), "CARICATO", {"righe": n, "anno": parametri.anno})
    await sessione.commit()
    return out(LavoroOut, lavoro), HTTPStatus.CREATED


@bp.post("/mef/scarica")
@puo_usare
async def scarica_mef():
    """Accoda lo scaricamento dal sito del MEF (worker): pochi secondi per il file della sanità."""
    dati = corpo(MefScaricaIn)
    dati.codice_fiscale = (dati.codice_fiscale or _cf_ente(obbligatorio=True)).upper()
    sessione = db()
    lavoro = _lavoro(TipoLavoroArchivi.MEF_SCARICA, richiesta=dati.model_dump())
    sessione.add(lavoro)
    await sessione.commit()
    await notifica(coda.ARCHIVI, {"lavoro_id": lavoro.id})
    return out(LavoroOut, lavoro), HTTPStatus.ACCEPTED


async def _popola(tipo: str, confronta, applica, voce: str):
    """Confronto del censimento con le tabelle reali di NocoBase: senza `conferma` solo
    l'anteprima; con `conferma` applica le voci `scelte` (elenco di chiavi o "tutte")."""
    dati = corpo(MefPopolaIn) if _ha_corpo() else MefPopolaIn()
    sessione = db()
    anno = dati.anno or await mef.ultimo_anno(sessione, ente_id())
    if anno is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima caricare o scaricare il censimento MEF")
    dbn = db_nocobase_ente()
    if dbn is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Le sedi e il catasto in archivio non sono di questo ente")
    risultato = await confronta(sessione, dbn, ente_id(), anno)
    risultato["esiste"] = True
    applicate = 0
    if dati.conferma:
        scelte = "tutte" if dati.scelte == "tutte" else set(dati.scelte or [])
        try:
            applicate = await applica(sessione, dbn, ente_id(), anno, utente().username, scelte)
        except DBAPIError as e:
            await dbn.rollback()
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database dell'archivio ha rifiutato: {messaggio_errore(e)}") from e
        risultato = await confronta(sessione, dbn, ente_id(), anno) | {"esiste": True}
    risultato["applicata"] = bool(dati.conferma)
    risultato["inserite" if voce == "catasto" else "aggiornate"] = applicate
    if voce == "catasto":
        risultato["messaggio"] = (f"{applicate} unità inserite; {len(risultato['nuove'])} nuove da confermare, "
                                  f"{risultato['gia_presenti']} già presenti, {len(risultato['senza_sede'])} senza sede "
                                  f"su {risultato['proposte']}")  # fmt: skip
    else:
        risultato["messaggio"] = (f"{applicate} sedi completate; {len(risultato['abbinate'])} abbinate "
                                  f"({risultato['con_differenze']} con dati da completare), "
                                  f"{len(risultato['non_abbinate'])} da valutare su {risultato['proposte']}")  # fmt: skip
    risultato["esito"] = "OK"
    if dati.conferma:
        riepilogo = {k: v for k, v in risultato.items() if not isinstance(v, list)}
        sessione.add(_lavoro(tipo, richiesta={"anno": anno}, stato="COMPLETATA", risultato=riepilogo))
        audit(sessione, utente(), "censimento_mef", ente_id(), tipo, {"applicate": applicate, "anno": anno})
        for s in dict.fromkeys((dbn, sessione)):
            await s.commit()
    return risultato


def _ha_corpo() -> bool:
    from flask import request

    return bool(request.get_data(cache=True))


@bp.post("/mef/sedi")
@puo_usare
async def popola_sedi():
    """Sedi del censimento abbinate alle sedi di NocoBase (per particella o indirizzo) con i dati
    mancanti da completare, e non abbinate da valutare: nessuna sede nuova viene creata."""
    return await _popola(TipoLavoroArchivi.MEF_SEDI, mef.confronta_sedi, mef.applica_sedi, "sedi")


@bp.post("/mef/catasto")
@puo_usare
async def popola_catasto():
    """Unità del censimento delle sedi abbinate che la tabella catasto non ha."""
    return await _popola(TipoLavoroArchivi.MEF_CATASTO, mef.confronta_catasto, mef.applica_catasto, "catasto")


# --- Monitor convenzioni ----------------------------------------------------------------------
# Pagine web sorvegliate (common/archivi/monitor.py): il worker le controlla ogni notte e avvisa
# via email se sono cambiate; "Controlla ora" le segna per il giro di manutenzione successivo.

from common.archivi.monitor import PaginaMonitorata, destinatari as _destinatari  # noqa: E402
from common.posta import indirizzo_valido  # noqa: E402
from common import rete as _rete  # noqa: E402


class PaginaIn(BaseModel):
    titolo: str = Field(min_length=2, max_length=200)
    url: str = Field(min_length=10, max_length=1000, pattern=r"^https?://\S+$")
    filtro: str | None = Field(None, max_length=200)
    destinatari: str | None = None
    note: str | None = None


class PaginaModifica(BaseModel):
    titolo: str | None = Field(None, min_length=2, max_length=200)
    url: str | None = Field(None, min_length=10, max_length=1000, pattern=r"^https?://\S+$")
    filtro: str | None = Field(None, max_length=200)
    destinatari: str | None = None
    note: str | None = None
    attiva: bool | None = None


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _vista_pagina(p: PaginaMonitorata) -> dict:
    return {
        "id": p.id, "titolo": p.titolo, "url": p.url, "filtro": p.filtro, "destinatari": p.destinatari,
        "note": p.note, "attiva": p.attiva, "da_controllare": p.da_controllare,
        "ultimo_controllo": _iso(p.ultimo_controllo), "ultima_modifica": _iso(p.ultima_modifica),
        "ultimo_esito": p.ultimo_esito, "ultimo_errore": p.ultimo_errore, "differenze": p.differenze,
        "modifiche": p.modifiche or 0,
    }  # fmt: skip


def _controlla_destinatari(testo: str | None) -> None:
    errati = [d for d in _destinatari(testo) if not indirizzo_valido(d)]
    if errati:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Indirizzi email non validi: {', '.join(errati)}")


async def _controlla_indirizzo(url: str) -> None:
    """Protezione SSRF (common/rete.py): niente indirizzi della rete interna. Il worker ripete il
    controllo a ogni scaricamento, anche sui reindirizzamenti."""
    motivo = await asyncio.to_thread(_rete.motivo_rifiuto, url)
    if motivo:
        raise ErroreApi(HTTPStatus.BAD_REQUEST, motivo)


async def _pagina(pagina_id: str) -> PaginaMonitorata:
    p = await db().get(PaginaMonitorata, pagina_id)
    if p is None or p.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pagina non trovata")
    return p


@bp.get("/monitor")
@puo_vedere
async def monitor_pagine():
    righe = await db().scalars(select(PaginaMonitorata).where(PaginaMonitorata.ente_id == ente_id())
                               .order_by(PaginaMonitorata.titolo))  # fmt: skip
    return {"pagine": [_vista_pagina(p) for p in righe], "ora_notturna": "02:00"}


@bp.post("/monitor")
@puo_usare
async def monitor_aggiungi():
    dati = corpo(PaginaIn)
    _controlla_destinatari(dati.destinatari)
    await _controlla_indirizzo(dati.url)
    sessione = db()
    p = PaginaMonitorata(ente_id=ente_id(), creata_da=utente().id, attiva=True, da_controllare=True,
                         modifiche=0, **dati.model_dump())  # fmt: skip
    sessione.add(p)
    await sessione.flush()
    audit(sessione, utente(), "monitor_pagina", p.id, "CREATA", {"url": p.url})
    await sessione.commit()
    return _vista_pagina(p), HTTPStatus.CREATED


@bp.route("/monitor/<pagina_id>", methods=["PATCH", "PUT"])
@puo_usare
async def monitor_modifica(pagina_id: str):
    p = await _pagina(pagina_id)
    dati = corpo(PaginaModifica).model_dump(exclude_unset=True)
    if "destinatari" in dati:
        _controlla_destinatari(dati["destinatari"])
    if dati.get("url"):
        await _controlla_indirizzo(dati["url"])
    if ("url" in dati and dati["url"] != p.url) or ("filtro" in dati and dati["filtro"] != p.filtro):
        # pagina o tratto diverso: si riparte senza avvisare
        p.impronta = p.testo = p.differenze = None
        p.da_controllare = True
    for k, v in dati.items():
        if k in ("titolo", "url", "attiva") and v is None:
            continue
        setattr(p, k, v)
    await db().commit()
    return _vista_pagina(p)


@bp.delete("/monitor/<pagina_id>")
@puo_usare
async def monitor_elimina(pagina_id: str):
    p = await _pagina(pagina_id)
    sessione = db()
    audit(sessione, utente(), "monitor_pagina", p.id, "ELIMINATA", {"url": p.url})
    await sessione.delete(p)
    await sessione.commit()
    return nessun_contenuto()


@bp.post("/monitor/<pagina_id>/controlla")
@puo_usare
async def monitor_controlla_ora(pagina_id: str):
    """Segna la pagina: il worker la controlla al giro di manutenzione successivo (entro un minuto)."""
    p = await _pagina(pagina_id)
    if not p.attiva:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il controllo della pagina è sospeso")
    await _controlla_indirizzo(p.url)  # pagine inserite prima del controllo (06/12/2026)
    p.da_controllare = True
    await db().commit()
    return _vista_pagina(p), HTTPStatus.ACCEPTED


# --- Server MCP ---------------------------------------------------------------------------------
# Server Model Context Protocol (normattiva, zornade, anac...) da configurare e provare. Comuni a
# tutta l'installazione; la chiave API si salva cifrata e non esce mai dall'API.

from common import mcp_client, riservatezza  # noqa: E402
from common.archivi.modelli import ServerMcp  # noqa: E402
from common.cifratura import ErroreCifratura, cifra as _cifra, decifra as _decifra  # noqa: E402


class ServerMcpIn(BaseModel):
    codice: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9_-]+$")
    nome: str = Field(min_length=2, max_length=200)
    descrizione: str | None = None
    url: str | None = Field(None, max_length=500, pattern=r"^https?://\S+$")
    intestazione: str | None = Field(None, max_length=60, pattern=r"^[A-Za-z0-9-]+$")
    sorgente: str | None = Field(None, max_length=300)
    licenza: str | None = Field(None, max_length=60)
    note: str | None = None
    esterno: bool = True  # AURA riservatezza: i nuovi server sono esterni finché non si dice altro


class ServerMcpModifica(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=200)
    url: str | None = Field(None, max_length=500, pattern=r"^(https?://\S+)?$")
    intestazione: str | None = Field(None, max_length=60, pattern=r"^[A-Za-z0-9-]*$")
    chiave: str | None = Field(None, max_length=2000)  # "" la toglie
    attivo: bool | None = None
    note: str | None = None
    esterno: bool | None = None  # AURA riservatezza: interno = nella rete dell'ente


def _vista_mcp(m: ServerMcp) -> dict:
    return {
        "id": m.id, "codice": m.codice, "nome": m.nome, "descrizione": m.descrizione, "url": m.url,
        "url_alternativo": m.url_alternativo, "intestazione": m.intestazione,
        "chiave_impostata": bool(m.segreto_cifrato), "attivo": m.attivo, "predefinito": m.predefinito,
        "esterno": m.esterno is not False,
        "sorgente": m.sorgente, "licenza": m.licenza, "note": m.note,
        "ultima_prova": m.ultima_prova.isoformat() if m.ultima_prova else None, "ultimo_esito": m.ultimo_esito,
        "ultimo_messaggio": m.ultimo_messaggio, "strumenti": m.strumenti or [],
    }  # fmt: skip


async def _server_mcp(server_id: str) -> ServerMcp:
    m = await db().get(ServerMcp, server_id)
    if m is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Server MCP non trovato")
    return m


def intestazioni_mcp(m: ServerMcp, chiave_cifratura: str) -> dict[str, str]:
    """Intestazione di autenticazione del server (Authorization con «Bearer» se manca)."""
    if not (m.segreto_cifrato and m.intestazione):
        return {}
    chiave = _decifra(m.segreto_cifrato, chiave_cifratura, "La chiave del server MCP")
    if m.intestazione.lower() == "authorization" and not chiave.lower().startswith(("bearer ", "basic ")):
        chiave = f"Bearer {chiave}"
    return {m.intestazione: chiave}


@bp.get("/mcp")
@puo_vedere
async def server_mcp():
    righe = await db().scalars(select(ServerMcp).order_by(ServerMcp.predefinito.desc(), ServerMcp.nome))
    return {"server": [_vista_mcp(m) for m in righe]}


@bp.post("/mcp")
@amministratore_ente
async def aggiungi_server_mcp():
    dati = corpo(ServerMcpIn)
    sessione = db()
    if await sessione.scalar(select(ServerMcp.id).where(ServerMcp.codice == dati.codice)):
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già un server con questo codice")
    m = ServerMcp(**dati.model_dump(), attivo=False, predefinito=False)
    sessione.add(m)
    await sessione.flush()
    audit(sessione, utente(), "server_mcp", m.id, "CREATO", {"codice": m.codice})
    await sessione.commit()
    return _vista_mcp(m), HTTPStatus.CREATED


@bp.route("/mcp/<server_id>", methods=["PATCH", "PUT"])
@amministratore_ente
async def modifica_server_mcp(server_id: str):
    m = await _server_mcp(server_id)
    dati = corpo(ServerMcpModifica).model_dump(exclude_unset=True)
    campi = list(dati)  # per il registro (senza valori: la chiave non si registra)
    if "chiave" in dati:
        chiave = (dati.pop("chiave") or "").strip()
        if not chiave:
            m.segreto_cifrato = None
        else:
            try:
                m.segreto_cifrato = _cifra(chiave, impostazioni().chiave_cifratura)
            except ErroreCifratura as e:
                raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    for campo, valore in dati.items():
        if campo in ("nome", "attivo", "esterno") and valore is None:
            continue
        setattr(m, campo, (valore or None) if campo in ("url", "intestazione") else valore)
    if m.attivo and not m.url:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per attivare il server serve l'indirizzo")
    sessione = db()
    audit(sessione, utente(), "server_mcp", m.id, "MODIFICATO", {"campi": sorted(campi)})
    await sessione.commit()
    return _vista_mcp(m)


@bp.delete("/mcp/<server_id>")
@amministratore_ente
async def elimina_server_mcp(server_id: str):
    m = await _server_mcp(server_id)
    if m.predefinito:
        raise ErroreApi(HTTPStatus.CONFLICT, "I server predefiniti non si eliminano: si possono disattivare")
    sessione = db()
    audit(sessione, utente(), "server_mcp", m.id, "ELIMINATO", {"codice": m.codice})
    await sessione.delete(m)
    await sessione.commit()
    return nessun_contenuto()


@bp.post("/mcp/<server_id>/prova")
@puo_usare
async def prova_server_mcp(server_id: str):
    """Si collega al server ed elenca gli strumenti; salva l'esito."""
    m = await _server_mcp(server_id)
    if not m.url:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Manca l'indirizzo del server")
    m.ultima_prova = datetime.now().replace(microsecond=0)
    # AURA riservatezza: la prova manda solo la stretta di mano e la richiesta degli strumenti
    # (nessun testo dell'utente), ma un server esterno passa comunque dal controllo e dal registro
    decisione = await riservatezza.consenti_uscita(
        riservatezza.Destinazione(nome=f"Server MCP {m.nome}", tipo=riservatezza.MCP, url=m.url,
                                  interna=not m.esterno),
        "", sessione=db(), contesto=riservatezza.ContestoUscita(contesto="prova server MCP"))  # fmt: skip
    if not decisione.consentita:
        m.ultimo_esito, m.ultimo_messaggio = "ERRORE", decisione.motivo
        await db().commit()
        return _vista_mcp(m)
    try:
        esito = await mcp_client.prova(m.url, intestazioni_mcp(m, impostazioni().chiave_cifratura),
                                       http=_http_mcp())
        m.ultimo_esito, m.strumenti = "OK", esito.strumenti
        nome = " ".join(str(x) for x in (esito.server.get("name"), esito.server.get("version")) if x)
        m.ultimo_messaggio = f"{nome or 'Server'}: {len(esito.strumenti)} strumenti" + (
            " (senza sessione)" if esito.senza_sessione else "")
    except (mcp_client.ErroreMcp, ErroreCifratura) as e:
        m.ultimo_esito, m.ultimo_messaggio = "ERRORE", str(e)[:2000]
    await db().commit()
    return _vista_mcp(m)


_HTTP_MCP = None  # i test sostituiscono il client HTTP


def _http_mcp():
    return _HTTP_MCP


# --- Popola da banche dati ----------------------------------------------------------------------
# Comuni (ISTAT), catasto (Zornade), contratti e operatori (BDNCP di ANAC): il worker scarica dalla
# fonte nella tabella popola_dati (lavoro POPOLA_SCARICA); qui l'anteprima confronta con NocoBase
# (nuovi, già presenti uguali, già presenti ma diversi) e la conferma importa i nuovi scelti e
# aggiorna i diversi scelti (common/archivi/popola.py). Le sedi vengono dal censimento MEF; le loro
# POSIZIONI (latitudine/longitudine) dall'indirizzario ANNCSU (common/archivi/anncsu.py): qui si
# accoda lo scaricamento con l'elenco delle sedi da abbinare, il worker abbina, l'anteprima confronta
# con le coordinate attuali e l'importazione scrive solo quelle delle sedi spuntate.

from common.archivi import anac as _anac, anncsu as _anncsu, istat as _istat, popola as _banche, zornade as _zornade  # noqa: E402
from common.archivi.modelli import DatoPopola  # noqa: E402
from sqlalchemy import func as _func  # noqa: E402
from common.nocobase import scrittura as _scrittura  # noqa: E402
from common.nocobase.modelli import Ambito as _Ambito, Comune as _Comune, Sede as _Sede  # noqa: E402

_TIPOLOGIE_URL = {"comuni": _banche.COMUNI, "posizioni": _banche.POSIZIONI, "catasto": _banche.CATASTO, "contratti": _banche.CONTRATTI,
                  "operatori": _banche.OPERATORI}  # fmt: skip


class PopolaScaricaIn(BaseModel):
    url: str | None = Field(None, max_length=500, pattern=r"^https?://\S+$")  # comuni: ISTAT; posizioni: ANNCSU
    regione: str | None = Field(None, max_length=4, pattern=r"^[A-Za-z]{3,4}$")  # posizioni: file regionale ANNCSU
    province: list[str] | None = None  # posizioni: sigle delle province delle sedi
    comune_id: int | None = None  # catasto: comune di NocoBase
    foglio: str | None = Field(None, max_length=200, pattern=r"^[0-9A-Za-z, ]*$")  # uno o più fogli, con la virgola
    particella: str | None = Field(None, max_length=20)
    sezione: str | None = Field(None, max_length=10)
    anno: int | None = Field(None, ge=2010, le=2100)  # contratti e operatori
    codice_fiscale: str | None = Field(None, max_length=16, pattern=r"^[0-9A-Za-z]*$")
    mesi: list[int] | None = None


class PopolaIn(BaseModel):
    conferma: bool = False
    nuovi: list[str] | str | None = None  # chiavi da importare, o "tutti"
    aggiorna: list[str] | str | None = None  # chiavi dei diversi da aggiornare, o "tutti"
    province: list[str] | None = None  # comuni: sigle delle province scelte
    ambiti: dict[str, int] | None = None  # comuni: ambito per provincia dei comuni nuovi
    sede_id: int | None = None  # catasto: sede delle particelle nuove
    anno: int | None = None
    testo: str | None = Field(None, max_length=200)  # contratti: parole dell'oggetto dei CIG nuovi
    anche_con_posizione: bool = False  # posizioni: proporre anche le sedi che hanno già le coordinate


def _tipologia(nome: str) -> str:
    if nome not in _TIPOLOGIE_URL:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tipologia non prevista")
    return _TIPOLOGIE_URL[nome]


def _dbn_popola():
    dbn = db_nocobase_ente()
    if dbn is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Le tabelle in archivio non sono di questo ente")
    return dbn


async def _ultimo_scaricamento(tipologia: str) -> LavoroArchivi | None:
    righe = (await db().scalars(
        select(LavoroArchivi).where(LavoroArchivi.ente_id == ente_id(), LavoroArchivi.tipo == TipoLavoroArchivi.POPOLA_SCARICA)
        .order_by(LavoroArchivi.created_at.desc()).limit(30))).all()  # fmt: skip
    anac = {_banche.CONTRATTI: "ANAC", _banche.OPERATORI: "ANAC"}
    cercata = anac.get(tipologia, tipologia)
    return next((x for x in righe if (x.richiesta or {}).get("tipologia") == cercata), None)


@bp.get("/popola")
@puo_vedere
async def stato_popola():
    sessione = db()
    riepilogo = await _banche.riepilogo(sessione, ente_id())
    for t in _banche.TIPOLOGIE:
        ultimo = await _ultimo_scaricamento(t)
        riepilogo[t]["ultimo_scaricamento"] = out(LavoroOut, ultimo) if ultimo else None
    server = await sessione.scalar(select(ServerMcp).where(ServerMcp.codice == _zornade.CODICE_SERVER))
    return {
        "tipologie": riepilogo,
        "copia_anac": await _banche.copia_anac(sessione, ente_id()),
        "predefiniti": {"url_istat": _istat.URL_ISTAT, "pagina_istat": _istat.PAGINA_ISTAT,
                        "anno": datetime.now().year - 1, "codice_fiscale": _cf_ente(), "url_anac": _anac.BASE,
                        "url_anncsu": _anncsu.URL_ANNCSU, "regione_anncsu": _anncsu.REGIONE_PREDEFINITA,
                        "regioni_anncsu": [{"codice": k, "nome": v} for k, v in _anncsu.REGIONI.items()],
                        "province_anncsu": list(_anncsu.PROVINCE_PREDEFINITE), "pagina_anncsu": _anncsu.PAGINA_ANNCSU,
                        "sistema_anncsu": _anncsu.SISTEMA},
        "zornade": {"configurato": bool(server and server.url), "chiave": bool(server and server.segreto_cifrato),
                    "attivo": bool(server and server.attivo)},
        "attribuzioni": {_banche.COMUNI: _istat.ATTRIBUZIONE, _banche.POSIZIONI: _anncsu.ATTRIBUZIONE,
                         _banche.CATASTO: _zornade.ATTRIBUZIONE,
                         _banche.CONTRATTI: _anac.ATTRIBUZIONE, _banche.OPERATORI: _anac.ATTRIBUZIONE},
    }  # fmt: skip


@bp.get("/popola/comuni/province")
@puo_vedere
async def popola_province():
    """Regioni e province dell'elenco ISTAT scaricato (per il doppio elenco della pagina)."""
    righe = [d.dati for d in await _banche.righe(db(), ente_id(), _banche.COMUNI)]
    return {"regioni": _istat.regioni_province(righe)}


@bp.get("/popola/riferimenti")
@puo_vedere
async def popola_riferimenti():
    """Ambiti, comuni e sedi di NocoBase (scelta del comune e della sede per il catasto)."""
    dbn = _dbn_popola()
    ambiti = (await dbn.scalars((await _scrittura.seleziona(dbn, _Ambito)).order_by(_Ambito.numero))).all()
    comuni = (await dbn.scalars((await _scrittura.seleziona(dbn, _Comune)).order_by(_Comune.denominazione))).all()
    sedi = (await dbn.scalars((await _scrittura.seleziona(dbn, _Sede)).order_by(_Sede.codice))).all()
    return {
        "ambiti": [{"id": a.id, "numero": a.numero, "nome": a.nome} for a in ambiti],
        "comuni": [{"id": c.id, "denominazione": c.denominazione, "provincia": c.provincia,
                    "codice_istat": c.codice_istat} for c in comuni],
        "sedi": [{"id": s.id, "codice": s.codice, "denominazione": s.denominazione, "comune_id": s.comune_id} for s in sedi],
    }  # fmt: skip


@bp.post("/popola/<nome>/scarica")
@puo_usare
async def popola_scarica(nome: str):
    """Accoda lo scaricamento dalla fonte (worker). Contratti e operatori: un solo scaricamento ANAC."""
    tipologia = _tipologia(nome)
    dati = corpo(PopolaScaricaIn) if _ha_corpo() else PopolaScaricaIn()
    richiesta: dict = {"tipologia": tipologia}
    if dati.url and tipologia in (_banche.COMUNI, _banche.POSIZIONI):
        await _controlla_indirizzo(_anncsu.url_regione(dati.url, dati.regione) if tipologia == _banche.POSIZIONI
                                   else dati.url)  # fmt: skip
    if tipologia == _banche.COMUNI:
        richiesta["url"] = dati.url or _istat.URL_ISTAT
    elif tipologia == _banche.POSIZIONI:
        regione = (dati.regione or _anncsu.REGIONE_PREDEFINITA).upper()
        if not regione:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegliere la regione dell'ANNCSU")
        if regione not in _anncsu.REGIONI:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Regione ANNCSU non prevista: {regione}")
        province = sorted({p.strip().upper() for p in dati.province or [] if p and p.strip()})
        sedi = await _banche.sedi_da_posizionare(_dbn_popola(), province)
        if not sedi:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessuna sede valida con indirizzo e comune"
                            + (f" nelle province {', '.join(province)}" if province else ""))
        # l'elenco delle sedi va al worker (che non legge NocoBase); il worker lo toglie a lavoro finito
        richiesta |= {"url": _anncsu.url_regione(dati.url, regione), "regione": regione, "province": province,
                      "sedi": sedi}  # fmt: skip
    elif tipologia == _banche.CATASTO:
        if not dati.comune_id or not (dati.foglio or "").strip(" ,"):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il comune e almeno un foglio")
        dbn = _dbn_popola()
        comune = await _scrittura.leggi(dbn, _Comune, dati.comune_id)
        if comune is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Comune non trovato")
        server = await db().scalar(select(ServerMcp).where(ServerMcp.codice == _zornade.CODICE_SERVER))
        if server is None or not server.url or not server.segreto_cifrato:
            raise ErroreApi(HTTPStatus.CONFLICT, "Configurare indirizzo e chiave di Zornade in Archivi → Server MCP")
        richiesta |= {"comune_id": comune.id, "comune": comune.denominazione, "foglio": dati.foglio.strip(" ,"),
                      "particella": dati.particella or None, "sezione": dati.sezione or None}  # fmt: skip
    else:
        mesi = sorted({m for m in dati.mesi or [] if 1 <= m <= 12})
        richiesta = {"tipologia": "ANAC", "anno": dati.anno or datetime.now().year - 1,
                     "codice_fiscale": (dati.codice_fiscale or _cf_ente(obbligatorio=True)).upper(), "mesi": mesi}  # fmt: skip
    sessione = db()
    in_corso = await _ultimo_scaricamento(tipologia)
    if in_corso is not None and in_corso.stato in ("IN_CODA", "IN_CORSO"):
        if in_corso.stato == "IN_CODA":
            await notifica(coda.ARCHIVI, {"lavoro_id": in_corso.id})
        return out(LavoroOut, in_corso), HTTPStatus.ACCEPTED
    lavoro = _lavoro(TipoLavoroArchivi.POPOLA_SCARICA, richiesta=richiesta)
    sessione.add(lavoro)
    await sessione.commit()
    await notifica(coda.ARCHIVI, {"lavoro_id": lavoro.id})
    return out(LavoroOut, lavoro), HTTPStatus.ACCEPTED


@bp.post("/popola/<nome>")
@puo_usare
async def popola_anteprima(nome: str):
    """Senza `conferma`: anteprima (nuovi, uguali, diversi). Con `conferma`: importa i `nuovi`
    scelti e aggiorna i diversi in `aggiorna`; poi restituisce il nuovo confronto."""
    tipologia = _tipologia(nome)
    dati = corpo(PopolaIn) if _ha_corpo() else PopolaIn()
    sessione = db()
    n = await sessione.scalar(select(_func.count()).select_from(DatoPopola).where(
        DatoPopola.ente_id == ente_id(), DatoPopola.tipologia == tipologia))
    if not n and not (tipologia in (_banche.CONTRATTI, _banche.OPERATORI) and await _banche.copia_anac(sessione, ente_id())):
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima scaricare i dati dalla fonte")
    dbn = _dbn_popola()
    parametri = dati.model_dump()
    esito = {"inseriti": 0, "aggiornati": 0, "saltati": 0}
    if dati.conferma:
        try:
            esito = await _banche.APPLICAZIONI[tipologia](sessione, dbn, ente_id(), utente().username, parametri)
        except ValueError as e:
            await dbn.rollback()
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
        except DBAPIError as e:
            await dbn.rollback()
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database dell'archivio ha rifiutato: {messaggio_errore(e)}") from e
        await dbn.commit()
    risultato = await _banche.confronta(tipologia, sessione, dbn, ente_id(), parametri)
    risultato |= esito | {"tipologia": tipologia, "applicata": dati.conferma, "esito": "OK"}
    if dati.conferma:
        if tipologia == _banche.POSIZIONI:
            risultato["messaggio"] = (f"Posizione scritta per {esito['aggiornati']} sedi"
                                      + (f", {esito['saltati']} saltate (senza punto ANNCSU)" if esito["saltati"] else "")
                                      + f". {risultato['messaggio']}")  # fmt: skip
        else:
            risultato["messaggio"] = (f"{esito['inseriti']} importati, {esito['aggiornati']} aggiornati"
                                      + (f", {esito['saltati']} saltati (manca l'ambito)" if esito["saltati"] else "")
                                      + f". {risultato['messaggio']}")  # fmt: skip
        riepilogo = {k: v for k, v in risultato.items() if not isinstance(v, (list, dict))}
        sessione.add(_lavoro(TipoLavoroArchivi.POPOLA_IMPORTA, richiesta={"tipologia": tipologia},
                             stato="COMPLETATA", risultato=riepilogo))  # fmt: skip
        audit(sessione, utente(), "popola_banche_dati", ente_id(), tipologia, esito)
        await sessione.commit()
    return risultato
