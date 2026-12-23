"""AURA – Energia: impianti di produzione da associare (23/12/2026). Come le unità del catasto, un impianto importato
senza la sede sta sulla sede di ambito NXXX (routers/energia.py) finché qui non si sceglie la sede vera.

Lettura: energia.autoproduzione «mostra»; associazione: «usa».
"""

from __future__ import annotations

from http import HTTPStatus

from auth.gruppi import permesso, richiede_voce
from deps import audit, db, db_nocobase, richiede_ente_nocobase, utente
from flask import Blueprint, request
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from web import ErroreApi

from common import gruppi as G
from common.energia import registro as R
from common.energia.codici import Sedi, ricorda
from common.energia.produzione import Impianto
from common.nocobase import scrittura
from common.nocobase.modelli import Ambito

bp = Blueprint("energia_da_associare", __name__, url_prefix="/api/v1/energia/impianti")
VOCE = "energia.autoproduzione"


@bp.get("/da_associare")
@richiede_voce(VOCE, "mostra")
async def da_associare():
    """Impianti sulle sedi di ambito, per ambito, con le sedi proposte (prima quelle dello stesso ambito)."""
    richiede_ente_nocobase()
    s = db_nocobase()
    sedi = await Sedi.carica(s)
    impianti = (await s.scalars(select(Impianto).where(
        Impianto.valido_al.is_(None), Impianto.sede_id.in_(sedi.di_ambito)).order_by(Impianto.tipo, Impianto.denominazione))).all()  # fmt: skip
    nomi = {a.numero: a.nome for a in (await s.scalars(await scrittura.seleziona(s, Ambito))).all()}
    codici = {x.id: x.codice for x in sedi.sedi}
    gruppi: dict[int, list[dict]] = {}
    for o in impianti:
        numero = sedi.di_ambito[o.sede_id]
        trovate = {p["id"]: p for t in (o.riferimento_sede, o.denominazione, o.ubicazione) if t for p in sedi.proposte(t)}
        proposte = sorted(trovate.values(), key=lambda p: not codici[p["id"]].startswith(str(numero)))[:3]
        gruppi.setdefault(numero, []).append({
            "id": o.id, "denominazione": o.denominazione, "tipo": o.tipo, "stato": o.stato, "ubicazione": o.ubicazione,
            "potenza_kw": float(o.potenza_kw) if o.potenza_kw is not None else None, "luogo_nel_file": o.riferimento_sede,
            "proposte": proposte})  # fmt: skip
    return {"ambiti": [{"numero": n, "nome": nomi.get(n), "impianti": gruppi[n]} for n in sorted(gruppi)], "totale": len(impianti),
            "modificabile": G.basta(await permesso(VOCE), G.USA)}  # fmt: skip


@bp.post("/associa")
@richiede_voce(VOCE, "usa")
async def associa():
    """{id, sede_id}: l'impianto va sulla sede vera. Il luogo scritto nel file si ricorda per le importazioni seguenti
    quando nessun altro impianto con lo stesso luogo sta su una sede diversa («Ospedale di X» può valere per più sedi)."""
    richiede_ente_nocobase()
    corpo = request.get_json(silent=True)
    corpo = corpo if isinstance(corpo, dict) else {}
    id_, sede_id = corpo.get("id"), corpo.get("sede_id")
    if not isinstance(id_, int) or not isinstance(sede_id, int):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Servono id (impianto) e sede_id")
    s, chi = db_nocobase(), utente().username
    o = (await s.scalars(select(Impianto).where(Impianto.id == id_, Impianto.valido_al.is_(None)))).first()
    if o is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Impianto non trovato")
    sedi = await Sedi.carica(s)
    if sede_id not in {x.id for x in sedi.sedi}:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
    if sede_id in sedi.di_ambito:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli una sede vera, non la sede di ambito")
    if o.sede_id not in sedi.di_ambito:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'impianto è già associato a una sede: aggiorna l'elenco")
    prima = o.sede_id
    rif, ricordato = o.riferimento_sede, False
    try:
        for k, v in (await R.prepara(s, "energia_impianti", {"sede_id": sede_id}, o)).items():
            setattr(o, k, v)
        scrittura.segna_modifica(o, chi)
        await s.flush()
        if rif and rif.upper() not in sedi.per_codice and not await s.scalar(select(func.count(Impianto.id)).where(
                Impianto.riferimento_sede == rif, Impianto.valido_al.is_(None), Impianto.sede_id != sede_id)):  # fmt: skip
            await ricorda(s, rif, sede_id, chi)
            ricordato = True
        audit(db(), utente(), "energia_impianti", str(o.id), "ASSOCIATO", {"sede_id": sede_id, "da": prima, "ricordato": ricordato})
        for x in dict.fromkeys((s, db())):
            await x.commit()
    except R.RegolaViolata as e:
        raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    except DBAPIError as e:
        for x in dict.fromkeys((s, db())):
            await x.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il database ha rifiutato l'associazione") from e
    return {"id": id_, "sede_id": sede_id, "ricordato": ricordato}
