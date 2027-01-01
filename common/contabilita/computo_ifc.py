"""Computo dal modello IFC (31/12/2026, progettazione/aura_computi_ifc_chat.md): regole dell'ente che scelgono gli elementi e la quantità.

Una regola: filtri di Esplora (common/bim/esplora.py) + voce di prezzario + misura (una quantità scritta nel modello o il conteggio, con
fattore, percentuale e detrazione) + raggruppamento (un rigo per elemento, per piano o per tipo).

Le quantità sono SOLO quelle scritte nel modello (Qto), lette dall'indice, mai calcolate dalla geometria: chi non ce l'ha si elenca e non
vale zero. La grandezza (lunghezza, area, volume, peso, conteggio) viene dal nome standard della quantità o la dichiara chi scrive la regola,
e deve portare all'unità della voce, altrimenti la regola si ferma. Funzioni pure, sincrone: dall'API in un thread."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Any

from common.bim import classi as K
from common.bim import esplora as X
from common.contabilita import computo_bozza as B
from common.contabilita import computo_origini as O
from common.contabilita.numeri import ZERO, cent, somma, testo
from common.contabilita.prezzari_lettura import um_confronto
from common.contabilita.xpwe import formula

LUNGHEZZA, AREA, VOLUME, PESO, CONTEGGIO = "lunghezza", "area", "volume", "peso", "conteggio"
GRANDEZZE = {LUNGHEZZA: "Lunghezza (m)", AREA: "Superficie (m²)", VOLUME: "Volume (m³)", PESO: "Peso (kg)", CONTEGGIO: "Numero di elementi"}
QUANTITA = "quantita"
TIPI_MISURA = {QUANTITA: "Una quantità scritta nel modello", CONTEGGIO: "Il numero di elementi"}
RAGGRUPPA = {"elemento": "Un rigo per elemento", "piano": "Un rigo per piano", "tipo": "Un rigo per tipo"}
# unità della voce (prezzari_lettura.um_confronto) -> (grandezza, quante unità della voce fanno 1 m, m², m³ o kg)
UNITA_VOCE = {"m": (LUNGHEZZA, "1"), "km": (LUNGHEZZA, "0.001"), "dm": (LUNGHEZZA, "10"), "cm": (LUNGHEZZA, "100"), "m2": (AREA, "1"), "dm2": (AREA, "100"),
              "cm2": (AREA, "10000"), "ha": (AREA, "0.0001"), "m3": (VOLUME, "1"), "dm3": (VOLUME, "1000"), "l": (VOLUME, "1000"), "kg": (PESO, "1"),
              "q": (PESO, "0.01"), "t": (PESO, "0.001"), "cadauno": (CONTEGGIO, "1")}  # fmt: skip
# unità del fattore -> passaggi da una grandezza all'altra
FATTORI = {
    "": {g: g for g in GRANDEZZE}, "m": {LUNGHEZZA: AREA, AREA: VOLUME}, "m²": {LUNGHEZZA: VOLUME}, "m²/m³": {VOLUME: AREA},
    "kg/m": {LUNGHEZZA: PESO}, "kg/m²": {AREA: PESO}, "kg/m³": {VOLUME: PESO}, "m/cad": {CONTEGGIO: LUNGHEZZA}, "m²/cad": {CONTEGGIO: AREA},
    "m³/cad": {CONTEGGIO: VOLUME}, "kg/cad": {CONTEGGIO: PESO}, "cad/m": {LUNGHEZZA: CONTEGGIO}, "cad/m²": {AREA: CONTEGGIO}, "cad/m³": {VOLUME: CONTEGGIO},
}  # fmt: skip
MAX_ELEMENTI = O.MAX_ELEMENTI  # presi da una regola
MOSTRATI = 200  # elementi di un elenco nell'anteprima
_MODI = {"q_length": LUNGHEZZA, "q_area": AREA, "q_volume": VOLUME, "q_weight": PESO, "q_count": CONTEGGIO}
_NOMI = ((AREA, r"area|superfic|surface"), (VOLUME, r"volum"), (PESO, r"weight|peso|mass"), (CONTEGGIO, r"count|numero|\bn\b"),
         (LUNGHEZZA, r"length|width|height|depth|perimet|thickness|lunghezz|larghezz|altezz|profondit|spessor|sviluppo"))  # fmt: skip
_UNITA_IFC = {LUNGHEZZA: "LENGTHUNIT", AREA: "AREAUNIT", VOLUME: "VOLUMEUNIT", PESO: "MASSUNIT"}


class RegolaNonValida(ValueError):
    """Messaggio per l'utente."""


