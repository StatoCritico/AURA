"""Computo in preparazione (25/12/2026, progettazione/aura_contabilita.md): voci scelte da UN prezzario con le loro misure.

Una bozza è un JSON che diventa un `DocumentoXpwe`: conti, controlli, prospetti ed esportazione sono quelli dei file di PriMus.
Codice, testo, unità e prezzo di una voce del prezzario li rilegge sempre l'API dal prezzario: l'app e il modello linguistico non
li possono scrivere. Le voci fuori prezzario sono «nuovi prezzi» e restano segnate. Qui nessun accesso al database.
"""

from __future__ import annotations

import math
import re
import sys
from array import array
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from typing import Any

import snowballstemmer

from common.contabilita import controlli as K
from common.contabilita import prezzari as P
from common.contabilita import prezzari_lettura as L
from common.contabilita.numeri import d, testo
from common.contabilita.xpwe import SICUREZZA, DocumentoXpwe, RigaMisura, VoceComputo, VoceElenco, formula

MAX_VOCI = 2000
MAX_MISURE = 3000  # per voce
MAX_RIGHE = 1000  # di un elenco da abbinare
MAX_LAVORAZIONI = 25
FATTORI = ("parti", "lunghezza", "larghezza", "altezza")
CODICE, PROBABILE, DUBBIA, NESSUNA = "codice", "probabile", "dubbia", "nessuna"
ESITI = {CODICE: "Stesso codice", PROBABILE: "Probabile", DUBBIA: "Dubbia", NESSUNA: "Nessuna voce trovata"}
SOGLIA = 0.75  # parte delle parole (pesate) che deve stare nella voce perché sia «probabile»


class BozzaNonValida(ValueError):
    """Messaggio per l'utente."""


# --------------------------------------------------------------------------- dalla bozza al documento


def _fattore(testo_: Any, dove: str) -> tuple[Decimal | None, str]:
    t = str(testo_ or "").strip()
    try:
        return formula(t), t.replace(",", ".")
    except ValueError as e:
        raise BozzaNonValida(f"{dove}: {e}") from e


def _misura(m: dict[str, Any], dove: str) -> RigaMisura:
    valori = {}
    for k in FATTORI:
        valori[k], valori[f"{k}_testo"] = _fattore(m.get(k), f"{dove}, {k}")
    return RigaMisura(descrizione=(m.get("descrizione") or "").strip(), segno=-1 if m.get("detrazione") else 1, **valori)


def documento(dati: dict[str, Any], oggetto: str | None = None) -> DocumentoXpwe:
    """La bozza come documento XPWE. `dati["voci"]` ha già i dati del prezzario. BozzaNonValida se una misura non è una formula."""
    doc = DocumentoXpwe(dati_generali={"oggetto": oggetto} if oggetto else {}, programma="AURA")
    articoli: dict[tuple, int] = {}
    for n, v in enumerate(dati.get("voci") or [], 1):
        chiave = (v.get("codice") or "", v["descrizione"], v.get("um") or "", v.get("prezzo"))
        if chiave not in articoli:
            articoli[chiave] = len(articoli) + 1
            capitolo = tuple(((v.get("capitolo") or "").split(L.SEPARATORE) + ["", "", ""])[:3])
            doc.elenco.append(VoceElenco(
                articoli[chiave], v.get("codice") or "", descrizione=v["descrizione"], descrizione_ridotta=v.get("descrizione_ridotta") or "",
                um=v.get("um") or "", prezzi=[d(v.get("prezzo")), None, None, None, None], capitolo=capitolo,
                **{k: d((v.get("incidenze") or {}).get(k)) for k in L.INCIDENZE}))  # fmt: skip
        x = VoceComputo(n, articoli[chiave], categorie=(v.get("categoria") or "", "", ""), flags=SICUREZZA if v.get("sicurezza") else 0, numero=n,
                        misure=[_misura(m, f"Voce {n}, riga {i}") for i, m in enumerate(v.get("misure") or [], 1)])  # fmt: skip
        for m in x.misure:
            m.quantita = doc.quantita_riga(m)
        x.quantita = doc.quantita_misure(x) if x.misure else _quantita(v.get("quantita"), n)
        doc.voci.append(x)
    return doc


