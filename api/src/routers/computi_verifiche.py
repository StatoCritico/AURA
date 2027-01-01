"""AURA – Contabilità, controlli di un computo (31/12/2026, progettazione/aura_computi_controlli.md): prezzi contro un prezzario, passaggio
a un altro prezzario, categorie SOA con manodopera e sicurezza. Tutto sotto /api/v1/contabilita/computi-verifiche.

`oggetto` è «file» (XPWE) o «bozza» (computo in preparazione). Il computo di partenza non si modifica mai: il passaggio a un altro
prezzario crea una bozza nuova."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from typing import Any

import computi_comune as CC
import contabilita_lavori as L
from auth.gruppi import richiede_voce
from computi_comune import SCHEDA
from contabilita_lavori import nome_sicuro
from deps import audit, db, db_dati, ente_id, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from routers.contabilita_bozze import _indice, _voci
from routers.contabilita_prezzari import _miei, _prezzario, validita
from sqlalchemy import select
from web import ErroreApi, allegato, corpo

from common.contabilita import bozze_copia
from common.contabilita import cambio_prezzario as CP
from common.contabilita import categorie_soa as SOA
from common.contabilita import classificazione as C
from common.contabilita import computo_bozza as B
from common.contabilita import documenti as D
from common.contabilita import prezzari as P
from common.contabilita import prezzari_lettura as PL
from common.contabilita import verifica_prezzi as V
from common.contabilita.certificati import per_json
from common.contabilita.modelli import BozzaComputo, Prezzario, VocePrezzario
from common.contabilita.numeri import testo
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Contratto

bp = Blueprint("computi_verifiche", __name__, url_prefix="/api/v1/contabilita/computi-verifiche")
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- 9. controllo dei prezzi


async def _predefinito(c: CC.Computo) -> tuple[str | None, str | None]:
    """(prezzario da proporre, perché): quello del contratto, altrimenti quello della bozza."""
    if c.ambito is not None:
        k = c.ambito.contratto
        p = (await P.applicabili(db(), db_dati(), [k], await colonne_presenti(db_dati(), Contratto))).get(k.id)
        if p:
            return p["id"], "Prezzario del contratto" + (", dall'accordo quadro" if p["ereditato"] else "")
    return (c.bozza.prezzario_id, "Prezzario del computo") if c.bozza else (None, None)


@bp.get("/<oggetto>/<id_>/prezzari")
@richiede_voce(SCHEDA, "mostra")
async def prezzari(oggetto: str, id_: str):
    """I prezzari dell'ente fra cui scegliere, con quello proposto."""
    c = await CC.computo(oggetto, id_)
    predefinito, perche = await _predefinito(c)
    righe = (await db().scalars(_miei().where(Prezzario.numero_voci > 0).order_by(Prezzario.anno.desc(), Prezzario.nome))).all()
    return {"prezzari": [{"id": p.id, "nome": p.nome, "anno": p.anno, "tipo": P.TIPI.get(p.tipo, p.tipo), "numero_voci": p.numero_voci, "validita": validita(p)["messaggio"]} for p in righe],
            "predefinito": predefinito if any(p.id == predefinito for p in righe) else None, "perche": perche,
            "del_computo": c.bozza.prezzario_id if c.bozza else None}  # fmt: skip


async def _altrove(codici: list[str], escluso: str) -> dict[str, list[V.Altrove]]:
    """{chiave: le voci degli altri prezzari dell'ente}, prima l'edizione più recente."""
    out: dict[str, list[V.Altrove]] = {}
    chiavi = sorted({PL.chiave(c) for c in codici if c.strip()})
    vp = VocePrezzario
    for i in range(0, len(chiavi), 500):
        q = (select(vp.chiave, vp.codice, vp.prezzo, vp.analisi.is_not(None), Prezzario.nome, Prezzario.tipo).join(Prezzario, Prezzario.id == vp.prezzario_id)
             .where(Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None), Prezzario.id != escluso, vp.chiave.in_(chiavi[i : i + 500]))
             .order_by(Prezzario.anno.desc(), Prezzario.nome))  # fmt: skip
        for chiave, codice, prezzo, analisi, nome, tipo in (await db().execute(q)).all():
            out.setdefault(chiave, []).append(V.Altrove(nome, tipo, codice, prezzo, bool(analisi)))
    return out


