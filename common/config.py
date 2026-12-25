import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LivelloLog = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

# File .env per lo sviluppo locale, letti in quest'ordine (l'ultimo prevale):
# quello nella radice del repository, valido per tutti i componenti, e quello nella
# cartella da cui si avvia il programma. Le variabili d'ambiente prevalgono su entrambi.
# Nelle immagini Docker i .env sono esclusi (.dockerignore): lì vale solo l'ambiente.
# ENV_FILE indica un file diverso da quello della radice (es. ENV_FILE=.env.prova).
FILE_ENV = (
    Path(os.environ.get("ENV_FILE") or Path(__file__).resolve().parent.parent / ".env"),
    Path(".env"),
)


class Settings(BaseSettings):
    """Configurazione letta da variabili d'ambiente (ConfigMap/Secret in Kubernetes).

    I valori predefiniti sono pensati per l'uso reale e sono coerenti tra loro: i tempi
    massimi delle chiamate fatte durante una richiesta HTTP restano sotto il timeout
    dell'Ingress (180 s), così l'utente riceve l'errore vero e non un 504 del proxy.
    """

    model_config = SettingsConfigDict(env_file=FILE_ENV, env_file_encoding="utf-8", extra="ignore")

    fuso_orario: str = "Europe/Rome"

    # Log: DEBUG (diagnostica dettagliata), INFO (normale), WARNING (solo anomalie), ERROR
    log_level: LivelloLog = "INFO"
    log_sql: bool = False  # con LOG_LEVEL=DEBUG registra anche le query SQL

    # Normattiva: 3 tentativi da 30 s con pause di 1 e 2 s restano sotto i 180 s dell'Ingress
    normattiva_base_url: str = "https://api.normattiva.it/t/normattiva.api"
    normattiva_timeout: float = 30.0
    normattiva_tentativi: int = 3

    # Database (valore per lo sviluppo locale, come in .env.example)
    database_url: str = "mysql+aiomysql://atti_pa:password@localhost:3306/atti_pa"
    # AURA: database NocoBase già in produzione in produzione (MySQL 8.4, porta 3307), fonte
    # autorevole di sedi, catasto, padiglioni, contratti, operatori... (progettazione/aura_nocobase.md).
    # Es. mysql+aiomysql://aura:<password>@server:3307/nocobase. Vuota (sviluppo, test): le tabelle
    # di NocoBase si cercano nello stesso database di AURA, con la stessa sessione.
    nocobase_database_url: str = ""
    # Codice dell'ente AURA a cui appartengono i dati di NocoBase (le tabelle di NocoBase non hanno
    # ente_id). Vuoto: tutti gli enti dell'installazione li vedono (installazione con un solo ente).
    nocobase_ente: str = ""

    # LLM: provider scelto in configurazione (vedi common/llm.py).
    #   ollama (predefinito) | openai_compatibile (vLLM, llama.cpp...): on-premise
    #   openai (ChatGPT) | gemini (Google) | anthropic (Claude): servizi esterni, il testo
    #   degli atti (dati personali compresi) esce dall'ente
    llm_provider: Literal["ollama", "openai_compatibile", "openai", "gemini", "anthropic"] = (
        "ollama"
    )
    # Indirizzo dell'API dell'LLM, per qualunque provider; vuoti = valori predefiniti del
    # provider (indirizzo e modello, in llm.py; ollama: http://localhost:11434/v1)
    llm_base_url: str | None = None
    llm_model: str | None = None
    # Obbligatoria per openai e gemini; per anthropic, se vuota, vale ANTHROPIC_API_KEY
    llm_api_key: str = ""
    # Verifiche (nel worker, senza utente in attesa): prompt lunghi con l'intero atto
    llm_timeout: float = 180.0
    # Riscrittura degli appunti (richiesta interattiva): testo breve, sotto il timeout
    # dell'Ingress
    llm_timeout_redazione: float = 60.0
    # Temperatura (ollama, openai_compatibile, gemini; OpenAI e Claude usano la propria)
    llm_temperatura: float = 0.0  # valutazioni ripetibili
    llm_temperatura_redazione: float = 0.2  # un minimo di varietà nella scrittura
    llm_temperatura_assistente: float = 0.3  # chat: risposte meno rigide
    # Solo anthropic: profondità del ragionamento (low | medium | high | xhigh | max).
    # medium = predefinito del modello, buon equilibrio tra qualità e costo
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    # Solo anthropic: token massimi della risposta (ragionamento compreso)
    llm_max_token: int = 16_000
    # Solo anthropic: se Claude rifiuta una richiesta, riprova su un altro modello Claude
    llm_fallback: bool = True
    # Coerenza tra i riferimenti normativi citati e il contenuto dell'atto (nelle verifiche):
    # una chiamata all'LLM ogni LLM_COERENZA_GRUPPO riferimenti, con l'atto intero.
    # Oltre 8-10 riferimenti per chiamata la precisione sugli ultimi tende a calare.
    llm_coerenza_riferimenti: bool = True
    llm_coerenza_gruppo: int = 8
    # Testo massimo di una norma nel prompt (articoli citati senza comma possono essere lunghi)
    llm_coerenza_max_caratteri_norma: int = 8_000
    # Norme inserite manualmente (regolamenti interni...) citate in forme non previste dalle
    # loro denominazioni: una chiamata all'LLM per verifica, solo se ci sono norme manuali
    llm_riconoscimento_norme_manuali: bool = True
    # Dati personali da valutare per la pubblicazione (omissis): li cerca il modello, una
    # chiamata per atto (più di una per gli atti oltre LLM_MAX_CARATTERI_ATTO)
    llm_dati_personali: bool = True

    # AURA – modello esterno facoltativo (progettazione/aura_riservatezza.md, C3). Il modello
    # LLM_* è INTERNO se il provider non è esterno (openai, gemini, anthropic). Con un modello
    # esterno, a ogni richiesta si sceglie in base al livello del contenuto: RISERVATO solo al
    # modello interno, INTERNO all'esterno solo se la modalità dell'ente lo consente, PUBBLICO
    # all'esterno se il controllo delle uscite lo consente. Vuoto = come prima (un solo modello).
    llm_esterno_provider: Literal["openai_compatibile", "openai", "gemini", "anthropic"] | None = None
    llm_esterno_model: str | None = None
    llm_esterno_base_url: str | None = None
    llm_esterno_api_key: str = ""
    # Controllo delle uscite verso l'esterno (C1): modalità degli enti che non l'hanno scelta in
    # Amministrazione → Riservatezza (rigida | bilanciata | aperta)
    riservatezza_modalita: Literal["rigida", "bilanciata", "aperta"] = "bilanciata"
    # Host considerati interni oltre a localhost, indirizzi privati, servizi della rete Docker e
    # gateway del modello principale interno: nomi esatti o ".dominio", separati da virgole
    riservatezza_host_interni: str = ""
    # Il registro delle uscite si cancella dopo questi mesi (giro di manutenzione del worker)
    riservatezza_conservazione_mesi: int = 12
    # Pseudonimizzazione (C4): i testi che il controllo delle uscite lascia andare al modello esterno
    # partono con segnaposto ([PERSONA_01], [CODICE_FISCALE_01]...) al posto dei dati personali e la
    # risposta torna con i valori veri. Predefinita per gli enti che non l'hanno scelta in
    # Amministrazione → Riservatezza. Senza modello esterno non ha effetto.
    riservatezza_pseudonimi: bool = True
    # Prima di pseudonimizzare un testo di livello INTERNO chiede i nomi di persona al modello
    # interno (common/dati_personali.py, una chiamata in più per invio); senza, solo i nomi
    # preceduti da un titolo (sig., dott., ing....) o seguiti da «nato/a a»
    riservatezza_pseudonimi_modello: bool = False

    # Modello di embedding per la ricerca in linguaggio naturale nella mappatura e nei
    # procedimenti (common/ricerca.py): API /embeddings compatibile OpenAI, es. vLLM con
    # BAAI/bge-m3. Vuoto = ricerca solo per parole (radici e sinonimi), senza modello.
    embedding_base_url: str | None = None
    embedding_model: str | None = None
    embedding_api_key: str = ""
    embedding_timeout: float = 20.0
    # Prefissi richiesti da alcuni modelli (es. e5: "query: " e "passage: "); bge-m3 nessuno
    embedding_prefisso_domanda: str = ""
    embedding_prefisso_documento: str = ""
    # Similarità minima (coseno) di un risultato trovato per significato
    ricerca_soglia_semantica: float = 0.5
    # Similarità minima (coseno) perché una voce del catalogo della mappatura sia segnalata
    # come simile a quella che si sta creando o proponendo (i doppioni veri stanno sopra 0,9)
    catalogo_soglia_simili: float = 0.8
    # Ricerche per significato al minuto per indirizzo IP nelle pagine pubbliche; oltre si
    # cerca solo per parole (il limite è di ogni processo dell'API)
    ricerca_limite_pubblico: int = 20
    # Ricerche concluse e feedback registrati al minuto per IP nelle pagine pubbliche
    ricerche_limite_registro: int = 30
    # Ricerche registrate e feedback si cancellano dopo questi mesi (giro di manutenzione)
    ricerche_conservazione_mesi: int = 12

    # Cartella con prompt personalizzati: i file presenti sostituiscono quelli di
    # common/prompt/ con lo stesso nome (vuota = solo quelli predefiniti)
    llm_prompt_dir: str | None = None
    # ~60.000 caratteri ≈ 17.000 token: con le norme nel prompt resta in un contesto di 32k
    llm_max_caratteri_atto: int = 60_000

    # Autenticazione. Gli enti e i loro domini si gestiscono con deploy/enti.py; i modi di
    # accesso (utenti locali, Active Directory) li configura l'amministratore di ogni ente.
    # Password iniziale dell'utente admin di ogni nuovo ente (e di quello reimpostato con
    # enti.py reimposta): va cambiata al primo accesso. La usa solo enti.py.
    password_iniziale: str = ""
    # Tentativi di accesso falliti tollerati per utente e indirizzo nella finestra (minuti)
    login_tentativi: int = 5
    # AURA: accesso con Keycloak (OpenID Connect, authorization code + PKCE). Valgono per gli
    # enti che non hanno una configurazione propria (Amministrazione -> Accesso). L'issuer è
    # l'indirizzo del realm, es. https://sso.ente.it/realms/ente; il segreto del
    # client va nel Secret. Vuoti = accesso con Keycloak non disponibile.
    keycloak_issuer: str = ""
    keycloak_client_id: str = ""
    keycloak_client_secret: str = ""
    keycloak_scope: str = "openid profile email"
    # certificato della CA del server Keycloak (file PEM), se non è tra quelle di sistema
    keycloak_ca_file: str | None = None
    keycloak_timeout: float = 10.0
    login_finestra_minuti: int = 15
    # AURA S1: secondo fattore TOTP obbligatorio per gli amministratori (ruolo ADMIN). Solo per
    # emergenza o sviluppo si spegne con SECONDO_FATTORE_AMMINISTRATORI=false (avviso nel log
    # all'avvio): gli amministratori entrano di nuovo con la sola password.
    secondo_fattore_amministratori: bool = True

    # Nessun segreto predefinito: l'API non parte senza JWT_SECRET
    jwt_secret: str = ""
    jwt_scadenza_minuti: int = 480  # una giornata lavorativa
    cookie_secure: bool = True
    # Solo in sviluppo (in produzione app e API hanno lo stesso host). Le voci possono essere
    # espressioni regolari, da ancorare con ^ e $ (es. "^http://localhost:[0-9]+$"):
    # senza, "http://localhost:5000.altro.dominio" verrebbe accettata.
    cors_origini: list[str] = []
    # Proxy davanti all'API di cui fidarsi per X-Forwarded-*: 1 = il solo Ingress.
    # 0 se l'API è raggiungibile direttamente (le intestazioni sarebbero falsificabili).
    proxy_hops: int = 1

    # RabbitMQ: code tra API, converter e worker (vedi common/coda.py). Le credenziali sono
    # nell'URL: in Kubernetes va nel Secret.
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    rabbitmq_prefisso: str = "atti-pa"  # nomi delle code: <prefisso>.conversione, ...

    # Archivio dei file originali degli atti (cartella condivisa tra API e converter);
    # nel database restano percorso, impronta SHA-256 e il testo in Markdown
    archivio_dir: str = "/var/lib/atti-pa/archivio"

    # Servizio documenti: oltre i 120 s di conversione di LibreOffice, sotto i 180 s
    # dell'Ingress
    documenti_url: str = "http://converter:8000"
    documenti_timeout: float = 150.0
    upload_max_mb: int = 20  # l'Ingress accetta 25 MB per richiesta
    # Strumenti: il worker aspetta il converter fino a STRUMENTI_TIMEOUT secondi per un PDF da
    # rendere modificabile (lettura delle pagine fino a EDITABILE_TIMEOUT del converter e
    # LibreOffice)
    strumenti_timeout: float = 1800.0

    # Segreto con cui si cifrano nel database le chiavi dei servizi collegati (es. la chiave
    # del RAG di ogni ente). Se cambia, le chiavi salvate vanno reinserite.
    chiave_cifratura: str = ""
    # API del progetto RAG (indirizzo e chiave nella configurazione di ogni ente)
    rag_timeout: float = 30.0
    # Pagine scansionate: atti-pa non ha un OCR, le legge la conversione del RAG dell'ente
    # (common/scansioni.py); il worker ne aspetta il risultato fino a tanti secondi
    rag_conversione_timeout: float = 1200.0
    # Posta in uscita (server SMTP nella configurazione di ogni ente): attesa del server,
    # tentativi di invio di ogni email prima di segnarla in errore (attese crescenti: 1, 2,
    # 4... minuti) ed email inviate a ogni giro del worker
    posta_timeout: float = 20.0
    posta_tentativi: int = 6
    posta_lotto: int = 50
    # Trasparenza: caratteri al massimo del contenuto analizzato (pagina, documenti, fogli di
    # calcolo), che va al modello per intero. 400.000 ~ 120.000 token: con un modello dal
    # contesto ampio (Gemini) si può alzare, con un modello locale va abbassato (~3 caratteri
    # per token, lasciando spazio al prompt e alla risposta)
    trasparenza_max_caratteri: int = 400_000
    # Assistente: caratteri al massimo in una conversazione (i documenti non contano: stanno
    # nella sessione del RAG)
    assistente_max_caratteri: int = 100_000
    # Domande sui documenti: passaggi chiesti al RAG e caratteri dei passaggi messi nel prompt.
    # Con 24.000 caratteri (~7.000 token) più la conversazione si resta in un contesto di 32k;
    # con un max_model_len più ampio si possono alzare.
    assistente_passaggi: int = 8
    assistente_caratteri_passaggi: int = 24_000
    # Azioni sui documenti (Riassumi, Confronta, Estrai, nel worker): caratteri di ogni blocco
    # letto dall'LLM e blocchi al massimo per azione (oltre si chiede di selezionare meno
    # documenti). I risultati parziali si uniscono fino a ASSISTENTE_CARATTERI_PASSAGGI.
    assistente_caratteri_blocco: int = 12_000
    assistente_max_blocchi: int = 120
    # Un'azione in corso senza avanzamenti da questi minuti ha perso il worker: torna in coda
    assistente_minuti_senza_avanzamento: int = 10

    # AURA – assistente specialistico per argomenti (common/specialistica/, progettazione/aura_specialistica.md).
    # Ora dopo la quale parte il giro notturno (testi da Normattiva, novità dai siti ufficiali,
    # controllo del server di distribuzione degli elenchi), una volta al giorno per ente
    specialistica_ora_notturna: int = 3
    # Passaggi delle fonti ufficiali cercati per domanda e quota del budget di caratteri dei passaggi
    # (ASSISTENTE_CARATTERI_PASSAGGI) riservata alle fonti ufficiali; il resto va a RAG e web
    specialistica_passaggi: int = 10
    # passaggi dei documenti dell'ente nella cartella NORMATIVA con «Integra con il RAG» (cartella.py, 20/12/2026)
    specialistica_passaggi_archivio: int = 6
    specialistica_quota_ufficiali: float = 0.6
    # Articoli al massimo per norma e pausa tra le chiamate a Normattiva nel giro notturno
    specialistica_max_articoli: int = 600
    specialistica_pausa_secondi: float = 0.3
    # ogni quanti giorni si rilegge il testo delle fonti prese da un indirizzo (siti delle regioni, dei
    # ministeri...); 1 = a ogni giro. Normattiva ed EUR-Lex si controllano sempre a ogni giro
    specialistica_giorni_indirizzi: int = 7
    # Ricerca web (Archivi → Ricerca web): attesa massima del motore di ricerca
    specialistica_ricerca_web_timeout: float = 15.0
    # archivio degli atti in file (cartella «normativa» di Amministrazione → Configurazione → Percorsi, 18/12/2026);
    # con _ORIGINALI anche il documento originale (PDF...) delle fonti senza testo su Normattiva/EUR-Lex
    specialistica_archivio: bool = True
    specialistica_archivio_originali: bool = True
    # Raccoglitori notturni (best effort, si possono spegnere: elenco separato da virgole, vuoto = tutti)
    specialistica_raccoglitori: str = ""
    # Pareri del MIT: numero da cui partire se nessun parere è ancora noto (0 = non cercare finché
    # non c'è un parere MIT negli elenchi)
    specialistica_mit_parere_iniziale: int = 0
    # Pagine del GSE da sorvegliare (separate da virgole; vuoto = quelle predefinite)
    specialistica_gse_pagine: str = ""
    # Indirizzo di ricerca di SentenzeWeb (Cassazione), se cambia
    specialistica_cassazione_url: str = ""
    # Server MCP dell'assistente specialistico (servizio mcp-specialistica, Archivi → Server MCP →
    # «Assistente specialistico»). Nell'API e nel worker: attesa massima di una chiamata (oltre: recupero
    # interno con un avviso). Nel servizio: codice dell'ente servito (vuoto = NOCOBASE_ENTE o l'unico ente
    # attivo), chiave d'accesso facoltativa e intestazione che la porta (come la chiave in Archivi)
    specialistica_mcp_timeout: float = 20.0
    specialistica_mcp_ente: str = ""
    specialistica_mcp_chiave: str = ""
    specialistica_mcp_intestazione: str = "Authorization"

    # SISEPS (ReportER della Regione Emilia-Romagna, common/siseps/, progettazione/aura_siseps.md):
    # copia locale di posti letto e giornate di degenza dell'azienda dell'ente, servita dal server MCP
    # mcp-siseps. Il worker controlla ogni notte (dopo SISEPS_ORA) se i dati sono variati e scarica se
    # variati e comunque ogni SISEPS_GIORNI giorni (decisione dell'utente del 19/12/2026); 0 = spento.
    # SISEPS_AZIENDA: nome dell'azienda come in ReportER (es. PARMA) o codice dell'anagrafe; vuoto = dalle
    # impostazioni dell'ente o ricavata dal nome dell'ente. Nel servizio: ente, chiave e intestazione.
    siseps_url: str = "https://reporter.regione.emilia-romagna.it/ReportERHomeService/methods"
    siseps_giorni: int = 7
    siseps_ora: int = 2
    siseps_anni: int = 5
    siseps_pausa_secondi: float = 0.3
    siseps_timeout: float = 90.0
    siseps_azienda: str = ""
    siseps_mcp_ente: str = ""
    siseps_mcp_chiave: str = ""
    siseps_mcp_intestazione: str = "Authorization"
    # Contratti pubblici da ANAC (common/anac/, progettazione/aura_anac.md): copia locale per mcp-anac e Popola da
    # banche dati. Il primo scaricamento parte da «Aggiorna ora»; poi controllo di notte dopo ANAC_ORA (< 0 = spento)
    anac_ora: int = 4
    anac_mcp_ente: str = ""
    anac_mcp_chiave: str = ""
    anac_mcp_intestazione: str = "Authorization"
    # Corrispondenza dei contratti e protocollo informatico (common/corrispondenza/, common/protocollo/,
    # progettazione/aura_corrispondenza.md): giro del worker ogni tanti minuti (0 = spento); servizio mcp-protocollo.
    # Indirizzo e accesso del protocollo si scrivono in Archivi → Server MCP → Protocollo
    corrispondenza_minuti: int = 10
    protocollo_mcp_ente: str = ""
    protocollo_mcp_chiave: str = ""
    protocollo_mcp_intestazione: str = "Authorization"
    # Server MCP dei modelli BIM (mcp-bim/, common/bim/strumenti.py): ente servito (vuoto = l'unico attivo) e chiave
    bim_mcp_ente: str = ""
    bim_mcp_chiave: str = ""
    bim_mcp_intestazione: str = "Authorization"
    # ACDat esterni (common/acdat/): CA interna con cui è firmato il certificato dell'ACDat, in aggiunta a quelle pubbliche;
    # server MCP mcp-acdat: ente servito (vuoto = l'unico attivo) e chiave
    acdat_ca_file: str = ""
    acdat_mcp_ente: str = ""
    acdat_mcp_chiave: str = ""
    acdat_mcp_intestazione: str = "Authorization"
    # Energia (progettazione/aura_energia_collegamenti.md): host della rete interna ammessi per i collegamenti a Elyx ed
    # Ento (nomi esatti separati da virgole; gli altri devono essere siti pubblici in https) e servizio mcp-energia
    energia_host_interni: str = ""
    energia_mcp_ente: str = ""
    energia_mcp_chiave: str = ""
    energia_mcp_intestazione: str = "Authorization"
    # BIM (common/bim/, progettazione/aura_bim.md): servizio di conversione degli IFC, clash e confronto (cartella
    # bim/). Vuoto = servizio non installato: i caricamenti restano in coda. La chiave va in X-API-Key.
    bim_url: str = ""
    bim_api_key: str = ""
    # attesa massima di una conversione o di una verifica: deve superare BIM_TEMPO_MAX_S del servizio
    bim_timeout: float = 3900.0
    # indici degli elementi tenuti in memoria da ogni processo dell'API (MB di JSON; in memoria occupano circa 6 volte)
    bim_cache_mb: int = 48
    # Contabilità (progettazione/aura_contabilita.md): collegamento in sola lettura al gestionale contabile. Host della rete
    # interna ammessi (nomi esatti separati da virgole; gli altri devono essere siti pubblici in https), certificato client
    # facoltativo e autorità interna (percorsi di file PEM montati nel contenitore), giro periodico nel worker
    contabilita_host_interni: str = ""
    contabilita_timeout: float = 45.0
    contabilita_certificato: str = ""
    contabilita_certificato_chiave: str = ""
    contabilita_certificato_password: str = ""
    contabilita_ca: str = ""
    contabilita_giro: bool = True  # False = nessun giro periodico, qualunque sia la configurazione degli enti
    prezzari_ora: int = 3  # ora di notte del controllo dei siti dei prezzari regionali; -1 = solo «Controlla ora»
    prezzari_giorno: int = 7  # giorno del controllo: 1 = lunedì ... 7 = domenica; 0 = ogni notte
    # servizio mcp-contabilita
    contabilita_mcp_ente: str = ""
    contabilita_mcp_chiave: str = ""
    contabilita_mcp_intestazione: str = "Authorization"
    # RAG degli archivi come server MCP (progettazione/aura_rag_mcp.md; Archivi → Server MCP, codice «rag» o
    # «rag-…»). Nell'API: attesa massima di una chiamata e passaggi chiesti per domanda.
    rag_mcp_timeout: float = 20.0
    rag_mcp_passaggi: int = 8
    # Nel servizio mcp-rag: ente servito (vuoto = NOCOBASE_ENTE o l'unico ente attivo), chiave d'accesso
    # facoltativa al server e intestazione che la porta (come la chiave in Archivi → Server MCP),
    # adattatore del RAG collegato (francesco74, memoria), indirizzo e chiave del RAG (vuoti = quelli di
    # Amministrazione → Configurazione → Collegamento al RAG dell'ente, decifrati con CHIAVE_CIFRATURA), archivi ammessi
    # (codici separati da virgole; vuoto = tutti quelli della chiave) e file dell'adattatore «memoria»
    rag_mcp_ente: str = ""
    rag_mcp_chiave: str = ""
    rag_mcp_intestazione: str = "Authorization"
    rag_mcp_adattatore: str = "francesco74"
    rag_mcp_url: str = ""
    rag_mcp_chiave_rag: str = ""
    rag_mcp_archivi: str = ""
    rag_mcp_file_memoria: str = ""

    # AURA come server MCP (POST /api/v1/mcp, progettazione/aura_mcp.md): acceso o spento, e
    # chiamate agli strumenti al massimo per chiave in una finestra di minuti (oltre: HTTP 429)
    mcp_server_attivo: bool = True
    mcp_limite_chiamate: int = 300
    mcp_finestra_minuti: int = 15

    # Job notturno di aggiornamento normative
    sync_giorni_iniziali: int = 7  # prima esecuzione: modifiche dell'ultima settimana
    sync_finestra_giorni: int = 7  # ampiezza di ogni interrogazione a Normattiva
    sync_pausa_secondi: float = 0.5  # pausa tra le chiamate, per non sovraccaricare il servizio

    # Worker di verifica
    worker_intervallo_secondi: float = 5.0  # attesa tra due controlli della coda vuota
    worker_max_tentativi: int = 3
    # Verifiche "IN_CORSO" oltre questo tempo tornano in coda: deve superare la durata
    # della verifica più lunga (circa 30 s per elemento di checklist con un LLM su GPU)
    worker_timeout_minuti: int = 60
    worker_heartbeat: str = "/tmp/heartbeat"  # file controllato dalla liveness probe
    # Lavori fermi da più di questo tempo (messaggio perso o RabbitMQ non raggiungibile
    # all'invio) vengono reinviati sulle code
    worker_reinvio_minuti: int = 10

    @field_validator("llm_esterno_provider", mode="before")
    @classmethod
    def _vuoto_nessuno(cls, valore: object) -> object:
        return None if isinstance(valore, str) and not valore.strip() else valore

    @field_validator("riservatezza_modalita", mode="before")
    @classmethod
    def _minuscolo(cls, valore: object) -> object:
        return valore.strip().lower() if isinstance(valore, str) else valore

    @field_validator("log_level", mode="before")
    @classmethod
    def _livello_maiuscolo(cls, valore: object) -> object:
        return valore.strip().upper() if isinstance(valore, str) else valore

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.fuso_orario)


@lru_cache
def get_settings() -> Settings:
    return Settings()
