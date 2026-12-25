"""AURA – Contabilità, parti comuni (23/12/2026, progettazione/aura_contabilita.md): scelta del contratto e aiuti per i
router contabilita_*. Chi vede la voce Contabilità vede tutti i contratti dell'ente, come nella scheda Contratti."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import and_, func, or_, select

from auth.gruppi import richiede_voce
from deps import db, db_dati, ente, ente_id, richiede_ente_dati, risorse
from web import ErroreApi, allegato
from common.contabilita import documenti as D
from common.contabilita import prezzari as P
from common.contabilita.numeri import testo
from common.contratti.modelli import OrdineLavoro
from common.documenti import DocumentiError
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Cig, Contratto, ContrattoCup, Cup, Operatore

bp = Blueprint("contabilita_comune", __name__, url_prefix="/api/v1/contabilita")


async def contratto(contratto_id: int | None) -> Contratto:
    """Contratto valido, altrimenti 404."""
    richiede_ente_dati()
    s = db_dati()
    c = (await s.scalars((await scrittura.seleziona(s, Contratto)).where(Contratto.id == contratto_id))).first() if contratto_id else None
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    return c


async def ordine(c: Contratto, ordine_id: str | None) -> OrdineLavoro | None:
    """OdL del contratto; None se non indicato, 404 se è di un altro contratto o ente."""
    if not ordine_id:
        return None
    o = await db().get(OrdineLavoro, ordine_id)
    if o is None or o.ente_id != ente_id() or o.contratto_id != c.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Ordine di lavoro non trovato in questo contratto")
    return o


async def codici_contratto(c: Contratto) -> tuple[list[str], list[str]]:
    """(CIG, CUP) del contratto, il principale per primo."""
    s = db_dati()
    cig = [c.cig] if c.cig else []
    cup = [c.cup] if c.cup else []
    cig += [x for x in (await s.scalars(select(Cig.cig).where(Cig.contratto_id == c.id, Cig.valido_al.is_(None)))).all() if x not in cig]
    cup += [x for x in (await s.scalars(select(Cup.codice).join(ContrattoCup, ContrattoCup.cup_id == Cup.id).where(
        ContrattoCup.contratto_id == c.id, ContrattoCup.valido_al.is_(None)))).all() if x not in cup]  # fmt: skip
    return cig, cup


def solo_lavori(colonne) -> Any:
    """Condizione: contratti di lavori, per la natura o, dove non è scritta, per la categoria del codice (come
    common/procedimento/regole.py, natura_da)."""
    if "natura" not in colonne:
        return Contratto.categoria == "L"
    return or_(Contratto.natura == "lavori", and_(func.coalesce(Contratto.natura, "") == "", Contratto.categoria == "L"))


def _breve(c: Contratto, operatore: str | None) -> dict[str, Any]:
    return {"id": c.id, "codice": c.codice, "titolo": c.titolo, "categoria": c.categoria, "operatore": operatore, "cig": c.cig,
            "importo": testo(c.importo)}  # fmt: skip


@bp.get("/contratti")
@richiede_voce(("contabilita", "procedimento"), "mostra")
async def cerca_contratti():
    """Contratti per la casella di scelta: `q` = parole cercate in codice, titolo, CIG e operatore; massimo 30. `lavori=1`: solo quelli di
    lavori (Procedimento)."""
    richiede_ente_dati()
    s = db_dati()
    q = (await scrittura.seleziona(s, Contratto)).outerjoin(Operatore, Operatore.id == Contratto.operatore_id)
    if request.args.get("lavori") == "1":
        q = q.where(solo_lavori(await colonne_presenti(s, Contratto)))
    for parola in (request.args.get("q") or "").split()[:6]:
        p = f"%{parola}%"
        q = q.where(or_(Contratto.codice.like(p), Contratto.titolo.like(p), Contratto.cig.like(p), Operatore.denominazione.like(p)))
    righe = (await s.scalars(q.order_by(Contratto.anno.desc(), Contratto.codice).limit(30))).all()
    nomi = {o.id: o.denominazione for o in (await s.scalars(select(Operatore).where(
        Operatore.id.in_([c.operatore_id for c in righe if c.operatore_id])))).all()}  # fmt: skip
    return {"contratti": [_breve(c, nomi.get(c.operatore_id)) for c in righe]}


@bp.get("/contratti/<int:contratto_id>")
@richiede_voce(("contabilita", "procedimento"), "mostra")
async def leggi_contratto(contratto_id: int):
    """Dati del contratto che servono alle schede: importi, CIG, CUP, operatore, ordini di lavoro."""
    c = await contratto(contratto_id)
    op = await db_dati().get(Operatore, c.operatore_id) if c.operatore_id else None
    cig, cup = await codici_contratto(c)
    odl = (await db().scalars(select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == c.id)
                              .order_by(OrdineLavoro.numero))).all()  # fmt: skip
    presenti = c.__dict__  # le colonne facoltative non lette non si caricano
    return {**_breve(c, op.denominazione if op else None), "cig_tutti": cig, "cup_tutti": cup, "rup_email": c.rup_email,
            "operatore_piva": op.partita_iva if op else None,
            "prezzario": (await P.applicabili(db(), db_dati(), [c], await colonne_presenti(db_dati(), Contratto))).get(c.id),
            **{k: testo(presenti.get(k)) for k in ("importo_base", "importo_sicurezza", "importo_opzioni", "importo_incentivi",
                                                   "importo_manodopera", "iva_percentuale")},
            "ordini": [{"id": o.id, "numero": o.numero, "oggetto": o.oggetto, "importo": testo(o.importo)} for o in odl]}  # fmt: skip


def intestazione() -> str:
    return ente().nome


async def rispondi(documenti: D.Documento | list[D.Documento], nome: str):
    """File nel formato chiesto (`formato` = xlsx, ods, pdf; predefinito pdf)."""
    formato = (request.args.get("formato") or "pdf").lower()
    if formato not in D.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non previsto: xlsx, ods o pdf")
    elenco = documenti if isinstance(documenti, list) else [documenti]
    contenuto = D.xlsx(*elenco)
    if formato != "xlsx":
        try:
            contenuto = await risorse().documenti.converti(contenuto, f"{nome}.xlsx", formato)
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione in {formato} non riuscita: {e}. Prova con xlsx") from e
    return allegato(contenuto, D.FORMATI[formato], f"{nome}.{formato}", in_linea=request.args.get("anteprima") == "1")