async def _controllo(oggetto: str, id_: str) -> tuple[CC.Computo, Prezzario, V.Controllo]:
    c = await CC.computo(oggetto, id_)
    scelto = request.args.get("prezzario_id") or (await _predefinito(c))[0]
    if not scelto:
        raise ErroreApi(NON_VALIDO, "Il contratto non indica un prezzario: scegli quello con cui confrontare")
    p = await _prezzario(scelto)
    codici = [e.codice for e in c.doc.elenco if e.codice]
    indice, altrove = await P.indice(db(), p.id, codici), await _altrove(codici, p.id)
    nuovi = {v.voce_id for v, x in zip(c.doc.voci, c.voci_bozza, strict=True) if not x.get("voce_id")} if c.voci_bozza is not None else ()
    return c, p, await asyncio.to_thread(V.controlla, c.doc, indice, altrove, nuovi)


@bp.get("/<oggetto>/<id_>/prezzi")
@richiede_voce(SCHEDA, "mostra")
async def controllo_prezzi(oggetto: str, id_: str):
    """Ogni articolo del computo contro il prezzario (`prezzario_id`; vuoto: quello del contratto)."""
    c, p, r = await _controllo(oggetto, id_)
    rib = r.ribasso
    return per_json({"titolo": c.titolo, "prezzario": {"id": p.id, "nome": p.nome, "validita": validita(p)}, "totale": r.totale, "esiti": V.ESITI, "riepilogo": V.riepilogo(r),
                     "ribasso": {"percentuale": rib.percentuale, "articoli": rib.articoli, "confrontati": rib.confrontati} if rib else None, "avvisi": r.avvisi,
                     "righe": [V.riga_out(x) for x in r.righe]})  # fmt: skip


@bp.get("/<oggetto>/<id_>/prezzi/documento")
@richiede_voce(SCHEDA, "usa")
async def relazione_prezzi(oggetto: str, id_: str):
    """La relazione di controllo: `formato` pdf, xlsx, ods."""
    formato = L.formato_chiesto()
    c, p, r = await _controllo(oggetto, id_)
    doc = await asyncio.to_thread(V.documento, r, p.nome, await c.dati(), L.intestazione())
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{nome_sicuro('Controllo prezzi', c.titolo)}.{formato}")


# --------------------------------------------------------------------------- 11. passaggio a un altro prezzario


class Cambio(BaseModel):
    prezzario_id: str = Field(max_length=36)
    scelte: dict[str, int] = Field(default_factory=dict, max_length=B.MAX_VOCI)  # {chiave dell'articolo: id della voce, 0 = prezzo vecchio}
    soglia: float = Field(CP.SOGLIA, ge=0.3, le=1)
    versione: int | None = None  # della bozza di partenza


class CreaBozza(Cambio):
    titolo: str = Field(min_length=1, max_length=255)
    totale_atteso: str = Field(max_length=30)  # quello dell'anteprima: se non coincide non si crea


_ricerche: dict[str, Any] = {"indice": None, "trovati": {}}  # l'anteprima si rifà a ogni scelta: le stesse parole non si cercano due volte


def _cerca(parole: B.Indice, voci: list[Any]) -> dict[int, list[tuple[int, float, bool]]]:
    if _ricerche["indice"] is not parole:
        _ricerche.update(indice=parole, trovati={})
    trovati = _ricerche["trovati"]
    out = {}
    for e in voci:
        k = (e.testo, e.um)
        if k not in trovati:
            trovati[k] = parole.cerca(e.testo, e.um)
        out[e.id] = trovati[k]
    return out


async def _piano(c: CC.Computo, m: Cambio) -> tuple[Prezzario, CP.Piano]:
    if c.bozza and m.versione is not None and m.versione != c.bozza.versione:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il computo è stato modificato da un'altra finestra o da un collega: riaprilo")
    p = await _prezzario(m.prezzario_id)
    if not p.numero_voci:
        raise ErroreApi(NON_VALIDO, "Il prezzario scelto non ha voci")
    if len(c.doc.voci) > B.MAX_VOCI:
        raise ErroreApi(NON_VALIDO, f"Il computo ha {len(c.doc.voci)} voci: una bozza ne tiene al massimo {B.MAX_VOCI}")
    indice = await P.indice(db(), p.id, [e.codice for e in c.doc.elenco if e.codice])
    simili: dict[int, list[tuple[Any, float, bool]]] = {}
    if cercare := await asyncio.to_thread(CP.da_cercare, c.doc, indice):
        parole = await _indice(p)
        trovati = await asyncio.to_thread(_cerca, parole, cercare)
        voci = await _voci({i for x in trovati.values() for i, s, _ in x if s >= m.soglia}, p.id)
        simili = {k: [(voci[i], s, u) for i, s, u in x if i in voci] for k, x in trovati.items()}
    scelte: dict[str, Any] = {k: CP.LASCIA for k, i in m.scelte.items() if not i}
    prese = await _voci({i for i in m.scelte.values() if i}, p.id)
    for k, i in m.scelte.items():
        if i:
            if i not in prese:
                raise ErroreApi(NON_VALIDO, "Una delle voci scelte non è nel prezzario indicato")
            scelte[k] = prese[i]
    return p, await asyncio.to_thread(CP.pianifica, c.doc, indice, simili, scelte, m.soglia)


