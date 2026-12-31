"""Scadenzario unico (31/12/2026, progettazione/aura_scadenzario.md). AURA-Home è di tutti: ogni riga si vede solo con «Mostra» sulla sua scheda e
si assegna, si rinvia o si scarica solo con «Usa» (common/scadenzario/vista.py)."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from common import gruppi as G
from common.models import Ruolo, Struttura, User
from common.scadenzario import modelli as M
from common.scadenzario import raccolta as R
from common.scadenzario import vista as V
from deps import audit, autenticato, db, ente_dei_dati, ente_id, risorse, utente
from web import ErroreApi, allegato_foglio, corpo, nessun_contenuto

bp = Blueprint("scadenzario", __name__, url_prefix="/api/v1/scadenzario")
MASSIMO = 500  # righe a video


def _no(testo: str, stato: int = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, testo)


async def _righe(*, chiuse: bool = False) -> tuple[list[dict[str, Any]], R.Raccolta, V.Chi]:
    raccolta = await R.leggi(risorse().sessionmaker, ente_id(), con_dati=ente_dei_dati(), aggiorna=request.args.get("aggiorna") == "1")
    chi = await V.chi(db(), utente())
    contorno = await V.carica(db(), ente_id(), chiuse=chiuse)
    return V.componi([] if chiuse else raccolta.righe, contorno, chi), raccolta, chi


def _filtrate(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    a = request.args
    return V.filtra(righe, mie=a.get("mie") == "1", area=a.get("area") or "", q=a.get("q") or "", senza_rinviate=a.get("senza_rinviate") == "1")


def _della_vista(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`mese` (AAAA-MM, per il calendario) o `vista` (scadute, 7, 30, 90, 180; predefinito 30)."""
    if mese := request.args.get("mese"):
        try:
            date.fromisoformat(f"{mese}-01")
        except ValueError as e:
            raise _no("Mese non valido: AAAA-MM") from e
        return [r for r in righe if r["data"].isoformat().startswith(mese)]
    if request.args.get("chiuse") == "1":
        return righe
    vista = request.args.get("vista") or "30"
    if vista not in V.VISTE:
        raise _no(f"Vista: {', '.join(V.VISTE)}")
    return [r for r in righe if V.nella_vista(r, vista)]


@bp.get("")
@autenticato(modulo=None)
async def scadenze():
    """Scadenze di tutti i moduli e scritte a mano che l'utente può vedere. `vista`: scadute, 7, 30, 90, 180 (entro N giorni, le scadute a parte);
    `mese`: AAAA-MM per il calendario; `mie`=1: di cui è responsabile o sostituto; `area`, `q`: filtri; `senza_rinviate`=1; `chiuse`=1: quelle
    scritte a mano e chiuse; `aggiorna`=1: rilegge i moduli."""
    righe, raccolta, chi = await _righe(chiuse=request.args.get("chiuse") == "1")
    filtrate = _filtrate(righe)
    vista = _della_vista(filtrate)
    return {"scadenze": vista[:MASSIMO], "totale": len(vista), "conti": V.conti(filtrate), "aree": sorted({r["area"] for r in righe}),
            "scadute_dal": min((r["data"] for r in filtrate if r["giorni"] < 0), default=None), "non_letti": [m["nome"] for m in raccolta.mancanti],
            "letta_il": raccolta.letta_il.isoformat(), "puo_scrivere": chi.scrive, "amministratore": chi.admin}  # fmt: skip


@bp.get("/esporta")
@autenticato(modulo=None)
async def esporta():
    """Le scadenze con gli stessi filtri (`formato` xlsx, ods, csv): solo quelle delle schede in cui l'utente ha «Usa»."""
    righe, _, _ = await _righe(chiuse=request.args.get("chiuse") == "1")
    scelte = [r for r in _della_vista(_filtrate(righe)) if r["modificabile"]]
    if not scelte and not any(r["modificabile"] for r in righe):
        raise _no("Per scaricare serve «Usa» su almeno una delle schede delle scadenze", HTTPStatus.FORBIDDEN)
    titoli = ["Data", "Giorni", "Che cosa", "Riguarda", "Dettaglio", "Area", "Dove", "Importante", "Responsabile", "Sostituto", "Rinviata al", "Motivo del rinvio"]
    corpo_ = [[r["data"], r["giorni"], r["titolo"], r["oggetto"], r["dettaglio"], r["area"], r["dove"], "sì" if r["peso"] == "alto" else None, r["responsabile"],
               r["sostituto"], r["rinvio"]["al"] if r["rinvio"] else None, r["rinvio"]["motivo"] if r["rinvio"] else None] for r in scelte]  # fmt: skip
    return allegato_foglio(titoli, corpo_, "scadenzario", foglio="Scadenze")


