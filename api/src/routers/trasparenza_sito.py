"""AURA – Trasparenza → Obblighi e Contratti pubblicati (22/12/2026): registro degli obblighi di pubblicazione con le
scadenze e l'esito del controllo delle pagine del sito, confronto dei CIG dei contratti con quelli pubblicati.

La lettura del sito la fa il worker (worker/src/trasparenza_sito.py), di notte o quando si preme «Controlla ora»: qui
si registra la richiesta. Calcoli in common/trasparenza_sito, nessuna IA. AURA non pubblica: prepara il file.
"""

from __future__ import annotations

import asyncio
import io
import re
from datetime import date, datetime
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import delete, func, or_, select, update

from auth.gruppi import richiede_voce
from common import rete
from common.models import Modulo
from common.nocobase.modelli import Contratto
from common.trasparenza_sito import confronto as C
from common.trasparenza_sito import obblighi as O
from common.trasparenza_sito.modelli import FREQUENZE, TABELLE_CONTRATTI, Esclusione, Obbligo, Pubblicato
from deps import audit, db, db_nocobase, ente_id, richiede_ente_nocobase, utente
from web import ErroreApi, allegato

bp = Blueprint("trasparenza_sito", __name__, url_prefix="/api/v1/trasparenza-sito")
OBBLIGHI, CONTRATTI = "trasparenza.obblighi", "trasparenza.contratti"

_TESTI = {"titolo": 200, "norma": 255, "responsabile": 150, "responsabile_email": 255, "url": 1000, "url_portale": 1000,
          "filtro": 200, "note": 5000}  # fmt: skip
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _iso(v):
    return v.isoformat() if v is not None else None


def _errore(testo: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, testo)


def _obbligo(o: Obbligo) -> dict[str, Any]:
    s = O.situazione(o)
    return {
        "id": o.id, "codice": o.codice, "titolo": o.titolo, "norma": o.norma, "frequenza": o.frequenza,
        "responsabile": o.responsabile, "responsabile_email": o.responsabile_email, "url": o.url,
        "url_portale": o.url_portale, "filtro": o.filtro, "tabella": o.tabella, "ultima_manuale": _iso(o.ultima_manuale),
        "note": o.note, "attivo": o.attivo, "controllo": o.controllo, "controllo_portale": o.controllo_portale,
        "controllato_il": _iso(o.controllato_il), "in_attesa": o.richiesto_il is not None,
        "stato": s.stato, "ultima": _iso(s.ultima), "scadenza": _iso(s.scadenza), "giorni": s.giorni,
    }  # fmt: skip


async def _trova(id_: int) -> Obbligo:
    o = await db().get(Obbligo, id_)
    if o is None or o.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Obbligo non trovato")
    return o


async def _valida(dati: dict[str, Any]) -> dict[str, Any]:
    valori: dict[str, Any] = {}
    for campo, massimo in _TESTI.items():
        if campo in dati:
            v = str(dati[campo] or "").strip()
            if len(v) > massimo:
                raise _errore(f"{campo}: al massimo {massimo} caratteri")
            valori[campo] = v or None
    if "titolo" in valori and not valori["titolo"]:
        raise _errore("Il titolo è obbligatorio")
    if valori.get("responsabile_email") and not _EMAIL.match(valori["responsabile_email"]):
        raise _errore("L'e-mail del responsabile non è valida")
    for campo in ("url", "url_portale"):
        if valori.get(campo) and (motivo := await asyncio.to_thread(rete.motivo_rifiuto, valori[campo])):
            raise _errore(motivo)
    if "frequenza" in dati:
        if dati["frequenza"] not in FREQUENZE:
            raise _errore("Frequenza: " + ", ".join(FREQUENZE))
        valori["frequenza"] = dati["frequenza"]
    if "tabella" in dati:
        if dati["tabella"] not in (None, "", *TABELLE_CONTRATTI):
            raise _errore("Elenco di contratti sconosciuto")
        valori["tabella"] = dati["tabella"] or None
    if "ultima_manuale" in dati:
        try:
            valori["ultima_manuale"] = date.fromisoformat(dati["ultima_manuale"]) if dati["ultima_manuale"] else None
        except (TypeError, ValueError) as e:
            raise _errore("Data dell'ultima pubblicazione non valida") from e
        if valori["ultima_manuale"] and valori["ultima_manuale"] > date.today():
            raise _errore("La data dell'ultima pubblicazione è nel futuro")
    if "attivo" in dati:
        valori["attivo"] = bool(dati["attivo"])
    return valori


