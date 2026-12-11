"""Contratti → Proposte RUP e Presa in carico (AURA, 10/12/2026, progettazione/aura_contratti.md).

I contratti nascono dai RUP con un **modulo RUP** (tabella `proposte_contratto`, regole in
common/contratti/proposte.py):

- il RUP crea uno o più moduli (bozza), li **salva** quando vuole (`PUT`, contenuto anche parziale) e
  preme **Crea** (`POST /proposte/<id>/invia`): se mancano campi obbligatori o sono errati la risposta
  è 422 con `errori` (campo → messaggio, l'app li segna in rosso), altrimenti il modulo passa agli
  amministrativi (inviata) che sono avvisati per e-mail;
- gli **amministrativi** (scheda «Presa in carico», che si apre sulle proposte inviate) scelgono una
  proposta e la **prendono in carico** (assegnatario = sé stessi) o la **assegnano a un collega**
  (e-mail al collega); confermano o correggono l'**oggetto esteso** (precompilato con l'oggetto del RUP;
  l'oggetto compatto è generato da quello), la **respingono** al RUP (con il motivo, e-mail al RUP, che
  corregge e preme di nuovo Crea) o **creano il contratto**: riga in `contratti` (il codice lo assegna il
  trigger), CUP collegati, cartella sul server (regole v04) con 01_Istruttoria e 03_Invito e le
  dichiarazioni di assenza di conflitto di interessi del RUP e del DEC o DL
  (common/contratti/moduli_avvio.py), e-mail al RUP e all'assegnatario.

Decisioni dell'utente dell'11/12/2026: le proposte le scrive solo chi è già nella tabella `rup` (attivo),
per sé stesso (403 altrimenti); «Crea contratto» usa l'assegnatario registrato nella proposta (422 se la
proposta non è presa in carico né assegnata, se l'oggetto esteso non è stato confermato o se il RUP non è
più fra i RUP). La sigla del codice e della cartella è `users.sigla_contratti` dell'assegnatario
(`GET /contratti/assegnatari`, `PUT /sigle/<user_id>` per l'amministratore).

Permessi (matrice dei Gruppi): `contratti.proposte` («Proposte RUP»: il RUP vede e modifica solo i suoi
moduli) e `contratti.presa_in_carico` («Presa in carico»: gli amministrativi vedono tutti i moduli
inviati, presi, creati e respinti). Il ruolo ADMIN vede tutto.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from common import gruppi as G
from common import percorsi, posta
from common.contratti import importazione as imp
from common.contratti import moduli_avvio as M
from common.contratti import proposte as P
from common.contratti.modelli import (
    BOZZA,
    CREATA,
    INVIATA,
    PRESA_IN_CARICO,
    RESPINTA,
    STATI_PROPOSTA,
    PropostaContratto,
)
from common.models import Gruppo, Ruolo, User
from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti, messaggio_errore
from common.nocobase.modelli import CATEGORIE_CONTRATTO, Contratto, Rup, TipoContratto, tipo_da_codice
from sqlalchemy.exc import DBAPIError, IntegrityError

from auth.gruppi import richiede_voce, verifica_voce
from deps import audit, db, db_nocobase, ente, ente_id, richiede_ente_nocobase, utente
from web import ErroreApi, corpo, nessun_contenuto

log = logging.getLogger("atti_api.proposte")

bp = Blueprint("contratti_proposte", __name__, url_prefix="/api/v1/contratti")

V_PROPOSTE = "contratti.proposte"
V_PRESA = "contratti.presa_in_carico"
GRUPPO_AMMINISTRATIVI = "AMMINISTRATIVI"
MODIFICABILI_DAL_RUP = (BOZZA, RESPINTA)
DA_PRENDERE = (INVIATA, PRESA_IN_CARICO)


# --- aiuti ---------------------------------------------------------------------------------------


def _nb():
    richiede_ente_nocobase()
    return db_nocobase()


def _chi() -> str:
    return utente().username


async def _puo(voce: str, livello: str) -> bool:
    try:
        await verifica_voce(voce, livello)
    except ErroreApi:
        return False
    return True


def _iso(v: datetime | date | None) -> str | None:
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else v.isoformat() if v else None


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


async def _proposta(proposta_id: str) -> PropostaContratto:
    p = await db().get(PropostaContratto, proposta_id)
    if p is None or p.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Proposta non trovata")
    return p


def _errore_campi(messaggio: str, errori: dict[str, str]):
    """Risposta 422 con il dizionario campo → messaggio (l'app segna i campi in rosso e apre un popup)."""
    return {"errore": messaggio, "detail": messaggio, "errori": errori}, HTTPStatus.UNPROCESSABLE_ENTITY


def _mia(p: PropostaContratto) -> bool:
    return p.rup_utente_id == utente().id


async def _leggibile(p: PropostaContratto) -> None:
    """Il RUP vede i suoi moduli; chi ha la presa in carico (anche solo «Mostra») vede i moduli non in
    bozza di tutti; ADMIN tutto. Agli altri il modulo «non c'è» (404)."""
    if _mia(p) or utente().ha_ruolo(Ruolo.ADMIN):
        return
    if p.stato != BOZZA and await _puo(V_PRESA, G.MOSTRA):
        return
    raise ErroreApi(HTTPStatus.NOT_FOUND, "Proposta non trovata")


async def _nomi_utenti(ids: set[str | None]) -> dict[str, User]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in await db().scalars(select(User).where(User.id.in_(ids)))}


