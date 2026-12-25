"""AURA – BIM → ACDat (24/12/2026, progettazione/aura_acdat.md): collegamenti con ACDat esterni secondo OpenCDE.

- collegamenti: indirizzo, accesso e segreti li cambia solo un amministratore; i segreti entrano e non escono mai;
- accesso OAuth2: ognuno collega il proprio account dell'ACDat; `/ritorno` è l'unico indirizzo da registrare nell'ACDat, per
  l'accesso e per la scelta o l'invio dei documenti;
- progetti associati a sede e contratto, documenti da prendere (li scarica il worker), segnalazioni e conflitti;
- **invio in due passi**: `POST /invii/<cosa>/anteprima` non manda niente e dà un'impronta; `POST /invii/<id>/conferma` vale
  solo per quella impronta, una volta, entro 15 minuti, e solo se intanto non è cambiato niente.

Il cookie di sessione è SameSite=Strict: al ritorno dall'ACDat il browser non lo manda. Chi torna si riconosce da un cookie
proprio, Lax, limitato a `/ritorno`, legato a quell'operazione."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import uuid
from datetime import date, datetime, timedelta
from html import escape
from http import HTTPStatus
from typing import Annotated, Any, Literal

from flask import Blueprint, Response, request, send_file
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, or_, select, update

from auth.gruppi import richiede_voce
from deps import audit, db, db_nocobase, db_nocobase_ente, ente_id, ente_richiesta, impostazioni, richiede_ente_nocobase, risorse, utente
from web import ErroreApi, corpo, nessun_contenuto
from common import percorsi, riservatezza
from common.acdat import accesso as ACC
from common.acdat import capacita as K
from common.acdat import documenti as D
from common.acdat import segnalazioni as S
from common.acdat.allineamento import allinea_progetto
from common.acdat.cliente import normalizza_base
from common.acdat.modelli import (ACCESSI, ACCESSO, ALLINEATA, ANNULLATA, ANTEPRIMA, ATTESA, CONFLITTO, ERRORE, FATTA, IGNORATO, IMPORTATO, IN_CODA,
                                  IN_CORSO, INVIO_DOCUMENTI, INVIO_SEGNALAZIONI, MAI, MODIFICATA_QUI, OAUTH2, PRONTA, PROPOSTO, SELEZIONE,
                                  AcdatAccesso, AcdatCollegamento, AcdatDocumento, AcdatOperazione, AcdatProgetto, AcdatRegistro, AcdatSegnalazione,
                                  registra)  # fmt: skip
from common.acdat.rete import (AccessoNecessario, ErroreAcdat, IndirizzoRifiutato, Irraggiungibile, NonPermesso, Politica, normalizza_host,
                               origine, pulito)  # fmt: skip
from common.bim import archivio as A
from common.bim.modelli import DISCIPLINE, FASI, PRONTO, BimModello, BimSegnalazione, BimVersione, adesso
from common.cifratura import ErroreCifratura, cifra
from common.models import Ruolo, User
from common.nocobase import scrittura
from common.nocobase.modelli import Contratto, Sede

log = logging.getLogger("atti_api.acdat")
bp = Blueprint("acdat", __name__, url_prefix="/api/v1/bim/acdat")

RITORNO = "/api/v1/bim/acdat/ritorno"
COOKIE = "aura_acdat_"
VALE_ANTEPRIMA = timedelta(minutes=15)
VALE_BROWSER = timedelta(hours=1)
TEMPO_API = 90.0  # oltre, la richiesta del browser scade: ci pensa il giro del worker
_HTTP = None  # client finto nelle prove


@bp.errorhandler(ErroreAcdat)
def errore_acdat(e: ErroreAcdat):
    stato = (HTTPStatus.BAD_GATEWAY if isinstance(e, Irraggiungibile) else HTTPStatus.CONFLICT if isinstance(e, AccessoNecessario | K.CapacitaMancante | NonPermesso)
             else HTTPStatus.UNPROCESSABLE_ENTITY)  # fmt: skip
    return {"detail": str(e), "codice": type(e).__name__}, stato


bp.register_error_handler(D.ErroreDocumento, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))
bp.register_error_handler(A.ErroreArchivio, lambda e: ({"detail": str(e)}, e.stato))


def _voce(livello: str):
    return richiede_voce("bim", livello, scheda=lambda _kw: "acdat")


def _solo_admin() -> None:
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "I collegamenti li configura solo un amministratore")


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date | datetime) else v


def _campi(o, *nomi: str) -> dict[str, Any]:
    return {n: _iso(getattr(o, n)) for n in nomi}


def _ritorno() -> str:
    """Da registrare nell'ACDat, uguale lettera per lettera: il dominio dell'ente, dopo X-Forwarded-*."""
    return f"{request.scheme}://{request.host}{RITORNO}"


def _sessioni():
    return risorse().sessionmaker


# --- collegamenti ------------------------------------------------------------------------------------------------

Testo = Annotated[str, StringConstraints(strip_whitespace=True)]
Id = Annotated[int, Field(gt=0)]


class CollegamentoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: Annotated[Testo, Field(min_length=1, max_length=150)]
    url_base: Annotated[Testo, Field(min_length=1, max_length=500)]
    tipo_accesso: Literal[ACCESSI] = OAUTH2
    client_id: Annotated[Testo, Field(max_length=255)] | None = None
    segreto: Annotated[Testo, Field(max_length=5000)] | None = None  # client secret, token o password: solo in entrata
    ambito: Annotated[Testo, Field(max_length=500)] | None = None
    segreto_nel_corpo: bool = False
    host_ammessi: list[Annotated[Testo, Field(max_length=255)]] = Field(default_factory=list, max_length=30)
    rete_interna: bool = False
    attivo: bool = True
    massimo_mb: int = Field(default=500, ge=1, le=10_240)


class CollegamentoModifica(CollegamentoIn):
    nome: Annotated[Testo, Field(min_length=1, max_length=150)] = "-"
    url_base: Annotated[Testo, Field(min_length=1, max_length=500)] = "-"
    togli_segreto: bool = False


async def _collegamento(id_: str) -> AcdatCollegamento:
    c = await db().scalar(select(AcdatCollegamento).where(AcdatCollegamento.id == id_, AcdatCollegamento.ente_id == ente_id(),
                                                          AcdatCollegamento.eliminato_il.is_(None)))  # fmt: skip
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Collegamento non trovato")
    return c


async def _collegamento_out(c: AcdatCollegamento) -> dict[str, Any]:
    accessi = (await db().scalars(select(AcdatAccesso).where(AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id != ""))).all()
    mio = next((a for a in accessi if a.user_id == utente().id), None)
    servizio = next((a for a in accessi if a.id == c.accesso_servizio), None)
    matrice, stato = K.con_prove(c), c.capacita or {}
    admin = utente().ha_ruolo(Ruolo.ADMIN)
    return {
        **_campi(c, "id", "nome", "url_base", "tipo_accesso", "ambito", "segreto_nel_corpo", "rete_interna", "attivo", "massimo_mb", "stato", "esito",
                 "verificato_il", "riuscito_il", "prossima_verifica", "creato_il", "modificato_da"),
        "client_id": c.client_id if admin else None, "host_ammessi": c.host_ammessi or [], "segreto_impostato": bool(c.segreto_cifrato),
        "api": [{k: d.get(k) for k in ("api", "versione", "usabile", "motivo")} | {"in_uso": (stato.get("api") or {}).get(d["api"], {}).get("versione") == d["versione"]}
                for d in stato.get("dichiarate") or []],
        "capacita": [{"chiave": k, "nome": K.CAPACITA[k], **{x: v.get(x) for x in ("esito", "usabile", "motivo", "versione")}} for k, v in matrice.items()],
        "mio_accesso": {"account": mio.account, "valido": mio.valido, "dal": _iso(mio.creato_il)} if mio else None,
        "accesso_servizio": {"utente": servizio.username, "account": servizio.account, "valido": servizio.valido} if servizio else None,
        "account_collegati": len(accessi), "ritorno": _ritorno(), "modificabile": admin,
    }  # fmt: skip


async def _applica(c: AcdatCollegamento, dati: dict[str, Any]) -> bool:
    """Valori controllati sul collegamento; vero se è cambiato dove si va o chi si è (l'accesso di prima non vale più)."""
    prima = (origine(c.url_base) if c.url_base else None, c.tipo_accesso, c.client_id)
    if "url_base" in dati:
        dati["url_base"] = normalizza_base(dati["url_base"])
    if "host_ammessi" in dati:
        host = [normalizza_host(h) for h in dati["host_ammessi"] or [] if h]
        if None in host:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Host ammessi: un nome per riga, senza https:// (es. deposito.example.org o .example.org)")
        dati["host_ammessi"] = list(dict.fromkeys(host))
    segreto, togli = dati.pop("segreto", None), dati.pop("togli_segreto", False)
    for k, v in dati.items():
        if v is not None or k in ("client_id", "ambito"):
            setattr(c, k, v or None if isinstance(v, str) else v)
    p = ACC.politica(c)
    p.controlla(c.url_base, "Indirizzo dell'ACDat")
    if "?" in c.url_base or "#" in c.url_base:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'indirizzo dell'ACDat va scritto senza parametri")
    try:
        await p.controlla_dns(c.url_base, "Indirizzo dell'ACDat")
    except Irraggiungibile:
        pass  # può essere spento o non ancora nel DNS: lo dirà la verifica
    if segreto:
        try:
            c.segreto_cifrato = cifra(segreto, impostazioni().chiave_cifratura)
        except ErroreCifratura as e:
            raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    elif togli:
        c.segreto_cifrato = None
    cambiato = prima[0] is not None and prima != (origine(c.url_base), c.tipo_accesso, c.client_id)
    if cambiato and not segreto:
        c.segreto_cifrato = None  # il segreto di un servizio non si manda a un altro
    if c.tipo_accesso != OAUTH2 and not c.segreto_cifrato and c.attivo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Manca il segreto: client secret, token o password")
    if c.tipo_accesso != "bearer" and not c.client_id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Manca l'identificativo del client (o il nome utente)")
    return cambiato


@bp.get("/collegamenti")
@_voce("mostra")
async def elenco_collegamenti():
    righe = (await db().scalars(select(AcdatCollegamento).where(AcdatCollegamento.ente_id == ente_id(), AcdatCollegamento.eliminato_il.is_(None))
                                .order_by(AcdatCollegamento.nome))).all()  # fmt: skip
    return {"collegamenti": [await _collegamento_out(c) for c in righe], "ritorno": _ritorno(), "amministratore": utente().ha_ruolo(Ruolo.ADMIN),
            "cifratura": bool(impostazioni().chiave_cifratura)}  # fmt: skip


@bp.post("/collegamenti")
@_voce("usa")
async def nuovo_collegamento():
    _solo_admin()
    c = AcdatCollegamento(id=str(uuid.uuid4()), ente_id=ente_id(), url_base="", stato=MAI, segreto_nel_corpo=False, rete_interna=False, attivo=True,
                          creato_da=utente().username, modificato_da=utente().username, aggiornato_il=adesso())  # fmt: skip
    await _applica(c, corpo(CollegamentoIn).model_dump())
    db().add(c)
    await db().flush()
    registra(db(), c, "collegamento_creato", utente=utente().username)
    audit(db(), utente(), "acdat_collegamento", c.id, "CREAZIONE", {"nome": c.nome, "host": origine(c.url_base)[1]})
    await db().commit()
    return await _collegamento_out(await _verifica(c)), HTTPStatus.CREATED


@bp.patch("/collegamenti/<id_>")
@_voce("usa")
async def modifica_collegamento(id_: str):
    _solo_admin()
    c = await _collegamento(id_)
    dati = corpo(CollegamentoModifica).model_dump(exclude_unset=True)
    campi = sorted(dati)
    if await _applica(c, dati):  # altro servizio o altro client: token, matrice e prove di prima non valgono più
        await db().execute(AcdatAccesso.__table__.delete().where(AcdatAccesso.collegamento_id == c.id))
        c.accesso_servizio, c.capacita, c.prove, c.stato, c.esito, c.riuscito_il = None, None, None, MAI, None, None
    c.modificato_da, c.aggiornato_il = utente().username, adesso()
    registra(db(), c, "collegamento_modificato", utente=utente().username, dettaglio={"campi": campi})
    audit(db(), utente(), "acdat_collegamento", c.id, "MODIFICA", {"campi": campi})
    await db().commit()
    return await _collegamento_out(await _verifica(c) if c.attivo else c)


@bp.delete("/collegamenti/<id_>")
@_voce("usa")
async def elimina_collegamento(id_: str):
    """Logica: restano progetti, documenti e registro; segreti e token si cancellano davvero."""
    _solo_admin()
    c = await _collegamento(id_)
    c.eliminato_il, c.attivo, c.segreto_cifrato, c.accesso_servizio = adesso(), False, None, None
    await db().execute(AcdatAccesso.__table__.delete().where(AcdatAccesso.collegamento_id == c.id))
    await db().execute(update(AcdatOperazione).where(AcdatOperazione.collegamento_id == c.id, AcdatOperazione.stato.in_((ANTEPRIMA, ATTESA, PRONTA)))
                       .values(stato=ANNULLATA, segreti_cifrati=None, finita_il=adesso()))  # fmt: skip
    registra(db(), c, "collegamento_eliminato", utente=utente().username)
    audit(db(), utente(), "acdat_collegamento", c.id, "ELIMINAZIONE", {"nome": c.nome})
    await db().commit()
    return nessun_contenuto()


async def _verifica(c: AcdatCollegamento, user_id: str | None = None) -> AcdatCollegamento:
    v = await K.verifica(_sessioni(), impostazioni(), c.id, user_id=user_id or utente().id, utente=utente().username if user_id is None else None, http=_HTTP)
    if v is not None:
        await db().commit()  # chiude la lettura di prima: con REPEATABLE READ non si vedrebbe l'esito, scritto da un'altra sessione
        await db().refresh(c)
    return c


@bp.post("/collegamenti/<id_>/verifica")
@_voce("usa")
async def verifica_collegamento(id_: str):
    """Che cosa offre il servizio: solo letture."""
    c = await _collegamento(id_)
    if not c.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il collegamento è disattivato")
    return await _collegamento_out(await _verifica(c))


# --- operazioni nel browser: accesso, scelta, invio -----------------------------------------------------------------


def _operazione(c: AcdatCollegamento, tipo: str, vale: timedelta, **campi) -> AcdatOperazione:
    o = AcdatOperazione(id=str(uuid.uuid4()), ente_id=ente_id(), collegamento_id=c.id, user_id=utente().id, username=utente().username, tipo=tipo,
                        scade_il=adesso() + vale, creato_il=adesso(), **campi)  # fmt: skip
    db().add(o)
    return o


def _segreti(o: AcdatOperazione, testo: str) -> None:
    try:
        o.segreti_cifrati = cifra(testo, impostazioni().chiave_cifratura)
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e


def _apri_browser(o: AcdatOperazione, url: str, gettone: str) -> Response:
    """L'indirizzo da aprire, con il cookie che al ritorno riconosce il browser. Lax: il ritorno parte da un altro sito."""
    r = Response(json.dumps({"operazione": o.id, "url": url, "scade_il": _iso(o.scade_il)}), mimetype="application/json")
    r.headers["Cache-Control"] = "no-store"
    r.set_cookie(COOKIE + o.id.replace("-", "")[:16], f"{o.id}.{gettone}", max_age=int(VALE_BROWSER.total_seconds()), httponly=True,
                 secure=impostazioni().cookie_secure, samesite="Lax", path=RITORNO)  # fmt: skip
    return r


async def _chi(c: AcdatCollegamento, scrive: bool = False) -> str:
    return await ACC.utente_da_usare(db(), c, utente().id, scrive)


def _cliente(c: AcdatCollegamento, chi: str = "", anonimo: bool = False):
    return ACC.crea_cliente(_sessioni(), impostazioni(), c, chi, anonimo=anonimo, http=_HTTP)


def _impronta(testo: str) -> str:
    return hashlib.sha256(testo.encode()).hexdigest()


async def _una_sola(c: AcdatCollegamento, tipo: str) -> None:
    """Il ritorno dall'ACDat non dice di quale operazione è: ne resta aperta una sola per persona, collegamento e tipo."""
    await db().execute(update(AcdatOperazione).where(
        AcdatOperazione.collegamento_id == c.id, AcdatOperazione.user_id == utente().id, AcdatOperazione.tipo == tipo, AcdatOperazione.stato == ATTESA)
        .values(stato=ANNULLATA, errore="Ne hai cominciata un'altra", segreti_cifrati=None, finita_il=adesso()))  # fmt: skip


class AccessoIn(BaseModel):
    per_servizio: bool = False


@bp.post("/collegamenti/<id_>/accesso")
@_voce("usa")
async def collega_account(id_: str):
    """OAuth2 authorization code con PKCE. [per_servizio]: l'amministratore usa questo account anche per i lavori automatici."""
    c = await _collegamento(id_)
    dati = corpo(AccessoIn) if request.get_data(cache=True) else AccessoIn()
    if dati.per_servizio:
        _solo_admin()
    if c.tipo_accesso != OAUTH2:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo collegamento usa le credenziali scritte dall'amministratore: non serve collegare un account")
    if not c.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il collegamento è disattivato")
    verificatore, sfida = ACC.nuovo_verificatore()
    gettone = secrets.token_urlsafe(32)
    async with _cliente(c, anonimo=True) as cliente:
        url = await ACC.indirizzo_autorizzazione(cliente, c, _ritorno(), gettone, sfida)
    await _una_sola(c, ACCESSO)
    o = _operazione(c, ACCESSO, VALE_BROWSER, stato=ATTESA, gettone=_impronta(gettone), dati={"per_servizio": dati.per_servizio, "ritorno": _ritorno()})
    _segreti(o, verificatore)
    await db().commit()
    return _apri_browser(o, url, gettone)


@bp.delete("/collegamenti/<id_>/accesso")
@_voce("usa")
async def scollega_account(id_: str):
    """Cancella i token di chi chiede. Il consenso dato nell'ACDat si toglie nell'ACDat."""
    c = await _collegamento(id_)
    a = await db().scalar(select(AcdatAccesso).where(AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id == utente().id))
    if a is not None:
        if c.accesso_servizio == a.id:
            c.accesso_servizio = None
        await db().delete(a)
        registra(db(), c, "account_scollegato", utente=utente().username)
        await db().commit()
    return await _collegamento_out(c)


def _pagina(titolo: str, testo: str, stato: int = 200) -> Response:
    html = (f'<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>AURA – {escape(titolo)}</title></head><body><main><h1>{escape(titolo)}</h1><p>{escape(testo)}</p>"
            f"<p>Puoi chiudere questa scheda e tornare ad AURA.</p></main></body></html>")  # fmt: skip
    r = Response(html, status=stato, mimetype="text/html")
    r.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                      "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"})  # fmt: skip
    return r