@lru_cache(maxsize=1)
def _standard() -> dict[str, frozenset[str]]:
    """{nome della quantità: grandezze che ha negli insiemi Qto dello schema IFC}."""
    out: dict[str, set[str]] = {}
    for v in K.VERSIONI_IFC:
        for nome, s in K.schema_ifc(v)["pset"].items():
            if nome.startswith("Qto_"):
                for p in s["proprieta"]:
                    if g := _MODI.get(p.get("modo", "")):
                        out.setdefault(p["nome"].casefold(), set()).add(g)
    # lo schema ha qualche svista (un volume dichiarato come conteggio): fra le due vale la misura
    return {k: frozenset(v - {CONTEGGIO} if len(v) > 1 else v) for k, v in out.items()}


def grandezza_campo(campo: str) -> tuple[str | None, bool]:
    """(grandezza, certa) di una quantità dal suo nome: certa se è un nome dello schema IFC, altrimenti è una proposta."""
    nome = campo.rsplit(".", 1)[-1].strip()
    if len(s := _standard().get(nome.casefold(), frozenset())) == 1:
        return next(iter(s)), True
    return next((g for g, regola in _NOMI if re.search(regola, nome, re.IGNORECASE)), None), False


@dataclass
class Regola:
    id: str
    nome: str
    filtri: list[dict[str, Any]]
    misura: dict[str, Any]
    modo: str = "tutti"
    raggruppa: str = "elemento"
    categoria: str | None = None

    @classmethod
    def da(cls, d: dict[str, Any]) -> Regola:
        return cls(str(d["id"]), d["nome"], d.get("filtri") or [], d.get("misura") or {}, d.get("modo") or "tutti", d.get("raggruppa") or "elemento", d.get("categoria"))

    def definizione(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("id", "nome", "filtri", "misura", "modo", "raggruppa", "categoria")}


def _numero(v: Any, che: str, vuoto: str) -> Decimal:
    try:
        n = formula(str(v if v not in (None, "") else vuoto))
    except ValueError as e:
        raise RegolaNonValida(f"{che}: {e}") from e
    if n is None or n <= 0:
        raise RegolaNonValida(f"{che}: serve un numero maggiore di zero")
    return n


@dataclass
class Conto:
    """La misura di una regola, controllata."""

    campo: str | None
    grandezza: str  # degli elementi, prima del fattore
    risultato: str  # dopo il fattore
    fattore: Decimal
    percentuale: Decimal
    detrazione: bool
    avvisi: list[str] = field(default_factory=list)

    def scala(self, um: str | None) -> Decimal:
        """Quante unità della voce fanno un'unità del risultato. RegolaNonValida se non sono la stessa grandezza."""
        u = UNITA_VOCE.get(um_confronto(um))
        if u is None:
            raise RegolaNonValida(f"La voce si misura in «{um or 'nessuna unità'}»: AURA non sa ricavarla da una quantità del modello. Inserisci la misura a mano")
        if u[0] != self.risultato:
            raise RegolaNonValida(f"La voce si misura in {um}, la regola dà {GRANDEZZE[self.risultato].lower()}: scegli un'altra quantità o un fattore con la sua unità")
        return Decimal(u[1])