# --------------------------------------------------------------------------- responsabile, sostituto, rinvio


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class QualeIn(_In):
    fonte: str = Field(max_length=40)
    chiave: str = Field(max_length=190)


class PersoneIn(QualeIn):
    responsabile_id: str | None = None
    sostituto_id: str | None = None


class RinvioIn(QualeIn):
    al: date | None = None  # vuota: toglie il rinvio
    motivo: str | None = Field(None, max_length=1000)


async def _modificabile(dati: QualeIn) -> dict[str, Any]:
    righe, _, _ = await _righe()
    r = next((r for r in righe if (r["fonte"], r["chiave"]) == (dati.fonte, dati.chiave)), None)
    if r is None:
        raise _no("La scadenza non c'è più: forse il dato è stato aggiornato", HTTPStatus.NOT_FOUND)
    if not r["modificabile"]:
        raise _no("Serve «Usa» sulla scheda di questa scadenza", HTTPStatus.FORBIDDEN)
    return r


async def _persona(id_: str | None, voce: str | None) -> User | None:
    """La persona scelta: attiva e, se la scadenza è di una scheda, in grado di vederla."""
    if not id_:
        return None
    u = await db().get(User, id_)
    if u is None or u.ente_id != ente_id() or not u.attivo:
        raise _no("Persona non trovata fra gli utenti attivi")
    if voce and not (await V.chi(db(), u)).vede(voce):
        raise _no(f"{V.nome(u)} non vede la scheda di questa scadenza: scegli un'altra persona o chiedi il permesso all'amministratore")
    return u


async def _leggi_seguito(fonte: str, chiave: str) -> M.Seguito | None:
    return (await db().scalars(select(M.Seguito).where(M.Seguito.ente_id == ente_id(), M.Seguito.fonte == fonte, M.Seguito.chiave == chiave))).first()


async def _seguito(fonte: str, chiave: str) -> M.Seguito:
    s = await _leggi_seguito(fonte, chiave)
    if s is None:
        s = M.Seguito(ente_id=ente_id(), fonte=fonte, chiave=chiave)
        db().add(s)
    s.modificato_da = utente().username[:100]
    return s


async def _riga(fonte: str, chiave: str) -> dict[str, Any]:
    righe, _, _ = await _righe()
    return next((r for r in righe if (r["fonte"], r["chiave"]) == (fonte, chiave)), {})


@bp.put("/persone")
@autenticato(modulo=None)
async def assegna():
    """Responsabile e sostituto di una scadenza. Vuoti: torna quello che dice il modulo (es. il RUP)."""
    dati = corpo(PersoneIn)
    r = await _modificabile(dati)
    if dati.responsabile_id and dati.responsabile_id == dati.sostituto_id:
        raise _no("Responsabile e sostituto devono essere due persone diverse")
    responsabile, sostituto = await _persona(dati.responsabile_id, r["voce"]), await _persona(dati.sostituto_id, r["voce"])
    s = await _seguito(dati.fonte, dati.chiave)
    s.responsabile_id, s.sostituto_id = responsabile and responsabile.id, sostituto and sostituto.id
    audit(db(), utente(), "scadenzario", f"{dati.fonte}|{dati.chiave}", "PERSONE", {"scadenza": dati.chiave, "responsabile": V.nome(responsabile), "sostituto": V.nome(sostituto)})
    await db().commit()
    return await _riga(dati.fonte, dati.chiave)


