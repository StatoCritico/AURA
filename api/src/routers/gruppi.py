"""AURA – amministrazione: gruppi di utenti, permessi sulle voci del menu, assegnazione degli
utenti a gruppi e strutture, percorsi dell'archivio CONTRATTI.

Gruppi e matrice dei permessi: common/gruppi.py. Percorsi: common/percorsi.py. Tutto è
riservato all'amministratore dell'ente, tranne la lettura dei percorsi (usata anche in
Archivi).
"""

from __future__ import annotations

import asyncio
import logging
import re
from http import HTTPStatus

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select

from deps import amministratore_ente, audit, autenticato, db, ente, utente
from web import ErroreApi, corpo, nessun_contenuto
from common import gruppi as G
from common import percorsi as P
from common.models import Gruppo, GruppoVoce, Percorso, Ruolo, Struttura, User

log = logging.getLogger("atti_api.gruppi")

bp = Blueprint("gruppi", __name__, url_prefix="/api/v1/amministrazione")


# --- gruppi e matrice dei permessi ---------------------------------------------------------


async def _gruppi_ordinati(sessione) -> list[Gruppo]:
    gruppi = await G.assicura_gruppi(sessione, ente().id)
    return sorted(gruppi.values(), key=lambda g: (g.ordine, g.nome))


async def _gruppo_dell_ente(sessione, gruppo_id: str) -> Gruppo:
    await G.assicura_gruppi(sessione, ente().id)
    g = await sessione.get(Gruppo, gruppo_id)
    if g is None or g.ente_id != ente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Gruppo non trovato")
    return g


async def _gruppo_out(sessione, g: Gruppo, utenti: int) -> dict:
    fissi = G.ruoli_bloccati(g.codice)
    return {
        "id": g.id, "codice": g.codice, "nome": g.nome, "ordine": g.ordine,
        "predefinito": bool(g.predefinito),
        # bloccato: permessi fissi (Admin, tutto `usa`); ruoli_fissi: niente ruoli da scegliere,
        # niente nome da cambiare e niente eliminazione (Admin e Visitatori)
        "bloccato": G.permesso_bloccato(g.codice) is not None,
        "ruoli_fissi": g.codice in G.BLOCCATI, "eliminabile": g.codice not in G.BLOCCATI,
        "ruoli": fissi if fissi is not None else list(g.ruoli or []),
        "voci": await G.voci_gruppo(sessione, g), "utenti": utenti,
    }  # fmt: skip


async def _conteggi(sessione, gruppi: list[Gruppo]) -> dict[str, int]:
    """Utenti per gruppo, contando come Visitatori (o Admin) quelli senza gruppo."""
    utenti = (await sessione.scalars(select(User).where(User.ente_id == ente().id))).all()
    per_codice = {g.codice: g for g in gruppi}
    conteggi: dict[str, int] = {g.id: 0 for g in gruppi}
    for u in utenti:
        gid = _gruppo_id_effettivo(u, per_codice)
        conteggi[gid] = conteggi.get(gid, 0) + 1
    return conteggi


def _gruppo_id_effettivo(u: User, per_codice: dict[str, Gruppo]) -> str:
    if u.gruppo_id:
        return u.gruppo_id
    return per_codice[G.ADMIN].id if Ruolo.ADMIN in (u.ruoli or []) else per_codice[G.VISITATORI].id


@bp.get("/gruppi")
@amministratore_ente
async def elenco_gruppi():
    """Gruppi (colonne della tabella) e voci del menu (righe: le principali del menu verticale
    con, sotto, le loro schede) con il permesso di ogni voce memorizzata: le schede e le
    principali senza schede (`memorizzata`). La pagina calcola quello delle principali con
    schede (uguale per tutte o «misto»)."""
    sessione = db()
    gruppi = await _gruppi_ordinati(sessione)
    conteggi = await _conteggi(sessione, gruppi)
    risposta = {
        "voci": [{"chiave": k, "etichetta": e, "principale": p, "memorizzata": k in G.FOGLIE}
                 for k, e, p in G.VOCI_MENU if k not in G.SEMPRE],
        "permessi": list(G.PERMESSI),
        "ruoli": list(Ruolo.TUTTI),
        "gruppi": [await _gruppo_out(sessione, g, conteggi.get(g.id, 0)) for g in gruppi],
    }  # fmt: skip
    await sessione.commit()  # gruppi predefiniti e righe nuove creati alla prima lettura
    return risposta