async def _sigle(ids: set[str]) -> dict[str, str | None]:
    """users.sigla_contratti (colonna della migrazione 0099, caricata solo qui)."""
    if not ids:
        return {}
    try:
        righe = await db().execute(select(User.id, User.sigla_contratti).where(User.id.in_(ids)))
    except DBAPIError:  # migrazione 0099 non eseguita
        await db().rollback()
        return {}
    return {i: s for i, s in righe.all()}


async def _rup_attivo(email: str | None) -> Rup | None:
    """La riga della tabella `rup` con questa e-mail (senza badare a maiuscole), se il RUP è attivo
    (`attivo` vuoto vale come attivo, come nelle righe nate in NocoBase)."""
    if not email or not email.strip():
        return None
    q = select(Rup).where(func.lower(Rup.email) == email.strip().lower())
    for r in (await _nb().scalars(q)).all():
        if r.attivo is not False:
            return r
    return None


async def _richiede_rup() -> Rup:
    """Le proposte le scrive solo un utente che è già RUP (tabella `rup`), per sé stesso: 403 altrimenti."""
    r = await _rup_attivo(utente().email)
    if r is None:
        raise ErroreApi(HTTPStatus.FORBIDDEN, P.NON_RUP)
    return r


async def _tipo_sigla(p: PropostaContratto) -> str | None:
    if p.tipo_contratto_id:
        t = await scrittura.leggi(_nb(), TipoContratto, p.tipo_contratto_id)
        if t is not None:
            return t.sigla
    return "CA" if p.padre_id else None


async def _errori(p: PropostaContratto) -> dict[str, str]:
    """Campi da sistemare: regole di common/contratti/proposte.py più l'esistenza dell'accordo quadro
    e del tipo di contratto."""
    errori = P.controlla(_dati(p), CATEGORIE_CONTRATTO, await _tipo_sigla(p))
    s = _nb()
    if p.tipo_contratto_id and await scrittura.leggi(s, TipoContratto, p.tipo_contratto_id) is None:
        errori["tipo_contratto_id"] = "Tipo di contratto inesistente"
    if p.padre_id:
        padre = await scrittura.leggi(s, Contratto, p.padre_id, anche_chiusi=False)
        if padre is None or not (tipo_da_codice(padre.codice) == "AQ" or await _e_accordo_quadro(padre)):
            errori["padre_id"] = "L'accordo quadro indicato non esiste"
        elif p.categoria and padre.categoria != p.categoria:
            errori["categoria"] = f"Il contratto applicativo ha la categoria del suo accordo quadro ({padre.categoria})"
    return errori


async def _e_accordo_quadro(c: Contratto) -> bool:
    if not c.tipo_contratto_id:
        return False
    t = await scrittura.leggi(_nb(), TipoContratto, c.tipo_contratto_id)
    return t is not None and t.sigla == "AQ"


# i campi che compila il RUP (decisione dell'11/12/2026: niente oggetto esteso né compatto, niente sedi)
_CAMPI = ("categoria", "tipo_contratto_id", "padre_id", "anno", "oggetto_rup", "motivazione", "importo_stimato",
          "importo_opzioni", "procedura", "finanziamento", "finanziamento_dettaglio", "cup", "cui", "ambito",
          "dec_nome", "dec_email", "durata_giorni", "data_avvio_prevista", "operatore_proposto", "note_rup")  # fmt: skip


def _dati(p: PropostaContratto) -> dict[str, Any]:
    return {k: getattr(p, k) for k in _CAMPI}


