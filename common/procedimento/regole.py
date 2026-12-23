"""Fasi necessarie, certificato finale e ruoli secondo il codice dei contratti. Modulo puro.

Ogni regola dà un esito e il motivo, con il riferimento da controllare:
- NECESSARIA      il codice la richiede per questo affidamento;
- SECONDO_CASI    dipende da fatti che AURA non conosce (varianti, subappalti, criterio di aggiudicazione...);
- NON_NECESSARIA  non serve per questo tipo di affidamento.
Sono una guida, non un parere: l'utente può cambiare l'esito di ogni fase scrivendo il motivo.

Fonti del D.Lgs. 36/2023 (testo dopo il D.Lgs. 209/2024), lette il 23/12/2026: artt. 17, 18, 41, 42, 53, 116; allegato II.14
artt. 1, 3, 12, 14, 22, 28, 31, 36-38. Gli altri riferimenti (artt. 15, 16, 28, 36, 38, 49-52, 59, 90, 93, 101, 114, 115, 117, 119-121,
125, L. 136/2010, L. 3/2003, D.Lgs. 81/2008) e quelli del D.Lgs. 50/2016 vengono dai modelli dell'ufficio e dalla conoscenza
della materia: sono segnalati nell'app come «da controllare» insieme a tutto il resto. Per i contratti con codici ancora
precedenti le regole non si applicano: le fasi restano «secondo i casi».
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

NECESSARIA, SECONDO_CASI, NON_NECESSARIA = "NECESSARIA", "SECONDO_CASI", "NON_NECESSARIA"
C36, C50 = "36/2023", "50/2016"

LAVORI, SERVIZI, INTELLETTUALI, FORNITURE = "lavori", "servizi", "servizi_intellettuali", "forniture"
DIRETTO, NEGOZIATA, APERTA, APPLICATIVO, ADESIONE = "diretto", "negoziata", "aperta", "applicativo", "adesione"

# soglia europea dei lavori e dei servizi e forniture delle amministrazioni non centrali: (dal, lavori, servizi e forniture)
SOGLIE = [
    (date(2026, 1, 1), Decimal(5_404_000), Decimal(216_000)),
    (date(2024, 1, 1), Decimal(5_538_000), Decimal(221_000)),
    (date(2022, 1, 1), Decimal(5_382_000), Decimal(215_000)),
    (date(2020, 1, 1), Decimal(5_350_000), Decimal(214_000)),
    (date(2018, 1, 1), Decimal(5_548_000), Decimal(221_000)),
    (date(2016, 1, 1), Decimal(5_225_000), Decimal(209_000)),
]


@dataclass
class Affidamento:
    """Ciò che serve alle regole. None = AURA non lo sa."""

    natura: str | None = None  # LAVORI, SERVIZI, INTELLETTUALI, FORNITURE
    codice: str | None = None  # C36, C50 o None (codice precedente o non indicato)
    procedura: str | None = None  # DIRETTO...
    importo: Decimal | None = None  # base o contratto, con le opzioni
    manutenzione: bool | None = None  # manutenzione ordinaria o straordinaria
    data: date | None = None  # avvio della procedura (per le soglie)


@dataclass(frozen=True)
class Regola:
    esito: str
    motivo: str
    riferimento: str = ""

    def come_dict(self) -> dict[str, str]:
        return {"esito": self.esito, "motivo": self.motivo, "riferimento": self.riferimento}


def soglia(natura: str | None, giorno: date | None) -> Decimal:
    giorno = giorno or date.today()
    for dal, lavori, altri in SOGLIE:
        if giorno >= dal:
            return lavori if natura == LAVORI else altri
    return SOGLIE[-1][1] if natura == LAVORI else SOGLIE[-1][2]


def natura_da(natura: str | None, categoria: str | None) -> str | None:
    """Dalla natura del modulo RUP o, senza, dalla categoria del codice (L lavori, S servizi, I ed E incarichi, F forniture)."""
    if natura:
        return {"fornitura": FORNITURE, "fornitura_posa": FORNITURE}.get(natura, natura)
    return {"L": LAVORI, "S": SERVIZI, "I": INTELLETTUALI, "E": INTELLETTUALI, "F": FORNITURE}.get((categoria or "").upper())


def procedura_da(procedura: str | None, famiglia: str | None, natura: str | None, importo: Decimal | None) -> str | None:
    if famiglia == "contratto_applicativo" or procedura == "contratto_applicativo":
        return APPLICATIVO
    if procedura in ("adesione_convenzione", "adesione_accordo_quadro"):
        return ADESIONE
    if p := {"affidamento_diretto": DIRETTO, "incarico_occasionale": DIRETTO, "negoziata": NEGOZIATA, "aperta": APERTA}.get(procedura or ""):
        return p
    if famiglia in ("affidamento", "servizio_professionale", "diretto"):  # le famiglie dei diretti, se l'importo lo consente
        limite = Decimal(150_000) if natura == LAVORI else Decimal(140_000)
        return DIRETTO if importo is None or importo < limite else None
    return None


def codice_da(nome: str | None) -> str | None:
    """Dal nome del codice: «D.Lgs. 36/2023», o le sigle D36, D36C, D50, D50C della tabella codici_appalti."""
    import re

    t = nome or ""
    return next((c for c in (C36, C50) if c in t), None) or {"36": C36, "50": C50}.get((re.search(r"\bD(36|50)C?\b", t) or [None, ""])[1])


def _n(motivo: str, rif: str = "") -> Regola:
    return Regola(NECESSARIA, motivo, rif)


def _s(motivo: str, rif: str = "") -> Regola:
    return Regola(SECONDO_CASI, motivo, rif)


def _no(motivo: str, rif: str = "") -> Regola:
    return Regola(NON_NECESSARIA, motivo, rif)


def _r(a: Affidamento, nuovo: str, vecchio: str = "") -> str:
    """Riferimento nel codice applicabile."""
    if a.codice == C50:
        return f"D.Lgs. 50/2016, {vecchio}" if vecchio else ""
    return f"D.Lgs. 36/2023, {nuovo}" if nuovo else ""


_NELL_AQ = "Svolta per l'accordo quadro, non si ripete per il contratto applicativo"
_NELL_ADESIONE = "Svolta da chi ha stipulato la convenzione o l'accordo quadro"
_FASI_DI_GARA = frozenset({"05", "06", "08", "10", "12", "13", "16", "17", "18", "21"})


def fase(codice: str, a: Affidamento) -> Regola:
    """La regola della fase v06 [codice] per l'affidamento."""
    if codice in ("02", "99"):
        return _no("Raccolta di materiale, non è un adempimento")
    if codice == "00":
        return _s("Corrispondenza non legata a una fase: può esserci o no")
    if codice == "98":
        return _s("Solo se la procedura è revocata o annullata")
    if a.codice is None:
        return _s("Il codice dei contratti applicabile non è indicato o è precedente al 2016: AURA non ha regole")
    if codice in _FASI_DI_GARA and a.procedura in (APPLICATIVO, ADESIONE):
        return _no(_NELL_AQ if a.procedura == APPLICATIVO else _NELL_ADESIONE, _r(a, "art. 59", "art. 54"))
    lavori, diretto, gara = a.natura == LAVORI, a.procedura == DIRETTO, a.procedura in (NEGOZIATA, APERTA)
    f = _AFFIDAMENTO.get(codice) or _PROGETTO.get(codice) or _ESECUZIONE.get(codice)
    return f(a, lavori, diretto, gara) if f else _s("Fase aggiunta dall'amministratore: AURA non ha regole")