def controlla(r: Regola) -> Conto:
    """RegolaNonValida se la regola non si può calcolare."""
    X.filtro(r.filtri, r.modo)  # RicercaNonValida se un filtro è sbagliato
    if not r.filtri:
        raise RegolaNonValida("Aggiungi almeno un filtro: una regola senza filtri prende tutto il modello")
    if r.raggruppa not in RAGGRUPPA:
        raise RegolaNonValida("Raggruppamento sconosciuto")
    m, avvisi = r.misura, []
    tipo = m.get("tipo") or QUANTITA
    if tipo not in TIPI_MISURA:
        raise RegolaNonValida("Tipo di misura sconosciuto")
    if tipo == CONTEGGIO:
        campo, grandezza = None, CONTEGGIO
    else:
        campo = str(m.get("campo") or "").strip().removeprefix("quantita.")
        if not campo:
            raise RegolaNonValida("Scegli la quantità del modello da usare")
        proposta, certa = grandezza_campo(campo)
        scelta = m.get("grandezza") or None
        if scelta is not None and scelta not in GRANDEZZE:
            raise RegolaNonValida("Grandezza sconosciuta")
        if certa and scelta and scelta != proposta:
            raise RegolaNonValida(f"«{campo}» nello standard IFC è {GRANDEZZE[proposta].lower()}, non {GRANDEZZE[scelta].lower()}")
        grandezza = scelta or proposta
        if grandezza is None:
            raise RegolaNonValida(f"«{campo}» non è un nome standard: indica se è una lunghezza, una superficie, un volume, un peso o un numero")
        if not certa:
            avvisi.append(f"«{campo}» non è un nome standard IFC: AURA la legge come {GRANDEZZE[grandezza].lower()}")
    um = str(m.get("fattore_um") or "").strip()
    if um not in FATTORI:
        raise RegolaNonValida(f"Unità del fattore sconosciuta: {um}")
    if (risultato := FATTORI[um].get(grandezza)) is None:
        raise RegolaNonValida(f"Un fattore in {um} non si applica a {GRANDEZZE[grandezza].lower()}")
    percentuale = _numero(m.get("percentuale"), "Percentuale", "100")
    if percentuale > 1000:
        raise RegolaNonValida("Percentuale: al massimo 1000")
    if um and m.get("fattore") in (None, ""):
        raise RegolaNonValida(f"Scrivi il valore del fattore in {um}")
    return Conto(campo, grandezza, risultato, _numero(m.get("fattore"), "Fattore", "1"), percentuale, bool(m.get("detrazione")), avvisi)


# --------------------------------------------------------------------------- elementi e quantità


@dataclass
class Preso:
    guid: str
    nome: str
    classe: str
    piano: str
    tipo: str
    quantita: Decimal


@dataclass
class Esito:
    regola: Regola
    conto: Conto | None = None
    errore: str | None = None
    presi: list[Preso] = field(default_factory=list)
    senza: list[dict[str, Any]] = field(default_factory=list)  # elementi che i filtri prendono ma che non si possono misurare
    sospetti: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Lettura:
    esiti: dict[str, Esito]
    classi: dict[str, dict[str, int]]
    liberi: dict[str, list[str]]  # classe -> primi GUID che nessuna regola prende
    unita: dict[str, Any]


def _decimale(v: Any) -> Decimal | None:
    if isinstance(v, str):
        v = v.strip().replace(",", ".")
    if isinstance(v, bool) or v is None:
        return None
    try:
        n = Decimal(str(v))
    except ArithmeticError:
        return None
    return n if n.is_finite() else None


def _quantita(e: dict[str, Any], campo: str) -> tuple[Decimal | None, str]:
    """(quantità, motivo se non c'è). Lo stesso nome in due insiemi con valori diversi non si sceglie da solo."""
    trovati = X.valori(e, f"quantita.{campo}", {})
    if "." not in campo:  # l'indice tiene il secondo insieme come «Insieme.nome»
        trovati = trovati + [v for k, v in (e.get("quantita") or {}).items() if k.endswith(f".{campo}") and not isinstance(v, dict)]
    if not trovati:
        return None, f"manca la quantità «{campo}»"
    numeri = {n for v in trovati if (n := _decimale(v)) is not None}
    if not numeri:
        return None, f"«{campo}» non è un numero"
    if len(numeri) > 1:
        return None, f"«{campo}» ha più valori ({', '.join(str(n).replace('.', ',') for n in sorted(numeri))}): scegli un'altra quantità"
    n = numeri.pop()
    return (n, "") if n > 0 else (None, f"«{campo}» nel modello vale {str(n).replace('.', ',')}")


