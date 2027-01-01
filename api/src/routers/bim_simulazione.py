"""BIM: simulazione 4D e 5D (31/12/2026, progettazione/aura_bim_simulazione.md). Tutto sotto /api/v1/bim/simulazione.

    GET  /contratti?versioni=&q=                  contratti con un cronoprogramma vigente o una simulazione; prima quelli dei modelli aperti
    GET  /<contratto_id>?versioni=a,b             attività, elementi collegati nelle versioni aperte, collegamenti persi; importi per chi può
    POST /<contratto_id>/collega                  tipo, regola ed elementi di una o più attività
    POST /<contratto_id>/riallinea                conferma le attività ritrovate in un cronoprogramma nuovo
    POST /<contratto_id>/collegamenti/<id>/sposta un collegamento perso passa a un'altra attività; DELETE lo elimina
    GET  /<contratto_id>/computi                  computi del contratto con misure prese dai modelli aperti; POST /proposta gli elementi per attività
    GET  /<contratto_id>/tabella?giorno=          attività (o `elenco=elementi`) alla data, in xlsx, ods o csv

Permessi. Basta «Mostra» su BIM → Visualizzatore per vedere una simulazione già preparata: attività collegate e date. Con «Mostra» su Procedimento →
Esecuzione si vedono anche le altre attività e l'avanzamento; se c'è pure «Mostra» su Contabilità → Computi e SAL, anche gli importi. Chi non può non li
riceve. Collega chi ha «Usa» sul Visualizzatore, legge il cronoprogramma e vede il contratto fra i suoi; scarica chi ha «Usa» sul Visualizzatore."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import permesso, richiede_voce, verifica_voce
from deps import audit, db, db_dati, db_dati_ente, ente_id, richiede_ente_dati, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from routers import bim as BIM
from routers.contabilita_comune import contratto as leggi_contratto
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from web import ErroreApi, allegato_foglio, corpo, formato_foglio

from common import gruppi as G
from common import ricerca_documenti as rd
from common.bim import archivio as A
from common.bim import esplora as X
from common.bim import simulazione as S
from common.bim.modelli import BimModello, BimVersione, adesso
from common.bim.modelli_simulazione import BimSimulazione, BimSimulazioneAttivita, BimSimulazioneElementi
from common.contabilita import computo_origini as O
from common.contabilita.modelli import BozzaComputo, Sal
from common.contabilita.numeri import cent, euro, testo
from common.dati_ente.modelli import Contratto
from common.esecuzione import cronoprogramma as C
from common.esecuzione import cronoprogramma_economia as E
from common.esecuzione.modelli_cronoprogramma import VIGENTE, Cronoprogramma
from common.patrimonio import fogli

bp = Blueprint("bim_simulazione", __name__, url_prefix="/api/v1/bim/simulazione")

NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
CRONOPROGRAMMA, SAL = "procedimento.esecuzione", "contabilita.computi"
MAX_VERSIONI = 30
MAX_CONTRATTI = 300
CAMBIATA = "La simulazione è stata modificata da un'altra finestra o da un collega: ricaricala prima di continuare"

bp.register_error_handler(A.ErroreArchivio, BIM.errore_archivio)
bp.register_error_handler(X.RicercaNonValida, lambda e: ({"detail": str(e)}, NON_VALIDO))


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("bim", livello, scheda=lambda _k: "visualizzatore")


class Filtro(BaseModel):
    campo: str = Field(max_length=300)
    op: Literal[X.OPERATORI] = "="
    valore: str | float | int | bool | None = None


class Elementi(BaseModel):
    versione: str = Field(max_length=36)  # bim_versioni.id aperta nel visualizzatore
    aggiungi: list[str] = Field(default_factory=list, max_length=S.MAX_GUID)
    togli: list[str] = Field(default_factory=list, max_length=S.MAX_GUID)
    togli_persi: bool = False
    filtri: list[Filtro] | None = Field(None, max_length=20)  # assente: la regola resta com'è; vuoto: si toglie
    modo: Literal["tutti", "uno"] = "tutti"


class Voce(BaseModel):
    attivita_id: str = Field(max_length=36)
    tipo: Literal["costruzione", "demolizione", "provvisorio", "solo_tempo"] | None = None  # assente: quello di prima
    elementi: list[Elementi] = Field(default_factory=list, max_length=MAX_VERSIONI)


class Collega(BaseModel):
    versione: int  # della simulazione; 0 se non c'è ancora
    versioni: list[str] = Field(default_factory=list, max_length=MAX_VERSIONI)  # aperte: per la risposta
    voci: list[Voce] = Field(min_length=1, max_length=C.MAX_ATTIVITA)


class Modifica(BaseModel):
    versione: int
    versioni: list[str] = Field(default_factory=list, max_length=MAX_VERSIONI)


class Sposta(Modifica):
    attivita_id: str = Field(max_length=36)


class Proposta(BaseModel):
    versioni: list[str] = Field(min_length=1, max_length=MAX_VERSIONI)
    bozza_id: str = Field(max_length=36)
    per: Literal["categorie", "capitoli"] = S.CATEGORIE


# --------------------------------------------------------------------------- letture


@dataclass
class Puo:
    cronoprogramma: bool
    importi: bool


async def _puo() -> Puo:
    cronoprogramma = G.basta(await permesso(CRONOPROGRAMMA), G.MOSTRA)
    return Puo(cronoprogramma, cronoprogramma and G.basta(await permesso(SAL), G.MOSTRA))


async def _visibile(contratto_id: int) -> bool:
    return (await rd.permessi(db(), db_dati_ente(), utente(), ente_id())).contratto_visibile(str(contratto_id))


async def _per_scrivere(contratto_id: int) -> Contratto:
    await verifica_voce(CRONOPROGRAMMA, G.MOSTRA)
    c = await leggi_contratto(contratto_id)
    if not await _visibile(contratto_id):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi preparare solo la simulazione dei tuoi contratti")
    return c


def _elenco_versioni() -> list[str]:
    ids = list(dict.fromkeys(x for x in (request.args.get("versioni") or "").split(",") if x))
    if len(ids) > MAX_VERSIONI:
        raise ErroreApi(NON_VALIDO, f"Al massimo {MAX_VERSIONI} modelli insieme")
    return ids


@dataclass
class Aperta:
    """Una versione di modello aperta nel visualizzatore."""

    versione: BimVersione
    modello: BimModello
    percorso: Path


async def _aperte(ids: list[str]) -> list[Aperta]:
    out = []
    for i in dict.fromkeys(ids):
        v = await BIM._versione(i, pronta=True)
        out.append(Aperta(v, await BIM._modello(v.modello_id), await BIM._file_versione(v, A.INDICE)))
    return out


async def _simulazione(contratto_id: int) -> BimSimulazione | None:
    return await db().scalar(select(BimSimulazione).where(BimSimulazione.ente_id == ente_id(), BimSimulazione.contratto_id == contratto_id))


async def _righe(s: BimSimulazione | None) -> tuple[list[BimSimulazioneAttivita], dict[str, list[BimSimulazioneElementi]]]:
    """Attività collegate e, per ognuna, i suoi elementi modello per modello."""
    if s is None:
        return [], {}
    righe = list((await db().scalars(select(BimSimulazioneAttivita).where(BimSimulazioneAttivita.simulazione_id == s.id, BimSimulazioneAttivita.eliminato_il.is_(None))
                                     .order_by(BimSimulazioneAttivita.codice, BimSimulazioneAttivita.id))).all())  # fmt: skip
    elementi: dict[str, list[BimSimulazioneElementi]] = {r.id: [] for r in righe}
    for e in (await db().scalars(select(BimSimulazioneElementi).join(BimSimulazioneAttivita, BimSimulazioneAttivita.id == BimSimulazioneElementi.collegamento_id).where(
            BimSimulazioneAttivita.simulazione_id == s.id, BimSimulazioneAttivita.eliminato_il.is_(None), BimSimulazioneElementi.eliminato_il.is_(None)))).all():  # fmt: skip
        elementi[e.collegamento_id].append(e)
    return righe, elementi


def _legame(r: BimSimulazioneAttivita) -> S.Legame:
    return S.Legame(r.id, r.attivita_id, r.codice, r.nome, r.tipo)


async def _vigente(contratto_id: int) -> Cronoprogramma | None:
    return await db().scalar(select(Cronoprogramma).where(Cronoprogramma.ente_id == ente_id(), Cronoprogramma.contratto_id == contratto_id, Cronoprogramma.stato == VIGENTE,
                                                          Cronoprogramma.eliminato_il.is_(None)).order_by(Cronoprogramma.numero.desc()).limit(1))  # fmt: skip


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


@dataclass
class Situazione:
    """Tutto ciò che serve a rispondere e a scaricare, letto una volta."""

    contratto: Contratto
    simulazione: BimSimulazione | None
    cronoprogramma: Cronoprogramma | None
    attivita: list[C.Attivita]
    righe: list[BimSimulazioneAttivita]
    elementi: dict[str, list[BimSimulazioneElementi]]
    ritrovate: list[S.Ritrovata]
    aperte: list[Aperta]
    presi: dict[str, dict[str, S.Presi]]  # versione del modello -> collegamento -> elementi


async def _situazione(contratto_id: int, versioni: list[str], puo: Puo) -> Situazione:
    c = await leggi_contratto(contratto_id)
    s = await _simulazione(contratto_id)
    righe, elementi = await _righe(s)
    if not puo.cronoprogramma and not righe:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Per questo contratto non c'è ancora una simulazione. Per prepararla serve anche il permesso su Procedimento → Esecuzione")
    vigente = await _vigente(contratto_id)
    attivita = await C.attivita_vigenti(db(), ente_id(), str(contratto_id))
    aperte = await _aperte(versioni)
    await BIM._libera()  # gli indici grandi si leggono in qualche secondo: niente transazioni aperte
    ritrovate = S.ritrova([_legame(r) for r in righe], attivita)

    def leggi() -> dict[str, dict[str, S.Presi]]:
        out = {}
        for a in aperte:
            scelte = {k: S.Scelta(e.filtri, e.modo, e.guid or []) for k, ee in elementi.items() for e in ee if e.modello_id == a.modello.id}
            out[a.versione.id] = S.leggi_elementi(scelte, BIM._indici().elementi(a.percorso)) if scelte else {}
        return out

    return Situazione(c, s, vigente, attivita, righe, elementi, ritrovate, aperte, await asyncio.to_thread(leggi))


async def _nomi_persi(s: Situazione) -> dict[str, str]:
    """Come si chiamavano gli elementi che non ci sono più: si legge la versione del modello dell'ultima modifica, se c'è ancora."""
    cercati: dict[str, set[str]] = {}
    for a in s.aperte:
        for k, p in s.presi[a.versione.id].items():
            if p.persi and (e := next((x for x in s.elementi[k] if x.modello_id == a.modello.id), None)) is not None and e.versione_id:
                cercati.setdefault(e.versione_id, set()).update(p.persi[: S.MOSTRATI])
    out: dict[str, str] = {}
    for versione, guid in cercati.items():
        try:
            v = await BIM._versione(versione, pronta=True)
            percorso = await BIM._file_versione(v, A.INDICE)
            await BIM._libera()
            out |= await asyncio.to_thread(lambda p=percorso, g=guid: S.nomi(g, BIM._indici().elementi(p)))
        except (ErroreApi, A.ErroreArchivio):
            continue  # restano i soli GUID
    return out


async def _sal(contratto_id: int) -> tuple[list[dict[str, Any]], int]:
    righe = (await db().execute(select(Sal.ordine_id, Sal.data, Sal.numero, Sal.totale).where(Sal.ente_id == ente_id(), Sal.contratto_id == contratto_id, Sal.eliminato_il.is_(None)))).all()
    return E.serie_sal([tuple(r) for r in righe])


async def _economia(s: Situazione) -> dict[str, Any]:
    giorni = await asyncio.to_thread(S.previsto_per_giorno, s.attivita)
    punti, fuori = await _sal(s.contratto.id)
    avvisi = []
    if giorni is None:
        avvisi.append("Nessuna attività ha insieme date e importo: la curva degli importi non c'è" if not E.con_importo(s.attivita) else
                      "Il cronoprogramma dura troppi anni: la curva degli importi non si calcola")  # fmt: skip
    if resto := E.esclusi(s.attivita):
        avvisi.append(f"Attività senza date per {euro(resto)} €: non sono nella curva")
    if fuori:
        avvisi.append(f"{fuori} SAL senza data o senza importo: non sono contati")
    return {"dal": _iso(giorni[0]) if giorni else None, "previsto": [testo(x) for x in giorni[1]] if giorni else [],
            "sal": [{"data": _iso(p["data"]), "numero": p["numero"], "importo": testo(p["importo"])} for p in punti], "avvisi": avvisi}  # fmt: skip


def _attivita_json(a: C.Attivita, puo: Puo) -> dict[str, Any]:
    out = {"id": a.id, "codice": a.codice, "nome": a.nome, "livello": a.livello, "gruppo": a.gruppo, "padre_id": a.padre_id, "inizio": _iso(a.inizio), "fine": _iso(a.fine),
           "cardine": a.cardine}  # fmt: skip
    if puo.cronoprogramma:
        out["avanzamento"] = testo(cent(a.avanzamento))
    if puo.importi:
        out["importo"] = testo(a.importo)
    return out


async def _risposta(s: Situazione, puo: Puo) -> dict[str, Any]:
    nomi = await _nomi_persi(s)
    titoli = dict((await db().execute(select(BimModello.id, BimModello.titolo).where(
        BimModello.ente_id == ente_id(), BimModello.id.in_({e.modello_id for ee in s.elementi.values() for e in ee}), BimModello.eliminato_il.is_(None)))).all())  # fmt: skip
    aperti = {a.modello.id for a in s.aperte}
    collegamenti, persi, da_confermare = [], [], 0
    for r in s.ritrovate:
        x, elementi = r.legame, s.elementi[r.legame.id]
        if r.attivita is None:
            persi.append({"id": x.id, "codice": x.codice, "nome": x.nome, "tipo": x.tipo, "motivo": r.motivo, "scelti": sum(len(e.guid or []) for e in elementi),
                          "regole": sum(1 for e in elementi if e.filtri)})  # fmt: skip
            continue
        da_confermare += r.come != "id" or (x.codice, x.nome) != (r.attivita.codice, r.attivita.nome)
        modelli = []
        for a in s.aperte:
            e = next((e for e in elementi if e.modello_id == a.modello.id), None)
            if e is None:
                continue
            p = s.presi[a.versione.id][x.id]
            modelli.append({"versione": a.versione.id, "filtri": e.filtri or [], "modo": e.modo, "da_regola": p.da_regola, "a_mano": p.a_mano, "errore": p.errore,
                            "n_persi": len(p.persi), "persi": [{"guid": g, "nome": nomi.get(g)} for g in p.persi[: S.MOSTRATI]]})  # fmt: skip
        collegamenti.append({"id": x.id, "attivita_id": r.attivita.id, "tipo": x.tipo, "da_controllare": r.motivo or None, "modelli": modelli,
                             "altri_modelli": sorted(titoli[e.modello_id] for e in elementi if e.modello_id not in aperti and e.modello_id in titoli)})  # fmt: skip
    collegate = {x["attivita_id"] for x in collegamenti}
    viste = s.attivita if puo.cronoprogramma else [a for a in s.attivita if a.id in collegate]
    v = s.cronoprogramma
    datate = [a for a in s.attivita if not a.gruppo and a.inizio and a.fine]
    out = {
        "contratto": {"id": s.contratto.id, "codice": s.contratto.codice, "titolo": s.contratto.titolo}, "versione": s.simulazione.versione if s.simulazione else 0,
        "permessi": {"cronoprogramma": puo.cronoprogramma, "importi": puo.importi,
                     "collega": puo.cronoprogramma and G.basta(await permesso("bim.visualizzatore"), G.USA) and await _visibile(s.contratto.id)},
        "cronoprogramma": {"id": v.id, "numero": v.numero, "nome": v.nome, "modificato_il": _iso(v.updated_at)} if v else None, "oggi": _iso(date.today()),
        "dal": _iso(min(a.inizio for a in datate)) if datate else None, "al": _iso(max(a.fine for a in datate)) if datate else None,
        "attivita": [_attivita_json(a, puo) for a in viste], "attivita_non_collegate": sum(1 for a in s.attivita if not a.gruppo and a.id not in collegate),
        "collegamenti": collegamenti, "persi": persi, "da_confermare": da_confermare,
    }  # fmt: skip
    if puo.importi:
        out["economia"] = await _economia(s)
    return out


async def _intera(contratto_id: int, versioni: list[str]) -> dict[str, Any]:
    puo = await _puo()
    return await _risposta(await _situazione(contratto_id, versioni, puo), puo)


@bp.get("/contratti")
@_scheda()
async def contratti():
    """Quelli dei modelli aperti (`versioni`), quelli con un cronoprogramma vigente e quelli con una simulazione. Senza il permesso sul cronoprogramma solo
    gli ultimi."""
    richiede_ente_dati()
    puo = await _puo()
    con = set((await db().scalars(select(BimSimulazione.contratto_id).join(BimSimulazioneAttivita, BimSimulazioneAttivita.simulazione_id == BimSimulazione.id).where(
        BimSimulazione.ente_id == ente_id(), BimSimulazioneAttivita.eliminato_il.is_(None)))).all())  # fmt: skip
    vigenti = set((await db().scalars(select(Cronoprogramma.contratto_id).where(Cronoprogramma.ente_id == ente_id(), Cronoprogramma.stato == VIGENTE,
                                                                               Cronoprogramma.eliminato_il.is_(None)))).all())  # fmt: skip
    dei_modelli = set((await db().scalars(select(BimModello.contratto_id).join(BimVersione, BimVersione.modello_id == BimModello.id).where(
        BimModello.ente_id == ente_id(), BimVersione.id.in_(_elenco_versioni()), BimModello.contratto_id.is_not(None)))).all())  # fmt: skip
    ids = con | vigenti | dei_modelli if puo.cronoprogramma else con
    q = select(Contratto.id, Contratto.codice, Contratto.titolo).where(Contratto.id.in_(ids))
    for parola in (request.args.get("q") or "").split()[:6]:
        q = q.where(or_(Contratto.codice.contains(parola, autoescape=True), Contratto.titolo.contains(parola, autoescape=True)))
    trovati = (await db_dati().execute(q)).all() if ids else []
    righe = [{"id": i, "codice": c, "titolo": t, "del_modello": i in dei_modelli, "cronoprogramma": i in vigenti, "simulazione": i in con} for i, c, t in trovati]
    righe.sort(key=lambda r: (not r["del_modello"], not r["simulazione"], r["codice"] or "", r["id"]))
    return {"contratti": righe[:MAX_CONTRATTI], "totale": len(righe)}


@bp.get("/<int:contratto_id>")
@_scheda()
async def leggi(contratto_id: int):
    return await _intera(contratto_id, _elenco_versioni())


# --------------------------------------------------------------------------- scrittura


async def _tocca(contratto_id: int, attesa: int) -> BimSimulazione:
    """Porta avanti la versione della simulazione se è ancora quella attesa, altrimenti 409; la prima volta la crea."""
    s = await _simulazione(contratto_id)
    if s is None:
        if attesa:
            raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATA)
        s = BimSimulazione(ente_id=ente_id(), contratto_id=contratto_id, versione=1, creato_da=utente().username, creato_il=adesso(), aggiornato_il=adesso())
        db().add(s)
        try:
            await db().flush()
        except IntegrityError as e:  # l'ha creata un collega nello stesso momento
            await db().rollback()
            raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATA) from e
        return s
    r = await db().execute(update(BimSimulazione).where(BimSimulazione.id == s.id, BimSimulazione.versione == attesa).values(
        versione=attesa + 1, modificato_da=utente().username, aggiornato_il=adesso()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATA)
    await db().refresh(s)
    return s


def _aggiorna(r: BimSimulazioneAttivita, a: C.Attivita) -> None:
    r.attivita_id, r.codice, r.nome = a.id, a.codice, a.nome


async def _pronte_a_scrivere(contratto_id: int, attesa: int):
    """(simulazione, attività scrivibili per id, righe per attività ritrovata, elementi). L'attività di un gruppo non si collega."""
    attivita = await C.attivita_vigenti(db(), ente_id(), str(contratto_id))
    s = await _tocca(contratto_id, attesa)
    righe, elementi = await _righe(s)
    per_riga = {r.id: r for r in righe}
    collegate = {x.attivita.id: per_riga[x.legame.id] for x in S.ritrova([_legame(r) for r in righe], attivita) if x.attivita is not None}
    return s, {a.id: a for a in attivita if not a.gruppo}, collegate, elementi


