r"""Modulo RUP («Contratti → Nuovi affidamenti») e presa in carico degli amministrativi (20/12/2026;
prima versione del 10-11/12 nel ramo aura/contratti-proposte, progettazione/aura_contratti.md).

Il RUP prepara gli affidamenti diretti con un modulo (tabella `proposte_contratto`, modello
PropostaContratto) che riprende il modulo Word dell'ufficio: ne può tenere aperti più d'uno (bozze), li
**salva** quando vuole e li **invia** quando sono completi ([controlla]: dizionario campo → messaggio,
vuoto = pronto). Gli amministrativi li prendono in carico (o li assegnano a un collega), confermano il
titolo (oggetto esteso: l'oggetto compatto della cartella è generato da quello, [proponi_oggetto_compatto];
[titoli_simili] avvisa se somiglia a contratti o proposte esistenti), impostano CPV e CCNL e creano il
contratto con la cartella (fasi v06) e le dichiarazioni di conflitto di interessi.

**Natura della prestazione.** Il modulo Word ragiona per natura (lavori, servizi, servizi di natura
intellettuale/incarichi a professionisti, mera fornitura, fornitura con posa), il codice del contratto per
categoria (lettera AAXNN): [NATURE_DA_CATEGORIA] collega le due cose e [campi_visibili] dice quali campi
del modulo valgono per ogni natura (l'app mostra solo quelli). Le opzioni della sicurezza
([SICUREZZA]) dipendono dalla natura, con i loro avvisi.

**Importi** ([calcola]): valore complessivo stimato = base d'asta + oneri della sicurezza + opzione;
importo contrattuale (senza opzione) = base d'asta − sconto + oneri: è anche l'importo del preventivo di cui il
RUP dichiara la congruità (22/12/2026: non si riscrive). Lo sconto si indica in euro, in percentuale o come
«offerta a prezzi unitari» (l'operatore offre un importo totale e lo sconto si calcola all'indietro); il costo
della manodopera in euro o in percentuale (sull'importo al lordo dello sconto, oneri compresi, opzione esclusa).
Oneri della sicurezza e manodopera ci sono, obbligatori, per lavori, servizi e forniture con posa.

**Lettura del preventivo** ([importi_dal_testo], [compila_importi]): dopo il caricamento AURA compila gli importi
che trova (con il modello linguistico o, se non risponde, dalle parole vicine agli importi); il RUP controlla.

**Controllo assistito** ([importi_nel_testo], [confronta_importi]): gli importi del modulo devono essere
coerenti con il preventivo; AURA legge il testo del preventivo allegato e segnala le differenze (non
blocca: se non sono coerenti la procedura segue gli importi del modulo).

Cartella del contratto (common/atti_aura.cartella_derivata, radice AURA_ARCHIVIO_CONTRATTI):
    AA\X\AAXNN_SIGLA_OggettoCompatto
con la sottocartella di fase v06 [FASE_ISTRUTTORIA] (01_Istruttoria: «modulo rup, dichiarazioni RUP/DEC
(conflitto d'interessi), preventivo», common/fasi_contratti.py), dove vanno le dichiarazioni e i preventivi.
Una cartella che esiste già si usa così com'è (mai sovrascrivere); senza radice montata il contratto
nasce lo stesso, con un avviso.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from common.contratti import cig as C
from common.contratti.motivazione import da_completare
from common.contratti.soa import CATEGORIE_SOA

# --- elenchi chiusi ------------------------------------------------------------------------------

PROCEDURE: dict[str, str] = {
    "affidamento_diretto": "Affidamento diretto",
    "negoziata": "Procedura negoziata",
    "aperta": "Procedura aperta",
    "adesione_convenzione": "Adesione a convenzione",
    "adesione_accordo_quadro": "Adesione ad accordo quadro",
    "contratto_applicativo": "Contratto applicativo (di un accordo quadro)",
    "incarico_occasionale": "Incarico occasionale",
    "altro": "Altro",
}
# il modulo RUP per ora prepara solo affidamenti diretti (gli altri contenitori li creano gli admin)
PROCEDURA_MODULO = "affidamento_diretto"
SIGLA_TIPO_MODULO = "AD"

LAVORI, SERVIZI, INTELLETTUALI, FORNITURA, FORNITURA_POSA = (
    "lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa")  # fmt: skip
NATURE: dict[str, str] = {
    LAVORI: "Lavori",
    SERVIZI: "Servizi",
    INTELLETTUALI: "Servizi di natura intellettuale (incarichi a professionisti)",
    FORNITURA: "Fornitura (mera)",
    FORNITURA_POSA: "Fornitura con posa",
}
# categoria del codice → nature ammesse (decisione dell'utente del 19/12/2026): L lavori, S servizi, I/E/O
# incarichi professionali, F chiede «con posa?»; le categorie miste (R, A, P, non elencate) ammettono
# tutte le nature e l'app chiede la natura con una seconda casella. U (fornitura senza posa) resta qui
# per la scheda del contratto, ma le utenze non sono nel modulo (CATEGORIE_ESCLUSE)
NATURE_DA_CATEGORIA: dict[str, tuple[str, ...]] = {
    "L": (LAVORI,),
    "S": (SERVIZI,),
    "I": (INTELLETTUALI,),
    "E": (INTELLETTUALI,),
    "O": (INTELLETTUALI,),
    "U": (FORNITURA,),
    "F": (FORNITURA, FORNITURA_POSA),
}
# le utenze (U) hanno il codice scritto a mano (AAU + MT, BT...) e non passano dal modulo RUP: la categoria
# non si può scegliere nei Nuovi affidamenti (decisione dell'utente del 19/12/2026, sera); le utenze
# esistenti non cambiano
CATEGORIE_ESCLUSE: tuple[str, ...] = ("U",)
# soglia degli affidamenti diretti: valore complessivo (base + oneri + opzione) sotto questo importo
SOGLIA_AFFIDAMENTO_DIRETTO = Decimal("150000")
IVA_AMMESSE = (4, 5, 10, 22)
IVA_PREDEFINITA = 22
MAX_MOTIVAZIONE = 1000
# categorie OG/OS più frequenti, in cima all'elenco (ripetute poi nell'elenco completo)
SOA_FREQUENTI = ("OG1", "OG11", "OS28", "OS30")

TIPI_INTERVENTO: dict[str, str] = {
    "costruzione": "Costruzione",
    "demolizione": "Demolizione",
    "ristrutturazione": "Ristrutturazione",
    "restauro": "Restauro",
    "manutenzione_ordinaria": "Manutenzione ordinaria",
    "manutenzione_straordinaria": "Manutenzione straordinaria",
}

FINANZIAMENTI: dict[str, str] = {"stato": "Stato", "regione": "Regione", "aziendale": "Azienda"}
FINANZIAMENTO_PREDEFINITO = "aziendale"

TUTTE = tuple(NATURE)

# elenchi del contratto (scheda del contratto, non del modulo RUP)
INCENTIVI = ("si", "no", "non_dovuto")
PROVVEDIMENTI = ("determina", "delibera", "scheda_istruttoria", "protocollo")
# accordi quadro e contratti applicativi: solo lavori o servizi (decisione dell'utente del 10/12/2026);
# l'applicativo eredita la categoria del suo accordo quadro
CATEGORIE_ACCORDO_QUADRO = ("L", "S")


@dataclass(frozen=True)
class OpzioneSicurezza:
    codice: str
    nome: str
    nature: tuple[str, ...]
    avviso: str | None = None


# Sicurezza (procedura aziendale per la gestione del DUVRI): le scelte ammesse per natura, con gli avvisi
# dei commenti del modulo Word
SICUREZZA: tuple[OpzioneSicurezza, ...] = (
    OpzioneSicurezza("psc_specifico", "PSC specifico", (LAVORI,)),
    OpzioneSicurezza("psc_schema_tipo", "PSC schema tipo", (LAVORI,)),
    OpzioneSicurezza(
        "duvri_specifico", "DUVRI specifico elaborato dal Servizio di prevenzione e protezione su richiesta del RUP",
        (LAVORI, SERVIZI, FORNITURA_POSA),
        "Va chiesto dal RUP al Servizio di prevenzione e protezione, con anticipo (i tempi di risposta non sono "
        "brevi), quando il caso non rientra nelle altre voci."),
    OpzioneSicurezza(
        "informativa_5_giorni", "Informativa per lavori o servizi di durata non superiore a 5 uomini-giorno",
        (LAVORI, SERVIZI), "Valida solo se non ci sono interferenze."),
    OpzioneSicurezza(
        "duvri_semplificato", "DUVRI semplificato (forniture con posa e manutenzione di attrezzature)",
        (FORNITURA_POSA, SERVIZI), "Per forniture con posa e servizi non di natura intellettuale "
        "(es. manutenzione di attrezzature)."),
    OpzioneSicurezza("informativa_forniture", "Informativa per mere forniture", (FORNITURA,)),
    OpzioneSicurezza("informativa_intellettuali", "Informativa per servizi di natura intellettuale", (INTELLETTUALI,)),
    OpzioneSicurezza(
        "esclusione_obblighi", "Dichiarazione di esclusione di obblighi", TUTTE,
        "Solo quando la prestazione non si esegue in luoghi nella giuridica disponibilità del committente."),
)  # fmt: skip
SICUREZZA_PER_CODICE = {o.codice: o for o in SICUREZZA}

EURO, PERCENTUALE = "euro", "percentuale"
OFFERTA_PU = "offerta_pu"  # solo per lo sconto: importo totale offerto a prezzi unitari (`importo_offerto`)
TIPI_VALORE = (EURO, PERCENTUALE)

# --- campi del modulo per natura -----------------------------------------------------------------

# nell'ordine del modulo (decisioni dell'utente del 19 e 22/12/2026): niente campo RUP (è l'utente); il CPV lo
# propone il RUP (`cpv_rup`, obbligatorio) e lo conferma o cambia l'attivatore, che sceglie il CCNL; le due date prima dei campi che dipendono dalle scelte
CAMPI_COMUNI = (
    "categoria", "natura", "dec_nome", "dec_email", "dec_esterno", "piu_preventivi", "numero_preventivi",
    "oggetto_rup", "cpv_rup", "cup", "motivazione", "finanziamento",
    "finanziamento_dettaglio", "opzione", "data_completamento", "data_opzione", "sicurezza", "importo_base",
    "importo_opzioni", "sconto_tipo", "sconto_euro", "sconto_percentuale", "importo_offerto", "iva_percentuale",
    "operatore_id", "operatore_nome", "operatore_piva", "operatore_cf",
    "dichiara_esperienze", "dichiara_congruita", "note_rup",
)  # fmt: skip
SOLO_LAVORI = ("cse_nome", "cse_email", "cse_esterno", "soa_categorie", "tipo_intervento")
CAMPI_MANODOPERA = ("manodopera_tipo", "manodopera_euro", "manodopera_percentuale")
NATURE_MANODOPERA = (LAVORI, SERVIZI, FORNITURA_POSA)
NATURE_ONERI = NATURE_MANODOPERA  # mere forniture e servizi intellettuali non ne hanno (22/12/2026)
# tutti i campi che scrive il RUP (l'API li accetta tutti; quelli non pertinenti alla natura si svuotano)
# oneri della sicurezza (22/12/2026): in euro o in percentuale, esclusi o compresi nell'importo a base d'asta
CAMPI_ONERI = ("oneri_sicurezza", "oneri_sicurezza_tipo", "oneri_sicurezza_percentuale", "oneri_inclusi")
CAMPI_RUP = CAMPI_COMUNI + SOLO_LAVORI + CAMPI_MANODOPERA + CAMPI_ONERI
# campi dell'ufficio amministrativo (l'attivatore)
CAMPI_AMMINISTRATIVO = ("oggetto_esteso", "oggetto_compatto", "cpv", "cpv_secondari", "ccnl", "note_amministrativo")


def campi_visibili(natura: str | None) -> list[str]:
    """I campi del modulo per la natura (senza natura: solo quelli comuni, l'app chiede di sceglierla)."""
    campi = list(CAMPI_COMUNI)
    if natura in NATURE_ONERI:
        campi += CAMPI_ONERI
    if natura in NATURE_MANODOPERA:
        campi += CAMPI_MANODOPERA
    if natura == LAVORI:
        campi += SOLO_LAVORI
    return campi


def nature_ammesse(categoria: str | None) -> tuple[str, ...]:
    return NATURE_DA_CATEGORIA.get((categoria or "").upper(), TUTTE)


def natura_predefinita(categoria: str | None) -> str | None:
    ammesse = nature_ammesse(categoria)
    return ammesse[0] if len(ammesse) == 1 else None


def sicurezza_ammesse(natura: str | None) -> list[OpzioneSicurezza]:
    return [o for o in SICUREZZA if natura in o.nature] if natura else list(SICUREZZA)


def ruolo_direttore(natura: str | None) -> str:
    """DL per i lavori, DEC per servizi e forniture."""
    return "DL" if natura == LAVORI else "DEC"


def regole_modulo() -> dict[str, Any]:
    """Le regole del modulo per l'app (una sola fonte: questo file): nature, campi per natura, sicurezza,
    categorie SOA, tipi d'intervento, finanziamenti."""
    from common.dati_ente.modelli import CATEGORIE_CONTRATTO

    return {
        "categorie": [{"codice": k, "nome": v, "nature": list(nature_ammesse(k))}
                      for k, v in CATEGORIE_CONTRATTO.items() if k not in CATEGORIE_ESCLUSE],
        "nature": [{"codice": k, "nome": v, "campi": campi_visibili(k), "direttore": ruolo_direttore(k)}
                   for k, v in NATURE.items()],
        "sicurezza": [{"codice": o.codice, "nome": o.nome, "nature": list(o.nature), "avviso": o.avviso} for o in SICUREZZA],
        "soa": [{"codice": k, "nome": v} for k, v in CATEGORIE_SOA.items()],
        "soa_frequenti": list(SOA_FREQUENTI),
        "finanziamento_predefinito": FINANZIAMENTO_PREDEFINITO,
        "soglia": float(SOGLIA_AFFIDAMENTO_DIRETTO),
        "max_motivazione": MAX_MOTIVAZIONE,
        "tipi_intervento": [{"codice": k, "nome": v} for k, v in TIPI_INTERVENTO.items()],
        "finanziamenti": [{"codice": k, "nome": v} for k, v in FINANZIAMENTI.items()],
        "iva_ammesse": list(IVA_AMMESSE), "iva_predefinita": IVA_PREDEFINITA,
        "min_oggetto_rup": MIN_OGGETTO_RUP, "max_oggetto_rup": MAX_OGGETTO_RUP,
        "max_oggetto_compatto": MAX_COMPATTO,
    }  # fmt: skip


# --- importi -------------------------------------------------------------------------------------

_CENTESIMO = Decimal("0.01")


def decimale(v: Any) -> Decimal | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v).strip().replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _euro2(v: Decimal) -> Decimal:
    return v.quantize(_CENTESIMO, rounding=ROUND_HALF_UP)


