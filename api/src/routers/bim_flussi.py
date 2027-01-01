"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): cronologia delle versioni e storia di un elemento, persone, documenti e
avvisi delle segnalazioni, revisione e approvazione di versioni e serie di tavole.

- `GET /cronologia?sede_id=&modello_id=&persona=&dal=&al=` · `POST /cronologia/confronti` {versione_id} · `GET /cronologia/confronti/<id>`
- `PATCH /versioni/<id>/nota` {nota} · `GET /elementi/<guid>/storia?versione=|modello_id=&prima_di=`
- `POST /segnalazioni/<id>/commenti/<commento>/email` {destinatari?, conferma?}: un proprio commento per e-mail
- `GET /utenti?q=&per=segnalazioni|versione|serie|piano`
- `GET /segnalazioni/<id>/archivio?cartella=` (solo cartelle della sede e del contratto) · `POST /segnalazioni/<id>/documenti` {percorso} o file (campo `file`) ·
  `GET|DELETE /segnalazioni/<id>/documenti/<documento>`
- `GET|PUT /avvisi/preferenze` {attivi}
- `GET /approvazioni?oggetto_tipo=&sede_id=&ids=` · `GET|POST /approvazioni/<tipo>/<id>` {azione, nota, verifica_id, approva_id} ·
  `GET|PUT /approvazioni/regola` {chi_carica_approva} (la cambia solo un amministratore)

Regole in common/bim/flussi.py e avvisi.py."""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

from flask import Blueprint, request, send_file
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import undefer

from auth.gruppi import permesso, richiede_voce
from common import gruppi as G
from common import percorsi
from common.atti_aura import cartella_derivata, relativa_contratti
from common.bim import archivio as A
from common.bim import avvisi as AV
from common.bim import flussi as F
from common.bim import verifiche as V
from common.bim.modelli import ERRORE, IN_CODA, PRONTO, BimCommento, BimImpostazioni, BimModello, BimSegnalazione, BimVerifica, BimVersione, adesso, impostazioni_ente
from common.bim.modelli_flussi import BimApprovazione, BimApprovazionePasso, BimAvvisoPreferenza, BimSegnalazioneDocumento, BimSegnalazioneStorico
from common.dati_ente.modelli import Ambito, Contratto, Sede
from common.models import Ruolo, User
from common.patrimonio import cartelle_visure as CV
from common.posta import accoda, config_ente, indirizzo_app, indirizzo_valido
from deps import audit, db, ente, ente_id, impostazioni, richiede_ente_dati, utente
from routers import bim as B
from web import ErroreApi, corpo, file_caricato, nessun_contenuto

bp = Blueprint("bim_flussi", __name__, url_prefix="/api/v1/bim")

Testo = Annotated[str, StringConstraints(strip_whitespace=True)]
MAX_ELENCO = 2000

bp.register_error_handler(F.PassaggioNonAmmesso, lambda e: ({"detail": str(e)}, HTTPStatus.CONFLICT))
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)


async def _nomi(chiavi: set[str | None], per: str = "username") -> dict[str, str]:
    """Nome da mostrare degli utenti dell'ente, per nome utente o per id."""
    chiavi = {c for c in chiavi if c}
    if not chiavi:
        return {}
    colonna = getattr(User, per)
    return {getattr(u, per): F.nome(u) for u in (await db().scalars(select(User).where(User.ente_id == ente_id(), colonna.in_(chiavi)))).all()}


# --- cronologia ------------------------------------------------------------------------------------------------


def _giorno(nome: str) -> date | None:
    try:
        return date.fromisoformat(t) if (t := request.args.get(nome)) else None
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "dal, al: date AAAA-MM-GG") from e


async def _confronti(coppie: set[tuple[str, str]]) -> dict[tuple[str, str], BimVerifica]:
    """L'ultimo confronto di ogni coppia (vecchia, nuova): uno riuscito vale più di uno in coda o in errore."""
    fuori: dict[tuple[str, str], BimVerifica] = {}
    if coppie:
        for v in (await db().scalars(select(BimVerifica).where(BimVerifica.ente_id == ente_id(), BimVerifica.tipo == "confronto",
                                                               BimVerifica.eliminato_il.is_(None)).order_by(BimVerifica.creato_il))).all():  # fmt: skip
            c = tuple(v.versioni or ())
            if c in coppie and not (c in fuori and fuori[c].stato == PRONTO and v.stato != PRONTO):
                fuori[c] = v
    return fuori


def _confronto_out(v: BimVerifica | None) -> dict[str, Any] | None:
    if v is None:
        return None
    r = v.riepilogo or {} if v.stato == PRONTO else {}
    return {"id": v.id, "stato": v.stato, "errore": v.errore, **{k: r.get(k) for k in ("aggiunti", "modificati", "tolti", "invariati")}}


