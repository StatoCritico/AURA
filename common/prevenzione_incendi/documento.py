"""Documento di strategia antincendio (23/12/2026): dai testi dell'edizione (pi_testi) e dalle tabelle della strategia
(common/prevenzione_incendi/strategia.py) alla sequenza di blocchi da mostrare e da scrivere in Word.

Nei testi:
- `{{nome}}` è un segnaposto (SEGNAPOSTO; nel testo di una struttura anche SEGNAPOSTO_STRUTTURA);
- `[[tabella:nome]]`, da sola su una riga, è una tabella compilata da AURA (TABELLE);
- `**parole**` è grassetto; una riga che comincia con «- », «1. » o «a) » è una voce di elenco; ogni altra riga è un paragrafo.
Un segnaposto o una tabella sconosciuti restano visibili nel documento e finiscono nei problemi (`Documento.problemi`).

Blocchi: {"tipo": "titolo", "livello", "testo"}, {"tipo": "paragrafo", "testo"}, {"tipo": "elenco", "voci": [{"marca",
"testo"}]}, {"tipo": "tabella", "nome", "colonne": [{"titolo", "peso", "allinea"}], "righe": [{"celle", "stile"}], "nota"}
(stile: "gruppo" = una cella sola su tutta la riga, "totale"), {"tipo": "firma", "ruolo", "nome", "data"}.

Calcoli deterministici, nessuna IA; solo `carica` legge il database.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

from common.patrimonio.in_costruzione import Esclusioni, esclusioni
from common.patrimonio.province import PROVINCE
from common.prevenzione_incendi import fabbisogno as F
from common.prevenzione_incendi import strategia as S

SCHEMA = Path(__file__).parent / "dati" / "strategia_capitoli.yaml"
TITOLO = "Documento di strategia nei riguardi della sicurezza antincendio"
RUOLO_FIRMA = "Il Responsabile Tecnico Antincendio"
NON_NOTO = "……"  # valore che manca nei dati
VERSIONE_ISTANTANEA = 1

RE_SEGNAPOSTO = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
RE_TABELLA = re.compile(r"^\s*\[\[\s*tabella\s*:\s*([^\[\]]*?)\s*\]\]\s*$", re.I)
RE_ELENCO = re.compile(r"^\s*([-•]|\d{1,2}[.)]|[a-z]\))\s+(?=\S)")
RE_CODICE = re.compile(r"^[A-Z](\d+(\.\d+)*)?$")
RE_INDIRIZZO = re.compile(
    r"\b(via(?:le)?|v\.\s?le|piazz(?:a|ale)|p\.\s?z{1,2}a|p\.\s?le|corso|c\.\s?so|largo|strada|vicolo|vicoletto|contrada)\s+"
    r"(?=\S)", re.I)  # fmt: skip


# --------------------------------------------------------------------------- formati italiani

def data_it(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else NON_NOTO


def numero_it(v: Any, decimali: int = 0) -> str:
    if v is None:
        return NON_NOTO
    return f"{Decimal(str(v)):,.{decimali}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def mq_it(v: Any) -> str:
    """Superficie senza decimali inutili."""
    return numero_it(v, 0 if v is None or Decimal(str(v)) == Decimal(str(v)).to_integral_value() else 2)


def euro(v: Any) -> str:
    return NON_NOTO if v is None else f"€ {numero_it(v, 2)}"


# --------------------------------------------------------------------------- dati

@dataclass(frozen=True)
class SedeDoc:
    id: int
    denominazione: str
    indirizzo: str | None = None
    comune: str | None = None
    provincia: str | None = None
    ambito: str | None = None
    ambito_numero: int = 100
    posti_letto: int | None = None

    @property
    def sigla(self) -> str:
        return self.provincia or self.ambito or ""

    @property
    def nome_ambito(self) -> str:
        """Nel documento l'ambito è la provincia; senza provincia vale l'ambito di AURA."""
        return PROVINCE.get(self.provincia or "", "").replace("i'-", "ì-") or self.ambito or "senza ambito"


@dataclass
class Dati:
    """Tutto quello che serve a un'edizione: solo righe valide."""

    edizione: Any
    testi: list[Any] = field(default_factory=list)
    sedi: dict[int, SedeDoc] = field(default_factory=dict)
    righe: dict[str, list[Any]] = field(default_factory=dict)  # tabella -> righe
    oggi: date = field(default_factory=date.today)
    in_costruzione: Esclusioni = field(default_factory=Esclusioni)  # sedi e padiglioni fuori dal documento: si dicono a video, non nel testo

    def __getitem__(self, tabella: str) -> list[Any]:
        return self.righe.get(tabella) or []

    @property
    def anno(self) -> int:
        return self.edizione.anno

    @cached_property
    def strutture(self) -> list[Any]:
        """Strutture del documento nell'ordine di stampa: ambito, ordine, nome."""

        def chiave(s):
            sede = self.sedi.get(s.sede_id)
            return (self._ordine_ambito(sede), s.ordine if s.ordine is not None else 9999, s.denominazione or "")

        return sorted((s for s in self["pi_strutture"] if s.nel_documento is not False), key=chiave)

    @cached_property
    def _primo_numero(self) -> dict[str, int]:
        primi: dict[str, int] = {}
        for s in self.sedi.values():
            primi[s.nome_ambito] = min(primi.get(s.nome_ambito, 100), s.ambito_numero)
        return primi

    def _ordine_ambito(self, sede: SedeDoc | None) -> tuple[int, str]:
        return (self._primo_numero[sede.nome_ambito], sede.nome_ambito) if sede else (100, "")

    @property
    def ospedali(self) -> list[Any]:
        return [s for s in self.strutture if s.tipologia == S.OSPEDALE]

    @property
    def territorio(self) -> list[Any]:
        return [s for s in self.strutture if s.tipologia != S.OSPEDALE]

    @cached_property
    def squadre(self) -> list[Any]:
        return sorted(self["pi_sgsa"], key=lambda r: (self._ordine_ambito(self.sedi.get(r.sede_id)),
                                                      r.ordine if r.ordine is not None else 9999, r.denominazione or ""))  # fmt: skip

    @cached_property
    def gruppo(self) -> list[Any]:
        """Chi è nel gruppo di lavoro alla fine dell'anno del documento (o oggi, se l'anno non è finito)."""
        giorno = min(self.oggi, date(self.anno, 12, 31))
        return sorted((c for c in self["pi_gruppo"] if (c.al is None or c.al > giorno) and (c.dal is None or c.dal <= giorno)),
                      key=lambda c: (c.ordine if c.ordine is not None else 9999, S.RUOLI_GRUPPO.index(c.ruolo)
                                     if c.ruolo in S.RUOLI_GRUPPO else 9, c.nome or ""))  # fmt: skip

    @cached_property
    def addetti(self) -> Any | None:
        """Ultimo totale degli addetti entro la fine dell'anno del documento."""
        righe = [a for a in self["pi_addetti"] if a.data and a.data.year <= self.anno]
        return max(righe, key=lambda a: a.data, default=None)

    def scadenza(self, tipologia: str, step: int, percorso: str = "Tutti") -> Any | None:
        return next((x for x in self["pi_scadenze_legge"] if (x.tipologia, x.step, x.percorso) == (tipologia, step, percorso)), None)

    def scadenze_di(self, struttura: Any) -> list[Any]:
        """Scadenze che valgono per la struttura: quelle del suo percorso, se ne ha di proprie, altrimenti quelle di tutti."""
        della_tipologia = [x for x in self["pi_scadenze_legge"] if x.tipologia == struttura.tipologia]
        proprie = [x for x in della_tipologia if x.percorso == struttura.percorso]
        return sorted(proprie or [x for x in della_tipologia if x.percorso == "Tutti"], key=lambda x: x.step)

    def dell_anno(self, tabella: str, anno: int) -> list[Any]:
        return [r for r in self[tabella] if r.anno == anno]

    @cached_property
    def stime(self) -> list[Any]:
        """Le stime dell'anno del documento o, se non ce ne sono, le ultime comunicate prima."""
        anni = [r.anno for r in self["pi_stime"] if r.anno and r.anno <= self.anno]
        return self.dell_anno("pi_stime", max(anni)) if anni else []

    # --- importi

    def fabbisogno(self, strutture: Iterable[Any], step: int | None = None) -> Decimal | None:
        """Interventi da finire delle strutture, tutti o quelli di uno step, con le regole di fabbisogno.py (step vuoto =
        adeguamento completo; esclusi i completati e quelli già contati altrove). None: nessun importo."""
        per_id = {s.id: s for s in strutture}
        importi = []
        for i in self["pi_interventi"]:
            s = per_id.get(i.struttura_id)
            if s is None or i.importo is None or i.compreso_altrove or i.stato == F.COMPLETATO:
                continue
            if step is not None:
                scadenza = F.scadenza_intervento(s, i.step, self["pi_scadenze_legge"])
                if scadenza is None or scadenza["step"] != step:
                    continue
            importi.append(i.importo)
        return somma(importi)

    def formazione_prevista(self) -> Decimal | None:
        return somma(r.costo_previsto for r in self.dell_anno("pi_formazione", self.anno + 1))

    def spese_previste(self) -> list[tuple[str, Decimal | None, str | None]]:
        """Spese del SGSA dell'anno dopo: la formazione dai corsi previsti (se non è già una voce) e le altre voci."""
        voci = [(r.voce, r.previsto, r.descrizione) for r in self.dell_anno("pi_spese_sgsa", self.anno + 1)]
        formazione = self.formazione_prevista()
        if formazione is not None and not any("formazione" in (v[0] or "").lower() for v in voci):
            voci.insert(0, ("Formazione – corsi antincendio", formazione, None))
        return voci