def calcola(d: Mapping[str, Any]) -> dict[str, Decimal | None]:
    """Valori calcolati del modulo: valore complessivo stimato, sconto in euro e in percentuale, importo
    contrattuale (senza opzione), costo della manodopera in euro e in percentuale. None dove manca un dato.

    L'importo scritto dal RUP (`importo_base`) è al netto o al lordo degli oneri della sicurezza
    (`oneri_inclusi`): `base_ribassabile` è sempre senza oneri, ed è quella su cui si calcola lo sconto. La
    percentuale degli oneri è sempre riferita all'importo ribassabile: con gli oneri esclusi si aggiunge (100 + 5),
    con gli oneri inclusi si scorpora (5% → ribassabile = importo × 100/105; decisione dell'utente, 22/12/2026)."""
    natura = d.get("natura")
    base = decimale(d.get("importo_base"))
    opzione = decimale(d.get("importo_opzioni")) if d.get("opzione") else None
    out: dict[str, Decimal | None] = {k: None for k in (
        "valore_complessivo", "sconto_euro", "sconto_percentuale", "importo_contrattuale", "manodopera_euro",
        "manodopera_percentuale", "base_ribassabile", "oneri_euro", "oneri_percentuale")}  # fmt: skip
    oneri = None
    con_oneri = not natura or natura in NATURE_ONERI
    if con_oneri:
        oneri, out["oneri_percentuale"] = _oneri(d, base)
        out["oneri_euro"] = oneri
    if base is None:
        return out
    if con_oneri and d.get("oneri_inclusi"):
        base -= oneri or 0
    out["base_ribassabile"] = _euro2(base)
    out["valore_complessivo"] = _euro2(base + (oneri or 0) + (opzione or 0))
    sconto_tipo = d.get("sconto_tipo") or (EURO if d.get("sconto_euro") not in (None, "") else PERCENTUALE
                                          if d.get("sconto_percentuale") not in (None, "") else None)  # fmt: skip
    if sconto_tipo == EURO and (s := decimale(d.get("sconto_euro"))) is not None:
        out["sconto_euro"] = _euro2(s)
        out["sconto_percentuale"] = (s * 100 / base).quantize(Decimal("0.0001"), ROUND_HALF_UP) if base else None
    elif sconto_tipo == PERCENTUALE and (p := decimale(d.get("sconto_percentuale"))) is not None:
        out["sconto_percentuale"] = p
        out["sconto_euro"] = _euro2(base * p / 100)
    elif sconto_tipo == OFFERTA_PU and (o := decimale(d.get("importo_offerto"))) is not None:
        # offerta a prezzi unitari: il totale offerto si legge come la base d'asta, con gli oneri se li comprende
        # anche quella (decisione dell'utente, 22/12/2026); sempre IVA esclusa
        s = _euro2(base) + ((oneri or 0) if con_oneri and d.get("oneri_inclusi") else 0) - _euro2(o)
        out["sconto_euro"] = s
        out["sconto_percentuale"] = (s * 100 / base).quantize(Decimal("0.0001"), ROUND_HALF_UP) if base else None
    if out["sconto_euro"] is not None:
        out["importo_contrattuale"] = _euro2(base - out["sconto_euro"] + (oneri or 0))
    if natura in NATURE_MANODOPERA:
        lordo = base + (oneri or 0)  # al lordo dello sconto, oneri compresi, opzione esclusa
        tipo = d.get("manodopera_tipo") or (EURO if d.get("manodopera_euro") not in (None, "") else PERCENTUALE
                                            if d.get("manodopera_percentuale") not in (None, "") else None)  # fmt: skip
        if tipo == EURO and (m := decimale(d.get("manodopera_euro"))) is not None:
            out["manodopera_euro"] = _euro2(m)
            out["manodopera_percentuale"] = (m * 100 / lordo).quantize(Decimal("0.0001"), ROUND_HALF_UP) if lordo else None
        elif tipo == PERCENTUALE and (p := decimale(d.get("manodopera_percentuale"))) is not None:
            out["manodopera_percentuale"] = p
            out["manodopera_euro"] = _euro2(lordo * p / 100)
    return out


