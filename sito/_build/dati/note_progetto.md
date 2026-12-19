# Note dai documenti del progetto (rese generiche: niente nomi, server o gruppi reali)

## Active Directory / accesso (per Servizi IT, Installazione, Guida → Amministrazione → Accesso)
- Configurazione in Amministrazione → Accesso → Active Directory: dominio (UPN `nome@dominio`), server
  `ldaps://<domain-controller>:636` (porta 636 raggiungibile dal server di AURA), base di ricerca
  `DC=...,DC=...`, certificato della CA interna del dominio (spesso più di uno per i rinnovi: caricarli tutti;
  si leggono dall'AIA in AD, non usare il certificato di un altro server).
- L'accesso locale (utente `admin`) resta attivo come riserva. Al primo accesso un utente AD entra nel gruppo
  Visitatori; il gruppo lo assegna l'amministratore in Amministrazione → Utenti. I gruppi di AURA non vengono
  (oggi) dai gruppi AD: possibile evoluzione futura (gruppi AD → gruppi/ambiti di AURA).
- Keycloak come alternativa/identity provider (vedi codice `deploy/`, `.env.example`).

## Assistente specialistico (per Assistente AI, Guida → Atti → Assistente, Archivi → Argomenti/Server MCP)
- Argomenti: Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi (Codice, DM e RTV V.1-V.15), Energia,
  Impianti, Sicurezza sul lavoro, Sanità; normativa regionale (regione dell'ente, predefinita nelle
  impostazioni). Opzioni: solo fonti normative ufficiali vigenti / integra con RAG / integra con internet
  (motore web configurabile, domanda pseudonimizzata).
- Elenchi delle fonti distribuiti come pacchetti zip (Archivi → Pacchetti), aggiornati ogni notte da
  Normattiva; novità «da verificare»; un server di distribuzione controllato ogni notte, mai applicato da solo.
- Raccolta dai portali tematici (VVF, ministeri, regione…): AURA ricava gli estremi degli atti, li risolve su
  Normattiva (URN/ELI) e li classifica negli argomenti; gli atti si salvano in una cartella gestita da AURA
  (percorso `normativa`, predefinito NORMATIVA, in Amministrazione → Percorsi) con sottocartelle
  `NN_Argomento/Livello/AAAA-MM-GG_SIGLA_NUMERO_Titolo`, INDICE.csv, storico e abrogate, per funzionare anche
  con i siti offline e per il RAG.
- L'assistente specialistico è un server MCP (servizio `mcp-specialistica`, profilo `mcp`, solo nella rete
  Docker, `/healthz` `/ready`, chiave facoltativa), usato e configurato come quello di Normattiva; strumenti
  elenca_argomenti, elenca_regioni, cerca_fonti, fonti_argomento, testo_fonte, bandi_aperti. Se non
  risponde, l'assistente ripiega sul recupero interno con un avviso.
- Rete: il server di AURA deve uscire su Internet verso i portali normativi (elenco dei domini nelle
  istruzioni di aggiornamento: Normattiva, Gazzetta Ufficiale, vigilfuoco.it, ministeri, portali regionali,
  ISTAT, Agenzia delle Entrate…).