def somma(valori: Iterable[Any]) -> Decimal | None:
    noti = [Decimal(str(v)) for v in valori if v is not None]
    return sum(noti, Decimal(0)) if noti else None


# --------------------------------------------------------------------------- segnaposto

@dataclass(frozen=True)
class Segnaposto:
    descrizione: str
    valore: Callable[..., str]
    gruppo: str


def _conta(stati: tuple[str, ...], ospedali: bool = False) -> Callable[[Dati], str]:
    return lambda d: str(sum(s.stato in stati for s in (d.ospedali if ospedali else d.territorio)))


def _scadenza(tipologia: str, step: int, anno: bool = False) -> Callable[[Dati], str]:
    def valore(d: Dati) -> str:
        x = d.scadenza(tipologia, step)
        return NON_NOTO if x is None else str(x.scadenza.year) if anno else data_it(x.scadenza)

    return valore


def _anno_fine(d: Dati) -> str:
    anni = [x.scadenza.year for x in d["pi_scadenze_legge"] if x.scadenza and x.scadenza.year > d.anno]
    return str(max(anni, default=d.anno + 3))


def _rta(d: Dati) -> str:
    return d.edizione.responsabile or next((c.nome for c in d.gruppo if c.ruolo == "RTA"), None) or NON_NOTO


def _squadre(d: Dati, campo: str = "addetti_squadra") -> str:
    totale = somma(getattr(r, campo) for r in d.squadre)
    return NON_NOTO if totale is None else numero_it(totale)


