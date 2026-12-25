"""Monitoraggio normativo (progettazione/aura_monitoraggio.md), nella scheda Archivi → Aggiornamenti.

- **I miei avvisi normativi** (`/avvisi`, `/preferenze`): gli avvisi dell'utente (articoli cambiati
  citati nei suoi atti, riepiloghi dei temi), da segnare come letti, e la preferenza «ricevi avvisi
  normativi» (predefinito sì). Sono dati personali: basta essere autenticati.
- **Temi sorvegliati** (`/temi`, `/novita`): elenco, crea/modifica, «Controlla ora», iscrizione e
  ultime novità con la classificazione «materiale»/«non materiale» correggibile. Si leggono e ci si
  iscrive con «Mostra» sulla scheda Aggiornamenti di Archivi; si creano, modificano, controllano e si
  corregge la classificazione con «Usa».
"""

from __future__ import annotations

from datetime import datetime
from http import HTTPStatus

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from auth.gruppi import richiede_voce
from deps import audit, autenticato, db, ente_id, impostazioni, utente
from web import ErroreApi, corpo, limite_righe, nessun_contenuto
from common.llm import PROVIDER_ESTERNI
from common.monitoraggio import temi as T
from common.monitoraggio.avvisi import citazione, link_normattiva
from common.monitoraggio.modelli import (
    AvvisoNormativo,
    NovitaTema,
    PreferenzaMonitoraggio,
    TemaIscritto,
    TemaNorma,
    TemaSorvegliato,
)
from common.normattiva.citazioni import citazione_atto
from common.normattiva.urn import Urn, e_manuale

bp = Blueprint("monitoraggio", __name__, url_prefix="/api/v1/monitoraggio")

SCHEDA = "archivi.aggiornamenti"
puo_vedere = richiede_voce(SCHEDA, "mostra")
puo_usare = richiede_voce(SCHEDA, "usa")
personale = autenticato(modulo=None)


def _iso(v) -> str | None:
    return v.isoformat() if v else None


# --- avvisi e preferenze -------------------------------------------------------------------------


def _avviso(a: AvvisoNormativo) -> dict:
    return {"id": a.id, "tipo": a.tipo, "oggetto": a.oggetto, "testo": a.testo, "dati": a.dati_json,
            "letto_il": _iso(a.letto_il), "created_at": _iso(a.created_at)}  # fmt: skip


async def _preferenze(user_id: str) -> dict:
    p = await db().get(PreferenzaMonitoraggio, user_id)
    return {"avvisi_normativi": True if p is None else bool(p.avvisi_normativi)}


@bp.get("/avvisi")
@personale
async def avvisi():
    """Gli ultimi avvisi dell'utente (50), quanti da leggere e le sue preferenze."""
    u = utente()
    righe = await db().scalars(select(AvvisoNormativo).where(AvvisoNormativo.user_id == u.id)
                               .order_by(AvvisoNormativo.created_at.desc()).limit(limite_righe(50)))  # fmt: skip
    da_leggere = await db().scalar(select(func.count()).select_from(AvvisoNormativo).where(
        AvvisoNormativo.user_id == u.id, AvvisoNormativo.letto_il.is_(None)))  # fmt: skip
    return {"avvisi": [_avviso(a) for a in righe], "da_leggere": da_leggere or 0, "preferenze": await _preferenze(u.id)}


@bp.post("/avvisi/<avviso_id>/letto")
@personale
async def avviso_letto(avviso_id: str):
    a = await db().get(AvvisoNormativo, avviso_id)
    if a is None or a.user_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Avviso non trovato")
    a.letto_il = a.letto_il or datetime.now().replace(microsecond=0)
    await db().commit()
    return _avviso(a)


@bp.post("/avvisi/letti")
@personale
async def avvisi_letti():
    """Segna come letti tutti gli avvisi dell'utente."""
    r = await db().execute(update(AvvisoNormativo)
                           .where(AvvisoNormativo.user_id == utente().id, AvvisoNormativo.letto_il.is_(None))
                           .values(letto_il=datetime.now().replace(microsecond=0)))  # fmt: skip
    await db().commit()
    return {"segnati": r.rowcount or 0}


