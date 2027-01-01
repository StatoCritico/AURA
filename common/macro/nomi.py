"""Come si chiamano per l'utente le operazioni. NOMI: quelle di classe `conferma` (è la frase della finestra di conferma, quindi dice che cosa
succede) e le altre scritture la cui rotta ha una descrizione da programmatore. SE_SCRIVE: le operazioni libere che con `conferma`, `forza` o un
campo delicato scrivono davvero e chiedono conferma; senza sono un'anteprima. Un'operazione senza frase usa il nome o la descrizione della rotta."""

NOMI: dict[str, str] = dict(riga.split(" ", 1) for riga in """
accesso_atti.elimina Elimina la richiesta di accesso con le sue bozze e copie oscurate
accesso_atti.elimina_lettera Elimina la bozza di una lettera di accesso agli atti
accesso_atti.togli_controinteressato Toglie un controinteressato dalla richiesta di accesso
accesso_atti.togli_documento Toglie un documento dalla richiesta di accesso (l'originale resta)
acdat.annulla_operazione Annulla un'operazione con l'ACDat
acdat.azione_documento Cambia che cosa fare di un documento dell'ACDat
acdat.conferma_invio Invia all'ACDat esterno ciò che era nell'anteprima
acdat.elimina_collegamento Elimina il collegamento con l'ACDat, con i suoi segreti
acdat.elimina_progetto Toglie l'associazione con il progetto dell'ACDat
acdat.risolvi_conflitto Risolve il conflitto di una segnalazione con l'ACDat
affitti.applica_istat Applica l'aggiornamento ISTAT ai contratti di affitto scelti
affitti.crea_rate Crea le rate mancanti dell'anno
anac.salva_impostazioni Salva le impostazioni di ANAC
anticorruzione.aggiorna_metodologia Cambia la metodologia e ricalcola le valutazioni del rischio
anticorruzione.aggiorna_pubblicazione Accende o spegne le pagine pubbliche della mappatura e dei procedimenti
anticorruzione.crea_proposta Invia una proposta al responsabile anticorruzione
anticorruzione.ripristina_metodologia Torna alla metodologia standard
anticorruzione.ritira_proposta Ritira la proposta
archivi.carica_mef Carica il censimento del MEF (le righe dello stesso anno si sostituiscono)
archivi.monitor_elimina Elimina una pagina sorvegliata
archivi.scarica_mef Scarica il censimento dal sito del MEF (le righe dello stesso anno si sostituiscono)
atti.conferma_fasi Rende definitive tutte le fasi
bim.annulla_caricamento Annulla il caricamento
bim.elimina_modello Elimina il modello BIM (i file restano nell'archivio)
bim.elimina_bim_ricerche Elimina una ricerca salvata
bim.elimina_bim_viste Elimina una vista salvata
bim.salva_posizione Cambia la posizione dei modelli aperti insieme, per tutti gli utenti
bim.togli_posizione Toglie la posizione salvata dei modelli: torna quella automatica
bim_automazioni.elimina_automazione Elimina l'automazione dei controlli BIM
bim_automazioni.elimina_ids Elimina le regole IDS (le verifiche già fatte restano)
bim_automazioni.esegui_adesso Esegue adesso l'automazione sui modelli, con i suoi avvisi e le sue segnalazioni
bim_automazioni.modifica_automazione Cambia l'automazione: se è attiva i controlli nuovi partono da soli
bim_automazioni.nuova_automazione Crea un'automazione che controlla da sola le versioni nuove dei modelli
bim_codici.importa_elenco Sostituisce l'elenco dei codici con quello del file
bim_codici.salva_codici Cambia i formati e le regole dei codici degli impianti
bim_codici.togli_elenco Toglie l'elenco dei codici
bim_coordinamento.elimina_gruppo Elimina il gruppo di elementi
bim_coordinamento.elimina_matrice Elimina la matrice delle interferenze
bim_correzioni.conferma Scrive l'IFC corretto e crea una versione nuova del modello
bim_correzioni.elimina Elimina la correzione (la versione già creata resta)
bim_flussi.togli_documento Toglie il collegamento del documento dalla segnalazione (il file resta)
bim_lenti.elimina_lente Elimina la lente dei colori
bim_nuvole.elimina Elimina il rilievo (si può ripristinare finché non si libera lo spazio)
bim_nuvole.libera Toglie per sempre i file del rilievo
bim_nuvole.salva_limiti Cambia i limiti dei rilievi
bim_piante.elimina Elimina la pianta DXF (il file resta nell'archivio)
bim_tavole.aggiorna_modelli Porta tutte le tavole della serie all'ultima versione dei modelli
bim_tavole.annulla_stampa Annulla la stampa e toglie i suoi file
bim_tavole.elimina_cartiglio Elimina il cartiglio (le tavole che lo usano lo tengono)
bim_tavole.elimina_serie Elimina la serie con le sue tavole (le revisioni emesse restano nell'archivio)
bim_tavole.elimina_tavola Elimina la tavola (le revisioni emesse restano)
bim_tavole.emetti Emette la revisione delle tavole: dopo non si cambia più
bim.rettifica_pagina Crea la rettifica di una pagina chiusa del giornale dei lavori
bim.salva_configurazione Salva la configurazione del BIM
bim_automazioni.esegui_ids Avvia i controlli IDS sui modelli
bim_automazioni.nuova_versione_ids Aggiunge una versione all'IDS
bim_automazioni.nuovo_ids Archivia l'IDS
bim_automazioni.segui Cambia gli avvisi che ricevi dall'automazione
bim_codici.controlla_codici Controlla i codici nei modelli della sede
bim_codici.leggi_elenco Legge il foglio del gestionale
bim_coordinamento.controlla_matrice Avvia i controlli delle coppie della matrice
bim_coordinamento.nuova_matrice Crea la matrice delle interferenze
bim_coordinamento.nuovo_gruppo Crea il gruppo di elementi
bim_correzioni.da_codici Prepara la correzione dei codici in Excel
bim_correzioni.nuova Prepara la correzione dei dati in Excel
bim_correzioni.ricarica Legge l'Excel compilato e dice che cosa cambia
bim_correzioni.riprova Riprova la correzione non riuscita
bim_flussi.chiedi_confronto Confronta la versione con la precedente
bim_flussi.nota_versione Scrive la nota della versione
bim_flussi.nuovo_documento Collega un documento alla segnalazione
bim_nuvole.nuova Aggiunge il rilievo
bim_nuvole.riprepara Prepara di nuovo il rilievo
bim_nuvole.ripristina Recupera il rilievo eliminato
bim_piante.modifica Modifica i dati della pianta DXF
bim_piante.nuova Aggiunge la pianta DXF
bim_piante.posizione Posiziona la pianta DXF
bim_piante.rileggi Legge di nuovo la pianta DXF
bim_tavole.componi Unisce i PDF delle tavole
bim_tavole.duplica_serie Copia la serie di tavole
bim_tavole.modifica_serie Modifica la serie di tavole
bim_tavole.nuova_serie Crea la serie di tavole
bim_tavole.nuova_stampa Prepara la stampa
bim_tavole.nuova_tavola Crea la tavola
bim_tavole.nuovo_cartiglio Crea il cartiglio
bim_flussi.commento_email Prepara l'e-mail da un proprio commento
bim_ontologia.elimina_classi Elimina le classi openBIM importate
bim_ontologia.importa_classi Importa le classi openBIM
bozze.elimina Elimina la bozza dell'atto
catalogo.elimina_voce Elimina una voce del catalogo
catalogo.unisci_voce Unisce una voce del catalogo a un'altra: i suoi elementi passano all'altra
ccnl.importa Sostituisce l'elenco dei CCNL con i file del CNEL
checklists.disattiva Disattiva la checklist
checklists.nuova_versione Crea una versione nuova della checklist e disattiva le precedenti
contabilita_collegamento.scrivi_mappatura Sostituisce la mappatura del gestionale contabile
contabilita_collegamento.wsdl Rilegge le funzioni del gestionale contabile
contabilita_computi.elimina_bozza Elimina il computo in preparazione
contabilita_computi.abbina_elenco Cerca nel prezzario le voci delle lavorazioni del foglio
contabilita_computi.archivia_bozza Mette il computo fra i file del contratto
contabilita_computi.elimina_bozza Elimina il computo in preparazione
contabilita_computi.nuova_bozza Crea il computo in preparazione
contabilita_computi.salva_bozza Salva le voci del computo
contabilita_computi.scomponi Ricava le lavorazioni dalla descrizione (modello di IA interno)
contabilita_computi.elimina_sal Elimina il SAL
contabilita_fatture.aggiungi_pagamento Annota un mandato di pagamento sulla fattura
contabilita_fatture.elimina_fattura Toglie la fattura dagli elenchi e dai conti
contabilita_fatture.elimina_quadro Elimina una versione del quadro economico
contabilita_fatture.rendi_vigente Rende vigente questa versione del quadro economico
contabilita_fatture.riabbina_tutte Cerca di nuovo il contratto di tutte le fatture senza contratto
contabilita_fatture.scrivi_impostazioni Cambia termine di pagamento e tolleranza delle fatture
contabilita_fatture.togli_collegato Toglie un incarico dal quadro economico
contabilita_fatture.togli_pagamento Toglie un pagamento dalla fattura
contabilita_firmati.carica Aggiunge il documento firmato
contabilita_firmati.elimina Elimina il documento firmato
contabilita_fonti.ignora Ignora questa edizione del prezzario
contabilita_liquidazione.annulla_lotto Annulla il lotto di fatture
contabilita_liquidazione.carica_firmato Aggiunge il documento firmato alla fattura
contabilita_liquidazione.chiudi_lotto Toglie il lotto finito dall'elenco
contabilita_liquidazione.conferma_contratti Conferma i contratti abbinati alle fatture
contabilita_liquidazione.firmati Aggiunge i documenti firmati alle fatture
contabilita_liquidazione.rimanda Rimanda indietro le fatture con un motivo
contabilita_liquidazione.salva_impostazioni Salva le impostazioni della liquidazione
contabilita_liquidazione.salva_nel_contratto Salva i documenti delle fatture nelle cartelle dei contratti
contabilita_liquidazione.trasmetti Trasmette le fatture per e-mail
contabilita_prezzari.elimina Toglie il prezzario dagli elenchi
contabilita_revisione.elimina Elimina la revisione dei prezzi
contratti.conferma_import_rup Scrive nell'anagrafica i RUP importati
contratti.elimina_cig Chiude il CIG e lo segna annullato
contratti.elimina_contratto Chiude il contratto: non compare più fra quelli validi
contratti.elimina_operatore Chiude l'operatore economico: non compare più fra quelli validi
contratti.elimina_ordine Elimina l'ordine di lavoro
contratti.elimina_ruolo Toglie una persona dal suo ruolo nel contratto
contratti.elimina_rup Elimina un RUP
contratti.elimina_voce Elimina una voce della tabella
contratti.importa_operatori Confronta il foglio con gli operatori di AURA
contratti.salva_impostazioni_import_rup Salva le impostazioni dell'importazione dei RUP
contratti.scollega_cup_contratto Toglie il CUP dal contratto
contratti.unisci_rup Unisce due RUP: ne resta uno solo
contratti_proposte.assegna_proposta Assegna l'affidamento a un collega
contratti_proposte.crea_contratto Crea il contratto dall'affidamento
contratti_proposte.elimina_proposta Elimina la bozza dell'affidamento, con gli allegati
contratti_proposte.imposta_sigla Cambia la sigla di un utente per i contratti
contratti_proposte.invia_proposta Invia l'affidamento agli Amministrativi, con le e-mail
contratti_proposte.prendi_proposta Prende in carico l'affidamento a tuo nome
cpv.importa Sostituisce il vocabolario CPV con il file
editor.disattiva Disattiva il modello: non si usa più per gli atti nuovi
editor.gestisci_proposta Decide su una proposta di modifica del modello
editor.pubblica Pubblica la bozza: diventa la versione in uso
editor.riattiva Rimette in uso l'ultima versione
editor.sblocca Prende in carico la bozza di un altro utente
editor.scarta_bozza Scarta la bozza del modello
cruscotto.salva_soglie Cambia le soglie dei semafori del cruscotto, per tutti
esecuzione_verbali.registra Registra il verbale: da qui conta nei termini e non si modifica più
esecuzione_verbali.annulla Annulla un verbale registrato
esecuzione_verbali.elimina Elimina la bozza di un verbale (i file già in cartella restano)
esecuzione_verbali.riporta Scrive le date dei verbali nella scheda CRE e collaudo
esecuzione_verbali.ripristina_testo Torna al testo di partenza di AURA per questo tipo di verbale
esecuzione_verbali.salva_testo Cambia il testo di partenza di questo tipo di verbale per tutto l'ente
esecuzione_verbali.scrivi_durata Scrive nel contratto la durata in giorni
energia_collegamenti.impostazioni_scrivi Cambia le fonti che prevalgono per i dati di energia
energia_impianti.cancella_geometria Toglie il disegno dell'impianto dalla mappa
energia_portali.lavori_crea Avvia lo scarico delle curve dal portale del distributore
energia_portali.lavori_ferma Ferma lo scarico dal portale
energia_portali.lavori_riprendi Riprende lo scarico dal portale
ente.aggiorna_profilo Cambia il profilo dell'ente
ente.carica_logo Cambia il logo dell'ente
ente.elimina_logo Elimina il logo dell'ente
ente.elimina_posta Elimina la configurazione della posta: le notifiche non partono più
ente.elimina_rag Elimina il collegamento al RAG
ente.elimina_struttura Elimina la struttura organizzativa
ente.importa_strutture Confronta il foglio con le strutture di AURA
ente.prova_posta Invia un'e-mail di prova
finanziamenti.assegna_fonte Sceglie il finanziamento delle fatture indicate
finanziamenti.importa_antincendio Crea i finanziamenti scelti da Prev. incendi, con le quote dei contratti
incentivi.aggiungi_proposte Aggiunge al gruppo di lavoro le persone proposte
incentivi.crea_fondi Crea il fondo incentivi dei contratti scelti
incentivi.crea_prospetto Prepara il prospetto di liquidazione degli incentivi scelti
incentivi.valori_di_prova Scrive le regole di prova degli incentivi, da sostituire con il regolamento
gruppi.aggiorna_percorsi Cambia le cartelle dell'archivio
gruppi.crea_cartelle Crea nell'archivio le cartelle che mancano
gruppi.imposta_email_destinatari Cambia chi riceve questo tipo di e-mail
gruppi.sposta_in_struttura Sposta un utente in un'altra struttura
manutenzione.togli Toglie il documento dalla riga
modelli.aggiorna_dati_ente Cambia i dati dell'ente per gli atti
modelli.carica_carta Sostituisce la carta intestata
modelli.elimina_carta Elimina la carta intestata
monitoraggio.tema_disiscriviti Toglie la tua iscrizione al tema
monitoraggio.tema_elimina Elimina il tema sorvegliato
norme_manuali.correggi_testo Corregge il testo di una norma scritta a mano (se è già confermato, cambia quello usato negli atti)
norme_manuali.elimina Elimina la norma, con i suoi testi
norme_manuali.elimina_testo Elimina un testo della norma
pacchetti.annulla Annulla il pacchetto caricato
pacchetti.importa_pacchetto Importa il pacchetto: cambia modelli, specificità e checklist
patrimonio.allinea_conferma Aggiorna il catasto con le differenze scelte
patrimonio.identifica_conferma Esegue le operazioni scelte su sedi e catasto
patrimonio.mappa_tetti_importa Importa i tetti dal file
patrimonio.mappa_tetti_togli Toglie il tetto scelto: torna la stima
patrimonio.visure_scarica Richiede le visure delle sedi scelte
patrimonio_catasto.catasto_popola Aggiunge al catasto le unità dell'ultimo elenco dell'ente
patrimonio_catasto.identifica_chiedi_documento Chiede la planimetria o la mappa al portale dell'Agenzia
patrimonio_catasto.identifica_dissocia Stacca le unità catastali dalla sede
patrimonio_catasto.visure_catasto_ente Avvia lo scarico di planimetrie e mappe di tutto l'ente
patrimonio_visure.lavori_crea Avvia lo scarico delle visure delle sedi scelte
patrimonio_visure.lavori_crea_elenco_ente Avvia lo scarico dell'elenco degli immobili dell'ente
patrimonio_visure.lavori_crea_personale Avvia lo scarico degli immobili dalla tua consultazione personale
patrimonio_visure.lavori_ferma Ferma lo scarico delle visure
performance.aggiorna_piao Cambia titolo, atto o stato del PIAO
performance.elimina_obiettivo Elimina l'obiettivo, con le sue azioni e misure
performance.elimina_piao Elimina il PIAO
performance.invia_proposta Invia la proposta all'approvatore
performance.ritira_proposta Ritira la proposta inviata
performance.salva_obiettivi_importati Crea gli obiettivi importati
performance.scarta_proposta Scarta la proposta
procedimento.scollega Toglie un collegamento dal procedimento
procedimento.togli_voce Toglie una voce economica dal procedimento
procedimento_prezzi.elimina Elimina l'adeguamento dei prezzi
redazione.archivia Salva la relazione nella cartella della fase del contratto
redazione.crea_atto Crea la bozza di un atto dalla relazione
redazione.elimina Toglie la relazione dall'elenco (i file archiviati restano)
redazione.ripristina Torna a una versione precedente della relazione
ricerche.gestisci_gruppo Segna gestite tutte le ricerche del gruppo
scadenzario.chiudi Chiude la scadenza scritta a mano
scadenzario.salva_impostazioni Accende o spegne l'e-mail unica del lunedì e i solleciti, per tutti
siseps.conferma Conferma o cambia l'abbinamento della struttura SISEPS
siseps.salva_impostazioni Salva le impostazioni SISEPS
siseps.togli Toglie l'abbinamento della struttura SISEPS
specialistica.applica_server Scarica e importa l'elenco delle fonti dal server
specialistica.imposta_impostazioni Cambia le impostazioni dell'assistente specialistico
specialistica.imposta_server Cambia il server degli elenchi dell'assistente specialistico
specialistica.togli_fonte Toglie una fonte dall'argomento
strumenti.elimina_conversione Elimina la conversione e i suoi file
strumenti_mcp.aggiorna Rilegge gli strumenti del server MCP
trasparenza.aggiorna_pubblicazione_procedimenti Accende o spegne la pagina pubblica dei procedimenti
trasparenza.elimina_lavoro Toglie il lavoro dall'elenco
esecuzione_materiali.elimina_documento Toglie il documento del materiale (il file resta nella cartella)
esecuzione_materiali.elimina_materiale Toglie il materiale dal registro
esecuzione_materiali.modifica_documento Corregge i dati di un documento
esecuzione_materiali.modifica_materiale Modifica il materiale o scrive la decisione sull'accettazione
esecuzione_materiali.scegli_edizione Fissa l'edizione dei CAM del contratto
esecuzione_materiali.verifica_criterio Scrive l'esito di un criterio CAM
esecuzione_sicurezza.elimina_documento Toglie il documento del cantiere (il file resta nella cartella)
esecuzione_sicurezza.elimina_impresa Toglie l'impresa dal cantiere
esecuzione_sicurezza.modifica_documento Corregge un documento o scrive la verifica del POS
trasparenza.elimina_procedimento Elimina il procedimento
trasparenza_sito.escludi Esclude il contratto dal confronto con il sito
trasparenza_sito.riammetti Rimette il contratto nel confronto con il sito
versioni.cancella Cancella la copia di una versione del documento
versioni.ripristina Ripristina una versione precedente del documento al posto di quella di oggi
webhook.elimina Elimina il webhook
""".strip().splitlines())  # fmt: skip

