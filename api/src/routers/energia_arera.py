"""AURA – Energia: ARERA (common/energia/arera.py). Riepilogo delle scadenze, controlli ed esportazione dei dati annuali
di produzione. Le tabelle si leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/energia_arera_*)."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus

from flask import Blueprint, request
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import db_dati, richiede_ente_dati, utente
from web import ErroreApi, allegato
from common.energia import arera
from common.energia.riferimenti import nome_impianto, nomi_sedi
from common.dati_ente import scrittura
from common.dati_ente.modelli import Comune, Sede
from common.patrimonio import fogli
from common.patrimonio.tabelle import serializza

bp = Blueprint("energia_arera", __name__, url_prefix="/api/v1/energia/arera")


def _anno(valore) -> int:
    try:
        anno = int(valore) if valore not in (None, "") else date.today().year - 1
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "anno: numero di quattro cifre") from e
    if not 2000 <= anno <= 2100:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "anno: numero di quattro cifre")
    return anno


@bp.get("/riepilogo")
@richiede_voce("energia.arera", "mostra")
async def riepilogo():
    richiede_ente_dati()
    return await arera.riepilogo(db_dati())


@bp.get("/produzioni")
@richiede_voce("energia.arera", "mostra")
async def produzioni():
    """Controlli sui dati di un anno (predefinito: l'anno scorso)."""
    richiede_ente_dati()
    d = await arera.produzioni(db_dati(), _anno(request.args.get("anno")))
    return {"anno": d["anno"], "righe": len(d["righe"]),
            "da_controllare": [{"id": r["riga"].id, "impianto": nome_impianto(r["impianto"]), "controlli": r["controlli"]}
                               for r in d["righe"] if r["controlli"]],
            "mancanti": [nome_impianto(o) for o in d["mancanti"]],
            "totali": {k: float(v) for k, v in d["totali"].items()}, "in_costruzione": d["in_costruzione"]}  # fmt: skip


@bp.post("/produzioni/prepara")
@richiede_voce("energia.arera", "usa")
async def prepara_anno():
    """Una riga vuota per ogni impianto in esercizio che non ha ancora i dati dell'anno (solo il combustibile dell'archivio)."""
    richiede_ente_dati()
    s = db_dati()
    anno = _anno((request.get_json(silent=True) or {}).get("anno"))
    mancanti = (await arera.produzioni(s, anno))["mancanti"]
    for o in mancanti:
        await scrittura.inserisci(s, arera.ProduzioneArera, utente().username,
                                  {"anno": anno, "impianto_id": o.id, "combustibile": o.combustibile})  # fmt: skip
    await s.commit()
    return {"anno": anno, "create": len(mancanti)}


TITOLI = ("Anno", "Impianto", "Tipo", "Codice CENSIMP", "Impianto GAUDÌ", "Sede", "Provincia", "Stato nell'anno", "Potenza lorda kW",
          "Potenza netta kW", "Generazione lorda kWh", "Generazione netta kWh", "Combustibile", "Quantità di combustibile",
          "Autoconsumi kWh", "Immissioni e cessioni kWh", "Controlli")  # fmt: skip


@bp.get("/produzioni/esporta")
@richiede_voce("energia.arera", "usa")  # un'esportazione: con «Mostra» no
async def esporta():
    """Dati dell'anno in Excel, con i totali dell'ente nell'ultima riga. Non è il formato di caricamento di ARERA."""
    richiede_ente_dati()
    s = db_dati()
    d = await arera.produzioni(s, _anno(request.args.get("anno")))
    ids = {r["impianto"].sede_id for r in d["righe"] if r["impianto"] is not None} - {None}
    sedi = await nomi_sedi(s, ids)
    province = dict((await s.execute(select(Sede.id, Comune.provincia).join(Comune, Comune.id == Sede.comune_id)
                                     .where(Sede.id.in_(ids)))).all()) if ids else {}  # fmt: skip
    righe = []
    for r in d["righe"]:
        p, o = r["riga"], r["impianto"]
        sede_id = getattr(o, "sede_id", None)
        righe.append([p.anno, nome_impianto(o), getattr(o, "tipo", None), getattr(o, "censimp", None),
                      getattr(o, "gaudi_impianto", None), sedi.get(sede_id), province.get(sede_id), p.stato_impianto,
                      *[serializza(v) for v in (p.potenza_lorda_kw, p.potenza_netta_kw, p.generazione_lorda_kwh, p.generazione_netta_kwh,
                                                p.combustibile, p.combustibile_quantita, p.autoconsumi_kwh, p.immissioni_kwh)],
                      "; ".join(r["controlli"])])  # fmt: skip
    t = {k: float(v) for k, v in d["totali"].items()}
    righe.append([d["anno"], "Totale", *[None] * 6, t["potenza_lorda_kw"], None, t["generazione_lorda_kwh"], t["generazione_netta_kwh"],
                  None, None, t["autoconsumi_kwh"], t["immissioni_kwh"], None])  # fmt: skip
    contenuto = fogli.scrivi("xlsx", list(TITOLI), righe, nome_foglio=f"Produzioni {d['anno']}")
    return allegato(contenuto, fogli.FORMATI["xlsx"], f"arera_produzioni_{d['anno']}.xlsx")
