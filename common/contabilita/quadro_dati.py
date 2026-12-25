"""Letture dal database per quadro economico, avanzamento e quadrature (common/contabilita/quadro.py), in blocco per molti
contratti: la vista d'insieme li confronta tutti."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contabilita import modelli as M
from common.contabilita import riepilogo as R
from common.contabilita.contratti_dati import blocchi, dati_contratti
from common.contabilita.fatture import certificati_di, impostazioni_ente
from common.contabilita.numeri import somma
from common.contabilita.quadro import LAVORI, Situazione, tipo_predefinito
from common.contratti.contabilita_odl import CAMPO_PAGAMENTO, CAMPO_PROGRESSIVO, valori_atto
from common.contratti.modelli import OrdineLavoro, PropostaContratto
from common.models import Bozza
from common.dati_ente import scrittura
from common.dati_ente.db import ha_colonna
from common.dati_ente.modelli import Contratto, Ruolo
from common.procedimento.economico import AGGIUNTE, senza_doppioni, voci_da_atti
from common.procedimento.modelli import ProcedimentoVoce

CAMPI_VOCE = ("codice", "sezione", "descrizione", "importo", "aliquota_iva", "contrattuale", "fonte", "ordine")
CAMPI_QUADRO = ("id", "contratto_id", "versione", "nome", "tipo", "fase", "data", "atto", "importo_atto", "vigente", "note", "creato_da", "updated_at", "oggetto", "cup")
_CAMPI_FATTURA = ("numero", "data", "segno", "tipo_documento", "stato", "da_confermare", "netto_a_pagare", "riepiloghi", "fornitore", "data_scadenza", "causale")


async def quadri_di(s: AsyncSession, ente_id: str, contratti: Iterable[int]) -> dict[int, list[dict[str, Any]]]:
    """{contratto: versioni con le voci}, dalla prima all'ultima."""
    out: dict[int, list[dict[str, Any]]] = {}
    per_id: dict[str, dict[str, Any]] = {}
    for b in blocchi(contratti):
        q = select(M.QuadroEconomico).where(M.QuadroEconomico.ente_id == ente_id, M.QuadroEconomico.contratto_id.in_(b), M.QuadroEconomico.eliminato_il.is_(None))
        for x in (await s.scalars(q.order_by(M.QuadroEconomico.contratto_id, M.QuadroEconomico.versione))).all():
            per_id[x.id] = {**{k: getattr(x, k) for k in CAMPI_QUADRO}, "voci": []}
            out.setdefault(x.contratto_id, []).append(per_id[x.id])
    for b in blocchi(per_id):
        for v in (await s.scalars(select(M.VoceQuadro).where(M.VoceQuadro.quadro_id.in_(b)).order_by(M.VoceQuadro.ordine))).all():
            per_id[v.quadro_id]["voci"].append({k: getattr(v, k) for k in CAMPI_VOCE})
    return out


async def quadri_liberi(s: AsyncSession, ente_id: str) -> list[dict[str, Any]]:
    """I quadri scritti prima dell'appalto, senza contratto, con le voci: dal più recente."""
    Q = M.QuadroEconomico
    righe = (await s.scalars(select(Q).where(Q.ente_id == ente_id, Q.contratto_id.is_(None), Q.eliminato_il.is_(None)).order_by(Q.updated_at.desc(), Q.id))).all()
    out = {x.id: {**{k: getattr(x, k) for k in CAMPI_QUADRO}, "voci": []} for x in righe}
    for b in blocchi(out):
        for v in (await s.scalars(select(M.VoceQuadro).where(M.VoceQuadro.quadro_id.in_(b)).order_by(M.VoceQuadro.ordine))).all():
            out[v.quadro_id]["voci"].append({k: getattr(v, k) for k in CAMPI_VOCE})
    return list(out.values())


