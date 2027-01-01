"""Controllo dei prezzi di un computo contro un prezzario: funzioni pure, nessun accesso al database.

L'abbinamento è quello dei confronti fra edizioni (codice, poi `chiave`: prezzari_xpwe.esamina). Per ogni articolo un esito solo, il
più grave, con la differenza di prezzo ogni volta che si può calcolare. Un ribasso già dentro i prezzi si riconosce perché la stessa
percentuale spiega quasi tutti gli articoli, contando l'arrotondamento al centesimo di ogni prezzo: allora lo si dice, e la
differenza che conta è quella rispetto al prezzo ribassato."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita import computo_bozza as B
from common.contabilita import prezzari_lettura as L
from common.contabilita import prezzari_xpwe as E
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.numeri import CENT, ZERO, cent, euro, somma, testo
from common.contabilita.prezzari import NUOVI_PREZZI, Indice
from common.contabilita.xpwe import ANALISI, DocumentoXpwe

UGUALE, RIBASSATO, PREZZO, UNITA, DESCRIZIONE = "uguale", "ribassato", "prezzo", "unita", "descrizione"
SENZA_PREZZO, EDIZIONE, NUOVO_CON, NUOVO_SENZA, INESISTENTE = "senza_prezzo", "altra_edizione", "nuovo_con_analisi", "nuovo_senza_analisi", "inesistente"
ESITI = {
    UGUALE: "Prezzo uguale", RIBASSATO: "Prezzo con il ribasso", PREZZO: "Prezzo diverso", UNITA: "Unità di misura diversa",
    DESCRIZIONE: "Stesso codice, altra descrizione", SENZA_PREZZO: "Senza prezzo da confrontare", EDIZIONE: "Solo in un'altra edizione",
    NUOVO_CON: "Nuovo prezzo con analisi", NUOVO_SENZA: "Nuovo prezzo senza analisi", INESISTENTE: "Codice inesistente",
}  # fmt: skip
PAROLE_COMUNI = Decimal("0.5")  # parte delle parole del testo più corto: sotto, è un'altra lavorazione
QUOTA_RIBASSO = Decimal("0.9")  # parte degli articoli che la stessa percentuale deve spiegare
MINIMO_RIBASSO = 5  # articoli confrontabili
_MEZZO = Decimal("0.005")


def testi_lontani(a: str, b: str) -> bool:
    """Vero se le due descrizioni parlano di lavorazioni diverse: meno della metà delle parole del testo più corto sta nell'altro."""
    if not E._descrizione_diversa(a, b):
        return False
    x, y = set(B._parole(a)), set(B._parole(b))
    return bool(x and y) and Decimal(len(x & y)) < PAROLE_COMUNI * min(len(x), len(y))


# --------------------------------------------------------------------------- ribasso


@dataclass
class Ribasso:
    percentuale: Decimal  # positivo: il computo ha prezzi più bassi del prezzario
    articoli: int  # spiegati
    confrontati: int
    minimo: Decimal = ZERO  # rapporto fra prezzo del computo e del prezzario: intervallo compatibile con gli arrotondamenti
    massimo: Decimal = ZERO

    def spiega(self, prezzo: Decimal, listino: Decimal) -> bool:
        return (prezzo - _MEZZO) / listino <= self.massimo and (prezzo + _MEZZO) / listino >= self.minimo


def trova_ribasso(coppie: Iterable[tuple[Decimal, Decimal]]) -> Ribasso | None:
    """`coppie`: (prezzo del computo, prezzo del prezzario). La percentuale unica che spiega almeno il 90% degli articoli, o None.
    Ogni prezzo è arrotondato al centesimo, quindi dà un intervallo di rapporti possibili: si cerca il punto coperto da più intervalli."""
    intervalli = [((p - _MEZZO) / listino, (p + _MEZZO) / listino) for p, listino in coppie if p > 0 and listino > 0]
    if len(intervalli) < MINIMO_RIBASSO:
        return None
    eventi = sorted([(a, 0) for a, _ in intervalli] + [(b, 1) for _, b in intervalli])
    aperti = migliore = 0
    tratto = (ZERO, ZERO)
    for i, (x, fine) in enumerate(eventi):
        aperti += -1 if fine else 1
        if not fine and aperti >= migliore and i + 1 < len(eventi):
            nuovo = (x, eventi[i + 1][0])
            if aperti > migliore or nuovo[1] - nuovo[0] < tratto[1] - tratto[0]:
                migliore, tratto = aperti, nuovo
    if Decimal(migliore) < QUOTA_RIBASSO * len(intervalli) or tratto[0] <= 1 <= tratto[1]:
        return None
    basso, alto = (1 - tratto[1]) * 100, (1 - tratto[0]) * 100
    centro = (basso + alto) / 2
    for decimali in range(6):  # la percentuale più semplice compresa nell'intervallo
        p = centro.quantize(Decimal(1).scaleb(-decimali), ROUND_HALF_UP)
        if basso <= p <= alto:
            break
    return Ribasso(p, migliore, len(intervalli), *tratto) if p else None


