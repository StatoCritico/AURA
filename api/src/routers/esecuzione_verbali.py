"""Procedimento → Esecuzione → Verbali e ordini. Tutto sotto /api/v1/esecuzione/verbali (progettazione/aura_esecuzione.md).

    GET    /<contratto_id>                         verbali, termini, controlli e date da riportare nella scheda CRE e collaudo
    PUT    /<contratto_id>/durata                  scrive nel contratto la durata in giorni, solo se manca
    POST   /<contratto_id>/riporta                 scrive nella scheda CRE e collaudo i valori scelti dall'utente
    GET    /<contratto_id>/giornale?data=          la pagina del giornale dei lavori di quel giorno, se c'è
    POST   /<contratto_id>/componi                 testo di partenza con i dati del contratto (non salva)
    POST   /<contratto_id>/verbali                 nuova bozza; PUT e DELETE …/verbali/<id>: solo le bozze
    POST   …/verbali/<id>/registra | annulla       registra (da qui conta nei termini) o annulla con il motivo
    POST   …/verbali/<id>/file                     carica il file firmato nella cartella della fase; GET lo apre
    GET    …/verbali/<id>/documento?formato=       il documento compilato (docx, odt, pdf); POST …/archivia lo salva in cartella
    PUT    /testi/<chiave>, DELETE                 testo di partenza scelto dall'ente, o di nuovo quello di AURA

Letture: «Mostra» sulla scheda Esecuzione, tutti i contratti come in Procedimento. Scritture, scaricamenti e documenti: «Usa»; le scritture
solo sui contratti visibili all'utente. Un verbale registrato non si modifica: si annulla con il motivo e il numero resta usato."""

from __future__ import annotations

import asyncio
import hashlib
import mimetypes
from datetime import date
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from auth.gruppi import permesso, richiede_voce, verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common import odt
from common.bim.modelli import BimGiornale
from common.contabilita import firma as FI
from common.contratti import precompilazione as PC
from common.contratti import unita as UO
from common.contratti.modelli import OrdineLavoro, PropostaContratto
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.documenti import DocumentiError
from common.esecuzione import termini as T
from common.esecuzione import verbali as V
from common.esecuzione.modelli_verbali import ANNULLATO, BOZZA, REGISTRATO, STATI, TestoVerbale, Verbale, adesso
from common.formati import tipo_reale
from common.models import Struttura
from common.procedimento.modelli import ProcedimentoDati
from deps import audit, db, db_dati, ente_id, impostazioni, risorse, utente
from routers.procedimento import Dati, _cartella, _leggi, _non_trovato, _permessi, _testata
from web import ErroreApi, allegato, corpo, nessun_contenuto

bp = Blueprint("esecuzione_verbali", __name__, url_prefix="/api/v1/esecuzione/verbali")
SCHEDA = "procedimento.esecuzione"
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text", "pdf": "application/pdf"}
FORMATI = tuple(MIME)
CAMBIATO = "Nel frattempo il verbale è cambiato: rileggilo e riprova"


def _accesso(livello: str):
    return richiede_voce("procedimento", livello, scheda=lambda _k: SCHEDA)


lettura, modifica = _accesso(G.MOSTRA), _accesso(G.USA)


# --------------------------------------------------------------------------- letture

async def _tutti(d: Dati) -> list[Verbale]:
    q = select(Verbale).where(Verbale.ente_id == ente_id(), Verbale.contratto_id == d.c.id, Verbale.eliminato_il.is_(None))
    return list(await db().scalars(q.order_by(Verbale.data.desc(), Verbale.tipo, Verbale.numero.desc())))


async def _verbale(d: Dati, verbale_id: str, *, blocca: bool = False) -> Verbale:
    """[blocca]: per scrivere, così due modifiche insieme non passano tutte e due il controllo della versione."""
    v = await db().get(Verbale, verbale_id, with_for_update=True if blocca else None)
    if v is None or v.ente_id != ente_id() or v.contratto_id != d.c.id or v.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Verbale non trovato in questo contratto")
    return v


async def _ordini(d: Dati) -> list[OrdineLavoro]:
    q = select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == d.c.id)
    return list(await db().scalars(q.order_by(OrdineLavoro.numero)))


def _iso(v: Any) -> str | None:
    return v.isoformat() if v else None


