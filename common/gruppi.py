"""Gruppi di utenti di AURA e permessi sulle voci del menu.

Ogni utente fa parte di un solo gruppo. Il gruppo decide:
- quali funzioni l'utente vede e con che permesso: `usa` (la usa per intero), `mostra` (la
  vede in consultazione, sola lettura) o `inattivo` (non compare). Il permesso si memorizza
  per voce secondaria (scheda della barra orizzontale, chiave `patrimonio.sedi`) o, per le
  voci del menu verticale senza schede (Home), per voce principale;
- i ruoli interni di atti-pa (REDATTORE, CONTROLLORE, ADMIN...), così il codice ereditato
  continua a funzionare senza modifiche: i ruoli dell'utente si ricopiano dal gruppo.

Il permesso di una voce principale con schede è il più ampio fra quelli delle sue schede
(la voce compare se almeno una scheda compare). Le voci sono in [VOCI_MENU], la stessa tabella
di frontend/src/lib/stato/voci_menu.dart (un test le confronta): una scheda nuova va aggiunta
in entrambe, e le righe mancanti della matrice si creano da sole (`assicura_gruppi`).

Admin ha sempre tutto con `usa` e tutti i ruoli e non si elimina; Visitatori non ha ruoli e non
si elimina: chi accede la prima volta (Active Directory o Keycloak) e non è ancora assegnato
finisce lì. I suoi permessi sulle voci si personalizzano come quelli degli altri gruppi.
"""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from common.models import Gruppo, GruppoVoce, Ruolo, User, UtenteVoce

MOSTRA = "mostra"
USA = "usa"
INATTIVO = "inattivo"
PERMESSI = (USA, MOSTRA, INATTIVO)
_LIVELLO = {INATTIVO: 0, MOSTRA: 1, USA: 2}

