"""Scadenze per lo scadenzario unico (common/scadenzario/base.py): termini di impegno, spesa e rendicontazione non ancora chiusi."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from common.contabilita.numeri import euro
from common.finanziamenti import analisi as A
from common.finanziamenti import modelli as M
from common.scadenzario.base import Scadenza


async def scadenze(sessione, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    dati = A.Dati(date.today())
    dati.finanziamenti = {f.id: f for f in (await dbd.scalars(select(M.Finanziamento).where(M.Finanziamento.valido_al.is_(None)))).all()}
    dati.scadenze = [x for x in (await dbd.scalars(select(M.Termine).where(M.Termine.valido_al.is_(None)).order_by(M.Termine.data))).all()
                     if x.finanziamento_id in dati.finanziamenti]  # fmt: skip
    out = []
    for s in A.in_scadenza(dati, entro):
        f = dati.finanziamenti[s.finanziamento_id]
        dettaglio = ". ".join(x for x in (s.descrizione, f"Da raggiungere {euro(s.importo)} €" if s.importo is not None else None) if x)
        out.append(Scadenza(
            fonte="finanziamenti", chiave=f"finanziamento:{f.id}:termine:{s.id}", data=s.data, titolo="Termine del finanziamento" if s.tipo == "Altro" else f"Termine di {s.tipo.lower()}",
            voce=M.SCHEDA, oggetto=dati.nome(f.id), dettaglio=dettaglio, percorso=("Finanziamenti", "Scadenze"), id=s.id, responsabile=f.responsabile or None,
            peso="alto" if s.tipo != "Altro" else "normale"))  # fmt: skip
    return out