_GEN, _STR, _SGSA, _SOLDI, _LEGGE = "Documento", "Strutture", "SGSA", "Importi", "Scadenze di legge"
SEGNAPOSTO: dict[str, Segnaposto] = {
    "anno": Segnaposto("Anno del documento", lambda d: str(d.anno), _GEN),
    "anno_precedente": Segnaposto("Anno prima", lambda d: str(d.anno - 1), _GEN),
    "anno_successivo": Segnaposto("Anno dopo (previsioni)", lambda d: str(d.anno + 1), _GEN),
    "anno_fine_programma": Segnaposto("Anno dell'ultima scadenza di legge", _anno_fine, _GEN),
    "rta": Segnaposto("Responsabile tecnico antincendio", _rta, _GEN),
    "n_strutture_territoriali": Segnaposto("Strutture territoriali nel documento", lambda d: str(len(d.territorio)), _STR),
    "n_strutture_adeguate": Segnaposto("Strutture territoriali adeguate", _conta(("Adeguata",)), _STR),
    "n_strutture_parziali": Segnaposto("Strutture territoriali parzialmente adeguate", _conta(("Parzialmente adeguata",)), _STR),
    "n_strutture_lavori_in_corso": Segnaposto("Strutture territoriali con lavori in corso", _conta(("Lavori in corso",)), _STR),
    "n_strutture_non_adeguate": Segnaposto(
        "Strutture territoriali non adeguate (allineate, prossime o non allineate)",
        _conta(("Allineata", "Prossima all'allineamento", "Non allineata")), _STR),
    "n_strutture_non_soggette": Segnaposto("Strutture territoriali non soggette", _conta(("Non soggetta",)), _STR),
    "n_ospedali": Segnaposto("Strutture con oltre 25 posti letto", lambda d: str(len(d.ospedali)), _STR),
    "n_ospedali_adeguati": Segnaposto("Ospedali adeguati", _conta(("Adeguata",), True), _STR),
    "n_ospedali_allineati": Segnaposto("Ospedali allineati alle scadenze", _conta(("Allineata",), True), _STR),
    "totale_addetti": Segnaposto("Addetti antincendio designati", lambda d: numero_it(d.addetti and d.addetti.totale), _SGSA),
    "atto_addetti": Segnaposto("Atto di designazione degli addetti", lambda d: (d.addetti and d.addetti.atto) or NON_NOTO, _SGSA),
    "data_addetti": Segnaposto("Data del totale degli addetti", lambda d: data_it(d.addetti and d.addetti.data), _SGSA),
    "totale_squadre": Segnaposto("Somma degli addetti delle squadre (SQA)", _squadre, _SGSA),
    "totale_compartimento": Segnaposto("Somma degli addetti di compartimento", lambda d: _squadre(d, "addetti_compartimento"), _SGSA),
    "n_strutture_sgsa": Segnaposto("Strutture soggette a SGSA", lambda d: str(len(d.squadre)), _SGSA),
    "spesa_formazione": Segnaposto("Formazione: costo sostenuto nell'anno", lambda d: euro(
        somma(r.costo_sostenuto for r in d.dell_anno("pi_formazione", d.anno))), _SOLDI),
    "spesa_formazione_prevista": Segnaposto("Formazione: costo previsto per l'anno dopo", lambda d: euro(d.formazione_prevista()), _SOLDI),
    "spesa_sgsa_prevista": Segnaposto("SGSA: spesa totale prevista per l'anno dopo", lambda d: euro(
        somma(v for _, v, _ in d.spese_previste())), _SOLDI),
    "fabbisogno_step2": Segnaposto("Ospedali: interventi da finire per lo step 2", lambda d: euro(d.fabbisogno(d.ospedali, 2)), _SOLDI),
    "fabbisogno_step3": Segnaposto("Ospedali: interventi da finire per lo step 3", lambda d: euro(d.fabbisogno(d.ospedali, 3)), _SOLDI),
    "fabbisogno_step4": Segnaposto("Ospedali: interventi per l'adeguamento completo (step 4)", lambda d: euro(d.fabbisogno(d.ospedali, 4)), _SOLDI),
    "fabbisogno_ospedali": Segnaposto("Ospedali: tutti gli interventi da finire", lambda d: euro(d.fabbisogno(d.ospedali)), _SOLDI),
    "fabbisogno_territorio": Segnaposto("Territorio: interventi da finire", lambda d: euro(d.fabbisogno(d.territorio)), _SOLDI),
    "scadenza_step2": Segnaposto("Oltre 25 posti letto: scadenza dello step 2", _scadenza(S.OSPEDALE, 2), _LEGGE),
    "scadenza_step3": Segnaposto("Oltre 25 posti letto: scadenza dello step 3", _scadenza(S.OSPEDALE, 3), _LEGGE),
    "scadenza_step4": Segnaposto("Oltre 25 posti letto: scadenza dello step 4", _scadenza(S.OSPEDALE, 4), _LEGGE),
    "anno_step3": Segnaposto("Oltre 25 posti letto: anno dello step 3", _scadenza(S.OSPEDALE, 3, True), _LEGGE),
    "anno_step4": Segnaposto("Oltre 25 posti letto: anno dello step 4", _scadenza(S.OSPEDALE, 4, True), _LEGGE),
    "scadenza_ambulatori_piccoli": Segnaposto("Ambulatori 500-1000 m²: ultima scadenza", _scadenza(S.AMB_PICCOLO, 3), _LEGGE),
    "scadenza_ambulatori_grandi": Segnaposto("Ambulatori oltre 1000 m²: ultima scadenza", _scadenza(S.AMB_GRANDE, 3), _LEGGE),
}  # fmt: skip


def _step_struttura(step: int, anno: bool = False) -> Callable[[Dati, Any], str]:
    def valore(d: Dati, s: Any) -> str:
        x = next((x for x in d.scadenze_di(s) if x.step == step), None)
        return NON_NOTO if x is None else str(x.scadenza.year) if anno else data_it(x.scadenza)

    return valore