@bp.put("/rinvio")
@autenticato(modulo=None)
async def rinvia():
    """Rinvia il promemoria con un motivo. La data di legge non cambia e resta a video; se nel modulo la data cambia, il rinvio non vale più."""
    dati = corpo(RinvioIn)
    r = await _modificabile(dati)
    if dati.al is not None and not dati.motivo:
        raise _no("Scrivi il motivo del rinvio")
    if dati.al is not None and dati.al <= date.today():
        raise _no("La data del rinvio deve essere futura")
    s = await _seguito(dati.fonte, dati.chiave)
    if dati.al is None:
        s.rinviata_al = s.rinvio_motivo = s.rinvio_data = s.rinvio_da = s.rinvio_il = None
    else:
        s.rinviata_al, s.rinvio_motivo, s.rinvio_data, s.rinvio_da, s.rinvio_il = dati.al, dati.motivo, r["data"], utente().username[:100], M.adesso()
    audit(db(), utente(), "scadenzario", f"{dati.fonte}|{dati.chiave}", "RINVIO", {"scadenza": dati.chiave, "data": r["data"].isoformat(),
          "al": dati.al.isoformat() if dati.al else None, "motivo": dati.motivo})  # fmt: skip
    await db().commit()
    return await _riga(dati.fonte, dati.chiave)


@bp.get("/persone")
@autenticato(modulo=None)
async def persone():
    """Gli utenti attivi fra cui scegliere; con `voce` solo chi vede quella scheda."""
    chi = await V.chi(db(), utente())
    if not chi.scrive:
        raise _no("Serve «Usa» su almeno una scheda", HTTPStatus.FORBIDDEN)
    voce = request.args.get("voce")
    contorno = await V.carica(db(), ente_id())
    out = []
    for u in contorno.persone.values():
        if u.attivo and (not voce or (await V.chi(db(), u)).vede(voce)):
            out.append({"id": u.id, "nome": V.nome(u)})
    return {"persone": sorted(out, key=lambda x: x["nome"].lower())}


# --------------------------------------------------------------------------- scadenze scritte a mano


class LiberaIn(_In):
    data: date
    titolo: str = Field(min_length=1, max_length=200)
    oggetto: str | None = Field(None, max_length=255)
    dettaglio: str | None = Field(None, max_length=2000)
    voce: str | None = Field(None, max_length=60)
    peso: Literal["normale", "alto"] = "normale"
    responsabile_id: str | None = None
    sostituto_id: str | None = None


class ChiudiIn(_In):
    nota: str | None = Field(None, max_length=1000)


async def _libera(id_: str) -> M.Libera:
    x = await db().get(M.Libera, id_)
    if x is None or x.ente_id != ente_id():
        raise _no("Scadenza non trovata", HTTPStatus.NOT_FOUND)
    s, chi = await _leggi_seguito(M.LIBERE, id_), await V.chi(db(), utente())
    if chi.admin or x.creata_da_id == chi.id or s is not None and chi.id in (s.responsabile_id, s.sostituto_id) or x.voce and chi.usa(x.voce):
        return x
    if x.voce and chi.vede(x.voce):
        raise _no("La modifica chi l'ha scritta, il responsabile o chi ha «Usa» sulla sua scheda", HTTPStatus.FORBIDDEN)
    raise _no("Scadenza non trovata", HTTPStatus.NOT_FOUND)


async def _scrivi(x: M.Libera, dati: LiberaIn, azione: str) -> dict[str, Any]:
    chi = await V.chi(db(), utente())
    if dati.voce and dati.voce != x.voce:
        if dati.voce not in G.FOGLIE or dati.voce in G.RIGHE_MACRO or dati.voce == "home":
            raise _no("Scheda del menu sconosciuta")
        if not chi.usa(dati.voce):
            raise _no("Per farla vedere a chi usa quella scheda serve «Usa» lì", HTTPStatus.FORBIDDEN)
    if dati.responsabile_id and dati.responsabile_id == dati.sostituto_id:
        raise _no("Responsabile e sostituto devono essere due persone diverse")
    responsabile, sostituto = await _persona(dati.responsabile_id, None), await _persona(dati.sostituto_id, None)
    for k in ("data", "titolo", "oggetto", "dettaglio", "voce", "peso"):
        setattr(x, k, getattr(dati, k) or None)
    db().add(x)
    await db().flush()
    s = await _seguito(M.LIBERE, x.id)
    s.responsabile_id, s.sostituto_id = responsabile and responsabile.id, sostituto and sostituto.id
    audit(db(), utente(), "scadenzario_libere", x.id, azione, {"titolo": x.titolo, "data": x.data.isoformat()})
    await db().commit()
    return await _riga(M.LIBERE, x.id)


