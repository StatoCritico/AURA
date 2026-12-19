"""Dati ospedalieri SISEPS (AURA, 19/12/2026, progettazione/aura_siseps.md): stato della copia locale,
impostazioni dell'ente, «Aggiorna ora» e abbinamento degli stabilimenti alle sedi di AURA.

La pagina sta in Archivi → Server MCP → «Dati ospedalieri SISEPS» (frontend ui/archivi/siseps.dart): stessi
permessi della scheda Server MCP (lettura con «Mostra» su Archivi, modifiche con «Usa» sulla scheda).
I dati li scarica il worker (common/siseps/aggiorna.py), li serve il server MCP mcp-siseps.

    GET    /api/v1/siseps/stato                       impostazioni, stato per fonte, anni, ultimi controlli
    PUT    /api/v1/siseps/impostazioni                attivo, azienda (nome in ReportER o codice), anni
    POST   /api/v1/siseps/aggiorna                    «Aggiorna ora»: scaricamento completo al prossimo minuto
    GET    /api/v1/siseps/strutture                   presidi e stabilimenti con le sedi abbinate
    GET    /api/v1/siseps/sedi                        sedi di AURA per la casella di ricerca
    POST   /api/v1/siseps/strutture/<id>/sedi         abbina una sede (confermata)
    PUT    /api/v1/siseps/abbinamenti/<id>            conferma (o no) una proposta
    DELETE /api/v1/siseps/abbinamenti/<id>            toglie un abbinamento
    POST   /api/v1/siseps/proponi                     proposte di AURA per gli stabilimenti mai rivisti
"""

from __future__ import annotations

from http import HTTPStatus

from flask import Blueprint
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from deps import amministratore_ente, audit, db, db_nocobase_ente, ente_id, utente
from web import ErroreApi, corpo, nessun_contenuto
from common.siseps import abbinamento as AB
from common.siseps import modelli as M
from common.siseps import strumenti as ST

try:  # stessi permessi della scheda Archivi → Server MCP (api/src/routers/archivi.py)
    from auth.gruppi import richiede_voce  # type: ignore[import-not-found]

    puo_usare = richiede_voce("archivi", "usa", scheda=lambda _kwargs: "server_mcp")
    puo_vedere = richiede_voce("archivi", "mostra")
except ImportError:  # pragma: no cover
    puo_usare = puo_vedere = amministratore_ente

bp = Blueprint("siseps", __name__, url_prefix="/api/v1/siseps")


class ImpostazioniIn(BaseModel):
    attivo: bool | None = None
    azienda: str | None = Field(None, max_length=100)  # nome in ReportER (es. PARMA, AOSPU PARMA) o codice; "" = dal nome dell'ente
    anni: int | None = Field(None, ge=1, le=20)


class SedeIn(BaseModel):
    sede_id: int = Field(ge=1)


class ConfermaIn(BaseModel):
    confermato: bool = True


def _iso(v):
    return v.isoformat() if v else None


def _chi() -> str:
    return utente().username[:100]


@bp.get("/stato")
@puo_vedere
async def stato():
    sessione = db()
    amb = ST.Ambito(ente_id(), "")
    dati = await ST.stato_aggiornamento(sessione, amb, {})
    imp = await M.impostazioni(sessione, ente_id())
    strutture = (await sessione.execute(select(M.SisepsStruttura.livello, func.count()).where(
        M.SisepsStruttura.ente_id == ente_id()).group_by(M.SisepsStruttura.livello))).all()  # fmt: skip
    dati.pop("ente", None)
    dati.update(anni_da_tenere=imp.anni if imp else 5, azienda_impostata=imp.azienda if imp else None,
                richiesto_il=_iso(imp.richiesto_il) if imp else None, in_corso_dal=_iso(imp.in_corso_dal) if imp else None,
                strutture={liv: n for liv, n in strutture})  # fmt: skip
    return dati


@bp.put("/impostazioni")
@puo_usare
async def salva_impostazioni():
    dati = corpo(ImpostazioniIn).model_dump(exclude_unset=True)
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if "attivo" in dati and dati["attivo"] is not None:
        imp.attivo = dati["attivo"]
    if "azienda" in dati:
        azienda = (dati["azienda"] or "").strip().upper()
        if azienda != (imp.azienda or ""):
            imp.azienda = azienda or None
            imp.azienda_codice = azienda if azienda.isdigit() else None
            imp.richiesto_il = M.adesso()  # azienda diversa: dati da riscaricare
    if dati.get("anni"):
        imp.anni = dati["anni"]
    imp.modificato_da = _chi()
    audit(sessione, utente(), "siseps", ente_id(), "IMPOSTAZIONI", {"campi": sorted(dati)})
    await sessione.commit()
    return await stato()


@bp.post("/aggiorna")
@puo_usare
async def aggiorna_ora():
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if not imp.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "SISEPS è disattivato per l'ente")
    imp.richiesto_il = M.adesso()
    audit(sessione, utente(), "siseps", ente_id(), "AGGIORNA_ORA")
    await sessione.commit()
    return await stato(), HTTPStatus.ACCEPTED


