"""Passaggio di un computo a un altro prezzario: piano dei prezzi nuovi e voci di una bozza NUOVA. Funzioni pure; l'originale non cambia.

Quantità e misure restano quelle del computo. Una voce prende il prezzo nuovo da sola solo se ha lo stesso codice (o la stessa `chiave`:
codice senza Regione e anno), la stessa unità e un testo che parla della stessa lavorazione. Tutto il resto lo decide l'utente:
- unità diversa, testo lontano, codice di un'altra Regione, voce simile trovata dalle parole: proposta da accettare, poi «da verificare»;
- voce non trovata: resta con il prezzo vecchio come «nuovo prezzo», «da verificare».
Una bozza ha un prezzario solo: di un file con più prezzari passano le voci che il prezzario scelto contiene, e si dice quante per edizione.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from common.contabilita import classificazione as C
from common.contabilita import computo_bozza as B
from common.contabilita import prezzari_lettura as L
from common.contabilita import prezzari_xpwe as E
from common.contabilita import sal as S
from common.contabilita.numeri import CENT, ZERO, euro, somma, testo
from common.contabilita.prezzari import Indice
from common.contabilita.verifica_prezzi import _edizione, testi_lontani
from common.contabilita.xpwe import DocumentoXpwe, RigaMisura, VoceComputo, VoceElenco

CODICE, CHIAVE, PAROLE, SCELTA, NESSUNO = "codice", "chiave", "descrizione", "scelta", "nessuno"
METODI = {CODICE: "Stesso codice", CHIAVE: "Stesso codice, altra edizione", PAROLE: "Descrizione simile", SCELTA: "Scelta da te", NESSUNO: "Non trovata"}
APPLICATA, DA_DECIDERE, VECCHIO = "applicata", "da_decidere", "vecchio"
STATI = {APPLICATA: "Prezzo nuovo", DA_DECIDERE: "Da decidere", VECCHIO: "Resta il prezzo vecchio"}
SOGLIA = B.SOGLIA
LASCIA = 0  # nelle scelte: resta il prezzo vecchio
NOTA_PERCENTO = "È una percentuale di altri importi, che con i prezzi nuovi cambiano: ricalcola la quantità"


@dataclass
class Riga:
    chiave: str  # classificazione.chiave_articolo
    voce: VoceElenco
    metodo: str = NESSUNO
    stato: str = VECCHIO
    trovata: Any | None = None  # voce del prezzario: applicata o proposta
    candidati: list[tuple[Any, float, bool]] = field(default_factory=list)  # (voce, somiglianza, stessa unità)
    motivo: str = ""  # perché è da decidere o da verificare
    verificare: bool = False
    importo: Decimal = ZERO
    importo_nuovo: Decimal = ZERO
    voci: list[int] = field(default_factory=list)

    @property
    def differenza(self) -> Decimal:
        return self.importo_nuovo - self.importo


@dataclass
class Piano:
    righe: list[Riga]
    totale: Decimal
    totale_nuovo: Decimal
    categorie: list[dict[str, Any]]
    edizioni: list[tuple[str, int]]
    avvisi: list[str] = field(default_factory=list)


def _um_diversa(a: str | None, b: str | None) -> bool:
    return L.um_confronto(a) != L.um_confronto(b)


def da_cercare(doc: DocumentoXpwe, indice: Indice) -> list[VoceElenco]:
    """Gli articoli usati che non hanno un abbinamento sicuro per codice: per loro si cercano le parole."""
    usati = {v.voce_id for v in doc.voci}
    return [e for e in doc.elenco if e.id in usati and _per_codice(e, indice)[1]]


def _per_codice(e: VoceElenco, indice: Indice) -> tuple[Any | None, str, str]:
    """(voce, motivo per cui serve una decisione, metodo)."""
    t = indice.trova(e.codice) if e.codice.strip() else None
    if t is None:
        return None, "Il codice non è nel prezzario scelto", NESSUNO
    metodo = CODICE if t.codice.strip().casefold() == e.codice.strip().casefold() else CHIAVE
    if t.prezzo is None:
        return t, "Nel prezzario scelto la voce non ha prezzo", metodo
    if _um_diversa(e.um, t.um):
        return t, f"Unità diversa: {e.um or 'nessuna'} nel computo, {t.um or 'nessuna'} nel prezzario", metodo
    if testi_lontani(e.testo, t.descrizione):
        return t, "Stesso codice ma la descrizione parla d'altro", metodo
    a, b = (_edizione(x).rstrip("0123456789_-") for x in (e.codice, t.codice))
    if metodo == CHIAVE and a and b and a != b:
        return t, f"Il codice è di un altro prezzario ({_edizione(e.codice)})", metodo
    return t, "", metodo


def pianifica(doc: DocumentoXpwe, indice: Indice, simili: Mapping[int, list[tuple[Any, float, bool]]] | None = None,
              scelte: Mapping[str, Any] | None = None, soglia: float = SOGLIA) -> Piano:  # fmt: skip
    """`simili`: {id dell'articolo: [(voce, somiglianza, stessa unità)]} dalla ricerca per parole. `scelte`: {chiave: voce del prezzario
    accettata o LASCIA}. Senza scelta le proposte non cambiano nessun prezzo."""
    simili, scelte = simili or {}, scelte or {}
    righe: dict[int, Riga] = {}
    quantita: dict[int, list[Decimal | None]] = {}
    orfane = []
    for v in doc.voci:
        e = doc.voce_elenco(v.voce_id)
        if e is None:
            orfane.append(v.numero)
            continue
        r = righe.get(e.id)
        if r is None:
            r = righe[e.id] = Riga(C.chiave_articolo(doc, v), e)
        r.voci.append(v.numero)
        r.importo += doc.importo(v) or ZERO
        quantita.setdefault(e.id, []).append(doc.quantita(v))
    for r in righe.values():
        _decidi(r, indice, simili.get(r.voce.id, []), scelte, soglia)
        t = r.trovata if r.stato == APPLICATA else None
        r.importo_nuovo = r.importo if t is None else E._importi(doc, quantita[r.voce.id], t.um or "", t.prezzo) or ZERO
    elenco = sorted(righe.values(), key=lambda r: ({DA_DECIDERE: 0, VECCHIO: 1, APPLICATA: 2}[r.stato], -abs(r.differenza or r.importo)))
    p = Piano(elenco, doc.totale(), somma(r.importo_nuovo for r in elenco), _categorie(doc, righe), _edizioni(doc, righe))
    if orfane:
        p.avvisi.append(f"Voci senza articolo nel file, che la bozza porta senza prezzo: n. {', '.join(map(str, orfane[:10]))}")
    if len(p.edizioni) > 1:
        p.avvisi.append("Il computo usa più prezzari: " + ", ".join(f"{k or 'codici senza edizione'} ({n} articoli)" for k, n in p.edizioni)
                        + ". Una bozza ne ha uno solo: gli articoli che il prezzario scelto non contiene restano con il loro prezzo, come nuovi prezzi")  # fmt: skip
    if doc.wbs or any(v.wbs for v in doc.voci):
        p.avvisi.append("Le WBS del file non passano nella bozza")
    return p


def _decidi(r: Riga, indice: Indice, simili: list[tuple[Any, float, bool]], scelte: Mapping[str, Any], soglia: float) -> None:
    t, motivo, r.metodo = _per_codice(r.voce, indice)
    # una voce senza prezzo non si può applicare: non si propone
    r.candidati = [c for c in ([(t, 1.0, not _um_diversa(r.voce.um, t.um))] if t is not None and motivo and t.prezzo is not None else []) + [
        x for x in simili if (t is None or x[0].id != t.id) and x[0].prezzo is not None and x[1] >= soglia]][:5]  # fmt: skip
    scelta = scelte.get(r.chiave)
    if scelta is not None and scelta != LASCIA and scelta.prezzo is not None:
        uguale = t is not None and scelta.id == t.id
        r.trovata, r.stato = scelta, APPLICATA
        r.metodo = r.metodo if uguale else SCELTA
        r.motivo = motivo if uguale and motivo else "" if uguale else f"Era {r.voce.codice or 'senza codice'}: voce scelta al posto di «{r.voce.testo[:120]}»"
        if _um_diversa(r.voce.um, scelta.um):
            r.motivo = f"Unità cambiata da {r.voce.um or 'nessuna'} a {scelta.um or 'nessuna'}: controlla la quantità"
        r.verificare = bool(r.motivo)
    elif t is not None and not motivo and scelta != LASCIA:
        r.trovata, r.stato = t, APPLICATA
    else:
        r.motivo = motivo or "Prezzo vecchio lasciato per tua scelta"
        r.verificare = True
        r.stato = VECCHIO if scelta == LASCIA or not r.candidati else DA_DECIDERE
        if r.candidati:
            r.trovata = r.candidati[0][0]
            r.metodo = r.metodo if t is not None and r.trovata.id == t.id else PAROLE
    if r.stato == APPLICATA and r.voce.um.strip() == "%":
        r.motivo, r.verificare = "; ".join(x for x in (r.motivo, NOTA_PERCENTO) if x), True


def _categorie(doc: DocumentoXpwe, righe: dict[int, Riga]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for v in doc.voci:
        r = righe.get(v.voce_id)
        x = out.setdefault(S.percorso(v.categorie), {"nome": S.percorso(v.categorie), "prima": ZERO, "dopo": ZERO})
        x["prima"] += doc.importo(v) or ZERO
        if r is not None:
            t = r.trovata if r.stato == APPLICATA else None
            x["dopo"] += (doc.importo(v) if t is None else E._importi(doc, [doc.quantita(v)], t.um or "", t.prezzo)) or ZERO
    for x in out.values():
        x["differenza"] = x["dopo"] - x["prima"]
    return list(out.values())


def _edizioni(doc: DocumentoXpwe, righe: dict[int, Riga]) -> list[tuple[str, int]]:
    return Counter(_edizione(r.voce.codice) for r in righe.values()).most_common()


# --------------------------------------------------------------------------- la bozza


def _testo_fattore(m: RigaMisura, nome: str) -> str:
    v, t = getattr(m, nome), getattr(m, f"{nome}_testo")
    if v is None:
        return ""
    return t if t and len(t) <= 200 else format(v, "f")


def _misura(doc: DocumentoXpwe, m: RigaMisura, propria: dict[str, Any] | None) -> dict[str, Any]:
    if propria is not None:  # viene da una bozza: com'è, con la sua origine
        return dict(propria)
    out = {k: t for k in B.FATTORI if (t := _testo_fattore(m, k))}
    descrizione = m.descrizione
    if m.parziale:
        return {"descrizione": f"{descrizione or 'Parziale'}: {euro(m.quantita)} (non si somma)"[:500]}
    if m.vedi_voce is not None:
        x = doc.voce_computo(m.vedi_voce)
        q = doc.quantita(x) if x is not None else None
        if q is None or x is None:
            out = {"parti": format(m.quantita, "f")} if m.quantita is not None else {}
        else:
            parti = f"{format(q, 'f')}*({out['parti']})" if "parti" in out else format(q, "f")
            out["parti"] = parti if len(parti) <= 200 else format(q * m.parti, "f")
        descrizione = f"{descrizione} (vedi voce n. {x.numero if x is not None else '?'})".strip()
    elif not m.fattori and m.quantita:  # quantità scritta nel file senza fattori leggibili
        out = {"parti": format(abs(m.quantita), "f")}
    if descrizione:
        out["descrizione"] = descrizione[:500]
    if m.segno < 0:
        out["detrazione"] = True
        if m.vedi_voce is not None and "parti" in out:
            out["parti"] = out["parti"].lstrip("-")
    return out


def _misure(doc: DocumentoXpwe, v: VoceComputo, propria: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str | None, str]:
    """(righe, quantità senza misure, avviso). La quantità della bozza deve essere quella del computo: se le righe non la danno, si dice."""
    q = doc.quantita(v)
    if propria is not None:
        return [dict(m) for m in propria.get("misure") or []], propria.get("quantita"), ""
    righe = [_misura(doc, m, None) for m in v.misure]
    if not righe:
        return [], testo(q), ""
    prova = B.documento({"voci": [{"descrizione": "x", "misure": righe}]})
    ottenuta = prova.quantita(prova.voci[0]) or ZERO
    if q is None or ottenuta == q:
        return righe, None, ""
    scarto = q - ottenuta
    if scarto == scarto.quantize(CENT):
        righe.append({"descrizione": "Differenza fra la quantità scritta nel file e le misure", "parti": format(abs(scarto), "f"), **({"detrazione": True} if scarto < 0 else {})})
        return righe, None, "La quantità scritta nel file non è la somma delle misure: la differenza è in una riga a parte"
    return [], testo(q), "Le misure del file hanno più di due decimali e non danno la stessa quantità: c'è solo la quantità"


def voci_bozza(doc: DocumentoXpwe, piano: Piano, codici_presenti: set[str], origine: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Le voci di `contab_bozze.dati`. `codici_presenti`: codici del prezzario nuovo (minuscoli) fra quelli che restano come nuovi prezzi: un
    nuovo prezzo non può avere il codice di una voce del prezzario. `origine`: le voci della bozza di partenza, nello stesso ordine."""
    if len(doc.voci) > B.MAX_VOCI:
        raise B.BozzaNonValida(f"Il computo ha {len(doc.voci)} voci: una bozza ne tiene al massimo {B.MAX_VOCI}. Dividilo per categorie")
    righe = {r.voce.id: r for r in piano.righe}
    out = []
    for n, v in enumerate(doc.voci):
        propria = origine[n] if origine else None
        r, e = righe.get(v.voce_id), doc.voce_elenco(v.voce_id)
        misure, q, avviso = _misure(doc, v, propria)
        if len(misure) > B.MAX_MISURE:
            raise B.BozzaNonValida(f"La voce {v.numero} ha più di {B.MAX_MISURE} righe di misura")
        x: dict[str, Any] = {k: y for k, y in (propria or {}).items() if k not in ("voce_id", "codice", "descrizione", "descrizione_ridotta", "um", "prezzo", "incidenze", "capitolo")}
        x |= {"categoria": S.percorso(v.categorie)[:255] or None, "sicurezza": doc.di_sicurezza(v), "quantita": q, "misure": misure}
        motivi = [t for t in ((propria or {}).get("motivo") if (propria or {}).get("da_verificare") else None, r.motivo if r and r.verificare else None, avviso) if t]
        x["da_verificare"] = bool(motivi) or bool((propria or {}).get("da_verificare")) or r is None
        x["motivo"] = "; ".join(motivi)[:500] or None
        if r is not None and r.stato == APPLICATA:
            t = r.trovata
            x |= {"voce_id": t.id, "codice": t.codice, "descrizione": t.descrizione, "descrizione_ridotta": t.descrizione_ridotta, "um": t.um, "prezzo": testo(t.prezzo),
                  "incidenze": {k: testo(getattr(t, k)) for k in L.INCIDENZE}, "capitolo": t.capitolo}  # fmt: skip
        elif e is None:
            x |= {"voce_id": None, "codice": "", "descrizione": "Voce che non è nell'elenco prezzi del file", "um": "", "prezzo": None, "motivo": "Nel file manca l'articolo di questa voce"}
        else:
            codice = e.codice.strip()
            if codice.casefold() in codici_presenti:
                codice = f"NP.{codice}"[:80]
            x |= {"voce_id": None, "codice": codice, "descrizione": e.testo or "Senza descrizione", "um": e.um, "prezzo": testo(e.prezzo),
                  "incidenze": {k: testo(getattr(e, k)) for k in L.INCIDENZE}, "capitolo": S.percorso(e.capitolo) or None}  # fmt: skip
        out.append(x)
    return out


