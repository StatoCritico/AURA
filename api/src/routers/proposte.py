"""Contratti → Nuovi affidamenti: modulo RUP e attivazione da parte degli amministrativi (AURA, 20/12/2026;
prima versione del 10-11/12, progettazione/aura_contratti.md). Regole in common/contratti/proposte.py.

Una sola pagina per due ruoli:

Percorsi sotto `/api/v1/contratti` (`/api/v1/proposte` è già delle proposte degli atti, routers/editor.py).

- il **RUP** (solo chi è nella tabella `rup`, attivo, per sé stesso: 403 altrimenti) prepara gli
  affidamenti diretti: ne tiene più d'uno in bozza (`POST /proposte`, `PUT /proposte/<id>` con un
  contenuto anche parziale: «Salva» funziona sempre), allega il preventivo e gli altri file
  (`POST /proposte/<id>/allegati`, PDF o immagini, anche più d'uno) e preme **Invia**
  (`POST /proposte/<id>/invia`): se il modulo non è completo per la sua natura la risposta è 422 con
  `errori` (campo → messaggio: l'app li segna in rosso e apre la schermata con l'elenco), altrimenti
  passa agli amministrativi (inviata), avvisati per e-mail: gli **Attivatori** scelti in Amministrazione →
  Organizzazione →
  Destinatari delle e-mail (common/destinatari_email.py; nessuno scelto = gruppo Amministrativi);
- gli **amministrativi** (permesso «Usa» sulla voce `contratti.presa_in_carico`) vedono nella stessa
  pagina gli affidamenti inviati (`GET /proposte?vista=amministrativi`), li **prendono in carico** o li
  **assegnano a un collega**, **confermano il titolo** (oggetto esteso, con l'avviso dei titoli simili
  `GET /proposte/<id>/titoli-simili`), scelgono **CPV** (quello proposto dal RUP o un altro) e **CCNL** con le proposte di AURA
  (`POST /proposte/<id>/cpv/suggerisci`, `.../ccnl/suggerisci`, pacchetti common.cpv e common.ccnl, e
  `PUT /proposte/<id>/amministrativo`), li **respingono** al RUP con il motivo o
  **creano il contratto**: riga in `contratti` (il codice lo assegna il trigger), CUP collegati, cartella
  con la fase 01_Istruttoria, riepilogo del modulo, dichiarazioni di conflitto di interessi del RUP e del
  DEC o DL e preventivi spostati lì dall'archivio.

`GET /proposte/persone?ruolo=dl|cse&q=`: autocompletamento dei campi DL e CSE del modulo (la casella resta
testo libero): gli affidatari di incarichi professionali (contratti I/E o operatori «professionista») con
un ruolo di direttore dei lavori o di coordinatore per la sicurezza in esecuzione ancora in corso (ruolo
non chiuso, contratto dell'incarico non in chiusura né revocato).

`POST /proposte/<id>/compila-importi`: dopo il caricamento AURA legge il preventivo e compila gli importi ancora
vuoti (con `sostituisci` anche gli altri); il RUP li controlla.

`POST /proposte/<id>/controllo-importi`: controllo assistito della coerenza fra gli importi del modulo e
il preventivo (testo del PDF; con il modello linguistico, se c'è, anche la lettura degli importi): solo
avvisi, mai un blocco.

Permessi (matrice dei Gruppi): `contratti.proposte` («Nuovi affidamenti», la scheda) e
`contratti.presa_in_carico` («Presa in carico», solo permesso: la sezione degli amministrativi). Il ruolo
ADMIN vede tutto.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import logging
import re
import uuid
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError

from auth.gruppi import richiede_voce, verifica_voce
from common import collegamenti
from common import archivio, odt, percorsi, posta
from common import destinatari_email as DE
from common import gruppi as G
from common.contratti import importazione as imp
from common.contratti import dichiarazioni as D
from common.contratti import unita as UO
from common.contratti import motivazione as MOT
from common.contratti import sigle as SIG
from common.contratti import moduli_avvio as M
from common.contratti import proposte as P
from common.contratti import rup_anagrafica as RA
from common.contratti.modelli import (
    BOZZA,
    CREATA,
    INVIATA,
    PRESA_IN_CARICO,
    RESPINTA,
    STATI_PROPOSTA,
    AllegatoProposta,
    PropostaContratto,
)
from common.documenti import DocumentiError
from common.models import Gruppo, ModelloAtto, Ruolo, Struttura, User
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti, messaggio_errore
from common.contratti import tipi_ruolo as TR
from common.dati_ente.modelli import (
    CATEGORIE_CONTRATTO,
    CATEGORIE_SERVIZI_PROFESSIONALI,
    Contratto,
    Operatore,
    Rup,
    TipoContratto,
)
from common.dati_ente.modelli import Ruolo as RuoloContratto
from deps import audit, db, db_dati, ente, ente_id, impostazioni, richiede_ente_dati, risorse, utente
from web import ErroreApi, allegato, corpo, nessun_contenuto

log = logging.getLogger("atti_api.proposte")

bp = Blueprint("contratti_proposte", __name__, url_prefix="/api/v1/contratti")

V_PROPOSTE = "contratti.proposte"
V_PRESA = "contratti.presa_in_carico"
GRUPPO_AMMINISTRATIVI = "AMMINISTRATIVI"
MODIFICABILI_DAL_RUP = (BOZZA, RESPINTA)
DA_PRENDERE = (INVIATA, PRESA_IN_CARICO)
CARTELLA_ARCHIVIO = "proposte"  # sottocartella dell'archivio dell'app per gli allegati
TEMPO_MODELLO = 90  # secondi per la lettura degli importi con il modello linguistico


# --- aiuti ---------------------------------------------------------------------------------------


def _nb():
    richiede_ente_dati()
    return db_dati()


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


def _json(v: Any) -> Any:
    """Decimal e date di un dizionario o di un elenco in numeri e testo (colonne JSON e risposte)."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return _iso(v)
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    return v


async def _proposta(proposta_id: str) -> PropostaContratto:
    p = await db().get(PropostaContratto, proposta_id)
    if p is None or p.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Affidamento non trovato")
    return p


def _errore_campi(messaggio: str, errori: dict[str, str]):
    """Risposta 422 con il dizionario campo → messaggio (l'app segna i campi in rosso e apre l'elenco)."""
    return {"errore": messaggio, "detail": messaggio, "errori": errori}, HTTPStatus.UNPROCESSABLE_ENTITY


def _mia(p: PropostaContratto) -> bool:
    return p.rup_utente_id == utente().id


async def _amministro() -> bool:
    return utente().ha_ruolo(Ruolo.ADMIN) or await _puo(V_PRESA, G.USA)


async def _leggibile(p: PropostaContratto) -> None:
    """Il RUP vede i suoi moduli; chi ha la presa in carico (anche solo «Mostra») vede quelli non in
    bozza di tutti; ADMIN tutto. Agli altri il modulo «non c'è» (404)."""
    if _mia(p) or utente().ha_ruolo(Ruolo.ADMIN):
        return
    if p.stato != BOZZA and await _puo(V_PRESA, G.MOSTRA):
        return
    raise ErroreApi(HTTPStatus.NOT_FOUND, "Affidamento non trovato")


async def _nomi_utenti(ids: set[str | None]) -> dict[str, User]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in await db().scalars(select(User).where(User.id.in_(ids)))}


async def _sigle(ids: set[str]) -> dict[str, str | None]:
    """users.sigla_contratti (colonna della migrazione 0121, caricata solo qui)."""
    if not ids:
        return {}
    try:
        righe = await db().execute(select(User.id, User.sigla_contratti).where(User.id.in_(ids)))
    except DBAPIError:  # migrazione 0121 non eseguita
        await db().rollback()
        return {}
    return {i: s for i, s in righe.all()}


async def _compila_sigle(utenti: list[User]) -> None:
    """Le iniziali a chi non ha la sigla per i contratti, se sono libere (common/contratti/sigle.py)."""
    if nuove := await SIG.compila(db(), utenti):
        audit(db(), utente(), "contratti.sigle", ente_id(), "COMPILA", {"sigle": nuove})
        await db().commit()


async def _rup_attivo(email: str | None) -> Rup | None:
    """La riga della tabella `rup` con questa e-mail (senza badare a maiuscole), se il RUP è attivo
    (`attivo` vuoto vale come attivo)."""
    if not email or not email.strip():
        return None
    s = _nb()
    # solo le colonne che la tabella vera ha: quelle facoltative (createdAt o created_at…) dipendono dall'installazione
    q = (await scrittura.seleziona(s, Rup)).where(func.lower(Rup.email) == email.strip().lower())
    for r in (await s.scalars(q)).all():
        if r.attivo is not False:
            return r
    return None


async def _richiede_rup() -> Rup:
    """Le proposte le scrive solo un utente che è già RUP (tabella `rup`), per sé stesso: 403 altrimenti."""
    r = await _rup_attivo(utente().email)
    if r is None:
        raise ErroreApi(HTTPStatus.FORBIDDEN, P.NON_RUP)
    return r


def _dati(p: PropostaContratto) -> dict[str, Any]:
    return {k: getattr(p, k) for k in (*P.CAMPI_RUP, *P.CAMPI_AMMINISTRATIVO)}


async def _strutture() -> list[Struttura]:
    return list(await db().scalars(select(Struttura).where(Struttura.ente_id == ente_id()).order_by(Struttura.ordine)))


async def _unita_rup(email: str | None) -> list[dict[str, Any]]:
    """Le unità operative del RUP (prima la principale, poi quelle ad interim)."""
    trovate = await RA.schede(db(), _nb(), ente_id(), email=email) if email else []
    return UO.unita(trovate[0].dati(None, riservati=False), await _strutture()) if trovate else []


async def _da_censire(p: PropostaContratto) -> dict[str, Any] | None:
    """L'operatore scritto a mano che non è nell'anagrafica: l'app chiede se aprire Contratti → Operatori."""
    if not p.operatore_nome or (await _operatore(p))[0] is not None:
        return None
    return {"proposta_id": p.id, "denominazione": p.operatore_nome, "partita_iva": (p.operatore_piva or "").removeprefix("IT") or None,
            "codice_fiscale": p.operatore_cf,
            "tipo": "professionista" if p.categoria in CATEGORIE_SERVIZI_PROFESSIONALI else "impresa"}  # fmt: skip


async def _allegati(p: PropostaContratto) -> list[AllegatoProposta]:
    q = select(AllegatoProposta).where(AllegatoProposta.proposta_id == p.id)
    return list(await db().scalars(q.order_by(AllegatoProposta.created_at, AllegatoProposta.nome_file)))


def _vista_allegato(a: AllegatoProposta) -> dict[str, Any]:
    return {"id": a.id, "tipo": a.tipo, "tipo_nome": P.TIPI_ALLEGATO.get(a.tipo, a.tipo), "nome_file": a.nome_file,
            "mime": a.mime, "dimensione": a.dimensione, "testo_estratto": bool((a.testo or "").strip()),
            "spostato_in": a.spostato_in, "created_at": _iso(a.created_at)}  # fmt: skip


async def _errori(p: PropostaContratto, allegati: list[AllegatoProposta] | None = None) -> dict[str, str]:
    if allegati is None:
        allegati = await _allegati(p)
    return P.controlla(_dati(p), allegati=len(allegati), categorie=CATEGORIE_CONTRATTO)


