"""Prezzari e file XPWE (23/12/2026): esportazione di un prezzario o di una selezione, confronto di un computo con un prezzario,
aggiornamento dei prezzi in un file nuovo. L'originale non cambia mai."""

from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from common.contabilita import analisi_prezzi as A
from common.contabilita import prezzari_lettura as L
from common.contabilita import xpwe as X
from common.contabilita.numeri import ZERO, cent, somma, testo
from common.contabilita.prezzari import Indice

UGUALE, DIVERSO, ASSENTE, SENZA_PREZZO = "uguale", "prezzo_diverso", "assente", "senza_prezzo"
STATI = {UGUALE: "Prezzo uguale", DIVERSO: "Prezzo diverso", ASSENTE: "Non è nel prezzario", SENZA_PREZZO: "Senza prezzo nel prezzario"}


# --------------------------------------------------------------------------- esportazione


def _livelli(capitolo: str | None) -> tuple[str, str, str]:
    """Il percorso dei capitoli nei tre livelli di PriMus; oltre il terzo i nomi restano nell'ultimo."""
    p = (capitolo or "").split(L.SEPARATORE) if capitolo else []
    if len(p) == 1:
        return "", p[0], ""
    return (*p[:2], L.SEPARATORE.join(p[2:])) if p else ("", "", "")  # type: ignore[return-value]


def _analisi(a: dict[str, Any]) -> dict[str, Any]:
    """L'analisi di AURA con i nomi del tracciato: spese generali e utile propri della voce."""
    return {"dati": {"SpeseDef": "-1", "Spese": a.get("spese_percento") or "0", "UtiliDef": "-1", "Utili": a.get("utile_percento") or "0",
                     "OneriDef": "-1", "Oneri": "0", "CnfQTDef": "0", "CnfQT": "0"},
            "righe": [{"Tipo": "0", "IDEP": "-2", "Descrizione": " ".join(x for x in (r.get("codice"), r.get("descrizione")) if x),
                       "Misura": r.get("um") or "", "Qt": r.get("quantita") or "", "Prezzo": r.get("prezzo") or "", "FieldCTL": "0"}
                      for r in a.get("righe", [])]}  # fmt: skip


def esporta(voci: Iterable[Any], titolo: str, committente: str = "") -> bytes:
    """Listino XPWE (elenco prezzi senza computo), da aprire in PriMus."""
    elenco, decimali = [], False
    for n, v in enumerate(voci, 1):
        prezzi = [v.prezzo, *(L.d(x) for x in (v.altri_prezzi or {}).values())][:5]
        decimali = decimali or (v.prezzo is not None and v.prezzo != cent(v.prezzo))
        elenco.append(X.VoceElenco(
            id=n, codice=v.codice, articolo=v.articolo or "", descrizione=v.descrizione, descrizione_ridotta=(v.descrizione_ridotta or "")[:120],
            um=v.um or "", prezzi=[*prezzi, *[None] * (5 - len(prezzi))], sicurezza=v.sicurezza, manodopera=v.manodopera, materiali=v.materiali,
            attrezzature=v.attrezzature, capitolo=_livelli(v.capitolo), analisi=_analisi(v.analisi) if v.analisi else None,
            flags=(X.SICUREZZA if v.sicurezza == 100 else 0) | (X.ANALISI if v.analisi else 0)))  # fmt: skip
    return X.scrivi(X.DocumentoXpwe(tipo=X.LISTINO, dati_generali={"oggetto": titolo, "committente": committente}, elenco=elenco,
                                    configurazione={"Prezzi": "13.5|1"} if decimali else {}))  # fmt: skip


# --------------------------------------------------------------------------- esame di un computo


@dataclass
class RigaEsame:
    voce: X.VoceElenco
    trovata: Any | None  # VocePrezzario
    usata: bool
    quantita: Decimal | None
    importo: Decimal | None  # ai prezzi del file
    importo_nuovo: Decimal | None  # ai prezzi del prezzario
    stato: str
    um_diversa: bool = False
    descrizione_diversa: bool = False

    @property
    def aggiornabile(self) -> bool:
        return self.stato in (DIVERSO, UGUALE)

    @property
    def differenza(self) -> Decimal | None:
        return None if self.importo is None or self.importo_nuovo is None else self.importo_nuovo - self.importo


def _descrizione_diversa(a: str, b: str) -> bool:
    """Si ignorano maiuscole, spazi e punteggiatura; un testo contenuto nell'altro (premessa dell'articolo assente) è uguale."""
    x, y = L.testo_confronto(a), L.testo_confronto(b)
    return x != y and not (min(len(x), len(y)) >= 20 and (x in y or y in x))


def _importi(doc: X.DocumentoXpwe, quantita: list[Decimal | None], um: str, prezzo: Decimal | None) -> Decimal | None:
    if prezzo is None:
        return None
    return somma(cent(q * prezzo / 100 if um.strip() == "%" else q * prezzo) for q in quantita if q is not None)


def codici(doc: X.DocumentoXpwe) -> list[str]:
    return [e.codice for e in doc.elenco if e.codice]