def _oneri(d: Mapping[str, Any], scritto: Decimal | None) -> tuple[Decimal | None, Decimal | None]:
    """Oneri della sicurezza (euro, percentuale dell'importo ribassabile) dall'importo [scritto] nel modulo: in
    aggiunta o, con `oneri_inclusi`, a scorporo. Senza tipo vale quello che c'è: i moduli di prima del 22/12/2026
    hanno solo gli euro."""
    euro_, perc = decimale(d.get("oneri_sicurezza")), decimale(d.get("oneri_sicurezza_percentuale"))
    tipo = d.get("oneri_sicurezza_tipo") or (EURO if euro_ is not None else PERCENTUALE)
    inclusi = bool(d.get("oneri_inclusi"))
    if tipo == PERCENTUALE:
        if scritto is None or perc is None or (inclusi and perc <= -100):
            return None, perc
        return _euro2(scritto - _euro2(scritto * 100 / (100 + perc)) if inclusi else scritto * perc / 100), perc
    if euro_ is None:
        return None, None
    ribassabile = (scritto or 0) - (euro_ if inclusi else 0)
    return _euro2(euro_), (euro_ * 100 / ribassabile).quantize(Decimal("0.0001"), ROUND_HALF_UP) if ribassabile > 0 else None


def data_fine_contratto(d: Mapping[str, Any]) -> date | None:
    """Scadenza del contratto (durata totale): la data entro cui eseguire le prestazioni o, se ci sono opzioni,
    la loro scadenza, che è successiva (se si attivano troppo tardi si fa una proroga)."""
    fine, opzione = d.get("data_completamento"), d.get("data_opzione") if d.get("opzione") else None
    if isinstance(fine, str):
        fine = _data(fine)
    if isinstance(opzione, str):
        opzione = _data(opzione)
    if fine and opzione:
        return max(fine, opzione)
    return fine or opzione


def _data(v: str) -> date | None:
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def euro(v: Any) -> str:
    """«12.345,67 €» (formato italiano), «—» se vuoto."""
    d = decimale(v)
    if d is None:
        return "—"
    return f"{d:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".") + " €"


# --- campi obbligatori per «Invia» ----------------------------------------------------------------

MIN_OGGETTO_RUP = 20
MAX_OGGETTO_RUP = 2000  # il RUP scrive l'oggetto intero; il compatto lo crea l'amministrativo
MAX_COMPATTO = 25

MESSAGGI: dict[str, str] = {
    "categoria": "Scegli la categoria del contratto",
    "natura": "Scegli la natura della prestazione",
    "dec_nome": "Indica il DEC (o il DL per i lavori)",
    "dec_esterno": "Indica se il DEC/DL è un dipendente o un professionista esterno (cambia la dichiarazione)",
    "cse_esterno": "Indica se il CSE è un dipendente o un professionista esterno (cambia la dichiarazione)",
    "cpv_rup": "Scegli il codice CPV: è obbligatorio (l'ufficio amministrativo lo conferma o lo cambia)",
    "oggetto_rup": f"Scrivi l'oggetto completo (almeno {MIN_OGGETTO_RUP} caratteri)",
    "motivazione": "Spiega perché è necessario affidare (e il criterio di scelta del preventivo, se non è solo il prezzo)",
    "data_completamento": "Indica la data entro cui eseguire le prestazioni (opzioni escluse)",
    "finanziamento": "Scegli il finanziamento a copertura della spesa",
    "opzione": "Indica se è prevista un'opzione",
    "importo_opzioni": "Indica l'importo dell'opzione (maggiore di zero)",
    "data_opzione": "Indica la data di scadenza con le opzioni (durata totale, successiva all'esecuzione delle prestazioni)",
    "sicurezza": "Scegli il documento sulla sicurezza",
    "importo_base": "Indica l'importo a base d'asta (maggiore di zero)",
    "oneri_sicurezza": "Indica gli oneri della sicurezza, in euro o in percentuale (maggiori di zero)",
    "sconto": "Indica lo sconto proposto: in euro, in percentuale (anche zero) o con l'offerta a prezzi unitari",
    "manodopera": "Indica il costo della manodopera, in euro o in percentuale (maggiore di zero)",
    "iva_percentuale": "Scegli l'aliquota IVA: 4, 5, 10 o 22%",
    "soa_categorie": "Scegli le categorie OG/OS (una o più)",
    "tipo_intervento": "Scegli il tipo di intervento",
    "piu_preventivi": "Indica se sono stati richiesti più preventivi",
    "numero_preventivi": "Indica quanti preventivi sono stati richiesti (almeno 2)",
    "operatore_nome": "Indica l'operatore economico",
    "dichiara_esperienze": "Conferma la dichiarazione sulle esperienze pregresse dell'operatore",
    "dichiara_congruita": "Conferma la dichiarazione di congruità del preventivo",
    "allegati": "Allega il preventivo (PDF o immagine)",
}