async def _tornate() -> list[AcdatOperazione]:
    """Le operazioni aperte di questo browser, dalla più recente, con il gettone giusto e la persona ancora attiva."""
    coppie = dict(v.split(".", 1) for k, v in request.cookies.items() if k.startswith(COOKIE) and "." in v)
    dominio = await ente_richiesta()
    if not coppie or dominio is None:
        return []
    righe = (await db().scalars(select(AcdatOperazione).join(User, User.id == AcdatOperazione.user_id).where(
        AcdatOperazione.id.in_(list(coppie)[:50]), AcdatOperazione.ente_id == dominio.id, AcdatOperazione.stato == ATTESA,
        AcdatOperazione.scade_il > adesso(), User.attivo.is_(True)).order_by(AcdatOperazione.creato_il.desc()))).all()  # fmt: skip
    return [o for o in righe if secrets.compare_digest(o.gettone or "", _impronta(coppie[o.id]))]


@bp.get("/ritorno")
async def ritorno():
    """Il browser torna dall'ACDat: accesso (code, state), documenti scelti (selected_documents_url) o invio
    (upload_documents_url). Gli indirizzi ricevuti si controllano come tutti gli altri."""
    aperte, arg = await _tornate(), request.args
    if "state" in arg or "code" in arg or "error" in arg:
        o = next((o for o in aperte if o.tipo == ACCESSO and secrets.compare_digest(o.gettone or "", _impronta(arg.get("state", "")))), None)
        return await _torna_accesso(o) if o else _scaduta()
    annullata = arg.get("user_cancelled_selection") == "true" or arg.get("user_cancelled_upload") == "true"
    for nome, tipo in (("selected_documents_url", SELEZIONE), ("upload_documents_url", INVIO_DOCUMENTI)):
        url = arg.get(nome)
        for o in (x for x in aperte if x.tipo == tipo and url):
            c = await db().get(AcdatCollegamento, o.collegamento_id)
            try:
                Politica(c.url_base, tuple(c.host_ammessi or ()), c.rete_interna).controlla(url, "Ritorno dall'ACDat")
            except IndirizzoRifiutato:
                continue
            return await (_torna_scelta(o, c, url) if tipo == SELEZIONE else _torna_invio(o, url))
    if annullata:  # lo standard usa lo stesso nome anche per l'invio; alcuni servizi ne usano un altro
        tipi = (INVIO_DOCUMENTI,) if "user_cancelled_upload" in arg else (SELEZIONE, INVIO_DOCUMENTI)
        if o := next((o for o in aperte if o.tipo in tipi), None):
            o.stato, o.errore, o.finita_il, o.segreti_cifrati = ANNULLATA, "Annullata nell'ACDat", adesso(), None
            await db().commit()
            return _pagina("Annullato", "Non è stato preso né inviato niente.")
    return _scaduta()