def _quantita(v: Any, n: int) -> Decimal | None:
    try:
        return d(v)
    except ValueError as e:
        raise BozzaNonValida(f"Voce {n}, quantità: {e}") from e


def controlla(dati: dict[str, Any], doc: DocumentoXpwe) -> list[dict[str, Any]]:
    """I controlli dei file XPWE (senza quelli che valgono solo per la contabilità) e quelli propri di una bozza."""
    out = [a for a in K.file(doc) if a["controllo"] not in ("data", "sicurezza")]
    viste: dict[tuple, int] = {}
    for n, v in enumerate(dati.get("voci") or [], 1):
        codice = v.get("codice")
        if v.get("da_verificare"):
            out.append(K._a(K.AVVISO, "da_verificare", v.get("motivo") or "Da verificare: controlla la voce e togli il segno", n, codice))
        if not v.get("voce_id"):
            out.append(K._a(K.NOTA, "nuovo_prezzo", "Voce fuori dal prezzario: serve l'analisi del nuovo prezzo", n, codice))
        for i, m in enumerate(doc.voci[n - 1].misure, 1):
            if m.commento and not m.descrizione:
                out.append(K._a(K.NOTA, "misura_vuota", f"La riga {i} delle misure è vuota", n, codice))
        chiave = (codice, v["descrizione"], v.get("categoria") or "")
        if chiave in viste:
            out.append(K._a(K.AVVISO, "doppia", f"Stessa voce e stessa categoria della n. {viste[chiave]}: controlla che non sia contata due volte", n, codice))
        viste.setdefault(chiave, n)
    return K.ordina(out)


def riepiloga(dati: dict[str, Any], doc: DocumentoXpwe) -> dict[str, Any]:
    """Quantità e importi di ogni voce, nell'ordine della bozza, totale e segnalazioni."""
    avvisi = controlla(dati, doc)
    return {"totale": testo(doc.totale()), "sicurezza": testo(doc.totale(v for v in doc.voci if doc.di_sicurezza(v))),
            "importi": [{"quantita": testo(doc.quantita(v)), "importo": testo(doc.importo(v)), "misure": [testo(m.quantita) for m in v.misure]} for v in doc.voci],
            "avvisi": avvisi, "conteggi": K.riepilogo(avvisi)}  # fmt: skip


# --------------------------------------------------------------------------- elenco di lavorazioni da un foglio


@dataclass
class Lavorazione:
    descrizione: str
    codice: str = ""
    um: str = ""
    quantita: Decimal | None = None
    categoria: str = ""
    ricerca: str = ""  # parole da cercare, se diverse dalla descrizione
    misure: list[dict[str, Any]] = field(default_factory=list)  # righe già pronte, da una planimetria
    note: str = ""


_QUANTITA = re.compile(r"^(?:q ta|qta|q|quantita|quantitativo|quant)\b")
_TOTALI = re.compile(r"(?i)^\s*(?:totale|sommano|a riportare|riporto|importo complessivo)\b")


def _campi(riga: list[Any]) -> dict[str, int] | None:
    out: dict[str, int] = {}
    for i, v in enumerate(riga):
        if not isinstance(v, str) or not v.strip() or len(v) > 80:
            continue
        campo = "quantita" if _QUANTITA.match(L.norma(v)) else L.riconosci(v)
        out.setdefault({L.ARTICOLO: L.CODICE, L.RIDOTTA: L.DESCRIZIONE}.get(campo, campo), i)
    return out if L.DESCRIZIONE in out and ("quantita" in out or L.UM in out) else None