def _vista(v: Verbale, ordini: dict[str, int], pagine: dict[str, int], codice: str | None) -> dict[str, Any]:
    t = V.TIPI[v.tipo]
    return {
        "id": v.id, "tipo": v.tipo, "tipo_nome": t.nome, "modalita": v.modalita, "modalita_nome": t.modalita.get(v.modalita or ""), "numero": v.numero, "data": _iso(v.data),
        "oggetto": v.oggetto, "testo": v.testo, "motivo": v.motivo, "riferimento": v.riferimento, "giorni": v.giorni, "nuovo_termine": _iso(v.nuovo_termine),
        "sospensione_id": v.sospensione_id, "firmatari": v.firmatari or [], "fase": v.fase, "stato": v.stato, "stato_nome": STATI[v.stato],
        "motivo_annullamento": v.motivo_annullamento, "ordine_id": v.ordine_id, "ordine": f"OdL {ordini[v.ordine_id]:02d}" if v.ordine_id in ordini else None,
        "firmato": Path(v.firmato_percorso).name if v.firmato_percorso else None, "firme": v.firme or [],
        "documento": Path(v.documento_percorso).name if v.documento_percorso else None,
        "giornale_id": v.giornale_id if v.giornale_id in pagine else None, "giornale": pagine.get(v.giornale_id or ""), "norma": V.norma(v.tipo, codice),
        "da_completare": len(V.da_completare(v.testo)), "versione": v.versione,
    }  # fmt: skip


def _termini(t: T.Termini) -> dict[str, Any]:
    c = T.conto(t, date.today())
    return {"consegna": _iso(t.consegna), "durata_giorni": t.durata_giorni, "giorni_sospensione": t.giorni_sospensione, "giorni_proroga": t.giorni_proroga,
            "sospeso_dal": _iso(t.sospeso_dal), "parziale_dal": _iso(t.parziale_dal), "scadenza": _iso(t.scadenza), "ultimazione": _iso(t.ultimazione), "avvisi": t.avvisi,
            "fonti": t.fonti, "giorni": c["giorni"], "finiti": c["finiti"], "scadenza_provvisoria": _iso(c["scadenza_provvisoria"])}  # fmt: skip


async def _pagina(d: Dati) -> dict[str, Any]:
    verbali, ordini = await _tutti(d), await _ordini(d)
    numeri = {o.id: o.numero for o in ordini}
    ids = {v.giornale_id for v in verbali if v.giornale_id}
    pagine: dict[str, int] = {}
    if ids and G.basta(await permesso("bim.cantiere"), G.MOSTRA):
        pagine = dict((await db().execute(select(BimGiornale.id, BimGiornale.progressivo).where(BimGiornale.id.in_(ids)))).tuples().all())
    t = await T.termini(db_dati(), ente_id(), d.id)
    controlli = V.controlli([v for v in verbali if v.ordine_id is None], t, date.today())
    per_ordine = {}
    for i in sorted({v.ordine_id for v in verbali if v.ordine_id}, key=lambda i: numeri.get(i, 0)):
        o = await T.termini_ordine(db(), ente_id(), d.id, i)
        nome = f"OdL {numeri[i]:02d}" if i in numeri else "Ordine di lavoro eliminato"
        per_ordine[i] = {"nome": nome, **_termini(o)}
        controlli += [c | {"testo": f"{nome} – {c['testo']}"} for c in V.controlli([v for v in verbali if v.ordine_id == i], o, date.today())]
    cartella, avviso = await _cartella(d)
    codice = d.codice
    return _testata(d) | {
        "termini": _termini(t), "termini_ordini": per_ordine, "verbali": [_vista(v, numeri, pagine, codice) for v in verbali], "controlli": controlli,
        "da_riportare": [{**r, "attuale": _json(r["attuale"]), "proposto": _json(r["proposto"])} for r in V.da_riportare(t, d.dati)],
        "puo_riportare": G.basta(await permesso("procedimento.certificato"), G.USA),
        "ordini": [{"id": o.id, "nome": f"OdL {o.numero:02d}{' – ' + o.oggetto if o.oggetto else ''}"[:160]} for o in ordini if (o.stato or "") != "annullato"],
        "tipi": [{"codice": k, "nome": x.nome, "modalita": [{"codice": a, "nome": b} for a, b in x.modalita.items()], "fase": x.fase, "norma": V.norma(k, codice)}
                 for k, x in V.TIPI.items()],
        "durata_scrivibile": "durata_giorni" in d.colonne, "cartella_trovata": cartella is not None, "avvisi": [avviso] if avviso else [],
        "modificabile": (await _permessi()).contratto_visibile(d.id),
    }  # fmt: skip


def _json(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date) else v


@bp.get("/<int:contratto_id>")
@lettura
async def elenco(contratto_id: int):
    return await _pagina(await _leggi(contratto_id))


# --------------------------------------------------------------------------- durata e scheda CRE e collaudo

class DurataIn(BaseModel):
    giorni: int = Field(ge=1, le=20000)