def _scaduta() -> Response:
    return _pagina("Operazione non riconosciuta", "È scaduta, è già finita, o è cominciata in un altro browser. Ricomincia da AURA.", 400)


async def _torna_accesso(o: AcdatOperazione) -> Response:
    c = await db().get(AcdatCollegamento, o.collegamento_id)
    presa = await db().execute(update(AcdatOperazione).where(AcdatOperazione.id == o.id, AcdatOperazione.stato == ATTESA).values(stato=IN_CORSO))
    await db().commit()
    if not presa.rowcount:
        return _scaduta()
    errore = None
    try:
        if not (codice := request.args.get("code")):
            raise AccessoNecessario("Accesso non autorizzato nell'ACDat" + (f": {pulito(request.args.get('error'), 60)}" if request.args.get("error") else ""))
        async with _cliente(c, anonimo=True) as cliente:
            token = await ACC.token_da_codice(cliente, c, impostazioni().chiave_cifratura, codice,
                                              ACC.apri(o.segreti_cifrati, impostazioni().chiave_cifratura), o.dati["ritorno"])  # fmt: skip
        a = await db().scalar(select(AcdatAccesso).where(AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id == o.user_id))
        if a is None:
            a = AcdatAccesso(id=str(uuid.uuid4()), collegamento_id=c.id, user_id=o.user_id)
            db().add(a)
        a.username, a.creato_il = o.username, adesso()
        ACC.conserva(a, token, impostazioni().chiave_cifratura)
        await db().flush()
        if o.dati.get("per_servizio"):
            c.accesso_servizio = a.id
        registra(db(), c, "account_collegato", utente=o.username, dettaglio={"lavori_automatici": bool(o.dati.get("per_servizio"))})
    except ErroreAcdat as e:
        errore = str(e)
    o = await db().get(AcdatOperazione, o.id)
    o.stato, o.errore, o.segreti_cifrati, o.finita_il = ERRORE if errore else FATTA, errore, None, adesso()
    await db().commit()
    if errore:
        return _pagina("Account non collegato", errore, 400)
    await K.verifica(_sessioni(), impostazioni(), c.id, user_id=o.user_id, utente=o.username, http=_HTTP)
    return _pagina("Account collegato", f"AURA ora può usare il tuo account di «{c.nome}», con i permessi che hai lì.")


