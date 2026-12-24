"""Avanzamento di un contratto dai SAL e dai certificati registrati in AURA: lo usano le schede dei certificati e il quadro
economico. Gli importi sono Decimal, IVA esclusa salvo `iva` e `totale`."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select

from common.contabilita.modelli import EMESSO, Certificato, Sal
from common.contabilita.numeri import d, somma


def _sal(s: Sal) -> dict[str, Any]:
    return {"id": s.id, "numero": s.numero, "data": s.data, "ordine_id": s.ordine_id, "totale": s.totale, "lavori_netto": s.lavori_netto,
            "sicurezza": s.sicurezza, "altri_non_ribassabili": s.altri_non_ribassabili, "ripartizione": s.ripartizione}  # fmt: skip


def _certificato(c: Certificato) -> dict[str, Any]:
    return {"id": c.id, "numero": c.numero, "data": c.data, "ordine_id": c.ordine_id, "sal_id": c.sal_id, "importo": c.importo, "iva": c.iva,
            "totale": c.totale, "ritenuta": c.ritenuta, "recupero_anticipazione": c.recupero_anticipazione,
            "imponibili": (c.calcolo or {}).get("imponibili") or {}, "detrazioni": d((c.calcolo or {}).get("detrazioni"))}  # fmt: skip


async def avanzamento(sessione, ente_id: str, contratto_id: int, ordine_id: str | None = None) -> dict[str, Any]:
    """Con `ordine_id` solo quell'ordine di lavoro; senza, tutto il contratto: gli OdL con contabilità propria si sommano.

    `sal`: l'ultimo SAL (con più OdL quello con la data più recente); `progressivo`: importo progressivo maturato, None se
    non c'è nessun SAL; `certificato`, `iva`, `totale`: somme dei certificati EMESSI; `certificati`: il loro elenco;
    `per_ordine`: {ordine_id o None: {"sal", "progressivo", "certificato"}}."""
    def filtro(m):
        q = select(m).where(m.ente_id == ente_id, m.contratto_id == contratto_id, m.eliminato_il.is_(None))
        return q.where(m.ordine_id == ordine_id) if ordine_id else q

    ultimi: dict[str | None, Sal] = {}
    for s in (await sessione.scalars(filtro(Sal).order_by(Sal.numero))).all():
        ultimi[s.ordine_id] = s
    emessi = list((await sessione.scalars(filtro(Certificato).where(Certificato.stato == EMESSO).order_by(Certificato.data, Certificato.numero))).all())
    totali = [s.totale for s in ultimi.values() if s.totale is not None]
    per_ordine: dict[str | None, dict[str, Any]] = {}
    for k in [*ultimi, *(c.ordine_id for c in emessi if c.ordine_id not in ultimi)]:
        s = ultimi.get(k)
        per_ordine[k] = {"sal": _sal(s) if s else None, "progressivo": s.totale if s else None,
                         "certificato": somma(c.importo for c in emessi if c.ordine_id == k)}  # fmt: skip
    ultimo = max(ultimi.values(), key=lambda s: (s.data.toordinal() if s.data else 0, s.numero), default=None)
    progressivo: Decimal | None = somma(totali) if totali else None
    return {"sal": _sal(ultimo) if ultimo else None, "progressivo": progressivo, "certificato": somma(c.importo for c in emessi),
            "iva": somma(c.iva for c in emessi), "totale": somma(c.totale for c in emessi), "certificati": [_certificato(c) for c in emessi],
            "per_ordine": per_ordine}  # fmt: skip