# --------------------------------------------------------------------------- esame


@dataclass
class Altrove:
    """La stessa voce (codice o chiave) in un altro prezzario dell'ente."""

    prezzario: str
    tipo: str
    codice: str
    prezzo: Decimal | None
    analisi: bool = False


@dataclass
class Riga:
    esame: E.RigaEsame
    esito: str
    altrove: list[Altrove] = field(default_factory=list)
    note: list[str] = field(default_factory=list)
    atteso: Decimal | None = None  # prezzo del prezzario, con il ribasso se c'è
    importo_atteso: Decimal | None = None
    sicurezza: bool = False

    @property
    def importo(self) -> Decimal:
        return self.esame.importo or ZERO

    @property
    def altro_codice(self) -> bool:
        """Abbinata per chiave: il computo usa il codice di un'altra edizione."""
        t = self.esame.trovata
        return t is not None and t.codice.strip().casefold() != self.esame.voce.codice.strip().casefold()

    @property
    def differenza(self) -> Decimal | None:
        """Prezzo del computo meno prezzo del prezzario."""
        t, p = self.esame.trovata, self.esame.voce.prezzo
        return None if t is None or t.prezzo is None or p is None or self.esame.um_diversa else p - t.prezzo

    @property
    def percentuale(self) -> Decimal | None:
        n = self.differenza
        return None if n is None or not self.esame.trovata.prezzo else (n * 100 / self.esame.trovata.prezzo).quantize(CENT, ROUND_HALF_UP)

    @property
    def effetto(self) -> Decimal | None:
        """Quanto pesa sul totale: importo del computo meno importo al prezzo atteso (quello del prezzario, ribassato se c'è un ribasso)."""
        if self.differenza is None or self.importo_atteso is None:
            return None
        return ZERO if self.esito in (UGUALE, RIBASSATO) else self.importo - self.importo_atteso


@dataclass
class Controllo:
    righe: list[Riga]
    ribasso: Ribasso | None
    totale: Decimal
    avvisi: list[str] = field(default_factory=list)


def _edizione(codice: str) -> str:
    m = L._EDIZIONE.match("".join(codice.split()))
    return m[0].rstrip("_-/.:").upper() if m else ""


def controlla(doc: DocumentoXpwe, indice: Indice, altri: Mapping[str, list[Altrove]] | None = None, nuovi: Iterable[int] = ()) -> Controllo:
    """`altri`: {chiave: la voce negli altri prezzari dell'ente}. `nuovi`: id delle voci di elenco segnate come nuovo prezzo in una bozza."""
    altri, nuovi = altri or {}, set(nuovi)
    esami = E.esamina(doc, indice, solo_usate=True)
    di_sicurezza = {v.voce_id for v in doc.voci if doc.di_sicurezza(v)}
    quantita: dict[int, list[Decimal | None]] = {}
    for v in doc.voci:
        quantita.setdefault(v.voce_id, []).append(doc.quantita(v))
    # la sicurezza non si ribassa: non serve a riconoscere il ribasso
    ribasso = trova_ribasso((x.voce.prezzo, x.trovata.prezzo) for x in esami if x.trovata is not None and not x.um_diversa and x.voce.prezzo is not None
                            and x.trovata.prezzo is not None and x.voce.id not in di_sicurezza)  # fmt: skip
    righe = []
    for x in esami:
        r = Riga(x, UGUALE, altri.get(L.chiave(x.voce.codice), []) if x.voce.codice else [], sicurezza=x.voce.id in di_sicurezza)
        _esito(r, ribasso, x.voce.id in nuovi)
        r.importo_atteso = E._importi(doc, quantita.get(x.voce.id, []), x.voce.um, r.atteso)
        righe.append(r)
    c = Controllo(righe, ribasso, doc.totale())
    c.righe.sort(key=lambda r: (r.esito in (UGUALE, RIBASSATO), -abs(r.effetto if r.effetto is not None else r.importo), -r.importo, r.esame.voce.codice))
    orfane = [v.numero for v in doc.voci if doc.voce_elenco(v.voce_id) is None]
    if orfane:
        c.avvisi.append(f"Voci senza articolo nell'elenco prezzi del file, non controllate: n. {', '.join(map(str, orfane[:10]))}")
    if n := sum(r.altro_codice for r in righe):
        c.avvisi.append(f"Articoli con il codice di un'altra edizione: {n}, abbinati senza il prefisso di Regione e anno")
    if ribasso:
        verso = "più bassi" if ribasso.percentuale > 0 else "più alti"
        c.avvisi.append(f"I prezzi del computo sono {verso} di quelli del prezzario sempre della stessa percentuale, {_pct(abs(ribasso.percentuale))}%, in {ribasso.articoli} articoli su "
                        f"{ribasso.confrontati}: sembra un {'ribasso' if ribasso.percentuale > 0 else 'aumento'} già dentro i prezzi. Le differenze sul totale sono calcolate dopo averlo applicato")  # fmt: skip
    return c


