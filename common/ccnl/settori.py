"""Costanti dei CCNL: macrosettori del CNEL (lettera iniziale del codice), sezioni e divisioni ATECO 2025
(con cui il CNEL classifica il campo di applicazione dei CCNL per le stazioni appaltanti), nature della
prestazione del modulo RUP, confederazioni del file del CNEL, regole dell'assistenza (regole.yaml)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

from common.ccnl import testo as T

REGOLE = Path(__file__).with_name("regole.yaml")

# Codice alfanumerico unico del CNEL: una lettera (macrosettore) e tre caratteri alfanumerici
RE_CODICE = re.compile(r"^[A-Z][A-Z0-9]{3}$")
# Valore del campo CCNL quando il contratto collettivo non si applica (prestazione professionale resa
# personalmente, senza dipendenti impiegati nell'appalto)
NON_APPLICABILE = "NA"
ETICHETTA_NON_APPLICABILE = "Non applicabile (prestazione professionale, nessun dipendente impiegato)"

MACROSETTORI = {
    "A": "Agricoltura",
    "B": "Chimici",
    "C": "Meccanici",
    "D": "Tessili",
    "E": "Alimentaristi",
    "F": "Edilizia, legno e arredamento",
    "G": "Poligrafici e spettacolo",
    "H": "Terziario, distribuzione e servizi",
    "I": "Trasporti",
    "J": "Credito e assicurazioni",
    "K": "Aziende di servizi (energia, acqua, ambiente, pulizie, telecomunicazioni)",
    "S": "Settore pubblico",
    "T": "Istruzione, sanità, assistenza, cultura",
    "V": "Contratti plurisettoriali, microsettoriali e altri",
    "Z": "Altri",
}

NATURE = ("lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa")
ETICHETTE_NATURA = {
    "lavori": "lavori", "servizi": "servizi", "servizi_intellettuali": "servizi di natura intellettuale",
    "fornitura": "fornitura (mera)", "fornitura_posa": "fornitura con posa in opera",
}  # fmt: skip

# Colonne «sì/no» delle confederazioni nei file del CNEL -> chiave in `confederazioni`
CONFEDERAZIONI = {
    "confindustria": "Confindustria", "confapi": "Confapi", "confcommercio": "Confcommercio",
    "confesercenti": "Confesercenti", "confartigianato cna casa": "Confartigianato, CNA, Casartigiani",
    "legacoop confcooperative agci": "Legacoop, Confcooperative, AGCI", "cgil cisl uil": "CGIL, CISL, UIL",
    "confsal": "Confsal", "cisal": "Cisal", "ugl": "UGL",
}  # fmt: skip
SINDACALI_MAGGIORI = "cgil_cisl_uil"


def chiave_confederazione(nome: str) -> str:
    return "_".join(nome.lower().split())


def normalizza_codice(codice: str | None) -> str | None:
    c = (codice or "").strip().upper()
    if c == NON_APPLICABILE:
        return c
    return c if RE_CODICE.match(c) else None


SEZIONI_ATECO = {
    "A": "Agricoltura, silvicoltura e pesca",
    "B": "Attività estrattive",
    "C": "Attività manifatturiere",
    "D": "Fornitura di energia elettrica, gas, vapore e aria condizionata",
    "E": "Fornitura di acqua; gestione di reti fognarie, attività di trattamento dei rifiuti e risanamento",
    "F": "Costruzioni",
    "G": "Commercio all'ingrosso e al dettaglio",
    "H": "Trasporto e magazzinaggio",
    "I": "Attività dei servizi di alloggio e di ristorazione",
    "J": "Attività editoriali, trasmissioni radiofoniche e produzione e distribuzione di contenuti",
    "K": "Telecomunicazioni, programmazione e consulenza informatica, infrastrutture informatiche e altre attività dei servizi d'informazione",
    "L": "Attività finanziarie e assicurative",
    "M": "Attività immobiliari",
    "N": "Attività professionali, scientifiche e tecniche",
    "O": "Attività amministrative e di servizi di supporto",
    "P": "Amministrazione pubblica e difesa; assicurazione sociale obbligatoria",
    "Q": "Istruzione e formazione",
    "R": "Attività per la salute umana e di assistenza sociale",
    "S": "Attività artistiche, sportive e di divertimento",
    "T": "Altre attività di servizi",
    "U": "Attività di famiglie e convivenze come datori di lavoro per personale domestico e produzione di beni e servizi indifferenziati per uso proprio da parte di famiglie e convivenze",
    "V": "Attività di organizzazioni e organismi extraterritoriali",
    "Z": "CCNL plurisettoriali o non riferiti a settori ATECO",
}
DIVISIONI_ATECO = {
    "00": ("Z", "CCNL plurisettoriali e CCNL con campo di applicazione non riferito a settori ATECO"),
    "01": ("A", "Produzioni vegetali e animali, caccia e servizi connessi"),
    "02": ("A", "Silvicoltura e utilizzo di aree forestali"),
    "03": ("A", "Pesca e acquacoltura"),
    "05": ("B", "Estrazione di carbone e lignite"),
    "06": ("B", "Estrazione di petrolio greggio e gas naturale"),
    "07": ("B", "Estrazione di minerali metalliferi"),
    "08": ("B", "Altre attività estrattive"),
    "09": ("B", "Attività dei servizi di supporto all'estrazione"),
    "10": ("C", "Produzione di prodotti alimentari"),
    "11": ("C", "Produzione di bevande"),
    "12": ("C", "Produzione di prodotti del tabacco"),
    "13": ("C", "Fabbricazione di tessili"),
    "14": ("C", "Fabbricazione di articoli di abbigliamento"),
    "15": ("C", "Fabbricazione di pelli e cuoi e articoli in pelle e simili di altri materiali"),
    "16": ("C", "Produzione e lavorazione del legno e dei prodotti a base di legno e sughero, esclusi i mobili; fabbricazione di articoli in paglia e materiale da intreccio"),
    "17": ("C", "Fabbricazione di carta e di prodotti di carta"),
    "18": ("C", "Stampa e riproduzione di supporti registrati"),
    "19": ("C", "Fabbricazione di coke e prodotti derivanti dalla raffinazione del petrolio"),
    "20": ("C", "Fabbricazione di prodotti chimici"),
    "21": ("C", "Fabbricazione di prodotti farmaceutici di base e di preparati farmaceutici"),
    "22": ("C", "Fabbricazione di prodotti in gomma e in materie plastiche"),
    "23": ("C", "Fabbricazione di altri prodotti della lavorazione di minerali non metalliferi"),
    "24": ("C", "Fabbricazione di metalli di base"),
    "25": ("C", "Fabbricazione di prodotti in metallo, esclusi macchinari e attrezzature"),
    "26": ("C", "Fabbricazione di computer e prodotti di elettronica e ottica"),
    "27": ("C", "Fabbricazione di apparecchiature elettriche"),
    "28": ("C", "Fabbricazione di macchinari e apparecchiature n.c.a."),
    "29": ("C", "Fabbricazione di autoveicoli, rimorchi e semirimorchi"),
    "30": ("C", "Fabbricazione di altri mezzi di trasporto"),
    "31": ("C", "Fabbricazione di mobili"),
    "32": ("C", "Altre attività manifatturiere"),
    "33": ("C", "Riparazione, manutenzione e installazione di macchine e apparecchiature"),
    "35": ("D", "Fornitura di energia elettrica, gas, vapore e aria condizionata"),
    "36": ("E", "Raccolta, trattamento e fornitura di acqua"),
    "37": ("E", "Gestione delle reti fognarie"),
    "38": ("E", "Attività di raccolta, recupero e smaltimento dei rifiuti"),
    "39": ("E", "Attività di risanamento e altri servizi di gestione dei rifiuti"),
    "41": ("F", "Costruzione di edifici residenziali e non residenziali"),
    "42": ("F", "Ingegneria civile"),
    "43": ("F", "Lavori di costruzione specializzati"),
    "46": ("G", "Commercio all'ingrosso"),
    "47": ("G", "Commercio al dettaglio"),
    "49": ("H", "Trasporto terrestre e trasporto mediante condotte"),
    "50": ("H", "Trasporto marittimo e per vie d'acqua interne"),
    "51": ("H", "Trasporto aereo"),
    "52": ("H", "Magazzinaggio, deposito e attività di supporto ai trasporti"),
    "53": ("H", "Attività postali e di corriere"),
    "55": ("I", "Servizi di alloggio"),
    "56": ("I", "Attività di servizi di ristorazione"),
    "58": ("J", "Attività editoriali"),
    "59": ("J", "Attività di produzione, post-produzione e distribuzione cinematografica, di video e programmi televisivi, di registrazioni musicali e sonore"),
    "60": ("J", "Attività di programmazione, trasmissione, agenzie di stampa e altre attività di distribuzione di contenuti"),
    "61": ("K", "Telecomunicazioni"),
    "62": ("K", "Attività di programmazione, consulenza informatica e attività connesse"),
    "63": ("K", "Infrastrutture informatiche, elaborazione dati, hosting e altri servizi di informazione"),
    "64": ("L", "Attività dei servizi finanziari, escluse le assicurazioni e i fondi pensione"),
    "65": ("L", "Assicurazioni, riassicurazioni e fondi pensione, escluse le assicurazioni sociali obbligatorie"),
    "66": ("L", "Attività ausiliarie dei servizi finanziari e delle attività assicurative"),
    "68": ("M", "Attività immobiliari"),
    "69": ("N", "Attività legali e di contabilità"),
    "70": ("N", "Attività di sedi centrali e consulenza gestionale"),
    "71": ("N", "Attività di architettura e ingegneria; collaudi e analisi tecniche"),
    "72": ("N", "Ricerca scientifica e sviluppo"),
    "73": ("N", "Attività di pubblicità, ricerche di mercato e pubbliche relazioni"),
    "74": ("N", "Altre attività professionali, scientifiche e tecniche"),
    "75": ("N", "Servizi veterinari"),
    "77": ("O", "Attività di noleggio e leasing operativo"),
    "78": ("O", "Attività di ricerca, selezione, fornitura di risorse umane"),
    "79": ("O", "Attività di agenzie di viaggio, tour operator e altri servizi di prenotazione e attività connesse"),
    "80": ("O", "Attività di investigazione e vigilanza"),
    "81": ("O", "Attività di servizi per edifici e per la cura del paesaggio"),
    "82": ("O", "Attività amministrative, di supporto per le funzioni di ufficio e altri servizi di supporto alle imprese"),
    "84": ("P", "Amministrazione pubblica e difesa; assicurazione sociale obbligatoria"),
    "85": ("Q", "Istruzione e formazione"),
    "86": ("R", "Attività per la salute umana"),
    "87": ("R", "Attività di assistenza residenziale"),
    "88": ("R", "Attività di assistenza sociale non residenziale"),
    "90": ("S", "Attività di creazione artistica e rappresentazioni artistiche"),
    "91": ("S", "Attività di biblioteche, archivi, musei e altre attività culturali"),
    "92": ("S", "Attività di scommesse, lotterie e altri giochi d'azzardo"),
    "93": ("S", "Attività sportive, di intrattenimento e divertimento"),
    "94": ("T", "Attività delle organizzazioni associative"),
    "95": ("T", "Riparazione e manutenzione di computer, beni per uso personale e per la casa, autoveicoli e motocicli"),
    "96": ("T", "Attività di servizi alla persona"),
    "97": ("U", "Attività di famiglie e convivenze come datori di lavoro per personale domestico"),
    "98": ("U", "Produzione di beni e di servizi indifferenziati per uso proprio da parte di famiglie e convivenze"),
    "99": ("V", "Attività di organizzazioni e organismi extraterritoriali"),
}


def descrizione_divisione(divisione: str) -> str:
    d = DIVISIONI_ATECO.get(divisione)
    return d[1] if d else divisione


# --------------------------------------------------------------------------- regole (regole.yaml)

@dataclass
class RegolaParole:
    nome: str
    frasi: list[tuple[str, ...]]  # radici di ogni parola o frase
    divisioni: dict[str, float]
    ccnl: list[str]
    professionale: bool = False


@dataclass
class RegolaRiconoscimento:
    nome: str
    frasi: list[tuple[str, ...]]
    ccnl: str
    varianti: list[tuple[str, str]] = field(default_factory=list)  # (radice, codice)


@dataclass
class Regole:
    natura: dict[str, dict[str, float]] = field(default_factory=dict)
    cpv: dict[str, dict[str, float]] = field(default_factory=dict)
    parole: list[RegolaParole] = field(default_factory=list)
    riconoscimento: list[RegolaRiconoscimento] = field(default_factory=list)

    def divisioni_cpv(self, cpv: str | None) -> tuple[str, dict[str, float]] | None:
        """(prefisso usato, divisioni ATECO) per un codice CPV, dalla regola con il prefisso più lungo."""
        cifre = re.sub(r"\D", "", cpv or "")[:8]
        for n in range(min(len(cifre), 8), 1, -1):
            if (p := cifre[:n]) in self.cpv:
                return p, self.cpv[p]
        return None


def _divisioni(v) -> dict[str, float]:
    return {str(k).zfill(2): float(p) for k, p in (v or {}).items()}


@cache
def regole(percorso: Path = REGOLE) -> Regole:
    dati = yaml.safe_load(percorso.read_text(encoding="utf-8")) or {}
    r = Regole(
        natura={k: _divisioni(v) for k, v in (dati.get("natura") or {}).items()},
        cpv={str(k): _divisioni(v) for k, v in (dati.get("cpv") or {}).items()},
    )
    for voce in dati.get("parole") or []:
        frasi = [tuple(T.radici(str(p))) for p in voce.get("parole") or []]
        r.parole.append(RegolaParole(
            nome=str(voce.get("nome") or ""), frasi=[f for f in frasi if f], divisioni=_divisioni(voce.get("divisioni")),
            ccnl=[str(c).upper() for c in voce.get("ccnl") or []], professionale=bool(voce.get("professionale")),
        ))  # fmt: skip
    for voce in dati.get("riconoscimento") or []:
        frasi = [tuple(T.radici(str(p))) for p in voce.get("frasi") or []]
        varianti = [(T.radice(T.parole(str(a))[0]), str(c).upper()) for a, c in voce.get("varianti") or [] if T.parole(str(a))]
        r.riconoscimento.append(RegolaRiconoscimento(
            nome=str(voce.get("nome") or ""), frasi=[f for f in frasi if f], ccnl=str(voce["ccnl"]).upper(), varianti=varianti))
    return r
