"""Fabbisogno per l'adeguamento antincendio: somme degli interventi ancora da fare (23/12/2026).

[calcola] è pura e la usano sia GET /prevenzione-incendi/fabbisogno sia il documento di strategia; [leggi] prende i dati
dal database. Gli importi sono Decimal, le date `date`: la rotta li converte con [per_json].

- Si sommano gli interventi non completati, tranne quelli «Costo già in un'altra struttura».
- Ogni intervento va alla scadenza di legge del suo step; lo step vuoto vale «adeguamento completo» (step 4 per gli
  ospedali, anche con «Progetto ante 2015», step 3 per gli ambulatori). Se il percorso non ha quello step, va al successivo.
- Ospedali = tipologia «Oltre 25 posti letto»; Territorio = tutte le altre.
- Le stime comunicate si confrontano, solo per l'ultimo anno, con le somme della stessa tipologia e dello stesso step
  (senza step: tutti). Le somme di uno step non comprendono gli step precedenti.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.prevenzione_incendi import adeguamento_calcoli as AC
from common.prevenzione_incendi.strategia import OSPEDALE

OSPEDALI, TERRITORIO = "Ospedali", "Territorio"
COMPLETATO = "Completato"
SENZA_AMBITO = "Senza ambito"
ZERO = Decimal(0)
campo = AC.campo


def gruppo(struttura: Any) -> str:
    return OSPEDALI if campo(struttura, "tipologia") == OSPEDALE else TERRITORIO


def scadenza_intervento(struttura: Any, step: int | None, scadenze_legge: Iterable[Any]) -> dict[str, Any] | None:
    """La scadenza di legge (come in adeguamento_calcoli.scadenze_di) a cui serve l'intervento; None se non ne ha."""
    righe = sorted((s for s in AC.scadenze_di(struttura, scadenze_legge) if s["step"] != AC.STEP_ADEMPIMENTO),
                   key=lambda s: s["step"])  # fmt: skip
    if not righe:
        return None
    if step is None:
        return righe[-1]
    return next((s for s in righe if s["step"] >= step), righe[-1])


def _somme() -> dict[str, Any]:
    return {OSPEDALI.lower(): ZERO, TERRITORIO.lower(): ZERO, "totale": ZERO, "interventi": 0, "senza_importo": 0}


def _somma(v: dict[str, Any], g: str, importo: Decimal | None) -> None:
    v["interventi"] += 1
    if importo is None:
        v["senza_importo"] += 1
        return
    v[g.lower()] += importo
    v["totale"] += importo


def calcola(strutture: Iterable[Any], interventi: Iterable[Any], stime: Iterable[Any], scadenze_legge: Iterable[Any],
            ambiti: Mapping[int, Mapping[str, Any]] | None = None, oggi: date | None = None) -> dict[str, Any]:  # fmt: skip
    """[ambiti]: id della sede → {"numero", "nome"} del suo ambito. Le righe chiuse (valido_al) non contano."""
    oggi, ambiti, scadenze_legge = oggi or date.today(), ambiti or {}, list(scadenze_legge)
    per_id = {campo(s, "id"): s for s in strutture if campo(s, "valido_al") is None}
    totali = _somme()
    per_scadenza: dict[date | None, dict[str, Any]] = {}
    per_struttura: dict[int, dict[str, Any]] = {}
    per_ambito: dict[Any, dict[str, Any]] = {}
    senza_importo: list[dict[str, Any]] = []
    altrove: list[dict[str, Any]] = []
    voci: list[tuple[str, int | None, Decimal]] = []  # tipologia, step, importo: per il confronto con le stime

    for i in interventi:
        s = per_id.get(campo(i, "struttura_id"))
        if s is None or campo(i, "valido_al") is not None or campo(i, "stato") == COMPLETATO:
            continue
        importo = campo(i, "importo")
        importo = None if importo is None else Decimal(str(importo))
        breve = {"id": campo(i, "id"), "struttura_id": campo(s, "id"), "struttura": campo(s, "denominazione"),
                 "descrizione": campo(i, "descrizione"), "importo": importo}  # fmt: skip
        if campo(i, "compreso_altrove"):
            altrove.append(breve)
            continue
        if importo is None:
            senza_importo.append(breve)
        g, sc = gruppo(s), scadenza_intervento(s, campo(i, "step"), scadenze_legge)
        quando, step = (sc["scadenza"], sc["step"]) if sc else (None, None)
        if importo is not None:
            voci.append((g, step, importo))
        _somma(totali, g, importo)
        r = per_scadenza.setdefault(quando, {"scadenza": quando, "scaduta": quando is not None and quando < oggi, "step": set(), **_somme()})
        r["step"] |= {step} - {None}
        _somma(r, g, importo)
        r = per_struttura.setdefault(campo(s, "id"), {
            "struttura_id": campo(s, "id"), "struttura": campo(s, "denominazione"), "sede_id": campo(s, "sede_id"),
            "tipologia": campo(s, "tipologia"), "gruppo": g, "stato": campo(s, "stato"), "ordine": campo(s, "ordine"),
            "per_scadenza": {}, **_somme()})  # fmt: skip
        _somma(r, g, importo)
        r["per_scadenza"][quando] = r["per_scadenza"].get(quando, ZERO) + (importo or ZERO)
        a = ambiti.get(campo(s, "sede_id")) or {"numero": None, "nome": SENZA_AMBITO}
        _somma(per_ambito.setdefault(a["numero"], {"numero": a["numero"], "ambito": a["nome"], **_somme()}), g, importo)

    ultima = date.max
    for r in per_scadenza.values():
        r["step"] = sorted(r["step"])
    for r in per_struttura.values():
        r["per_scadenza"] = [{"scadenza": k, "importo": v} for k, v in
                             sorted(r["per_scadenza"].items(), key=lambda x: x[0] or ultima)]  # fmt: skip
    valide = [x for x in stime if campo(x, "valido_al") is None]
    return {
        "totali": totali,
        "per_scadenza": sorted(per_scadenza.values(), key=lambda r: r["scadenza"] or ultima),
        "per_struttura": sorted(per_struttura.values(), key=lambda r: (
            r["gruppo"] != OSPEDALI, r["ordine"] is None, r["ordine"] or 0, r["struttura"] or "")),
        "per_ambito": sorted(per_ambito.values(), key=lambda r: (r["numero"] is None, r["numero"] or 0)),
        "stime": _confronto(valide, voci),
        "senza_importo": senza_importo,
        "compresi_altrove": altrove,
    }  # fmt: skip


