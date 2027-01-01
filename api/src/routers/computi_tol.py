"""AURA – Contabilità, TOL delle voci di un computo (31/12/2026, progettazione/aura_computi_controlli.md): proposta, conferma, importo e peso
di ogni tipologia, pesi di un SAL e indici pronti per la revisione dei prezzi. Tutto sotto /api/v1/contabilita/computi-tol."""

from __future__ import annotations

import asyncio
import re
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import computi_comune as CC
import contabilita_lavori as L
from auth.gruppi import richiede_voce
from computi_comune import SCHEDA
from deps import db, ente_id
from flask import Blueprint, request
from routers.contabilita_computi import elenco
from sqlalchemy import select
from web import ErroreApi, allegato, corpo

from common.contabilita import classificazione as C
from common.contabilita import documenti as D
from common.contabilita import indici_tol as I
from common.contabilita import sal as S
from common.contabilita import tol_computo as T
from common.contabilita.certificati import per_json
from common.contabilita.modelli import FileXpwe, IndiceTol, Sal

bp = Blueprint("computi_tol", __name__, url_prefix="/api/v1/contabilita/computi-tol")
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


def _progetto(x: CC.Classificato) -> T.Scomposizione:
    return T.scomponi(((x.computo.doc, v, 1) for v in x.computo.doc.voci), x.assegnate, semplifica=CC.vero("semplifica"))


def _out(r: T.Scomposizione) -> dict[str, Any]:
    return {"righe": [{"tol": k, "nome": T.VALORI[str(k)], "importo": v, "peso": r.pesi.get(k) if k not in r.tolte else None, "minore": v * 100 < T.SOGLIA_MINORI * r.lavori, "esclusa": k in r.tolte}
                      for k, v in r.importi.items()],
            "totale": r.lavori, "somma_pesi": r.somma_pesi, "completa": r.completa, "senza_tol": r.senza, "voci_senza": r.voci_senza, "sicurezza": r.sicurezza, "avvisi": r.avvisi}  # fmt: skip


async def _vista(x: CC.Classificato) -> dict[str, Any]:
    r = await asyncio.to_thread(_progetto, x)
    sal = [{"id": s.id, "numero": s.numero, "data": s.data} for s in await _sal_con_file(x.computo)]
    return per_json({**await CC.risposta(x, C.TOL, T.REGOLE, T.VALORI), "scomposizione": _out(r), "sal": sal, "mesi": sorted({m for _, m in await _indici()}), "fonte": T.FONTE})


async def _sal_con_file(c: CC.Computo) -> list[Sal]:
    return [s for s in await elenco(Sal, c.ambito, Sal.numero) if s.file_id] if c.ambito else []


async def _indici() -> dict[tuple[int, str], Decimal]:
    """Quelli dell'ente prevalgono su quelli di AURA, come in Indici TOL."""
    return {**I.NOTI, **{(i.tol, i.mese): i.valore for i in (await db().scalars(select(IndiceTol).where(IndiceTol.ente_id == ente_id()))).all()}}


@bp.get("/<oggetto>/<id_>")
@richiede_voce(SCHEDA, "mostra")
async def tol_del_computo(oggetto: str, id_: str):
    """TOL di ogni voce, confermata o proposta, e scomposizione. `semplifica=1`: senza le TOL sotto il 4% (tabella B)."""
    return await _vista(await CC.classificato(C.TOL, oggetto, id_))


@bp.put("/<oggetto>/<id_>")
@richiede_voce(SCHEDA, "usa")
async def conferma_tol(oggetto: str, id_: str):
    m = corpo(CC.Scelte)
    x = await CC.classificato(C.TOL, oggetto, id_, scrivi=True)
    await CC.salva(x, C.TOL, m, T.VALORI)
    return await _vista(await CC.classificato(C.TOL, oggetto, id_))


@bp.post("/<oggetto>/<id_>/modello")
@richiede_voce(SCHEDA, "usa")
async def tol_dal_modello(oggetto: str, id_: str):
    """Proposte del modello interno per le voci rimaste senza TOL. Non salva nulla."""
    m = corpo(CC.ChiediModello)
    return await CC.chiedi_modello(await CC.classificato(C.TOL, oggetto, id_), m, T.REGOLE, C.TOL, T.VALORI, "tipologia omogenea di lavorazioni (TOL)")


@bp.get("/<oggetto>/<id_>/documento")
@richiede_voce(SCHEDA, "usa")
async def documento_tol(oggetto: str, id_: str):
    """La scomposizione da allegare al progetto: `formato` pdf, xlsx, ods."""
    formato = L.formato_chiesto()
    x = await CC.classificato(C.TOL, oggetto, id_)
    r = await asyncio.to_thread(_progetto, x)
    # con una voce in categorie diverse la TOL può non essere una sola: per articolo si scrive la prima
    valori = {k: v.split(", ")[0] if v else None for k, v in x.valori().items()}
    doc = T.documento(r, x.articoli, valori, await x.computo.dati(), L.intestazione())
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro('Scomposizione per TOL', x.computo.titolo)}.{formato}")


# --------------------------------------------------------------------------- verso la revisione dei prezzi


async def _parti(s: Sal, segno: int = 1) -> list[T.Parte]:
    """Le voci del SAL senza quelle che il suo criterio conta come sicurezza (quelle segnate nel file le toglie `scomponi`)."""
    f = await L.riga(FileXpwe, s.file_id, f"File del SAL n. {s.numero}")
    doc = await L.documento(f)
    out: list[T.Parte] = [(doc, v, segno) for v in S.voci(doc, s.criterio)]
    if (s.criterio or {}).get("modo") == S.DIFFERENZA:
        altro = await L.documento(await L.riga(FileXpwe, s.criterio.get("altro_file_id"), "File da togliere"))
        out += [(altro, v, -segno) for v in altro.voci]
    regole: dict[int, Any] = {}
    for x, *_ in out:
        if id(x) not in regole:
            regole[id(x)] = S.scelta(x, (s.criterio or {}).get("sicurezza"))
    return [(x, v, n) for x, v, n in out if not regole[id(x)](v)]