@bp.get("/cronologia")
@B._voce("mostra", "modelli")
async def cronologia():
    """Le versioni dalla più recente, con i conteggi del confronto con la precedente se è stato fatto (altrimenti null)."""
    dal, al = _giorno("dal"), _giorno("al")
    q = select(BimModello).where(BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None))
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(BimModello.sede_id == sede)
    if modello := request.args.get("modello_id"):
        q = q.where(BimModello.id == modello)
    modelli = {m.id: m for m in (await db().scalars(q)).all()}
    tutte = list((await db().scalars(select(BimVersione).where(BimVersione.modello_id.in_(modelli)).order_by(
        BimVersione.creato_il.desc(), BimVersione.numero.desc()))).all()) if modelli else []  # fmt: skip
    prima = F.precedenti(tutte)
    persona = (request.args.get("persona") or "").strip()
    scelte = [v for v in tutte if (not persona or v.creato_da == persona) and (dal is None or v.creato_il >= datetime.combine(dal, time()))
              and (al is None or v.creato_il < datetime.combine(al + timedelta(days=1), time()))]  # fmt: skip
    pagina = scelte[:MAX_ELENCO]
    confronti = await _confronti({(prima[v.id].id, v.id) for v in pagina if v.id in prima})
    stati = await F.stati(db(), ente_id(), "versione", [v.id for v in pagina])
    nomi = await _nomi({x for v in tutte for x in (v.creato_da, v.nota_da)})
    righe = []
    for v in pagina:
        p, m = prima.get(v.id), modelli[v.modello_id]
        righe.append({
            **{k: B._iso(getattr(v, k)) for k in ("id", "numero", "nome_file", "stato", "errore", "nota", "nota_da", "nota_il", "creato_da", "creato_il")},
            "caricata_da": nomi.get(v.creato_da, v.creato_da), "modello_id": m.id, "modello": m.titolo, "disciplina": m.disciplina, "sede_id": m.sede_id,
            "precedente": {"id": p.id, "numero": p.numero} if p else None, "confronto": _confronto_out(confronti.get((p.id, v.id))) if p else None,
            "confrontabile": p is not None and v.stato == PRONTO and p.stato == PRONTO, "approvazione": stati[v.id],
        })  # fmt: skip
    return {"righe": righe, "totale": len(scelte), "persone": [{"utente": u, "nome": nomi.get(u, u)} for u in sorted({v.creato_da for v in tutte if v.creato_da})],
            "modelli": [{"id": m.id, "titolo": m.titolo} for m in sorted(modelli.values(), key=lambda m: m.titolo.lower())]}  # fmt: skip


class ConfrontoIn(BaseModel):
    versione_id: str


@bp.post("/cronologia/confronti")
@B._voce("usa", "modelli")
async def chiedi_confronto():
    """Mette in coda il confronto di una versione con la precedente; se c'è già (e non è in errore) si usa quello."""
    v = await B._versione(corpo(ConfrontoIn).versione_id, pronta=True)
    m = await B._modello(v.modello_id)
    tutte = list((await db().scalars(select(BimVersione).where(BimVersione.modello_id == m.id))).all())
    prima = F.precedenti(tutte).get(v.id)
    if prima is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non c'è una versione precedente con cui confrontarla")
    await B._versione(prima.id, pronta=True)
    gia = (await _confronti({(prima.id, v.id)})).get((prima.id, v.id))
    if gia is not None and gia.stato != ERRORE:
        return _confronto_out(gia)
    c = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id(), tipo="confronto", titolo=f"{m.titolo}: v{prima.numero} → v{v.numero}"[:255], sede_id=m.sede_id,
                    versioni=[prima.id, v.id], stato=IN_CODA, creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(c)
    audit(db(), utente(), "bim_verifica", c.id, "CREAZIONE", {"tipo": c.tipo, "titolo": c.titolo})
    await db().commit()
    return _confronto_out(c), HTTPStatus.CREATED