@bp.post("/libere")
@autenticato(modulo=None)
async def nuova():
    """Una scadenza scritta a mano. Senza `voce` la vedono solo chi la scrive, il responsabile e il sostituto; con `voce` chi vede quella scheda."""
    dati = corpo(LiberaIn)
    if not (await V.chi(db(), utente())).scrive:
        raise _no("Serve «Usa» su almeno una scheda", HTTPStatus.FORBIDDEN)
    return await _scrivi(M.Libera(ente_id=ente_id(), creata_da_id=utente().id), dati, "NUOVA"), HTTPStatus.CREATED


@bp.put("/libere/<id_>")
@autenticato(modulo=None)
async def modifica(id_: str):
    """Corregge una scadenza scritta a mano: si manda per intero."""
    return await _scrivi(await _libera(id_), corpo(LiberaIn), "MODIFICA")


@bp.post("/libere/<id_>/chiudi")
@autenticato(modulo=None)
async def chiudi(id_: str):
    """Chiude una scadenza scritta a mano; quelle dei moduli si chiudono da sole quando il dato cambia."""
    dati = corpo(ChiudiIn)
    x = await _libera(id_)
    x.chiusa_il, x.chiusa_da, x.chiusura_nota = M.adesso(), utente().username[:100], dati.nota
    audit(db(), utente(), "scadenzario_libere", x.id, "CHIUDI", {"titolo": x.titolo, "nota": dati.nota})
    await db().commit()
    return nessun_contenuto()


@bp.post("/libere/<id_>/riapri")
@autenticato(modulo=None)
async def riapri(id_: str):
    """Riapre una scadenza scritta a mano chiusa per sbaglio."""
    x = await _libera(id_)
    x.chiusa_il = x.chiusa_da = x.chiusura_nota = None
    audit(db(), utente(), "scadenzario_libere", x.id, "RIAPRI", {"titolo": x.titolo})
    await db().commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- impostazioni dell'amministratore


class ImpostazioniIn(_In):
    email_unica: bool
    solleciti: bool


async def _impostazioni() -> dict[str, Any]:
    i = await db().get(M.Impostazioni, ente_id())
    persone = list((await V.carica(db(), ente_id())).persone.values())
    strutture = {s.id: s for s in await db().scalars(select(Struttura).where(Struttura.ente_id == ente_id()))}
    senza = sorted({strutture[u.struttura_id].descrizione for u in persone if u.attivo and u.struttura_id in strutture and V.capo(u, strutture, persone) is None})
    return {"email_unica": bool(i and i.email_unica), "solleciti": bool(i and i.solleciti), "strutture_senza_capo": senza,
            "utenti_senza_struttura": sum(u.attivo and not u.struttura_id for u in persone)}  # fmt: skip


@bp.get("/impostazioni")
@autenticato(Ruolo.ADMIN, modulo=None)
async def leggi_impostazioni():
    """E-mail unica del lunedì e solleciti; quali strutture non hanno un responsabile riconosciuto fra gli utenti."""
    return await _impostazioni()


@bp.put("/impostazioni")
@autenticato(Ruolo.ADMIN, modulo=None)
async def salva_impostazioni():
    """Accende o spegne l'e-mail unica del lunedì (al posto di quelle dei moduli) e i solleciti."""
    dati = corpo(ImpostazioniIn)
    i = await db().get(M.Impostazioni, ente_id())
    if i is None:
        i = M.Impostazioni(ente_id=ente_id())
        db().add(i)
    i.email_unica, i.solleciti, i.aggiornato_da = dati.email_unica, dati.solleciti, utente().username[:100]
    audit(db(), utente(), "scadenzario", ente_id(), "IMPOSTAZIONI", dati.model_dump())
    await db().commit()
    return await _impostazioni()