@bp.get("/obblighi")
@richiede_voce(OBBLIGHI, "mostra", modulo=Modulo.TRASPARENZA)
async def elenco():
    if await O.assicura(db(), ente_id()):
        await db().commit()
    q = select(Obbligo).where(Obbligo.ente_id == ente_id()).order_by(Obbligo.ordine, Obbligo.id)
    return {"obblighi": [_obbligo(o) for o in (await db().scalars(q)).all()], "frequenze": list(FREQUENZE),
            "tabelle": list(TABELLE_CONTRATTI)}  # fmt: skip


@bp.post("/obblighi")
@richiede_voce(OBBLIGHI, "usa", modulo=Modulo.TRASPARENZA)
async def aggiungi():
    valori = await _valida(request.get_json(silent=True) or {})
    if not valori.get("titolo"):
        raise _errore("Il titolo è obbligatorio")
    base = re.sub(r"[^a-z0-9]+", "_", valori["titolo"].lower()).strip("_")[:30] or "obbligo"
    usati = set((await db().scalars(select(Obbligo.codice).where(Obbligo.ente_id == ente_id()))).all())
    codice = next(c for c in (base, *(f"{base}_{n}" for n in range(2, 10_000))) if c not in usati)
    ordine = (await db().scalar(select(func.max(Obbligo.ordine)).where(Obbligo.ente_id == ente_id())) or 0) + 10
    o = Obbligo(ente_id=ente_id(), codice=codice, ordine=ordine, **valori)
    db().add(o)
    await db().flush()
    audit(db(), utente(), "tr_obblighi", o.id, "crea", {"titolo": o.titolo})
    await db().commit()
    return _obbligo(o), HTTPStatus.CREATED


@bp.put("/obblighi/<int:id_>")
@richiede_voce(OBBLIGHI, "usa", modulo=Modulo.TRASPARENZA)
async def modifica(id_: int):
    o = await _trova(id_)
    valori = await _valida(request.get_json(silent=True) or {})
    cambiati = {k: v for k, v in valori.items() if getattr(o, k) != v}
    for k, v in cambiati.items():
        setattr(o, k, v)
    if cambiati.keys() & {"url", "url_portale", "filtro", "tabella"}:
        # l'esito di prima riguarda un'altra pagina: si rilegge
        o.controllo = o.controllo_portale = o.controllato_il = None
        await db().execute(delete(Pubblicato).where(Pubblicato.obbligo_id == o.id))
        o.richiesto_il = datetime.now() if o.url or o.url_portale else None
    if cambiati:
        audit(db(), utente(), "tr_obblighi", o.id, "modifica", {"campi": sorted(cambiati)})
        await db().commit()
    return _obbligo(o)


@bp.post("/controlla")
@richiede_voce(OBBLIGHI, "usa", modulo=Modulo.TRASPARENZA)
async def controlla():
    """Chiede al worker di rileggere le pagine: un obbligo (`id`) o tutti."""
    id_ = (request.get_json(silent=True) or {}).get("id")
    q = update(Obbligo).where(Obbligo.ente_id == ente_id(), Obbligo.attivo.is_(True),
                              Obbligo.url.is_not(None) | Obbligo.url_portale.is_not(None))  # fmt: skip
    if id_ is not None:
        q = q.where(Obbligo.id == (await _trova(int(id_))).id)
    n = (await db().execute(q.values(richiesto_il=datetime.now()))).rowcount
    if not n:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nessuna pagina da controllare: scrivi prima l'indirizzo")
    await db().commit()
    return {"richiesti": n}


# --- contratti pubblicati ----------------------------------------------------------------------


def _anno_dal() -> int:
    try:
        return max(2000, min(2099, int(request.args.get("anno_dal", C.ANNO_DAL))))
    except ValueError as e:
        raise _errore("anno_dal: un anno, per esempio 2024") from e


async def _elenchi() -> list[dict[str, Any]]:
    q = select(Obbligo).where(Obbligo.ente_id == ente_id(), Obbligo.attivo.is_(True), Obbligo.tabella.is_not(None))
    return [{"titolo": o.titolo, "tabella": o.tabella, "configurato": bool(o.url), "in_attesa": o.richiesto_il is not None,
             "controllato_il": _iso(o.controllato_il), "controllo": o.controllo}
            for o in (await db().scalars(q.order_by(Obbligo.ordine))).all()]  # fmt: skip