@bp.get("/cronologia/confronti/<id_>")
@B._voce("mostra", "modelli")
async def leggi_confronto(id_: str):
    """Gli elementi cambiati: ?tipo=aggiunto|modificato|tolto, ?pagina=, ?per_pagina= (fino a 1000)."""
    v = await db().scalar(select(BimVerifica).options(undefer(BimVerifica.esiti)).where(
        BimVerifica.id == id_, BimVerifica.ente_id == ente_id(), BimVerifica.tipo == "confronto", BimVerifica.eliminato_il.is_(None)))  # fmt: skip
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Confronto non trovato")
    esiti = await asyncio.to_thread(V.decomprimi, v.esiti)
    if tipo := request.args.get("tipo"):
        esiti = [e for e in esiti if e.get("tipo") == tipo]
    per = min(1000, max(1, request.args.get("per_pagina", 200, type=int)))
    da = (max(1, request.args.get("pagina", 1, type=int)) - 1) * per
    return {**_confronto_out(v), "titolo": v.titolo, "versioni": v.versioni, "avvisi": (v.riepilogo or {}).get("avvisi") or [], "elementi": esiti[da : da + per],
            "totale": len(esiti)}  # fmt: skip


class NotaIn(BaseModel):
    nota: Annotated[Testo, Field(max_length=5000)] | None = None


@bp.patch("/versioni/<id_>/nota")
@B._voce("usa", "modelli")
async def nota_versione(id_: str):
    v = await B._versione(id_)
    v.nota, v.nota_da, v.nota_il = corpo(NotaIn).nota or None, utente().username, adesso()
    audit(db(), utente(), "bim_versione", v.id, "NOTA", {"nota": v.nota})
    await db().commit()
    return B._versione_out(v)


@bp.get("/elementi/<guid>/storia")
@B._voce("mostra")
async def storia_elemento(guid: str):
    """In quali versioni del modello c'è l'elemento e che cosa è cambiato, dagli indici in archivio. Al massimo MAX_VERSIONI alla
    volta, le più recenti: ?prima_di=<numero> per le più vecchie."""
    if not re.fullmatch(r"[0-9A-Za-z_$]{22}", guid):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il GUID di un elemento IFC ha 22 caratteri")
    if versione := request.args.get("versione"):
        m = await B._modello((await B._versione(versione)).modello_id)
    else:
        m = await B._modello(request.args.get("modello_id") or "")
    q = select(BimVersione).where(BimVersione.modello_id == m.id)
    if (limite := request.args.get("prima_di", type=int)) is not None:
        q = q.where(BimVersione.numero < limite)
    versioni = list((await db().scalars(q.order_by(BimVersione.numero.desc()).limit(B.MAX_VERSIONI + 1))).all())
    altre = len(versioni) > B.MAX_VERSIONI
    versioni = sorted(versioni[: B.MAX_VERSIONI], key=lambda v: v.numero)
    percorsi_: dict[str, Path | str] = {}
    for v in versioni:
        if v.convertito_il is None:
            percorsi_[v.id] = "La versione non è stata convertita"
            continue
        try:
            percorsi_[v.id] = await B._file_versione(v, A.INDICE)
        except A.ErroreArchivio as e:
            if e.stato >= 500:  # archivio non montato: non è una risposta sull'elemento
                raise
            percorsi_[v.id] = str(e)

    def leggi() -> list[dict[str, Any]]:
        def una(v: BimVersione):
            dove = percorsi_[v.id]
            if isinstance(dove, str):
                return dove
            try:
                return F.cerca_elemento(B._indici(), dove, guid)
            except A.ErroreArchivio as e:
                if e.stato >= 500:
                    raise
                return str(e)

        return F.storia(({"id": v.id, "numero": v.numero, "creato_il": v.creato_il.isoformat(), "creato_da": v.creato_da, "nota": v.nota}, una(v))
                        for v in versioni)  # fmt: skip

    await B._libera()
    righe = await asyncio.to_thread(leggi)
    return {"guid": guid, "modello": {"id": m.id, "titolo": m.titolo}, "trovato": any(r["elemento"] for r in righe), "righe": righe[::-1],
            "altre_prima_di": versioni[0].numero if altre else None}  # fmt: skip


# --- persone ---------------------------------------------------------------------------------------------------

_persone = richiede_voce("bim", "usa", scheda=lambda _k: ("bim.cantiere", "bim.modelli", "bim.tavole", "bim.informativa"))


@bp.get("/utenti")
@_persone
async def utenti():
    """?q=: utenti attivi dell'ente per nome, nome utente o ufficio (al massimo 20). `accesso`: vede la scheda che gli serve;
    con per=versione|serie|piano solo chi può verificare e approvare («Usa»)."""
    per = request.args.get("per") or "segnalazioni"
    scheda = {"segnalazioni": "cantiere", **F.SCHEDE}.get(per)
    if scheda is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "per: segnalazioni, versione, serie o piano")
    q = select(User).where(User.ente_id == ente_id(), User.attivo.is_(True))
    for parola in (request.args.get("q") or "").split()[:6]:
        p = "%" + re.sub(r"([%_\\])", r"\\\1", parola) + "%"
        q = q.where(or_(*(c.ilike(p, escape="\\") for c in (User.nome_completo, User.username, User.ufficio))))
    trovati = (await db().scalars(q.order_by(User.nome_completo, User.username).limit(20 if per == "segnalazioni" else 60))).all()
    fuori = []
    for u in trovati:
        livello = await G.permesso_utente(db(), u, f"bim.{scheda}")
        if per != "segnalazioni" and livello != G.USA:
            continue
        fuori.append({"id": u.id, "nome": F.nome(u), "utente": u.username, "ufficio": u.ufficio, "accesso": livello != G.INATTIVO})
    return fuori[:20]


