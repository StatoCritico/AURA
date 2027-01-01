"""Classificazione delle voci di un computo (TOL e categorie SOA): meccanica comune, senza database.

Vale per i file XPWE e per le bozze, che sono tutti `DocumentoXpwe`. Si classifica l'ARTICOLO (codice, o testo se il codice manca) e,
dove serve, una categoria del computo: per una voce vale la scelta sull'articolo, poi quella sulla sua categoria.

AURA propone e l'utente conferma. Ordine delle proposte: quello che l'ente ha già confermato in altri computi per lo stesso codice,
poi per lo stesso capitolo del prezzario, poi regole di parole fisse e leggibili (`Regola`), scritte in tol_computo.py e categorie_soa.py.
Ogni proposta dice il suo perché. Il modello linguistico entra solo se l'utente lo chiede, per le voci rimaste, e propone soltanto.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from common.contabilita import confronti as F
from common.contabilita import prezzari_lettura as L
from common.contabilita import sal as S
from common.contabilita.numeri import ZERO
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo

TOL, SOA = "tol", "soa"
ARTICOLO, CATEGORIA = "articolo", "categoria"
FILE, BOZZA = "file", "bozza"
MANUALE, STESSO_CODICE, CAPITOLO, REGOLA, MODELLO = "manuale", "stesso_codice", "capitolo", "regola", "modello"
ORIGINI = {MANUALE: "Scelta a mano", STESSO_CODICE: "Già confermata in un altro computo", CAPITOLO: "Come le altre voci del capitolo",
           REGOLA: "Dalle parole della voce", MODELLO: "Proposta dal modello di IA"}  # fmt: skip
ACCORDO_CODICE = Decimal("0.66")  # parte delle conferme che deve dire la stessa cosa
ACCORDO_CAPITOLO, MINIMO_CAPITOLO = Decimal("0.8"), 2
INIZIO = 160  # caratteri con cui una voce dice che cos'è: dopo ci sono modalità e oneri compresi
PER_CHIAMATA = 40  # voci per ogni richiesta al modello
MAX_MODELLO = 200  # voci per ogni clic


def impronta(*parti: str) -> str:
    return hashlib.sha256("|".join(parti).encode()).hexdigest()


def chiave_articolo(doc: DocumentoXpwe, v: VoceComputo) -> str:
    """La stessa in un file e nella bozza da cui viene: codice, o testo se manca (confronti.chiave)."""
    return impronta(*F.chiave(doc, v))


def chiave_categoria(percorso: str) -> str:
    return impronta("k", " ".join(percorso.casefold().split()))


@dataclass
class Articolo:
    chiave: str
    codice: str
    descrizione: str
    um: str
    capitolo: str
    importo: Decimal = ZERO
    voci: list[int] = field(default_factory=list)
    categorie: list[str] = field(default_factory=list)
    sicurezza: bool = True  # tutte le sue voci sono costi della sicurezza
    senza_importo: int = 0


def articoli(doc: DocumentoXpwe, voci: Iterable[VoceComputo] | None = None) -> list[Articolo]:
    """Gli articoli usati, nell'ordine del computo."""
    out: dict[str, Articolo] = {}
    for v in doc.voci if voci is None else voci:
        e, k = doc.voce_elenco(v.voce_id), chiave_articolo(doc, v)
        a = out.get(k)
        if a is None:
            a = out[k] = Articolo(k, e.codice.strip() if e else "", e.testo if e else "Voce che non è nell'elenco prezzi del file", e.um if e else "",
                                  S.percorso(e.capitolo) if e else "")  # fmt: skip
        imp = doc.importo(v)
        a.importo += imp or ZERO
        a.senza_importo += imp is None
        a.voci.append(v.numero)
        a.sicurezza = a.sicurezza and doc.di_sicurezza(v)
        if (c := S.percorso(v.categorie)) not in a.categorie:
            a.categorie.append(c)
    return list(out.values())


Assegnate = Mapping[tuple[str, str], str]  # (ambito, chiave) -> valore


def valore(doc: DocumentoXpwe, v: VoceComputo, assegnate: Assegnate) -> str | None:
    """La classificazione di una voce: articolo, poi categoria del computo."""
    return assegnate.get((ARTICOLO, chiave_articolo(doc, v))) or assegnate.get((CATEGORIA, chiave_categoria(S.percorso(v.categorie))))


# --------------------------------------------------------------------------- proposte


