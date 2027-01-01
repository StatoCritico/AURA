"""Che cosa può fare una macro (progettazione/aura_macro.md, «Principi»).

Classi di un'operazione:
- `libera`: letture e scritture ordinarie, esaminate una per una (LIBERE_PER_AREA);
- `conferma`: il motore si ferma sempre e mostra che cosa sta per fare. Eliminazioni, invii, pubblicazioni, sostituzioni in blocco, impostazioni,
  richieste a sistemi esterni con le credenziali dell'ente e **ogni scrittura nuova non ancora esaminata**;
- `a_mano`: la macro non la esegue mai. Firme, approvazioni, validazioni, dichiarazioni, credenziali, accessi, permessi, riservatezza, registro IA;
- `vietata`: non è nel catalogo (accesso, secondo fattore, Chat AI, le macro stesse, pagine per altri programmi).

Chi aggiunge una rotta che scrive non deve fare niente: nasce `conferma`. Per renderla `libera` o `a_mano` la si aggiunge qui."""

from __future__ import annotations

import re
from typing import Any

LIBERA, CONFERMA, A_MANO, VIETATA = "libera", "conferma", "a_mano", "vietata"

_VIETATE = re.compile(
    r"(auth|secondo_fattore|chat_ai|macro|macro_bozza|assistente|pubblico)\."  # l'assistente dei documenti lavora con un codice di sessione suo
    r"|(static|health|ready|tls_consenti|mcp\.endpoint|mcp\.senza_stream|acdat\.ritorno|contratti\.scrivi_intervento)$"
)

A_MANO_PER_AREA: dict[str, str] = {
    "accesso_atti": "produci_copia scegli",  # i dati da oscurare li conferma una persona, uno per uno
    "acdat": "collega_account modifica_collegamento nuova_selezione nuovo_collegamento scollega_account",
    "anticorruzione": "approva_proposta contesta_dichiarazione dichiara respingi_proposta restituisci_proposta verifica_dichiarazione",
    "archivi": "aggiungi_server_mcp modifica_server_mcp",
    "bim": "carica_pezzo chiudi_pagina verifica_dl",
    # chi approva e con quale regola lo decide una persona; i PDF delle tavole li manda il browser che le disegna
    "bim_flussi": "cambia_regola passaggio",
    # il capitolato lo approva una persona, le note alle offerte sono il giudizio di un commissario
    "bim_informativa": "elimina_nota modifica_nota nuova_nota stato_capitolato",
    "bim_tavole": "carica_pdf tavola_non_riuscita",
    "computi_disciplinare": "approva",  # un testo entra nei documenti solo se una persona lo ha letto
    "contabilita_collegamento": "configura",
    "contabilita_computi": "annulla_certificato emetti_certificato",
    "contabilita_fatture": "cambia_stato",
    "contabilita_liquidazione": "esito_trasmissione liquida stato",
    "contratti_assistenti": "associa togli",
    "contratti_proposte": "respingi_proposta",
    "energia_collegamenti": "configura",
    "energia_portali": "accesso_apri accesso_esci accesso_input accesso_schermo",
    "ente": "aggiorna_accesso aggiorna_posta aggiorna_rag aggiorna_utente crea_utente prova_accesso prova_keycloak reimposta_password",
    "incentivi": "attesta annulla_attestazione",  # attestazione dell'attività (art. 45, comma 4): la fa una persona
    "gruppi": "aggiorna_gruppo crea_gruppo elimina_gruppo salva_voci_personali sposta_in_gruppo",
    "mcp": "nuova_chiave revoca_chiave",
    "norme_manuali": "conferma_testo",
    "patrimonio_visure": "accesso_apri accesso_esci accesso_input accesso_schermo",
    "performance": "approva_proposta respingi_proposta restituisci_proposta",
    "prevenzione_documento": "firma riapri",
    "protocollo": "salva_impostazioni",
    "registro_ia": "cambia_conservazione",
    "riservatezza": "cambia_modalita cambia_pseudonimi",
    "specialistica": "imposta_ricerca_web",
    "strumenti_mcp": "approva modifica rifiuta",
    "verifiche": "revisione",
    "webhook": "aggiungi modifica",
    # 31/12/2026: chi approva le regole e chi decide sui rilievi di un atto è una persona
    "controllo_firma": "applica decidi",
    "linee_guida": "approva",
}