async def _torna_scelta(o: AcdatOperazione, c: AcdatCollegamento, url: str) -> Response:
    try:
        async with _cliente(c, await ACC.utente_da_usare(db(), c, o.user_id, True)) as cliente:
            contesto, voci = await cliente.documenti_scelti(url)
    except ErroreAcdat as e:
        o.stato, o.errore, o.finita_il = ERRORE, str(e), adesso()
        await db().commit()
        return _pagina("Scelta non letta", str(e), 400)
    await S.annota(_sessioni(), c, "documenti.selezione")
    if contesto and o.progetto_id:
        await db().execute(update(AcdatProgetto).where(AcdatProgetto.id == o.progetto_id).values(contesto_documenti=contesto))
    o.dati = {**(o.dati or {}), "documenti": voci[: D.MAX_SCELTI], "scelti": len(voci)}
    o.stato, o.scade_il = PRONTA, adesso() + timedelta(days=1)
    await db().commit()
    n = len(voci)
    return _pagina("Documenti scelti", f"{'1 documento scelto' if n == 1 else f'{n} documenti scelti'}: in AURA conferma quali prendere.")


async def _torna_invio(o: AcdatOperazione, url: str) -> Response:
    _segreti(o, url)
    presa = await db().execute(update(AcdatOperazione).where(AcdatOperazione.id == o.id, AcdatOperazione.stato == ATTESA).values(stato=PRONTA))
    await db().commit()
    return _pagina("Invio avviato", "AURA sta mandando i file: l'andamento è in BIM → ACDat.") if presa.rowcount else _scaduta()


def _operazione_out(o: AcdatOperazione) -> dict[str, Any]:
    return _campi(o, "id", "tipo", "stato", "collegamento_id", "progetto_id", "errore", "esito", "scade_il", "creato_il", "finita_il", "impronta")


async def _mia_operazione(id_: str, *tipi: str, blocca: bool = False) -> AcdatOperazione:
    q = select(AcdatOperazione).where(AcdatOperazione.id == id_, AcdatOperazione.ente_id == ente_id(), AcdatOperazione.user_id == utente().id)
    o = await db().scalar(q.with_for_update() if blocca else q)
    if o is None or (tipi and o.tipo not in tipi):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Operazione non trovata")
    return o


@bp.get("/operazioni/<id_>")
@_voce("mostra")
async def leggi_operazione(id_: str):
    """Per sapere quando il passaggio nel browser è finito. Le operazioni le vede solo chi le ha cominciate."""
    o = await _mia_operazione(id_)
    r = _operazione_out(o)
    if o.tipo == SELEZIONE and o.stato == PRONTA:
        c = await _collegamento(o.collegamento_id)
        r |= {"documenti": await D.conosciuti(db(), c, o.dati["documenti"]), "scelti": o.dati["scelti"]}
    return r


@bp.delete("/operazioni/<id_>")
@_voce("usa")
async def annulla_operazione(id_: str):
    o = await _mia_operazione(id_, blocca=True)
    if o.stato not in (ANTEPRIMA, ATTESA, PRONTA) or (o.tipo == INVIO_DOCUMENTI and o.stato == PRONTA):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'operazione è già partita o finita")
    o.stato, o.finita_il, o.segreti_cifrati = ANNULLATA, adesso(), None
    await db().commit()
    return nessun_contenuto()


# --- progetti -----------------------------------------------------------------------------------------------------


class ProgettoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collegamento_id: str
    esterno_id: Annotated[Testo, Field(max_length=191)] | None = None
    nome: Annotated[Testo, Field(min_length=1, max_length=255)]
    sede_id: Id | None = None
    contratto_id: Id | None = None
    disciplina: Literal[DISCIPLINE] = "altro"
    fase: Literal[FASI] = "progetto"
    importa_nuovi: bool = False
    allinea_segnalazioni: bool = True
    ogni_minuti: int = Field(default=60, ge=0, le=10_080)


class ProgettoModifica(ProgettoIn):
    collegamento_id: str = ""
    nome: Annotated[Testo, Field(min_length=1, max_length=255)] = "-"


async def _progetto(id_: str) -> AcdatProgetto:
    p = await db().scalar(select(AcdatProgetto).join(AcdatCollegamento, AcdatCollegamento.id == AcdatProgetto.collegamento_id).where(
        AcdatProgetto.id == id_, AcdatProgetto.ente_id == ente_id(), AcdatProgetto.eliminato_il.is_(None), AcdatCollegamento.eliminato_il.is_(None)))  # fmt: skip
    if p is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Progetto non trovato")
    return p


async def _righe(modello, ids: set[int]) -> dict[int, Any]:
    dbn = db_nocobase_ente()
    if dbn is None or not ids:
        return {}
    q = (await scrittura.seleziona(dbn, modello, anche_chiusi=True)).where(modello.id.in_(ids))
    return {r.id: r for r in (await dbn.scalars(q)).all()}


async def _progetti_out(progetti: list[AcdatProgetto]) -> list[dict[str, Any]]:
    sedi = await _righe(Sede, {p.sede_id for p in progetti if p.sede_id})
    contratti = await _righe(Contratto, {p.contratto_id for p in progetti if p.contratto_id})
    nomi = dict((await db().execute(select(AcdatCollegamento.id, AcdatCollegamento.nome).where(AcdatCollegamento.ente_id == ente_id()))).all())
    conti: dict[str, dict[str, int]] = {}
    for pid, stato, n in (await db().execute(select(AcdatSegnalazione.progetto_id, AcdatSegnalazione.stato, func.count()).where(
            AcdatSegnalazione.ente_id == ente_id()).group_by(AcdatSegnalazione.progetto_id, AcdatSegnalazione.stato))).all():  # fmt: skip
        conti.setdefault(pid, {})[stato] = n
    fuori = []
    for p in progetti:
        s, k = sedi.get(p.sede_id), contratti.get(p.contratto_id)
        fuori.append({**_campi(p, "id", "collegamento_id", "esterno_id", "nome", "sede_id", "contratto_id", "disciplina", "fase", "importa_nuovi",
                               "allinea_segnalazioni", "ogni_minuti", "prossimo_il", "allineato_il", "esito"),
                      "collegamento": nomi.get(p.collegamento_id), "sede": f"{s.codice} – {s.denominazione}" if s else None,
                      "contratto": (k.codice or k.titolo) if k else None, "segnalazioni": conti.get(p.id, {})})  # fmt: skip
    return fuori