@bp.put("/<int:contratto_id>/durata")
@modifica
async def scrivi_durata(contratto_id: int):
    """La durata va nel contratto (Contratti → scheda del contratto, «Durata (giorni)»): qui si scrive solo se manca."""
    dati = corpo(DurataIn)
    d = await _leggi(contratto_id, scrivi=True)
    if "durata_giorni" not in d.colonne:
        raise ErroreApi(HTTPStatus.CONFLICT, "In questo archivio i contratti non hanno il campo della durata")
    if d["durata_giorni"] not in (None, 0, dati.giorni):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il contratto ha già una durata di {d['durata_giorni']} giorni: si cambia nella scheda del contratto")
    await scrittura.aggiorna_campi(db_dati(), Contratto, contratto_id, utente().username, {"durata_giorni": dati.giorni})
    audit(db(), utente(), "contratti", d.id, "DURATA", {"giorni": dati.giorni, "da": "verbali"})
    await db_dati().commit()
    await db().commit()
    db_dati().expire(d.c)  # scritto con un UPDATE diretto: si rilegge
    return await _pagina(await _leggi(contratto_id))


class Riportato(BaseModel):
    campo: Literal["data_consegna", "data_ultimazione", "giorni_sospensione", "giorni_proroga"]
    attuale: str | int | None = None  # quello che l'utente aveva davanti
    proposto: str | int | None = None


class RiportaIn(BaseModel):
    campi: list[Riportato] = Field(min_length=1, max_length=4)


@bp.post("/<int:contratto_id>/riporta")
@modifica
async def riporta(contratto_id: int):
    """Scrive nella scheda CRE e collaudo i soli campi scelti, se i valori sono ancora quelli visti dall'utente."""
    dati = corpo(RiportaIn)
    await verifica_voce("procedimento.certificato", G.USA)
    d = await _leggi(contratto_id, scrivi=True)
    proposte = {r["campo"]: r for r in V.da_riportare(await T.termini(db_dati(), ente_id(), d.id), d.dati)}
    for x in dati.campi:
        r = proposte.get(x.campo)
        if r is None or _json(r["attuale"]) != x.attuale or _json(r["proposto"]) != x.proposto:
            raise ErroreApi(HTTPStatus.CONFLICT, "Nel frattempo i valori sono cambiati: ricarica la pagina e controlla di nuovo")
    if d.dati is None:
        d.dati = ProcedimentoDati(ente_id=ente_id(), contratto_id=d.id)
        db().add(d.dati)
    prima = {x.campo: x.attuale for x in dati.campi}
    for x in dati.campi:
        setattr(d.dati, x.campo, proposte[x.campo]["proposto"])
    if d.dati.data_consegna and d.dati.data_ultimazione and d.dati.data_ultimazione < d.dati.data_consegna:
        raise ErroreApi(NON_VALIDO, "Con questi valori l'ultimazione sarebbe prima della consegna: riporta anche l'altra data o correggi il verbale")
    if d.dati.data_certificato and d.dati.data_ultimazione and d.dati.data_certificato < d.dati.data_ultimazione:
        raise ErroreApi(NON_VALIDO, "Il certificato scritto nella scheda «CRE e collaudo» è prima dell'ultimazione: controlla le date")
    d.dati.modificato_da = utente().username[:100]
    audit(db(), utente(), "procedimento", d.id, "CERTIFICATO", {"da": "verbali", "prima": prima, "campi": sorted(prima)})
    await db().commit()
    return await _pagina(await _leggi(contratto_id))


# --------------------------------------------------------------------------- giornale dei lavori

async def _pagina_giornale(contratto_id: int, giorno: date) -> BimGiornale | None:
    q = select(BimGiornale).where(BimGiornale.ente_id == ente_id(), BimGiornale.contratto_id == contratto_id, BimGiornale.data == giorno,
                                  BimGiornale.rettifica_di.is_(None))  # fmt: skip
    return (await db().scalars(q.order_by(BimGiornale.progressivo).limit(1))).first()


@bp.get("/<int:contratto_id>/giornale")
@lettura
async def giornale(contratto_id: int):
    d = await _leggi(contratto_id)
    try:
        giorno = date.fromisoformat(request.args.get("data") or "")
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, "Data non valida: AAAA-MM-GG") from e
    if not G.basta(await permesso("bim.cantiere"), G.MOSTRA):
        return {"pagina": None}
    p = await _pagina_giornale(d.c.id, giorno)
    return {"pagina": {"id": p.id, "numero": p.progressivo, "stato": p.stato} if p else None}


# --------------------------------------------------------------------------- testo di partenza

class Firmatario(BaseModel):
    ruolo: str | None = Field(None, max_length=100)
    nome: str = Field(min_length=1, max_length=150)