# messaggi delle regole della presa in carico (decisioni dell'utente dell'11/12/2026)
NON_RUP = "Il tuo utente non è registrato come RUP: chiedi all'ufficio amministrativo di aggiungerti"
PRIMA_PRENDI = "Prima prendi in carico l'affidamento o assegnalo a un collega"
CONFERMA_OGGETTO = "Conferma o scrivi il titolo (oggetto esteso)"
RUP_NON_PIU = ("{email} non è più fra i RUP attivi (Amministrazione → Organizzazione → RUP): aggiungilo o riattivalo prima di creare il "
               "contratto")  # fmt: skip

_COMPATTO = re.compile(r"^(?=.*[A-Za-z0-9])[A-Za-z0-9_]{1,25}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PIVA = re.compile(r"^(IT)?[0-9]{11}$")
_CF = re.compile(r"^([A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]|[0-9]{11})$")
_CPV = re.compile(r"^[0-9]{8}-[0-9]$")
SIGLA_OPERATORE = re.compile(r"^[A-Z]{2,4}$")


def _vuoto(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def finanziamenti(valore: Any) -> list[str]:
    """I finanziamenti scelti (testo con virgole o elenco), nell'ordine di [FINANZIAMENTI]."""
    scelti = valore if isinstance(valore, (list, tuple)) else str(valore or "").split(",")
    scelti = {str(x).strip() for x in scelti if str(x).strip()}
    return [k for k in FINANZIAMENTI if k in scelti] + sorted(x for x in scelti if x not in FINANZIAMENTI)


def codici_cup(valore: Any) -> list[str]:
    """L'elenco dei CUP della proposta (il primo è il principale), normalizzati e senza doppioni; accetta
    anche un solo codice come testo."""
    elenco = valore if isinstance(valore, (list, tuple)) else [valore] if valore else []
    return list(dict.fromkeys(c for c in (C.normalizza(x) for x in elenco if isinstance(x, str)) if c))


def categorie_soa(valore: Any) -> list[str]:
    """Le categorie OG/OS scelte (elenco o testo con virgole), senza doppioni, nell'ordine dato."""
    elenco = valore if isinstance(valore, (list, tuple)) else str(valore or "").split(",")
    return list(dict.fromkeys(re.sub(r"\s+", "", str(x)).upper() for x in elenco if str(x).strip()))


def cpv_formato_valido(codice: str | None) -> bool:
    """Forma del codice CPV: otto cifre, trattino, cifra di controllo (es. 45331000-6)."""
    return bool(_CPV.match((codice or "").strip()))


def controlla(dati: Mapping[str, Any], *, allegati: int | None = None,
              categorie: Mapping[str, str] | None = None) -> dict[str, str]:  # fmt: skip
    """Campi da sistemare prima di «Invia»: {campo: messaggio}; vuoto se il modulo è completo per la sua
    natura. [allegati]: quanti file sono allegati (None = non si controlla); [categorie]: le lettere
    ammesse (predefinite quelle di CATEGORIE_CONTRATTO). Gli importi negativi o incoerenti (sconto oltre la
    base, percentuali oltre 100) sono errori; la coerenza con il preventivo è solo un avviso."""
    if categorie is None:
        from common.dati_ente.modelli import CATEGORIE_CONTRATTO as categorie
    errori: dict[str, str] = {}

    def manca(campo: str, chiave: str | None = None) -> None:
        errori.setdefault(campo, MESSAGGI[chiave or campo])

    cat = (dati.get("categoria") or "").strip().upper()
    if not cat:
        manca("categoria")
    elif cat not in categorie:
        errori["categoria"] = "Categoria non valida"
    elif cat in CATEGORIE_ESCLUSE:
        errori["categoria"] = "Le utenze (categoria U) non passano dai Nuovi affidamenti: le crea l'ufficio da Contratti"
    natura = dati.get("natura")
    if not natura:
        manca("natura")
    elif natura not in NATURE:
        errori["natura"] = "Natura non valida"
    elif cat and natura not in nature_ammesse(cat):
        errori["natura"] = f"Con la categoria {cat} la natura è: {', '.join(NATURE[n] for n in nature_ammesse(cat))}"
    visibili = set(campi_visibili(natura if natura in NATURE else None))

    for campo in ("dec_nome", "motivazione", "data_completamento", "operatore_nome"):
        if _vuoto(dati.get(campo)):
            manca(campo)
    if "dec_nome" in errori and natura in NATURE:
        errori["dec_nome"] = f"Indica il {ruolo_direttore(natura)}: è obbligatorio"
    # dipendente o esterno: serve al modello della dichiarazione di conflitto di interessi (21/12/2026)
    if not _vuoto(dati.get("dec_nome")) and dati.get("dec_esterno") is None:
        manca("dec_esterno")
    if "cse_nome" in visibili and not _vuoto(dati.get("cse_nome")) and dati.get("cse_esterno") is None:
        manca("cse_esterno")
    testo = (dati.get("oggetto_rup") or "").strip()
    if len(testo) < MIN_OGGETTO_RUP:
        manca("oggetto_rup")
    elif len(testo) > MAX_OGGETTO_RUP:
        errori["oggetto_rup"] = f"L'oggetto è lungo al massimo {MAX_OGGETTO_RUP} caratteri"
    if not (cpv := (dati.get("cpv_rup") or "").strip()):
        manca("cpv_rup")
    elif not cpv_formato_valido(cpv):
        errori["cpv_rup"] = "Codice CPV non valido: otto cifre, trattino e cifra di controllo (es. 45331000-6)"
    if len((dati.get("motivazione") or "").strip()) > MAX_MOTIVAZIONE:
        errori["motivazione"] = f"La motivazione è lunga al massimo {MAX_MOTIVAZIONE} caratteri"
    elif da_completare(dati.get("motivazione")):
        errori["motivazione"] = "Completa le parti segnate «[DA COMPLETARE: …]» nella motivazione"
    for campo, regola, messaggio in (("dec_email", _EMAIL, "Indirizzo e-mail del DEC/DL non valido"),
                                     ("cse_email", _EMAIL, "Indirizzo e-mail del CSE non valido")):  # fmt: skip
        valore = (dati.get(campo) or "").strip()
        if valore and campo in visibili and not regola.match(valore):
            errori[campo] = messaggio
    piva = re.sub(r"\s+", "", dati.get("operatore_piva") or "").upper()
    if piva and not _PIVA.match(piva):
        errori["operatore_piva"] = "Partita IVA non valida: 11 cifre"
    cf = re.sub(r"\s+", "", dati.get("operatore_cf") or "").upper()
    if cf and not _CF.match(cf):
        errori["operatore_cf"] = "Codice fiscale non valido: 16 caratteri (persona) o 11 cifre"

    # finanziamento e CUP
    fin = finanziamenti(dati.get("finanziamento"))
    if not fin:
        manca("finanziamento")
    elif any(x not in FINANZIAMENTI for x in fin):
        errori["finanziamento"] = "Finanziamento non ammesso: Stato, Regione o Azienda"
    cup = codici_cup(dati.get("cup"))
    sbagliati = [x for x in cup if not C.cup_valido(x)]
    if sbagliati:
        errori["cup"] = (f"CUP non valido ({', '.join(sbagliati)}): una lettera, due cifre, una lettera e undici "
                         "cifre (15 caratteri)")  # fmt: skip

    # opzione
    if dati.get("opzione") is None:
        manca("opzione")
    elif dati.get("opzione"):
        importo = decimale(dati.get("importo_opzioni"))
        if importo is None or importo <= 0:
            manca("importo_opzioni")
        if _vuoto(dati.get("data_opzione")):
            manca("data_opzione")
        elif not _vuoto(dati.get("data_completamento")) and str(dati["data_opzione"]) <= str(dati["data_completamento"]):
            errori["data_opzione"] = "La scadenza con le opzioni deve essere successiva alla data per eseguire le prestazioni"

    # sicurezza
    sicurezza = dati.get("sicurezza")
    if not sicurezza:
        manca("sicurezza")
    elif sicurezza not in SICUREZZA_PER_CODICE:
        errori["sicurezza"] = "Scelta sulla sicurezza non valida"
    elif natura in NATURE and natura not in SICUREZZA_PER_CODICE[sicurezza].nature:
        errori["sicurezza"] = f"«{SICUREZZA_PER_CODICE[sicurezza].nome}» non vale per {NATURE[natura].lower()}"

    # importi
    base = decimale(dati.get("importo_base"))
    if base is None or base <= 0:
        manca("importo_base")
    valori = calcola(dati)
    if "oneri_sicurezza" in visibili:
        oneri, perc = valori["oneri_euro"], valori["oneri_percentuale"]
        # mai zero (decisione dell'utente, 22/12/2026)
        if (oneri is None and perc is None) or any(x is not None and x <= 0 for x in (oneri, perc)):
            manca("oneri_sicurezza")
        elif (perc or 0) > 100:
            errori["oneri_sicurezza"] = "Gli oneri della sicurezza sono al massimo il 100%"
        elif base and dati.get("oneri_inclusi") and oneri is not None and oneri >= base:
            errori["oneri_sicurezza"] = "Gli oneri della sicurezza devono essere minori dell'importo che li comprende"
    ribassabile = valori["base_ribassabile"]
    if valori["sconto_euro"] is None:
        manca("sconto")
    elif valori["sconto_euro"] < 0 and dati.get("sconto_tipo") == OFFERTA_PU:
        errori["sconto"] = "L'importo offerto supera la base d'asta"
    elif valori["sconto_euro"] < 0 or (ribassabile is not None and valori["sconto_euro"] > ribassabile):
        errori["sconto"] = "Lo sconto va da zero all'importo ribassabile (o da 0 a 100%)"
    if "manodopera_euro" in visibili:
        if valori["manodopera_euro"] is None or valori["manodopera_euro"] <= 0:
            manca("manodopera")
        elif (valori["manodopera_percentuale"] or 0) > 100:
            errori["manodopera"] = "Il costo della manodopera non può superare l'importo lordo (100%)"
    iva = decimale(dati.get("iva_percentuale"))
    if iva is not None and iva not in IVA_AMMESSE:  # vuota: vale la predefinita
        manca("iva_percentuale")
    if "soa_categorie" in visibili:
        soa = categorie_soa(dati.get("soa_categorie"))
        if not soa:
            manca("soa_categorie")
        elif any(x not in CATEGORIE_SOA for x in soa):
            errori["soa_categorie"] = "Categoria OG/OS non valida"
    if valori["valore_complessivo"] is not None and valori["valore_complessivo"] >= SOGLIA_AFFIDAMENTO_DIRETTO:
        errori["valore_complessivo"] = (f"Il valore complessivo, opzioni comprese ({euro(valori['valore_complessivo'])}), "
                                        f"deve restare sotto {euro(SOGLIA_AFFIDAMENTO_DIRETTO)}: oltre non è un "
                                        "affidamento diretto")  # fmt: skip
    if "tipo_intervento" in visibili:
        tipo = dati.get("tipo_intervento")
        if not tipo:
            manca("tipo_intervento")
        elif tipo not in TIPI_INTERVENTO:
            errori["tipo_intervento"] = "Tipo di intervento non valido"

    # preventivi e dichiarazioni
    if dati.get("piu_preventivi") is None:
        manca("piu_preventivi")
    elif dati.get("piu_preventivi"):
        n = dati.get("numero_preventivi")
        if not isinstance(n, int) or isinstance(n, bool) or n < 2:
            manca("numero_preventivi")
    for campo in ("dichiara_esperienze", "dichiara_congruita"):
        if dati.get(campo) is not True:
            manca(campo)
    if allegati is not None and allegati <= 0:
        manca("allegati")
    return errori


def avvisi_modulo(dati: Mapping[str, Any]) -> list[str]:
    """Avvisi che non bloccano l'invio: CSE non indicato, sicurezza scelta con un'avvertenza."""
    avvisi: list[str] = []
    if dati.get("natura") == LAVORI and _vuoto(dati.get("cse_nome")):
        avvisi.append("CSE non indicato (lavori): indicalo se è previsto")
    if (o := SICUREZZA_PER_CODICE.get(dati.get("sicurezza") or "")) and o.avviso:
        avvisi.append(f"Sicurezza – {o.nome}: {o.avviso}")
    return avvisi


def dichiarazioni(dati: Mapping[str, Any]) -> list[str]:
    """Il testo delle dichiarazioni del RUP, con i dati del modulo (per l'app e per il riepilogo)."""
    nome = (dati.get("operatore_nome") or "").strip() or "…"
    return [
        f"L'operatore economico {nome} è in possesso di documentate esperienze pregresse idonee all'esecuzione "
        "delle prestazioni contrattuali.",
        f"Il preventivo dell'operatore economico {nome} per l'importo di "
        f"{euro(calcola(dati)['importo_contrattuale'])} (al netto dello sconto, oneri della sicurezza compresi, opzioni escluse) è "
        "stato valutato e ritenuto congruo in relazione alle prestazioni da eseguire e al valore di mercato desunto "
        "da attività similari.",
    ]


COMPATTO_NON_VALIDO = f"Solo lettere, cifre e «_», senza spazi né accenti, al massimo {MAX_COMPATTO} caratteri"


def compatto_valido(testo: str | None) -> bool:
    """Forma dell'oggetto compatto, la parte finale del nome della cartella."""
    return bool(_COMPATTO.match(testo or ""))


def controlla_oggetto_esteso(testo: str | None) -> dict[str, str]:
    """Il titolo (oggetto esteso) confermato dall'amministrativo: non vuoto e tale che ne nasca un oggetto
    compatto (nome della cartella). {campo: messaggio}, vuoto se va bene."""
    testo = (testo or "").strip()
    if not testo:
        return {"oggetto_esteso": CONFERMA_OGGETTO}
    if not _COMPATTO.match(proponi_oggetto_compatto(testo) or "-"):
        return {"oggetto_esteso": "Dal titolo non nasce un oggetto compatto: usa parole con lettere o cifre"}
    return {}


# --- oggetto compatto ----------------------------------------------------------------------------

_PAROLE_VUOTE = frozenset("""
a ad al allo alla ai agli alle all c con col coi d da dal dallo dalla dai dagli dalle dall de dei del dello della
degli delle dell di e ed fra gli i il in l la le lo nel nello nella nei negli nelle nell o od per presso su sul
sullo sulla sui sugli sulle sull tra un una uno ovvero relativo relativa relativi relative
""".split())  # fmt: skip


def senza_accenti(testo: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c))


def proponi_oggetto_compatto(testo: str | None, massimo: int = MAX_COMPATTO) -> str:
    """Oggetto compatto proposto dall'oggetto esteso: parole significative senza accenti, con
    l'iniziale maiuscola e attaccate (CamelCase), fino a [massimo] caratteri. «Manutenzione del verde
    delle sedi di pianura» → «ManutenzioneVerdeSedi»."""
    parole = re.findall(r"[A-Za-z0-9]+", senza_accenti(testo or ""))
    out = ""
    for p in parole:
        if p.lower() in _PAROLE_VUOTE:
            continue
        pezzo = p if p.isupper() and len(p) <= 4 else p[:1].upper() + p[1:].lower()  # sigle (PNRR, UO) intere
        if len(out) + len(pezzo) > massimo:
            if not out:
                out = pezzo[:massimo]
            break
        out += pezzo
    return out


# --- titoli simili -------------------------------------------------------------------------------

SOGLIA_SIMILI = 0.6


def parole_significative(testo: str | None) -> list[str]:
    """Le parole del titolo senza accenti, in minuscolo, senza articoli e preposizioni; le parole di 3
    lettere o meno restano solo se sono cifre o sigle."""
    out = []
    for p in re.findall(r"[A-Za-z0-9]+", senza_accenti(testo or "")):
        q = p.lower()
        if q in _PAROLE_VUOTE or (len(q) <= 2 and not q.isdigit()):
            continue
        out.append(q[:7] if len(q) > 7 else q)  # radice grezza: manutenzione/manutenzioni
    return out


def somiglianza(a: str | None, b: str | None) -> float:
    """Somiglianza fra due titoli, da 0 a 1: media fra la sovrapposizione delle parole significative
    (indice di Jaccard, con il peso maggiore) e il confronto dei caratteri (difflib)."""
    pa, pb = set(parole_significative(a)), set(parole_significative(b))
    if not pa or not pb:
        return 0.0
    jaccard = len(pa & pb) / len(pa | pb)
    contenuto = len(pa & pb) / min(len(pa), len(pb))  # un titolo dentro l'altro
    caratteri = difflib.SequenceMatcher(None, " ".join(sorted(pa)), " ".join(sorted(pb)), autojunk=False).ratio()
    return round(0.4 * jaccard + 0.3 * contenuto + 0.3 * caratteri, 3)


def titoli_simili(titolo: str | None, candidati: Iterable[Mapping[str, Any]], *, soglia: float = SOGLIA_SIMILI,
                  limite: int = 8) -> list[dict[str, Any]]:  # fmt: skip
    """I candidati ({tipo, id, codice, titolo}) che somigliano a [titolo] almeno [soglia], dal più
    simile, con il `punteggio`."""
    out = []
    for c in candidati:
        p = somiglianza(titolo, c.get("titolo"))
        if p >= soglia:
            out.append({**c, "punteggio": p})
    out.sort(key=lambda x: -x["punteggio"])
    return out[:limite]


# --- controllo assistito degli importi ------------------------------------------------------------

# 12.345,67 · 12345,67 · 12.345 · 12345.67 (anche con € o EUR prima o dopo)
_NUMERO = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+\.\d{1,2}|\d+\.\d{2}|\d+(?:,\d{1,2})?)(?![\d])"
_IMPORTO = re.compile(rf"(?:(?:€|\beuro|\beur)\.?\s*{_NUMERO}|{_NUMERO}\s*(?:€|(?:euro|eur)\b))", re.IGNORECASE)
_IMPORTO_LIBERO = re.compile(_NUMERO)