async def _controlla_dati(modello, id_: int | None, cosa: str) -> None:
    if id_ is None:
        return
    richiede_ente_nocobase()
    if await scrittura.leggi(db_nocobase(), modello, id_) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{cosa} inesistente")


@bp.get("/collegamenti/<id_>/progetti-esterni")
@_voce("usa")
async def progetti_esterni(id_: str):
    """I progetti che l'account vede nell'ACDat, dalla BCF API (la Documents API non li elenca)."""
    c = await _collegamento(id_)
    K.richiedi(c, "bcf.progetti")
    async with _cliente(c, await _chi(c)) as cliente:
        progetti = await cliente.progetti()
    gia = set((await db().scalars(select(AcdatProgetto.esterno_id).where(AcdatProgetto.collegamento_id == c.id, AcdatProgetto.eliminato_il.is_(None)))).all())
    return [{**p, "associato": p["id"] in gia} for p in progetti]


@bp.get("/progetti")
@_voce("mostra")
async def elenco_progetti():
    q = select(AcdatProgetto).join(AcdatCollegamento, AcdatCollegamento.id == AcdatProgetto.collegamento_id).where(
        AcdatProgetto.ente_id == ente_id(), AcdatProgetto.eliminato_il.is_(None), AcdatCollegamento.eliminato_il.is_(None))  # fmt: skip
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(or_(AcdatProgetto.sede_id == sede, AcdatProgetto.sede_id.is_(None)))
    return await _progetti_out(list((await db().scalars(q.order_by(AcdatProgetto.nome).limit(1000))).all()))


@bp.post("/progetti")
@_voce("usa")
async def nuovo_progetto():
    dati = corpo(ProgettoIn)
    c = await _collegamento(dati.collegamento_id)
    await _controlla_dati(Sede, dati.sede_id, "Sede")
    await _controlla_dati(Contratto, dati.contratto_id, "Contratto")
    if dati.esterno_id and await db().scalar(select(AcdatProgetto.id).where(
            AcdatProgetto.collegamento_id == c.id, AcdatProgetto.esterno_id == dati.esterno_id, AcdatProgetto.eliminato_il.is_(None))):  # fmt: skip
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo progetto dell'ACDat è già associato")
    p = AcdatProgetto(id=str(uuid.uuid4()), ente_id=ente_id(), creato_da=utente().username, **dati.model_dump())
    p.esterno_id = p.esterno_id or None
    p.prossimo_il = adesso() + timedelta(minutes=p.ogni_minuti)  # la prima volta a mano, con «Aggiorna»
    db().add(p)
    registra(db(), c, "progetto_associato", utente=utente().username, oggetto=p.nome, dettaglio={"sede_id": p.sede_id, "contratto_id": p.contratto_id})
    await db().commit()
    return (await _progetti_out([p]))[0], HTTPStatus.CREATED


@bp.patch("/progetti/<id_>")
@_voce("usa")
async def modifica_progetto(id_: str):
    p = await _progetto(id_)
    dati = corpo(ProgettoModifica).model_dump(exclude_unset=True)
    dati.pop("collegamento_id", None)
    dati.pop("esterno_id", None)  # un altro progetto si associa a parte: i legami di questo resterebbero sbagliati
    if "sede_id" in dati:
        await _controlla_dati(Sede, dati["sede_id"], "Sede")
    if "contratto_id" in dati:
        await _controlla_dati(Contratto, dati["contratto_id"], "Contratto")
    for k, v in dati.items():
        setattr(p, k, v)
    if "ogni_minuti" in dati:
        p.prossimo_il = adesso() + timedelta(minutes=p.ogni_minuti)
    registra(db(), await _collegamento(p.collegamento_id), "progetto_modificato", utente=utente().username, oggetto=p.nome, dettaglio={"campi": sorted(dati)})
    await db().commit()
    return (await _progetti_out([p]))[0]


@bp.delete("/progetti/<id_>")
@_voce("usa")
async def elimina_progetto(id_: str):
    """Toglie l'associazione: segnalazioni e modelli già in AURA restano."""
    p = await _progetto(id_)
    p.eliminato_il = adesso()
    registra(db(), await _collegamento(p.collegamento_id), "progetto_tolto", utente=utente().username, oggetto=p.nome)
    await db().commit()
    return nessun_contenuto()


@bp.post("/progetti/<id_>/allinea")
@_voce("usa")
async def allinea(id_: str):
    """«Aggiorna dall'ACDat»: solo in entrata."""
    p = await _progetto(id_)
    c = await _collegamento(p.collegamento_id)
    if not c.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il collegamento è disattivato")
    esito = await allinea_progetto(_sessioni(), impostazioni(), c, p, user_id=utente().id, utente=utente().username, tutto=True, http=_HTTP, tempo=TEMPO_API)
    if esito["errori"] and not (esito["segnalazioni"] or (esito["documenti"] or {}).get("controllati")):
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "; ".join(esito["errori"]))
    return esito


# --- documenti da prendere --------------------------------------------------------------------------------------------


class SelezioneIn(BaseModel):
    collegamento_id: str
    progetto_id: str | None = None
    solo_ifc: bool = False


@bp.post("/selezioni")
@_voce("usa")
async def nuova_selezione():
    dati = corpo(SelezioneIn)
    c = await _collegamento(dati.collegamento_id)
    p = await _progetto(dati.progetto_id) if dati.progetto_id else None
    if p is not None and p.collegamento_id != c.id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il progetto è di un altro collegamento")
    K.richiedi(c, "documenti.selezione")
    chi = await _chi(c, True)
    try:
        async with _cliente(c, chi) as cliente:
            r = await cliente.seleziona(_ritorno(), p.contesto_documenti if p else None, [".ifc", ".ifczip"] if dati.solo_ifc else None)
    except ErroreAcdat as e:
        await S.annota(_sessioni(), c, "documenti.selezione", e)
        raise
    await _una_sola(c, SELEZIONE)
    gettone = secrets.token_urlsafe(32)
    o = _operazione(c, SELEZIONE, VALE_BROWSER, stato=ATTESA, gettone=_impronta(gettone), progetto_id=p.id if p else None, dati={})
    await db().commit()
    return _apri_browser(o, r["url"], gettone)


class DaPrendere(BaseModel):
    documento_id: str
    versione: str
    modello_id: str | None = None
    titolo: Annotated[Testo, Field(max_length=255)] | None = None
    disciplina: Literal[DISCIPLINE] | None = None
    fase: Literal[FASI] | None = None
    segue: bool = True


class ImportaIn(BaseModel):
    documenti: list[DaPrendere] = Field(min_length=1, max_length=D.MAX_SCELTI)


async def _controlla_modello(id_: str | None) -> None:
    if id_ and await db().scalar(select(BimModello.id).where(BimModello.id == id_, BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None))) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Modello inesistente")


