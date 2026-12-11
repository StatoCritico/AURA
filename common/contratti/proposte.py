r"""Proposte di contratto dei RUP («modulo RUP») e presa in carico degli amministrativi (10/12/2026,
progettazione/aura_contratti.md, «CIG, CUP e proposte dei RUP»).

I contratti nascono dai RUP: il RUP compila un modulo (tabella `proposte_contratto`, modello
PropostaContratto), lo **salva** quando vuole e preme **Crea**: `controlla` restituisce il dizionario
campo → messaggio dei campi da sistemare (vuoto = pronto) e il modulo passa agli amministrativi.
Gli amministrativi lo prendono in carico (o lo assegnano a un collega), confermano o correggono
l'oggetto esteso (l'oggetto compatto è generato da quello: [proponi_oggetto_compatto]) e creano il
contratto, la cartella sul server (`crea_cartella`, regole v04) e le dichiarazioni di assenza di
conflitto di interessi del RUP e del DEC o DL (common/contratti/moduli_avvio.py).

Ruoli sui campi (decisioni dell'utente dell'11/12/2026): il RUP compila tutti i campi del modulo
tranne gli oggetti esteso e compatto (scrive solo `oggetto_rup`); l'amministrativo modifica solo
`oggetto_esteso`. Niente sedi nel modulo.

Qui stanno anche gli **elenchi chiusi** (procedure, finanziamenti, ambiti) e i **campi obbligatori**
([OBBLIGATORI]: un solo dizionario facile da cambiare). Ipotesi del coordinatore e domande aperte in
DOMANDE_contratti.md («10/12/2026 – proposte dei RUP»).

Cartella del contratto (regole v04, common/percorsi.py, radice AURA_ARCHIVIO_CONTRATTI):
    AA\X\AAXNN_SIGLA_OggettoCompatto            contratti normali
    AQNN_OggettoCompatto                        accordi quadro (nella radice)
    AQNN_...\AQNNCANN_OggettoCompatto           contratti applicativi (dentro il loro accordo quadro)
con le sottocartelle 01_Istruttoria e 03_Invito. Una cartella che esiste già si usa così com'è (mai
sovrascrivere); senza radice montata il contratto nasce lo stesso, con un avviso.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from common.contratti import cig as C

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
FINANZIAMENTI: dict[str, str] = {
    "aziendale": "Bilancio aziendale",
    "pnrr": "PNRR",
    "pnc": "PNC (Piano nazionale complementare)",
    "stato_regione": "Stato o Regione",
    "por_fesr": "POR FESR",
    "art20": "Art. 20 L. 67/1988 (edilizia sanitaria)",
    "donazione": "Donazione",
    "mutuo": "Mutuo",
    "misto": "Misto",
    "altro": "Altro",
}
# finanziamenti per cui il CUP è obbligatorio
CUP_OBBLIGATORIO = ("pnrr", "pnc", "stato_regione", "por_fesr", "art20", "misto")
AMBITI: dict[str, str] = {
    "RA": "Ravenna", "FC": "Forlì-Cesena", "RN": "Rimini", "RA FC RN": "Più ambiti (Ravenna, Forlì-Cesena, Rimini)",
    "SSD": "Servizi sanitari di supporto e direzione",
}  # fmt: skip
INCENTIVI = ("si", "no", "non_dovuto")
PROVVEDIMENTI = ("determina", "delibera", "scheda_istruttoria", "protocollo")
PROCEDURA_APPLICATIVO = "contratto_applicativo"
# accordi quadro e contratti applicativi: solo lavori o servizi (decisione dell'utente del 10/12/2026);
# l'applicativo eredita la categoria del suo accordo quadro
CATEGORIE_ACCORDO_QUADRO = ("L", "S")

# --- campi obbligatori per «Crea» (ipotesi del 10/12/2026: si cambiano qui) ----------------------

MIN_OGGETTO_RUP = 20
MAX_COMPATTO = 25
OBBLIGATORI: dict[str, str] = {
    "categoria": "Scegli la categoria del contratto",
    "oggetto_rup": f"Descrivi l'oggetto (almeno {MIN_OGGETTO_RUP} caratteri)",
    "motivazione": "Descrivi l'esigenza",
    "importo_stimato": "Indica l'importo stimato (maggiore di zero)",
    "procedura": "Scegli la procedura",
    "finanziamento": "Scegli il finanziamento",
    "ambito": "Scegli l'ambito",
    "dec_nome": "Indica il DEC (o il DL)",
}
# le altre regole di controlla(): accordo quadro se la procedura è un contratto applicativo; categoria L o
# S per accordi quadro e applicativi; almeno un CUP se il finanziamento lo richiede, ognuno valido; e-mail
# del DEC valida se compilata. Gli oggetti esteso e compatto non sono del RUP: li controlla
# controlla_oggetto_esteso() quando l'amministrativo conferma l'oggetto.

# messaggi delle regole della presa in carico (decisioni dell'utente dell'11/12/2026)
NON_RUP = "Il tuo utente non è registrato come RUP: chiedi all'ufficio amministrativo di aggiungerti"
PRIMA_PRENDI = "Prima prendi in carico la proposta o assegnala a un collega"
CONFERMA_OGGETTO = "Conferma o scrivi l'oggetto esteso"
RUP_NON_PIU = ("{email} non è più fra i RUP attivi (Contratti → RUP): aggiungilo o riattivalo prima di creare il "
               "contratto")  # fmt: skip

SOTTOCARTELLE_INIZIALI = ("01_Istruttoria", "03_Invito")
_COMPATTO = re.compile(r"^[A-Za-z0-9]{1,25}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SIGLA_OPERATORE = re.compile(r"^[A-Z]{2,4}$")


def _vuoto(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def _decimale(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def codici_cup(valore: Any) -> list[str]:
    """L'elenco dei CUP della proposta (il primo è il principale), normalizzati e senza doppioni; accetta
    anche un solo codice come testo (versione precedente)."""
    elenco = valore if isinstance(valore, (list, tuple)) else [valore] if valore else []
    return list(dict.fromkeys(c for c in (C.normalizza(x) for x in elenco if isinstance(x, str)) if c))


def controlla(dati: Mapping[str, Any], categorie: Mapping[str, str] | None = None,
              tipo_sigla: str | None = None) -> dict[str, str]:  # fmt: skip
    """Campi da sistemare prima di «Crea»: {campo: messaggio}; vuoto se il modulo è pronto.
    [categorie]: le lettere ammesse (predefinite quelle di CATEGORIE_CONTRATTO); [tipo_sigla]: sigla del
    tipo di contratto scelto (AQ, CA...). Controlli solo sul contenuto: l'esistenza dell'accordo quadro e
    del tipo di contratto la controlla l'API."""
    if categorie is None:
        from common.nocobase.modelli import CATEGORIE_CONTRATTO as categorie
    errori: dict[str, str] = {}
    for campo, messaggio in OBBLIGATORI.items():
        if _vuoto(dati.get(campo)):
            errori[campo] = messaggio
    cat = (dati.get("categoria") or "").strip().upper()
    if cat and cat not in categorie:
        errori["categoria"] = "Categoria non valida"
    elif cat == "U":
        errori["categoria"] = "Le utenze non nascono dalle proposte (il codice si scrive a mano)"
    procedura = dati.get("procedura")
    if cat and "categoria" not in errori and (tipo_sigla in ("AQ", "CA") or procedura == PROCEDURA_APPLICATIVO) \
            and cat not in CATEGORIE_ACCORDO_QUADRO:
        errori["categoria"] = "Accordi quadro e contratti applicativi: solo categoria L (lavori) o S (servizi)"
    testo = (dati.get("oggetto_rup") or "").strip()
    if testo and len(testo) < MIN_OGGETTO_RUP:
        errori["oggetto_rup"] = OBBLIGATORI["oggetto_rup"]
    importo = _decimale(dati.get("importo_stimato"))
    if not _vuoto(dati.get("importo_stimato")) and (importo is None or importo <= 0):
        errori["importo_stimato"] = OBBLIGATORI["importo_stimato"]
    opzioni = _decimale(dati.get("importo_opzioni"))
    if not _vuoto(dati.get("importo_opzioni")) and (opzioni is None or opzioni < 0):
        errori["importo_opzioni"] = "Le opzioni sono un importo (zero o più)"
    if procedura and procedura not in PROCEDURE:
        errori["procedura"] = "Procedura non ammessa"
    if procedura == PROCEDURA_APPLICATIVO and _vuoto(dati.get("padre_id")):
        errori["padre_id"] = "Scegli l'accordo quadro del contratto applicativo"
    finanziamento = dati.get("finanziamento")
    if finanziamento and finanziamento not in FINANZIAMENTI:
        errori["finanziamento"] = "Finanziamento non ammesso"
    cup = codici_cup(dati.get("cup"))
    sbagliati = [x for x in cup if not C.cup_valido(x)]
    if sbagliati:
        errori["cup"] = (f"CUP non valido ({', '.join(sbagliati)}): una lettera, due cifre, una lettera e undici "
                         "cifre (15 caratteri)")  # fmt: skip
    elif not cup and finanziamento in CUP_OBBLIGATORIO:
        errori["cup"] = f"Con il finanziamento «{FINANZIAMENTI[finanziamento]}» serve almeno un CUP"
    ambito = dati.get("ambito")
    if ambito and ambito not in AMBITI:
        errori["ambito"] = "Ambito non ammesso"
    email = (dati.get("dec_email") or "").strip()
    if email and not _EMAIL.match(email):
        errori["dec_email"] = "Indirizzo e-mail del DEC non valido"
    durata = dati.get("durata_giorni")
    if durata is not None and durata != "" and (not str(durata).isdigit() or int(durata) <= 0):
        errori["durata_giorni"] = "La durata è un numero di giorni maggiore di zero"
    return errori


