"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): gruppi di elementi, matrici, raggruppamento e ricontrollo delle interferenze.

- `GET|POST /gruppi`, `PATCH|DELETE /gruppi/<id>`, `POST /gruppi/anteprima` {modelli, filtri, modo}
- `GET|POST /matrici`, `GET|PATCH|DELETE /matrici/<id>`, `POST /matrici/<id>/controlla` {cambiate, coppie}
- `GET /matrici/<id>/coppie/<coppia>/controlli` i controlli fatti per una coppia
- `GET /verifiche/<id>/gruppi?criterio=elemento|vicinanza|piano&distanza_m=&stato=` le interferenze raggruppate
- `PUT /verifiche/<id>/esiti` {chiavi, stato, nota} lo stato di più esiti insieme
- `POST /verifiche/<id>/ricontrolla` {chiavi}; `GET|POST /segnalazioni/<id>/ricontrolla`; `GET /ricontrolli/<id>`
Una segnalazione per gruppo: `POST /verifiche/<id>/segnalazioni` {gruppi} (bim.py). Le verifiche le esegue il worker."""

from __future__ import annotations

import asyncio
import uuid
from http import HTTPStatus
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import undefer

from common.bim import archivio as A
from common.bim import coordinamento as C
from common.bim import esplora as E
from common.bim import raggruppa as R
from common.bim import verifiche as V
from common.bim.modelli import STATI_ESITO, BimEsitoStato, BimModello, BimSegnalazione, BimVerifica, BimVersione, adesso
from common.bim.modelli_coordinamento import RICONTROLLO, BimGruppo, BimMatrice, BimRicontrollo
from common.models import Ruolo
from common.dati_ente.modelli import Sede
from deps import audit, db, ente_id, utente
from routers import bim as B
from web import ErroreApi, corpo, nessun_contenuto

bp = Blueprint("bim_coordinamento", __name__, url_prefix="/api/v1/bim")
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)
for _tipo in (E.RicercaNonValida, V.VerificaNonValida, R.CriterioNonValido):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))

MAX_CHIAVI = 50_000


# --- gruppi e matrici salvati --------------------------------------------------------------------------------


class DefinizioneGruppo(BaseModel):
    modelli: list[str] = Field(min_length=1, max_length=C.MAX_MODELLI)
    filtri: list[B.FiltroIn] = Field(default_factory=list, max_length=30)
    modo: Literal["tutti", "uno"] = "tutti"


class GruppoIn(DefinizioneGruppo):
    titolo: B.Titolo
    condivisa: bool = False
    sede_id: B.Id | None = None


class CoppiaIn(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z\-]{1,36}$")] | None = None
    a: str = Field(max_length=36)
    b: str = Field(max_length=36)
    # vuoti: quelli della matrice
    tipo: Literal[V.TIPI_CLASH] | None = None
    tolleranza_mm: float | None = Field(default=None, ge=0, le=10_000)
    distanza_mm: float | None = Field(default=None, ge=0, le=100_000)


class MatriceIn(BaseModel):
    titolo: B.Titolo
    condivisa: bool = False
    sede_id: B.Id | None = None
    tipo: Literal[V.TIPI_CLASH] = "rigido"
    tolleranza_mm: float = Field(default=10, ge=0, le=10_000)
    distanza_mm: float = Field(default=0, ge=0, le=100_000)
    coppie: list[CoppiaIn] = Field(min_length=1, max_length=C.MAX_COPPIE)


def _mia_o_condivisa(classe):
    return or_(classe.condivisa.is_(True), classe.creato_da == utente().username)


async def _salvato(classe, id_: str, cosa: str, modifica: bool = False):
    """Il proprio o condiviso; lo cambia solo chi l'ha creato, o un amministratore (come viste e ricerche)."""
    o = await db().scalar(select(classe).where(classe.id == id_, classe.ente_id == ente_id(), classe.eliminato_il.is_(None), _mia_o_condivisa(classe)))
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non c'è o non è condivisa con te")
    if modifica and o.creato_da != utente().username and not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, f"{cosa} si modifica solo da chi l'ha creata")
    return o


