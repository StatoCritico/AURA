"""Che cosa offre davvero un ACDat (24/12/2026): AURA può parlare con servizi diversi, ognuno con le sue parti di OpenCDE.

La verifica fa **solo letture**: mai dati di prova nell'ACDat. Ogni capacità ha un esito (`si`, `no`, `non_verificabile`) con il
motivo, e `usabile`. Quelle che cambierebbero qualcosa (invio, selezione, scritture BCF) restano «dichiarate, non provate» finché
una persona non le usa: l'esito di quell'uso si conserva in `acdat_collegamenti.prove`. Il resto del codice usa solo le
capacità usabili (`richiedi`)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from common.acdat.accesso import crea_cliente, utente_da_usare
from common.acdat.cliente import ClienteAcdat
from common.acdat.modelli import (BASIC, BEARER, CLIENT_CREDENTIALS, DA_COLLEGARE, IMPORTATO, INVIATO, MAI, NON_RAGGIUNGIBILE, NON_VALIDO, OAUTH2,
                                  OK, PARZIALE, AcdatAccesso, AcdatCollegamento, AcdatDocumento, AcdatProgetto, registra)  # fmt: skip
from common.acdat.rete import (AccessoNecessario, ErroreAcdat, IndirizzoRifiutato, Irraggiungibile, NonOfferto, NonPermesso, Rifiutata,
                               RispostaNonValida)  # fmt: skip
from common.bim.modelli import adesso

log = logging.getLogger("common.acdat")

SI, NO, NON_VERIFICABILE = "si", "no", "non_verificabile"
TEMPO_MASSIMO = 45.0  # tutta la verifica di un collegamento
OGNI = timedelta(days=1)
RIPROVA = timedelta(hours=1)

CAPACITA: dict[str, str] = {
    "accesso.versioni": "Elenco delle API offerte",
    "accesso.modo": "Modo di accesso scelto",
    "accesso.account": "Account collegato",
    "documenti.selezione": "Scegliere documenti nell'ACDat",
    "documenti.scaricamento": "Prendere i file",
    "documenti.versioni": "Sapere se ci sono versioni nuove",
    "documenti.invio": "Inviare documenti",
    "bcf.progetti": "Elenco dei progetti",
    "bcf.segnalazioni": "Leggere le segnalazioni",
    "bcf.commenti": "Leggere i commenti",
    "bcf.viste": "Leggere le viste e le immagini",
    "bcf.permessi": "Permessi e vocabolari del progetto",
    "bcf.crea_segnalazioni": "Creare segnalazioni",
    "bcf.modifica_segnalazioni": "Modificare segnalazioni",
    "bcf.crea_commenti": "Aggiungere commenti",
    "bcf.crea_viste": "Aggiungere viste",
}
# si provano solo usandole: cambiano qualcosa nell'ACDat
DA_USARE = ("documenti.selezione", "documenti.invio", "bcf.crea_segnalazioni", "bcf.modifica_segnalazioni", "bcf.crea_commenti", "bcf.crea_viste")
DICHIARATA = "Dichiarata, non provata: AURA lo saprà la prima volta che una persona la usa"
_AZIONI = {"bcf.crea_segnalazioni": ("azioni_progetto", "createTopic"), "bcf.modifica_segnalazioni": ("azioni_topic", "update"),
           "bcf.crea_commenti": ("azioni_topic", "createComment"), "bcf.crea_viste": ("azioni_topic", "createViewpoint")}  # fmt: skip


class CapacitaMancante(ErroreAcdat):
    pass


def _voce(esito: str, motivo: str | None = None, usabile: bool | None = None, versione: str | None = None) -> dict[str, Any]:
    return {"esito": esito, "motivo": motivo, "usabile": esito == SI if usabile is None else usabile, "versione": versione}


def _da_errore(e: ErroreAcdat) -> dict[str, Any]:
    """Un rifiuto dice «no»; un guasto o una mancanza di accesso non dicono niente sul servizio."""
    if isinstance(e, NonOfferto | NonPermesso | IndirizzoRifiutato):
        return _voce(NO, str(e))
    if isinstance(e, RispostaNonValida):  # es. SiteKeep 1.0.1 con la BCF API accesa prima del tempo: risponde con la pagina web
        return _voce(NO, f"Dichiarata, ma non segue lo standard ({e})")
    return _voce(NON_VERIFICABILE, str(e)) | ({"guasto": True} if isinstance(e, Irraggiungibile) else {})


async def esamina(cliente: ClienteAcdat, c: AcdatCollegamento, *, documenti: list[dict[str, Any]] = (), progetto: str | None = None) -> dict[str, Any]:
    """La matrice del servizio. [documenti]: link di documenti già conosciuti; [progetto]: quello da guardare (altrimenti il
    primo che l'account vede). Solleva se il servizio non risponde o non è un ACDat OpenCDE."""
    dichiarate = await cliente.scopri()
    m: dict[str, dict[str, Any]] = {"accesso.versioni": _voce(SI)}
    for api, prefisso in (("documents", "documenti."), ("bcf", "bcf.")):
        if api in cliente.api:
            continue
        altre = [d for d in dichiarate if d["api"] == api]
        motivo = "; ".join(f"versione {d['versione']}: {d['motivo']}" for d in altre) or "L'ACDat non la dichiara"
        m |= {k: _voce(NO, motivo) for k in CAPACITA if k.startswith(prefisso)}

    info: dict[str, Any] = {}
    try:
        info = await cliente.informazioni_accesso()
        m["accesso.modo"] = _modo(cliente, c, info)
    except ErroreAcdat as e:
        if isinstance(e, Irraggiungibile):
            raise
        # con un token fisso la risorsa «auth» non serve
        m["accesso.modo"] = _voce(NON_VERIFICABILE, str(e), usabile=c.tipo_accesso in (BEARER, BASIC))

    account, entrato = None, False
    try:
        account = await cliente.utente()
        entrato = True
        m["accesso.account"] = _voce(SI, " – ".join(x for x in (account["nome"], account["id"]) if x) or None)
    except AccessoNecessario as e:
        m["accesso.account"] = _voce(NON_VERIFICABILE, str(e))
    except ErroreAcdat as e:
        m["accesso.account"] = _da_errore(e)
        entrato = isinstance(e, NonOfferto | NonPermesso | RispostaNonValida)  # current-user manca, il resto si prova lo stesso

    if "documents" in cliente.api:
        m |= await _documenti(cliente, entrato, list(documenti))
    if "bcf" in cliente.api:
        m |= await _bcf(cliente, entrato, progetto)
    for k, v in m.items():
        api = "documents" if k.startswith("documenti.") else "bcf" if k.startswith("bcf.") else "foundation"
        v["versione"] = (cliente.api.get(api) or {}).get("versione")
    return {"api": cliente.api, "dichiarate": dichiarate, "accesso": info, "account": account, "matrice": {k: m[k] for k in CAPACITA}}


def _modo(cliente: ClienteAcdat, c: AcdatCollegamento, info: dict[str, Any]) -> dict[str, Any]:
    if c.tipo_accesso == OAUTH2:
        if not (info["auth_url"] and info["token_url"]):
            return _voce(NO, "L'ACDat non offre OAuth2 con l'autorizzazione della persona")
        if info["flussi"] and "authorization_code_grant" not in info["flussi"]:
            return _voce(NO, f"L'ACDat ammette solo: {', '.join(info['flussi'])}")
        for k in ("auth_url", "token_url"):
            try:
                cliente.politica.controlla(info[k], "Accesso")
            except IndirizzoRifiutato as e:
                return _voce(NO, str(e))
        return _voce(SI, "OAuth2 con l'account di ogni persona")
    if c.tipo_accesso == CLIENT_CREDENTIALS:
        if not info["token_url"]:
            return _voce(NO, "L'ACDat non dichiara dove si chiedono i token")
        return _voce(NON_VERIFICABILE, "Non è nello standard OpenCDE (manca l'identità della persona): vale solo se l'ACDat lo ammette", True)
    if c.tipo_accesso == BASIC and not info["basic"]:
        return _voce(NO, "L'ACDat non dichiara l'accesso con nome e password")
    return _voce(SI, "Nome e password" if c.tipo_accesso == BASIC else "Token fisso")


async def _documenti(cliente: ClienteAcdat, entrato: bool, noti: list[dict[str, Any]]) -> dict[str, Any]:
    m = {k: _voce(NON_VERIFICABILE, DICHIARATA, True) for k in ("documenti.selezione", "documenti.invio", "documenti.scaricamento")}
    if not entrato:
        attesa = _voce(NON_VERIFICABILE, "Serve prima un account collegato")
        return {k: dict(attesa) for k in ("documenti.selezione", "documenti.scaricamento", "documenti.versioni", "documenti.invio")}
    m["documenti.scaricamento"] = _voce(NON_VERIFICABILE, "Si verifica dal primo documento preso", True)
    ids = list(dict.fromkeys(d["documento_id"] for d in noti))[:20]
    try:
        await cliente.ultime_versioni(ids)
        m["documenti.versioni"] = _voce(SI)
    except Rifiutata as e:
        # un elenco vuoto può non piacere: la risorsa c'è
        m["documenti.versioni"] = _voce(NON_VERIFICABILE, "Si verifica dal primo documento preso" if not ids else str(e), not ids)
    except ErroreAcdat as e:
        m["documenti.versioni"] = _da_errore(e)
        if isinstance(e, NonPermesso | AccessoNecessario):  # l'account non entra in questa API
            return {k: dict(m["documenti.versioni"]) for k in ("documenti.selezione", "documenti.scaricamento", "documenti.versioni", "documenti.invio")}
    if link := next((d["link"].get("document_version") for d in noti if d.get("link")), None):
        try:
            await cliente.versione(link)
            m["documenti.scaricamento"] = _voce(SI, "Un documento già preso è ancora leggibile")
        except NonOfferto:  # quel documento può essere stato tolto
            pass
        except ErroreAcdat as e:
            m["documenti.scaricamento"] = _da_errore(e)
    return m


async def _bcf(cliente: ClienteAcdat, entrato: bool, progetto: str | None) -> dict[str, Any]:
    chiavi = [k for k in CAPACITA if k.startswith("bcf.")]
    m = {k: _voce(NON_VERIFICABILE, "Serve prima un account collegato") for k in chiavi}
    if not entrato:
        return m
    try:
        progetti = await cliente.progetti()
        m["bcf.progetti"] = _voce(SI, "1 progetto" if len(progetti) == 1 else f"{len(progetti)} progetti")
    except ErroreAcdat as e:
        return {k: _da_errore(e) for k in chiavi}
    ids = [p["id"] for p in progetti]
    if not ids:
        vuoto = "L'account non vede nessun progetto: si verifica quando ne avrà uno"
        return m | {k: _voce(NON_VERIFICABILE, vuoto, True) for k in chiavi if k != "bcf.progetti"}
    scelto = progetto if progetto in ids else ids[0]

    estensioni: dict[str, Any] = {}
    try:
        estensioni = await cliente.estensioni(scelto)
        m["bcf.permessi"] = _voce(SI)
    except ErroreAcdat as e:
        m["bcf.permessi"] = _da_errore(e)
    for k, (dove, azione) in _AZIONI.items():
        azioni = estensioni.get(dove)
        if azioni is not None and azione not in azioni:
            m[k] = _voce(NO, "L'ACDat dice che l'account collegato non può farlo in questo progetto")
        else:
            m[k] = _voce(NON_VERIFICABILE, DICHIARATA, True)

    try:
        topic, _ = await cliente.topic(scelto, 1)
        m["bcf.segnalazioni"] = _voce(SI)
    except ErroreAcdat as e:
        return m | {k: _da_errore(e) for k in ("bcf.segnalazioni", "bcf.commenti", "bcf.viste")}
    for k, leggi in (("bcf.commenti", cliente.commenti), ("bcf.viste", cliente.viste)):
        if not topic:
            m[k] = _voce(NON_VERIFICABILE, "Il progetto non ha ancora segnalazioni", True)
            continue
        try:
            await leggi(scelto, str(topic[0]["guid"]))
            m[k] = _voce(SI)
        except ErroreAcdat as e:
            m[k] = _da_errore(e)
    return m


# --- uso delle capacità --------------------------------------------------------------------------------------


def con_prove(c: AcdatCollegamento) -> dict[str, dict[str, Any]]:
    """La matrice con quello che si è visto usandola: una scrittura riuscita non è più «non provata»."""
    matrice = {k: dict(v) for k, v in ((c.capacita or {}).get("matrice") or {}).items() if k in CAPACITA}
    for k, p in (c.prove or {}).items():
        v = matrice.get(k)
        if v is None or v["esito"] != NON_VERIFICABILE or not v["usabile"] or p.get("versione") != v.get("versione"):
            continue
        if p.get("esito") == SI:
            v.update(esito=SI, motivo=f"Usata con successo il {_giorno(p.get('il'))}")
        else:
            v.update(esito=NO, usabile=False, motivo=f"{p.get('motivo') or 'Non riuscita'} (il {_giorno(p.get('il'))})")
    return matrice


def _giorno(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y") if iso else "?"


def usabile(c: AcdatCollegamento, *chiavi: str) -> bool:
    m = con_prove(c)
    return bool(c.attivo) and all((m.get(k) or {}).get("usabile") for k in chiavi)


def richiedi(c: AcdatCollegamento, *chiavi: str) -> None:
    """CapacitaMancante, con il motivo, se una delle [chiavi] non risulta disponibile."""
    if not c.attivo:
        raise CapacitaMancante(f"Il collegamento «{c.nome}» è disattivato")
    if not c.capacita:
        raise CapacitaMancante(f"«{c.nome}» non è ancora stato verificato con successo: {c.esito or 'premi «Verifica»'}")
    m = con_prove(c)
    for k in chiavi:
        if not (v := m.get(k) or {}).get("usabile"):
            raise CapacitaMancante(f"«{c.nome}» non lo permette – {CAPACITA[k]}: {v.get('motivo') or 'non disponibile'}")


def segna_prova(c: AcdatCollegamento, chiave: str, errore: ErroreAcdat | None = None) -> None:
    """Dopo un uso vero. Solo «non c'è» vale come no: permessi, guasti e dati sbagliati riguardano quella richiesta."""
    if errore is not None and not isinstance(errore, NonOfferto):
        return
    versione = (((c.capacita or {}).get("matrice") or {}).get(chiave) or {}).get("versione")
    c.prove = {**(c.prove or {}), chiave: {"esito": NO if errore else SI, "il": adesso().isoformat(), "versione": versione,
                                           "motivo": str(errore)[:300] if errore else None}}  # fmt: skip


def differenze(prima: dict[str, Any] | None, dopo: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(comparse, sparite) fra due matrici: conta se si possono usare. Un errore momentaneo non è una capacità sparita."""
    if not prima:
        return [], []
    a, b = prima.get("matrice") or {}, dopo["matrice"]
    si = lambda m, k: bool((m.get(k) or {}).get("usabile"))  # noqa: E731
    certe = [k for k in CAPACITA if not (a.get(k) or {}).get("guasto") and not (b.get(k) or {}).get("guasto")]
    return [k for k in certe if si(b, k) and not si(a, k)], [k for k in certe if si(a, k) and not si(b, k)]


# --- verifica di un collegamento -------------------------------------------------------------------------------


async def verifica(sessioni, settings, collegamento_id: str, *, user_id: str | None = None, utente: str | None = None, http=None,
                   tempo: float = TEMPO_MASSIMO) -> AcdatCollegamento | None:  # fmt: skip
    """Verifica e salva l'esito. Non solleva per colpa del servizio: lo scrive. Se il servizio è spento resta la matrice
    dell'ultima volta, con la sua data: un guasto di un'ora non cambia che cosa offre."""
    async with sessioni() as db:
        c = await db.get(AcdatCollegamento, collegamento_id)
        if c is None or c.eliminato_il is not None:
            return None
        righe = (await db.execute(select(AcdatDocumento.esterno_id, AcdatDocumento.link).where(
            AcdatDocumento.collegamento_id == c.id, AcdatDocumento.stato.in_((IMPORTATO, INVIATO))).order_by(AcdatDocumento.creato_il.desc()).limit(20))).all()  # fmt: skip
        progetto = await db.scalar(select(AcdatProgetto.esterno_id).where(
            AcdatProgetto.collegamento_id == c.id, AcdatProgetto.eliminato_il.is_(None), AcdatProgetto.esterno_id.is_not(None)).limit(1))
        chi, senza_accesso = "", None
        try:
            chi = await utente_da_usare(db, c, user_id)
        except AccessoNecessario as e:
            senza_accesso = str(e)
    matrice, stato, esito = None, OK, None
    try:
        async with asyncio.timeout(tempo):
            async with crea_cliente(sessioni, settings, c, chi, anonimo=senza_accesso is not None, http=http) as cliente:
                matrice = await esamina(cliente, c, documenti=[{"documento_id": i, "link": x or {}} for i, x in righe], progetto=progetto)
    except TimeoutError:
        stato, esito = NON_RAGGIUNGIBILE, f"L'ACDat è troppo lento: verifica interrotta dopo {tempo:.0f} secondi"
    except Irraggiungibile as e:
        stato, esito = NON_RAGGIUNGIBILE, str(e)
    except AccessoNecessario as e:
        stato, esito = DA_COLLEGARE, str(e)
    except ErroreAcdat as e:
        stato, esito = NON_VALIDO, str(e)
    except Exception as e:  # una risposta imprevista non deve fermare gli altri collegamenti
        log.exception("Verifica dell'ACDat %s", c.id)
        stato, esito = NON_VALIDO, f"Risposta imprevista del servizio ({type(e).__name__})"
    async with sessioni() as db:
        c = await db.scalar(select(AcdatCollegamento).where(AcdatCollegamento.id == collegamento_id).with_for_update())
        if c is None or c.eliminato_il is not None:
            return None
        c.verificato_il = adesso()
        if matrice is not None:
            m = matrice["matrice"]
            if not matrice["api"]:
                motivi = [f"{d['api']} {d['versione']}: {d['motivo']}" for d in matrice["dichiarate"] if d["motivo"]]
                stato, esito = NON_VALIDO, "Nessuna API che AURA possa usare" + (f" ({'; '.join(motivi[:4])})" if motivi else "")
            elif m["accesso.account"]["esito"] == NON_VERIFICABILE:
                stato, esito = DA_COLLEGARE, senza_accesso or m["accesso.account"]["motivo"]
                if (c.capacita or {}).get("account") and c.capacita.get("api") == matrice["api"]:
                    # manca solo l'accesso di chi ha verificato: che cosa offre il servizio si sa già
                    matrice = c.capacita
            elif any(v["esito"] == NO for v in m.values()):
                stato = PARZIALE
            comparse, sparite = differenze(c.capacita, matrice)
            if matrice is not c.capacita:
                c.capacita, c.riuscito_il = matrice, adesso()
            if comparse or sparite:
                registra(db, c, "capacita_cambiate", utente=utente, esito="parziale" if sparite else "ok", dettaglio={
                    "comparse": [CAPACITA[k] for k in comparse], "sparite": [f"{CAPACITA[k]}: {m[k]['motivo'] or ''}" for k in sparite]})  # fmt: skip
            if stato != DA_COLLEGARE and matrice["account"] and chi and (a := await db.scalar(select(AcdatAccesso).where(
                    AcdatAccesso.collegamento_id == c.id, AcdatAccesso.user_id == chi))):  # fmt: skip
                a.account = (matrice["account"]["id"] or matrice["account"]["nome"])[:255]
        if c.stato != stato and c.stato != MAI:
            registra(db, c, "stato_cambiato", utente=utente, esito="ok" if stato in (OK, PARZIALE) else "errore",
                     dettaglio={"prima": c.stato, "dopo": stato, "motivo": esito})  # fmt: skip
        c.stato, c.esito = stato, esito
        guasto = matrice is not None and any(v.get("guasto") for v in matrice["matrice"].values())
        c.prossima_verifica = adesso() + (RIPROVA if stato == NON_RAGGIUNGIBILE or guasto else OGNI)
        await db.commit()
        return c