async def _vista(p: PropostaContratto, *, con_errori: bool = True) -> dict[str, Any]:
    await db().refresh(p)  # dopo un commit (updated_at e i valori del database)
    utenti = await _nomi_utenti({p.rup_utente_id, p.presa_da, p.assegnatario_id})

    def nome(i):
        u = utenti.get(i) if i else None
        return (u.nome_completo or u.username) if u else None

    v: dict[str, Any] = {
        "id": p.id, "stato": p.stato, "rup_utente_id": p.rup_utente_id, "rup_email": p.rup_email,
        "rup_nome": nome(p.rup_utente_id), **{k: getattr(p, k) for k in _CAMPI},
        "importo_stimato": _num(p.importo_stimato), "importo_opzioni": _num(p.importo_opzioni),
        "cup": P.codici_cup(p.cup), "data_avvio_prevista": _iso(p.data_avvio_prevista),
        "oggetto_esteso": p.oggetto_esteso, "oggetto_compatto": p.oggetto_compatto,
        "oggetto_confermato_il": _iso(p.oggetto_confermato_il), "oggetto_confermato": p.oggetto_confermato_il is not None,
        "categoria_nome": CATEGORIE_CONTRATTO.get(p.categoria or ""),
        "procedura_nome": P.PROCEDURE.get(p.procedura or ""), "finanziamento_nome": P.FINANZIAMENTI.get(p.finanziamento or ""),
        "motivo_respinta": p.motivo_respinta,
        "inviata_il": _iso(p.inviata_il), "presa_da": p.presa_da, "presa_da_nome": nome(p.presa_da),
        "presa_il": _iso(p.presa_il), "assegnatario_id": p.assegnatario_id, "assegnatario_nome": nome(p.assegnatario_id),
        "contratto_id": p.contratto_id, "contratto_codice": None, "creata_il": _iso(p.creata_il),
        "cartella": p.cartella, "documenti": p.documenti or [],
        # nella presa in carico l'oggetto esteso parte dall'oggetto del RUP; il compatto si genera dall'esteso
        "oggetto_esteso_proposto": p.oggetto_esteso or p.oggetto_rup,
        "oggetto_compatto_proposto": P.proponi_oggetto_compatto(p.oggetto_esteso or p.oggetto_rup),
        "modificabile": _mia(p) and p.stato in MODIFICABILI_DAL_RUP,
        "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
    }  # fmt: skip
    if p.contratto_id:
        c = await scrittura.leggi(_nb(), Contratto, p.contratto_id)
        v["contratto_codice"] = c.codice if c else None
    if con_errori:
        v["errori"] = await _errori(p) if p.stato in (BOZZA, RESPINTA, INVIATA, PRESA_IN_CARICO) else {}
    return v


# --- e-mail --------------------------------------------------------------------------------------


async def _avvisa(destinatari: list[str | None], oggetto: str, testo: str, origine: str) -> str | None:
    """Mette le e-mail in coda (nella transazione della richiesta); un avviso se la posta non c'è."""
    e = ente()
    if posta.config_ente(e.smtp_json) is None:
        return "Posta in uscita non configurata: nessuna e-mail inviata (Amministrazione → Posta in uscita)"
    link = await posta.indirizzo_app(db(), e)
    piede = (f"\nApri AURA, Contratti:\n{link}/#/contratti\n" if link else "\nApri AURA, voce Contratti.\n") + \
        f"--\nE-mail inviata automaticamente da AURA per {e.nome}.\n"
    if not posta.accoda(db(), e, destinatari, oggetto, testo + piede, origine=origine):
        return "Nessun destinatario con un indirizzo e-mail valido: nessuna e-mail inviata"
    return None


async def _amministrativi() -> list[User]:
    g = await db().scalar(select(Gruppo).where(Gruppo.ente_id == ente_id(), Gruppo.codice == GRUPPO_AMMINISTRATIVI))
    if g is None:
        return []
    q = select(User).where(User.ente_id == ente_id(), User.gruppo_id == g.id, User.attivo.is_(True))
    return list(await db().scalars(q.order_by(User.nome_completo, User.username)))


def _riassunto(p: PropostaContratto) -> str:
    righe = [f"Oggetto: {p.oggetto_esteso or p.oggetto_rup or '—'}",
             f"Categoria: {p.categoria or '—'} {CATEGORIE_CONTRATTO.get(p.categoria or '', '')}".rstrip(),
             f"Importo stimato: {_euro(p.importo_stimato)}",
             f"Procedura: {P.PROCEDURE.get(p.procedura or '', '—')}"]  # fmt: skip
    return "\n".join(righe)


def _euro(v) -> str:
    if v is None:
        return "—"
    return f"{float(v):,.2f}".replace(",", "§").replace(".", ",").replace("§", ".") + " €"


# --- modulo del RUP ------------------------------------------------------------------------------


class PropostaIn(BaseModel):
    """«Salva»: qualsiasi contenuto parziale; si controllano solo i tipi e le lunghezze delle colonne.
    I campi in più (id, stato, errori…) si ignorano."""

    model_config = ConfigDict(extra="ignore")
    categoria: str | None = Field(None, max_length=1)
    tipo_contratto_id: int | None = None
    padre_id: int | None = None
    anno: int | None = Field(None, ge=2000, le=2099)
    oggetto_rup: str | None = None
    motivazione: str | None = None
    importo_stimato: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    importo_opzioni: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    procedura: str | None = Field(None, max_length=40)
    finanziamento: str | None = Field(None, max_length=40)
    finanziamento_dettaglio: str | None = Field(None, max_length=255)
    cup: list[str] | str | None = None  # elenco dei codici CUP (il primo è il principale)
    cui: str | None = Field(None, max_length=21)
    ambito: str | None = Field(None, max_length=20)
    dec_nome: str | None = Field(None, max_length=150)
    dec_email: str | None = Field(None, max_length=255)
    durata_giorni: int | None = None
    data_avvio_prevista: date | None = None
    operatore_proposto: str | None = Field(None, max_length=255)
    note_rup: str | None = None