def _ruoli_validi(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    sconosciuti = set(v) - set(Ruolo.TUTTI)
    if sconosciuti:
        raise ValueError(f"Ruoli sconosciuti: {', '.join(sorted(sconosciuti))}")
    if Ruolo.ADMIN in v:
        raise ValueError("Il ruolo ADMIN è solo del gruppo Admin")
    return [r for r in Ruolo.TUTTI if r in v]


class GruppoNuovoIn(BaseModel):
    nome: str = Field(min_length=1, max_length=100)
    ruoli: list[str] = Field(default_factory=list)
    # «Duplica»: il nuovo gruppo copia permessi delle voci e ruoli interni di questo gruppo
    copia_da: str | None = Field(None, max_length=36)

    @field_validator("ruoli")
    @classmethod
    def _ruoli(cls, v: list[str]) -> list[str]:
        return _ruoli_validi(v) or []


class GruppoIn(BaseModel):
    """Si aggiornano solo i campi presenti."""

    nome: str | None = Field(default=None, min_length=1, max_length=100)
    ruoli: list[str] | None = None
    # voce -> usa | mostra | inattivo (anche solo alcune). Una voce principale con schede vale
    # per tutte le sue schede; se compaiono anche le schede, valgono queste.
    voci: dict[str, str] | None = None
    ordine: int | None = None

    @field_validator("ruoli")
    @classmethod
    def _ruoli(cls, v: list[str] | None) -> list[str] | None:
        return _ruoli_validi(v)

    @field_validator("voci")
    @classmethod
    def _voci(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is None:
            return None
        sconosciute = set(v) - set(G.VOCI)
        if sconosciute:
            raise ValueError(f"Voci sconosciute: {', '.join(sorted(sconosciute))}")
        errati = {p for p in v.values() if p not in G.PERMESSI}
        if errati:
            raise ValueError(f"Permessi non validi: {', '.join(sorted(errati))} (usa, mostra, inattivo)")
        return v


def _voci_memorizzate(voci: dict[str, str]) -> dict[str, str]:
    """Le voci chieste portate alle voci memorizzate: prima le principali (su tutte le schede),
    poi le schede indicate una per una."""
    esito: dict[str, str] = {}
    for voce, permesso in voci.items():
        if voce in G.PRINCIPALI:
            esito.update({k: permesso for k in G.foglie_di(voce)})
    esito.update({k: p for k, p in voci.items() if k in G.FOGLIE})
    return esito


async def _riallinea_utenti(sessione, g: Gruppo) -> int:
    utenti = (await sessione.scalars(select(User).where(User.gruppo_id == g.id))).all()
    for u in utenti:
        G.assegna(u, g)
    return len(utenti)


@bp.post("/gruppi")
@amministratore_ente
async def crea_gruppo():
    """Nuovo gruppo (una colonna in più), prima di Visitatori, con i permessi iniziali; con
    `copia_da` («Duplica») copia permessi delle voci e ruoli interni di quel gruppo (di Admin si
    copiano le voci a «Usa» ma non i ruoli, che sono di Admin soltanto)."""
    dati = corpo(GruppoNuovoIn)
    sessione = db()
    modello = await _gruppo_dell_ente(sessione, dati.copia_da) if dati.copia_da else None
    gruppi = await _gruppi_ordinati(sessione)
    nome = dati.nome.strip()
    codice = re.sub(r"[^A-Z0-9]+", "_", nome.upper()).strip("_")[:50] or "GRUPPO"
    if any(g.codice == codice or g.nome.lower() == nome.lower() for g in gruppi):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già un gruppo {nome}")
    # prima di Visitatori, che resta l'ultimo
    ordine = max((g.ordine for g in gruppi if g.codice != G.VISITATORI), default=0) + 1
    for g in gruppi:
        if g.codice == G.VISITATORI and g.ordine <= ordine:
            g.ordine = ordine + 1
    ruoli = dati.ruoli
    copiati: dict[str, str] = {}
    if modello is not None:
        if not ruoli and modello.codice not in G.BLOCCATI:
            ruoli = list(modello.ruoli or [])
        fisso = G.permesso_bloccato(modello.codice)
        righe = (await sessione.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id == modello.id))).all()
        copiati = {v: fisso for v in G.FOGLIE} if fisso else {r.voce: r.permesso for r in righe}
    g = Gruppo(ente_id=ente().id, codice=codice, nome=nome, ordine=ordine, ruoli=ruoli, predefinito=False)
    sessione.add(g)
    await sessione.flush()
    sessione.add_all([GruppoVoce(gruppo_id=g.id, voce=v, permesso=copiati.get(v) or G.permesso_iniziale(g.codice, v))
                      for v in G.FOGLIE])  # fmt: skip
    await sessione.flush()
    audit(sessione, utente(), "gruppo", g.id, "CREATO",
          {"nome": nome, "ruoli": ruoli, "copia_da": modello.nome if modello else None})  # fmt: skip
    risposta = await _gruppo_out(sessione, g, 0)
    await sessione.commit()
    return risposta, HTTPStatus.CREATED