# --- commento inviato per e-mail (30/12/2026) --------------------------------------------------------------------


class EmailCommentoIn(BaseModel):
    destinatari: list[Annotated[str, Field(min_length=1, max_length=36)]] | None = Field(None, max_length=20)  # User.id; assenti: l'assegnatario
    conferma: bool = False


@bp.post("/segnalazioni/<id_>/commenti/<commento_id>/email")
@B._voce("usa", "cantiere")
async def commento_email(id_: str, commento_id: str):
    """Manda per e-mail un proprio commento all'assegnatario o agli utenti scelti. Senza `conferma` è l'anteprima: oggetto, testo e
    destinatari, con chi non può riceverla. Solo l'autore del commento."""
    s = await B._segnalazione(id_)
    dati = corpo(EmailCommentoIn)
    c = await db().scalar(select(BimCommento).where(BimCommento.id == commento_id, BimCommento.segnalazione_id == s.id))
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Commento non trovato")
    if c.autore != utente().username:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Solo chi ha scritto il commento può inviarlo per e-mail")
    ids = list(dict.fromkeys(dati.destinatari if dati.destinatari is not None else [s.assegnato_id] if s.assegnato_id else []))
    trovati = {u.id: u for u in (await db().scalars(select(User).where(User.id.in_(ids), User.ente_id == ente_id(), User.attivo.is_(True)))).all()} if ids else {}
    if dati.destinatari is not None and len(trovati) != len(ids):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una delle persone scelte non è un utente attivo di AURA")
    fuori = []
    for u in (trovati[i] for i in ids if i in trovati):
        valido = indirizzo_valido(u.email)
        fuori.append({"id": u.id, "nome": F.nome(u), "email": u.email if valido else None, "problema": None if valido else "non ha un indirizzo e-mail in AURA",
                      "accesso": await G.permesso_utente(db(), u, "bim.cantiere") != G.INATTIVO})  # fmt: skip
    oggetto, testo = AV.email_commento(s, c, utente(), await indirizzo_app(db(), ente()))
    posta = config_ente(ente().smtp_json) is not None
    esito = {"destinatari": fuori, "oggetto": oggetto, "testo": testo, "posta": posta, "inviata": False}
    if not dati.conferma:
        return esito
    if not posta:
        raise ErroreApi(HTTPStatus.CONFLICT, "La posta in uscita dell'ente non è configurata (Amministrazione → Organizzazione)")
    if not fuori:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli almeno un destinatario")
    if senza := [x["nome"] for x in fuori if x["problema"]]:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Senza un indirizzo e-mail in AURA: {', '.join(senza)}")
    accoda(db(), ente(), [x["email"] for x in fuori], oggetto, testo, origine="bim_commento")
    a_chi = ", ".join(x["nome"] for x in fuori)
    db().add(BimSegnalazioneStorico(segnalazione_id=s.id, campo="email", prima=c.testo[:500], dopo=a_chi, utente=utente().username, quando=adesso()))
    audit(db(), utente(), "bim_segnalazione", s.id, "EMAIL_COMMENTO", {"commento": c.id, "a": a_chi})
    await db().commit()
    return esito | {"inviata": True}


# --- documenti delle segnalazioni ------------------------------------------------------------------------------