LIBERE_PER_AREA: dict[str, str] = {
    "accesso_atti": "aggiungi_controinteressato aggiungi_documenti cerca_dati crea crea_lettere decidi_documento inizia_oscuramento modifica "
                    "modifica_controinteressato modifica_lettera",
    "subappalti": "crea_lettera segna_documento",
    "acdat": "allinea anteprima_documenti anteprima_segnalazioni importa_scelti modifica_progetto nuovo_progetto "
             "verifica_collegamento",
    "affitti": "aggiorna_foi crea_documento scegli_intestazione",
    "anac": "aggiorna_ora",
    "anticorruzione": "aggiorna_area aggiorna_attivita aggiorna_misura aggiorna_procedimento aggiorna_processo "
                      "aggiorna_rischio crea_area crea_attivita crea_misura crea_procedimento crea_processo crea_rischio "
                      "esporta_elenco importa_procedimenti suggerisci_valutazione valuta_rischio",
    "archivi": "aggiorna_ora aggiungi_fonte modifica_fonte monitor_aggiungi monitor_controlla_ora monitor_modifica "
               "popola_anteprima popola_catasto popola_scarica popola_sedi prova_server_mcp",
    "atti": "crea_fase modifica_fase",
    "bim": "commenta controlla_aggiornamenti crea_segnalazione esplora esporta_ricerca importa_bcf "
           "modifica_modello modifica_pagina modifica_segnalazione nuova_bim_ricerche nuova_bim_viste nuova_pagina segnala_dal_giornale "
           "nuova_verifica nuova_versione nuovo_allegato nuovo_caricamento nuovo_modello riconverti segnala_esiti "
           "stato_esito",
    "bim_automazioni": "esegui_ids modifica_ids nuova_versione_ids nuovo_ids segui",
    "bim_consegna": "collega_documenti controlla modifica modifica_documento nuova",
    "bim_codici": "controlla_codici leggi_elenco prova_codice",
    "bim_coordinamento": "anteprima_gruppo controlla_matrice modifica_gruppo modifica_matrice nuova_matrice nuovo_gruppo "
                         "ricontrolla_esiti ricontrolla_segnalazione stato_esiti",
    "bim_correzioni": "da_codici nuova ricarica riprova",  # la versione nuova nasce solo con «conferma», che chiede sempre
    "bim_flussi": "chiedi_confronto commento_email nota_versione nuovo_documento salva_preferenze",
    "bim_informativa": "aggiorna_livelli allega_ids documento_adempimento documento_offerta modifica modifica_capitolato modifica_consegna "
                       "modifica_offerta modifica_piano nuova nuova_consegna nuova_offerta nuovo_capitolato nuovo_piano salva_adempimento",
    "bim_lenti": "modifica_lente nuova_lente",
    "bim_qualita": "controlla",
    "bim_nuvole": "allineamento modifica nuova riprepara ripristina",
    "bim_piante": "modifica nuova posizione rileggi",
    "bim_simulazione": "collega proposta riallinea sposta",
    "bim_tavole": "componi duplica_serie duplica_tavola modifica_cartiglio modifica_serie modifica_tavola nuova_serie nuova_stampa "
                  "nuova_tavola nuovo_cartiglio ordina_serie",
    "bim_ontologia": "controlla crea_classe crea_proprieta crea_relazione importa modifica_classe modifica_proprieta",
    "bozze": "aggiorna archivia colloca crea espandi",
    "catalogo": "crea_voce modifica_voce",
    "ccnl": "aggiorna suggerisci",
    "checklists": "crea",
    "computi_tol": "tol_dal_modello",  # le conferme di TOL e categorie restano `conferma`: le decide l'utente
    "computi_verifiche": "anteprima_cambio crea_da_cambio soa_dal_modello",
    "computi_disciplinare": "importa nuovo nuovo_paragrafo proponi ricerca salva salva_paragrafo",
    "computi_offerta": "importa nuova salva",
    "computi_pdf": "carica salva",
    "contabilita_collegamento": "proposta prova sincronizza",
    "computi_ifc": "anteprima confronto elementi",
    "computi_piante": "confronto",
    "contabilita_computi": "abbina_elenco archivia_bozza archivia_certificato archivia_documento_sal calcola_certificato calcola_sal carica_file crea_certificato "
                           "crea_sal modifica_certificato modifica_file modifica_sal nuova_bozza planimetria salva_bozza scomponi",
    "contabilita_fatture": "carica_fatture classifica_quota collega_quadro conferma_abbinamento importa_quadro leggi_foglio "
                           "modifica_fattura modifica_quadro nuova_fattura nuovo_libero nuovo_quadro riabbina scrivi_collegato "
                           "scrivi_quote",
    "contabilita_firmati": "archivia",
    "contabilita_fonti": "controlla importa scegli",
    "contabilita_liquidazione": "anteprima contratti crea_lotto firmati_zip preleva prepara_lotto senza_cig",
    "contabilita_prezzari": "aggiorna_xpwe aggiungi_voce calcola_analisi crea da_file esame esporta_selezione importa modifica "
                            "modifica_voce rapporto salva_analisi salva_nuovi",
    "contabilita_revisione": "calcola modifica nuova",
    "contratti": "anteprima_import_rup collega_cup_contratto importa_operatori importa_tipi_ruolo modifica_cig modifica_contratto modifica_cup "
                 "modifica_cup_contratto modifica_operatore modifica_ordine modifica_ruolo modifica_rup modifica_voce nuova_voce "
                 "nuovo_cig nuovo_contratto nuovo_cup nuovo_operatore nuovo_ordine nuovo_ruolo ricontrolla_import_rup",
    "contratti_proposte": "campi_amministrativo carica_allegati collega_operatore compila_importi controllo_importi nuova_proposta "
                          "riprova_cartella salva_proposta suggerisci_ccnl suggerisci_cpv suggerisci_motivazione",
    "controllo": "crea_controllo",
    "corrispondenza": "aggiorna collega correggi",
    "cpv": "aggiorna suggerisci",
    "editor": "a_sorgente anteprima_definizione confronta_definizione controlla_definizione da_sorgente nuovo "
              "prendi_in_carico proponi salva_bozza",
    "energia": "importa",
    "energia_arera": "prepara_anno",
    "energia_collegamenti": "leggi prova sincronizza",
    "energia_da_associare": "associa",
    "energia_forniture": "analizza compila importa_consumi salva_mappatura scegli_punti",
    "energia_impianti": "disegna_nuovo salva_geometria",
    "energia_portali": "curve_importa curve_importa_archivio raccolti_archivia",
    "ente": "aggiorna_struttura crea_struttura importa_strutture prova_rag",
    "finanziamenti": "assegna_fonte",
    "incentivi": "crea_fondi",
    "garanzie": "documento nuovo_esame ripeti_esame",  # l'aggiunta al registro (registra_esame) chiede sempre conferma
    "esecuzione_cronoprogramma": "carica_documento dal_computo importa modifica_attivita modifica_versione nuova_attivita nuova_versione sposta_attivita "
                                 "sposta_dopo_sospensione",
    # cambiare una modifica del contratto (stato, importi) e preparare un pacchetto da consegnare restano con la conferma
    "esecuzione_varianti": "carica nuova",
    "fascicolo_opera": "firme scegli",
    # la decisione sui materiali, la verifica dei CAM e quella del POS restano con la conferma
    "esecuzione_materiali": "carica_documento carica_prova nuovo_materiale",
    "esecuzione_sicurezza": "carica_documento_cantiere carica_documento_impresa modifica_impresa nuova_impresa salva_cantiere",
    "manutenzione": "adempimento_crea_riga cambia_legami_inail carica collega modifica nuovi_contratto nuovi_crea nuovi_proposta",
    "manutenzione_legionella": "importa leggi registro_importa",
    "monitoraggio": "avvisi_letti avviso_letto novita_correggi preferenze_salva tema_controlla tema_crea tema_iscriviti "
                    "tema_modifica",
    "norme": "aggiungi_norma crea_riferimento",
    "norme_manuali": "crea modifica nuovo_testo",
    "pacchetti": "carica",
    "patrimonio": "allinea_anteprima crea identifica_anteprima importa mappa_tetti_salva modifica visure_aggiorna",
    "patrimonio_catasto": "catasto_ricerca_avvia identifica_associa identifica_nuova_sede",
    "performance": "aggiorna_avanzamento aggiorna_elemento aggiorna_obiettivo aggiorna_proposta crea_elemento crea_obiettivo "
                   "crea_piao crea_proposta importa_obiettivi",
    "prevenzione_documento": "nuova",
    "prevenzione_strategia": "importa",
    "esecuzione_verbali": "aggiorna archivia carica_file componi crea",
    "procedimento": "collega crea_cartella nuova_voce salva_certificato scegli_fase",
    "procedimento_prezzi": "calcola importa_indici importo leggi_file modifica nuovo scrivi_indice",
    "protocollo": "prova",
    # le relazioni guidate restano bozze; archiviare, eliminare, creare l'atto e tornare indietro chiedono conferma
    "redazione": "aggiorna avanti modifica nuova rispondi riscrivi_sezione salva_sezione",
    "relazioni": "esporta testo",
    "ricerche": "feedback gestisci_feedback registro",
    "riservatezza": "prova prova_pseudonimi",
    "scadenzario": "assegna modifica nuova riapri rinvia",
    "siseps": "abbina aggiorna_ora proponi",
    "specialistica": "aggiorna aggiungi_fonte controlla_server modifica_fonte prova_ricerca_web",
    "strumenti": "nuova_conversione",
    "tabelle": "scarica",
    "trasparenza": "aggiorna_documento aggiorna_procedimento crea_procedimento esporta esporta_scheda genera_scheda "
                   "importa_procedimenti nuova_analisi nuova_estrazione riprova_lavoro salva_documento verbale",
    "trasparenza_sito": "aggiungi controlla modifica",
    "verifiche": "richiedi",
    "webhook": "avvia_giro prova",
    # 31/12/2026
    "controllo_firma": "avvia avvia_file",
    "linee_guida": "annulla_revisione controlla_documento crea crea_da_documento riprendi_revisione",
    "tabelle_estrazione": "aggiungi_documenti annulla avvia carica_file crea rifai salva_modello",
}
_A_MANO = frozenset(f"{area}.{n}" for area, nomi in A_MANO_PER_AREA.items() for n in nomi.split())
_LIBERE = frozenset(f"{area}.{n}" for area, nomi in LIBERE_PER_AREA.items() for n in nomi.split())
ELENCATE = _A_MANO | _LIBERE  # un test controlla che esistano ancora tutte