@bp.post("/<int:contratto_id>/collega")
@_scheda(G.USA)
async def collega(contratto_id: int):
    """Tipo, regola ed elementi delle attività indicate; il resto non cambia. Gli elementi si aggiungono e si tolgono, non si riscrivono per intero."""
    await _per_scrivere(contratto_id)
    m = corpo(Collega)
    aperte = {a.versione.id: a for a in await _aperte([e.versione for v in m.voci for e in v.elementi])}
    for e in (e for v in m.voci for e in v.elementi):
        if e.filtri:
            S.controlla_regola([f.model_dump() for f in e.filtri], e.modo)
    await BIM._libera()
    presenti = await asyncio.to_thread(lambda: {k: {e.get("guid") for _, e in BIM._indici().elementi(a.percorso)} for k, a in aperte.items()})
    if n := len({(e.versione, g) for v in m.voci for e in v.elementi for g in e.aggiungi if g not in presenti[e.versione]}):
        raise ErroreApi(NON_VALIDO, f"{n} elementi non sono in questa versione del modello: riapri il modello e riprova")
    s, attivita, collegate, elementi = await _pronte_a_scrivere(contratto_id, m.versione)
    cambi = Counter()
    for voce in m.voci:
        a = attivita.get(voce.attivita_id)
        if a is None:
            raise ErroreApi(NON_VALIDO, "Un'attività scelta non è nel cronoprogramma vigente, o è un gruppo: ricarica la simulazione")
        r = collegate.get(a.id)
        if r is None:
            r = collegate[a.id] = BimSimulazioneAttivita(simulazione_id=s.id, attivita_id=a.id, codice=a.codice, nome=a.nome, tipo=S.COSTRUZIONE)
            db().add(r)
            await db().flush()
            elementi[r.id] = []
        _aggiorna(r, a)
        r.tipo = voce.tipo or r.tipo
        r.eliminato_il = None  # la stessa attività può tornare due volte nella richiesta
        for e in voce.elementi:
            if r.tipo == S.SOLO_TEMPO and (e.aggiungi or e.filtri):
                raise ErroreApi(NON_VALIDO, f"«{a.nome[:100]}» è di solo tempo: non ha elementi. Cambia prima il tipo")
            aperta = aperte[e.versione]
            riga = next((x for x in elementi[r.id] if x.modello_id == aperta.modello.id), None)
            if riga is None:
                riga = BimSimulazioneElementi(collegamento_id=r.id, modello_id=aperta.modello.id, modo="tutti", guid=[])
                db().add(riga)
                elementi[r.id].append(riga)
            via, prima = set(e.togli), list(riga.guid or [])
            if e.togli_persi:
                via |= set(prima) - presenti[e.versione]
            nuovi = list(dict.fromkeys([g for g in prima if g not in via] + e.aggiungi))
            if len(nuovi) > S.MAX_GUID:
                raise ErroreApi(NON_VALIDO, f"Al massimo {S.MAX_GUID} elementi scelti per attività: usa una regola")
            cambi["aggiunti"] += len(set(nuovi) - set(prima))
            cambi["tolti"] += len(set(prima) - set(nuovi))
            riga.guid = nuovi
            if riga.versione_id is None or set(nuovi) <= presenti[e.versione]:
                riga.versione_id = aperta.versione.id  # con dei persi resta la versione in cui c'erano: da lì si legge il loro nome
            if e.filtri is not None:
                riga.filtri, riga.modo = [f.model_dump() for f in e.filtri] or None, e.modo
                cambi["regole"] += 1
            if not riga.guid and not riga.filtri:
                riga.eliminato_il = adesso()
                elementi[r.id].remove(riga)
        if r.tipo == S.COSTRUZIONE and not elementi[r.id]:
            r.eliminato_il = adesso()  # come se non si fosse mai collegata
    audit(db(), utente(), "bim_simulazioni", s.id, "COLLEGATA", {"contratto_id": contratto_id, "attivita": len(m.voci), **cambi})
    await db().commit()
    return await _intera(contratto_id, m.versioni)


