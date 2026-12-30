"""AURA – Prev. incendi (21/12/2026): riepilogo antincendio di una sede (classi della RTV V.11, squadra della
struttura sanitaria, Comando VVF, attività soggette con il loro storico), scadenze dei rinnovi periodici e proposta
dei posti letto da SISEPS. Le tabelle (pi_attivita, sedi_attivita_pi, pi_pratiche, pi_fasi_2015) si leggono e si
scrivono con la griglia di Patrimonio (/api/v1/patrimonio/<tabella>, regole in common/prevenzione_incendi/attivita.py).

Calcoli deterministici (common/prevenzione_incendi/calcoli.py), nessuna IA.
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from flask import Blueprint, request
from sqlalchemy import func, select

from auth.gruppi import richiede_voce
from deps import db, db_dati, ente_id, richiede_ente_dati
from web import ErroreApi
from common.dati_ente import scrittura
from common.dati_ente.modelli import Comune, Padiglione, Sede
from common.patrimonio.in_costruzione import segnata
from common.prevenzione_incendi import attivita as A
from common.prevenzione_incendi import calcoli as C
from common.prevenzione_incendi.modelli import AttivitaPI, Fase2015, PraticaPI, SedeAttivitaPI

log = logging.getLogger("atti_api.prevenzione_incendi")
bp = Blueprint("prevenzione_incendi", __name__, url_prefix="/api/v1/prevenzione-incendi")

CAMPI_SEDE = ("altezza_ai", "quota_min_piani", "max_comparto", "irai_full", "scale_protette", "posti_letto", "num_pos",
              "pi_regola_tecnica", "pi_piano_2015", "pi_fase_2015", "pi_cartella")  # fmt: skip


def _valore(v):
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if v.__class__.__name__ == "Decimal":
        return float(v)
    return v


async def _posti_letto_siseps(sede_id: int) -> dict | None:
    """Posti letto SISEPS proposti per la sede: somma dell'ultimo anno degli stabilimenti abbinati (confermati o
    proposti). None se SISEPS non c'è o la sede non è abbinata."""
    try:
        from common.siseps.modelli import SisepsAbbinamento, SisepsPostiLetto, SisepsStruttura
    except ImportError:  # pragma: no cover
        return None
    try:
        strutture = (await db().execute(
            select(SisepsStruttura).join(SisepsAbbinamento, SisepsAbbinamento.struttura_id == SisepsStruttura.id)
            .where(SisepsAbbinamento.ente_id == ente_id(), SisepsAbbinamento.sede_id == sede_id))).scalars().all()  # fmt: skip
    except Exception as e:  # noqa: BLE001 - SISEPS non installato (tabelle assenti)
        log.debug("SISEPS non disponibile: %s", e)
        await db().rollback()
        return None
    nomi = [s.nome for s in strutture if s.livello == "stabilimento"] or [s.nome for s in strutture]
    if not nomi:
        return None
    anno = await db().scalar(select(func.max(SisepsPostiLetto.anno)).where(SisepsPostiLetto.ente_id == ente_id()))
    if anno is None:
        return None
    q = select(func.sum(SisepsPostiLetto.totale)).where(
        SisepsPostiLetto.ente_id == ente_id(), SisepsPostiLetto.anno == anno,
        (SisepsPostiLetto.stabilimento.in_(nomi)) | (SisepsPostiLetto.presidio.in_(nomi)))  # fmt: skip
    totale = await db().scalar(q)
    return {"posti_letto": int(totale or 0), "anno": anno, "strutture": nomi} if totale else None