# Le voci del menu: (chiave, etichetta, voce principale). Le principali (None) sono le voci del
# menu verticale (home_shell.dart), nell'ordine del menu; le secondarie sono le schede della
# prima riga della barra orizzontale della voce, con l'etichetta della scheda. Il pulsante
# «Guida» delle barre non è una funzione e non c'è. Stessa tabella di voci_menu.dart. La riga «Macro» in fondo a ogni voce
# (30/12/2026) è solo un permesso, senza scheda: le procedure guidate di quella voce ([RIGHE_MACRO]).
VOCI_MENU: tuple[tuple[str, str, str | None], ...] = (
    ("home", "AURA-Home", None),
    ("patrimonio", "Patrimonio", None),
    ("patrimonio.mappa", "Mappa", "patrimonio"),
    ("patrimonio.sedi", "Sedi", "patrimonio"),
    ("patrimonio.identifica", "Identifica", "patrimonio"),
    ("patrimonio.ambiti", "Ambiti", "patrimonio"),
    ("patrimonio.comuni", "Comuni", "patrimonio"),
    ("patrimonio.padiglioni", "Padiglioni", "patrimonio"),
    ("patrimonio.catasto", "Catasto", "patrimonio"),
    ("patrimonio.visure", "Visure", "patrimonio"),
    ("patrimonio.rendicontazioni", "Rendicontazioni", "patrimonio"),
    ("patrimonio.macro", "Macro", "patrimonio"),
    ("programmazione", "Programmazione", None),  # 31/12/2026: cruscotto e finanziamenti
    ("programmazione.cruscotto", "Cruscotto", "programmazione"),  # common/cruscotto
    ("programmazione.finanziamenti", "Finanziamenti", "programmazione"),  # common/finanziamenti
    ("programmazione.macro", "Macro", "programmazione"),
    ("contratti", "Contratti", None),
    ("contratti.contratti", "Contratti", "contratti"),
    ("contratti.proposte", "Nuovi affidamenti", "contratti"),
    ("contratti.presa_in_carico", "Presa in carico", "contratti"),
    ("contratti.tipi", "Tipi di contratto", "contratti"),
    ("contratti.codici", "Codici", "contratti"),
    ("contratti.tipi_ruolo", "Tipi di ruolo", "contratti"),
    ("contratti.classificazioni", "Classificazioni", "contratti"),
    ("contratti.categorie", "Categorie", "contratti"),
    ("contratti.operatori", "Operatori", "contratti"),
    ("contratti.assistenti", "Assistenti", "contratti"),  # assistenti al RUP (19/12/2026)
    ("contratti.garanzie", "Garanzie e polizze", "contratti"),  # 31/12/2026: common/garanzie
    ("contratti.subappalti", "Subappalti", "contratti"),  # common/subappalti
    ("contratti.macro", "Macro", "contratti"),
    ("atti", "Atti", None),
    ("atti.miei_atti", "I miei atti", "atti"),
    ("atti.assistente", "Assistente", "atti"),
    ("atti.fasi", "Fasi", "atti"),
    ("atti.libreria", "Libreria normativa", "atti"),
    ("atti.controllo", "Controllo atti", "atti"),
    ("atti.modelli", "Modelli e checklist", "atti"),
    ("atti.tabelle", "Tabelle", "atti"),  # 31/12/2026: stesse domande a molti documenti (common/tabelle_estrazione)
    ("atti.linee_guida", "Linee guida", "atti"),  # regole con cui controllare un documento (common/linee_guida)
    ("atti.relazioni", "Relazioni", "atti"),  # relazioni guidate: le bozze delle macro (common/redazione)
    ("atti.accesso", "Accesso agli atti", "atti"),  # registro delle richieste (common/accesso_atti)
    ("atti.macro", "Macro", "atti"),
    ("procedimento", "Procedimento", None),  # 23/12/2026: fasi e attività di un affidamento (common/procedimento)
    ("procedimento.quadro", "Quadro economico", "procedimento"),  # si scrive prima dell'appalto
    ("procedimento.collegamenti", "Collegamenti", "procedimento"),
    ("procedimento.fasi", "Fasi", "procedimento"),
    ("procedimento.attivita", "Attività", "procedimento"),
    ("procedimento.corrispondenza", "Corrispondenza", "procedimento"),
    ("procedimento.protocollo", "Protocollo", "procedimento"),
    ("procedimento.revisione", "Revisione prezzi", "procedimento"),  # adeguamento e revisione: la stessa scheda di Contabilità
    ("procedimento.riepilogo", "Riepilogo", "procedimento"),  # la stessa scheda di Contabilità → Riepilogo
    ("procedimento.esecuzione", "Esecuzione", "procedimento"),  # verbali, cronoprogramma, varianti, materiali, sicurezza (31/12/2026)
    ("procedimento.certificato", "CRE e collaudo", "procedimento"),
    ("procedimento.fascicolo", "Fascicolo dell'opera", "procedimento"),
    ("procedimento.macro", "Macro", "procedimento"),
    ("contabilita", "Contabilità", None),  # 23/12/2026: documenti dai file XPWE, fatture, quadro economico (common/contabilita)
    ("contabilita.riepilogo", "Riepilogo", "contabilita"),  # la stessa scheda di Procedimento → Riepilogo
    ("contabilita.fatture", "Fatture", "contabilita"),
    ("contabilita.liquidazione", "Liquidazione", "contabilita"),
    ("contabilita.computi", "Computi e SAL", "contabilita"),
    ("contabilita.certificati", "Certificati di pagamento", "contabilita"),
    ("contabilita.revisione", "Revisione prezzi", "contabilita"),
    ("contabilita.prezzari", "Prezzari", "contabilita"),
    ("contabilita.collegamento", "Gestionale contabile", "contabilita"),
    ("contabilita.incentivi", "Incentivi tecnici", "contabilita"),  # 31/12/2026: art. 45 (common/incentivi)
    ("contabilita.macro", "Macro", "contabilita"),
    ("bim", "BIM", None),  # 24/12/2026: modelli IFC delle sedi (common/bim)
    ("bim.sedi", "Sedi", "bim"),
    ("bim.modelli", "Modelli", "bim"),
    ("bim.visualizzatore", "Visualizzatore", "bim"),
    ("bim.esplora", "Esplora", "bim"),
    ("bim.tavole", "Tavole", "bim"),  # spazio carta, serie di tavole e stampa in PDF (25/12/2026)
    ("bim.verifica", "Verifica progetto", "bim"),
    ("bim.cantiere", "Cantiere e BCF", "bim"),
    ("bim.informativa", "Gestione informativa", "bim"),  # capitolato informativo, offerte, piani (31/12/2026)
    ("bim.consegna", "Consegna as built", "bim"),
    ("bim.acdat", "ACDat", "bim"),  # collegamenti con ACDat esterni (common/acdat)
    ("bim.configurazione", "Configurazione", "bim"),
    ("bim.macro", "Macro", "bim"),
    ("affitti", "Affitti", None),  # 23/12/2026: locazioni, condomini, immobili da reddito, aste (common/affitti)
    ("affitti.quadro", "Quadro", "affitti"),
    ("affitti.scadenze", "Scadenze", "affitti"),
    ("affitti.reddito", "Immobili da reddito", "affitti"),
    ("affitti.attive", "Locazioni attive", "affitti"),
    ("affitti.passive", "Locazioni passive", "affitti"),
    ("affitti.condomini", "Spese condominiali", "affitti"),
    ("affitti.indagini", "Indagini", "affitti"),
    ("affitti.aste", "Aste", "affitti"),
    ("affitti.indici", "Indici", "affitti"),
    ("affitti.documenti", "Modelli", "affitti"),
    ("affitti.macro", "Macro", "affitti"),
    ("manutenzione", "Manutenzione", None),
    # 24/12/2026: nell'ordine dei gruppi della pagina (Sedi, Fascicolo, Autorizzazioni, Impianti elettrici, meccanici, Sanità, Referenti)
    ("manutenzione.sedi", "Sedi", "manutenzione"),
    ("manutenzione.padiglioni", "Padiglioni", "manutenzione"),
    ("manutenzione.fascicolo", "Fascicolo", "manutenzione"),
    ("manutenzione.nuovi_impianti", "Nuovi impianti", "manutenzione"),
    ("manutenzione.autorizzazioni", "Autorizzazioni", "manutenzione"),
    ("manutenzione.ascensori", "Ascensori", "manutenzione"),
    ("manutenzione.terra", "Impianti di terra", "manutenzione"),
    ("manutenzione.atex", "ATEX", "manutenzione"),  # 25/12/2026
    ("manutenzione.illum", "Illuminazione di emergenza", "manutenzione"),
    ("manutenzione.irai", "Rivelazione incendi (IRAI)", "manutenzione"),
    ("manutenzione.quadri", "Quadri elettrici", "manutenzione"),
    ("manutenzione.scariche_atm", "Scariche atmosferiche", "manutenzione"),
    ("manutenzione.ups_ge", "UPS e gruppi elettrogeni", "manutenzione"),
    ("manutenzione.inail", "INAIL", "manutenzione"),
    ("manutenzione.ped", "PED", "manutenzione"),
    ("manutenzione.sollevamento", "Apparecchi di sollevamento", "manutenzione"),  # 25/12/2026
    ("manutenzione.criter", "CRITER", "manutenzione"),
    ("manutenzione.fgas", "F-gas", "manutenzione"),
    ("manutenzione.uta", "UTA", "manutenzione"),
    ("manutenzione.locali_medici", "Locali medici", "manutenzione"),
    ("manutenzione.acqua", "Acque a uso umano", "manutenzione"),
    ("manutenzione.registro_eventi", "Registro eventi", "manutenzione"),  # 25/12/2026: legionella
    ("manutenzione.sanitaria", "Accreditamento", "manutenzione"),
    ("manutenzione.referenti", "Referenti", "manutenzione"),  # 25/12/2026: chi firma e le richieste di sottoscrizione
    ("manutenzione.macro", "Macro", "manutenzione"),
    ("prevenzione_incendi", "Prev. incendi", None),  # 21/12/2026: prevenzione incendi (common/prevenzione_incendi)
    ("prevenzione_incendi.sedi", "Sedi", "prevenzione_incendi"),
    ("prevenzione_incendi.adeguamento", "Adeguamento", "prevenzione_incendi"),  # 23/12/2026: strategia antincendio (0190)
    ("prevenzione_incendi.attivita", "Attività soggette", "prevenzione_incendi"),
    ("prevenzione_incendi.scadenze", "Scadenze", "prevenzione_incendi"),
    ("prevenzione_incendi.documenti", "Documenti VVF", "prevenzione_incendi"),  # 23/12/2026: cartella VVF dell'ambito
    ("prevenzione_incendi.elenco", "Elenco DPR 151", "prevenzione_incendi"),
    ("prevenzione_incendi.squadra", "SGSA", "prevenzione_incendi"),  # era «Squadra antincendio»: chiave e permesso restano
    ("prevenzione_incendi.programma", "Programma e risorse", "prevenzione_incendi"),
    ("prevenzione_incendi.documento", "Documento di strategia", "prevenzione_incendi"),
    ("prevenzione_incendi.riferimenti", "Riferimenti", "prevenzione_incendi"),
    ("prevenzione_incendi.macro", "Macro", "prevenzione_incendi"),
    ("energia", "Energia", None),  # schede dal 23/12/2026 (common/energia)
    ("energia.sedi", "Sedi", "energia"),
    ("energia.ape", "APE", "energia"),
    ("energia.diagnosi", "Diagnosi", "energia"),
    ("energia.interventi", "Interventi", "energia"),
    ("energia.autoproduzione", "Autoproduzione", "energia"),
    ("energia.officine", "Officine", "energia"),
    ("energia.clienti_nascosti", "Clienti nascosti", "energia"),
    ("energia.contatori", "Contatori", "energia"),
    ("energia.curve", "Curve di carico", "energia"),
    ("energia.utenze", "Utenze", "energia"),
    ("energia.cabine_depositi", "Cabine e depositi", "energia"),  # 23/12/2026 (common/manutenzione/cabine_depositi.py)
    ("energia.cer", "CER", "energia"),
    ("energia.gse", "GSE", "energia"),
    ("energia.arera", "ARERA", "energia"),
    ("energia.rendicontazioni", "Rendicontazioni", "energia"),
    ("energia.collegamenti", "Collegamenti", "energia"),
    ("energia.macro", "Macro", "energia"),
    ("archivi", "Archivi", None),
    ("archivi.pacchetti", "Pacchetti", "archivi"),
    ("archivi.censimento_mef", "Censimento MEF", "archivi"),
    ("archivi.popola", "Popola da banche dati", "archivi"),
    ("archivi.aggiornamenti", "Aggiornamenti", "archivi"),
    ("archivi.monitor_convenzioni", "Monitor convenzioni", "archivi"),
    ("archivi.server_mcp", "Server MCP", "archivi"),
    ("archivi.argomenti", "Argomenti", "archivi"),
    ("archivi.ricerca_web", "Ricerca web", "archivi"),
    ("archivi.webhook", "Webhook", "archivi"),
    ("archivi.percorsi", "Percorsi", "archivi"),
    ("archivi.macro", "Macro", "archivi"),
    ("trasparenza", "Trasparenza", None),
    ("trasparenza.obblighi", "Obblighi", "trasparenza"),  # 22/12/2026: registro e scadenze (common/trasparenza_sito)
    ("trasparenza.contratti", "Contratti pubblicati", "trasparenza"),  # confronto dei CIG con il sito
    ("trasparenza.verifiche_anac", "Verifiche ANAC", "trasparenza"),
    ("trasparenza.anticorruzione", "Anticorruzione", "trasparenza"),
    ("trasparenza.performance", "Performance", "trasparenza"),
    ("trasparenza.macro", "Macro", "trasparenza"),
    ("strumenti", "Strumenti", None),
    ("strumenti.da_pdf", "Da PDF a documento modificabile", "strumenti"),
    ("strumenti.feedback", "Ricerche e feedback", "strumenti"),
    ("strumenti.macro", "Macro", "strumenti"),  # 26/12/2026: macro e procedure guidate (common/macro)
    ("amministrazione", "Amministrazione", None),
    # Accesso; Organizzazione (da profilo a dati per gli atti); Configurazione (da percorsi a stato dei servizi); le altre
    ("amministrazione.accesso", "Accesso", "amministrazione"),
    ("amministrazione.profilo", "Profilo dell'ente", "amministrazione"),
    ("amministrazione.strutture", "Strutture organizzative", "amministrazione"),
    ("amministrazione.gruppi", "Gruppi", "amministrazione"),
    ("amministrazione.utenti", "Utenti", "amministrazione"),
    ("amministrazione.rup", "RUP", "amministrazione"),  # 23/12/2026: era una scheda di Contratti (contratti.rup)
    ("amministrazione.dati_atti", "Dati per gli atti", "amministrazione"),
    ("amministrazione.percorsi", "Percorsi", "amministrazione"),
    ("amministrazione.rag", "Collegamento al RAG", "amministrazione"),
    ("amministrazione.posta", "Posta in uscita", "amministrazione"),
    ("amministrazione.stato_servizi", "Stato dei servizi", "amministrazione"),
    ("amministrazione.riservatezza", "Riservatezza", "amministrazione"),
    ("amministrazione.registro_ia", "Registro IA", "amministrazione"),  # S2: solo l'amministratore (API)
    ("amministrazione.pacchetti", "Pacchetti", "amministrazione"),
    ("amministrazione.macro", "Macro", "amministrazione"),
)