@bp.get("/preferenze")
@personale
async def preferenze():
    return await _preferenze(utente().id)


class PreferenzeIn(BaseModel):
    avvisi_normativi: bool


@bp.put("/preferenze")
@personale
async def preferenze_salva():
    dati = corpo(PreferenzeIn)
    u = utente()
    p = await db().get(PreferenzaMonitoraggio, u.id)
    if p is None:
        p = PreferenzaMonitoraggio(user_id=u.id)
        db().add(p)
    p.avvisi_normativi = dati.avvisi_normativi
    audit(db(), u, "monitoraggio_preferenze", u.id, "MODIFICATA", {"avvisi_normativi": dati.avvisi_normativi})
    await db().commit()
    return await _preferenze(u.id)


# --- temi sorvegliati ----------------------------------------------------------------------------


class NormaIn(BaseModel):
    # URN dell'atto, anche con l'articolo (es. urn:nir:stato:decreto.legislativo:2023-03-31;36~art60)
    urn: str = Field(min_length=10, max_length=300)
    articolo: str | None = Field(None, max_length=30)


class TemaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    descrizione: str | None = Field(None, max_length=4000)
    parole_chiave: str | None = Field(None, max_length=4000)
    frequenza_giorni: int = Field(T.FREQUENZA_PREDEFINITA, ge=1, le=90)
    attivo: bool = True
    norme: list[NormaIn] = Field(default_factory=list, max_length=200)


class TemaModifica(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=200)
    descrizione: str | None = Field(None, max_length=4000)
    parole_chiave: str | None = Field(None, max_length=4000)
    frequenza_giorni: int | None = Field(None, ge=1, le=90)
    attivo: bool | None = None
    norme: list[NormaIn] | None = Field(None, max_length=200)


def _norme(voci: list[NormaIn]) -> list[tuple[str, str | None]]:
    """(URN dell'atto, articolo) validate e senza doppioni; le norme manuali non sono su Normattiva."""
    risultato: list[tuple[str, str | None]] = []
    for v in voci:
        try:
            u = Urn.parse(v.urn)
        except ValueError as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"URN non valida: {v.urn}") from e
        if e_manuale(u.atto):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{v.urn}: le norme inserite a mano non sono su Normattiva")
        articolo = (v.articolo or "").strip() or u.articolo
        if articolo:
            articolo = u.con_articolo(articolo).articolo
        voce = (u.atto, articolo)
        if voce not in risultato:
            risultato.append(voce)
    return risultato


def _citazione(urn_atto: str, articolo: str | None) -> str:
    try:
        return citazione(urn_atto, articolo) if articolo else citazione_atto(urn_atto)
    except ValueError:
        return urn_atto


async def _tema(tema_id: str) -> TemaSorvegliato:
    t = await db().get(TemaSorvegliato, tema_id)
    if t is None or t.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tema non trovato")
    return t


async def _salva_norme(t: TemaSorvegliato, voci: list[tuple[str, str | None]]) -> None:
    sessione = db()
    for n in await sessione.scalars(select(TemaNorma).where(TemaNorma.tema_id == t.id)):
        await sessione.delete(n)
    await sessione.flush()
    for urn, articolo in voci:
        sessione.add(TemaNorma(tema_id=t.id, urn_atto=urn, articolo=articolo, citazione=_citazione(urn, articolo)[:500]))


def _novita(n: NovitaTema) -> dict:
    return {"id": n.id, "tema_id": n.tema_id, "tipo": n.tipo, "tipo_testo": T.TIPI.get(n.tipo, n.tipo),
            "titolo": n.titolo, "urn": n.urn, "data": _iso(n.data), "dettaglio": n.dettaglio,
            "materiale": n.materiale, "motivazione": n.motivazione, "classificata_da": n.classificata_da,
            "modello_llm": n.modello_llm, "corretta_il": _iso(n.corretta_il), "giro_il": _iso(n.giro_il)}  # fmt: skip