@bp.post("/<int:contratto_id>/riallinea")
@_scheda(G.USA)
async def riallinea(contratto_id: int):
    """Scrive nei collegamenti le attività ritrovate nel cronoprogramma di adesso, così la prossima versione si confronta con questa."""
    await _per_scrivere(contratto_id)
    m = corpo(Modifica)
    s, attivita, collegate, _ = await _pronte_a_scrivere(contratto_id, m.versione)
    n = 0
    for k, r in collegate.items():
        a = attivita[k]
        n += (r.attivita_id, r.codice, r.nome) != (a.id, a.codice, a.nome)
        _aggiorna(r, a)
    audit(db(), utente(), "bim_simulazioni", s.id, "RIALLINEATA", {"contratto_id": contratto_id, "attivita": n})
    await db().commit()
    return await _intera(contratto_id, m.versioni)


async def _collegamento(s: BimSimulazione, id_: str) -> BimSimulazioneAttivita:
    r = await db().get(BimSimulazioneAttivita, id_)
    if r is None or r.simulazione_id != s.id or r.eliminato_il is not None:
        await db().rollback()
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Collegamento non trovato")
    return r


@bp.post("/<int:contratto_id>/collegamenti/<collegamento_id>/sposta")
@_scheda(G.USA)
async def sposta(contratto_id: int, collegamento_id: str):
    await _per_scrivere(contratto_id)
    m = corpo(Sposta)
    s, attivita, collegate, _ = await _pronte_a_scrivere(contratto_id, m.versione)
    r, a = await _collegamento(s, collegamento_id), attivita.get(m.attivita_id)
    if a is None:
        raise ErroreApi(NON_VALIDO, "L'attività scelta non è nel cronoprogramma vigente, o è un gruppo")
    if (altra := collegate.get(a.id)) is not None and altra.id != r.id:
        raise ErroreApi(NON_VALIDO, f"«{a.nome[:100]}» ha già i suoi elementi: scegli un'altra attività, o togli prima quel collegamento")
    prima = f"{r.codice} {r.nome}"
    _aggiorna(r, a)
    audit(db(), utente(), "bim_simulazioni", s.id, "SPOSTATA", {"contratto_id": contratto_id, "da": prima[:200], "a": f"{a.codice} {a.nome}"[:200]})
    await db().commit()
    return await _intera(contratto_id, m.versioni)