_QUI = "Solo nel testo di una struttura"
SEGNAPOSTO_STRUTTURA: dict[str, Segnaposto] = {
    "superficie": Segnaposto("Superficie in m²", lambda d, s: mq_it(s.superficie_mq), _QUI),
    "posti_letto": Segnaposto("Posti letto (se vuoti, quelli della sede)", lambda d, s: numero_it(posti_letto(d, s)), _QUI),
    "data_scia": Segnaposto("Data della SCIA finale", lambda d, s: data_it(s.data_scia_finale), _QUI),
    "prossima_scadenza": Segnaposto("Prossima scadenza periodica di SCIA o CPI", lambda d, s: data_it(s.prossima_scadenza), _QUI),
    "scadenza_1": Segnaposto("Scadenza di legge dello step 1", _step_struttura(1), _QUI),
    "scadenza_2": Segnaposto("Scadenza di legge dello step 2", _step_struttura(2), _QUI),
    "scadenza_3": Segnaposto("Scadenza di legge dello step 3", _step_struttura(3), _QUI),
    "scadenza_4": Segnaposto("Scadenza di legge dello step 4", _step_struttura(4), _QUI),
    "importo_step2": Segnaposto("Interventi da finire per lo step 2", lambda d, s: euro(d.fabbisogno([s], 2)), _QUI),
    "importo_step3": Segnaposto("Interventi da finire per lo step 3", lambda d, s: euro(d.fabbisogno([s], 3)), _QUI),
    "importo_step4": Segnaposto("Interventi per l'adeguamento completo", lambda d, s: euro(d.fabbisogno([s], 4)), _QUI),
    "importo_totale": Segnaposto("Tutti gli interventi da finire", lambda d, s: euro(d.fabbisogno([s])), _QUI),
}  # fmt: skip


def posti_letto(d: Dati, s: Any) -> int | None:
    if s.posti_letto is not None:
        return s.posti_letto
    sede = d.sedi.get(s.sede_id)
    return sede.posti_letto if sede and s.padiglione_id is None else None


# --------------------------------------------------------------------------- composizione

@dataclass
class Documento:
    intestazione: dict[str, Any]
    blocchi: list[dict[str, Any]]
    problemi: list[dict[str, Any]]  # come i controlli: gravita, codice, messaggio, tabella, id, campo

    def istantanea(self) -> dict[str, Any]:
        return {"versione": VERSIONE_ISTANTANEA, "intestazione": self.intestazione, "blocchi": self.blocchi}


ERRORE, AVVISO = "errore", "avviso"


def problema(gravita: str, codice: str, messaggio: str, tabella: str, id_: Any = None, campo: str | None = None) -> dict[str, Any]:
    return {"gravita": gravita, "codice": codice, "messaggio": messaggio, "tabella": tabella, "id": id_, "campo": campo}


def nome_testo(t: Any) -> str:
    return f"{t.codice} «{t.titolo}»" if RE_CODICE.match(t.codice or "") else f"«{t.titolo}»"


def nome_e_indirizzo(d: Dati, riga: Any) -> str:
    """Nome nel documento e, se non c'è già, l'indirizzo della sede con il comune."""
    nome, sede = riga.denominazione or "", d.sedi.get(riga.sede_id)
    if RE_INDIRIZZO.search(nome) or sede is None:
        return nome
    parti = [nome, *([sede.indirizzo] if sede.indirizzo else [])]
    if sede.comune and sede.comune.lower() not in ", ".join(parti).lower():
        parti.append(sede.comune)
    return ", ".join(parti)


def testo_stato(d: Dati, s: Any) -> str:
    """Frase per una struttura senza testo: stato dichiarato e scadenze di legge passate."""
    if s.stato == "Adeguata":
        return "Struttura adeguata." + (f" SCIA finale del {data_it(s.data_scia_finale)}." if s.data_scia_finale else "")
    if s.stato == "Non soggetta":
        return "Struttura non soggetta."
    testo = f"{s.stato}." if s.stato else NON_NOTO
    if s.step_raggiunto is None:
        return testo
    passate = [x for x in d.scadenze_di(s) if x.scadenza <= d.oggi and x.step <= 4]  # il 5 è un adempimento, non uno step
    si = [data_it(x.scadenza) for x in passate if x.step <= s.step_raggiunto]
    no = [data_it(x.scadenza) for x in passate if x.step > s.step_raggiunto]
    if si:
        testo += f" Raggiunto lo step con scadenza {si[-1]}."
    if no:
        testo += f" Da raggiungere: scadenz{'a' if len(no) == 1 else 'e'} {' e '.join(no)}."
    return testo


ROMANI = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}  # nel documento: III step = 2027, IV step = 2029