async def _vista(t: TemaSorvegliato, iscritti: dict[str, int] | None = None, miei: set[str] | None = None) -> dict:
    sessione = db()
    norme = list(await sessione.scalars(select(TemaNorma).where(TemaNorma.tema_id == t.id)
                                         .order_by(TemaNorma.urn_atto, TemaNorma.articolo)))  # fmt: skip
    if iscritti is None:
        iscritti = {t.id: await sessione.scalar(select(func.count()).select_from(TemaIscritto)
                                                .where(TemaIscritto.tema_id == t.id)) or 0}  # fmt: skip
    if miei is None:
        miei = set(await sessione.scalars(select(TemaIscritto.tema_id).where(TemaIscritto.user_id == utente().id)))
    ultime = list(await sessione.scalars(select(NovitaTema).where(NovitaTema.tema_id == t.id)
                                          .order_by(NovitaTema.giro_il.desc(), NovitaTema.created_at.desc()).limit(5)))  # fmt: skip
    return {
        "id": t.id, "nome": t.nome, "descrizione": t.descrizione, "parole_chiave": t.parole_chiave,
        "frequenza_giorni": t.frequenza_giorni, "attivo": t.attivo, "da_controllare": t.da_controllare,
        "ultimo_giro": _iso(t.ultimo_giro), "verificato_al": _iso(t.verificato_al), "ultimo_esito": t.ultimo_esito,
        "ultimo_messaggio": t.ultimo_messaggio,
        "norme": [{"urn": n.urn_atto, "articolo": n.articolo, "citazione": n.citazione or _citazione(n.urn_atto, n.articolo),
                   "link": link_normattiva(n.urn_atto, n.articolo)} for n in norme],
        "iscritti": iscritti.get(t.id, 0), "iscritto": t.id in miei,
        "ultime_novita": [_novita(n) for n in ultime],
    }  # fmt: skip


@bp.get("/temi")
@puo_vedere
async def temi():
    sessione = db()
    elenco = list(await sessione.scalars(select(TemaSorvegliato).where(TemaSorvegliato.ente_id == ente_id())
                                          .order_by(TemaSorvegliato.nome)))  # fmt: skip
    ids = [t.id for t in elenco]
    iscritti = dict((await sessione.execute(select(TemaIscritto.tema_id, func.count()).where(TemaIscritto.tema_id.in_(ids))
                                            .group_by(TemaIscritto.tema_id))).all()) if ids else {}  # fmt: skip
    miei = set(await sessione.scalars(select(TemaIscritto.tema_id).where(TemaIscritto.user_id == utente().id)))
    esterno = impostazioni().llm_provider in PROVIDER_ESTERNI
    return {
        "temi": [await _vista(t, iscritti, miei) for t in elenco],
        "ora_giro": T.ORA_GIRO.strftime("%H:%M"),
        "classificazione": None if esterno else "modello linguistico interno",
        "avviso_classificazione": ("Il modello configurato è un servizio esterno: le novità non vengono classificate "
                                   "e restano da valutare.") if esterno else None,
    }  # fmt: skip


@bp.post("/temi")
@puo_usare
async def tema_crea():
    dati = corpo(TemaIn)
    norme = _norme(dati.norme)
    sessione = db()
    t = TemaSorvegliato(ente_id=ente_id(), nome=dati.nome.strip(), descrizione=dati.descrizione,
                        parole_chiave=dati.parole_chiave, frequenza_giorni=dati.frequenza_giorni, attivo=dati.attivo,
                        da_controllare=False, creato_da=utente().id)  # fmt: skip
    sessione.add(t)
    await sessione.flush()
    await _salva_norme(t, norme)
    # chi crea il tema lo segue
    sessione.add(TemaIscritto(tema_id=t.id, user_id=utente().id))
    audit(sessione, utente(), "tema_sorvegliato", t.id, "CREATO", {"nome": t.nome})
    await sessione.commit()
    return await _vista(t), HTTPStatus.CREATED


