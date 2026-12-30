import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

/// AURA — suggerimenti delle voci dei menu orizzontali e guida delle sezioni.
///
/// - [suggerimentoDi]: testo che compare sotto una voce di [BarraSchede] quando il puntatore vi
///   indugia più di [ritardoSuggerimento] (0,2 secondi, richiesta dell'utente del 29/11/2026);
/// - [guidaDi]: guida sintetica della sezione, in una finestra flottante grande circa metà dello
///   schermo, che si sposta trascinando la barra del titolo e si chiude con × o con Esc ([apriGuida]);
/// - [ModalitaGuida]: il pulsante «Guida» (uno per pagina, subito a destra dell'ultima voce della
///   barra di primo livello) non apre più subito la guida ma la «modalità guida» (richiesta
///   dell'utente del 30/11/2026): il puntatore diventa la freccia con il punto interrogativo e il
///   clic successivo su una voce di menu o su un controllo apre la guida di quella voce
///   ([TestoGuida], [MarcaGuida]) o, per i controlli senza testo proprio, quella della sezione.
const ritardoSuggerimento = Duration(milliseconds: 200);

/// Suggerimento di una voce di menu orizzontale, per etichetta (senza il numero tra parentesi).
String suggerimentoDi(String etichetta) {
  final pulita = etichetta.replaceAll(RegExp(r'\s*\(.*\)$'), '').trim();
  return suggerimenti[pulita] ?? pulita;
}