def _voce(v: Any, somiglianza: float | None = None, um_uguale: bool | None = None) -> dict[str, Any]:
    out = {"id": v.id, "codice": v.codice, "descrizione": v.descrizione[:600], "um": v.um, "prezzo": testo(v.prezzo)}
    return out if somiglianza is None else {**out, "somiglianza": round(somiglianza * 100), "um_uguale": um_uguale}


@bp.post("/<oggetto>/<id_>/cambio")
@richiede_voce(SCHEDA, "mostra")
async def anteprima_cambio(oggetto: str, id_: str):
    """Il computo con i prezzi di un altro prezzario: totale prima e dopo, voce per voce. Non salva nulla."""
    m = corpo(Cambio)
    c = await CC.computo(oggetto, id_)
    p, x = await _piano(c, m)
    conta: dict[str, int] = dict.fromkeys(CP.STATI, 0)
    for r in x.righe:
        conta[r.stato] += 1
    return per_json({"titolo": c.titolo, "prezzario": {"id": p.id, "nome": p.nome, "validita": validita(p)}, "versione": c.bozza.versione if c.bozza else None, "totale": x.totale,
                     "totale_nuovo": x.totale_nuovo, "differenza": x.totale_nuovo - x.totale, "conteggi": conta, "stati": CP.STATI, "metodi": CP.METODI, "categorie": x.categorie, "avvisi": x.avvisi,
                     "righe": [{"chiave": r.chiave, "codice": r.voce.codice, "descrizione": r.voce.testo[:600], "um": r.voce.um, "prezzo": r.voce.prezzo, "voci": r.voci, "importo": r.importo,
                                "importo_nuovo": r.importo_nuovo, "differenza": r.differenza, "stato": r.stato, "metodo": r.metodo, "motivo": r.motivo,
                                "nuova": _voce(r.trovata) if r.trovata is not None else None, "candidati": [_voce(*y) for y in r.candidati]} for r in x.righe]})  # fmt: skip


@bp.post("/<oggetto>/<id_>/cambio/crea")
@richiede_voce(SCHEDA, "usa")
async def crea_da_cambio(oggetto: str, id_: str):
    """La bozza nuova con i prezzi dell'anteprima. L'originale resta com'è."""
    m = corpo(CreaBozza)
    c = await CC.computo(oggetto, id_)
    p, x = await _piano(c, m)
    if testo(x.totale_nuovo) != m.totale_atteso:
        raise ErroreApi(HTTPStatus.CONFLICT, "I prezzi sono cambiati dopo l'anteprima: rifalla e controlla il totale")
    restano = [r.voce.codice.strip() for r in x.righe if r.stato != CP.APPLICATA and r.voce.codice.strip()]
    presenti: set[str] = set()
    for i in range(0, len(restano), 500):
        q = select(VocePrezzario.codice).where(VocePrezzario.prezzario_id == p.id, VocePrezzario.codice.in_(restano[i : i + 500]))
        presenti |= {k.casefold() for k in (await db().scalars(q)).all()}
    origine = bozze_copia.copia(c.bozza.dati)["voci"] if c.bozza else None
    try:
        voci = await asyncio.to_thread(CP.voci_bozza, c.doc, x, presenti, origine)
        nuovo = await asyncio.to_thread(CP.verifica_bozza, c.doc, x, voci)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    a = c.ambito
    b = BozzaComputo(ente_id=ente_id(), contratto_id=a.contratto.id if a else None, ordine_id=a.ordine_id if a else None, prezzario_id=p.id, titolo=m.titolo.strip() or c.titolo,
                     oggetto=((c.bozza.oggetto if c.bozza else c.doc.dati_generali.get("oggetto")) or "")[:1000] or None, dati={"voci": voci}, totale=nuovo.totale(), versione=1,
                     creato_da=utente().username)  # fmt: skip
    db().add(b)
    await db().flush()
    await CC.copia_classificazioni(c.id, C.BOZZA, b.id, CP.chiavi_nuove(c.doc, nuovo), nuovo)
    audit(db(), utente(), "contab_bozze", b.id, "CREATA", {"titolo": b.titolo, "prezzario_id": p.id, "da": c.id, "oggetto": c.oggetto, "totale_prima": testo(x.totale), "totale": testo(b.totale)})
    await db().commit()
    return {"id": b.id, "titolo": b.titolo, "totale": testo(b.totale), "prezzario": p.nome, "da_verificare": sum(1 for v in voci if v["da_verificare"])}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- 12. categorie SOA