@bp.delete("/<int:contratto_id>/collegamenti/<collegamento_id>")
@_scheda(G.USA)
async def togli_collegamento(contratto_id: int, collegamento_id: str):
    await _per_scrivere(contratto_id)
    if not (grezza := request.args.get("versione") or "").isdecimal():
        raise ErroreApi(NON_VALIDO, "Manca la versione della simulazione")
    s = await _tocca(contratto_id, int(grezza))
    r = await _collegamento(s, collegamento_id)
    r.eliminato_il = adesso()
    audit(db(), utente(), "bim_simulazioni", s.id, "TOLTA", {"contratto_id": contratto_id, "attivita": f"{r.codice} {r.nome}"[:200]})
    await db().commit()
    return await _intera(contratto_id, _elenco_versioni())


# --------------------------------------------------------------------------- dal computo


async def _per_i_computi(contratto_id: int) -> None:
    await verifica_voce(CRONOPROGRAMMA, G.MOSTRA)
    await verifica_voce(SAL, G.MOSTRA)
    await leggi_contratto(contratto_id)


async def _modelli_delle_versioni(ids: set[str]) -> dict[str, str]:
    return dict((await db().execute(select(BimVersione.id, BimVersione.modello_id).where(BimVersione.ente_id == ente_id(), BimVersione.id.in_(ids)))).all()) if ids else {}


