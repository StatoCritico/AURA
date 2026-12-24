"""AURA – Contabilità → Prezzari → Aggiornamenti (23/12/2026): quali siti dei prezzari regionali controllare e le edizioni trovate.

L'API scrive solo le scelte: scarica e importa il worker (worker/src/prezzari_fonti.py), di solito entro un minuto.
"""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

from flask import Blueprint
from pydantic import BaseModel, Field
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, impostazioni, utente
from web import ErroreApi, allegato, corpo
from common import archivio
from common.contabilita import fonti_prezzari as F
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario

bp = Blueprint("contabilita_fonti", __name__, url_prefix="/api/v1/contabilita/prezzari/fonti")
SCHEDA = "contabilita.prezzari"
EDIZIONI = 6  # per fonte, le più recenti
DURATA = timedelta(minutes=30)  # oltre, un controllo ancora «in corso» si è interrotto


def _fonte(sigla: str) -> F.Fonte:
    f = F.catalogo().get(sigla)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte non trovata")
    return f


async def _stato(sigla: str) -> FontePrezzario | None:
    return (await db().scalars(select(FontePrezzario).where(FontePrezzario.ente_id == ente_id(), FontePrezzario.sigla == sigla))).one_or_none()


def _edizione_out(e: EdizionePrezzario) -> dict[str, Any]:
    return {"id": e.id, "anno": e.anno, "variante": e.variante, "formato": e.formato, "motivo": e.motivo, "stato": e.stato, "voci": e.voci,
            "messaggio": e.messaggio, "prezzario_id": e.prezzario_id, "trovata_il": e.trovata_il, "byte": sum(f.get("byte") or 0 for f in e.file),
            "file": [f["nome"] for f in e.file]}  # fmt: skip


def _out(f: F.Fonte, s: FontePrezzario | None, edizioni: list[EdizionePrezzario]) -> dict[str, Any]:
    esito, messaggio = (s.esito, s.messaggio) if s else (None, None)
    in_corso = bool(s and s.da_controllare)
    if esito == F.IN_CORSO and not in_corso:
        in_corso = datetime.now() - s.ultimo_controllo < DURATA
        if not in_corso:
            esito, messaggio = F.ERRORE, "Il controllo si è interrotto: riprova"
    return {"sigla": f.sigla, "territorio": f.territorio, "pagina": f.pagina, "controllabile": f.controllabile, "automatica": f.automatica,
            "provata": f.provata, "motivo": f.motivo, "condizioni": f.condizioni, "condizioni_url": f.condizioni_url, "cadenza": f.cadenza,
            "ha_varianti": f.varianti, "attiva": bool(s and s.attiva), "importa": s.importa if s else True, "variante": s.variante if s else None,
            "varianti": (s.varianti if s else None) or [], "in_corso": in_corso, "ultimo_controllo": s.ultimo_controllo if s else None,
            "esito": esito, "messaggio": messaggio, "edizioni": [_edizione_out(e) for e in edizioni[:EDIZIONI]]}  # fmt: skip


async def _edizioni(sigla: str | None = None) -> dict[str, list[EdizionePrezzario]]:
    q = select(EdizionePrezzario).where(EdizionePrezzario.ente_id == ente_id())
    if sigla:
        q = q.where(EdizionePrezzario.sigla == sigla)
    per_fonte: dict[str, list[EdizionePrezzario]] = {}
    for e in await db().scalars(q.order_by(EdizionePrezzario.trovata_il.desc(), EdizionePrezzario.id)):
        per_fonte.setdefault(e.sigla, []).append(e)
    return per_fonte


@bp.get("")
@richiede_voce(SCHEDA, "mostra")
async def elenco():
    stati = {s.sigla: s for s in await db().scalars(select(FontePrezzario).where(FontePrezzario.ente_id == ente_id()))}
    edizioni = await _edizioni()
    return {"fonti": [_out(f, stati.get(k), edizioni.get(k, [])) for k, f in F.catalogo().items()], "ora": impostazioni().prezzari_ora,
            "giorno": impostazioni().prezzari_giorno}


class Scelte(BaseModel):
    attiva: bool
    importa: bool = True
    variante: str | None = Field(default=None, max_length=60)