const suggerimenti = <String, String>{
  // Affitti (23/12/2026)
  'Quadro': 'Le cifre principali di canoni, arretrati, immobili e aste, e i canoni dell\'anno per la trasparenza',
  'Locazioni attive': 'Immobili che l\'ente dà in locazione: contratti, incassi, arretrati e aggiornamento ISTAT',
  'Locazioni passive': 'Immobili che l\'ente prende in locazione: contratti, pagamenti e parere di congruità',
  'Spese condominiali': 'Condomini in cui l\'ente ha unità, spese e quote da recuperare dai conduttori',
  'Aste': 'Vendite e locazioni con procedura pubblica: preparazione, offerte, esito',
  'Indagini': 'Controlli automatici sui dati, dai più gravi: canoni sotto mercato, contratti scaduti, sfitti, morosità',
  'Documenti': 'Lettere, contratti, verbali, avvisi d\'asta e determinazioni già compilati, con l\'intestazione della struttura',
  'Indici': 'Variazione FOI mensile, aggiornata dall\'ISTAT, e tasso degli interessi legali',
  // Patrimonio
  'Mappa': 'Mappa delle sedi con ortofoto, confini, particelle ed edifici',
  'Ambiti': 'Gli ambiti territoriali dell\'ente e i loro dati',
  'Comuni': 'Comuni con il loro ambito e il codice ISTAT',
  'Sedi': 'Edifici, terreni e raggruppamenti: elenco e scheda di ogni sede',
  'Padiglioni': 'Padiglioni e blocchi delle sedi divise in più edifici',
  'Catasto': 'Unità catastali delle sedi (foglio, particella, subalterno)',
  'Visure': 'Scarico delle visure catastali e allineamento dei dati del catasto',
  'Rendicontazioni': 'Rendicontazioni del patrimonio (in arrivo)',
  'Immobili': 'Edifici in uso, non dismessi',
  'Terreni': 'Terreni dell\'Azienda',
  'Immobili da reddito': 'Immobili e terreni che rendono all\'Azienda (locazioni attive, affitti)',
  'Fabbricati dismessi': 'Edifici non più in uso',
  'Elenco': 'Vista tabellare con tutte le colonne, modificabile cella per cella',
  'Scheda singola': 'Tutti i dati di una riga, con precedente e successiva',
  'Accedi': 'Accesso all\'area riservata dell\'Agenzia delle Entrate con il tuo SPID o la tua CIE',
  'Scarica': 'Visure aggiornate e storiche, planimetrie e mappe delle sedi scelte',
  'Archivio': 'Documenti archiviati di una sede: visura aggiornata, storica, mappe',
  'Allinea dati': 'Confronta le visure con il catasto e propone le correzioni',
  // BIM (24/12/2026)
  'BIM': 'Modelli IFC delle sedi: visualizzatore, ricerche, verifiche, tavole in PDF, rilievi, segnalazioni BCF e giornale dei lavori',
  'Modelli': 'Modelli IFC della sede: caricamento, versioni, conversione',
  'Visualizzatore': 'Più modelli insieme: classi, piani, sezioni, misure, piante e tavole',
  'Esplora': 'Ricerche negli elementi per classe, proprietà, piano e materiale, con le quantità',
  'Verifica progetto': 'Interferenze, IDS, confronto fra versioni e controllo dei dati',
  'Cantiere e BCF': 'Segnalazioni BCF e giornale dei lavori',
  'Segnalazioni': 'Segnalazioni BCF della sede: viste, commenti, stato, scadenze',
  'Giornale dei lavori': 'Le pagine del giornale di un contratto, giorno per giorno',
  'Installazione': 'Stato del servizio BIM, versioni, indirizzo e passi che mancano',
  'Cartelle': 'Cartella dei modelli nell\'archivio, limiti dei caricamenti',
  'ACDat': 'Scambio di documenti e segnalazioni con gli ambienti di condivisione dei dati di altri enti',
  'Classi openBIM': 'Classi IFC, dizionari di bSDD e file importati',
  'Ontologia': 'Le classi dell\'ente, le proprietà attese e le relazioni',
  // Contratti
  'Tipi di contratto': 'Affidamento diretto, accordo quadro, contratto applicativo, gara…',
  'Codici': 'Evoluzioni del codice dei contratti pubblici: ogni contratto ha quella vigente alla nascita',
  'Tipi di ruolo': 'Ruoli nei contratti (DL, CSE, collaudatore…)',
  'Classificazioni': 'Classificazioni funzionali dei contratti e degli ordini di lavoro',
  'Categorie': 'Lavori, forniture, servizi, servizi professionali… (lettera del codice del contratto, valori fissi)',
  'Contratti': 'Diretti, accordi quadro, contratti applicativi, gare e global service',
  'Operatori': 'Imprese, professionisti ed enti dei contratti, con filtri per tipo',
  'RUP': 'Anagrafica dei RUP per gli atti, con l\'importazione dall\'elenco in Word',
  'Assistenti': 'Assistenti al RUP: ogni RUP associa ai suoi contratti un assistente con i suoi stessi poteri',
  'Diretti': 'Affidamenti diretti e servizi professionali (imprese e professionisti), anche senza tipo',
  'Affidamenti': 'Affidamenti diretti, con gli ordini di lavoro',
  'Nuovi affidamenti': 'Il modulo RUP: il RUP prepara gli affidamenti diretti e li invia all\'ufficio amministrativo, '
      'che conferma il titolo, imposta CPV e CCNL e crea il contratto',
  'CIG e CUP': 'I CIG e i CUP del contratto (uno principale ciascuno), con il controllo dei codici',
  'Accordi quadro': 'Accordi quadro con i loro contratti applicativi',
  'Contratti applicativi': 'Contratti applicativi degli accordi quadro, con gli ordini di lavoro',
  'Gare': 'Gare (tipo BG, codice AAGNN come 27G01), con gli ordini di lavoro',
  'Global': 'Global service (tipo GS, codice GSNN come GS04), con gli ordini di lavoro',
  'Servizi professionali': 'Incarichi a professionisti (categorie I ed E), con i ruoli coperti',
  'Dati': 'Tutti i dati del contratto',
  'Ordini di lavoro': 'Ordini di lavoro del contratto (AQ03CA04 OdL 02): importo, inizio e fine lavori, contabilità per OdL',
  'Ruoli': 'Persone che ricoprono i ruoli del contratto',
  'Ruoli coperti': 'Ruoli che il professionista copre in altri contratti',
  'Storico': 'Tutte le modifiche del contratto, campo per campo',
  // Procedimento
  'Attività': 'Atti, lettere, documenti e date del contratto in ordine, per data o per fase',
  'Corrispondenza': 'Lettere, PEC ed e-mail in ingresso e in uscita, dalle cartelle e dal protocollo',
  'Protocollo': 'Collegamento al protocollo informatico e ricerca di un numero',
  'Quadro economico': 'Tutte le voci del quadro, prima dell\'appalto e a ogni variante; modello Excel',
  'Riepilogo': 'Fatture classificate nelle voci e limiti di lavori e somme a disposizione',
  'Revisione prezzi': 'Adeguamento straordinario, revisione e indici TOL',
  'CRE e collaudo': 'Quale certificato serve, che cosa manca, e la sua redazione',
  'Collegamenti': 'Incarichi professionali e servizi collegati a un lavoro, per ruolo',
  // Atti
  'I miei atti': 'I tuoi atti, filtrabili per contratto; crea un atto nuovo',
  'Fasi': 'Fasi 00-99 dei contratti (v06), cioè le sottocartelle dell\'archivio: Affidamento 00-29, Progettazione 30-39, Esecuzione 40-60, Chiusura 91-98, Archivio 99',
  'Libreria normativa': 'Riferimenti, norme di Normattiva e regolamenti',
  'Controllo atti': 'Controllo successivo degli atti',
  'Modelli e checklist': 'Modelli degli atti e checklist di controllo',
  'Riferimenti': 'Riferimenti normativi usati negli atti',
  'Norme (Normattiva)': 'Norme scaricate da Normattiva, aggiornate ogni notte',
  'Regolamenti e altre norme': 'Regolamenti interni e norme caricate a mano',
  'Consulta articolo': 'Cerca e leggi un articolo di legge',
  'Assistente': 'Chat con l\'assistente: scrive e rivede testi, riassume e risponde sui documenti che carichi; '
      'per argomento (ambiente, edilizia, lavori pubblici, antincendio, energia, sicurezza, impianti, sanità, urbanistica, fisco) risponde sulle '
      'norme ufficiali vigenti citandone gli estremi',
  // Menu principale e Trasparenza
  'AURA-Home': 'Pagina iniziale: cose da fare e moduli a cui hai accesso',
  'Obblighi': 'Obblighi di pubblicazione dell\'ufficio: scadenze e controllo delle pagine del sito',
  'Contratti pubblicati': 'Confronto dei CIG dei contratti con quelli pubblicati sul sito dell\'ente',
  'Verifiche ANAC': 'Verifica dei dati pubblicati in Amministrazione Trasparente secondo gli schemi ANAC',
  'Anticorruzione': 'Mappatura dei processi, rischi corruttivi, misure, proposte e monitoraggio',
  'Performance': 'Obiettivi del PIAO per struttura, con azioni, misure e avanzamento',
  // Strumenti
  'Da PDF a documento modificabile': 'Converte un PDF in un documento Word o OpenDocument',
  // Strumenti → Macro (26/12/2026)
  'Macro': 'Le tue macro, le procedure guidate di ogni pagina con il loro testo, e le esecuzioni',
  'Ricerche e feedback': 'Ricerche senza risposta e giudizi di utenti e cittadini',
  // Archivi
  'Pacchetti': 'Pacchetti di modelli e checklist da installare o aggiornare',
  'Censimento MEF': 'Confronto con il censimento degli immobili pubblici del MEF',
  'Aggiornamenti': 'Fonti aggiornate ogni notte (Normattiva…), temi sorvegliati e i miei avvisi normativi',
  'Monitor convenzioni': 'Pagine di convenzioni e listini controllate ogni notte, con avviso via email',
  'Server MCP': 'Server MCP per dati esterni: Normattiva, catasto (Zornade), contratti pubblici (ANAC)',
  'Argomenti': 'Norme e documenti di ogni argomento dell\'assistente specialistico, aggiornamento notturno e '
      'server di distribuzione degli elenchi',
  'Fonti per argomento': 'Norme, sentenze, pareri e regole tecniche dell\'argomento: filtri, aggiunta, modifica, '
      'conferma delle novità',
  'Aggiornamento e distribuzione': 'Ultimo giro notturno, «Aggiorna ora» e server di distribuzione degli elenchi',
  'Ricerca web': 'Motore di ricerca su internet dell\'assistente (Tavily, Brave, Anthropic o SearXNG gratuito sul server), chiave o indirizzo e domini preferiti',
  'Percorsi': 'Cartelle dell\'archivio (CONTRATTI e sottocartelle) usate da AURA',
  // Amministrazione
  'Profilo dell\'ente': 'Nome, logo e dati dell\'ente',
  'Accesso': 'Accesso con Active Directory o Keycloak',
  'Dati strutture': 'Tutti i dati delle strutture organizzative, in tabella con l\'albero o in scheda',
  'Organizzazione': 'Profilo dell\'ente, strutture, gruppi, utenti, RUP, destinatari delle e-mail e dati per gli atti',
  'Configurazione': 'Percorsi, collegamento al RAG, posta in uscita e stato dei servizi',
  'Destinatari delle e-mail': 'Chi riceve ogni tipo di e-mail di AURA; sigle per i contratti',
  'Strutture organizzative': 'Strutture con recapiti e responsabili; utenti di ciascuna',
  'Gruppi': 'Gruppi di utenti e voci di menu che vedono o usano',
  'Utenti': 'Utenti dei gruppi; i nuovi arrivano in Visitatori',
  'Collegamento al RAG': 'Collegamento all\'archivio documentale per l\'assistente',
  'Posta in uscita': 'Server di posta per le email di AURA',
  'Dati per gli atti': 'Dati dell\'ente usati nei modelli degli atti',
};

