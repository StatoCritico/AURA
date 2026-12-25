"""Righe figlie dei registri (generatori di un impianto, interventi su un'apparecchiatura, serbatoi di un deposito):
lettura delle sole righe valide, controllo del padre, chiusura insieme al padre."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from common.manutenzione.base import RegolaViolata, aggiungi_mesi, data
from common.dati_ente import scrittura


async def valide(sessione, modello, campo: str, id_: int) -> list[Any]:
    """Le righe valide di [modello] che appartengono al padre [id_] (colonna [campo])."""
    q = (await scrittura.seleziona(sessione, modello)).where(getattr(modello, campo) == id_).order_by(modello.id)
    return list((await sessione.scalars(q)).all())


async def padre(sessione, modello, id_: Any, nome: str) -> Any:
    """La riga padre, che deve essere ancora valida (non eliminata)."""
    o = await scrittura.leggi(sessione, modello, int(id_), anche_chiusi=False) if id_ is not None else None
    if o is None:
        raise RegolaViolata(f"{nome} {id_ if id_ is not None else ''} inesistente o eliminato".replace("  ", " "))
    return o


async def chiudi_figlie(sessione, modello, campo: str, eliminata: Any) -> list[Any]:
    """Eliminato il padre si chiudono anche le sue righe (restano nello storico, come il padre)."""
    righe = await valide(sessione, modello, campo, eliminata.id)
    for r in righe:
        scrittura.chiudi(r, eliminata.modificato_da)
    await sessione.flush()
    return righe


def numero(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def non_negativi(valori: dict[str, Any], **campi: str) -> None:
    for campo, nome in campi.items():
        if valori.get(campo) is not None and valori[campo] < 0:
            raise RegolaViolata(f"{nome}: il valore non può essere negativo")


def non_futura(valori: dict[str, Any], **campi: str) -> None:
    """Le date di cose già fatte non possono essere nel futuro (sposterebbero in avanti la scadenza)."""
    for campo, nome in campi.items():
        d = data(valori.get(campo))
        if d and d > date.today():
            raise RegolaViolata(f"{nome}: la data {gma(d)} è nel futuro")


def gma(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else "–"


def dopo_mesi(ultima: date | None, mesi: int | None) -> date | None:
    """[ultima] + [mesi]; senza data o senza cadenza (vuota o 0) nessuna scadenza."""
    return aggiungi_mesi(ultima, int(mesi)) if ultima and mesi else None


def primo_termine(termini: list[tuple[date | None, str]]) -> tuple[date | None, str | None]:
    """Il termine più vicino e che cos'è."""
    validi = sorted((d, n) for d, n in termini if d)
    return validi[0] if validi else (None, None)


def testo(voci: list[str], lunghezza: int = 500) -> str | None:
    t = "; ".join(voci)
    return None if not t else t if len(t) <= lunghezza else t[:lunghezza - 1] + "…"


def imposta(o: Any, valori: dict[str, Any]) -> None:
    """Scrive solo ciò che cambia (la riga non risulta modificata per niente)."""
    for campo, v in valori.items():
        prima = getattr(o, campo)
        if prima != v or (prima is None) != (v is None):
            setattr(o, campo, v)