async def _applica(p: PropostaContratto, dati: dict[str, Any]) -> None:
    if "cup" in dati:
        dati["cup"] = [x[:15] for x in P.codici_cup(dati["cup"])] or None
    if dati.get("categoria"):
        dati["categoria"] = dati["categoria"].upper()
    for k in ("dec_email", "ambito", "procedura", "finanziamento", "cui"):
        if isinstance(dati.get(k), str):
            dati[k] = dati[k].strip() or None
    for k, v in dati.items():
        setattr(p, k, v)
    if p.padre_id:  # l'applicativo eredita la categoria del suo accordo quadro
        padre = await scrittura.leggi(_nb(), Contratto, p.padre_id)
        if padre is not None:
            p.categoria = padre.categoria


@bp.get("/proposte")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def elenco_proposte():
    """I moduli del RUP (`stato` per filtrare, anche più d'uno con «,»); `tutte=1` i moduli non in bozza
    di tutti (solo con la presa in carico o ADMIN)."""
    q = select(PropostaContratto).where(PropostaContratto.ente_id == ente_id())
    if request.args.get("tutte") in ("1", "true", "si"):
        if not (utente().ha_ruolo(Ruolo.ADMIN) or await _puo(V_PRESA, G.MOSTRA)):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo gli amministrativi vedono le proposte di tutti")
        q = q.where((PropostaContratto.stato != BOZZA) | (PropostaContratto.rup_utente_id == utente().id))
    else:
        q = q.where(PropostaContratto.rup_utente_id == utente().id)
    stati = [x for x in (request.args.get("stato") or "").split(",") if x.strip()]
    if stati:
        if any(x not in STATI_PROPOSTA for x in stati):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Stato non valido: {', '.join(STATI_PROPOSTA)}")
        q = q.where(PropostaContratto.stato.in_(stati))
    righe = list(await db().scalars(q.order_by(PropostaContratto.updated_at.desc(), PropostaContratto.created_at.desc())))
    sono_rup = await _rup_attivo(utente().email) is not None
    return {"proposte": [await _vista(p, con_errori=False) for p in righe], "stati": list(STATI_PROPOSTA),
            "sono_rup": sono_rup, "messaggio": None if sono_rup else P.NON_RUP}  # fmt: skip


@bp.post("/proposte")
@richiede_voce(V_PROPOSTE, G.USA)
async def nuova_proposta():
    """Nuovo modulo in bozza (anno corrente), anche con alcuni campi già compilati. Solo per chi è già
    RUP (tabella `rup`): il RUP della proposta è l'utente collegato, con la sua e-mail (non modificabile)."""
    await _richiede_rup()
    dati = corpo(PropostaIn).model_dump(exclude_unset=True) if request.get_data() else {}
    u = utente()
    p = PropostaContratto(ente_id=ente_id(), rup_utente_id=u.id, rup_email=u.email, stato=BOZZA, anno=date.today().year)
    await _applica(p, dati)
    db().add(p)
    await db().flush()
    audit(db(), u, "contratti.proposte", p.id, "CREA")
    await db().commit()
    return await _vista(p), HTTPStatus.CREATED


@bp.get("/proposte/<proposta_id>")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def leggi_proposta(proposta_id: str):
    p = await _proposta(proposta_id)
    await _leggibile(p)
    return await _vista(p)


async def _del_rup_modificabile(proposta_id: str) -> PropostaContratto:
    p = await _proposta(proposta_id)
    if not _mia(p):
        await _leggibile(p)  # 404 a chi non la vede
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Il modulo lo modifica solo il RUP che l'ha scritto")
    if p.stato not in MODIFICABILI_DAL_RUP:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il modulo è già stato inviato agli amministrativi: è in sola lettura")
    return p


@bp.put("/proposte/<proposta_id>")
@richiede_voce(V_PROPOSTE, G.USA)
async def salva_proposta(proposta_id: str):
    """«Salva»: sempre possibile in bozza o respinta; risponde con il modulo e gli `errori` (campi da
    sistemare prima di «Crea»)."""
    p = await _del_rup_modificabile(proposta_id)
    dati = corpo(PropostaIn).model_dump(exclude_unset=True)
    await _applica(p, dati)
    audit(db(), utente(), "contratti.proposte", p.id, "MODIFICA", {"campi": sorted(dati)})
    await db().commit()
    return await _vista(p)