/// Guida di una sezione: titolo e paragrafi.
class Guida {
  const Guida(this.titolo, this.paragrafi);
  final String titolo;
  final List<String> paragrafi;
}

/// Guide delle barre più usate, riconosciute da una voce caratteristica; le altre barre hanno la
/// guida composta dai suggerimenti delle loro voci.
const _guide = <String, Guida>{
  'Mappa': Guida('Patrimonio', [
    'Qui si consultano e si aggiornano i dati del patrimonio: mappa, ambiti, comuni, sedi, padiglioni e catasto.',
    'Ogni elenco ha la vista tabellare con tutte le colonne e la scheda singola («Vai a scheda», in alto o con il tasto destro su una riga). Nella riga in alto: a sinistra le sottovoci, al centro la categoria superiore (ambito, comune, sede) e «Vai a scheda», a destra Elenco e Scheda singola.',
    '«Vai a scheda»: con una riga selezionata (clic sulla riga o sulla casella dell\'ID) apre direttamente la sua scheda; senza, chiede l\'oggetto da aprire, anche in un\'altra pagina. Visure scarica le visure catastali e allinea il catasto.',
    'Il pulsante «Guida» accanto all\'ultima voce: poi un clic su una voce o su un controllo ne mostra la guida (Esc annulla).',
  ]),
  'Visualizzatore': Guida('BIM', [
    'La sede scelta vale per tutta la voce: si vede in alto e si cambia da ogni scheda con «Cambia».',
    'Modelli: si carica un file IFC dal computer o lo si prende dall\'archivio; AURA lo converte da sola e tiene ogni versione. Le caselle scelgono i modelli da aprire insieme.',
    'Visualizzatore ed Esplora: la barra in alto ha i modelli aperti; classi, piani, sezioni, misure e ricerche sono dentro il riquadro. «Segnala» crea una segnalazione BCF con la vista di quel momento.',
    'Rilievi (dentro Modelli): le nuvole di punti di un laser scanner o di un drone, da vedere sopra il modello e da allineare toccando gli stessi punti. File LAS, LAZ, PLY ed E57.',
    'Tavole: una serie raccoglie le tavole di un progetto. «Genera dai modelli» prepara piante, prospetti e sezioni in scala; toccando una tavola si apre lo spazio carta, dove si sistemano le finestre, le quote e i testi. «Emetti revisione» conserva il PDF di quel momento, «Approvazione» manda la serie a chi la verifica e la approva, «Stampe» fa un PDF solo, anche con tavole di sedi diverse.',
    'Verifica progetto: «Nuova verifica» cerca le interferenze, confronta due versioni o controlla il modello con l\'ontologia; gli IDS (elenchi di informazioni che il modello deve avere) si eseguono dalla scheda IDS o dal riquadro del modello; le automazioni ripetono i controlli a ogni versione nuova. Un clic su un esito porta la coppia in primo piano, in due colori. Ogni esito si accetta, si ignora o diventa una segnalazione.',
    'Cantiere e BCF: segnalazioni da scambiare con gli altri programmi (.bcfzip) e giornale dei lavori di ogni contratto. Una pagina chiusa non si cambia: si aggiunge una rettifica.',
    'ACDat (in inglese CDE): l\'ambiente dove enti, progettisti e imprese si scambiano i documenti di un\'opera. AURA non lo è: si collega a quelli che parlano lo standard OpenCDE e usa solo le funzioni che ha verificato. Si prendono documenti e segnalazioni; si inviano solo i modelli IFC di BIM e le segnalazioni che scegli, dopo un\'anteprima. Lo scambio delle segnalazioni è provato finora solo con un servizio simulato: fai prima una prova con il tuo ACDat.',
  ]),
  'Immobili': Guida('Sedi', [
    'Le sedi divise per tipo: immobili in uso, terreni, immobili da reddito e fabbricati dismessi.',
    'Si filtra per ambito e comune; dalla sede si passa ai suoi padiglioni e al suo catasto.',
    'In costruzione: la sede si usa in tutte le pagine come le altre, ma non entra nelle rendicontazioni e nei documenti ufficiali (trasparenza, ARERA, Regione, documento di strategia antincendio) finché resta segnata. Vale anche per un solo padiglione (Patrimonio → Padiglioni): restano fuori lui e ciò che gli è collegato, la sede no. Il filtro «Lavori» mostra solo quelle in uso o in costruzione. Quando la fine lavori prevista passa, AURA avvisa il RUP.',
  ]),
  'Elenco': Guida('Elenco e scheda', [
    'Elenco: tutte le colonne, barre di scorrimento sempre visibili, ordinamento per colonna; si scrive come in Excel: un clic attiva la cella, passando a un\'altra la modifica si salva da sola. «Nuovo», in basso a destra, aggiunge una riga.',
    'Scheda singola: tutti i campi di una riga, con precedente e successiva. Si apre con «Vai a scheda», in alto o con il tasto destro sulla riga.',
    'Nella scheda si modifica con un clic nella casella: Invio o il passaggio a un altro campo salvano, Esc annulla. Le caselle grigie sono in sola lettura.',
  ]),
  'Accedi': Guida('Visure', [
    'Accedi: scegli il canale (SISTER dell\'ente o Consultazione personale) e apri l\'accesso; nel riquadro c\'è la pagina dell\'Agenzia: entra con il tuo SPID o la tua CIE come sul sito. AURA non salva le credenziali.',
    'Fai clic nel riquadro per usare mouse e tastiera; Indietro, Ricarica ed Esci agiscono sulla pagina dell\'Agenzia. La barra sotto le schede mostra lo stato della sessione e la scadenza.',
    'Scarica: con la sessione pronta scegli sedi, documenti e catasto; i file vanno nella cartella delle visure, per ambito e sede (aggiornata, storica, mappe). Archivio: i file di una sede.',
    'Allinea dati: confronta le visure archiviate con il catasto e propone le correzioni, che si applicano solo dopo l\'anteprima.',
  ]),
  'Tipi di contratto': Guida('Contratti', [
    'Vocabolari dei contratti (tipi, codici, ruoli, classificazioni, categorie), i contratti e gli operatori economici.',
    'Tutto si modifica in AURA (con «Usa» sulla scheda): «Nuova voce», un clic sulla cella o nella scheda, «Elimina» (tipi e classificazioni si chiudono, restano sui contratti). Le categorie sono fisse; le sigle AQ, CA, BG e GS decidono il codice e non si cambiano.',
    'Fase e classificazione dei contratti si scelgono qui. «Crea atto» porta in Atti con il contratto già scelto.',
  ]),
  'Diretti': Guida('Contratti', [
    'Sottovoci: Diretti (affidamenti diretti e servizi professionali, imprese e professionisti, e i contratti senza tipo), Accordi quadro, Contratti applicativi, Gare (tipo BG, codice AAGNN: 27G01 è la prima gara del 2027) e Global (global service, tipo GS, codice GSNN: GS01, GS02… come gli accordi quadro).',
    'Le lettere della categoria sono interruttori: un clic accende il filtro, un secondo clic lo spegne; con più lettere accese si vedono i contratti di tutte (F e S: forniture e servizi). «Tutte» le spegne.',
    'Si filtra ancora per anno, classificazione, fase e operatore. «Vai a scheda», in alto o con il tasto destro, apre la scheda del contratto. Un clic attiva la cella e battendo si scrive, il doppio clic entra nel testo; passando a un\'altra si salva da sola.',
    'Tutti i contratti tranne accordi quadro e servizi professionali hanno gli ordini di lavoro (dal 19/12/2026 al posto degli interventi); gli accordi quadro i loro applicativi; i servizi professionali (anche le gare di categoria I ed E) solo i ruoli coperti.',
  ]),
  'Dati': Guida('Scheda del contratto', [
    'Dati: tutti i campi del contratto, modificabili salvo codice, anno, categoria, progressivo e sigla (fissi dalla creazione) e l\'ID Bitrix24 (tecnico).',
    'Ruoli: si aggiungono, si modificano e si chiudono qui («Nuovo ruolo»).',
    'Ordini di lavoro (OdL, dal 19/12/2026 anche gli ex interventi, con il codice di prima in «Già intervento»): incarichi dentro lo stesso contratto, ciascuno con importo, inizio e fine lavori; il nome è il codice del contratto più il numero (AQ03CA04 OdL 02). In alto ordinato e residuo; gli annullati non contano.',
    'Contabilità: nei contratti applicativi SAL e certificati di pagamento sono del contratto; negli altri contratti ogni OdL ha la sua contabilità (cartella «OdL 02» in 49_Contab, atti contabili collegati con la loro numerazione, contabilizzato, liquidato e residuo). In Atti → Nuovo atto si sceglie l\'ordine di lavoro.',
    'Storico: ogni modifica, campo per campo, con chi l\'ha fatta.',
  ]),
  'Riepilogo': Guida('Contabilità', [
    'AURA non tiene la contabilità dei lavori: legge i file XPWE di PriMus che l\'ufficio ha già e ne ricava i documenti. Il contratto scelto in alto vale per tutte le schede.',
    'Riepilogo: ogni fattura in una voce del quadro economico, limiti distinti per lavori e somme a disposizione, avanzamento, residui e quadratura. Senza un contratto scelto, tutti i contratti con il semaforo. Il quadro si scrive in Procedimento → Quadro economico.',
    'Fatture: file XML, .p7m, zip e PDF letti, controllati e abbinati ai contratti dal CIG. Liquidazione: firma in blocco e invio agli amministrativi.',
    'Computi e SAL: file XPWE, controlli, SAL («fino alla voce n.»), confronti e prospetti. Certificati di pagamento: il conto passo per passo, l\'emissione e il documento.',
    'Revisione prezzi: adeguamento e revisione, come in Procedimento. Prezzari: tutte le edizioni, anche superate, per categorie; importazione, controllo settimanale dei siti delle Regioni, ricerca, confronto, XPWE per PriMus, analisi dei nuovi prezzi.',
    'Gestionale contabile: da dove AURA prende le fatture, una cartella o il web service del gestionale (lo configura l\'amministratore).',
  ]),
  'Quale si applica': Guida('Revisione prezzi', [
    'Adeguamento: per i lavori con offerte entro il 30/6/2023. Carichi il file di contabilità (Excel, CSV, OpenOffice o XPWE), indichi periodo, ribasso e prezzario; AURA abbina le voci per codice e calcola il 90% o l\'80% del saldo positivo. Le voci che non trova le abbini tu.',
    'Revisione: per i contratti con il D.Lgs. 36/2023. L\'importo del periodo si prende da un file o si scrive, gli indici dalle TOL del progetto.',
    'Indici TOL: gli indici ISTAT mese per mese; quelli che mancano si importano dal file dell\'ISTAT o si scrivono. Quale si applica: dalle date della gara, la regola del 2026.',
  ]),
  'I miei atti': Guida('Atti', [
    'I miei atti: gli atti che stai scrivendo, filtrabili per contratto; un atto nuovo si salva nella cartella del contratto e della fase.',
    'Fasi: le sottocartelle 00-99 dei contratti (v06), in gruppi: Affidamento 00-29, Progettazione 30-39, Esecuzione 40-60, Chiusura 91-98, Archivio 99. Chi elimina gli atti dipende dalla gestione della fase: gli Amministrativi quelle di Affidamento, 44 Ordini e 45 Fatture; i RUP le altre dei loro contratti; 41 Modifiche, 42 Opzioni e 43 Varianti entrambi. AURA riconosce solo le cartelle con il nome esatto della fase v06 e crea solo quelle; le cartelle con altri nomi (anche v04 o v05) non sono fasi e la cronologia del contratto le elenca come non lette. Libreria normativa: riferimenti e norme. Modelli e checklist: per chi gestisce i modelli.',
    'Assistente: chat che scrive, riassume e risponde sui documenti caricati; scegliendo un argomento (Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, Energia, Sicurezza, Impianti, Sanità) risponde sulle norme ufficiali vigenti e sui documenti dell\'argomento, con gli estremi e l\'elenco delle fonti usate. Nella pagina, in modalità guida, ogni pulsante e casella ha la sua spiegazione.',
  ]),
  'Pacchetti': Guida('Archivi', [
    'Pacchetti di modelli e checklist; censimento MEF per popolare e confrontare sedi e catasto; aggiornamenti delle fonti esterne.',
    'Monitor convenzioni: le pagine di convenzioni e listini che l\'ufficio tiene d\'occhio. Ogni notte AURA le ricontrolla e avvisa via email chi le segue quando cambiano.',
    'Server MCP: i servizi che danno ad AURA dati esterni aggiornati (norme di Normattiva, dati catastali, contratti pubblici di ANAC). Una sottoscheda per server, con indirizzo, chiave e prova della connessione.',
    'Argomenti: gli elenchi di norme e documenti (sentenze, pareri, regole tecniche) di ogni argomento dell\'assistente specialistico, la conferma delle novità trovate dal giro notturno e il server di distribuzione degli elenchi.',
    'Ricerca web: il motore di ricerca su internet dell\'assistente (Tavily, Brave, Anthropic o SearXNG, gratuito sul server dell\'ente), con chiave cifrata o indirizzo del server e domini preferiti; le domande escono pseudonimizzate.',
    'Percorsi: le cartelle dell\'archivio usate da AURA.',
  ]),
  'Organizzazione': Guida('Amministrazione', [
    'Accesso: Active Directory o Keycloak.',
    'Organizzazione: profilo dell\'ente, strutture, gruppi, utenti, RUP, destinatari delle e-mail e dati per gli atti.',
    'Configurazione: percorsi, collegamento al RAG, posta in uscita e stato dei servizi. Un puntino arancio dice che dentro c\'è ancora qualcosa da configurare.',
  ]),
  'Profilo dell\'ente': Guida('Organizzazione', [
    'Dati dell\'ente, strutture organizzative, gruppi, utenti, destinatari delle e-mail (una scheda per tipo) e dati per gli atti.',
    'Ogni utente sta in un solo gruppo; i nuovi entrano in Visitatori. Nella pagina Gruppi si sceglie che cosa ogni gruppo vede o usa.',
  ]),
  'Riferimenti': Guida('Libreria normativa', [
    'Riferimenti normativi usati negli atti, norme di Normattiva aggiornate ogni notte, regolamenti e altre norme caricate a mano.',
    'Consulta articolo cerca e mostra un articolo nella versione vigente.',
  ]),
};