def _se_gara(si: str, no: str, rif: tuple[str, str], rif_no: tuple[str, str] | None = None, dubbio: str | None = None):
    def f(a: Affidamento, _lavori: bool, diretto: bool, gara: bool) -> Regola:
        if gara:
            return _n(si, _r(a, *rif))
        if diretto:
            return _no(no, _r(a, *(rif_no or rif)))
        return _s(dubbio or f"Se c'è una gara. {si}", _r(a, *rif))

    return f


def _invito(a: Affidamento, lavori: bool, diretto: bool, gara: bool) -> Regola:
    if a.procedura == NEGOZIATA:
        quanti = "10" if lavori and a.importo is not None and a.importo >= 1_000_000 else "5"
        return _n(f"Procedura negoziata: inviti ad almeno {quanti} operatori, se esistono", _r(a, "art. 50 c. 1", "art. 36 c. 2"))
    if a.procedura == APERTA:
        return _no("Procedura aperta: si pubblica il bando, non si invita", _r(a, "art. 71", "art. 60"))
    if diretto:
        return _s("Affidamento diretto: la richiesta di preventivo non è obbligatoria, ma documenta la scelta", _r(a, "art. 50 c. 1", "art. 36 c. 2"))
    return _s("Dipende dalla procedura", _r(a, "art. 50 c. 1", "art. 36 c. 2"))