# chiave -> etichetta di tutte le voci (principali e secondarie), nell'ordine del menu
VOCI: dict[str, str] = {k: e for k, e, _ in VOCI_MENU}
PRINCIPALI: dict[str, str] = {k: e for k, e, p in VOCI_MENU if p is None}
# voce principale -> riga «Macro», il permesso delle sue procedure guidate (common/macro). «Inattivo»: in quella voce niente procedure;
# «Mostra»: solo quelle di sola lettura; «Usa»: tutte. In Strumenti è anche la scheda Macro (scrivere le proprie). AURA-Home non ce l'ha.
MACRO: dict[str, str] = {p: k for k, _, p in VOCI_MENU if p is not None and k == f"{p}.macro"}
# le righe che sono solo quel permesso: non sono schede, non fanno comparire la voce nel menu e non sono pagine
RIGHE_MACRO: frozenset[str] = frozenset(MACRO.values()) - {"strumenti.macro"}
# voce principale -> chiavi delle sue schede (vuoto: la voce non ha schede), senza la riga «Macro»
SECONDARIE: dict[str, list[str]] = {
    pr: [k for k, _, p in VOCI_MENU if p == pr and k not in RIGHE_MACRO] for pr in PRINCIPALI
}  # fmt: skip
# le voci per cui si memorizza il permesso: le schede e le principali senza schede
FOGLIE: tuple[str, ...] = tuple(k for k, _, p in VOCI_MENU if p is not None or not SECONDARIE[k])