async def _vista(p: PropostaContratto, *, completa: bool = True) -> dict[str, Any]:
    await db().refresh(p)  # dopo un commit (updated_at e i valori del database)
    utenti = await _nomi_utenti({p.rup_utente_id, p.presa_da, p.assegnatario_id})

    def nome(i):
        u = utenti.get(i) if i else None
        return (u.nome_completo or u.username) if u else None

    dati = _dati(p)
    v: dict[str, Any] = {
        "id": p.id, "stato": p.stato, "rup_utente_id": p.rup_utente_id, "rup_email": p.rup_email,
        "rup_nome": nome(p.rup_utente_id), "struttura_id": p.struttura_id,
        "struttura_nome": s.descrizione if p.struttura_id and (s := await db().get(Struttura, p.struttura_id)) else None,
        "procedura": p.procedura, "anno": p.anno,
        **_json(dati), "cup": P.codici_cup(p.cup), "finanziamento": (P.finanziamenti(p.finanziamento) or [None])[0],
        "soa_categorie": P.categorie_soa(p.soa_categorie),
        "valore_complessivo": _num(p.valore_complessivo), "importo_contrattuale": _num(p.importo_contrattuale),
        "oggetto_compatto": p.oggetto_compatto,
        "oggetto_confermato_il": _iso(p.oggetto_confermato_il), "oggetto_confermato": p.oggetto_confermato_il is not None,
        "categoria_nome": CATEGORIE_CONTRATTO.get(p.categoria or ""), "natura_nome": P.NATURE.get(p.natura or ""),
        "motivo_respinta": p.motivo_respinta,
        "inviata_il": _iso(p.inviata_il), "presa_da": p.presa_da, "presa_da_nome": nome(p.presa_da),
        "presa_il": _iso(p.presa_il), "assegnatario_id": p.assegnatario_id, "assegnatario_nome": nome(p.assegnatario_id),
        "contratto_id": p.contratto_id, "contratto_codice": None, "creata_il": _iso(p.creata_il),
        "cartella": p.cartella, "documenti": p.documenti or [],
        # il titolo parte dall'oggetto del RUP; il compatto si genera dal titolo
        "oggetto_esteso_proposto": p.oggetto_esteso or p.oggetto_rup,
        "oggetto_compatto_proposto": P.proponi_oggetto_compatto(p.oggetto_esteso or p.oggetto_rup),
        "iva_percentuale": _num(p.iva_percentuale if p.iva_percentuale is not None else Decimal(P.IVA_PREDEFINITA)),
        "modificabile": _mia(p) and p.stato in MODIFICABILI_DAL_RUP,
        "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
    }  # fmt: skip
    if p.contratto_id:
        c = await scrittura.leggi(_nb(), Contratto, p.contratto_id)
        v["contratto_codice"] = c.codice if c else None
    if completa:
        allegati = await _allegati(p)
        v["allegati"] = [_vista_allegato(a) for a in allegati]
        v["errori"] = await _errori(p, allegati) if p.stato != CREATA else {}
        v["avvisi"] = P.avvisi_modulo(dati)
        v["calcolati"] = _json(P.calcola(dati))
        v["dichiarazioni"] = P.dichiarazioni(dati)
        v["campi"] = P.campi_visibili(p.natura)
        v["controllo_importi"] = p.controllo_importi
    return v


def _titolo_breve(p: PropostaContratto, massimo: int = 80) -> str:
    testo = " ".join((p.oggetto_esteso or p.oggetto_rup or "senza oggetto").split())
    return testo if len(testo) <= massimo else testo[: massimo - 1].rstrip() + "…"


def _riassunto(p: PropostaContratto) -> str:
    righe = [f"Oggetto: {p.oggetto_esteso or p.oggetto_rup or '—'}",
             f"Categoria: {p.categoria or '—'} {CATEGORIE_CONTRATTO.get(p.categoria or '', '')}".rstrip(),
             f"Natura: {P.NATURE.get(p.natura or '', '—')}",
             f"Operatore economico: {p.operatore_nome or '—'}",
             f"Importo contrattuale: {P.euro(p.importo_contrattuale)}"]  # fmt: skip
    return "\n".join(righe)


# --- e-mail --------------------------------------------------------------------------------------


async def _avvisa(destinatari: list[str | None], oggetto: str, testo: str, origine: str) -> str | None:
    """Mette le e-mail in coda (nella transazione della richiesta); un avviso se la posta non c'è."""
    e = ente()
    if posta.config_ente(e.smtp_json) is None:
        return "Posta in uscita non configurata: nessuna e-mail inviata (Amministrazione → Configurazione → Posta in uscita)"
    link = await posta.indirizzo_app(db(), e)
    piede = (f"\nApri AURA, Contratti → Nuovi affidamenti:\n{collegamenti.pagina(link, 'contratti', 'Nuovi affidamenti')}\n" if link
             else "\nApri AURA, Contratti → Nuovi affidamenti.\n") + f"--\nE-mail inviata automaticamente da AURA per {e.nome}.\n"  # fmt: skip
    if not posta.accoda(db(), e, destinatari, oggetto, testo + piede, origine=origine):
        return "Nessun destinatario con un indirizzo e-mail valido: nessuna e-mail inviata"
    return None


async def _amministrativi() -> list[User]:
    """I colleghi a cui assegnare: gli Attivatori e gli utenti attivi del gruppo Amministrativi."""
    elenco = {u.id: u for u in await DE.destinatari(db(), ente_id(), DE.ATTIVATORI)}
    g = await db().scalar(select(Gruppo).where(Gruppo.ente_id == ente_id(), Gruppo.codice == GRUPPO_AMMINISTRATIVI))
    if g is not None:
        q = select(User).where(User.ente_id == ente_id(), User.gruppo_id == g.id, User.attivo.is_(True))
        for u in await db().scalars(q):
            elenco.setdefault(u.id, u)
    return sorted(elenco.values(), key=lambda u: ((u.nome_completo or "").lower(), u.username))


# --- riferimenti -----------------------------------------------------------------------------------


def _pacchetto(nome: str):
    """common.cpv o common.ccnl, se installati (lavori paralleli: senza, l'assistenza non c'è)."""
    try:
        modulo = __import__(f"common.{nome}", fromlist=["suggerisci"])
    except ImportError:
        return None
    return modulo if hasattr(modulo, "suggerisci") else None


CPV_NON_AMMESSO = "Il codice è un raggruppamento o non esiste: scegli un codice più preciso"


def _cpv_ammesso(cpv: str) -> bool:
    """La stessa regola per il RUP (invio) e per chi attiva il contratto; senza il vocabolario dei CPV non si controlla."""
    modulo = _pacchetto("cpv")
    return modulo is None or not hasattr(modulo, "proponibile") or bool(modulo.proponibile(cpv))


@bp.get("/proposte/riferimenti")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def riferimenti_proposte():
    """Le regole del modulo (categorie con le nature, campi per natura, sicurezza, categorie OG/OS,
    tipi d'intervento, finanziamenti, soglia), chi è l'utente (RUP? amministrativo?) e se le assistenze
    CPV e CCNL sono installate."""
    sono_rup = await _rup_attivo(utente().email) is not None
    return {**P.regole_modulo(), "sono_rup": sono_rup, "messaggio": None if sono_rup else P.NON_RUP,
            "amministrativo": await _amministro(), "cpv_disponibile": _pacchetto("cpv") is not None,
            "unita_operative": await _unita_rup(utente().email) if sono_rup else [],
            "ccnl_disponibile": _pacchetto("ccnl") is not None, "stati": list(STATI_PROPOSTA)}  # fmt: skip


def _solo_codice(v: str) -> str:
    """Partita IVA o codice fiscale senza spazi e senza «IT» davanti."""
    v = "".join(v.split()).upper()
    return v[2:] if re.fullmatch(r"IT[0-9]{11}", v) else v


async def _contratti_per_operatore(s, categoria: str | None) -> dict[int, tuple[int, int]]:
    """{operatore: (contratti nella categoria, contratti in tutto)}."""
    nella = func.sum(case((Contratto.categoria == (categoria or ""), 1), else_=0))
    q = (select(Contratto.operatore_id, nella, func.count()).where(Contratto.operatore_id.is_not(None))
         .group_by(Contratto.operatore_id))  # fmt: skip
    return {i: (int(a or 0), int(b)) for i, a, b in (await s.execute(q)).all()}


@bp.get("/proposte/operatori")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def cerca_operatori():
    """Operatori economici dell'anagrafica per `q` (denominazione, partita IVA, codice fiscale o PEC), al
    massimo 15; prima quelli che hanno già contratti nella `categoria` dell'affidamento, poi quelli del tipo
    adatto (professionisti per gli incarichi, imprese per il resto), poi per numero di contratti. Senza `q` solo
    chi ha contratti nella categoria. `esatto=1`: solo partita IVA, codice fiscale o PEC uguali a `q`."""
    testo = (request.args.get("q") or "").strip().lower()
    categoria = (request.args.get("categoria") or "").strip().upper()[:1] or None
    esatto = request.args.get("esatto") in ("1", "true")
    if (len(testo) < 2 and not categoria) or (esatto and not testo):
        return {"operatori": []}
    s = _nb()
    q = await scrittura.seleziona(s, Operatore)
    if esatto:
        codice = _solo_codice(testo)
        q = q.where(or_(Operatore.partita_iva == codice, func.upper(Operatore.codice_fiscale) == codice,
                        func.lower(Operatore.pec) == testo))  # fmt: skip
    elif len(testo) >= 2:
        q = q.where(or_(*(c.contains(testo, autoescape=True) for c in (
            func.lower(Operatore.denominazione), func.lower(Operatore.partita_iva),
            func.lower(Operatore.codice_fiscale), func.lower(Operatore.pec)))))  # fmt: skip
    conteggi = await _contratti_per_operatore(s, categoria)
    righe = list(await s.scalars(q))
    if len(testo) < 2:
        righe = [o for o in righe if conteggi.get(o.id, (0, 0))[0]]
    incarico = categoria in CATEGORIE_SERVIZI_PROFESSIONALI

    def ordine(o: Operatore):
        nella, tutti = conteggi.get(o.id, (0, 0))
        adatto = bool(categoria) and (o.tipo == "professionista") == incarico
        return -nella, not adatto, -tutti, (o.denominazione or "").casefold()

    righe.sort(key=ordine)
    return {"operatori": [{"id": o.id, "denominazione": o.denominazione, "partita_iva": o.partita_iva,
                           "codice_fiscale": o.codice_fiscale, "tipo": o.tipo, "localita": o.localita,
                           "contratti_categoria": conteggi.get(o.id, (0, 0))[0],
                           "contratti": conteggi.get(o.id, (0, 0))[1]} for o in righe[:15]]}  # fmt: skip


# tipo di ruolo (codice dell'elenco di riferimento di common/contratti/tipi_ruolo.py) per il campo del modulo;
# per il DEC non c'è un ruolo da cui partire: solo anagrafiche
RUOLI_AUTOCOMPLETAMENTO: dict[str, str | None] = {"dl": "DLL", "cse": "CSE", "dec": None}
MAX_PERSONE = 50


async def _con_ruolo(s, codice: str) -> dict[int, dict[str, list[str]]]:
    """{operatore: {contratti, ruoli}} degli incarichi professionali con il ruolo [codice] attivo."""
    chiavi = await TR.chiavi_tipo(s, codice)
    oggi = date.today()
    q = (select(RuoloContratto.tipo_ruolo, RuoloContratto.stato, RuoloContratto.data_fine, Contratto.codice, Operatore.id)
         .join(Contratto, Contratto.id == RuoloContratto.contratto_id)
         .join(Operatore, Operatore.id == Contratto.operatore_id)
         .where(RuoloContratto.tipo_ruolo.is_not(None),
                or_(Contratto.stato.is_(None), Contratto.stato.not_in(TR.FASI_CONTRATTO_CHIUSE)),
                or_(Contratto.categoria.in_(CATEGORIE_SERVIZI_PROFESSIONALI), Operatore.tipo == "professionista")))  # fmt: skip
    for modello in (RuoloContratto, Contratto):
        if hasattr(modello, "valido_al") and "valido_al" in await colonne_presenti(s, modello):
            q = q.where(or_(modello.valido_al.is_(None), modello.valido_al > oggi))
    out: dict[int, dict[str, list[str]]] = {}
    for tipo, stato, fine, contratto, operatore in (await s.execute(q)).all():
        if TR.chiave(tipo) not in chiavi or not TR.ruolo_attivo(stato, fine, oggi):
            continue
        p = out.setdefault(operatore, {"contratti": [], "ruoli": []})
        if contratto and contratto not in p["contratti"]:
            p["contratti"].append(contratto)
        if TR.pulisci(tipo) not in p["ruoli"]:
            p["ruoli"].append(TR.pulisci(tipo))
    return out