async def _cartelle_ammesse(s: BimSegnalazione, visibile: Callable[[str], bool] = lambda _id: True) -> list[dict[str, str]]:
    """Dove si possono prendere i documenti (30/12/2026): la cartella del contratto della segnalazione, quelle dei contratti dei modelli
    BIM della sua sede e la cartella della sede fra le visure. {nome, percorso}: solo quelle che ci sono, mai la radice. [visibile]: quali
    contratti si possono proporre."""
    radice = percorsi.radice().resolve()
    contratti = {s.contratto_id} if s.contratto_id else set()
    sede = None
    if s.sede_id is not None:
        contratti |= set((await db().scalars(select(BimModello.contratto_id).where(
            BimModello.ente_id == ente_id(), BimModello.sede_id == s.sede_id, BimModello.eliminato_il.is_(None), BimModello.contratto_id.is_not(None)))).all())  # fmt: skip
        sede = (await B._righe(Sede, {s.sede_id})).get(s.sede_id)
    contratti = {c for c in contratti if visibile(str(c))}
    base = await percorsi.percorso_ente(db(), ente_id(), "contratti")
    visure = await percorsi.percorso_ente(db(), ente_id(), CV.CHIAVE)
    righe = await B._righe(Contratto, contratti)
    padri = await B._righe(Contratto, {c.padre_id for c in righe.values() if c.padre_id})
    ambito = (await B._righe(Ambito, {sede.ambito_id})).get(sede.ambito_id) if sede is not None and sede.ambito_id else None

    def relativa(c: Contratto, padre: str | None = None) -> str | None:
        return relativa_contratti(c.percorso_cartella) or cartella_derivata(c.codice, c.sigla_operatore, c.oggetto_breve, padre)

    def trova() -> list[dict[str, str]]:
        trovate: dict[str, str] = {}

        def aggiungi(nome: str, cartella: Path | None) -> None:
            if cartella is None:
                return
            try:
                p = A.dentro(radice, cartella.relative_to(percorsi.radice()).as_posix())
                if p != radice and p != base.resolve() and p.is_dir():
                    trovate.setdefault(p.relative_to(radice).as_posix(), nome)
            except (OSError, ValueError, A.ErroreArchivio):
                pass  # fuori dall'archivio, o non raggiungibile: non si propone

        for c in sorted(righe.values(), key=lambda c: (c.id != s.contratto_id, c.codice or "")):
            padre = padri.get(c.padre_id) if c.padre_id else None
            if r := relativa(c, relativa(padre) if padre else None):
                aggiungi(f"Contratto {c.codice or ''} {c.titolo}".replace("  ", " "), base / r)
        if ambito is not None and sede.codice:
            try:
                aggiungi(f"Visure di {sede.denominazione or sede.codice}", CV.cartella_sede(visure, ambito.numero, ambito.nome, sede.codice, sede.denominazione, crea=False))
            except (OSError, ValueError):
                pass
        return [{"nome": n, "percorso": p} for p, n in trovate.items()]

    return await asyncio.to_thread(trova)


def _ammesso(relativo: str, cartelle: list[dict[str, str]]) -> bool:
    return any(relativo == c["percorso"] or relativo.startswith(c["percorso"] + "/") for c in cartelle)


FUORI = "Si possono collegare solo i file della sede o del contratto della segnalazione. Per gli altri usare «Carica un file»."


@bp.get("/segnalazioni/<id_>/archivio")
@B._voce("usa", "cantiere")
async def sfoglia_documenti(id_: str):
    """?cartella=: come /archivio, ma con i tipi di file che si possono collegare e solo nelle cartelle della sede e del contratto.
    Senza cartella dà quelle da cui partire, `{nome, percorso}`; dentro, `inizio` è la cartella di partenza."""
    s = await B._segnalazione(id_)
    richiede_ente_dati()
    ammesse = await _cartelle_ammesse(s)
    if not (cartella := request.args.get("cartella", "").strip("/")):
        return {"cartella": "", "cartelle": ammesse, "file": [], "troncato": False}
    radice = percorsi.radice()
    relativa = (await asyncio.to_thread(A.dentro, radice, cartella)).relative_to(radice.resolve()).as_posix()
    if not _ammesso(relativa, ammesse):
        raise ErroreApi(HTTPStatus.FORBIDDEN, FUORI)
    return {**await asyncio.to_thread(A.naviga, radice, relativa, (*B.ALLEGATI, *A.ESTENSIONI)),
            "inizio": next(c for c in ammesse if _ammesso(relativa, [c]))}  # fmt: skip


class DocumentoIn(BaseModel):
    percorso: str = Field(min_length=1, max_length=1000)


def _tipo_file(nome: str) -> str | None:
    est = Path(nome).suffix.lower()
    return B.ALLEGATI.get(est) or ("application/x-step" if est in A.ESTENSIONI else None)