NOMI |= dict(riga.split(" ", 1) for riga in """
acdat.allinea Aggiorna segnalazioni e documenti dall'ACDat (solo in entrata)
acdat.anteprima_documenti Prepara l'anteprima dei documenti da mandare all'ACDat
acdat.anteprima_segnalazioni Prepara l'anteprima delle segnalazioni da mandare all'ACDat
acdat.verifica_collegamento Prova il collegamento con l'ACDat
accesso_atti.cerca_dati Propone i dati personali da coprire in una pagina
accesso_atti.crea Registra una richiesta di accesso agli atti
accesso_atti.crea_lettere Prepara la bozza della lettera, senza inviarla
accesso_atti.inizia_oscuramento Legge le pagine del documento da oscurare
accesso_atti.modifica Salva i dati della richiesta di accesso
accesso_atti.modifica_lettera Corregge la bozza della lettera
affitti.aggiorna_foi Chiede l'aggiornamento dell'indice FOI
subappalti.crea_lettera Prepara la bozza di integrazione, autorizzazione o diniego del subappalto
subappalti.segna_documento Segna un documento ricevuto per il subappalto
affitti.crea_documento Crea il documento dal modello, con i dati già compilati
affitti.scegli_intestazione Sceglie la struttura che intesta i documenti degli affitti
anac.aggiorna_ora Aggiorna adesso i dati dell'ANAC
anticorruzione.esporta_elenco Prepara il foglio con l'elenco della mappatura
anticorruzione.importa_procedimenti Avvia la lettura dei procedimenti
archivi.aggiorna_ora Avvia l'aggiornamento della fonte
archivi.monitor_aggiungi Aggiunge una pagina sorvegliata
archivi.monitor_controlla_ora Chiede il controllo della pagina sorvegliata
archivi.monitor_modifica Modifica una pagina sorvegliata
archivi.popola_anteprima Confronta i dati scaricati con quelli di AURA
archivi.popola_catasto Confronta le unità del censimento con il catasto di AURA
archivi.popola_scarica Avvia lo scaricamento dalla fonte
archivi.popola_sedi Confronta le sedi del censimento con quelle di AURA
bim.commenta Scrive un commento alla segnalazione
bim.esplora Cerca gli elementi nel modello
bim.importa_bcf Importa le segnalazioni da un file BCF
bim.nuova_bim_ricerche Salva la ricerca
bim.nuova_pagina Crea la pagina del giornale dei lavori
bim.nuova_verifica Avvia la verifica del modello
bim.nuova_versione Aggiunge una versione al modello
bim.nuovo_allegato Allega un file alla pagina del giornale
bim.riconverti Prepara di nuovo la versione per la visualizzazione
bim.segnala_esiti Crea una segnalazione per ogni esito scelto
bim.stato_esito Cambia lo stato di un esito della verifica
bim_automazioni.modifica_ids Modifica titolo e note delle regole IDS
bim_codici.prova_codice Prova un codice con i formati dell'ente
bim_coordinamento.anteprima_gruppo Conta gli elementi del gruppo, senza salvare
bim_coordinamento.modifica_gruppo Modifica il gruppo di elementi
bim_coordinamento.modifica_matrice Modifica la matrice delle interferenze
bim_coordinamento.ricontrolla_esiti Ricontrolla gli esiti scelti sulle ultime versioni
bim_coordinamento.ricontrolla_segnalazione Ricontrolla la segnalazione sulle ultime versioni
bim_coordinamento.stato_esiti Cambia lo stato di più esiti della verifica
bim_flussi.salva_preferenze Salva le tue preferenze degli avvisi BIM
bim_lenti.modifica_lente Modifica la lente dei colori
bim_lenti.nuova_lente Crea la lente dei colori
bim_nuvole.allineamento Allinea il rilievo al modello
bim_nuvole.modifica Modifica i dati del rilievo
bim_tavole.duplica_tavola Duplica la tavola
bim_tavole.modifica_cartiglio Modifica il cartiglio
bim_tavole.modifica_tavola Modifica la tavola
bim_tavole.ordina_serie Cambia l'ordine delle tavole
bim_ontologia.controlla Controlla il modello con le classi dell'ente
bim_ontologia.importa Confronta l'ontologia del file con quella dell'ente
bozze.aggiorna Salva le risposte dell'atto
bozze.archivia Salva il documento nella cartella dell'atto
bozze.colloca Cambia contratto, fase o cartella dell'atto
bozze.crea Crea la bozza dell'atto
catalogo.crea_voce Aggiunge una voce al catalogo della mappatura
catalogo.modifica_voce Modifica una voce del catalogo della mappatura
ccnl.aggiorna Aggiorna adesso l'elenco dei contratti collettivi
checklists.crea Crea la checklist
contabilita_collegamento.prova Prova il collegamento con il gestionale
contabilita_collegamento.sincronizza Legge dal gestionale che cosa cambierebbe
contabilita_computi.abbina_elenco Cerca nel prezzario le voci delle lavorazioni del foglio, senza salvare
contabilita_computi.archivia_bozza Salva il computo in preparazione fra i file del contratto
contabilita_computi.nuova_bozza Crea un computo in preparazione
contabilita_computi.planimetria Misura la pianta in DXF, senza salvare
contabilita_computi.salva_bozza Salva le voci del computo in preparazione
contabilita_computi.scomponi Propone le lavorazioni dell'intervento descritto, senza salvare
contabilita_computi.calcola_certificato Calcola il certificato senza salvarlo
contabilita_computi.calcola_sal Calcola il SAL senza salvarlo
contabilita_computi.carica_file Legge il file XPWE
contabilita_computi.crea_sal Crea il SAL
contabilita_fatture.carica_fatture Carica le fatture
contabilita_fatture.conferma_abbinamento Conferma il contratto abbinato alla fattura
contabilita_fatture.importa_quadro Confronta le voci del foglio con il quadro economico
contabilita_fatture.leggi_foglio Legge le voci del foglio
contabilita_fatture.modifica_fattura Salva i dati controllati della fattura
contabilita_fatture.nuova_fattura Scrive una fattura a mano
contabilita_fatture.scrivi_quote Sostituisce le quote della fattura
contabilita_fatture.scrivi_collegato Assegna un incarico a una voce del quadro economico
contabilita_fonti.controlla Controlla se c'è un'edizione nuova del prezzario
contabilita_fonti.importa Avvia l'importazione dell'edizione del prezzario
contabilita_liquidazione.anteprima Prepara l'anteprima della trasmissione
contabilita_liquidazione.contratti Cambia i contratti della fattura
contabilita_liquidazione.crea_lotto Prepara il gruppo di documenti da firmare
contabilita_liquidazione.senza_cig Segna la fattura come senza CIG
contabilita_prezzari.aggiorna_xpwe Prepara un XPWE con i prezzi del prezzario
contabilita_prezzari.crea Crea un elenco prezzi vuoto
contabilita_prezzari.esame Confronta il file XPWE con il prezzario
contabilita_prezzari.importa Legge il prezzario dal file, senza salvare
contabilita_prezzari.rapporto Prepara il rapporto della verifica dei prezzi
contabilita_prezzari.salva_analisi Salva il prezzo con la sua analisi
contabilita_revisione.calcola Calcola la revisione dei prezzi, senza salvare
contabilita_revisione.nuova Salva la revisione dei prezzi
contratti.anteprima_import_rup Legge i RUP dal file, senza salvare
contratti.collega_cup_contratto Collega il CUP al contratto
contratti.importa_tipi_ruolo Legge i tipi di ruolo dal file
contratti.modifica_contratto Modifica il contratto
contratti.modifica_rup Modifica i dati del RUP
contratti.nuovo_contratto Crea il contratto
contratti_proposte.campi_amministrativo Salva i campi di chi attiva il contratto
contratti_proposte.carica_allegati Allega i file all'affidamento
contratti_proposte.compila_importi Legge il preventivo e compila gli importi vuoti
contratti_proposte.nuova_proposta Crea la bozza dell'affidamento
contratti_proposte.salva_proposta Salva l'affidamento
contratti_proposte.suggerisci_ccnl Cerca i contratti collettivi più probabili
contratti_proposte.suggerisci_cpv Cerca i codici CPV più probabili
contratti_proposte.suggerisci_motivazione Prepara la bozza della motivazione
corrispondenza.aggiorna Aggiorna la corrispondenza del contratto
corrispondenza.collega Collega un protocollo al contratto
corrispondenza.correggi Corregge una riga della corrispondenza
cpv.aggiorna Aggiorna adesso l'elenco dei CPV
cpv.suggerisci Cerca i codici CPV più probabili
editor.salva_bozza Salva la bozza di configurazione
energia.importa Legge il foglio e controlla le righe, senza salvare
energia_arera.prepara_anno Crea le righe dell'anno per gli impianti che non le hanno
energia_collegamenti.leggi Legge consumi, curve o produzione dalla fonte
energia_collegamenti.prova Prova il collegamento con la fonte
energia_collegamenti.sincronizza Confronta i dati della fonte con quelli di AURA
energia_da_associare.associa Associa l'impianto alla sede
energia_forniture.importa_consumi Legge il foglio dei consumi, senza salvare
energia_forniture.scegli_punti Cambia i contatori che aderiscono alla convenzione
energia_portali.curve_importa Legge il file delle curve, senza salvare
energia_portali.curve_importa_archivio Legge l'archivio delle curve, senza salvare
energia_portali.raccolti_archivia Archivia un file scaricato dal portale
manutenzione.adempimento_crea_riga Crea la riga nel registro degli impianti
manutenzione.cambia_legami_inail Collega gli impianti alla pratica INAIL
manutenzione.carica Carica i documenti sulla riga
manutenzione.nuovi_contratto Indica il contratto dell'intervento
manutenzione_legionella.importa Salva i campioni di legionella
manutenzione_legionella.leggi Legge i rapporti di prova del laboratorio
manutenzione_legionella.registro_importa Legge il foglio degli eventi, senza salvare
monitoraggio.novita_correggi Corregge la classificazione della novità
monitoraggio.preferenze_salva Salva le preferenze degli avvisi
monitoraggio.tema_controlla Chiede il controllo del tema sorvegliato
monitoraggio.tema_crea Crea il tema sorvegliato
monitoraggio.tema_iscriviti Ti iscrive al tema sorvegliato
monitoraggio.tema_modifica Modifica il tema sorvegliato
norme_manuali.crea Crea la norma con il suo primo testo
norme_manuali.modifica Modifica i dati della norma
norme_manuali.nuovo_testo Carica un testo nuovo della norma
patrimonio.identifica_anteprima Prepara l'elenco delle modifiche da confermare
patrimonio.importa Confronta il foglio con la tabella, senza salvare
patrimonio.visure_aggiorna Avvia l'aggiornamento delle visure
patrimonio_catasto.catasto_ricerca_avvia Avvia la ricerca delle particelle
patrimonio_catasto.identifica_associa Associa le unità catastali alla sede
patrimonio_catasto.identifica_nuova_sede Crea la sede e le associa le unità catastali
performance.aggiorna_avanzamento Salva l'avanzamento
performance.aggiorna_obiettivo Modifica l'obiettivo
performance.crea_elemento Aggiunge un'azione o una misura all'obiettivo
performance.crea_obiettivo Crea l'obiettivo
performance.crea_piao Crea il PIAO
performance.crea_proposta Crea una proposta in bozza
performance.importa_obiettivi Avvia la lettura degli obiettivi dal documento
prevenzione_documento.nuova Crea un'edizione nuova in bozza
prevenzione_strategia.importa Legge la cartella Excel, senza salvare
procedimento.collega Collega un incarico al contratto dei lavori
procedimento.scegli_fase Cambia la scelta sulla fase
procedimento_prezzi.calcola Calcola l'adeguamento dei prezzi, senza salvare
procedimento_prezzi.leggi_file Legge le lavorazioni dal file
procedimento_prezzi.modifica Modifica l'adeguamento dei prezzi
procedimento_prezzi.nuovo Salva l'adeguamento dei prezzi
protocollo.prova Prova il collegamento con il protocollo
relazioni.esporta Prepara il documento della relazione
relazioni.testo Prepara il testo di una sezione della relazione
ricerche.gestisci_feedback Segna gestita la segnalazione
scadenzario.assegna Scrive responsabile e sostituto della scadenza
scadenzario.modifica Modifica una scadenza scritta a mano
scadenzario.nuova Aggiunge una scadenza scritta a mano
scadenzario.riapri Riapre una scadenza scritta a mano
scadenzario.rinvia Rinvia il promemoria della scadenza (la data di legge resta)
siseps.abbina Abbina la struttura SISEPS alla sede
siseps.aggiorna_ora Aggiorna adesso i dati SISEPS
siseps.proponi Cerca gli abbinamenti fra strutture SISEPS e sedi
specialistica.aggiorna Aggiorna adesso le fonti specialistiche
specialistica.prova_ricerca_web Prova la ricerca sul web
strumenti.nuova_conversione Carica il PDF da rendere modificabile
trasparenza.esporta Prepara il foglio da scaricare
trasparenza.esporta_scheda Prepara i dati della scheda in formato aperto
trasparenza.riprova_lavoro Riavvia la lettura non riuscita
trasparenza_sito.aggiungi Aggiunge un obbligo di pubblicazione
trasparenza_sito.modifica Modifica un obbligo di pubblicazione
verifiche.richiedi Avvia il controllo dell'atto
webhook.avvia_giro Prepara l'anteprima delle modifiche da mandare a Bitrix24
webhook.prova Prova il collegamento con Bitrix24
controllo_firma.avvia Avvia il controllo dell'atto prima della firma
controllo_firma.avvia_file Avvia il controllo del file prima della firma
controllo_firma.elimina Elimina il controllo e il file caricato
linee_guida.annulla_revisione Ferma il controllo del documento
linee_guida.controlla_documento Controlla il documento con la linea guida
linee_guida.crea Crea una linea guida vuota
linee_guida.crea_da_documento Propone le regole da un documento dell'ufficio
linee_guida.elimina Elimina la linea guida con le sue versioni
linee_guida.elimina_revisione Elimina il controllo e il file caricato
linee_guida.modifica Cambia le regole: la linea guida torna in bozza
linee_guida.modifica_esito Cambia il testo proposto o scarta la proposta
linee_guida.riprendi_revisione Riprende il controllo del documento
linee_guida.riprendi_versione Riporta le regole a una versione approvata, in bozza
tabelle_estrazione.aggiungi_documenti Aggiunge documenti alla tabella
tabelle_estrazione.annulla Ferma il riempimento della tabella
tabelle_estrazione.avvia Riempie le celle della tabella
tabelle_estrazione.carica_file Carica i file nella tabella
tabelle_estrazione.correggi_cella Corregge o conferma il valore di una cella
tabelle_estrazione.crea Crea la tabella di estrazione
tabelle_estrazione.elimina Elimina la tabella con le risposte e i file caricati
tabelle_estrazione.elimina_modello Elimina il modello di colonne
tabelle_estrazione.modifica Cambia le domande: le colonne cambiate si riempiono di nuovo
tabelle_estrazione.rifai Riempie di nuovo una cella o una colonna
tabelle_estrazione.salva_modello Salva le domande come modello
tabelle_estrazione.togli_documento Toglie il documento dalla tabella, con le sue risposte
garanzie.elimina_esame Elimina l'esame della polizza, con il file caricato
garanzie.registra_esame Scrive nel registro delle garanzie i dati della polizza esaminata
contabilita_comune.cerca_contratti Cerca i contratti
esecuzione_cronoprogramma.anteprima_spostamento Calcola che cosa cambia spostando le attività non finite
esecuzione_cronoprogramma.carica_documento Mette il file del cronoprogramma nella cartella del contratto
esecuzione_cronoprogramma.computi Cerca i computi del contratto
esecuzione_cronoprogramma.dal_computo Prepara un'attività per ogni categoria del computo
esecuzione_cronoprogramma.economia Calcola importi previsti, scostamento e pagamenti
esecuzione_cronoprogramma.elenco Legge le versioni del cronoprogramma
esecuzione_cronoprogramma.esporta Prepara il cronoprogramma da scaricare
esecuzione_cronoprogramma.importa Legge le attività dal file
esecuzione_materiali.cam Legge la verifica dei CAM
esecuzione_materiali.registro Legge il registro dei materiali
esecuzione_materiali.voci Cerca le voci del computo
esecuzione_sicurezza.sicurezza Legge i dati di sicurezza del cantiere
esecuzione_varianti.documento Prepara il documento della modifica
esecuzione_varianti.nuova Registra la modifica del contratto
esecuzione_varianti.raffronto Confronta i due computi
esecuzione_verbali.carica_file Carica il verbale firmato nella cartella della fase
esecuzione_verbali.crea Salva il verbale in bozza
esecuzione_verbali.elenco Legge i verbali e i termini del contratto
esecuzione_verbali.scarica_documento Prepara il verbale da firmare
fascicolo_opera.leggi Legge il fascicolo dell'opera
fascicolo_opera.prepara Prepara lo zip con i file scelti e l'indice
fascicolo_opera.scegli Scrive la scelta sul documento atteso
""".strip().splitlines())  # fmt: skip