class VerbaleIn(BaseModel):
    tipo: Literal["consegna", "sospensione", "ripresa", "proroga", "ordine_servizio", "ultimazione", "constatazione", "altro"]
    modalita: Literal["totale", "parziale", "urgenza"] | None = None
    ordine_id: str | None = None
    numero: int | None = Field(None, ge=1, le=99999)
    data: date
    oggetto: str | None = Field(None, max_length=500)
    testo: str | None = Field(None, max_length=V.MASSIMO_TESTO)
    motivo: str | None = Field(None, max_length=5000)
    riferimento: str | None = Field(None, max_length=300)
    giorni: int | None = Field(None, ge=0, le=20000)
    nuovo_termine: date | None = None
    sospensione_id: str | None = None
    firmatari: list[Firmatario] = Field(default_factory=list, max_length=12)
    giornale_id: str | None = None
    versione: int | None = None


async def _dati_noti(d: Dati, x: VerbaleIn) -> dict[str, Any]:
    """I valori per i segnaposto: quelli del contratto (gli stessi di «Nuovo atto»), i termini e ciò che si è scritto nella finestra."""
    from precompilazione import raccogli

    r = await raccogli(db(), d.id, None)
    v = PC.valori(r) if r is not None else {}
    t = await (T.termini_ordine(db(), ente_id(), d.id, x.ordine_id) if x.ordine_id else T.termini(db_dati(), ente_id(), d.id))
    noti = {k: v.get(k) for k in ("operatore_economico", "data_contratto", "importo_contratto", "rup")} | {
        "direttore_nome": v.get("direttore_lavori"), "anno": x.data.year, "giorno": x.data, "motivo": (x.motivo or "").strip().rstrip("."),
        "riferimento": (x.riferimento or "").strip().rstrip("."), "giorni": x.giorni, "consegna": t.consegna, "durata_giorni": t.durata_giorni, "termine": x.nuovo_termine,
    }  # fmt: skip
    for f in x.firmatari:
        ruolo = (f.ruolo or "").lower()
        if "direttore" in ruolo and "operativo" not in ruolo:
            noti["direttore_nome"] = f.nome
        elif any(p in ruolo for p in ("esecutore", "impresa", "appaltatore", "operatore")):
            noti["rappresentante"] = f.nome
    # il termine come risulterebbe con questo verbale registrato
    finto = Verbale(id="nuovo", tipo=x.tipo, modalita=x.modalita, numero=x.numero or 10**6, data=x.data, giorni=x.giorni, sospensione_id=x.sospensione_id, stato=REGISTRATO)
    altri = [f for f in await T.leggi_verbali(db(), ente_id(), d.c.id, x.ordine_id) if f.data <= x.data]
    durata = x.giorni if x.ordine_id and x.tipo == T.CONSEGNA else t.durata_giorni
    noti["durata_giorni"] = durata
    dopo = T.calcola([*altri, finto], durata, None if x.ordine_id else d.dati)
    noti["termine"] = noti["termine"] or dopo.scadenza
    if x.tipo == T.RIPRESA and (s := next((s for s, r in T.coppie([*altri, finto]) if r is finto), None)):
        noti |= {"sospensione_data": s.data, "giorni_sospensione": (x.data - s.data).days}
    return {k: v for k, v in noti.items() if v not in (None, "")}


@bp.post("/<int:contratto_id>/componi")
@modifica
async def componi(contratto_id: int):
    """Titolo e testo già scritti con i dati del contratto. Quello che manca resta fra [[ ]]. Non salva niente."""
    x = corpo(VerbaleIn)
    d = await _leggi(contratto_id)
    _controlla_forma(x)
    chiave = V.chiave_testo(x.tipo, x.modalita)
    suo = await db().scalar(select(TestoVerbale).where(TestoVerbale.ente_id == ente_id(), TestoVerbale.chiave == chiave))
    r = V.componi(x.tipo, x.modalita, await _dati_noti(d, x), d.lavori, suo.testo if suo else None)
    return r | {"chiave": chiave, "partenza": suo.testo if suo else V.TESTI[chiave], "testo_ente": suo is not None}


class TestoIn(BaseModel):
    testo: str = Field(min_length=20, max_length=V.MASSIMO_TESTO)


def _chiave_nota(chiave: str) -> str:
    if chiave not in V.TESTI:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tipo di verbale non previsto")
    return chiave


@bp.put("/testi/<chiave>")
@modifica
async def salva_testo(chiave: str):
    """Il testo di partenza dell'ente per questo tipo di verbale, con i segnaposto {{campo}}."""
    dati, chiave = corpo(TestoIn), _chiave_nota(chiave)
    ignoti = sorted(set(odt.SEGNAPOSTO.findall(dati.testo)) - set(V.ETICHETTE) - {"anno", "giorno", *V.parole(True)})
    if ignoti:
        raise ErroreApi(NON_VALIDO, f"Segnaposto che AURA non conosce: {', '.join(ignoti)}")
    r = await db().scalar(select(TestoVerbale).where(TestoVerbale.ente_id == ente_id(), TestoVerbale.chiave == chiave))
    if r is None:
        r = TestoVerbale(ente_id=ente_id(), chiave=chiave, testo=dati.testo)
        db().add(r)
    r.testo, r.modificato_da = dati.testo, utente().username[:100]
    audit(db(), utente(), "esec_verbali_testi", chiave, "MODIFICATO", {})
    await db().commit()
    return {"chiave": chiave, "partenza": r.testo, "testo_ente": True}