@bp.post("/operazioni/<id_>/importa")
@_voce("usa")
async def importa_scelti(id_: str):
    """Mette in coda i documenti confermati, fra quelli scelti nell'ACDat: li scarica il worker."""
    dati = corpo(ImportaIn)
    o = await _mia_operazione(id_, SELEZIONE, blocca=True)
    if o.stato != PRONTA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa scelta è già stata usata o è scaduta")
    c = await _collegamento(o.collegamento_id)
    p = await _progetto(o.progetto_id) if o.progetto_id else None
    K.richiedi(c, "documenti.scaricamento")
    scelti = {(v["documento_id"], v["versione"]): v for v in o.dati["documenti"]}
    messi = 0
    for d in dati.documenti:
        if (v := scelti.get((d.documento_id, d.versione))) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Un documento non è tra quelli scelti nell'ACDat")
        await _controlla_modello(d.modello_id)
        opzioni = {k: x for k, x in d.model_dump(include={"modello_id", "titolo", "disciplina", "fase"}).items() if x}
        messi += await D.accoda(db(), c, p, v, impostazioni().tz, segue=d.segue, opzioni=opzioni or None, user_id=utente().id, utente=utente().username) is not None
    o.stato, o.esito, o.finita_il = FATTA, {"in_coda": messi}, adesso()
    await db().commit()
    return {"in_coda": messi, "gia_presi": len(dati.documenti) - messi}


_DOCUMENTO = ("id", "collegamento_id", "progetto_id", "esterno_id", "versione_esterna", "indice_esterno", "titolo", "nome_file", "dimensione", "creato_esterno",
              "direzione", "segue", "stato", "errore", "prossimo_il", "modello_id", "versione_id", "sha256", "richiesto_nome", "creato_il", "finito_il", "metadati")  # fmt: skip


async def _documento(id_: str) -> AcdatDocumento:
    d = await db().scalar(select(AcdatDocumento).where(AcdatDocumento.id == id_, AcdatDocumento.ente_id == ente_id()))
    if d is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    return d


def _documento_out(d: AcdatDocumento, nomi: dict[str, str]) -> dict[str, Any]:
    pagina = (d.link or {}).get("document_details")
    return {**_campi(d, *_DOCUMENTO), "collegamento": nomi.get(d.collegamento_id), "ifc": D.e_ifc(d.nome_file), "scaricabile": bool(d.percorso),
            "pagina": pagina if pagina and pagina.startswith("https://") else None}  # fmt: skip


@bp.get("/documenti")
@_voce("mostra")
async def elenco_documenti():
    """?collegamento_id=&progetto_id=&stato="""
    q = select(AcdatDocumento).where(AcdatDocumento.ente_id == ente_id(), AcdatDocumento.stato != IGNORATO)
    for campo in ("collegamento_id", "progetto_id", "stato"):
        if v := (request.args.get(campo) or "").strip():
            q = q.where(getattr(AcdatDocumento, campo) == v)
    righe = (await db().scalars(q.order_by(AcdatDocumento.creato_il.desc(), AcdatDocumento.titolo).limit(500))).all()
    nomi = dict((await db().execute(select(AcdatCollegamento.id, AcdatCollegamento.nome).where(AcdatCollegamento.ente_id == ente_id()))).all())
    return [_documento_out(d, nomi) for d in righe]


class DocumentoIn(BaseModel):
    azione: Literal["prendi", "ignora", "segui", "non_seguire"]


@bp.post("/documenti/<id_>")
@_voce("usa")
async def azione_documento(id_: str):
    """Una versione proposta si prende o si ignora; un documento si segue (versioni nuove) o no."""
    azione, d = corpo(DocumentoIn).azione, await _documento(id_)
    c = await _collegamento(d.collegamento_id)
    if azione in ("segui", "non_seguire"):
        await db().execute(update(AcdatDocumento).where(AcdatDocumento.collegamento_id == c.id, AcdatDocumento.esterno_id == d.esterno_id)
                           .values(segue=azione == "segui"))  # fmt: skip
    else:
        if d.stato not in (PROPOSTO, ERRORE):
            raise ErroreApi(HTTPStatus.CONFLICT, "Questa versione è già stata presa o è in lavorazione")
        if azione == "prendi":
            K.richiedi(c, "documenti.scaricamento")
            if motivo := D.motivo_rifiuto(d.nome_file, d.dimensione, c.massimo_mb):
                raise D.ErroreDocumento(motivo)
            d.stato, d.errore, d.tentativi, d.prossimo_il, d.richiesto_da, d.richiesto_nome = IN_CODA, None, 0, None, utente().id, utente().username
        else:
            d.stato, d.finito_il = IGNORATO, adesso()
    await db().commit()
    await db().refresh(d)
    return _documento_out(d, {c.id: c.nome})


