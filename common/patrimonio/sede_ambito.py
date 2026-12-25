"""Sede di ambito NXXX: dove stanno, in attesa di essere associate a una sede vera, le unità del catasto
(routers/patrimonio_catasto.py) e gli impianti di Energia (routers/energia.py). Si crea se manca (raggruppamento).

[Ambiti] riconosce l'ambito nei testi di un file: il comune scritto nel luogo o nell'indirizzo, poi la colonna Ambito
(numero, nome o sigla della provincia, se la provincia ha un ambito solo).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from common.dati_ente import scrittura
from common.dati_ente.modelli import Ambito, Comune, Sede
from common.patrimonio.catasto_agenzia import codice_ambito


async def sede_ambito(
    sessione, numero: int, chi: str, sedi: list[Sede], ambiti, crea: bool = True, *,
    denominazione: str = "Ambito {nome} – unità catastali da associare",
    note: str = "Creata da AURA (catasto dell'ente, 22/12/2026): unità dell'Agenzia delle Entrate non ancora associate",
) -> int | None:  # fmt: skip
    """Id della sede NXXX dell'ambito; se manca e [crea], la crea e la aggiunge a [sedi]. None se non c'è l'ambito."""
    codice = codice_ambito(numero)
    if (s := next((x for x in sedi if x.codice == codice), None)) is not None:
        return s.id
    a = next((x for x in ambiti if x.numero == numero), None)
    if not crea or a is None:
        return None
    nuova = await scrittura.inserisci(sessione, Sede, chi, {
        "codice": codice, "denominazione": denominazione.format(nome=a.nome), "tipo": "raggruppamento",
        "categoria": "ambito", "ambito_id": a.id, "dismessa": False, "note": note})  # fmt: skip
    sedi.append(await scrittura.leggi(sessione, Sede, nuova))
    return nuova


# prima parola di un comune troppo comune per riconoscerlo da sola («Mercato», «Castel»)
_GENERICHE = {"borgo", "campo", "casale", "castel", "castello", "mercato", "monte", "ponte", "porto", "torre", "villa"}
# «Via Bologna» è una strada, non il comune
_STRADE = {"via", "viale", "vle", "piazza", "piazzale", "pzza", "ple", "corso", "cso", "largo", "strada", "vicolo", "borgo",
           "circonvallazione", "contrada", "traversa"}  # fmt: skip


def _parole(testo: Any) -> list[str]:
    t = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", t)


class Ambiti:
    """Ambiti e comuni dell'ente, per riconoscere l'ambito nei testi."""

    def __init__(self, ambiti: list[Ambito], comuni: list[Comune]):
        self.ambiti = sorted(ambiti, key=lambda a: a.numero)
        self.per_numero = {a.numero: a for a in self.ambiti}
        per_id = {a.id: a.numero for a in ambiti}
        self._interi: dict[tuple[str, ...], set[int]] = defaultdict(set)
        self._inizi: dict[tuple[str, ...], set[int]] = defaultdict(set)
        self._province: dict[str, set[int]] = defaultdict(set)
        quanti: dict[str, int] = defaultdict(int)
        for c in comuni:
            if c.ambito_id not in per_id or not (p := tuple(_parole(c.denominazione))):
                continue
            n = per_id[c.ambito_id]
            self._interi[p].add(n)
            quanti[p[0]] += 1
            if len(p) > 1 and len(p[0]) >= 6 and p[0] not in _GENERICHE:
                self._inizi[p[:1]].add(n)
            if c.provincia:
                self._province[c.provincia.lower()].add(n)
        self._inizi = {k: v for k, v in self._inizi.items() if quanti[k[0]] == 1}

    @classmethod
    async def carica(cls, sessione) -> Ambiti:
        ambiti = (await sessione.scalars(await scrittura.seleziona(sessione, Ambito))).all()
        comuni = (await sessione.scalars(select(Comune).where(Comune.valido_al.is_(None)))).all()
        return cls(list(ambiti), list(comuni))

    def riconosci(self, testi: tuple[str, ...] | list[str], colonna: Any = None) -> Ambito | None:
        """Ambito del comune nominato nel primo dei [testi] che ne nomina uno solo, altrimenti quello della [colonna]."""
        for t in testi:
            for nomi in (self._interi, self._inizi):  # basta l'inizio del nome, se è di un comune solo
                if len(trovati := self._comuni(_parole(t), nomi)) == 1:
                    return self.per_numero[trovati.pop()]
        return self.da_colonna(colonna)

    @staticmethod
    def _comuni(parole: list[str], nomi: dict[tuple[str, ...], set[int]]) -> set[int]:
        trovati: set[int] = set()
        for nome, numeri in nomi.items():
            k = len(nome)
            if any(tuple(parole[i:i + k]) == nome and (i == 0 or parole[i - 1] not in _STRADE) for i in range(len(parole) - k + 1)):
                trovati |= numeri
        return trovati

    def da_colonna(self, colonna: Any) -> Ambito | None:
        """Colonna Ambito del file: numero, nome dell'ambito, sigla di una provincia con un ambito solo."""
        p = _parole(colonna)
        if not p:
            return None
        if len(p) == 1 and p[0].isdigit():
            return self.per_numero.get(int(p[0]))
        if a := next((a for a in self.ambiti if _parole(a.nome) in (p, p[1:])), None):  # «Ambito Nord» = «Nord»
            return a
        numeri = self._province.get(p[0], set()) if len(p) == 1 else set()
        return self.per_numero[next(iter(numeri))] if len(numeri) == 1 else None