@bp.delete("/testi/<chiave>")
@modifica
async def ripristina_testo(chiave: str):
    chiave = _chiave_nota(chiave)
    r = await db().scalar(select(TestoVerbale).where(TestoVerbale.ente_id == ente_id(), TestoVerbale.chiave == chiave))
    if r is not None:
        await db().delete(r)
        audit(db(), utente(), "esec_verbali_testi", chiave, "RIPRISTINATO", {})
        await db().commit()
    return {"chiave": chiave, "partenza": V.TESTI[chiave], "testo_ente": False}


# --------------------------------------------------------------------------- scritture

def _controlla_forma(x: VerbaleIn) -> None:
    if not V.modalita_valida(x.tipo, x.modalita):
        raise ErroreApi(NON_VALIDO, f"{V.TIPI[x.tipo].nome}: " + (f"scegli {', '.join(V.TIPI[x.tipo].modalita.values()).lower()}" if V.TIPI[x.tipo].modalita else "modalità non prevista"))
    if x.sospensione_id and x.tipo != T.RIPRESA:
        raise ErroreApi(NON_VALIDO, "Solo una ripresa indica la sospensione che chiude")


async def _scrivi(d: Dati, v: Verbale, x: VerbaleIn) -> None:
    """Porta i dati della finestra nella riga, dopo averli controllati."""
    _controlla_forma(x)
    if x.ordine_id and (await db().scalar(select(func.count(OrdineLavoro.id)).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == d.c.id,
                                                                                    OrdineLavoro.id == x.ordine_id))) == 0:  # fmt: skip
        raise ErroreApi(NON_VALIDO, "Ordine di lavoro non trovato in questo contratto")
    if x.sospensione_id:
        s = await db().get(Verbale, x.sospensione_id)
        if s is None or s.ente_id != ente_id() or s.contratto_id != d.c.id or s.tipo != T.SOSPENSIONE or s.eliminato_il or s.stato == ANNULLATO or s.ordine_id != (x.ordine_id or None):
            raise ErroreApi(NON_VALIDO, "La sospensione indicata non è di questo contratto, o è annullata")
        if s.data > x.data:
            raise ErroreApi(NON_VALIDO, "La ripresa è prima della sospensione che chiude")
    if x.giornale_id:
        p = await db().get(BimGiornale, x.giornale_id)
        if p is None or p.ente_id != ente_id() or p.contratto_id != d.c.id or p.data != x.data:
            raise ErroreApi(NON_VALIDO, "La pagina del giornale non è di questo contratto e di questo giorno")
    if x.numero is None:
        ultimo = await db().scalar(select(func.max(Verbale.numero)).where(Verbale.ente_id == ente_id(), Verbale.contratto_id == d.c.id, Verbale.tipo == x.tipo,
                                                                          Verbale.chiave_numero.is_not(None), Verbale.id != (v.id or "")))  # fmt: skip
        numero = v.numero if v.id and v.tipo == x.tipo else (ultimo or 0) + 1
    else:
        numero = x.numero
    oggetto = (x.oggetto or "").strip() or V.riempi(V.TIPI[x.tipo].titolo, V.parole(d.lavori))
    v.tipo, v.modalita, v.numero, v.chiave_numero, v.data, v.oggetto = x.tipo, x.modalita, numero, V.chiave_numero(d.c.id, x.tipo, numero), x.data, oggetto
    v.ordine_id, v.fase, v.giorni, v.nuovo_termine = x.ordine_id or None, V.TIPI[x.tipo].fase, x.giorni, x.nuovo_termine
    v.testo, v.motivo, v.riferimento = ((s or "").strip() or None for s in (x.testo, x.motivo, x.riferimento))
    v.sospensione_id, v.giornale_id, v.firmatari = x.sospensione_id or None, x.giornale_id or None, [f.model_dump() for f in x.firmatari]


async def _conferma(d: Dati, v: Verbale) -> None:
    tipo, numero = V.TIPI[v.tipo].nome, v.numero
    try:
        await db().commit()
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, f"{tipo} n. {numero} c'è già in questo contratto: usa un altro numero") from e


async def _risposta(contratto_id: int, verbale_id: str) -> dict[str, Any]:
    p = await _pagina(await _leggi(contratto_id))
    return p | {"verbale": next((v for v in p["verbali"] if v["id"] == verbale_id), None)}


def _versione(v: Verbale, versione: int | None) -> None:
    if versione is None or v.versione != versione:
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO)


def _solo_bozza(v: Verbale) -> None:
    if v.stato != BOZZA:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il verbale è {STATI[v.stato].lower()}: non si modifica. Se è sbagliato, annullalo e fanne un altro")


