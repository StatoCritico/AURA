"""Amministrazione → Riservatezza (AURA, progettazione/aura_riservatezza.md).

- modalità del controllo delle uscite dell'ente (rigida, bilanciata, aperta): la legge chi ha la
  scheda, la cambia solo l'amministratore (ADMIN), con la riga nell'audit;
- stato dei modelli interno ed esterno (sola lettura: la configurazione resta nel .env);
- ultime righe del registro delle uscite (mai il contenuto), con filtri semplici;
- prova del riconoscitore su un testo scritto dall'amministratore (nulla si salva);
- pseudonimizzazione degli invii al modello esterno (C4): interruttore dell'ente (solo ADMIN, con
  la riga nell'audit) e prova «testo → testo pseudonimizzato» (nulla si salva).

Permessi: scheda `amministrazione.riservatezza` («Mostra» per leggere); modalità e
pseudonimizzazione solo ADMIN.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from http import HTTPStatus
from typing import Literal

from flask import Blueprint
from pydantic import BaseModel, Field
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import amministratore_ente, audit, db, ente_id, impostazioni, utente
from web import corpo, parametri
from common import riservatezza as R
from common.models import Ruolo
from common.llm import BASE_URL_PREDEFINITI, MODELLI_PREDEFINITI, PROVIDER_ESTERNI
from common.riservatezza.modelli import RiservatezzaEnte, UscitaRegistrata

bp = Blueprint("riservatezza", __name__, url_prefix="/api/v1/riservatezza")

puo_vedere = richiede_voce("amministrazione.riservatezza", "mostra")


class ModalitaIn(BaseModel):
    modalita: Literal["rigida", "bilanciata", "aperta"]


class FiltriUscite(BaseModel):
    esito: Literal["consenti", "chiedi", "blocca", "confermato"] | None = None
    tipo: Literal["LLM", "MCP", "HTTP"] | None = None
    giorni: int = Field(30, ge=1, le=3660)
    limite: int = Field(100, ge=1, le=10_000)


class ProvaIn(BaseModel):
    testo: str = Field(min_length=1, max_length=20_000)


class PseudonimiIn(BaseModel):
    attiva: bool | None  # None: torna alla predefinita (RISERVATEZZA_PSEUDONIMI)


class ProvaPseudonimiIn(BaseModel):
    testo: str = Field(min_length=1, max_length=20_000)
    nomi: list[str] = Field(default_factory=list, max_length=100)  # nomi di persona noti, facoltativi


def _host(url: str | None) -> str | None:
    from urllib.parse import urlsplit

    return urlsplit(url).hostname if url else None


def _modelli() -> dict:
    """Modelli configurati (provider, modello, host): mai le chiavi."""
    s = impostazioni()
    principale = {
        "configurato": True, "provider": s.llm_provider,
        "modello": s.llm_model or MODELLI_PREDEFINITI.get(s.llm_provider), "variabili": "LLM_*",
        "host": _host(s.llm_base_url or BASE_URL_PREDEFINITI.get(s.llm_provider)),
    }  # fmt: skip
    esterno = {"configurato": False}
    if s.llm_esterno_provider:
        esterno = {
            "configurato": True, "provider": s.llm_esterno_provider, "variabili": "LLM_ESTERNO_*",
            "modello": s.llm_esterno_model or MODELLI_PREDEFINITI.get(s.llm_esterno_provider),
            "host": _host(s.llm_esterno_base_url or BASE_URL_PREDEFINITI.get(s.llm_esterno_provider)),
        }  # fmt: skip
    if s.llm_provider in PROVIDER_ESTERNI:
        return {"interno": {"configurato": False}, "esterno": principale,
                "nota": "L'unico modello è esterno: i contenuti riservati non vengono inviati."}  # fmt: skip
    nota = ("Due modelli: i contenuti riservati vanno solo a quello interno." if esterno["configurato"]
            else "Solo il modello interno: nessun contenuto va a un modello esterno.")  # fmt: skip
    return {"interno": principale, "esterno": esterno, "nota": nota}


def _vista_uscita(u: UscitaRegistrata) -> dict:
    return {
        "id": u.id, "data": u.created_at.isoformat() if u.created_at else None, "utente": u.utente, "tipo": u.tipo,
        "destinazione": u.destinazione, "contesto": u.contesto, "livello": u.livello, "modalita": u.modalita,
        "categorie": u.categorie or [], "esito": u.esito, "motivo": u.motivo,
    }  # fmt: skip


@bp.get("")
@puo_vedere
async def stato():
    return await _stato()


async def _stato() -> dict:
    riga = await db().get(RiservatezzaEnte, ente_id())
    s = impostazioni()
    scelta = riga is not None and riga.modalita is not None
    pseudonimi_ente = riga.pseudonimi if riga is not None else None
    return {
        "modalita": R.piu_rigida(riga.modalita if scelta else s.riservatezza_modalita),
        "scelta_dall_ente": scelta,
        "predefinita": s.riservatezza_modalita,
        "modificata_da": riga.modificata_da if riga else None,
        "modificata_il": riga.updated_at.isoformat() if riga and riga.updated_at else None,
        "modalita_possibili": [{"codice": m, "descrizione": R.DESCRIZIONE_MODALITA[m]} for m in R.MODALITA],
        "modelli": _modelli(),
        "conservazione_mesi": s.riservatezza_conservazione_mesi,
        "pseudonimi": {
            "attiva": s.riservatezza_pseudonimi if pseudonimi_ente is None else pseudonimi_ente,
            "scelta_dall_ente": pseudonimi_ente is not None,
            "predefinita": s.riservatezza_pseudonimi,
            "con_modello": s.riservatezza_pseudonimi_modello,
            # senza modello esterno nessun testo esce: l'interruttore non ha effetto
            "con_effetto": bool(s.llm_esterno_provider) or s.llm_provider in PROVIDER_ESTERNI,
        },
        "puo_modificare": utente().ha_ruolo(Ruolo.ADMIN),
    }


@bp.put("/modalita")
@amministratore_ente
async def cambia_modalita():
    dati = corpo(ModalitaIn)
    sessione = db()
    riga = await sessione.get(RiservatezzaEnte, ente_id())
    prima = riga.modalita if riga else None
    if riga is None:
        riga = RiservatezzaEnte(ente_id=ente_id(), modalita=dati.modalita)
        sessione.add(riga)
    riga.modalita = dati.modalita
    riga.modificata_da = utente().username
    audit(sessione, utente(), "riservatezza", ente_id(), "MODALITA", {"prima": prima, "dopo": dati.modalita})
    await sessione.commit()
    await sessione.refresh(riga)  # updated_at è calcolato dal database
    return await _stato()


@bp.put("/pseudonimi")
@amministratore_ente
async def cambia_pseudonimi():
    dati = corpo(PseudonimiIn)
    sessione = db()
    riga = await sessione.get(RiservatezzaEnte, ente_id())
    prima = riga.pseudonimi if riga else None
    if riga is None:
        riga = RiservatezzaEnte(ente_id=ente_id(), modalita=None)
        sessione.add(riga)
    riga.pseudonimi = dati.attiva
    riga.modificata_da = utente().username
    audit(sessione, utente(), "riservatezza", ente_id(), "PSEUDONIMI", {"prima": prima, "dopo": dati.attiva})
    await sessione.commit()
    await sessione.refresh(riga)
    return await _stato()


@bp.get("/uscite")
@puo_vedere
async def uscite():
    f = parametri(FiltriUscite)
    dal = datetime.combine(date.today() - timedelta(days=f.giorni - 1), datetime.min.time())
    q = select(UscitaRegistrata).where(UscitaRegistrata.ente_id == ente_id(), UscitaRegistrata.created_at >= dal)
    if f.esito:
        q = q.where(UscitaRegistrata.esito == f.esito)
    if f.tipo:
        q = q.where(UscitaRegistrata.tipo == f.tipo)
    righe = (await db().scalars(q.order_by(UscitaRegistrata.created_at.desc(), UscitaRegistrata.id.desc())
                                .limit(f.limite))).all()  # fmt: skip
    return {"uscite": [_vista_uscita(u) for u in righe]}


@bp.post("/prova")
@puo_vedere
async def prova():
    """Cosa trova il riconoscitore nel testo e cosa deciderebbe ogni modalità (nulla si salva)."""
    testo = corpo(ProvaIn).testo
    ril = R.rileva(testo)
    return {
        "rilevamenti": [{"categoria": r.categoria, "forza": r.forza, "testo": r.testo, "inizio": r.inizio,
                         "fine": r.fine} for r in ril],  # fmt: skip
        "livello": R.livello_da_rilevamenti(ril),
        "oscurato": R.oscura(testo),
        "decisioni": {m: dict(zip(("esito", "motivo"), R.valuta(ril, m))) for m in R.MODALITA},
    }


@bp.post("/prova-pseudonimi")
@puo_vedere
async def prova_pseudonimi():
    """Il testo come lo riceverebbe il modello esterno, con i segnaposto (nulla si salva, nulla si invia).
    Usa il riconoscitore e i nomi indicati; il modello interno (RISERVATEZZA_PSEUDONIMI_MODELLO) qui
    non si chiama."""
    dati = corpo(ProvaPseudonimiIn)
    testo, tabella = R.pseudonimizza(dati.testo, rilevamenti_extra=[n for n in dati.nomi if n.strip()])
    return {
        "pseudonimizzato": testo,
        # a chi ha scritto il testo si mostrano anche i valori: restano nella risposta, non si salvano
        "segnaposto": [{"segnaposto": s, "valore": v} for s, v in tabella.coppie()],
        "categorie": tabella.categorie(),
    }