def _sospetto(e: dict[str, Any], grandezza: str, q: Decimal) -> str | None:
    """Una quantità lontanissima dalla geometria di solito ha l'unità sbagliata nel modello. È un avviso, non un calcolo."""
    g, box = e.get("geometria") or {}, e.get("box")
    if grandezza == VOLUME:
        v = g.get("volume")
        largo, stretto = v, v
    elif grandezza == AREA:
        largo, stretto = g.get("area"), None
    elif grandezza == LUNGHEZZA and box:
        largo, stretto = 2 * sum(abs(box[k + 3] - box[k]) for k in range(3)), None
    else:
        return None
    if largo and math.isfinite(largo) and float(q) > 20 * largo or stretto and float(q) < stretto / 20:
        return f"{scrivi_numero(q)} è molto lontano dalle dimensioni dell'elemento: controlla l'unità nel modello"
    return None


def leggi(regole: list[Regola], elementi: Iterable[tuple[dict, dict]]) -> Lettura:
    """Una passata sull'indice per tutte le regole. Una regola sbagliata ha `errore` e non ferma le altre."""
    esiti: dict[str, Esito] = {}
    prove = []
    for r in regole:
        x = esiti[r.id] = Esito(r)
        try:
            x.conto = controlla(r)
            prove.append((x, X.filtro(r.filtri, r.modo)))
        except (RegolaNonValida, X.RicercaNonValida) as e:
            x.errore = str(e)
    classi: dict[str, dict[str, int]] = {}
    liberi: dict[str, list[str]] = {}
    visti: set[str] = set()
    piani, di, unita = {}, None, {}
    ignote: set[str] = set()  # quantità scartate dall'indice: unità propria non riconosciuta
    for testata, e in elementi:
        if di is not testata:
            piani, di = X._piani(testata), testata
            unita = testata.get("unita") or unita
            ignote |= set(testata.get("quantita_unita_ignota") or ())
        classe = K.nome_ifc(e.get("classe")) or str(e.get("classe") or "?")
        c = classi.setdefault(classe, {"totale": 0, "presi": 0})
        c["totale"] += 1
        guid, preso = e.get("guid"), False
        doppio = guid in visti
        if guid:
            visti.add(guid)
        chi = None
        for x, prova in prove:
            if not prova(e, piani):
                continue
            preso = True
            if chi is None:
                piano = next(iter(X.valori(e, "piano", piani)), None)
                chi = {"guid": guid, "nome": str(e.get("nome") or classe)[:200], "classe": classe, "piano": str(piano or ""), "tipo": str(e.get("tipo") or "")[:200]}
            q, motivo = (Decimal(1), "") if x.conto.campo is None else _quantita(e, x.conto.campo)
            if not guid:
                q, motivo = None, "l'elemento non ha il GUID"
            elif doppio:
                q, motivo = None, "il GUID è di un altro elemento già letto: il modello è da correggere"
            if q is None:
                x.senza.append(chi | {"motivo": motivo})
                continue
            if len(x.presi) >= MAX_ELEMENTI:
                x.errore = f"La regola prende più di {MAX_ELEMENTI} elementi: aggiungi un filtro (per esempio il piano)"
                continue
            if x.conto.campo and (s := _sospetto(e, x.conto.grandezza, q)):
                x.sospetti.append(chi | {"motivo": s})
            x.presi.append(Preso(quantita=q, **chi))
        if preso:
            c["presi"] += 1
        elif guid and len(elenco := liberi.setdefault(classe, [])) < MOSTRATI:
            elenco.append(guid)
    for x, _ in prove:
        if x.conto.campo and x.conto.campo.rsplit(".", 1)[-1] in ignote:
            x.conto.avvisi.append(f"Nel modello «{x.conto.campo}» ha, per qualche elemento, un'unità che AURA non sa leggere: quegli elementi risultano senza quantità")
        if x.conto.campo and x.presi and (nome := _UNITA_IFC.get(x.conto.grandezza)) and not (unita.get(nome) or {}).get("fattore_si"):
            x.conto.avvisi.append(f"Il modello non dichiara l'unità per {GRANDEZZE[x.conto.grandezza].lower()}: i valori si prendono come sono scritti")
    return Lettura(esiti, dict(sorted(classi.items())), liberi, unita)


def scrivi_numero(n: Decimal) -> str:
    """Con la virgola, tre decimali (sei sotto 0,1: un volume piccolo non diventa zero), senza zeri in coda."""
    t = format(n.quantize(Decimal("0.000001") if abs(n) < Decimal("0.1") else Decimal("0.001"), ROUND_HALF_UP), "f")
    return (t.rstrip("0").rstrip(".") if "." in t else t).replace(".", ",") or "0"


