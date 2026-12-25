"""Archivi → Webhook (AURA, 08/12/2026, progettazione/aura_bitrix.md).

Webhook in uscita configurati dall'amministratore; per ora un tipo, **Bitrix24**: l'anagrafica dei
RUP autorevole è in AURA e AURA scrive il RUP degli elementi dei contratti in Bitrix24 (mai il
contrario), con le stesse regole delle copie notturne (che restano lo scrittore notturno):

- elenco, aggiunta, modifica (nome, indirizzo, attivo, interno/esterno, invio automatico,
  mappatura dei campi), eliminazione. L'indirizzo `https://<portale>/rest/<utente>/<codice>/`
  contiene il codice segreto: si salva cifrato (common/cifratura.py), si mostra mascherato, non
  finisce mai nei log né nelle risposte; solo https (indirizzo scelto dall'amministratore: la
  protezione SSRF di common/rete.py non si applica);
- prova di connessione (sola lettura) e campi dell'entità per la mappatura;
- giri di sincronizzazione (anteprima o applica) eseguiti dal worker (coda «archivi») e registro.

Permessi: scheda `archivi.webhook` della matrice dei Gruppi: «Mostra» vede configurazione e
registro, «Usa» modifica, prova, avvia anteprima e applica. Ogni modifica della configurazione va
nell'audit (solo i nomi dei campi cambiati, mai l'indirizzo).
"""

from __future__ import annotations

import logging
from datetime import datetime
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select

from common import coda, riservatezza
from common.cifratura import ErroreCifratura, cifra
from common.webhook import bitrix24 as B
from common.webhook import giri as G
from common.webhook import modelli as M

from deps import audit, db, ente_id, impostazioni, notifica, richiede_ente_nocobase, utente
from web import ErroreApi, corpo, limite_righe, nessun_contenuto

log = logging.getLogger("atti_api.webhook")

try:  # matrice dei permessi (api/src/auth/gruppi.py)
    from auth.gruppi import richiede_voce

    def _scheda(_kwargs: dict) -> str:
        return "archivi.webhook"

    puo_usare = richiede_voce("archivi", "usa", scheda=_scheda)
    puo_vedere = richiede_voce("archivi", "mostra", scheda=_scheda)
except ImportError:  # pragma: no cover
    from deps import amministratore_ente as puo_usare  # type: ignore[assignment]

    puo_vedere = puo_usare

bp = Blueprint("webhook", __name__, url_prefix="/api/v1/archivi/webhook")

_HTTP = None  # i test sostituiscono il client HTTP verso Bitrix24

AVVISO_COPIE_NOTTURNE = (
    "L'anagrafica dei RUP autorevole è in AURA: AURA alimenta Bitrix24, mai il contrario. Ogni notte le "
    "copie notturne scrivono già il RUP dei contratti da AURA/NocoBase verso Bitrix24 con le stesse regole "
    "(entità 1044, campi ufCrm13Rup e assignedById, dominio aziendale, RUP attivo, un solo utente attivo): "
    "qui si fa l'invio immediato dopo un cambio e la verifica manuale. La tabella rup non viene mai scritta "
    "da Bitrix24. Gli Interventi per ora non si toccano (in seguito, con «crea nuovo», anche il loro RUP).")  # fmt: skip