def _prospetto(x: CC.Classificato) -> SOA.Prospetto:
    return SOA.calcola(x.computo.doc, x.assegnate, ripartisci=CC.vero("ripartisci", True))


async def _soa(x: CC.Classificato) -> dict[str, Any]:
    p = await asyncio.to_thread(_prospetto, x)
    return per_json({**await CC.risposta(x, C.SOA, SOA.REGOLE, SOA.VALORI), "prospetto": {
        "completo": p.completo, "lavori": p.lavori, "sicurezza": p.sicurezza, "sicurezza_a_parte": p.sicurezza_da_ripartire, "totale": p.totale, "manodopera": p.manodopera,
        "manodopera_percentuale": p.manodopera_percentuale, "senza_categoria": p.senza, "importo_senza_incidenza": p.importo_senza_incidenza, "prevalente_con_minori": p.prevalente,
        "avvisi": p.avvisi, "fonte": SOA.FONTE,
        "righe": [{"codice": r.codice, "nome": SOA.CATEGORIE_SOA[r.codice], "ruolo": r.ruolo, "nome_ruolo": SOA.RUOLI[r.ruolo], "lavori": r.lavori, "sicurezza": r.sicurezza, "totale": r.totale,
                   "percentuale": r.percentuale, "manodopera": r.manodopera if r.con_incidenza else None, "manodopera_percentuale": r.manodopera_percentuale,
                   "sicurezza_prezzi": r.sicurezza_prezzi, "qualificazione": SOA.qualificazione(r), "voci": r.voci} for r in p.righe]}})  # fmt: skip


@bp.get("/<oggetto>/<id_>/soa")
@richiede_voce(SCHEDA, "mostra")
async def categorie_soa(oggetto: str, id_: str):
    """Categoria OG/OS di ogni voce, confermata o proposta, e prospetto per la gara. `ripartisci=0`: sicurezza a parte."""
    return await _soa(await CC.classificato(C.SOA, oggetto, id_))


@bp.put("/<oggetto>/<id_>/soa")
@richiede_voce(SCHEDA, "usa")
async def conferma_soa(oggetto: str, id_: str):
    m = corpo(CC.Scelte)
    x = await CC.classificato(C.SOA, oggetto, id_, scrivi=True)
    await CC.salva(x, C.SOA, m, SOA.VALORI)
    return await _soa(await CC.classificato(C.SOA, oggetto, id_))


@bp.post("/<oggetto>/<id_>/soa/modello")
@richiede_voce(SCHEDA, "usa")
async def soa_dal_modello(oggetto: str, id_: str):
    """Proposte del modello interno per le voci rimaste senza categoria. Non salva nulla."""
    m = corpo(CC.ChiediModello)
    return await CC.chiedi_modello(await CC.classificato(C.SOA, oggetto, id_), m, SOA.REGOLE, C.SOA, SOA.VALORI, "categoria SOA (OG/OS) dei lavori pubblici")


@bp.get("/<oggetto>/<id_>/soa/documento")
@richiede_voce(SCHEDA, "usa")
async def documento_soa(oggetto: str, id_: str):
    formato = L.formato_chiesto()
    x = await CC.classificato(C.SOA, oggetto, id_)
    doc = SOA.documento(await asyncio.to_thread(_prospetto, x), x.articoli, x.valori(), await x.computo.dati(), L.intestazione())
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{nome_sicuro('Categorie dei lavori', x.computo.titolo)}.{formato}")