# Permessi salvati prima delle schede (una riga per voce del menu verticale del 29/11): la
# scheda nasce con il permesso della vecchia voce che la conteneva o che è diventata lei.
_PRECEDENTI = {
    "atti.assistente": "assistente",
    "trasparenza.verifiche_anac": "trasparenza",
    "trasparenza.anticorruzione": "anticorruzione",
    "trasparenza.performance": "performance",
    "strumenti.feedback": "feedback",
    "strumenti.da_pdf": "strumenti",
    # Assistenti (19/12/2026) nasce con il permesso della scheda Contratti del gruppo: chi gestisce i
    # contratti associa gli assistenti (poi il server ammette solo il RUP del contratto e l'Admin)
    "contratti.assistenti": "contratti.contratti",
    # Prev. incendi (21/12/2026) nasce con il permesso di Manutenzione del gruppo (stessi uffici); le schede di
    # Manutenzione con quello della vecchia voce senza schede (regola generale)
    "prevenzione_incendi.sedi": "manutenzione",
    "prevenzione_incendi.attivita": "manutenzione",
    "prevenzione_incendi.scadenze": "manutenzione",
    "prevenzione_incendi.documenti": "manutenzione",
    "prevenzione_incendi.squadra": "manutenzione",
    "prevenzione_incendi.elenco": "manutenzione",
    # schede della strategia (23/12/2026): nascono con il permesso di Attività soggette
    "prevenzione_incendi.adeguamento": "prevenzione_incendi.attivita",
    "prevenzione_incendi.programma": "prevenzione_incendi.attivita",
    "prevenzione_incendi.documento": "prevenzione_incendi.attivita",
    "prevenzione_incendi.riferimenti": "prevenzione_incendi.attivita",
    # Obblighi e Contratti pubblicati (22/12/2026) nascono con il permesso della scheda Contratti (stessi uffici)
    "trasparenza.obblighi": "contratti.contratti",
    "trasparenza.contratti": "contratti.contratti",
    # Procedimento (23/12/2026): nasce con il permesso della scheda Contratti; Corrispondenza e Protocollo con quello di
    # «I miei atti» (dentro si vede solo la corrispondenza dei contratti visibili all'utente)
    "procedimento.fasi": "contratti.contratti",
    "procedimento.attivita": "contratti.contratti",
    "procedimento.riepilogo": "procedimento.economico",  # fino al 24/12/2026 «Riepilogo economico»
    "procedimento.quadro": "contratti.contratti",
    "procedimento.revisione": "contratti.contratti",
    "procedimento.certificato": "contratti.contratti",
    "procedimento.esecuzione": "contratti.contratti",
    "procedimento.fascicolo": "contratti.contratti",
    "procedimento.collegamenti": "contratti.contratti",
    "procedimento.corrispondenza": "atti.miei_atti",
    "procedimento.protocollo": "atti.miei_atti",
    # Contabilità (23/12/2026) nasce con il permesso della scheda Contratti (stessi uffici); il collegamento al
    # gestionale contabile no: lo configura l'amministratore (PREDEFINITI_SCHEDE)
    "contabilita.riepilogo": "contabilita.quadro",  # fino al 24/12/2026 «Quadro economico»
    **{f"contabilita.{k}": "contratti.contratti" for k in ("fatture", "liquidazione", "computi", "certificati", "revisione", "prezzari")},
    "strumenti.macro": "strumenti.macro",  # non eredita da «strumenti»: vale PREDEFINITI_SCHEDE (Visitatori no)
    # RUP (23/12/2026) è passata da Contratti ad Amministrazione → Organizzazione: vedi [_ereditato]
    "amministrazione.rup": "contratti.rup",
    # BIM (24/12/2026) nasce con il permesso di Patrimonio → Sedi del gruppo; Configurazione no (PREDEFINITI_SCHEDE)
    **{k: "patrimonio.sedi" for k in ("bim.sedi", "bim.modelli", "bim.visualizzatore", "bim.esplora", "bim.tavole", "bim.verifica",
                                  "bim.cantiere", "bim.informativa", "bim.consegna")},
    # 31/12/2026: le schede nuove nascono con il permesso degli stessi uffici (Incentivi e Accesso agli atti: PREDEFINITI_SCHEDE)
    **{k: "contratti.contratti" for k in ("programmazione.cruscotto", "programmazione.finanziamenti", "contratti.garanzie", "contratti.subappalti")},
    **{k: "atti.assistente" for k in ("atti.tabelle", "atti.linee_guida", "atti.relazioni")},
    **{k: k for k in ("contabilita.incentivi", "atti.accesso")},  # non ereditano: dati personali
}
# voci che hanno cambiato chiave: i permessi personali passano alla nuova (quelli dei gruppi: _PRECEDENTI)
RINOMINATE = {"contratti.rup": "amministrazione.rup", "procedimento.economico": "procedimento.riepilogo", "contabilita.quadro": "contabilita.riepilogo"}