@bp.get("/documenti/<id_>/file")
@_voce("usa")
async def scarica_documento(id_: str):
    """Un file preso che non è un IFC: sempre come allegato, mai aperto nel browser (viene da fuori)."""
    d = await _documento(id_)
    if not d.percorso or d.stato != IMPORTATO:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è in archivio")
    base = await percorsi.percorso_ente(db(), ente_id(), "bim")
    percorso = await asyncio.to_thread(A.dentro, base, d.percorso)
    if not await asyncio.to_thread(percorso.is_file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio")
    r = send_file(percorso, mimetype="application/octet-stream", as_attachment=True, download_name=d.nome_file)
    r.headers["Cache-Control"], r.headers["X-Content-Type-Options"] = "private, no-store", "nosniff"
    return r


# --- segnalazioni e conflitti ------------------------------------------------------------------------------------------


@bp.get("/segnalazioni")
@_voce("mostra")
async def elenco_segnalazioni():
    """?progetto_id=&stato= Con le segnalazioni di AURA della sede del progetto non ancora nell'ACDat (stato «solo_qui»)."""
    p = await _progetto(request.args.get("progetto_id") or "")
    righe = (await db().scalars(select(AcdatSegnalazione).where(AcdatSegnalazione.progetto_id == p.id))).all()
    q = select(BimSegnalazione).where(BimSegnalazione.ente_id == ente_id(), BimSegnalazione.eliminato_il.is_(None))
    legate = {a.segnalazione_id for a in righe if a.segnalazione_id}
    condizioni = [BimSegnalazione.id.in_(legate)] if legate else []
    if p.contratto_id is not None:
        condizioni.append(BimSegnalazione.contratto_id == p.contratto_id)
    if p.sede_id is not None:
        condizioni.append(BimSegnalazione.sede_id == p.sede_id)
    qui = {s.id: s for s in (await db().scalars(q.where(or_(*condizioni)).order_by(BimSegnalazione.numero.desc()).limit(2000))).all()} if condizioni else {}
    fuori = []
    for a in righe:
        s, stato = qui.get(a.segnalazione_id), a.stato
        # cambiata in AURA dopo l'ultimo giro: si vede subito
        if s is not None and stato == ALLINEATA and a.base and S.diversi(S.da_aura(s), a.base):
            stato = MODIFICATA_QUI
        voce = {"id": a.id, "segnalazione_id": a.segnalazione_id, "guid": a.guid, "numero": s.numero if s else None, "id_server": a.id_server, "stato": stato,
                "titolo": s.titolo if s else (a.remota or {}).get("titolo"), "stato_bcf": s.stato if s else (a.remota or {}).get("stato"),
                "allineata_il": _iso(a.allineata_il)}  # fmt: skip
        if stato == CONFLITTO:
            voce |= {"confronto": S.confronto(a, s), "impronta": S.impronta_confronto(a, s)}
        fuori.append(voce)
    fuori += [{"id": None, "segnalazione_id": s.id, "guid": s.guid, "numero": s.numero, "id_server": None, "stato": "solo_qui", "titolo": s.titolo,
               "stato_bcf": s.stato, "allineata_il": None} for s in qui.values() if s.id not in legate]  # fmt: skip
    if stato := (request.args.get("stato") or "").strip():
        fuori = [v for v in fuori if v["stato"] == stato]
    ordine = {CONFLITTO: 0, MODIFICATA_QUI: 1, "solo_qui": 2}
    return {"progetto": (await _progetti_out([p]))[0], "segnalazioni": sorted(fuori, key=lambda v: (ordine.get(v["stato"], 3), -(v["numero"] or 0)))}


class RisolviIn(BaseModel):
    tieni: Literal["aura", "acdat"]
    impronta: str


@bp.post("/segnalazioni/<id_>/risolvi")
@_voce("usa")
async def risolvi_conflitto(id_: str):
    """La scelta vale per il confronto che la persona ha visto. Con «aura» non parte niente: poi si invia con l'anteprima."""
    dati = corpo(RisolviIn)
    a = await db().scalar(select(AcdatSegnalazione).where(AcdatSegnalazione.id == id_, AcdatSegnalazione.ente_id == ente_id()).with_for_update())
    if a is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Segnalazione non trovata")
    p = await _progetto(a.progetto_id)
    s = await db().scalar(select(BimSegnalazione).where(BimSegnalazione.id == a.segnalazione_id, BimSegnalazione.eliminato_il.is_(None)).with_for_update())
    if a.stato != CONFLITTO or s is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non c'è più un conflitto da risolvere")
    if S.impronta_confronto(a, s) != dati.impronta:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nel frattempo i dati sono cambiati: riguarda il confronto")
    campi = [x["nome"] for x in S.confronto(a, s)]
    S.risolvi(a, s, dati.tieni, utente().username)
    registra(db(), await _collegamento(p.collegamento_id), "conflitto_risolto", utente=utente().username, oggetto=f"n. {s.numero} – {s.titolo}",
             dettaglio={"tenuti": "AURA" if dati.tieni == "aura" else "ACDat", "campi": campi})  # fmt: skip
    audit(db(), utente(), "bim_segnalazione", s.id, "CONFLITTO_ACDAT", {"tieni": dati.tieni, "campi": campi})
    await db().commit()
    return {"id": a.id, "stato": a.stato}


# --- invii: anteprima e conferma ------------------------------------------------------------------------------------------


def _destinazione(c: AcdatCollegamento) -> riservatezza.Destinazione:
    return riservatezza.Destinazione(f"ACDat {c.nome}", riservatezza.HTTP, c.url_base)


async def _controllo(c: AcdatCollegamento, testo: str) -> dict[str, Any]:
    """Che cosa direbbe il controllo delle uscite: l'anteprima non è un'uscita e non va nel registro."""
    if riservatezza.destinazione_interna(_destinazione(c)):
        return {"esito": riservatezza.CONSENTI, "motivo": None}
    esito, motivo = riservatezza.valuta(riservatezza.rileva(testo), await riservatezza.modalita_ente(ente_id(), db()), lavoro=False)
    return {"esito": esito, "motivo": motivo}


def _anteprima_out(o: AcdatOperazione, c: AcdatCollegamento, account: str | None, controllo: dict, voci: list[dict[str, Any]], partono: int) -> dict[str, Any]:
    return {"id": o.id, "impronta": o.impronta, "scade_il": _iso(o.scade_il), "destinazione": {"nome": c.nome, "host": origine(c.url_base)[1], "account": account},
            "voci": voci, "partono": partono, "controllo": controllo, "confermabile": partono > 0 and controllo["esito"] != riservatezza.BLOCCA}  # fmt: skip


async def _account(c: AcdatCollegamento) -> str | None:
    if c.tipo_accesso != OAUTH2:
        return ((c.capacita or {}).get("account") or {}).get("id") or c.client_id
    return await db().scalar(select(AcdatAccesso.account).where(AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id == utente().id))


class InvioSegnalazioniIn(BaseModel):
    progetto_id: str
    segnalazioni: list[str] = Field(min_length=1, max_length=S.MAX_INVIO)


@bp.post("/invii/segnalazioni/anteprima")
@_voce("usa")
async def anteprima_segnalazioni():
    dati = corpo(InvioSegnalazioniIn)
    p = await _progetto(dati.progetto_id)
    c = await _collegamento(p.collegamento_id)
    if not p.esterno_id:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo progetto non è associato a un progetto BCF dell'ACDat")
    async with _cliente(c, await _chi(c, True)) as cliente:
        voci = await S.piano(_sessioni(), cliente, c, p, dati.segnalazioni, impostazioni().tz)
    partono = sum(v["azione"] in ("crea", "modifica", "aggiungi") for v in voci)
    controllo = await _controllo(c, S.testo_uscita(voci))
    o = _operazione(c, INVIO_SEGNALAZIONI, VALE_ANTEPRIMA, stato=ANTEPRIMA, progetto_id=p.id, impronta=S.impronta_piano(c, p, voci),
                    dati={"segnalazioni": dati.segnalazioni})  # fmt: skip
    await db().commit()
    return _anteprima_out(o, c, await _account(c), controllo, S.pubblico(voci), partono), HTTPStatus.CREATED


class InvioDocumentiIn(BaseModel):
    collegamento_id: str
    progetto_id: str | None = None
    versioni: list[str] = Field(min_length=1, max_length=D.MAX_INVIO)


async def _file_invio(c: AcdatCollegamento, p: AcdatProgetto | None, versioni: list[str]) -> tuple[list[dict[str, Any]], str]:
    """I file e il testo da controllare: titoli, nomi e intestazione degli IFC (autore, organizzazione)."""
    file = await D.piano_invio(db(), c, p, versioni)
    if len(file) != len(set(versioni)):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una versione scelta non esiste più")
    base, testi = await percorsi.percorso_ente(db(), ente_id(), "bim"), []
    for f in file:
        percorso = await asyncio.to_thread(A.dentro, base, f"{f['cartella']}/{A.ORIGINALE}")
        if not await asyncio.to_thread(percorso.is_file):
            raise A.ErroreArchivio(f"Il file di «{f['titolo']}» v{f['numero']} non è nell'archivio", 404)
        testi += [f["titolo"], f["nome_file"], await asyncio.to_thread(D.intestazione_ifc, percorso)]
    return file, "\n".join(testi)


@bp.post("/invii/documenti/anteprima")
@_voce("usa")
async def anteprima_documenti():
    dati = corpo(InvioDocumentiIn)
    c = await _collegamento(dati.collegamento_id)
    p = await _progetto(dati.progetto_id) if dati.progetto_id else None
    if p is not None and p.collegamento_id != c.id:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il progetto è di un altro collegamento")
    K.richiedi(c, "documenti.invio")
    await _chi(c, True)
    file, testo = await _file_invio(c, p, dati.versioni)
    controllo = await _controllo(c, testo)
    o = _operazione(c, INVIO_DOCUMENTI, VALE_ANTEPRIMA, stato=ANTEPRIMA, progetto_id=p.id if p else None, impronta=D.impronta_invio(c, p, file),
                    dati={"versioni": dati.versioni})  # fmt: skip
    await db().commit()
    voci = [{k: f[k] for k in ("versione_id", "titolo", "numero", "nome_file", "dimensione", "sha256", "aggiorna", "gia_presente")} for f in file]
    return _anteprima_out(o, c, await _account(c), controllo, voci, len(file)) | {
        "avvisi": ["AURA controlla titolo, nome del file e intestazione dell'IFC (autore, organizzazione), non il contenuto del modello.",
                   "Dopo la conferma si apre l'ACDat: lì indichi cartella, revisione e stato."]}, HTTPStatus.CREATED  # fmt: skip


class ConfermaIn(BaseModel):
    impronta: str
    confermo_dati: bool = False  # il controllo delle uscite ha trovato dati da confermare


@bp.post("/invii/<id_>/conferma")
@_voce("usa")
async def conferma_invio(id_: str):
    """Vale una volta sola e solo se quello che partirebbe adesso è ancora quello dell'anteprima."""
    dati = corpo(ConfermaIn)
    o = await _mia_operazione(id_, INVIO_DOCUMENTI, INVIO_SEGNALAZIONI, blocca=True)
    if o.stato != ANTEPRIMA or o.scade_il < adesso():
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa anteprima è scaduta o è già stata usata: rifalla")
    if not secrets.compare_digest(o.impronta or "", dati.impronta):
        raise ErroreApi(HTTPStatus.CONFLICT, "La conferma non è per questa anteprima")
    c = await _collegamento(o.collegamento_id)
    p = await _progetto(o.progetto_id) if o.progetto_id else None
    # si prenota subito: una seconda conferma non manda due volte
    o.stato = IN_CORSO
    await db().commit()
    try:
        if o.tipo == INVIO_DOCUMENTI:
            return await _conferma_documenti(o, c, p, dati)
        return await _conferma_segnalazioni(o, c, p, dati)
    except BaseException as e:
        await db().rollback()
        o = await db().get(AcdatOperazione, id_)
        if o.stato == IN_CORSO:
            o.stato, o.finita_il = ERRORE, adesso()
            o.errore = e.detail if isinstance(e, ErroreApi) else str(e) if isinstance(e, ErroreAcdat | A.ErroreArchivio) else "Invio interrotto"
            await db().commit()
        raise


async def _controlla_uscita(c: AcdatCollegamento, testo: str, contesto: str, dati: ConfermaIn) -> None:
    """Controllo e registro delle uscite dell'ente (Amministrazione → Riservatezza)."""
    d = await riservatezza.consenti_uscita(_destinazione(c), testo, ente=ente_id(), sessione=db(), confermato=dati.confermo_dati,
                                           contesto=riservatezza.ContestoUscita(contesto=contesto, lavoro=False))  # fmt: skip
    if not d.consentita:
        await db().commit()  # il registro delle uscite tiene anche i rifiuti
        raise ErroreApi(HTTPStatus.CONFLICT, d.motivo or "Uscita non consentita")


async def _conferma_segnalazioni(o: AcdatOperazione, c: AcdatCollegamento, p: AcdatProgetto, dati: ConfermaIn):
    async with _cliente(c, await _chi(c, True)) as cliente:
        voci = await S.piano(_sessioni(), cliente, c, p, o.dati["segnalazioni"], impostazioni().tz)
        if S.impronta_piano(c, p, voci) != dati.impronta:
            raise ErroreApi(HTTPStatus.CONFLICT, "Dopo l'anteprima qualcosa è cambiato, in AURA o nell'ACDat: non è partito niente, rifai l'anteprima")
        await _controlla_uscita(c, S.testo_uscita(voci), "ACDat: segnalazioni", dati)
        await db().commit()
        esito = await S.esegui(_sessioni(), cliente, c, p, voci, impostazioni().tz, utente().username)
    o = await db().get(AcdatOperazione, o.id)
    o.esito, o.finita_il = esito, adesso()
    o.stato, o.errore = (ERRORE, f"{esito['non_riuscite']} segnalazioni non inviate") if esito["non_riuscite"] else (FATTA, None)
    audit(db(), utente(), "acdat_invio", o.id, "INVIO", {"collegamento": c.nome, "riuscite": esito["riuscite"], "non_riuscite": esito["non_riuscite"]})
    await db().commit()
    return _operazione_out(o)


async def _conferma_documenti(o: AcdatOperazione, c: AcdatCollegamento, p: AcdatProgetto | None, dati: ConfermaIn):
    """Apre l'invio nell'ACDat; i file partono dopo che la persona ha finito nelle sue pagine."""
    file, testo = await _file_invio(c, p, o.dati["versioni"])
    if D.impronta_invio(c, p, file) != dati.impronta:
        raise ErroreApi(HTTPStatus.CONFLICT, "Dopo l'anteprima qualcosa è cambiato: non è partito niente, rifai l'anteprima")
    K.richiedi(c, "documenti.invio")
    await _controlla_uscita(c, testo, "ACDat: documenti", dati)
    await db().commit()
    for f in file:
        f["sessione"] = str(uuid.uuid4())
    chi = await _chi(c, True)
    try:
        async with _cliente(c, chi) as cliente:
            r = await cliente.apri_invio([{"file_name": f["nome_file"], "session_file_id": f["sessione"],
                                           **({"document_id": f["documento_id"]} if f["documento_id"] else {})} for f in file],
                                         _ritorno(), p.contesto_documenti if p else None)  # fmt: skip
    except ErroreAcdat as e:
        await S.annota(_sessioni(), c, "documenti.invio", e)
        raise
    if r["massimo"] and (grandi := [f["nome_file"] for f in file if f["dimensione"] > r["massimo"]]):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File più grandi di quanto ammette l'ACDat ({r['massimo'] // 1024 // 1024} MB): {', '.join(grandi[:5])}")
    await _una_sola(c, INVIO_DOCUMENTI)
    gettone = secrets.token_urlsafe(32)
    o = await db().get(AcdatOperazione, o.id)
    o.stato, o.gettone, o.scade_il, o.dati = ATTESA, _impronta(gettone), adesso() + VALE_BROWSER, {**o.dati, "file": file}
    registra(db(), c, "invio_confermato", utente=utente().username, direzione="uscita", oggetto=p.nome if p else None,
             dettaglio={"file": [f["nome_file"] for f in file]})  # fmt: skip
    audit(db(), utente(), "acdat_invio", o.id, "CONFERMA", {"collegamento": c.nome, "file": [f["nome_file"] for f in file]})
    await db().commit()
    return _apri_browser(o, r["url"], gettone)


@bp.get("/invii/versioni")
@_voce("mostra")
async def versioni_da_inviare():
    """?sede_id= Le versioni pronte dei modelli, da scegliere per l'invio."""
    q = select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.ente_id == ente_id(), BimModello.eliminato_il.is_(None), BimVersione.stato == PRONTO)  # fmt: skip
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimModello.sede_id == sede)
    righe = (await db().execute(q.order_by(BimModello.titolo, BimVersione.numero.desc()).limit(500))).all()
    return [{"id": v.id, "titolo": m.titolo, "numero": v.numero, "nome_file": v.nome_file, "dimensione": v.dimensione, "disciplina": m.disciplina}
            for v, m in righe]  # fmt: skip