def _riga(descrizione: str, q: Decimal, c: Conto, scala: Decimal) -> dict[str, Any]:
    r: dict[str, Any] = {"descrizione": descrizione[:500]}
    percento = f"{scrivi_numero(c.percentuale)}/100" if c.percentuale != 100 else None
    fattore = scrivi_numero(c.fattore) if c.fattore != 1 else None
    if c.campo is None:
        r |= {"parti": str(int(q)), "lunghezza": fattore, "larghezza": percento}
    else:
        r |= {"parti": percento, "lunghezza": scrivi_numero(q), "larghezza": fattore}
    r["altezza"] = scrivi_numero(scala) if scala != 1 else None
    if c.detrazione:
        r["detrazione"] = True
    return {k: v for k, v in r.items() if v is not None}


def attese(x: Esito, versione: str, um: str | None) -> list[O.Attesa]:
    """Le righe di misura della regola per una voce con unità `um`. RegolaNonValida se l'unità non torna."""
    if x.errore:
        raise RegolaNonValida(x.errore)
    c, r = x.conto, x.regola
    scala = c.scala(um)
    base = {"tipo": O.IFC, "versione": versione, "regola": r.id}
    if r.raggruppa == "elemento":
        if len(x.presi) > B.MAX_MISURE:
            raise RegolaNonValida(f"{len(x.presi)} elementi: con un rigo per elemento il massimo è {B.MAX_MISURE}. Raggruppa per piano o per tipo")
        return [O.Attesa(_riga(" – ".join(t for t in (p.nome, p.piano) if t), p.quantita, c, scala), base | {"guid": p.guid}) for p in x.presi]
    gruppi: dict[str, list[Preso]] = {}
    for p in x.presi:
        gruppi.setdefault(getattr(p, r.raggruppa), []).append(p)
    out = []
    for nome, presi in gruppi.items():
        titolo = f"{nome or ('Senza piano' if r.raggruppa == 'piano' else 'Senza tipo')}, {len(presi)} element{'o' if len(presi) == 1 else 'i'}"
        out.append(O.Attesa(_riga(titolo, somma(p.quantita for p in presi), c, scala),
                            base | {"guid": presi[0].guid, "gruppo": f"{r.raggruppa}:{nome}"[: O.MAX_TESTO],
                                    "elementi": {p.guid: scrivi_numero(p.quantita) for p in presi}}))  # fmt: skip
    return out


def _voce_di_prova(voce: dict[str, Any], righe: list[O.Attesa]) -> tuple[Decimal | None, Decimal | None, int]:
    """(quantità, importo, righe che si arrotondano a zero) come le calcolerà la bozza."""
    doc = B.documento({"voci": [{**voce, "misure": [a.misura for a in righe]}]})
    v = doc.voci[0]
    return doc.quantita(v), doc.importo(v), sum(1 for m in v.misure if m.quantita == 0)