class Compositore:
    def __init__(self, d: Dati):
        self.d = d
        self.problemi: list[dict[str, Any]] = []

    # --- testi

    def sostituisci(self, testo: str, origine: tuple[str, Any, str, str], struttura: Any | None = None) -> str:
        """Il testo con i valori dei segnaposto. [origine]: tabella, id, campo, nome per l'utente."""
        tabella, id_, campo, nome = origine

        def valore(m: re.Match) -> str:
            chiave = m[1].lower()
            if chiave in SEGNAPOSTO:
                v = SEGNAPOSTO[chiave].valore(self.d)
            elif chiave in SEGNAPOSTO_STRUTTURA and struttura is not None:
                v = SEGNAPOSTO_STRUTTURA[chiave].valore(self.d, struttura)
            else:
                motivo = "vale solo nel testo di una struttura" if chiave in SEGNAPOSTO_STRUTTURA else "sconosciuto"
                self.problemi.append(problema(ERRORE, "segnaposto_ignoto", f"{nome}: segnaposto {{{{{m[1]}}}}} {motivo}", tabella, id_, campo))
                return m[0]
            if v == NON_NOTO:
                self.problemi.append(problema(AVVISO, "valore_mancante",
                                              f"{nome}: manca il valore di {{{{{chiave}}}}}, nel documento restano i puntini", tabella, id_, campo))  # fmt: skip
            return v

        uscita = RE_SEGNAPOSTO.sub(valore, testo)
        senza = RE_SEGNAPOSTO.sub("", testo)
        if "{{" in senza or "}}" in senza:
            self.problemi.append(problema(ERRORE, "segnaposto_ignoto", f"{nome}: parentesi {{{{ }}}} non chiuse", tabella, id_, campo))
        return uscita

    def blocchi(self, testo: str | None, origine: tuple[str, Any, str, str], livello: int = 1, struttura: Any | None = None) -> list[dict[str, Any]]:
        """Paragrafi, elenchi e tabelle di un testo; [livello]: quello del suo titolo."""
        tabella, id_, campo, nome = origine
        uscita: list[dict[str, Any]] = []
        for riga in (testo or "").replace("\r\n", "\n").split("\n"):
            if not riga.strip():
                continue
            if m := RE_TABELLA.match(riga):
                chiave = m[1].lower()
                if chiave not in TABELLE or struttura is not None:
                    motivo = "non si può mettere nel testo di una struttura" if chiave in TABELLE else "sconosciuta"
                    self.problemi.append(problema(ERRORE, "tabella_ignota", f"{nome}: tabella «{m[1]}» {motivo}", tabella, id_, campo))
                    uscita.append({"tipo": "paragrafo", "testo": riga.strip()})
                    continue
                compilata = TABELLE[chiave].compila(self, livello)
                if not compilata:
                    self.problemi.append(problema(AVVISO, "tabella_vuota", f"{nome}: la tabella «{TABELLE[chiave].titolo}» è vuota",
                                                  TABELLE[chiave].fonte))  # fmt: skip
                    compilata = [{"tipo": "paragrafo", "testo": TABELLE[chiave].vuota}]
                uscita += compilata
                continue
            if "[[" in riga or "]]" in riga:
                self.problemi.append(problema(ERRORE, "tabella_ignota", f"{nome}: la tabella «{riga.strip()[:60]}» deve stare da sola "
                                              "su una riga, scritta [[tabella:nome]]", tabella, id_, campo))  # fmt: skip
            riga = self.sostituisci(riga.strip(), origine, struttura)
            if m := RE_ELENCO.match(riga):
                voce = {"marca": "•" if m[1] in "-•" else m[1], "testo": riga[m.end():]}
                if uscita and uscita[-1]["tipo"] == "elenco":
                    uscita[-1]["voci"].append(voce)
                else:
                    uscita.append({"tipo": "elenco", "voci": [voce]})
            else:
                uscita.append({"tipo": "paragrafo", "testo": riga})
        return uscita

    def cella(self, s: Any) -> str:
        """Testo della struttura in una cella della tabella del territorio."""
        if not (s.descrizione or "").strip():
            return testo_stato(self.d, s)
        righe = []
        for b in self.blocchi(s.descrizione, ("pi_strutture", s.id, "descrizione", s.denominazione), struttura=s):
            righe += [f"{v['marca']} {v['testo']}" for v in b["voci"]] if b["tipo"] == "elenco" else [b["testo"]]
        return "\n".join(righe)

    # --- documento

    def componi(self) -> Documento:
        d, e = self.d, self.d.edizione
        blocchi: list[dict[str, Any]] = []
        for t in sorted(d.testi, key=lambda t: (t.ordine if t.ordine is not None else 9999, t.id or 0)):
            nome = nome_testo(t)
            titolo = self.sostituisci(t.titolo or "", ("pi_testi", t.id, "titolo", nome))
            codice = f"{t.codice}) " if RE_CODICE.match(t.codice or "") else ""
            livello = min(4, max(1, t.livello or 1))
            blocchi.append({"tipo": "titolo", "livello": livello, "testo": codice + titolo})
            blocchi += self.blocchi(t.testo, ("pi_testi", t.id, "testo", nome), livello)
        blocchi.append({"tipo": "firma", "ruolo": RUOLO_FIRMA, "nome": _rta(d), "data": data_it(e.data_firma) if e.data_firma else None})
        intestazione = {"titolo": e.titolo or TITOLO, "anno": e.anno, "codice": e.codice, "revisione": e.revisione,
                        "data_revisione": data_it(e.data_revisione) if e.data_revisione else None}  # fmt: skip
        # lo stesso segnaposto ripetuto in un testo dà un problema solo
        unici = list({(p["codice"], p["messaggio"], p["id"]): p for p in self.problemi}.values())
        return Documento(intestazione, blocchi, unici)


def componi(d: Dati) -> Documento:
    return Compositore(d).componi()


# --------------------------------------------------------------------------- tabelle

@dataclass(frozen=True)
class TabellaDoc:
    titolo: str
    fonte: str  # tabella da cui viene: dove correggere
    compila: Callable[[Compositore, int], list[dict[str, Any]]]  # lista vuota: nessun dato
    vuota: str = "Nessun dato."


def _col(titolo: str, peso: int = 1, allinea: str = "sinistra") -> dict[str, Any]:
    return {"titolo": titolo, "peso": peso, "allinea": allinea}


def _tab(nome: str, colonne: list[dict[str, Any]], righe: list[Any], nota: str | None = None) -> list[dict[str, Any]]:
    """Blocco tabella; le righe sono liste di celle o dizionari già pronti ({"celle", "stile"})."""
    if not righe:
        return []
    pronte = [r if isinstance(r, dict) else {"celle": r, "stile": None} for r in righe]
    return [{"tipo": "tabella", "nome": nome, "colonne": colonne, "righe": pronte, "nota": nota}]


def _totale(*celle: str) -> dict[str, Any]:
    return {"celle": list(celle), "stile": "totale"}


def _gruppo_di_lavoro(c: Compositore, _: int) -> list[dict[str, Any]]:
    def unita(p):
        return " – ".join(x for x in (p.ruolo if p.ruolo not in (None, "Componente") else None, p.unita) if x)

    return _tab("gruppo_di_lavoro", [_col("Nome e cognome", 2), _col("Unità operativa", 3)], [[p.nome, unita(p)] for p in c.d.gruppo])


