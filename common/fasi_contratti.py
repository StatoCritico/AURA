r"""AURA - Fasi dei contratti v06 (18/12/2026): le cartelle di fase dentro la cartella di ogni contratto
dell'archivio CONTRATTI, i gruppi di primo livello e il riconoscimento delle cartelle già sul disco.

Fonte: progettazione/fasi/fasi_contratti_v06.xlsx (fogli «Fasi_v06» e «Corrispondenza»), l'elenco di
lavoro che modificano l'Ufficio tecnico e i RUP (vedi progettazione/fasi/LEGGIMI.md). La migrazione
deploy/k8s/sql/0108_fasi_v06.sql porta le stesse fasi nel database; common/tests/test_fasi_contratti.py
verifica che file, migrazione e questo elenco coincidano.

Le v06 sostituiscono le v04 (regole del 9/11/2026, D108, migrazione 0063); la v05 dell'11/12/2026 non è
mai stata applicata in AURA (rispetto alla v05 la v06 rinumera la progettazione 30-39, con DOCFAP e DIP
prima del PFTE, e l'esecuzione 40-60). Le cartelle sul disco NON si rinominano: AURA crea d'ora in poi le cartelle v06 e riconosce
quelle esistenti con `riconosci_cartella`: nome v06, v05 o v04 esatto, poi parole chiave (colonna
«Parole chiave riconosciute nei nomi attuali»).
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple


class FaseV06(NamedTuple):
    codice: str  # "00"-"99"
    cartella: str  # nome della cartella, es. "12_Busta_Amm"
    contenuto: str  # colonna «Contenuto» (descrizione della fase)
    parole: str | None  # parole chiave per riconoscere i nomi attuali, separate da virgole
    bitrix_lavori: str | None  # fase di Bitrix24 corrispondente (pipeline Lavori)
    bitrix_servizi: str | None  # fase di Bitrix24 corrispondente (pipeline Servizi)
    codice_v04: str | None  # colonna «Codice v04» ("01 (parte)" = parte del contenuto della v04)
    codice_v05: str | None  # colonna «Codice v05»

    @property
    def nome(self) -> str:
        """Nome leggibile: la cartella senza il numero, con gli spazi ("Busta Amm")."""
        return self.cartella[3:].replace("_", " ")

    @property
    def descrizione(self) -> str:
        return self.contenuto[:1].upper() + self.contenuto[1:]

    @property
    def ordine(self) -> int:
        return int(self.codice) * 10


# Fasi v06: i codici «(libero)» del file NON sono fasi (restano liberi per fasi future).
FASI_V06: list[FaseV06] = [
    FaseV06("00", "00_Corrisp", "corrispondenza con operatori economici, uffici ed enti non legata a una fase precisa; può servire in qualsiasi momento",
            "CORRISP, PEC, NOTA, COMUNICAZION", None, None, None, "00"),
    FaseV06("01", "01_Istruttoria", "modulo rup, dichiarazioni RUP/DEC (conflitto d'interessi), preventivo",
            "ISTRUTT, SCHEDA, DICHIARAZ, DICH RUP, CONFLITT, DICASS, PARCELL", "Attivazione", "Pianificazione", "01", "01"),
    FaseV06("02", "02_Normativa", "normativa, circolari, esempi di atti riferiti al contratto (in futuro passerà all'assistente di AURA)",
            None, None, None, "02", "02"),
    FaseV06("03", "03_Allegati", "CSA, disciplinare, elaborati progettuali e documenti posti a base dell'affidamento",
            "CSA, DISCIPLINARE, ELABORATI, CAPITOLATO, RELAZION, PROGETTO, DUVRI, PSC, CME", "Attivazione", "Pianificazione", "01 (parte)", "03"),
    FaseV06("05", "05_Indizione", "determina/decisione a contrarre, atto di indizione della procedura",
            "INDIZIONE, A CONTRARRE", None, None, None, "05"),
    FaseV06("06", "06_Pubblicazioni", "bandi, avvisi, avviso esplorativo/indagine di mercato, esiti pubblicati",
            "BANDO, AVVISO, AVVISO ESPLORATIVO, INDAGINE DI MERCATO, PUBBLICAZ, ESITO", None, None, None, "06"),
    FaseV06("08", "08_Invito", "lettera/mail d'invito, richiesta di preventivo, disponibilità",
            "INVITO, DISPONIBILIT, MAIL, RICHIESTA, TRATTATIVA, GARA", None, "Offerta", "03", "08"),
    FaseV06("09", "09_CIG_CUP", "acquisizione di CIG e CUP, schede ANAC",
            "CIG, CUP, AVCP, SIMOG", "Attivazione", "Pianificazione", "01 (parte)", "09"),
    FaseV06("10", "10_Quesiti", "chiarimenti richiesti dagli operatori e risposte",
            "QUESIT, CHIARIMENT", None, None, None, "10"),
    FaseV06("12", "12_Busta_Amm", "busta amministrativa dell'operatore: DGUE, dichiarazioni, patto di integrità, tracciabilità",
            "BUSTA AMM, BS AMM, DGUE, PATTO, TRACCIABILIT", None, "Offerta", "03 (parte)", "12"),
    FaseV06("13", "13_Busta_Tec", "offerta tecnica; se più d'una, una sottocartella per offerente",
            "BUSTA TEC, BS TEC, OFFERTA TECNICA", None, "Offerta", "05 (parte)", "13"),
    FaseV06("14", "14_Busta_Eco", "offerta economica, preventivi ricevuti; se più d'una, una sottocartella per offerente. Se c'è una sola fase di offerta si usa solo questa",
            "OFFERT, PREVENTIV, BS ECON, OFFERTA ECONOMICA, CONFRONTO", None, "Offerta", "05", "14"),
    FaseV06("16", "16_Commissione", "nomina della commissione giudicatrice, dichiarazioni e curricula dei commissari",
            "COMMISSION, COMMISSARI", None, None, None, "16"),
    FaseV06("17", "17_Seggio_Gara", "nomina del seggio di gara e dichiarazioni dei componenti",
            "SEGGIO", None, None, None, "17"),
    FaseV06("18", "18_Verbali", "verbali di gara (sedute pubbliche e riservate); sostituisce 18_Moduli",
            "VERBAL", None, None, "18", "18"),
    FaseV06("20", "20_Controlli", "controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale",
            "CONTROLL, DURC, ANAC, REQUISITI, VERIFICH, CASELLARIO", None, None, "07", "20"),
    FaseV06("21", "21_Soccorso", "soccorso istruttorio: richieste di integrazione e risposte",
            "SOCCORSO, INTEGRAZION", None, None, None, "21"),
    FaseV06("23", "23_Aggiudicazione", "atto di aggiudicazione/affidamento: determina, provvedimento, delibera, decreto",
            "AGGIUDICAZ, DETERMINA, PROVVEDIMENTO, AFFIDAMENTO, DELIBERA, DECRETO, ADESIONE", None, "Affidamento", "09", "23"),
    FaseV06("25", "25_Deroghe", "richieste e autorizzazioni di deroga",
            None, None, None, "04", "25"),
    FaseV06("26", "26_Accesso_Atti", "richieste di accesso agli atti e relativi riscontri; solo se c'è una richiesta, in qualsiasi momento",
            "ACCESSO, ACCESSO AGLI ATTI", None, None, "10", "26"),
    FaseV06("29", "29_Contratto", "contratto/lettera contratto, cauzione, polizze",
            "CONTRATTO, CAUZ, POLIZZ, SCONTO, STIPULA, GARANZIA", None, "Affidamento", "11", "29"),
    FaseV06("31", "31_DOCFAP", "documento di fattibilità delle alternative progettuali (D.Lgs. 36/2023, allegato I.7)",
            "DOCFAP, ALTERNATIVE PROGETTUALI", None, None, None, None),
    FaseV06("32", "32_DIP", "documento di indirizzo alla progettazione (D.Lgs. 36/2023, allegato I.7)",
            "DIP, INDIRIZZO ALLA PROGETTAZIONE, DPP", None, None, None, None),
    FaseV06("33", "33_PFTE", "progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti)",
            "PFTE, FATTIBILIT, PRELIMINARE, DEFINITIVO", None, None, "21", "39"),
    FaseV06("34", "34_Esecutivo", "progetto esecutivo",
            "ESECUTIVO", None, None, "23", "40"),
    FaseV06("35", "35_Verifica", "verifica del progetto (rapporti di verifica, controdeduzioni)",
            "VERIFICA PROGETTO, RAPPORTO DI VERIFICA", None, None, "25", "41"),
    FaseV06("36", "36_Validazione", "validazione del progetto (verbale di validazione)",
            "VALIDAZIONE", None, None, "27", "42"),
    FaseV06("37", "37_Pareri", "pareri di enti",
            "PARER", None, None, "29", "43"),
    FaseV06("40", "40_Professionisti", "riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori)",
            "PROFESSIONIST, PROGETTIST, CSE, CSP, DL, DIREZIONE, COORDINATORE", None, None, "13", "31"),
    FaseV06("41", "41_Modifiche", "modifiche contrattuali",
            "MODIFIC", None, None, "15", "32"),
    FaseV06("42", "42_Opzioni", "attivazione di opzioni e integrazioni previste dal contratto",
            None, None, None, "16", "33"),
    FaseV06("43", "43_Varianti", "varianti",
            "VARIANT", None, None, "17", "34"),
    FaseV06("44", "44_Ordini", "ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione); diversi dagli ordini di servizio all'affidatario, che stanno in 48_Esecuzione",
            "ORDINATIVO, ORDINE INTEGRATIVO, ORDINI INTEGRATIVI, ORD INTEGR", None, None, "19", "36"),
    FaseV06("45", "45_Fatture", "fatture e pagamenti del contratto (per i lavori la contabilità resta in 49_Contab)",
            None, None, None, "20", "37"),
    FaseV06("47", "47_Consegna", "verbale di consegna lavori / avvio",
            "CONSEGNA, AVVIO", "Consegna lavori", None, "41", "45"),
    FaseV06("48", "48_Esecuzione", "ordini di servizio, corrispondenza, verbali, documenti di esecuzione",
            "ESECUZ, CORRISPONDENZA, ORDIN", "Esecuzione", "Esecuzione", "43", "46"),
    FaseV06("49", "49_Contab", "contabilità: certificati di pagamento, SAL, fatture",
            "CONTAB, SAL, FATTUR, CP, PAGAMENT, LIQUIDAZ, STATO AVANZAMENTO", None, None, "45", "47"),
    FaseV06("50", "50_Subaffidamenti", "subaffidamenti (comunicati)",
            "SUBAFF", None, None, "46", "49"),
    FaseV06("51", "51_Subappalti", "subappalti (verificati)",
            "SUBAPP", None, None, "47", "50"),
    FaseV06("52", "52_Proroghe", "proroghe dei termini",
            None, None, None, "48", "52"),
    FaseV06("53", "53_Sospensioni", "verbali di sospensione e ripresa",
            "SOSPENS", "Sospensione", None, "49", "53"),
    FaseV06("54", "54_Ultimazione", "certificato di ultimazione",
            "ULTIMAZ", "Ultimazione", None, "51", "54"),
    FaseV06("56", "56_Allacci", "richieste e pratiche di allaccio",
            "ALLACC", None, None, "53", "56"),
    FaseV06("57", "57_Scia_VVF", "SCIA e pratiche Vigili del Fuoco",
            "SCIA, VVF, VIGILI", None, None, "55", "57"),
    FaseV06("58", "58_Doc_Tecnica", "solo documentazione tecnica: DiCo, as-built",
            "DICO, ASBUILT, AS BUILT, CONFORMIT, DOCUMENTAZIONE TECN", "Documentazione", None, "57", "58"),
    FaseV06("59", "59_Prove_Verifiche", "prove, controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare); 20_Controlli resta per i requisiti dell'affidamento",
            "CONTROLLI MANUALI, FATTURE DA LIQUIDARE", None, None, "59", "59"),
    FaseV06("91", "91_CRE", "certificato di regolare esecuzione",
            "CRE, REGOLARE ESEC, CERTIFICATO", None, None, "91", "91"),
    FaseV06("93", "93_Reg_Esec", "regolare esecuzione in chiusura: atti e documenti collegati",
            "REGOLARE ESECUZIONE", None, None, "93", "93"),
    FaseV06("95", "95_Collaudo", "collaudo / verifica di conformità, svincolo cauzione",
            "COLLAUD, VERIFICA CONFORM", "Collaudo", "Verifica conformità", "95", "95"),
    FaseV06("97", "97_Consegna_Finale", "consegna finale all'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione",
            "CONSEGNA FINALE, CONSEGNA IMPRESA MANUTENZIONE, PASSAGGIO MANUTENZIONE", "Consegna finale", None, "97", "97"),
    FaseV06("98", "98_Revoca", "revoca o annullamento della procedura",
            None, None, None, "98", "98"),
    FaseV06("99", "99_Archivio", "versioni superate, materiale obsoleto",
            "ARCHIVIO, OBSOLET, VECCHI, SUPERATO, BOZZE (il prefisso Z_ viene ignorato)", None, None, "99", "99"),
]  # fmt: skip

# Foglio «Corrispondenza»: cartella v04 -> cartella v05 -> cartella v06 (39 fasi v04, tutte con corrispondente).
CORRISPONDENZA: list[tuple[str, str, str]] = [
    ("01_Istruttoria", "01_Istruttoria", "01_Istruttoria"),
    ("02_Normative", "02_Normativa", "02_Normativa"),
    ("03_Invito", "08_Invito", "08_Invito"),
    ("04_Deroghe", "25_Deroghe", "25_Deroghe"),
    ("05_Offerte", "14_Busta_Eco", "14_Busta_Eco"),
    ("07_Controlli", "20_Controlli", "20_Controlli"),
    ("09_Atto", "23_Aggiudicazione", "23_Aggiudicazione"),
    ("10_AccessoAtti", "26_Accesso_Atti", "26_Accesso_Atti"),
    ("11_Contratto", "29_Contratto", "29_Contratto"),
    ("13_Professionisti", "31_Professionisti", "40_Professionisti"),
    ("15_Modifiche", "32_Modifiche", "41_Modifiche"),
    ("16_Opzioni", "33_Opzioni", "42_Opzioni"),
    ("17_Varianti", "34_Varianti", "43_Varianti"),
    ("18_Moduli", "18_Verbali", "18_Verbali"),
    ("19_Ordini", "36_Ordini", "44_Ordini"),
    ("20_Fatture", "37_Fatture", "45_Fatture"),
    ("21_PFTE", "39_PFTE", "33_PFTE"),
    ("23_Esecutivo", "40_Esecutivo", "34_Esecutivo"),
    ("25_Verifica", "41_Verifica", "35_Verifica"),
    ("27_Validazione", "42_Validazione", "36_Validazione"),
    ("29_Pareri", "43_Pareri", "37_Pareri"),
    ("41_Consegna", "45_Consegna", "47_Consegna"),
    ("43_Esecuzione", "46_Esecuzione", "48_Esecuzione"),
    ("45_Contab", "47_Contab", "49_Contab"),
    ("46_Subaffidamenti", "49_Subaffidamenti", "50_Subaffidamenti"),
    ("47_Subappalti", "50_Subappalti", "51_Subappalti"),
    ("48_Proroghe", "52_Proroghe", "52_Proroghe"),
    ("49_Sospensioni", "53_Sospensioni", "53_Sospensioni"),
    ("51_Ultimazione", "54_Ultimazione", "54_Ultimazione"),
    ("53_Allacci", "56_Allacci", "56_Allacci"),
    ("55_SciaVVF", "57_Scia_VVF", "57_Scia_VVF"),
    ("57_DocTecnica", "58_Doc_Tecnica", "58_Doc_Tecnica"),
    ("59_Controlli", "59_Prove_Verifiche", "59_Prove_Verifiche"),
    ("91_CRE", "91_CRE", "91_CRE"),
    ("93_RegEsec", "93_Reg_Esec", "93_Reg_Esec"),
    ("95_Collaudo", "95_Collaudo", "95_Collaudo"),
    ("97_ConsegnaFinale", "97_Consegna_Finale", "97_Consegna_Finale"),
    ("98_Revoca", "98_Revoca", "98_Revoca"),
    ("99_Archivio", "99_Archivio", "99_Archivio"),
]  # fmt: skip

# Gruppi di primo livello delle fasi, SOLO per la presentazione e per le regole di eliminazione
# degli atti (le cartelle restano <NN_Fase>): primo e ultimo codice (compresi), chiave, nome,
# contenuto. Coprono 00-99 senza buchi, così anche una fase nuova dell'amministratore ha il suo
# gruppo. Stessa tabella in frontend/src/lib/ui/atti/gruppi_fasi.dart (un test le confronta).
GRUPPI: list[tuple[int, int, str, str, str]] = [
    (0, 29, "affidamento", "Affidamento", "Istruttoria, gara o affidamento diretto, controlli, aggiudicazione e contratto"),
    (30, 39, "progettazione", "Progettazione", "DOCFAP, DIP, livelli di progetto, verifica, validazione e pareri"),
    (40, 60, "esecuzione", "Esecuzione", "Professionisti, modifiche, ordini e fatture, consegna, esecuzione, contabilità, subappalti, sospensioni, ultimazione, pratiche e prove"),
    (61, 90, "altre", "Altre fasi", "Codici liberi per fasi aggiunte dall'amministratore"),
    (91, 98, "chiusura", "Chiusura", "CRE, regolare esecuzione, collaudo, consegna finale, revoca"),
    (99, 99, "archivio", "Archivio", "Versioni superate, materiale obsoleto"),
]  # fmt: skip


def gruppo(codice: str | None) -> str | None:
    """Chiave del gruppo del codice ("23" -> "affidamento"), None se non è un numero 00-99."""
    try:
        numero = int(str(codice))
    except (TypeError, ValueError):
        return None
    return next((chiave for da, a, chiave, _n, _d in GRUPPI if da <= numero <= a), None)


PER_CODICE: dict[str, FaseV06] = {f.codice: f for f in FASI_V06}
# nome di cartella (minuscolo) -> codice v06, per versione
_V06: dict[str, str] = {f.cartella.lower(): f.codice for f in FASI_V06}
_V05: dict[str, str] = {v05.lower(): v06[:2] for _v04, v05, v06 in CORRISPONDENZA}
_V05.update({f"{f.codice_v05}_{f.cartella[3:]}".lower(): f.codice for f in FASI_V06 if f.codice_v05})
_V04: dict[str, str] = {v04.lower(): v06[:2] for v04, _v05, v06 in CORRISPONDENZA}

# cartella di lavoro temporanea per le bozze (_Lavoro, _Lavoro2, Z_LAVORO...): non è una fase
CARTELLA_LAVORO = "_Lavoro"
_LAVORO = re.compile(r"^(z_|_)?lavoro\d*$", re.I)
# cartelle dei contratti dentro un'altra cartella (applicativi dentro l'accordo quadro): non sono fasi
_CONTRATTO = re.compile(r"^(AQ\d{2}(CA\d{2})?|\d{2}[A-Z]\d{2})(_|$)", re.I)
_NUMERO = re.compile(r"^\d{2}[ _.\-]+")
_PREFISSO_Z = re.compile(r"^z_", re.I)


def e_cartella_lavoro(nome: str) -> bool:
    return bool(_LAVORO.match(nome.strip()))


def _normalizza(testo: str) -> str:
    """Maiuscolo, separatori come spazi, senza accenti: "Contabilità_SAL" -> "CONTABILITA SAL"."""
    testo = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[_\-.,;()]+", " ", testo.upper()).split())


def parole_chiave(fase: FaseV06) -> list[str]:
    """Parole chiave della fase, senza le note tra parentesi ("BOZZE (il prefisso Z_ ...)")."""
    testo = re.sub(r"\([^)]*\)", "", fase.parole or "")
    return [p for p in (_normalizza(x) for x in testo.split(",")) if p]


def _cerca(parola: str, testo: str) -> bool:
    """Parola chiave nel nome: le corte (fino a 4 lettere: CIG, SAL, DL, PEC...) solo come parola
    intera, le altre all'inizio di una parola ("CONTROLL" trova "CONTROLLI" e "CONTROLLO")."""
    fine = r"(?![A-Z0-9])" if len(parola) <= 4 else ""
    return re.search(r"(?<![A-Z0-9])" + re.escape(parola) + fine, testo) is not None