@bp.put("/gruppi/<gruppo_id>")
@amministratore_ente
async def aggiorna_gruppo(gruppo_id: str):
    """Nome, ruoli interni e permessi delle voci. Admin ha tutte le voci a `usa` e tutti i
    ruoli; Visitatori non ha ruoli. Admin e Visitatori non si rinominano."""
    dati = corpo(GruppoIn)
    sessione = db()
    g = await _gruppo_dell_ente(sessione, gruppo_id)
    fisso = G.permesso_bloccato(g.codice)
    if fisso and dati.voci and any(p != fisso for p in dati.voci.values()):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo {g.nome} ha tutte le voci a «Usa»")
    if g.codice in G.BLOCCATI and dati.ruoli is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo {g.nome} ha i ruoli interni fissi")
    if dati.nome is not None:
        nome = dati.nome.strip()
        if g.codice in G.BLOCCATI and nome != g.nome:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo {g.nome} non si rinomina")
        altro = await sessione.scalar(select(Gruppo).where(
            Gruppo.ente_id == g.ente_id, func.lower(Gruppo.nome) == nome.lower(), Gruppo.id != g.id))  # fmt: skip
        if altro is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già un gruppo {nome}")
        g.nome = nome
    if dati.ordine is not None:
        g.ordine = dati.ordine
    riallineati = 0
    if dati.ruoli is not None:
        g.ruoli = dati.ruoli
        riallineati = await _riallinea_utenti(sessione, g)
    voci = _voci_memorizzate(dati.voci) if dati.voci and not fisso else {}
    if voci:
        righe = {v.voce: v for v in (await sessione.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id == g.id))).all()}
        for voce, permesso in voci.items():
            if voce in righe:
                righe[voce].permesso = permesso
            else:
                sessione.add(GruppoVoce(gruppo_id=g.id, voce=voce, permesso=permesso))
    await sessione.flush()
    audit(sessione, utente(), "gruppo", g.id, "AGGIORNATO",
          {"nome": g.nome, "ruoli": dati.ruoli, "voci": dati.voci, "utenti_riallineati": riallineati})  # fmt: skip
    utenti = (await _conteggi(sessione, await _gruppi_ordinati(sessione))).get(g.id, 0)
    risposta = await _gruppo_out(sessione, g, utenti)
    await sessione.commit()
    return risposta


