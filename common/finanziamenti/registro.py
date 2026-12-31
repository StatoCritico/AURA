"""Finanziamenti – regole prima di salvare una riga dalla griglia (come common/affitti/registro.py)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select

from common.energia.registro import RegolaViolata
from common.finanziamenti.modelli import DocumentoRichiesto, FonteFattura, Riparto, Termine


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str):
        return valori[campo] if campo in valori else getattr(attuale, campo, None)

    if v("importo") is not None and v("importo") < 0:
        raise RegolaViolata("L'importo non può essere negativo")
    if tabella == "finanziamenti_riparto":
        q = select(Riparto.id).where(Riparto.valido_al.is_(None), Riparto.finanziamento_id == v("finanziamento_id"), Riparto.contratto_id == v("contratto_id"))
        if attuale is not None:
            q = q.where(Riparto.id != attuale.id)
        if (await sessione.scalars(q.limit(1))).first() is not None:
            raise RegolaViolata("Questo contratto è già su questo finanziamento: correggi la riga che c'è")
    elif tabella == "finanziamenti_scadenze":
        if v("fatto_il") and v("fatto_il") > date.today():
            raise RegolaViolata("«Fatto il» è nel futuro")
    return valori


async def dopo(sessione, tabella: str, oggetto) -> None:
    """Nessun aggiornamento collegato."""


async def prima_di_eliminare(sessione, tabella: str, o) -> None:
    async def usato(modello, *condizioni) -> bool:
        return bool(await sessione.scalar(select(func.count(modello.id)).where(modello.valido_al.is_(None), *condizioni)))

    if tabella == "finanziamenti":
        for m, che in ((Riparto, "contratti"), (Termine, "scadenze"), (DocumentoRichiesto, "documenti richiesti")):
            if await usato(m, m.finanziamento_id == o.id):
                raise RegolaViolata(f"Il finanziamento ha {che}: toglili prima, oppure metti lo stato «Chiuso»")
    elif tabella == "finanziamenti_riparto" and await usato(
            FonteFattura, FonteFattura.finanziamento_id == o.finanziamento_id, FonteFattura.contratto_id == o.contratto_id):  # fmt: skip
        raise RegolaViolata("Ci sono fatture assegnate a questa fonte: cambia prima la loro fonte in Finanziamenti → Fatture")
