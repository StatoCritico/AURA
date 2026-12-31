"""Parti comuni di DOCFAP e DIP (31/12/2026): soglie di legge, tipi d'intervento (progetto.yaml), risposte e controlli.

Le soglie stanno in [NORME] con riferimento e date; quella europea è in common/procedimento/regole.SOGLIE.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from common.contabilita.numeri import euro
from common.procedimento.regole import LAVORI, SERVIZI, soglia
from common.redazione.base import Domanda, Raccolta, Sezione
from common.redazione.dati_sede import DatiSede

# --------------------------------------------------------------------------- norme

CODICE = "del D.Lgs. 36/2023"
ALL_I7 = "D.Lgs. 36/2023, allegato I.7"


@dataclass(frozen=True)
class Norma:
    valore: Any
    riferimento: str
    dal: date
    al: date | None = None


INIZIO = date(2023, 7, 1)  # efficacia del D.Lgs. 36/2023 (art. 229)
NORME: dict[str, tuple[Norma, ...]] = {
    "docfap_facoltativo": (Norma(Decimal(150_000), f"{ALL_I7}, art. 2, comma 6", INIZIO),),
    "bim": (Norma(Decimal(2_000_000), f"art. 43, comma 1, {CODICE}", date(2025, 1, 1)),),
    "lavori_diretto": (Norma(Decimal(150_000), f"art. 50, comma 1, lettera a), {CODICE}", INIZIO),),
    "lavori_dieci": (Norma(Decimal(1_000_000), f"art. 50, comma 1, lettere c) e d), {CODICE}", INIZIO),),
    "servizi_diretto": (Norma(Decimal(140_000), f"art. 50, comma 1, lettera b), {CODICE}", INIZIO),),
    "imprevisti": (Norma((Decimal(5), Decimal(10)), f"{ALL_I7}, art. 5, comma 2", INIZIO),),  # % dei lavori, sicurezza compresa
    "cam_edilizia": (Norma("D.M. 24/11/2025 (criteri ambientali minimi per l'edilizia, in vigore dal 02/02/2026)", f"art. 57, comma 2, {CODICE}", date(2026, 2, 2)),
                     Norma("D.M. 23/06/2022, n. 256 (criteri ambientali minimi per l'edilizia)", f"art. 57, comma 2, {CODICE}", INIZIO, date(2026, 2, 1))),
    # dal 01/12/2026 il D.L. 220/2026 ha riscritto l'art. 193 e l'art. 6-bis dell'allegato I.7: niente prelazione, studio di fattibilità con PEF
    "finanza_progetto": (Norma("Proposta con studio di fattibilità e piano economico-finanziario, senza prelazione del promotore",
                               f"art. 193 {CODICE} e allegato I.7, art. 6-bis, come sostituiti dal D.L. 220/2026 (verificare la conversione in legge)", date(2026, 12, 1)),
                         Norma("Finanza di progetto secondo il testo allora vigente", f"art. 193 {CODICE}", INIZIO, date(2026, 11, 30))),
}  # fmt: skip


def norma(chiave: str, giorno: date | None = None) -> Norma:
    giorno = giorno or date.today()
    return next((n for n in NORME[chiave] if n.dal <= giorno and (n.al is None or giorno <= n.al)), NORME[chiave][-1])


def docfap_dovuto(lavori: Decimal | None, giorno: date | None = None) -> str:
    """Se il DOCFAP è obbligatorio, facoltativo o non previsto per questo importo dei lavori."""
    if lavori is None:
        return "Importo dei lavori non indicato: non si può dire se il DOCFAP è obbligatorio."
    limite, minimo = soglia(LAVORI, giorno), norma("docfap_facoltativo", giorno).valore
    if lavori >= limite:
        return f"DOCFAP obbligatorio: lavori pari o sopra la soglia europea di {eur(limite)} ({ALL_I7}, art. 2, comma 5)."
    if lavori > minimo:
        return f"DOCFAP facoltativo: lavori sopra {eur(minimo)} e sotto la soglia europea di {eur(limite)} ({ALL_I7}, art. 2, comma 6)."
    return f"DOCFAP non previsto per lavori fino a {eur(minimo)} ({ALL_I7}, art. 2, comma 6): si può redigere per scelta."


def bim_dovuto(lavori: Decimal | None, *, manutenzione: bool | None, vincolato: bool | None, giorno: date | None = None) -> tuple[bool | None, str]:
    """(dovuto, motivo) dei metodi di gestione informativa digitale; None = manca un dato."""
    giorno = giorno or date.today()
    n = norma("bim", giorno)
    if giorno < n.dal:
        return False, "L'obbligo decorre dal 01/01/2025."
    if manutenzione:
        return False, f"Manutenzione ordinaria o straordinaria: esclusa, salvo opere già eseguite con questi metodi ({n.riferimento})."
    if lavori is None:
        return None, "Importo dei lavori non indicato."
    limite = soglia(LAVORI, giorno) if vincolato else n.valore
    quale = "la soglia europea, perché l'edificio è un bene culturale," if vincolato else "la soglia"
    if lavori > limite:
        return True, f"Dovuti, per lavori sopra {quale} di {eur(limite)} ({n.riferimento})."
    return False, f"Non dovuti, per lavori fino a {quale} di {eur(limite)} ({n.riferimento}). Si possono usare per scelta."


def procedura_lavori(importo: Decimal | None, giorno: date | None = None) -> str:
    if importo is None:
        return "Importo non indicato: procedura da definire."
    diretto, dieci, europea = norma("lavori_diretto", giorno).valore, norma("lavori_dieci", giorno).valore, soglia(LAVORI, giorno)
    if importo < diretto:
        return f"Affidamento diretto: lavori sotto {eur(diretto)} (art. 50, comma 1, lettera a), {CODICE})."
    if importo < dieci:
        return f"Procedura negoziata senza bando con almeno 5 operatori: lavori sotto {eur(dieci)} (art. 50, comma 1, lettera c), {CODICE})."
    if importo < europea:
        return f"Procedura negoziata senza bando con almeno 10 operatori, o procedura ordinaria: lavori sotto {eur(europea)} (art. 50, comma 1, lettera d), {CODICE})."
    return f"Procedura aperta o altra procedura ordinaria: lavori pari o sopra la soglia europea di {eur(europea)} (art. 71 {CODICE})."


def procedura_progettazione(importo: Decimal | None, giorno: date | None = None) -> str:
    if importo is None:
        return "Importo dell'incarico non indicato: procedura da definire."
    diretto, europea = norma("servizi_diretto", giorno).valore, soglia(SERVIZI, giorno)
    oepv = f"con l'offerta economicamente più vantaggiosa (art. 108, comma 2, {CODICE})"
    if importo < diretto:
        return f"Affidamento diretto: incarico sotto {eur(diretto)} (art. 50, comma 1, lettera b), {CODICE})."
    if importo < europea:
        return f"Procedura negoziata con almeno 5 operatori: incarico sotto {eur(europea)} (art. 50, comma 1, lettera e), {CODICE}), {oepv}."
    return f"Procedura ordinaria: incarico pari o sopra {eur(europea)}, {oepv}."


# --------------------------------------------------------------------------- testi


def eur(v: Any) -> str:
    return "—" if v is None else f"{euro(Decimal(v))} €"


def num(v: Any, decimali: int = 2) -> str:
    """«1.234,5»: senza zeri inutili dopo la virgola."""
    if v is None:
        return "—"
    t = euro(Decimal(str(v)), decimali)
    return t.rstrip("0").rstrip(",") if "," in t else t


def quanti(n: int, uno: str, molti: str) -> str:
    """«1 unità catastale», «3 unità catastali»."""
    return f"{n} {uno if n == 1 else molti}"


def gma(v: date | None) -> str:
    return v.strftime("%d/%m/%Y") if v else "—"


def con_dopo(s: Sezione, *ids: str) -> Sezione:
    """La sezione va scritta dopo [ids], che il modello rilegge (campo `dopo` del motore, se c'è)."""
    if any(f.name == "dopo" for f in fields(Sezione)):
        s.dopo = ids  # type: ignore[attr-defined]
    return s


# --------------------------------------------------------------------------- tipi d'intervento


@cache
def configurazione() -> dict[str, Any]:
    return yaml.safe_load((Path(__file__).parent / "progetto.yaml").read_text("utf-8"))


def tipi() -> dict[str, dict[str, Any]]:
    return configurazione()["tipi"]


def ipotesi(nome: str) -> str:
    return str(configurazione()["parametri"][nome])


def tipo_da(soggetto: Mapping[str, Any]) -> str | None:
    """Il tipo d'intervento già risposto: il motore richiama `domande` dopo ogni invio con le risposte date finora."""
    v = (soggetto.get("risposte") or {}).get("tipo_intervento")
    return v if v in tipi() else None


def domande_tipo(codice: str | None) -> list[Domanda]:
    return [Domanda(q["codice"], q["testo"], q.get("tipo", "testo")) for q in (tipi()[codice]["domande"] if codice else [])]


def domanda_tipo() -> Domanda:
    return Domanda("tipo_intervento", "Che intervento è?", "scelta", tuple((k, v["nome"]) for k, v in tipi().items()), True,
                   "Decide obiettivi, norme, documenti e altre domande")  # fmt: skip


def scelta_sede(soggetto: Mapping[str, Any]) -> int | None:
    v = soggetto.get("sede_id")
    return int(v) if v else None


class Risposte:
    """Le risposte già convertite dal motore (Decimal, date, bool, str) con le domande a cui rispondono: chi non ha risposto porta
    l'ipotesi, e il codice sta in `_ipotesi`."""

    def __init__(self, domande: Iterable[Domanda], valori: Mapping[str, Any]):
        self.domande = {q.codice: q for q in domande}
        self.valori = valori
        self.ipotesi = [c for c in valori.get("_ipotesi") or [] if c in self.domande]

    def __call__(self, codice: str) -> Any:
        v = self.valori.get(codice)
        if isinstance(v, Decimal) and v < 0:  # importi, percentuali, anni e mesi: un valore negativo è un errore, vale come non dato
            return None
        return None if isinstance(v, str) and not v.strip() else v.strip() if isinstance(v, str) else v

    def etichetta(self, codice: str) -> str | None:
        """La voce scelta o il valore, in parole."""
        v = self(codice)
        if v is None:
            return None
        if isinstance(v, bool):
            return "sì" if v else "no"
        if isinstance(v, date):
            return gma(v)
        if isinstance(v, Decimal):
            return num(v)
        q = self.domande.get(codice)
        return next((e for k, e in q.opzioni if k == v), v) if q else v

    def senza_risposta(self, *codici: str) -> list[str]:
        return [f"Da verificare: {self.domande[c].testo}" for c in codici if c in self.domande and self(c) is None]

    def da_confermare(self, *codici: str) -> list[str]:
        """Le ipotesi usate al posto delle risposte."""
        return [f"Da verificare: {self.domande[c].testo} Ipotesi usata: {self.etichetta(c)}." for c in codici if c in self.ipotesi]


# --------------------------------------------------------------------------- documenti necessari


PRESENZE = {
    "catasto": lambda x: bool(x.catasto), "superfici": lambda x: bool(x.superfici.get("interna") or x.superfici.get("lorda")),
    "planimetrie": lambda x: bool(x.sede.get("planimetrie")), "bim": lambda x: bool(x.bim),
    "antincendio": lambda x: bool(x.attivita_pi or x.strutture_pi), "diagnosi": lambda x: bool(x.diagnosi), "ape": lambda x: bool(x.ape),
    "manutenzione": lambda x: bool(x.manutenzione.get("materie")),
}  # fmt: skip
_PERMESSO = {"catasto": ("catasto",), "superfici": ("sede",), "planimetrie": ("sede",), "bim": ("bim",), "antincendio": ("adeguamento", "attivita_pi"),
             "diagnosi": ("diagnosi",), "ape": ("ape",), "manutenzione": ("manutenzione",)}  # fmt: skip
IN_AURA, DICHIARATO, NASCOSTO = "In AURA", "Dichiarato presente da chi compila", "Non visibile con i tuoi permessi"


def documenti(elenco: Iterable[Mapping[str, Any]], dati: DatiSede | None, consegnati: str | None) -> tuple[list[list[str]], list[str]]:
    """(righe documento, necessario, situazione; elenco dei mancanti). [consegnati]: quelli che chi compila dichiara di avere, uno per riga."""
    dichiarati = [x.strip().lower() for x in (consegnati or "").splitlines() if len(x.strip()) > 3]
    righe, mancanti = [], []
    for x in elenco:
        nome, dato = x["nome"], x.get("dato")
        if any(t in nome.lower() or nome.lower() in t for t in dichiarati):
            stato = DICHIARATO
        elif dato and dati is not None and PRESENZE[dato](dati):
            stato = IN_AURA
        elif dato and dati is not None and any(not dati.visibile(k) for k in _PERMESSO[dato]):
            stato = NASCOSTO
        else:
            stato = "Manca in AURA" if dato else "Da reperire"
        righe.append([nome, "Sì" if x.get("necessario") else "Se pertinente", stato])
        if stato not in (IN_AURA, DICHIARATO):
            mancanti.append(f"{nome} ({'necessario' if x.get('necessario') else 'se pertinente'}): {stato[0].lower()}{stato[1:]}")
    return righe, mancanti


# --------------------------------------------------------------------------- controlli di qualità

SUPERATE = {  # citazioni da non lasciare in un documento nuovo -> che cosa usare
    "D.Lgs. 50/2016": "D.Lgs. 36/2023", "D.M. 26/06/2015": "D.M. 28/10/2025", "D.M. 11/10/2017": "D.M. 24/11/2025",
    "progetto definitivo": "progetto di fattibilità tecnica ed economica",
}  # fmt: skip
DA_CHATBOT = ("certamente", "ecco il testo", "spero che", "come modello di", "in qualità di intelligenza")
DICHIARAZIONE_IA = ("Bozza preparata con AURA. I dati e i calcoli vengono dagli archivi e dalle risposte indicate; parte dei testi può essere scritta da un "
                    "sistema di intelligenza artificiale, in funzione strumentale e di supporto (art. 14 della legge 132/2025). Chi firma verifica il documento e "
                    "ne assume la responsabilità.")  # fmt: skip


def sezione_firma(ruolo: str, dopo: str = "") -> Sezione:
    """In fondo al documento: AURA non firma e non compila il nome."""
    return Sezione("firma", "Uso dell'intelligenza artificiale e firma",
                   testo="\n".join(x for x in (DICHIARAZIONE_IA, f"{ruolo}: ______________________ (firma da apporre)", dopo) if x))  # fmt: skip


@dataclass
class Copertura:
    """Contenuti obbligatori: lettera -> (che cosa chiede la norma, id delle sezioni che lo contengono)."""

    norma: str
    voci: dict[str, tuple[str, tuple[str, ...]]] = field(default_factory=dict)

    def righe(self, sezioni: Iterable[Sezione]) -> list[list[str]]:
        titoli = {s.id: s.titolo for s in sezioni}
        return [[k, che, "; ".join(titoli[i] for i in ids if i in titoli) or "MANCA"] for k, (che, ids) in self.voci.items()]

    def mancanti(self, sezioni: Iterable[Sezione]) -> list[str]:
        return [f"Manca il contenuto della lettera {k} ({che}): {self.norma}" for k, che, dove in self.righe(sezioni) if dove == "MANCA"]


def controlla(r: Raccolta, copertura: Copertura | None = None, testi: Mapping[str, str] | None = None) -> list[str]:
    """Controlli di qualità sulla raccolta e, se ci sono, sui [testi] scritti ({id sezione: testo}): vuoto se è tutto a posto."""
    out = copertura.mancanti(r.sezioni) if copertura else []
    ids = [s.id for s in r.sezioni]
    out += [f"Sezione ripetuta: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if not any(DICHIARAZIONE_IA in s.testo for s in r.sezioni if s.id == "firma"):
        out.append("Manca la dichiarazione sull'uso dell'intelligenza artificiale")
    for s in r.sezioni:
        testo = (testi or {}).get(s.id, s.testo)
        if not testo.strip() and not s.tabelle:
            out.append(f"Sezione vuota: {s.titolo}")
        if re.search(r"\{\{|\$\{|\bNone\b|\bnan\b", testo):
            out.append(f"Segnaposto rimasto nel testo: {s.titolo}")
        basso = testo.lower()
        out += [f"Frase da togliere («{x}»): {s.titolo}" for x in DA_CHATBOT if x in basso]
        out += [f"Riferimento superato ({x}, ora {y}): {s.titolo}" for x, y in SUPERATE.items() if x.lower() in basso]
    return out