def _senza_comuni(parti: list[T.Parte]) -> list[T.Parte]:
    """Una voce dello stesso file che sta nei due SAL si annulla: resta solo il lavoro del periodo."""
    saldo: dict[tuple[int, int], int] = {}
    for doc, v, segno in parti:
        saldo[id(doc), id(v)] = saldo.get((id(doc), id(v)), 0) + segno
    unici = {(id(doc), id(v)): (doc, v) for doc, v, _ in parti}
    return [(*unici[k], n) for k, n in saldo.items() if n]


async def _sal(c: CC.Computo, sal_id: str, confermate: C.Assegnate) -> tuple[Sal, T.Scomposizione, dict[str, Any]]:
    """Le lavorazioni del solo periodo: il SAL scelto meno quello prima, con le TOL confermate nel computo."""
    s = await L.riga(Sal, sal_id, "SAL")
    if c.ambito is None or s.contratto_id != c.riga.contratto_id or s.ordine_id != c.riga.ordine_id:
        raise ErroreApi(NON_VALIDO, "Il SAL è di un altro contratto")
    if not s.file_id:
        raise ErroreApi(NON_VALIDO, f"Il SAL n. {s.numero} è scritto a mano: senza le sue voci i pesi non si calcolano")
    precedenti = [x for x in await elenco(Sal, c.ambito, Sal.numero) if x.numero < s.numero]
    prima = precedenti[-1] if precedenti else None
    if prima is not None and not prima.file_id:
        raise ErroreApi(NON_VALIDO, f"Il SAL n. {prima.numero} è scritto a mano: non so quali lavorazioni togliere per avere quelle del solo SAL n. {s.numero}")
    try:
        parti = _senza_comuni(await _parti(s) + (await _parti(prima, -1) if prima else []))
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    r = await asyncio.to_thread(lambda: T.scomponi(parti, confermate, sicurezza=False))
    importo = None if s.totale is None or (prima is not None and prima.totale is None) else s.totale - (prima.totale if prima else 0)
    return s, r, {"id": s.id, "numero": s.numero, "precedente": prima.numero if prima else None, "importo_periodo": importo}


def _mese(nome: str) -> str | None:
    v = request.args.get(nome)
    if v and not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", v):
        raise ErroreApi(NON_VALIDO, "Mese non valido: aaaa-mm")
    return v or None


@bp.get("/<oggetto>/<id_>/pesi")
@richiede_voce(SCHEDA, "mostra")
async def pesi_revisione(oggetto: str, id_: str):
    """Pesi per la Revisione prezzi. `sal_id`: anche quelli del singolo SAL (tabella C). `base`, `dal`, `al` (aaaa-mm): gli indici, pronti
    per la revisione, e l'indice sintetico mese per mese."""
    x = await CC.classificato(C.TOL, oggetto, id_)
    progetto = await asyncio.to_thread(_progetto, x)
    problemi = [] if progetto.completa else ["La scomposizione del progetto non è completa: i pesi non sommano 100%"]
    sal, dati_sal = None, None
    if request.args.get("sal_id"):
        if progetto.tolte:
            raise ErroreApi(NON_VALIDO, "Con i pesi del SAL (tabella C) contano tutte le TOL: togli l'esclusione di quelle sotto il 4%")
        _, sal, dati_sal = await _sal(x.computo, request.args["sal_id"], x.assegnate)
        if not sal.completa:
            problemi.append(f"I pesi del SAL n. {dati_sal['numero']} non sono completi: {'; '.join(sal.avvisi) or 'nessuna lavorazione nel periodo'}")
        if fuori := [f"TOL.{k}" for k, v in sal.pesi.items() if v and not progetto.pesi.get(k)]:
            problemi.append(f"Nel SAL ci sono TOL che il computo non ha ({', '.join(fuori)}): prendi i pesi dal computo che le comprende")
    base, dal, al = _mese("base"), _mese("dal"), _mese("al")
    indici, mancano, sintetico = [], [], {}
    noti = await _indici()
    mesi = sorted({m for _, m in noti})
    if base:
        sintetico = T.sintetico(progetto.pesi, noti, base, mesi)
        if dal and al:
            if dal > al or dal < base:
                raise ErroreApi(NON_VALIDO, "Il periodo va dal mese di aggiudicazione in poi, con l'inizio prima della fine")
            indici, mancano = T.indici_revisione(progetto, noti, base, _mesi(dal, al), sal)
            if mancano:
                problemi.append(f"Indici mancanti: {', '.join(mancano[:6])}{'…' if len(mancano) > 6 else ''}. Aggiungili in Revisione prezzi → Indici TOL")
    return per_json({"progetto": _out(progetto), "sal": {**dati_sal, **_out(sal)} if sal else None, "metodo": "C" if sal else "B", "mesi": mesi, "indici": indici, "problemi": problemi,
                     "pronti": bool(indici) and not problemi, "sintetico": [{"mese": m, "indice": v} for m, v in sintetico.items()], "fonte": T.FONTE})  # fmt: skip


def _mesi(dal: str, al: str) -> list[str]:
    a, m = int(dal[:4]), int(dal[5:])
    out = []
    while (t := f"{a}-{m:02d}") <= al and len(out) < 120:
        out.append(t)
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out