async def _vista_strutture() -> list[dict]:
    st = await ST._strutture(db(), ente_id())
    abbinamenti = {a.id: a for a in (await db().scalars(select(M.SisepsAbbinamento).where(
        M.SisepsAbbinamento.ente_id == ente_id()))).all()}  # fmt: skip
    per_struttura: dict[str, list] = {}
    for a in sorted(abbinamenti.values(), key=lambda a: (a.sede_codice or "")):
        per_struttura.setdefault(a.struttura_id, []).append({
            "id": a.id, "sede_id": a.sede_id, "codice": a.sede_codice, "denominazione": a.sede_denominazione,
            "comune": a.sede_comune, "origine": a.origine, "confermato": a.confermato, "punteggio": a.punteggio,
            "motivo": a.motivo})  # fmt: skip
    righe = []
    for (_livello, _nome), s in sorted(st.per_nome.items(), key=lambda x: ((x[1].presidio or x[1].nome), x[0][0] != M.PRESIDIO, x[0][1])):
        righe.append({"id": s.id, "livello": s.livello, "nome": s.nome, "presidio": s.presidio, "tipo": s.tipo,
                      "pubblica": s.pubblica, "indirizzo": s.indirizzo, "comune": s.comune, "provincia": s.provincia,
                      "distretto": s.distretto, "attiva": s.attiva, "rivista": s.rivista,
                      "sedi": per_struttura.get(s.id, [])})  # fmt: skip
    return righe


@bp.get("/strutture")
@puo_vedere
async def strutture():
    return {"strutture": await _vista_strutture()}


async def _sedi() -> list[AB.Sede]:
    dbn = db_nocobase_ente()
    if dbn is None:
        return []
    return await AB.sedi_di_aura(dbn)


@bp.get("/sedi")
@puo_vedere
async def sedi():
    return {"sedi": [AB.vista_sede(s) for s in await _sedi()]}


async def _struttura(struttura_id: str) -> M.SisepsStruttura:
    s = await db().get(M.SisepsStruttura, struttura_id)
    if s is None or s.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Struttura SISEPS non trovata")
    return s


async def _abbinamento(abbinamento_id: str) -> M.SisepsAbbinamento:
    a = await db().get(M.SisepsAbbinamento, abbinamento_id)
    if a is None or a.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Abbinamento non trovato")
    return a


@bp.post("/strutture/<struttura_id>/sedi")
@puo_usare
async def abbina(struttura_id: str):
    s = await _struttura(struttura_id)
    dati = corpo(SedeIn)
    sede = next((x for x in await _sedi() if x.id == dati.sede_id), None)
    if sede is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Sede non trovata tra le sedi di AURA")
    sessione = db()
    a = await sessione.scalar(select(M.SisepsAbbinamento).where(M.SisepsAbbinamento.struttura_id == s.id,
                                                                M.SisepsAbbinamento.sede_id == sede.id))  # fmt: skip
    if a is None:
        a = M.SisepsAbbinamento(ente_id=ente_id(), struttura_id=s.id, sede_id=sede.id, origine=M.MANUALE)
        sessione.add(a)
    a.sede_codice, a.sede_denominazione, a.sede_comune = sede.codice, sede.denominazione, sede.comune
    a.confermato, a.modificato_da = True, _chi()
    s.rivista = True
    await sessione.flush()
    audit(sessione, utente(), "siseps_abbinamento", a.id, "ABBINATO", {"struttura": s.nome, "sede": sede.codice})
    await sessione.commit()
    return {"strutture": await _vista_strutture()}, HTTPStatus.CREATED


@bp.put("/abbinamenti/<abbinamento_id>")
@puo_usare
async def conferma(abbinamento_id: str):
    a = await _abbinamento(abbinamento_id)
    a.confermato, a.modificato_da = corpo(ConfermaIn).confermato, _chi()
    (await _struttura(a.struttura_id)).rivista = True
    sessione = db()
    audit(sessione, utente(), "siseps_abbinamento", a.id, "CONFERMATO" if a.confermato else "DA_CONFERMARE")
    await sessione.commit()
    return {"strutture": await _vista_strutture()}


@bp.delete("/abbinamenti/<abbinamento_id>")
@puo_usare
async def togli(abbinamento_id: str):
    a = await _abbinamento(abbinamento_id)
    (await _struttura(a.struttura_id)).rivista = True
    sessione = db()
    audit(sessione, utente(), "siseps_abbinamento", a.id, "TOLTO", {"sede": a.sede_codice})
    await sessione.delete(a)
    await sessione.commit()
    return nessun_contenuto()


@bp.post("/proponi")
@puo_usare
async def proponi():
    sessione = db()
    n = await AB.proponi(sessione, ente_id(), await _sedi())
    audit(sessione, utente(), "siseps", ente_id(), "PROPOSTE", {"proposte": n})
    await sessione.commit()
    return {"proposte": n, "strutture": await _vista_strutture()}