/// Guida della barra con le voci [etichette].
Guida guidaDi(List<String> etichette) {
  final pulite = [for (final e in etichette) e.replaceAll(RegExp(r'\s*\(.*\)$'), '').trim()];
  for (final e in pulite) {
    final g = _guide[e];
    if (g != null) return g;
  }
  return Guida('Che cosa si fa qui', [
    for (final e in pulite) '$e: ${suggerimentoDi(e)}.',
  ]);
}

OverlayEntry? _aperta;

/// Apre la guida in una finestra flottante (circa metà dello schermo), sopra la pagina.
void apriGuida(BuildContext context, Guida guida) => _apriIn(Overlay.of(context, rootOverlay: true), guida);

void _apriIn(OverlayState overlay, Guida guida) {
  chiudiGuida();
  _aperta = OverlayEntry(builder: (_) => _FinestraGuida(guida: guida, onChiudi: chiudiGuida));
  overlay.insert(_aperta!);
}

void chiudiGuida() {
  _aperta?.remove();
  _aperta = null;
}

class _FinestraGuida extends StatefulWidget {
  const _FinestraGuida({required this.guida, required this.onChiudi});
  final Guida guida;
  final VoidCallback onChiudi;

  @override
  State<_FinestraGuida> createState() => _FinestraGuidaState();
}