@bp.delete("/gruppi/<gruppo_id>")
@amministratore_ente
async def elimina_gruppo(gruppo_id: str):
    """Elimina un gruppo (anche uno predefinito, tranne Admin e Visitatori). Se ha utenti va
    indicato dove spostarli (`?sposta_in=<id del gruppo>`, la pagina propone Visitatori):
    senza, 409 con il numero degli utenti. Non si spostano utenti in Admin da qui."""
    sessione = db()
    g = await _gruppo_dell_ente(sessione, gruppo_id)
    if g.codice in G.BLOCCATI:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo {g.nome} non si elimina")
    utenti = (await sessione.scalars(select(User).where(User.gruppo_id == g.id))).all()
    destinazione = None
    if utenti:
        sposta_in = request.args.get("sposta_in")
        if not sposta_in:
            raise ErroreApi(HTTPStatus.CONFLICT,
                            f"Il gruppo {g.nome} ha {len(utenti)} utenti: indica in quale gruppo spostarli")  # fmt: skip
        destinazione = await _gruppo_dell_ente(sessione, sposta_in)
        if destinazione.id == g.id:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Gli utenti vanno spostati in un altro gruppo")
        if destinazione.codice == G.ADMIN:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                            "Gli utenti non si spostano in Admin eliminando un gruppo: nominali uno per uno in Utenti")  # fmt: skip
        for u in utenti:
            G.assegna(u, destinazione)
    await sessione.execute(delete(GruppoVoce).where(GruppoVoce.gruppo_id == g.id))
    audit(sessione, utente(), "gruppo", g.id, "ELIMINATO",
          {"nome": g.nome, "utenti_spostati": len(utenti), "in": destinazione.codice if destinazione else None})  # fmt: skip
    await sessione.flush()
    await sessione.delete(g)
    await sessione.commit()
    return nessun_contenuto()


# --- utenti: gruppo e struttura ------------------------------------------------------------


def _utente_out(u: User, gruppo_id: str) -> dict:
    return {
        "id": u.id, "username": u.username, "nome_completo": u.nome_completo, "email": u.email,
        "origine": u.origine, "attivo": u.attivo, "gruppo_id": gruppo_id, "struttura_id": u.struttura_id,
        "ultimo_accesso": u.ultimo_accesso.isoformat() if u.ultimo_accesso else None,
    }  # fmt: skip


@bp.get("/utenti")
@amministratore_ente
async def elenco_utenti():
    """Utenti dell'ente con il gruppo (quelli non ancora mappati figurano in Visitatori),
    l'email e la struttura: per le pagine Utenti e Strutture a tre colonne."""
    sessione = db()
    gruppi = await _gruppi_ordinati(sessione)
    per_codice = {g.codice: g for g in gruppi}
    utenti = (await sessione.scalars(
        select(User).where(User.ente_id == ente().id).order_by(User.nome_completo, User.username))).all()  # fmt: skip
    risposta = [_utente_out(u, _gruppo_id_effettivo(u, per_codice)) for u in utenti]
    await sessione.commit()
    return risposta


async def _utente_dell_ente(sessione, utente_id: str) -> User:
    u = await sessione.get(User, utente_id)
    if u is None or u.ente_id != ente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Utente non trovato")
    return u


class SpostaGruppoIn(BaseModel):
    gruppo_id: str | None = None  # None: Visitatori


@bp.put("/utenti/<utente_id>/gruppo")
@amministratore_ente
async def sposta_in_gruppo(utente_id: str):
    """Freccia della pagina Utenti: mette l'utente nel gruppo (o in Visitatori) e ne
    ricopia i ruoli interni. L'amministratore non può togliersi da Admin."""
    dati = corpo(SpostaGruppoIn)
    sessione = db()
    u = await _utente_dell_ente(sessione, utente_id)
    gruppi = await G.assicura_gruppi(sessione, ente().id)
    g = gruppi[G.VISITATORI] if dati.gruppo_id is None else await _gruppo_dell_ente(sessione, dati.gruppo_id)
    if u.id == utente().id and g.codice != G.ADMIN:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non puoi toglierti dal gruppo Admin")
    precedente = u.gruppo_id
    era_admin = Ruolo.ADMIN in (u.ruoli or [])
    G.assegna(u, g)
    if g.codice == G.ADMIN and not era_admin and u.origine == "LOCALE":
        u.cambio_password = True  # password minima più lunga per gli amministratori
    audit(sessione, utente(), "utente", u.id, "GRUPPO", {"da": precedente, "a": g.id, "gruppo": g.codice})
    await sessione.commit()
    return _utente_out(u, g.id)