async def _email_usate(s) -> dict[str, str]:
    """{nome: e-mail} di DEC/DL e CSE scritte nei contratti e negli affidamenti di prima (l'ultima vale)."""
    out: dict[str, str] = {}
    presenti = set(await colonne_presenti(s, Contratto))
    for modello, sessione in ((Contratto, s), (PropostaContratto, db())):
        for ruolo in ("dec", "cse"):
            if modello is Contratto and not {f"{ruolo}_nome", f"{ruolo}_email"} <= presenti:
                continue
            nome, email = getattr(modello, f"{ruolo}_nome"), getattr(modello, f"{ruolo}_email")
            q = select(nome, email).where(nome.is_not(None), email.is_not(None))
            if modello is PropostaContratto:
                q = q.where(modello.ente_id == ente_id(), modello.stato != BOZZA)
            for n, e in (await sessione.execute(q.order_by(modello.id if modello is Contratto else modello.created_at))).all():
                if n.strip() and e.strip():
                    out[" ".join(n.split()).casefold()] = e.strip()
    return out


@bp.get("/proposte/persone")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def persone_con_ruolo():
    """Suggerimenti per DL (`ruolo=dl`), CSE (`ruolo=cse`) e DEC (`ruolo=dec`), filtrati per `q` (nome, e-mail,
    PEC o partita IVA), al massimo 50 e senza doppioni: prima chi ha quel ruolo attivo in un incarico
    professionale (con i contratti e i nomi del ruolo), poi gli altri professionisti di Operatori, poi i RUP
    dell'anagrafica (dipendenti), infine le imprese, solo se si cerca qualcosa. `email`: solo chi ha
    quell'indirizzo. Ciascuno con l'e-mail nota (scritta in un affidamento di prima, altrimenti la PEC) ed `esterno`."""
    ruolo = (request.args.get("ruolo") or "").strip().lower()
    if ruolo not in RUOLI_AUTOCOMPLETAMENTO:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Ruolo non valido: dl, cse o dec")
    testo = " ".join((request.args.get("q") or "").split()).casefold()
    email = (request.args.get("email") or "").strip().casefold()
    s = _nb()
    codice = RUOLI_AUTOCOMPLETAMENTO[ruolo]
    attivi = await _con_ruolo(s, codice) if codice else {}
    usate = await _email_usate(s)
    persone: list[tuple[int, dict[str, Any], str]] = []
    for o in await s.scalars(await scrittura.seleziona(s, Operatore)):
        nome = " ".join((o.denominazione or "").split())
        if not nome:
            continue
        gruppo = 0 if o.id in attivi else 1 if o.tipo == "professionista" else 3
        if gruppo == 3 and not testo and not email:
            continue
        nota = usate.get(nome.casefold())
        persone.append((gruppo, {"nome": nome, "email": nota or o.pec, "esterno": True, "operatore_id": o.id,
                                 **attivi.get(o.id, {"contratti": [], "ruoli": []}),
                                 "fonte": "professionista" if o.tipo == "professionista" else "operatore"},
                        " ".join(x for x in (nome, nota, o.pec, o.partita_iva) if x).casefold()))  # fmt: skip
    for r in await s.scalars(await scrittura.seleziona(s, Rup)):
        nome = " ".join((r.nome or "").split())
        if nome and r.attivo is not False:
            persone.append((2, {"nome": nome, "email": r.email, "esterno": False, "operatore_id": None, "contratti": [],
                                "ruoli": [], "fonte": "dipendente"}, f"{nome} {r.email or ''}".casefold()))  # fmt: skip
    persone.sort(key=lambda x: (x[0], x[1]["nome"].casefold()))
    out: dict[str, dict[str, Any]] = {}
    for _, p, cerca in persone:
        if (email and email not in cerca.split()) or (testo and not all(t in cerca for t in testo.split())):
            continue
        out.setdefault(p["nome"].casefold(), p)
    return {"ruolo": ruolo, "persone": list(out.values())[:MAX_PERSONE]}


# --- modulo del RUP ------------------------------------------------------------------------------


class PropostaIn(BaseModel):
    """«Salva»: qualsiasi contenuto parziale; si controllano solo tipi e lunghezze delle colonne. I campi
    in più (id, stato, errori, cpv, ccnl, importo_preventivo…) si ignorano: il CPV del RUP è `cpv_rup`, quello
    definitivo e il CCNL li sceglie l'attivatore; l'importo del preventivo è quello contrattuale calcolato."""

    model_config = ConfigDict(extra="ignore")
    struttura_id: str | None = Field(None, max_length=36)  # unità operativa, per i RUP che ne hanno più d'una
    categoria: str | None = Field(None, max_length=1)
    natura: str | None = Field(None, max_length=30)
    dec_nome: str | None = Field(None, max_length=150)
    dec_email: str | None = Field(None, max_length=255)
    dec_esterno: bool | None = None  # professionista esterno (True) o dipendente (False)
    cse_nome: str | None = Field(None, max_length=150)
    cse_email: str | None = Field(None, max_length=255)
    cse_esterno: bool | None = None
    soa_categorie: list[str] | str | None = None
    tipo_intervento: str | None = Field(None, max_length=40)
    oggetto_rup: str | None = None
    cpv_rup: str | None = Field(None, max_length=12)
    motivazione: str | None = Field(None, max_length=P.MAX_MOTIVAZIONE + 200)  # il limite vero lo dice «Invia»
    cup: list[str] | str | None = None  # elenco dei codici CUP (il primo è il principale)
    finanziamento: list[str] | str | None = None
    finanziamento_dettaglio: str | None = Field(None, max_length=255)
    opzione: bool | None = None
    importo_opzioni: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    data_opzione: date | None = None
    sicurezza: str | None = Field(None, max_length=40)
    importo_base: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    oneri_sicurezza: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    oneri_sicurezza_tipo: str | None = Field(None, pattern=r"^(euro|percentuale)$")
    oneri_sicurezza_percentuale: Decimal | None = Field(None, max_digits=7, decimal_places=4)
    oneri_inclusi: bool | None = None  # l'importo a base d'asta comprende gli oneri
    sconto_tipo: str | None = Field(None, pattern=r"^(euro|percentuale|offerta_pu)$")
    importo_offerto: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    sconto_euro: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    sconto_percentuale: Decimal | None = Field(None, max_digits=7, decimal_places=4)
    manodopera_tipo: str | None = Field(None, pattern=r"^(euro|percentuale)$")
    manodopera_euro: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    manodopera_percentuale: Decimal | None = Field(None, max_digits=7, decimal_places=4)
    iva_percentuale: Decimal | None = Field(None, max_digits=5, decimal_places=2)
    piu_preventivi: bool | None = None
    numero_preventivi: int | None = Field(None, ge=0, le=999)
    data_completamento: date | None = None
    operatore_id: int | None = None
    operatore_nome: str | None = Field(None, max_length=255)
    operatore_piva: str | None = Field(None, max_length=16)
    operatore_cf: str | None = Field(None, max_length=16)
    dichiara_esperienze: bool | None = None
    dichiara_congruita: bool | None = None
    note_rup: str | None = None


def _in_colonna(v: Decimal | None) -> Decimal | None:
    """Una percentuale calcolata, se sta nella colonna (DECIMAL(7,4)): con importi ancora incompleti può non starci."""
    return v if v is not None and abs(v) < 1000 else None


async def _applica(p: PropostaContratto, dati: dict[str, Any]) -> None:
    """Scrive i campi del RUP e ricalcola i valori derivati (valore complessivo, importo contrattuale e
    la seconda forma di sconto e manodopera)."""
    for tipo, in_euro in (("sconto_tipo", "sconto_euro"), ("manodopera_tipo", "manodopera_euro"),
                          ("oneri_sicurezza_tipo", "oneri_sicurezza")):  # fmt: skip
        if dati.get(in_euro) is not None and tipo not in dati:  # solo l'importo: è in euro
            dati[tipo] = P.EURO
    if "cup" in dati:
        dati["cup"] = [x[:15] for x in P.codici_cup(dati["cup"])] or None
    if "finanziamento" in dati:
        dati["finanziamento"] = ",".join(P.finanziamenti(dati["finanziamento"]))[:40] or None
    if "soa_categorie" in dati:
        dati["soa_categorie"] = [x[:8] for x in P.categorie_soa(dati["soa_categorie"])] or None
    if dati.get("categoria"):
        dati["categoria"] = dati["categoria"].upper()
        natura = dati["natura"] if "natura" in dati else p.natura
        if natura not in P.nature_ammesse(dati["categoria"]) or len(P.nature_ammesse(dati["categoria"])) == 1:
            dati["natura"] = P.natura_predefinita(dati["categoria"])
    for k in ("operatore_piva", "operatore_cf"):
        if isinstance(dati.get(k), str):
            dati[k] = "".join(dati[k].split()).upper() or None
    for k in ("dec_email", "cse_email", "natura", "sicurezza", "tipo_intervento", "dec_nome", "cse_nome", "cpv_rup",
              "operatore_nome"):  # fmt: skip
        if isinstance(dati.get(k), str):
            dati[k] = dati[k].strip() or None
    if dati.get("struttura_id") and dati["struttura_id"] not in {u["id"] for u in await _unita_rup(p.rup_email)}:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'unità operativa scelta non è fra quelle del RUP (Amministrazione → Organizzazione → RUP)")
    for k, v in dati.items():
        setattr(p, k, v)
    valori = P.calcola(_dati(p))
    p.valore_complessivo = valori["valore_complessivo"]
    p.importo_contrattuale = p.importo_preventivo = valori["importo_contrattuale"]
    if p.iva_percentuale is None:
        p.iva_percentuale = P.IVA_PREDEFINITA
    if p.oneri_sicurezza_tipo == P.PERCENTUALE:
        p.oneri_sicurezza = valori["oneri_euro"]
    elif p.oneri_sicurezza_tipo == P.EURO:
        p.oneri_sicurezza_percentuale = _in_colonna(valori["oneri_percentuale"])
    if p.sconto_tipo == P.EURO:
        p.sconto_percentuale = _in_colonna(valori["sconto_percentuale"])
    elif p.sconto_tipo == P.PERCENTUALE:
        p.sconto_euro = valori["sconto_euro"]
    elif p.sconto_tipo == P.OFFERTA_PU:
        p.sconto_euro, p.sconto_percentuale = valori["sconto_euro"], _in_colonna(valori["sconto_percentuale"])
    if p.manodopera_tipo == P.EURO:
        p.manodopera_percentuale = _in_colonna(valori["manodopera_percentuale"])
    elif p.manodopera_tipo == P.PERCENTUALE:
        p.manodopera_euro = valori["manodopera_euro"]


@bp.get("/proposte")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def elenco_proposte():
    """Gli affidamenti del RUP collegato (tutti gli stati, `stato` per filtrare, anche più d'uno con «,»);
    `vista=amministrativi` (solo con la presa in carico o ADMIN): quelli di tutti i RUP non in bozza,
    predefiniti inviata e presa_in_carico (`stato` per gli altri: creata, respinta), con i `conteggi`."""
    amministrativi = request.args.get("vista") == "amministrativi"
    stati = [x.strip() for x in (request.args.get("stato") or "").split(",") if x.strip()]
    if any(x not in STATI_PROPOSTA for x in stati):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Stato non valido: {', '.join(STATI_PROPOSTA)}")
    q = select(PropostaContratto).where(PropostaContratto.ente_id == ente_id())
    conteggi = None
    if amministrativi:
        if not (utente().ha_ruolo(Ruolo.ADMIN) or await _puo(V_PRESA, G.MOSTRA)):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo gli amministrativi vedono gli affidamenti di tutti i RUP")
        stati = [x for x in stati if x != BOZZA] or list(DA_PRENDERE)
        q = q.where(PropostaContratto.stato.in_(stati))
        ordine = (PropostaContratto.inviata_il.desc(), PropostaContratto.created_at.desc())
        conteggi = dict((await db().execute(
            select(PropostaContratto.stato, func.count()).where(PropostaContratto.ente_id == ente_id(),
                                                                PropostaContratto.stato != BOZZA)
            .group_by(PropostaContratto.stato))).all())  # fmt: skip
    else:
        q = q.where(PropostaContratto.rup_utente_id == utente().id)
        if stati:
            q = q.where(PropostaContratto.stato.in_(stati))
        # prima quelli respinti, da correggere (22/12/2026)
        ordine = (case((PropostaContratto.stato == RESPINTA, 0), else_=1), PropostaContratto.updated_at.desc(),
                  PropostaContratto.created_at.desc())
    righe = list(await db().scalars(q.order_by(*ordine)))
    sono_rup = await _rup_attivo(utente().email) is not None
    return {"proposte": [await _vista(p, completa=False) for p in righe], "stati": list(STATI_PROPOSTA),
            "conteggi": conteggi, "sono_rup": sono_rup, "messaggio": None if sono_rup else P.NON_RUP}  # fmt: skip