@bp.post("/<int:contratto_id>/verbali")
@modifica
async def crea(contratto_id: int):
    x = corpo(VerbaleIn)
    d = await _leggi(contratto_id, scrivi=True)
    v = Verbale(ente_id=ente_id(), contratto_id=d.c.id, stato=BOZZA, versione=1, creato_da=utente().username[:100])
    await _scrivi(d, v, x)
    db().add(v)
    await _conferma_nuovo(v)
    audit(db(), utente(), "esec_verbali", v.id, "CREATO", {"contratto_id": d.c.id, "tipo": v.tipo, "numero": v.numero})
    await _conferma(d, v)
    return await _risposta(contratto_id, v.id), HTTPStatus.CREATED


async def _conferma_nuovo(v: Verbale) -> None:
    tipo, numero = V.TIPI[v.tipo].nome, v.numero
    try:
        await db().flush()
    except IntegrityError as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, f"{tipo} n. {numero} c'è già in questo contratto: usa un altro numero") from e


@bp.put("/<int:contratto_id>/verbali/<verbale_id>")
@modifica
async def aggiorna(contratto_id: int, verbale_id: str):
    x = corpo(VerbaleIn)
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id, blocca=True)
    _versione(v, x.versione)
    _solo_bozza(v)
    if (v.firmato_percorso or v.documento_percorso) and V.TIPI[x.tipo].fase != v.fase:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il file è già nella cartella della fase di questo tipo: elimina la bozza e fanne un'altra")
    with db().no_autoflush:
        await _scrivi(d, v, x)
    v.versione += 1
    audit(db(), utente(), "esec_verbali", v.id, "MODIFICATO", {"tipo": v.tipo, "numero": v.numero})
    await _conferma(d, v)
    return await _risposta(contratto_id, v.id)


@bp.delete("/<int:contratto_id>/verbali/<verbale_id>")
@modifica
async def elimina(contratto_id: int, verbale_id: str):
    """Solo una bozza: si segna eliminata e il numero torna libero. I file già in cartella restano."""
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id, blocca=True)
    _solo_bozza(v)
    v.eliminato_il, v.chiave_numero, v.versione = adesso(), None, v.versione + 1
    audit(db(), utente(), "esec_verbali", v.id, "ELIMINATO", {"tipo": v.tipo, "numero": v.numero})
    await db().commit()
    return nessun_contenuto()


class Passo(BaseModel):
    versione: int
    motivo: str | None = Field(None, max_length=1000)


@bp.post("/<int:contratto_id>/verbali/<verbale_id>/registra")
@modifica
async def registra(contratto_id: int, verbale_id: str):
    """Da qui il verbale conta nei termini e non si modifica più. Gli avvisi non lo impediscono; i dati senza cui il conto è sbagliato sì."""
    dati = corpo(Passo)
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id, blocca=True)
    _versione(v, dati.versione)
    _solo_bozza(v)
    if v.tipo == T.PROROGA and not v.giorni:
        raise ErroreApi(NON_VALIDO, "Scrivi quanti giorni di proroga sono concessi")
    if v.tipo == T.SOSPENSIONE and not v.motivo:
        raise ErroreApi(NON_VALIDO, "Scrivi il motivo della sospensione")
    if v.tipo == T.RIPRESA and v.sospensione_id is None:
        # con una sola sospensione aperta si sa quale chiude
        altri = await T.leggi_verbali(db(), ente_id(), d.c.id, v.ordine_id)
        aperte = [s for s, r in T.coppie(altri) if r is None and s.data <= v.data]
        if len(aperte) == 1:
            v.sospensione_id = aperte[0].id
    v.stato, v.registrato_da, v.registrato_il, v.versione = REGISTRATO, utente().username[:100], adesso(), v.versione + 1
    audit(db(), utente(), "esec_verbali", v.id, "REGISTRATO", {"tipo": v.tipo, "numero": v.numero, "data": v.data.isoformat()})
    await db().commit()
    return await _risposta(contratto_id, v.id)


@bp.post("/<int:contratto_id>/verbali/<verbale_id>/annulla")
@modifica
async def annulla(contratto_id: int, verbale_id: str):
    dati = corpo(Passo)
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id, blocca=True)
    _versione(v, dati.versione)
    motivo = (dati.motivo or "").strip()
    if len(motivo) < 3:
        raise ErroreApi(NON_VALIDO, "Scrivi il motivo dell'annullamento")
    if v.stato != REGISTRATO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Si annullano solo i verbali registrati: una bozza si elimina")
    v.stato, v.motivo_annullamento, v.annullato_da, v.annullato_il, v.versione = ANNULLATO, motivo, utente().username[:100], adesso(), v.versione + 1
    audit(db(), utente(), "esec_verbali", v.id, "ANNULLATO", {"tipo": v.tipo, "numero": v.numero, "motivo": motivo})
    await db().commit()
    return await _risposta(contratto_id, v.id)