# --- permessi personali (Amministrazione → Organizzazione → Gruppi → Singoli utenti, 21/12/2026) ----------------


@bp.get("/utenti/<utente_id>/voci")
@amministratore_ente
async def voci_personali(utente_id: str):
    """Permessi dell'utente voce per voce: quelli del gruppo, quelli personali («gruppo» = nessuno, il
    predefinito) e quelli effettivi. Nel gruppo Admin non ci sono permessi personali (tutto «Usa»)."""
    sessione = db()
    u = await _utente_dell_ente(sessione, utente_id)
    g = await G.gruppo_effettivo(sessione, u)
    del_gruppo = await G.voci_gruppo(sessione, g)
    personali = await G.voci_personali(sessione, u)
    _, effettivi = await G.voci_utente(sessione, u)
    await sessione.commit()
    return {
        "utente": _utente_out(u, g.id), "gruppo": {"id": g.id, "codice": g.codice, "nome": g.nome},
        "bloccato": G.permesso_bloccato(g.codice) is not None,
        "voci": {v: personali.get(v, G.DA_GRUPPO) for v in G.FOGLIE},
        "del_gruppo": del_gruppo, "effettivi": effettivi,
    }  # fmt: skip


class VociPersonaliIn(BaseModel):
    voci: dict[str, str]

    @field_validator("voci")
    @classmethod
    def _valide(cls, v: dict[str, str]) -> dict[str, str]:
        for voce, permesso in v.items():
            if voce not in G.FOGLIE:
                raise ValueError(f"Voce sconosciuta: {voce}")
            if permesso not in (*G.PERMESSI, G.DA_GRUPPO):
                raise ValueError(f"Permesso non valido per {voce}: {permesso} (da gruppo, usa, mostra, inattivo)")
        return v


@bp.put("/utenti/<utente_id>/voci")
@amministratore_ente
async def salva_voci_personali(utente_id: str):
    """Cambia i permessi personali indicati (gli altri restano): «gruppo» toglie quello personale, così torna a
    valere il permesso del gruppo; usa, mostra, inattivo sovrascrivono il gruppo per quella voce."""
    from common.models import UtenteVoce

    dati = corpo(VociPersonaliIn)
    sessione = db()
    u = await _utente_dell_ente(sessione, utente_id)
    g = await G.gruppo_effettivo(sessione, u)
    if G.permesso_bloccato(g.codice) is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nel gruppo Admin i permessi sono tutti «Usa»: niente permessi personali")
    righe = {r.voce: r for r in (await sessione.scalars(select(UtenteVoce).where(UtenteVoce.user_id == u.id))).all()}
    cambi = {}
    for voce, permesso in dati.voci.items():
        r = righe.get(voce)
        if permesso == G.DA_GRUPPO:
            if r is not None:
                await sessione.delete(r)
                cambi[voce] = G.DA_GRUPPO
        elif r is None:
            sessione.add(UtenteVoce(user_id=u.id, voce=voce, permesso=permesso))
            cambi[voce] = permesso
        elif r.permesso != permesso:
            r.permesso = permesso
            cambi[voce] = permesso
    if cambi:
        audit(sessione, utente(), "utente", u.id, "PERMESSI_PERSONALI", cambi)
    await sessione.commit()
    return await voci_personali(utente_id)


class SpostaStrutturaIn(BaseModel):
    struttura_id: str | None = None  # None: senza struttura


@bp.put("/utenti/<utente_id>/struttura")
@amministratore_ente
async def sposta_in_struttura(utente_id: str):
    """Freccia della pagina Strutture: assegna l'utente alla struttura o lo lascia senza."""
    dati = corpo(SpostaStrutturaIn)
    sessione = db()
    u = await _utente_dell_ente(sessione, utente_id)
    if dati.struttura_id is not None:
        s = await sessione.get(Struttura, dati.struttura_id)
        if s is None or s.ente_id != ente().id:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Struttura non trovata")
    precedente = u.struttura_id
    u.struttura_id = dati.struttura_id
    audit(sessione, utente(), "utente", u.id, "STRUTTURA", {"da": precedente, "a": dati.struttura_id})
    gruppi = {g.codice: g for g in (await G.assicura_gruppi(sessione, ente().id)).values()}
    risposta = _utente_out(u, _gruppo_id_effettivo(u, gruppi))
    await sessione.commit()
    return risposta