@bp.post("/proposte")
@richiede_voce(V_PROPOSTE, G.USA)
async def nuova_proposta():
    """Nuovo affidamento in bozza (anno corrente, affidamento diretto, finanziamento Azienda), anche con
    alcuni campi già compilati. Solo per chi è già RUP: il RUP è l'utente collegato, con la sua e-mail."""
    await _richiede_rup()
    dati = corpo(PropostaIn).model_dump(exclude_unset=True) if request.get_data() else {}
    dati.setdefault("finanziamento", P.FINANZIAMENTO_PREDEFINITO)
    for k in ("sconto", "manodopera", "oneri_sicurezza"):  # predefiniti in percentuale (22/12/2026)
        dati.setdefault(f"{k}_tipo", P.EURO if dati.get("oneri_sicurezza" if k == "oneri_sicurezza" else f"{k}_euro") is not None
                        else P.PERCENTUALE)  # fmt: skip
    dati.setdefault("oneri_inclusi", False)
    u = utente()
    p = PropostaContratto(ente_id=ente_id(), rup_utente_id=u.id, rup_email=u.email, stato=BOZZA,
                          anno=date.today().year, procedura=P.PROCEDURA_MODULO)  # fmt: skip
    if len(unita := await _unita_rup(u.email)) == 1:
        dati.setdefault("struttura_id", unita[0]["id"])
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
    """«Salva»: sempre possibile in bozza o respinta; risponde con il modulo, gli `errori` (campi da
    sistemare prima di «Invia») e gli `avvisi`."""
    p = await _del_rup_modificabile(proposta_id)
    dati = corpo(PropostaIn).model_dump(exclude_unset=True)
    await _applica(p, dati)
    if p.controllo_importi:
        await _rifai_controllo(p)
    audit(db(), utente(), "contratti.proposte", p.id, "MODIFICA", {"campi": sorted(dati)})
    await db().commit()
    return await _vista(p)


@bp.post("/proposte/<proposta_id>/invia")
@richiede_voce(V_PROPOSTE, G.USA)
async def invia_proposta(proposta_id: str):
    """«Invia»: con campi mancanti o controlli non superati 422 e `errori`; altrimenti il modulo passa agli
    amministrativi (inviata) e gli Attivatori ricevono un'e-mail. Prima dell'invio si rifà il controllo
    degli importi sul testo del preventivo (solo avvisi)."""
    p = await _del_rup_modificabile(proposta_id)
    await _richiede_rup()
    errori = await _errori(p)
    if not p.struttura_id:
        unita = await _unita_rup(p.rup_email)
        if len(unita) == 1:
            p.struttura_id = unita[0]["id"]
        elif unita:
            errori["struttura_id"] = "Scegli per quale unità operativa fai l'affidamento"
    if "cpv_rup" not in errori and p.cpv_rup and not _cpv_ammesso(p.cpv_rup):
        errori["cpv_rup"] = CPV_NON_AMMESSO
    if errori:
        return _errore_campi("Completa o correggi i campi segnati in rosso", errori)
    await _rifai_controllo(p)
    reinviata = p.stato == RESPINTA
    p.stato, p.inviata_il = INVIATA, datetime.now().replace(microsecond=0)
    u = utente()
    chi = u.nome_completo or u.username
    avvisi = list(P.avvisi_modulo(_dati(p)))
    oggetto = f"AURA – {'affidamento corretto' if reinviata else 'nuovo affidamento'} da {chi}: si può procedere"
    testo = (f"{chi} ha {'corretto e inviato di nuovo' if reinviata else 'inviato'} il modulo RUP di un affidamento "
             f"diretto: è completo e si può procedere con l'attivazione del contratto (Contratti → Nuovi "
             f"affidamenti).\n\n{_riassunto(p)}\n")  # fmt: skip
    destinatari = [x.email for x in await DE.destinatari(db(), ente_id(), DE.ATTIVATORI) if x.id != u.id]
    if (a := await _avvisa(destinatari, oggetto, testo, f"proposta_contratto:{p.id}")):
        avvisi.append(a)
    audit(db(), u, "contratti.proposte", p.id, "INVIA")
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi, "operatore_da_censire": await _da_censire(p)}


class OperatorePropostaIn(BaseModel):
    operatore_id: int


@bp.post("/proposte/<proposta_id>/operatore")
@richiede_voce(V_PROPOSTE, G.USA)
async def collega_operatore(proposta_id: str):
    """Collega all'affidamento, e al suo contratto se non ne ha già uno, l'operatore appena aggiunto in Contratti →
    Operatori (o già presente con un altro nome): lo fa il RUP del modulo o l'ufficio amministrativo."""
    p = await _proposta(proposta_id)
    await _leggibile(p)
    if not (_mia(p) or await _amministro()):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "L'operatore lo collega il RUP o l'ufficio amministrativo")
    await verifica_voce("contratti.operatori", G.USA)
    s = _nb()
    o = await scrittura.leggi(s, Operatore, corpo(OperatorePropostaIn).operatore_id)
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Operatore non trovato")
    codice = None
    if p.contratto_id and (c := await scrittura.leggi(s, Contratto, p.contratto_id)) is not None:
        if c.operatore_id not in (None, o.id):
            raise ErroreApi(HTTPStatus.CONFLICT, f"Il contratto {c.codice} ha già un altro operatore: cambialo dalla sua scheda")
        codice = c.codice
        if c.operatore_id is None:
            await scrittura.aggiorna_campi(s, Contratto, c.id, _chi(), {"operatore_id": o.id})
            audit(db(), utente(), "contratti.contratti", str(c.id), "MODIFICA", {"campi": ["operatore_id"], "proposta": p.id})
            from routers import contratti as RC

            await RC._salva(s, db())
    p.operatore_id = o.id
    audit(db(), utente(), "contratti.proposte", p.id, "OPERATORE", {"operatore": o.id})
    await db().commit()
    return {"operatore_id": o.id, "denominazione": o.denominazione, "contratto_codice": codice}


@bp.delete("/proposte/<proposta_id>")
@richiede_voce(V_PROPOSTE, G.USA)
async def elimina_proposta(proposta_id: str):
    """Solo le bozze del RUP che le ha scritte (con i loro allegati)."""
    p = await _del_rup_modificabile(proposta_id)
    if p.stato != BOZZA:
        raise ErroreApi(HTTPStatus.CONFLICT, "Si eliminano solo le bozze")
    for a in await _allegati(p):
        _cancella_file(a)
        await db().delete(a)
    await db().delete(p)
    audit(db(), utente(), "contratti.proposte", proposta_id, "ELIMINA")
    await db().commit()
    return nessun_contenuto()


# --- allegati ------------------------------------------------------------------------------------


def _file_archivio(a: AllegatoProposta) -> Path | None:
    if not a.percorso:
        return None
    try:
        return archivio._assoluto(impostazioni().archivio_dir, a.percorso)
    except archivio.FileNonInArchivio:
        return None


def _cancella_file(a: AllegatoProposta) -> None:
    if (f := _file_archivio(a)) is not None:
        try:
            f.unlink(missing_ok=True)
        except OSError as e:  # pragma: no cover - disco
            log.warning("Allegato %s non cancellato dall'archivio: %s", a.id, e)


async def _testo_allegato(contenuto: bytes, estensione: str) -> str | None:
    """Testo del PDF (pypdf, come le versioni dei documenti); le immagini non si leggono qui."""
    if estensione != ".pdf":
        return None
    from common.versioni import ConfrontoNonDisponibile, testo_pdf

    try:
        return (await asyncio.to_thread(testo_pdf, contenuto)).strip() or None
    except ConfrontoNonDisponibile as e:
        log.info("Testo del preventivo non estratto: %s", e)
        return None


@bp.post("/proposte/<proposta_id>/allegati")
@richiede_voce(V_PROPOSTE, G.USA)
async def carica_allegati(proposta_id: str):
    """Allega uno o più file (campo `file`, anche ripetuto; `tipo`: preventivo, altro_preventivo, altro):
    PDF o immagini (JPEG, PNG, TIFF) fino alla dimensione massima dei caricamenti. Restano nell'archivio
    dell'app finché il contratto non esiste. Dopo il caricamento si rifà il controllo degli importi."""
    p = await _del_rup_modificabile(proposta_id)
    file = [f for f in request.files.getlist("file") if f and f.filename]
    if not file:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun file nel campo 'file'")
    tipo = request.form.get("tipo") or "preventivo"
    if tipo not in P.TIPI_ALLEGATO:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Tipo di allegato non valido: {', '.join(P.TIPI_ALLEGATO)}")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    letti = []
    for f in file:
        contenuto = f.read(limite + 1)
        if len(contenuto) > limite:
            raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"{f.filename}: file troppo grande")
        estensione = P.tipo_file(f.filename, contenuto)
        if estensione is None:
            raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                            f"{f.filename}: formato non ammesso o contenuto diverso dall'estensione (PDF, JPEG, PNG, TIFF)")  # fmt: skip
        letti.append((f.filename, contenuto, estensione))
    nuovi = []
    for nome, contenuto, estensione in letti:
        percorso = f"{CARTELLA_ARCHIVIO}/{ente_id()}/{p.id}/{uuid.uuid4()}{estensione}"
        await asyncio.to_thread(archivio.scrivi, impostazioni().archivio_dir, percorso, contenuto)
        a = AllegatoProposta(ente_id=ente_id(), proposta_id=p.id, tipo=tipo, nome_file=P.nome_allegato(nome),
                             mime=P.FORMATI_ALLEGATI[estensione], percorso=percorso,
                             sha256=hashlib.sha256(contenuto).hexdigest(), dimensione=len(contenuto),
                             testo=await _testo_allegato(contenuto, estensione), caricato_da=utente().id)  # fmt: skip
        db().add(a)
        nuovi.append(a)
    await db().flush()
    p.controllo_importi = _json(await _controllo_importi(p, con_modello=False))
    audit(db(), utente(), "contratti.proposte", p.id, "ALLEGA", {"file": [a.nome_file for a in nuovi]})
    await db().commit()
    return {"allegati": [_vista_allegato(a) for a in nuovi], "proposta": await _vista(p)}, HTTPStatus.CREATED


async def _allegato(p: PropostaContratto, allegato_id: str) -> AllegatoProposta:
    a = await db().get(AllegatoProposta, allegato_id)
    if a is None or a.proposta_id != p.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Allegato non trovato")
    return a


@bp.get("/proposte/<proposta_id>/allegati/<allegato_id>")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def scarica_allegato(proposta_id: str, allegato_id: str):
    """Il file (nel browser con `in_linea=1`): dall'archivio o, dopo la creazione del contratto, dalla
    sua cartella."""
    p = await _proposta(proposta_id)
    await _leggibile(p)
    a = await _allegato(p, allegato_id)
    f = _file_archivio(a)
    if (f is None or not f.is_file()) and a.spostato_in:
        radice = await percorsi.percorso_ente(db(), ente_id(), "contratti")
        candidato = radice / PurePosixPath(a.spostato_in) if radice else None
        f = candidato if candidato is not None and candidato.is_file() else None
    if f is None or not f.is_file():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "File non disponibile" + (f": è in {a.spostato_in}" if a.spostato_in else ""))
    nome = a.nome_file.encode("ascii", "replace").decode().replace('"', "'")
    return allegato(await asyncio.to_thread(f.read_bytes), a.mime or "application/octet-stream", nome,
                    in_linea=request.args.get("in_linea") in ("1", "true"))  # fmt: skip