@dataclass(frozen=True)
class Regola:
    """Parole che dicono la classificazione. `testo` è una espressione regolare sul testo di prezzari_lettura.norma (minuscolo, senza
    accenti né punteggiatura). `inizio`: vale solo nei primi N caratteri della descrizione e prima di guardare il capitolo."""

    valore: str
    testo: str
    inizio: int = 0
    nota: str = ""

    def cerca(self, t: str) -> str | None:
        m = re.search(rf"\b(?:{self.testo})", t[: self.inizio] if self.inizio else t)
        return m[0].strip() if m else None


@dataclass
class Proposta:
    valore: str
    origine: str
    motivo: str


@dataclass
class Conferme:
    """Ciò che l'ente ha già confermato: valori per codice di prezzario (altri computi) e per capitolo."""

    per_codice: dict[str, Counter] = field(default_factory=dict)
    per_capitolo: dict[str, Counter] = field(default_factory=dict)


def chiave_capitolo(t: str) -> str:
    return " ".join(t.casefold().split())


def _maggioranza(c: Counter | None, accordo: Decimal, minimo: int = 1) -> tuple[str, int, int] | None:
    if not c:
        return None
    (primo, n), totale = c.most_common(1)[0], sum(c.values())
    return (primo, n, totale) if n >= minimo and Decimal(n) >= accordo * totale else None


def proponi(elenco: Iterable[Articolo], conferme: Conferme, regole: Iterable[Regola]) -> dict[str, Proposta]:
    """{chiave: proposta}. Chi non ne ha una resta da scegliere."""
    regole, out = list(regole), {}
    for a in elenco:
        if a.codice and (m := _maggioranza(conferme.per_codice.get(L.chiave(a.codice)), ACCORDO_CODICE)):
            out[a.chiave] = Proposta(m[0], STESSO_CODICE, f"stesso codice in {m[1]} comput{'o' if m[1] == 1 else 'i'}")
        elif a.capitolo and (m := _maggioranza(conferme.per_capitolo.get(chiave_capitolo(a.capitolo)), ACCORDO_CAPITOLO, MINIMO_CAPITOLO)):
            out[a.chiave] = Proposta(m[0], CAPITOLO, f"{m[1]} voci su {m[2]} già confermate nel capitolo «{a.capitolo[-80:]}»")
        elif p := _dalle_parole(a, regole):
            out[a.chiave] = p
    return out


def _dalle_parole(a: Articolo, regole: list[Regola]) -> Proposta | None:
    descrizione, capitolo = L.norma(a.descrizione[: INIZIO * 2])[:INIZIO], L.norma(a.capitolo)
    for r in regole:
        if r.inizio and (t := r.cerca(descrizione)):
            return Proposta(r.valore, REGOLA, f"la voce comincia con «{t}»" + (f". {r.nota}" if r.nota else ""))
    for testo, dove in ((descrizione, "la voce dice"), (capitolo, "il capitolo dice")):
        for r in regole:
            if not r.inizio and (t := r.cerca(testo)):
                return Proposta(r.valore, REGOLA, f"{dove} «{t}»" + (f". {r.nota}" if r.nota else ""))
    return None


# --------------------------------------------------------------------------- modello linguistico, solo a richiesta

SCHEMA = {"type": "object", "properties": {"assegnazioni": {"type": "array", "maxItems": PER_CHIAMATA, "items": {
    "type": "object", "properties": {"n": {"type": "integer"}, "codice": {"type": "string"}}, "required": ["n", "codice"]}}}, "required": ["assegnazioni"]}  # fmt: skip


async def dal_modello(llm: Any, elenco: list[Articolo], valori: Mapping[str, str], cosa: str, prompt: Callable[..., str]) -> dict[str, Proposta]:
    """Proposte per un gruppo di voci (al massimo PER_CHIAMATA). Un codice che non è fra quelli ammessi si scarta."""
    righe = "\n".join(f"{n}. {' '.join((a.capitolo + ': ' if a.capitolo else '').split())} {' '.join(a.descrizione.split())[:300]}" for n, a in enumerate(elenco, 1))
    r = await llm.dati_json(prompt("classifica_sistema"), prompt("classifica_utente", cosa=cosa, valori="\n".join(f"{k}: {t}" for k, t in valori.items()), voci=righe),
                            SCHEMA, interattiva=True)  # fmt: skip
    out: dict[str, Proposta] = {}
    for x in r.get("assegnazioni") if isinstance(r.get("assegnazioni"), list) else []:
        if isinstance(x, dict) and isinstance(n := x.get("n"), int) and 1 <= n <= len(elenco) and (v := str(x.get("codice") or "").strip().upper()) in valori:
            out.setdefault(elenco[n - 1].chiave, Proposta(v, MODELLO, "proposta dal modello di IA: controllala"))
    return out