@bp.post("/segnalazioni/<id_>/documenti")
@B._voce("usa", "cantiere")
async def nuovo_documento(id_: str):
    """JSON {percorso}: un file dell'archivio, che resta dov'è. Multipart `file`: un allegato, con i tipi del giornale dei lavori."""
    s = await B._segnalazione(id_)
    comuni = {"id": str(uuid.uuid4()), "segnalazione_id": s.id, "creato_da": utente().username, "creato_il": adesso()}
    if request.is_json:
        richiede_ente_dati()
        radice = percorsi.radice()
        p = await asyncio.to_thread(A.dentro, radice, corpo(DocumentoIn).percorso)
        tipo = _tipo_file(p.name)
        if tipo is None or not await asyncio.to_thread(p.is_file):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "File non trovato nell'archivio, o di un tipo che non si può collegare")
        relativo = p.relative_to(radice.resolve()).as_posix()
        if not _ammesso(relativo, await _cartelle_ammesse(s)):
            raise ErroreApi(HTTPStatus.FORBIDDEN, FUORI)
        if await db().scalar(select(BimSegnalazioneDocumento.id).where(BimSegnalazioneDocumento.segnalazione_id == s.id, BimSegnalazioneDocumento.percorso == relativo,
                                                                       BimSegnalazioneDocumento.origine == "archivio",
                                                                       BimSegnalazioneDocumento.eliminato_il.is_(None)).limit(1)):  # fmt: skip
            raise ErroreApi(HTTPStatus.CONFLICT, "Questo file è già collegato alla segnalazione")
        d = BimSegnalazioneDocumento(**comuni, origine="archivio", nome=p.name[-255:], tipo=tipo, percorso=relativo,
                                     dimensione=(await asyncio.to_thread(p.stat)).st_size)  # fmt: skip
    else:
        file = file_caricato()
        nome = PurePosixPath((file.filename or "").replace("\\", "/")).name[-255:]
        estensione = Path(nome).suffix.lower()
        if estensione not in B.ALLEGATI:
            raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"Formato non ammesso: {', '.join(x[1:] for x in B.ALLEGATI)}")
        percorso, dimensione, sha = await asyncio.to_thread(A.salva_file, await B._base(True), f"{A.SEGNALAZIONI}/{s.id}/{comuni['id']}{estensione}",
                                                            file.stream, impostazioni().upload_max_mb * 1024 * 1024)  # fmt: skip
        d = BimSegnalazioneDocumento(**comuni, origine="allegato", nome=nome, tipo=B.ALLEGATI[estensione], dimensione=dimensione, sha256=sha, percorso=percorso)
    db().add(d)
    db().add(BimSegnalazioneStorico(segnalazione_id=s.id, campo="documento", dopo=d.nome, utente=utente().username, quando=adesso()))
    audit(db(), utente(), "bim_segnalazione", s.id, "DOCUMENTO", {"nome": d.nome, "origine": d.origine, "percorso": d.percorso})
    await db().commit()
    return F.documento_out(d), HTTPStatus.CREATED


async def _documento(id_: str, documento: str) -> tuple[BimSegnalazione, BimSegnalazioneDocumento]:
    s = await B._segnalazione(id_)
    d = await db().get(BimSegnalazioneDocumento, documento)
    if d is None or d.segnalazione_id != s.id or d.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    return s, d


@bp.get("/segnalazioni/<id_>/documenti/<documento>")
@B._voce("mostra", "cantiere")
async def scarica_documento(id_: str, documento: str):
    _, d = await _documento(id_, documento)
    if d.origine == "archivio":
        richiede_ente_dati()
        base = percorsi.radice()
    else:
        base = await B._base()
    p = await asyncio.to_thread(A.dentro, base, d.percorso)
    if not await asyncio.to_thread(p.is_file):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio: è stato spostato o eliminato")
    r = send_file(p, mimetype=d.tipo, as_attachment=d.tipo not in B.IN_LINEA, download_name=d.nome, conditional=True, etag=d.sha256 or True)
    r.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@bp.delete("/segnalazioni/<id_>/documenti/<documento>")
@B._voce("usa", "cantiere")
async def togli_documento(id_: str, documento: str):
    """Toglie il collegamento; il file resta nell'archivio."""
    s, d = await _documento(id_, documento)
    d.eliminato_il = adesso()
    db().add(BimSegnalazioneStorico(segnalazione_id=s.id, campo="documento", prima=d.nome, utente=utente().username, quando=adesso()))
    audit(db(), utente(), "bim_segnalazione", s.id, "DOCUMENTO_TOLTO", {"nome": d.nome})
    await db().commit()
    return nessun_contenuto()


# --- avvisi: preferenza personale ------------------------------------------------------------------------------


class PreferenzeIn(BaseModel):
    attivi: bool


async def _preferenze() -> dict[str, Any]:
    """`email` e `posta` dicono se gli avvisi possono davvero arrivare."""
    p = await db().get(BimAvvisoPreferenza, utente().id)
    return {"attivi": p is None or p.attivi, "email": utente().email if indirizzo_valido(utente().email) else None, "posta": config_ente(ente().smtp_json) is not None}