def _pct(v: Decimal) -> str:
    return euro(v, max(2, -v.normalize().as_tuple().exponent))


def _esito(r: Riga, ribasso: Ribasso | None, nuovo: bool) -> None:
    x, e, t = r.esame, r.esame.voce, r.esame.trovata
    analisi = bool((e.analisi or {}).get("righe")) or bool(e.flags & ANALISI) or any(a.analisi for a in r.altrove)
    if t is None or nuovo:
        edizioni = [a for a in r.altrove if a.tipo != NUOVI_PREZZI]
        if nuovo or any(a.tipo == NUOVI_PREZZI for a in r.altrove) or L.norma(e.codice).replace(" ", "").startswith("np") or (analisi and not edizioni):
            r.esito = NUOVO_CON if analisi else NUOVO_SENZA
            r.note += [f"in «{a.prezzario}» il prezzo è {_p(a.prezzo)}" for a in r.altrove if a.prezzo != e.prezzo][:2]
        elif edizioni:
            r.esito = EDIZIONE
            r.note += [f"è in «{a.prezzario}»" + (" allo stesso prezzo" if a.prezzo == e.prezzo else f" a {_p(a.prezzo)}") for a in edizioni[:3]]
        else:
            r.esito = INESISTENTE
            if not e.codice:
                r.note.append("la voce non ha codice")
        return
    ribassato = ribasso is not None and not r.sicurezza
    if t.prezzo is not None:
        r.atteso = cent(t.prezzo * (100 - ribasso.percentuale) / 100) if ribassato else t.prezzo
    lontana = testi_lontani(e.testo, t.descrizione)
    if x.um_diversa:
        r.esito = UNITA
        r.note.append(f"{e.um or 'nessuna unità'} nel computo, {t.um or 'nessuna unità'} nel prezzario")
    elif lontana:
        r.esito = DESCRIZIONE
    elif e.prezzo is None or t.prezzo is None:
        r.esito = SENZA_PREZZO
        r.note.append(f"manca il prezzo nel {'computo' if e.prezzo is None else 'prezzario'}")
    elif e.prezzo in (t.prezzo, cent(t.prezzo)):
        r.esito, r.atteso = UGUALE, e.prezzo
        if ribassato:
            r.note.append("senza il ribasso delle altre voci")
    elif ribassato and ribasso.spiega(e.prezzo, t.prezzo):
        r.esito = RIBASSATO
    else:
        r.esito = PREZZO
    if r.altro_codice and r.esito not in (UGUALE, RIBASSATO):
        r.note.append(f"nel prezzario scelto il codice è {t.codice}")
    if r.esito in (PREZZO, DESCRIZIONE) and (uguali := [a.prezzario for a in r.altrove if a.prezzo is not None and a.prezzo == e.prezzo]):
        r.note.append(f"il prezzo è quello di «{uguali[0]}»")
    elif r.esito == PREZZO and x.descrizione_diversa:
        r.note.append("anche la descrizione cambia in parte")


def _p(v: Decimal | None) -> str:
    return "senza prezzo" if v is None else f"{euro(v, max(2, -v.normalize().as_tuple().exponent))} €"