class WebhookIn(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    tipo: Literal["BITRIX24"] = "BITRIX24"
    url: str | None = Field(None, max_length=500)
    esterno: bool = True  # riservatezza: esterno finché non si dice altro


class MappaturaIn(BaseModel):
    entity_type_id: int = Field(ge=1)
    campi_rup: dict[str, bool]
    multipli: list[str] = []
    dominio: str = Field("", max_length=100, pattern=r"^@?[A-Za-z0-9.-]*$")


class WebhookModifica(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=200)
    url: str | None = Field(None, max_length=500)  # "" lo toglie
    attivo: bool | None = None
    esterno: bool | None = None
    automatica: bool | None = None
    mappatura: MappaturaIn | None = None


class ProvaIn(BaseModel):
    entity_type_id: int | None = Field(None, ge=1)


class GiroIn(BaseModel):
    modalita: Literal["anteprima", "applica"] = "anteprima"
    conferma_uscita: bool = False  # la persona ha confermato l'invio delle e-mail dei RUP
    contratti: list[int] | None = Field(None, max_length=5000)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _vista_giro(g: M.GiroWebhook, dettaglio: bool = False) -> dict[str, Any]:
    v = {"id": g.id, "webhook_id": g.webhook_id, "utente": g.utente, "modalita": g.modalita, "origine": g.origine,
         "stato": g.stato, "conferma_uscita": g.conferma_uscita, "conteggi": g.conteggi or {}, "errori": g.errori or [],
         "messaggio": g.messaggio, "richiesta": g.richiesta or {}, "avviato_il": _iso(g.avviato_il),
         "completato_il": _iso(g.completato_il), "created_at": _iso(g.created_at)}  # fmt: skip
    if dettaglio:
        v["righe"] = g.dettaglio or []
    return v


async def _vista(w: M.Webhook) -> dict[str, Any]:
    ultimo = await db().scalar(select(M.GiroWebhook).where(M.GiroWebhook.webhook_id == w.id)
                               .order_by(M.GiroWebhook.created_at.desc()).limit(1))  # fmt: skip
    return {
        "id": w.id, "tipo": w.tipo, "nome": w.nome, "url_mascherato": w.url_mascherato,
        "url_impostato": bool(w.url_cifrato), "portale": M.portale(w.url_mascherato), "attivo": w.attivo,
        "esterno": w.esterno is not False, "automatica": w.automatica, "mappatura": M.mappatura(w.mappatura),
        "mappatura_problema": M.problema_mappatura(w.mappatura), "configurato": bool(
            w.attivo and w.url_cifrato and M.mappatura_completa(w.mappatura)),
        "utenti_noti": len(w.utenti_noti or {}), "ultima_prova": _iso(w.ultima_prova), "ultimo_esito": w.ultimo_esito,
        "ultimo_messaggio": w.ultimo_messaggio, "prova": w.prova, "ultimo_giro": _vista_giro(ultimo) if ultimo else None,
        "modificato_da": w.modificato_da, "aggiornato_il": _iso(w.updated_at),
    }  # fmt: skip


async def _webhook(webhook_id: str) -> M.Webhook:
    w = await db().get(M.Webhook, webhook_id)
    if w is None or w.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Webhook non trovato")
    return w


def _salva_url(w: M.Webhook, url: str) -> None:
    problema = M.problema_url(url)
    if problema:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, problema)
    url = M.normalizza_url(url)
    try:
        w.url_cifrato = cifra(url, impostazioni().chiave_cifratura)
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    w.url_mascherato = M.maschera_url(url)
    w.utenti_noti = None  # altro portale o altro utente: gli abbinamenti si rifanno
    w.prova, w.ultima_prova, w.ultimo_esito, w.ultimo_messaggio = None, None, None, None


@bp.get("")
@puo_vedere
async def elenco():
    righe = await db().scalars(select(M.Webhook).where(M.Webhook.ente_id == ente_id()).order_by(M.Webhook.nome))
    return {"webhook": [await _vista(w) for w in righe], "tipi": M.TIPI, "predefiniti": M.mappatura_predefinita(),
            "avviso": AVVISO_COPIE_NOTTURNE}  # fmt: skip


@bp.post("")
@puo_usare
async def aggiungi():
    dati = corpo(WebhookIn)
    w = M.Webhook(id=M.nuovo_id(), ente_id=ente_id(), tipo=dati.tipo, nome=dati.nome.strip(), esterno=dati.esterno,
                  attivo=False, automatica=False, mappatura=M.mappatura_predefinita(), creato_da=utente().username,
                  modificato_da=utente().username)  # fmt: skip
    if dati.url:
        _salva_url(w, dati.url)
    sessione = db()
    sessione.add(w)
    await sessione.flush()
    audit(sessione, utente(), "webhook", w.id, "CREATO", {"tipo": w.tipo, "nome": w.nome, "portale": M.portale(w.url_mascherato)})
    await sessione.commit()
    return await _vista(w), HTTPStatus.CREATED