def _controlli(a: Affidamento, _l: bool, diretto: bool, _g: bool) -> Regola:
    if a.codice == C36 and diretto and a.importo is not None and a.importo < 40_000:
        return _s("Sotto 40.000 euro bastano le dichiarazioni sostitutive: verifica a campione, con le regole dell'ente", _r(a, "art. 52 c. 1"))
    return _n("Verifica dei requisiti prima dell'affidamento o dell'aggiudicazione", _r(a, "artt. 17 c. 5, 94, 95 e 99", "artt. 80, 32 c. 7 e 86"))


def _busta_amm(a: Affidamento, _l: bool, diretto: bool, _g: bool) -> Regola:
    if diretto:
        return _n("Dichiarazioni dell'operatore sui requisiti e sulla tracciabilità", _r(a, "artt. 17 c. 2 e 52", "art. 80"))
    return _n("Domanda, DGUE e dichiarazioni", _r(a, "art. 91", "art. 85"))


def _oepv(testo: str, rif: tuple[str, str], no: str):
    def f(a: Affidamento, _l: bool, diretto: bool, _g: bool) -> Regola:
        return _no(no, _r(a, *rif)) if diretto else _s(testo, _r(a, *rif))

    return f


def _aggiudicazione(a: Affidamento, _l: bool, diretto: bool, _g: bool) -> Regola:
    if a.procedura == APPLICATIVO:
        return _n("Atto che affida il contratto applicativo, nei limiti dell'accordo quadro", _r(a, "art. 59", "art. 54"))
    if diretto:
        return _n("Atto unico con oggetto, importo, contraente, ragioni della scelta e requisiti", _r(a, "art. 17 c. 2", "art. 32 c. 2"))
    return _n("Aggiudicazione, efficace dopo la verifica dei requisiti", _r(a, "art. 17 c. 5", "art. 32 cc. 5 e 7"))


def _contratto(a: Affidamento, _l: bool, diretto: bool, _g: bool) -> Regola:
    garanzia = (" Garanzia definitiva: sotto soglia si può non chiedere, con motivazione; se chiesta è il 5%" if a.codice == C36
                and (a.importo is None or a.importo < soglia(a.natura, a.data)) else " Con la garanzia definitiva")  # fmt: skip
    forma = "Forma scritta, a pena di nullità; negli affidamenti diretti basta lo scambio di lettere, anche per PEC." if diretto else \
        "Forma scritta, a pena di nullità."
    return _n(forma + garanzia, _r(a, "artt. 18 e " + ("53" if "sotto soglia" in garanzia else "117"), "artt. 32 c. 14 e 103"))


