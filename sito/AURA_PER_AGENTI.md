# AURA per gli assistenti e gli agenti AI

> **File generato il 01/01/2027** dal sito di documentazione https://aura.statocritico.it/ · Versione di AURA documentata:
> ramo `v1`, novità fino al 31/12/2026 (https://aura.statocritico.it/novita.html) · Indirizzo stabile di questo file: https://aura.statocritico.it/AURA_PER_AGENTI.md · Indice breve:
> https://aura.statocritico.it/llms.txt
>
> Il file si rigenera a ogni aggiornamento del sito, dalle stesse fonti delle pagine (elenco del menu, pagine
> della Guida, codice del server MCP): voci, schede, ancore e strumenti sono sempre quelli pubblicati.

*English summary: AURA ("Azienda USL Risorse e Automazione") is a free/open-source (AGPL-3.0) web application
for the technical office of an Italian public health authority (or any public body): real-estate portfolio
with maps, cadastre and land-registry searches, public contracts with work orders, drafting of
administrative acts from templates, an AI assistant grounded on official in-force Italian law with verified
citations, transparency and anti-corruption, and MCP integration (client and server). This file teaches an AI
assistant what AURA does and how to point users to the right page of the documentation site. The site and
the app are in Italian: answer users in their language and link the Italian pages below.*

Questo file serve a un assistente o a un agente AI che deve **spiegare AURA**, **rispondere alle domande
di chi la usa** o **aiutare a installarla e configurarla**: cosa c'è in ogni voce del menu, le regole del
dominio (contratti, fasi, ordini di lavoro, ruoli, visure), come funzionano l'assistente AI e MCP, i limiti, e
a quale pagina del sito rimandare. Le pagine indicate sono URL assoluti con l'ancora della sezione.

Sezioni: 1. Cos'è AURA · 2. Come rispondere agli utenti · 3. Licenza, codice e come citare · 4. Architettura e servizi · 5. Utenti, gruppi e permessi · 6. Il menu di AURA, voce per voce · 7. Regole di dominio · 8. Assistente AI, modelli e MCP · 9. Installazione in breve · 10. Limiti, cose da sapere e funzioni in arrivo · 11. Glossario · 12. Mappa del sito · 13. Da dove è ricavato questo file

---

## 1. Cos'è AURA

**AURA** significa **Azienda USL Risorse e Automazione**. È un'applicazione web, libera e open source,
per il lavoro dell'**ufficio tecnico di un'azienda sanitaria** (e, in generale, di un ente pubblico che
gestisce immobili, contratti pubblici e atti amministrativi). Questo file descrive la **versione generale**
di AURA, che qualsiasi ente può installare nei propri server; non descrive l'installazione di un ente
specifico.

AURA riunisce in un solo posto:

- **Patrimonio**: sedi dell'ente su mappa e in tabella, ambiti, comuni, padiglioni, catasto, visure
  catastali (accesso con SPID o CIE dell'utente), correzione delle particelle sulla mappa catastale.
- **BIM**: modelli IFC delle sedi nel browser: visualizzatore con le classi da accendere e spegnere, ricerche e quantità,
  spazio carta, tavole con revisioni e stampa massiva in PDF, interferenze e matrici, IDS, codici di locali e asset, rilievi (nuvole di punti),
  confronto fra versioni, approvazioni, segnalazioni BCF, giornale dei lavori, scambio con ACDat (CDE) esterni via OpenCDE, ontologia dell'ente.
- **Contratti**: contratti pubblici con codice, RUP e assistente al RUP, ordini di lavoro (OdL) con
  ordinato e residuo, ruoli (DL, CSE…), cronologia ricostruita dai documenti, ricerca nel testo dei file.
- **Atti**: redazione degli atti da modelli (con controlli e versioni), fasi 00-99 delle cartelle dei
  contratti, libreria normativa aggiornata da Normattiva, controllo degli atti, modelli e checklist.
- **Assistente AI**: chat, assistente specialistico sulle norme vigenti per argomento, documenti caricati,
  citazioni verificate, ricerca nei documenti dei contratti e negli atti.
- **Manutenzione**: per ora l'elenco degli edifici con la mappa 2D/3D (funzioni dedicate in arrivo);
- **Energia**: scheda energetica di ogni sede, APE e diagnosi, interventi di efficientamento, impianti di produzione disegnati sul 3D, contatori e
  consumi, curve di carico, convenzioni e moduli di adesione, CER, GSE, ARERA;
- **Archivi**: importazioni da banche dati pubbliche (ISTAT, MEF, ANNCSU, catasto, ANAC), aggiornamenti
  normativi, monitor di convenzioni e listini, server MCP, fonti dell'assistente specialistico, ricerca web,
  webhook.
- **Trasparenza**: verifiche ANAC, procedimenti (art. 35 d.lgs. 33/2013), anticorruzione, performance,
  pagine pubbliche per il sito dell'ente.
- **Strumenti** e **Amministrazione**: conversione da PDF, ricerche e feedback; ente, accesso (Active
  Directory, Keycloak), strutture, gruppi e permessi, utenti, percorsi, RAG, posta, stato dei servizi,
  riservatezza, Registro IA.

Per chi: RUP e loro assistenti, personale amministrativo, tecnici del patrimonio, manutenzione ed energia,
dirigenti e direzione, referenti di trasparenza e anticorruzione, servizi IT. Le pagine «AURA per…» del sito
descrivono il lavoro di ogni ruolo: https://aura.statocritico.it/per/index.html

AURA è **in sviluppo attivo** («lavori in corso»): alcune funzioni sono segnate come «In arrivo» (vedi la
sezione sui limiti) e le novità escono spesso (https://aura.statocritico.it/novita.html).

---

## 2. Come rispondere agli utenti

Regole per un assistente o un agente AI che risponde a domande su AURA usando questo file.

1. **Rimanda sempre alla pagina precisa del sito**, con l'URL assoluto e l'ancora: ogni scheda e
   sotto-scheda del menu ha la sua ancora nella Guida (elenco completo nella sezione «Il menu di AURA,
   voce per voce»). Esempio: per gli ordini di lavoro
   https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ordini-lavoro; per le visure
   https://aura.statocritico.it/guida/patrimonio.html#visure.
2. **Scegli la pagina giusta secondo la domanda**:
   - «dove si trova / a cosa serve la scheda X» → Guida (`/guida/<voce>.html#<ancora>`);
   - «come si fa…» (un lavoro dall'inizio alla fine) → Manuale (https://aura.statocritico.it/manuale/index.html);
   - «cosa mi serve nel mio lavoro di RUP / amministrativo / tecnico…» → AURA per… (https://aura.statocritico.it/per/index.html);
   - «come lo installo / quali porte / quali variabili del .env» → Installazione (https://aura.statocritico.it/installazione.html)
     e, per sistemisti, AURA per i servizi IT (https://aura.statocritico.it/per/servizi-it.html);
   - «come funziona l'assistente, l'IA, la riservatezza, MCP» → Assistente AI (https://aura.statocritico.it/assistente-ai.html);
   - «da dove comincio» → Avvio rapido (https://aura.statocritico.it/avvio-rapido.html);
   - slide da scaricare per la formazione → Formazione (https://aura.statocritico.it/formazione.html).
3. **Usa i nomi esatti dell'interfaccia** (voci, schede, pulsanti tra virgolette basse: «Crea atto»,
   «Anteprima e conferma…») e i percorsi di menu nella forma `Voce → Scheda → Sotto-scheda`
   (es. Contratti → Assistenti).
4. **Spiega i permessi quando servono**: se un utente «non vede» una scheda o non può modificare, la causa
   di solito è il permesso del suo gruppo (Inattivo = la scheda non compare; Mostra = sola consultazione).
   Lo cambia un amministratore in Amministrazione → Organizzazione → Gruppi (https://aura.statocritico.it/guida/amministrazione.html#gruppi). Un
   pulsante arancio indica una funzione non ancora configurata.
5. **Non inventare.** Se una funzione non è descritta qui o nel sito, dillo («nel sito non è documentata»)
   e suggerisci di scrivere tramite la pagina Contatti (https://aura.statocritico.it/contatti.html) o di guardare le Novità. Non
   promettere funzioni «In arrivo» come disponibili.
6. **Non chiedere né trattare credenziali**: AURA non conserva password di SPID/CIE (l'utente entra ogni volta
   nella pagina dell'Agenzia delle Entrate mostrata dentro AURA); le chiavi dei servizi sono cifrate e non si
   rileggono. Non suggerire di incollare in una chat esterna dati personali o atti riservati.
7. **Ricorda la responsabilità**: le risposte dell'assistente di AURA, e le tue, vanno verificate; la
   responsabilità degli atti resta di chi li firma.
8. **Distingui l'installazione generale da quella dell'ente dell'utente**: gruppi, permessi, argomenti, server
   MCP attivi, modello di IA e cartelle dipendono dalla configurazione dell'ente. Se la risposta dipende da
   lì, dillo e indica a chi chiedere (l'amministratore di AURA dell'ente).
9. **Lingua e tono**: rispondi nella lingua dell'utente (di solito italiano), con frasi brevi e operative.
10. **Per i dati**: il sito non contiene dati reali; gli esempi (ente «Azienda USL di Esempio», codici,
    persone) sono di fantasia. Non presentare gli esempi come dati veri.

**Esempi di risposta**

- *«Non vedo la scheda Visure.»* → Patrimonio → Visure compare solo se il tuo gruppo ha «Usa» o «Mostra» sulla
  scheda (permesso `patrimonio.visure`); per accedere all'Agenzia e scaricare serve «Usa». Chiedi
  all'amministratore di AURA del tuo ente (Amministrazione → Organizzazione → Gruppi). Guida:
  https://aura.statocritico.it/guida/patrimonio.html#visure
- *«Come chiamo il secondo ordine di lavoro del contratto 26L05?»* → «26L05 OdL 02»: codice del contratto,
  «OdL», numero a due cifre. https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ordini-lavoro
- *«In quale cartella metto il verbale di consegna lavori?»* → `47_Consegna`, fase gestita dal RUP (e dal suo
  assistente). https://aura.statocritico.it/guida/atti.html#fasi-esecuzione
- *«Posso usare AURA da Claude o da un altro programma?»* → Sì, con il server MCP di AURA: crea una chiave
  dal menu utente → Chiavi per strumenti MCP e collega il programma a `/api/v1/mcp`; gli strumenti sono di sola
  lettura e rispettano i tuoi permessi. https://aura.statocritico.it/assistente-ai.html#mcp-server

---

## 3. Licenza, codice e come citare

- **Licenza**: GNU Affero General Public License v3 o successiva (SPDX `AGPL-3.0-or-later`), file `LICENSE`;
  termini aggiuntivi (sezione 7: attribuzione, indicazione delle versioni modificate) nel file `NOTICE`.
  Dettagli e obblighi: https://aura.statocritico.it/licenza.html
- **Codice**: https://github.com/StatoCritico/AURA (ramo principale `v1`).
- **Origine**: AURA è una versione modificata di **atti-pa** di Francesco Bertozzi
  (https://github.com/francesco74/atti-pa) e ne usa la libreria pa-common; la mappa del patrimonio riprende
  parti di **EuGEnio** (https://eugenio.statocritico.it). Il riconoscimento compare anche nell'app (menu utente → Informazioni e
  licenza; in fondo ad Amministrazione), insieme a quelli a BetterCallClaude Italia, a MikeOSS
  (open-legal-products, https://github.com/open-legal-products/mike), a Visura API (zornade,
  https://github.com/zornade/visura-api), a SearXNG (https://github.com/searxng/searxng) e a That Open Company (That Open Engine e
  Fragments, MIT, https://github.com/ThatOpen; web-ifc, MPL-2.0). AURA **non** è un prodotto di That Open Company né è
  approvata da loro, e non usa la loro piattaforma commerciale. Gli indici ISTAT arrivano da istat_mcp_server
  (Vincenzo Patruno e Andrea Borruso, onData, https://github.com/ondata/istat_mcp_server, MIT).
- **Cosa si può fare**: installare, usare, studiare, adattare e ridistribuire AURA senza pagare licenze.
  **Obbligo principale**: chi offre in rete una versione modificata (anche solo ai colleghi dell'ente) deve
  rendere disponibile agli utenti il codice delle modifiche (art. 13 AGPL), con la stessa licenza.
- **Nessuna garanzia** (artt. 15-16 AGPL).
- **Componenti e dati di terzi** con licenze proprie (Normattiva CC BY 4.0, open data ANAC CC BY-SA 4.0,
  ISTAT/MEF/ANNCSU/cartografia catastale/ortofoto AGEA CC BY 4.0, OpenStreetMap ODbL, MikeOSS, visura-api,
  SearXNG e PyMuPDF AGPL, That Open Engine, Fragments, three.js e three-mesh-bvh MIT, web-ifc MPL-2.0, server MCP con licenza MIT): elenco in https://aura.statocritico.it/licenza.html#terze-parti
- **Come citare**: «AURA – Azienda USL Risorse e Automazione, software libero AGPL-3.0, https://github.com/StatoCritico/AURA», con il
  link alla pagina del sito usata come fonte.
- **Contatti**: modulo in https://aura.statocritico.it/contatti.html (apre il programma di posta con il messaggio precompilato).
  Progetti affini: EuGEnio (https://eugenio.statocritico.it) e Pseudomania (https://pseudomania.statocritico.it, pseudonimizzazione di documenti
  prima di un'IA esterna; non integrato in AURA).

---

## 4. Architettura e servizi

AURA è un insieme di contenitori Docker (Docker Compose; manifest per Kubernetes in `deploy/k8s/`)
installati sui server dell'ente. Immagini `ghcr.io/statocritico/aura-<componente>` (pubblicate a ogni release, tag `v*`), oppure costruite dal clone
con `docker compose build` (`AURA_VERSIONE=locale`). Gli utenti usano solo il browser: sui PC non si installa niente.
Un'installazione può servire più enti, ciascuno sul proprio sottodominio. Dettagli: https://aura.statocritico.it/installazione.html#architettura

| Servizio | A cosa serve | Profilo |
|---|---|---|
| `caddy` | unico servizio esposto (porte 80 e 443): HTTPS con certificati Let's Encrypt, `/api` all'API, il resto all'app | – |
| `frontend` | app web (Flutter, servita da nginx) | – |
| `api` | API di tutte le funzioni, pagine pubbliche, AURA come server MCP (`/api/v1/mcp`) | – |
| `worker` | lavori in coda e notturni: verifiche degli atti, trasparenza, assistente specialistico, monitor, indicizzazione dei documenti | – |
| `converter`, `converter-consumatore` | conversione dei documenti con LibreOffice (PDF, PDF/A, DOCX, testo) | – |
| `mysql`, `rabbitmq` | database e code dei lavori, solo nella rete interna | – |
| `normattiva-sync` | aggiornamento dei testi delle norme da Normattiva ogni notte alle 03:30 | – (profilo `job` solo nella prova su un PC) |
| `visure` | visure catastali da SISTER o Consultazione personale con SPID/CIE dell'utente | `visure` |
| `mcp-normattiva-adellorto` | server MCP di Normattiva | `mcp` |
| `mcp-istat` | server MCP dell'ISTAT di onData (MIT): indice FOI dei canoni di locazione | `mcp` |
| `mcp-specialistica` | server MCP dell'assistente specialistico (fonti per argomento) | `mcp` |
| `phpmyadmin` | consultazione del database, solo su richiesta | `strumenti` |

Servizi **esterni** che l'ente collega se vuole: un **modello linguistico** interno (Ollama, vLLM,
llama.cpp, gateway compatibile OpenAI) o esterno (OpenAI, Google Gemini, Anthropic), un modello di
**embedding** per la ricerca per significato, un **RAG** (archivio documentale con OCR, progetto separato
collegato via API), **Active Directory** (LDAPS) o **Keycloak** (OIDC) per l'accesso, un server di **posta**
(SMTP), la cartella condivisa **CONTRATTI** montata sul server.

Verifica di funzionamento: `GET /api/v1/health`, `GET /api/v1/ready` e, nell'app, Amministrazione → Stato
dei servizi (https://aura.statocritico.it/guida/amministrazione.html#stato-servizi), che controlla database, coda, modelli, RAG, server
MCP, visure, catasto, cartella dei contratti, spazio e posta, con impatto e rimedio.

Rete, porte e domini in uscita da consentire: https://aura.statocritico.it/installazione.html#rete e https://aura.statocritico.it/per/servizi-it.html#rete-server-sito

---

## 5. Utenti, gruppi e permessi

- **Menu**: a sinistra le **voci** (in quest'ordine: AURA-Home, Patrimonio, Contratti, Atti, Procedimento, Contabilità, BIM, Affitti, Manutenzione,
  Prev. incendi, Energia, Archivi, Trasparenza, Strumenti, Amministrazione); in alto la barra delle **schede** della voce;
  dentro alcune schede una seconda riga con sotto-voci, filtri ed «Elenco / Scheda singola». In basso a
  sinistra il **menu utente** (avatar).
- **Gruppi**: ogni utente appartiene a **un** gruppo. Gruppi predefiniti: **Admin**, **Amministrativi**,
  **RUP**, **Tecnici**, **Energia**, **Provveditore**, **Patrimonio**, **Visitatori**. L'ente può crearne altri. Admin ha
  sempre tutto e non si elimina. Chi entra la prima volta con Active Directory o Keycloak finisce in
  **Visitatori**; l'amministratore lo sposta nel gruppo giusto (Amministrazione → Organizzazione → Utenti). I gruppi di AURA
  oggi non vengono dai gruppi di Active Directory o Keycloak.
- **Permesso per scheda** (Amministrazione → Organizzazione → Gruppi, matrice gruppi × voci; https://aura.statocritico.it/guida/amministrazione.html#gruppi):
  - **Usa** (pulsante blu): uso completo, modifiche comprese;
  - **Mostra** (verde): sola consultazione, le modifiche sono disattivate;
  - **Inattivo** (grigio): la scheda non compare.
  Le voci senza schede (AURA-Home) hanno il permesso sulla voce. Una voce compare se
  almeno una sua scheda compare; nella matrice la cella della voce mostra «Misto» se le schede hanno permessi
  diversi. Un pulsante **arancio** («non configurata») indica una funzione a cui manca configurazione:
  l'amministratore vede che cosa manca e dove si configura.
- **Permessi iniziali** dei gruppi diversi da Admin: Strumenti «Usa» per tutti (Visitatori compresi; le righe «Macro» di ogni voce per loro sono «Inattivo», per gli altri «Usa» dove la voce si vede),
  Archivi e Amministrazione «Inattivo», Affitti «Usa» per Patrimonio e «Inattivo» per gli altri, tutto il resto «Mostra». Le schede di BIM partono dal permesso che il gruppo ha su
  Patrimonio → Sedi; BIM → ACDat e BIM → Configurazione solo Admin.
- **Ruoli interni** derivati dal gruppo (decidono alcune schede di Atti e Trasparenza):
  Amministrativi = redattore, trasparenza, referente anticorruzione, responsabile performance;
  RUP = redattore, controllore, referente anticorruzione; Tecnici, Energia e Patrimonio = redattore;
  Provveditore = redattore, controllore, gestore dei modelli.
- **Amministratori**: secondo fattore obbligatorio (codice TOTP e 10 codici di recupero), qualunque sia
  l'accesso. Password di almeno 16 caratteri (8 per gli altri utenti locali).
- **Accesso**: utenti locali (l'utente `admin` resta sempre come riserva), **Active Directory** (LDAPS, porta
  636, certificato della CA del dominio), **Keycloak** (OIDC, client confidential con PKCE S256). Si
  configurano in Amministrazione → Accesso: https://aura.statocritico.it/guida/amministrazione.html#accesso
- **Modalità guida** dell'app: il pulsante «Guida» a destra dell'ultima scheda; poi un clic su un controllo ne
  apre la spiegazione (https://aura.statocritico.it/guida/index.html#modalita-guida).

---

## 6. Il menu di AURA, voce per voce

Elenco **completo** delle voci, delle schede e delle sotto-schede dell'app, nello stesso ordine
dell'interfaccia. Per ciascuna: a cosa serve, il codice del permesso (in Amministrazione → Organizzazione → Gruppi), chi la
vede, i comandi principali e l'URL della sezione della Guida da indicare all'utente. Le voci segnate
**[In arrivo]** non sono ancora disponibili. Salvo diversa indicazione, una scheda la vedono i gruppi con
«Usa» (modifica) o «Mostra» (sola consultazione) su quella scheda, e Admin ha sempre «Usa». Pannello completo del menu sul sito: https://aura.statocritico.it/guida/index.html#menu

### AURA-Home

Pagina iniziale dopo l'accesso: saluto, messaggio dell'amministratore, le cose da fare (atti, proposte, avvisi normativi) con la voce del menu dove si fanno e i moduli a cui hai accesso.

- Guida: https://aura.statocritico.it/guida/home.html
- Chi la vede: Tutti i gruppi con permesso sulla voce «AURA-Home» (predefinito «Mostra»); se un utente non ha nessun'altra voce la vede comunque.
- Comandi: Apri un modulo dalle schede «I tuoi moduli» · Apri una cosa da fare · Scadenze nel calendario
- Schede (1): Scadenzario

#### AURA-Home → Scadenzario

- A cosa serve: Tutte le scadenze di AURA in un elenco solo o in un calendario: ognuno vede quelle delle sue schede.
- Permesso: `home`
- Chi la vede: Tutti; ogni riga chiede il permesso sulla scheda da cui viene.
- Comandi: Rinvia · Assegna · Aggiungi una scadenza · Scarica
- Guida: https://aura.statocritico.it/guida/home.html#scadenzario

### Patrimonio

Le sedi dell'ente su mappa e in tabella, la correzione delle particelle, ambiti, comuni, padiglioni, unità catastali e visure.

- Guida: https://aura.statocritico.it/guida/patrimonio.html
- Schede (9): Mappa, Sedi, Identifica, Ambiti, Comuni, Padiglioni, Catasto, Visure, Rendicontazioni

#### Patrimonio → Mappa

- A cosa serve: Mappa delle sedi con ortofoto, confini amministrativi, particelle catastali ed edifici; viste 2D, 3D e Modello.
- Permesso: `patrimonio.mappa`
- Comandi: Livelli (pannello a fianco) · Filtra per ambito · Inquadra le sedi · nomi e codici delle sedi fino a un livello · 2D / 3D / Modello · clic su una sede: scheda sintetica con la freccia verso la scheda della sede
- Guida: https://aura.statocritico.it/guida/patrimonio.html#mappa
- Sotto-schede:
  - **Livelli**: Sfondo (ortofoto, mappa OpenStreetMap), confini e nomi dei comuni, sedi per tipo e categoria, sedi dismesse, contorni delle sedi, particelle catastali e contorni degli edifici. → https://aura.statocritico.it/guida/patrimonio.html#mappa-livelli
  - **2D, 3D e Modello**: 2D classica; 3D con gli edifici in rilievo dove ci sono gli archivi degli edifici; Modello con tetti e finestre indicative. → https://aura.statocritico.it/guida/patrimonio.html#mappa-viste
  - **Scheda sintetica della sede**: Si apre con un clic su una sede: dati principali e freccia per la scheda completa in Sedi. → https://aura.statocritico.it/guida/patrimonio.html#mappa-scheda-sintetica

#### Patrimonio → Sedi

- A cosa serve: Edifici, terreni e raggruppamenti: elenco e scheda di ogni sede, con superfici, catasto e padiglioni.
- Permesso: `patrimonio.sedi`
- Comandi: Filtri Ambito e Comune · Elenco / Scheda singola · Vai a scheda · Catasto della sede · Padiglioni · Correggi sulla mappa
- Guida: https://aura.statocritico.it/guida/patrimonio.html#sedi
- Sotto-schede:
  - **Immobili**: Edifici in uso, non dismessi. → https://aura.statocritico.it/guida/patrimonio.html#sedi-immobili
  - **Terreni**: Terreni dell'ente. → https://aura.statocritico.it/guida/patrimonio.html#sedi-terreni
  - **Immobili da reddito**: Immobili e terreni che rendono all'ente (locazioni attive, affitti). → https://aura.statocritico.it/guida/patrimonio.html#sedi-reddito
  - **Fabbricati dismessi**: Edifici non più in uso. → https://aura.statocritico.it/guida/patrimonio.html#sedi-dismessi
  - **Superfici**: Nella scheda di una sede, accanto a Generale: tutte le superfici con definizione, valore e uno schema dell'edificio. → https://aura.statocritico.it/guida/patrimonio.html#sedi-superfici

#### Patrimonio → Identifica

- A cosa serve: Correzione delle particelle catastali di una sede scegliendole direttamente sulla mappa catastale.
- Permesso: `patrimonio.identifica`
- Chi la vede: Per confermare serve «Usa».
- Comandi: Sede da correggere (codice o nome) · clic su una particella: aggiunge o toglie · Maiuscolo + trascinamento: selezione a rettangolo · Subalterni (es. 1-5, 8) · Punto al centro della mappa · Anteprima e conferma… · Annulla le scelte · Chiedi le visure delle particelle aggiunte
- Guida: https://aura.statocritico.it/guida/patrimonio.html#identifica

#### Patrimonio → Ambiti

- A cosa serve: Gli ambiti territoriali in cui l'ente divide le sedi, con i loro dati.
- Permesso: `patrimonio.ambiti`
- Comandi: Elenco / Scheda singola · Vai a scheda · Riga (nuova) · Filtro (frecce nelle intestazioni) · Scarica (Excel, LibreOffice, CSV) / Reimporta il foglio modificato
- Guida: https://aura.statocritico.it/guida/patrimonio.html#ambiti

#### Patrimonio → Comuni

- A cosa serve: Comuni con il loro ambito e il codice ISTAT.
- Permesso: `patrimonio.comuni`
- Comandi: Filtro per ambito · Elenco / Scheda singola · Vai a scheda
- Guida: https://aura.statocritico.it/guida/patrimonio.html#comuni

#### Patrimonio → Padiglioni

- A cosa serve: Padiglioni e blocchi delle sedi divise in più edifici.
- Permesso: `patrimonio.padiglioni`
- Comandi: Filtro Sede (solo divise in padiglioni) · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/patrimonio.html#padiglioni

#### Patrimonio → Catasto

- A cosa serve: Unità catastali delle sedi: foglio, particella, subalterno, categoria, rendita e superficie catastale.
- Permesso: `patrimonio.catasto`
- Comandi: Filtro Sede · Elenco / Scheda singola · Riga (nuova) · Scarica (Excel, LibreOffice, CSV)
- Guida: https://aura.statocritico.it/guida/patrimonio.html#catasto

#### Patrimonio → Visure

- A cosa serve: Accesso all'area riservata dell'Agenzia delle Entrate con il tuo SPID o la tua CIE, scarico delle visure aggiornate e storiche, planimetrie e mappe, archivio per sede e allineamento dei dati catastali.
- Permesso: `patrimonio.visure`
- Chi la vede: Per accedere all'Agenzia e scaricare serve «Usa».
- Comandi: Canale (SISTER dell'ente / Consultazione personale) · Apri l'accesso · Indietro · Ricarica · Esci · Scarica (N sedi) · Scarica tutti i miei immobili · Ferma · Nuovo scarico · Leggi la cartella · Aggiorna il catasto
- Guida: https://aura.statocritico.it/guida/patrimonio.html#visure
- Sotto-schede:
  - **Accedi**: Scelta del canale e accesso con SPID o CIE nella pagina dell'Agenzia mostrata dentro AURA; AURA non salva le credenziali. → https://aura.statocritico.it/guida/patrimonio.html#visure-accedi
  - **Scarica**: Sedi, documenti (visura aggiornata e storica in PDF e XML, planimetrie, elaborato planimetrico, mappa) e catasto (fabbricati, terreni); i file vanno nella cartella delle visure per ambito e sede. → https://aura.statocritico.it/guida/patrimonio.html#visure-scarica
  - **Archivio**: I documenti archiviati di una sede (aggiornata, storica, mappe) o le tue prove della Consultazione personale. → https://aura.statocritico.it/guida/patrimonio.html#visure-archivio
  - **Allinea dati**: Legge le visure della cartella, mostra le differenze con il catasto e aggiorna le unità catastali dopo l'anteprima. → https://aura.statocritico.it/guida/patrimonio.html#visure-allinea

#### Patrimonio → Rendicontazioni **[In arrivo]**

- A cosa serve: Rendicontazioni del patrimonio.
- Permesso: `patrimonio.rendicontazioni`
- Guida: https://aura.statocritico.it/guida/patrimonio.html#rendicontazioni

### Programmazione

Uno sguardo d'insieme sui contratti per la direzione e il registro dei finanziamenti, con quote, scadenze e rendicontazione.

- Guida: https://aura.statocritico.it/guida/programmazione.html
- Schede (2): Cruscotto, Finanziamenti

#### Programmazione → Cruscotto

- A cosa serve: Come vanno tutti i contratti: importo totale, contabilizzato, pagato, in ritardo e tre semafori (tempi, costi, documenti) con il motivo.
- Permesso: `programmazione.cruscotto`
- Chi la vede: Come la scheda Contratti, finché l'amministratore non cambia i Gruppi.
- Comandi: filtri · Scarica la tabella · Pagina per la riunione (PDF) · Soglie (amministratore)
- Guida: https://aura.statocritico.it/guida/programmazione.html#cruscotto

#### Programmazione → Finanziamenti

- A cosa serve: Fonti, quote sui contratti, scadenze e documenti da rendicontare; impegnato, liquidato e pagato letti da contratti e fatture.
- Permesso: `programmazione.finanziamenti`
- Chi la vede: Come la scheda Contratti, finché l'amministratore non cambia i Gruppi.
- Comandi: Importa da Excel · Scarica · scelta della fonte di una fattura · Rendicontazione
- Guida: https://aura.statocritico.it/guida/programmazione.html#finanziamenti

### Contratti

Contratti dell'ente (diretti, accordi quadro, applicativi, gare, global service) con ordini di lavoro, ruoli, cronologia e documenti; vocabolari, operatori economici, RUP e assistenti al RUP.

- Guida: https://aura.statocritico.it/guida/contratti.html
- Schede (11): Contratti, Nuovi affidamenti, Garanzie e polizze, Subappalti, Tipi di contratto, Codici, Tipi di ruolo, Classificazioni, Categorie, Operatori, Assistenti

#### Contratti → Contratti

- A cosa serve: Tutti i contratti divisi per famiglia, con filtri e la scheda di ogni contratto.
- Permesso: `contratti.contratti`
- Comandi: lettere della categoria (interruttori) / Tutte · filtri anno, classificazione, fase, operatore · Elenco / Scheda singola · Crea atto · Aggiungi contratto · Vai a scheda (in alto o tasto destro)
- Guida: https://aura.statocritico.it/guida/contratti.html#contratti
- Sotto-schede:
  - **Diretti**: Affidamenti diretti e servizi professionali, anche senza tipo. → https://aura.statocritico.it/guida/contratti.html#contratti-diretti
  - **Accordi quadro**: Accordi quadro (codice AQNN) con i loro contratti applicativi. → https://aura.statocritico.it/guida/contratti.html#contratti-accordi-quadro
  - **Contratti applicativi**: Contratti applicativi (codice AQNNCANN) con gli ordini di lavoro. → https://aura.statocritico.it/guida/contratti.html#contratti-applicativi
  - **Gare**: Gare (codice AAGNN, es. 27G01), con gli ordini di lavoro. → https://aura.statocritico.it/guida/contratti.html#contratti-gare
  - **Global**: Global service (codice GSNN, es. GS04), con gli ordini di lavoro. → https://aura.statocritico.it/guida/contratti.html#contratti-global
  - **Scheda del contratto**: Si apre con «Vai a scheda»: schede annidate secondo la famiglia del contratto. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto
    - **Dati**: Tutti i campi del contratto, modificabili tranne codice, anno, categoria, progressivo e sigla (fissi dalla creazione); pulsante «Crea atto». → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-dati
    - **CIG e CUP**: I CIG e i CUP del contratto, uno principale ciascuno, con il controllo dei codici. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-cig-cup
    - **Ordini di lavoro**: Ordini di lavoro (OdL) del contratto, ciascuno con progetto, avvio, importo, ordinato e residuo; nome come «AQ03CA04 OdL 02» o «26L05 OdL 01». Sostituiscono gli interventi (tutti i contratti tranne accordi quadro e servizi professionali). → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ordini-lavoro
    - **Contratti applicativi**: Solo negli accordi quadro: i contratti applicativi con numero di OdL, ordinato e residuo. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-applicativi
    - **Ruoli**: Persone che ricoprono i ruoli del contratto (DL, CSE, collaudatore…). → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ruoli
    - **Ruoli coperti**: Solo nei servizi professionali: i ruoli che il professionista copre in altri contratti. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ruoli-coperti
    - **Cronologia**: Eventi del contratto dai dati e dai documenti delle cartelle di fase, per anno, con la fonte, i conflitti e le lacune; esportazione CSV e DOCX. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-cronologia
    - **Documenti**: Ricerca nel testo dei documenti della cartella del contratto, con estratti citabili. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-documenti
    - **Storico**: Tutte le modifiche del contratto, campo per campo, con chi le ha fatte. → https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-storico

#### Contratti → Nuovi affidamenti

- A cosa serve: Il modulo RUP degli affidamenti diretti: il RUP lo prepara e lo invia, l'ufficio amministrativo conferma il titolo, sceglie CPV e CCNL e crea il contratto.
- Permesso: `contratti.proposte`
- Guida: https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti
- Sotto-schede:
  - **Modulo del RUP**: Più affidamenti in parallelo; la scheda mostra solo i campi della natura della prestazione e calcola gli importi; Salva e Invia all'ufficio. → https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-modulo
  - **Da attivare**: Per gli attivatori (permesso Presa in carico): prendi in carico, assegna, respingi, titolo, CPV, CCNL e Crea contratto. → https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-da-attivare
  - **Scelta del CPV**: Finestra Proposte di AURA, Cerca e Albero, con i codici non selezionabili in grigio. → https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-cpv
  - **Scelta del CCNL**: Finestra Proposte di AURA, Cerca e Per settore sull'Archivio dei contratti collettivi del CNEL. → https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-ccnl

#### Contratti → Garanzie e polizze

- A cosa serve: Registro delle garanzie, importo dovuto e svincolo con formula e norma, controlli ed esame delle polizze.
- Permesso: `contratti.garanzie`
- Chi la vede: Come la scheda Contratti, finché l'amministratore non cambia i Gruppi.
- Comandi: Importa da Excel · Esamina una polizza · Svincolo · Integrazione
- Guida: https://aura.statocritico.it/guida/contratti.html#garanzie
- Sotto-schede:
  - **Registro**: Le garanzie dei contratti, in una griglia. → https://aura.statocritico.it/guida/contratti.html#garanzie-registro
  - **Calcoli**: Importo dovuto e svincolo, con formula e norma. → https://aura.statocritico.it/guida/contratti.html#garanzie-calcoli
  - **Controlli**: Importi insufficienti, scadenze, garanzie mancanti. → https://aura.statocritico.it/guida/contratti.html#garanzie-controlli
  - **Esame delle polizze**: Lettura di una polizza clausola per clausola. → https://aura.statocritico.it/guida/contratti.html#garanzie-esame

#### Contratti → Subappalti

- A cosa serve: Istanze di subappalto e subaffidamenti: termini, documenti, somme, controlli e lettere.
- Permesso: `contratti.subappalti`
- Chi la vede: Come la scheda Contratti, finché l'amministratore non cambia i Gruppi.
- Comandi: Importa da Excel · Documenti e lettere
- Guida: https://aura.statocritico.it/guida/contratti.html#subappalti
- Sotto-schede:
  - **Registro**: Subappalti e subaffidamenti. → https://aura.statocritico.it/guida/contratti.html#subappalti-registro
  - **Istanze**: Termine e giorni rimasti. → https://aura.statocritico.it/guida/contratti.html#subappalti-istanze
  - **Documenti**: Documenti ricevuti per istanza. → https://aura.statocritico.it/guida/contratti.html#subappalti-documenti
  - **Somme**: Totali per contratto e categoria. → https://aura.statocritico.it/guida/contratti.html#subappalti-somme
  - **Controlli**: Che cosa manca o non torna. → https://aura.statocritico.it/guida/contratti.html#subappalti-controlli
  - **Elenco documenti**: I documenti che l'ufficio chiede. → https://aura.statocritico.it/guida/contratti.html#subappalti-elenco-documenti

#### Contratti → Tipi di contratto

- A cosa serve: Affidamento diretto, accordo quadro, contratto applicativo, gara, global service… Le sigle AQ, CA, BG e GS decidono il codice del contratto.
- Permesso: `contratti.tipi`
- Comandi: Nuova voce · Elimina (chiude il tipo, che resta sui contratti)
- Guida: https://aura.statocritico.it/guida/contratti.html#tipi

#### Contratti → Codici

- A cosa serve: Le versioni del codice dei contratti pubblici: ogni contratto tiene quella vigente quando è nato, e i modelli di atto la seguono.
- Permesso: `contratti.codici`
- Comandi: Nuova voce · Elimina (solo se non assegnato)
- Guida: https://aura.statocritico.it/guida/contratti.html#codici

#### Contratti → Tipi di ruolo

- A cosa serve: Ruoli nei contratti (DL, CSE, collaudatore…), con i nomi alternativi con cui vengono riconosciuti.
- Permesso: `contratti.tipi_ruolo`
- Comandi: Nuova voce · Elimina
- Guida: https://aura.statocritico.it/guida/contratti.html#tipi-ruolo

#### Contratti → Classificazioni

- A cosa serve: Classificazioni funzionali dei contratti e degli ordini di lavoro.
- Permesso: `contratti.classificazioni`
- Comandi: Nuova voce · Elimina (chiude)
- Guida: https://aura.statocritico.it/guida/contratti.html#classificazioni

#### Contratti → Categorie

- A cosa serve: Lavori, forniture, servizi, servizi professionali…: la lettera del codice del contratto (valori fissi).
- Permesso: `contratti.categorie`
- Chi la vede: Tutti i gruppi con permesso sulla scheda: sempre in sola lettura.
- Guida: https://aura.statocritico.it/guida/contratti.html#categorie

#### Contratti → Operatori

- A cosa serve: Imprese, professionisti ed enti dei contratti, con ricerca libera e filtro per tipo.
- Permesso: `contratti.operatori`
- Comandi: Nuovo operatore · Importa operatori (CSV/xlsx) · Scarica CSV (operatori presenti / modello vuoto) · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/contratti.html#operatori

#### Contratti → Assistenti

- A cosa serve: Associazioni contratto–assistente al RUP: ogni RUP associa a ciascun suo contratto un assistente scelto tra i RUP, che ha sul contratto gli stessi poteri del RUP.
- Permesso: `contratti.assistenti`
- Chi la vede: Il RUP del contratto per i propri contratti e gli amministratori per tutti; la scheda nasce con lo stesso permesso del gruppo su Contratti. In sola lettura i contratti di cui sei assistente.
- Comandi: caselle a discesa ricercabili Contratto e Assistente · Conferma · Cambia · Togli
- Guida: https://aura.statocritico.it/guida/contratti.html#assistenti

### Atti

Redazione guidata degli atti dai modelli, l'assistente con l'intelligenza artificiale, fasi dei contratti, libreria normativa, controllo successivo degli atti, modelli e checklist.

- Guida: https://aura.statocritico.it/guida/atti.html
- Schede (10): I miei atti, Assistente, Fasi, Libreria normativa, Tabelle, Linee guida, Relazioni, Controllo atti, Accesso agli atti, Modelli e checklist

#### Atti → I miei atti

- A cosa serve: Gli atti che stai scrivendo, filtrabili per RUP e per contratto; un atto nuovo si salva nella cartella del contratto e della fase.
- Permesso: `atti.miei_atti`
- Chi la vede: Utenti con ruolo di redattore (gruppi Amministrativi, RUP, Tecnici, Energia, Provveditore, Patrimonio) e permesso sulla scheda. Admin e Amministrativi vedono gli atti di tutti; un RUP i suoi e quelli dei contratti di cui è RUP o assistente; gli altri i propri.
- Comandi: Nuovo atto · filtri RUP e Contratto · Aggiorna · Elimina (secondo la gestione della fase)
- Guida: https://aura.statocritico.it/guida/atti.html#miei-atti
- Sotto-schede:
  - **Nuovo atto**: Per un contratto o libero: fase, modello, codice dei contratti pubblici, ordine di lavoro, cartella e sottocartella. → https://aura.statocritico.it/guida/atti.html#miei-atti-nuovo-atto
  - **Redazione dell'atto**: Domande iniziali e le 4 fasi dell'atto a sinistra, atto completo a destra aggiornato mentre si scrive; capoversi correggibili, verifiche, «Riscrivi», «Aggiungi riferimenti dalla libreria normativa», «Scarica il documento». → https://aura.statocritico.it/guida/atti.html#miei-atti-editor
  - **Versioni**: Cronologia delle versioni dell'atto: impronta, confronto, verifica del file nella cartella e ripristino. → https://aura.statocritico.it/guida/atti.html#miei-atti-versioni

#### Atti → Assistente

- A cosa serve: Chat con l'assistente: scrive e rivede testi, riassume e risponde sui documenti che carichi; per argomento risponde sulle norme ufficiali vigenti citandone gli estremi.
- Permesso: `atti.assistente`
- Chi la vede: Tutti gli utenti dell'ente con il modulo assistente e permesso sulla scheda.
- Comandi: Nuova conversazione · Carica · Riassumi · Confronta · Estrai… · Argomento (Generale, Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, Energia, Sicurezza sul lavoro, Impianti, Sanità, Urbanistica, Fisco) · Regione · Integra con il RAG · Integra con ricerche su internet · Cerca anche in: · Riprova · Copia la risposta · Invia
- Guida: https://aura.statocritico.it/guida/atti.html#assistente
- Sotto-schede:
  - **Argomenti e fonti**: Assistente specialistico: risposte sulle norme vigenti e sui documenti dell'argomento, con gli estremi e l'elenco delle fonti usate; normativa regionale e bandi aperti della regione scelta. → https://aura.statocritico.it/guida/atti.html#assistente-argomenti
  - **Documenti caricati**: Delibere, determine, leggi o altri documenti caricati nella conversazione; le domande usano solo quelli selezionati. → https://aura.statocritico.it/guida/atti.html#assistente-documenti
  - **Cerca anche in**: Ricerca nei documenti di un contratto o nei tuoi atti, con estratti citabili. → https://aura.statocritico.it/guida/atti.html#assistente-cerca-anche-in
  - **Citazioni verificate**: Ogni citazione è un pulsante con l'esito della verifica sul testo del documento (verificata, con tolleranza, in un'altra parte, non verificata). → https://aura.statocritico.it/guida/atti.html#assistente-citazioni
  - **Riassumi, Confronta, Estrai**: Azioni sui documenti selezionati. → https://aura.statocritico.it/guida/atti.html#assistente-azioni

#### Atti → Fasi

- A cosa serve: Le fasi 00-99 dei contratti, cioè le sottocartelle dell'archivio: Affidamento 00-29, Progettazione 30-39, Esecuzione 40-60, Chiusura 91-98, Archivio 99; per ognuna chi gestisce ed elimina gli atti.
- Permesso: `atti.fasi`
- Chi la vede: Redattori, controllori e gestori dei modelli in consultazione; le modifica l'amministratore.
- Comandi: Nuova fase · Modifica · Elimina
- Guida: https://aura.statocritico.it/guida/atti.html#fasi
- Sotto-schede:
  - **Affidamento (00-29)**: Fasi gestite dagli Amministrativi. → https://aura.statocritico.it/guida/atti.html#fasi-affidamento
  - **Progettazione (30-39)**: Fasi gestite dal RUP. → https://aura.statocritico.it/guida/atti.html#fasi-progettazione
  - **Esecuzione (40-60)**: Fasi del RUP; 41 Modifiche, 42 Opzioni e 43 Varianti miste; 44 Ordini e 45 Fatture degli Amministrativi. → https://aura.statocritico.it/guida/atti.html#fasi-esecuzione
  - **Chiusura (91-98)**: Fasi gestite dal RUP. → https://aura.statocritico.it/guida/atti.html#fasi-chiusura
  - **Archivio (99)**: Versioni superate e materiale obsoleto. → https://aura.statocritico.it/guida/atti.html#fasi-archivio

#### Atti → Libreria normativa

- A cosa serve: Riferimenti normativi, norme di Normattiva aggiornate ogni notte, regolamenti interni e altre norme caricate a mano; consultazione degli articoli.
- Permesso: `atti.libreria`
- Chi la vede: Redattori, controllori e gestori dei modelli con permesso sulla scheda.
- Comandi: Aggiungi norma · Consulta articoli · Conferma il testo
- Guida: https://aura.statocritico.it/guida/atti.html#libreria
- Sotto-schede:
  - **Riferimenti**: Riferimenti normativi usati negli atti. → https://aura.statocritico.it/guida/atti.html#libreria-riferimenti
  - **Norme (Normattiva)**: Norme scaricate da Normattiva, aggiornate ogni notte. → https://aura.statocritico.it/guida/atti.html#libreria-normattiva
  - **Regolamenti e altre norme**: Regolamenti interni e norme caricate a mano (PDF, documenti), con il testo letto dal sistema da confermare. → https://aura.statocritico.it/guida/atti.html#libreria-regolamenti
  - **Consulta articolo**: Cerca e leggi un articolo nella versione vigente. → https://aura.statocritico.it/guida/atti.html#libreria-consulta-articolo

#### Atti → Tabelle

- A cosa serve: Le stesse domande a molti documenti: una riga per documento, una colonna per domanda, ogni risposta con frase e pagina.
- Permesso: `atti.tabelle`
- Chi la vede: Come la scheda I miei atti, finché l'amministratore non cambia i Gruppi.
- Comandi: Nuova tabella · Scarica in Excel · Per Garanzie · Per Subappalti
- Guida: https://aura.statocritico.it/guida/atti.html#tabelle

#### Atti → Linee guida

- A cosa serve: Le regole dell'ufficio con cui controllare un documento ricevuto; proposte come revisioni di Word.
- Permesso: `atti.linee_guida`
- Chi la vede: Come la scheda I miei atti, finché l'amministratore non cambia i Gruppi.
- Comandi: Nuova linea guida · Approva · Controlla un documento
- Guida: https://aura.statocritico.it/guida/atti.html#linee-guida

#### Atti → Relazioni

- A cosa serve: Relazioni guidate: relazione del RUP, istruttoria di variante, parere, DOCFAP, DIP, dossier dell'immobile.
- Permesso: `atti.relazioni`
- Chi la vede: Come la scheda I miei atti, finché l'amministratore non cambia i Gruppi.
- Comandi: Nuova relazione · Riscrivi una sezione · Scarica · Archivia · Foglio di calcolo
- Guida: https://aura.statocritico.it/guida/atti.html#relazioni

#### Atti → Controllo atti

- A cosa serve: Controllo successivo degli atti: si carica l'atto, AURA propone gli esiti della checklist e il controllore decide e scarica il verbale.
- Permesso: `atti.controllo`
- Chi la vede: Utenti con ruolo di controllore (gruppi RUP e Provveditore predefiniti) e permesso sulla scheda.
- Comandi: Nuovo controllo · Rianalizza · Esito del controllore / Motivazione · Esporta il verbale del controllo · Versioni del verbale · Scarica il file originale
- Guida: https://aura.statocritico.it/guida/atti.html#controllo

#### Atti → Accesso agli atti

- A cosa serve: Registro delle richieste di accesso, termini, controinteressati, copie oscurate e bozze delle risposte.
- Permesso: `atti.accesso`
- Chi la vede: I gruppi Amministrativi e RUP, finché l'amministratore non cambia i Gruppi: contiene i dati dei richiedenti.
- Comandi: Nuova richiesta · Prepara la copia oscurata · bozze
- Guida: https://aura.statocritico.it/guida/atti.html#accesso

#### Atti → Modelli e checklist

- A cosa serve: Modelli degli atti, specificità e checklist di controllo dell'ente: modifica, bozza, pubblicazione, proposte dei redattori.
- Permesso: `atti.modelli`
- Chi la vede: Utenti con ruolo di gestore dei modelli (gruppo Provveditore predefinito) e permesso sulla scheda.
- Comandi: Nuovo (Vuoto / Parti da) · Duplica · Ripristina lo standard · Scenari di prova · Aggiungi una sezione / un capoverso
- Guida: https://aura.statocritico.it/guida/atti.html#modelli
- Sotto-schede:
  - **Editor del modello**: Struttura, elemento scelto e anteprima; condizioni «Quando compare», dati da compilare, valori calcolati. → https://aura.statocritico.it/guida/atti.html#modelli-editor-modello
  - **Editor della checklist**: Controlli con la loro regola, norme citate e capoversi collegati. → https://aura.statocritico.it/guida/atti.html#modelli-editor-checklist
  - **Proposte dei redattori**: Testi riscritti dai redattori proposti come nuovo testo del modello. → https://aura.statocritico.it/guida/atti.html#modelli-proposte

### Procedimento

Lo stato di un contratto: quadro economico prima dell'appalto, fasi fatte, saltate e da fare, attività, corrispondenza e protocollo, riepilogo, esecuzione dei lavori, CRE e collaudo, fascicolo dell'opera, incarichi collegati ai lavori, revisione dei prezzi.

- Guida: https://aura.statocritico.it/guida/procedimento.html
- Schede (11): Quadro economico, Collegamenti, Fasi, Attività, Corrispondenza, Protocollo, Revisione prezzi, Riepilogo, Esecuzione, CRE e collaudo, Fascicolo dell'opera

#### Procedimento → Quadro economico

- A cosa serve: Il quadro economico prima dell'appalto, anche senza contratto, con tutte le voci dell'allegato I.7 del codice dei contratti, nella tabella o nel modello Excel; poi le versioni dopo l'affidamento e a ogni variante.
- Permesso: `procedimento.quadro`
- Comandi: Nuovo quadro · Da foglio Excel · Modello Excel · Collega al contratto · Nuova versione
- Guida: https://aura.statocritico.it/guida/procedimento.html#quadro

#### Procedimento → Collegamenti

- A cosa serve: I ruoli professionali di un contratto di lavori e gli incarichi e servizi che li coprono.
- Permesso: `procedimento.collegamenti`
- Comandi: Scegli i ruoli · Collega un incarico
- Guida: https://aura.statocritico.it/guida/procedimento.html#collegamenti

#### Procedimento → Fasi

- A cosa serve: La tabella delle fasi del contratto con i flag (necessaria, cartella, documenti, atti, stato) e il contenuto della fase scelta.
- Permesso: `procedimento.fasi`
- Comandi: Nascondi le facoltative vuote · Mostra le non necessarie · Segna come fatta · Non è necessaria · Crea la cartella
- Guida: https://aura.statocritico.it/guida/procedimento.html#fasi

#### Procedimento → Attività

- A cosa serve: Atti, lettere, documenti e date in sequenza, per data o per fase, con le fasi saltate.
- Permesso: `procedimento.attivita`
- Comandi: Per data / Per fase · Filtri per tipo
- Guida: https://aura.statocritico.it/guida/procedimento.html#attivita

#### Procedimento → Corrispondenza

- A cosa serve: Lettere, PEC ed e-mail in ingresso e in uscita ricostruite dalle cartelle e dal protocollo; un clic apre il documento.
- Permesso: `procedimento.corrispondenza`
- Comandi: Ingresso, Uscita, Interna · Cerca, Dal, Al, Da verificare · Aggiorna ora · Da collegare · CSV
- Guida: https://aura.statocritico.it/guida/procedimento.html#corrispondenza

#### Procedimento → Protocollo

- A cosa serve: Stato del collegamento al protocollo informatico, ricerca di un numero e strumenti dell'assistente.
- Permesso: `procedimento.protocollo`
- Comandi: Cerca numero e anno
- Guida: https://aura.statocritico.it/guida/procedimento.html#protocollo

#### Procedimento → Revisione prezzi

- A cosa serve: Adeguamento straordinario, revisione dei prezzi e indici TOL secondo le regole del 2026, dal file di contabilità in Excel, CSV, OpenOffice o XPWE. È la stessa scheda di Contabilità.
- Permesso: `procedimento.revisione`
- Comandi: Nuovo adeguamento · Nuova revisione · Importa dal file ISTAT · Prospetto
- Guida: https://aura.statocritico.it/guida/procedimento.html#revisione

#### Procedimento → Riepilogo

- A cosa serve: Le fatture di un contratto, e degli incarichi collegati, classificate nelle voci del quadro economico; i limiti verificati separatamente per lavori e somme a disposizione; avanzamento, residui e quadratura. Senza un contratto scelto, tutti i contratti con il semaforo. È la stessa scheda di Contabilità.
- Permesso: `procedimento.riepilogo`
- Comandi: Cambia la voce · Aggiungi un contratto · Tutte le verifiche · Scarica
- Guida: https://aura.statocritico.it/guida/procedimento.html#riepilogo

#### Procedimento → Esecuzione

- A cosa serve: Dalla consegna all'ultimazione dei lavori: verbali e termini, cronoprogramma, varianti, materiali e criteri ambientali, sicurezza.
- Permesso: `procedimento.esecuzione`
- Comandi: Registra un verbale · Compila in AURA · Nuovo cronoprogramma · Nuova modifica · Aggiungi materiale · Dati del cantiere
- Guida: https://aura.statocritico.it/guida/procedimento.html#esecuzione
- Sotto-schede:
  - **Verbali e ordini**: Verbali, ordini di servizio e scadenza aggiornata. → https://aura.statocritico.it/guida/procedimento.html#esecuzione-verbali
  - **Cronoprogramma**: Attività, Gantt, avanzamento e pagamenti previsti. → https://aura.statocritico.it/guida/procedimento.html#esecuzione-cronoprogramma
  - **Varianti**: Modifiche del contratto, limiti e adempimenti. → https://aura.statocritico.it/guida/procedimento.html#esecuzione-varianti
  - **Materiali e CAM**: Accettazione dei materiali e criteri ambientali minimi. → https://aura.statocritico.it/guida/procedimento.html#esecuzione-materiali
  - **Sicurezza di cantiere**: Notifica preliminare, imprese e documenti. → https://aura.statocritico.it/guida/procedimento.html#esecuzione-sicurezza

#### Procedimento → CRE e collaudo

- A cosa serve: Il certificato dovuto con il termine, i controlli prima della firma e la redazione dell'atto.
- Permesso: `procedimento.certificato`
- Comandi: CRE / Collaudo · Redigi
- Guida: https://aura.statocritico.it/guida/procedimento.html#certificato

#### Procedimento → Fascicolo dell'opera

- A cosa serve: I documenti attesi fase per fase, quelli che mancano e il pacchetto da consegnare.
- Permesso: `procedimento.fascicolo`
- Comandi: Prepara un pacchetto · Abbina un file · Documenti attesi
- Guida: https://aura.statocritico.it/guida/procedimento.html#fascicolo

### Contabilità

Riepilogo economico dei contratti, documenti dai file XPWE di PriMus, certificati di pagamento, fatture, revisione dei prezzi e prezzari. AURA non tiene la contabilità dei lavori: la legge.

- Guida: https://aura.statocritico.it/guida/contabilita.html
- Schede (9): Riepilogo, Fatture, Liquidazione, Computi e SAL, Certificati di pagamento, Revisione prezzi, Prezzari, Incentivi tecnici, Gestionale contabile

#### Contabilità → Riepilogo

- A cosa serve: Le fatture di un contratto, e degli incarichi collegati, classificate nelle voci del quadro economico; i limiti verificati separatamente per lavori e somme a disposizione; avanzamento, residui e quadratura. Senza un contratto scelto, tutti i contratti con il semaforo.
- Permesso: `contabilita.riepilogo`
- Comandi: Cambia la voce · Aggiungi un contratto · Tutte le verifiche · Scarica
- Guida: https://aura.statocritico.it/guida/contabilita.html#riepilogo

#### Contabilità → Fatture

- A cosa serve: Fatture elettroniche (XML, .p7m, zip) e PDF letti, controllati e abbinati ai contratti dal CIG, con quote, stati, mandati e scadenzario.
- Permesso: `contabilita.fatture`
- Comandi: Carica fatture · Conferma · Scadenzario · Esporta
- Guida: https://aura.statocritico.it/guida/contabilita.html#fatture

#### Contabilità → Liquidazione

- A cosa serve: Dalla fattura da esaminare alla liquidazione: scarico in blocco per la firma digitale, ricarico dei firmati riconosciuti da soli, assegnazione al contratto e invio agli amministrativi.
- Permesso: `contabilita.liquidazione`
- Comandi: Preleva le fatture · Scarica per la firma · Ricarica i firmati · Trasmetti
- Guida: https://aura.statocritico.it/guida/contabilita.html#liquidazione

#### Contabilità → Computi e SAL

- A cosa serve: I file XPWE di PriMus del contratto: controlli, voci e misure, SAL, confronti e prospetti; controllo dei prezzi, passaggio a un altro prezzario, TOL e categorie SOA.
- Permesso: `contabilita.computi`
- Comandi: Carica un file XPWE · Nuovo SAL · Confronta · Esporta · Controlli e gara · Computo da PDF · Dal modello IFC · Aggiorna le piante · Disciplinare tecnico · Congruità dell'offerta
- Guida: https://aura.statocritico.it/guida/contabilita.html#computi

#### Contabilità → Certificati di pagamento

- A cosa serve: Il certificato di pagamento dal SAL, con ogni passaggio del conto, le verifiche, l'emissione e il documento.
- Permesso: `contabilita.certificati`
- Comandi: Nuovo certificato · Emetti · Annulla · Documento
- Guida: https://aura.statocritico.it/guida/contabilita.html#certificati

#### Contabilità → Revisione prezzi

- A cosa serve: Adeguamento straordinario, revisione dei prezzi e indici TOL secondo le regole del 2026, dal file di contabilità in Excel, CSV, OpenOffice o XPWE. È la stessa scheda di Procedimento.
- Permesso: `contabilita.revisione`
- Comandi: Nuovo adeguamento · Nuova revisione · Importa dal file ISTAT · Prospetto
- Guida: https://aura.statocritico.it/guida/contabilita.html#revisione

#### Contabilità → Prezzari

- A cosa serve: Tutti i prezzari regionali, anche superati, come albero di categorie; controllo settimanale dei siti delle Regioni, importazione, ricerca, confronto fra edizioni, XPWE per PriMus, verifica di un computo, analisi dei nuovi prezzi.
- Permesso: `contabilita.prezzari`
- Comandi: Importa un prezzario · Filtra le categorie · Accendi tutte le Regioni · Cerca voci · Confronta · Verifica XPWE · Nuovi prezzi
- Guida: https://aura.statocritico.it/guida/contabilita.html#prezzari

#### Contabilità → Incentivi tecnici

- A cosa serve: Fondi per contratto, gruppo di lavoro, attività attestate, prospetto di liquidazione e limite annuo per persona.
- Permesso: `contabilita.incentivi`
- Chi la vede: Solo il gruppo Amministrativi, finché l'amministratore non cambia i Gruppi: contiene dati di persone.
- Comandi: Valori di prova · Attesta · Prepara il prospetto
- Guida: https://aura.statocritico.it/guida/contabilita.html#incentivi
- Sotto-schede:
  - **Regole**: Regolamento, aliquote, quote per funzione, riduzioni. → https://aura.statocritico.it/guida/contabilita.html#incentivi-regole
  - **Fondi**: Il fondo di ogni contratto. → https://aura.statocritico.it/guida/contabilita.html#incentivi-fondi
  - **Gruppo di lavoro**: Funzioni e attività svolte. → https://aura.statocritico.it/guida/contabilita.html#incentivi-gruppo-lavoro
  - **Liquidazione**: Prospetti e quote liquidate. → https://aura.statocritico.it/guida/contabilita.html#incentivi-liquidazione-incentivi
  - **Persone**: Totali dell'anno e limite. → https://aura.statocritico.it/guida/contabilita.html#incentivi-persone

#### Contabilità → Gestionale contabile

- A cosa serve: Da dove AURA prende le fatture: una cartella dell'archivio o il web service del gestionale contabile.
- Permesso: `contabilita.collegamento`
- Chi la vede: Admin; gli altri gruppi solo se l'amministratore dà il permesso.
- Comandi: Salva · Prova · Sincronizza
- Guida: https://aura.statocritico.it/guida/contabilita.html#collegamento

### BIM

Modelli IFC delle sedi nel browser: visualizzatore 3D con le classi da accendere e spegnere, ricerche e quantità, spazio carta, tavole e stampa massiva in PDF, interferenze con le matrici, IDS, codici di locali e asset, rilievi con nuvole di punti, approvazioni, segnalazioni BCF, giornale dei lavori, simulazione 4D e 5D, gestione informativa, consegna as built, scambio con ACDat esterni, ontologia dell'ente.

- Guida: https://aura.statocritico.it/guida/bim.html
- Schede (11): Sedi, Modelli, Visualizzatore, Esplora, Tavole, Verifica progetto, Cantiere e BCF, Gestione informativa, Consegna as built, ACDat, Configurazione

#### BIM → Sedi

- A cosa serve: Le sedi con il numero dei loro modelli: quella scelta vale per tutta la voce.
- Permesso: `bim.sedi`
- Comandi: Codice, nome o comune · Ambito · Solo con modelli · Apri i modelli della sede
- Guida: https://aura.statocritico.it/guida/bim.html#sedi

#### BIM → Modelli

- A cosa serve: I modelli IFC della sede con le versioni, la cronologia, le approvazioni e i rilievi con nuvole di punti.
- Permesso: `bim.modelli`
- Comandi: Nuovo modello · Dal computer / Prendi dall'archivio · Apri insieme · Apri · IFC · FRAG · Riconverti · Nuova versione · Confronta con la… · Che cosa è cambiato · Storia di un elemento · Manda in verifica / Approva / Respingi · Toccano a me · Nuovo rilievo · Apri nel visualizzatore · Limiti · Correggi in Excel
- Guida: https://aura.statocritico.it/guida/bim.html#modelli
- Sotto-schede:
  - **Modelli**: Caricamento degli IFC, disciplina, fase, versioni e conversione. → https://aura.statocritico.it/guida/bim.html#modelli-elenco
    - **Caricare un modello**: File .ifc o .ifczip dal computer o dall'archivio; la conversione parte da sola. → https://aura.statocritico.it/guida/bim.html#modelli-carica
    - **Versioni**: Ogni versione resta: si riapre, si scarica e si confronta. → https://aura.statocritico.it/guida/bim.html#modelli-versioni
  - **Cronologia**: Tutte le versioni con note, elementi aggiunti, modificati e tolti; storia di un elemento. → https://aura.statocritico.it/guida/bim.html#modelli-cronologia
  - **Approvazioni**: Verifica e approvazione delle versioni, con il registro dei passaggi. Non è una firma digitale. → https://aura.statocritico.it/guida/bim.html#modelli-approvazioni
  - **Rilievi**: Nuvole di punti LAS, LAZ, PLY ed E57 da vedere sopra il modello. → https://aura.statocritico.it/guida/bim.html#modelli-rilievi
  - **Correzioni**: I dati di un modello corretti in Excel. → https://aura.statocritico.it/guida/bim.html#modelli-correzioni
  - **Piante DXF**: Piante da vedere sotto il modello. → https://aura.statocritico.it/guida/bim.html#modelli-piante-dxf

#### BIM → Visualizzatore

- A cosa serve: Più modelli insieme nel browser: classi, piani, proprietà, sezioni, misure, viste, lenti, rilievi, piante, spazio carta e guide passo per passo.
- Permesso: `bim.visualizzatore`
- Comandi: Modelli · Segnala · Classi · Struttura · Sezioni · Misure · Viste · Colora · Tavole · Lenti · Spazio carta · Rilievi · Guide · Codice e documenti
- Guida: https://aura.statocritico.it/guida/bim.html#visualizzatore
- Sotto-schede:
  - **Classi**: Albero delle classi IFC con i nomi in italiano: si accendono e si spengono modelli, classi e tipi. → https://aura.statocritico.it/guida/bim.html#visualizzatore-classi
  - **Elementi e proprietà**: Proprietà, quantità e materiali dell'elemento scelto; isola, nascondi, trasparenza, struttura per piani. → https://aura.statocritico.it/guida/bim.html#visualizzatore-elementi
  - **Sezioni e misure**: Tagli orizzontali, verticali, su una faccia o a scatola; lunghezze, aree, angoli e volumi. → https://aura.statocritico.it/guida/bim.html#visualizzatore-sezioni
  - **Viste e colori**: Viste salvate e colori per valore di una proprietà. → https://aura.statocritico.it/guida/bim.html#visualizzatore-viste
  - **Lenti**: Regole di colore salvate e condivise, con sei lenti già pronte. → https://aura.statocritico.it/guida/bim.html#visualizzatore-lenti
  - **Rilievi**: Nuvole di punti sopra il modello: colori, misure, allineamento. → https://aura.statocritico.it/guida/bim.html#visualizzatore-rilievi
  - **Guide**: Dieci percorsi che indicano i comandi veri, uno alla volta. → https://aura.statocritico.it/guida/bim.html#visualizzatore-guide
  - **Piante e tavole**: Piante e prospetti in scala con quote, in DXF, PDF e immagine. → https://aura.statocritico.it/guida/bim.html#visualizzatore-tavole
  - **Simulazione**: Il cantiere giorno per giorno, con gli importi. → https://aura.statocritico.it/guida/bim.html#visualizzatore-simulazione

#### BIM → Esplora

- A cosa serve: Ricerche negli elementi per classe, proprietà, piano, materiale e quantità, con i totali e l'esportazione.
- Permesso: `bim.esplora`
- Comandi: Aggiungi filtro · Cerca · Evidenzia · Isola · Raggruppa · Salva la ricerca · Esporta (CSV, Excel, JSON)
- Guida: https://aura.statocritico.it/guida/bim.html#esplora

#### BIM → Tavole

- A cosa serve: Spazio carta con finestre in scala, serie di tavole con cartiglio e revisioni, stampa di molte tavole insieme in PDF.
- Permesso: `bim.tavole`
- Comandi: Nuova serie · Genera dai modelli · Nuova tavola · Stampa tutte · Emetti revisione · Aggiorna ai modelli più recenti · Revisioni e confronto · Stampa in PDF · Riprendi dalle mancanti · Rendi predefinito
- Guida: https://aura.statocritico.it/guida/bim.html#tavole
- Sotto-schede:
  - **Serie**: Le tavole di un progetto, con lo stesso cartiglio e la stessa numerazione. → https://aura.statocritico.it/guida/bim.html#tavole-serie
    - **Generare le tavole dai modelli**: Piante, prospetti e sezioni di un edificio in un colpo. → https://aura.statocritico.it/guida/bim.html#tavole-genera
    - **Lo spazio carta**: L'editor del foglio: finestre in scala, quote, annotazioni, penne e cartiglio. → https://aura.statocritico.it/guida/bim.html#tavole-carta
    - **Emettere una revisione**: Il PDF di allora resta in archivio; confronto fra due revisioni. → https://aura.statocritico.it/guida/bim.html#tavole-revisioni
  - **Stampe**: Stampa massiva in PDF di tavole di serie e sedi diverse, con il registro. → https://aura.statocritico.it/guida/bim.html#tavole-stampe
  - **Cartigli**: Cartiglio di AURA e cartigli dell'ente, con logo e campi. → https://aura.statocritico.it/guida/bim.html#tavole-cartigli

#### BIM → Verifica progetto

- A cosa serve: Interferenze singole e in matrice, IDS, confronto fra versioni, ontologia, codici di locali e asset, controlli automatici; gli esiti diventano segnalazioni.
- Permesso: `bim.verifica`
- Comandi: Nuova verifica · Tutti i tipi / Tutti gli stati · Accetta / Ignora / Riporta a nuovo · Ripeti sulle ultime versioni · Crea segnalazione BCF · Torna alla vista normale · Per elemento in comune / Per vicinanza / Per piano · Ricontrolla · Solo ciò che è cambiato · Nuova matrice · Controlla tutto · Storico · Carica un IDS · Esegui · Controlla i codici · Carica elenco · Nuova automazione · Segui
- Guida: https://aura.statocritico.it/guida/bim.html#verifica
- Sotto-schede:
  - **Verifiche**: Le verifiche della sede con i loro esiti, da raggruppare, segnare e segnalare. → https://aura.statocritico.it/guida/bim.html#verifica-verifiche
    - **Interferenze (clash detection)**: Elementi che si compenetrano, troppo vicini o doppi, fra due gruppi scelti per modello e classe. → https://aura.statocritico.it/guida/bim.html#verifica-interferenze
    - **Confronto fra versioni**: Elementi aggiunti, tolti e modificati fra due versioni. → https://aura.statocritico.it/guida/bim.html#verifica-confronto
    - **Controllo dell'ontologia**: Elementi non descritti e proprietà mancanti rispetto alle classi dell'ente. → https://aura.statocritico.it/guida/bim.html#verifica-ontologia
  - **Gruppi e matrici**: Gruppi di elementi incrociati fra loro e controllati tutti insieme, con lo storico. → https://aura.statocritico.it/guida/bim.html#verifica-gruppi
  - **IDS**: Archivio degli IDS dell'ente, eseguiti dal server; una specifica non valutabile risulta «non eseguita». → https://aura.statocritico.it/guida/bim.html#verifica-ids
  - **Codici**: Codici di locali e asset nei modelli: formati, controllo, confronto con il gestionale, ricerca. → https://aura.statocritico.it/guida/bim.html#verifica-codici
  - **Automazioni**: Controlli che partono da soli a ogni versione nuova, con registro e avvisi. → https://aura.statocritico.it/guida/bim.html#verifica-automazioni
  - **Qualità**: I problemi di ogni modello e i controlli mai fatti. → https://aura.statocritico.it/guida/bim.html#verifica-qualita

#### BIM → Cantiere e BCF

- A cosa serve: Segnalazioni da scambiare in BCF e giornale dei lavori di ogni contratto.
- Permesso: `bim.cantiere`
- Comandi: Nuova · Elenco / Bacheca per stato · Sposta in · I miei avvisi per e-mail · Importa BCF · Esporta BCF · Apri nel modello · Pagina di oggi · Copia dal giorno prima · Chiudi · Rettifica · PDF o DOCX · Ricontrolla sulle ultime versioni
- Guida: https://aura.statocritico.it/guida/bim.html#cantiere
- Sotto-schede:
  - **Segnalazioni**: Elenco o bacheca per stato, assegnazione con avviso per e-mail, documenti, storico, commenti e viste del modello; BCF 2.1 e 3.0. → https://aura.statocritico.it/guida/bim.html#cantiere-segnalazioni
  - **Giornale dei lavori**: Una pagina al giorno per contratto; chiusa non si cambia, si aggiunge una rettifica. → https://aura.statocritico.it/guida/bim.html#cantiere-giornale

#### BIM → Gestione informativa

- A cosa serve: Obbligo del BIM, capitolato informativo, offerte dei concorrenti, piano dell'affidatario e consegne dei modelli.
- Permesso: `bim.informativa`
- Comandi: Nuovo intervento · Prepara la bozza · Aggiungi un'offerta · Carica il piano · Aggiungi una consegna
- Guida: https://aura.statocritico.it/guida/bim.html#informativa
- Sotto-schede:
  - **Obbligo e adempimenti**: Se il BIM è obbligatorio e che cosa fare. → https://aura.statocritico.it/guida/bim.html#informativa-obbligo
  - **Capitolato**: Capitolato informativo, livelli e IDS. → https://aura.statocritico.it/guida/bim.html#informativa-capitolato
  - **Offerte**: Risposte dei concorrenti affiancate. → https://aura.statocritico.it/guida/bim.html#informativa-offerte
  - **Piano e consegne**: Piano di gestione informativa e scadenze. → https://aura.statocritico.it/guida/bim.html#informativa-piano

#### BIM → Consegna as built

- A cosa serve: Dai modelli di fine lavori agli elenchi e ai documenti per il gestionale tecnico.
- Permesso: `bim.consegna`
- Comandi: Nuova consegna · Controlla ed estrai · Scarica · Consegna al gestore
- Guida: https://aura.statocritico.it/guida/bim.html#consegna
- Sotto-schede:
  - **Consegne**: Controlli, documenti e pacchetto. → https://aura.statocritico.it/guida/bim.html#consegna-consegne
  - **Colonne e documenti**: Come si leggono gli asset e che cosa si aspetta. → https://aura.statocritico.it/guida/bim.html#consegna-colonne

#### BIM → ACDat

- A cosa serve: Collegamenti con gli ambienti di condivisione dei dati (ACDat, in inglese CDE) di altri enti e progettisti, con lo standard aperto OpenCDE: documenti e segnalazioni.
- Permesso: `bim.acdat`
- Chi la vede: All'inizio solo Admin; poi i gruppi a cui la concede. I collegamenti li crea un amministratore.
- Comandi: Nuovo collegamento · Verifica · Collega il mio account · Associa un progetto · Aggiorna dall'ACDat · Scegli nell'ACDat · Invia modelli · Conferma e invia · Tieni AURA / Prendi l'ACDat
- Guida: https://aura.statocritico.it/guida/bim.html#acdat
- Sotto-schede:
  - **Che cos'è un ACDat**: L'ambiente dove enti, progettisti e imprese si scambiano i documenti di un'opera, e che differenza c'è con AURA. → https://aura.statocritico.it/guida/bim.html#acdat-che-cose
  - **Collegamenti**: Gli ACDat dell'ente, che cosa offrono davvero e l'account di chi li usa. → https://aura.statocritico.it/guida/bim.html#acdat-collegamenti
  - **Progetti**: Progetti dell'ACDat associati a una sede e a un contratto. → https://aura.statocritico.it/guida/bim.html#acdat-progetti
  - **Documenti**: Documenti da prendere e modelli IFC da inviare, con l'anteprima. → https://aura.statocritico.it/guida/bim.html#acdat-documenti
  - **Segnalazioni**: Segnalazioni BCF scambiate e conflitti; provate finora solo con un servizio simulato. → https://aura.statocritico.it/guida/bim.html#acdat-segnalazioni
  - **Registro**: Chi ha scambiato che cosa, con chi e con che esito. → https://aura.statocritico.it/guida/bim.html#acdat-registro

#### BIM → Configurazione

- A cosa serve: Stato del servizio, aggiornamenti della libreria, server MCP, cartelle, classi openBIM e ontologia dell'ente.
- Permesso: `bim.configurazione`
- Chi la vede: All'inizio solo Admin; poi i gruppi a cui la concede.
- Comandi: Controlla di nuovo · Controlla ora · Avviso del lunedì · Importa · Nuova classe · Esporta
- Guida: https://aura.statocritico.it/guida/bim.html#configurazione
- Sotto-schede:
  - **Installazione**: Servizio raggiungibile, versioni, conversioni. → https://aura.statocritico.it/guida/bim.html#configurazione-installazione
  - **Aggiornamenti**: Versioni installate e nuove della libreria; e-mail del lunedì solo se ce n'è una nuova. → https://aura.statocritico.it/guida/bim.html#configurazione-aggiornamenti
  - **Server MCP**: Il server che fa leggere i modelli all'assistente. → https://aura.statocritico.it/guida/bim.html#configurazione-server-mcp
  - **Cartelle**: Cartella dei modelli, spazio e limiti. → https://aura.statocritico.it/guida/bim.html#configurazione-cartelle
  - **Classi openBIM**: IFC4, IFC4X3, dizionari di bSDD e file importati. → https://aura.statocritico.it/guida/bim.html#configurazione-classi
  - **Ontologia**: Classi dell'ente, proprietà attese e relazioni; Turtle, JSON e IDS. → https://aura.statocritico.it/guida/bim.html#configurazione-ontologia

### Affitti

Locazioni attive e passive con rate e aggiornamento ISTAT, spese condominiali, immobili da reddito, aste, scadenze, controlli e documenti già compilati.

- Guida: https://aura.statocritico.it/guida/affitti.html
- Schede (10): Quadro, Scadenze, Immobili da reddito, Locazioni attive, Locazioni passive, Spese condominiali, Indagini, Aste, Indici, Modelli

#### Affitti → Quadro

- A cosa serve: Le cifre principali di canoni, arretrati, immobili e aste, e i canoni dell'anno per la trasparenza.
- Permesso: `affitti.quadro`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Clic su una cifra: apre la sua scheda · Anno · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#quadro

#### Affitti → Scadenze

- A cosa serve: Contratti, disdette, garanzie, imposta di registro, rate da pagare, condomini e aste.
- Permesso: `affitti.scadenze`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Entro · Clic su una riga: apre la sua scheda · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#scadenze

#### Affitti → Immobili da reddito

- A cosa serve: Resa degli immobili da reddito, con stime e costi.
- Permesso: `affitti.reddito`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Anno · Excel · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/affitti.html#reddito
- Sotto-schede:
  - **Rendimento**: Canone, scostamento dal mercato, costi, resa lorda e netta; gli immobili sfitti. → https://aura.statocritico.it/guida/affitti.html#reddito-rendimento
  - **Stime**: Valore e canone di mercato, con metodo e autore. → https://aura.statocritico.it/guida/affitti.html#reddito-stime
  - **Costi**: IMU, manutenzione, assicurazione per anno. → https://aura.statocritico.it/guida/affitti.html#reddito-costi

#### Affitti → Locazioni attive

- A cosa serve: Immobili che l'ente dà in locazione: contratti, incassi, arretrati e aggiornamento ISTAT.
- Permesso: `affitti.attive`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Filtro Sede · Elenco / Scheda singola · Crea le rate · Applica ai contratti scelti · Crea documento · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#attive
- Sotto-schede:
  - **Contratti**: Conduttore, durata, rinnovo, canone, garanzia, registrazione. → https://aura.statocritico.it/guida/affitti.html#attive-contratti
  - **Incassi**: Le rate, con importo pagato, data ed estremi. → https://aura.statocritico.it/guida/affitti.html#attive-incassi
  - **Crea rate**: Le rate del canone che mancano per l'anno scelto, da creare con un pulsante. → https://aura.statocritico.it/guida/affitti.html#attive-crea-rate
  - **Arretrati**: Rate scadute per contratto, interessi legali e data di prescrizione. → https://aura.statocritico.it/guida/affitti.html#attive-arretrati
  - **ISTAT**: Aggiornamenti del canone maturati, da applicare ai contratti scelti. → https://aura.statocritico.it/guida/affitti.html#attive-istat

#### Affitti → Locazioni passive

- A cosa serve: Immobili che l'ente prende in locazione: contratti, pagamenti e parere di congruità.
- Permesso: `affitti.passive`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Filtro Sede · Elenco / Scheda singola · Crea le rate · Applica ai contratti scelti · Crea documento · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#passive
- Sotto-schede:
  - **Contratti**: Locatore, durata, canone, parere di congruità. → https://aura.statocritico.it/guida/affitti.html#passive-contratti
  - **Pagamenti**: Le rate, con importo pagato, data ed estremi. → https://aura.statocritico.it/guida/affitti.html#passive-pagamenti
  - **Crea rate**: Le rate del canone che mancano per l'anno scelto. → https://aura.statocritico.it/guida/affitti.html#passive-crea-rate
  - **Arretrati**: Rate scadute e non pagate. → https://aura.statocritico.it/guida/affitti.html#passive-arretrati
  - **ISTAT**: L'aumento che il locatore può chiedere. → https://aura.statocritico.it/guida/affitti.html#passive-istat

#### Affitti → Spese condominiali

- A cosa serve: Condomini in cui l'ente ha unità, spese e quote da recuperare dai conduttori.
- Permesso: `affitti.condomini`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Filtro Condominio · Elenco / Scheda singola · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#condomini
- Sotto-schede:
  - **Condomini**: Amministratore, millesimi, chiusura dell'esercizio. → https://aura.statocritico.it/guida/affitti.html#condomini-condomini
  - **Spese**: Preventivi, conguagli e straordinarie, con la quota del conduttore. → https://aura.statocritico.it/guida/affitti.html#condomini-spese
  - **Da recuperare**: Rimborsi da chiedere, in attesa o scaduti. → https://aura.statocritico.it/guida/affitti.html#condomini-da-recuperare

#### Affitti → Indagini

- A cosa serve: Controlli automatici sui dati, dai più gravi: canoni sotto mercato, contratti scaduti, sfitti, morosità.
- Permesso: `affitti.indagini`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Clic su una riga: apre la sua scheda · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#indagini

#### Affitti → Aste

- A cosa serve: Vendite e locazioni con procedura pubblica: preparazione, offerte, esito.
- Permesso: `affitti.aste`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Filtro Sede · Elenco / Scheda singola · Crea documento · Excel
- Guida: https://aura.statocritico.it/guida/affitti.html#aste
- Sotto-schede:
  - **Procedure**: Base, autorizzazioni, prelazione, date, aggiudicazione. → https://aura.statocritico.it/guida/affitti.html#aste-procedure
  - **Offerte**: Le offerte ricevute, ammesse o escluse. → https://aura.statocritico.it/guida/affitti.html#aste-offerte
  - **Controllo**: Che cosa manca prima dell'avviso e la migliore offerta ammessa. → https://aura.statocritico.it/guida/affitti.html#aste-controllo

#### Affitti → Indici

- A cosa serve: Variazione FOI mensile, aggiornata dall'ISTAT, e tasso degli interessi legali.
- Permesso: `affitti.indici`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Elenco / Scheda singola · Aggiorna da ISTAT
- Guida: https://aura.statocritico.it/guida/affitti.html#indici
- Sotto-schede:
  - **Indice FOI**: Variazione annua di ogni mese: si aggiunge quando l'ISTAT la pubblica. → https://aura.statocritico.it/guida/affitti.html#indici-indice-foi
  - **Interesse legale**: Il tasso di ogni anno. → https://aura.statocritico.it/guida/affitti.html#indici-interesse-legale

#### Affitti → Modelli

- A cosa serve: Lettere, contratti, verbali, avvisi d'asta e determinazioni già compilati, con l'intestazione della struttura.
- Permesso: `affitti.documenti`
- Chi la vede: All'inizio «Usa» per il gruppo Patrimonio e «Inattivo» per tutti gli altri.
- Comandi: Intestazione dei documenti · Crea vuoto · Crea documento (dalle schede di contratti, aste e offerte)
- Guida: https://aura.statocritico.it/guida/affitti.html#documenti

### Manutenzione

Elenco degli edifici con la mappa e lo stato delle scadenze, padiglioni, autorizzazioni e registri degli impianti (INAIL, ascensori, CRITER, F-gas, AUA, scarichi, locali medici, acqua, illuminazione di emergenza, rivelazione incendi, quadri, scariche atmosferiche, UPS e gruppi elettrogeni, UTA), nuovi impianti e fascicolo per i controlli.

- Guida: https://aura.statocritico.it/guida/manutenzione.html
- Schede (24): Sedi, Padiglioni, Fascicolo, Nuovi impianti, Autorizzazioni, Ascensori, Impianti di terra, ATEX, Illuminazione di emergenza, Rivelazione incendi (IRAI), Quadri elettrici, Scariche atmosferiche, UPS e gruppi elettrogeni, INAIL, PED, Apparecchi di sollevamento, CRITER, F-gas, UTA, Locali medici, Acque a uso umano, Registro eventi, Accreditamento, Referenti

#### Manutenzione → Sedi

- A cosa serve: Elenco degli edifici con ricerca e filtro per ambito e, a fianco, la mappa che vola sull'edificio scelto, in 2D, 3D o Modello (tetti e finestre).
- Permesso: `manutenzione.sedi`
- Comandi: Cerca per codice, comune, indirizzo o denominazione · Anche dismessi · Filtra per ambito · Torna all'edificio · 2D / 3D / Modello · Scadenze (filtro per stato)
- Guida: https://aura.statocritico.it/guida/manutenzione.html#sedi

#### Manutenzione → Padiglioni

- A cosa serve: Due tabelle: a sinistra le sedi con più di un padiglione, a destra i padiglioni della sede scelta, modificabili come in Patrimonio.
- Permesso: `manutenzione.padiglioni`
- Comandi: clic su una sede a sinistra · righe nuove già nella sede scelta
- Guida: https://aura.statocritico.it/guida/manutenzione.html#padiglioni

#### Manutenzione → Fascicolo

- A cosa serve: Tutte le scadenze di tutte le sedi; scelta una sede o un padiglione, il suo fascicolo con ciò che manca e lo ZIP per i controlli.
- Permesso: `manutenzione.fascicolo`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#fascicolo

#### Manutenzione → Nuovi impianti

- A cosa serve: A fine lavori si indica la sede, il tipo di impianto, se è stato installato, sostituito o dismesso, le date e le caratteristiche richieste.
- Permesso: `manutenzione.nuovi_impianti`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#nuovi-impianti

#### Manutenzione → Autorizzazioni

- A cosa serve: I titoli ambientali di ogni sede: AUA ed emissioni; scarichi, fosse e pozzi.
- Permesso: `manutenzione.autorizzazioni`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#autorizzazioni

#### Manutenzione → Ascensori

- A cosa serve: Ascensori, montacarichi, piattaforme e servoscala, con i loro documenti.
- Permesso: `manutenzione.ascensori`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#ascensori

#### Manutenzione → Impianti di terra

- A cosa serve: Impianti di messa a terra, con i loro documenti.
- Permesso: `manutenzione.terra`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#terra

#### Manutenzione → ATEX

- A cosa serve: Luoghi con pericolo di esplosione e i loro impianti elettrici, con i documenti.
- Permesso: `manutenzione.atex`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#atex

#### Manutenzione → Illuminazione di emergenza

- A cosa serve: Gli impianti di illuminazione di emergenza di ogni sede (apparecchi, autonomia, tipo di prove).
- Permesso: `manutenzione.illum`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#illum

#### Manutenzione → Rivelazione incendi (IRAI)

- A cosa serve: Gli impianti di rivelazione e allarme incendio: tipo, numero di rivelatori e pulsanti, luogo presidiato.
- Permesso: `manutenzione.irai`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#irai

#### Manutenzione → Quadri elettrici

- A cosa serve: I quadri elettrici con sigla, tipo, quadro a monte, alimentazione, corrente e data dello schema.
- Permesso: `manutenzione.quadri`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#quadri

#### Manutenzione → Scariche atmosferiche

- A cosa serve: Valutazioni del rischio da fulmine e impianti di protezione.
- Permesso: `manutenzione.scariche_atm`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#scariche-atm

#### Manutenzione → UPS e gruppi elettrogeni

- A cosa serve: UPS, gruppi elettrogeni e soccorritori con potenza, servizi alimentati e batterie.
- Permesso: `manutenzione.ups_ge`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#ups-ge

#### Manutenzione → INAIL

- A cosa serve: Pratiche presentate con il portale CIVA per ogni sede o padiglione, con stato e termine.
- Permesso: `manutenzione.inail`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#inail

#### Manutenzione → PED

- A cosa serve: Attrezzature a pressione, con i loro documenti.
- Permesso: `manutenzione.ped`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#ped

#### Manutenzione → Apparecchi di sollevamento

- A cosa serve: Paranchi, gru, piattaforme aeree e carrelli, con i loro documenti.
- Permesso: `manutenzione.sollevamento`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#sollevamento

#### Manutenzione → CRITER

- A cosa serve: Tiene gli impianti termici registrati nel catasto regionale.
- Permesso: `manutenzione.criter`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#criter

#### Manutenzione → F-gas

- A cosa serve: Apparecchiature con gas fluorurati: CO2 equivalente, controlli dovuti, divieti di ricarica, documenti e dichiarazioni annuali.
- Permesso: `manutenzione.fgas`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#fgas

#### Manutenzione → UTA

- A cosa serve: Le unità di trattamento aria con locali serviti, portate, filtri e umidificazione.
- Permesso: `manutenzione.uta`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#uta

#### Manutenzione → Locali medici

- A cosa serve: Planimetrie con i gruppi dei locali e verbali delle verifiche.
- Permesso: `manutenzione.locali_medici`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#locali-medici

#### Manutenzione → Acque a uso umano

- A cosa serve: Impianti idrici, valutazioni del rischio, campionamenti e misure, legionella compresa.
- Permesso: `manutenzione.acqua`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#acqua

#### Manutenzione → Registro eventi

- A cosa serve: Eventi della legionella con interventi ed esiti; il registro si scarica e si importa in Excel.
- Permesso: `manutenzione.registro_eventi`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#registro-eventi

#### Manutenzione → Accreditamento **[In arrivo]**

- A cosa serve: Requisiti tecnici e documenti per l'autorizzazione all'esercizio e l'accreditamento.
- Permesso: `manutenzione.sanitaria`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#sanitaria

#### Manutenzione → Referenti

- A cosa serve: Chi firma per ogni sede, con le richieste di sottoscrizione dei locali medici per e-mail.
- Permesso: `manutenzione.referenti`
- Guida: https://aura.statocritico.it/guida/manutenzione.html#referenti

### Prev. incendi

Prevenzione incendi delle sedi: adeguamento con l'albero di ambiti, sedi e attività, SCIA, CPI e rinnovi, gestione della sicurezza antincendio, fabbisogno e documento di strategia annuale.

- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html
- Schede (10): Sedi, Adeguamento, Attività soggette, Scadenze, Documenti VVF, Elenco DPR 151, SGSA, Programma e risorse, Documento di strategia, Riferimenti

#### Prev. incendi → Sedi

- A cosa serve: Come Manutenzione → Sedi: elenco degli edifici e mappa 2D/3D.
- Permesso: `prevenzione_incendi.sedi`
- Comandi: Cerca per codice, comune, indirizzo o denominazione · Filtra per ambito · 2D / 3D / Modello
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#sedi

#### Prev. incendi → Adeguamento

- A cosa serve: Lo stato di adeguamento antincendio di tutte le sedi, in un albero e nelle tabelle del piano.
- Permesso: `prevenzione_incendi.adeguamento`
- Comandi: Attività sanitarie / Altre attività · Ambito, stato, ricerca · Espandi tutto / Comprimi · Scarica
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento
- Sotto-schede:
  - **Albero**: Ambiti, sedi e attività con lo stato e la scadenza; due interruttori mostrano o nascondono le attività sanitarie e le altre. → https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento-albero
  - **Piano delle strutture**: Una riga per struttura: tipologia, percorso, stato, step raggiunto e testo per il documento. → https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento-strutture
  - **Lotti e padiglioni**: I lotti con la superficie, per la percentuale adeguata. → https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento-lotti
  - **Interventi e costi**: Lavori da fare con importo, step, finanziamento e contratto. → https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento-interventi
  - **Incarichi**: Incarichi ai professionisti antincendio. → https://aura.statocritico.it/guida/prevenzione_incendi.html#adeguamento-incarichi

#### Prev. incendi → Attività soggette

- A cosa serve: Le attività soggette di ogni sede (una per tipo, padiglione facoltativo) con tipo di permesso, riferimenti, date e prossimo rinnovo, e lo storico delle pratiche.
- Permesso: `prevenzione_incendi.attivita`
- Comandi: Filtro Sede · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#attivita
- Sotto-schede:
  - **Attività delle sedi**: SCIA, DIA o CPI, riferimenti, data della SCIA, ultimo e prossimo rinnovo (calcolato: 5 anni, 10 per le attività 6, 7, 8, 64, 71, 72 e 77). → https://aura.statocritico.it/guida/prevenzione_incendi.html#attivita-attivita-sedi
  - **Pratiche**: Storico delle pratiche di ogni attività (SCIA, rinnovi, varianti, cessazione) con la sottoclasse e la categoria di allora; la pratica più recente aggiorna l'attività. → https://aura.statocritico.it/guida/prevenzione_incendi.html#attivita-pratiche

#### Prev. incendi → Scadenze

- A cosa serve: I rinnovi periodici scaduti e in scadenza, con sede, attività, posizione VVF e Comando; ogni lunedì anche per e-mail.
- Permesso: `prevenzione_incendi.scadenze`
- Comandi: Periodo (3 mesi, 6 mesi, 1 anno, 2 anni, tutti)
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#scadenze

#### Prev. incendi → Documenti VVF

- A cosa serve: I PDF e le planimetrie della cartella VVF di ogni ambito, sede per sede.
- Permesso: `prevenzione_incendi.documenti`
- Comandi: Cerca una sede · Apri / Scarica
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#documenti

#### Prev. incendi → Elenco DPR 151

- A cosa serve: Le 80 attività dell'Allegato I del D.P.R. 151/2011 per sottoclasse e categoria (es. 68.3.B); quelle in evidenza si ripetono in cima alle scelte.
- Permesso: `prevenzione_incendi.elenco`
- Comandi: In evidenza · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#elenco

#### Prev. incendi → SGSA

- A cosa serve: Il sistema di gestione della sicurezza antincendio: squadre, addetti, formazione, piani di emergenza ed eventi.
- Permesso: `prevenzione_incendi.squadra`
- Comandi: Anno · Scegli una sede
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra
- Sotto-schede:
  - **Squadre e CGE**: Addetti della squadra e centro di gestione delle emergenze di ogni struttura, con i totali. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-squadre
  - **Calcolo squadra**: Componenti aggiuntivi secondo il D.M. 19/3/2015, Titolo V, e classi della RTV V.11. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-calcolo
  - **Addetti**: Totale degli addetti designati, senza nomi. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-addetti
  - **Formazione ed esercitazioni**: Edizioni e costi, previsti e svolti. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-formazione
  - **Piani di emergenza**: Revisione, atto e prossima revisione di ogni sede. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-piani
  - **Eventi**: Incendi e principi di incendio. → https://aura.statocritico.it/guida/prevenzione_incendi.html#squadra-eventi

#### Prev. incendi → Programma e risorse

- A cosa serve: Quanto serve per ogni scadenza di legge e con quali risorse.
- Permesso: `prevenzione_incendi.programma`
- Comandi: Anno
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#programma
- Sotto-schede:
  - **Fabbisogno**: Somma degli interventi per scadenza, ambito e struttura, accanto alle stime comunicate. → https://aura.statocritico.it/guida/prevenzione_incendi.html#programma-fabbisogno
  - **Finanziamenti**: Finanziamenti con l'importo impegnato. → https://aura.statocritico.it/guida/prevenzione_incendi.html#programma-finanziamenti
  - **Stime comunicate**: Importi comunicati ad altri enti. → https://aura.statocritico.it/guida/prevenzione_incendi.html#programma-stime
  - **Spese SGSA**: Previsto e sostenuto per anno. → https://aura.statocritico.it/guida/prevenzione_incendi.html#programma-spese

#### Prev. incendi → Documento di strategia

- A cosa serve: Il documento annuale di strategia antincendio: AURA compila tabelle e totali dai dati.
- Permesso: `prevenzione_incendi.documento`
- Comandi: Nuova edizione · Word · Firma
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#documento
- Sotto-schede:
  - **Edizioni**: Una per anno, copiata dalla precedente. → https://aura.statocritico.it/guida/prevenzione_incendi.html#documento-edizioni
  - **Testi**: I capitoli, con segnaposto e tabelle. → https://aura.statocritico.it/guida/prevenzione_incendi.html#documento-testi
  - **Controlli**: Che cosa sistemare prima della firma. → https://aura.statocritico.it/guida/prevenzione_incendi.html#documento-controlli
  - **Anteprima**: Il documento impaginato e il Word. → https://aura.statocritico.it/guida/prevenzione_incendi.html#documento-anteprima

#### Prev. incendi → Riferimenti

- A cosa serve: Scadenze di legge, norme e procedure, gruppo di lavoro.
- Permesso: `prevenzione_incendi.riferimenti`
- Guida: https://aura.statocritico.it/guida/prevenzione_incendi.html#riferimenti
- Sotto-schede:
  - **Scadenze di legge**: Le scadenze del D.M. 19/3/2015 con le proroghe. → https://aura.statocritico.it/guida/prevenzione_incendi.html#riferimenti-scadenze-legge
  - **Norme e procedure**: Norme, procedure e atti citati nel documento. → https://aura.statocritico.it/guida/prevenzione_incendi.html#riferimenti-norme
  - **Gruppo di lavoro**: I componenti in carica. → https://aura.statocritico.it/guida/prevenzione_incendi.html#riferimenti-gruppo

### Energia

Energia delle sedi: edifici con la mappa e la scheda di ogni sede, APE e diagnosi, interventi di efficientamento, impianti di produzione disegnati sul 3D, contatori e consumi, curve di carico, convenzioni, CER, GSE, ARERA.

- Guida: https://aura.statocritico.it/guida/energia.html
- Schede (16): Sedi, APE, Diagnosi, Interventi, Autoproduzione, Officine, Clienti nascosti, Contatori, Curve di carico, Utenze, Cabine e depositi, CER, GSE, ARERA, Rendicontazioni, Collegamenti

#### Energia → Sedi

- A cosa serve: Elenco degli edifici con la mappa 2D/3D; scegliendo una sede si apre la scheda con tutti i suoi dati di energia.
- Permesso: `energia.sedi`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Cerca per codice, comune, indirizzo o denominazione · Anche dismessi · Filtra per ambito · Torna all'edificio
- Guida: https://aura.statocritico.it/guida/energia.html#sedi
- Sotto-schede:
  - **Scheda della sede**: Attestati, diagnosi, impianti, officine, contatori, consumi, CER, convenzioni GSE e ARERA della sede scelta. → https://aura.statocritico.it/guida/energia.html#sedi-scheda
  - **Coperture a falde**: Nella vista Modello i tetti si girano e si disegnano falda per falda. → https://aura.statocritico.it/guida/energia.html#sedi-tetti

#### Energia → APE

- A cosa serve: Attestati di prestazione energetica: codice, redazione, scadenza (10 anni), stato, professionista.
- Permesso: `energia.ape`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Filtro Sede · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/energia.html#ape
- Sotto-schede:
  - **Copertura delle sedi**: Sedi con obbligo (da 250 m² di superficie interna) e situazione: valido, in scadenza, da aggiornare, mancante, da verificare. → https://aura.statocritico.it/guida/energia.html#ape-copertura
  - **Padiglioni autonomi**: Padiglioni con contatori, APE e diagnosi propri: riga a parte nella copertura. → https://aura.statocritico.it/guida/energia.html#ape-padiglioni

#### Energia → Diagnosi

- A cosa serve: Diagnosi energetiche delle sedi con revisione, stato (vigente, da verificare, superata), superficie e consumi reali.
- Permesso: `energia.diagnosi`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Filtro Sede
- Guida: https://aura.statocritico.it/guida/energia.html#diagnosi
- Sotto-schede:
  - **Copertura delle sedi**: Sedi con obbligo da 500 m² di superficie interna. → https://aura.statocritico.it/guida/energia.html#diagnosi-copertura

#### Energia → Interventi

- A cosa serve: Interventi di efficientamento con anno di esercizio e risparmi annui stimati di calore, elettricità, acqua ed euro.
- Permesso: `energia.interventi`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Filtro Sede
- Guida: https://aura.statocritico.it/guida/energia.html#interventi
- Sotto-schede:
  - **Riepilogo**: Risparmi per anno e per sede, in kWh, tep ed euro. → https://aura.statocritico.it/guida/energia.html#interventi-riepilogo

#### Energia → Autoproduzione

- A cosa serve: Impianti di produzione: tipo, potenza, codici GAUDÌ, POD, stato (studio, progetto, lavori, allacciamento, esercizio, dismesso), anno della pratica CB, cartella dei documenti.
- Permesso: `energia.autoproduzione`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Filtro Sede · Copia il percorso
- Guida: https://aura.statocritico.it/guida/energia.html#autoproduzione
- Sotto-schede:
  - **Mappa**: Il fotovoltaico si disegna come superficie (tetto piano, falda, terra, pensilina), la cogenerazione si colloca come punto sull'edificio 3D. → https://aura.statocritico.it/guida/energia.html#autoproduzione-mappa
  - **Da associare**: Impianti senza sede, raggruppati per ambito territoriale. → https://aura.statocritico.it/guida/energia.html#autoproduzione-da-associare

#### Energia → Officine

- A cosa serve: Officine elettriche: codice ditta, tipo, codice tributo, ufficio delle dogane.
- Permesso: `energia.officine`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Filtro Sede
- Guida: https://aura.statocritico.it/guida/energia.html#officine

#### Energia → Clienti nascosti

- A cosa serve: Utenze di terzi dentro le sedi: uso, destinatario, POD, separazione elettrica e catastale, attività da fare.
- Permesso: `energia.clienti_nascosti`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Filtro Sede
- Guida: https://aura.statocritico.it/guida/energia.html#clienti-nascosti

#### Energia → Contatori

- A cosa serve: Punti di fornitura di elettricità (bassa o media tensione), gas, acqua e teleriscaldamento con i dati delle agevolazioni.
- Permesso: `energia.contatori`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa da Excel o CSV · Importa i consumi · Elenco delle agevolazioni
- Guida: https://aura.statocritico.it/guida/energia.html#contatori
- Sotto-schede:
  - **Consumi**: Consumi e costi per contatore, anno e mese, in sola lettura. → https://aura.statocritico.it/guida/energia.html#contatori-consumi

#### Energia → Curve di carico

- A cosa serve: Misure ogni 15 minuti, o ogni ora per gli anni passati, di energia attiva e reattiva, prelevata e immessa, e della produzione di ogni impianto.
- Permesso: `energia.curve`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Importa CSV · Importa più punti · Excel · CSV
- Guida: https://aura.statocritico.it/guida/energia.html#curve
- Sotto-schede:
  - **Accedi**: Accesso personale a e-distribuzione e al Portale Consumi dentro AURA. → https://aura.statocritico.it/guida/energia.html#curve-accedi
  - **Scarica**: I mesi mancanti da e-distribuzione dopo l'accesso. → https://aura.statocritico.it/guida/energia.html#curve-scarica
  - **Archivio**: Un mese per riga, con intervalli attesi e presenti. → https://aura.statocritico.it/guida/energia.html#curve-archivio

#### Energia → Utenze

- A cosa serve: Convenzioni di fornitura con i punti serviti.
- Permesso: `energia.utenze`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/energia.html#utenze
- Sotto-schede:
  - **Punti**: Contatori di ogni convenzione. → https://aura.statocritico.it/guida/energia.html#utenze-punti
  - **Moduli di adesione**: Compila il modulo Excel della centrale di committenza con i punti scelti. → https://aura.statocritico.it/guida/energia.html#utenze-moduli

#### Energia → Cabine e depositi

- A cosa serve: Cabine di media tensione con le verifiche delle protezioni; depositi di carburante con i serbatoi e gli adempimenti verso le dogane.
- Permesso: `energia.cabine_depositi`
- Guida: https://aura.statocritico.it/guida/energia.html#cabine-depositi

#### Energia → CER

- A cosa serve: Comunità energetiche rinnovabili a cui l'ente aderisce, con documenti e atti.
- Permesso: `energia.cer`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Quadro · Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/energia.html#cer
- Sotto-schede:
  - **Comunità, cabine, ruoli e POD**: Cabine primarie, ruolo dell'ente (socio fondatore, prosumer, produttore, consumer) e POD presenti. → https://aura.statocritico.it/guida/energia.html#cer-dati

#### Energia → GSE

- A cosa serve: Convenzioni di Scambio sul posto, Ritiro dedicato, Conto energia e Conto termico, con l'attività istituzionale o commerciale.
- Permesso: `energia.gse`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Tutte / Istituzionale / Commerciale / Da indicare · Solo attive
- Guida: https://aura.statocritico.it/guida/energia.html#gse
- Sotto-schede:
  - **Conto termico e CAR**: Domande di Conto termico e pratiche annuali di cogenerazione ad alto rendimento. → https://aura.statocritico.it/guida/energia.html#gse-pratiche

#### Energia → ARERA

- A cosa serve: Anagrafica operatori, con il termine di 15 giorni per comunicare le variazioni.
- Permesso: `energia.arera`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/energia.html#arera
- Sotto-schede:
  - **Indagini, produzione e contributo**: Scadenze delle raccolte annuali, dati di produzione per impianto con i controlli ed Excel, dati per i modelli del contributo. → https://aura.statocritico.it/guida/energia.html#arera-raccolte

#### Energia → Rendicontazioni

- A cosa serve: Regione: registro delle comunicazioni annuali con scadenza, stato, invio e file.
- Permesso: `energia.rendicontazioni`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Elenco / Scheda singola
- Guida: https://aura.statocritico.it/guida/energia.html#rendicontazioni

#### Energia → Collegamenti

- A cosa serve: Indirizzo e accesso delle piattaforme di gestione dell'energia (Elyx, Ento) e confronto di siti e contatori.
- Permesso: `energia.collegamenti`
- Chi la vede: Le schede nascono con il permesso che il gruppo aveva su Energia.
- Comandi: Salva · Prova collegamento · Confronta
- Guida: https://aura.statocritico.it/guida/energia.html#collegamenti
- Sotto-schede:
  - **Codici delle sedi**: A quale sede corrispondono i codici usati nei file e nelle altre piattaforme. → https://aura.statocritico.it/guida/energia.html#collegamenti-codici
  - **Impostazioni**: Quale fonte prevale per le curve e per i consumi. → https://aura.statocritico.it/guida/energia.html#collegamenti-impostazioni

### Archivi

Fonti esterne e banche dati: pacchetti, censimento MEF, popolamento da banche dati pubbliche, aggiornamenti normativi, monitor delle convenzioni, server MCP, argomenti dell'assistente, ricerca web, webhook e percorsi.

- Guida: https://aura.statocritico.it/guida/archivi.html
- Schede (10): Pacchetti, Censimento MEF, Popola da banche dati, Aggiornamenti, Monitor convenzioni, Server MCP, Argomenti, Ricerca web, Webhook, Percorsi

#### Archivi → Pacchetti

- A cosa serve: Pacchetti di modelli e checklist da installare o aggiornare, con l'analisi oggetto per oggetto.
- Permesso: `archivi.pacchetti`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Carica pacchetto · Importa · Esporta
- Guida: https://aura.statocritico.it/guida/archivi.html#pacchetti

#### Archivi → Censimento MEF

- A cosa serve: Confronto con il censimento degli immobili pubblici del MEF: proposte di dati mancanti delle sedi e unità catastali nuove, applicate solo se scelte.
- Permesso: `archivi.censimento_mef`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Carica il file / scarica dal sito del MEF · Anteprima · Conferma
- Guida: https://aura.statocritico.it/guida/archivi.html#censimento-mef

#### Archivi → Popola da banche dati

- A cosa serve: Importazione da banche dati pubbliche: si scarica, si confronta (nuovi, uguali, diversi) e si importano solo le righe scelte. Mai doppioni, mai cancellazioni.
- Permesso: `archivi.popola`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Scarica · Anteprima · Importa
- Guida: https://aura.statocritico.it/guida/archivi.html#popola
- Sotto-schede:
  - **Comuni**: Elenco ufficiale dei comuni ISTAT, scelta delle province, anteprima per codice ISTAT. → https://aura.statocritico.it/guida/archivi.html#popola-comuni
  - **Sedi**: Proposte di sedi dal censimento MEF. → https://aura.statocritico.it/guida/archivi.html#popola-sedi
  - **Posizioni (ANNCSU)**: Coordinate delle sedi dai numeri civici dell'archivio nazionale ANNCSU. → https://aura.statocritico.it/guida/archivi.html#popola-posizioni
  - **Catasto**: Particelle dalla cartografia catastale e dai dati di Zornade. → https://aura.statocritico.it/guida/archivi.html#popola-catasto
  - **Contratti**: Contratti per CIG dalla Banca dati nazionale dei contratti pubblici di ANAC. → https://aura.statocritico.it/guida/archivi.html#popola-contratti
  - **Operatori**: Operatori aggiudicatari per codice fiscale o partita IVA da ANAC. → https://aura.statocritico.it/guida/archivi.html#popola-operatori

#### Archivi → Aggiornamenti

- A cosa serve: Fonti aggiornate ogni notte (Normattiva…), temi sorvegliati e i tuoi avvisi normativi.
- Permesso: `archivi.aggiornamenti`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Aggiorna ora · Nuovo tema · Ricevi avvisi normativi · Segna tutti come letti
- Guida: https://aura.statocritico.it/guida/archivi.html#aggiornamenti
- Sotto-schede:
  - **Fonti**: Stato dell'ultimo aggiornamento delle fonti esterne e «Aggiorna ora». → https://aura.statocritico.it/guida/archivi.html#aggiornamenti-fonti
    - **Contratti collettivi (CNEL)**: Elenco dei CCNL dall'Archivio del CNEL: scarico settimanale, Aggiorna ora, Carica file del CNEL. → https://aura.statocritico.it/guida/archivi.html#aggiornamenti-fonti-ccnl
    - **Vocabolario CPV**: Codici CPV 2008: controllo mensile della versione pubblicata nel repository di AURA, Controlla ora, Carica il file di TED. → https://aura.statocritico.it/guida/archivi.html#aggiornamenti-fonti-cpv
  - **Temi sorvegliati**: Temi normativi seguiti: novità registrate, «È materiale» / «Non è materiale». → https://aura.statocritico.it/guida/archivi.html#aggiornamenti-temi
  - **I miei avvisi normativi**: Avvisi quando cambia un articolo citato in un atto in lavorazione. → https://aura.statocritico.it/guida/archivi.html#aggiornamenti-avvisi

#### Archivi → Monitor convenzioni

- A cosa serve: Pagine di convenzioni e listini controllate ogni notte, con avviso via email a chi le segue quando cambiano.
- Permesso: `archivi.monitor_convenzioni`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Aggiungi pagina · Controlla ora
- Guida: https://aura.statocritico.it/guida/archivi.html#monitor-convenzioni

#### Archivi → Server MCP

- A cosa serve: I servizi che danno ad AURA dati esterni aggiornati: una sotto-scheda per server con indirizzo, chiave, Interno/Esterno, Attivo, prova della connessione e classificazione degli strumenti.
- Permesso: `archivi.server_mcp`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Salva · Prova connessione · Interno / Esterno · Aggiorna elenco (strumenti) · Lettura / Scrittura
- Guida: https://aura.statocritico.it/guida/archivi.html#server-mcp
- Sotto-schede:
  - **Normattiva (normattiva-mcp)**: Norme vigenti di Normattiva. → https://aura.statocritico.it/guida/archivi.html#server-mcp-normattiva
  - **Dati catastali e territoriali (Zornade)**: Dati catastali e territoriali; servizio esterno con chiave. → https://aura.statocritico.it/guida/archivi.html#server-mcp-zornade
  - **Contratti pubblici (ANAC)**: Contratti dell'ente dalla BDNCP di ANAC: copia locale, ricerca, verifica dei CIG e confronto con i contratti di AURA. → https://aura.statocritico.it/guida/archivi.html#server-mcp-anac
  - **AURA (questo server)**: AURA stessa come server MCP per programmi esterni, con chiavi personali. → https://aura.statocritico.it/guida/archivi.html#server-mcp-aura
  - **Assistente specialistico**: Fonti ufficiali per argomento, norme regionali e bandi aperti. → https://aura.statocritico.it/guida/archivi.html#server-mcp-specialistica
  - **Dati ospedalieri SISEPS**: Posti letto e giornate di degenza dalla banca dati regionale SISEPS / ReportER, per stabilimento, con l'abbinamento alle sedi. → https://aura.statocritico.it/guida/archivi.html#server-mcp-siseps
  - **Strumenti**: Strumenti di ogni server classificati lettura o scrittura: una scrittura richiede l'approvazione di chi l'ha generata. → https://aura.statocritico.it/guida/archivi.html#server-mcp-strumenti

#### Archivi → Argomenti

- A cosa serve: Norme e documenti di ogni argomento dell'assistente specialistico, aggiornamento notturno e server di distribuzione degli elenchi.
- Permesso: `archivi.argomenti`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Aggiungi · Conferma (novità) · Aggiorna ora · Controlla · Applica aggiornamento · Salva la regione
- Guida: https://aura.statocritico.it/guida/archivi.html#argomenti
- Sotto-schede:
  - **Fonti per argomento**: Norme, sentenze, pareri e regole tecniche dell'argomento: filtri, aggiunta, modifica, conferma delle novità. → https://aura.statocritico.it/guida/archivi.html#argomenti-fonti
  - **Aggiornamento e distribuzione**: Ultimo giro notturno, «Aggiorna ora» e server di distribuzione degli elenchi. → https://aura.statocritico.it/guida/archivi.html#argomenti-aggiornamento

#### Archivi → Ricerca web

- A cosa serve: Motore di ricerca su internet dell'assistente (Tavily, Brave, Anthropic o SearXNG gratuito sul server dell'ente), con chiave cifrata o indirizzo del server e domini preferiti; le domande escono pseudonimizzate.
- Permesso: `archivi.ricerca_web`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Salva · Aggiungi i consigliati · Prova
- Guida: https://aura.statocritico.it/guida/archivi.html#ricerca-web

#### Archivi → Webhook

- A cosa serve: Webhook in uscita verso altri sistemi (oggi Bitrix24): indirizzo cifrato, mappatura dei campi, anteprima, applica e registro dei giri.
- Permesso: `archivi.webhook`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Comandi: Aggiungi webhook · Salva indirizzo · Prova connessione · Salva mappatura · Anteprima · Applica
- Guida: https://aura.statocritico.it/guida/archivi.html#webhook

#### Archivi → Percorsi

- A cosa serve: Cartelle dell'archivio usate da AURA (contratti, catasto, visure, energia, normativa): qui in consultazione.
- Permesso: `archivi.percorsi`
- Chi la vede: Predefinito «Inattivo» per i gruppi diversi da Admin; si apre ad altri gruppi in Amministrazione → Organizzazione → Gruppi.
- Guida: https://aura.statocritico.it/guida/archivi.html#percorsi

### Trasparenza

Registro degli obblighi di pubblicazione con le scadenze, confronto dei contratti con il sito dell'ente, verifiche ANAC di Amministrazione trasparente, anticorruzione (mappatura dei processi, rischi e misure) e performance (obiettivi del PIAO).

- Guida: https://aura.statocritico.it/guida/trasparenza.html
- Schede (5): Obblighi, Contratti pubblicati, Verifiche ANAC, Anticorruzione, Performance

#### Trasparenza → Obblighi

- A cosa serve: Registro degli obblighi di pubblicazione dell'ufficio: norma, responsabile, scadenza, ultima pubblicazione e controllo notturno della pagina del sito.
- Permesso: `trasparenza.obblighi`
- Chi la vede: Utenti di un ente con il modulo trasparenza e con permesso sulla scheda; nasce con il permesso della scheda Contratti.
- Comandi: Controlla ora il sito · Aggiungi obbligo · Modifica · Apri la pagina
- Guida: https://aura.statocritico.it/guida/trasparenza.html#obblighi

#### Trasparenza → Contratti pubblicati

- A cosa serve: Confronto dei CIG dei contratti di AURA con quelli pubblicati sul sito dell'ente: non trovati, con segnalazioni, senza CIG, righe del sito da controllare.
- Permesso: `trasparenza.contratti`
- Chi la vede: Utenti di un ente con il modulo trasparenza e con permesso sulla scheda; nasce con il permesso della scheda Contratti.
- Comandi: Da non pubblicare · Excel per il portale · Cerca sul sito
- Guida: https://aura.statocritico.it/guida/trasparenza.html#contratti-pubblicati

#### Trasparenza → Verifiche ANAC

- A cosa serve: Verifica dei dati pubblicati in Amministrazione trasparente secondo gli schemi ANAC, generazione delle schede e del verbale.
- Permesso: `trasparenza.verifiche_anac`
- Chi la vede: Utenti con ruolo trasparenza e modulo dell'ente, con permesso sulla scheda.
- Comandi: Normativa di riferimento
- Guida: https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac
- Sotto-schede:
  - **Analisi**: Analisi con l'IA di una pagina web o di documenti caricati. → https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac-analisi
  - **Schede**: Moduli conformi agli schemi ANAC, precompilabili da una fonte. → https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac-schede
  - **Risultati**: Editor del risultato o della scheda: salva, scarica in PDF o Word, dati in JSON/XML/CSV. → https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac-risultati
  - **Analisi avviate**: Analisi degli ultimi 30 giorni con lo stato. → https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac-analisi-avviate
  - **Procedimenti**: Catalogo dei procedimenti con i dati dell'art. 35 d.lgs. 33/2013. → https://aura.statocritico.it/guida/trasparenza.html#verifiche-anac-procedimenti

#### Trasparenza → Anticorruzione

- A cosa serve: Mappatura dei processi, rischi corruttivi, misure, proposte e monitoraggio; pubblicazione della mappatura per i cittadini.
- Permesso: `trasparenza.anticorruzione`
- Chi la vede: Utenti con ruoli dell'anticorruzione (RPCT, referenti) e modulo dell'ente, con permesso sulla scheda.
- Guida: https://aura.statocritico.it/guida/trasparenza.html#anticorruzione
- Sotto-schede:
  - **Mappatura**: Aree, processi, attività, rischi e misure; dati art. 35 dei procedimenti; pubblicazione. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-mappatura
  - **Elenco**: Vista tabellare della mappatura. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-elenco
  - **Catalogo**: Catalogo di processi e procedimenti. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-catalogo
  - **Proposte**: Proposte dei referenti da decidere. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-proposte
  - **Monitoraggio**: Monitoraggio delle misure. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-monitoraggio
  - **Riepilogo**: Riepilogo e indicatori. → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-riepilogo
  - **Relazioni**: Relazioni RPCT e PIAO (solo RPCT). → https://aura.statocritico.it/guida/trasparenza.html#anticorruzione-relazioni

#### Trasparenza → Performance

- A cosa serve: Obiettivi del PIAO per struttura, con azioni, misure e avanzamento.
- Permesso: `trasparenza.performance`
- Chi la vede: Utenti con ruoli della performance; oggi attiva solo per gli amministratori, per gli altri visibile ma disattivata in attesa di verifica.
- Guida: https://aura.statocritico.it/guida/trasparenza.html#performance
- Sotto-schede:
  - **Obiettivi**: Obiettivi per struttura. → https://aura.statocritico.it/guida/trasparenza.html#performance-obiettivi
  - **Proposte**: Proposte da approvare. → https://aura.statocritico.it/guida/trasparenza.html#performance-proposte
  - **Riepilogo**: Avanzamento. → https://aura.statocritico.it/guida/trasparenza.html#performance-riepilogo
  - **Radici**: Collegamento con le misure (se disponibili). → https://aura.statocritico.it/guida/trasparenza.html#performance-radici
  - **PIAO**: Importazione degli obiettivi dal PIAO (amministratore). → https://aura.statocritico.it/guida/trasparenza.html#performance-piao
  - **Relazione**: Relazione sulla performance (amministratore). → https://aura.statocritico.it/guida/trasparenza.html#performance-relazione

### Strumenti

Strumenti di uso quotidiano per tutti: da PDF a documento modificabile; ricerche senza risposta e feedback; macro e procedure guidate.

- Guida: https://aura.statocritico.it/guida/strumenti.html
- Schede (3): Da PDF a documento modificabile, Ricerche e feedback, Macro

#### Strumenti → Da PDF a documento modificabile

- A cosa serve: Converte un PDF in un documento Word o OpenDocument.
- Permesso: `strumenti.da_pdf`
- Chi la vede: Tutti i gruppi (predefinito «Usa», Visitatori compresi).
- Comandi: Scegli il PDF e converti · Aggiorna
- Guida: https://aura.statocritico.it/guida/strumenti.html#da-pdf

#### Strumenti → Ricerche e feedback

- A cosa serve: Ricerche senza risposta e giudizi di utenti e cittadini sulle pagine pubbliche e sulla mappatura.
- Permesso: `strumenti.feedback`
- Chi la vede: Utenti con ruolo di analisi delle ricerche; oggi attiva solo per gli amministratori (per gli altri disattivata in attesa di verifica).
- Comandi: Segna gestita · CSV · Anche le gestite
- Guida: https://aura.statocritico.it/guida/strumenti.html#feedback
- Sotto-schede:
  - **Senza risposta**: Domande che non hanno trovato risultati. → https://aura.statocritico.it/guida/strumenti.html#feedback-senza-risposta
  - **Feedback**: Giudizi utili / non utili. → https://aura.statocritico.it/guida/strumenti.html#feedback-feedback
  - **Riepilogo**: Ricerche per mese, utenti interni e cittadini. → https://aura.statocritico.it/guida/strumenti.html#feedback-riepilogo

#### Strumenti → Macro

- A cosa serve: Le macro dell'utente, le procedure guidate già pronte di ogni pagina e le esecuzioni.
- Permesso: `strumenti.macro`
- Chi la vede: Predefinito «Usa» per tutti i gruppi, «Inattivo» per i Visitatori. Vale per la scheda e per le procedure di Strumenti: «Mostra» solo quelle che leggono, «Inattivo» nessuna. Ogni altra voce ha la sua riga «Macro» nei Gruppi.
- Comandi: Nuova macro · Duplica · Condividi con l'ente (amministratore) · Prova · Scrivi la bozza · Riprendi
- Guida: https://aura.statocritico.it/guida/strumenti.html#macro
- Sotto-schede:
  - **Le mie macro**: Macro scritte dall'utente o condivise con l'ente; editor con controllo, operazioni, guida e assistente. → https://aura.statocritico.it/guida/strumenti.html#macro-mie
  - **Procedure**: Le procedure già pronte, per voce del menu: si leggono, si avviano e si duplicano. → https://aura.statocritico.it/guida/strumenti.html#macro-procedure
  - **Esecuzioni**: Le procedure avviate, con l'esito, e quelle in sospeso da riprendere. → https://aura.statocritico.it/guida/strumenti.html#macro-esecuzioni

### Amministrazione

Configurazione dell'ente: accesso, organizzazione (profilo, strutture, gruppi, utenti, destinatari delle e-mail, dati per gli atti), configurazione (percorsi, RAG, posta, stato dei servizi), riservatezza, registro IA e pacchetti.

- Guida: https://aura.statocritico.it/guida/amministrazione.html
- Schede (6): Accesso, Organizzazione, Configurazione, Riservatezza, Registro IA, Pacchetti

#### Amministrazione → Accesso

- A cosa serve: Modi di accesso: utenti locali, Active Directory (LDAPS) e Keycloak (OpenID Connect), con la prova.
- Permesso: `amministrazione.accesso`
- Chi la vede: Amministratori.
- Comandi: Prova Active Directory · Prova con un account · Verifica il certificato del server · Prova il collegamento · Salva
- Guida: https://aura.statocritico.it/guida/amministrazione.html#accesso
- Sotto-schede:
  - **Active Directory**: URL, dominio, certificato della CA; i gruppi AD sono solo informativi. → https://aura.statocritico.it/guida/amministrazione.html#accesso-active-directory
  - **Keycloak**: Issuer, client ID, client secret cifrato, scope, testo del pulsante, indirizzo di ritorno. → https://aura.statocritico.it/guida/amministrazione.html#accesso-keycloak

#### Amministrazione → Organizzazione

- A cosa serve: Chi è l'ente e come è organizzato: profilo, strutture, gruppi, utenti, RUP, destinatari delle e-mail, dati per gli atti.
- Chi la vede: Amministratori.
- Guida: https://aura.statocritico.it/guida/amministrazione.html#organizzazione
- Sotto-schede:
  - **Profilo dell'ente**: Nome, logo, caratteristiche dell'ente (contesto per l'IA) e testo per l'assistenza agli utenti. → https://aura.statocritico.it/guida/amministrazione.html#profilo
  - **Strutture organizzative**: Albero delle strutture con recapiti e responsabili; utenti di ciascuna. → https://aura.statocritico.it/guida/amministrazione.html#strutture
  - **Dati strutture**: Tutti i dati delle strutture in una tabella con l'albero nella prima colonna, oppure in scheda con l'albero a sinistra. → https://aura.statocritico.it/guida/amministrazione.html#dati-strutture
  - **Gruppi**: Matrice gruppi × voci del menu: per ogni scheda Usa, Mostra o Inattivo; ruoli interni del gruppo; permessi dei singoli utenti. → https://aura.statocritico.it/guida/amministrazione.html#gruppi
    - **Singoli utenti**: Per ogni utente e ogni scheda: «Da gruppo» (predefinito) oppure Usa, Mostra, Inattivo solo per lui, che prevalgono sul gruppo. → https://aura.statocritico.it/guida/amministrazione.html#gruppi-singoli-utenti
  - **Utenti**: Utenti in tre colonne: Visitatori da assegnare, gruppi, utenti del gruppo scelto; azzeramento del secondo fattore. → https://aura.statocritico.it/guida/amministrazione.html#utenti
  - **RUP**: Anagrafica dei RUP per gli atti, con l'importazione dall'elenco in Word; tra i RUP si scelgono anche gli assistenti. → https://aura.statocritico.it/guida/amministrazione.html#rup
  - **Destinatari delle e-mail**: Una scheda per ogni tipo di e-mail di AURA, con gli utenti che la ricevono e la loro sigla per i contratti. → https://aura.statocritico.it/guida/amministrazione.html#gruppi-destinatari-email
  - **Dati per gli atti**: Formato dei documenti che AURA crea, dati dell'ente richiesti dai modelli di atto e carta intestata. Arancio finché manca qualcosa. → https://aura.statocritico.it/guida/amministrazione.html#dati-atti

#### Amministrazione → Configurazione

- A cosa serve: I collegamenti di AURA: percorsi delle cartelle, RAG, posta in uscita, stato dei servizi.
- Chi la vede: Amministratori.
- Guida: https://aura.statocritico.it/guida/amministrazione.html#configurazione
- Sotto-schede:
  - **Percorsi**: Cartella dell'archivio dei contratti montata sul server e sottocartelle di catasto, visure, energia e normativa. → https://aura.statocritico.it/guida/amministrazione.html#percorsi
  - **Collegamento al RAG**: Collegamento all'archivio documentale (RAG) per l'assistente: indirizzo e chiave cifrata. → https://aura.statocritico.it/guida/amministrazione.html#rag
  - **Posta in uscita**: Server SMTP da cui partono le email di AURA (avvisi, proposte, monitor). → https://aura.statocritico.it/guida/amministrazione.html#posta
  - **Stato dei servizi**: Controllo in un colpo solo dei servizi da cui dipende AURA, con l'impatto e cosa fare. → https://aura.statocritico.it/guida/amministrazione.html#stato-servizi

#### Amministrazione → Riservatezza

- A cosa serve: Modalità del controllo delle uscite (rigida, bilanciata, aperta), stato dei modelli interno ed esterno, prova del riconoscitore, pseudonimizzazione e registro delle uscite.
- Permesso: `amministrazione.riservatezza`
- Chi la vede: Amministratori (la modalità la cambia solo l'amministratore).
- Comandi: modalità · Pseudonimizza i testi inviati al modello esterno · Prova · Pseudonimizza
- Guida: https://aura.statocritico.it/guida/amministrazione.html#riservatezza

#### Amministrazione → Registro IA

- A cosa serve: Ogni richiesta ai modelli di IA (chi, quando, funzione, modello, interno o esterno, esito, durata), mai i testi; filtri, riepilogo, CSV, conservazione.
- Permesso: `amministrazione.registro_ia`
- Chi la vede: Solo amministratori (anche se un gruppo avesse la scheda).
- Comandi: Scarica (Excel, LibreOffice, CSV) · Conservazione del registro IA
- Guida: https://aura.statocritico.it/guida/amministrazione.html#registro-ia

#### Amministrazione → Pacchetti

- A cosa serve: Come Archivi → Pacchetti: installazione e aggiornamento dei pacchetti di modelli e checklist.
- Permesso: `amministrazione.pacchetti`
- Chi la vede: Amministratori, se l'ente usa la redazione o l'anticorruzione.
- Comandi: Carica pacchetto · Importa · Esporta
- Guida: https://aura.statocritico.it/guida/amministrazione.html#pacchetti

### Menu utente

Si apre dall'avatar in basso a sinistra (https://aura.statocritico.it/guida/home.html#menu-utente):

- **Il mio profilo**: Struttura organizzativa e settore dell'utente. → https://aura.statocritico.it/guida/home.html#il-mio-profilo
- **Avvisi normativi**: Gli articoli di legge cambiati che sono citati nei tuoi atti in lavorazione. → https://aura.statocritico.it/guida/home.html#avvisi-normativi
- **Chiavi per strumenti MCP**: Chiavi personali per usare AURA come server MCP da un programma esterno. → https://aura.statocritico.it/guida/home.html#chiavi-mcp
- **Richieste da approvare**: Scritture dei server MCP generate da te, da approvare o rifiutare. → https://aura.statocritico.it/guida/home.html#richieste-da-approvare
- **Assistenza**: Testo di assistenza configurato dall'ente (se c'è).
- **Cambia la password**: Solo per gli utenti locali.
- **Secondo fattore**: Solo amministratori: codice TOTP, codici di recupero. → https://aura.statocritico.it/guida/home.html#secondo-fattore
- **Informazioni e licenza**: Versione, licenza AGPL e componenti esterni.
- **Esci**: Chiude la sessione.

---

## 7. Regole di dominio

### Codici dei contratti

Ogni contratto ha un codice che dice famiglia, anno e categoria. Codice, anno, categoria, progressivo e
sigla sono **fissi dalla creazione**. Dettagli: https://aura.statocritico.it/guida/contratti.html#codici-contratto

| Famiglia | Forma del codice | Esempio | Sotto-voce di Contratti |
|---|---|---|---|
| Affidamento diretto e altri tipi (anche senza tipo) | `AAXNN`: anno a due cifre, lettera della categoria, progressivo | `26L05` | Diretti |
| Accordo quadro (tipo AQ) | `AQNN` | `AQ03` | Accordi quadro |
| Contratto applicativo (tipo CA) | `AQNNCANN`: accordo quadro + numero dell'applicativo | `AQ03CA04` | Contratti applicativi |
| Gara (tipo BG) | `AAGNN`: la G sta solo nel codice, la gara ha la sua categoria | `27G01` | Gare |
| Global service (tipo GS) | `GSNN` | `GS04` | Global |

- **Lettere della categoria** (valori fissi del database, scheda Categorie): **L** Lavori, **F** Forniture,
  **S** Servizi, **I** Servizi professionali, **E** Servizi professionali energy, **U** Utenze, **P** Patrimonio,
  **O** Occasionali, **R** PNRR, **A** Emergenze e calamità. Le lettere non si aggiungono; i nomi si possono
  adattare all'ente nell'installazione (`CONTRATTI_CATEGORIE_ETICHETTE`, es. la A con il nome dell'evento).
  https://aura.statocritico.it/guida/contratti.html#categorie
- Le sigle di tipo AQ, CA, BG, GS decidono il codice: non si cambiano né si chiudono.
- **Codici** (scheda): le versioni del codice dei contratti pubblici dal D.Lgs. 50/2016 in poi (es. D.Lgs.
  36/2023, con il correttivo). Ogni contratto tiene il codice vigente quando è nato e i modelli di atto lo
  seguono.
- **Fase del contratto** (campo «Fase», dice a che punto è): pianificazione, istruttoria, gara, affidamento,
  esecuzione, sospensione, collaudo, verifica, consegna, chiusura, revoca. **Non confonderla** con le fasi
  00-99, che sono le sottocartelle dei documenti. I contratti creati dai Nuovi affidamenti nascono sempre in
  **istruttoria**, anche gli incarichi professionali (I, E).
- Nell'elenco i filtri per categoria sono interruttori (più lettere = tutte quelle categorie); poi anno,
  classificazione, fase, operatore. «Crea atto» apre Atti → Nuovo atto con il contratto già scelto. Gli
  affidamenti diretti nascono dal modulo del RUP (Contratti → Nuovi affidamenti, sotto); il codice lo assegna
  l'archivio. «Aggiungi contratto» crea gli altri tipi (accordi quadro, applicativi, gare, global service,
  utenze), anche con la cartella. Alla creazione da un Nuovo affidamento AURA scrive in 01_Istruttoria una
  dichiarazione di assenza di conflitto di interessi per persona (RUP, DEC o DL, CSE; dipendente o esterno) dal
  modello unico AURA_DICH_CONFLITTO. Un contratto può avere più CIG e più CUP, uno
  principale ciascuno (scheda «CIG e CUP»); l'elenco ha l'oggetto esteso (titolo), l'oggetto compatto (nome della
  cartella) e l'oggetto scritto dal RUP.

### Nuovi affidamenti: modulo del RUP e attivazione

Flusso degli affidamenti diretti (https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti, https://aura.statocritico.it/manuale/contratto.html#nascita):
1. **Il RUP** (solo chi è nell'anagrafica dei RUP) compila il modulo in Contratti → Nuovi affidamenti, anche più
   bozze insieme. La **categoria** decide la **natura**: L lavori, S servizi, I/E/O servizi di natura intellettuale
   (incarichi a professionisti), F chiede «con posa?» (fornitura mera o con posa), R/A/P chiedono la natura;
   **U (utenze) non passa dal modulo**. Lavori: **DL e CSE** (CSE facoltativo con avviso), categorie **OG/OS**
   multiple (OG1, OG11, OS28, OS30 in cima), tipo di intervento; altre nature: **DEC**. **DEC/DL sempre obbligatorio.** DL/CSE/DEC sono testo
   libero, con i suggerimenti dell'anagrafica (prima chi ha un incarico in corso da DL o CSE, poi gli altri
   professionisti e i RUP; dall'e-mail si ricava il nome); l'operatore si suggerisce per categoria e si ricava dalla
   partita IVA. Motivazione al massimo 1000
   caratteri, con la **bozza dal preventivo** scritta dal modello («Proponi la motivazione dal preventivo»: il RUP la
   corregge e la accetta; «[DA COMPLETARE: …]» blocca l'invio); finanziamento Stato/Regione/Azienda (predefinito Azienda; CUP facoltativo per tutti);
   oggetto completo (fino a 2000 caratteri) e **CPV proposto** (obbligatorio); due date: quella entro cui eseguire le
   prestazioni, opzioni escluse, e, con le opzioni, la scadenza con le opzioni (successiva, durata totale); documento sulla sicurezza
   tra le scelte ammesse per la natura.
2. **Importi**: valore complessivo = base + oneri della sicurezza + opzioni; **soglia 150.000 €, opzioni
   comprese** (dal valore uguale o superiore l'invio è rifiutato); oneri e manodopera (obbligatori e maggiori di zero per lavori, servizi e forniture con posa, assenti
   negli altri casi) e sconto (sempre obbligatorio) in % (predefinita) o €; sconto anche da **offerta a PU** (totale offerto
   senza IVA, con gli oneri solo se li comprende la base d'asta: lo sconto si ricava); IVA 4, 5, 10 o 22% (predefinita 22);
   base d'asta con oneri esclusi o inclusi (% in aggiunta se esclusi, a scorporo se inclusi: 5% → base ribassabile = importo × 100/105);
   importo contrattuale = base ribassabile − sconto + oneri (senza opzioni). Allegato il preventivo
   (PDF o immagine) AURA compila gli importi ancora vuoti; il RUP li controlla. La congruità si dichiara sull'importo
   contrattuale calcolato. C'è il
   controllo degli importi (coerenti, da verificare, non verificabili): solo avvisi.
3. **Invia all'ufficio**: tutto controllato (schermata «Da completare»), e-mail agli **Attivatori** (scelti in
   Amministrazione → Organizzazione → Destinatari delle e-mail; se nessuno, il gruppo Amministrativi).
4. **L'attivatore** (permesso «Presa in carico», senza scheda propria) prende in carico o assegna, respinge con il
   motivo, conferma l'**oggetto completo** (con i titoli simili) e quello **compatto** proposto da AURA, conferma o cambia il **CPV** (principale e secondari) e sceglie il **CCNL**. **Il
   RUP può proporre il CPV, non sceglie il CCNL.** Un affidamento respinto torna al RUP per e-mail e in cima al suo elenco.
5. **Crea contratto**: tipo AD, fase istruttoria, sigla dell'attivatore, cartella con la fase **01_Istruttoria**
   (riepilogo del modulo, dichiarazioni di conflitto di interessi di RUP e DEC/DL, preventivi).

### CPV e CCNL

- **CPV** (vocabolario CPV 2008, https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-cpv): selezionabili solo categorie e
  sottocategorie (comunicato ANAC del 9/5/2023), più gruppi e classi senza codici più precisi sotto; **mai i codici
  con cifra di controllo «-0»** (non accettati da alcune piattaforme regionali di e-procurement). Divisioni per
  natura: forniture 03-44 e 48, lavori 45, servizi 50-98; un codice di altra natura chiede conferma (es. i servizi
  di installazione di una fornitura con posa vanno come CPV secondario). Finestra: Proposte di AURA · Cerca ·
  Albero; riaperta, riparte dall'ultimo codice scelto. Aggiornamento: ogni mese dal repository di AURA, oppure
  file di TED caricato a mano (Archivi → Aggiornamenti → Fonti).
- **CCNL** (https://aura.statocritico.it/guida/contratti.html#nuovi-affidamenti-ccnl): codice dell'Archivio nazionale dei contratti
  collettivi del **CNEL** (4 caratteri, lo stesso di UniEmens), o `NA` «Non applicabile» (solo pulsante, mai
  proposto da AURA). Proposte: prima il CCNL indicato nel preventivo; per gli **incarichi professionali** per primo
  il CCNL degli **studi professionali** (H442); poi i CCNL che coprono le attività ATECO dell'appalto, firmati da
  CGIL, CISL e UIL, di settore. Il CCNL deve riguardare l'attività svolta nell'appalto (art. 11 d.lgs. 36/2023).
  Elenco aggiornato ogni settimana dal CNEL (Archivi → Aggiornamenti → Fonti).

### Scheda del contratto

«Vai a scheda», in alto o nel tasto destro. Schede: **Dati** · **Ordini di lavoro** (non negli accordi quadro né nei servizi
professionali) · **Contratti applicativi** (solo negli accordi quadro) · **Ruoli** (o **Ruoli coperti** nei
servizi professionali) · **Cronologia** (eventi ricostruiti dai dati e dai documenti delle cartelle di fase,
con fonte, conflitti e lacune; esportazione CSV e DOCX) · **Documenti** (ricerca nel testo dei file della
cartella, indicizzati dal worker ogni 10 minuti) · **Storico** (ogni modifica campo per campo, con l'autore).
https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto

### Ordini di lavoro (OdL)

- Gli OdL **sostituiscono gli interventi** in tutti i contratti **tranne accordi quadro e servizi
  professionali**. Gli interventi già inseriti si vedono ancora, accanto all'OdL che li ha sostituiti, ma non
  si creano né modificano più.
- **Nome**: codice del contratto + «OdL» + numero a due cifre: `AQ03CA04 OdL 02`, `26L05 OdL 01`. AURA
  riconosce anche `AQ3CA4 OdL 2`, `AQ03CA04-OdL02`, «OdL 4.02» o «04.02» dentro un accordo quadro, «OdL 02»
  nel contratto aperto; nel testo libero serve la parola «OdL»; se il nome è ambiguo AURA mostra le
  possibilità.
- Ogni OdL ha progetto, avvio, importo; in alto il riepilogo con ordini validi, **ordinato**, importo del
  contratto e **residuo** (gli annullati non contano). **Stati**: emesso, in corso, sospeso, concluso,
  annullato.
- **Contabilità**: nei contratti applicativi SAL e certificati seguono il contratto; negli altri ogni OdL ha
  la sottocartella `49_Contab/OdL NN`, una numerazione propria di SAL e certificati, contabilizzato,
  liquidato e residuo. In Atti → Nuovo atto si sceglie l'«Ordine di lavoro».
- Un OdL con atti collegati **non si elimina: si annulla**. I ruoli (DL, CSE…) restano del contratto.
https://aura.statocritico.it/guida/contratti.html#contratti-scheda-contratto-ordini-lavoro

### RUP e assistenti al RUP

- **RUP** (Amministrazione → Organizzazione → RUP): anagrafica dei responsabili unici del progetto usata negli atti; importazione o
  aggiornamento da un elenco Word con anteprima; solo l'amministratore unisce i doppioni ed elimina (i
  contratti vanno prima riversati su un altro RUP). Un RUP si disattiva togliendo «Attivo».
  https://aura.statocritico.it/guida/amministrazione.html#rup
- **Assistente al RUP** (Contratti → Assistenti): ogni RUP associa a ciascun suo contratto un assistente,
  scelto tra i RUP attivi e diverso dal RUP del contratto. Possono associarlo il RUP del contratto (per i
  suoi) e gli amministratori (per tutti); serve «Usa» sulla scheda. Comandi «Conferma», «Cambia», «Togli».
- L'assistente ha sul contratto **gli stessi poteri del RUP** (I miei atti: apertura, modifica, verifiche;
  Home; strumenti MCP; eliminazione nelle fasi gestite dal RUP e miste); il registro annota quando ha agito
  come assistente. Riceve anche gli **avvisi normativi** degli atti del contratto. **Restano solo del RUP**: i
  segnaposto `rup_*` dei modelli e l'invio a Bitrix24.
- Se il RUP del contratto cambia, l'associazione resta ma «da confermare»; se il nuovo RUP è proprio
  l'assistente, l'associazione si toglie da sola. https://aura.statocritico.it/guida/contratti.html#assistenti

### Ruoli nei contratti

Tipi di ruolo (Contratti → Tipi di ruolo): direttore dei lavori (DL), direttore dell'esecuzione (DEC),
coordinatori della sicurezza (CSP, CSE), collaudatore, progettista, verificatore, assistente al RUP…, con i
nomi alternativi con cui vengono riconosciuti nei dati importati. Nella scheda del contratto, Ruoli: ruolo,
persona, fase, dal, al, compenso. https://aura.statocritico.it/guida/contratti.html#tipi-ruolo

### Fasi 00-99 (cartelle dei documenti)

Ogni contratto ha una cartella nell'archivio CONTRATTI dell'ente; dentro, una sottocartella per fase con il
nome esatto `NN_Nome` (AURA riconosce e crea **solo** le cartelle con il nome esatto, maiuscole indifferenti).
Gli atti di «I miei atti» vanno in `<cartella del contratto>/<NN_Fase>`. La colonna **Gestione** dice chi
gestisce, e quindi può eliminare, gli atti della fase: **Amministrativi** (di qualunque contratto), **RUP**
(il RUP del contratto e il suo assistente), **Mista** (entrambi). L'amministratore elimina sempre.
`_Lavoro` è una cartella di lavoro fuori numerazione, non una fase. Le fasi le modifica l'amministratore
(Atti → Fasi). https://aura.statocritico.it/guida/atti.html#fasi

| Gruppo | Codice | Cartella | Gestione | Contenuto |
|---|---|---|---|---|
| Affidamento 00-29 | 00 | `00_Corrisp` | Amministrativi | Corrispondenza con operatori economici, uffici ed enti non legata a una fase precisa; può servire in qualsiasi momento |
| Affidamento 00-29 | 01 | `01_Istruttoria` | Amministrativi | Modulo rup, dichiarazioni RUP/DEC (conflitto d'interessi), preventivo |
| Affidamento 00-29 | 02 | `02_Normativa` | Amministrativi | Normativa, circolari, esempi di atti riferiti al contratto (in futuro passerà all'assistente di AURA) |
| Affidamento 00-29 | 03 | `03_Allegati` | Amministrativi | CSA, disciplinare, elaborati progettuali e documenti posti a base dell'affidamento |
| Affidamento 00-29 | 05 | `05_Indizione` | Amministrativi | Determina/decisione a contrarre, atto di indizione della procedura |
| Affidamento 00-29 | 06 | `06_Pubblicazioni` | Amministrativi | Bandi, avvisi, avviso esplorativo/indagine di mercato, esiti pubblicati |
| Affidamento 00-29 | 08 | `08_Invito` | Amministrativi | Lettera/mail d'invito, richiesta di preventivo, disponibilità |
| Affidamento 00-29 | 09 | `09_CIG_CUP` | Amministrativi | Acquisizione di CIG e CUP, schede ANAC |
| Affidamento 00-29 | 10 | `10_Quesiti` | Amministrativi | Chiarimenti richiesti dagli operatori e risposte |
| Affidamento 00-29 | 12 | `12_Busta_Amm` | Amministrativi | Busta amministrativa dell'operatore: DGUE, dichiarazioni, patto di integrità, tracciabilità |
| Affidamento 00-29 | 13 | `13_Busta_Tec` | Amministrativi | Offerta tecnica; se più d'una, una sottocartella per offerente |
| Affidamento 00-29 | 14 | `14_Busta_Eco` | Amministrativi | Offerta economica, preventivi ricevuti; se più d'una, una sottocartella per offerente. Se c'è una sola fase di offerta si usa solo questa |
| Affidamento 00-29 | 16 | `16_Commissione` | Amministrativi | Nomina della commissione giudicatrice, dichiarazioni e curricula dei commissari |
| Affidamento 00-29 | 17 | `17_Seggio_Gara` | Amministrativi | Nomina del seggio di gara e dichiarazioni dei componenti |
| Affidamento 00-29 | 18 | `18_Verbali` | Amministrativi | Verbali di gara (sedute pubbliche e riservate); sostituisce 18_Moduli |
| Affidamento 00-29 | 20 | `20_Controlli` | Amministrativi | Controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale |
| Affidamento 00-29 | 21 | `21_Soccorso` | Amministrativi | Soccorso istruttorio: richieste di integrazione e risposte |
| Affidamento 00-29 | 23 | `23_Aggiudicazione` | Amministrativi | Atto di aggiudicazione/affidamento: determina, provvedimento, delibera, decreto |
| Affidamento 00-29 | 25 | `25_Deroghe` | Amministrativi | Richieste e autorizzazioni di deroga |
| Affidamento 00-29 | 26 | `26_Accesso_Atti` | Amministrativi | Richieste di accesso agli atti e relativi riscontri; solo se c'è una richiesta, in qualsiasi momento |
| Affidamento 00-29 | 29 | `29_Contratto` | Amministrativi | Contratto/lettera contratto, cauzione, polizze |
| Progettazione 30-39 | 31 | `31_DOCFAP` | RUP | Documento di fattibilità delle alternative progettuali (D.Lgs. 36/2023, allegato I.7) |
| Progettazione 30-39 | 32 | `32_DIP` | RUP | Documento di indirizzo alla progettazione (D.Lgs. 36/2023, allegato I.7) |
| Progettazione 30-39 | 33 | `33_PFTE` | RUP | Progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti) |
| Progettazione 30-39 | 34 | `34_Esecutivo` | RUP | Progetto esecutivo |
| Progettazione 30-39 | 35 | `35_Verifica` | RUP | Verifica del progetto (rapporti di verifica, controdeduzioni) |
| Progettazione 30-39 | 36 | `36_Validazione` | RUP | Validazione del progetto (verbale di validazione) |
| Progettazione 30-39 | 37 | `37_Pareri` | RUP | Pareri di enti |
| Esecuzione 40-60 | 40 | `40_Professionisti` | RUP | Riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori) |
| Esecuzione 40-60 | 41 | `41_Modifiche` | Mista | Modifiche contrattuali |
| Esecuzione 40-60 | 42 | `42_Opzioni` | Mista | Attivazione di opzioni e integrazioni previste dal contratto |
| Esecuzione 40-60 | 43 | `43_Varianti` | Mista | Varianti |
| Esecuzione 40-60 | 44 | `44_Ordini` | Amministrativi | Ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione); diversi dagli ordini di servizio all'affidatario, che stanno in 48_Esecuzione |
| Esecuzione 40-60 | 45 | `45_Fatture` | Amministrativi | Fatture e pagamenti del contratto (per i lavori la contabilità resta in 49_Contab) |
| Esecuzione 40-60 | 47 | `47_Consegna` | RUP | Verbale di consegna lavori / avvio |
| Esecuzione 40-60 | 48 | `48_Esecuzione` | RUP | Ordini di servizio, corrispondenza, verbali, documenti di esecuzione |
| Esecuzione 40-60 | 49 | `49_Contab` | RUP | Contabilità: certificati di pagamento, SAL, fatture |
| Esecuzione 40-60 | 50 | `50_Subaffidamenti` | RUP | Subaffidamenti (comunicati) |
| Esecuzione 40-60 | 51 | `51_Subappalti` | RUP | Subappalti (verificati) |
| Esecuzione 40-60 | 52 | `52_Proroghe` | RUP | Proroghe dei termini |
| Esecuzione 40-60 | 53 | `53_Sospensioni` | RUP | Verbali di sospensione e ripresa |
| Esecuzione 40-60 | 54 | `54_Ultimazione` | RUP | Certificato di ultimazione |
| Esecuzione 40-60 | 56 | `56_Allacci` | RUP | Richieste e pratiche di allaccio |
| Esecuzione 40-60 | 57 | `57_Scia_VVF` | RUP | SCIA e pratiche Vigili del Fuoco |
| Esecuzione 40-60 | 58 | `58_Doc_Tecnica` | RUP | Solo documentazione tecnica: DiCo, as-built |
| Esecuzione 40-60 | 59 | `59_Prove_Verifiche` | RUP | Prove, controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare); 20_Controlli resta per i requisiti dell'affidamento |
| Chiusura 91-98 | 91 | `91_CRE` | RUP | Certificato di regolare esecuzione |
| Chiusura 91-98 | 93 | `93_Reg_Esec` | RUP | Regolare esecuzione in chiusura: atti e documenti collegati |
| Chiusura 91-98 | 95 | `95_Collaudo` | RUP | Collaudo / verifica di conformità, svincolo cauzione |
| Chiusura 91-98 | 97 | `97_Consegna_Finale` | RUP | Consegna finale all'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione |
| Chiusura 91-98 | 98 | `98_Revoca` | RUP | Revoca o annullamento della procedura |
| Archivio 99 | 99 | `99_Archivio` | RUP | Versioni superate, materiale obsoleto |

Gruppi senza fasi predefinite: Altre fasi 61-90 (codici liberi per fasi aggiunte dall'amministratore). I codici non elencati sono liberi per fasi aggiunte dall'amministratore (gestione: Amministrativi in 00-29, RUP altrove).

### Atti

- **I miei atti** (https://aura.statocritico.it/guida/atti.html#miei-atti): atti dell'utente; Admin e Amministrativi vedono tutti, un RUP
  i propri e quelli dei suoi contratti, gli altri i propri. **Nuovo atto**: per un contratto o libero, fase,
  modello (con una fase: a discesa fra i suoi; senza: si cerca per parole e porta la sua fase), codice dei contratti pubblici (predefinito quello vigente),
  ordine di lavoro.
- **Editor**: a sinistra domande iniziali e le 4 fasi dell'atto con i dati; a destra azioni, esiti dei
  controlli e atto completo aggiornato mentre si scrive; «Riscrivi», «Spiegazione», «Aggiungi riferimenti
  dalla libreria normativa», «Scarica il documento», «Versioni». Un testo riscritto si può proporre al
  gestore dei modelli.
- **Versioni**: una versione nasce solo se il contenuto cambia (stesso testo in ODT, DOCX, PDF, PDF/A = una
  versione); impronta SHA-256, copia conservata 10 anni (`AURA_VERSIONI_ANNI`), verifica del file nella
  cartella, confronto, ripristino.
- **Controllo atti** (ruolo controllore): controllo successivo di regolarità amministrativa. Si carica
  l'atto, AURA verifica i punti della checklist e i riferimenti normativi e propone un esito per punto; il
  controllore decide («Esito del controllore», «Motivazione (obbligatoria)») ed esporta il verbale (PDF,
  PDF/A, ODT, DOCX). Esiti: Conforme, Conforme con rilievi, Non conforme.
- **Modelli e checklist**: modelli degli atti, specificità (testi comuni a più modelli) e checklist di
  controllo. Il gestore dei modelli prepara le bozze (condizioni «Quando compare», dati, valori calcolati,
  scenari di prova); **solo l'amministratore pubblica**. Gli atti già iniziati restano sulla versione del
  modello con cui sono nati.
- **Libreria normativa**: norme da Normattiva aggiornate ogni notte, regolamenti e norme caricate a mano,
  consultazione degli articoli vigenti.

### Patrimonio

- Gerarchia: **ambiti** → **comuni** → **sedi** (immobili, terreni, immobili da reddito, fabbricati
  dismessi) → **padiglioni**; per ogni sede le **unità catastali** (scheda Catasto) e le **superfici**
  (interna, pavimentata, verde, scoperta, catastale).
- **Sede in costruzione** (campo «In costruzione», con «Fine lavori prevista» facoltativa): si usa in tutte le pagine, ma con padiglioni,
  impianti e contatori resta fuori dalle rendicontazioni (canoni per la trasparenza, ARERA, CER, copertura APE e diagnosi, accise e IVA,
  documento di strategia antincendio, emissioni, censimento MEF). Il segno si toglie a mano; da allora la sede entra. Non può essere
  insieme «Dismessa». I contratti si pubblicano comunque. Anche un solo **padiglione** può esserlo: esce lui, la sede no. Passata la fine lavori,
  AURA avvisa il RUP dei lavori all'apertura (1, 2, 3 giorni dopo, poi ogni 30 dalla data). https://aura.statocritico.it/guida/patrimonio.html#sedi-in-costruzione
- **Codice della sede** = numero dell'ambito (1-99) + 3 caratteri: `1ABC`, `12ABC`. L'ambito è ciò che resta tolti gli ultimi 3.
- Nelle tabelle **nessuna riga si cancella: si chiude** (validità). Comandi comuni: Elenco/Scheda singola,
  filtri per colonna, esportazione `.ods`, `.xlsx`, CSV e reimportazione del foglio modificato con anteprima.
- **Mappa**: ortofoto, confini amministrativi, particelle catastali ed edifici; viste 2D, 3D e Modello. Si apre
  sulla vista del territorio impostata in Amministrazione → Organizzazione → Profilo dell'ente → Territorio (vuota: l'Italia intera);
  il pulsante che torna alla vista d'insieme porta il nome breve del territorio (vuoto: «Territorio»).
  https://aura.statocritico.it/guida/amministrazione.html#profilo-territorio
  **Identifica**: correzione delle particelle di una sede scegliendole sulla mappa catastale (WFS
  dell'Agenzia delle Entrate), con anteprima e conferma (serve «Usa»).
- **Popolare i dati**: Archivi → Popola da banche dati (comuni ISTAT, posizioni dai civici ANNCSU,
  particelle dal catasto, contratti e operatori dalla BDNCP di ANAC; mai doppioni, mai cancellazioni) e
  Archivi → Censimento MEF. Gli import MEF e ANAC propongono il codice fiscale del Profilo dell'ente (o
  `PATRIMONIO_CF_ENTE`); senza codice lo scaricamento non parte. https://aura.statocritico.it/guida/archivi.html#popola
- **Censito nel gestionale tecnico** (casella della sede): la sede è registrata nel software di gestione tecnica
  dell'ufficio; con `PATRIMONIO_NOME_GESTIONALE` diventa «Censito in <nome>».

### BIM

- La **sede** scelta vale per tutta la voce. Un **modello** = file IFC con titolo, disciplina (architettonico, strutturale, impianti, meccanico,
  elettrico, antincendio, idrico, coordinato, altro) e fase (stato di fatto, progetto, as built); padiglione e contratto facoltativi.
  Ogni caricamento è una **versione**; stati: in coda, conversione in corso, pronto, conversione non riuscita. L'originale non si
  modifica. https://aura.statocritico.it/guida/bim.html#modelli
- **Interferenze**: compenetrazione oltre una tolleranza, distanza minima, doppioni, fra due gruppi scelti per modello e classe; stati
  degli esiti: nuovo, accettato, risolto, ignorato. **IDS**: superata, non superata, **non eseguita** (mai data per superata).
  **Confronto** per GUID IFC. https://aura.statocritico.it/guida/bim.html#verifica
- **Gruppi e matrici**: coppie di gruppi di elementi controllate insieme; «Solo ciò che è cambiato». **Automazioni**: controlli a ogni versione
  nuova. **Codici** di locali e asset: formati dell'ente, controllo, confronto con l'elenco del gestionale. https://aura.statocritico.it/guida/bim.html#verifica-gruppi
- **Tavole**: una **serie** raccoglie i fogli; lo **spazio carta** compone un foglio con finestre sul modello, ognuna nella sua scala; una
  **revisione** emessa conserva il PDF e non si modifica; **Stampe** unisce fino a 1000 tavole, anche di sedi diverse, in un PDF, uno per serie o
  uno ZIP. La scheda del browser deve restare aperta mentre disegna; se si interrompe si riprende dal Registro. I file restano 7 giorni. https://aura.statocritico.it/guida/bim.html#tavole
- **Approvazioni** delle versioni: in lavorazione, condivisa, in verifica, approvata, respinta, superata. Registro interno, **non** una firma
  digitale. https://aura.statocritico.it/guida/bim.html#modelli-approvazioni
- **Rilievi**: nuvole di punti LAS, LAZ, PLY, E57 sopra il modello, con misure e allineamento; altri formati si convertono prima. https://aura.statocritico.it/guida/bim.html#modelli-rilievi
- **Segnalazioni** in BCF 2.1 e 3.0. **Giornale dei lavori**: uno per contratto; una pagina chiusa non si cambia, si aggiunge una
  rettifica; la chiusura non è una firma digitale. https://aura.statocritico.it/guida/bim.html#cantiere
- **ACDat** (ambiente di condivisione dei dati; CDE in inglese, è la stessa cosa): l'archivio dove enti, progettisti e imprese si
  scambiano i documenti di un'opera. AURA **non è** un ACDat: si collega a quelli che offrono **OpenCDE**, anche più di uno, e usa solo le
  funzioni verificate. Dall'ACDat: documenti scelti e segnalazioni; se una cambia da due parti si mostra il conflitto. Verso l'ACDat: solo
  IFC di versioni BIM e segnalazioni, con anteprima, conferma e registro. Segnalazioni provate solo con un servizio simulato.
  https://aura.statocritico.it/guida/bim.html#acdat
- I valori mancanti restano vuoti: AURA non li stima. Le verifiche non sostituiscono la verifica del progetto.

### Visure catastali

- Patrimonio → Visure (https://aura.statocritico.it/guida/patrimonio.html#visure), quattro schede: **Accedi**, **Scarica**,
  **Archivio**, **Allinea dati**.
- **Accedi**: canale «SISTER dell'ente» o «Consultazione personale»; con «Apri l'accesso» la pagina
  dell'Agenzia delle Entrate compare dentro AURA e l'utente entra con il **proprio SPID** (qualunque
  gestore) **o la CIE**. AURA e il servizio **non chiedono né conservano credenziali**; i tasti non sono
  registrati.
- **Scarica**: sedi (filtri ambito, comune, in uso/dismesse), documenti (visura aggiornata e storica in PDF
  e XML, planimetria, elaborato planimetrico, mappa) e tipo di catasto (fabbricati e/o terreni).
- **Archivio**: i file per sede, nella cartella delle visure (Amministrazione → Configurazione → Percorsi).
  **Allinea dati**: legge le visure, mostra le differenze con il catasto di AURA e lo aggiorna dopo conferma.
- Limiti: una sessione per utente, al massimo 4 insieme; chiusa dopo 30 minuti di inattività; file
  temporanei conservati 24 ore. Ogni visura è registrata (chi, quando, particella, esito). L'automazione di
  SISTER va **verificata con la convenzione SISTER dell'ente** prima di attivare il servizio.
- Percorso passo per passo: https://aura.statocritico.it/manuale/visure-catasto.html

---

## 8. Assistente AI, modelli e MCP

Pagina di riferimento: https://aura.statocritico.it/assistente-ai.html · Guida della scheda: https://aura.statocritico.it/guida/atti.html#assistente ·
Percorso passo per passo: https://aura.statocritico.it/manuale/ricerca-assistente.html

### Come lavora l'assistente

L'assistente è in **Atti → Assistente** (permesso `atti.assistente`). Non lavora a memoria: prima recupera
i passaggi delle fonti, poi chiede al modello una risposta che li citi, infine controlla le citazioni.

- **Chat** («Scrivi un messaggio o incolla un testo», «Invia», «Riprova», «Copia la risposta», «Nuova
  conversazione»): bozze di lettere, premesse, motivazioni, revisione di testi. La conversazione **non si
  salva sul server**: si perde ricaricando la pagina o con «Nuova conversazione».
- **Documenti** («Carica»): delibere, determine, capitolati, leggi, anche scansioni; le domande usano solo i
  documenti selezionati. Azioni **Riassumi**, **Confronta** (almeno due documenti), **Estrai…**. I documenti
  passano dal **RAG** dell'ente: senza RAG c'è solo la chat.
- **Cerca anche in**: i documenti di un contratto o «i miei atti» (con i permessi di I miei atti); l'assistente
  dice quanti documenti ha letto e sa che zero risultati non provano che un documento non esista.
- **Argomenti** (assistente specialistico): «Generale» oppure **Ambiente, Edilizia, Lavori pubblici,
  Prevenzione incendi, Energia, Sicurezza sul lavoro, Impianti, Sanità, Urbanistica, Fisco**. Con un argomento risponde **sulle
  fonti normative ufficiali vigenti** (norme per articolo e comma da Normattiva ed EUR-Lex, sentenze,
  pareri, regole tecniche) e cita gli estremi con etichette ([N1] norme, [D1] documenti, [R1] RAG, [W1] web);
  sotto la risposta «Fonti usate (N)». Le etichette citate sono confrontate con i passaggi ricevuti: una fonte
  citata ma mai ricevuta diventa un avviso.
- **Sottoargomento**: facoltativo, una parte dell'argomento (es. Sicurezza → Cantieri); le sue fonti e le norme di
  base vengono prima, le altre completano. «Tutto l'argomento» = generico.
- **Regione**: con un argomento, la regione in cui si opera (predefinita quella dell'ente): norme regionali e
  bandi aperti con scadenza. Se per la regione non ci sono elenchi, lo dice e usa le norme nazionali.
- **Opzioni**: «Integra con il RAG» (archivio documentale dell'ente); «Integra con ricerche su internet»
  (motore configurato in Archivi → Ricerca web: Tavily, Brave Search, la ricerca web di Anthropic o SearXNG,
  gratuito, in un contenitore sul server dell'ente con l'indirizzo al posto della chiave; la domanda esce
  **pseudonimizzata**).
- **Fonti dello specialistico**: elenchi per argomento aggiornati ogni notte (testi vigenti da Normattiva,
  novità dai portali ufficiali **da confermare**), distribuiti come pacchetti da un server di distribuzione e
  mai applicati da soli; si gestiscono in Archivi → Argomenti (https://aura.statocritico.it/guida/archivi.html#argomenti). Per posti
  letto e degenze (Emilia-Romagna) c'è il server MCP «Dati ospedalieri SISEPS» (Archivi → Server MCP), per i
  client MCP collegati: l'assistente di AURA non chiama ancora i server MCP.

### Chat AI sui dati di AURA

Pulsante **Chat AI** (walkie-talkie) all'estrema destra di ogni barra delle schede, oltre «Guida»; apre un riquadro a destra sopra la
pagina. La vede chi ha `atti.assistente` e, nelle singole voci, chi ha «Usa» su almeno una scheda della voce aperta. Risponde sui **dati presenti in AURA**: sedi, contratti, ordini di lavoro, fatture, impianti,
scadenze, energia, affitti, prevenzione incendi. Solo lettura, solo le tabelle delle schede che il gruppo dell'utente vede; conteggi e
somme li calcola AURA, non il modello. Sotto la risposta «Dati letti»: tabelle, righe trovate, filtri, collegamento alla pagina.
Legge anche i **modelli BIM** (elementi, quantità, scheda di un elemento, segnalazioni, verifiche), con i permessi delle schede di BIM e senza il server MCP:
sotto la risposta ci sono modello, versione e data. Funziona **solo con un modello interno** che sappia chiamare le funzioni. Per testi, documenti e norme si usa Atti → Assistente.
https://aura.statocritico.it/guida/index.html#chat-ai · https://aura.statocritico.it/assistente-ai.html#chat-ai

A «che cosa posso fare qui?» o alla descrizione di un lavoro risponde con al più tre **procedure guidate**, ognuna con il pulsante «Avvia» (prima della prima domanda fino a dieci della pagina):
non le avvia mai da sola. https://aura.statocritico.it/assistente-ai.html#chat-ai-procedure

### Procedure guidate e macro

Pulsante **Procedure**, fra «Guida» e «Chat AI», in ogni voce: 1135 lavori già pronti. AURA esegue i passi con i permessi dell'utente, apre le
pagine e si ferma per chiedere un dato, una scelta o un file. Prima di eliminare, inviare, pubblicare o sostituire in blocco c'è sempre una
conferma; firme, approvazioni, password e permessi si fanno a mano («Tocca a te», poi «Fatto»). Chiuso il browser si riprende da «In sospeso».
In **Strumenti → Macro** (permesso `strumenti.macro`) si leggono, si
duplicano e si scrivono in un linguaggio in italiano; «Prova» esegue davvero. Esecuzioni conservate 90 giorni, file 7.
Chi può usarle lo dice la riga «Macro» di ogni voce nei Gruppi: «Usa» tutte, «Mostra» solo quelle che leggono, «Inattivo» nessuna. https://aura.statocritico.it/guida/amministrazione.html#gruppi-macro
Se un utente chiede come si fa un lavoro, indica prima la procedura e poi i passi a mano. Linguaggio: https://aura.statocritico.it/macro.html · elenco: https://aura.statocritico.it/procedure.html

Quante per voce, con qualche titolo:

- **AURA-Home** (15): Trova un contratto da codice, CIG, ordine di lavoro o parole; Contratti in scadenza; Prepara un nuovo affidamento diretto dal preventivo; Affidamenti in attesa, dal più vecchio; Che cosa devo fare oggi; Scadenze di tutte le aree in un elenco solo → https://aura.statocritico.it/procedure.html#voce-home
- **Patrimonio** (59): Quanto sono completi i dati di AURA; Registra una sede nuova; Controlla che cosa manca alle sedi; Riepilogo di una sede; Riepilogo degli ambiti: sedi, superfici, cantieri; Verifica che i dati siano pronti per le rendicontazioni → https://aura.statocritico.it/procedure.html#voce-patrimonio
- **Programmazione** (9): Il punto sui contratti; Contratti in ritardo di un RUP; Contratti che non si possono valutare e perché; Quanto resta di ogni finanziamento; Registra un finanziamento con un contratto → https://aura.statocritico.it/procedure.html#voce-programmazione
- **Contratti** (84): Prepara un elenco di contratti da scaricare; Contratti in scadenza; Contratti con dati mancanti; Assegna il RUP a più contratti; Registra un contratto già affidato; A che punto sono le gare → https://aura.statocritico.it/procedure.html#voce-contratti
- **Atti** (60): Che cosa ho in sospeso negli Atti; Scrivi un atto nuovo, guidato; Completa un atto: solo quello che manca; Quali atti sono da finire e che cosa manca; Trova una frase in tutti i documenti; Controlla un atto già scritto → https://aura.statocritico.it/procedure.html#voce-atti
- **Procedimento** (75): Crea un quadro economico da Excel; Collega un quadro al contratto; Completa i ruoli di un contratto di lavori; Quali contratti di lavori hanno ruoli scoperti; Che cosa manca a un contratto; A che punto sono tutti i contratti → https://aura.statocritico.it/procedure.html#voce-procedimento
- **Contabilità** (75): Che cosa c'è da fare in Contabilità; Carica le fatture e sistema quelle dubbie; Abbina le fatture senza contratto; Quali fatture sono da pagare e quando; Carica un computo o una contabilità di PriMus; Registra un SAL dal file di contabilità → https://aura.statocritico.it/procedure.html#voce-contabilita
- **BIM** (121): Prendi le novità dagli ACDat; Apri una segnalazione e assegnala; Importa le segnalazioni da un file BCF; Sollecita le segnalazioni scadute; Compila la pagina di oggi del giornale dei lavori; Prepara il BIM per il primo uso → https://aura.statocritico.it/procedure.html#voce-bim
- **Affitti** (68): Che cosa fare questa settimana negli affitti; Prepara gli affitti la prima volta; Crea documenti già compilati per più contratti o aste; Registra un contratto di locazione; Crea le rate dell'anno; Registra incassi e pagamenti delle rate → https://aura.statocritico.it/procedure.html#voce-affitti
- **Manutenzione** (229): Che cosa scade in tutta la Manutenzione; Trova un impianto per matricola, codice o descrizione; Prepara le cartelle dei documenti; Registra lo stesso impianto in più padiglioni o sedi; Segna impianti fermi, dismessi o di nuovo in esercizio; Sedi con scadenze passate o dati mancanti → https://aura.statocritico.it/procedure.html#voce-manutenzione
- **Prev. incendi** (79): Che cosa è urgente nella prevenzione incendi; Prepara Prev. incendi la prima volta; Importa la strategia da Excel; Aggiorna una tabella della prevenzione incendi da un foglio; Riepilogo antincendio di una sede; Completa i dati antincendio di una sede → https://aura.statocritico.it/procedure.html#voce-prevenzione_incendi
- **Energia** (102): Tutte le scadenze dell'energia in un elenco; Prima configurazione di Energia; Importa un foglio di Energia da Excel o CSV; Modifica molte righe insieme con Excel; Riepilogo energetico di una sede; Sedi di un ambito con dati dell'energia da sistemare → https://aura.statocritico.it/procedure.html#voce-energia
- **Archivi** (63): Scarica il censimento MEF e confrontalo con le sedi; Che cosa è stato preso dalle banche dati e quando; Completa i contratti con i dati di ANAC; Controlla che tutti gli archivi siano aggiornati; Che cosa ha fatto il server negli ultimi giorni; Importa un pacchetto di modelli e checklist → https://aura.statocritico.it/procedure.html#voce-archivi
- **Trasparenza** (59): Che cosa c'è da fare in Trasparenza; Obblighi scaduti, in scadenza o da sistemare; Completa gli obblighi senza indirizzo; Prepara il foglio dei contratti da pubblicare; Che cosa manca nella mappatura dei rischi; Azioni e misure in ritardo o in scadenza → https://aura.statocritico.it/procedure.html#voce-trasparenza
- **Strumenti** (17): Trasforma uno o più PDF in documenti modificabili; Ritira le conversioni di oggi; Rimedia alle ricerche che non hanno trovato risposta; Rispondi ai giudizi di cittadini e colleghi; Come vanno le ricerche mese per mese; Scrivi la tua prima macro → https://aura.statocritico.it/procedure.html#voce-strumenti
- **Amministrazione** (53): Che cosa resta da configurare in AURA; Prima configurazione dell'ente, passo per passo; Controlla percorsi, RAG e posta in una volta; Che cosa non funziona e come si sistema; Importa un pacchetto di modelli; Controllo dell'organizzazione → https://aura.statocritico.it/procedure.html#voce-amministrazione

### Citazioni verificate

Quando cita un documento l'assistente scrive `[Documento, parte N: «frase breve»]`. AURA cerca la frase nel
testo (tollerando spazi, maiuscole, punteggiatura, parole spezzate, ellissi) e la trasforma in un pulsante con
l'esito: **verificata** (verde), **con tolleranza o in un'altra parte** (giallo), **non verificata** (grigio),
**documento non leggibile** (es. scansione senza OCR). Un clic apre l'estratto evidenziato. Vale anche per
Riassumi, Confronta, Estrai. https://aura.statocritico.it/assistente-ai.html#citazioni

### Sicurezza e riservatezza

- **Istruzioni ostili**: ogni testo esterno (documenti, passaggi del RAG, norme, pagine web, risultati degli
  strumenti) arriva al modello tra delimitatori che non può chiudere, con la regola di non eseguire le
  istruzioni che contiene e di segnalarle; un rilevatore nel codice aggiunge un avviso in fondo alla risposta
  e nel registro, senza bloccare. https://aura.statocritico.it/assistente-ai.html#istruzioni-ostili
- **Riservatezza e controllo delle uscite** (Amministrazione → Riservatezza): prima che un testo esca
  dall'ente (modello esterno, server MCP esterni, ricerca web) AURA cerca dati sensibili (codici fiscali,
  IBAN, partite IVA, POD/PDR, email, telefoni, marcature «riservato», dati sanitari vicino a un nome) e decide
  secondo la modalità: **rigida** (non esce nessun testo con dati rilevati), **bilanciata** (predefinita: i dati
  forti non escono, per i deboli serve una conferma), **aperta** (non escono solo i testi riservati e quelli
  con codici fiscali o IBAN). Quando un testo può uscire, la **pseudonimizzazione** sostituisce i dati con
  segnaposto (`[PERSONA_01]`…) e li ripristina nella risposta. I testi riservati vanno solo al modello
  interno. Il registro delle uscite non contiene mai il testo. https://aura.statocritico.it/assistente-ai.html#riservatezza
- **Registro IA** (solo amministratori): ogni richiesta a un modello (chi, quando, funzione, modello, interno
  o esterno, pseudonimi, esito, durata; mai i testi); conservazione predefinita sei mesi (184 giorni).
  https://aura.statocritico.it/guida/amministrazione.html#registro-ia
- **Modello negli affidamenti** (facoltativo): riordina le proposte di CPV («Assistenza nella scelta del CPV») e
  di CCNL («Proposte di CCNL (affidamenti)») scegliendo solo fra i candidati trovati da AURA, e legge gli importi
  dei preventivi; stesse regole di riservatezza. https://aura.statocritico.it/assistente-ai.html#contratti

### IA interna ed esterna

AURA **non contiene un modello linguistico**: si collega a quello scelto dall'ente (`.env`).

| | IA interna | IA esterna |
|---|---|---|
| Dove gira | server dell'ente con GPU | fornitore cloud |
| Fornitori | Ollama, vLLM, llama.cpp, gateway compatibile OpenAI | OpenAI, Google Gemini, Anthropic |
| `LLM_PROVIDER` | `ollama` (predefinito), `openai_compatibile` | `openai`, `gemini`, `anthropic` |
| Testi | tutti, anche riservati: restano nell'ente | escono dall'ente, filtrati dal controllo delle uscite |

Si possono combinare: modello interno principale (`LLM_*`) e uno esterno facoltativo (`LLM_ESTERNO_*`) per i
testi che il controllo delle uscite lascia passare. Per la ricerca per significato serve un modello di
**embedding** (`EMBEDDING_*`, es. BAAI/bge-m3); senza, la ricerca è solo per parole. Il **RAG** è un servizio
separato (Amministrazione → Configurazione → Collegamento al RAG), facoltativo. https://aura.statocritico.it/assistente-ai.html#ia-interna-esterna

### MCP: AURA come client

MCP (Model Context Protocol) è un protocollo aperto con cui un'IA usa strumenti esterni. In **Archivi →
Server MCP** (https://aura.statocritico.it/guida/archivi.html#server-mcp) l'ente configura i server che l'assistente può usare:
**Normattiva**, **dati catastali e territoriali** (Zornade), **contratti pubblici** dell'ente (ANAC,
servizio `mcp-anac`: ricerca, scheda e verifica di un CIG, confronto con i contratti di AURA), **BIM** (servizio `mcp-bim`: modelli, elementi, quantità, segnalazioni, verifiche, giornale, ontologia; vede tutti i modelli
senza i permessi dell'utente, nasce spento; https://aura.statocritico.it/assistente-ai.html#mcp-bim), **ACDat** (servizio `mcp-acdat`: collegamenti, progetti, documenti e segnalazioni
scambiati; sola lettura dalla copia in AURA, non dall'ACDat; nasce spento; https://aura.statocritico.it/assistente-ai.html#mcp-acdat), **AURA** stessa, **assistente specialistico** (servizio `mcp-specialistica`, strumenti
`elenca_argomenti`, `elenca_regioni`, `cerca_fonti`, `fonti_argomento`, `testo_fonte`, `bandi_aperti`),
**posti letto e degenze (SISEPS)** dai dati aperti regionali di ReportER. Per ciascuno: indirizzo, chiave
(cifrata, non si rilegge), «Attivo», **Interno/Esterno** (un esterno passa dal controllo delle uscite e dal
registro), «Prova connessione».

Gli strumenti di ogni server sono classificati **Lettura** o **Scrittura**. Una **scrittura non parte mai da
sola**: diventa una richiesta che solo l'utente che l'ha generata approva o rifiuta (menu utente → Richieste
da approvare); si esegue una volta e scade dopo 30 minuti (`MCP_SCADENZA_MINUTI`); gli argomenti sono
controllati con lo schema JSON (`MCP_VALIDAZIONE`). https://aura.statocritico.it/assistente-ai.html#approvazione-mcp

### MCP: AURA come server

Programmi esterni compatibili con MCP (client di chat, agenti) possono interrogare AURA:

- **Indirizzo**: `POST https://<dominio di AURA>/api/v1/mcp` (Streamable HTTP, risposte JSON, senza
  sessione). Intestazione `Authorization: Bearer <chiave personale>`.
- **Chiave**: ogni utente la crea dal menu utente → **Chiavi per strumenti MCP** («Crea chiave»): si vede
  una volta sola, si può revocare, al massimo 10 attive. Il cookie e la sessione dell'app non valgono.
- **Permessi**: ogni chiamata agisce con i permessi dell'utente della chiave; `tools/list` elenca solo gli
  strumenti che l'utente può usare (basta «Mostra» su una delle voci indicate).
- **Limiti e registro**: 300 chiamate ogni 15 minuti per chiave (oltre: HTTP 429);
  ogni chiamata è registrata (utente, strumento, esito, durata) **senza argomenti né risultati**. Il server si
  può spegnere (`MCP_SERVER_ATTIVO`).
- **Tutti gli strumenti sono di sola lettura.** Ogni risultato riporta la fonte e la data/ora: vanno citate. I
  calcoli sono di supporto e vanno verificati; se una fonte esterna non risponde lo strumento lo dice.

Strumenti del server MCP di AURA (ricavati dal codice a ogni generazione di questo file):

14 strumenti, tutti di sola lettura:

| Strumento | Titolo | Cosa fa | Parametri (obbligatori in grassetto) | Visibile con il permesso su | Fonte esterna |
|---|---|---|---|---|---|
| `articolo_vigente` | Articolo vigente | Testo di un articolo di legge vigente alla data, dalla libreria normativa di AURA (Normattiva, CC BY 4.0): URN, intervallo di vigenza, avviso se abrogato. Indicare l'URN NIR con l'articolo (urn:nir:stato:decreto.legislativo:2023-03-31;36~art50) oppure gli estremi (es. «art. 50, comma 1, d.lgs. 36/2023»). | `urn`, `estremi`, `comma`, `lettera`, `data` | Atti → Libreria normativa oppure Atti → Controllo atti oppure Atti → Assistente | no |
| `verifica_riferimento` | Verifica dei riferimenti normativi | Verifica formale dei riferimenti normativi citati in un testo (esistenza, vigenza alla data, comma, lettera), come in Controllo atti, senza IA. Esiti: VIGENTE, PARTIZIONE_INESISTENTE, NON_TROVATO, ABROGATO, ERRORE_VERIFICA. | **`testo`**, `data` | Atti → Libreria normativa oppure Atti → Controllo atti oppure Atti → Assistente | no |
| `cerca_sedi` | Cerca sedi | Sedi del patrimonio dell'ente (codice, es. 1OSP, denominazione, indirizzo, comune) che contengono il testo nel codice, nel nome, nell'indirizzo o nella località; comune facoltativo. | `testo`, `comune` | Patrimonio → Sedi | no |
| `sede` | Scheda della sede | Scheda di una sede del patrimonio per codice (es. 1OSP): dati, comune e padiglioni. | **`codice`** | Patrimonio → Sedi | no |
| `contratto` | Scheda del contratto | Scheda di un contratto per codice (AAXNN es. 25L07, AQNN, AQNNCANN, GSNN, gara AAGNN es. 27G01): titolo, fase, operatore, importo, CIG, CUP, RUP, date, codice degli appalti. | **`codice`** | Contratti → Contratti | no |
| `atti_del_contratto` | Atti del contratto | Atti (bozze di «I miei atti») collegati a un contratto per codice (AAXNN, AQNN, GSNN, AAGNN...), con le stesse regole di visibilità dell'interfaccia (Admin e Amministrativi tutti, il RUP e il suo assistente quelli dei loro contratti, gli altri i propri). | **`codice`** | Atti → I miei atti (ruolo redattore) | no |
| `calcola_termine` | Calcolo di un termine | Scadenza di un termine a giorni naturali o lavorativi: giorno iniziale escluso, proroga al primo giorno lavorativo se scade in un giorno festivo (festività nazionali, dal 2026 anche il 4 ottobre), santo patrono facoltativo (GG/MM), sabato lavorativo o no, sospensione feriale di agosto solo se chiesta. Calcolo di supporto: verificare. | **`data_inizio`**, **`giorni`**, `tipo`, `regola_scadenza_festiva`, `sabato_lavorativo`, `santo_patrono`, `sospensione_feriale` | Strumenti | no |
| `revisione_prezzi` | Revisione prezzi (art. 60 D.Lgs. 36/2023) | Variazione percentuale tra due indici e importo riconosciuto oltre la soglia: lavori soglia 3% e quota 90%, servizi e forniture 5% e 80% (art. 60 D.Lgs. 36/2023 come modificato dal D.Lgs. 209/2024), modificabili. Indice e modalità (Allegato II.2-bis) li sceglie il RUP. Soglia e quota come frazione (0.03) o percentuale (3). Calcolo di supporto: verificare. | **`importo`**, **`indice_base`**, **`indice_corrente`**, `tipo`, `soglia`, `quota` | Strumenti | no |
| `energia_fasce` | Consumi per fasce ARERA | Ripartizione di una serie oraria o quartoraria di consumi nelle fasce ARERA F1, F2, F3. Ogni riga: {data_ora: 'AAAA-MM-GGTHH:MM' (inizio dell'intervallo, ora locale), valore} oppure {data, ora (1-24, ora 1 = 00-01), valore}. Festivi nazionali come nel calcolo dei termini. Calcolo di supporto: verificare. | **`serie`**, `minuti`, `riferimento`, `numerazione_ore`, `unita` | Energia oppure Strumenti | no |
| `converti_gas` | Conversione del gas (Smc ↔ kWh) | Smc → kWh (o kWh → Smc) con il potere calorifico superiore passato come parametro (kWh/Smc, es. quello della bolletta): nessun valore predefinito. | **`pcs_kwh_per_smc`**, `smc`, `kwh`, `fonte_coefficiente` | Energia oppure Strumenti | no |
| `converti` | Conversione con coefficiente | Conversione generica valore × coefficiente, con le unità e la fonte del coefficiente indicate da chi chiede (nessun coefficiente predefinito). | **`valore`**, **`coefficiente`**, **`unita_da`**, **`unita_a`**, `fonte_coefficiente` | Energia oppure Strumenti | no |
| `eurlex_atto` | EUR-Lex: atto per CELEX | Metadati di un atto dell'Unione europea per numero CELEX (es. 32016R0679): titolo in italiano, data, tipo, in vigore, ELI e link a EUR-Lex (endpoint SPARQL di CELLAR). Se la fonte non risponde lo dice. | **`celex`** | Atti → Libreria normativa oppure Atti → Controllo atti oppure Atti → Assistente | sì |
| `eurlex_cerca` | EUR-Lex: ricerca | Atti dell'Unione europea con tutte le parole nel titolo italiano, dal più recente; tipo facoltativo: regolamento, direttiva, decisione, raccomandazione, sentenza, testo_consolidato. | **`testo`**, `tipo`, `limite` | Atti → Libreria normativa oppure Atti → Controllo atti oppure Atti → Assistente | sì |
| `giustizia_amministrativa_cerca` | Giustizia amministrativa: sentenze (OpenGA) | Sentenze di TAR e Consiglio di Stato dagli open data OpenGA (CC BY 4.0): ricerca nei METADATI (oggetto del ricorso, esito, numeri, date), non nel testo delle sentenze. Sede: codice o parte del nome (es. «tar-lazio-roma», «cds»); senza sede quelle predefinite dell'installazione (il TAR della regione dell'ente e il Consiglio di Stato, oppure solo il Consiglio di Stato). Anno facoltativo. | **`testo`**, `anno`, `sede`, `limite` | Atti → Libreria normativa oppure Atti → Controllo atti oppure Atti → Assistente | sì |

https://aura.statocritico.it/assistente-ai.html#mcp-server · Chiavi: https://aura.statocritico.it/guida/home.html#chiavi-mcp

---

## 9. Installazione in breve

Procedura completa con i comandi: https://aura.statocritico.it/installazione.html · Percorso breve dai requisiti al primo atto:
https://aura.statocritico.it/avvio-rapido.html · Punti per i sistemisti: https://aura.statocritico.it/per/servizi-it.html

1. **Requisiti** (https://aura.statocritico.it/installazione.html#requisiti): server Linux a 64 bit con Docker Engine e Docker Compose
   v2, `git`, `openssl`; indicativamente 4-8 vCPU, 16 GB di RAM (minimo 8), 100 GB SSD più lo spazio dei
   file; un nome DNS. Per l'IA interna un server a parte con GPU (24-48 GB di memoria video per un modello di
   medie dimensioni). Browser recenti; sui PC non si installa niente.
2. **Scaricare**: `git clone https://github.com/StatoCritico/AURA.git /opt/aura`, ramo `v1`.
3. **Provare su un PC** (https://aura.statocritico.it/installazione.html#prova-locale): `cp .env.example .env`, `docker compose up
   --build`; app su `http://localhost:8080`, API su `http://localhost:8000/api/v1/health`; il modello
   linguistico non è incluso (es. Ollama sul PC).
4. **Produzione** (https://aura.statocritico.it/installazione.html#docker-compose): il file di Compose pronto di `deploy/docker/` (progetto
   Docker `aura`), Caddy davanti a tutto (porte 80 e 443), `.env` con `chmod 600` e una chiave casuale per ogni
   segreto (`openssl rand -hex 32`). **Immagini** (https://aura.statocritico.it/installazione.html#immagini): `ghcr.io/statocritico/aura-*`
   con `AURA_REGISTRY` e `AURA_VERSIONE`; pubblicate a ogni tag `v*` (`docker compose pull`); finché non c'è una
   release si costruiscono dal clone con `AURA_VERSIONE=locale` e `docker compose build`. **Cartelle**
   (https://aura.statocritico.it/installazione.html#env-cartelle): CONTRATTI in `AURA_CONTRATTI_HOST` (predefinita `./archivio/CONTRATTI`,
   scrivibile da uid/gid 10001, montata in api e worker), archivio dell'app nel volume `archivio` o in
   `AURA_ARCHIVIO_APP`. Poi `docker compose up -d`; al primo avvio MySQL crea lo schema. Non serve più un
   `docker-compose.override.yml` scritto a mano.
5. **Ente**: `docker compose exec api python enti.py crea CODICE "Nome" dominio`; ogni ente ha il suo
   sottodominio.
6. **Primo accesso** (https://aura.statocritico.it/installazione.html#primo-accesso): utente `admin` con `PASSWORD_INIZIALE`, cambio
   password (almeno 16 caratteri), attivazione del secondo fattore; poi **Profilo dell'ente → Territorio**
   (https://aura.statocritico.it/guida/amministrazione.html#profilo-territorio: codice fiscale dell'ente proposto negli import MEF e ANAC, nome
   breve del territorio = etichetta del pulsante della mappa, vista d'apertura della mappa Sud/Ovest/Nord/Est; vuoti:
   «Territorio» e l'Italia intera); poi in Amministrazione: Profilo dell'ente (logo, caratteristiche, assistenza),
   Accesso (Active Directory e/o Keycloak), Posta in uscita, Percorsi, Collegamento al RAG, Strutture, Gruppi
   e Utenti; in Archivi: Server MCP, Argomenti (regione dell'ente), Ricerca web.
7. **Profili facoltativi** (https://aura.statocritico.it/installazione.html#profili), già nel file di Compose, senza porte pubblicate: `visure`
   (visure-sister, chiave `VISURA_API_KEY`), `mcp` (mcp-specialistica, mcp-normattiva-adellorto, da registrare in
   Archivi → Server MCP), `ricerca` (motore di ricerca SearXNG per le ricerche su internet dell'assistente,
   gratuito: chiave casuale `SEARXNG_SECRET`, configurazione `deploy/searxng/settings.yml`, poi Archivi → Ricerca
   web → SearXNG con l'indirizzo `http://searxng:8080`), `bim` (conversione degli IFC e visualizzatore: `BIM_URL` e
   `BIM_API_KEY`; può stare su un altro server con `deploy/docker/compose.bim.yml`, porta 8090; la libreria si aggiorna a mano con
   `bim/aggiorna.sh`; https://aura.statocritico.it/installazione.html#bim), `strumenti` (phpMyAdmin sulla porta 8081, solo quando
   serve); sempre attivi con `COMPOSE_PROFILES=visure,mcp,ricerca`.
8. **Verifica**: `/api/v1/ready` e Amministrazione → Configurazione → Stato dei servizi. **Copie di sicurezza**: lo script di
   backup nel cron ogni notte (https://aura.statocritico.it/installazione.html#copie-di-sicurezza). **Aggiornamenti**: nuova versione
   delle immagini e migrazioni SQL numerate, sempre con una copia prima (https://aura.statocritico.it/installazione.html#aggiornamenti).

Variabili del `.env` per tema (installazione e rete, database, cartelle dei file, accesso e sicurezza, IA,
riservatezza, servizi, dati dell'ente): https://aura.statocritico.it/installazione.html#configurazione. Valori propri dell'ente, tutti facoltativi
(https://aura.statocritico.it/installazione.html#env-ente): `PATRIMONIO_CF_ENTE` (codici fiscali dell'ente, separati da virgole: intestazione
delle unità catastali e codice proposto negli import se il profilo non ne ha), `PATRIMONIO_NOME_GESTIONALE` (casella
«Censito in <nome>» della sede; vuota: «Censito nel gestionale tecnico»), `OPENGA_SEDI_PREDEFINITE` (sedi della
giustizia amministrativa senza sede indicata; vuota: Consiglio di Stato), `POPOLA_ANNCSU_REGIONE` e
`POPOLA_ANNCSU_PROVINCE` (proposte in Archivi → Popola → Posizioni), `CONTRATTI_CATEGORIE_ETICHETTE` (es.
`A=Sisma 2016`; predefinita A = «Emergenze e calamità»). Vocabolari dei contratti (https://aura.statocritico.it/installazione.html#env-contratti):
`CPV_AGGIORNA_GIORNI` (30; 0 = mai), `CPV_REPOSITORY_URL` (vuota = repository pubblico di AURA su
raw.githubusercontent.com), `CCNL_AGGIORNA_GIORNI` (7; 0 = mai);
`AURA_MODELLI_DICHIARAZIONI` (modelli ODT delle dichiarazioni di conflitto di interessi). Il worker esce verso
`raw.githubusercontent.com` e `www.cnel.it`. Migrazioni dei Nuovi affidamenti: 0120, 0121, 0122, 0125, 0130. Rete in uscita: AURA oggi **non supporta un proxy HTTP in
uscita** (la protezione contro gli indirizzi interni rifiuterebbe le richieste): le uscite si consentono dal
firewall. https://aura.statocritico.it/installazione.html#rete-uscita

**BIM, tavole, controlli automatici e rilievi**: migrazioni 0214-0219 e 0222 prima delle versioni nuove; `api`, `worker`, `frontend` e `bim` si aggiornano insieme;
il worker va ricostruito (`numpy`, `lazrs`, `pye57`); nessuna variabile nuova. https://aura.statocritico.it/installazione.html#bim-aggiornamento

**ACDat esterni** (facoltativi): nessun servizio in più, migrazione `0213`, serve `CHIAVE_CIFRATURA`; `ACDAT_CA_FILE` per una CA interna,
`mcp-acdat` nel profilo `mcp`. https://aura.statocritico.it/installazione.html#acdat

---

## 10. Limiti, cose da sapere e funzioni in arrivo

**Funzioni segnate «In arrivo»** nel menu (non ancora disponibili):

- Patrimonio → Rendicontazioni: Rendicontazioni del patrimonio. → https://aura.statocritico.it/guida/patrimonio.html#rendicontazioni
- Manutenzione → Accreditamento: Requisiti tecnici e documenti per l'autorizzazione all'esercizio e l'accreditamento. → https://aura.statocritico.it/guida/manutenzione.html#sanitaria
- Manutenzione: le funzioni specifiche (per esempio interventi programmati); oggi la voce mostra l'elenco degli
  edifici con la mappa. → https://aura.statocritico.it/per/manutenzione-energia.html#in-breve

**Limiti e comportamenti da conoscere**:

- **Manutenzione** oggi mostra l'elenco degli edifici con la mappa 2D/3D; le funzioni specifiche sono in arrivo.
- **BIM**: si aprono solo file IFC (non i formati proprietari); misure, tavole e verifiche valgono quanto il modello; i modelli molto
  grandi dipendono dalla memoria data al servizio; il server MCP non applica i permessi del singolo utente
  (la Chat AI sì).
- **BIM, Tavole**: niente retini; i segni di sezione e i riquadri dei dettagli non seguono la pianta spostata; il foglio esce in PDF, non in DXF; PDF non
  firmati e non PDF/A; la stampa vuole la scheda del browser aperta; cambiare un cartiglio o l'ordine delle tavole non toglie l'approvazione alla serie.
- **BIM, Rilievi**: nessun colore per distanza dal modello; provati solo con nuvole generate al computer, fino a 25 milioni di punti.
- **ACDat**: in uscita solo gli IFC delle versioni BIM; segnalazioni BCF verso un ACDat provate solo con un servizio simulato; i documenti
  si scelgono nelle pagine dell'ACDat, perché lo standard non ha elenco né ricerca.
- **Energia**: Elyx ed Ento non si leggono ancora (mancano le API); la produzione degli impianti si importa da CSV; AURA non compila i moduli delle agevolazioni di IVA e accise; la comunicazione annuale alla
  Regione è solo un registro.
- **Performance** (Trasparenza) e **Ricerche e feedback** (Strumenti) oggi sono attive solo per gli
  amministratori; per gli altri risultano «in attesa di verifica».
- La **chat dell'assistente non ha cronologia salvata**: si perde ricaricando la pagina. Vale anche per la Chat AI.
- La **Chat AI** non modifica dati, non legge i moduli dei RUP non attivati né gli elenchi di referenti e non funziona con il solo modello esterno.
- Le **macro** non girano da sole né a orario: serve una persona collegata. Non leggono il contenuto di un foglio Excel: i fogli si
  caricano nelle importazioni di AURA. «Prova» nell'editor scrive davvero.
- Senza **RAG** l'assistente non legge documenti caricati (resta la chat e lo specialistico sulle fonti
  ufficiali). Senza **embedding** la ricerca è solo per parole. Senza **posta in uscita** AURA non manda email né
  avvisi. Senza **motore di ricerca** configurato non c'è l'integrazione con internet.
- Gli affidamenti diretti nascono solo dal modulo del RUP (Contratti → Nuovi affidamenti); «Aggiungi contratto»
  crea gli altri tipi. Le utenze (categoria U) non passano dal modulo.
- Le dichiarazioni di conflitto di interessi create da AURA contengono solo i dati anagrafici che AURA conosce
  (anagrafica dei RUP, Operatori): il resto si completa a mano prima della firma.
- **Proxy HTTP in uscita** non supportato: le uscite si consentono dal firewall.
- **Visure**: verificare la convenzione SISTER dell'ente prima di attivare il servizio automatico.
- Le **superfici delle sedi** oggi sono interna, pavimentata, verde, scoperta, catastale.
- AURA è in **sviluppo attivo**: leggere le Novità (https://aura.statocritico.it/novita.html) e il `CHANGELOG.md` del repository prima
  della produzione.
- Questo file e il sito descrivono la **versione generale**: un ente può avere gruppi, argomenti, server MCP,
  cartelle o modelli diversi.

---

## 11. Glossario

| Termine | Significato in AURA |
|---|---|
| AURA | Azienda USL Risorse e Automazione: questa applicazione |
| Voce, scheda, sotto-scheda | livelli del menu: colonna a sinistra, barra in alto, seconda riga |
| Usa / Mostra / Inattivo | permessi di un gruppo su una scheda: uso completo / sola consultazione / nascosta |
| Non configurata | pulsante arancio: la funzione manca di configurazione |
| Gruppo | insieme di utenti con gli stessi permessi (un utente = un gruppo) |
| Ruolo interno | redattore, controllore, gestore dei modelli, trasparenza, referente anticorruzione, responsabile performance: derivato dal gruppo |
| Ente | l'azienda sanitaria o l'ente pubblico che usa AURA; un'installazione può servire più enti |
| Ambito | raggruppamento territoriale delle sedi dell'ente |
| Sede | immobile o terreno dell'ente; può essere divisa in padiglioni |
| Sede o padiglione in costruzione | utilizzabile in tutte le pagine ma escluso dalle rendicontazioni |
| Procedura guidata | lavoro già pronto, avviato dal pulsante «Procedure» |
| Macro | testo, un'istruzione per riga, che descrive una procedura (Strumenti → Macro) |
| Padiglione | parte di una sede (edificio o corpo) |
| IFC | formato aperto dei modelli BIM (buildingSMART), letto da AURA |
| Spazio carta | editor del foglio di una tavola: finestre sul modello, ognuna nella sua scala, con cartiglio |
| IDS | elenco delle informazioni che un modello deve contenere, verificabile da AURA |
| Nuvola di punti | i punti misurati da un laser scanner o da un drone (Rilievi) |
| BCF | formato di scambio delle segnalazioni sui modelli |
| ACDat, CDE | ambiente di condivisione dei dati di un'opera fra ente, progettisti e imprese; AURA ci si collega, non lo è |
| OpenCDE | standard aperto di buildingSMART con cui AURA scambia dati con gli ACDat |
| IDS | file che dice quali informazioni un modello deve contenere |
| bSDD | dizionario pubblico delle classi e proprietà di buildingSMART |
| Unità catastale | riga del catasto (foglio, particella, subalterno) collegata a una sede |
| Identifica | correzione delle particelle di una sede sulla mappa catastale |
| SISTER | servizio dell'Agenzia delle Entrate per le visure catastali; in AURA con SPID o CIE dell'utente |
| RUP | responsabile unico del progetto (D.Lgs. 36/2023) |
| Assistente al RUP | collega associato a un contratto con gli stessi poteri del RUP su quel contratto |
| Nuovi affidamenti | scheda di Contratti con il modulo del RUP degli affidamenti diretti e la loro attivazione |
| Attivatore | addetto dell'ufficio amministrativo che prende in carico un affidamento, conferma il CPV, sceglie il CCNL e crea il contratto (permesso «Presa in carico») |
| CPV | vocabolario comune per gli appalti (codice a 8 cifre + cifra di controllo) |
| CCNL | contratto collettivo nazionale di lavoro, con il codice dell'Archivio del CNEL |
| AQ, CA, BG, GS | accordo quadro, contratto applicativo, gara, global service (tipi di contratto con codice proprio) |
| OdL | ordine di lavoro: sostituisce gli interventi; nome `<codice contratto> OdL NN` |
| Ordinato, residuo | somma degli OdL validi e differenza rispetto all'importo del contratto |
| SAL | stato di avanzamento lavori |
| DL, DEC, CSP, CSE | direttore dei lavori, direttore dell'esecuzione, coordinatori della sicurezza in progettazione ed esecuzione |
| Fase (00-99) | sottocartella dei documenti di un contratto (`NN_Nome`) |
| Fase del contratto | stato di avanzamento del contratto (pianificazione … chiusura, revoca) |
| Gestione A / R / M | chi gestisce gli atti di una fase: Amministrativi / RUP / Mista |
| I miei atti | atti in redazione dell'utente |
| Modello, specificità, checklist | schema dell'atto, testo comune a più modelli, punti del controllo |
| Libreria normativa | norme e articoli vigenti usati negli atti (Normattiva, regolamenti) |
| Assistente specialistico | assistente sulle fonti ufficiali vigenti di un argomento |
| Argomento | materia dello specialistico (Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, Energia, Sicurezza sul lavoro, Impianti, Sanità, Urbanistica, Fisco) |
| Citazione verificata | citazione di un documento controllata sul testo, con l'esito a colori |
| Istruzioni ostili | testo nei documenti che prova a dare ordini al modello |
| Riservatezza | controllo dei dati sensibili prima che un testo esca dall'ente |
| Pseudonimizzazione | sostituzione reversibile dei dati personali con segnaposto |
| Registro IA | registro delle richieste ai modelli, senza i testi |
| IA interna / esterna | modello sui server dell'ente / presso un fornitore cloud |
| RAG | archivio documentale che converte, indicizza e restituisce passaggi dei documenti |
| Embedding | modello per la ricerca per significato |
| MCP | Model Context Protocol: protocollo con cui un'IA usa strumenti esterni |
| Richiesta da approvare | scrittura di uno strumento MCP in attesa dell'approvazione dell'utente |
| Normattiva | banca dati ufficiale delle norme italiane |
| BDNCP | Banca dati nazionale dei contratti pubblici di ANAC |
| ANNCSU | archivio nazionale dei numeri civici e delle strade urbane |
| SISEPS / ReportER | dati regionali su posti letto e degenze |
| Monitor convenzioni | sorveglianza notturna di pagine web di listini e convenzioni |
| Webhook | invio automatico di dati a un altro sistema (oggi Bitrix24: il RUP dei contratti) |
| Stato dei servizi | pagina che controlla tutti i servizi collegati |
| Secondo fattore | codice TOTP obbligatorio per gli amministratori |

---

## 12. Mappa del sito

Tutte le pagine del sito https://aura.statocritico.it/ con la descrizione e le sezioni (ancore) da usare nei rimandi.
Ricerca nel sito: il pulsante con la lente in alto in ogni pagina.

### Pagine principali

- **AURA – Azienda USL Risorse e Automazione** — https://aura.statocritico.it/  
  AURA è il software libero che automatizza il lavoro dell'ufficio tecnico dell'azienda sanitaria: patrimonio, modelli BIM, contratti, atti, manutenzione ed energia, con un assistente AI.
  Sezioni: L'ufficio tecnico dell'azienda sanitaria, in un solo posto `#eroe-titolo` · Assistente `#home-assistente` · Mappa `#home-mappa` · Patrimonio `#home-patrimonio` · BIM `#home-bim` · Contratti `#home-contratti` · Atti `#home-atti` · Manutenzione `#home-manutenzione` · Energia `#home-energia` · Archivi `#home-archivi` · Trasparenza `#home-trasparenza` · AURA-Home `#home-home` · Avvio rapido `#avvio-rapido` · AURA per il tuo ruolo `#per-ruolo` · Open source `#open-source`
- **Avvio rapido** — https://aura.statocritico.it/avvio-rapido.html  
  AURA in sette tappe: prerequisiti, installazione, configurazione, Assistente, Mappa, primo atto e cosa fare dopo.
  Sezioni: 1. Prerequisiti hardware e software `#avvio-prerequisiti` · 2. Installare `#avvio-installare` · 3. Configurare per sommi capi `#avvio-configurare` · 4. Attivare l'Assistente `#avvio-assistente` · 5. Attivare la Mappa `#avvio-mappa` · 6. Generare il primo atto `#avvio-primo-atto` · E ora… `#avvio-e-ora`
- **Assistente AI** — https://aura.statocritico.it/assistente-ai.html  
  Come funziona l'assistente AI di AURA: chat, documenti, assistente specialistico sulle norme vigenti, citazioni verificate, riservatezza, IA interna ed esterna, MCP.
  Sezioni: Come funziona `#come-funziona` · Il modello negli affidamenti: CPV, CCNL, importi e motivazione `#contratti` · Chat: scrivere e rivedere testi `#chat` · Chat AI: domande sui dati di AURA `#chat-ai` · Bozze delle macro `#bozze-macro` · Documenti caricati `#documenti` · Argomenti e assistente specialistico `#argomenti-specialistico` · Citazioni verificate `#citazioni` · Sicurezza e riservatezza `#sicurezza` · IA interna ed esterna `#ia-interna-esterna` · RAG dell'ente `#rag` · AURA e il protocollo MCP `#mcp` · Configurazione `#configurazione`
- **Formazione** — https://aura.statocritico.it/formazione.html  
  Deck di slide in PDF per imparare AURA: guide di riferimento sulle funzioni e guide all'uso sui percorsi di lavoro, da proiettare o stampare.
  Sezioni: Guide di riferimento `#riferimento` · Guide all'uso `#uso`
- **Per gli LLM** — https://aura.statocritico.it/per-gli-llm.html  
  Un file Markdown che insegna ad assistenti e agenti AI che cosa fa AURA e a quale pagina rimandare; più l'indice llms.txt del sito.
  Sezioni: Scarica il file `#scarica` · A cosa serve `#a-cosa-serve` · Come usarlo `#come-usarlo` · Come resta aggiornato `#aggiornamento`
- **Installazione** — https://aura.statocritico.it/installazione.html  
  Come scaricare, installare e configurare AURA con Docker Compose: requisiti, file .env, primo accesso, Keycloak e Active Directory, rete, aggiornamenti e copie di sicurezza.
  Sezioni: Scaricare AURA `#scaricare` · Requisiti `#requisiti` · Rete, porte e domini `#rete` · Prova su un PC `#prova-locale` · Installazione con Docker Compose `#docker-compose` · Configurazione `#configurazione` · Profili opzionali `#profili` · Primo accesso e secondo fattore `#primo-accesso` · Keycloak e Active Directory `#keycloak-active-directory` · Verifica `#verifica` · Aggiornamenti `#aggiornamenti` · Copie di sicurezza `#copie-di-sicurezza`
- **Link** — https://aura.statocritico.it/link.html  
  Le piattaforme, le banche dati e i progetti usati da AURA, raggruppati per tema, con una breve descrizione di ciascuno.
  Sezioni: Catasto e territorio `#catasto` · Dati statistici e anagrafici `#dati` · Normativa e giurisprudenza `#normativa` · Contratti pubblici e trasparenza `#contratti-pubblici` · BIM e openBIM `#bim` · Sanità `#sanita` · Intelligenza artificiale e MCP `#ia` · Identità, accesso e sicurezza `#identita` · Integrazioni e componenti `#integrazioni` · Progetti Stato Critico e progetti di origine `#progetti`
- **Contatti** — https://aura.statocritico.it/contatti.html  
  Scrivi a chi cura AURA per una domanda, una proposta o la segnalazione di un errore.
  Sezioni: Scrivici `#modulo` · Se il pulsante non apre nulla `#se-non-si-apre` · Segnalazioni pubbliche su GitHub `#github` · I tuoi dati `#dati`

### Manuale

- **Manuale** — https://aura.statocritico.it/manuale/index.html  
  Il manuale utente di AURA per flussi di lavoro: contratti, assistente, patrimonio di sedi, atti da modello, visure e catasto, tavole dal modello BIM.
  Sezioni: Come leggere il manuale `#come-leggere` · Cerchi il percorso del tuo ruolo? `#per-ruolo` · Le pagine `#pagine`
- **Creare e gestire un contratto** — https://aura.statocritico.it/manuale/contratto.html  
  Dal modulo del RUP al contratto: codice, dati, RUP e assistente al RUP, ruoli, ordini di lavoro, fasi e cartelle, atti dal contratto e storico.
  Sezioni: Come nasce un affidamento diretto `#nascita` · La nascita di un affidamento diretto: i passi `#manuale-contratto-affidamento` · Creare e gestire un contratto: i passi `#manuale-contratto` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Consigli `#consigli` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`
- **Fare una ricerca con l'assistente** — https://aura.statocritico.it/manuale/ricerca-assistente.html  
  Argomenti e assistente specialistico, fonti vigenti, RAG e internet, citazioni verificate, documenti caricati e riservatezza.
  Sezioni: Fare una ricerca con l'assistente: i passi `#manuale-ricerca-assistente` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Riservatezza `#riservatezza` · Consigli `#consigli` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`
- **Gestire il patrimonio di sedi** — https://aura.statocritico.it/manuale/patrimonio-sedi.html  
  Mappa, sedi, scheda della sede, superfici, padiglioni, identificazione delle particelle e catasto.
  Sezioni: Gestire il patrimonio di sedi: i passi `#manuale-patrimonio-sedi` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Consigli `#consigli` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`
- **Redigere un atto da modello** — https://aura.statocritico.it/manuale/atto-da-modello.html  
  Dal contratto o da I miei atti: modello, domande iniziali, dati, segnaposto, checklist, versioni e controllo.
  Sezioni: Redigere un atto da modello: i passi `#manuale-atto-da-modello` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Consigli `#consigli` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`
- **Visure e catasto** — https://aura.statocritico.it/manuale/visure-catasto.html  
  Accesso a SISTER con SPID o CIE, visure aggiornate e storiche, archivio dei file e allineamento dei dati catastali.
  Sezioni: Visure e catasto: i passi `#manuale-visure-catasto` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Consigli `#consigli` · Credenziali e registro `#riservatezza` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`
- **Dal modello alle tavole in PDF** — https://aura.statocritico.it/manuale/modello-tavole.html  
  Dal modello IFC alle tavole di progetto: serie, piante, prospetti e sezioni in scala, spazio carta, revisioni e stampa di molte tavole insieme in PDF.
  Sezioni: Dal modello alle tavole in PDF: i passi `#manuale-modello-tavole` · Prima di iniziare `#prima-di-iniziare` · I passi `#passi` · Consigli `#consigli` · Errori frequenti `#errori-frequenti` · Vedi anche nella Guida `#vedi-anche`

### AURA per…

- **AURA per…** — https://aura.statocritico.it/per/index.html  
  AURA spiegata per ruolo: RUP, patrimonio, amministrativi, manutenzione ed energia, direzione, trasparenza, servizi IT.
  Sezioni: Le pagine `#pagine`
- **AURA per il RUP** — https://aura.statocritico.it/per/rup.html  
  Affidamenti diretti con il modulo del RUP, contratti, ordini di lavoro, assistenti al RUP, atti e norme: la giornata del RUP in AURA.
  Sezioni: In breve `#in-breve` · Il mattino: che cosa c'è da fare `#per-rup-mattino` · Prepara un affidamento diretto `#per-rup-affidamenti` · I tuoi contratti `#per-rup-contratti` · L'assistente al RUP `#per-rup-assistente` · Gli atti del contratto `#per-rup-atti` · Quando serve una norma `#per-rup-ricerca` · Il progetto in 3D `#per-rup-bim` · Vedi anche `#vedi-anche`
- **AURA per il patrimonio** — https://aura.statocritico.it/per/patrimonio.html  
  Mappa, sedi, padiglioni, particelle catastali, visure e banche dati pubbliche: il lavoro di chi cura il patrimonio immobiliare.
  Sezioni: In breve `#in-breve` · Trovare e capire una sede `#per-patrimonio-sede` · Particelle e catasto `#per-patrimonio-catasto` · Visure `#per-patrimonio-visure` · Dati dalle banche dati pubbliche `#per-patrimonio-banche-dati` · I modelli degli edifici `#per-patrimonio-bim` · Vedi anche `#vedi-anche`
- **AURA per il personale amministrativo** — https://aura.statocritico.it/per/amministrativi.html  
  Attivazione degli affidamenti con CPV e CCNL, gare, operatori, RUP, fasi di affidamento, ordini e fatture, atti dai modelli e trasparenza: il lavoro del personale amministrativo.
  Sezioni: In breve `#in-breve` · Attiva gli affidamenti dei RUP `#per-amministrativi-attivazione` · Contratti e anagrafiche `#per-amministrativi-anagrafiche` · Le fasi amministrative `#per-amministrativi-fasi` · Norme e documenti `#per-amministrativi-norme` · Trasparenza `#per-amministrativi-trasparenza` · Vedi anche `#vedi-anche`
- **AURA per la manutenzione e l'energia** — https://aura.statocritico.it/per/manutenzione-energia.html  
  Edifici con la mappa 3D, padiglioni e superfici, global service e ordini di lavoro, listini e norme tecniche.
  Sezioni: In breve `#in-breve` · Gli edifici `#per-manutenzione-energia-edifici` · I dati dell'edificio `#per-manutenzione-energia-dati` · Contratti di manutenzione `#per-manutenzione-energia-contratti` · Gli impianti nel modello `#per-manutenzione-energia-bim` · Norme tecniche `#per-manutenzione-energia-norme` · Vedi anche `#vedi-anche`
- **AURA per la direzione** — https://aura.statocritico.it/per/direzione.html  
  Contratti per fase, ordinato e residuo, patrimonio sulla mappa, performance, anticorruzione, registro IA e stato dei servizi.
  Sezioni: In breve `#in-breve` · Il quadro dei contratti `#per-direzione-quadro` · Il patrimonio a colpo d'occhio `#per-direzione-patrimonio` · Obiettivi, rischi e controllo `#per-direzione-obiettivi` · Vedi anche `#vedi-anche`
- **AURA per la trasparenza e l'anticorruzione** — https://aura.statocritico.it/per/ente-trasparenza.html  
  Verifiche ANAC, procedimenti dell'art. 35, mappatura dei rischi, pagine pubbliche accessibili e performance.
  Sezioni: In breve `#in-breve` · Verifiche ANAC `#per-ente-trasparenza-verifiche` · Anticorruzione e procedimenti `#per-ente-trasparenza-anticorruzione` · Pagine pubbliche e cittadini `#per-ente-trasparenza-pubblico` · Performance `#per-ente-trasparenza-performance` · Vedi anche `#vedi-anche`
- **AURA per i servizi IT** — https://aura.statocritico.it/per/servizi-it.html  
  Controlli di sicurezza, Keycloak e Active Directory, rete locale, server, cartelle condivise, posta e sito dell'ente: AURA per chi la installa e la gestisce.
  Sezioni: In breve `#in-breve` · Accesso e identità `#per-servizi-it-accesso` · Che cosa controlla AURA `#per-servizi-it-sicurezza` · Servizi e collegamenti `#per-servizi-it-rete` · Controlli di sicurezza `#sicurezza` · Keycloak e Active Directory `#keycloak-active-directory` · Rete locale, server e sito dell'ente `#rete-server-sito` · Vedi anche `#vedi-anche`

### Guida

- **Guida** — https://aura.statocritico.it/guida/index.html  
  La guida di riferimento di AURA: tutte le voci del menu, le schede e le sotto-schede, i permessi Usa, Mostra e Inattivo, la modalità guida e la ricerca.
  Sezioni: Come è organizzata `#come-e-organizzata` · Permessi e colori dei pulsanti `#permessi-e-colori` · La guida dentro AURA `#modalita-guida` · Chat AI: chiedere i dati ad AURA `#chat-ai` · Procedure: i lavori guidati passo per passo `#procedure` · Come cercare `#come-cercare` · Menu `#menu`
- **AURA-Home** — https://aura.statocritico.it/guida/home.html  
  Guida di AURA-Home: cose da fare, messaggio dell'ente, moduli, menu dell'utente, accesso, permessi Usa e Mostra, guida in linea.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più Le parti della pagina `#parti` · Da fare `#da-fare` · I tuoi moduli `#moduli` · Scadenze nel calendario `#scadenze-calendario` · Il menu dell'utente `#menu-utente` · Accesso e secondo fattore `#accesso` · Voci, schede e permessi `#permessi` · Guida e suggerimenti `#guida-in-linea` · Elenchi e scheda singola `#elenchi` · I comandi delle tabelle, come in Excel `#comandi-tabelle` · Un collegamento per ogni pagina `#collegamenti` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Patrimonio** — https://aura.statocritico.it/guida/patrimonio.html  
  Guida di Patrimonio: mappa, sedi e superfici, Identifica, ambiti, comuni, padiglioni, catasto, visure SISTER con SPID o CIE, rendicontazioni.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Programmazione** — https://aura.statocritico.it/guida/programmazione.html  
  Guida di Programmazione: cruscotto della direzione con i semafori dei contratti, registro dei finanziamenti con quote, scadenze e rendicontazione.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Contratti** — https://aura.statocritico.it/guida/contratti.html  
  Guida di Contratti: nuovi affidamenti dal modulo del RUP, CPV e CCNL, codici, famiglie, scheda del contratto, ordini di lavoro, ruoli, operatori, RUP.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più I codici dei contratti `#codici-contratto` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Atti** — https://aura.statocritico.it/guida/atti.html  
  Guida di Atti: i miei atti, nuovo atto, redazione e versioni, assistente con citazioni verificate, fasi 00-99, libreria normativa, controllo atti, modelli e checklist.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Procedimento** — https://aura.statocritico.it/guida/procedimento.html  
  Guida di Procedimento: quadro economico prima dell'appalto, fasi del contratto fatte e saltate, attività, corrispondenza e protocollo, riepilogo con i limiti di spesa, CRE e collaudo, incarichi collegati, adeguamento e revisione dei prezzi.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate`
- **Contabilità** — https://aura.statocritico.it/guida/contabilita.html  
  Guida di Contabilità: file XPWE di PriMus, SAL, certificati di pagamento, revisione prezzi, prezzari, fatture elettroniche, liquidazione, riepilogo con i limiti di spesa e collegamento al gestionale contabile.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **BIM** — https://aura.statocritico.it/guida/bim.html  
  Guida di BIM: modelli IFC delle sedi, visualizzatore 3D con classi e sezioni, spazio carta, tavole e stampa massiva in PDF, interferenze, IDS, rilievi, segnalazioni BCF, giornale dei lavori, ACDat.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Affitti** — https://aura.statocritico.it/guida/affitti.html  
  Guida di Affitti: locazioni attive e passive, rate, arretrati, aggiornamento ISTAT, spese condominiali, resa degli immobili da reddito, aste, scadenze, indagini e documenti già compilati.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate`
- **Manutenzione** — https://aura.statocritico.it/guida/manutenzione.html  
  Guida di Manutenzione: edifici con la mappa e lo stato delle scadenze, fascicolo, autorizzazioni e impianti con i loro documenti.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Impianti censiti: come funzionano `#impianti-tecnici` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Prev. incendi** — https://aura.statocritico.it/guida/prevenzione_incendi.html  
  Guida di Prev. incendi: attività soggette delle sedi (D.P.R. 151/2011), SCIA e rinnovi, scadenze, squadra antincendio delle strutture sanitarie, elenco dell'Allegato I.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Energia** — https://aura.statocritico.it/guida/energia.html  
  Guida di Energia: scheda energetica di ogni sede, APE e diagnosi, interventi, impianti disegnati sul 3D, contatori, consumi, curve di carico, convenzioni e moduli di adesione, CER, GSE, ARERA.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Dati e cartelle dell'energia `#dati-energia` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Archivi** — https://aura.statocritico.it/guida/archivi.html  
  Guida di Archivi: pacchetti, censimento MEF, popola da banche dati, aggiornamenti e Normattiva, monitor, server MCP, argomenti, ricerca web, webhook, percorsi.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Trasparenza** — https://aura.statocritico.it/guida/trasparenza.html  
  Guida di Trasparenza: obblighi di pubblicazione e scadenze, contratti pubblicati e CIG, Verifiche ANAC di Amministrazione trasparente, anticorruzione con i dati dell'art. 35, performance e obiettivi del PIAO.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Strumenti** — https://aura.statocritico.it/guida/strumenti.html  
  Guida di Strumenti: da PDF a documento modificabile (Word o OpenDocument), ricerche senza risposta e feedback, macro e procedure guidate.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`
- **Amministrazione** — https://aura.statocritico.it/guida/amministrazione.html  
  Guida di Amministrazione: profilo dell'ente, accesso con Keycloak e Active Directory, strutture, gruppi e permessi, utenti, percorsi, RAG, posta, stato dei servizi, riservatezza, registro IA.
  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più A cosa serve `#panoramica` · Procedure guidate `#procedure-guidate` · Vedi anche `#vedi-anche`

### Altre pagine (piè di pagina)

- **Macro e procedure guidate** — https://aura.statocritico.it/macro.html  
  Il pulsante Procedure di AURA, i lavori già pronti di ogni pagina, le conferme, le macro da scrivere in Strumenti → Macro e la guida completa del linguaggio.
  Sezioni: In breve `#in-breve` · Eseguire una procedura `#eseguire` · Se ti interrompi o qualcosa va storto `#interruzioni` · Con la Chat AI `#assistente` · Chi le può usare `#permessi` · Scriverne una nuova `#scrivere` · La prima macro `#la-prima-macro` · Le regole di scrittura `#le-regole-di-scrittura` · Fare domande `#fare-domande` · Le operazioni di AURA `#le-operazioni-di-aura` · Decidere e ripetere `#decidere-e-ripetere` · Quando qualcosa va storto `#quando-qualcosa-va-storto` · Una macro dentro l'altra `#una-macro-dentro-l-altra` · Le funzioni `#le-funzioni` · Consigli `#consigli` · Sicurezza `#sicurezza`
- **Elenco delle procedure guidate** — https://aura.statocritico.it/procedure.html  
  Tutte le procedure guidate già pronte di AURA, divise per voce e per scheda del menu, con che cosa fanno, quanto durano e se chiedono un file.
  Sezioni: AURA-Home `#voce-home` · Patrimonio `#voce-patrimonio` · Programmazione `#voce-programmazione` · Contratti `#voce-contratti` · Atti `#voce-atti` · Procedimento `#voce-procedimento` · Contabilità `#voce-contabilita` · BIM `#voce-bim` · Affitti `#voce-affitti` · Manutenzione `#voce-manutenzione` · Prev. incendi `#voce-prevenzione_incendi` · Energia `#voce-energia` · Archivi `#voce-archivi` · Trasparenza `#voce-trasparenza` · Strumenti `#voce-strumenti` · Amministrazione `#voce-amministrazione`
- **Novità** — https://aura.statocritico.it/novita.html  
  Le novità di AURA mese per mese: procedure guidate e macro, sedi in costruzione, tavole in PDF dai modelli BIM, Chat AI sui dati, obblighi di trasparenza e contratti pubblicati, catasto dell'ente e Identifica, prevenzione incendi, permessi per singolo utente, dichiarazioni di conflitto di interessi, Aggiungi contratto, Registro IA a sei mesi, nuovi affidamenti con CPV e CCNL, assistente specialistico, citazioni verificate, riservatezza, contratti e ordini di lavoro, mappa, visure.
  Sezioni: Dicembre 2026 `#2026-12` · Novembre 2026 `#2026-11`
- **Licenza** — https://aura.statocritico.it/licenza.html  
  AURA è software libero con licenza GNU AGPL v3 o successiva, con i termini aggiuntivi di attribuzione di atti-pa.
  Sezioni: In breve `#in-breve` · Cosa puoi fare `#cosa-puoi-fare` · Cosa devi fare `#obblighi` · Da dove viene AURA `#origine` · Componenti e dati di terzi `#terze-parti` · Questo sito `#questo-sito` · Nessuna garanzia `#garanzia`
- **Privacy** — https://aura.statocritico.it/privacy.html  
  Informativa privacy del sito di AURA: nessun cookie, nessun tracciamento.
  Sezioni: Cookie e tracciamento `#cookie` · Registri del servizio di hosting `#hosting` · Modulo dei contatti `#contatti` · I tuoi diritti `#diritti`

---

## 13. Da dove è ricavato questo file

Questo file è **generato** dal generatore del sito (`sito/_build/genera.py` con `sito/_build/genera_agenti.py`,
nel repository https://github.com/StatoCritico/AURA) a ogni rigenerazione del sito, dalle stesse fonti delle pagine:

- `sito/_build/dati/menu.json`: 16 voci, 148 schede, 246 sotto-schede, 9 voci del menu utente (ricavate da `frontend/src/lib/stato/voci_menu.dart` e dalle pagine dell'interfaccia);
- le 45 pagine del sito generate da `sito/_build/pagine/**` (titoli, descrizioni, ancore);
- i testi fissi in `sito/_build/pagine/agenti/*.md` (identità, regole di dominio, assistente, installazione, limiti, glossario, regole per rispondere), scritti dalle schede tecniche delle funzioni (`sito/_build/dati/funzioni.md`) e dalle pagine del sito;
- `CHANGELOG.md` (codice di AURA): data delle ultime novità;
- `api/src/strumenti_mcp.py` (codice di AURA): strumenti del server MCP (14);
- `common/config.py` (codice di AURA): limiti del server MCP;
- `common/fasi_contratti.py` (codice di AURA): fasi 00-99 e gestione.

Se trovi una contraddizione tra questo file e una pagina del sito, vale la pagina del sito; tra il sito e
l'app, vale l'app. Segnalazioni: https://aura.statocritico.it/contatti.html