@bp.route("/temi/<tema_id>", methods=["PUT", "PATCH"])
@puo_usare
async def tema_modifica(tema_id: str):
    t = await _tema(tema_id)
    dati = corpo(TemaModifica).model_dump(exclude_unset=True)
    norme = dati.pop("norme", None)
    for k, v in dati.items():
        if k in ("nome", "frequenza_giorni", "attivo") and v is None:
            continue
        setattr(t, k, v.strip() if k == "nome" else v)
    if norme is not None:
        await _salva_norme(t, _norme([NormaIn(**n) for n in norme]))
    audit(db(), utente(), "tema_sorvegliato", t.id, "MODIFICATO", {"campi": sorted(dati) + (["norme"] if norme is not None else [])})
    await db().commit()
    return await _vista(t)


@bp.delete("/temi/<tema_id>")
@puo_usare
async def tema_elimina(tema_id: str):
    t = await _tema(tema_id)
    sessione = db()
    for modello in (TemaNorma, TemaIscritto, NovitaTema):
        for riga in await sessione.scalars(select(modello).where(modello.tema_id == t.id)):
            await sessione.delete(riga)
    audit(sessione, utente(), "tema_sorvegliato", t.id, "ELIMINATO", {"nome": t.nome})
    await sessione.delete(t)
    await sessione.commit()
    return nessun_contenuto()


@bp.post("/temi/<tema_id>/controlla")
@puo_usare
async def tema_controlla(tema_id: str):
    """«Controlla ora»: il worker fa il giro del tema alla manutenzione successiva (entro un minuto)."""
    t = await _tema(tema_id)
    if not t.attivo:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il tema è sospeso")
    t.da_controllare = True
    await db().commit()
    return await _vista(t), HTTPStatus.ACCEPTED


@bp.post("/temi/<tema_id>/iscrizione")
@puo_vedere
async def tema_iscriviti(tema_id: str):
    t = await _tema(tema_id)
    if await db().get(TemaIscritto, (t.id, utente().id)) is None:
        db().add(TemaIscritto(tema_id=t.id, user_id=utente().id))
        await db().commit()
    return await _vista(t)


@bp.delete("/temi/<tema_id>/iscrizione")
@puo_vedere
async def tema_disiscriviti(tema_id: str):
    t = await _tema(tema_id)
    iscrizione = await db().get(TemaIscritto, (t.id, utente().id))
    if iscrizione is not None:
        await db().delete(iscrizione)
        await db().commit()
    return await _vista(t)


@bp.get("/temi/<tema_id>/novita")
@puo_vedere
async def tema_novita(tema_id: str):
    t = await _tema(tema_id)
    try:
        limite = max(1, min(500, int(request.args.get("limite", "100"))))
    except ValueError:
        limite = 100
    righe = await db().scalars(select(NovitaTema).where(NovitaTema.tema_id == t.id)
                               .order_by(NovitaTema.giro_il.desc(), NovitaTema.created_at.desc()).limit(limite))  # fmt: skip
    return {"tema": {"id": t.id, "nome": t.nome}, "novita": [_novita(n) for n in righe]}


class ClassificazioneIn(BaseModel):
    materiale: bool
    motivazione: str | None = Field(None, max_length=1000)


@bp.put("/novita/<novita_id>")
@puo_usare
async def novita_correggi(novita_id: str):
    """Correzione della classificazione da parte dell'utente (resta quella da lì in poi)."""
    n = await db().get(NovitaTema, novita_id)
    t = await db().get(TemaSorvegliato, n.tema_id) if n is not None else None
    if n is None or t is None or t.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Novità non trovata")
    dati = corpo(ClassificazioneIn)
    n.materiale, n.classificata_da = dati.materiale, "UTENTE"
    if dati.motivazione is not None:
        n.motivazione = dati.motivazione.strip() or n.motivazione
    n.corretta_da, n.corretta_il = utente().id, datetime.now().replace(microsecond=0)
    audit(db(), utente(), "tema_novita", n.id, "CLASSIFICATA", {"materiale": dati.materiale})
    await db().commit()
    return _novita(n)