@bp.get("/<int:contratto_id>/computi")
@_scheda()
async def computi(contratto_id: int):
    """I computi in preparazione del contratto con misure prese dai modelli aperti (`versioni`), qualunque ne fosse la versione."""
    await _per_i_computi(contratto_id)
    aperti = set((await _modelli_delle_versioni(set(_elenco_versioni()))).values())
    bozze = (await db().scalars(select(BozzaComputo).where(BozzaComputo.ente_id == ente_id(), BozzaComputo.contratto_id == contratto_id, BozzaComputo.eliminato_il.is_(None))
                                .order_by(BozzaComputo.updated_at.desc()))).all()  # fmt: skip
    fonti = {b.id: O.fonti(b.dati or {}, O.IFC) for b in bozze}
    modelli = await _modelli_delle_versioni({v for f in fonti.values() for v in f})
    righe = [{"id": b.id, "titolo": b.titolo, "misure": n} for b in bozze if (n := sum(k for v, k in fonti[b.id].items() if modelli.get(v) in aperti))]
    return {"computi": righe, "altri": len(bozze) - len(righe)}


@bp.post("/<int:contratto_id>/proposta")
@_scheda()
async def proposta(contratto_id: int):
    """Gli elementi di ogni categoria (o capitolo) del computo e l'attività con lo stesso nome. Non salva nulla: conferma chi prepara la simulazione."""
    await _per_i_computi(contratto_id)
    m = corpo(Proposta)
    b = await db().get(BozzaComputo, m.bozza_id)
    if b is None or b.ente_id != ente_id() or b.contratto_id != contratto_id or b.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Computo non trovato in questo contratto")
    aperte = await _aperte(m.versioni)
    attivita = await C.attivita_vigenti(db(), ente_id(), str(contratto_id))
    proposte = await asyncio.to_thread(S.proponi, b.dati or {}, m.per, attivita)
    modelli = await _modelli_delle_versioni({v for p in proposte for v in p.guid})
    await BIM._libera()

    def righe() -> list[dict[str, Any]]:
        presenti = {a.versione.id: {e.get("guid") for _, e in BIM._indici().elementi(a.percorso)} for a in aperte}
        out = []
        for p in proposte:
            trovati, persi = [], 0
            for a in aperte:
                guid = list(dict.fromkeys(g for v, gg in p.guid.items() if modelli.get(v) == a.modello.id for g in gg))
                buoni = [g for g in guid if g in presenti[a.versione.id]]
                persi += len(guid) - len(buoni)
                if buoni:
                    trovati.append({"versione": a.versione.id, "guid": buoni})
            if trovati or persi:
                out.append({"gruppo": p.gruppo, "attivita_id": p.attivita.id if p.attivita else None, "motivo": p.motivo, "modelli": trovati,
                            "elementi": sum(len(x["guid"]) for x in trovati), "non_trovati": persi, "detrazioni": p.detrazioni})  # fmt: skip
        return out

    return {"computo": b.titolo, "righe": await asyncio.to_thread(righe)}