def _scadenze(nome: str, tipologie: tuple[str, ...]) -> Callable[[Compositore, int], list[dict[str, Any]]]:
    def compila(c: Compositore, _: int) -> list[dict[str, Any]]:
        righe: list[Any] = []
        for tipologia in tipologie:
            # gli adempimenti di dubbia lettura (step 5) restano nei controlli, non nel documento firmato
            sue = sorted((x for x in c.d["pi_scadenze_legge"] if x.tipologia == tipologia and not (x.da_verificare and x.step > 4)), key=lambda x: (x.percorso != "Tutti", x.percorso, x.step))
            percorso = None
            for x in sue:
                if x.percorso != percorso:
                    percorso = x.percorso
                    righe.append({"celle": [tipologia if percorso == "Tutti" else f"{tipologia} – {percorso}"], "stile": "gruppo"})
                scadenza = data_it(x.scadenza) + (f" (prima della proroga: {data_it(x.scadenza_precedente)})" if x.scadenza_precedente else "")
                righe.append([f"{ROMANI.get(x.step, x.step)} step", x.requisito or "", scadenza])
        return _tab(nome, [_col("Step", 1), _col("Requisito", 4), _col("Scadenza", 3)], righe)

    return compila


def _ospedali(c: Compositore, livello: int) -> list[dict[str, Any]]:
    """Paragrafi per ambito: titolo dell'ambito, nome dell'ospedale, superficie e posti letto, testo dell'ufficio."""
    uscita: list[dict[str, Any]] = []
    ambito = None
    for s in c.d.ospedali:
        sede = c.d.sedi.get(s.sede_id)
        nome_ambito = sede.nome_ambito if sede else "senza ambito"
        if nome_ambito != ambito:
            ambito = nome_ambito
            uscita.append({"tipo": "titolo", "livello": min(4, livello + 1), "testo": f"Ambito {ambito}"})
        uscita.append({"tipo": "paragrafo", "testo": f"**{s.denominazione}**", "unito": True})
        superficie = f"Superficie complessiva circa {mq_it(s.superficie_mq)} m²; " if s.superficie_mq is not None else ""
        letti = posti_letto(c.d, s)
        dati = superficie + (f"posti letto {numero_it(letti)}; " if letti is not None else "") + f"stato: {s.stato or NON_NOTO}."
        uscita.append({"tipo": "paragrafo", "testo": dati[:1].upper() + dati[1:]})
        if (s.descrizione or "").strip():
            uscita += c.blocchi(s.descrizione, ("pi_strutture", s.id, "descrizione", s.denominazione), livello + 1, s)
        else:
            uscita.append({"tipo": "paragrafo", "testo": testo_stato(c.d, s)})
    return uscita


def _territorio(c: Compositore, _: int) -> list[dict[str, Any]]:
    d = c.d
    brevi = {S.AMB_GRANDE: "Amb. oltre 1000 m²", S.AMB_PICCOLO: "Amb. 500-1000 m²"}
    righe = [[d.sedi[s.sede_id].sigla if s.sede_id in d.sedi else "", brevi.get(s.tipologia, s.tipologia or NON_NOTO),
              nome_e_indirizzo(d, s), c.cella(s)] for s in d.territorio]  # fmt: skip
    return _tab("territorio", [_col("Ambito", 3, "centro"), _col("Tipologia", 4), _col("Nome e indirizzo", 7), _col("Stato adeguamento", 9)], righe)


def _riepilogo_stati(c: Compositore, _: int) -> list[dict[str, Any]]:
    d = c.d
    righe: list[Any] = []
    for stato in S.STATI:
        o, t = (sum(s.stato == stato for s in x) for x in (d.ospedali, d.territorio))
        if o or t:
            righe.append([stato, str(o), str(t), str(o + t)])
    if righe:
        righe.append(_totale("Totale", str(len(d.ospedali)), str(len(d.territorio)), str(len(d.strutture))))
    return _tab("riepilogo_stati", [_col("Stato", 4), _col("Oltre 25 posti letto", 2, "centro"), _col("Territorio", 2, "centro"),
                                    _col("Totale", 2, "centro")], righe)  # fmt: skip


def _corso(r: Any) -> str:
    return (r.corso or "") + (f" ({r.ore} ore)" if r.ore else "") + (f"\nCodice corso {r.codice}" if r.codice else "")


def _formazione_svolta(c: Compositore, _: int) -> list[dict[str, Any]]:
    righe = [[_corso(r), numero_it(r.edizioni_svolte), euro(r.costo_sostenuto) if r.costo_sostenuto is not None else "–"]
             for r in c.d.dell_anno("pi_formazione", c.d.anno) if r.edizioni_svolte is not None or r.costo_sostenuto is not None]  # fmt: skip
    return _tab("formazione_svolta", [_col("Corso", 6), _col("Edizioni svolte", 2, "centro"), _col("Costo sostenuto", 3, "destra")], righe)


def _formazione_prevista(c: Compositore, _: int) -> list[dict[str, Any]]:
    d = c.d
    righe: list[Any] = [[_corso(r), numero_it(r.edizioni_previste), euro(r.costo_previsto) if r.costo_previsto is not None else "–"]
                        for r in d.dell_anno("pi_formazione", d.anno + 1)]  # fmt: skip
    if righe:
        righe.append(_totale(f"Spesa complessiva prevista nel {d.anno + 1}", "", euro(d.formazione_prevista())))
    return _tab("formazione_prevista", [_col("Corso", 6), _col("Edizioni previste", 2, "centro"), _col(f"Costo previsto {d.anno + 1}", 3, "destra")], righe)