@bp.get("/contratti")
@richiede_voce(CONTRATTI, "mostra", modulo=Modulo.TRASPARENZA)
async def contratti():
    richiede_ente_nocobase()
    if await O.assicura(db(), ente_id()):
        await db().commit()
    esito = await C.leggi(db(), db_nocobase(), ente_id(), _anno_dal())
    esito.pop("noti")
    esito["conteggi"]["righe_da_controllare"] = len(esito["righe_da_controllare"])
    esito["righe_da_controllare"] = esito["righe_da_controllare"][:500]
    return {**esito, "anno_dal": _anno_dal(), "elenchi": await _elenchi()}


@bp.get("/contratti/sito")
@richiede_voce(CONTRATTI, "mostra", modulo=Modulo.TRASPARENZA)
async def cerca_sito():
    """Ricerca nelle righe pubblicate (di tutti gli uffici) per CIG o parole dell'oggetto; al massimo 200."""
    richiede_ente_nocobase()
    obblighi = {o.id: o for o in (await db().scalars(select(Obbligo).where(
        Obbligo.ente_id == ente_id(), Obbligo.attivo.is_(True), Obbligo.tabella.is_not(None)))).all()}  # fmt: skip
    q = select(Pubblicato).where(Pubblicato.ente_id == ente_id(), Pubblicato.obbligo_id.in_(list(obblighi)))
    for parola in (request.args.get("q") or "").split()[:8]:
        simile = "%" + parola.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(or_(Pubblicato.oggetto.like(simile, escape="\\"), Pubblicato.cig.like(simile, escape="\\")))
    totale = await db().scalar(select(func.count()).select_from(q.subquery()))
    righe = (await db().scalars(q.order_by(Pubblicato.data.desc(), Pubblicato.id.desc()).limit(200))).all()
    return {"totale": totale, "righe": [C.riga_sito(p, obblighi) for p in righe]}


@bp.get("/contratti/da-pubblicare.xlsx")
@richiede_voce(CONTRATTI, "usa", modulo=Modulo.TRASPARENZA)
async def esporta():
    """Contratti da verificare con le colonne del portale di pubblicazione (Excel), una riga per CIG."""
    import openpyxl
    from openpyxl.styles import Alignment, Font

    richiede_ente_nocobase()
    esito = await C.leggi(db(), db_nocobase(), ente_id(), _anno_dal())
    cartella = openpyxl.Workbook()
    foglio = cartella.active
    foglio.title = "Da pubblicare"
    foglio.append(C.COLONNE_PORTALE)
    for i, riga in enumerate(C.righe_portale(esito["da_verificare"]), 2):
        for j, valore in enumerate(riga, 1):
            cella = foglio.cell(i, j, valore or None)
            cella.alignment = Alignment(wrap_text=True, vertical="top")
            if valore:
                cella.data_type = "s"  # testo anche se inizia con «=»
    for cella in foglio[1]:
        cella.font = Font(bold=True)
    for colonna, larghezza in zip("ABCDEF", (24, 80, 14, 34, 40, 60), strict=True):
        foglio.column_dimensions[colonna].width = larghezza
    foglio.freeze_panes = "A2"
    uscita = io.BytesIO()
    cartella.save(uscita)
    nome = f"contratti_da_pubblicare_{date.today().isoformat()}.xlsx"
    return allegato(uscita.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", nome)


@bp.put("/contratti/<int:contratto_id>/esclusione")
@richiede_voce(CONTRATTI, "usa", modulo=Modulo.TRASPARENZA)
async def escludi(contratto_id: int):
    richiede_ente_nocobase()
    motivo = str((request.get_json(silent=True) or {}).get("motivo") or "").strip()
    if not motivo or len(motivo) > 255:
        raise _errore("Scrivi il motivo (al massimo 255 caratteri)")
    c = await db_nocobase().get(Contratto, contratto_id)
    if c is None or c.valido_al is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    e = await db().scalar(select(Esclusione).where(Esclusione.ente_id == ente_id(), Esclusione.contratto_id == contratto_id))
    if e is None:
        e = Esclusione(ente_id=ente_id(), contratto_id=contratto_id, motivo=motivo)
        db().add(e)
    e.motivo, e.utente = motivo, (utente().nome_completo or utente().username)[:150]
    audit(db(), utente(), "tr_esclusioni", contratto_id, "escludi", {"motivo": motivo})
    await db().commit()
    return {"ok": True}


@bp.delete("/contratti/<int:contratto_id>/esclusione")
@richiede_voce(CONTRATTI, "usa", modulo=Modulo.TRASPARENZA)
async def riammetti(contratto_id: int):
    await db().execute(delete(Esclusione).where(Esclusione.ente_id == ente_id(), Esclusione.contratto_id == contratto_id))
    audit(db(), utente(), "tr_esclusioni", contratto_id, "riammetti")
    await db().commit()
    return "", HTTPStatus.NO_CONTENT