def _confronto(stime: list[Any], voci: list[tuple[str, int | None, Decimal]]) -> list[dict[str, Any]]:
    ultimo = max((campo(x, "anno") for x in stime), default=None)
    uscita = []
    for x in sorted(stime, key=lambda x: (-campo(x, "anno"), campo(x, "tipologia") or "", campo(x, "step") or 99, campo(x, "id") or 0)):
        importo = campo(x, "importo")
        importo = None if importo is None else Decimal(str(importo))
        attuale = campo(x, "anno") == ultimo
        calcolato = sum((v for g, step, v in voci if campo(x, "tipologia") in (None, g) and campo(x, "step") in (None, step)),
                        ZERO) if attuale else None  # fmt: skip
        uscita.append({
            "id": campo(x, "id"), "anno": campo(x, "anno"), "voce": campo(x, "voce"), "tipologia": campo(x, "tipologia"),
            "step": campo(x, "step"), "destinatario": campo(x, "destinatario"), "importo": importo, "attuale": attuale,
            "calcolato": calcolato,
            # quanto manca (−) o avanza (+) nelle schede rispetto alla cifra comunicata
            "differenza": calcolato - importo if calcolato is not None and importo is not None else None,
        })  # fmt: skip
    return uscita


async def ambiti_delle_sedi(sessione) -> dict[int, dict[str, Any]]:
    from sqlalchemy import select

    from common.dati_ente.modelli import Ambito, Sede

    righe = (await sessione.execute(select(Sede.id, Ambito.numero, Ambito.nome).join(Ambito, Ambito.id == Sede.ambito_id))).all()
    return {i: {"numero": n, "nome": nome} for i, n, nome in righe}


async def leggi(sessione, oggi: date | None = None) -> dict[str, Any]:
    """[calcola] sui dati del database (`db_dati()`)."""
    from sqlalchemy import select

    from common.patrimonio.in_costruzione import esclusioni
    from common.prevenzione_incendi import strategia as S

    es = await esclusioni(sessione)
    dati = [list((await sessione.scalars(select(m).where(m.valido_al.is_(None)).order_by(m.id))).all())
            for m in (S.Struttura, S.InterventoPI, S.Stima, S.ScadenzaLegge)]  # fmt: skip
    # senza le strutture delle sedi e dei padiglioni in costruzione (e quindi senza i loro interventi) e senza gli interventi dei
    # lotti di un padiglione in costruzione
    dati[0] = es.filtra(dati[0])
    if es.padiglioni:
        rimaste = {s.id for s in dati[0]}
        lotti = {i.id: i.padiglione_id for i in await sessione.scalars(select(S.Lotto).where(S.Lotto.valido_al.is_(None), S.Lotto.struttura_id.in_(rimaste)))}
        dati[1] = [i for i in dati[1] if es.tiene(None, lotti.get(i.lotto_id))]
    return calcola(*dati, await ambiti_delle_sedi(sessione), oggi) | {"in_costruzione": es.come_dict()}


def per_json(v: Any) -> Any:
    """Decimal → numero, date → testo ISO, anche dentro elenchi e dizionari."""
    if isinstance(v, dict):
        return {k: per_json(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [per_json(x) for x in v]
    if isinstance(v, Decimal):
        return float(v)
    return v.isoformat() if isinstance(v, date) else v