def _sgsa_sinottico(c: Compositore, _: int) -> list[dict[str, Any]]:
    d = c.d
    if not d.squadre:
        return []

    def riga(nome, squadre):
        def totale(k):  # un dato che manca non è uno zero
            return "–" if any(getattr(r, k) is None for r in squadre) else numero_it(somma(getattr(r, k) for r in squadre) or 0)

        return [nome, totale("addetti_compartimento"), totale("addetti_squadra")]

    righe: list[Any] = [riga("Ospedali", [r for r in d.squadre if r.ospedale]),
                        riga("Altre strutture sanitarie", [r for r in d.squadre if not r.ospedale])]  # fmt: skip
    totale = riga("Totale", d.squadre)
    righe.append(_totale(*totale))
    note = []
    if d.addetti:
        note.append(f"Addetti antincendio designati: {numero_it(d.addetti.totale)} al {data_it(d.addetti.data)}"
                    + (f" ({d.addetti.atto})" if d.addetti.atto else "") + ".")  # fmt: skip
    formazione = somma(r.costo_sostenuto for r in d.dell_anno("pi_formazione", d.anno))
    if formazione is not None:
        note.append(f"Formazione: {euro(formazione)} sostenuti nel {d.anno}.")
    for r in d.dell_anno("pi_spese_sgsa", d.anno):
        if r.sostenuto is not None or r.descrizione:
            note.append(f"{r.voce}: " + "; ".join(x for x in (euro(r.sostenuto) if r.sostenuto is not None else None, r.descrizione) if x) + ".")
    return _tab("sgsa_sinottico", [_col("Struttura", 4), _col("Addetti di compartimento", 2, "centro"), _col("Squadra antincendio", 2, "centro")],
                righe, "\n".join(note).replace("..", ".") or None)  # fmt: skip


def _turni(giorno: int | None, notte: int | None) -> str:
    if giorno is None and notte is None:
        return "–"
    if giorno == notte or notte is None:
        return str(giorno)
    return "\n".join(f"{n} {quando}" for n, quando in ((giorno, "giorno"), (notte, "notte")) if n) or "0"


def _sgsa_strutture(c: Compositore, _: int) -> list[dict[str, Any]]:
    d = c.d
    righe: list[Any] = [[d.sedi[r.sede_id].sigla if r.sede_id in d.sedi else "", nome_e_indirizzo(d, r), numero_it(r.addetti_squadra),
                         _turni(r.tecnici_giorno, r.tecnici_notte), _turni(r.sanitari_giorno, r.sanitari_notte), r.locale_cge or ""]
                        for r in d.squadre]  # fmt: skip
    if righe:
        righe.append(_totale("", "Totale", _squadre(d), "", "", ""))
    return _tab("sgsa_strutture", [_col("Ambito", 2, "centro"), _col("Nome e indirizzo", 7), _col("Addetti SQA", 2, "centro"), _col("Tecnici", 2, "centro"),
                                   _col("Sanitari o amministrativi", 4, "centro"), _col("Locale CGE", 5)], righe)  # fmt: skip


def _stime(c: Compositore, _: int) -> list[dict[str, Any]]:
    righe = [[r.voce, euro(r.importo), r.destinatario or ""] for r in sorted(c.d.stime, key=lambda r: (r.tipologia != "Ospedali", r.step or 9, r.id or 0))]
    return _tab("stime", [_col("Voce", 5), _col("Importo stimato", 3, "destra"), _col("Comunicato a", 3)], righe)


def _finanziamenti(c: Compositore, _: int) -> list[dict[str, Any]]:
    righe = [[r.nome + (f" ({r.codice})" if r.codice else ""), r.fonte or "", str(r.anno or ""), euro(r.importo), r.stato or ""]
             for r in sorted(c.d["pi_finanziamenti"], key=lambda r: (r.anno or 0, r.nome or "")) if (r.anno or 0) <= c.d.anno]  # fmt: skip
    return _tab("finanziamenti", [_col("Finanziamento", 4), _col("Fonte", 3), _col("Anno", 1, "centro"), _col("Importo", 3, "destra"), _col("Stato", 2)], righe)


def _spese_sgsa(c: Compositore, _: int) -> list[dict[str, Any]]:
    voci = c.d.spese_previste()
    righe: list[Any] = [[v + (f"\n{n}" if n else ""), euro(i)] for v, i, n in voci]
    if righe:
        righe.append(_totale("Totale", euro(somma(i for _, i, _ in voci))))
    return _tab("spese_sgsa", [_col("Voce", 7), _col("Importo, IVA compresa", 3, "destra")], righe)


def _riferimenti(*tipi: str) -> Callable[[Compositore, int], list[dict[str, Any]]]:
    def compila(c: Compositore, _: int) -> list[dict[str, Any]]:
        righe = sorted((r for r in c.d["pi_riferimenti"] if r.tipo in tipi), key=lambda r: (r.ordine if r.ordine is not None else 9999, r.data or date.min))
        voci = [{"marca": "•", "testo": f"**{r.codice}**" + (f" – {r.titolo}" if r.titolo else "")} for r in righe]
        return [{"tipo": "elenco", "voci": voci}] if voci else []

    return compila


TABELLE: dict[str, TabellaDoc] = {
    "gruppo_di_lavoro": TabellaDoc("Gruppo di lavoro", "pi_gruppo", _gruppo_di_lavoro),
    "norme": TabellaDoc("Norme (elenco)", "pi_riferimenti", _riferimenti("Norma")),
    "procedure": TabellaDoc("Procedure e atti aziendali (elenco)", "pi_riferimenti", _riferimenti("Procedura aziendale", "Atto")),
    "scadenze_ambulatori": TabellaDoc("Scadenze di legge degli ambulatori", "pi_scadenze_legge",
                                      _scadenze("scadenze_ambulatori", (S.AMB_PICCOLO, S.AMB_GRANDE))),
    "scadenze_ospedali": TabellaDoc("Scadenze di legge oltre 25 posti letto", "pi_scadenze_legge", _scadenze("scadenze_ospedali", (S.OSPEDALE,))),
    "ospedali": TabellaDoc("Ospedali per ambito (paragrafi)", "pi_strutture", _ospedali),
    "territorio": TabellaDoc("Strutture territoriali e stato", "pi_strutture", _territorio),
    "riepilogo_stati": TabellaDoc("Numero di strutture per stato", "pi_strutture", _riepilogo_stati),
    "stime": TabellaDoc("Stime comunicate", "pi_stime", _stime),
    "finanziamenti": TabellaDoc("Finanziamenti", "pi_finanziamenti", _finanziamenti, "Non sono presenti finanziamenti specifici."),
    "formazione_svolta": TabellaDoc("Formazione svolta nell'anno", "pi_formazione", _formazione_svolta),
    "formazione_prevista": TabellaDoc("Formazione prevista per l'anno dopo", "pi_formazione", _formazione_prevista),
    "sgsa_sinottico": TabellaDoc("SGSA: quadro sinottico", "pi_sgsa", _sgsa_sinottico),
    "sgsa_strutture": TabellaDoc("SGSA: strutture, squadre e locale CGE", "pi_sgsa", _sgsa_strutture),
    "spese_sgsa": TabellaDoc("SGSA: spese previste per l'anno dopo", "pi_spese_sgsa", _spese_sgsa),
}  # fmt: skip


