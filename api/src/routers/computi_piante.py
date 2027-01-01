"""Computi: legame con la pianta DXF (31/12/2026, progettazione/aura_computi_ifc_chat.md). Tutto sotto /api/v1/contabilita/computi-piante.

La lettura della pianta è quella di sempre (POST /contabilita/bozze/<id>/planimetria), che non conserva nulla. Se l'utente sceglie di
conservarla si passa di qui: il file va nell'archivio dell'app con i parametri di lettura, e le misure proposte hanno la loro origine.

- POST `/bozze/<bozza_id>/misura`: conserva la pianta e propone le lavorazioni (il computo si salva poi, con le voci scelte);
- GET `/bozze/<bozza_id>`: le piante conservate con il computo;
- POST `/<pianta_id>/confronto` e `/<pianta_id>/aggiorna`: che cosa cambia con una DXF nuova, e l'applicazione di ciò che si è visto;
- GET `/<pianta_id>/file`, DELETE `/<pianta_id>`.

I calcoli stanno in common/contabilita/computo_pianta.py e computo_origini.py."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, impostazioni, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field, ValidationError
from routers.computi_ifc import CAMBIATO, RIVEDI, salva
from routers.contabilita_bozze import NON_VALIDO, SCHEDA, Misurazione, _bozza, _intera, _proposte
from routers.contabilita_computi import _caricato
from sqlalchemy import or_, select
from web import ErroreApi, allegato, limite_righe, nessun_contenuto

from common import archivio
from common.contabilita import computo_bozza as B
from common.contabilita import computo_origini as O
from common.contabilita import computo_pianta as P
from common.contabilita import planimetria as PL
from common.contabilita.modelli import BozzaComputo
from common.contabilita.modelli_origini import PiantaComputo
from common.models import nuovo_id

bp = Blueprint("computi_piante", __name__, url_prefix="/api/v1/contabilita/computi-piante")
bp.register_error_handler(B.BozzaNonValida, lambda e: ({"detail": str(e)}, NON_VALIDO))

PARAMETRI = ("altezza", "altezza_porte", "altezza_finestre", "davanzale", "altezza_rivestimento", "muro_esterno", "riquadrature")


class Nuova(BaseModel):
    """Le scelte per rileggere la pianta nuova; vuote, quelle della versione di prima."""

    ruoli: dict[str, str] = Field(default_factory=dict, max_length=2000)
    unita: Literal["mm", "cm", "m"] | None = None
    versione_bozza: int | None = None
    firma: str | None = Field(None, max_length=64)


def _scelte(modello: type[BaseModel]):
    try:
        return modello.model_validate_json(request.form.get("scelte") or "{}")
    except ValidationError as e:
        raise ErroreApi(NON_VALIDO, f"Valore non ammesso: {'.'.join(map(str, e.errors()[0]['loc']))}") from e


async def _pianta(id_: str) -> PiantaComputo:
    p = await db().get(PiantaComputo, id_)
    if p is None or p.ente_id != ente_id() or p.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pianta non trovata")
    return p


def _vista(p: PiantaComputo, righe: int, ultima: bool) -> dict[str, Any]:
    return {"id": p.id, "radice_id": p.radice_id, "numero": p.numero, "nome_file": p.nome_file, "dimensione": p.dimensione, "righe": righe, "ultima": ultima,
            "lavori": [PL.LAVORI[k][0] for k in p.parametri.get("lavori") or [] if k in PL.LAVORI], "locali": sum(1 for x in p.elementi if x.get("tipo") == P.LOCALE),
            "caricata_da": p.creato_da, "caricata_il": p.created_at.isoformat() if p.created_at else None}  # fmt: skip


async def _archivia(contenuto: bytes, nome: str) -> archivio.FileArchiviato:
    return await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)


async def _del_computo(b: BozzaComputo) -> list[PiantaComputo]:
    """Quelle caricate con il computo e quelle da cui vengono le sue misure (una copia usa le piante dell'originale)."""
    usate = await asyncio.to_thread(O.fonti, b.dati, O.DXF)
    return list((await db().scalars(select(PiantaComputo).where(
        PiantaComputo.ente_id == ente_id(), PiantaComputo.eliminato_il.is_(None), or_(PiantaComputo.bozza_id == b.id, PiantaComputo.id.in_(list(usate))))
        .order_by(PiantaComputo.created_at, PiantaComputo.numero))).all())  # fmt: skip


@bp.get("/bozze/<bozza_id>")
@richiede_voce(SCHEDA, "mostra")
async def piante(bozza_id: str):
    b = await _bozza(bozza_id)
    righe = O.fonti(b.dati, O.DXF)
    tutte = await _del_computo(b)
    ultime: dict[str, PiantaComputo] = {}
    for p in tutte:
        if p.radice_id not in ultime or p.numero > ultime[p.radice_id].numero:
            ultime[p.radice_id] = p
    return {"piante": [_vista(p, righe.get(p.id, 0), ultime[p.radice_id] is p) for p in tutte]}


@bp.post("/bozze/<bozza_id>/misura")
@richiede_voce(SCHEDA, "usa")
async def misura(bozza_id: str):
    """Come `planimetria` con i `lavori`, ma la pianta si conserva e le righe di misura hanno l'origine. Il computo si salva dall'app."""
    b = await _bozza(bozza_id)
    contenuto, nome = _caricato()
    m = _scelte(Misurazione)
    if not (lavori := [k for k in dict.fromkeys(m.lavori) if k in PL.LAVORI]):
        raise ErroreApi(NON_VALIDO, "Scegli i lavori da misurare")
    par = {k: getattr(m, k) for k in PARAMETRI}
    id_ = nuovo_id()

    def calcola():
        letta = PL.leggi(contenuto, m.ruoli, m.unita)
        r = P.riconosci(letta)
        locali = P.per_chiave({k: v.model_dump(exclude_defaults=True) for k, v in m.locali.items()}, r.chiavi)
        aperture = P.per_chiave({k: v.model_dump(exclude_defaults=True) for k, v in m.aperture.items()}, r.chiavi)
        return letta, r, locali, aperture, P.lavorazioni(letta, r.chiavi, lavori, PL.Parametri(**par), locali, aperture, m.ricerche, id_)

    letta, r, locali, aperture, righe = await asyncio.to_thread(calcola)
    if not righe:
        raise ErroreApi(NON_VALIDO, "Con queste scelte non c'è nulla da misurare: controlla i ruoli dei layer")
    arch = await _archivia(contenuto, nome)
    # tutti i ruoli, anche quelli proposti da AURA: la pianta nuova si legge allo stesso modo
    parametri = {**par, "unita": letta.unita, "unita_file": letta.unita_file, "ruoli": {x["nome"]: x["ruolo"] for x in letta.layer}, "lavori": lavori, "ricerche": m.ricerche,
                 "locali": locali, "aperture": aperture}  # fmt: skip
    p = PiantaComputo(id=id_, ente_id=ente_id(), bozza_id=b.id, radice_id=id_, numero=1, nome_file=nome, percorso=arch.percorso, sha256=arch.sha256,
                      dimensione=arch.dimensione, parametri=parametri, elementi=r.elementi, chiavi={k: [a.origine["chiave"] for a in x] for k, (_, x) in righe.items()},
                      creato_da=utente().username)  # fmt: skip
    db().add(p)
    audit(db(), utente(), "contab_computi_piante", id_, "CARICATA", {"nome": nome, "bozza_id": b.id})
    await db().commit()
    return {**await _proposte(await _bozza(bozza_id), [x for x, _ in righe.values()]), "pianta": id_}


async def _confronto(p: PiantaComputo, b: BozzaComputo, contenuto: bytes, n: Nuova):
    """(pianta letta, riconosciute, parametri nuovi, righe, confronto). Le righe hanno l'id provvisorio: la pianta nuova non è ancora salvata."""
    famiglia = {x.id: x for x in (await db().scalars(select(PiantaComputo).where(PiantaComputo.ente_id == ente_id(), PiantaComputo.radice_id == p.radice_id))).all()}
    if not any(famiglia.keys() & {k} for k in O.fonti(b.dati, O.DXF)):
        raise ErroreApi(NON_VALIDO, "Il computo non ha più misure di questa pianta")
    q, dati = dict(p.parametri), b.dati

    def calcola():
        ruoli = {**(q.get("ruoli") or {}), **n.ruoli}
        letta = PL.leggi(contenuto, ruoli, n.unita or q.get("unita"))
        if n.unita is None and letta.unita_file and letta.unita_file != q.get("unita_file"):  # il CAD ora dichiara un'altra unità
            letta = PL.leggi(contenuto, ruoli, letta.unita_file)
        r = P.riconosci(letta, p.elementi)
        usati = {o.get("lavoro") for _, _, _, o in O.con_origine(dati) if o["tipo"] == O.DXF and o.get("pianta") in famiglia} & PL.LAVORI.keys()
        lavori = [k for k in PL.LAVORI if k in usati]
        righe = P.lavorazioni(letta, r.chiavi, lavori, PL.Parametri(**{k: q[k] for k in PARAMETRI if k in q}), q.get("locali") or {}, q.get("aperture") or {}, None,
                              O.NUOVA_FONTE)  # fmt: skip
        gia = {k: set(v) for k, v in (p.chiavi or {}).items()}
        return letta, r, righe, P.aggiorna(dati, {k: x for k, (_, x) in righe.items()}, set(lavori), set(famiglia), gia)

    return await asyncio.to_thread(calcola)


async def _pianta_e_bozza(pianta_id: str) -> tuple[PiantaComputo, BozzaComputo]:
    p = await _pianta(pianta_id)
    # una copia del computo segue la pianta per conto suo
    return p, await _bozza(request.form.get("bozza_id") or p.bozza_id)


@bp.post("/<pianta_id>/confronto")
@richiede_voce(SCHEDA, "usa")
async def confronto(pianta_id: str):
    """Che cosa cambia con la DXF nuova (`file`): locali, aperture e muri, righe e importi delle voci. Non conserva né salva nulla."""
    p, b = await _pianta_e_bozza(pianta_id)
    contenuto, nome = _caricato()
    letta, r, _, c = await _confronto(p, b, contenuto, _scelte(Nuova))
    noti = (p.parametri.get("ruoli") or {}).keys()
    layer = [x | {"nuovo": x["nome"] not in noti} for x in letta.layer]
    avvisi = list(letta.avvisi)
    if mancano := sorted(k for k, v in (p.parametri.get("ruoli") or {}).items() if v != PL.IGNORA and k not in {x["nome"] for x in letta.layer}):
        avvisi.insert(0, "Nella pianta nuova non ci sono i layer: " + ", ".join(mancano[:10]))
    return {**await asyncio.to_thread(c.json, limite_righe(O.MAX_RIGHE)), "elementi": r.json(), "avvisi": avvisi, "layer": layer, "ruoli": PL.RUOLI, "unita": letta.unita,
            "unita_prima": p.parametri.get("unita"), "nome_file": nome, "versione_bozza": b.versione}  # fmt: skip


@bp.post("/<pianta_id>/aggiorna")
@richiede_voce(SCHEDA, "usa")
async def aggiorna(pianta_id: str):
    """Applica il confronto confermato (`firma`) e conserva la pianta nuova come versione successiva."""
    p, b = await _pianta_e_bozza(pianta_id)
    contenuto, nome = _caricato()
    n = _scelte(Nuova)
    if b.versione != n.versione_bozza:
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO)
    letta, r, righe, c = await _confronto(p, b, contenuto, n)
    if c.firma != n.firma:
        raise ErroreApi(HTTPStatus.CONFLICT, RIVEDI)
    id_ = nuovo_id()
    dati = O.sostituisci_fonte(c.dati, O.DXF, O.NUOVA_FONTE, id_)
    arch = await _archivia(contenuto, nome)
    ultimo = await db().scalar(select(PiantaComputo.numero).where(PiantaComputo.radice_id == p.radice_id, PiantaComputo.ente_id == ente_id()).order_by(PiantaComputo.numero.desc()).limit(1))
    # i lavori non più nel computo tengono le loro chiavi: se tornano, si sa che cosa era stato tolto
    chiavi = {**(p.chiavi or {}), **{k: [a.origine["chiave"] for a in x] for k, (_, x) in righe.items()}}
    ruoli = {**(p.parametri.get("ruoli") or {}), **{x["nome"]: x["ruolo"] for x in letta.layer}}
    db().add(PiantaComputo(id=id_, ente_id=ente_id(), bozza_id=b.id, radice_id=p.radice_id, numero=(ultimo or p.numero) + 1, nome_file=nome, percorso=arch.percorso,
                           sha256=arch.sha256, dimensione=arch.dimensione, parametri={**p.parametri, "unita": letta.unita, "unita_file": letta.unita_file, "ruoli": ruoli}, elementi=r.elementi, chiavi=chiavi,
                           creato_da=utente().username))  # fmt: skip
    audit(db(), utente(), "contab_computi_piante", id_, "CARICATA", {"nome": nome, "bozza_id": b.id, "al_posto_di": p.id})
    await db().flush()
    try:
        b = await salva(b, n.versione_bozza, dati, "AGGIORNATA_DA_PIANTA", {"pianta": id_, **{k: v for k, v in c.conteggi.items() if v}})
    except Exception:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, arch.percorso)  # la riga non c'è: il file non resta orfano
        raise
    return await _intera(b)


@bp.get("/<pianta_id>/file")
@richiede_voce(SCHEDA, "usa")
async def scarica(pianta_id: str):
    p = await _pianta(pianta_id)
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, p.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e
    nome = p.nome_file.rsplit(".", 1)[0]
    return allegato(contenuto, "image/vnd.dxf", f"{L.nome_sicuro(nome)}.dxf")


@bp.delete("/<pianta_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(pianta_id: str):
    """Smette di seguire la pianta: tutte le sue versioni. Le misure già nel computo restano, con i loro numeri."""
    p = await _pianta(pianta_id)
    for x in (await db().scalars(select(PiantaComputo).where(PiantaComputo.ente_id == ente_id(), PiantaComputo.radice_id == p.radice_id, PiantaComputo.eliminato_il.is_(None)))).all():
        x.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_computi_piante", p.radice_id, "ELIMINATA", {"nome": p.nome_file})
    await db().commit()
    return nessun_contenuto()