_AFFIDAMENTO = {
    "01": lambda a, l, d, g: _n("Nomina del RUP e dichiarazioni di assenza di conflitto di interessi", _r(a, "artt. 15 e 16", "artt. 31 e 42")),
    "03": lambda a, l, d, g: _s("Capitolato ed elaborati a base dell'affidamento: per gli affidamenti semplici può bastare il preventivo", _r(a, "art. 87", "art. 23"))
    if d else _n("Capitolato ed elaborati a base della procedura", _r(a, "artt. 82 e 87", "art. 23")),
    "05": _se_gara("Decisione di contrarre prima di avviare la gara", "Affidamento diretto: la decisione sta nell'atto unico di affidamento (fase 23)",
                   ("art. 17 c. 1", "art. 32 c. 2"), ("art. 17 c. 2", "art. 32 c. 2")),
    "06": lambda a, l, d, g: _s("L'avviso sui risultati è dovuto anche per gli affidamenti diretti; di solito sta sul sito e non in cartella", _r(a, "artt. 28 e 50 c. 9", "artt. 29 e 36"))
    if d else _n("Bando o avviso, ed esito", _r(a, "artt. 27, 28 e 50 c. 9", "artt. 29, 36, 72 e 73")),
    "08": _invito,
    "09": lambda a, l, d, g: _n("CIG per ogni contratto; CUP se è un investimento", "L. 136/2010, art. 3; L. 3/2003, art. 11"),
    "10": lambda a, l, d, g: _s("Solo se gli operatori hanno chiesto chiarimenti", _r(a, "art. 88", "art. 74")),
    "12": _busta_amm,
    "13": _oepv("Solo con l'offerta economicamente più vantaggiosa", ("art. 108", "art. 95"), "Affidamento diretto: nessuna offerta tecnica da valutare"),
    "14": lambda a, l, d, g: _n("Preventivo o offerta economica", _r(a, "art. 17 c. 2" if d else "artt. 59 e 108" if a.procedura == APPLICATIVO else "art. 108", "art. 95")),
    "16": _oepv("Solo con l'offerta economicamente più vantaggiosa", ("artt. 51 e 93", "art. 77"), "Affidamento diretto: nessuna commissione"),
    "17": _oepv("Con il minor prezzo, o per la busta amministrativa", ("art. 93", "art. 77"), "Affidamento diretto: nessun seggio di gara"),
    "18": _oepv("Verbali delle sedute di gara", ("", ""), "Affidamento diretto: nessuna seduta di gara"),
    "20": _controlli,
    "21": lambda a, l, d, g: _s("Solo se mancano documenti o dichiarazioni", _r(a, "art. 101", "art. 83 c. 9")),
    "23": _aggiudicazione,
    "25": lambda a, l, d, g: _s("Solo se si deroga alla rotazione: va motivato", _r(a, "art. 49", "art. 36 c. 1")),
    "26": lambda a, l, d, g: _s("Solo se c'è una richiesta di accesso", _r(a, "artt. 35 e 36", "art. 53")),
    "29": _contratto,
}  # fmt: skip


def _solo_lavori(regola):
    def f(a: Affidamento, lavori: bool, _d: bool, _g: bool) -> Regola:
        if a.natura is None:
            return _s("Solo per i lavori: indicare la natura della prestazione nel contratto")
        if not lavori:
            return _no("Fase dei lavori")
        return regola(a)

    return f


def _esecutivo(a: Affidamento, lavori: bool, _d: bool, _g: bool) -> Regola:
    if lavori:
        if a.manutenzione and a.codice == C36:
            return _n("Progetto esecutivo; per la manutenzione può bastare un progetto di fattibilità completo, se non si rinnovano strutture o impianti", _r(a, "art. 41 cc. 5 e 5-bis"))
        return _n("Progetto esecutivo a base dei lavori", _r(a, "art. 41 c. 1", "art. 23"))
    if a.natura in (SERVIZI, FORNITURE):
        return _s("Servizi e forniture: progetto a un solo livello, fatto di norma dai dipendenti", _r(a, "art. 41 c. 12", "art. 23 c. 14"))
    return _s("Gli elaborati del professionista stanno di norma nel contratto dei lavori serviti")