async def situazioni(s: AsyncSession, sd: AsyncSession, ente_id: str, contratti: Mapping[int, dict[str, Any]]) -> dict[int, Situazione]:
    """{id: situazione} dei [contratti] (da contratti_dati.dati_contratti)."""
    tolleranza = (await impostazioni_ente(s, ente_id)).tolleranza
    out = {i: Situazione(contratto=c, tolleranza=tolleranza) for i, c in contratti.items()}
    for i, quadri in (await quadri_di(s, ente_id, out)).items():
        out[i].quadri = quadri
    for b in blocchi(out):
        for o in (await s.scalars(select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id, OrdineLavoro.contratto_id.in_(b)).order_by(OrdineLavoro.numero))).all():
            if o.stato != "annullato":
                out[o.contratto_id].ordini.append({"id": o.id, "numero": o.numero, "oggetto": o.oggetto, "importo": o.importo, "stato": o.stato})
        q = select(M.Sal).where(M.Sal.ente_id == ente_id, M.Sal.contratto_id.in_(b), M.Sal.eliminato_il.is_(None)).order_by(M.Sal.numero)
        for x in (await s.scalars(q)).all():
            out[x.contratto_id].sal.append({"id": x.id, "ordine_id": x.ordine_id, "numero": x.numero, "data": x.data, "totale": x.totale})
        for c in (await certificati_di(s, ente_id, b)).values():
            out[c["contratto_id"]].certificati.append(c)
        for i, quote in (await _quote(s, ente_id, b)).items():
            out[i].quote = quote
        await _atti(s, ente_id, b, out)
        await _a_mano(s, ente_id, b, out)
        await _revisioni(s, ente_id, b, out)
    await _accordi(sd, out)
    await _collegati(s, sd, ente_id, out)
    return out


async def situazione(s: AsyncSession, sd: AsyncSession, ente_id: str, contratto_id: int) -> Situazione | None:
    contratti = await dati_contratti(sd, [contratto_id])
    return (await situazioni(s, sd, ente_id, contratti)).get(contratto_id)