@bp.post("/proposte/<proposta_id>/invia")
@richiede_voce(V_PROPOSTE, G.USA)
async def invia_proposta(proposta_id: str):
    """«Crea»: con campi mancanti o errati 422 e `errori`; altrimenti il modulo passa agli
    amministrativi (inviata) e loro ricevono un'e-mail."""
    p = await _del_rup_modificabile(proposta_id)
    await _richiede_rup()
    errori = await _errori(p)
    if errori:
        return _errore_campi("Completa o correggi i campi segnati in rosso", errori)
    reinviata = p.stato == RESPINTA
    p.stato, p.inviata_il = INVIATA, datetime.now().replace(microsecond=0)
    u = utente()
    chi = u.nome_completo or u.username
    avvisi = []
    oggetto = f"AURA – {'proposta di contratto corretta' if reinviata else 'nuova proposta di contratto'} da {chi}"
    testo = (f"{chi} ha {'corretto e reinviato' if reinviata else 'inviato'} una proposta di contratto, da prendere "
             f"in carico (Contratti → Presa in carico):\n\n{_riassunto(p)}\n")  # fmt: skip
    if (a := await _avvisa([x.email for x in await _amministrativi() if x.id != u.id], oggetto, testo,
                           f"proposta_contratto:{p.id}")):  # fmt: skip
        avvisi.append(a)
    audit(db(), u, "contratti.proposte", p.id, "INVIA")
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


@bp.delete("/proposte/<proposta_id>")
@richiede_voce(V_PROPOSTE, G.USA)
async def elimina_proposta(proposta_id: str):
    """Solo le bozze del RUP che le ha scritte."""
    p = await _del_rup_modificabile(proposta_id)
    if p.stato != BOZZA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Si eliminano solo le bozze")
    await db().delete(p)
    audit(db(), utente(), "contratti.proposte", proposta_id, "ELIMINA")
    await db().commit()
    return nessun_contenuto()


# --- presa in carico degli amministrativi ---------------------------------------------------------


@bp.get("/presa-in-carico")
@richiede_voce(V_PRESA, G.MOSTRA)
async def elenco_presa_in_carico():
    """Proposte per gli amministrativi: `stato` (anche più d'uno con «,»); predefinito inviata (le
    proposte da prendere in carico, decisione dell'11/12/2026); anche presa_in_carico, creata e
    respinta (mai le bozze)."""
    stati = [x.strip() for x in (request.args.get("stato") or "").split(",") if x.strip()] or [INVIATA]
    if any(x not in STATI_PROPOSTA or x == BOZZA for x in stati):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Stato non valido: inviata, presa_in_carico, creata, respinta")
    q = select(PropostaContratto).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.stato.in_(stati))
    righe = list(await db().scalars(q.order_by(PropostaContratto.inviata_il.desc(), PropostaContratto.created_at.desc())))
    conteggi = dict((await db().execute(
        select(PropostaContratto.stato, func.count()).where(PropostaContratto.ente_id == ente_id(),
                                                            PropostaContratto.stato != BOZZA)
        .group_by(PropostaContratto.stato))).all())  # fmt: skip
    return {"proposte": [await _vista(p, con_errori=False) for p in righe], "conteggi": conteggi}


async def _da_gestire(proposta_id: str, stati=DA_PRENDERE) -> PropostaContratto:
    p = await _proposta(proposta_id)
    if p.stato == BOZZA:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Proposta non trovata")
    if p.stato not in stati:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La proposta è «{p.stato}»: operazione non possibile")
    return p


async def _assegna(p: PropostaContratto, a: User) -> list[str]:
    """Proposta presa in carico (anche di nuovo: riassegnare si può fino alla creazione) con
    assegnatario [a]; `presa_da` = chi agisce. E-mail all'assegnatario se è un collega."""
    io = utente()
    p.stato, p.presa_da, p.presa_il = PRESA_IN_CARICO, io.id, datetime.now().replace(microsecond=0)
    p.assegnatario_id = a.id
    avvisi: list[str] = []
    if not (await _sigle({a.id})).get(a.id):
        avvisi.append(f"{a.nome_completo or a.username} non ha ancora una sigla per i contratti: la assegna "
                      "l'amministratore, prima di «Crea contratto»")  # fmt: skip
    if a.id != io.id:
        testo = (f"{io.nome_completo or io.username} ti ha assegnato una proposta di contratto (Contratti → Presa "
                 f"in carico):\n\n{_riassunto(p)}\n")  # fmt: skip
        if (x := await _avvisa([a.email], "AURA – ti è stata assegnata una proposta di contratto", testo,
                               f"proposta_contratto:{p.id}")):  # fmt: skip
            avvisi.append(x)
    return avvisi


@bp.post("/proposte/<proposta_id>/prendi")
@richiede_voce(V_PRESA, G.USA)
async def prendi_proposta(proposta_id: str):
    """«Prendi in carico»: l'assegnatario è chi è collegato."""
    p = await _da_gestire(proposta_id)
    avvisi = await _assegna(p, utente())
    audit(db(), utente(), "contratti.proposte", p.id, "PRENDE")
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


class AssegnaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assegnatario_id: str = Field(min_length=1, max_length=36)


@bp.post("/proposte/<proposta_id>/assegna")
@richiede_voce(V_PRESA, G.USA)
async def assegna_proposta(proposta_id: str):
    """«Assegna a collega»: l'assegnatario è un utente attivo del gruppo Amministrativi con la sigla per
    i contratti (422 altrimenti); il collega riceve un'e-mail."""
    p = await _da_gestire(proposta_id)
    a = await _amministrativo(corpo(AssegnaIn).assegnatario_id)
    avvisi = await _assegna(p, a)
    audit(db(), utente(), "contratti.proposte", p.id, "ASSEGNA", {"assegnatario": a.id})
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


class OggettiIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    oggetto_esteso: str | None = None


@bp.put("/proposte/<proposta_id>/oggetti")
@richiede_voce(V_PRESA, G.USA)
async def oggetti_proposta(proposta_id: str):
    """L'amministrativo conferma o corregge l'oggetto esteso (solo quello: il compatto si genera
    dall'esteso). Il primo salvataggio è la conferma richiesta da «Crea contratto»."""
    p = await _da_gestire(proposta_id)
    testo = (corpo(OggettiIn).oggetto_esteso or "").strip()
    errori = P.controlla_oggetto_esteso(testo)
    if errori:
        return _errore_campi(next(iter(errori.values())), errori)
    p.oggetto_esteso, p.oggetto_compatto = testo, P.proponi_oggetto_compatto(testo)
    p.oggetto_confermato_il = datetime.now().replace(microsecond=0)
    audit(db(), utente(), "contratti.proposte", p.id, "OGGETTI", {"oggetto_compatto": p.oggetto_compatto})
    await db().commit()
    return await _vista(p)


class RespingiIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=4000)


@bp.post("/proposte/<proposta_id>/respingi")
@richiede_voce(V_PRESA, G.USA)
async def respingi_proposta(proposta_id: str):
    """Torna al RUP (respinta) con il motivo; il RUP riceve un'e-mail, corregge e preme di nuovo Crea."""
    p = await _da_gestire(proposta_id)
    p.stato, p.motivo_respinta = RESPINTA, corpo(RespingiIn).motivo.strip()
    avvisi = []
    if (a := await _avvisa([p.rup_email], "AURA – proposta di contratto da correggere",
                           f"La tua proposta di contratto è stata respinta da {utente().nome_completo or utente().username}."
                           f"\n\nMotivo:\n{p.motivo_respinta}\n\n{_riassunto(p)}\n\nCorreggila in Contratti → Proposte RUP "
                           "e premi di nuovo «Crea».\n", f"proposta_contratto:{p.id}")):  # fmt: skip
        avvisi.append(a)
    audit(db(), utente(), "contratti.proposte", p.id, "RESPINGE")
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


# --- assegnatari e sigle ---------------------------------------------------------------------------


@bp.get("/contratti/assegnatari")
@richiede_voce(V_PRESA, G.MOSTRA)
async def assegnatari():
    """Gli utenti attivi del gruppo Amministrativi (e chi chiede, se non ne fa parte) con la loro sigla:
    il menu «Assegna a» della presa in carico (predefinito: chi chiede)."""
    elenco = await _amministrativi()
    if all(x.id != utente().id for x in elenco):
        elenco.append(utente())
    sigle = await _sigle({x.id for x in elenco})
    return {"assegnatari": [{"id": x.id, "username": x.username, "nome": x.nome_completo or x.username,
                             "email": x.email, "sigla": sigle.get(x.id), "io": x.id == utente().id} for x in elenco],
            "predefinito": utente().id}  # fmt: skip


class SiglaIn(BaseModel):
    sigla: str | None = Field(None, pattern=r"^[A-Z]{2,4}$")


@bp.put("/sigle/<user_id>")
@richiede_voce(V_PRESA, G.MOSTRA)
async def imposta_sigla(user_id: str):
    """Sigla dell'operatore interno di un utente (2-4 lettere maiuscole, unica): solo l'amministratore."""
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La sigla la assegna l'amministratore")
    u = await db().get(User, user_id)
    if u is None or u.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Utente non trovato")
    sigla = corpo(SiglaIn).sigla
    if sigla:
        altro = await db().scalar(select(User.id).where(User.sigla_contratti == sigla, User.id != user_id))
        if altro is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"La sigla {sigla} è già di un altro utente")
    u.sigla_contratti = sigla
    audit(db(), utente(), "contratti.sigle", user_id, "MODIFICA", {"sigla": sigla})
    try:
        await db().commit()
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, f"La sigla {sigla} è già di un altro utente") from e
    return {"id": user_id, "sigla": sigla}


# --- creazione del contratto -----------------------------------------------------------------------


async def _amministrativo(user_id: str) -> User:
    """Un collega a cui assegnare: utente attivo del gruppo Amministrativi (o chi è collegato) con la
    sigla per i contratti; 422 altrimenti."""
    io = utente()
    a = io if user_id == io.id else next((x for x in await _amministrativi() if x.id == user_id), None)
    if a is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'assegnatario è un utente attivo del gruppo Amministrativi")
    await _sigla(a)
    return a


async def _sigla(a: User) -> str:
    """La sigla per i contratti dell'assegnatario (422 se manca)."""
    sigla = (await _sigle({a.id})).get(a.id)
    if not sigla or not P.SIGLA_OPERATORE.match(sigla):
        nome = a.nome_completo or a.username
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"{nome} non ha una sigla per i contratti: chiedi all'amministratore di assegnarla "
                        "(2-4 lettere maiuscole)")  # fmt: skip
    return sigla