# --------------------------------------------------------------------------- tabella


def _numero(x: Decimal | None) -> float | None:
    return None if x is None else float(x)


@bp.get("/<int:contratto_id>/tabella")
@_scheda(G.USA)
async def tabella(contratto_id: int):
    """La situazione alla data (`giorno`, predefinito oggi). `elenco`: attivita, una riga per attività con gli importi per chi può; elementi, una riga per
    ogni coppia elemento-attività, senza importi: l'importo è dell'attività e non si divide fra i suoi elementi."""
    formato = formato_foglio("xlsx")
    elenco = request.args.get("elenco") or "attivita"
    if elenco not in ("attivita", "elementi"):
        raise ErroreApi(NON_VALIDO, "Elenco: attivita o elementi")
    oggi = date.today()
    try:
        giorno = date.fromisoformat(request.args.get("giorno") or oggi.isoformat())
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, "Data non valida") from e
    versioni = _elenco_versioni()
    if not versioni:
        raise ErroreApi(NON_VALIDO, "Indica almeno un modello aperto")
    puo = await _puo()
    s = await _situazione(contratto_id, versioni, puo)
    collegate = {r.attivita.id: r for r in s.ritrovate if r.attivita is not None}
    foglie = [a for a in s.attivita if not a.gruppo and (puo.cronoprogramma or a.id in collegate)]
    tipi = {k: r.legame.tipo for k, r in collegate.items()}

    def dei_modelli() -> list[tuple[Aperta, list[dict[str, Any]]]]:
        out = []
        for a in s.aperte:
            presi = {k: s.presi[a.versione.id][r.legame.id].tutti for k, r in collegate.items() if r.legame.id in s.presi[a.versione.id] and tipi[k] != S.SOLO_TEMPO}
            out.append((a, S.elementi_per_attivita(presi, BIM._indici().elementi(a.percorso))))
        return out

    modelli = await asyncio.to_thread(dei_modelli)
    nome = L.nome_sicuro("Simulazione", s.contratto.codice or contratto_id, giorno.isoformat(), "elementi" if elenco == "elementi" else "")
    per_id = {a.id: a for a in foglie}

    if elenco == "elementi":
        righe = []
        for a, ee in modelli:
            for e in ee:
                att = [per_id[k] for k in e["attivita"]]
                stato = S.STATI[S.stato([(tipi[x.id], x.inizio, x.fine) for x in att], giorno)]
                base = [a.modello.titolo, a.versione.numero, e["classe"], e["nome"], e["tipo"], e["piano"], e["guid"], stato]
                righe += [base + [x.codice, x.nome, S.TIPI[tipi[x.id]], x.inizio, x.fine] for x in att] or [base + [None] * 5]
        if len(righe) > fogli.MAX_RIGHE:
            raise ErroreApi(NON_VALIDO, f"Sono {len(righe)} righe, un foglio ne tiene {fogli.MAX_RIGHE}: apri un modello alla volta")
        titoli = ["Modello", "Versione", "Classe", "Elemento", "Tipo", "Piano", "GUID", f"Stato al {giorno:%d/%m/%Y}", "Codice attività", "Attività", "Tipo di attività", "Inizio", "Fine"]
        return allegato_foglio(titoli, righe, nome, formato, "Elementi")

    conto = Counter(k for _, ee in modelli for e in ee for k in e["attivita"])
    senza = sum(1 for _, ee in modelli for e in ee if not e["attivita"])
    titoli = ["Codice", "Attività", "Tipo", "Inizio", "Fine", f"Stato al {giorno:%d/%m/%Y}", "Elementi nei modelli aperti"]
    if puo.cronoprogramma:
        titoli += ["Tempo trascorso %", f"Avanzamento % registrato al {oggi:%d/%m/%Y}", "Confronto"]
    if puo.importi:
        titoli += ["Importo", f"Importo previsto al {giorno:%d/%m/%Y}"]
    righe = []
    for a in foglie:
        x = [a.codice, a.nome, S.TIPI[tipi.get(a.id, S.COSTRUZIONE)] if a.id in tipi else "Non collegata", a.inizio, a.fine, S.STATI_ATTIVITA[S.stato_attivita(a, giorno)], conto[a.id]]
        if puo.cronoprogramma:
            p, c = S.previsto(a, giorno), S.confronto(a, giorno, oggi)
            x += [_numero(cent(p)) if p is not None else None, _numero(cent(a.avanzamento)), {"indietro": "Indietro", "avanti": "Avanti", "in_linea": "In linea"}.get(c or "")]
        if puo.importi:
            x += [_numero(a.importo), _numero(cent(E.maturato([a], giorno))) if a.importo and a.inizio and a.fine else None]
        righe.append(x)
    vuote = len(titoli) - 2
    in_fondo = [[None, "Elementi senza attività", None, None, None, None, senza] + [None] * (len(titoli) - 7)]
    if puo.importi:
        # il totale è quello della curva: la somma delle righe arrotondate può differire di qualche centesimo
        in_fondo.append([None, f"Importo previsto cumulato al {giorno:%d/%m/%Y}"] + [None] * (vuote - 1) + [_numero(cent(E.maturato(E.con_importo(s.attivita), giorno)))])
        p = S.alla_data((await _sal(contratto_id))[0], giorno)
        in_fondo.append([None, f"SAL registrati fino al {giorno:%d/%m/%Y}" + (f": n. {p['numero']} del {p['data']:%d/%m/%Y}" if p else ": nessuno")] + [None] * (vuote - 1)
                        + [_numero(p["importo"]) if p else None])  # fmt: skip
    return allegato_foglio(titoli, righe + in_fondo, nome, formato, "Attività")