def anteprima(l: Lettura, voci: dict[str, dict[str, Any] | None], versione: str, limite: int = MOSTRATI) -> dict[str, Any]:
    """`voci`: id della regola → voce del prezzario del computo (None se non c'è). `limite`: elementi di ogni elenco. Niente si salva."""
    out, prese_da = [], {}
    for x in l.esiti.values():
        voce, r = voci.get(x.regola.id), x.regola
        riga: dict[str, Any] = {"id": r.id, "nome": r.nome, "raggruppa": r.raggruppa, "elementi": len(x.presi), "righe": 0, "quantita": None, "importo": None,
                                "voce": {k: voce.get(k) for k in ("codice", "descrizione", "um", "prezzo")} if voce else None, "blocco": x.errore,
                                "avvisi": list(x.conto.avvisi) if x.conto else [], "misure": [], "detrazione": bool(x.conto and x.conto.detrazione),
                                "senza_quantita": x.senza[:limite], "n_senza_quantita": len(x.senza), "sospetti": x.sospetti[:limite], "n_sospetti": len(x.sospetti)}  # fmt: skip
        if not x.errore and voce is None:
            riga["blocco"] = "La voce di questa regola non è nel prezzario del computo: scegli la voce giusta"
        elif not x.errore:
            try:
                righe = attese(x, versione, voce.get("um"))
                q, importo, a_zero = _voce_di_prova(voce, righe) if righe else (None, None, 0)
                riga |= {"righe": len(righe), "quantita": testo(q), "importo": testo(importo),
                         "misure": [{**a.misura, "formula": O.formula_di(a.misura), "guid": a.origine["guid"], "quanti": len(a.origine.get("elementi") or [1])}
                                    for a in righe[:limite]]}  # fmt: skip
                if a_zero:
                    riga["avvisi"].append(f"{a_zero} righe si arrotondano a 0,00: raggruppa per piano o per tipo per non perderle")
                if not x.presi:
                    riga["avvisi"].append("Nessun elemento da misurare: controlla i filtri")
                for p in x.presi:
                    prese_da.setdefault((voce.get("voce_id"), riga["detrazione"], p.guid), []).append((r.nome, p.nome))
            except (RegolaNonValida, B.BozzaNonValida) as e:
                riga["blocco"] = str(e)
        out.append(riga)
    per_voce = {v["voce_id"]: v["codice"] for v in voci.values() if v}
    doppi = [{"guid": g, "nome": chi[0][1], "voce": per_voce.get(v), "regole": [n for n, _ in chi]} for (v, _, g), chi in prese_da.items() if len(chi) > 1]
    it = K.nomi_italiani()
    copertura = [{"classe": c, "nome": it.get(c) or c, "totale": n["totale"], "presi": n["presi"], "liberi": n["totale"] - n["presi"], "guid": l.liberi.get(c, [])}
                 for c, n in sorted(l.classi.items(), key=lambda kv: (kv[1]["presi"] - kv[1]["totale"], kv[0]))]  # fmt: skip
    return {"regole": out, "doppi": doppi[:limite], "n_doppi": len(doppi), "copertura": copertura,
            "elementi": sum(n["totale"] for n in l.classi.values()), "liberi": sum(c["liberi"] for c in copertura),
            "totale": testo(cent(somma(Decimal(r["importo"]) for r in out if r["importo"] is not None)) or ZERO)}  # fmt: skip


# --------------------------------------------------------------------------- applicazione e aggiornamento


def registro(dati: dict[str, Any]) -> list[dict[str, Any]]:
    """Le applicazioni di una regola: {regola, modello, versione, chiavi, definizione}."""
    return [x for x in dati.get("origini") or [] if isinstance(x, dict) and x.get("tipo") == O.IFC]


def applica(dati: dict[str, Any], l: Lettura, voci: dict[str, dict[str, Any] | None], versione: str, modello: str, versioni: set[str]) -> dict[str, Any]:
    """La bozza con le misure delle regole. `versioni`: tutte quelle dello stesso modello (una regola già applicata si aggiorna, non si
    applica due volte). Una regola bloccata ferma tutto: niente computi a metà."""
    gia = {o.get("regola") for _, _, _, o in O.con_origine(dati) if o["tipo"] == O.IFC and o.get("versione") in versioni}
    nuovo = {**dati, "voci": [dict(v) for v in dati.get("voci") or []]}
    applicate = [x for x in registro(dati) if not (x.get("modello") == modello and x.get("regola") in l.esiti)]
    altre = [x for x in dati.get("origini") or [] if not (isinstance(x, dict) and x.get("tipo") == O.IFC)]
    for x in l.esiti.values():
        nome, voce = x.regola.nome, voci.get(x.regola.id)
        if x.regola.id in gia:
            raise RegolaNonValida(f"«{nome}» è già nel computo per questo modello: usa «Aggiorna»")
        if voce is None:
            raise RegolaNonValida(f"«{nome}»: la voce non è nel prezzario del computo")
        try:
            righe = attese(x, versione, voce.get("um"))
        except RegolaNonValida as e:
            raise RegolaNonValida(f"«{nome}»: {e}") from e
        if not righe:
            raise RegolaNonValida(f"«{nome}» non ha elementi da misurare: togli la regola o cambia i filtri")
        categoria = x.regola.categoria or None
        dove = next((v for v in nuovo["voci"] if v.get("voce_id") == voce["voce_id"] and (v.get("categoria") or None) == categoria
                     and (v.get("misure") or not v.get("quantita"))), None)  # fmt: skip
        if dove is None:
            dove = {**voce, "categoria": categoria, "sicurezza": False, "quantita": None, "misure": [], "da_verificare": False, "motivo": None}
            nuovo["voci"].append(dove)
        dove["misure"] = [*(dove.get("misure") or []), *(a.riga for a in righe)]
        if len(dove["misure"]) > B.MAX_MISURE:
            raise RegolaNonValida(f"«{nome}»: la voce {voce['codice']} avrebbe più di {B.MAX_MISURE} righe. Raggruppa per piano o per tipo")
        if x.senza:
            dove["da_verificare"] = True
            dove["motivo"] = "; ".join(t for t in (dove.get("motivo"), f"«{nome}»: {len(x.senza)} elementi del modello senza quantità, non misurati") if t)[:500]
        applicate.append({"tipo": O.IFC, "regola": x.regola.id, "modello": modello, "versione": versione,
                          "chiavi": [O.identita(a.origine)[1] for a in righe], "definizione": x.regola.definizione()})  # fmt: skip
    if len(nuovo["voci"]) > B.MAX_VOCI:
        raise RegolaNonValida(f"Il computo avrebbe più di {B.MAX_VOCI} voci")
    return {**nuovo, "origini": [*altre, *applicate]}