@bp.get("/sedi/<int:sede_id>")
@richiede_voce("prevenzione_incendi", "mostra")
async def riepilogo(sede_id: int):
    """Riepilogo antincendio della sede: dati, Comando VVF, classi RTV V.11, squadra (D.M. 19/3/2015, Titolo V),
    attività soggette con lo storico delle pratiche, posti letto proposti da SISEPS."""
    richiede_ente_dati()
    s = db_dati()
    sede = await scrittura.leggi(s, Sede, sede_id)
    if sede is None or sede.valido_al is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
    comune = await s.get(Comune, sede.comune_id) if sede.comune_id else None
    dati = {c: _valore(getattr(sede, c, None)) for c in CAMPI_SEDE}
    squadra = C.squadra(altezza_ai=sede.altezza_ai, scale_protette=sede.scale_protette, max_comparto=sede.max_comparto,
                        posti_letto=sede.posti_letto, irai_full=sede.irai_full)  # fmt: skip
    righe = (await s.execute(
        select(SedeAttivitaPI, AttivitaPI).join(AttivitaPI, AttivitaPI.id == SedeAttivitaPI.attivita_id)
        .where(SedeAttivitaPI.sede_id == sede_id, SedeAttivitaPI.valido_al.is_(None))
        .order_by(AttivitaPI.numero, AttivitaPI.sottoclasse))).all()  # fmt: skip
    pratiche: dict[int, list] = {}
    if righe:
        for p in (await s.scalars(select(PraticaPI).where(
                PraticaPI.sede_attivita_id.in_([sa.id for sa, _ in righe]), PraticaPI.valido_al.is_(None))
                .order_by(PraticaPI.data.desc()))).all():  # fmt: skip
            pratiche.setdefault(p.sede_attivita_id, []).append({
                "id": p.id, "tipo": p.tipo, "data": _valore(p.data), "riferimenti": p.riferimenti,
                "codice_attivita": p.codice_attivita, "categoria": p.categoria, "esito": p.esito})  # fmt: skip
    padiglioni = {pd.id: pd.codice for pd in (await s.scalars(select(Padiglione).where(Padiglione.sede_id == sede_id))).all()}
    attivita = [{
        "id": sa.id, "codice": a.codice, "numero": a.numero, "categoria": a.categoria, "attivita": a.descrizione,
        "soglia": a.soglia, "rinnovo_anni": a.rinnovo_anni, "descrizione": sa.descrizione, "stato": sa.stato,
        "padiglione": padiglioni.get(sa.padiglione_id), "tipo_permesso": sa.tipo_permesso,
        "riferimenti": sa.riferimenti, "data_scia": _valore(sa.data_scia), "data_rinnovo": _valore(sa.data_rinnovo),
        "prossimo_rinnovo": _valore(sa.prossimo_rinnovo), "pratiche": pratiche.get(sa.id, []),
    } for sa, a in righe]  # fmt: skip
    sanitaria = any(r["numero"] == 68 and r["stato"] != "cessata" for r in attivita)
    return {
        "sede": {"id": sede.id, "codice": sede.codice, "denominazione": sede.denominazione,
                 "comune": comune.denominazione if comune else None, "provincia": comune.provincia if comune else None,
                 "in_costruzione": segnata(sede)},
        "dati": dati,
        "comando_vvf": C.comando_vvf(comune.provincia if comune else None),
        "rtv_v11": {"quota": C.classe_quota(sede.altezza_ai, sede.quota_min_piani),
                    "posti_letto": C.classe_posti_letto(sede.posti_letto)},
        "squadra": squadra.come_dict(),
        "struttura_sanitaria": sanitaria,
        "attivita": attivita,
        "siseps": await _posti_letto_siseps(sede_id),
    }  # fmt: skip


@bp.get("/scadenze")
@richiede_voce("prevenzione_incendi", "mostra")
async def scadenze():
    """Rinnovi periodici in scadenza (entro=giorni, predefinito 365; 0 = tutti), già scaduti compresi, e
    `senza_scadenza`: le attività attive di cui manca la data, che altrimenti non si vedrebbero."""
    richiede_ente_dati()
    try:
        entro = int(request.args.get("entro", 365))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "entro: numero di giorni") from e
    righe = await A.scadenze(db_dati(), None if entro <= 0 else entro)
    return {"scadenze": righe, "senza_scadenza": await A.senza_scadenza(db_dati()), "entro": entro}


@bp.get("/fasi-2015")
@richiede_voce("prevenzione_incendi", "mostra")
async def fasi_2015():
    """Scadenze del piano di adeguamento antincendio del D.M. 19/3/2015 (con le proroghe)."""
    richiede_ente_dati()
    fasi = (await db_dati().scalars(select(Fase2015).where(Fase2015.valido_al.is_(None))
                                        .order_by(Fase2015.articolo, Fase2015.fase))).all()  # fmt: skip
    return {"fasi": [{"articolo": f.articolo, "fase": f.fase, "descrizione": f.descrizione,
                      "scadenza": _valore(f.scadenza), "norma": f.norma} for f in fasi]}  # fmt: skip


@bp.get("/calcola-squadra")
@richiede_voce("prevenzione_incendi", "mostra")
async def calcola_squadra():
    """Calcolo della squadra con valori di prova (senza salvarli): altezza_ai, scale_protette, max_comparto,
    posti_letto, irai_full nella query string."""

    def num(k):
        v = request.args.get(k)
        return float(v.replace(",", ".")) if v not in (None, "") else None

    def si_no(k):
        v = request.args.get(k)
        return None if v in (None, "") else v.lower() in ("1", "true", "si", "sì")

    try:
        s = C.squadra(altezza_ai=num("altezza_ai"), scale_protette=si_no("scale_protette"), max_comparto=num("max_comparto"),
                      posti_letto=num("posti_letto"), irai_full=si_no("irai_full"))  # fmt: skip
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Valore non valido: {e}") from e
    return s.come_dict()