_PROGETTO = {
    "31": _solo_lavori(lambda a: _no("Manutenzione: di norma non serve", _r(a, "allegato I.7, art. 2", "art. 23")) if a.manutenzione
                       else _s("Confronto tra alternative: dipende dall'importo e dal tipo di opera", _r(a, "allegato I.7, art. 2", "art. 23 c. 5"))),
    "32": _solo_lavori(lambda a: _n("Lo redige il RUP prima di affidare la progettazione; la verifica del progetto si fa rispetto a questo documento",
                                    _r(a, "artt. 41 c. 3 e 42, allegato I.7", "art. 23 c. 3")) if not (a.manutenzione and a.importo is not None and a.importo < 150_000)
                       else _s("Manutenzione di piccolo importo: può essere molto semplice, ma la verifica del progetto lo presuppone", _r(a, "artt. 41 c. 3 e 42", "art. 23 c. 3"))),
    "33": _solo_lavori(lambda a: _s("Manutenzione: si può omettere, se l'esecutivo contiene anche i suoi elementi", _r(a, "art. 41 c. 5", "art. 23 c. 4")) if a.manutenzione
                       else _s("Primo livello di progettazione: serve, tranne che per la manutenzione. Dai dati del contratto non si capisce se lo è", _r(a, "art. 41 cc. 1 e 5", "art. 23")) if a.manutenzione is None
                       else _n("Primo livello di progettazione", _r(a, "art. 41 c. 1", "art. 23"))),
    "34": _esecutivo,
    "35": _solo_lavori(lambda a: _n("Verifica del progetto rispetto al documento di indirizzo e alle norme", _r(a, "art. 42", "art. 26"))),
    "36": _solo_lavori(lambda a: _n("Atto firmato dal RUP con gli esiti della verifica", _r(a, "art. 42 c. 4", "art. 26 c. 8"))),
    "37": _solo_lavori(lambda a: _s("Solo se servono pareri o autorizzazioni di altri enti", _r(a, "art. 38", "art. 27"))),
}  # fmt: skip


def _contabilita(a: Affidamento, lavori: bool, _d: bool, _g: bool) -> Regola:
    if lavori:
        if a.importo is not None and a.importo < 40_000:
            return _n("Contabilità, anche semplificata sotto 40.000 euro", _r(a, "art. 115 e allegato II.14, art. 12", "art. 113-bis e D.M. 49/2018"))
        return _n("Stati di avanzamento, certificati di pagamento e conto finale", _r(a, "artt. 115 e 125, allegato II.14, art. 12", "art. 113-bis e D.M. 49/2018"))
    return _s("Servizi e forniture: se il contratto prevede acconti", _r(a, "art. 125", "art. 113-bis"))


def _ultimazione(a: Affidamento, lavori: bool, _d: bool, _g: bool) -> Regola:
    if lavori:
        return _n("Certificato del direttore dei lavori: da qui decorrono i termini del CRE e del collaudo", _r(a, "allegato II.14, art. 1 c. 2 lett. t", "D.M. 49/2018, art. 12"))
    return _s("Certificato del direttore dell'esecuzione, dopo la comunicazione di fine delle prestazioni", _r(a, "allegato II.14, art. 31 c. 2 lett. n", "D.M. 49/2018, art. 25"))