def voce_precedente(chiave: str) -> str:
    """Chiave della vecchia riga della matrice da cui prendere il permesso di [chiave]."""
    return _PRECEDENTI.get(chiave, chiave.split(".", 1)[0])


# altre voci da cui prendere il permesso se manca la prima (righe salvate per voce principale)
_PRECEDENTI_ALTERNATIVE = {"contratti.assistenti": ("contratti",),
                           **{f"programmazione.{k}": ("contratti",) for k in ("cruscotto", "finanziamenti")},
                           **{f"contratti.{k}": ("contratti",) for k in ("garanzie", "subappalti")},
                           **{f"procedimento.{k}": ("contratti",) for k in ("fasi", "attivita", "quadro", "certificato", "collegamenti", "revisione", "esecuzione", "fascicolo")},
                           **{k: ("contratti.contratti", "contratti") for k in ("procedimento.riepilogo", "contabilita.riepilogo")},
                           "procedimento.corrispondenza": ("atti",), "procedimento.protocollo": ("atti",),
                           "trasparenza.obblighi": ("contratti",), "trasparenza.contratti": ("contratti",),
                           **{f"contabilita.{k}": ("contratti",) for k in ("fatture", "liquidazione", "computi", "certificati", "revisione", "prezzari")},
                           **{f"prevenzione_incendi.{k}": ("manutenzione", "manutenzione.sedi")
                              for k in ("adeguamento", "programma", "documento", "riferimenti")},
                           # dopo le schede di Manutenzione la vecchia riga «manutenzione» non c'è più
                           "prevenzione_incendi.documenti": ("prevenzione_incendi.attivita", "manutenzione.sedi"),
                           **{k: ("manutenzione.sedi",) for k in ("prevenzione_incendi.sedi", "prevenzione_incendi.attivita",
                                                                  "prevenzione_incendi.scadenze", "prevenzione_incendi.squadra",
                                                                  "prevenzione_incendi.elenco")},
                           # 23/12/2026: le schede nuove di Manutenzione nascono con il permesso della scheda Sedi del gruppo
                           **{f"manutenzione.{k}": ("manutenzione.sedi",) for k in (
                               "fascicolo", "nuovi_impianti", "autorizzazioni", "ascensori", "terra", "atex", "illum", "irai", "quadri", "scariche_atm", "ups_ge",
                               "inail", "ped", "sollevamento", "criter", "fgas", "uta", "locali_medici", "acqua", "registro_eventi", "sanitaria", "referenti")}}  # fmt: skip