# --------------------------------------------------------------------------- uscite


def riepilogo(c: Controllo) -> list[dict[str, Any]]:
    """Per esito: articoli, importo interessato, effetto sul totale (None dove non si può calcolare). Prima gli esiti da guardare, dal più pesante."""
    out = []
    for k, nome in ESITI.items():
        righe = [r for r in c.righe if r.esito == k]
        if righe:
            effetti = [r.effetto for r in righe if r.effetto is not None]
            importo = somma(r.importo for r in righe)
            out.append({"esito": k, "nome": nome, "articoli": len(righe), "importo": importo, "effetto": somma(effetti) if effetti else None,
                        "peso": somma(abs(x) for x in effetti) if effetti else importo,
                        "percentuale": (importo * 100 / c.totale).quantize(CENT, ROUND_HALF_UP) if c.totale else None})  # fmt: skip
    return sorted(out, key=lambda x: (x["esito"] in (UGUALE, RIBASSATO), -x["peso"]))


def riga_out(r: Riga) -> dict[str, Any]:
    e, t = r.esame.voce, r.esame.trovata
    return {"codice": e.codice, "descrizione": e.testo[:600], "um": e.um, "prezzo": testo(e.prezzo), "quantita": testo(r.esame.quantita), "importo": testo(r.importo), "esito": r.esito,
            "nome_esito": ESITI[r.esito], "codice_prezzario": t.codice if t else None, "descrizione_prezzario": t.descrizione[:600] if t else None, "um_prezzario": t.um if t else None,
            "prezzo_prezzario": testo(t.prezzo) if t else None, "differenza": testo(r.differenza), "percentuale": testo(r.percentuale), "effetto": testo(r.effetto),
            "note": "; ".join(r.note), "sicurezza": r.sicurezza}  # fmt: skip


def documento(c: Controllo, prezzario: str, dati: list[tuple[str, Any]], intestazione: str | None = None) -> Documento:
    colonne = [("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo del computo", "quantita"), ("Prezzo del prezzario", "quantita"),
               ("Diff. €", "quantita"), ("Diff. %", "percento"), ("Importo", "importo"), ("Effetto sul totale", "importo"), ("Esito e note", "testo")]  # fmt: skip
    larghezze = [16, 50, 7, 11, 11, 11, 10, 9, 13, 13, 36]
    sintesi = [["", x["nome"], "", x["articoli"], None, None, None, x["percentuale"], x["importo"], x["effetto"], ""] for x in riepilogo(c)]
    da_vedere = [r for r in c.righe if r.esito not in (UGUALE, RIBASSATO)]
    corpo = [[r.esame.voce.codice, r.esame.voce.testo, r.esame.voce.um, r.esame.quantita, r.esame.voce.prezzo, r.esame.trovata.prezzo if r.esame.trovata else None, r.differenza, r.percentuale,
              r.importo, r.effetto, ESITI[r.esito] + (f": {'; '.join(r.note)}" if r.note else "")] for r in c.righe]  # fmt: skip
    note = [*c.avvisi, f"Articoli controllati: {len(c.righe)}; da guardare: {len(da_vedere)}.",
            "Effetto sul totale: importo del computo meno importo al prezzo del prezzario" + (", dopo il ribasso trovato." if c.ribasso else "."),
            "Relazione di controllo preparata con AURA dai soli dati del computo e dei prezzari importati: la verifica del progetto resta a chi ne è incaricato."]  # fmt: skip
    return Documento("Controllo dei prezzi del computo", [*dati, ("Prezzario di confronto", prezzario), ("Totale del computo", c.totale)], [
        Tabella([("", "testo"), ("Esito", "testo"), ("", "testo"), ("Articoli", "intero"), ("", "testo"), ("", "testo"), ("", "testo"), ("% del totale", "percento"), ("Importo", "importo"),
                 ("Effetto sul totale", "importo"), ("", "testo")], sintesi, "Riepilogo", [["", "Totale", "", len(c.righe), None, None, None, None, somma(r.importo for r in c.righe),
                                                                                         somma(r.effetto for r in c.righe), ""]], larghezze),
        Tabella(colonne, corpo, "Articoli, dal più pesante", [], larghezze)], note, ["Chi ha fatto il controllo"], intestazione, orizzontale=True, foglio="Controllo prezzi")  # fmt: skip