@bp.delete("/proposte/<proposta_id>/allegati/<allegato_id>")
@richiede_voce(V_PROPOSTE, G.USA)
async def elimina_allegato(proposta_id: str, allegato_id: str):
    p = await _del_rup_modificabile(proposta_id)
    a = await _allegato(p, allegato_id)
    _cancella_file(a)
    await db().delete(a)
    await db().flush()
    p.controllo_importi = _json(await _controllo_importi(p, con_modello=False))
    audit(db(), utente(), "contratti.proposte", p.id, "TOGLIE_ALLEGATO", {"file": a.nome_file})
    await db().commit()
    return nessun_contenuto()


# --- controllo assistito degli importi -------------------------------------------------------------


async def _importi_dal_modello(testo: str) -> dict[str, Any] | None:
    """Gli importi letti dal modello linguistico (common/llm.py), se configurato; None se non c'è o se
    non risponde in tempo (il controllo resta quello con le espressioni regolari)."""
    llm = risorse().llm
    if llm is None or not testo.strip():
        return None
    try:
        return await asyncio.wait_for(llm.dati_json(P.SISTEMA_IMPORTI, P.testo_per_importi(testo), P.SCHEMA_IMPORTI, interattiva=True),
                                      TEMPO_MODELLO)  # fmt: skip
    except Exception as e:  # noqa: BLE001 - il controllo è solo un aiuto: mai un errore per l'utente
        log.info("Importi del preventivo non letti dal modello: %s", e)
        return None


async def _controllo_importi(p: PropostaContratto, *, con_modello: bool, letti: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    """Confronto fra gli importi del modulo e il testo dei preventivi allegati (tipo «preventivo»; se non
    ce ne sono, tutti gli allegati), con gli importi individuati. Solo avvisi. [letti]: importi già letti dal
    modello linguistico in un controllo di prima."""
    allegati = await _allegati(p)
    preventivi = [a for a in allegati if a.tipo == "preventivo"] or allegati
    testo = "\n".join(a.testo or "" for a in preventivi)
    esito: dict[str, Any] = {"eseguito_il": _iso(datetime.now().replace(microsecond=0)), "metodo": "testo",
                             "file": [a.nome_file for a in preventivi]}  # fmt: skip
    if not preventivi:
        return {**esito, "voci": [], "coerente": None, "messaggi": ["Nessun preventivo allegato"]}
    senza_testo = [a.nome_file for a in preventivi if not (a.testo or "").strip()]
    nel_testo = P.importi_nel_testo(testo, anche_senza_valuta=True)
    dal_modello = await _importi_dal_modello(testo) if con_modello else letti
    if dal_modello:
        esito["metodo"] = "modello"
        esito["letti"] = _json(dal_modello)
    esito["individuati"] = _json(P.importi_individuati(P.importi_nel_testo(testo) or nel_testo, dal_modello))
    risultato = P.confronta_importi(_dati(p), [x["valore"] for x in nel_testo], dal_modello=dal_modello)
    if senza_testo:
        risultato["messaggi"].append("Testo non leggibile (scansione o immagine), controllare a mano: " + ", ".join(senza_testo))
    if con_modello and not dal_modello and testo.strip():
        risultato["messaggi"].append("Il modello linguistico non ha risposto: importi cercati solo nel testo")
    return {**esito, **_json(risultato)}


async def _rifai_controllo(p: PropostaContratto) -> None:
    """Il confronto con gli importi di adesso (a ogni «Salva» e all'invio); quelli già letti dal modello
    linguistico restano validi: i file sono gli stessi."""
    p.controllo_importi = _json(await _controllo_importi(p, con_modello=False, letti=(p.controllo_importi or {}).get("letti")))


class CompilaIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sostituisci: bool = False  # anche i campi già compilati


@bp.post("/proposte/<proposta_id>/compila-importi")
@richiede_voce(V_PROPOSTE, G.USA)
async def compila_importi(proposta_id: str):
    """AURA legge il preventivo e compila gli importi del modulo (base d'asta, oneri, sconto, manodopera, IVA):
    con il modello linguistico se risponde, altrimenti dalle parole vicine agli importi. Solo i campi vuoti, a
    meno di `sostituisci`. Risposta: `compilati` (campo → valore), `messaggio` e il modulo (`proposta`)."""
    p = await _del_rup_modificabile(proposta_id)
    sostituisci = (corpo(CompilaIn) if request.get_data() else CompilaIn()).sostituisci
    allegati = await _allegati(p)
    testo = "\n".join(a.testo or "" for a in [x for x in allegati if x.tipo == "preventivo"] or allegati)
    # la lettura del modello può durare: niente transazione aperta (intanto il RUP continua a scrivere e salva)
    await db().commit()
    letti = await _importi_dal_modello(testo)
    p = await _del_rup_modificabile(proposta_id)
    await db().refresh(p)
    if p.stato not in MODIFICABILI_DAL_RUP:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il modulo è stato inviato mentre AURA leggeva il preventivo")
    nel_testo = P.importi_dal_testo(testo)
    # quello che il modello non ha trovato lo dicono le parole del testo, se il totale è lo stesso
    uniti = {**nel_testo, **{k: v for k, v in (letti or {}).items() if v is not None}}
    campi = P.compila_importi(_dati(p), uniti, sostituisci=sostituisci)
    if campi:
        await _applica(p, dict(campi))
    p.controllo_importi = _json(await _controllo_importi(p, con_modello=False, letti=letti))
    audit(db(), utente(), "contratti.proposte", p.id, "COMPILA_IMPORTI",
          {"campi": sorted(campi), "metodo": "modello" if letti else "testo"})  # fmt: skip
    await db().commit()
    if campi:
        messaggio = "AURA ha compilato gli importi trovati nel preventivo: controllali prima di inviare"
    elif not testo.strip():
        messaggio = "Il preventivo non si può leggere (scansione, immagine o nessun file): scrivi gli importi a mano"
    elif not uniti:
        messaggio = "AURA non ha riconosciuto importi nel preventivo: scrivili a mano"
    else:
        messaggio = "Gli importi trovati riguardano campi già compilati: non sono stati cambiati"
    return {"compilati": _json(campi), "messaggio": messaggio, "proposta": await _vista(p)}


class MotivazioneIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    appunti: str | None = Field(None, max_length=5000)  # il testo a schermo nella casella Motivazione


@bp.post("/proposte/<proposta_id>/motivazione/suggerisci")
@richiede_voce(V_PROPOSTE, G.USA)
async def suggerisci_motivazione(proposta_id: str):
    """Bozza della motivazione dal testo dei preventivi allegati, dai dati del modulo e dagli `appunti` del RUP
    (common/contratti/motivazione.py). Risposta: `testo`, `da_completare` e `file` (i preventivi letti). Non
    salva nulla: il testo lo accetta il RUP. 422 senza un preventivo leggibile, 503 senza modello linguistico."""
    p = await _del_rup_modificabile(proposta_id)
    d = corpo(MotivazioneIn) if request.get_data() else MotivazioneIn()
    allegati = await _allegati(p)
    letti = [a for a in ([x for x in allegati if x.tipo == "preventivo"] or allegati) if (a.testo or "").strip()]
    if not letti:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il preventivo non si può leggere (scansione, immagine o nessun "
                        "file): scrivi la motivazione a mano" if allegati else "Allega prima il preventivo: AURA parte da lì")  # fmt: skip
    llm = risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Il modello di intelligenza artificiale non è configurato")
    dati, testo, nomi = _dati(p), "\n".join(a.testo for a in letti), [a.nome_file for a in letti]
    appunti = d.appunti if d.appunti is not None else p.motivazione
    await db().commit()  # il modello può metterci molto: niente transazione aperta
    try:
        bozza = await asyncio.wait_for(MOT.proponi(llm, dati, testo, appunti), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - tempo scaduto, modello fermo o risposta non valida: il RUP scrive a mano
        log.info("Motivazione non proposta: %s", type(e).__name__)
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "AURA non è riuscita a scrivere la bozza: riprova fra poco o scrivi la "
                        "motivazione a mano") from e  # fmt: skip
    audit(db(), utente(), "contratti.proposte", proposta_id, "PROPONE_MOTIVAZIONE",
          {"file": nomi, "da_completare": len(bozza["da_completare"])})  # fmt: skip
    await db().commit()
    return {**bozza, "file": nomi}


@bp.post("/proposte/<proposta_id>/controllo-importi")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def controllo_importi(proposta_id: str):
    """Controllo assistito della coerenza fra importi del modulo e preventivo: testo del PDF con le
    espressioni regolari e, se c'è un modello linguistico, la sua lettura degli importi. Non blocca nulla;
    l'esito resta nel modulo (`controllo_importi`). Per il RUP del modulo e per gli amministrativi."""
    p = await _proposta(proposta_id)
    await _leggibile(p)
    if not (_mia(p) or await _amministro()):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Il controllo lo chiede il RUP o l'ufficio amministrativo")
    p.controllo_importi = _json(await _controllo_importi(p, con_modello=True))
    audit(db(), utente(), "contratti.proposte", p.id, "CONTROLLO_IMPORTI", {"metodo": p.controllo_importi["metodo"]})
    await db().commit()
    return p.controllo_importi


# --- CPV e CCNL (assistenza di AURA, pacchetti common.cpv e common.ccnl) ----------------------------


def _vista_suggerimento(s: Any) -> dict[str, Any]:
    if hasattr(s, "come_dict"):
        d = dict(s.come_dict())
    elif is_dataclass(s):
        d = asdict(s)
    elif isinstance(s, dict):
        d = dict(s)
    elif hasattr(s, "_asdict"):
        d = s._asdict()
    else:
        d = {k: getattr(s, k) for k in dir(s) if not k.startswith("_") and not callable(getattr(s, k))}
    if "percorso" in d:
        d["percorso"] = [list(x) if isinstance(x, (list, tuple)) else x for x in d.get("percorso") or []]
    return _json(d)


class SuggerisciIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    testo: str | None = Field(None, max_length=20000)  # testo in più (es. il titolo appena scritto)
    limite: int = Field(5, ge=1, le=10)
    natura: str | None = Field(None, max_length=30)  # quella a schermo, se non è ancora salvata
    rapido: bool = False  # solo la ricerca nel vocabolario (subito), senza il modello linguistico


async def _suggerisci(proposta_id: str, nome: str, etichetta: str):
    p = await _proposta(proposta_id)
    await _leggibile(p)
    modulo = _pacchetto(nome)
    if modulo is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, f"Assistenza {etichetta} non ancora installata")
    d = corpo(SuggerisciIn) if request.get_data() else SuggerisciIn()
    testo = P.testo_per_cpv(_dati(p))  # oggetto, titolo, motivazione, intervento e categorie OG/OS
    if d.testo:
        testo = d.testo.strip() + "\n" + testo
    contesto = P.testo_per_cpv({}, [a.testo or "" for a in await _allegati(p)]) or None  # testo dei preventivi
    if not testo.strip() and not contesto:
        return {"suggerimenti": [], "testo_usato": "", "messaggio": "Scrivi l'oggetto o allega il preventivo"}
    natura = d.natura if d.natura in P.NATURE else p.natura
    opzioni = {"limite": d.limite, "sessione": db(), "contesto": contesto, "llm": None if d.rapido else risorse().llm}
    if nome == "ccnl":  # i CPV già scelti aiutano a trovare l'attività
        opzioni["cpv"] = [x for x in [p.cpv or p.cpv_rup, *(p.cpv_secondari or [])] if x] or None
    try:
        risultato = modulo.suggerisci(testo, natura, **opzioni)
    except TypeError:  # versione del pacchetto senza contesto/llm: la forma minima dell'interfaccia
        risultato = modulo.suggerisci(testo + "\n" + (contesto or ""), natura, limite=d.limite, sessione=db())
    if inspect.isawaitable(risultato):
        risultato = await risultato
    return {"suggerimenti": [_vista_suggerimento(s) for s in risultato], "natura": natura,
            "testo_usato": testo[:500]}  # fmt: skip


