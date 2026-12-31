"""AURA – Subappalti (31/12/2026, progettazione/aura_subappalti.md): istanze con i giorni rimasti, somme, controlli, documenti ricevuti, lettere, imprese da
proporre nei certificati di pagamento.

Il registro si legge e si scrive con la griglia di Patrimonio (/api/v1/patrimonio/subappalti). Qui i calcoli (common/subappalti), senza IA."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from typing import Any

from flask import Blueprint
from pydantic import BaseModel
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import db, db_dati, ente_id, richiede_ente_dati, utente
from routers.bozze import BozzaNuova, crea_bozza, redattore_atti
from routers.rapporti import rapporto
from web import ErroreApi, corpo
from common import gruppi as G
from common.dati_ente import scrittura
from common.models import ModelloAtto
from common.patrimonio.tabelle import serializza
from common.subappalti import analisi as A
from common.subappalti import documenti as D
from common.subappalti.modelli import SCHEDA, DocumentoRicevuto

bp = Blueprint("subappalti", __name__, url_prefix="/api/v1/subappalti")
_mostra, _usa = richiede_voce(SCHEDA, G.MOSTRA), richiede_voce(SCHEDA, G.USA)


async def _dati(contratti: list[int] | None = None) -> A.Dati:
    richiede_ente_dati()
    return await A.leggi(db_dati(), contratti=contratti)


@bp.get("/istanze")
@_mostra
async def istanze():
    """Istanze da istruire con il termine di legge e i giorni rimasti."""
    righe = A.istanze(await _dati())
    passate = sum(1 for r in righe if r["giorni"] is not None and r["giorni"] < 0)
    return await rapporto("subappalti_istanze", SCHEDA, [
        ("scadenza", "Rispondere entro", "data"), ("giorni", "Giorni", "numero"), ("contratto", "Contratto", "testo"), ("impresa", "Impresa", "testo"),
        ("importo", "Importo", "euro"), ("data_istanza", "Istanza", "data"), ("esito", "Stato del termine", "testo"), ("manca", "Documenti che mancano", "testo"),
        ("nota", "Come è calcolato", "testo")], righe,
        f"Da istruire: {len(righe)}, con il termine passato: {passate}. Senza risposta nel termine vale il silenzio-assenso.")  # fmt: skip


@bp.get("/somme")
@_mostra
async def somme():
    """Importi autorizzati per contratto e categoria, con la quota sul contratto e quella delle piccole e medie imprese."""
    righe = A.somme(await _dati())
    return await rapporto("subappalti_somme", SCHEDA, [
        ("contratto", "Contratto", "testo"), ("voce", "Voce", "testo"), ("numero", "Numero", "numero"), ("importo", "Importo", "euro"),
        ("contratto_importo", "Importo del contratto", "euro"), ("quota", "Quota del contratto", "percento"), ("pmi", "A piccole e medie imprese", "euro"),
        ("pmi_quota", "Quota PMI", "percento"), ("nota", "Note", "testo")], righe,
        "Solo autorizzati, comunicati e conclusi. La quota PMI è sul totale della riga: il 20% di legge (c. 2) si misura sulle prestazioni subappaltabili.")  # fmt: skip


@bp.get("/controlli")
@_mostra
async def controlli():
    """Documenti che mancano prima del pagamento, termini passati, dati che non tornano."""
    righe = A.controlli(await _dati())
    return await rapporto("subappalti_controlli", SCHEDA, [
        ("gravita", "Gravità", "testo"), ("controllo", "Controllo", "testo"), ("contratto", "Contratto", "testo"), ("impresa", "Impresa", "testo"),
        ("dettaglio", "Che cosa risulta", "testo")], righe,
        f"Segnalazioni: {len(righe)}, gravi: {sum(1 for r in righe if r['gravita'] == 'alta')}. AURA non cambia nulla.")  # fmt: skip


@bp.get("/pagamenti/<int:contratto_id>")
@_mostra
async def pagamenti(contratto_id: int):
    """Imprese da pagare direttamente per il contratto: le propone la finestra del certificato di pagamento."""
    return {"imprese": [{**x, "importo_autorizzato": serializza(x["importo_autorizzato"])} for x in A.pagamenti(await _dati([contratto_id]), contratto_id)]}


# --------------------------------------------------------------------------- documenti ricevuti

def _trova(d: A.Dati, id_: int) -> Any:
    s = next((x for x in d.righe if x.id == id_), None)
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Subappalto non trovato")
    return s


@bp.get("/<int:id_>/documenti")
@_mostra
async def documenti(id_: int):
    """Elenco da spuntare: i documenti che servono per questa riga e quelli già ricevuti, più il termine e le lettere che si possono preparare."""
    d = await _dati()
    s, ricevuti = _trova(d, id_), d.documenti.get(id_, {})
    ci_sono = await _modelli()
    return {
        "impresa": s.impresa, "contratto": d.nome(s), "termine": {k: serializza(v) for k, v in A.termine(s, d.contratto(s), d.oggi).items()},
        "documenti": [{"tipo_id": t.id, "nome": t.nome, "momento": t.momento, "obbligatorio": t.obbligatorio, "norma": t.norma,
                       "ricevuto_il": serializza(x.ricevuto_il) if (x := ricevuti.get(t.id)) else None, "scadenza": serializza(x.scadenza) if x else None}
                      for t in d.tipi if A.vale(t, s) or t.id in ricevuti],
        "lettere": [{"codice": c, "titolo": t, "installato": c in ci_sono} for c, t in D.DOCUMENTI.items()],
    }  # fmt: skip


class Ricevuto(BaseModel):
    tipo_id: int
    ricevuto_il: date | None = None  # vuoto: non ricevuto
    scadenza: date | None = None


@bp.put("/<int:id_>/documenti")
@_usa
async def segna_documento(id_: int):
    """Segna un documento ricevuto o, senza data, non ricevuto."""
    dati, d, s = corpo(Ricevuto), await _dati(), db_dati()
    _trova(d, id_)
    if dati.tipo_id not in {t.id for t in d.tipi}:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documento fuori dall'elenco")
    if dati.ricevuto_il and dati.ricevuto_il > d.oggi:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data è nel futuro")
    chi, c_e = utente().username, d.documenti.get(id_, {}).get(dati.tipo_id)
    if dati.ricevuto_il is None:
        if c_e is not None:
            scrittura.chiudi(c_e, chi)
    elif c_e is not None:
        c_e.ricevuto_il, c_e.scadenza = dati.ricevuto_il, dati.scadenza
        scrittura.segna_modifica(c_e, chi)
    else:
        await scrittura.inserisci(s, DocumentoRicevuto, chi, {"subappalto_id": id_, "tipo_id": dati.tipo_id, "ricevuto_il": dati.ricevuto_il, "scadenza": dati.scadenza})
    await s.commit()
    return {"ricevuto": dati.ricevuto_il is not None}


# --------------------------------------------------------------------------- lettere

async def _modelli() -> dict[str, ModelloAtto]:
    """I modelli del pacchetto importati e attivi; di ogni codice la versione più recente."""
    righe = (await db().scalars(select(ModelloAtto).where(ModelloAtto.ente_id == ente_id(), ModelloAtto.attivo.is_(True),
                                                          ModelloAtto.codice.in_(list(D.DOCUMENTI))).order_by(ModelloAtto.versione))).all()  # fmt: skip
    return {m.codice: m for m in righe}


class Lettera(BaseModel):
    modello: str


@bp.post("/<int:id_>/lettera")
@redattore_atti
@_usa
async def crea_lettera(id_: int):
    """Bozza di richiesta di integrazione, autorizzazione o diniego, già compilata, fra gli atti del contratto. Non cambia lo stato e non invia."""
    codice = corpo(Lettera).modello
    if codice not in D.DOCUMENTI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documento sconosciuto")
    modello = (await _modelli()).get(codice)
    if modello is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Modello non ancora importato: carica il pacchetto «Documenti dei subappalti» da Amministrazione → Pacchetti")
    d = await _dati()
    s = _trova(d, id_)
    contratto = str(s.contratto_id) if s.contratto_id else None
    bozza, precompilati = await crea_bozza(db(), BozzaNuova(modello_id=modello.id, contratto_id=contratto), {}, D.compila(modello.definizione_json or {}, d, s))
    return {"id": bozza.id, "precompilati": precompilati}, HTTPStatus.CREATED