@bp.route("/<webhook_id>", methods=["PATCH", "PUT"])
@puo_usare
async def modifica(webhook_id: str):
    w = await _webhook(webhook_id)
    dati = corpo(WebhookModifica).model_dump(exclude_unset=True)
    campi = sorted(dati)  # per l'audit: senza valori (l'indirizzo non si registra)
    if "url" in dati:
        url = (dati.pop("url") or "").strip()
        if url:
            _salva_url(w, url)
        else:
            w.url_cifrato = w.url_mascherato = w.utenti_noti = None
            w.attivo = False
    if "mappatura" in dati:
        m = dati.pop("mappatura")
        if m is not None:
            m["dominio"] = (m.get("dominio") or "").strip().lstrip("@").lower()
            m["campi_rup"] = {k: bool(v) for k, v in m["campi_rup"].items() if k and len(k) <= 60}
            problema = M.problema_mappatura(m)
            if problema:
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, problema)
            w.mappatura = m
    for campo, valore in dati.items():
        if valore is None:
            continue
        setattr(w, campo, valore.strip() if isinstance(valore, str) else valore)
    if w.attivo:
        if not w.url_cifrato:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per attivare il webhook serve l'indirizzo")
        problema = M.problema_mappatura(w.mappatura)
        if problema:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Per attivare il webhook: {problema}")
    w.modificato_da = utente().username
    sessione = db()
    audit(sessione, utente(), "webhook", w.id, "MODIFICATO", {"campi": campi})
    await sessione.commit()
    return await _vista(w)


@bp.delete("/<webhook_id>")
@puo_usare
async def elimina(webhook_id: str):
    w = await _webhook(webhook_id)
    sessione = db()
    audit(sessione, utente(), "webhook", w.id, "ELIMINATO", {"nome": w.nome})
    await sessione.delete(w)
    await sessione.commit()
    return nessun_contenuto()


def _client(w: M.Webhook) -> B.ClientBitrix24:
    try:
        url = G.url_webhook(w, impostazioni().chiave_cifratura)
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    return B.ClientBitrix24(url, http=_HTTP)


async def _uscita_prova(w: M.Webhook, contesto: str) -> None:
    """La prova manda solo richieste di lettura senza dati personali; un portale esterno passa
    comunque dal controllo e dal registro delle uscite."""
    decisione = await riservatezza.consenti_uscita(G.destinazione(w), "", sessione=db(),
                                                   contesto=riservatezza.ContestoUscita(contesto=contesto))  # fmt: skip
    if not decisione.consentita:
        raise ErroreApi(HTTPStatus.CONFLICT, decisione.motivo or "Uscita verso Bitrix24 non consentita")


@bp.post("/<webhook_id>/prova")
@puo_usare
async def prova(webhook_id: str):
    """Prova di connessione (sola lettura): portale, utente del webhook, permessi, processi
    intelligenti, utenti attivi e campi dell'entità scelta. Salva l'esito."""
    w = await _webhook(webhook_id)
    dati = corpo(ProvaIn) if request.get_data(cache=True) else ProvaIn()
    entita = dati.entity_type_id or M.mappatura(w.mappatura)["entity_type_id"]
    w.ultima_prova = datetime.now().replace(microsecond=0)
    try:
        await _uscita_prova(w, "prova webhook Bitrix24")
        async with _client(w) as client:
            esito = await B.prova(client, M.portale(w.url_mascherato), entita)
        m = M.mappatura(w.mappatura)
        nomi = {c["nome"]: c for c in esito.get("campi") or []}
        if esito.get("campi") is not None:
            for campo in M.campi_attivi(m):
                if campo not in nomi:
                    esito["avvisi"].append(f"Il campo «{campo}» non c'è nell'entità {entita}")
                elif nomi[campo]["tipo"] not in B.TIPI_UTENTE:
                    esito["avvisi"].append(f"Il campo «{campo}» non è di tipo utente (tipo in Bitrix24: {nomi[campo]['tipo']})")
        if not any(e["entity_type_id"] == entita for e in esito["entita"]):
            esito["avvisi"].append(f"L'entità {entita} non c'è fra i processi del portale")
        w.prova, w.ultimo_esito = esito, "OK" if not esito["avvisi"] else "AVVISI"
        w.ultimo_messaggio = (f"{esito['portale']}: utente del webhook {esito['utente'] or '?'}, "
                              f"{len(esito['entita'])} entità" + (f", {len(esito['avvisi'])} avvisi" if esito["avvisi"] else ""))  # fmt: skip
    except (B.ErroreBitrix, ErroreApi) as e:
        w.ultimo_esito, w.ultimo_messaggio = "ERRORE", str(e.detail if isinstance(e, ErroreApi) else e)[:2000]
    await db().commit()
    return await _vista(w)