def controlla_oggetto_esteso(testo: str | None) -> dict[str, str]:
    """L'oggetto esteso confermato dall'amministrativo: non vuoto e tale che ne nasca un oggetto
    compatto (nome della cartella). {campo: messaggio}, vuoto se va bene."""
    testo = (testo or "").strip()
    if not testo:
        return {"oggetto_esteso": CONFERMA_OGGETTO}
    if not _COMPATTO.match(proponi_oggetto_compatto(testo) or "-"):
        return {"oggetto_esteso": "Dall'oggetto esteso non nasce un oggetto compatto: usa parole con lettere o cifre"}
    return {}


# --- oggetto compatto ----------------------------------------------------------------------------

_PAROLE_VUOTE = frozenset("""
a ad al allo alla ai agli alle all c con col coi d da dal dallo dalla dai dagli dalle dall de dei del dello della
degli delle dell di e ed fra gli i il in l la le lo nel nello nella nei negli nelle nell o od per presso su sul
sullo sulla sui sugli sulle sull tra un una uno ovvero relativo relativa relativi relative
""".split())  # fmt: skip


def _senza_accenti(testo: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", testo) if not unicodedata.combining(c))


def proponi_oggetto_compatto(testo: str | None, massimo: int = MAX_COMPATTO) -> str:
    """Oggetto compatto proposto dall'oggetto esteso: parole significative senza accenti, con
    l'iniziale maiuscola e attaccate (CamelCase), fino a [massimo] caratteri. «Manutenzione del verde
    delle sedi di Ravenna» → «ManutenzioneVerdeSedi»."""
    parole = re.findall(r"[A-Za-z0-9]+", _senza_accenti(testo or ""))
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


# --- cartella ------------------------------------------------------------------------------------


def cartella_relativa(codice: str | None, sigla: str | None, compatto: str | None,
                      cartella_padre: str | None = None) -> str | None:  # fmt: skip
    """Cartella del contratto relativa alla radice CONTRATTI, con «/» (regole v04): AA/X/AAXNN_SIGLA_Ogg,
    AQNN_Ogg nella radice, <cartella dell'AQ>/AQNNCANN_Ogg per gli applicativi; None se mancano i dati."""
    from common.atti_aura import cartella_derivata

    return cartella_derivata(codice, sigla, compatto, cartella_padre)


def percorso_cartella_db(relativa: str) -> str:
    """La forma della colonna contratti.percorso_cartella: «CONTRATTI\\25\\L\\25L07_DV_Caldaia»."""
    return "CONTRATTI\\" + relativa.replace("/", "\\")


def crea_cartella(radice: Path, relativa: str) -> tuple[Path | None, list[str]]:
    """Crea la cartella del contratto con 01_Istruttoria e 03_Invito sotto [radice]. Non sovrascrive
    nulla: se c'è già la usa (con un avviso). Senza radice (non configurata o non montata) restituisce
    None e l'avviso «cartella non creata». Il percorso resta sempre dentro la radice."""
    from common.atti_aura import CartellaNonValida, sottocartella_sicura

    avvisi: list[str] = []
    try:
        if not radice.is_dir():
            return None, [f"Cartella non creata: l'archivio CONTRATTI ({radice}) non è configurato o non è "
                          "montato. Il percorso è scritto nel contratto: la cartella si crea con «Riprova cartella»."]  # fmt: skip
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
    """Codice e progressivo quando il database non li assegna (nessun trigger: installazione nuova o
    prova). Lo stesso schema del trigger: AAXNN (AAXNNN oltre 99) per anno e categoria; AQNN per gli
    accordi quadro; AQNNCANN per gli applicativi di un AQ con codice AQNN. In produzione li assegna
    sempre trg_contratti_codice_ins."""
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