async def _quote(s: AsyncSession, ente_id: str, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {}
    F, Q = M.Fattura, M.QuotaFattura
    # la fattura intera, non solo le quote di questi contratti
    tutte = select(Q.fattura_id, func.sum(Q.imponibile).label("quote")).group_by(Q.fattura_id).subquery()
    pagati = select(M.PagamentoFattura.fattura_id, func.sum(M.PagamentoFattura.importo).label("pagato")).group_by(M.PagamentoFattura.fattura_id).subquery()
    q = (select(Q, F, tutte.c.quote, pagati.c.pagato).join(F, F.id == Q.fattura_id).join(tutte, tutte.c.fattura_id == F.id)
         .outerjoin(pagati, pagati.c.fattura_id == F.id).where(F.ente_id == ente_id, F.eliminato_il.is_(None), Q.contratto_id.in_(ids))
         .order_by(F.data, F.numero))  # fmt: skip
    for quota, f, totale, pagato in (await s.execute(q)).all():
        out.setdefault(quota.contratto_id, []).append({
            "id": quota.id, "fattura_id": f.id, "contratto_id": quota.contratto_id, "ordine_id": quota.ordine_id, "certificato_id": quota.certificato_id,
            "voce_quadro": quota.voce_quadro, "imponibile": quota.imponibile, "iva": quota.iva, "proposta": quota.proposta,
            **{k: getattr(f, k) for k in _CAMPI_FATTURA}, "fattura_imponibile": f.imponibile, "quote_fattura": Decimal(str(totale)).quantize(Decimal("0.01")),
            "pagato": Decimal(str(pagato)).quantize(Decimal("0.01")) if pagato is not None else Decimal(0)})  # fmt: skip
    return out


async def _a_mano(s: AsyncSession, ente_id: str, ids: list[int], out: dict[int, Situazione]) -> None:
    """Varianti, SAL e pagamenti scritti a mano nel Riepilogo. SAL e pagamenti valgono come gli atti contabili (solo dove mancano i
    documenti di AURA) e quelli già presenti come atto non si contano due volte."""
    V = ProcedimentoVoce
    per: dict[int, list[dict[str, Any]]] = {}
    for v in (await s.scalars(select(V).where(V.ente_id == ente_id, V.contratto_id.in_([str(i) for i in ids])))).all():
        per.setdefault(int(v.contratto_id), []).append({"tipo": v.tipo, "numero": v.numero, "data": v.data, "importo": v.importo})
    for i, voci in per.items():
        x = out[i]
        atti = voci_da_atti([{"id": None, "oggetto": None, "valori": a} for gruppo in x.atti.values() for a in gruppo])
        buone = [v for v in senza_doppioni(voci, atti) if not v["doppia"]]
        aggiunte = [v["importo"] for v in buone if v["tipo"] in AGGIUNTE and v["tipo"] != "revisione_prezzi"]
        x.varianti_a_mano = somma(aggiunte) if aggiunte else None
        for v in buone:
            campo = {"sal": CAMPO_PROGRESSIVO, "pagamento": CAMPO_PAGAMENTO, "anticipazione": CAMPO_PAGAMENTO}.get(v["tipo"])
            if campo:
                x.atti.setdefault(None, []).append({campo: f"{v['importo']:.2f}".replace(".", ",")})


async def _collegati(s: AsyncSession, sd: AsyncSession, ente_id: str, out: dict[int, Situazione]) -> None:
    """Applicativi di un accordo quadro e incarichi (dai ruoli o scelti dall'ufficio), con le loro fatture."""
    ruoli: dict[int, dict[int, list[Any]]] = {}
    serviti: dict[int, set[int]] = {}
    if await ha_colonna(sd, Ruolo, "contratto_servito_id"):
        base = await scrittura.seleziona(sd, Ruolo)
        for b in blocchi(out):
            for r in (await sd.scalars(base.where(Ruolo.contratto_servito_id.in_(b), Ruolo.contratto_id.is_not(None)).order_by(Ruolo.id))).all():
                if r.contratto_id != r.contratto_servito_id:
                    ruoli.setdefault(r.contratto_servito_id, {}).setdefault(r.contratto_id, []).append(r)
        for b in blocchi(c for x in ruoli.values() for c in x):
            for c, servito in (await sd.execute(select(Ruolo.contratto_id, Ruolo.contratto_servito_id).where(
                    Ruolo.contratto_id.in_(b), Ruolo.contratto_servito_id.is_not(None), Ruolo.valido_al.is_(None)))).all():  # fmt: skip
                serviti.setdefault(c, set()).add(servito)
    scelte: dict[int, dict[int, dict[str, Any]]] = {}
    C = M.ContrattoDelQuadro
    for b in blocchi(out):
        for r in (await s.scalars(select(C).where(C.ente_id == ente_id, C.contratto_id.in_(b)))).all():
            scelte.setdefault(r.contratto_id, {})[r.collegato_id] = {"voce": r.voce, "percentuale": r.percentuale, "escluso": r.escluso}
    figli = {i: [f["id"] for f in x.applicativi] for i, x in out.items()}
    tutti = {c for i in out for c in (*figli[i], *ruoli.get(i, {}), *scelte.get(i, {}))}
    if not tutti:
        return
    contratti = await dati_contratti(sd, tutti)
    quote: dict[int, list[dict[str, Any]]] = {}
    for b in blocchi(tutti):
        quote.update(await _quote(s, ente_id, b))
    for i, x in out.items():
        lavori = (x.vigente["tipo"] if x.vigente else tipo_predefinito(x.contratto.get("natura"))) == LAVORI
        for c in dict.fromkeys([*figli[i], *ruoli.get(i, {}), *scelte.get(i, {})]):
            if c not in contratti or c == i:
                continue
            propri = ruoli.get(i, {}).get(c, [])
            compensi = [r.compenso for r in propri if r.compenso is not None]
            voce = R.collegato(contratti[c], ruoli=[r.tipo_ruolo or r.titolo for r in propri], serviti=len(serviti.get(c, ())), scelta=scelte.get(i, {}).get(c),
                               compenso=somma(compensi) if compensi and len(serviti.get(c, ())) <= 1 else None, lavori=lavori, applicativo=c in figli[i])  # fmt: skip
            x.collegati.append({**voce, "quote": quote.get(c, [])})


async def _atti(s: AsyncSession, ente_id: str, ids: list[int], out: dict[int, Situazione]) -> None:
    """Gli atti contabili scritti in AURA, per i contratti senza SAL o fatture: solo quelli con uno dei due importi."""
    filtro = [cast(c, String).like(f"%{campo}%") for c in (Bozza.risposte_json, Bozza.valori_json) for campo in (CAMPO_PROGRESSIVO, CAMPO_PAGAMENTO)]
    q = select(Bozza.contratto_id, Bozza.ordine_id, Bozza.risposte_json, Bozza.valori_json).where(
        Bozza.ente_id == ente_id, Bozza.contratto_id.in_([str(i) for i in ids]), or_(*filtro))  # fmt: skip
    for contratto_id, ordine_id, risposte, valori in (await s.execute(q)).all():
        out[int(contratto_id)].atti.setdefault(ordine_id, []).append(valori_atto(risposte, valori))


async def _revisioni(s: AsyncSession, ente_id: str, ids: list[int], out: dict[int, Situazione]) -> None:
    R = getattr(M, "Revisione", None)
    if R is None:
        return
    q = select(R.contratto_id, R.ordine_id, R.importo).where(R.ente_id == ente_id, R.contratto_id.in_(ids), R.eliminato_il.is_(None), R.importo.is_not(None))
    for contratto_id, ordine_id, importo in (await s.execute(q)).all():
        out[contratto_id].revisioni.append({"ordine_id": ordine_id, "importo": importo})


async def _accordi(sd: AsyncSession, out: dict[int, Situazione]) -> None:
    """Contratti applicativi di ogni accordo quadro, anche se l'accordo o gli altri applicativi non sono fra quelli chiesti."""
    padri = {i for i, x in out.items() if x.contratto["accordo_quadro"]} | {p for x in out.values() if (p := x.contratto["padre_id"])}
    if not padri:
        return
    figli: dict[int, list[dict[str, Any]]] = {}
    for b in blocchi(padri):
        q = select(Contratto.id, Contratto.padre_id, Contratto.codice, Contratto.importo, Contratto.stato).where(
            Contratto.padre_id.in_(b), Contratto.valido_al.is_(None))  # fmt: skip
        for r in (await sd.execute(q.order_by(Contratto.codice))).all():
            if r.stato != "revoca":
                figli.setdefault(r.padre_id, []).append({"id": r.id, "codice": r.codice, "importo": r.importo})
    mancano = padri - set(out)
    accordi = {**{i: out[i].contratto for i in padri if i in out}, **(await dati_contratti(sd, mancano) if mancano else {})}
    for i, x in out.items():
        x.applicativi = figli.get(i, []) if x.contratto["accordo_quadro"] else []
        padre = accordi.get(x.contratto["padre_id"])
        if padre:
            x.accordo = {"id": padre["id"], "codice": padre["codice"], "importo": padre["importo"],
                         "applicativi": somma(f["importo"] for f in figli.get(padre["id"], []))}  # fmt: skip


async def proposta_di(s: AsyncSession, ente_id: str, contratto: Mapping[str, Any]) -> dict[str, Any] | None:
    """Gli importi del modulo del RUP da cui è nato il contratto."""
    P = PropostaContratto
    q = select(P).where(P.ente_id == ente_id, or_(P.contratto_id == contratto["id"], P.id == (contratto.get("proposta_id") or ""))).limit(1)
    p = (await s.scalars(q)).first()
    if p is None:
        return None
    return {k: getattr(p, k) for k in ("importo_base", "oneri_sicurezza", "importo_contrattuale", "importo_opzioni", "iva_percentuale", "natura")}
