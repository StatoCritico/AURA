"""I dati dei contratti che servono a fatture e quadro economico, letti in blocco dalle tabelle dell'archivio."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contratti import MACRO_ACCORDO_QUADRO, famiglia
from common.contratti.proposte import natura_predefinita
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import (
    Cig,
    Contratto,
    ContrattoCup,
    Cup,
    Operatore,
    TipoContratto,
)

COLONNE = ("id", "codice", "titolo", "anno", "categoria", "stato", "importo", "importo_base", "importo_sicurezza", "importo_opzioni",
           "importo_incentivi", "importo_manodopera", "iva_percentuale", "rup_email", "padre_id", "operatore_id", "esecutrice_id",
           "proposta_id", "data_inizio", "data_fine")  # fmt: skip
A_BLOCCHI = 500  # identificativi per query


def blocchi(ids: Iterable[Any]) -> Iterable[list[Any]]:
    elenco = list(dict.fromkeys(ids))
    return (elenco[i : i + A_BLOCCHI] for i in range(0, len(elenco), A_BLOCCHI))


async def dati_contratti(sd: AsyncSession, ids: Iterable[int] | None = None, *, filtro: Iterable[Any] = ()) -> dict[int, dict[str, Any]]:
    """{id: dati} dei contratti validi; [ids] None = tutti quelli del [filtro] (condizioni su Contratto). Le colonne facoltative
    che il database non ha valgono None."""
    base = (await scrittura.seleziona(sd, Contratto)).where(*filtro)
    righe = []
    for blocco in [None] if ids is None else blocchi(ids):
        righe += (await sd.scalars(base if blocco is None else base.where(Contratto.id.in_(blocco)))).all()
    tipi = {t.id: t.sigla for t in (await sd.execute(select(TipoContratto.id, TipoContratto.sigla))).all()}
    out = {}
    for c in righe:
        presenti = c.__dict__
        x = {k: presenti.get(k) for k in COLONNE}
        x["famiglia"] = famiglia(c.categoria, tipi.get(presenti.get("tipo_contratto_id")), x["padre_id"], c.codice)
        x["accordo_quadro"] = x["famiglia"] == MACRO_ACCORDO_QUADRO
        x["natura"] = presenti.get("natura") or natura_predefinita(c.categoria)
        x["cig"], x["cup"] = [c.cig] if c.cig else [], [c.cup] if c.cup else []
        x["operatore"], x["piva"] = None, []
        out[c.id] = x
    for blocco in blocchi(out):
        for ident, codice in (await sd.execute(select(Cig.contratto_id, Cig.cig).where(Cig.contratto_id.in_(blocco), Cig.valido_al.is_(None)))).all():
            if codice not in out[ident]["cig"]:
                out[ident]["cig"].append(codice)
        q = select(ContrattoCup.contratto_id, Cup.codice).join(Cup, ContrattoCup.cup_id == Cup.id).where(
            ContrattoCup.contratto_id.in_(blocco), ContrattoCup.valido_al.is_(None))  # fmt: skip
        for ident, codice in (await sd.execute(q)).all():
            if codice not in out[ident]["cup"]:
                out[ident]["cup"].append(codice)
    operatori = {}
    for blocco in blocchi(i for x in out.values() for i in (x["operatore_id"], x["esecutrice_id"]) if i):
        q = select(Operatore.id, Operatore.denominazione, Operatore.partita_iva).where(Operatore.id.in_(blocco))
        operatori.update({i: (nome, piva) for i, nome, piva in (await sd.execute(q)).all()})
    for x in out.values():
        titolare, esecutrice = operatori.get(x["operatore_id"]), operatori.get(x["esecutrice_id"])
        x["operatore"] = titolare[0] if titolare else None
        # il titolare per primo (vuoto se senza partita IVA e c'è solo quella dell'esecutrice)
        x["piva"] = [titolare[1] if titolare else None, *([esecutrice[1]] if esecutrice and esecutrice[1] else [])]
        x["piva"] = x["piva"] if any(x["piva"]) else []
    return out


async def cerca_per_cig(sd: AsyncSession, cig: list[str]) -> dict[str, int]:
    """{CIG: contratto}: dalla tabella dei CIG e dal CIG principale dei contratti validi."""
    if not cig:
        return {}
    trovati = {c: i for i, c in (await sd.execute(select(Cig.contratto_id, Cig.cig).where(
        Cig.cig.in_(cig), Cig.contratto_id.is_not(None), Cig.valido_al.is_(None)))).all()}  # fmt: skip
    for c in (await sd.scalars((await scrittura.seleziona(sd, Contratto)).where(Contratto.cig.in_(cig)))).all():
        trovati.setdefault(c.cig, c.id)
    return trovati


async def cerca_per_cup_e_fornitore(sd: AsyncSession, cup: list[str], piva: str | None) -> list[int]:
    """Contratti con uno dei CUP e con il fornitore come operatore o consorziata esecutrice."""
    if not cup or not piva:
        return []
    operatori = select(Operatore.id).where(Operatore.partita_iva == piva)
    con_cup = select(ContrattoCup.contratto_id).join(Cup, ContrattoCup.cup_id == Cup.id).where(Cup.codice.in_(cup), ContrattoCup.valido_al.is_(None))
    base = await scrittura.seleziona(sd, Contratto)
    ruoli = [Contratto.operatore_id.in_(operatori)]
    if "esecutrice_id" in await colonne_presenti(sd, Contratto):
        ruoli.append(Contratto.esecutrice_id.in_(operatori))
    q = base.where(or_(*ruoli),
                   or_(Contratto.cup.in_(cup), Contratto.id.in_(con_cup)))  # fmt: skip
    return [c.id for c in (await sd.scalars(q.limit(20))).all()]
