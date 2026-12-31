"""Limiti alle modifiche dei contratti in corso di esecuzione: art. 120 del D.Lgs. 36/2023 e allegato II.14, art. 5. Modulo puro, conti in Decimal.

Testi letti il 31/12/2026: art. 120 su Normattiva (in vigore dal 31/12/2024, dopo il D.Lgs. 209/2024, senza modifiche successive); allegato II.14
nella raccolta di codiceappalti.it; comunicato del Presidente ANAC del 30/01/2025. Le soglie europee sono in common/procedimento/regole.SOGLIE.
Una modifica di legge si scrive in [LIMITI] con il suo `dal`: i conti usano la riga in vigore nel giorno.

Non è una qualificazione giuridica: `casi` dice quali ipotesi le risposte non escludono, la scelta è del RUP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.procedimento import regole as R

CENT = Decimal("0.01")
ZERO = Decimal(0)


@dataclass(frozen=True)
class Limiti:
    dal: date
    supplementari_e_varianti: Decimal  # comma 2: aumento massimo di ciascuna modifica delle lettere b) e c)
    minori_lavori: Decimal  # comma 3, lettera b)
    minori_altri: Decimal
    quinto: Decimal  # comma 9
    anac_varianti: Decimal  # allegato II.14, art. 5, comma 12: varianti sopra soglia europea da trasmettere
    giorni_anac: int
    rinegoziazione_mesi: int  # comma 8: proposta del RUP


LIMITI = [Limiti(date(2023, 7, 1), Decimal(50), Decimal(15), Decimal(10), Decimal(20), Decimal(10), 30, 3)]


def in_vigore(giorno: date | None = None) -> Limiti:
    giorno = giorno or date.today()
    return next((x for x in sorted(LIMITI, key=lambda x: x.dal, reverse=True) if x.dal <= giorno), LIMITI[0])


def cent(v: Decimal) -> Decimal:
    return v.quantize(CENT, ROUND_HALF_UP)


def perc(parte: Decimal, tutto: Decimal) -> Decimal | None:
    return cent(parte * 100 / tutto) if tutto else None


# --------------------------------------------------------------------------- i casi

PREVISTE, SUPPLEMENTARI, IMPREVISTE, MINORI, NON_SOSTANZIALI, QUINTO, RINEGOZIAZIONE = (
    "previste", "supplementari", "impreviste", "minori", "non_sostanziali", "quinto", "rinegoziazione")  # fmt: skip
CODICE = "D.Lgs. 36/2023"


@dataclass(frozen=True)
class Caso:
    codice: str
    nome: str
    norma: str
    presupposti: tuple[str, ...]


_INALTERATA = "La struttura del contratto e l'operazione economica restano inalterate"
CASI: dict[str, Caso] = {c.codice: c for c in (
    Caso(PREVISTE, "Modifiche previste negli atti di gara", f"art. 120, comma 1, lettera a), del {CODICE}",
         ("Una clausola chiara, precisa e inequivocabile dei documenti di gara iniziali le prevede, anche come opzione", _INALTERATA)),
    Caso(SUPPLEMENTARI, "Lavori, servizi o forniture supplementari", f"art. 120, comma 1, lettera b), del {CODICE}",
         ("La necessità è sopravvenuta e le prestazioni non erano nell'appalto iniziale", "Cambiare contraente è impraticabile per motivi economici o tecnici",
          "Cambiare contraente comporta per l'ente notevoli disagi o un sostanziale incremento dei costi")),
    Caso(IMPREVISTE, "Variante in corso d'opera per circostanze imprevedibili", f"art. 120, comma 1, lettera c), del {CODICE}",
         ("Ricorre una delle quattro circostanze della norma: nuove disposizioni o provvedimenti, eventi naturali straordinari o forza maggiore, rinvenimenti non prevedibili, "
          "difficoltà geologiche, idriche e simili", "La causa non è imputabile all'ente e non era prevedibile al momento del progetto o della consegna", _INALTERATA)),
    Caso(MINORI, "Modifica di minore importo", f"art. 120, comma 3, del {CODICE}",
         ("Il valore sta sotto la soglia europea e sotto la percentuale del contratto iniziale, contando tutte le modifiche di questo tipo", _INALTERATA)),
    Caso(NON_SOSTANZIALI, "Modifica non sostanziale", f"art. 120, commi 5, 6 e 7, del {CODICE}",
         ("Non cambia condizioni che avrebbero ammesso altri concorrenti o un'altra offerta", "Non sposta l'equilibrio economico a favore dell'appaltatore",
          "Non estende notevolmente il contratto", "Per le modifiche del comma 7, la spesa sta nelle somme a disposizione del quadro economico")),
    Caso(QUINTO, "Aumento o diminuzione entro il quinto", f"art. 120, comma 9, del {CODICE}",
         ("I documenti di gara iniziali prevedono la facoltà", "La variazione delle prestazioni resta entro il quinto dell'importo del contratto")),
    Caso(RINEGOZIAZIONE, "Rinegoziazione per squilibrio sopravvenuto", f"art. 120, comma 8, del {CODICE}",
         ("Circostanze straordinarie e imprevedibili, estranee alla normale alea, hanno alterato in modo rilevante l'equilibrio originario",)),
)}  # fmt: skip

CIRCOSTANZE = {  # comma 1, lettera c), numeri da 1 a 4
    "norme": "nuove disposizioni di legge o provvedimenti di autorità (numero 1)",
    "eventi": "evento naturale straordinario o forza maggiore (numero 2)",
    "rinvenimenti": "rinvenimento non prevedibile nel progetto (numero 3)",
    "geologiche": "difficoltà geologiche, idriche e simili (numero 4)",
}

POSSIBILE, DA_CHIARIRE, ESCLUSO = "possibile", "da chiarire", "escluso"


@dataclass(frozen=True)
class Fatti:
    """Le risposte del RUP. None = non lo sa ancora."""

    prevista_in_gara: bool | None = None
    supplementari: bool | None = None  # prestazioni nuove, non comprese nel contratto
    contraente_sostituibile: bool | None = None  # si può affidare ad altri senza problemi economici o tecnici
    circostanza: str | None = None  # chiave di CIRCOSTANZE, "nessuna" o None
    prevedibile: bool | None = None  # già nota o prevedibile al momento del progetto o della consegna
    errore_progetto: bool | None = None
    struttura_inalterata: bool | None = None
    quinto_in_gara: bool | None = None
    non_sostanziale: bool | None = None  # soluzione migliorativa, compensazioni, questioni tecniche risolte dal DL
    squilibrio: bool | None = None  # richiesta di riequilibrio, non di prestazioni diverse


def _esito(condizioni: list[tuple[bool | None, str]]) -> tuple[str, list[str]]:
    """[condizioni]: (vale?, che cosa manca se non vale o non si sa)."""
    if no := [m for v, m in condizioni if v is False]:
        return ESCLUSO, no
    if boh := [m for v, m in condizioni if v is None]:
        return DA_CHIARIRE, boh
    return POSSIBILE, []


def _non(v: bool | None) -> bool | None:
    return None if v is None else not v


def casi(f: Fatti) -> list[dict[str, Any]]:
    """Ogni ipotesi dell'art. 120 con l'esito secondo le risposte: {codice, nome, norma, presupposti, esito, motivi}."""
    inalterata = (f.struttura_inalterata, "Le modifiche alterano la struttura del contratto o l'operazione economica" if f.struttura_inalterata is False
                  else "Da dire se la struttura del contratto e l'operazione economica restano inalterate")  # fmt: skip
    circostanza = None if f.circostanza is None else f.circostanza in CIRCOSTANZE
    regole: dict[str, list[tuple[bool | None, str]]] = {
        PREVISTE: [(f.prevista_in_gara, "I documenti di gara non la prevedono" if f.prevista_in_gara is False else "Da controllare nei documenti di gara"), inalterata],
        SUPPLEMENTARI: [(f.supplementari, "Non si tratta di prestazioni nuove" if f.supplementari is False else "Da dire se sono prestazioni nuove"),
                        (_non(f.contraente_sostituibile), "Le prestazioni si possono affidare ad altri" if f.contraente_sostituibile
                         else "Da dire se si può cambiare contraente senza problemi tecnici o economici")],
        IMPREVISTE: [(circostanza, "Non ricorre nessuna delle quattro circostanze della norma" if circostanza is False else "Da dire quale circostanza ricorre"),
                     (_non(f.prevedibile), "La causa era già nota o prevedibile" if f.prevedibile else "Da dire se la causa era prevedibile"),
                     (False if f.errore_progetto else True, "Un errore di progetto non è una circostanza imprevedibile per l'ente"), inalterata],
        MINORI: [inalterata],  # i limiti di importo li dice `calcola`
        NON_SOSTANZIALI: [(f.non_sostanziale, "Non rientra fra le modifiche non sostanziali indicate" if f.non_sostanziale is False else "Da valutare con i criteri del comma 6"), inalterata],
        QUINTO: [(f.quinto_in_gara, "I documenti di gara non prevedono la facoltà" if f.quinto_in_gara is False else "Da controllare nei documenti di gara")],
    }  # fmt: skip
    if f.squilibrio:
        regole[RINEGOZIAZIONE] = [(None, "Da dimostrare che le circostanze sono straordinarie e hanno alterato in modo rilevante l'equilibrio")]
    out = []
    for codice, condizioni in regole.items():
        c = CASI[codice]
        esito, motivi = _esito(condizioni)
        out.append({"codice": codice, "nome": c.nome, "norma": c.norma, "presupposti": list(c.presupposti), "esito": esito, "motivi": motivi})
    return out


# --------------------------------------------------------------------------- i limiti

@dataclass(frozen=True)
class Importi:
    iniziale: Decimal  # valore iniziale del contratto
    modifica: Decimal  # la modifica in esame, con il segno
    precedenti: Decimal = ZERO  # somma di varianti e modifiche già registrate, con il segno
    precedenti_minori: Decimal | None = None  # di queste, quelle fatte con il comma 3; None = si contano tutte
    revisione: Decimal = ZERO  # adeguamento del prezzo, se il contratto ha una clausola di indicizzazione (comma 4)


@dataclass(frozen=True)
class Limite:
    codice: str  # caso a cui si applica
    nome: str
    norma: str
    base: Decimal
    percentuale: Decimal | None
    massimo: Decimal
    usato: Decimal
    richiesto: Decimal
    stretto: bool = False  # il valore deve restare sotto, non arrivare al massimo
    nota: str = ""

    @property
    def residuo(self) -> Decimal:
        """Margine prima della modifica in esame."""
        return self.massimo - self.usato

    @property
    def dopo(self) -> Decimal:
        return self.residuo - self.richiesto

    @property
    def rispettato(self) -> bool:
        return self.dopo > 0 if self.stretto else self.dopo >= 0


@dataclass
class Calcolo:
    importi: Importi
    regole: Limiti
    soglia: Decimal
    limiti: list[Limite] = field(default_factory=list)

    def del_caso(self, codice: str) -> list[Limite]:
        return [x for x in self.limiti if x.codice == codice]

    def ammesso(self, codice: str) -> bool | None:
        """I limiti di importo del caso sono rispettati; None = il caso non ha limiti di importo."""
        suoi = self.del_caso(codice)
        return all(x.rispettato for x in suoi) if suoi else None

    @property
    def nuovo_importo(self) -> Decimal:
        return self.importi.iniziale + self.importi.precedenti + self.importi.modifica


def calcola(i: Importi, natura: str | None, giorno: date | None = None) -> Calcolo:
    """I limiti di importo per la modifica in esame. [natura]: regole.LAVORI, SERVIZI..."""
    if i.iniziale <= 0:
        raise ValueError("L'importo iniziale del contratto deve essere maggiore di zero")
    r, soglia = in_vigore(giorno), R.soglia(natura, giorno)
    base = i.iniziale + i.revisione
    prezzo = " (prezzo aggiornato: comma 4)" if i.revisione else ""
    aumento = max(i.modifica, ZERO)
    calcolo = Calcolo(i, r, soglia)
    for codice, nome in ((SUPPLEMENTARI, "Aumento per prestazioni supplementari"), (IMPREVISTE, "Aumento per variante imprevedibile")):
        calcolo.limiti.append(Limite(codice, nome, f"art. 120, comma 2, del {CODICE}", base, r.supplementari_e_varianti, cent(base * r.supplementari_e_varianti / 100),
                                     ZERO, aumento, nota="Il limite vale per ciascuna modifica: le precedenti non si sommano" + prezzo))  # fmt: skip
    minori = r.minori_lavori if natura == R.LAVORI else r.minori_altri
    usato = abs(i.precedenti if i.precedenti_minori is None else i.precedenti_minori)
    contate = "Contate tutte le modifiche già registrate: AURA non sa con quale caso sono state fatte" if i.precedenti_minori is None else "Contate le modifiche già fatte con il comma 3"
    for nome, massimo, p in ((f"Minore importo: {minori:f}% del contratto", cent(base * minori / 100), minori), ("Minore importo: soglia europea", soglia, None)):
        calcolo.limiti.append(Limite(MINORI, nome, f"art. 120, comma 3, del {CODICE}", base if p else soglia, p, massimo, usato, abs(i.modifica), True, contate + (prezzo if p else "")))
    base_quinto = i.iniziale + i.precedenti
    calcolo.limiti.append(Limite(QUINTO, "Quinto d'obbligo", f"art. 120, comma 9, del {CODICE}", base_quinto, r.quinto, cent(base_quinto * r.quinto / 100), ZERO, abs(i.modifica),
                                 nota=f"Base: contratto originario più le varianti già intervenute ({CODICE}, allegato II.14, art. 5, comma 6)"))  # fmt: skip
    return calcolo


# --------------------------------------------------------------------------- che cosa fare dopo

def adempimenti(caso: str | None, calcolo: Calcolo | None, importo_contratto: Decimal, natura: str | None, approvata_il: date | None = None,
                errore_progetto: bool = False) -> list[dict[str, Any]]:  # fmt: skip
    """[{che_cosa, chi, termine, norma}]. [caso] None: il RUP non ha ancora scelto."""
    r = calcolo.regole if calcolo else in_vigore()
    soglia = calcolo.soglia if calcolo else R.soglia(natura, None)
    direttore = "Direttore dei lavori" if natura == R.LAVORI else "Direttore dell'esecuzione"
    out = [{"che_cosa": "Relazione con la situazione di fatto, i motivi e la perizia", "chi": direttore, "termine": "prima dell'autorizzazione",
            "norma": f"{CODICE}, allegato II.14, art. 5, commi 1, 2 e 3"},
           {"che_cosa": "Autorizzazione della modifica", "chi": "RUP, con le modalità dell'ente", "termine": "prima dell'esecuzione", "norma": f"art. 120, comma 13, del {CODICE}"}]  # fmt: skip
    if caso == NON_SOSTANZIALI:
        out.append({"che_cosa": "Approvazione della modifica del progetto", "chi": "Ente, su proposta del RUP", "termine": "prima dell'esecuzione", "norma": f"art. 120, comma 13, del {CODICE}"})
    if natura == R.LAVORI:
        out.append({"che_cosa": "Nuovi prezzi per le lavorazioni non previste, dai prezzari o da nuove analisi", "chi": "Direttore dei lavori ed esecutore; approva il RUP",
                    "termine": "prima della contabilità", "norma": f"{CODICE}, allegato II.14, art. 5, commi 7 e 8"})  # fmt: skip
    if caso == QUINTO:
        out.append({"che_cosa": "Atto di sottomissione, che l'esecutore firma in segno di accettazione o di motivato dissenso", "chi": "RUP", "termine": "con la perizia",
                    "norma": f"{CODICE}, allegato II.14, art. 5, comma 6"})  # fmt: skip
        if calcolo and calcolo.importi.modifica < 0:
            out.append({"che_cosa": "Comunicazione della diminuzione all'esecutore", "chi": "RUP", "termine": "prima di arrivare al quarto quinto dell'importo contrattuale",
                        "norma": f"{CODICE}, allegato II.14, art. 5, comma 6"})  # fmt: skip
    if caso in (None, SUPPLEMENTARI, IMPREVISTE):
        dove = "Gazzetta ufficiale dell'Unione europea" if importo_contratto >= soglia else "ambito nazionale"
        out.append({"che_cosa": f"Avviso di modifica del contratto ({dove})" + (", solo per i casi delle lettere b) e c)" if caso is None else ""), "chi": "Ente",
                    "termine": "dopo la modifica", "norma": f"art. 120, comma 14, del {CODICE}"})  # fmt: skip
    out.append({"che_cosa": "Dati della modifica alla banca dati dell'ANAC, dalla piattaforma di approvvigionamento", "chi": "RUP", "termine": "dopo l'approvazione",
                "norma": f"art. 120, comma 15, del {CODICE}"})  # fmt: skip
    if caso in (None, IMPREVISTE) and importo_contratto >= soglia and calcolo and abs(calcolo.importi.modifica) > calcolo.importi.iniziale * r.anac_varianti / 100:
        termine = f"entro {r.giorni_anac} giorni dall'approvazione"
        if approvata_il:
            termine += f", cioè entro il {approvata_il + timedelta(days=r.giorni_anac):%d/%m/%Y}"
        out.append({"che_cosa": f"Trasmissione all'ANAC della variante oltre il {r.anac_varianti:f}% con progetto esecutivo, validazione e relazione del RUP", "chi": "RUP", "termine": termine,
                    "norma": f"{CODICE}, allegato II.14, art. 5, comma 12"})  # fmt: skip
    if errore_progetto:
        out.append({"che_cosa": "Verifica in contraddittorio dell'errore o dell'omissione e scelta della soluzione progettuale", "chi": "Ente con progettista e appaltatore",
                    "termine": "subito", "norma": f"art. 120, comma 15-bis, del {CODICE}"})  # fmt: skip
        out.append({"che_cosa": "Richiesta al progettista esterno delle prestazioni per rimediare", "chi": "RUP", "termine": "subito", "norma": f"art. 41, comma 8-bis, del {CODICE}"})
    out.append({"che_cosa": "Adeguamento della garanzia definitiva e delle polizze all'importo nuovo, se il contratto o la polizza lo chiedono", "chi": "Appaltatore; controlla il RUP",
                "termine": "prima di eseguire", "norma": "contratto e polizze"})  # fmt: skip
    return out
