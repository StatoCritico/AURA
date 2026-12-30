"""Dall'albero alle istruzioni piatte: un elenco e un contatore. Fermarsi e riprendere è salvare il contatore."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from common.macro.espressioni import variabili
from common.macro.sintassi import Istruzione, Procedura, analizza, blocchi


@dataclass
class Passo:
    op: str  # tipo dell'istruzione, oppure salta, salta_se_non, per_inizia, per_passo, mentre_inizia, mentre_giro, prova_inizia, prova_fine, errore_preso
    riga: int
    a: dict[str, Any] = field(default_factory=dict)


@dataclass
class Programma:
    procedura: Procedura
    passi: list[Passo]


def _assegnate(elenco: list[Istruzione]) -> set[str]:
    """Le variabili che cambiano dentro un blocco."""
    nomi: set[str] = set()
    for i in elenco:
        if i.tipo in ("chiedi", "scegli", "carica", "imposta", "per"):
            nomi.add(i.a["nome"])
        if i.a.get("come"):
            nomi.add(i.a["come"])
        if i.tipo == "prova":
            nomi.add("errore")
        for b in blocchi(i):
            nomi |= _assegnate(b)
    return nomi


class _Compilatore:
    def __init__(self) -> None:
        self.passi: list[Passo] = []

    def metti(self, op: str, riga: int, **a: Any) -> Passo:
        p = Passo(op, riga, a)
        self.passi.append(p)
        return p

    def blocco(self, elenco: list[Istruzione], ciclo: dict | None) -> None:
        """[ciclo]: il «per ogni» che contiene direttamente il blocco, per confermare in una volta le operazioni di tutto l'elenco."""
        for i in elenco:
            getattr(self, "_" + i.tipo, self._semplice)(i, ciclo)

    def _semplice(self, i: Istruzione, ciclo: dict | None) -> None:
        p = self.metti(i.tipo, i.riga, **i.a)
        if i.tipo == "esegui" and ciclo is not None:
            usate = {n for campo in ("percorso", "parametri", "corpo", "modulo", "file") if campo in i.a for n, _ in variabili(i.a[campo])}
            usate |= {n for c, _ in ciclo["condizioni"] for n, _ in variabili(c)}
            if not usate & ciclo["cambiano"]:  # con dati calcolati durante il giro non si sa prima che cosa si farà: si chiede ogni volta
                p.a["insieme"] = {"ciclo": ciclo["id"], "nome": ciclo["nome"], "condizioni": ciclo["condizioni"]}

    def _se(self, i: Istruzione, ciclo: dict | None) -> None:
        uscite = []
        prima: list[tuple[Any, bool]] = []
        for condizione, blocco in i.a["rami"]:
            salto = self.metti("salta_se_non", i.riga, condizione=condizione)
            self.blocco(blocco, ciclo and {**ciclo, "condizioni": [*ciclo["condizioni"], *prima, (condizione, True)]})
            prima.append((condizione, False))
            uscite.append(self.metti("salta", i.riga))
            salto.a["a"] = len(self.passi)
        self.blocco(i.a["altrimenti"], ciclo and {**ciclo, "condizioni": [*ciclo["condizioni"], *prima]})
        for u in uscite:
            u.a["a"] = len(self.passi)

    def _per(self, i: Istruzione, _ciclo: dict | None) -> None:
        inizio = self.metti("per_inizia", i.riga, lista=i.a["lista"], nome=i.a["nome"])
        chiave = str(len(self.passi) - 1)
        inizio.a["id"] = chiave
        giro = len(self.passi)
        passo = self.metti("per_passo", i.riga, id=chiave, nome=i.a["nome"])
        self.blocco(i.a["blocco"], {"id": chiave, "nome": i.a["nome"], "condizioni": [], "cambiano": _assegnate(i.a["blocco"])})
        self.metti("salta", i.riga, a=giro)
        passo.a["a"] = len(self.passi)

    def _mentre(self, i: Istruzione, _ciclo: dict | None) -> None:
        inizio = self.metti("mentre_inizia", i.riga)
        chiave = str(len(self.passi) - 1)
        inizio.a["id"] = chiave
        giro = len(self.passi)
        salto = self.metti("salta_se_non", i.riga, condizione=i.a["condizione"])
        self.metti("mentre_giro", i.riga, id=chiave)
        self.blocco(i.a["blocco"], None)
        self.metti("salta", i.riga, a=giro)
        salto.a["a"] = len(self.passi)

    def _prova(self, i: Istruzione, ciclo: dict | None) -> None:
        inizio = self.metti("prova_inizia", i.riga)
        self.blocco(i.a["blocco"], ciclo)
        self.metti("prova_fine", i.riga)
        fuori = self.metti("salta", i.riga)
        inizio.a["a"] = len(self.passi)
        self.blocco(i.a["errore"], None)
        fuori.a["a"] = len(self.passi)


def compila(p: Procedura) -> Programma:
    c = _Compilatore()
    c.blocco(p.corpo, None)
    return Programma(p, c.passi)


@lru_cache(maxsize=256)
def programma(sorgente: str) -> Programma:
    """Il programma della prima procedura di [sorgente] (lo stesso testo non si rilegge due volte)."""
    return compila(analizza(sorgente)[0])