def leggi_elenco(contenuto: bytes, nome: str) -> list[Lavorazione]:
    """Lavorazioni di un foglio Excel, LibreOffice o CSV: servono i titoli delle colonne. Una riga con la sola descrizione è il
    titolo di un gruppo e diventa la categoria delle righe dopo; i totali si saltano. I prezzi del foglio non si leggono."""
    try:
        fogli = L.griglia(contenuto, nome)
    except L.PrezzarioNonValido as e:
        raise BozzaNonValida(str(e)) from e
    out: list[Lavorazione] = []
    trovati = False
    for righe in fogli.values():
        campi, categoria = None, ""
        for riga in righe:
            riga = list(riga)
            if (nuovi := _campi(riga)) is not None:
                campi, trovati = nuovi, True
                continue
            if campi is None:
                continue

            def cella(k: str, riga=riga, campi=campi) -> str:
                i = campi.get(k)
                return L._testo(riga[i]) if i is not None and i < len(riga) else ""

            testo_, codice, um = cella(L.DESCRIZIONE), cella(L.CODICE), cella(L.UM)
            if not testo_ or _TOTALI.match(testo_):
                continue
            try:
                q = d(cella("quantita"))
            except ValueError:
                q = None
            if q is None and not um:
                categoria = testo_[:255]
                continue
            out.append(Lavorazione(testo_[:5000], codice[:80], um[:30], q, categoria))
            if len(out) > MAX_RIGHE:
                raise BozzaNonValida(f"Il foglio ha più di {MAX_RIGHE} lavorazioni: dividilo")
    if not trovati:
        raise BozzaNonValida("Non trovo i titoli delle colonne: servono almeno «Descrizione» e «Quantità» o «U.M.»")
    if not out:
        raise BozzaNonValida("Il foglio non ha lavorazioni sotto i titoli delle colonne")
    return out


# --------------------------------------------------------------------------- abbinamento al prezzario


_stemmer = snowballstemmer.stemmer("italian")


@lru_cache(maxsize=60000)
def _radice(p: str) -> str:
    return _stemmer.stemWord(p) if len(p) >= 5 and p.isalpha() else p


def _parole(t: str) -> list[str]:
    t = L.norma(t.replace(",", "."))
    return [_radice(p) for p in t.split() if p not in P._VUOTE and (len(p) > 1 or p.isdigit())]


# voci che non sono la lavorazione cercata anche se ne nominano tutte le parole
_CONTRARI = ((re.compile(r"(?i)\b(?:demoli|rimozion|smontaggi|spicconatur|disfaciment|raschiatur)"), 0.4), (re.compile(r"(?i)\b(?:sovrapprezz|sovraprezz|maggiorazion|variazion[ei] di prezzo|compenso (?:aggiuntivo|per))"), 0.35),
             (re.compile(r"(?i)\b(?:ripar|restaur|revision|consolidament)"), 0.15))  # fmt: skip


def _natura(t: str) -> int:
    """Un bit per ogni natura di _CONTRARI trovata all'inizio del testo."""
    return sum(1 << n for n, (regola, _) in enumerate(_CONTRARI) if regola.search(t[:160]))


@dataclass
class Indice:
    """Parole di un prezzario intero in memoria: un elenco di centinaia di righe non fa centinaia di ricerche nel database."""

    ids: list[int] = field(default_factory=list)
    um: list[str] = field(default_factory=list)
    lunghezze: list[int] = field(default_factory=list)
    nature: list[int] = field(default_factory=list)
    inizi: list[set[str]] = field(default_factory=list)  # parole con cui comincia la voce: dicono che cos'è
    dove: dict[str, array] = field(default_factory=dict)
    per_chiave: dict[str, int | None] = field(default_factory=dict)  # None: chiave di più voci

    def cerca(self, testo_: str, um: str = "", quante: int = 5) -> list[tuple[int, float, bool]]:
        """(id, parte delle parole trovata da 0 a 1, unità di misura compatibile), dalla più adatta."""
        parole = list(dict.fromkeys(_parole(testo_)))[:60]
        n = len(self.ids)
        pesi = {p: math.log(1 + n / (1 + len(self.dove.get(p, ())))) for p in parole}
        totale = sum(pesi.values())
        if not totale:
            return []
        punti: dict[int, float] = {}
        for p, peso in pesi.items():
            for i in self.dove.get(p, ()):
                punti[i] = punti.get(i, 0.0) + peso
        cercata = L.um_confronto(um) if um else ""

        natura = _natura(testo_)

        def punteggio(i: int) -> float:
            diversa = natura ^ self.nature[i]
            return max(punti[i] / totale - sum(p for b, (_, p) in enumerate(_CONTRARI) if diversa >> b & 1), 0.0)

        def ordine(i: int) -> tuple:
            stessa = not cercata or self.um[i] == cercata
            inizio = sum(pesi[p] for p in self.inizi[i] if p in pesi) / totale
            return (-punteggio(i) - 0.2 * inizio - (0.15 if cercata and stessa else 0), self.lunghezze[i], i)

        migliori = sorted(punti, key=ordine)[:quante]
        return [(self.ids[i], punteggio(i), not cercata or self.um[i] == cercata) for i in migliori]