async def _codice_di_riserva(c: Contratto, tipo: str | None, padre: Contratto | None) -> None:
    """Se il database non ha assegnato il codice (nessun trigger), lo assegna AURA con lo stesso schema."""
    s = _nb()
    if c.codice:
        return
    prog = list(await s.scalars(select(Contratto.progressivo).where(
        Contratto.anno == c.anno, Contratto.categoria == c.categoria, Contratto.progressivo.is_not(None))))
    codici_aq = list(await s.scalars(select(Contratto.codice).where(Contratto.codice.like("AQ__"))))
    figli = list(await s.scalars(select(Contratto.codice).where(Contratto.padre_id == padre.id))) if padre else []
    codice, progressivo = P.codice_di_riserva(c.anno, c.categoria, progressivi=prog, tipo=tipo, codici_aq=codici_aq,
                                              codice_padre=padre.codice if padre else None, codici_figli=figli)  # fmt: skip
    await scrittura.aggiorna_campi(s, Contratto, c.id, _chi(), {"codice": codice, "progressivo": progressivo})
    await scrittura.ricarica(s, c)


async def _cartella_relativa(c: Contratto, padre: Contratto | None) -> str | None:
    from common.atti_aura import relativa_contratti

    cartella_padre = None
    if padre is not None:
        cartella_padre = relativa_contratti(padre.percorso_cartella) or P.cartella_relativa(
            padre.codice, padre.sigla_operatore, padre.oggetto_breve)
    return P.cartella_relativa(c.codice, c.sigla_operatore, c.oggetto_breve, cartella_padre)


async def _cartella_e_moduli(p: PropostaContratto, c: Contratto) -> tuple[str | None, list[str], list[str]]:
    """Crea (o riusa) la cartella del contratto e scrive in 01_Istruttoria le dichiarazioni di assenza
    di conflitto di interessi del RUP e del DEC o DL (solo il nome del dichiarante: niente codice
    fiscale né data di nascita). Restituisce (cartella relativa, documenti, avvisi)."""
    from common.atti_aura import relativa_contratti

    relativa = relativa_contratti(c.percorso_cartella)
    if not relativa:
        return None, [], ["Cartella non creata: il contratto non ha un percorso"]
    radice = await percorsi.percorso_ente(db(), ente_id(), "contratti")
    cartella, avvisi = P.crea_cartella(radice, relativa)
    if cartella is None:
        return relativa, [], avvisi
    rup = await db().get(User, p.rup_utente_id) if p.rup_utente_id else None
    riga_rup = await _rup_attivo(p.rup_email)
    nome_rup = (riga_rup.nome_firma or riga_rup.nome) if riga_rup else None
    dati = {
        "codice": c.codice, "oggetto_esteso": p.oggetto_esteso, "cig": c.cig, "cup": ", ".join(P.codici_cup(p.cup)),
        "rup_nome": nome_rup or (rup.nome_completo if rup else None) or p.rup_email,
        "dec_nome": p.dec_nome, "dec_ruolo": M.ruolo_dec(c.categoria), "data": date.today(),
    }  # fmt: skip
    file, altri = M.scrivi_dichiarazioni(cartella / P.SOTTOCARTELLE_INIZIALI[0], dati)
    documenti = [f"{relativa}/{P.SOTTOCARTELLE_INIZIALI[0]}/{f.name}" for f in file]
    return relativa, documenti, avvisi + altri