@bp.get("/avvisi/preferenze")
@B._voce("mostra")
async def leggi_preferenze():
    return await _preferenze()


@bp.put("/avvisi/preferenze")
@B._voce("mostra")  # riguarda solo chi la cambia
async def salva_preferenze():
    attivi = corpo(PreferenzeIn).attivi
    p = await db().get(BimAvvisoPreferenza, utente().id)
    if p is None:
        db().add(BimAvvisoPreferenza(user_id=utente().id, attivi=attivi))
    else:
        p.attivi = attivi
    await db().commit()
    return await _preferenze()


# --- revisione e approvazione ----------------------------------------------------------------------------------


def _per_tipo(livello: str):
    """La scheda dipende dal tipo di oggetto: Modelli per le versioni, Tavole per le serie, Gestione informativa per i piani."""
    return richiede_voce("bim", livello, scheda=lambda k: F.SCHEDE.get(k.get("tipo") or request.args.get("oggetto_tipo") or "versione", "modelli"))


def _amministratore() -> bool:
    return utente().ha_ruolo(Ruolo.ADMIN)


async def _approvazione_out(o: F.Oggetto, a: BimApprovazione | None, regola: bool, nomi: dict[str, str], usa: bool) -> dict[str, Any]:
    def persona(id_: str | None) -> dict[str, Any] | None:
        return {"id": id_, "nome": nomi.get(id_, "utente non più presente")} if id_ else None

    impedimenti = {z: F.impedimento(z, a, o, utente(), _amministratore(), regola) for z in F.AZIONI}
    stato = a.stato if a else F.IN_LAVORAZIONE
    return {"oggetto_tipo": o.tipo, "oggetto_id": o.id, "titolo": o.titolo, "sede_id": o.sede_id, "stato": stato, "nome_stato": F.NOMI[stato],
            "autore": o.autore, "verifica": persona(a.verifica_id) if a else None, "approva": persona(a.approva_id) if a else None,
            "verificata_il": B._iso(a.verificata_il) if a else None, "aggiornato_il": B._iso(a.aggiornato_il) if a else None,
            "azioni": [z for z, motivo in impedimenti.items() if motivo is None] if usa else [],
            # solo per i passaggi che lo stato ammetterebbe: agli altri non c'è niente da spiegare
            "impedimenti": {z: m for z, m in impedimenti.items() if m and stato in F.AZIONI[z][0]} if usa else {},
            "tocca_a_me": stato == F.IN_VERIFICA and usa and any(impedimenti[z] is None for z in ("verificata", "approva"))}  # fmt: skip


async def _oggetto(tipo: str, id_: str) -> F.Oggetto:
    if tipo not in F.TIPI or (o := (await F.oggetti(db(), ente_id(), tipo, [id_])).get(id_)) is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Oggetto da approvare non trovato")
    return o


async def _riga(o: F.Oggetto) -> BimApprovazione | None:
    return await db().scalar(select(BimApprovazione).where(BimApprovazione.oggetto_tipo == o.tipo, BimApprovazione.oggetto_id == o.id))


async def _intera(o: F.Oggetto) -> dict[str, Any]:
    a = await _riga(o)
    passi = (await db().scalars(select(BimApprovazionePasso).where(BimApprovazionePasso.approvazione_id == a.id)
                                .order_by(BimApprovazionePasso.id.desc()))).all() if a else []  # fmt: skip
    usa = await permesso(f"bim.{F.SCHEDE[o.tipo]}") == G.USA
    regola = (await impostazioni_ente(db(), ente_id()))["chi_carica_approva"]
    fuori = await _approvazione_out(o, a, regola, await _nomi({a.verifica_id, a.approva_id} if a else set(), "id"), usa)
    sede = (await B._righe(Sede, {o.sede_id} if o.sede_id else set())).get(o.sede_id)
    return {**fuori, "chi_carica_approva": regola, "sede": {"id": sede.id, "codice": sede.codice, "nome": sede.denominazione} if sede else None,
            "registro": [{k: B._iso(getattr(p, k)) for k in ("azione", "da", "a", "utente", "nota", "persone", "quando")} for p in passi]}  # fmt: skip