@bp.get("/<webhook_id>/campi")
@puo_usare
async def campi(webhook_id: str):
    """Campi di un'entità (crm.item.fields) per la mappatura: `entity_type_id` nella query."""
    w = await _webhook(webhook_id)
    try:
        entita = int(request.args.get("entity_type_id") or M.mappatura(w.mappatura)["entity_type_id"])
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "entity_type_id non valido") from e
    await _uscita_prova(w, "campi webhook Bitrix24")
    try:
        async with _client(w) as client:
            elenco_ = await B.campi(client, entita)
    except B.ErroreBitrix as e:
        await db().commit()
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    await db().commit()  # registro delle uscite
    return {"entity_type_id": entita, "campi": elenco_}


@bp.post("/<webhook_id>/giri")
@puo_usare
async def avvia_giro(webhook_id: str):
    """Anteprima (sola lettura) o applica: il giro va al worker e si segue con GET /giri/<id>.
    Applica solo con il webhook attivo. `conferma_uscita`: chi avvia ha confermato che le
    e-mail dei RUP escono verso il portale (solo per un webhook esterno)."""
    richiede_ente_nocobase()
    w = await _webhook(webhook_id)
    dati = corpo(GiroIn)
    if not w.url_cifrato:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Manca l'indirizzo del webhook")
    problema = M.problema_mappatura(w.mappatura)
    if problema:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, problema)
    if dati.modalita == "applica" and not w.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il webhook è disattivato: attivalo per applicare le modifiche")
    sessione = db()
    in_corso = await sessione.scalar(select(M.GiroWebhook).where(
        M.GiroWebhook.webhook_id == w.id, M.GiroWebhook.origine == M.MANUALE,
        M.GiroWebhook.stato.in_((M.IN_CODA, M.IN_CORSO))).limit(1))  # fmt: skip
    if in_corso is not None:
        return _vista_giro(in_corso), HTTPStatus.ACCEPTED
    richiesta = {"contratti": dati.contratti} if dati.contratti else {}
    g = G.nuovo_giro(w, M.APPLICA if dati.modalita == "applica" else M.ANTEPRIMA, M.MANUALE,
                     utente=utente().username, conferma=dati.conferma_uscita, richiesta=richiesta)  # fmt: skip
    sessione.add(g)
    if g.modalita == M.APPLICA:
        audit(sessione, utente(), "webhook", w.id, "APPLICA", {"giro": g.id})
    await sessione.commit()
    await notifica(coda.ARCHIVI, {"giro_webhook_id": g.id})
    return _vista_giro(g), HTTPStatus.ACCEPTED


@bp.get("/<webhook_id>/giri")
@puo_vedere
async def registro(webhook_id: str):
    w = await _webhook(webhook_id)
    righe = await db().scalars(select(M.GiroWebhook).where(M.GiroWebhook.webhook_id == w.id)
                               .order_by(M.GiroWebhook.created_at.desc()).limit(limite_righe(50)))  # fmt: skip
    return {"giri": [_vista_giro(g) for g in righe]}


@bp.get("/giri/<giro_id>")
@puo_vedere
async def giro(giro_id: str):
    g = await db().get(M.GiroWebhook, giro_id)
    if g is None or g.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Giro non trovato")
    return _vista_giro(g, dettaglio=True)


async def accoda_dopo_modifica(origine: str, *, contratti_id: list[int] | None = None,
                               email: list[str] | None = None) -> None:  # fmt: skip
    """Invio immediato a Bitrix24 dopo un cambio dei RUP (chiamata dai router dei contratti DOPO
    il loro commit): un errore qui non tocca la modifica già salvata."""
    try:
        sessione = db()
        ids = await G.accoda_automatici(sessione, ente_id(), origine, contratti_id=contratti_id, email=email)
        if not ids:
            return
        await sessione.commit()
        for i in ids:
            await notifica(coda.ARCHIVI, {"giro_webhook_id": i})
    except Exception:  # noqa: BLE001
        log.exception("Invio dei RUP a Bitrix24 non accodato")