# --------------------------------------------------------------------------- file

async def _salva_in_fase(d: Dati, v: Verbale, contenuto: bytes, nome: str) -> str:
    """Scrive nella cartella della fase, creata se manca, senza sovrascrivere. Restituisce il percorso relativo alla cartella del contratto."""
    base, avviso = await _cartella(d)
    if base is None:
        raise ErroreApi(HTTPStatus.CONFLICT, avviso or "La cartella del contratto non esiste nell'archivio")
    fase = next((f for f in await aa.fasi_ente(db(), ente_id()) if f.codice == v.fase), None)
    if fase is None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La fase {v.fase} non è fra quelle attive")
    cartella = base / fase.nome_sottocartella
    if not aa.dentro(cartella, [base]):
        raise ErroreApi(NON_VALIDO, "La cartella è fuori da quella del contratto")
    try:
        p = await asyncio.to_thread(aa.salva_documento, cartella, nome, contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
    return p.relative_to(base).as_posix()


def _nome(v: Verbale, coda: str = "") -> str:
    m = V.TIPI[v.tipo].modalita.get(v.modalita or "")
    return f"{V.TIPI[v.tipo].nome}{' ' + m.lower() if m else ''} n {v.numero}{coda}".replace("'", " ")


def _riconosci(contenuto: bytes, nome: str) -> tuple[str, list[dict[str, Any]]]:
    """(estensione, firme digitali lette). Si accettano PDF, p7m, Word, ODT e le immagini di una scansione."""
    est = PurePosixPath(nome.lower()).suffix
    if est == ".p7m" or contenuto[:1024].lstrip().startswith(b"%PDF-"):
        try:
            letto = FI.analizza(contenuto)
        except FI.FirmaNonLeggibile as e:
            raise ErroreApi(NON_VALIDO, str(e)) from e
        if est == ".p7m" and not letto.firme:
            raise ErroreApi(NON_VALIDO, "Il file p7m non contiene una firma digitale")
        interno = PurePosixPath(nome.lower()[:-4]).suffix if est == ".p7m" else ""
        return (f"{interno if interno in ('.pdf', '.docx', '.odt') else ''}.p7m" if est == ".p7m" else ".pdf"), [f.vista() for f in letto.firme]
    if contenuto.startswith(b"\xff\xd8\xff"):
        return ".jpg", []
    if contenuto.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", []
    if (vero := tipo_reale(contenuto)) in (".docx", ".odt"):
        return vero, []
    raise ErroreApi(NON_VALIDO, "Formato non ammesso: carica un PDF, un p7m, un documento Word o ODT, o l'immagine di una scansione (JPG, PNG)")


@bp.post("/<int:contratto_id>/verbali/<verbale_id>/file")
@modifica
async def carica_file(contratto_id: int, verbale_id: str):
    """Campo `file`: il verbale firmato. Va nella cartella della fase; un file già caricato resta in cartella e il verbale indica il nuovo."""
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id)
    if v.stato == ANNULLATO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il verbale è annullato")
    file, limite = request.files.get("file"), impostazioni().upload_max_mb
    if file is None:
        raise ErroreApi(NON_VALIDO, "Nessun file")
    contenuto = await asyncio.to_thread(file.read, limite * 1024 * 1024 + 1)
    if len(contenuto) > limite * 1024 * 1024:
        raise ErroreApi(NON_VALIDO, f"File oltre {limite} MB")
    if not contenuto:
        raise ErroreApi(NON_VALIDO, "Il file è vuoto")
    estensione, firme = await asyncio.to_thread(_riconosci, contenuto, file.filename or "")
    sha = hashlib.sha256(contenuto).hexdigest()
    if v.firmato_sha256 == sha:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo file è già caricato")
    v.firmato_percorso = await _salva_in_fase(d, v, contenuto, aa.nome_file(_nome(v, " firmato"), v.data, estensione.lstrip(".")))
    v.firmato_sha256, v.firme, v.versione = sha, firme, v.versione + 1
    audit(db(), utente(), "esec_verbali", v.id, "FILE", {"percorso": v.firmato_percorso, "firme": len(firme)})
    await db().commit()
    return await _risposta(contratto_id, v.id)