SE_SCRIVE: dict[str, str] = dict(riga.split(" ", 1) for riga in """
archivi.popola_catasto Aggiunge al catasto le unità del censimento scelte
archivi.popola_sedi Completa le sedi con i dati del censimento
contabilita_collegamento.sincronizza Salva in AURA i dati letti dal gestionale
contabilita_computi.carica_file Salva il file XPWE nel contratto
contabilita_fatture.importa_quadro Sostituisce le voci del quadro economico con quelle del foglio
contabilita_fatture.nuova_fattura Scrive la fattura anche se gli importi non tornano
contabilita_fatture.modifica_fattura Salva la fattura anche se gli importi non tornano
contabilita_liquidazione.crea_lotto Prepara i documenti da firmare anche per le fatture con avvisi
contabilita_prezzari.importa Salva in AURA il prezzario del file
contratti.importa_operatori Aggiunge e aggiorna gli operatori del foglio
contratti.importa_tipi_ruolo Salva i tipi di ruolo del file
contratti.modifica_contratto Cambia il RUP del contratto (se Bitrix24 è collegato, il nome nuovo parte subito)
contratti.modifica_rup Cambia l'e-mail del RUP o lo disattiva: con l'e-mail passano anche i suoi contratti
contratti_proposte.compila_importi Sostituisce gli importi già scritti con quelli del preventivo
energia.importa Salva le righe del foglio
energia_collegamenti.sincronizza Salva in AURA le righe scelte dalla fonte
energia_forniture.importa_consumi Salva i consumi del foglio
energia_portali.curve_importa Salva le curve del file (dove ci sono già valori diversi, si sostituiscono)
energia_portali.curve_importa_archivio Salva le curve dell'archivio
energia_portali.raccolti_archivia Butta un file scaricato dal portale
ente.importa_strutture Crea e aggiorna le strutture organizzative dal foglio
manutenzione_legionella.registro_importa Salva gli eventi del foglio nel registro
patrimonio.importa Salva nella tabella le righe del foglio
performance.crea_proposta Chiede all'approvatore di eliminare l'obiettivo: parte subito un'e-mail
prevenzione_strategia.importa Salva i dati della cartella Excel
esecuzione_cronoprogramma.importa Crea la versione del cronoprogramma con le attività del file
webhook.avvia_giro Manda le modifiche a Bitrix24
""".strip().splitlines())  # fmt: skip
