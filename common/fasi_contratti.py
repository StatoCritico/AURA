r"""AURA - Fasi dei contratti v06 (18/12/2026): le cartelle di fase dentro la cartella di ogni contratto
dell'archivio CONTRATTI, i gruppi di primo livello e il riconoscimento delle cartelle sul disco.

Fonte: progettazione/fasi/fasi_contratti_v06.xlsx (fogli «Fasi_v06» e «Corrispondenza»), l'elenco di
lavoro che modificano l'Ufficio tecnico e i RUP (vedi progettazione/fasi/LEGGIMI.md). La migrazione
deploy/k8s/sql/0108_fasi_v06.sql porta le stesse fasi nel database; common/tests/test_fasi_contratti.py
verifica che file, migrazione e questo elenco coincidano.

Le v06 sostituiscono le v04 (regole del 9/11/2026, D108, migrazione 0063); la v05 dell'11/12/2026 non è
mai stata applicata in AURA (rispetto alla v05 la v06 rinumera la progettazione 30-39, con DOCFAP e DIP
prima del PFTE, e l'esecuzione 40-60). AURA crea e riconosce SOLO le cartelle con i nomi v06
(`fase_da_cartella`, decisione dell'utente del 18/12/2026: in fase di sviluppo le versioni vecchie si
abbandonano); la migrazione delle cartelle v04/v05 la fa l'ufficio fuori da AURA (foglio «Corrispondenza»).
`CORRISPONDENZA` resta nel codice solo per la migrazione 0108 degli atti già classificati e per il test.
Le parole chiave (colonna tolta dal file; la colonna `fasi.parole_chiave` di 0108 resta nel database ma
non si usa più) non servono più.

Colonna «Gestione» (18/12/2026, campo `gestione`): chi gestisce ed elimina gli atti della fase
(Amministrativi, RUP o Mista), indipendente dal gruppo; la usa common/atti_aura.puo_eliminare. Sta solo
nel codice (non nella tabella `fasi`): una modifica della colonna vale con una nuova versione di questo file.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class FaseV06(NamedTuple):
    codice: str  # "00"-"99"
    cartella: str  # nome della cartella, es. "12_Busta_Amm"
    contenuto: str  # colonna «Contenuto» (descrizione della fase)
    bitrix_lavori: str | None  # fase di Bitrix24 corrispondente (pipeline Lavori)
    bitrix_servizi: str | None  # fase di Bitrix24 corrispondente (pipeline Servizi)
    codice_v04: str | None  # colonna «Codice v04» ("01 (parte)" = parte del contenuto della v04)
    codice_v05: str | None  # colonna «Codice v05»
    gestione: str  # colonna «Gestione»: chi elimina gli atti della fase (AMM, RUP o MISTA, vedi sotto)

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


# Colonna «Gestione» (18/12/2026): chi gestisce, e quindi elimina, gli atti della fase, indipendente dal
# gruppo. L'amministratore elimina sempre tutto (common/atti_aura.puo_eliminare).
AMM = "Amministrativi"  # gli Amministrativi, di qualunque contratto
RUP = "RUP"  # il RUP del contratto (e l'autore, per gli atti propri)
MISTA = "Mista"  # sia gli Amministrativi sia il RUP del contratto (es. 41 Modifiche, 42 Opzioni, 43 Varianti)
GESTIONI = (AMM, RUP, MISTA)

# Fasi v06: i codici «(libero)» del file NON sono fasi (restano liberi per fasi future).
FASI_V06: list[FaseV06] = [
    FaseV06("00", "00_Corrisp", "corrispondenza con operatori economici, uffici ed enti non legata a una fase precisa; può servire in qualsiasi momento",
            None, None, None, "00", AMM),
    FaseV06("01", "01_Istruttoria", "modulo rup, dichiarazioni RUP/DEC (conflitto d'interessi), preventivo",
            "Attivazione", "Pianificazione", "01", "01", AMM),
    FaseV06("02", "02_Normativa", "normativa, circolari, esempi di atti riferiti al contratto (in futuro passerà all'assistente di AURA)",
            None, None, "02", "02", AMM),
    FaseV06("03", "03_Allegati", "CSA, disciplinare, elaborati progettuali e documenti posti a base dell'affidamento",
            "Attivazione", "Pianificazione", "01 (parte)", "03", AMM),
    FaseV06("05", "05_Indizione", "determina/decisione a contrarre, atto di indizione della procedura",
            None, None, None, "05", AMM),
    FaseV06("06", "06_Pubblicazioni", "bandi, avvisi, avviso esplorativo/indagine di mercato, esiti pubblicati",
            None, None, None, "06", AMM),
    FaseV06("08", "08_Invito", "lettera/mail d'invito, richiesta di preventivo, disponibilità",
            None, "Offerta", "03", "08", AMM),
    FaseV06("09", "09_CIG_CUP", "acquisizione di CIG e CUP, schede ANAC",
            "Attivazione", "Pianificazione", "01 (parte)", "09", AMM),
    FaseV06("10", "10_Quesiti", "chiarimenti richiesti dagli operatori e risposte",
            None, None, None, "10", AMM),
    FaseV06("12", "12_Busta_Amm", "busta amministrativa dell'operatore: DGUE, dichiarazioni, patto di integrità, tracciabilità",
            None, "Offerta", "03 (parte)", "12", AMM),
    FaseV06("13", "13_Busta_Tec", "offerta tecnica; se più d'una, una sottocartella per offerente",
            None, "Offerta", "05 (parte)", "13", AMM),
    FaseV06("14", "14_Busta_Eco", "offerta economica, preventivi ricevuti; se più d'una, una sottocartella per offerente. Se c'è una sola fase di offerta si usa solo questa",
            None, "Offerta", "05", "14", AMM),
    FaseV06("16", "16_Commissione", "nomina della commissione giudicatrice, dichiarazioni e curricula dei commissari",
            None, None, None, "16", AMM),
    FaseV06("17", "17_Seggio_Gara", "nomina del seggio di gara e dichiarazioni dei componenti",
            None, None, None, "17", AMM),
    FaseV06("18", "18_Verbali", "verbali di gara (sedute pubbliche e riservate); sostituisce 18_Moduli",
            None, None, "18", "18", AMM),
    FaseV06("20", "20_Controlli", "controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale",
            None, None, "07", "20", AMM),
    FaseV06("21", "21_Soccorso", "soccorso istruttorio: richieste di integrazione e risposte",
            None, None, None, "21", AMM),
    FaseV06("23", "23_Aggiudicazione", "atto di aggiudicazione/affidamento: determina, provvedimento, delibera, decreto",
            None, "Affidamento", "09", "23", AMM),
    FaseV06("25", "25_Deroghe", "richieste e autorizzazioni di deroga",
            None, None, "04", "25", AMM),
    FaseV06("26", "26_Accesso_Atti", "richieste di accesso agli atti e relativi riscontri; solo se c'è una richiesta, in qualsiasi momento",
            None, None, "10", "26", AMM),
    FaseV06("29", "29_Contratto", "contratto/lettera contratto, cauzione, polizze",
            None, "Affidamento", "11", "29", AMM),
    FaseV06("31", "31_DOCFAP", "documento di fattibilità delle alternative progettuali (D.Lgs. 36/2023, allegato I.7)",
            None, None, None, None, RUP),
    FaseV06("32", "32_DIP", "documento di indirizzo alla progettazione (D.Lgs. 36/2023, allegato I.7)",
            None, None, None, None, RUP),
    FaseV06("33", "33_PFTE", "progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti)",
            None, None, "21", "39", RUP),
    FaseV06("34", "34_Esecutivo", "progetto esecutivo",
            None, None, "23", "40", RUP),
    FaseV06("35", "35_Verifica", "verifica del progetto (rapporti di verifica, controdeduzioni)",
            None, None, "25", "41", RUP),
    FaseV06("36", "36_Validazione", "validazione del progetto (verbale di validazione)",
            None, None, "27", "42", RUP),
    FaseV06("37", "37_Pareri", "pareri di enti",
            None, None, "29", "43", RUP),
    FaseV06("40", "40_Professionisti", "riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori)",
            None, None, "13", "31", RUP),
    FaseV06("41", "41_Modifiche", "modifiche contrattuali",
            None, None, "15", "32", MISTA),
    FaseV06("42", "42_Opzioni", "attivazione di opzioni e integrazioni previste dal contratto",
            None, None, "16", "33", MISTA),
    FaseV06("43", "43_Varianti", "varianti",
            None, None, "17", "34", MISTA),
    FaseV06("44", "44_Ordini", "ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione); diversi dagli ordini di servizio all'affidatario, che stanno in 48_Esecuzione",
            None, None, "19", "36", AMM),
    FaseV06("45", "45_Fatture", "fatture e pagamenti del contratto (per i lavori la contabilità resta in 49_Contab)",
            None, None, "20", "37", AMM),
    FaseV06("47", "47_Consegna", "verbale di consegna lavori / avvio",
            "Consegna lavori", None, "41", "45", RUP),
    FaseV06("48", "48_Esecuzione", "ordini di servizio, corrispondenza, verbali, documenti di esecuzione",
            "Esecuzione", "Esecuzione", "43", "46", RUP),
    FaseV06("49", "49_Contab", "contabilità: certificati di pagamento, SAL, fatture",
            None, None, "45", "47", RUP),
    FaseV06("50", "50_Subaffidamenti", "subaffidamenti (comunicati)",
            None, None, "46", "49", RUP),
    FaseV06("51", "51_Subappalti", "subappalti (verificati)",
            None, None, "47", "50", RUP),
    FaseV06("52", "52_Proroghe", "proroghe dei termini",
            None, None, "48", "52", RUP),
    FaseV06("53", "53_Sospensioni", "verbali di sospensione e ripresa",
            "Sospensione", None, "49", "53", RUP),
    FaseV06("54", "54_Ultimazione", "certificato di ultimazione",
            "Ultimazione", None, "51", "54", RUP),
    FaseV06("56", "56_Allacci", "richieste e pratiche di allaccio",
            None, None, "53", "56", RUP),
    FaseV06("57", "57_Scia_VVF", "SCIA e pratiche Vigili del Fuoco",
            None, None, "55", "57", RUP),
    FaseV06("58", "58_Doc_Tecnica", "solo documentazione tecnica: DiCo, as-built",
            "Documentazione", None, "57", "58", RUP),
    FaseV06("59", "59_Prove_Verifiche", "prove, controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare); 20_Controlli resta per i requisiti dell'affidamento",
            None, None, "59", "59", RUP),
    FaseV06("91", "91_CRE", "certificato di regolare esecuzione",
            None, None, "91", "91", RUP),
    FaseV06("93", "93_Reg_Esec", "regolare esecuzione in chiusura: atti e documenti collegati",
            None, None, "93", "93", RUP),
    FaseV06("95", "95_Collaudo", "collaudo / verifica di conformità, svincolo cauzione",
            "Collaudo", "Verifica conformità", "95", "95", RUP),
    FaseV06("97", "97_Consegna_Finale", "consegna finale all'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione",
            "Consegna finale", None, "97", "97", RUP),
    FaseV06("98", "98_Revoca", "revoca o annullamento della procedura",
            None, None, "98", "98", RUP),
    FaseV06("99", "99_Archivio", "versioni superate, materiale obsoleto",
            None, None, "99", "99", RUP),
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


def gestione(codice: str | None) -> str | None:
    """Gestione della fase con quel codice (colonna «Gestione»): quella dell'elenco v06; per un codice
    che non è una fase v06 (fasi aggiunte dall'amministratore su codici liberi) quella del gruppo, cioè
    Amministrativi per l'Affidamento 00-29 e RUP per le altre; None se il codice non è 00-99 (fasi
    spostate dalla migrazione 0108 su codici provvisori come "N5") o manca."""
    if codice in PER_CODICE:
        return PER_CODICE[codice].gestione
    g = gruppo(codice)
    if g is None:
        return None
    return AMM if g == "affidamento" else RUP

# nome di cartella (minuscolo) -> codice v06: SOLO i nomi v06 esatti (decisione del 18/12/2026)
_V06: dict[str, str] = {f.cartella.lower(): f.codice for f in FASI_V06}

# cartella di lavoro temporanea per le bozze (_Lavoro, _Lavoro2, Z_LAVORO...): non è una fase
CARTELLA_LAVORO = "_Lavoro"
_LAVORO = re.compile(r"^(z_|_)?lavoro\d*$", re.I)
# cartelle dei contratti dentro un'altra cartella (applicativi dentro l'accordo quadro): non sono fasi
_CONTRATTO = re.compile(r"^(AQ\d{2}(CA\d{2})?|\d{2}[A-Z]\d{2})(_|$)", re.I)


def e_cartella_lavoro(nome: str) -> bool:
    return bool(_LAVORO.match(nome.strip()))


def fase_da_cartella(nome: str) -> str | None:
    """Codice della fase v06 di una cartella dentro la cartella del contratto, None se il nome non è
    esattamente quello di una fase v06 (maiuscole e minuscole indifferenti): "23_Aggiudicazione" ->
    "23"; "09_Atto" (v04), "39_PFTE" (v05), "Contabilità", "Z_23_Aggiudicazione" -> None.
    Dal 18/12/2026 AURA riconosce solo la versione attuale delle fasi (in fase di sviluppo le versioni
    vecchie si abbandonano): niente nomi v04/v05, prefisso Z_ o parole chiave."""
    return _V06.get(nome.strip().lower())


def cartella_fuori_elenco(nome: str) -> bool:
    """La cartella dentro la cartella del contratto non è nell'elenco delle fasi v06 e non è una di
    quelle che si ignorano senza dirlo (nascoste, la cartella di lavoro, i contratti applicativi
    dentro l'accordo quadro): es. "09_Atto", "Contabilità"."""
    nome = nome.strip()
    if not nome or nome.startswith(".") or e_cartella_lavoro(nome) or _CONTRATTO.match(nome):
        return False
    return fase_da_cartella(nome) is None


def codice_da_v04(codice_v04: str) -> str | None:
    """Codice v06 della fase v04 con quel codice ("09" -> "23", "45" -> "49"), None se non era v04."""
    return next((v06[:2] for v04, _v05, v06 in CORRISPONDENZA if v04[:2] == codice_v04), None)