# campi (o domande) che non passano mai da una macro, né scritti né letti; _ e - valgono come spazi
_CREDENZIALE = re.compile(r"\b(password|passwd|segret[oi]|secret|token|otp|totp|pin|credenzial[ei]|api ?key|private key|secondo fattore|parola d'ordine"
                          r"|chiav[ei] (api|searxng|cifratura|privat[ae]|segret[ae]|di accesso)|codic[ei] (di )?(accesso|recupero|sicurezza))\b")  # fmt: skip
# un'operazione libera diventa `conferma` se la richiesta porta uno di questi campi (importazioni e sincronizzazioni con anteprima, forzature)
_FORZA = re.compile(r"(conferma|forza|sostituisci|elimina|applica)(_.*)?")
_NO = (None, False, 0, "", "0", "false", "no", [], {})


def e_credenziale(nome: str) -> bool:
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(nome)[:300])
    return _CREDENZIALE.search(re.sub(r"[_\-.]", " ", n).lower()) is not None


def classe(nome: str, metodo: str) -> str:
    """La classe di un'operazione, dal nome e dal metodo HTTP."""
    if _VIETATE.match(nome):
        return VIETATA
    if nome in _A_MANO:
        return A_MANO
    if metodo in ("GET", "HEAD"):
        return LIBERA
    if metodo == "DELETE":
        return CONFERMA
    return LIBERA if nome in _LIBERE else CONFERMA