def verifica_bozza(doc: DocumentoXpwe, piano: Piano, voci: list[dict[str, Any]]) -> DocumentoXpwe:
    """La bozza riletta con i conti di sempre: stesse quantità del computo e totale dell'anteprima, altrimenti non si crea."""
    nuovo = B.documento({"voci": voci})
    for v, w in zip(doc.voci, nuovo.voci, strict=True):
        if (doc.quantita(v) or ZERO) != (nuovo.quantita(w) or ZERO):
            raise B.BozzaNonValida(f"Voce {v.numero}: la quantità nella bozza sarebbe {nuovo.quantita(w)} e non {doc.quantita(v)}")
    if nuovo.totale() != piano.totale_nuovo:
        raise B.BozzaNonValida(f"Il totale della bozza sarebbe {euro(nuovo.totale())} e non {euro(piano.totale_nuovo)}")
    return nuovo


def chiavi_nuove(doc: DocumentoXpwe, nuovo: DocumentoXpwe) -> dict[str, str]:
    """{chiave dell'articolo di prima: chiave nella bozza}: TOL e categorie SOA già confermate seguono la voce."""
    return {C.chiave_articolo(doc, v): C.chiave_articolo(nuovo, w) for v, w in zip(doc.voci, nuovo.voci, strict=True)}