@bp.get("/approvazioni")
@_per_tipo("mostra")
async def elenco_approvazioni():
    """?oggetto_tipo=versione|serie, ?ids=…,… oppure (solo versioni) ?sede_id=: di ogni modello l'ultima versione e quelle che hanno già
    uno stato."""
    tipo = request.args.get("oggetto_tipo") or "versione"
    if tipo not in F.TIPI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"oggetto_tipo: {', '.join(F.TIPI)}")
    q = select(BimApprovazione).where(BimApprovazione.ente_id == ente_id(), BimApprovazione.oggetto_tipo == tipo)
    if chiesti := [x for x in (request.args.get("ids") or "").split(",") if x][:1000]:
        ids = set(chiesti)
    else:
        ids = set((await db().scalars(select(BimApprovazione.oggetto_id).where(BimApprovazione.ente_id == ente_id(), BimApprovazione.oggetto_tipo == tipo))).all())
        if tipo == "versione":
            ultime = select(BimVersione.id, BimVersione.modello_id).join(BimModello, BimModello.id == BimVersione.modello_id).where(
                BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None))  # fmt: skip
            ids |= set({m: i for i, m in (await db().execute(ultime.order_by(BimVersione.numero))).all()}.values())
    trovati = await F.oggetti(db(), ente_id(), tipo, ids)
    if (sede := request.args.get("sede_id", type=int)) is not None:
        trovati = {i: o for i, o in trovati.items() if o.sede_id == sede}
    righe = {a.oggetto_id: a for a in (await db().scalars(q.where(BimApprovazione.oggetto_id.in_(trovati)))).all()} if trovati else {}
    nomi = await _nomi({x for a in righe.values() for x in (a.verifica_id, a.approva_id)}, "id")
    regola = (await impostazioni_ente(db(), ente_id()))["chi_carica_approva"]
    usa = await permesso(f"bim.{F.SCHEDE[tipo]}") == G.USA
    fuori = [await _approvazione_out(o, righe.get(i), regola, nomi, usa) for i, o in trovati.items()]
    return sorted(fuori, key=lambda x: (not x["tocca_a_me"], x["titolo"].lower()))


class RegolaIn(BaseModel):
    chi_carica_approva: bool


@bp.get("/approvazioni/regola")
@B._voce("mostra")
async def leggi_regola():
    return {"chi_carica_approva": (await impostazioni_ente(db(), ente_id()))["chi_carica_approva"], "modificabile": _amministratore()}


@bp.put("/approvazioni/regola")
@B._voce("mostra")
async def cambia_regola():
    if not _amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La regola la cambia un amministratore")
    dati = corpo(RegolaIn).model_dump()
    riga = await db().get(BimImpostazioni, ente_id(), with_for_update=True)
    if riga is None:
        riga = BimImpostazioni(ente_id=ente_id(), dati={})
        db().add(riga)
    riga.dati, riga.modificato_da = {**(riga.dati or {}), **dati}, utente().username
    audit(db(), utente(), "bim_impostazioni", ente_id(), "MODIFICA", dati)
    await db().commit()
    return {**dati, "modificabile": True}


class PassaggioIn(BaseModel):
    azione: Literal[tuple(F.AZIONI)]
    nota: Annotated[Testo, Field(max_length=5000)] | None = None
    verifica_id: str | None = Field(default=None, max_length=36)
    approva_id: str | None = Field(default=None, max_length=36)


@bp.get("/approvazioni/<tipo>/<id_>")
@_per_tipo("mostra")
async def leggi_approvazione(tipo: str, id_: str):
    return await _intera(await _oggetto(tipo, id_))


@bp.post("/approvazioni/<tipo>/<id_>")
@_per_tipo("usa")
async def passaggio(tipo: str, id_: str):
    dati = corpo(PassaggioIn)
    o = await _oggetto(tipo, id_)
    if tipo == "piano" and dati.azione not in ("verificata", "approva", "respingi"):  # gli altri passaggi: solo sui contratti visibili
        from routers.bim_informativa import _informativa

        await _informativa(o.gruppo, scrivi=True)
    scelti: dict[str, User | None] = {"verifica": None, "approva": None}
    if dati.azione == "manda":
        for ruolo, scelto in (("verifica", dati.verifica_id), ("approva", dati.approva_id)):
            if not scelto:
                continue
            u = await F.utente_attivo(db(), ente_id(), scelto)
            if u is None or await G.permesso_utente(db(), u, f"bim.{F.SCHEDE[tipo]}") != G.USA:
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"La persona scelta per {'verificare' if ruolo == 'verifica' else 'approvare'} non ha il "
                                                                 "permesso «Usa» su questa scheda o non è più attiva")  # fmt: skip
            scelti[ruolo] = u
    a = await F.passa(db(), ente_id(), o, dati.azione, utente(), admin=_amministratore(), nota=dati.nota, **scelti)
    audit(db(), utente(), "bim_approvazione", a.id, dati.azione.upper(), {"tipo": tipo, "oggetto": o.id, "titolo": o.titolo, "stato": a.stato, "nota": dati.nota})
    await db().commit()
    return await _intera(o)