_ESECUZIONE = {
    "40": _solo_lavori(lambda a: _n("Direttore dei lavori prima dell'avvio; coordinatore per l'esecuzione se ci sono più imprese", _r(a, "art. 114 c. 2; D.Lgs. 81/2008, art. 90", "art. 101; D.Lgs. 81/2008, art. 90"))),
    "41": lambda a, l, d, g: _s("Solo se il contratto si modifica", _r(a, "art. 120", "art. 106")),
    "42": lambda a, l, d, g: _s("Solo se si usa un'opzione prevista dal contratto", _r(a, "art. 120 c. 1 lett. a", "art. 106 c. 1 lett. a")),
    "43": lambda a, l, d, g: _s("Solo se c'è una variante in corso d'opera", _r(a, "art. 120", "art. 106")),
    "44": lambda a, l, d, g: _s("Solo se ci sono ordinativi aggiuntivi"),
    "45": lambda a, l, d, g: _s("Per i lavori le fatture stanno di norma in 49_Contab", _r(a, "art. 125", "art. 113-bis")) if l else _n("Fatture e pagamenti", _r(a, "art. 125", "art. 113-bis")),
    "47": lambda a, l, d, g: _n("Verbale di consegna, di norma entro 45 giorni dalla stipula: fa decorrere il termine dei lavori", _r(a, "allegato II.14, art. 3", "D.M. 49/2018, art. 5")) if l
    else _s("Avvio dell'esecuzione dato dal direttore dell'esecuzione", _r(a, "allegato II.14, art. 31 c. 2 lett. c", "D.M. 49/2018, art. 19")),
    "48": lambda a, l, d, g: _s("Ordini di servizio, verbali e corrispondenza, se ci sono", _r(a, "art. 114", "art. 101")),
    "49": _contabilita,
    "50": lambda a, l, d, g: _s("Solo se ci sono subcontratti che non sono subappalto: vanno comunicati prima di iniziare", _r(a, "art. 119 c. 2", "art. 105 c. 2")),
    "51": lambda a, l, d, g: _s("Solo se c'è subappalto: serve l'autorizzazione", _r(a, "art. 119", "art. 105")),
    "52": lambda a, l, d, g: _s("Solo se l'operatore chiede una proroga", _r(a, "art. 121 c. 8", "art. 107 c. 5")),
    "53": lambda a, l, d, g: _s("Solo se l'esecuzione è stata sospesa", _r(a, "art. 121", "art. 107")),
    "54": _ultimazione,
    "56": _solo_lavori(lambda a: _s("Solo se servono allacci")),
    "57": _solo_lavori(lambda a: _s("Solo se c'è un'attività soggetta ai controlli dei Vigili del fuoco", "D.P.R. 151/2011, art. 4")),
    "58": _solo_lavori(lambda a: _s("Dichiarazioni di conformità se si toccano impianti, e disegni come costruito", "D.M. 37/2008, art. 7")),
    "59": lambda a, l, d, g: _s("Prove e controlli in corso di esecuzione, se previsti", _r(a, "art. 116 c. 11", "art. 111")),
    "91": lambda a, l, d, g: _chiusura(a, "91"),
    "93": lambda a, l, d, g: _s("Atti collegati alla regolare esecuzione, se ci sono"),
    "95": lambda a, l, d, g: _chiusura(a, "95"),
    "97": _solo_lavori(lambda a: _s("Consegna a chi fa la manutenzione, se previsto")),
}  # fmt: skip


# --------------------------------------------------------------------------- certificato finale

CRE, COLLAUDO, CONFORMITA, SCELTA = "cre", "collaudo", "verifica_conformita", "scelta"
NOMI_CERTIFICATO = {CRE: "Certificato di regolare esecuzione", COLLAUDO: "Collaudo tecnico-amministrativo",
                    CONFORMITA: "Certificato di verifica di conformità", SCELTA: "Certificato di regolare esecuzione o collaudo"}  # fmt: skip