async def _elenco(classe) -> list:
    q = select(classe).where(classe.ente_id == ente_id(), classe.eliminato_il.is_(None), _mia_o_condivisa(classe))
    if (sede := request.args.get("sede_id", type=int)) is not None:
        q = q.where(or_(classe.sede_id == sede, classe.sede_id.is_(None)))
    return list((await db().scalars(q.order_by(classe.titolo).limit(1000))).all())


def _salvato_out(o) -> dict[str, Any]:
    return {**{k: B._iso(getattr(o, k)) for k in ("id", "titolo", "sede_id", "condivisa", "creato_da", "creato_il", "aggiornato_il")},
            "mia": o.creato_da == utente().username, "modificabile": o.creato_da == utente().username or utente().ha_ruolo(Ruolo.ADMIN), **o.dati}  # fmt: skip


async def _controlla_modelli(modelli: list[str]) -> None:
    ids = set(modelli)
    trovati = set((await db().scalars(select(BimModello.id).where(BimModello.id.in_(ids), BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None)))).all())
    if ids - trovati:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Un modello del gruppo non c'è più")


async def _gruppi_out(gruppi: list[BimGruppo]) -> list[dict[str, Any]]:
    ids = {m for g in gruppi for m in g.dati.get("modelli") or []}
    nomi = dict((await db().execute(select(BimModello.id, BimModello.titolo).where(BimModello.id.in_(ids), BimModello.eliminato_il.is_(None)))).all()) if ids else {}
    return [{**_salvato_out(g), "titoli_modelli": [nomi.get(m) for m in g.dati.get("modelli") or []]} for g in gruppi]


def _dati_gruppo(dati: GruppoIn) -> dict[str, Any]:
    filtri = [f.model_dump() for f in dati.filtri]
    E.filtro(filtri, dati.modo)  # campi e operatori giusti prima di salvare
    return {"modelli": list(dict.fromkeys(dati.modelli)), "filtri": filtri, "modo": dati.modo}


@bp.get("/gruppi")
@B._voce("mostra", "verifica")
async def elenco_gruppi():
    return await _gruppi_out(await _elenco(BimGruppo))


