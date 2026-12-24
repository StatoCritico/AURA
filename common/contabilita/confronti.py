"""Quadro di raffronto fra due insiemi di voci (computo, contabilità, variante, due SAL): quantità e importi per articolo."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita.numeri import ZERO, somma
from common.contabilita.sal import percorso
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo

NUOVA, TOLTA, VARIATA, PREZZO, UGUALE = "nuova", "tolta", "variata", "prezzo", "uguale"
STATI = {NUOVA: "Nuova", TOLTA: "Tolta", VARIATA: "Quantità variata", PREZZO: "Prezzo variato", UGUALE: "Uguale"}


@dataclass
class Lato:
    quantita: Decimal | None = None
    importo: Decimal = ZERO
    prezzi: list[Decimal] = field(default_factory=list)
    voci: list[int] = field(default_factory=list)

    @property
    def prezzo(self) -> Decimal | None:  # None se la stessa voce ha prezzi diversi
        return self.prezzi[0] if len(self.prezzi) == 1 else None


@dataclass
class Riga:
    codice: str
    descrizione: str
    um: str
    categoria: str
    prima: Lato = field(default_factory=Lato)
    dopo: Lato = field(default_factory=Lato)

    @property
    def differenza_quantita(self) -> Decimal:
        return (self.dopo.quantita or ZERO) - (self.prima.quantita or ZERO)

    @property
    def differenza(self) -> Decimal:
        return self.dopo.importo - self.prima.importo

    @property
    def scostamento(self) -> Decimal | None:
        """Differenza di importo in percentuale; None se prima non c'era."""
        return (self.differenza * 100 / self.prima.importo).quantize(Decimal("0.01"), ROUND_HALF_UP) if self.prima.importo else None

    @property
    def stato(self) -> str:
        if not self.prima.voci:
            return NUOVA
        if not self.dopo.voci:
            return TOLTA
        if self.differenza_quantita:
            return VARIATA
        return PREZZO if self.prima.prezzi != self.dopo.prezzi or self.differenza else UGUALE


def chiave(doc: DocumentoXpwe, v: VoceComputo) -> tuple[str, str]:
    """La stessa voce in due file: il codice; senza codice, la descrizione. Gli identificativi del file non sono stabili."""
    e = doc.voce_elenco(v.voce_id)
    if e is None:
        return ("?", str(v.voce_id))
    return ("c", e.codice.strip().upper()) if e.codice.strip() else ("d", " ".join(e.testo.upper().split()))


def raffronta(a: DocumentoXpwe, b: DocumentoXpwe, voci_a: list[VoceComputo] | None = None, voci_b: list[VoceComputo] | None = None,
              per_categoria: bool = False) -> list[Riga]:  # fmt: skip
    """Righe nell'ordine del primo insieme, poi le voci nuove. Gli importi sono la somma degli importi delle voci, già al
    centesimo, così i totali coincidono con quelli dei due file."""
    righe: dict[tuple, Riga] = {}
    for doc, voci, lato in ((a, a.voci if voci_a is None else voci_a, "prima"), (b, b.voci if voci_b is None else voci_b, "dopo")):
        for v in voci:
            e = doc.voce_elenco(v.voce_id)
            categoria = percorso(v.categorie) if per_categoria else ""
            k = (*chiave(doc, v), categoria)
            r = righe.get(k)
            if r is None:
                r = righe[k] = Riga(e.codice if e else "", e.testo if e else "Voce che non è nell'elenco prezzi del file", e.um if e else "", categoria)
            x: Lato = getattr(r, lato)
            x.voci.append(v.numero)
            q = doc.quantita(v)
            if q is not None:
                x.quantita = (x.quantita or ZERO) + q
            x.importo += doc.importo(v) or ZERO
            if e and e.prezzo is not None and e.prezzo not in x.prezzi:
                x.prezzi.append(e.prezzo)
    return list(righe.values())


def totali(righe: list[Riga]) -> dict[str, Any]:
    prima, dopo = somma(r.prima.importo for r in righe), somma(r.dopo.importo for r in righe)
    return {"prima": prima, "dopo": dopo, "in_piu": somma(r.differenza for r in righe if r.differenza > 0),
            "in_meno": -somma(r.differenza for r in righe if r.differenza < 0), "differenza": dopo - prima,
            "scostamento": ((dopo - prima) * 100 / prima).quantize(Decimal("0.01"), ROUND_HALF_UP) if prima else None,
            "conteggi": {s: sum(1 for r in righe if r.stato == s) for s in STATI}}  # fmt: skip