@bp.post("/proposte/<proposta_id>/cpv/suggerisci")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def suggerisci_cpv(proposta_id: str):
    """I codici CPV più probabili per l'affidamento (4-5, mai i raggruppamenti): testo composto da titolo,
    oggetto, motivazione, tipo d'intervento e categorie OG/OS, testo dei preventivi allegati; natura della
    prestazione come filtro (common.cpv.suggerisci). 503 se l'assistenza CPV non è installata."""
    return await _suggerisci(proposta_id, "cpv", "CPV")


@bp.post("/proposte/<proposta_id>/ccnl/suggerisci")
@richiede_voce(V_PROPOSTE, G.MOSTRA)
async def suggerisci_ccnl(proposta_id: str):
    """I CCNL più probabili (common.ccnl.suggerisci: codice del CNEL o «NA», con lo stesso testo del CPV, il
    testo dei preventivi come contesto, la natura e i CPV già scelti). 503 se l'assistenza CCNL non è installata."""
    return await _suggerisci(proposta_id, "ccnl", "CCNL")


# --- titoli simili -----------------------------------------------------------------------------------


async def _candidati_titoli(p: PropostaContratto) -> list[dict[str, Any]]:
    """Titoli dei contratti validi (oggetto esteso o titolo) e delle altre proposte non in bozza."""
    s = _nb()
    colonne = set(await colonne_presenti(s, Contratto))
    campi = [Contratto.id, Contratto.codice, Contratto.titolo] + (
        [Contratto.oggetto_esteso] if "oggetto_esteso" in colonne else [])  # fmt: skip
    q = select(*campi).where(Contratto.valido_al.is_(None))
    out = []
    for r in (await s.execute(q)).all():
        titolo = (r[3] if len(r) > 3 else None) or r[2]
        out.append({"tipo": "contratto", "id": r[0], "codice": r[1], "titolo": titolo})
    q = select(PropostaContratto).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.id != p.id,
                                        PropostaContratto.stato.not_in((BOZZA, CREATA)))  # fmt: skip
    for x in await db().scalars(q):
        out.append({"tipo": "proposta", "id": x.id, "codice": None, "titolo": x.oggetto_esteso or x.oggetto_rup,
                    "stato": x.stato})  # fmt: skip
    return out


@bp.get("/proposte/<proposta_id>/titoli-simili")
@richiede_voce(V_PRESA, G.MOSTRA)
async def titoli_simili(proposta_id: str):
    """I contratti e gli affidamenti con un titolo simile a `titolo` (o al titolo della proposta), dal
    più simile, con il punteggio (0-1) e la soglia oltre cui si avvisa."""
    p = await _proposta(proposta_id)
    await _leggibile(p)
    titolo = (request.args.get("titolo") or p.oggetto_esteso or p.oggetto_rup or "").strip()
    simili = P.titoli_simili(titolo, await _candidati_titoli(p))
    return {"titolo": titolo, "soglia": P.SOGLIA_SIMILI, "simili": simili}


# --- presa in carico degli amministrativi ---------------------------------------------------------


async def _da_gestire(proposta_id: str, stati=DA_PRENDERE) -> PropostaContratto:
    p = await _proposta(proposta_id)
    if p.stato == BOZZA:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Affidamento non trovato")
    if p.stato not in stati:
        raise ErroreApi(HTTPStatus.CONFLICT, f"L'affidamento è «{p.stato}»: operazione non possibile")
    return p


async def _assegna(p: PropostaContratto, a: User) -> list[str]:
    """Presa in carico (anche di nuovo: riassegnare si può fino alla creazione) con assegnatario [a];
    `presa_da` = chi agisce. E-mail all'assegnatario se è un collega."""
    io = utente()
    p.stato, p.presa_da, p.presa_il = PRESA_IN_CARICO, io.id, datetime.now().replace(microsecond=0)
    p.assegnatario_id = a.id
    avvisi: list[str] = []
    await _compila_sigle(await _amministrativi())
    if not (await _sigle({a.id})).get(a.id):
        avvisi.append(f"{a.nome_completo or a.username} non ha ancora una sigla per i contratti: la assegna "
                      "l'amministratore, prima di «Crea contratto»")  # fmt: skip
    if a.id != io.id:
        testo = (f"{io.nome_completo or io.username} ti ha assegnato un affidamento da attivare come contratto "
                 f"(Contratti → Nuovi affidamenti):\n\n{_riassunto(p)}\n")  # fmt: skip
        if (x := await _avvisa([a.email], "AURA – ti è stato assegnato un affidamento", testo,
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
    """«Assegna a collega»: un Attivatore o un utente attivo del gruppo Amministrativi con la sigla per i
    contratti (422 altrimenti); il collega riceve un'e-mail."""
    p = await _da_gestire(proposta_id)
    a = await _amministrativo(corpo(AssegnaIn).assegnatario_id)
    avvisi = await _assegna(p, a)
    audit(db(), utente(), "contratti.proposte", p.id, "ASSEGNA", {"assegnatario": a.id})
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


class AmministrativoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    oggetto_esteso: str | None = Field(None, max_length=4000)
    conferma_titolo: bool = False
    oggetto_compatto: str | None = Field(None, max_length=60)  # nome della cartella; vuoto = la proposta di AURA
    cpv: str | None = Field(None, max_length=12)
    cpv_secondari: list[str] | None = None
    ccnl: str | None = Field(None, max_length=255)
    note_amministrativo: str | None = None


@bp.put("/proposte/<proposta_id>/amministrativo")
@richiede_voce(V_PRESA, G.USA)
async def campi_amministrativo(proposta_id: str):
    """I campi dell'attivatore: titolo (oggetto esteso; `conferma_titolo` lo conferma, ed è la conferma
    richiesta da «Crea contratto»; un titolo cambiato senza conferma
    toglie la conferma precedente), oggetto compatto della cartella (proposto da AURA dal titolo), CPV principale e secondari, CCNL, note. Risponde con il modulo e i
    `simili` del titolo."""
    p = await _da_gestire(proposta_id)
    d = corpo(AmministrativoIn).model_dump(exclude_unset=True)
    if "oggetto_esteso" in d or d.get("conferma_titolo"):
        testo = (d.get("oggetto_esteso") if "oggetto_esteso" in d else p.oggetto_esteso or p.oggetto_rup or "") or ""
        testo = testo.strip()
        if d.get("conferma_titolo"):
            if errori := P.controlla_oggetto_esteso(testo):
                return _errore_campi(next(iter(errori.values())), errori)
            p.oggetto_confermato_il = datetime.now().replace(microsecond=0)
        elif testo != (p.oggetto_esteso or ""):
            p.oggetto_confermato_il = None
        # il compatto scritto a mano resta; quello proposto segue il titolo
        if not p.oggetto_compatto or p.oggetto_compatto == P.proponi_oggetto_compatto(p.oggetto_esteso or p.oggetto_rup):
            p.oggetto_compatto = P.proponi_oggetto_compatto(testo) or None
        p.oggetto_esteso = testo or None
    if "oggetto_compatto" in d:
        compatto = (d["oggetto_compatto"] or "").strip()
        if compatto and not P.compatto_valido(compatto):
            return _errore_campi("Oggetto compatto non valido", {"oggetto_compatto": P.COMPATTO_NON_VALIDO})
        p.oggetto_compatto = compatto or P.proponi_oggetto_compatto(p.oggetto_esteso or p.oggetto_rup) or None
    if "cpv" in d:
        cpv = (d["cpv"] or "").strip() or None
        if cpv and not P.cpv_formato_valido(cpv):
            return _errore_campi("Codice CPV non valido", {"cpv": "Codice CPV non valido: otto cifre, trattino e cifra "
                                                                  "di controllo (es. 45331000-6)"})  # fmt: skip
        if cpv and not _cpv_ammesso(cpv):
            return _errore_campi("Codice CPV non ammesso", {"cpv": CPV_NON_AMMESSO})
        p.cpv = cpv
    if "cpv_secondari" in d:
        secondari = [x.strip() for x in d["cpv_secondari"] or [] if x and x.strip()]
        if any(not P.cpv_formato_valido(x) for x in secondari):
            return _errore_campi("Codice CPV secondario non valido", {"cpv_secondari": "Codici CPV secondari non validi"})
        p.cpv_secondari = secondari or None
    for k in ("ccnl", "note_amministrativo"):
        if k in d:
            setattr(p, k, (d[k] or "").strip() or None)
    audit(db(), utente(), "contratti.proposte", p.id, "AMMINISTRATIVO", {"campi": sorted(d)})
    await db().commit()
    titolo = p.oggetto_esteso or p.oggetto_rup or ""
    return {**await _vista(p), "simili": P.titoli_simili(titolo, await _candidati_titoli(p))}


class RespingiIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=4000)


@bp.post("/proposte/<proposta_id>/respingi")
@richiede_voce(V_PRESA, G.USA)
async def respingi_proposta(proposta_id: str):
    """Torna al RUP (respinta) con il motivo; il RUP riceve un'e-mail, corregge e invia di nuovo."""
    p = await _da_gestire(proposta_id)
    p.stato, p.motivo_respinta = RESPINTA, corpo(RespingiIn).motivo.strip()
    avvisi = []
    # l'indirizzo del modulo e quello che il RUP ha oggi (accoda toglie i doppioni)
    rup = await db().get(User, p.rup_utente_id) if p.rup_utente_id else None
    destinatari = [x for x in (p.rup_email, rup.email if rup else None) if posta.indirizzo_valido(x)]
    if (a := await _avvisa(destinatari, f"AURA – affidamento respinto: {_titolo_breve(p)}",
                           f"Il tuo modulo RUP è stato respinto da {utente().nome_completo or utente().username}."
                           f"\n\nMotivo:\n{p.motivo_respinta}\n\n{_riassunto(p)}\n\nLo ritrovi in cima a Contratti → "
                           "Nuovi affidamenti, segnato «Respinto»: correggilo e premi di nuovo «Invia».\n", f"proposta_contratto:{p.id}")):  # fmt: skip
        avvisi.append(a)
    else:
        avvisi.append(f"e-mail in partenza per {', '.join(dict.fromkeys(x.lower() for x in destinatari))}")
    audit(db(), utente(), "contratti.proposte", p.id, "RESPINGE")
    await db().commit()
    return {**await _vista(p), "avvisi": avvisi}


# --- assegnatari e sigle ---------------------------------------------------------------------------


@bp.get("/proposte/assegnatari")
@richiede_voce(V_PRESA, G.MOSTRA)
async def assegnatari():
    """Gli Attivatori e gli utenti attivi del gruppo Amministrativi (e chi chiede, se non ne fa parte) con
    la loro sigla: il menu «Assegna a collega»."""
    elenco = await _amministrativi()
    await _compila_sigle(elenco)
    if all(x.id != utente().id for x in elenco):
        elenco.append(utente())
    sigle = await _sigle({x.id for x in elenco})
    return {"assegnatari": [{"id": x.id, "username": x.username, "nome": x.nome_completo or x.username,
                             "email": x.email, "sigla": sigle.get(x.id), "io": x.id == utente().id} for x in elenco],
            "predefinito": utente().id}  # fmt: skip


@bp.get("/proposte/sigle/mancanti")
@richiede_voce(V_PRESA, G.MOSTRA)
async def sigle_mancanti():
    """Gli Attivatori e gli utenti attivi del gruppo Amministrativi senza la sigla per i contratti: l'avviso
    all'accesso dell'amministratore. Solo l'amministratore; elenco vuoto senza la migrazione 0121."""
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Le sigle le assegna l'amministratore")
    persone = await _amministrativi()
    await _compila_sigle(persone)
    elenco = [{"id": x.id, "username": x.username, "nome_completo": x.nome_completo, "email": x.email} for x in persone]
    sigle = await _sigle({x["id"] for x in elenco})
    return {"utenti": [x for x in elenco if x["id"] in sigle and not (sigle[x["id"]] or "").strip()]}


class SiglaIn(BaseModel):
    sigla: str | None = Field(None, pattern=r"^[A-Z]{2,4}$")


@bp.put("/proposte/sigle/<user_id>")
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
    """Un collega a cui assegnare: Attivatore o utente attivo del gruppo Amministrativi (o chi è collegato)
    con la sigla per i contratti; 422 altrimenti."""
    io = utente()
    a = io if user_id == io.id else next((x for x in await _amministrativi() if x.id == user_id), None)
    if a is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'assegnatario è un Attivatore o un utente attivo del gruppo "
                                                         "Amministrativi")  # fmt: skip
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