def indicizza(righe: Iterable[Any]) -> Indice:
    """`righe`: oggetti con id, codice, chiave, descrizione, capitolo e um."""
    x = Indice()
    for i, r in enumerate(righe):
        x.ids.append(r.id)
        x.um.append(L.um_confronto(r.um))
        parole = set(_parole(f"{r.descrizione} {r.capitolo or ''}"))
        x.lunghezze.append(len(parole))
        x.nature.append(_natura(r.descrizione))
        x.inizi.append({sys.intern(p) for p in _parole(r.descrizione[:90])})
        for p in parole:
            x.dove.setdefault(p, array("I")).append(i)
        x.per_chiave[r.chiave] = None if r.chiave in x.per_chiave else r.id
    return x


@dataclass
class Proposta:
    lavorazione: Lavorazione
    esito: str
    candidati: list[tuple[int, float, bool]] = field(default_factory=list)


def abbina(righe: list[Lavorazione], indice: Indice) -> list[Proposta]:
    """Le voci candidate di ogni lavorazione. Sono proposte: la scelta è sempre dell'utente."""
    out = []
    for r in righe:
        trovata = indice.per_chiave.get(L.chiave(r.codice)) if r.codice else None
        candidati = indice.cerca(r.ricerca or r.descrizione, r.um)
        if trovata is not None:
            um = indice.um[indice.ids.index(trovata)]
            compatibile = not r.um or um == L.um_confronto(r.um)
            candidati = [(trovata, 1.0, compatibile), *(c for c in candidati if c[0] != trovata)][:5]
            esito = CODICE if compatibile else DUBBIA
        elif not candidati:
            esito = NESSUNA
        else:
            esito = PROBABILE if candidati[0][1] >= SOGLIA and candidati[0][2] else DUBBIA
        out.append(Proposta(r, esito, candidati))
    return out


# --------------------------------------------------------------------------- scomposizione di un intervento (modello linguistico)

SCHEMA = {"type": "object", "properties": {"lavorazioni": {"type": "array", "maxItems": MAX_LAVORAZIONI, "items": {
    "type": "object", "properties": {"lavorazione": {"type": "string"}, "ricerca": {"type": "string"}, "um": {"type": "string"}, "categoria": {"type": "string"}},
    "required": ["lavorazione", "ricerca", "um", "categoria"]}}}, "required": ["lavorazioni"]}  # fmt: skip


async def scomponi(llm: Any, intervento: str, prompt: Callable[..., str]) -> list[Lavorazione]:
    """Le lavorazioni di un intervento descritto a parole. Il modello dà solo nomi e parole da cercare: codici, prezzi e quantità
    che scrivesse non si leggono."""
    dati = await llm.dati_json(prompt("computo_sistema"), prompt("computo_utente", massimo=str(MAX_LAVORAZIONI), intervento=intervento), SCHEMA, interattiva=True)
    out: list[Lavorazione] = []
    viste = set()
    for x in dati.get("lavorazioni") if isinstance(dati.get("lavorazioni"), list) else []:
        if not isinstance(x, dict):
            continue
        t = {k: " ".join(str(x.get(k) or "").split()) for k in ("lavorazione", "ricerca", "um", "categoria")}
        if not t["lavorazione"] or t["lavorazione"].casefold() in viste:
            continue
        viste.add(t["lavorazione"].casefold())
        out.append(Lavorazione(t["lavorazione"][:500], um=t["um"][:30], categoria=t["categoria"][:255], ricerca=t["ricerca"][:300]))
    return out[:MAX_LAVORAZIONI]
