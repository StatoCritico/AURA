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

from flask import Blueprint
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
        "predefinito": g.predefinito, "bloccato": g.codice in G.BLOCCATI,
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
    """Gruppi (righe) e voci del menu (colonne) con il permesso di ogni cella."""
    sessione = db()
    gruppi = await _gruppi_ordinati(sessione)
    conteggi = await _conteggi(sessione, gruppi)
    risposta = {
        "voci": [{"chiave": k, "etichetta": v} for k, v in G.VOCI.items()],
        "permessi": list(G.PERMESSI),
        "ruoli": list(Ruolo.TUTTI),
        "gruppi": [await _gruppo_out(sessione, g, conteggi.get(g.id, 0)) for g in gruppi],
    }
    await sessione.commit()  # gruppi predefiniti creati alla prima lettura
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

    @field_validator("ruoli")
    @classmethod
    def _ruoli(cls, v: list[str]) -> list[str]:
        return _ruoli_validi(v) or []


class GruppoIn(BaseModel):
    """Si aggiornano solo i campi presenti."""

    nome: str | None = Field(default=None, min_length=1, max_length=100)
    ruoli: list[str] | None = None
    voci: dict[str, str] | None = None  # voce -> usa | mostra | inattivo (anche solo alcune)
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


async def _riallinea_utenti(sessione, g: Gruppo) -> int:
    utenti = (await sessione.scalars(select(User).where(User.gruppo_id == g.id))).all()
    for u in utenti:
        G.assegna(u, g)
    return len(utenti)


@bp.post("/gruppi")
@amministratore_ente
async def crea_gruppo():
    dati = corpo(GruppoNuovoIn)
    sessione = db()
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
    g = Gruppo(ente_id=ente().id, codice=codice, nome=nome, ordine=ordine, ruoli=dati.ruoli, predefinito=False)
    sessione.add(g)
    await sessione.flush()
    sessione.add_all([GruppoVoce(gruppo_id=g.id, voce=v, permesso=G.MOSTRA) for v in G.VOCI])
    await sessione.flush()
    audit(sessione, utente(), "gruppo", g.id, "CREATO", {"nome": nome, "ruoli": dati.ruoli})
    risposta = await _gruppo_out(sessione, g, 0)
    await sessione.commit()
    return risposta, HTTPStatus.CREATED


@bp.put("/gruppi/<gruppo_id>")
@amministratore_ente
async def aggiorna_gruppo(gruppo_id: str):
    """Nome, ruoli interni e permessi delle voci. Admin e Visitatori hanno ruoli e permessi
    fissi (Admin: tutto `usa`; Visitatori: tutto `mostra`)."""
    dati = corpo(GruppoIn)
    sessione = db()
    g = await _gruppo_dell_ente(sessione, gruppo_id)
    bloccato = g.codice in G.BLOCCATI
    if bloccato and (dati.ruoli is not None or dati.voci):
        fisso = G.permesso_bloccato(g.codice)
        if dati.ruoli is not None or any(p != fisso for p in dati.voci.values()):
            raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo {g.nome} ha ruoli e permessi fissi")
    if dati.nome is not None:
        nome = dati.nome.strip()
        altro = await sessione.scalar(select(Gruppo).where(
            Gruppo.ente_id == g.ente_id, func.lower(Gruppo.nome) == nome.lower(), Gruppo.id != g.id))  # fmt: skip
        if altro is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già un gruppo {nome}")
        g.nome = nome
    if dati.ordine is not None:
        g.ordine = dati.ordine
    riallineati = 0
    if dati.ruoli is not None and not bloccato:
        g.ruoli = dati.ruoli
        riallineati = await _riallinea_utenti(sessione, g)
    if dati.voci and not bloccato:
        righe = {v.voce: v for v in (await sessione.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id == g.id))).all()}
        for voce, permesso in dati.voci.items():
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
    """Solo i gruppi aggiunti dall'ente: i loro utenti tornano in Visitatori."""
    sessione = db()
    g = await _gruppo_dell_ente(sessione, gruppo_id)
    if g.predefinito or g.codice in G.PREDEFINITI:
        raise ErroreApi(HTTPStatus.CONFLICT, "I gruppi predefiniti non si eliminano")
    visitatori = (await G.assicura_gruppi(sessione, ente().id))[G.VISITATORI]
    spostati = 0
    for u in (await sessione.scalars(select(User).where(User.gruppo_id == g.id))).all():
        G.assegna(u, visitatori)
        spostati += 1
    await sessione.execute(delete(GruppoVoce).where(GruppoVoce.gruppo_id == g.id))
    audit(sessione, utente(), "gruppo", g.id, "ELIMINATO", {"nome": g.nome, "utenti_in_visitatori": spostati})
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