# --- percorsi dell'archivio ----------------------------------------------------------------


async def _percorsi_out(sessione) -> dict:
    configurate = await P.sottocartelle(sessione, ente().id)
    salvate = {r.chiave for r in (await sessione.scalars(select(Percorso).where(Percorso.ente_id == ente().id))).all()}
    radice = P.radice()

    def stato() -> tuple[bool, dict[str, bool]]:
        return radice.is_dir(), {k: P.percorso(k, configurate).is_dir() for k in P.SOTTOCARTELLE}

    radice_esiste, esistono = await asyncio.to_thread(stato)
    return {
        "radice": str(radice),
        "variabile": P.AMBIENTE_RADICE,
        "radice_esiste": radice_esiste,
        "percorsi": [
            {"chiave": k, "etichetta": etichetta, "sottocartella": configurate[k], "predefinita": P.predefinita(k),
             "personalizzata": k in salvate, "percorso": str(P.percorso(k, configurate)), "esiste": esistono[k]}
            for k, (etichetta, _) in P.SOTTOCARTELLE.items()
        ],
    }  # fmt: skip


@bp.get("/percorsi")
@autenticato(modulo=None)
async def percorsi():
    """Cartella CONTRATTI montata e sottocartelle delle funzioni (per tutti gli utenti: le
    mostra anche la pagina Archivi)."""
    return await _percorsi_out(db())


class PercorsiIn(BaseModel):
    sottocartelle: dict[str, str | None]  # chiave -> nome; vuoto o None: torna il predefinito

    @field_validator("sottocartelle")
    @classmethod
    def _chiavi(cls, v: dict[str, str | None]) -> dict[str, str | None]:
        sconosciute = set(v) - set(P.SOTTOCARTELLE)
        if sconosciute:
            raise ValueError(f"Percorsi sconosciuti: {', '.join(sorted(sconosciute))}")
        return v


@bp.put("/percorsi")
@amministratore_ente
async def aggiorna_percorsi():
    dati = corpo(PercorsiIn)
    sessione = db()
    salvate = {r.chiave: r for r in (await sessione.scalars(select(Percorso).where(Percorso.ente_id == ente().id))).all()}
    for chiave, valore in dati.sottocartelle.items():
        if not (valore or "").strip():
            if chiave in salvate:
                await sessione.delete(salvate[chiave])
            continue
        try:
            normale = P.normalizza(valore)
        except P.PercorsoNonValido as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{P.SOTTOCARTELLE[chiave][0]}: {e}") from e
        if chiave in salvate:
            salvate[chiave].percorso = normale
        else:
            sessione.add(Percorso(ente_id=ente().id, chiave=chiave, percorso=normale))
    await sessione.flush()
    audit(sessione, utente(), "ente", ente().id, "PERCORSI", {"sottocartelle": dati.sottocartelle})
    risposta = await _percorsi_out(sessione)
    await sessione.commit()
    return risposta


@bp.post("/percorsi/crea-cartelle")
@amministratore_ente
async def crea_cartelle():
    """Crea nella cartella montata le sottocartelle che mancano (non la radice: se manca, la
    condivisione non è montata)."""
    sessione = db()
    configurate = await P.sottocartelle(sessione, ente().id)
    radice = P.radice()

    def crea() -> list[str]:
        if not radice.is_dir():
            raise ErroreApi(HTTPStatus.CONFLICT, f"La cartella {radice} non esiste: la condivisione CONTRATTI non è montata")
        create = []
        for k in P.SOTTOCARTELLE:
            cartella = P.percorso(k, configurate)
            if not cartella.is_dir():
                cartella.mkdir(parents=True, exist_ok=True)
                create.append(str(cartella))
        return create

    try:
        create = await asyncio.to_thread(crea)
    except OSError as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, f"Cartelle non create: {e.strerror or e}") from e
    audit(sessione, utente(), "ente", ente().id, "PERCORSI_CREATI", {"cartelle": create})
    await sessione.commit()
    return {**await _percorsi_out(sessione), "create": create}