# allegato II.14, art. 28 c. 1 lett. b): sopra 1 milione il CRE è escluso se ricorre anche uno solo di questi casi
ESCLUSIONI_CRE = (
    ("classe_uso", "Opera nuova o esistente in classe d'uso III o IV (non vale per la manutenzione)"),
    ("strutture_complesse", "Opera soprattutto strutturale, non usuale o con calcoli e verifiche complessi"),
    ("sismica", "Miglioramento o adeguamento sismico"),
    ("ppp", "Finanza di progetto, locazione finanziaria, contratto di disponibilità, contraente generale"),
    ("rup_progettista_dl", "Il RUP è stato anche progettista o direttore dei lavori"),
)


@dataclass(frozen=True)
class Certificato:
    tipo: str
    motivo: str
    riferimento: str
    chi: str
    termine_mesi: int = 0
    termine_giorni: int = 0
    termine: str = ""
    da_confermare: bool = False  # servono le risposte sulle esclusioni

    @property
    def fase(self) -> str | None:
        return {CRE: "91", COLLAUDO: "95", CONFORMITA: "95"}.get(self.tipo)


def certificato(a: Affidamento, esclusioni: dict[str, bool] | None = None) -> Certificato | None:
    """Il certificato dovuto a fine esecuzione; None se non si può dire (codice o natura non indicati)."""
    if a.codice is None or a.natura is None:
        return None
    limite = soglia(a.natura, a.data)
    if a.natura == LAVORI:
        chi_cre, chi_coll = "Lo emette il direttore dei lavori, lo conferma il RUP", "Lo emette l'organo di collaudo, nominato entro 30 giorni dalla consegna"
        rif_cre, rif_coll = (("D.Lgs. 36/2023, art. 116 c. 7 e allegato II.14, art. 28", "D.Lgs. 36/2023, art. 116 e allegato II.14, artt. 13-27")
                             if a.codice == C36 else ("D.Lgs. 50/2016, art. 102 c. 2", "D.Lgs. 50/2016, art. 102"))  # fmt: skip
        cre = {"termine_mesi": 3, "termine": "entro 3 mesi dall'ultimazione"}
        coll = {"termine_mesi": 6, "termine": "entro 6 mesi dall'ultimazione, fino a un anno se particolarmente complesso"}
        if a.importo is None:
            return Certificato(SCELTA, "Manca l'importo del contratto", rif_cre, chi_cre, da_confermare=True)
        if a.importo <= 1_000_000:
            visto = " Sotto 40.000 euro può bastare il visto del direttore dei lavori sulle fatture." if a.importo < 40_000 else ""
            return Certificato(CRE, "Lavori fino a 1 milione di euro: l'ente può scegliere il CRE al posto del collaudo." + visto, rif_cre, chi_cre, **cre)
        if a.importo >= limite:
            return Certificato(COLLAUDO, "Lavori pari o sopra la soglia europea: il collaudo è obbligatorio.", rif_coll, chi_coll, **coll)
        if a.codice == C50:
            return Certificato(SCELTA, "Lavori tra 1 milione e la soglia europea: il CRE è ammesso solo nei casi previsti.", rif_cre, chi_cre, da_confermare=True)
        risposte = {k: (esclusioni or {}).get(k) for k, _ in ESCLUSIONI_CRE}
        if any(risposte.values()):
            return Certificato(COLLAUDO, "Lavori sopra 1 milione con uno dei casi che escludono il CRE.", rif_coll, chi_coll, **coll)
        if all(v is False for v in risposte.values()):
            return Certificato(CRE, "Lavori tra 1 milione e la soglia europea, senza i casi che escludono il CRE.", rif_cre, chi_cre, **cre)
        return Certificato(SCELTA, "Lavori tra 1 milione e la soglia europea: il CRE è ammesso solo se non ricorre nessuno dei casi elencati.", rif_cre, chi_cre, da_confermare=True)
    rif = "D.Lgs. 36/2023, allegato II.14, art. 38" if a.codice == C36 else "D.Lgs. 50/2016, art. 102 c. 2"
    if a.importo is None or a.importo < limite:
        return Certificato(CRE, "Servizi e forniture sotto soglia: il CRE può sostituire la verifica di conformità.", rif, "Lo emette il direttore dell'esecuzione, lo conferma il RUP",
                           termine_mesi=0 if a.codice == C36 else 3,
                           termine="nessun termine proprio nell'art. 38" if a.codice == C36 else "entro 3 mesi dall'ultimazione")  # fmt: skip
    return Certificato(CONFORMITA, "Servizi e forniture pari o sopra soglia: verifica di conformità.", "D.Lgs. 36/2023, allegato II.14, artt. 36 e 37" if a.codice == C36 else "D.Lgs. 50/2016, art. 102",
                       "La fa il RUP o il direttore dell'esecuzione", termine_giorni=60 if a.codice == C36 else 0,
                       termine="entro 60 giorni dall'ultimazione" if a.codice == C36 else "")  # fmt: skip