# operazioni che con questo campo del modulo non scrivono niente, qualunque altro campo ci sia (verificato nella rotta)
_SOLO_PROVA = {"bim_ontologia.importa": "prova"}


def a_mano_se(nome: str, percorso: Any) -> bool:
    """Operazioni che con questi dati danno un permesso: chi riceve le e-mail «Liquidazioni» apre anche la pagina «Da liquidare»."""
    return nome == "gruppi.imposta_email_destinatari" and isinstance(percorso, dict) and percorso.get("tipo") == "liquidazioni"


def solo_prova(nome: str, modulo: Any) -> bool:
    campo = _SOLO_PROVA.get(nome)
    return campo is not None and isinstance(modulo, dict) and modulo.get(campo) in (True, 1, "1", "true")


# campi che da soli rendono delicata un'operazione libera (letto nella rotta): valore = i soli valori che contano, None = il campo c'è
_DELICATI: dict[str, dict[str, tuple[Any, ...] | None]] = {
    "bim_tavole.nuova_stampa": {"scopo": ("emissione",)},  # apre l'emissione di una revisione
    "contratti.modifica_contratto": {"rup_email": None},  # cambia chi ha i poteri di RUP e parte subito verso Bitrix24
    "contratti.modifica_rup": {"email": None, "attivo": None},  # sposta tutti i suoi contratti; l'e-mail decide chi è RUP
    "performance.crea_proposta": {"tipo": ("ELIMINA",)},  # non nasce in bozza: va subito all'approvatore, con un'e-mail
    "energia_portali.raccolti_archivia": {"scarta": None},  # butta il file scaricato
}