def aggiorna(dati: dict[str, Any], l: Lettura, versione: str, modello: str, versioni: set[str]) -> tuple[O.Confronto, list[str]]:
    """(confronto con la versione nuova, avvisi). Una regola che non si può calcolare lascia le sue righe com'erano."""
    um: dict[str, set[str]] = {}
    raggruppate: dict[str, set[str]] = {}
    for i, _, _, o in O.con_origine(dati):
        if o["tipo"] == O.IFC and o.get("versione") in versioni:
            raggruppate.setdefault(o.get("regola") or "", set()).add((o.get("gruppo") or "elemento").split(":")[0])
            um.setdefault(o.get("regola") or "", set()).add(dati["voci"][i].get("um") or "")
    avvisi, righe, gruppi, nuove, fermi = [], [], set(), {}, {}
    for id_, unita in um.items():
        x = l.esiti.get(id_)
        if x is None:
            avvisi.append("Alcune righe vengono da una regola che non esiste più e non si aggiornano")
            continue
        try:
            if raggruppate[id_] != {x.regola.raggruppa}:  # le righe corrette a mano resterebbero accanto a quelle nuove: contate due volte
                raise RegolaNonValida("ora raggruppa in un altro modo. Togli le sue righe dal computo e applicala di nuovo")
            varianti = [attese(x, versione, u) for u in sorted(unita)]
            if any([a.misura for a in v] != [a.misura for a in varianti[0]] for v in varianti[1:]):
                raise RegolaNonValida("le voci che la usano hanno unità diverse")
        except RegolaNonValida as e:
            avvisi.append(f"«{x.regola.nome}» non si aggiorna: {e}")
            continue
        righe += varianti[0]
        gruppi.add(id_)
        nuove[id_] = [O.identita(a.origine)[1] for a in varianti[0]]
        if x.regola.raggruppa == "elemento":
            fermi[id_] = {p["guid"]: p["motivo"] for p in x.senza if p["guid"]}
        if x.senza:
            avvisi.append(f"«{x.regola.nome}»: {len(x.senza)} elementi della versione nuova non hanno una quantità che si possa usare: non sono compresi nei valori nuovi")
        avvisi += [f"«{x.regola.nome}»: {a}" for a in x.conto.avvisi]
    gia = {x["regola"]: set(x.get("chiavi") or []) for x in registro(dati) if x.get("modello") == modello}
    c = O.confronta(dati, righe, lambda o: o["tipo"] == O.IFC and o.get("versione") in versioni, gruppi, gia, fermi)
    if dati.get("origini"):
        c.dati["origini"] = [{**x, "versione": versione, "chiavi": nuove[x["regola"]], "definizione": l.esiti[x["regola"]].regola.definizione()}
                             if isinstance(x, dict) and x.get("tipo") == O.IFC and x.get("modello") == modello and x.get("regola") in gruppi else x
                             for x in dati["origini"]]  # fmt: skip
    return c, avvisi