def _a_decimale(testo: str) -> Decimal | None:
    t = testo.strip()
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    return decimale(t)


def importi_nel_testo(testo: str | None, *, anche_senza_valuta: bool = False) -> list[dict[str, Any]]:
    """Gli importi in euro trovati nel testo (con «€», «euro» o «EUR» vicino), senza doppioni: [{valore,
    contesto}]. Con [anche_senza_valuta] anche i numeri con i decimali senza simbolo (tabelle)."""
    visti: dict[Decimal, dict[str, Any]] = {}
    testo = testo or ""
    for m in _IMPORTO.finditer(testo):
        grezzo = m.group(1) or m.group(2)
        valore = _a_decimale(grezzo)
        if valore is None or valore <= 0:
            continue
        inizio = max(0, m.start() - 50)
        contesto = re.sub(r"\s+", " ", testo[inizio:m.end() + 20]).strip()
        visti.setdefault(valore, {"valore": valore, "contesto": contesto})
    if anche_senza_valuta:
        for m in _IMPORTO_LIBERO.finditer(testo):
            if "," not in m.group(1) and "." not in m.group(1):
                continue
            valore = _a_decimale(m.group(1))
            if valore is not None and valore > 0 and valore not in visti:
                contesto = re.sub(r"\s+", " ", testo[max(0, m.start() - 50):m.end() + 20]).strip()
                visti[valore] = {"valore": valore, "contesto": contesto}
    return list(visti.values())


