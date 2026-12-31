"""Garanzie: importo dovuto e svincolo. Modulo puro, tutto in Decimal: ogni importo ha la formula in parole e la norma."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.garanzie import modelli as M
from common.garanzie import norme as N
from common.procedimento import regole as R

CENT, ZERO, CENTO = Decimal("0.01"), Decimal(0), Decimal(100)
DOVUTA, DA_VALUTARE, NON_DOVUTA, NON_CALCOLATA = "dovuta", "da valutare", "non dovuta", "non calcolata"
SENZA_REGOLE = "Regole non calcolate: "


def cent(v: Any) -> Decimal:
    return Decimal(str(v)).quantize(CENT, ROUND_HALF_UP)


def euro(v: Any) -> str:
    return f"{cent(v):,.2f}".translate(str.maketrans(",.", ".,")) + " €"


def perc(v: Any) -> str:
    return f"{Decimal(str(v)).quantize(Decimal('0.001'), ROUND_HALF_UP).normalize():f}".replace(".", ",") + "%"


@dataclass
class Posizione:
    """Quello che AURA sa di un contratto (common/garanzie/dati.py). None = non lo sa."""

    id: int
    codice: str = ""
    titolo: str = ""
    stato: str = ""
    natura: str | None = None
    codice_appalti: str | None = None  # R.C36, R.C50 o None
    accordo_quadro: bool = False
    applicativo: bool = False
    avvio: date | None = None
    importo: Decimal | None = None  # quello del contratto oggi
    importo_iniziale: Decimal | None = None  # prima delle modifiche registrate nello storico
    aggiunte: Decimal = ZERO  # varianti, modifiche e opzioni scritte in Procedimento
    importo_base: Decimal | None = None
    sicurezza: Decimal | None = None
    opzioni: Decimal | None = None
    consegna: date | None = None
    fine: date | None = None  # fine prevista, o ultimazione
    ultimazione: date | None = None
    certificato: date | None = None  # collaudo o CRE
    sal: Decimal | None = None  # importo progressivo dell'ultimo SAL
    sal_data: date | None = None
    anticipazione: Decimal | None = None
    recuperato: Decimal | None = None
    operatore: str | None = None
    cig: list[str] = field(default_factory=list)
    rup_email: str | None = None
    avvertenze: list[str] = field(default_factory=list)

    @property
    def aggiornato(self) -> Decimal | None:
        return None if self.importo is None else self.importo + self.aggiunte

    @property
    def nome(self) -> str:
        return " – ".join(x for x in (self.codice, self.titolo) if x)[:120]

    @property
    def soglia(self) -> Decimal:
        return R.soglia(self.natura, self.avvio)

    @property
    def sotto_soglia(self) -> bool | None:
        v = self.importo_base if self.importo_base is not None else self.importo
        return None if v is None else v + (self.opzioni or ZERO) < self.soglia

    @property
    def ribasso(self) -> Decimal | None:
        """Sulla sola parte ribassabile: la sicurezza non si ribassa."""
        if not self.importo_base or self.importo_iniziale is None:
            return None
        base, netto = self.importo_base - (self.sicurezza or ZERO), self.importo_iniziale - (self.sicurezza or ZERO)
        return None if base <= 0 or netto > base or netto < 0 else (base - netto) / base * CENTO


@dataclass
class Dovuto:
    stato: str
    importo: Decimal | None = None
    formula: str = ""
    norma: str = ""
    note: list[str] = field(default_factory=list)
    massimale_rct: Decimal | None = None
    manuale: bool = False

    def vista(self) -> dict[str, Any]:
        return {"stato": self.stato, "dovuto": self.importo, "formula": self.formula, "norma": self.norma, "note": " ".join(self.note),
                "massimale_dovuto": self.massimale_rct}  # fmt: skip


def _g(g: Any, campo: str) -> Any:
    return getattr(g, campo, None) if g is not None else None


def tasso(tassi: Mapping[int, Decimal], anno: int) -> Decimal | None:
    note = {**N.TASSI, **tassi}
    return note.get(anno, note.get(max((a for a in note if a <= anno), default=0)))


def _percentuale(imponibile: Decimal, p: Decimal, su: str) -> tuple[Decimal, str]:
    return imponibile * p / CENTO, f"{perc(p)} di {euro(imponibile)} ({su})"


def aumento_ribasso(r: Decimal) -> Decimal:
    """Punti in più: uno per ogni punto oltre il 10%, due per ogni punto oltre il 20%."""
    primo = max(ZERO, min(r, N.RIBASSO_SECONDA) - N.RIBASSO_PRIMA)
    return primo + max(ZERO, r - N.RIBASSO_SECONDA) * 2


def _riduci(importo: Decimal, g: Any) -> tuple[Decimal, list[str]]:
    passi = []
    altre = min(Decimal(str(_g(g, "altre_certificazioni") or 0)), N.RIDUZIONE_ALTRE)
    for si, p, nome in ((_g(g, "riduzione") == M.ISO, N.RIDUZIONE_ISO, "certificazione ISO 9000"), (_g(g, "riduzione") == M.PMI, N.RIDUZIONE_PMI, "impresa micro, piccola o media"),
                        (bool(_g(g, "digitale")), N.RIDUZIONE_DIGITALE, "garanzia digitale"), (altre > 0, altre, "altre certificazioni")):  # fmt: skip
        if si:
            importo = importo * (CENTO - p) / CENTO
            passi.append(f"meno {perc(p)} ({nome}) = {euro(importo)}")
    return importo, passi


def _definitiva(p: Posizione, g: Any, importo: Decimal) -> Dovuto:
    if p.accordo_quadro:
        if p.sotto_soglia:
            return Dovuto(DA_VALUTARE, norma=N.NORMA_ESONERO, note=["Accordo quadro sotto soglia: la misura è negli atti dell'accordo, scrivila in «Importo dovuto»."])
        v, f = _percentuale(importo, N.ACCORDO_QUADRO.valore, "accordo quadro")
        return Dovuto(DOVUTA, cent(v), f, N.ACCORDO_QUADRO.norma, ["È la misura massima: conta quella scritta negli atti di gara."])
    if p.sotto_soglia:
        v, f = _percentuale(importo, N.DEFINITIVA_SOTTO.valore, "importo del contratto")
        return Dovuto(DA_VALUTARE, cent(v), f, N.DEFINITIVA_SOTTO.norma, ["Sotto soglia: si può non richiederla in casi motivati; niente aumenti né riduzioni."])
    if p.applicativo:
        return Dovuto(DA_VALUTARE, norma=N.ACCORDO_QUADRO.norma, note=["Contratto applicativo sopra soglia: la misura è negli atti dell'accordo quadro (può essere sotto il 10%), scrivila in «Importo dovuto»."])
    r = _g(g, "ribasso")
    r = Decimal(str(r)) if r is not None else p.ribasso
    punti = aumento_ribasso(r) if r is not None else ZERO
    v, f = _percentuale(importo, N.DEFINITIVA_SOPRA.valore + punti, "importo del contratto")
    norma, note = N.DEFINITIVA_SOPRA.norma, []
    if punti:
        f = f"10% + {perc(punti)} per il ribasso del {perc(r)} = {f}"
        norma += " e 2"
    if r is None:
        note.append("Ribasso non noto: se supera il 10% la garanzia aumenta. Scrivilo in «Ribasso %».")
    v, passi = _riduci(v, g)
    if passi:
        f, norma = "; ".join([f, *passi]), f"{norma}; art. 106 c. 8 (art. 117 c. 3)"
    return Dovuto(DOVUTA, cent(v), f, norma, note)


def _con_interessi(base: Decimal, mesi: int, anno: int, tassi: Mapping[int, Decimal], che: str) -> tuple[Decimal, str]:
    t = tasso(tassi, anno) or ZERO
    interessi = base * t / CENTO * mesi / 12
    return cent(base + interessi), f"{euro(base)} ({che}) + interessi legali {perc(t)} per {mesi} mesi ({euro(interessi)})"


def rct(somma: Decimal) -> Decimal:
    return cent(min(max(somma * N.RCT.valore / CENTO, N.RCT_MINIMO), N.RCT_MASSIMO))


def dovuto(p: Posizione, tipo: str, g: Any = None, tassi: Mapping[int, Decimal] | None = None, *, importo: Decimal | None = None, oggi: date | None = None) -> Dovuto:
    """Quanto si deve per una garanzia del `tipo` sul contratto. [g]: la riga del registro (scelte dell'ufficio); [importo]: al posto di quello aggiornato."""
    tassi, oggi = tassi or {}, oggi or date.today()
    if _g(g, "importo_dovuto") is not None:
        return Dovuto(DOVUTA, cent(g.importo_dovuto), "scritto dall'ufficio nel registro", "", manuale=True, massimale_rct=None)
    if p.codice_appalti != R.C36:
        perche = "il contratto segue il D.Lgs. 50/2016" if p.codice_appalti == R.C50 else "il codice dei contratti applicabile non è indicato"
        return Dovuto(NON_CALCOLATA, note=[SENZA_REGOLE + perche + ". Se conosci l'importo scrivilo in «Importo dovuto»."])
    v = importo if importo is not None else p.aggiornato
    if tipo == M.PROFESSIONALE or tipo == M.ALTRA:
        return Dovuto(NON_CALCOLATA, note=["L'importo è nel contratto o nel disciplinare: scrivilo in «Importo dovuto»."])
    if tipo in (M.ANTICIPAZIONE, M.RATA_SALDO):
        return _somme(p, tipo, g, tassi, v, oggi)
    if tipo == M.PROVVISORIA:
        v = p.importo_base if p.importo_base is not None else v
        v = v + (p.opzioni or ZERO) if v is not None else None
    if v is None:
        return Dovuto(NON_CALCOLATA, note=["Manca l'importo del contratto."])
    if tipo == M.DEFINITIVA:
        return _definitiva(p, g, v)
    if tipo == M.PROVVISORIA:
        m = N.PROVVISORIA_SOTTO if p.sotto_soglia else N.PROVVISORIA_SOPRA
        x, f = _percentuale(v, m.valore, "valore della procedura")
        if p.sotto_soglia:
            return Dovuto(DA_VALUTARE, cent(x), f, m.norma, ["Sotto soglia di regola non si chiede; se chiesta è al massimo l'1%."])
        x, passi = _riduci(x, g)
        return Dovuto(DOVUTA, cent(x), "; ".join([f, *passi]), m.norma + (" e 8" if passi else ""))
    if tipo in (M.BUON_ADEMPIMENTO, M.RISOLUZIONE):
        m = N.BUON_ADEMPIMENTO if tipo == M.BUON_ADEMPIMENTO else N.RISOLUZIONE
        x, f = _percentuale(v, m.valore, "importo del contratto")
        if tipo == M.RISOLUZIONE and x > N.RISOLUZIONE_MASSIMO:
            x, f = N.RISOLUZIONE_MASSIMO, f"{f}, fermato al massimo di {euro(N.RISOLUZIONE_MASSIMO)}"
        return Dovuto(DOVUTA, cent(x), f, m.norma, ["Solo per il contraente generale o, se previsto dal bando, oltre 100 milioni di euro."])
    if p.natura != R.LAVORI:
        return Dovuto(NON_DOVUTA if p.natura else DA_VALUTARE, norma=N.CAR, note=["Questa polizza è prevista per i lavori."])
    if tipo == M.CAR:
        return Dovuto(DA_VALUTARE if p.sotto_soglia else DOVUTA, cent(v), f"somma assicurata pari all'importo del contratto ({euro(v)}); RCT 5%, da {euro(N.RCT_MINIMO)} a {euro(N.RCT_MASSIMO)}",
                      N.CAR, ["Di norma: conta la somma indicata negli atti di gara."], massimale_rct=rct(v))  # fmt: skip
    if v < p.soglia * N.DECENNALE_SOGLIE:
        return Dovuto(NON_DOVUTA, norma=N.DECENNALE, note=[f"Serve per i lavori oltre il doppio della soglia europea ({euro(p.soglia * 2)})."])
    x, f = _percentuale(v, N.DECENNALE_MINIMO, "valore dell'opera")
    return Dovuto(DOVUTA, cent(x), f"almeno {f}, al massimo il {perc(N.DECENNALE_MASSIMO)}", N.DECENNALE, massimale_rct=rct(v))


def _somme(p: Posizione, tipo: str, g: Any, tassi: Mapping[int, Decimal], v: Decimal | None, oggi: date) -> Dovuto:
    base, note, stato = _g(g, "base_importo"), [], DOVUTA
    base = Decimal(str(base)) if base is not None else None
    dal = _g(g, "decorrenza") or oggi
    if tipo == M.RATA_SALDO:
        if base is None:
            return Dovuto(DA_VALUTARE, norma=N.NORMA_RATA, note=["Scrivi la rata di saldo in «Importo da garantire»."])
        x, f = _con_interessi(base, _g(g, "mesi_interessi") or N.MESI_RATA, dal.year, tassi, "rata di saldo")
        return Dovuto(DOVUTA, x, f, N.NORMA_RATA)
    if base is None:
        base = p.anticipazione
    if base is None:
        if v is None:
            return Dovuto(NON_CALCOLATA, note=["Manca l'importo dell'anticipazione."])
        base = v * N.ANTICIPAZIONE.valore / CENTO
        note.append(f"Importo dell'anticipazione non registrato: conto sul {perc(N.ANTICIPAZIONE.valore)} del contratto.")
        if g is None:
            stato = DA_VALUTARE
            note.insert(0, "Solo se l'anticipazione si paga.")
    mesi = _g(g, "mesi_interessi")
    if mesi is None:
        mesi = max(1, -(-(p.fine - dal).days // 30)) if p.fine and p.fine > dal else 12
        note.append(f"Mesi per il recupero stimati: {mesi} (il termine giusto è nel cronoprogramma).")
    x, f = _con_interessi(base, mesi, dal.year, tassi, "anticipazione")
    return Dovuto(stato, x, f, N.ANTICIPAZIONE.norma, note)


@dataclass
class Svincolo:
    """Quanto della garanzia si può svincolare oggi, in tutto."""

    percentuale: Decimal
    svincolabile: Decimal
    da_registrare: Decimal
    resta: Decimal
    formula: str
    norma: str
    totale: bool = False


def svincolo(p: Posizione, g: Any) -> Svincolo | None:
    """None se non c'è niente da calcolare (altro tipo, codice precedente, nessun avanzamento)."""
    if g.stato != M.ATTIVA or g.importo_prestato is None or p.codice_appalti != R.C36 or g.tipo not in (M.DEFINITIVA, M.ANTICIPAZIONE):
        return None
    iniziale, gia = Decimal(str(g.importo_prestato)), Decimal(str(g.svincolato or 0))
    totale = False
    if g.tipo == M.DEFINITIVA:
        norma = N.SVINCOLO_MASSIMO.norma
        if p.certificato:
            q, f, totale = CENTO, f"collaudo o regolare esecuzione del {p.certificato:%d/%m/%Y}: si svincola il residuo", True
        elif p.sal is not None and p.aggiornato:
            avanzamento = p.sal / p.aggiornato * CENTO
            q = min(avanzamento, N.SVINCOLO_MASSIMO.valore)
            f = f"avanzamento {euro(p.sal)} su {euro(p.aggiornato)} = {perc(avanzamento)}" + (f", fermato all'{perc(q)}" if avanzamento > q else "")
        else:
            return None
    else:
        base = Decimal(str(g.base_importo)) if g.base_importo else p.anticipazione
        if not base or p.recuperato is None:
            return None
        q, norma = min(p.recuperato / base * CENTO, CENTO), N.ANTICIPAZIONE.norma
        f, totale = f"anticipazione recuperata {euro(p.recuperato)} su {euro(base)} = {perc(q)}", q == CENTO
    v = cent(iniziale * q / CENTO)
    return Svincolo(q, v, max(ZERO, cent(v - gia)), cent(iniziale - v), f"{f}; {perc(q)} di {euro(iniziale)} = {euro(v)}", norma, totale)
