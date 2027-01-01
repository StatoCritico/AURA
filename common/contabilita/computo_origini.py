"""Misure di un computo con un'origine (31/12/2026, progettazione/aura_computi_ifc_chat.md): UNA sola meccanica per quelle lette da un
modello IFC (computo_ifc.py) e per quelle lette da una pianta DXF (computo_pianta.py).

`origine` di una riga di misura, in `contab_bozze.dati`:
- IFC: {tipo: "ifc", versione, guid, regola, gruppo?, elementi?}; con il raggruppamento `guid` è il primo elemento, `elementi` li ha
  tutti con la loro quantità ({guid: "12.5"}) e `gruppo` è la chiave della riga («piano:Piano terra»);
- DXF: {tipo: "dxf", pianta, chiave, lavoro}: `chiave` è stabile da una versione della pianta all'altra;
- tutte: `scritto`, i valori messi da AURA. Se quelli della riga sono diversi, la riga è stata corretta a mano.

`confronta` mette a fronte le righe della bozza e quelle che la fonte nuova produrrebbe. Una riga corretta a mano non si tocca mai: si
segnala. Una riga tolta a mano non torna. Funzioni pure: nessun accesso al database."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from common.contabilita import computo_bozza as B
from common.contabilita.numeri import ZERO, testo
from common.contabilita.xpwe import formula

IFC, DXF = "ifc", "dxf"
FONTE = {IFC: "versione", DXF: "pianta"}  # campo che dice da quale file viene
_TESTI = {IFC: ("versione", "guid", "regola", "gruppo"), DXF: ("pianta", "chiave", "lavoro")}
SCRITTI = ("descrizione", *B.FATTORI)
MAX_TESTO, MAX_ELEMENTI = 400, 20_000

UGUALE, CAMBIATA, AGGIUNTA, TOLTA = "uguale", "cambiata", "aggiunta", "tolta"
CORRETTA, CORRETTA_SENZA, TOLTA_A_MANO, FERMA = "corretta", "corretta_senza_origine", "tolta_a_mano", "ferma"
STATI = {CAMBIATA: "Cambia", AGGIUNTA: "Nuova", TOLTA: "Si toglie", CORRETTA: "Corretta a mano: resta com'è",
         CORRETTA_SENZA: "Corretta a mano, ma nella fonte non c'è più: resta com'è", TOLTA_A_MANO: "Tolta a mano: non si rimette",
         FERMA: "Nella fonte nuova non si può misurare: resta il valore di prima", UGUALE: "Uguale"}  # fmt: skip
PROTETTE = (CORRETTA, CORRETTA_SENZA, FERMA)
MAX_RIGHE = 2000  # righe mostrate in un confronto
NUOVA_FONTE = "nuova"  # id provvisorio di una fonte non ancora salvata


def _valore(v: Any) -> Any:
    try:
        return formula(str(v or ""))
    except ValueError:
        return str(v).strip()


def valori(m: dict[str, Any]) -> tuple:
    """I fattori di una riga come numeri: «12,50» e «12.5» sono la stessa cosa."""
    return (*(_valore(m.get(k)) for k in B.FATTORI), bool(m.get("detrazione")))


def scritto(m: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {k: str(m[k]).strip() for k in SCRITTI if str(m.get(k) or "").strip()}
    return out | ({"detrazione": True} if m.get("detrazione") else {})


def pulisci(o: Any) -> dict[str, Any] | None:
    """L'origine arrivata dall'app, con i soli campi previsti; None se non è un'origine. Chi salva una bozza passa di qui."""
    if not isinstance(o, dict) or (tipo := o.get("tipo")) not in FONTE:
        return None
    out: dict[str, Any] = {"tipo": tipo}
    for k in _TESTI[tipo]:
        if isinstance(v := o.get(k), str | int) and not isinstance(v, bool) and str(v).strip():
            out[k] = str(v)[:MAX_TESTO]
    if FONTE[tipo] not in out or not (out.get("guid") or out.get("chiave")):
        return None
    if tipo == IFC and isinstance(e := o.get("elementi"), dict) and e:
        out["elementi"] = {str(k)[:64]: str(v)[:40] for k, v in list(e.items())[:MAX_ELEMENTI]}
    if isinstance(s := o.get("scritto"), dict):
        out["scritto"] = {k: str(s[k])[:500] for k in SCRITTI if s.get(k)} | ({"detrazione": True} if s.get("detrazione") else {})
    return out


def corretta(m: dict[str, Any]) -> bool:
    """Vero se l'utente ha cambiato i numeri della riga. Senza `scritto` non si può sapere: la riga si protegge."""
    s = (m.get("origine") or {}).get("scritto")
    return s is None or valori(m) != valori(s)


def identita(o: dict[str, Any]) -> tuple[str, str]:
    """(regola o lavoro, chiave della riga)."""
    return (o.get("regola") or "", o.get("gruppo") or o.get("guid") or "") if o["tipo"] == IFC else (o.get("lavoro") or "", o.get("chiave") or "")