async def _codice_di_riserva(c: Contratto) -> None:
    """Se il database non ha assegnato il codice (nessun trigger), lo assegna AURA con lo stesso schema."""
    s = _nb()
    if c.codice:
        return
    prog = list(await s.scalars(select(Contratto.progressivo).where(
        Contratto.anno == c.anno, Contratto.categoria == c.categoria, Contratto.progressivo.is_not(None))))
    codice, progressivo = P.codice_di_riserva(c.anno, c.categoria, progressivi=prog)
    await scrittura.aggiorna_campi(s, Contratto, c.id, _chi(), {"codice": codice, "progressivo": progressivo})
    await scrittura.ricarica(s, c)


async def _tipo_affidamento_diretto() -> int | None:
    """tipi_contratto.id della sigla AD (affidamento diretto), se c'è."""
    s = _nb()
    q = (await scrittura.seleziona(s, TipoContratto)).where(TipoContratto.sigla == P.SIGLA_TIPO_MODULO)
    t = (await s.scalars(q)).first()
    return t.id if t else None


async def _operatore(p: PropostaContratto) -> tuple[int | None, str | None]:
    """L'operatore dell'anagrafica: quello scelto dal RUP o quello con la stessa partita IVA o
    denominazione; altrimenti nessuno, con un avviso (si collega dalla scheda del contratto)."""
    s = _nb()
    if p.operatore_id and await scrittura.leggi(s, Operatore, p.operatore_id) is not None:
        return p.operatore_id, None
    if p.operatore_piva:
        piva = p.operatore_piva.removeprefix("IT")
        q = (await scrittura.seleziona(s, Operatore)).where(Operatore.partita_iva == piva)
        if (o := (await s.scalars(q)).first()) is not None:
            return o.id, None
    if p.operatore_nome:
        nome = p.operatore_nome.strip().lower()
        q = (await scrittura.seleziona(s, Operatore)).where(func.lower(Operatore.denominazione) == nome)
        if (o := (await s.scalars(q)).first()) is not None:
            return o.id, None
    return None, (f"L'operatore «{p.operatore_nome}» non è nell'anagrafica: aggiungilo in Contratti → Operatori e "
                  "collegalo alla scheda del contratto")  # fmt: skip


async def _sposta_allegati(p: PropostaContratto, cartella: Path, relativa: str) -> tuple[list[str], list[str]]:
    """Copia i file dall'archivio alla fase 01_Istruttoria del contratto (senza sovrascrivere) e li toglie
    dall'archivio. Restituisce (documenti, avvisi)."""
    from common.atti_aura import salva_documento

    documenti, avvisi = [], []
    for a in await _allegati(p):
        if a.spostato_in:
            continue
        f = _file_archivio(a)
        if f is None or not f.is_file():
            avvisi.append(f"Allegato {a.nome_file} non trovato nell'archivio: non spostato")
            continue
        try:
            scritto = await asyncio.to_thread(salva_documento, cartella / P.FASE_ISTRUTTORIA, a.nome_file,
                                              f.read_bytes())  # fmt: skip
        except OSError as e:
            avvisi.append(f"Allegato {a.nome_file} non spostato: {e.strerror or e}")
            continue
        a.spostato_in = f"{relativa}/{P.FASE_ISTRUTTORIA}/{scritto.name}"
        _cancella_file(a)
        a.percorso = None
        documenti.append(a.spostato_in)
    return documenti, avvisi


def _chi_e(esterno: bool | None) -> str:
    return "" if esterno is None else " (professionista esterno)" if esterno else " (dipendente)"


def riepilogo_modulo(p: PropostaContratto, codice: str | None) -> list[str]:
    """Il modulo RUP come documento (paragrafi del file ODT nella fase 01_Istruttoria)."""
    d = _dati(p)
    v = P.calcola(d)
    natura = p.natura
    righe = [f"Modulo RUP – affidamento diretto {codice or ''}".strip(),
             f"RUP: {p.rup_email or '—'}",
             f"{P.ruolo_direttore(natura)}: {p.dec_nome or '—'} {p.dec_email or ''}".rstrip() + _chi_e(p.dec_esterno),
             f"Categoria: {p.categoria or '—'} {CATEGORIE_CONTRATTO.get(p.categoria or '', '')} – natura: "
             f"{P.NATURE.get(natura or '', '—')}"]  # fmt: skip
    if natura == P.LAVORI:
        righe += [f"CSE: {p.cse_nome or '—'} {p.cse_email or ''}".rstrip() + _chi_e(p.cse_esterno),
                  f"Categorie OG/OS: {', '.join(P.categorie_soa(p.soa_categorie)) or '—'}; tipo di intervento: "
                  f"{P.TIPI_INTERVENTO.get(p.tipo_intervento or '', '—')}"]  # fmt: skip
    righe += [f"Oggetto (RUP): {p.oggetto_rup or '—'}", f"Titolo: {p.oggetto_esteso or '—'}",
              f"CUP: {', '.join(P.codici_cup(p.cup)) or '—'}", f"Motivazione: {p.motivazione or '—'}",
              f"CPV: {p.cpv or '—'}" + (f" (proposto dal RUP: {p.cpv_rup})" if p.cpv_rup and p.cpv_rup != p.cpv else "") + (f" (secondari: {', '.join(p.cpv_secondari)})" if p.cpv_secondari else ""),
              f"CCNL: {p.ccnl or '—'}",
              "Finanziamento: " + (", ".join(P.FINANZIAMENTI.get(x, x) for x in P.finanziamenti(p.finanziamento)) or "—"),
              f"Prestazioni da eseguire entro il {p.data_completamento:%d/%m/%Y} (opzioni escluse)" if p.data_completamento
              else "Prestazioni da eseguire entro il: —",
              "Opzioni: " + (f"sì, {P.euro(p.importo_opzioni)}, scadenza con le opzioni {p.data_opzione:%d/%m/%Y}"
                             if p.opzione and p.data_opzione else "sì" if p.opzione else "no"),
              "Sicurezza: " + (P.SICUREZZA_PER_CODICE[p.sicurezza].nome if p.sicurezza in P.SICUREZZA_PER_CODICE else "—"),
              f"Importo a base d'asta: {P.euro(p.importo_base)}"
              + ("" if natura not in P.NATURE_ONERI else " (oneri della sicurezza inclusi)" if p.oneri_inclusi
                 else " (oneri della sicurezza esclusi)")]  # fmt: skip
    if natura in P.NATURE_ONERI:
        righe.append(f"Oneri della sicurezza: {P.euro(v['oneri_euro'])} ({v['oneri_percentuale'] or 0:.2f}%)")
        if p.oneri_inclusi:
            righe.append(f"Importo ribassabile, senza oneri: {P.euro(v['base_ribassabile'])}")
    righe += [f"Valore complessivo stimato: {P.euro(v['valore_complessivo'])}",
              f"Sconto proposto: {P.euro(v['sconto_euro'])} ({v['sconto_percentuale'] or 0:.2f}%)"
              + (f", da offerta a prezzi unitari di {P.euro(p.importo_offerto)}" if p.sconto_tipo == P.OFFERTA_PU else ""),
              f"Importo contrattuale (senza opzioni): {P.euro(v['importo_contrattuale'])}"]  # fmt: skip
    if natura in P.NATURE_MANODOPERA:
        righe.append(f"Costo della manodopera: {P.euro(v['manodopera_euro'])} ({v['manodopera_percentuale'] or 0:.2f}%)")
    righe.append(f"IVA: {p.iva_percentuale if p.iva_percentuale is not None else P.IVA_PREDEFINITA:.0f}%")
    righe += ["Più preventivi richiesti: " + (f"sì ({p.numero_preventivi})" if p.piu_preventivi else "no"),
              f"Operatore economico: {p.operatore_nome or '—'}" + (f", P.IVA {p.operatore_piva}" if p.operatore_piva else ""),
              "Il RUP dichiara che:", *[f"– {x}" for x in P.dichiarazioni(d)]]  # fmt: skip
    return righe


async def _modello_dichiarazione() -> ModelloAtto | None:
    """L'ultima versione attiva del modello unico della dichiarazione di conflitto di interessi dell'ente."""
    q = (select(ModelloAtto).where(ModelloAtto.ente_id == ente_id(), ModelloAtto.codice == D.CODICE_MODELLO,
                                   ModelloAtto.attivo.is_(True)).order_by(ModelloAtto.versione.desc()))  # fmt: skip
    return (await db().scalars(q.limit(1))).first()


async def _dichiarazioni(istruttoria: Path, dati: dict[str, Any]) -> tuple[list[Path], list[str]]:
    """Una dichiarazione di assenza di conflitto di interessi per ogni persona (RUP, DEC o DL, CSE; chi ha più
    ruoli ne firma una), dal modello unico AURA_DICH_CONFLITTO (common/contratti/dichiarazioni.py) con i dati
    dell'anagrafica dei RUP (dipendenti) e di Operatori (esterni); senza modello il vecchio segnaposto."""
    from composizione import CARTA_PREDEFINITA, carta_intestata, formato_documenti, impostazioni_ente

    modello = await _modello_dichiarazione()
    if modello is None:
        file, avvisi = M.scrivi_dichiarazioni(istruttoria, dati)
        return file, [D.AVVISO_SENZA_MODELLO, *avvisi]
    chiave = risorse().settings.chiave_cifratura or None
    carta = await carta_intestata(db(), ente_id())
    dati_ente = (await impostazioni_ente(db(), ente_id())).dati_json or {}
    contratto = {"oggetto_esteso": dati.get("oggetto_esteso"), "cig": dati.get("cig"), "cup": dati.get("cup")}
    strutture = await _strutture()
    struttura = next((s for s in strutture if s.id == dati.get("struttura_id")), None)
    fissi = UO.valori_carta(struttura)
    pronti: list[tuple[D.Dichiarante, bytes]] = []
    avvisi: list[str] = []
    if carta == CARTA_PREDEFINITA:
        avvisi.append("Carta intestata non caricata: le dichiarazioni sono su un foglio senza intestazione (Amministrazione → "
                      "Organizzazione → Dati per gli atti)")  # fmt: skip
    elif struttura is None:
        avvisi.append("Unità operativa dell'affidamento non indicata: nella carta intestata mancano i suoi dati (Amministrazione → "
                      "Organizzazione → RUP, Unità operative)")  # fmt: skip
    for persona in D.dichiaranti(dati):
        if persona.esterno:
            o = await D.operatore_esterno(_nb(), persona.nome)
            anagrafica = D.dati_da_operatore(o) if o is not None else {}
        else:
            scheda = await D.scheda_dipendente(db(), _nb(), ente_id(), persona.nome, persona.email, chiave)
            anagrafica = D.dati_da_anagrafica(scheda, UO.unita(scheda, strutture), dati.get("struttura_id") if D.RUP in persona.ruoli else None) if scheda else {}
        if not anagrafica:
            avvisi.append(f"Dichiarazione {persona.sigla()}: dati anagrafici di {persona.nome or persona.email} non "
                          "trovati (anagrafica dei RUP o Operatori): da completare prima della firma")  # fmt: skip
        risposte, valori = D.risposte_e_valori(persona, contratto, anagrafica)
        try:
            pronti.append((persona, D.componi(modello.definizione_json, risposte, valori, dati_ente, carta, fissi)))
        except (ValueError, odt.OdtNonValido) as e:
            avvisi.append(f"Dichiarazione {persona.sigla()} non composta: {e}")
    formato, documenti, problema = await _nel_formato(await formato_documenti(db(), ente_id()), [x for _, x in pronti])
    if problema:
        avvisi.append(problema)
    file, altri = D.scrivi(istruttoria, [(x, y) for (x, _), y in zip(pronti, documenti, strict=True)], dati.get("codice"), formato)
    return file, avvisi + altri