class _FinestraGuidaState extends State<_FinestraGuida> {
  Offset? _pos;
  final _fuoco = FocusNode();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _fuoco.requestFocus());
  }

  @override
  void dispose() {
    _fuoco.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schermo = MediaQuery.sizeOf(context);
    final stretto = schermo.width < 700;
    final w = (stretto ? schermo.width * .94 : schermo.width * .5).clamp(280.0, 900.0);
    final h = (stretto ? schermo.height * .7 : schermo.height * .5).clamp(240.0, 800.0);
    final pos = _pos ?? Offset((schermo.width - w) / 2, (schermo.height - h) / 2);
    final tema = Theme.of(context);
    return Positioned(
      left: pos.dx.clamp(0.0, schermo.width - 80),
      top: pos.dy.clamp(0.0, schermo.height - 48),
      width: w,
      height: h,
      child: Focus(
        focusNode: _fuoco,
        onKeyEvent: (_, e) {
          if (e is KeyDownEvent && e.logicalKey == LogicalKeyboardKey.escape) {
            widget.onChiudi();
            return KeyEventResult.handled;
          }
          return KeyEventResult.ignored;
        },
        child: Semantics(
          scopesRoute: true,
          explicitChildNodes: true,
          label: 'Guida: ${widget.guida.titolo}',
          child: Material(
            elevation: 12,
            borderRadius: BorderRadius.circular(8),
            clipBehavior: Clip.antiAlias,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              GestureDetector(
                onPanUpdate: (d) => setState(() => _pos = pos + d.delta),
                child: MouseRegion(
                  cursor: SystemMouseCursors.move,
                  child: Container(
                    color: tema.colorScheme.primary,
                    padding: const EdgeInsets.fromLTRB(14, 6, 6, 6),
                    child: Row(children: [
                      Icon(Icons.help_outline, color: tema.colorScheme.onPrimary),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(widget.guida.titolo,
                            style: tema.textTheme.titleMedium?.copyWith(color: tema.colorScheme.onPrimary)),
                      ),
                      IconButton(
                        tooltip: 'Chiudi la guida',
                        icon: Icon(Icons.close, color: tema.colorScheme.onPrimary),
                        onPressed: widget.onChiudi,
                      ),
                    ]),
                  ),
                ),
              ),
              Expanded(
                child: ListView(padding: const EdgeInsets.all(16), children: [
                  for (final p in widget.guida.paragrafi)
                    Padding(padding: const EdgeInsets.only(bottom: 10), child: Text(p, style: tema.textTheme.bodyLarge)),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}

/// Guida di una voce di menu: il suo suggerimento e, sotto, la guida della [sezione].
Guida guidaVoce(String etichetta, {Guida? sezione}) {
  final pulita = etichetta.replaceAll(RegExp(r'\s*\(.*\)$'), '').trim();
  return Guida(pulita, [
    '${suggerimentoDi(pulita)}.',
    if (sezione != null && sezione.titolo != pulita) ...['Sezione «${sezione.titolo}»:', ...sezione.paragrafi],
  ]);
}

/// Segna una parte della pagina per la [ModalitaGuida]: un clic in modalità guida dentro
/// [child] apre [guida] (la marca più interna vince). [sezione] true: la marca è una barra
/// (BarraSchede, BarraSecondaria) e la sua guida vale anche per i controlli sotto di essa che non
/// hanno una guida propria. [guida] null: il clic annulla la modalità (il pulsante «Guida»).
///
/// Fuori dalla modalità guida non cambia niente: né l'aspetto né i clic.
class MarcaGuida extends SingleChildRenderObjectWidget {
  const MarcaGuida({super.key, required this.guida, this.sezione = false, super.child});

  final Guida Function()? guida;
  final bool sezione;

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderMarcaGuida(guida, sezione);

  @override
  void updateRenderObject(BuildContext context, RenderObject renderObject) {
    (renderObject as _RenderMarcaGuida)
      ..guida = guida
      ..sezione = sezione;
  }
}

/// Testo della guida di un controllo (pulsante, casella filtro…): in modalità guida un clic su
/// [child] apre la finestra della guida con [titolo] e [testo].
///
/// ```dart
/// TestoGuida(titolo: 'Vai a scheda', testo: 'Apre la scheda della riga selezionata…', child: pulsante)
/// ```
class TestoGuida extends StatelessWidget {
  const TestoGuida({super.key, required this.testo, this.titolo = 'Guida', required this.child});

  final String testo;
  final String titolo;
  final Widget child;

  @override
  Widget build(BuildContext context) => MarcaGuida(guida: () => Guida(titolo, [testo]), child: child);
}

class _RenderMarcaGuida extends RenderProxyBox {
  _RenderMarcaGuida(this.guida, bool sezione) : _sezione = sezione;

  Guida Function()? guida;
  bool _sezione;

  /// Le barre presenti nella pagina, per la guida della sezione di un clic fuori dalle marche.
  static final sezioni = <_RenderMarcaGuida>{};

  bool get sezione => _sezione;
  set sezione(bool valore) {
    if (valore == _sezione) return;
    _sezione = valore;
    if (attached) valore ? sezioni.add(this) : sezioni.remove(this);
  }

  @override
  void attach(PipelineOwner owner) {
    super.attach(owner);
    if (_sezione) sezioni.add(this);
  }

  @override
  void detach() {
    sezioni.remove(this);
    super.detach();
  }

  @override
  bool hitTest(BoxHitTestResult result, {required Offset position}) {
    if (!size.contains(position)) return false;
    final colpito = hitTestChildren(result, position: position);
    // solo nella ricerca della modalità guida: la marca entra nel percorso anche sopra uno
    // spazio vuoto, senza cambiare chi riceve i clic
    if (colpito || ModalitaGuida._ricerca) result.add(BoxHitTestEntry(this, position));
    return colpito;
  }
}

/// Modalità guida: [avvia] copre la pagina con un velo trasparente (puntatore
/// [SystemMouseCursors.help]) che prende il clic successivo e apre la guida di ciò che c'è sotto
/// ([MarcaGuida], [TestoGuida]; altrimenti la guida della barra più vicina sopra il punto). Esc,
/// un nuovo clic sul pulsante «Guida» o un clic fuori dalle pagine (es. menu di sinistra)
/// annullano; Invio apre la guida della sezione da cui è partita.
class ModalitaGuida {
  ModalitaGuida._();

  /// true mentre la modalità è attiva (il pulsante «Guida» si colora).
  static final attiva = ValueNotifier<bool>(false);

  static OverlayEntry? _velo;
  static OverlayState? _overlay;
  static Guida? _sezione;
  static bool _ricerca = false;

  /// true durante la ricerca delle marche sotto un clic in modalità guida: i controlli
  /// disattivati da [AzioneModifica] (permessi.dart) si lasciano trovare e aprono la loro guida.
  static bool get inRicerca => _ricerca;

  static void avvia(BuildContext context, {Guida? sezione}) {
    annulla();
    chiudiGuida();
    _sezione = sezione;
    _overlay = Overlay.of(context, rootOverlay: true);
    _velo = OverlayEntry(builder: (c) => _Velo(onClic: (p) => _clic(c, p)));
    _overlay!.insert(_velo!);
    // i tasti valgono ovunque sia il fuoco
    HardwareKeyboard.instance.addHandler(_tasto);
    attiva.value = true;
  }

  static void annulla() {
    HardwareKeyboard.instance.removeHandler(_tasto);
    _velo?.remove();
    _velo = null;
    attiva.value = false;
  }

  /// Esc annulla; Invio (o spazio) apre la guida della sezione da cui è partita.
  static bool _tasto(KeyEvent e) {
    if (e is! KeyDownEvent || _velo == null) return false;
    if (e.logicalKey == LogicalKeyboardKey.escape) {
      annulla();
      return true;
    }
    if (e.logicalKey == LogicalKeyboardKey.enter || e.logicalKey == LogicalKeyboardKey.space) {
      final g = _sezione;
      final overlay = _overlay;
      annulla();
      if (g != null && overlay != null && overlay.mounted) _apriIn(overlay, g);
      return true;
    }
    return false;
  }

  /// Le marche sotto [posizione], dalla più interna, con il velo escluso.
  static List<_RenderMarcaGuida> _marche(BuildContext context, Offset posizione) {
    final risultato = HitTestResult();
    _ricerca = true;
    try {
      WidgetsBinding.instance.hitTestInView(risultato, posizione, View.of(context).viewId);
    } finally {
      _ricerca = false;
    }
    return [
      for (final e in risultato.path)
        if (e.target is _RenderMarcaGuida) e.target as _RenderMarcaGuida,
    ];
  }

  /// La guida per un clic in [posizione]; null: clic fuori, si annulla.
  static Guida? guidaIn(BuildContext context, Offset posizione) {
    final marche = _marche(context, posizione);
    if (marche.isNotEmpty) {
      final g = marche.first.guida;
      return g?.call();
    }
    // nessuna marca: la barra visibile più vicina sopra il punto
    _RenderMarcaGuida? migliore;
    Rect? rettangoloMigliore;
    for (final s in _RenderMarcaGuida.sezioni.toList()) {
      if (!s.attached || !s.hasSize || s.guida == null) continue;
      final r = MatrixUtils.transformRect(s.getTransformTo(null), Offset.zero & s.size);
      if (r.bottom > posizione.dy + 1 || posizione.dx < r.left || posizione.dx > r.right) continue;
      // visibile: non dietro un'altra pagina o fuori scena
      if (!_marche(context, r.center).contains(s)) continue;
      if (rettangoloMigliore == null || r.bottom > rettangoloMigliore.bottom) {
        migliore = s;
        rettangoloMigliore = r;
      }
    }
    return migliore?.guida?.call();
  }

  static void _clic(BuildContext context, Offset posizione) {
    final guida = guidaIn(context, posizione);
    // il velo si toglie: prima si prende l'overlay dal suo contesto
    final overlay = Overlay.of(context, rootOverlay: true);
    annulla();
    if (guida != null) _apriIn(overlay, guida);
  }

}

/// Il velo della modalità guida: trasparente per la ricerca delle marche, opaco per i clic.
class _Velo extends StatelessWidget {
  const _Velo({required this.onClic});

  final ValueChanged<Offset> onClic;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return _Trasparente(
      child: MouseRegion(
        cursor: SystemMouseCursors.help,
        child: Listener(
          behavior: HitTestBehavior.opaque,
          onPointerDown: (e) => onClic(e.position),
          child: Align(
            alignment: Alignment.bottomCenter,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Semantics(
                liveRegion: true,
                child: Material(
                  elevation: 6,
                  borderRadius: BorderRadius.circular(20),
                  color: tema.colorScheme.inverseSurface,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                    child: Text(
                      'Guida: fai clic su una voce o su un controllo · Esc annulla · Invio: guida della sezione',
                      style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.onInverseSurface),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Fuori dalla ricerca delle marche si comporta come il figlio; durante la ricerca non c'è.
class _Trasparente extends SingleChildRenderObjectWidget {
  const _Trasparente({super.child});

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderTrasparente();
}

class _RenderTrasparente extends RenderProxyBox {
  @override
  bool hitTest(BoxHitTestResult result, {required Offset position}) =>
      !ModalitaGuida._ricerca && super.hitTest(result, position: position);
}