def voci_precedenti(chiave: str) -> tuple[str, ...]:
    """[voce_precedente] e le sue alternative, nell'ordine in cui si cercano."""
    return (voce_precedente(chiave), *_PRECEDENTI_ALTERNATIVE.get(chiave, ()))


def _ereditato(voce: str, permesso: str) -> str:
    """Il permesso che [voce] prende dalla vecchia riga. RUP: chi la usava continua; chi la consultava soltanto (era il
    predefinito di tutti i gruppi) no, perché Amministrazione nasce «Inattivo» (decisione dell'1/12/2026)."""
    return INATTIVO if voce == "amministrazione.rup" and permesso == MOSTRA else permesso


def foglie_di(voce: str) -> list[str]:
    """Le voci memorizzate che [voce] comprende: le schede di una principale con la riga «Macro»,
    sé stessa altrimenti."""
    if not (schede := SECONDARIE.get(voce)):
        return [voce]
    return [*schede, *(k for k in [MACRO.get(voce)] if k in RIGHE_MACRO)]


def piu_ampio(permessi) -> str:
    return max(permessi, key=lambda p: _LIVELLO.get(p, 0), default=INATTIVO)


def con_principali(foglie: dict[str, str]) -> dict[str, str]:
    """Permessi delle foglie più quelli delle voci principali con schede (il più ampio)."""
    tutte = dict(foglie)
    for pr, schede in SECONDARIE.items():
        if schede:
            tutte[pr] = piu_ampio(foglie.get(k, INATTIVO) for k in schede)
    return {k: tutte[k] for k in VOCI if k in tutte}


ADMIN = "ADMIN"
VISITATORI = "VISITATORI"

# codice -> (nome, ruoli interni predefiniti). I ruoli degli altri sono un punto di partenza
# modificabile in Amministrazione -> Organizzazione -> Gruppi. Si creano tutti solo la prima volta (ente senza
# gruppi): poi Admin e Visitatori si ricreano se mancano, gli altri si possono eliminare.
PREDEFINITI: dict[str, tuple[str, tuple[str, ...]]] = {
    ADMIN: ("Admin", Ruolo.TUTTI),
    "AMMINISTRATIVI": ("Amministrativi", (Ruolo.REDATTORE, Ruolo.TRASPARENZA, Ruolo.ANTICORRUZIONE_REFERENTE,
                                          Ruolo.PERFORMANCE_RESPONSABILE)),
    "RUP": ("RUP", (Ruolo.REDATTORE, Ruolo.CONTROLLORE, Ruolo.ANTICORRUZIONE_REFERENTE)),
    "TECNICI": ("Tecnici", (Ruolo.REDATTORE,)),
    "ENERGIA": ("Energia", (Ruolo.REDATTORE,)),
    "PROVVEDITORE": ("Provveditore", (Ruolo.REDATTORE, Ruolo.CONTROLLORE, Ruolo.GESTORE_MODELLI)),
    "PATRIMONIO": ("Patrimonio", (Ruolo.REDATTORE,)),  # 24/12/2026: chi segue gli affitti (enti esistenti: migrazione 0200)
    VISITATORI: ("Visitatori", ()),
}  # fmt: skip
# gruppi che non si eliminano e non si rinominano, con i ruoli interni fissi
BLOCCATI = (ADMIN, VISITATORI)


# voci di tutti gli utenti, fuori dai permessi (utente, 25/12/2026): AURA-Home con il messaggio di benvenuto. «Mostra» e non
# «Usa»: /tabelle/scarica accetta la voce `home`, e chi ha solo «Mostra» non deve poter scaricare le tabelle passando da lì
SEMPRE: dict[str, str] = {"home": MOSTRA}


def permesso_bloccato(codice: str) -> str | None:
    """Permesso fisso di tutte le voci (None: modificabile): solo Admin, tutto `usa`."""
    return {ADMIN: USA}.get(codice)


def ruoli_bloccati(codice: str) -> list[str] | None:
    if codice == ADMIN:
        return list(Ruolo.TUTTI)
    if codice == VISITATORI:
        return []
    return None


# Permessi predefiniti delle voci principali per i gruppi diversi da Admin (richiesta
# dell'utente dell'1/12/2026): Strumenti «Usa» per tutti, Visitatori compreso; Archivi e
# Amministrazione «Inattivo»; il resto «Mostra». Valgono per tutte le schede della voce, per i
# gruppi predefiniti di un ente nuovo e per quelli creati con «Nuovo gruppo» (poi si
# personalizzano); per le installazioni esistenti la migrazione 0081, una volta sola.
PREDEFINITI_VOCI: dict[str, str] = {"strumenti": USA, "archivi": INATTIVO, "amministrazione": INATTIVO,
                                  "affitti": INATTIVO}  # dati dei conduttori: solo gruppo Patrimonio e colleghi abilitati
