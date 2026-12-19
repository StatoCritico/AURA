# Schema del database

File SQL da eseguire **in ordine**, una sola volta ciascuno, sul database MySQL 8.

| File | Contenuto |
|---|---|
| `0001_schema.sql` | tutte le tabelle, la tipologia di atto "Determinazione dirigenziale" e la riga dei dati dell'ente |
| `0002_proposte_performance.sql` | proposte sugli obiettivi della performance (iter di approvazione) |
| `0003_indicatori_performance.sql` | indicatori delle azioni e misure degli obiettivi della performance |
| `0004_password_amministratori.sql` | gli amministratori locali cambiano la password al prossimo accesso (minimo 16 caratteri) |
| `0005_assistente_lavori.sql` | azioni dell'assistente sui documenti (Riassumi, Confronta, Estrai) eseguite dal worker |
| `0006_azioni_da_mappatura.sql` | azioni degli obiettivi della performance copiate dalle attività della mappatura dei rischi; rieseguibile |
| `0007_strutture_coinvolte.sql` | strutture coinvolte nei processi e nelle attività della mappatura (oltre alla responsabile); rieseguibile |
| `0008_catalogo_mappatura.sql` | catalogo della mappatura (voci di attività, rischi e misure) e collegamento degli elementi; rieseguibile |
| `0009_radici_negli_obiettivi.sql` | azioni e misure degli obiettivi collegate alla loro voce del catalogo (radice); rieseguibile |
| `0010_messaggio_benvenuto.sql` | messaggio dell'amministratore nella pagina iniziale (Home); rieseguibile |
| `0011_motivazione_valutazione.sql` | motivazione della valutazione del rischio (anche proposta dall'IA); rieseguibile |
| `0012_catalogo_procedimenti.sql` | catalogo dei procedimenti (P.n) separato dai processi; l'attività può essere un procedimento; converte i procedimenti esistenti e toglie dai processi tipo, termine, norma e dati art. 35; rieseguibile |
| `0013_procedimento_adattato.sql` | adattamento del procedimento nell'attività (unità responsabile, uffici, termine); rieseguibile |
| `0014_procedimenti_standard.sql` | procedimenti standard dei pacchetti (codice PRC e pacchetto di provenienza); rieseguibile |
| `0015_strumenti_lavori.sql` | lavori degli strumenti (conversione di un PDF in documento modificabile) eseguiti dal worker; rieseguibile |
| `0020_gruppi_aura.sql` | AURA: gruppi di utenti (uno per utente), permessi sulle voci del menu, `users.gruppo_id`, `enti.oidc_json` (Keycloak); utenti esistenti in Admin o Visitatori; rieseguibile |
| `0021_percorsi_aura.sql` | AURA: sottocartelle dell'archivio CONTRATTI per funzione; rieseguibile |
| `0029_tabelle_dati_base.sql` | AURA: tabelle dei dati dell'ufficio tecnico per le **installazioni nuove** (ambiti, comuni, sedi, catasto, padiglioni, asset e vocabolari, tipi_contratto, operatori, rup, codici_appalti, classificazioni, contratti, contratti_storico, interventi, ruoli, tipi_ruolo, tabelle del vecchio servizio di documenti), come l'archivio in produzione prima della 0107 (schema del piano v8 + superficie scoperta, `sedi.da_reddito`, `contratti.classificazione_id`, `codice_appalti_id`, `data_avvio_procedura`; `rup`, `codici_appalti`, `tipi_ruolo` nate da NocoBase), con i 29 trigger della v8 (lo storico senza la tabella `users` di NocoBase); dati iniziali generici solo nelle tabelle create qui e vuote: tipi AQ, CA, AD, BG, 8 classificazioni, codici degli appalti D163-D36C, 11 tipi di ruolo; su un database che ha già le tabelle (installazione di produzione) non cambia nulla; MySQL 8.0.29 o successivo; rieseguibile |
| `0030_aura_patrimonio_extra.sql` | AURA Patrimonio: visure e dati di visura delle unità catastali (catasto_visure); sedi, padiglioni, catasto, ambiti e comuni sono le tabelle di NocoBase; rieseguibile |
| `0040_archivi_aggiornamenti.sql` | AURA, Archivi: fonti da aggiornare (predefinita Normattiva) e lavori di Archivi eseguiti dal worker; rieseguibile |
| `0041_censimento_mef.sql` | AURA, Archivi: righe del censimento MEF dell'ente, da confrontare con sedi e catasto di NocoBase; rieseguibile |
| `0050_aura_contratti_extra.sql` | AURA contratti: codici degli appalti (CCNN) con le voci iniziali, CCNN di ogni contratto di NocoBase (contratti_aura), ordini di lavoro; contratti, operatori, tipi, classificazioni e ruoli sono le tabelle di NocoBase; rieseguibile |
| `0060_fasi.sql` | AURA: fasi del contratto 01-99 = cartelle di fase delle regole v03 (01_Istruttoria … 99_Archivio); rieseguibile |
| `0061_atti_contratto_fase.sql` | AURA: atti (bozze) legati a contratto, fase e codice dei contratti, cartella di salvataggio; rieseguibile |
| `0062_fasi_v03.sql` | AURA: sostituisce l'elenco provvisorio delle fasi con le cartelle v03 (installazioni che avevano la prima 0060); rieseguibile |
| `0081_gruppi_permessi_predefiniti.sql` | AURA: permessi predefiniti dei gruppi diversi da Admin (Strumenti «Usa», Archivi e Amministrazione «Inattivo»); si applica una sola volta (registrata in `aura_migrazioni_una_volta`), rieseguibile senza effetti |
| `0082_riservatezza.sql` | AURA: modalità del controllo delle uscite verso l'esterno scelta da ogni ente (rigida, bilanciata, aperta); rieseguibile |
| `0083_registro_uscite.sql` | AURA: registro delle uscite verso destinazioni esterne, dei blocchi e delle conferme (mai il contenuto); rieseguibile |
| `0084_server_mcp_esterno.sql` | AURA: server MCP interni o esterni (predefinito esterno; interno normattiva-mcp nel suo contenitore); rieseguibile |
| `0087_mcp_chiavi.sql` | AURA, server MCP: chiavi personali per gli strumenti MCP (impronta SHA-256, prefisso, ultimo uso, revoca); rieseguibile |
| `0088_mcp_chiamate.sql` | AURA, server MCP: registro delle chiamate agli strumenti (utente, strumento, esito, durata; niente contenuto) e voce «AURA (questo server)» in Archivi → Server MCP; rieseguibile |
| `0089_avvisi_normativi.sql` | AURA, monitoraggio normativo: nuovi testi degli articoli trovati da normattiva-sync (testo precedente e nuovo), avvisi a chi cita l'articolo negli atti (autore e RUP), preferenza per utente «ricevi avvisi normativi»; rieseguibile |
| `0090_temi_sorvegliati.sql` | AURA, monitoraggio normativo: temi sorvegliati (articoli e atti collegati per URN, parole chiave), iscritti e novità classificate «materiale»/«non materiale»; nessun tema predefinito; rieseguibile |
| `0092_riservatezza_pseudonimi.sql` | AURA: pseudonimizzazione dei testi inviati al modello esterno attivabile per ente (`riservatezza_enti.pseudonimi`, vuoto = predefinita) e modalità facoltativa; nessuna tabella nuova; rieseguibile |
| `0093_rup_anagrafica.sql` | AURA: anagrafica dei RUP per gli atti (`rup_anagrafica`, collegata a `rup.id` senza alterare la tabella `rup`: nome e cognome, forma maschile/femminile, luogo e data di nascita e codice fiscale **cifrati**, unità operativa, origine dell'importazione da Word) e impostazioni dell'importazione per ente (`rup_impostazioni`: modello dell'e-mail); rieseguibile |
| `0095_webhook.sql` | AURA: Archivi → Webhook (`webhook`: webhook in uscita, per ora Bitrix24, con l'indirizzo **cifrato** e mostrato mascherato, mappatura dei campi, giro automatico e notturno; `webhook_giri`: registro dei giri di sincronizzazione dei RUP da AURA a Bitrix24, anteprima o applica, con conteggi ed errori); rieseguibile |
| `0107_contratti_accordi_quadro_v9.sql` | AURA, Contratti: struttura della v9 dell'archivio (accordi quadro, D108) nel database di AURA, mai eseguita in produzione (la v9 del piano era per il database `nocobase`): `contratti.codice` a 10 caratteri con la stessa collazione, formato con AQNN e AQNNCANN, colonna `esecutrice_id`; i trigger del codice li sostituisce la 0109; senza la tabella `contratti` non fa nulla; rieseguibile |
| `0108_fasi_v06.sql` | AURA, Atti: fasi dei contratti v06 (`progettazione/fasi/fasi_contratti_v06.xlsx`) al posto delle v04: le 39 righe v04 diventano le v06 corrispondenti sulla stessa riga (gli atti seguono), 13 fasi nuove (52 in tutto), colonne `parole_chiave`, `bitrix_lavori`, `bitrix_servizi`; righe estranee su un codice v06 spostate a un codice K0-T9 e disattivate; modelli di atto con `classificazione.fasi` convertiti; rieseguibile |
| `0109_contratti_global_gare.sql` | AURA, Contratti (decisione dell'utente del 18/12/2026: AURA unica interfaccia dell'archivio, le sue migrazioni possono cambiare vincoli, trigger e righe delle tabelle dei dati): tipo di contratto **GS «Global service»** se manca; formato del codice con **GSNN** (global service, numerati come gli AQ) e **AAGNN** (gare, es. 27G01, progressivo per anno tra le gare); `trg_contratti_codice_ins` e `trg_contratti_codice_upd` aggiornati (struttura della v9); senza la tabella `contratti` (CI, installazione nuova) i trigger si provano su una tabella provvisoria poi cancellata; rieseguibile |
| `0110_contratti_codice_unico.sql` | AURA, Contratti: indici unici `uq_contratti_codice` e `uq_contratti_progressivo` (anno, categoria, progressivo) dello schema del piano, che mancavano in produzione (un GS04 scritto a mano era entrato due volte); con codici o progressivi doppi li elenca e si ferma senza cambiare nulla; senza la tabella `contratti` non fa nulla; rieseguibile |
| `0111_identifica.sql` | AURA, Patrimonio → Identifica: tabella `catasto_mappa` con le particelle scelte o tolte sulla mappa per una sede (riferimento nazionale AdE con il codice Belfiore, foglio, numero, stato `inclusa`/`esclusa`, geometria GeoJSON letta dal WFS, uuid delle righe della tabella `catasto` create, chi e quando); il contorno della sede sulla mappa si disegna da qui; tabella `tetti_scelti` con i tetti disegnati dagli utenti nella vista Modello (archivio e id del corpo di EuGEnio, forma, inclinazione); tabelle nuove; rieseguibili |
| `0113_visure_sister.sql` | AURA, Patrimonio → Visure (19/12/2026, `progettazione/aura_visure_sister.md`): tabelle `visure_lavori` (lavori di scarico del servizio `visure-sister` con accesso assistito SPID/CIE: utente, canale `sister`/`personale`, sessione e lavoro del servizio, stato, richiesta JSON con gli elementi, contatori ok / non disponibili / errori, `concluso_il` a file copiati) e `visure_documenti` (un esito per elemento e documento, file nella cartella `visure` di Amministrazione → Percorsi con percorso relativo unico per ente, impronta, dimensione; `sede_id` NULL per `_prove`); la tabella `visure` di 0030 resta per «Allinea dati»; tabelle nuove; rieseguibile |
| `0118_ente_territorio.sql` | AURA, versione generale: profilo dell'ente con `enti.codice_fiscale` (predefinito negli import MEF e ANAC), `enti.territorio` (nome breve del territorio, pulsante della mappa del Patrimonio) e `enti.mappa_riquadro_json` (vista d'apertura della mappa), al posto dei valori scritti nel codice per il primo ente. Colonne facoltative, si può rilanciare |
| `0119_ricerca_searxng.sql` | AURA, Archivi → Ricerca web con SearXNG (20/12/2026): `spec_impostazioni.ricerca_indirizzo` (indirizzo del server SearXNG, es. `http://searxng:8080`, impostato solo dall'amministratore dell'ente) e `ricerca_searxng_chiave_cifrata` (chiave facoltativa, cifrata con `CHIAVE_CIFRATURA`); il motore si sceglie con `ricerca_provider = 'searxng'`. Colonne facoltative, si può rilanciare |
| `0096_specialistica.sql` | AURA: assistente specialistico per argomenti (`spec_argomenti`, `spec_fonti` con origine pacchetto/manuale/notturno e cancellazione logica `valido_al`, `spec_passaggi` = indice locale per articolo e comma con radici per BM25 e vettore facoltativo, `spec_aggiornamenti` = giri notturni e «Aggiorna ora», `spec_impostazioni` = server di distribuzione degli elenchi e ricerca web con la chiave **cifrata**); permessi delle schede Archivi → Argomenti e Ricerca web (Admin «Usa», gli altri «Inattivo», solo righe mancanti); rieseguibile |
| `0097_specialistica_regioni.sql` | AURA: normativa regionale dell'assistente specialistico (`spec_regioni` = regioni e province autonome dal pacchetto con i siti ufficiali, `spec_elenchi_regionali` = elenchi regionali degli argomenti come importati; `spec_fonti` + `ambito` nazionale/ue/regionale e `regione` ('' per le non regionali), unicità (argomento, regione, chiave) al posto di (argomento, chiave), campi dei bandi `scadenza`, `apertura`, `destinatari`, `stato_bando`, `programma`, `dotazione`; `spec_impostazioni.regione` predefinita `emilia_romagna`); rieseguibile |
| `0100_versioni_documento.sql` | AURA R2 (MikeOSS): cronologia delle versioni dei documenti degli atti e dei verbali (`versioni_documento`: impronta SHA-256 dei byte e del contenuto, formati prodotti, copia conservata, autore, origine; nuova versione solo se il contenuto cambia; copia eliminata dopo `AURA_VERSIONI_ANNI`, 10); rieseguibile |
| `0101_testi_documenti.sql` | AURA A2 (MikeOSS): testi dei documenti della cartella CONTRATTI e degli atti per la ricerca (`testi_documenti`, stato dell'indicizzazione e pagine; FULLTEXT ngram solo su MySQL); rieseguibile |
| `0102_strumenti_mcp.sql` | AURA A5 (MikeOSS): strumenti dei server MCP con classificazione lettura/scrittura (`strumenti_mcp`) e richieste di scrittura da approvare (`richieste_scrittura_mcp`); rieseguibile |
| `0103_secondo_fattore.sql` | AURA S1 (MikeOSS): secondo fattore TOTP degli amministratori (`secondo_fattore`: segreto **cifrato**, impronte dei codici di recupero monouso); `users` non cambia; rieseguibile |
| `0104_registro_ia.sql` | AURA S2 (MikeOSS): registro delle attività svolte con l'IA (`registro_ia`, solo metadati, mai i testi; `registro_ia_enti`: giorni di conservazione, predefiniti 90); rieseguibile |
| `0112_server_mcp_specialistica.sql` | AURA: voce «Assistente specialistico» in Archivi → Server MCP per il servizio `mcp-specialistica` (interno; chiave facoltativa); solo INSERT IGNORE, rieseguibile |
| `0114_ordini_lavoro_unici.sql` | AURA (19/12/2026): colonne nuove di `ordini_lavoro` (categoria, classificazione, RUP, codice dell'intervento di prima, `intervento_id` unico per ente, `bitrix_id`) e `bozze.ordine_id` (atti contabili per OdL); rieseguibile, 8 righe OK |
| `0115_interventi_in_ordini_lavoro.sql` | AURA (19/12/2026): gli interventi diventano ordini di lavoro (collegati all'OdL esistente o OdL nuovo col primo numero libero; non i servizi professionali, i chiusi e quelli senza contratto); la tabella `interventi` resta in sola lettura; ente `ausl` (`SET @aura_0115_ente`); rieseguibile, righe di controllo |
| `0116_assistenti_rup.sql` | AURA (19/12/2026): `contratti.assistente_rup_email` e `assistente_rup_conferma` (collazione di `rup_email`) e indice; rieseguibile |
| `0117_siseps.sql` | AURA (19/12/2026): tabelle `siseps_*` (impostazioni, versioni, strutture, abbinamenti alle sedi, posti letto, degenze) e voce «Dati ospedalieri SISEPS» in Archivi → Server MCP (servizio `mcp-siseps`, interno, INSERT IGNORE) per il server MCP dei dati ospedalieri; rieseguibile |

**Tabelle dei dati dell'ufficio tecnico (già «tabelle di NocoBase»).** Ambiti, comuni, sedi, catasto,
padiglioni, tipi_contratto, operatori, contratti, classificazioni, ruoli, interventi, rup, codici_appalti,
tipi_ruolo… Fino al 29/11/2026 stavano nel database `nocobase` di produzione, create dallo «schema del piano»
(`01_struttura.sql` e migrazioni v6-v8, fuori da questa cartella); con la fusione del 29/11 sono passate nel
database di AURA (`deploy/datitec/fusione`). Dal 18/12/2026 (decisione dell'utente) NocoBase non si usa più e AURA è
l'unica interfaccia del suo database: le migrazioni di AURA possono crearle e cambiarne vincoli, trigger e righe, in
modo prudente e rieseguibile. **`0029_tabelle_dati_base.sql` le crea nelle installazioni nuove** (struttura
dell'archivio prima della 0107; poi 0107, 0109 e 0110 fanno il resto come in produzione); in produzione, dove ci sono
già, non cambia nulla. Le migrazioni si fermano se vengono eseguite per errore sul vecchio database `nocobase`.
Compatibilità dello schema con i modelli (`common/nocobase/modelli.py`):
`deploy/manutenzione/verifica_schema_nocobase.py --url <database di AURA>`. Le installazioni di prova che
avevano eseguito le vecchie 0030-0032 e 0050-0052 (tabelle parallele con altre colonne, ora tolte) devono
cancellarle a mano prima delle nuove (progettazione/aura_nocobase.md, "Passaggio").

Nuova installazione: MySQL (8.0.29 o successivo: `mysql:8.0` va bene) li esegue da solo, in ordine
alfabetico, al primo avvio con il volume vuoto (in Kubernetes: ConfigMap `mysql-schema` generata in
`kustomization.yaml` e montata in `mysql.yaml`; in docker compose: la cartella montata in
`/docker-entrypoint-initdb.d`). Così nascono anche le tabelle dei dati dell'ufficio tecnico (0029), vuote
tranne i vocabolari generici; poi si crea l'ente con `python deploy/enti.py crea ...` e si inseriscono
ambiti, comuni e sedi da Patrimonio (o con le importazioni). Ogni nuovo file va aggiunto anche a
`configMapGenerator` in `kustomization.yaml`. Aggiornamento: eseguire solo quelli non ancora applicati. Le modifiche
allo schema vanno in nuovi file (`0002_...sql`), riportate nei modelli ORM
(`common/models.py`); i file già distribuiti non vanno modificati né cancellati.

Il database nasce senza modelli di atto, specificità e checklist: si caricano con il
pacchetto standard (vedi il README principale, "Modelli di atto").