def elementi(o: dict[str, Any]) -> dict[str, str | None]:
    """{guid: quantità} di una riga IFC; con un solo elemento la quantità è nella riga."""
    return dict(o["elementi"]) if o.get("elementi") else {o["guid"]: None} if o.get("guid") else {}


def con_origine(dati: dict[str, Any]) -> Iterable[tuple[int, int, dict[str, Any], dict[str, Any]]]:
    """(indice della voce, indice della riga, riga, origine)."""
    for i, v in enumerate(dati.get("voci") or []):
        for j, m in enumerate(v.get("misure") or []):
            if isinstance(o := m.get("origine"), dict) and o.get("tipo") in FONTE:
                yield i, j, m, o


@dataclass
class Attesa:
    """Una riga che la fonte produce adesso."""

    misura: dict[str, Any]
    origine: dict[str, Any]

    @property
    def riga(self) -> dict[str, Any]:
        return {**self.misura, "origine": {**self.origine, "scritto": scritto(self.misura)}}


@dataclass
class Confronto:
    dati: dict[str, Any]  # la bozza dopo l'aggiornamento
    voci: list[dict[str, Any]] = field(default_factory=list)
    conteggi: dict[str, int] = field(default_factory=dict)
    totale_prima: Any = None
    totale_dopo: Any = None

    @property
    def cambia(self) -> bool:
        return any(self.conteggi.get(s) for s in (CAMBIATA, AGGIUNTA, TOLTA, *PROTETTE))

    @property
    def firma(self) -> str:
        """Impronta del risultato: chi conferma applica ciò che ha visto, non un calcolo cambiato nel frattempo."""
        return hashlib.sha256(json.dumps(self.dati, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

    def json(self, limite: int = MAX_RIGHE) -> dict[str, Any]:
        restano, voci = limite, []
        for v in self.voci:
            righe = v["righe"][:restano]
            restano -= len(righe)
            voci.append({**v, "righe": righe, "non_mostrate": len(v["righe"]) - len(righe)})
        return {"voci": voci, "conteggi": self.conteggi, "stati": STATI, "cambia": self.cambia, "firma": self.firma,
                "totale_prima": testo(self.totale_prima), "totale_dopo": testo(self.totale_dopo),
                "differenza": testo((self.totale_dopo or ZERO) - (self.totale_prima or ZERO))}  # fmt: skip


def formula_di(m: dict[str, Any] | None) -> str | None:
    """«2 × 5,00 × 3,00» di una riga, con il segno."""
    if m is None:
        return None
    t = " × ".join(str(m[k]).strip().replace(".", ",") for k in B.FATTORI if str(m.get(k) or "").strip())
    return f"− {t}" if t and m.get("detrazione") else t or "–"


def _aggiornata(m: dict[str, Any], a: Attesa) -> dict[str, Any]:
    """La riga con i valori nuovi; una descrizione riscritta dall'utente resta."""
    nuova, prima = a.riga, m["origine"].get("scritto") or {}
    if str(m.get("descrizione") or "").strip() != str(prima.get("descrizione") or "").strip() and m.get("descrizione"):
        nuova["descrizione"] = m["descrizione"]
    return nuova


def _elementi_diversi(prima: dict[str, Any], dopo: dict[str, Any] | None) -> dict[str, list[str]]:
    a, b = elementi(prima), elementi(dopo) if dopo else {}
    if len(a) < 2 and len(b) < 2 and not prima.get("elementi") and not (dopo or {}).get("elementi"):
        return {}
    out = {"aggiunti": [g for g in b if g not in a], "tolti": [g for g in a if g not in b], "cambiati": [g for g in a if g in b and a[g] != b[g]]}
    return {k: v for k, v in out.items() if v}


def confronta(dati: dict[str, Any], attese: Iterable[Attesa], appartiene: Callable[[dict[str, Any]], bool], gruppi: set[str],
              gia: dict[str, set[str]] | None = None, fermi: dict[str, dict[str, str]] | None = None) -> Confronto:  # fmt: skip
    """Le righe di `dati` che vengono dalla fonte (`appartiene`) contro le `attese`. `gruppi`: regole o lavori ricalcolati (le righe degli
    altri restano come sono); `gia`: chiavi già messe in passato per ogni gruppo, per riconoscere quelle tolte a mano; `fermi`: chiavi che nella
    fonte ci sono ancora ma non si possono misurare, con il motivo (la riga resta: non diventa zero in silenzio)."""
    nuove: dict[str, dict[str, Attesa]] = {g: {} for g in gruppi}
    for a in attese:
        g, c = identita(a.origine)
        nuove.setdefault(g, {})[c] = a
    dopo = deepcopy(dati)
    toccate: dict[int, list[dict[str, Any]]] = {}
    conteggi = dict.fromkeys(STATI, 0)

    for i, v in enumerate(dopo.get("voci") or []):
        presenti: dict[str, set[str]] = {}
        ultima: dict[str, int] = {}
        righe: list[dict[str, Any]] = []
        esiti: list[dict[str, Any]] = []
        motivi = []

        def nota(stato: str, o: dict[str, Any], prima: dict | None, ora: dict | None, esiti=esiti) -> None:
            conteggi[stato] += 1
            g, c = identita(o)
            cambi = _elementi_diversi(prima["origine"], (ora or {}).get("origine")) if prima and o["tipo"] == IFC else {}
            if stato != UGUALE or cambi:
                esiti.append({"stato": stato, "gruppo": g, "chiave": c, "descrizione": (prima or ora or {}).get("descrizione") or c,
                              "prima": formula_di(prima), "dopo": formula_di(ora), "guid": o.get("guid"), **({"elementi": cambi} if cambi else {})})  # fmt: skip

        for m in v.get("misure") or []:
            o = m.get("origine")
            if not isinstance(o, dict) or o.get("tipo") not in FONTE or not appartiene(o) or identita(o)[0] not in nuove:
                righe.append(m)
                continue
            g, c = identita(o)
            presenti.setdefault(g, set()).add(c)
            a, a_mano = nuove[g].get(c), corretta(m)
            if a is None:
                if (perche := (fermi or {}).get(g, {}).get(c)) is not None:
                    nota(FERMA, o, m, None)
                    motivi.append(f"«{m.get('descrizione') or c}»: {perche}")
                    righe.append(m)
                elif a_mano:
                    nota(CORRETTA_SENZA, o, m, None)
                    motivi.append(f"«{m.get('descrizione') or c}» nella fonte non c'è più")
                    righe.append(m)
                else:
                    nota(TOLTA, o, m, None)
            elif not a_mano:
                ora = _aggiornata(m, a)
                nota(UGUALE if valori(ora) == valori(m) else CAMBIATA, a.origine, m, ora)
                righe.append(ora)
            else:
                ora = a.riga
                fonte_ferma = o.get("scritto") is not None and valori(ora) == valori(o["scritto"])
                if valori(ora) == valori(m) or fonte_ferma:  # la correzione coincide con la fonte, o la fonte non è cambiata
                    nota(UGUALE, a.origine, m, ora)
                else:
                    nota(CORRETTA, a.origine, m, ora)
                    motivi.append(f"«{m.get('descrizione') or c}»: scritto {formula_di(m)}, la fonte ora dice {formula_di(ora)}")
                righe.append({**m, "origine": ora["origine"]})
            ultima[g] = len(righe)
        for g in sorted(presenti, key=lambda g: -ultima.get(g, 0)):  # dal fondo: le posizioni prima non si spostano
            messe = []
            for c, a in nuove[g].items():
                if c in presenti[g]:
                    continue
                if c in (gia or {}).get(g, ()):
                    nota(TOLTA_A_MANO, a.origine, None, a.riga)
                else:
                    nota(AGGIUNTA, a.origine, None, a.riga)
                    messe.append(a.riga)
            dove = ultima.get(g, len(righe))
            righe[dove:dove] = messe
        if not presenti:
            continue
        if len(righe) > B.MAX_MISURE:
            raise B.BozzaNonValida(f"Voce {i + 1}: con l'aggiornamento avrebbe {len(righe)} righe, il massimo è {B.MAX_MISURE}. Raggruppa per piano o per tipo")
        v["misure"] = righe
        if motivi:
            v["da_verificare"], v["motivo"] = True, ("Righe da controllare: " + "; ".join(motivi))[:500]
        toccate[i] = esiti

    prima_doc, dopo_doc = B.documento(dati), B.documento(dopo)
    x = Confronto(dopo, conteggi=conteggi, totale_prima=prima_doc.totale(), totale_dopo=dopo_doc.totale())
    for i, esiti in toccate.items():
        a, b, v = prima_doc.voci[i], dopo_doc.voci[i], dopo["voci"][i]
        qa, qb, ia, ib = prima_doc.quantita(a), dopo_doc.quantita(b), prima_doc.importo(a), dopo_doc.importo(b)
        if esiti or qa != qb:
            x.voci.append({"voce": i + 1, "codice": v.get("codice") or "", "descrizione": v["descrizione"], "um": v.get("um") or "",
                           "quantita_prima": testo(qa), "quantita_dopo": testo(qb), "differenza_quantita": testo((qb or ZERO) - (qa or ZERO)),
                           "importo_prima": testo(ia), "importo_dopo": testo(ib), "differenza_importo": testo((ib or ZERO) - (ia or ZERO)),
                           "senza_misure": not v["misure"], "righe": esiti})  # fmt: skip
    return x


def sostituisci_fonte(dati: dict[str, Any], tipo: str, da: str, a: str) -> dict[str, Any]:
    """Mette l'id vero di una fonte appena salvata al posto di quello provvisorio."""
    for _, _, _, o in con_origine(dati):
        if o["tipo"] == tipo and o.get(FONTE[tipo]) == da:
            o[FONTE[tipo]] = a
    return dati


def fonti(dati: dict[str, Any], tipo: str) -> dict[str, int]:
    """{id della versione o della pianta: righe che ne vengono}."""
    out: dict[str, int] = {}
    for _, _, _, o in con_origine(dati):
        if o["tipo"] == tipo and (k := o.get(FONTE[tipo])):
            out[k] = out.get(k, 0) + 1
    return out