# Voci principali con un permesso iniziale proprio di un gruppo: prevalgono su PREDEFINITI_VOCI.
PREDEFINITI_VOCI_GRUPPO: dict[str, dict[str, str]] = {"PATRIMONIO": {"affitti": USA, "patrimonio": USA, "atti": USA}}
# Permessi predefiniti di singole schede per gruppo (modulo RUP, migrazione 0121): scheda -> {gruppo:
# permesso}, None = tutti gli altri gruppi (Admin resta sempre «Usa»). Prevalgono su PREDEFINITI_VOCI.
PREDEFINITI_SCHEDE: dict[str, dict[str | None, str]] = {
    "contratti.proposte": {"RUP": USA, "AMMINISTRATIVI": USA, None: INATTIVO},  # scheda «Nuovi affidamenti»
    "contratti.presa_in_carico": {"AMMINISTRATIVI": USA, None: INATTIVO},  # solo permesso, senza scheda
    "bim.acdat": {None: INATTIVO},  # come Configurazione: da qui i dati escono verso altri enti
    "bim.configurazione": {None: INATTIVO},  # solo Admin, finché non lo si concede (24/12/2026)
    "strumenti.macro": {VISITATORI: INATTIVO, None: USA},  # le procedure di Strumenti e le macro proprie
    "contabilita.incentivi": {"AMMINISTRATIVI": USA, None: INATTIVO},  # quote delle persone (31/12/2026)
    "atti.accesso": {"AMMINISTRATIVI": USA, "RUP": USA, None: INATTIVO},  # dati dei richiedenti (31/12/2026)
    "contabilita.collegamento": {None: INATTIVO},  # indirizzo e credenziali del gestionale: solo Admin
}


def macro_iniziale(codice: str, schede) -> str:
    """Permesso con cui nasce una riga «Macro»: «Usa» se il gruppo vede la voce ([schede]: i permessi delle sue schede); Visitatori mai."""
    return INATTIVO if codice == VISITATORI or piu_ampio(schede) == INATTIVO else USA


def permesso_iniziale(codice: str, voce: str | None = None) -> str:
    """Permesso con cui nasce una voce (scheda o principale): Admin usa; per le schede di
    [PREDEFINITI_SCHEDE] quello del gruppo; gli altri quello di [PREDEFINITI_VOCI] per la voce
    principale, altrimenti mostra (poi si personalizza)."""
    if fisso := permesso_bloccato(codice) or SEMPRE.get(voce or ""):
        return fisso
    if (scheda := PREDEFINITI_SCHEDE.get(voce or "")) is not None:
        return scheda.get(codice, scheda.get(None, MOSTRA))
    principale = (voce or "").split(".", 1)[0]
    if voce in RIGHE_MACRO:
        return macro_iniziale(codice, (permesso_iniziale(codice, k) for k in SECONDARIE[principale]))
    return PREDEFINITI_VOCI_GRUPPO.get(codice, {}).get(principale) or PREDEFINITI_VOCI.get(principale, MOSTRA)


def basta(permesso: str | None, livello: str) -> bool:
    """Il permesso posseduto basta per il livello richiesto (usa > mostra > inattivo)."""
    posseduto = _LIVELLO.get(permesso or INATTIVO, 0)
    return posseduto > 0 and posseduto >= _LIVELLO.get(livello, _LIVELLO[USA])


async def assicura_gruppi(sessione: AsyncSession, ente_id: str) -> dict[str, Gruppo]:
    """Crea i gruppi predefiniti (tutti per un ente senza gruppi, altrimenti Admin e Visitatori
    se mancano) e le righe della matrice che mancano; codice -> gruppo. Le righe delle voci
    nuove prendono il permesso della vecchia voce del menu che le conteneva (permessi salvati
    prima delle schede), altrimenti quello iniziale; le righe di voci che non esistono più si
    tolgono. Non fa commit: lo fa chi chiama (le modifiche restano nella sessione)."""
    gruppi = {g.codice: g for g in (await sessione.scalars(select(Gruppo).where(Gruppo.ente_id == ente_id))).all()}
    da_creare = PREDEFINITI if not gruppi else {c: PREDEFINITI[c] for c in BLOCCATI if c not in gruppi}
    for codice, (nome, ruoli) in da_creare.items():
        if codice == ADMIN:
            ordine = 1
        elif codice == VISITATORI:
            ordine = max((g.ordine for g in gruppi.values()), default=len(PREDEFINITI) - 1) + 1
        else:
            ordine = list(PREDEFINITI).index(codice) + 1
        g = Gruppo(ente_id=ente_id, codice=codice, nome=nome, ordine=ordine, ruoli=list(ruoli), predefinito=True)
        sessione.add(g)
        gruppi[codice] = g
    if da_creare:
        await sessione.flush()
    ids = [g.id for g in gruppi.values()]
    righe: dict[tuple[str, str], str] = {
        (v.gruppo_id, v.voce): v.permesso
        for v in (await sessione.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id.in_(ids)))).all()
    }
    mancanti = [
        GruppoVoce(gruppo_id=g.id, voce=voce,
                   permesso=permesso_bloccato(g.codice)
                   or next((_ereditato(voce, righe[(g.id, p)]) for p in voci_precedenti(voce) if (g.id, p) in righe), None)
                   or permesso_iniziale(g.codice, voce))
        for g in gruppi.values()
        for voce in FOGLIE
        if (g.id, voce) not in righe and voce not in RIGHE_MACRO
    ]  # fmt: skip
    # le righe «Macro» dopo le altre: dipendono dai permessi delle schede, anche appena create
    tutte = righe | {(v.gruppo_id, v.voce): v.permesso for v in mancanti}
    mancanti += [
        GruppoVoce(gruppo_id=g.id, voce=voce,
                   permesso=permesso_bloccato(g.codice) or macro_iniziale(g.codice, (tutte.get((g.id, k), INATTIVO) for k in SECONDARIE[pr])))
        for g in gruppi.values()
        for pr, voce in MACRO.items()
        if voce in RIGHE_MACRO and (g.id, voce) not in righe
    ]  # fmt: skip
    if mancanti:
        sessione.add_all(mancanti)
        await sessione.flush()
    if any(voce not in FOGLIE for _, voce in righe):
        await sessione.execute(delete(GruppoVoce).where(GruppoVoce.gruppo_id.in_(ids), GruppoVoce.voce.not_in(FOGLIE)))
        # una volta sola, insieme alle righe dei gruppi: i permessi personali delle voci che hanno cambiato chiave
        for vecchia, nuova in RINOMINATE.items():
            await sessione.execute(update(UtenteVoce).where(
                UtenteVoce.voce == vecchia, UtenteVoce.user_id.in_(select(User.id).where(User.ente_id == ente_id))
            ).values(voce=nuova).execution_options(synchronize_session=False))
    return gruppi