# --- destinatari delle e-mail per tipo (20/12/2026, migrazione 0122) -------------------------------


@bp.get("/email-destinatari")
@amministratore_ente
async def email_destinatari():
    """Per ogni tipo di e-mail di AURA (common/destinatari_email.py, primo tipo «Attivatori») gli utenti
    scelti e chi la riceve davvero (senza scelte: il gruppo di ripiego)."""
    from common import destinatari_email as DE
    from common.contratti.sigle import compila as compila_sigle

    sessione = db()
    tipi = []
    for t in DE.TIPI_EMAIL.values():
        scelti = await DE.scelti(sessione, ente().id, t.codice)
        effettivi = await DE.destinatari(sessione, ente().id, t.codice)
        candidati = await DE.candidati(sessione, ente().id, t.codice)
        tipi.append({"codice": t.codice, "nome": t.nome, "descrizione": t.descrizione, "ripiego": t.ripiego_gruppo,
                     "utenti": scelti, "effettivi": [{"id": u.id, "nome": u.nome_completo or u.username,
                                                      "email": u.email} for u in effettivi],
                     # utenti fra cui scegliere (None: tutti gli utenti dell'ente); per gli Attivatori gli Amministrativi
                     "solo_gruppo": await DE.nome_gruppo(sessione, ente().id, t.solo_gruppo),
                     "candidati": None if candidati is None else [
                         {"id": u.id, "username": u.username, "nome_completo": u.nome_completo, "email": u.email}
                         for u in candidati]})  # fmt: skip
    # chi non ha la sigla prende le iniziali, se sono libere (common/contratti/sigle.py)
    amministrativi = await DE.candidati(sessione, ente().id, DE.ATTIVATORI) or []
    if nuove := await compila_sigle(sessione, amministrativi):
        audit(sessione, utente(), "contratti.sigle", ente().id, "COMPILA", {"sigle": nuove})
        await sessione.commit()
    try:  # sigle per i contratti degli utenti (migrazione 0121): per gli Attivatori
        righe = await sessione.execute(select(User.id, User.sigla_contratti).where(User.ente_id == ente().id))
        sigle = {i: x for i, x in righe.all() if x}
    except Exception:  # noqa: BLE001 - colonna non ancora creata
        await sessione.rollback()
        sigle = {}
    return {"tipi": tipi, "sigle": sigle}


class DestinatariIn(BaseModel):
    utenti: list[str] = Field(default_factory=list, max_length=500)


@bp.put("/email-destinatari/<tipo>")
@amministratore_ente
async def imposta_email_destinatari(tipo: str):
    """Sostituisce gli utenti che ricevono le e-mail del tipo (vuoto: torna il gruppo di ripiego)."""
    from common import destinatari_email as DE

    if tipo not in DE.TIPI_EMAIL:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tipo di e-mail sconosciuto")
    sessione = db()
    ids = list(dict.fromkeys(corpo(DestinatariIn).utenti))
    if ids:
        validi = set(await sessione.scalars(select(User.id).where(User.ente_id == ente().id, User.id.in_(ids))))
        if len(validi) != len(ids):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Utente non trovato")
        candidati = await DE.candidati(sessione, ente().id, tipo)
        if candidati is not None and not set(ids) <= {u.id for u in candidati}:
            gruppo = await DE.nome_gruppo(sessione, ente().id, DE.TIPI_EMAIL[tipo].solo_gruppo)
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                            f"I destinatari «{DE.TIPI_EMAIL[tipo].nome}» si scelgono solo fra gli utenti attivi del "
                            f"gruppo {gruppo}")  # fmt: skip
    await DE.imposta(sessione, ente().id, tipo, ids)
    audit(sessione, utente(), "email_destinatari", tipo, "MODIFICA", {"utenti": len(ids)})
    await sessione.commit()
    return await email_destinatari()