@bp.post("/gruppi")
@B._voce("usa", "verifica")
async def nuovo_gruppo():
    dati = corpo(GruppoIn)
    await _controlla_modelli(dati.modelli)
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    g = BimGruppo(id=str(uuid.uuid4()), ente_id=ente_id(), titolo=dati.titolo, condivisa=dati.condivisa, sede_id=dati.sede_id, dati=_dati_gruppo(dati),
                  creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(g)
    audit(db(), utente(), "bim_gruppo", g.id, "CREAZIONE", {"titolo": g.titolo})
    await db().commit()
    return (await _gruppi_out([g]))[0], HTTPStatus.CREATED


@bp.patch("/gruppi/<id_>")
@B._voce("usa", "verifica")
async def modifica_gruppo(id_: str):
    """Con tutti i dati, come nella creazione."""
    g = await _salvato(BimGruppo, id_, "Il gruppo", modifica=True)
    dati = corpo(GruppoIn)
    await _controlla_modelli(dati.modelli)
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    B._cambi(g, {"titolo": dati.titolo, "condivisa": dati.condivisa, "sede_id": dati.sede_id, "dati": _dati_gruppo(dati),
                 "modificato_da": utente().username, "aggiornato_il": adesso()})  # fmt: skip
    audit(db(), utente(), "bim_gruppo", g.id, "MODIFICA", {"titolo": g.titolo})
    await db().commit()
    return (await _gruppi_out([g]))[0]


@bp.delete("/gruppi/<id_>")
@B._voce("usa", "verifica")
async def elimina_gruppo(id_: str):
    g = await _salvato(BimGruppo, id_, "Il gruppo", modifica=True)
    matrici = (await db().scalars(select(BimMatrice).where(BimMatrice.ente_id == ente_id(), BimMatrice.eliminato_il.is_(None)))).all()
    if usano := [m for m in matrici if any(g.id in (c["a"], c["b"]) for c in m.dati.get("coppie") or [])]:
        # il titolo di una matrice personale di un altro non si dice
        visibili = [f"«{m.titolo}»" for m in usano if m.condivisa or m.creato_da == utente().username]
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il gruppo è usato in una matrice{': ' + ', '.join(visibili[:3]) if visibili else ' di un altro utente'}")
    g.eliminato_il = adesso()
    audit(db(), utente(), "bim_gruppo", g.id, "ELIMINAZIONE", {"titolo": g.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/gruppi/anteprima")
@B._voce("mostra", "verifica")
async def anteprima_gruppo():
    """Quanti elementi prende adesso, sulle ultime versioni pronte dei modelli."""
    dati = corpo(DefinizioneGruppo)
    await _controlla_modelli(dati.modelli)
    pronte = await C.ultime_pronte(db(), ente_id(), dati.modelli)
    titoli = dict((await db().execute(select(BimModello.id, BimModello.titolo).where(BimModello.id.in_(dati.modelli)))).all())
    percorsi = {v.id: await B._file_versione(v, A.INDICE) for v in pronte.values()}
    filtri = [f.model_dump() for f in dati.filtri]
    await B._libera()
    esito = await asyncio.to_thread(lambda: C.anteprima([(v, B._indici().elementi(p)) for v, p in percorsi.items()], filtri, dati.modo))
    per_versione = esito.pop("versioni")
    return {**esito, "modelli": [{"id": m, "titolo": titoli.get(m), "versione": pronte[m].id if m in pronte else None,
                                 "numero": pronte[m].numero if m in pronte else None, "elementi": per_versione.get(pronte[m].id) if m in pronte else None}
                                for m in dict.fromkeys(dati.modelli)]}  # fmt: skip


async def _matrici_out(matrici: list[BimMatrice]) -> list[dict[str, Any]]:
    fatti = await C.situazione(db(), matrici)
    ids = {c[k] for m in matrici for c in m.dati.get("coppie") or [] for k in ("a", "b")}
    gruppi = await C._gruppi(db(), ente_id(), ids) if ids else {}
    fuori = []
    for m in matrici:
        d = _salvato_out(m)
        d["coppie"] = [{**c, "titolo_a": gruppi[c["a"]].titolo if c["a"] in gruppi else None, "titolo_b": gruppi[c["b"]].titolo if c["b"] in gruppi else None,
                        "controllo": fatti[m.id].get(c["id"])} for c in d.get("coppie") or []]  # fmt: skip
        fuori.append(d)
    return fuori


async def _dati_matrice(dati: MatriceIn, prima: dict[str, Any] | None = None) -> dict[str, Any]:
    ids = {x for c in dati.coppie for x in (c.a, c.b)}
    # quelli che si vedono, e quelli che nella matrice c'erano già
    gia = {c[k] for c in (prima or {}).get("coppie") or [] for k in ("a", "b")}
    visibili = set((await db().scalars(select(BimGruppo.id).where(BimGruppo.id.in_(ids), BimGruppo.ente_id == ente_id(), BimGruppo.eliminato_il.is_(None),
                                                                  or_(_mia_o_condivisa(BimGruppo), BimGruppo.id.in_(gia))))).all())  # fmt: skip
    if ids - visibili:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Un gruppo della matrice non c'è più o non è condiviso con te")
    coppie, viste, usati = [], set(), set()
    for c in dati.coppie:
        x = c.model_dump()
        tipo = c.tipo or dati.tipo
        if tipo == "distanza" and not (c.distanza_mm if c.distanza_mm is not None else dati.distanza_mm):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Per cercare gli elementi troppo vicini serve una distanza maggiore di zero")
        stessa = (*sorted((c.a, c.b)), tipo)
        if stessa in viste:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La stessa coppia di gruppi compare due volte con lo stesso controllo")
        viste.add(stessa)
        x["id"] = c.id if c.id and c.id not in usati else str(uuid.uuid4())
        usati.add(x["id"])
        coppie.append(x)
    return {"tipo": dati.tipo, "tolleranza_mm": dati.tolleranza_mm, "distanza_mm": dati.distanza_mm, "coppie": coppie}


@bp.get("/matrici")
@B._voce("mostra", "verifica")
async def elenco_matrici():
    return await _matrici_out(await _elenco(BimMatrice))


@bp.get("/matrici/<id_>")
@B._voce("mostra", "verifica")
async def leggi_matrice(id_: str):
    return (await _matrici_out([await _salvato(BimMatrice, id_, "La matrice")]))[0]


@bp.post("/matrici")
@B._voce("usa", "verifica")
async def nuova_matrice():
    dati = corpo(MatriceIn)
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    m = BimMatrice(id=str(uuid.uuid4()), ente_id=ente_id(), titolo=dati.titolo, condivisa=dati.condivisa, sede_id=dati.sede_id,
                   dati=await _dati_matrice(dati), creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(m)
    audit(db(), utente(), "bim_matrice", m.id, "CREAZIONE", {"titolo": m.titolo, "coppie": len(dati.coppie)})
    await db().commit()
    return (await _matrici_out([m]))[0], HTTPStatus.CREATED


@bp.patch("/matrici/<id_>")
@B._voce("usa", "verifica")
async def modifica_matrice(id_: str):
    """Con tutti i dati; una coppia che tiene il suo `id` tiene anche i controlli già fatti."""
    m = await _salvato(BimMatrice, id_, "La matrice", modifica=True)
    dati = corpo(MatriceIn)
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    B._cambi(m, {"titolo": dati.titolo, "condivisa": dati.condivisa, "sede_id": dati.sede_id, "dati": await _dati_matrice(dati, m.dati),
                 "modificato_da": utente().username, "aggiornato_il": adesso()})  # fmt: skip
    audit(db(), utente(), "bim_matrice", m.id, "MODIFICA", {"titolo": m.titolo, "coppie": len(dati.coppie)})
    await db().commit()
    return (await _matrici_out([m]))[0]


@bp.delete("/matrici/<id_>")
@B._voce("usa", "verifica")
async def elimina_matrice(id_: str):
    m = await _salvato(BimMatrice, id_, "La matrice", modifica=True)
    m.eliminato_il = adesso()
    audit(db(), utente(), "bim_matrice", m.id, "ELIMINAZIONE", {"titolo": m.titolo})
    await db().commit()
    return nessun_contenuto()


class ControllaIn(BaseModel):
    cambiate: bool = False  # solo gli elementi cambiati dall'ultimo controllo di ogni coppia
    coppie: list[str] | None = Field(default=None, max_length=C.MAX_COPPIE)


@bp.post("/matrici/<id_>/controlla")
@B._voce("usa", "verifica")
async def controlla_matrice(id_: str):
    """Una verifica in coda per coppia, sulle ultime versioni pronte. `saltate` dice quali coppie non si controllano e perché."""
    dati = corpo(ControllaIn)
    m = await _salvato(BimMatrice, id_, "La matrice")
    ids, saltate = await C.prepara_matrice(db(), ente_id=ente_id(), matrice=m, dall_ultimo=dati.cambiate, solo=dati.coppie, creato_da=utente().username)
    audit(db(), utente(), "bim_matrice", m.id, "CONTROLLO", {"verifiche": len(ids), "saltate": len(saltate), "solo_cambiati": dati.cambiate})
    await db().commit()
    return {"verifiche": ids, "saltate": saltate}, HTTPStatus.ACCEPTED


@bp.get("/matrici/<id_>/coppie/<coppia>/controlli")
@B._voce("mostra", "verifica")
async def controlli_coppia(id_: str, coppia: str):
    m = await _salvato(BimMatrice, id_, "La matrice")
    return [{**B._verifica_out(v), "origine": p.origine} for p, v in (await C.prove(db(), m.id)).get(coppia, [])[:200]]


# --- interferenze raggruppate, stato di più esiti -----------------------------------------------------------------


async def _clash(id_: str) -> BimVerifica:
    v = await B._verifica(id_, esiti=True)
    if v.tipo != "clash":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Vale solo per le interferenze")
    return v


async def _aggiungi_piani(v: BimVerifica, esiti: list[dict]) -> None:
    """Le verifiche di prima non dicono il piano: si legge dall'indice, se il file c'è ancora."""
    mancano: dict[int, set[str]] = {}
    for e in esiti:
        for x in (e.get("a"), e.get("b")):
            if isinstance(x, dict) and "piano" not in x and x.get("guid") and isinstance(x.get("modello"), int) and x["modello"] < len(v.versioni):
                mancano.setdefault(x["modello"], set()).add(x["guid"])
    if not mancano:
        return
    righe = {x.id: x for x in (await db().scalars(select(BimVersione).where(BimVersione.id.in_(v.versioni), BimVersione.ente_id == ente_id()))).all()}
    piani: dict[tuple[int, str], str | None] = {}
    for i, guid in mancano.items():
        if v.versioni[i] not in righe:
            continue
        try:
            percorso = await B._file_versione(righe[v.versioni[i]], A.INDICE)
        except A.ErroreArchivio:
            continue

        def leggi(percorso=percorso, i=i, guid=guid):
            for e, nomi in C._con_piani(B._indici().elementi(percorso)):
                if e.get("guid") in guid:
                    piani[i, e["guid"]] = next(iter(E.valori(e, "piano", nomi)), None)

        await asyncio.to_thread(leggi)
    for e in esiti:
        for lato in ("a", "b"):
            if isinstance(x := e.get(lato), dict) and (x.get("modello"), x.get("guid")) in piani:
                e[lato] = {**x, "piano": piani[x["modello"], x["guid"]]}


@bp.get("/verifiche/<id_>/gruppi")
@B._voce("mostra", "verifica")
async def esiti_raggruppati(id_: str):
    """?criterio=elemento|vicinanza|piano&distanza_m=1&stato=nuovo,accettato (senza stato: tutti)."""
    v = await _clash(id_)
    criterio = request.args.get("criterio") or "elemento"
    stati = await B._stati(v.id)
    voluti = {s for s in (request.args.get("stato") or "").split(",") if s}
    tutti = await asyncio.to_thread(V.decomprimi, v.esiti)
    esiti = [x for e in tutti if (x := B._esito_out(e, stati.get(e["chiave"]), v.versioni)) and (not voluti or x["stato"] in voluti)]
    if criterio != "elemento":
        await _aggiungi_piani(v, esiti)
    try:
        distanza = float((request.args.get("distanza_m") or str(R.DISTANZA_M)).replace(",", "."))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "distanza_m: serve un numero") from e
    gruppi = await asyncio.to_thread(R.raggruppa, esiti, criterio, distanza)
    return {"criterio": criterio, "distanza_m": distanza if criterio == "vicinanza" else None, "gruppi": gruppi, "interferenze": len(esiti), "totale": len(tutti)}


class StatiIn(BaseModel):
    chiavi: list[str] = Field(min_length=1, max_length=MAX_CHIAVI)
    stato: Literal[STATI_ESITO]
    nota: Annotated[B.Testo, Field(max_length=5000)] | None = None


@bp.put("/verifiche/<id_>/esiti")
@B._voce("usa", "verifica")
async def stato_esiti(id_: str):
    """Lo stesso stato (e la nota, se c'è nella richiesta) a più esiti."""
    v = await B._verifica(id_, esiti=True)
    dati = corpo(StatiIn)
    chiavi = list(dict.fromkeys(dati.chiavi))
    await B._esiti_scelti(v, chiavi)
    stati = await B._stati(v.id, blocca=True)
    for c in chiavi:
        if (s := stati.get(c)) is None:
            s = BimEsitoStato(verifica_id=v.id, chiave=c)
            db().add(s)
        s.stato, s.modificato_da = dati.stato, utente().username
        if "nota" in dati.model_fields_set:
            s.nota = dati.nota or None
    audit(db(), utente(), "bim_verifica", v.id, "STATO_ESITI", {"stato": dati.stato, "esiti": len(chiavi)})
    await db().commit()
    return {"aggiornati": len(chiavi), "stato": dati.stato}


# --- ricontrollo --------------------------------------------------------------------------------------------------


async def _ricontrollo_out(v: BimVerifica) -> dict[str, Any]:
    fuori = {k: B._iso(getattr(v, k)) for k in ("id", "stato", "errore", "riepilogo", "creato_da", "creato_il", "finita_il")}
    esiti = []
    for e in await asyncio.to_thread(V.decomprimi, v.esiti):
        # qui i lati hanno la posizione della versione: si dà l'id, per evidenziare gli elementi nel modello
        lati = {k: {**e[k], "versione": v.versioni[e[k]["versione"]] if isinstance(e[k].get("versione"), int) else None} for k in ("a", "b")}
        esiti.append({**e, **lati})
    return {**fuori, "versioni": v.versioni, "esiti": esiti}


class RicontrollaIn(BaseModel):
    chiavi: list[str] = Field(min_length=1, max_length=C.MAX_RICONTROLLO)


@bp.post("/verifiche/<id_>/ricontrolla")
@B._voce("usa", "verifica")
async def ricontrolla_esiti(id_: str):
    """Riprova solo quegli esiti sulle ultime versioni pronte: lo stato degli esiti non cambia da solo."""
    v = await _clash(id_)
    scelti = await B._esiti_scelti(v, list(dict.fromkeys(corpo(RicontrollaIn).chiavi)))
    r = await C.avvia_ricontrollo(db(), ente_id=ente_id(), interferenze=[(v, e) for e in scelti.values()], creato_da=utente().username)
    await db().commit()
    return await _ricontrollo_out(r), HTTPStatus.ACCEPTED


@bp.get("/ricontrolli/<id_>")
@B._voce("mostra")
async def leggi_ricontrollo(id_: str):
    v = await B._verifica(id_, esiti=True)
    if v.tipo != RICONTROLLO:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Ricontrollo non trovato")
    return await _ricontrollo_out(v)


@bp.get("/segnalazioni/<id_>/ricontrolla")
@B._voce("mostra")
async def stato_ricontrollo(id_: str):
    """Quante interferenze sono legate alla segnalazione e com'è andato l'ultimo ricontrollo."""
    s = await B._segnalazione(id_)
    quante = len(set((await db().scalars(select(BimEsitoStato.chiave).join(BimVerifica, BimVerifica.id == BimEsitoStato.verifica_id).where(
        BimEsitoStato.segnalazione_id == s.id, BimVerifica.ente_id == ente_id(), BimVerifica.tipo == "clash"))).all()))  # fmt: skip
    ultimo = await db().scalar(select(BimVerifica).options(undefer(BimVerifica.esiti)).join(BimRicontrollo, BimRicontrollo.verifica_id == BimVerifica.id).where(
        BimRicontrollo.segnalazione_id == s.id, BimVerifica.eliminato_il.is_(None)).order_by(BimRicontrollo.creato_il.desc()).limit(1))  # fmt: skip
    return {"interferenze": quante, "ultimo": await _ricontrollo_out(ultimo) if ultimo is not None else None}


@bp.post("/segnalazioni/<id_>/ricontrolla")
@B._voce("usa", "cantiere")
async def ricontrolla_segnalazione(id_: str):
    s: BimSegnalazione = await B._segnalazione(id_)
    interferenze = await C.interferenze_di(db(), ente_id(), s.id)
    if not interferenze:
        raise ErroreApi(HTTPStatus.CONFLICT, "La segnalazione non viene da un controllo delle interferenze di AURA: non c'è che cosa ricontrollare")
    r = await C.avvia_ricontrollo(db(), ente_id=ente_id(), interferenze=interferenze, segnalazione=s, creato_da=utente().username)
    audit(db(), utente(), "bim_segnalazione", s.id, "RICONTROLLO", {"interferenze": len(interferenze)})
    await db().commit()
    return await _ricontrollo_out(r), HTTPStatus.ACCEPTED