async def voci_gruppo(sessione: AsyncSession, gruppo: Gruppo) -> dict[str, str]:
    """Permesso di ogni voce memorizzata ([FOGLIE]) per il gruppo (Admin: tutto `usa`)."""
    fisso = permesso_bloccato(gruppo.codice)
    if fisso:
        return {voce: fisso for voce in FOGLIE}
    righe = {v.voce: v.permesso for v in (await sessione.scalars(
        select(GruppoVoce).where(GruppoVoce.gruppo_id == gruppo.id))).all()}  # fmt: skip
    return {voce: righe.get(voce) or permesso_iniziale(gruppo.codice, voce) for voce in FOGLIE} | SEMPRE


async def gruppo_effettivo(sessione: AsyncSession, user: User) -> Gruppo:
    """Gruppo dell'utente; senza gruppo (utenti precedenti ad AURA o creati da riga di comando)
    vale Admin per chi ha il ruolo ADMIN, altrimenti Visitatori."""
    gruppi = await assicura_gruppi(sessione, user.ente_id)
    if user.gruppo_id:
        for g in gruppi.values():
            if g.id == user.gruppo_id:
                return g
        g = await sessione.get(Gruppo, user.gruppo_id)
        if g is not None:
            return g
    return gruppi[ADMIN] if Ruolo.ADMIN in (user.ruoli or []) else gruppi[VISITATORI]


DA_GRUPPO = "gruppo"  # nella sottoscheda «Singoli utenti»: nessun permesso personale


async def voci_personali(sessione: AsyncSession, user: User) -> dict[str, str]:
    """Permessi personali dell'utente (21/12/2026): voce -> permesso, solo quelli diversi da «da gruppo»."""
    righe = (await sessione.scalars(select(UtenteVoce).where(UtenteVoce.user_id == user.id))).all()
    return {r.voce: r.permesso for r in righe if r.voce in FOGLIE and r.voce not in SEMPRE and r.permesso in PERMESSI}


async def voci_utente(sessione: AsyncSession, user: User) -> tuple[Gruppo, dict[str, str]]:
    """Gruppo dell'utente e permesso di tutte le voci, principali comprese (il più ampio
    fra le loro schede). I permessi personali (Amministrazione → Organizzazione → Gruppi → Singoli utenti) prevalgono su quelli
    del gruppo, tranne nel gruppo Admin (tutto «Usa»)."""
    g = await gruppo_effettivo(sessione, user)
    foglie = await voci_gruppo(sessione, g)
    if permesso_bloccato(g.codice) is None:
        foglie.update(await voci_personali(sessione, user))
    return g, con_principali(foglie)


async def permesso_utente(sessione: AsyncSession, user: User, voce: str) -> str:
    """Permesso dell'utente su una voce, principale o secondaria (il ruolo ADMIN: `usa`)."""
    if Ruolo.ADMIN in (user.ruoli or []):
        return USA
    _, voci = await voci_utente(sessione, user)
    return voci.get(voce, INATTIVO)


def assegna(user: User, gruppo: Gruppo) -> None:
    """Mette l'utente nel gruppo e ne ricopia i ruoli interni."""
    user.gruppo_id = gruppo.id
    fissi = ruoli_bloccati(gruppo.codice)
    user.ruoli = fissi if fissi is not None else [r for r in Ruolo.TUTTI if r in (gruppo.ruoli or [])]


async def nuovo_utente_esterno(sessione: AsyncSession, user: User) -> None:
    """Primo accesso con Active Directory o Keycloak: l'utente va in Visitatori."""
    gruppi = await assicura_gruppi(sessione, user.ente_id)
    assegna(user, gruppi[VISITATORI])


async def allinea_ruoli(sessione: AsyncSession, user: User) -> None:
    """A ogni accesso: i ruoli dell'utente assegnato a un gruppo si riallineano al gruppo
    (se l'amministratore ha cambiato i ruoli del gruppo nel frattempo). Gli utenti senza
    gruppo restano come sono (vedi gruppo_effettivo)."""
    if not user.gruppo_id:
        return
    g = await sessione.get(Gruppo, user.gruppo_id)
    if g is not None:
        assegna(user, g)