def esamina(doc: X.DocumentoXpwe, indice: Indice, solo_usate: bool = False) -> list[RigaEsame]:
    """Ogni voce dell'elenco del file con quella del prezzario che ha lo stesso codice."""
    misure: dict[int, list[Decimal | None]] = {}
    for v in doc.voci:
        misure.setdefault(v.voce_id, []).append(doc.quantita(v))
    out = []
    for e in doc.elenco:
        if e.tipo or e.flags & X.SOLO_DESCRIZIONE or not (e.codice or e.testo) or (solo_usate and e.id not in misure):
            continue
        q = misure.get(e.id, [])
        t = indice.trova(e.codice) if e.codice else None
        r = RigaEsame(e, t, bool(q), somma(q) if q else None, _importi(doc, q, e.um, e.prezzo) if q else None, None, ASSENTE)
        if t is not None:
            r.um_diversa = L.um_confronto(e.um) != L.um_confronto(t.um)
            r.descrizione_diversa = _descrizione_diversa(e.testo, t.descrizione)
            r.stato = SENZA_PREZZO if t.prezzo is None else UGUALE if t.prezzo == (e.prezzo if e.prezzo is not None else None) else DIVERSO
            r.importo_nuovo = _importi(doc, q, e.um, t.prezzo) if q and not r.um_diversa else None
        out.append(r)
    return out


def riepilogo(doc: X.DocumentoXpwe, righe: list[RigaEsame]) -> dict[str, Any]:
    conta = dict.fromkeys((*STATI, "um_diversa", "descrizione_diversa"), 0)
    for r in righe:
        conta[r.stato] += 1
        conta["um_diversa"] += r.um_diversa
        conta["descrizione_diversa"] += r.descrizione_diversa
    aggiornato = somma(r.importo_nuovo if r.importo_nuovo is not None else r.importo for r in righe)
    return {"conteggi": conta, "voci": len(righe), "voci_computo": len(doc.voci), "tipo": doc.tipo, "oggetto": doc.dati_generali.get("oggetto"),
            "totale": testo(doc.totale()), "totale_aggiornato": testo(aggiornato), "differenza": testo(aggiornato - doc.totale()),
            "importo_assenti": testo(somma(r.importo for r in righe if r.stato == ASSENTE)), "avvisi": doc.avvisi[:50]}  # fmt: skip


def riga_out(r: RigaEsame) -> dict[str, Any]:
    e, t = r.voce, r.trovata
    return {"id": e.id, "codice": e.codice, "descrizione": e.testo, "um": e.um, "prezzo": testo(e.prezzo), "usata": r.usata, "quantita": testo(r.quantita),
            "importo": testo(r.importo), "importo_nuovo": testo(r.importo_nuovo), "differenza": testo(r.differenza), "stato": r.stato,
            "um_diversa": r.um_diversa, "descrizione_diversa": r.descrizione_diversa, "analisi": bool(e.analisi),
            "prezzario": None if t is None else {"id": t.id, "codice": t.codice, "descrizione": t.descrizione, "um": t.um, "prezzo": testo(t.prezzo),
                                                  "manodopera": testo(t.manodopera)}}  # fmt: skip


# --------------------------------------------------------------------------- aggiornamento


@dataclass
class Aggiornato:
    contenuto: bytes
    prezzi: int
    descrizioni: int
    codici: int
    totale_prima: Decimal
    totale_dopo: Decimal


def aggiorna(doc: X.DocumentoXpwe, righe: list[RigaEsame], scelte: dict[int, bool], prezzi: bool = True, descrizioni: bool = False,
             codici_nuovi: bool = False) -> Aggiornato:  # fmt: skip
    """Un XPWE nuovo. `scelte`: id della voce → usa il prezzario (True) o resta com'è (False); senza scelta si aggiorna, tranne
    quando l'unità di misura è diversa: lì serve la scelta esplicita. Un prezzo cambiato perde l'analisi, che darebbe il vecchio."""
    nuovo = deepcopy(doc)
    n_prezzi = n_descrizioni = n_codici = 0
    for r in righe:
        t = r.trovata
        if t is None or not scelte.get(r.voce.id, not r.um_diversa):
            continue
        e = nuovo.voce_elenco(r.voce.id)
        if prezzi and r.stato == DIVERSO:
            e.prezzi = [t.prezzo, *e.prezzi[1:]]
            for k in L.INCIDENZE:
                if getattr(t, k) is not None:
                    setattr(e, k, getattr(t, k))
            e.analisi, e.flags = None, e.flags & ~X.ANALISI
            if r.um_diversa:
                e.um = t.um or e.um
            n_prezzi += 1
        if descrizioni and r.descrizione_diversa:
            e.descrizione, e.descrizione_ridotta = t.descrizione, (t.descrizione_ridotta or "")[:120]
            n_descrizioni += 1
        if codici_nuovi and e.codice != t.codice:
            e.codice = t.codice
            n_codici += 1
    contenuto = X.scrivi(nuovo)
    totale = X.leggi(contenuto).totale()
    if totale != nuovo.totale():  # il file scritto si rilegge prima di darlo
        raise ValueError("Il file scritto non ha lo stesso totale: non è stato prodotto")
    return Aggiornato(contenuto, n_prezzi, n_descrizioni, n_codici, doc.totale(), totale)


def voci_assenti(righe: list[RigaEsame], ids: set[int] | None = None) -> list[L.Voce]:
    """Le voci del file che non sono nel prezzario, come voci di un elenco di nuovi prezzi."""
    p = L.da_xpwe(X.DocumentoXpwe(elenco=[r.voce for r in righe if r.stato == ASSENTE and r.voce.codice and (ids is None or r.voce.id in ids)]))
    return L.controlla(p).voci


def righe_analisi(a: dict[str, Any]) -> list[A.Riga]:
    return [A.Riga(r["tipo"], r.get("descrizione") or "", r.get("um") or "", L.d(r.get("quantita")) or ZERO, L.d(r.get("prezzo")) or ZERO,
                   r.get("codice") or "", r.get("fonte") or "") for r in a.get("righe", [])]  # fmt: skip