def vocabolario() -> dict[str, list[dict[str, str]]]:
    """Segnaposto e tabelle per i menu dell'editor."""
    return {
        "segnaposto": [{"nome": n, "descrizione": s.descrizione, "gruppo": s.gruppo} for n, s in (*SEGNAPOSTO.items(), *SEGNAPOSTO_STRUTTURA.items())],
        "tabelle": [{"nome": n, "descrizione": t.titolo} for n, t in TABELLE.items()],
    }


# --------------------------------------------------------------------------- schema dei capitoli e database

def capitoli_predefiniti() -> list[dict[str, Any]]:
    """Capitoli di dati/strategia_capitoli.yaml: codice, titolo, livello, testo, ordine."""
    import yaml

    voci = yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))["capitoli"]
    return [{"codice": v["codice"], "titolo": v["titolo"], "livello": v.get("livello", 1), "testo": (v.get("testo") or "").strip() or None,
             "ordine": (i + 1) * 10} for i, v in enumerate(voci)]  # fmt: skip


async def carica(sessione, edizione_id: int, oggi: date | None = None) -> Dati | None:
    """I dati dell'edizione dal database; None se l'edizione non c'è."""
    from sqlalchemy import select

    from common.dati_ente.db import colonne_presenti
    from common.dati_ente.modelli import Ambito, Comune, Sede
    from common.dati_ente.scrittura import seleziona
    from common.prevenzione_incendi.modelli import SedeAttivitaPI

    async def righe(modello, *condizioni):
        q = select(modello).where(modello.valido_al.is_(None), *condizioni).order_by(modello.id)
        return list((await sessione.scalars(q)).all())

    edizione = next(iter(await righe(S.Edizione, S.Edizione.id == edizione_id)), None)
    if edizione is None:
        return None
    dati = {nome: await righe(t.modello) for nome, t in S.TABELLE.items() if nome not in ("pi_edizioni", "pi_testi", "pi_eventi")}
    es = await esclusioni(sessione)
    _senza_cantieri(dati, es)
    usate = {r.sede_id for t in ("pi_strutture", "pi_sgsa") for r in dati[t]}
    dati["sedi_attivita_pi"] = es.filtra(await righe(SedeAttivitaPI, SedeAttivitaPI.sede_id.in_(usate))) if usate else []
    sedi: dict[int, SedeDoc] = {}
    if usate:
        presenti = set(await colonne_presenti(sessione, Sede))
        ambiti = {a.id: a for a in (await sessione.scalars(await seleziona(sessione, Ambito, anche_chiusi=True))).all()}
        comuni = {c.id: c for c in (await sessione.scalars(await seleziona(sessione, Comune, anche_chiusi=True))).all()}
        for s in (await sessione.scalars((await seleziona(sessione, Sede, anche_chiusi=True)).where(Sede.id.in_(usate)))).all():
            ambito, comune = ambiti.get(s.ambito_id), comuni.get(s.comune_id)
            sedi[s.id] = SedeDoc(
                s.id, s.denominazione, s.indirizzo, comune.denominazione if comune else s.localita, comune.provincia if comune else None,
                ambito.nome if ambito else None, ambito.numero if ambito else 100, s.posti_letto if "posti_letto" in presenti else None)  # fmt: skip
    return Dati(edizione, await righe(S.TestoEdizione, S.TestoEdizione.edizione_id == edizione_id), sedi, dati, oggi or date.today(), es)


def _senza_cantieri(dati: dict[str, list[Any]], es: Esclusioni) -> None:
    """Toglie le righe delle sedi e dei padiglioni in costruzione e tutto ciò che dipende dalle loro strutture (squadre, lotti,
    interventi, incarichi) o dai lotti di un padiglione in costruzione (interventi)."""
    # una struttura già fuori dal documento non si conta fra le escluse
    fuori = {s.id for s in dati["pi_strutture"] if es.fuori(s.sede_id, s.padiglione_id) and (s.nel_documento is False or not es.tiene(s.sede_id, s.padiglione_id))}
    lotti = {x.id for x in dati["pi_lotti"] if x.struttura_id not in fuori and not es.tiene(None, x.padiglione_id)}
    for nome, righe in dati.items():
        colonne = S.TABELLE[nome].modello.__table__.columns
        if "sede_id" in colonne:
            dati[nome] = righe = [r for r in righe if not es.fuori(r.sede_id, getattr(r, "padiglione_id", None))
                                  or (nome != "pi_strutture" and es.tiene(r.sede_id, getattr(r, "padiglione_id", None)))]  # fmt: skip
        if "struttura_id" in colonne:
            dati[nome] = righe = [r for r in righe if r.struttura_id not in fuori]
        if lotti and nome in ("pi_lotti", "pi_interventi"):
            dati[nome] = [r for r in righe if (r.id if nome == "pi_lotti" else r.lotto_id) not in lotti]