@bp.put("/<sigla>")
@richiede_voce(SCHEDA, "usa")
async def scegli(sigla: str):
    """Accende o spegne lo scaricamento: una fonte spenta si controlla lo stesso, ma si avvisa soltanto. Quando si accende, o cambia la
    zona, il primo controllo parte subito."""
    f, x = _fonte(sigla), corpo(Scelte)
    if x.attiva and not f.controllabile:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{f.territorio}: {f.motivo}")
    s = await _stato(sigla)
    if s is None:
        s = FontePrezzario(ente_id=ente_id(), sigla=sigla, attiva=False, importa=True, da_controllare=False, errori=0)
        db().add(s)
    if x.variante and f.varianti and s.varianti and x.variante not in s.varianti:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Zona non trovata fra i file di questo prezzario")
    variante = x.variante if f.varianti else None
    if x.attiva and (not s.attiva or variante != s.variante):
        s.da_controllare = True
    elif not x.attiva:
        s.da_controllare = False
    s.attiva, s.importa, s.variante = x.attiva, x.importa, variante
    audit(db(), utente(), "prezzari_fonti", sigla, "modifica", x.model_dump())
    await db().commit()
    return _out(f, s, (await _edizioni(sigla)).get(sigla, []))


@bp.post("/<sigla>/controlla")
@richiede_voce(SCHEDA, "usa")
async def controlla(sigla: str):
    f, s = _fonte(sigla), await _stato(sigla)
    if not f.controllabile:
        raise ErroreApi(HTTPStatus.CONFLICT, f"{f.territorio}: {f.motivo}")
    if s is None:  # fonte spenta: si guarda la pagina senza scaricare
        s = FontePrezzario(ente_id=ente_id(), sigla=sigla, attiva=False, importa=True, da_controllare=False, errori=0)
        db().add(s)
    s.da_controllare = True
    await db().commit()
    return _out(f, s, (await _edizioni(sigla)).get(sigla, [])), HTTPStatus.ACCEPTED


async def _edizione(id_: str) -> EdizionePrezzario:
    e = await db().get(EdizionePrezzario, id_)
    if e is None or e.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Edizione non trovata")
    return e


@bp.post("/edizioni/<id_>/importa")
@richiede_voce(SCHEDA, "usa")
async def importa(id_: str):
    e = await _edizione(id_)
    if not e.file or e.stato not in (F.SCARICATA, F.DA_VEDERE, F.IGNORATA):
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa edizione non si può importare")
    e.stato = F.IN_CODA
    audit(db(), utente(), "prezzari_edizioni", e.id, "importa", {"fonte": e.sigla, "anno": e.anno})
    await db().commit()
    return _edizione_out(e), HTTPStatus.ACCEPTED


@bp.post("/edizioni/<id_>/ignora")
@richiede_voce(SCHEDA, "usa")
async def ignora(id_: str):
    e = await _edizione(id_)
    if e.stato == F.IMPORTATA:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'edizione è già fra i prezzari: si toglie da «Elenco»")
    e.stato = F.IGNORATA
    audit(db(), utente(), "prezzari_edizioni", e.id, "ignora", {"fonte": e.sigla, "anno": e.anno})
    await db().commit()
    return _edizione_out(e)


@bp.get("/edizioni/<id_>/file")
@richiede_voce(SCHEDA, "usa")
async def scarica(id_: str):
    """Il file ufficiale com'era; se sono più d'uno, in uno zip."""
    e = await _edizione(id_)
    if not e.file:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file di questa edizione si scarica dalla pagina ufficiale")
    try:
        file = [(f["nome"], await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f["percorso"])) for f in e.file]
    except archivio.FileNonInArchivio as err:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio") from err
    if len(file) == 1:
        return allegato(file[0][1], "application/octet-stream", re.sub(r"[^\w. ()-]+", "_", file[0][0], flags=re.ASCII))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, (nome, contenuto) in enumerate(file, 1):
            z.writestr(f"{n:02d}_{nome}", contenuto)
    return allegato(b.getvalue(), "application/zip", f"prezzario_{e.sigla}_{e.anno}.zip")