@bp.post("/proposte/<proposta_id>/crea-contratto")
@richiede_voce(V_PRESA, G.USA)
async def crea_contratto(proposta_id: str):
    """Crea il contratto dalla proposta, senza corpo: l'assegnatario è quello registrato nella proposta
    (presa in carico o assegnata a un collega; 422 «Prima prendi in carico…» altrimenti). Servono anche
    l'oggetto esteso confermato (422 «Conferma o scrivi l'oggetto esteso») e il RUP ancora nella tabella
    `rup` (422). Riga in `contratti` (stato istruttoria, origine aura; il codice lo assegna il trigger),
    CUP collegati, cartella e dichiarazioni di conflitto di interessi; proposta «creata»; e-mail al RUP e
    all'assegnatario. Risposta: contratto, cartella, documenti, avvisi."""
    from routers import contratti as RC

    p = await _da_gestire(proposta_id)
    a = await db().get(User, p.assegnatario_id) if p.assegnatario_id else None
    if p.stato != PRESA_IN_CARICO or a is None:
        return _errore_campi(P.PRIMA_PRENDI, {})
    if p.oggetto_confermato_il is None or not (p.oggetto_esteso or "").strip():
        return _errore_campi(P.CONFERMA_OGGETTO, {"oggetto_esteso": P.CONFERMA_OGGETTO})
    errori = await _errori(p)
    if errori:
        return _errore_campi("La proposta ha campi da sistemare", errori)
    riga_rup = await _rup_attivo(p.rup_email)
    if riga_rup is None:
        return _errore_campi(P.RUP_NON_PIU.format(email=p.rup_email or "Il RUP della proposta"), {})
    sigla = await _sigla(a)
    s = _nb()
    avvisi: list[str] = []
    colonne = set(await colonne_presenti(s, Contratto))
    if "oggetto_esteso" not in colonne:
        raise ErroreApi(HTTPStatus.CONFLICT, "Campi nuovi del contratto non ancora nel database: eseguire la migrazione 0098")
    compatto = P.proponi_oggetto_compatto(p.oggetto_esteso)
    padre = await scrittura.leggi(s, Contratto, p.padre_id) if p.padre_id else None
    tipo_sigla = await _tipo_sigla(p)
    rup_email = riga_rup.email
    cup = P.codici_cup(p.cup)
    dati = {
        "anno": p.anno or date.today().year, "categoria": p.categoria, "sigla_operatore": sigla,
        "oggetto_breve": compatto, "titolo": (p.oggetto_esteso or "").strip()[:255],
        "oggetto_rup": p.oggetto_rup, "oggetto_esteso": p.oggetto_esteso, "tipo_contratto_id": p.tipo_contratto_id,
        "padre_id": p.padre_id, "stato": "istruttoria", "importo_base": p.importo_stimato,
        "importo_opzioni": p.importo_opzioni, "procedura": p.procedura, "finanziamento": p.finanziamento,
        "finanziamento_dettaglio": p.finanziamento_dettaglio, "ambito": p.ambito, "dec_nome": p.dec_nome,
        "dec_email": p.dec_email, "cui": p.cui, "durata_giorni": p.durata_giorni, "rup_email": rup_email,
        "referente_amministrativo": a.email or a.username, "proposta_id": p.id,
        "data_avvio_procedura": (p.inviata_il or datetime.now()).date(), "cup": cup[0] if cup else None,
    }  # fmt: skip
    if "codice_appalti_id" in colonne:
        vigente = await imp.codice_alla_nascita(s, dati["data_avvio_procedura"])
        if vigente is not None:
            dati["codice_appalti_id"] = vigente.id
    try:
        nuovo = await scrittura.inserisci(s, Contratto, _chi(), dati)
        c = await scrittura.leggi(s, Contratto, nuovo)
        await scrittura.ricarica(s, c)
        await _codice_di_riserva(c, tipo_sigla, padre)
        relativa = await _cartella_relativa(c, padre)
        if relativa:
            c.percorso_cartella = P.percorso_cartella_db(relativa)
            scrittura.segna_modifica(c, _chi())
        if cup and await RC._tabelle_cup():
            for i, codice in enumerate(cup):
                await RC.collega_cup(c, codice, principale=i == 0, finanziamento=p.finanziamento)
        await s.flush()
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato il contratto: {messaggio_errore(e)}") from e
    p.stato, p.contratto_id, p.creata_il = CREATA, c.id, datetime.now().replace(microsecond=0)
    p.oggetto_compatto = compatto
    audit(db(), utente(), "contratti.contratti", str(c.id), "CREA", {"codice": c.codice, "proposta": p.id})
    await RC._salva(s, db())
    # cartella e dichiarazioni dopo il salvataggio: un problema sul disco non toglie il contratto
    p.cartella, p.documenti, altri = await _cartella_e_moduli(p, c)
    avvisi += altri
    testo = (f"Dalla proposta è nato il contratto {c.codice}.\n\n{_riassunto(p)}\nCartella: "
             f"{c.percorso_cartella or '—'}\nAssegnato a: {a.nome_completo or a.username}\n")  # fmt: skip
    if (x := await _avvisa([p.rup_email], f"AURA – contratto {c.codice} creato dalla tua proposta", testo,
                           f"proposta_contratto:{p.id}")):  # fmt: skip
        avvisi.append(x)
    if a.id != utente().id:
        await _avvisa([a.email], f"AURA – ti è stato assegnato il contratto {c.codice}", testo, f"proposta_contratto:{p.id}")
    await db().commit()
    vista = RC._vista_contratto(c, await RC._Nomi.carica([c]))
    return {"contratto": vista, "cartella": c.percorso_cartella, "documenti": p.documenti or [], "avvisi": avvisi,
            "proposta": await _vista(p, con_errori=False)}, HTTPStatus.CREATED


@bp.post("/proposte/<proposta_id>/cartella")
@richiede_voce(V_PRESA, G.USA)
async def riprova_cartella(proposta_id: str):
    """Riprova cartella e dichiarazioni (se la prima volta l'archivio non era montato): non sovrascrive nulla."""
    p = await _da_gestire(proposta_id, stati=(CREATA,))
    c = await scrittura.leggi(_nb(), Contratto, p.contratto_id) if p.contratto_id else None
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto della proposta non trovato")
    p.cartella, p.documenti, avvisi = await _cartella_e_moduli(p, c)
    audit(db(), utente(), "contratti.proposte", p.id, "CARTELLA")
    await db().commit()
    return {"cartella": c.percorso_cartella, "documenti": p.documenti or [], "avvisi": avvisi}

