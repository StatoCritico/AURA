"""Copia locale dei contratti ANAC dell'ente (progettazione/aura_anac.md): stato, impostazioni e «Aggiorna ora».

La pagina sta in Archivi → Server MCP → «Contratti pubblici (ANAC)» (frontend ui/archivi/anac.dart), con i permessi
della scheda Server MCP. I dati li scarica il worker; li usano mcp-anac e Popola da banche dati.

    GET  /api/v1/anac/stato          impostazioni, avanzamento, CIG per anno, schede
    PUT  /api/v1/anac/impostazioni   attivo, codice fiscale, primo anno
    POST /api/v1/anac/aggiorna       «Aggiorna ora»: il worker parte entro un minuto
"""

from __future__ import annotations

from http import HTTPStatus

from flask import Blueprint
from pydantic import BaseModel, Field

from deps import amministratore_ente, audit, db, ente, ente_id, utente
from web import ErroreApi, corpo
from common.anac import aggiorna as A
from common.anac import modelli as M
from common.anac import strumenti as ST

try:  # stessi permessi della scheda Archivi → Server MCP (api/src/routers/archivi.py)
    from auth.gruppi import richiede_voce  # type: ignore[import-not-found]

    puo_usare = richiede_voce("archivi", "usa", scheda=lambda _kwargs: "server_mcp")
    puo_vedere = richiede_voce("archivi", "mostra")
except ImportError:  # pragma: no cover
    puo_usare = puo_vedere = amministratore_ente

bp = Blueprint("anac", __name__, url_prefix="/api/v1/anac")


class ImpostazioniIn(BaseModel):
    attivo: bool | None = None
    codice_fiscale: str | None = Field(None, max_length=16, pattern=r"^[0-9A-Za-z]*$")  # "" = Profilo dell'ente
    dal_anno: int | None = Field(None, ge=2011, le=2100)


@bp.get("/stato")
@puo_vedere
async def stato():
    sessione = db()
    dati = await ST.stato_aggiornamento(sessione, ST.Ambito(ente_id(), ""), {})
    imp = await M.impostazioni(sessione, ente_id()) or M.AnacImpostazioni(ente_id=ente_id(), attivo=True, dal_anno=2019)
    return dati | {"attivo": imp.attivo, "dal_anno": imp.dal_anno, "codice_fiscale": A.codice_fiscale(imp, ente()) or None,
                   "codice_fiscale_impostato": imp.codice_fiscale,
                   "richiesto_il": imp.richiesto_il.isoformat() if imp.richiesto_il else None}  # fmt: skip


@bp.put("/impostazioni")
@puo_usare
async def salva_impostazioni():
    dati = corpo(ImpostazioniIn).model_dump(exclude_unset=True)
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if imp.in_corso_dal is not None and set(dati) - {"attivo"}:
        raise ErroreApi(HTTPStatus.CONFLICT, "Aggiornamento in corso: cambiare codice fiscale e anno quando è finito")
    if dati.get("attivo") is not None:
        imp.attivo = dati["attivo"]
    if "codice_fiscale" in dati:
        imp.codice_fiscale = (dati["codice_fiscale"] or "").strip().upper() or None
    if dati.get("dal_anno"):
        imp.dal_anno = dati["dal_anno"]
    imp.modificato_da = utente().username[:100]
    audit(sessione, utente(), "anac", ente_id(), "IMPOSTAZIONI", {"campi": sorted(dati)})
    await sessione.commit()
    return await stato()


@bp.post("/aggiorna")
@puo_usare
async def aggiorna_ora():
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if not imp.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "La copia dei dati ANAC è disattivata per l'ente")
    if not A.codice_fiscale(imp, ente()):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il codice fiscale dell'ente")
    if imp.in_corso_dal is None:
        imp.richiesto_il = M.adesso()
        audit(sessione, utente(), "anac", ente_id(), "AGGIORNA_ORA")
        await sessione.commit()
    return await stato(), HTTPStatus.ACCEPTED