@bp.get("/<int:contratto_id>/verbali/<verbale_id>/file")
@lettura
async def apri_file(contratto_id: int, verbale_id: str):
    """Il file firmato o, con `quale=documento`, quello compilato da AURA. Con «Mostra» si aprono solo i PDF."""
    d = await _leggi(contratto_id)
    v = await _verbale(d, verbale_id)
    relativo = v.documento_percorso if request.args.get("quale") == "documento" else v.firmato_percorso
    cartella, _ = await _cartella(d)
    pieno = cartella / relativo if cartella is not None and relativo else None
    if pieno is None or not pieno.is_file() or pieno.is_symlink() or not aa.dentro(pieno, [cartella]):
        raise _non_trovato("File del verbale")
    contenuto = await asyncio.to_thread(pieno.read_bytes)
    pdf = contenuto[:1024].lstrip().startswith(b"%PDF-")
    if not pdf:
        await verifica_voce(SCHEDA, G.USA)
    audit(db(), utente(), "esec_verbali", v.id, "APRE_FILE", {})
    await db().commit()
    from routers.corrispondenza import _nome_ascii

    return allegato(contenuto, "application/pdf" if pdf else mimetypes.guess_type(pieno.name)[0] or "application/octet-stream", _nome_ascii(pieno.name), in_linea=pdf)


async def _documento(d: Dati, v: Verbale, formato: str) -> bytes:
    from composizione import carta_intestata

    if not (v.testo or "").strip():
        raise ErroreApi(NON_VALIDO, "Il verbale non ha un testo: scrivilo, o parti da quello proposto da AURA")
    ordine = await db().get(OrdineLavoro, v.ordine_id) if v.ordine_id else None
    contratto = {"codice": d.c.codice, "titolo": d["oggetto_esteso"] or d.c.titolo, "cig": d.c.cig, "cup": d.c.cup,
                 "operatore": d.operatore.denominazione if d.operatore else None, "ordine": f"OdL {ordine.numero:02d}" if ordine else None}  # fmt: skip
    titolo = V.riempi(V.TIPI[v.tipo].titolo, V.parole(d.lavori))
    if v.modalita in (T.PARZIALE, T.URGENZA):
        titolo += f" – {V.TIPI[v.tipo].modalita[v.modalita].lower()}"
    if v.stato == ANNULLATO:
        titolo += " – ANNULLATO"
    parti, gialli = V.documento(titolo, v.numero, v.data, v.oggetto, v.testo, contratto, v.firmatari or [], V.norma(v.tipo, d.codice))
    scelta = await db().scalar(select(PropostaContratto.struttura_id).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.contratto_id == d.c.id).limit(1))
    struttura = await db().get(Struttura, scelta or utente().struttura_id) if scelta or utente().struttura_id else None
    try:
        contenuto = await asyncio.to_thread(odt.compila, await carta_intestata(db(), ente_id()), parti, gialli if formato != "pdf" else None, impagina=True,
                                            fissi=UO.valori_carta(struttura))  # fmt: skip
    except odt.OdtNonValido as e:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La carta intestata non si legge: {e}") from e
    if formato == "odt":
        return contenuto
    try:
        return await risorse().documenti.converti(contenuto, "verbale.odt", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione in {formato} non riuscita: {e}. Prova con ODT") from e


def _formato(f: str | None) -> str:
    if f not in FORMATI:
        raise ErroreApi(NON_VALIDO, "Formato non previsto: docx, odt o pdf")
    return f


@bp.get("/<int:contratto_id>/verbali/<verbale_id>/documento")
@modifica
async def scarica_documento(contratto_id: int, verbale_id: str):
    from composizione import formato_documenti

    formato = _formato(request.args.get("formato") or await formato_documenti(db(), ente_id()))
    d = await _leggi(contratto_id)
    v = await _verbale(d, verbale_id)
    contenuto = await _documento(d, v, formato)
    audit(db(), utente(), "esec_verbali", v.id, "DOCUMENTO", {"formato": formato})
    await db().commit()
    return allegato(contenuto, MIME[formato], aa.nome_file(_nome(v), v.data, formato).encode("ascii", "ignore").decode())


class ArchiviaIn(BaseModel):
    formato: Literal["docx", "odt", "pdf"] | None = None


@bp.post("/<int:contratto_id>/verbali/<verbale_id>/archivia")
@modifica
async def archivia(contratto_id: int, verbale_id: str):
    """Salva il documento compilato nella cartella della fase, senza sovrascrivere."""
    from composizione import formato_documenti

    dati = corpo(ArchiviaIn)
    d = await _leggi(contratto_id, scrivi=True)
    v = await _verbale(d, verbale_id)
    formato = dati.formato or await formato_documenti(db(), ente_id())
    base, avviso = await _cartella(d)  # prima di convertire
    if base is None:
        raise ErroreApi(HTTPStatus.CONFLICT, avviso or "La cartella del contratto non esiste nell'archivio")
    v.documento_percorso = await _salva_in_fase(d, v, await _documento(d, v, formato), aa.nome_file(_nome(v), v.data, formato))
    v.versione += 1
    audit(db(), utente(), "esec_verbali", v.id, "ARCHIVIATO", {"percorso": v.documento_percorso})
    await db().commit()
    return await _risposta(contratto_id, v.id)