@bp.get("/invii")
@_voce("mostra")
async def ultimi_invii():
    """Gli invii di chi chiede, ancora aperti o recenti."""
    righe = (await db().scalars(select(AcdatOperazione).where(
        AcdatOperazione.ente_id == ente_id(), AcdatOperazione.user_id == utente().id, AcdatOperazione.tipo.in_((INVIO_DOCUMENTI, INVIO_SEGNALAZIONI)),
        AcdatOperazione.stato != ANTEPRIMA).order_by(AcdatOperazione.creato_il.desc()).limit(20))).all()  # fmt: skip
    return [_operazione_out(o) for o in righe]


# --- registro ----------------------------------------------------------------------------------------------------------------


@bp.get("/registro")
@_voce("mostra")
async def registro():
    """?collegamento_id=&prima_di=<id>: chi, che cosa, verso dove, con che esito."""
    q = select(AcdatRegistro).where(AcdatRegistro.ente_id == ente_id())
    if v := (request.args.get("collegamento_id") or "").strip():
        q = q.where(AcdatRegistro.collegamento_id == v)
    if (n := request.args.get("prima_di", type=int)) is not None:
        q = q.where(AcdatRegistro.id < n)
    righe = (await db().scalars(q.order_by(AcdatRegistro.id.desc()).limit(100))).all()
    return [_campi(r, "id", "collegamento", "utente", "azione", "direzione", "destinazione", "oggetto", "dettaglio", "esito", "creato_il") for r in righe]