def _chiusura(a: Affidamento, codice: str) -> Regola:
    c = certificato(a)
    if c is None:
        return _s("Certificato di regolare esecuzione oppure collaudo: serve la natura della prestazione")
    if c.fase is None:
        return _s(c.motivo, c.riferimento)
    if c.fase == codice:
        return _n(f"{c.motivo} {c.chi}" + (f", {c.termine}." if c.termine else "."), c.riferimento)
    return _s("Solo se si sceglie il collaudo al posto del CRE", c.riferimento) if codice == "95" else _no("È dovuto il collaudo o la verifica di conformità (fase 95)", c.riferimento)


# --------------------------------------------------------------------------- ruoli dei lavori

# sigla (common/contratti/tipi_ruolo.RIFERIMENTO) -> regola
def ruoli_dei_lavori(a: Affidamento, esclusioni: dict[str, bool] | None = None) -> dict[str, Regola]:
    c = certificato(a, esclusioni)
    collaudo = c is not None and c.tipo == COLLAUDO
    r = {
        "PROG": _n("Progettista, interno o esterno", _r(a, "art. 41", "artt. 23 e 24")),
        "DLL": _n("Uno per ogni contratto di lavori, nominato prima dell'avvio", _r(a, "art. 114 c. 2", "art. 101")),
        "CSP": _s("Se è prevista più di un'impresa, anche non contemporanea", "D.Lgs. 81/2008, art. 90 c. 3"),
        "CSE": _s("Se è prevista più di un'impresa, anche non contemporanea", "D.Lgs. 81/2008, art. 90 c. 4"),
        "COLL": _n("Collaudo obbligatorio: nomina entro 30 giorni dalla consegna", _r(a, "art. 116 e allegato II.14, art. 14", "art. 102")) if collaudo
        else _s("Se si fa il collaudo, o per il collaudo statico delle strutture", _r(a, "art. 116", "art. 102")),
        "VER": _s("Verifica del progetto: può farla il RUP o l'ufficio nei casi ammessi; mai chi ha progettato", _r(a, "art. 42 e allegato I.7", "art. 26")),
    }  # fmt: skip
    if a.codice is None:
        return {k: _s(v.motivo) for k, v in r.items()}
    return r


def scadenza(c: Certificato, ultimazione: date | None) -> date | None:
    from datetime import timedelta

    from common.contratti.cronologia import aggiungi_mesi

    if ultimazione is None or not (c.termine_mesi or c.termine_giorni):
        return None
    return aggiungi_mesi(ultimazione, c.termine_mesi) + timedelta(days=c.termine_giorni)


def descrivi(a: Affidamento) -> dict[str, Any]:
    return {"natura": a.natura, "codice": a.codice, "procedura": a.procedura, "importo": float(a.importo) if a.importo is not None else None,
            "manutenzione": a.manutenzione, "soglia_europea": float(soglia(a.natura, a.data)) if a.natura else None}  # fmt: skip
