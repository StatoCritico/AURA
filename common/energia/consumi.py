"""Energia – consumi dei contatori: importazione in blocco (migliaia di righe) e scelta dei volumi per i moduli di
adesione alle convenzioni."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import bindparam, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common.energia import fonti as FO
from common.energia.forniture import Consumo, Contatore, unita
from common.energia.importa_forniture import ConsumiLetti

FONTE_FOGLIO = "foglio"
_CAMPI = ("consumo", "f1", "f2", "f3", "reattiva", "potenza_max", "costo")
_BLOCCO = 1000


async def importa(s: AsyncSession, letti: ConsumiLetti, username: str, conferma: bool, fonte: str = FONTE_FOGLIO) -> dict[str, Any]:
    """Confronta i consumi letti con quelli già presenti della stessa fonte e, alla conferma, li salva. Un punto che non
    è fra i contatori si elenca (prima si importano i contatori); un valore vuoto non cancella quello presente."""
    contatori = {(v, c): i for i, v, c in await s.execute(
        select(Contatore.id, Contatore.vettore, Contatore.codice).where(Contatore.valido_al.is_(None)))}  # fmt: skip
    presenti = {(r.contatore_id, r.anno, r.mese): r for r in await s.execute(
        select(Consumo.id, Consumo.contatore_id, Consumo.anno, Consumo.mese, Consumo.valido_al, *(getattr(Consumo, c) for c in _CAMPI))
        .where(Consumo.fonte == fonte))}  # fmt: skip
    conteggi = {"nuove": 0, "aggiornate": 0, "invariate": 0, "senza_contatore": 0}
    per_anno: dict[tuple[str, int], int] = defaultdict(int)
    mancanti: dict[tuple[str, str], int] = defaultdict(int)
    nuovi: list[dict[str, Any]] = []
    diversi: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for r in letti.righe:
        contatore = contatori.get((r.vettore, r.codice))
        if contatore is None:
            mancanti[(r.vettore, r.codice)] += 1
            conteggi["senza_contatore"] += 1
            continue
        per_anno[(r.vettore, r.anno)] += 1
        valori = {k: v for k, v in r.valori.items() if v is not None}
        p = presenti.get((contatore, r.anno, r.mese))
        if p is None:
            conteggi["nuove"] += 1
            nuovi.append({"contatore_id": contatore, "anno": r.anno, "mese": r.mese, "unita": unita(r.vettore), "fonte": fonte,
                          "origine": "import", "creato_da": username[:60], **{c: _dec(c, valori.get(c)) for c in _CAMPI}})  # fmt: skip
            continue
        cambi = {k: _dec(k, v) for k, v in valori.items() if getattr(p, k) is None or _dec(k, getattr(p, k)) != _dec(k, v)}
        if cambi or p.valido_al is not None:
            conteggi["aggiornate"] += 1
            diversi[tuple(sorted(cambi))].append({"b_id": p.id, **{f"b_{k}": v for k, v in cambi.items()}})
        else:
            conteggi["invariate"] += 1
    if conferma:
        for i in range(0, len(nuovi), _BLOCCO):
            await s.execute(insert(Consumo.__table__), nuovi[i:i + _BLOCCO])
        t = Consumo.__table__
        for campi, righe in diversi.items():
            q = update(t).where(t.c.id == bindparam("b_id")).values(
                valido_al=None, modificato_da=username[:60], **{c: bindparam(f"b_{c}") for c in campi})  # fmt: skip
            await (await s.connection()).execute(q, righe)
        await s.commit()
    return {
        "conteggi": conteggi, "applicata": conferma, "avvisi": letti.avvisi,
        "anni": [{"vettore": v, "anno": a, "righe": n} for (v, a), n in sorted(per_anno.items())],
        "contatori_mancanti": [{"vettore": v, "codice": c, "righe": n} for (v, c), n in sorted(mancanti.items())],
    }  # fmt: skip


def _dec(campo: str, v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(round(float(v), 2 if campo == "costo" else 3)))


@dataclass
class Volumi:
    """Consumi noti di un contatore per i moduli: dodici mesi dell'ultimo anno completo e ultimo totale annuo."""

    anno_mensili: int | None = None
    mensili: list[float] = field(default_factory=list)
    anno_totale: int | None = None
    totale: float | None = None


async def volumi(s: AsyncSession, contatori: list[int]) -> dict[int, Volumi]:
    """Volumi noti; a parità di anno prevale la fonte scelta dall'amministratore (common/energia/fonti.py)."""
    per: dict[tuple[int, int, str], dict[int, float]] = defaultdict(dict)
    for i in range(0, len(contatori), _BLOCCO):
        q = select(Consumo.contatore_id, Consumo.anno, Consumo.mese, Consumo.fonte, Consumo.consumo).where(
            Consumo.valido_al.is_(None), Consumo.consumo.is_not(None), Consumo.contatore_id.in_(contatori[i:i + _BLOCCO]))  # fmt: skip
        for c, anno, mese, fonte, v in await s.execute(q):
            per[(c, anno, fonte)][mese] = float(v)
    uscita = {c: Volumi() for c in contatori}
    fonti = await FO.ordine(s, FO.CONSUMI)

    def ordine(k: tuple[int, int, str]) -> tuple[int, int]:
        return -k[1], FO.posto(fonti, k[2])

    for k in sorted(per, key=ordine):
        v, mesi = uscita[k[0]], per[k]
        dodici = [mesi.get(m) for m in range(1, 13)]
        if None not in dodici and sum(dodici) > 0 and v.anno_mensili is None:
            v.anno_mensili, v.mensili = k[1], dodici
        annuo = mesi.get(0) if k[1] < date.today().year else None  # il totale dell'anno in corso è ancora parziale
        totale = annuo if annuo is not None else sum(dodici) if None not in dodici else None
        if totale and v.anno_totale is None:
            v.anno_totale, v.totale = k[1], round(totale, 3)
    return uscita