VOCI_CONFRONTO: tuple[tuple[str, str], ...] = (
    ("importo_contrattuale", "Importo contrattuale (scontato, oneri compresi)"),
    ("importo_base", "Importo a base d'asta"),
    ("oneri_sicurezza", "Oneri della sicurezza"),
)


MAX_INDIVIDUATI = 12
LETTI_DAL_MODELLO: tuple[tuple[str, str], ...] = (
    ("totale", "Totale offerto, IVA esclusa"),
    ("imponibile", "Importo prima dello sconto"),
    ("oneri_sicurezza", "Oneri della sicurezza"),
)
NESSUN_IMPORTO = "AURA non ha individuato importi nel preventivo: controllali a mano"


def confronta_importi(dati: Mapping[str, Any], trovati: Iterable[Decimal], *, tolleranza: Decimal = Decimal("1.00"),
                      dal_modello: Mapping[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    """Confronto fra gli importi del modulo e quelli del preventivo: per ogni voce del modulo con un
    valore, `coerente` se il preventivo contiene lo stesso importo (entro [tolleranza] euro), altrimenti
    `non_trovato`. [dal_modello]: importi letti dal modello linguistico ({totale, imponibile,
    oneri_sicurezza, ...}): il totale si confronta con l'importo contrattuale (con o senza oneri).

    Risultato: {voci: [{campo, etichetta, modulo, esito, preventivo}], coerente, messaggi}. `coerente` è vero
    solo se l'importo contrattuale (anche senza gli oneri) si ritrova nel preventivo; è None (non verificabile) se
    nel preventivo non si trova nessun importo o se il modulo non permette ancora di calcolarlo; falso se c'è
    una differenza."""
    calcolati = calcola(dati)
    valori = {"importo_contrattuale": calcolati["importo_contrattuale"],
              "importo_base": decimale(dati.get("importo_base")), "oneri_sicurezza": calcolati["oneri_euro"]}  # fmt: skip
    letti = {k: v for k in ("totale", "imponibile", "oneri_sicurezza") if (v := decimale((dal_modello or {}).get(k)))}
    trovati = [x for x in trovati if x is not None] + list(letti.values())
    if not trovati:
        return {"voci": [], "coerente": None, "messaggi": [NESSUN_IMPORTO]}
    voci, differenze = [], []
    for campo, etichetta in VOCI_CONFRONTO:
        v = valori.get(campo)
        if v is None or (campo == "oneri_sicurezza" and v == 0):
            continue
        # molti preventivi danno il totale senza gli oneri della sicurezza
        ammessi = (v, v - (valori["oneri_sicurezza"] or 0)) if campo == "importo_contrattuale" else (v,)
        uguale = next((t for t in trovati if any(abs(t - x) <= tolleranza for x in ammessi)), None)
        voci.append({"campo": campo, "etichetta": etichetta, "modulo": v,
                     "esito": "coerente" if uguale is not None else "non_trovato", "preventivo": uguale})  # fmt: skip
    if dal_modello:
        totale, v = letti.get("totale"), valori["importo_contrattuale"]
        if totale is not None and v is not None and all(
                abs(totale - x) > tolleranza for x in (v, v - (valori["oneri_sicurezza"] or 0))):
            differenze.append(f"Il preventivo indica un totale di {euro(totale)}, il modulo {euro(v)}")
        oneri_p, oneri_m = letti.get("oneri_sicurezza"), valori["oneri_sicurezza"]
        if oneri_p is not None and oneri_m is not None and abs(oneri_p - oneri_m) > tolleranza:
            differenze.append(f"Oneri della sicurezza: {euro(oneri_p)} nel preventivo, {euro(oneri_m)} nel modulo")
        iva_p, iva_m = decimale(dal_modello.get("iva_percentuale")), decimale(dati.get("iva_percentuale"))
        if iva_p is not None and iva_m is not None and iva_p != iva_m:
            differenze.append(f"IVA: {iva_p}% nel preventivo, {iva_m}% nel modulo")
    for v in voci:
        if v["esito"] == "non_trovato" and v["campo"] == "importo_contrattuale" and not differenze:
            differenze.append(f"{v['etichetta']} ({euro(v['modulo'])}) non trovato nel preventivo")
    manca = valori["importo_contrattuale"] is None
    messaggi = list(differenze)
    if manca:
        messaggi.append("Nel modulo manca ancora l'importo contrattuale (base d'asta, oneri e sconto)")
    return {"voci": voci, "coerente": False if differenze else None if manca else True, "messaggi": messaggi}


def importi_individuati(nel_testo: Iterable[Mapping[str, Any]], dal_modello: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Gli importi che AURA ha trovato nel preventivo, da mostrare al RUP: prima quelli riconosciuti dal modello
    linguistico ({etichetta, valore}), poi quelli del testo dal più alto ({valore, contesto}), senza doppioni."""
    out: list[dict[str, Any]] = []
    visti: set[Decimal] = set()
    for campo, etichetta in LETTI_DAL_MODELLO:
        v = decimale((dal_modello or {}).get(campo))
        if v:
            out.append({"campo": campo, "etichetta": etichetta, "valore": v})
            visti.add(_euro2(v))
    for x in sorted(nel_testo, key=lambda x: -x["valore"]):
        if _euro2(x["valore"]) not in visti:
            visti.add(_euro2(x["valore"]))
            out.append({"valore": x["valore"], "contesto": x.get("contesto")})
    return out[:MAX_INDIVIDUATI]


def testo_per_importi(testo: str, massimo: int = 12000) -> str:
    """Il testo da dare al modello linguistico: intero se è breve; di un preventivo lungo l'inizio (chi offre e
    che cosa) e le righe attorno agli importi, che spesso sono nelle ultime pagine."""
    if len(testo) <= massimo:
        return testo
    parti, fine = [testo[: massimo // 4]], massimo // 4
    lunghezza = fine
    for m in _IMPORTO.finditer(testo, fine):
        if m.end() <= fine:
            continue
        inizio, nuovo = max(fine, m.start() - 300), min(len(testo), m.end() + 150)
        if lunghezza + nuovo - inizio > massimo:
            break
        parti.append(testo[inizio:nuovo])
        lunghezza += nuovo - inizio
        fine = nuovo
    return "\n[…]\n".join(parti)


SCHEMA_IMPORTI = {
    "type": "object",
    "properties": {
        "operatore": {"type": ["string", "null"], "description": "Ragione sociale di chi fa il preventivo"},
        "totale": {"type": ["number", "null"], "description": "Importo totale offerto, IVA esclusa, in euro"},
        "imponibile": {"type": ["number", "null"], "description": "Importo dei lavori, servizi o forniture prima "
                                                                  "dello sconto, IVA esclusa"},
        "sconto_percentuale": {"type": ["number", "null"]},
        "oneri_sicurezza": {"type": ["number", "null"], "description": "Oneri della sicurezza non soggetti a ribasso"},
        "sconto_euro": {"type": ["number", "null"]},
        "manodopera": {"type": ["number", "null"], "description": "Costo della manodopera in euro"},
        "iva_percentuale": {"type": ["number", "null"]},
    },
    "required": ["totale"],
}  # fmt: skip
SISTEMA_IMPORTI = (
    "Leggi il preventivo di un operatore economico e restituisci solo un oggetto JSON con gli importi in euro "
    "(numeri con il punto decimale, senza simbolo): totale offerto IVA esclusa, imponibile prima dello sconto, "
    "sconto in percentuale o in euro, oneri della sicurezza, costo della manodopera, aliquota IVA, ragione sociale dell'operatore. Usa null per i "
    "valori che il testo non riporta. Non inventare importi."
)  # fmt: skip


# riga del preventivo → voce (la prima regola che corrisponde); solo le righe con un importo
_RIGHE_IMPORTI: tuple[tuple[str, re.Pattern[str]], ...] = tuple((k, re.compile(r, re.IGNORECASE)) for k, r in (
    ("oneri_sicurezza", r"\boneri\b.*\bsicurezza|\bcosti?\b.*\bsicurezza|\bo\.?d\.?s\b|\bsicurezza\b.*\bribasso"),
    ("manodopera", r"\bmano\s?d['’ ]?opera\b|\bcosto del (?:lavoro|personale)\b"),
    ("sconto_euro", r"\bsconto\b|\bribasso\b"),
    ("_iva", r"^\W*i\.?v\.?a\b|\bivato|\biva (?:inclusa|compresa)|\btotale\b.*\bfattura|\btotale\b.*\bcon iva"),
    ("totale", r"\btotale\b.*\b(?:offert|scontat|nett|complessiv|preventiv)|\b(?:offerta|prezzo|importo)\b.*\b(?:totale|nett|scontat)"),
    ("imponibile", r"\bimponibile\b|\ba corpo\b|\blavori\b.*\bimporto|\bimporto\b.*\b(?:lavori|servizi|fornitur|lord)|\blordo\b"),
    ("totale", r"\btotale\b"),
))
_PERCENTO = re.compile(r"(\d{1,3}(?:[.,]\d{1,4})?)\s*%")


def importi_dal_testo(testo: str | None) -> dict[str, Decimal]:
    """Gli importi del preventivo riconosciuti dalle parole della riga (senza modello linguistico), con le
    chiavi di SCHEMA_IMPORTI. Prudente: una voce con due valori diversi si tiene solo per il totale (l'ultimo)."""
    trovati: dict[str, list[Decimal]] = {}
    out: dict[str, Decimal] = {}
    for riga in (testo or "").splitlines():
        percento = [decimale(x.replace(",", ".")) for x in _PERCENTO.findall(riga)]
        if percento and re.search(r"\b(?:sconto|ribasso)\b", riga, re.IGNORECASE) and percento[0] <= 100:
            out.setdefault("sconto_percentuale", percento[0])
        elif percento and re.search(r"\bi\.?v\.?a\b", riga, re.IGNORECASE):
            if (iva := next((x for x in percento if x in IVA_AMMESSE), None)) is not None:
                out.setdefault("iva_percentuale", iva)
        importi = [x["valore"] for x in importi_nel_testo(_PERCENTO.sub(" ", riga), anche_senza_valuta=True)]
        voce = next((k for k, r in _RIGHE_IMPORTI if r.search(riga)), None)
        if importi and voce and not voce.startswith("_"):
            trovati.setdefault(voce, []).append(importi[-1])
    for voce, valori in trovati.items():
        if voce == "totale" or len(set(valori)) == 1:
            out[voce] = valori[-1]
    return out


def compila_importi(dati: Mapping[str, Any], letti: Mapping[str, Any], *, sostituisci: bool = False) -> dict[str, Any]:
    """I campi degli importi del modulo da compilare con quelli [letti] nel preventivo (importi_dal_testo o il
    modello linguistico). Solo i campi ancora vuoti, a meno di [sostituisci]; oneri e manodopera solo per le
    nature che li hanno; l'IVA anche se è ancora quella predefinita. Lo sconto si compila solo se il preventivo
    lo dice o se si ricava da importo lordo e totale."""
    def n(k: str) -> Decimal | None:
        v = decimale(letti.get(k))
        return v if v is not None and v >= 0 else None

    def libero(*campi: str) -> bool:
        return sostituisci or all(_vuoto(dati.get(c)) for c in campi)

    natura = dati.get("natura")
    out: dict[str, Any] = {}
    totale, lordo, oneri = n("totale"), n("imponibile"), n("oneri_sicurezza")
    perc, sconto = n("sconto_percentuale"), n("sconto_euro")
    if perc is not None and perc >= 100:
        perc = None
    con_oneri = natura in NATURE_ONERI
    detratti = (oneri or Decimal(0)) if con_oneri else Decimal(0)
    if not lordo and totale and totale > detratti:  # solo il totale: si risale all'importo prima dello sconto
        netto = totale - detratti
        lordo = netto + sconto if sconto is not None else netto * 100 / (100 - perc) if perc else netto
    if lordo and libero("importo_base"):
        out["importo_base"] = _euro2(lordo)
        out["oneri_inclusi"] = False
    if con_oneri and oneri and libero("oneri_sicurezza", "oneri_sicurezza_percentuale"):
        out |= {"oneri_sicurezza_tipo": EURO, "oneri_sicurezza": _euro2(oneri)}
    if libero("sconto_euro", "sconto_percentuale", "importo_offerto"):
        if perc is not None:
            out |= {"sconto_tipo": PERCENTUALE, "sconto_percentuale": perc}
        elif sconto is not None and lordo and sconto <= lordo:
            out |= {"sconto_tipo": EURO, "sconto_euro": _euro2(sconto)}
        elif n("imponibile") and totale and totale <= lordo + detratti:
            # il totale può essere con o senza oneri: uguale al lordo vuol dire nessuno sconto
            ricavato = Decimal(0) if totale == lordo else lordo + detratti - totale
            out |= {"sconto_tipo": EURO, "sconto_euro": _euro2(ricavato)}
    manodopera = n("manodopera")
    if natura in NATURE_MANODOPERA and manodopera and libero("manodopera_euro", "manodopera_percentuale"):
        out |= {"manodopera_tipo": EURO, "manodopera_euro": _euro2(manodopera)}
    iva = n("iva_percentuale")
    if iva in IVA_AMMESSE and (sostituisci or decimale(dati.get("iva_percentuale")) in (None, IVA_PREDEFINITA)):
        out["iva_percentuale"] = iva
    return out


# --- testo per il CPV ----------------------------------------------------------------------------


def testo_per_cpv(dati: Mapping[str, Any], testi_allegati: Iterable[str] = (), massimo: int = 6000) -> str:
    """Il testo da cui AURA propone i codici CPV: oggetto (del RUP e titolo), motivazione, tipo di
    intervento e categoria OG/OS per i lavori, testo dei preventivi allegati (troncato a [massimo])."""
    parti = [dati.get("oggetto_esteso"), dati.get("oggetto_rup"), dati.get("motivazione")]
    if dati.get("natura") == LAVORI:
        parti.append(TIPI_INTERVENTO.get(dati.get("tipo_intervento") or ""))
        for soa in categorie_soa(dati.get("soa_categorie")):
            parti.append(f"{soa} {CATEGORIE_SOA.get(soa, '')}")
    testo = "\n".join(str(p).strip() for p in parti if p and str(p).strip())
    allegati = "\n".join(t.strip() for t in testi_allegati if t and t.strip())
    if allegati:
        testo += "\n" + allegati
    return testo[:massimo]


# --- cartella e allegati --------------------------------------------------------------------------

FASE_ISTRUTTORIA = "01_Istruttoria"  # fase v06 01: modulo RUP, dichiarazioni RUP/DEC, preventivo
SOTTOCARTELLE_INIZIALI = (FASE_ISTRUTTORIA,)
FORMATI_ALLEGATI = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}
TIPI_ALLEGATO = {"preventivo": "Preventivo", "altro_preventivo": "Altro preventivo", "altro": "Altro documento"}


def tipo_file(nome: str, contenuto: bytes) -> str | None:
    """L'estensione ammessa se il contenuto corrisponde (PDF, JPEG, PNG, TIFF); None altrimenti."""
    est = Path(nome or "").suffix.lower()
    firme = {".pdf": (b"%PDF",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG",),
             ".tif": (b"II*\x00", b"MM\x00*"), ".tiff": (b"II*\x00", b"MM\x00*")}  # fmt: skip
    if est not in firme:
        return None
    return est if any(contenuto.startswith(f) for f in firme[est]) else None


def nome_allegato(nome: str) -> str:
    """Nome del file nella cartella del contratto: quello originale, senza caratteri non ammessi."""
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", Path(nome or "allegato").name)
    base = re.sub(r"\s+", " ", base).strip(" .")
    return base[:150] or "allegato"


def cartella_relativa(codice: str | None, sigla: str | None, compatto: str | None,
                      cartella_padre: str | None = None) -> str | None:  # fmt: skip
    """Cartella del contratto relativa alla radice CONTRATTI, con «/»: AA/X/AAXNN_SIGLA_Ogg (accordi quadro
    e global service nella radice, applicativi dentro il loro AQ); None se mancano i dati."""
    from common.atti_aura import cartella_derivata

    return cartella_derivata(codice, sigla, compatto, cartella_padre)


def percorso_cartella_db(relativa: str) -> str:
    """La forma della colonna contratti.percorso_cartella: «CONTRATTI\\25\\L\\25L07_DV_Caldaia»."""
    return "CONTRATTI\\" + relativa.replace("/", "\\")


def crea_cartella(radice: Path | None, relativa: str) -> tuple[Path | None, list[str]]:
    """Crea la cartella del contratto con la fase 01_Istruttoria sotto [radice]. Non sovrascrive nulla: se
    c'è già la usa (con un avviso). Senza radice (non configurata o non montata) restituisce None e
    l'avviso «cartella non creata». Il percorso resta sempre dentro la radice."""
    from common.atti_aura import CartellaNonValida, sottocartella_sicura

    avvisi: list[str] = []
    try:
        if radice is None or not radice.is_dir():
            return None, [f"Cartella non creata: l'archivio CONTRATTI ({radice or 'non configurato'}) non è "
                          "configurato o non è montato. Il percorso è scritto nel contratto: la cartella si crea "
                          "con «Riprova cartella»."]  # fmt: skip
        try:
            cartella = radice / sottocartella_sicura(relativa)
        except CartellaNonValida as e:
            return None, [f"Cartella non creata: {e}"]
        base = radice.resolve()
        if cartella.resolve() != base and base not in cartella.resolve().parents:
            return None, ["Cartella non creata: il percorso esce dall'archivio CONTRATTI"]
        if cartella.exists():
            avvisi.append(f"La cartella {relativa} esisteva già: è stata usata così com'è (nulla è stato sovrascritto)")
        for sotto in SOTTOCARTELLE_INIZIALI:
            (cartella / sotto).mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return None, [f"Cartella non creata: {e.strerror or e}"]
    return cartella, avvisi


# --- codice del contratto (riserva) ---------------------------------------------------------------


def codice_di_riserva(anno: int, categoria: str, *, progressivi: list[int], tipo: str | None = None,
                      codici_aq: list[str] | None = None, codice_padre: str | None = None,
                      codici_figli: list[str] | None = None) -> tuple[str, int | None]:  # fmt: skip
    """Codice e progressivo quando il database non li assegna (nessun trigger: database di prova). Lo
    stesso schema del trigger: AAXNN (AAXNNN oltre 99) per anno e categoria; AQNN per gli accordi quadro;
    AQNNCANN per gli applicativi di un AQ con codice AQNN. In produzione li assegna trg_contratti_codice_ins."""
    if tipo == "AQ":
        numeri = [int(c[2:4]) for c in codici_aq or [] if re.fullmatch(r"AQ\d{2}", c or "")]
        return f"AQ{max(numeri, default=0) + 1:02d}", None
    if tipo == "CA" and codice_padre and re.fullmatch(r"AQ\d{2}", codice_padre):
        numeri = [int(c[-2:]) for c in codici_figli or [] if re.fullmatch(rf"{codice_padre}CA\d{{2}}", c or "")]
        return f"{codice_padre}CA{max(numeri, default=0) + 1:02d}", None
    progressivo = max(progressivi, default=0) + 1
    return f"{anno % 100:02d}{categoria}{progressivo:0{3 if progressivo > 99 else 2}d}", progressivo


def oggi() -> date:
    return date.today()