class Riconoscimento(NamedTuple):
    codice: str  # codice v06
    modo: str  # "v06", "v05", "v04" (nome esatto di quella versione) o "parole" (parola chiave)
    parola: str | None = None  # la parola chiave trovata (modo "parole")


def riconosci_cartella(nome: str) -> Riconoscimento | None:
    """Fase v06 di una cartella dentro la cartella del contratto, o None (non è una fase, è la
    cartella di lavoro o un contratto applicativo). Il solo numero non basta: "09_Atto" (v04) è
    23_Aggiudicazione, "09_CIG_CUP" (v06) è 09, "45_Contab" (v04) è 49_Contab."""
    nome = nome.strip()
    if not nome or nome.startswith(".") or e_cartella_lavoro(nome) or _CONTRATTO.match(nome):
        return None
    for candidato in (nome, _PREFISSO_Z.sub("", nome)):
        chiave = candidato.lower()
        for modo, tabella in (("v06", _V06), ("v05", _V05), ("v04", _V04)):
            if chiave in tabella:
                return Riconoscimento(tabella[chiave], modo)
    testo = _normalizza(_NUMERO.sub("", _PREFISSO_Z.sub("", nome)))
    migliore: tuple[int, str, str] | None = None  # (lunghezza, codice, parola): vince la più lunga
    for f in FASI_V06:
        for p in parole_chiave(f):
            if _cerca(p, testo) and (migliore is None or len(p) > migliore[0]):
                migliore = (len(p), f.codice, p)
    return Riconoscimento(migliore[1], "parole", migliore[2]) if migliore else None


def fase_da_cartella(nome: str) -> str | None:
    """Codice v06 della cartella (vedi riconosci_cartella), None se non è una fase."""
    r = riconosci_cartella(nome)
    return r.codice if r else None


def codice_da_v04(codice_v04: str) -> str | None:
    """Codice v06 della fase v04 con quel codice ("09" -> "23", "45" -> "49"), None se non era v04."""
    return next((v06[:2] for v04, _v05, v06 in CORRISPONDENZA if v04[:2] == codice_v04), None)