async def _nel_formato(formato: str, documenti: list[bytes]) -> tuple[str, list[bytes], str | None]:
    """I documenti ODT convertiti in [formato]; se la conversione non riesce restano ODT, con un avviso."""
    if formato == "odt" or not documenti:
        return formato, documenti, None
    try:
        return formato, [await risorse().documenti.converti(x, "documento.odt", formato) for x in documenti], None
    except DocumentiError as e:
        log.warning("Documenti dell'affidamento non convertiti in %s: %s", formato, e)
        return "odt", documenti, f"Documenti scritti in .odt: conversione in .{formato} non riuscita ({e})"


async def _cartella_e_documenti(p: PropostaContratto, c: Contratto) -> tuple[str | None, list[str], list[str]]:
    """Crea (o riusa) la cartella del contratto; nella fase 01_Istruttoria scrive il riepilogo del modulo
    RUP e le dichiarazioni di assenza di conflitto di interessi del RUP e del DEC o DL (solo il nome del
    dichiarante) e sposta i preventivi. Restituisce (cartella relativa, documenti, avvisi)."""
    from common.atti_aura import relativa_contratti

    relativa = relativa_contratti(c.percorso_cartella)
    if not relativa:
        return None, [], ["Cartella non creata: il contratto non ha un percorso"]
    radice = await percorsi.percorso_ente(db(), ente_id(), "contratti")
    cartella, avvisi = P.crea_cartella(radice, relativa)
    if cartella is None:
        return relativa, list(p.documenti or []), avvisi
    istruttoria = cartella / P.FASE_ISTRUTTORIA
    documenti = []
    from composizione import CARTA_PREDEFINITA, formato_documenti

    riepilogo = istruttoria / f"01_ModuloRUP_{c.codice}.odt"
    if (esistente := D.gia_presente(riepilogo)) is not None:
        riepilogo = esistente
    else:
        titolo, *righe = riepilogo_modulo(p, c.codice)
        try:
            contenuto = odt.compila(CARTA_PREDEFINITA, {"intestazione": titolo, "preambolo": "\n".join(righe), "dispositivo": "",
                                                        "chiusura": ""}, impagina=True)  # fmt: skip
            formato, (contenuto,), problema = await _nel_formato(await formato_documenti(db(), ente_id()), [contenuto])
            if problema:
                avvisi.append(problema)
            riepilogo = riepilogo.with_suffix(f".{formato}")
            riepilogo.write_bytes(contenuto)
        except (OSError, odt.OdtNonValido) as e:
            avvisi.append(f"Riepilogo del modulo RUP non scritto: {getattr(e, 'strerror', None) or e}")
    if riepilogo.exists():
        documenti.append(f"{relativa}/{P.FASE_ISTRUTTORIA}/{riepilogo.name}")
    rup = await db().get(User, p.rup_utente_id) if p.rup_utente_id else None
    riga_rup = await _rup_attivo(p.rup_email)
    nome_rup = None
    if riga_rup is not None:
        firma = riga_rup.nome_firma if "nome_firma" in await colonne_presenti(_nb(), Rup) else None
        nome_rup = firma or riga_rup.nome
    unita = await _unita_rup(p.rup_email)
    dati = {
        "struttura_id": p.struttura_id or (unita[0]["id"] if unita else None),
        "codice": c.codice, "oggetto_esteso": p.oggetto_esteso, "cig": c.cig, "cup": ", ".join(P.codici_cup(p.cup)),
        "rup_nome": nome_rup or (rup.nome_completo if rup else None) or p.rup_email, "rup_email": p.rup_email,
        "dec_nome": p.dec_nome, "dec_ruolo": P.ruolo_direttore(p.natura), "data": date.today(),
        "natura": p.natura, "dec_email": p.dec_email, "dec_esterno": p.dec_esterno,
        "cse_nome": p.cse_nome, "cse_email": p.cse_email, "cse_esterno": p.cse_esterno,
    }  # fmt: skip
    file, altri = await _dichiarazioni(istruttoria, dati)
    documenti += [f"{relativa}/{P.FASE_ISTRUTTORIA}/{f.name}" for f in file]
    spostati, altri_avvisi = await _sposta_allegati(p, cartella, relativa)
    return relativa, documenti + spostati, avvisi + altri + altri_avvisi


def _controlli_creazione(p: PropostaContratto) -> dict[str, str]:
    """I campi dell'attivatore che servono per creare il contratto (oltre al modulo completo)."""
    errori: dict[str, str] = {}
    if p.oggetto_confermato_il is None or not (p.oggetto_esteso or "").strip():
        errori["oggetto_esteso"] = P.CONFERMA_OGGETTO
    if not p.cpv:
        errori["cpv"] = "Scegli il codice CPV (con le proposte di AURA)"
    if not p.ccnl:
        errori["ccnl"] = "Scegli il CCNL (con le proposte di AURA o chiedendo all'impresa)"
    if (p.categoria or "") in P.CATEGORIE_ESCLUSE:
        errori["categoria"] = "Le utenze (categoria U) non passano dai Nuovi affidamenti: le crea l'ufficio da Contratti"
    return errori


@bp.post("/proposte/<proposta_id>/crea-contratto")
@richiede_voce(V_PRESA, G.USA)
async def crea_contratto(proposta_id: str):
    """Crea il contratto dall'affidamento, senza corpo: l'assegnatario è quello registrato (presa in carico o
    assegnato a un collega; 422 «Prima prendi in carico…» altrimenti). Servono titolo confermato, CPV e
    CCNL, il modulo completo e il RUP ancora nella tabella `rup` (422 con `errori`). Riga in `contratti`
    (tipo AD, fase sempre istruttoria, anche per gli incarichi, origine aura; il codice lo assegna
    il trigger), CUP collegati, cartella con riepilogo, dichiarazioni e preventivi; affidamento «creato»;
    e-mail al RUP e all'assegnatario. Risposta: contratto, cartella, documenti, avvisi."""
    from routers import contratti as RC

    p = await _da_gestire(proposta_id)
    a = await db().get(User, p.assegnatario_id) if p.assegnatario_id else None
    if p.stato != PRESA_IN_CARICO or a is None:
        return _errore_campi(P.PRIMA_PRENDI, {})
    errori = {**await _errori(p), **_controlli_creazione(p)}
    if p.cpv:
        errori.pop("cpv_rup", None)  # moduli inviati prima che il CPV del RUP fosse obbligatorio: vale quello confermato
    if errori:
        return _errore_campi("Prima di creare il contratto sistema questi punti (i campi del RUP: respingi il "
                             "modulo con il motivo)", errori)  # fmt: skip
    riga_rup = await _rup_attivo(p.rup_email)
    if riga_rup is None:
        return _errore_campi(P.RUP_NON_PIU.format(email=p.rup_email or "Il RUP dell'affidamento"), {})
    sigla = await _sigla(a)
    s = _nb()
    avvisi: list[str] = []
    colonne = set(await colonne_presenti(s, Contratto))
    if "oggetto_esteso" not in colonne or "natura" not in colonne:
        raise ErroreApi(HTTPStatus.CONFLICT, "Campi nuovi del contratto non ancora nel database: eseguire la migrazione 0120")
    compatto = p.oggetto_compatto if P.compatto_valido(p.oggetto_compatto) else P.proponi_oggetto_compatto(p.oggetto_esteso)
    valori = P.calcola(_dati(p))
    operatore_id, avviso_operatore = await _operatore(p)
    if avviso_operatore:
        avvisi.append(avviso_operatore)
    cup = P.codici_cup(p.cup)
    dati = {
        "anno": p.anno or date.today().year, "categoria": p.categoria, "sigla_operatore": sigla,
        "oggetto_breve": compatto, "titolo": (p.oggetto_esteso or "").strip()[:255],
        "oggetto_rup": p.oggetto_rup, "oggetto_esteso": p.oggetto_esteso,
        "tipo_contratto_id": await _tipo_affidamento_diretto(),
        "stato": "istruttoria",  # sempre, anche per gli incarichi I/E (19/12/2026)
        "operatore_id": operatore_id, "importo": valori["importo_contrattuale"], "importo_base": valori["base_ribassabile"],
        "importo_opzioni": p.importo_opzioni if p.opzione else None,
        "importo_sicurezza": valori["oneri_euro"] if p.natura in P.NATURE_ONERI else None,
        "procedura": p.procedura or P.PROCEDURA_MODULO, "finanziamento": p.finanziamento,
        "finanziamento_dettaglio": p.finanziamento_dettaglio, "dec_nome": p.dec_nome, "dec_email": p.dec_email,
        "rup_email": riga_rup.email, "referente_amministrativo": a.email or a.username, "proposta_id": p.id,
        "data_avvio_procedura": (p.inviata_il or datetime.now()).date(), "cup": cup[0] if cup else None,
        "data_fine": P.data_fine_contratto(_dati(p)), "natura": p.natura, "cpv": p.cpv,
        "cpv_secondari": p.cpv_secondari, "ccnl": p.ccnl, "sicurezza": p.sicurezza,
        "data_opzione": p.data_opzione if p.opzione else None,
        "iva_percentuale": p.iva_percentuale if p.iva_percentuale is not None else P.IVA_PREDEFINITA,
    }  # fmt: skip
    if p.natura == P.LAVORI:
        dati |= {"cse_nome": p.cse_nome, "cse_email": p.cse_email}
    if p.natura in P.NATURE_MANODOPERA:
        dati["importo_manodopera"] = valori["manodopera_euro"]
    if "codice_appalti_id" in colonne:
        vigente = await imp.codice_alla_nascita(s, dati["data_avvio_procedura"])
        if vigente is not None:
            dati["codice_appalti_id"] = vigente.id
    dati = {k: v for k, v in dati.items() if k in colonne or k in ("anno", "categoria")}
    try:
        nuovo = await scrittura.inserisci(s, Contratto, _chi(), dati)
        c = await scrittura.leggi(s, Contratto, nuovo)
        await scrittura.ricarica(s, c)
        await _codice_di_riserva(c)
        relativa = P.cartella_relativa(c.codice, c.sigla_operatore, c.oggetto_breve)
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
    p.tipo_contratto_id = dati.get("tipo_contratto_id")
    audit(db(), utente(), "contratti.contratti", str(c.id), "CREA", {"codice": c.codice, "proposta": p.id})
    await RC._salva(s, db())
    # cartella, documenti e preventivi dopo il salvataggio: un problema sul disco non toglie il contratto
    p.cartella, p.documenti, altri = await _cartella_e_documenti(p, c)
    avvisi += altri
    testo = (f"Dal modulo RUP è nato il contratto {c.codice}.\n\n{_riassunto(p)}\nCartella: "
             f"{c.percorso_cartella or '—'}\nAssegnato a: {a.nome_completo or a.username}\n")  # fmt: skip
    if (x := await _avvisa([p.rup_email], f"AURA – contratto {c.codice} creato dal tuo modulo RUP", testo,
                           f"proposta_contratto:{p.id}")):  # fmt: skip
        avvisi.append(x)
    if a.id != utente().id:
        await _avvisa([a.email], f"AURA – ti è stato assegnato il contratto {c.codice}", testo, f"proposta_contratto:{p.id}")
    await db().commit()
    vista = RC._vista_contratto(c, await RC._Nomi.carica([c]))
    return {"contratto": vista, "cartella": c.percorso_cartella, "documenti": p.documenti or [], "avvisi": avvisi,
            "operatore_da_censire": None if operatore_id else await _da_censire(p), "proposta": await _vista(p, completa=False)}, HTTPStatus.CREATED


@bp.post("/proposte/<proposta_id>/cartella")
@richiede_voce(V_PRESA, G.USA)
async def riprova_cartella(proposta_id: str):
    """Riprova cartella, documenti e spostamento dei preventivi (se la prima volta l'archivio CONTRATTI non
    era montato): non sovrascrive nulla."""
    p = await _da_gestire(proposta_id, stati=(CREATA,))
    c = await scrittura.leggi(_nb(), Contratto, p.contratto_id) if p.contratto_id else None
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto dell'affidamento non trovato")
    p.cartella, p.documenti, avvisi = await _cartella_e_documenti(p, c)
    audit(db(), utente(), "contratti.proposte", p.id, "CARTELLA")
    await db().commit()
    return {"cartella": c.percorso_cartella, "documenti": p.documenti or [], "avvisi": avvisi}