def classe_della_richiesta(classe_operazione: str, *dati: Any, nome: str = "") -> str:
    """La classe con i dati veri: con `conferma: 1`, `forza`, `sostituisci`, `elimina`, `modalita: "applica"`, chiudendo la validità di una
    riga (`valido_al`) o con un campo di _DELICATI, un'operazione libera chiede conferma."""
    if classe_operazione != LIBERA:
        return classe_operazione
    delicati = _DELICATI.get(nome, {})
    for d in dati:
        for k, v in (d or {}).items() if isinstance(d, dict) else ():
            if k in delicati and (delicati[k] is None and v is not None or delicati[k] and v in delicati[k]):
                return CONFERMA
            if v in _NO:
                continue
            if _FORZA.fullmatch(str(k)) or k == "valido_al" or (k in ("modo", "modalita") and v in ("sostituisci", "applica")):
                return CONFERMA
    return LIBERA


def e_dichiarazione(nome: str) -> bool:
    """Campi con cui una persona dichiara qualcosa (`dichiara_congruita`): valgono come una firma."""
    return str(nome).lower().startswith("dichiara_")


# dichiarazioni con un nome qualsiasi: le frasi dell'attestazione che il RUP spunta prima della firma
_DICHIARAZIONI = {"contabilita_liquidazione.crea_lotto": "conferme"}


def dichiarazioni_in(dati: Any, nome: str = "") -> str | None:
    """Il nome della prima dichiarazione compilata, a qualunque profondità (toglierla si può). [nome]: l'operazione."""
    campo = _DICHIARAZIONI.get(nome)
    if campo and isinstance(dati, dict) and dati.get(campo):
        return campo
    return _cerca(dati, e_dichiarazione)


def credenziali_in(dati: Any) -> str | None:
    """Il nome del primo campo di credenziali con un valore, a qualunque profondità."""
    return _cerca(dati, e_credenziale)


def _cerca(dati: Any, vietato: Any, livello: int = 0) -> str | None:
    if livello > 40:
        return None
    if isinstance(dati, dict):
        for k, v in dati.items():
            if v not in (None, "", False) and vietato(k):
                return str(k)
            if (n := _cerca(v, vietato, livello + 1)) is not None:
                return n
    elif isinstance(dati, list):
        for v in dati:
            if isinstance(v, dict | list) and (n := _cerca(v, vietato, livello + 1)) is not None:
                return n
    return None


def senza_credenziali(dati: Any, livello: int = 0) -> Any:
    """La risposta di un'operazione senza i valori di password, token e chiavi: le variabili si salvano nel database."""
    if livello > 40:
        return None
    if isinstance(dati, dict):
        return {k: None if isinstance(v, str) and v and e_credenziale(k) else senza_credenziali(v, livello + 1) for k, v in dati.items()}
    if isinstance(dati, list):
        return [senza_credenziali(v, livello + 1) for v in dati]
    return dati
