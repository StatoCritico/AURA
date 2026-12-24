"""AURA – Contabilità → Revisione prezzi (23/12/2026): calcolo del SAL revisionale dagli indici scritti dall'utente,
salvataggio per contratto e prospetto. Regole in common/contabilita/revisione.py."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import func, select

from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, utente
from routers.contabilita_comune import contratto, intestazione, ordine, rispondi
from web import ErroreApi, nessun_contenuto
from common.contabilita import revisione as R
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.modelli import Revisione
from common.contabilita.numeri import testo

bp = Blueprint("contabilita_revisione", __name__, url_prefix="/api/v1/contabilita/revisioni")
SCHEDA = ("contabilita.revisione", "procedimento.revisione")  # la stessa scheda nelle due voci


def _calcola(dati: Any) -> dict[str, Any]:
    if not isinstance(dati, dict) or not isinstance(dati.get("indici"), list) or not all(isinstance(x, dict) for x in dati["indici"]):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Dati della revisione non validi")
    if len(dati["indici"]) > 40:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Al massimo 40 indici")
    try:
        return R.calcola(dati)
    except R.DatiNonValidi as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e


def _vista(r: Revisione) -> dict[str, Any]:
    return {"id": r.id, "titolo": r.titolo, "sal_numero": r.sal_numero, "ordine_id": r.ordine_id, "note": r.note,
            "data": r.data.isoformat() if r.data else None, "dati": r.dati, "calcolo": r.calcolo, "importo": testo(r.importo),
            "creato_da": r.creato_da}  # fmt: skip


async def _leggi(revisione_id: str) -> Revisione:
    r = await db().get(Revisione, revisione_id)
    if r is None or r.ente_id != ente_id() or r.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Revisione non trovata")
    return r


async def _applica(r: Revisione, corpo: Any) -> None:
    if not isinstance(corpo, dict):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Corpo JSON mancante o non valido")
    c = await contratto(r.contratto_id)
    o = await ordine(c, corpo.get("ordine_id"))
    titolo = str(corpo.get("titolo") or "").strip()[:150]
    if not titolo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scrivi un titolo")
    try:
        r.data = date.fromisoformat(corpo["data"]) if corpo.get("data") else None
        r.sal_numero = int(corpo["sal_numero"]) if corpo.get("sal_numero") not in (None, "") else None
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Data o numero del SAL non validi") from e
    r.calcolo = _calcola(corpo.get("dati"))
    r.dati, r.titolo, r.ordine_id = corpo["dati"], titolo, o.id if o else None
    r.note, r.importo = (str(corpo.get("note") or "").strip() or None), Decimal(r.calcolo["revisione"])


@bp.get("/regole")
@richiede_voce(SCHEDA, "mostra")
async def regole():
    return {"regole": [{"codice": k, "nome": n, "soglia": testo(s), "quota": testo(q), "solo_eccedenza": e}
                       for k, (n, s, q, e) in R.REGOLE.items()]}  # fmt: skip


@bp.post("/calcola")
@richiede_voce(SCHEDA, "mostra")
async def calcola():
    return _calcola(request.get_json(silent=True))


@bp.get("/contratto/<int:contratto_id>")
@richiede_voce(SCHEDA, "mostra")
async def elenco(contratto_id: int):
    c = await contratto(contratto_id)
    righe = (await db().scalars(select(Revisione).where(Revisione.ente_id == ente_id(), Revisione.contratto_id == c.id,
                                                        Revisione.eliminato_il.is_(None)).order_by(Revisione.data, Revisione.created_at))).all()  # fmt: skip
    return {"revisioni": [_vista(r) for r in righe], "totale": testo(sum((r.importo or 0 for r in righe), Decimal(0)))}


@bp.post("/contratto/<int:contratto_id>")
@richiede_voce(SCHEDA, "usa")
async def nuova(contratto_id: int):
    r = Revisione(ente_id=ente_id(), contratto_id=contratto_id, creato_da=utente().username)
    await _applica(r, request.get_json(silent=True))
    db().add(r)
    await db().flush()
    audit(db(), utente(), "contab_revisione", r.id, "CREATA", {"contratto_id": contratto_id, "importo": testo(r.importo)})
    await db().commit()
    return _vista(r), HTTPStatus.CREATED


@bp.put("/<revisione_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica(revisione_id: str):
    r = await _leggi(revisione_id)
    await _applica(r, request.get_json(silent=True))
    audit(db(), utente(), "contab_revisione", r.id, "MODIFICATA", {"importo": testo(r.importo)})
    await db().commit()
    return _vista(r)


@bp.delete("/<revisione_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(revisione_id: str):
    r = await _leggi(revisione_id)
    r.eliminato_il = func.now()
    audit(db(), utente(), "contab_revisione", r.id, "ELIMINATA")
    await db().commit()
    return nessun_contenuto()


@bp.get("/<revisione_id>/documento")
@richiede_voce(SCHEDA, "usa")
async def documento(revisione_id: str):
    r = await _leggi(revisione_id)
    c = await contratto(r.contratto_id)
    k = r.calcolo
    n = lambda campo: Decimal(k[campo])  # noqa: E731
    c_ = k.get("metodo") == "C"  # con la tabella C anche i pesi e la variazione del SAL
    base = "eccedenza oltre la soglia" if k["solo_eccedenza"] else "intera variazione"
    doc = Documento(
        titolo="Prospetto di revisione dei prezzi (SAL revisionale)", intestazione=intestazione(), bozza=True, foglio="Revisione prezzi",
        dati=[("Contratto", " – ".join(x for x in (c.codice, c.titolo) if x)), ("CIG", c.cig or "–"), ("CUP", c.cup or "–"), ("Oggetto", r.titolo),
              ("SAL n.", r.sal_numero if r.sal_numero is not None else "–"), ("Data", r.data or "–")],
        tabelle=[Tabella([("Indice", "testo"), ("Peso %", "importo"), *([("Peso nel SAL %", "importo")] if c_ else []), ("Indice di base", "quantita"), ("Indice del periodo", "quantita"),
                          ("Variazione %", "importo")],
                         [[x["nome"], Decimal(x["peso"]), *([Decimal(x["peso_sal"])] if c_ else []), Decimal(x["base"]), Decimal(x["periodo"]), Decimal(x["variazione"]) * 100] for x in k["righe"]],
                         "Indici", [["Indice sintetico", Decimal(100), *([Decimal(100)] if c_ else []), n("indice_base"), n("indice_periodo"), n("variazione") * 100]],
                         [44, 14, *([14] if c_ else []), 16, 18, 16]),
                 Tabella([("Passaggio", "testo"), ("Valore", "importo")],
                         [["Importo del periodo, a prezzi contrattuali (€)", n("importo_periodo")], ["Variazione (%)", n("variazione") * 100],
                          *([["Variazione del SAL (%)", n("variazione_sal") * 100]] if c_ else []),
                          ["Soglia (%)", n("soglia")], [f"Variazione riconosciuta: {base} (%)", n("variazione_applicata") * 100],
                          ["Quota riconosciuta (%)", n("quota")]], "Calcolo", [["Revisione (€)", n("revisione")]])],
        note=[k["messaggio"] + ".", f"Calcolo secondo la tabella {k.get('metodo', 'B')} dell'allegato II.2-bis del D.Lgs. 36/2023; soglia, quota e base sono quelle indicate "
              "dall'ufficio per questo contratto. Indici scritti dall'ufficio: controllarli sulla fonte ISTAT.", *([r.note] if r.note else [])],
        firme=["Il direttore dei lavori o dell'esecuzione", "Il RUP"])  # fmt: skip
    return await rispondi(doc, f"revisione_prezzi_{c.codice or c.id}_{r.sal_numero or r.id[:8]}")
