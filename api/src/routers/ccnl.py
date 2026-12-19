"""Contratti collettivi nazionali di lavoro (CCNL) dell'Archivio del CNEL e proposte di AURA (20/12/2026,
common/ccnl/).

- `GET /settori`: macrosettori del CNEL (lettera iniziale del codice) con i conteggi;
- `GET /elenco?settore=F&tutti=`: CCNL di un macrosettore (di predefinito i soli vigenti per i
  dipendenti; `tutti=1` anche confluiti, cessati, dirigenti, accordi economici);
- `GET /cerca?q=&natura=&tutti=`: per codice o parole del titolo;
- `GET /<codice>`: dettaglio (firmatari, confederazioni, attività ATECO collegate); `NA` = non applicabile;
- `POST /suggerisci {testo, natura, cpv, contesto, limite, modello}`: 4-5 proposte con il motivo
  (`modello`: riordino con l'LLM di AURA, facoltativo);
- amministrazione (Archivi → Aggiornamenti): `GET /stato`, `POST /aggiorna` (scaricamento dal CNEL,
  eseguito dal worker entro un minuto), `POST /importa` (uno, due o tre file Excel del CNEL caricati).

Permessi: le letture e le proposte chiedono «Mostra» sulla voce Contratti (le usano il modulo RUP e la
presa in carico degli affidamenti); stato, aggiornamento e importazione la scheda Archivi → Aggiornamenti
(«Mostra» per lo stato, «Usa» per avviare), come le altre fonti.
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from flask import Blueprint, request
from pydantic import BaseModel, Field

from common import ccnl as C
from common.ccnl import aggiornamento as A
from common.ccnl import settori as S
from common.ccnl import testo as T
from common.ccnl.elenco import Elenco, Voce, elenco
from deps import amministratore_ente, audit, autenticato, db, risorse, utente
from web import ErroreApi, corpo, parametri

try:  # matrice dei permessi per voce del menu (agente amministrazione)
    from auth.gruppi import richiede_voce as _richiede_voce
except ImportError:  # pragma: no cover - modulo sempre presente dopo l'unione delle aree
    _richiede_voce = None

bp = Blueprint("ccnl", __name__, url_prefix="/api/v1/ccnl")
log = logging.getLogger("atti_api.ccnl")


def _con_voce(voce: str, livello: str, scheda: str | None = None, ripiego=None):
    def decoratore(vista):
        if _richiede_voce is None:
            return (ripiego or autenticato(modulo=None))(vista)
        return _richiede_voce(voce, livello, scheda=(lambda _k: scheda) if scheda else None)(vista)

    return decoratore


lettura = _con_voce("contratti", "mostra")
stato_fonte = _con_voce("archivi", "mostra", ripiego=amministratore_ente)
amministra = _con_voce("archivi", "usa", "aggiornamenti", ripiego=amministratore_ente)

MAX_FILE = 30 * 1024 * 1024


class ElencoIn(BaseModel):
    settore: str = Field(min_length=1, max_length=1)
    tutti: bool = False


class CercaIn(BaseModel):
    q: str = Field("", max_length=200)
    natura: str | None = None
    tutti: bool = False
    limite: int = Field(30, ge=1, le=200)


class SuggerisciIn(BaseModel):
    testo: str = Field("", max_length=20000)
    natura: str | None = None
    cpv: list[str] | str | None = None
    contesto: str | None = Field(None, max_length=200000)
    limite: int = Field(5, ge=1, le=10)
    modello: bool = False


def _ordine(v: Voce) -> tuple:
    return (not v.proponibile, not v.di_settore, not v.principale, -(v.dipendenti or 0), v.codice)


def _vista(v: Voce, el: Elenco | None = None, completo: bool = False) -> dict:
    return v.come_dict(el, completo=completo)


def _natura(natura: str | None) -> str | None:
    if natura in (None, ""):
        return None
    if natura not in S.NATURE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Natura non prevista: {natura}")
    return natura


def _info(el: Elenco) -> dict:
    return {"versione": el.versione, "fonte": el.fonte, "attribuzione": A.ATTRIBUZIONE}


@bp.get("/settori")
@lettura
async def settori():
    el = await elenco(db())
    conteggi: dict[str, list[int]] = {}
    for v in el.voci.values():
        c = conteggi.setdefault(v.macrosettore, [0, 0])
        c[1] += 1
        if v.proponibile:
            c[0] += 1
    return {
        "settori": [{"lettera": k, "nome": S.MACROSETTORI.get(k, k), "vigenti": n[0], "tutti": n[1]}
                    for k, n in sorted(conteggi.items())],
        **_info(el),
    }  # fmt: skip


@bp.get("/elenco")
@lettura
async def elenco_settore():
    p = parametri(ElencoIn)
    el = await elenco(db())
    voci = [v for v in el.voci.values() if v.macrosettore == p.settore.upper() and (p.tutti or v.proponibile)]
    voci.sort(key=_ordine)
    return {"contratti": [_vista(v) for v in voci], "settore": S.MACROSETTORI.get(p.settore.upper(), p.settore), **_info(el)}


def cerca_voci(el: Elenco, q: str, natura: str | None, tutti: bool, limite: int) -> list[Voce]:
    """Per codice (esatto o iniziale) e per parole del titolo e dei firmatari; con la natura, prima i CCNL
    delle attività tipiche di quella natura."""
    q = q.strip()
    ammessi = [v for v in el.voci.values() if tutti or v.proponibile]
    if not q:
        return sorted(ammessi, key=_ordine)[:limite]
    codice = q.upper()
    esatti = [v for v in ammessi if v.codice == codice]
    iniziali = [v for v in ammessi if v.codice.startswith(codice) and v.codice != codice] if len(codice) <= 4 else []
    rad = T.radici(q)
    divisioni = S.regole().natura.get(natura or "", {})
    punteggi = []
    if rad:
        for v in ammessi:
            titolo = T.radici(f"{v.titolo} {v.firmatari_datoriali or ''} {v.firmatari_sindacali or ''}")
            trovate = sum(1 for r in rad if any(t == r or (len(r) >= 4 and t.startswith(r)) for t in titolo))
            if trovate:
                p = trovate / len(rad) + (0.3 if any(d in divisioni for d in v.divisioni) else 0)
                punteggi.append((p, v))
    punteggi.sort(key=lambda x: (-x[0], _ordine(x[1])))
    uscita: dict[str, Voce] = {}
    for v in [*esatti, *iniziali, *(v for _, v in punteggi)]:
        uscita.setdefault(v.codice, v)
    return list(uscita.values())[:limite]


@bp.get("/cerca")
@lettura
async def cerca():
    p = parametri(CercaIn)
    natura = _natura(p.natura)
    el = await elenco(db())
    return {"contratti": [_vista(v) for v in cerca_voci(el, p.q, natura, p.tutti, p.limite)], **_info(el)}


@bp.post("/suggerisci")
@lettura
async def suggerisci():
    dati = corpo(SuggerisciIn)
    natura = _natura(dati.natura)
    if not (dati.testo or "").strip() and not (dati.contesto or "").strip() and not dati.cpv and not natura:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare almeno l'oggetto, la natura, un CPV o il preventivo")
    llm = risorse().llm if dati.modello else None
    proposte = await C.suggerisci(dati.testo, natura, dati.cpv, dati.limite, db(), contesto=dati.contesto, llm=llm)
    el = await elenco(db())
    return {"proposte": [s.come_dict() for s in proposte], **_info(el)}


@bp.get("/stato")
@stato_fonte
async def stato():
    return await A.stato(db())


@bp.post("/aggiorna")
@amministra
async def aggiorna():
    """«Aggiorna ora»: lo scaricamento dal CNEL lo esegue il worker entro un minuto."""
    sessione = db()
    a = await A.richiedi(sessione, "cnel", utente().username)
    audit(sessione, utente(), "ccnl", str(a.id), "AGGIORNAMENTO_RICHIESTO", {"fonte": "cnel"})
    await sessione.commit()
    return {"id": a.id, "stato": a.stato, "messaggio": "Scaricamento dal CNEL in coda: il worker lo esegue entro un minuto"}, \
        HTTPStatus.ACCEPTED


@bp.post("/importa")
@amministra
async def importa():
    """Uno, due o tre file Excel scaricati dal sito del CNEL (campo `file`, anche ripetuto)."""
    files = request.files.getlist("file")
    if not files:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun file nel campo 'file'")
    fonte = A.Fonte()
    try:
        for f in files[:3]:
            dati = f.read(MAX_FILE + 1)
            if len(dati) > MAX_FILE:
                raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"{f.filename}: file troppo grande")
            A.leggi_file(f.filename or "ccnl.xlsx", dati, fonte)
    except A.ErroreFonte as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    sessione = db()
    a = await A.richiedi(sessione, "file", utente().username, ", ".join(fonte.file)[:255])
    audit(sessione, utente(), "ccnl", str(a.id), "IMPORTAZIONE", {"file": fonte.file, "tipi": fonte.tipi})
    await sessione.commit()
    a = await A.esegui(risorse().sessionmaker, a.id, fonte=fonte)
    if a.stato != "fatto":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, a.messaggio or "Importazione non riuscita")
    return await A.stato(db()), HTTPStatus.CREATED


@bp.get("/<codice>")
@lettura
async def dettaglio(codice: str):
    if codice.upper() == S.NON_APPLICABILE:
        return {"codice": S.NON_APPLICABILE, "titolo": S.ETICHETTA_NON_APPLICABILE, "non_applicabile": True}
    el = await elenco(db())
    v = el.voce(codice)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"CCNL {codice} non presente nell'archivio del CNEL caricato in AURA")
    return {**_vista(v, el, completo=True), **_info(el)}
