# AURA – Colori dei pulsanti dei menu e configurazione delle voci (8/12/2026)

Area «interfaccia», ramo `aura/colori`. Nessuna migrazione (la 0094 riservata non è servita).

## Richiesta dell'utente

> «aggiungiamo anche funzione colore ai pulsanti dei menu (bordi e scritte): se l'utente ha usa sono blu come
> ora, se ha il permesso mostra sono verdi accesi, se la funzione non è configurata sono in arancio. la funzione ?
> mostra in prima riga lo stato del pulsante. se l'utente è amministratore e il pulsante arancio la funzione ?
> mostra anche quali opzioni vanno configurate (archivi amministrazione o altro).»
>
> Aggiunta: «anche i colori dei permessi nella pagina dei gruppi devono essere coerenti con quelli dei pulsanti».

## Decisioni

### Colori (un solo punto: `frontend/src/lib/ui/colori_voci.dart`, classe `ColoriVoci`)

| Stato | Colore | Dove |
|---|---|---|
| «Usa» | nessun cambiamento: il blu di oggi (`ColoriVoci.usa` = #35618E = primario del tema, un test lo controlla) | schede, menu laterale, celle «Usa» dei Gruppi |
| «Mostra» (sola consultazione) | verde **#0B7A35** | schede, menu laterale, celle «Mostra» dei Gruppi |
| Funzione non configurata | arancio **#A85200**, **prima** del permesso | schede, menu laterale, segno accanto alla voce nei Gruppi |
| «Inattivo» | la voce resta nascosta; nei Gruppi grigio #757575 come prima | Gruppi |
| «Misto» (Gruppi) | viola #6A3D9A (prima era arancio: ora l'arancio è solo per «non configurata») | Gruppi |

Contrasto (WCAG 2.1, testo normale AA = 4,5:1), calcolato sui fondi dell'app (tema `ColorScheme.fromSeed(#1F4E79)`):

| Colore | bianco | superficie #F8F9FF | #F2F3F9 (righe principali, Card) | cella dei Gruppi (tinta 6%) |
|---|---|---|---|---|
| verde #0B7A35 | 5,46 | 5,19 | 4,93 | ≥ 4,55 |
| arancio #A85200 | 5,42 | 5,16 | 4,90 | ≥ 4,51 |

- Per restare sopra 4,5:1 il fondo delle celle dei Gruppi è ora tinto al 6% (prima 10-16%: con i colori di prima
  il verde scendeva sotto 4,5 sulle righe principali).
- Sulla pillola della voce selezionata del menu laterale (fondo tinto al 12% del colore stesso) c'è solo l'icona:
  sopra 4,3:1, oltre il 3:1 richiesto per gli elementi grafici. Il nome della voce sta sotto, sulla superficie.
- L'app non ha un tema scuro: se arriverà, servono le varianti chiare (es. verde #6DD58C, arancio #FFB77A).

### Che cosa si colora

- **Schede delle barre** (`BarraSchede` in `ui/comuni.dart`): solo la barra di **primo livello** di una voce del
  menu, cioè dentro `VoceAttiva` (la mette `home_shell.dart` intorno alla pagina) e non dentro il contenuto di una
  scheda (`PermessoScheda`); la scheda si riconosce dall'etichetta (`chiaveScheda`). Testo e icona nel colore
  dello stato, e la linea sotto la scheda aperta («bordo» della scheda) nello stesso colore; «Usa» resta com'era
  (grigio-blu chiusa, blu aperta). Anche il selettore degli schermi stretti e il suo elenco usano i colori.
  Le barre annidate (Immobili/Terreni…) e quelle fuori da home_shell (test, finestre) restano come prima.
- **Menu laterale** (`_VoceLaterale` in `home_shell.dart`): icona, nome e **bordo della pillola** dell'icona nel
  colore dello stato; selezionata, la pillola ha il fondo tinto del colore. Nel pannello hamburger: icona e testo.
  Il suggerimento al passaggio del mouse dice «sola consultazione» / «funzione non ancora configurata».
- **Regola della voce principale**:
  - arancio se è non configurata la voce stessa (voci senza schede: Home, Manutenzione, Energia) o se lo sono
    **tutte** le schede che l'utente vede (la voce non servirebbe a niente);
  - se lo è solo qualche scheda, la voce mantiene il colore del permesso e ha un **puntino arancio** in alto a
    destra dell'icona (suggerimento «alcune schede non sono ancora configurate»);
  - verde se l'utente ha al massimo «Mostra» su tutte le schede che vede, blu se ha «Usa» su almeno una;
  - l'amministratore ha «Usa» ovunque (blu o arancio, mai verde).

### Il «?» (modalità guida)

- Ogni scheda di primo livello: la guida comincia con la riga di stato
  - «Stato: puoi usare questa funzione»
  - «Stato: sola consultazione (permesso Mostra)»
  - «Stato: funzione non ancora configurata»
- Amministratore e arancio: subito sotto «Da configurare:» con l'elenco «• cosa: dove» (percorso
  nell'interfaccia o «file .env su datitec: VARIABILE», mai il valore). Agli altri: «Chiedi all'amministratore di
  configurarla.».
- All'amministratore si dicono anche le **limitazioni** (parti che mancano a una funzione che va), con
  «Funziona, ma per alcune parti serve ancora:».
- Novità: in modalità guida anche un clic su una **voce del menu laterale** apre la sua guida (prima annullava la
  modalità): riga di stato, per l'amministratore le schede non configurate, e il suggerimento della voce.

### Quando una funzione è «non configurata»: il registro

`common/configurazione_voci.py`, `REGISTRO`: per ogni chiave di `VOCI_MENU` i requisiti **essenziali** (senza,
la funzione non funziona → arancio) e le **limitazioni** (senza, una parte non c'è → solo nel «?»
dell'amministratore). Controlli veloci e **senza chiamate di rete**: impostazioni, righe nel database, esistenza
della cartella CONTRATTI (con un tempo massimo di 2 s: una condivisione ferma non blocca). Che un servizio
configurato risponda davvero resta compito di Amministrazione → Stato dei servizi.

| Voce | Essenziali (arancio) | Limitazioni (solo «?» dell'amministratore) |
|---|---|---|
| Patrimonio → Mappa | – | Contorni catastali: `PATRIMONIO_CATASTO_WFS` impostata vuota (non impostata = WFS dell'Agenzia) |
| Patrimonio → Visure | Servizio visure: `VISURA_API_URL` | Cartella CONTRATTI montata (archivio delle visure; senza si ripiega sull'archivio interno) |
| Contratti → Contratti | – | Cartella CONTRATTI (documenti nella cronologia del contratto) |
| Atti → I miei atti | – | Cartella CONTRATTI montata (gli atti si salvano nella cartella del contratto e della fase; le bozze si scrivono anche senza: decisione dell'utente 8/12), modello linguistico (riscrittura degli appunti) |
| Atti → Controllo atti | Modello linguistico | – |
| Atti → Assistente | Modello linguistico | Collegamento al RAG (documenti caricati) |
| Archivi → Popola da banche dati | – | Server MCP Zornade con indirizzo e chiave (solo il catasto; ISTAT, ANNCSU e ANAC non ne hanno bisogno) |
| Archivi → Aggiornamenti | – | Posta in uscita (avvisi normativi via email) |
| Archivi → Monitor convenzioni | Posta in uscita (l'avviso via email è lo scopo della scheda) | – |
| Archivi → Server MCP | Almeno un server MCP attivo con indirizzo | – |
| Trasparenza → Verifiche ANAC | Modello linguistico | – |
| Trasparenza → Anticorruzione | – | Modello linguistico (suggerimenti) |
| Strumenti → Da PDF a documento | – | Collegamento al RAG (lettura dei PDF scansionati) |
| Amministrazione → Collegamento al RAG | Collegamento al RAG (indirizzo e chiave) | – |
| Amministrazione → Posta in uscita | Posta in uscita valida | – |

Dove si configura: «Amministrazione → Collegamento al RAG», «Amministrazione → Posta in uscita», «Archivi →
Server MCP: aggiungi e attiva un server», «Archivi → Server MCP: Zornade», «file .env su datitec: VISURA_API_URL»,
«file .env su datitec: AURA_ARCHIVIO_CONTRATTI (e condivisione montata); sottocartelle in Archivi → Percorsi»,
«file .env su datitec: PATRIMONIO_CATASTO_WFS», «file .env su datitec: LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL».

Volutamente **non** requisiti (facoltativi per scelta):
- modello esterno `LLM_ESTERNO_*` (Amministrazione → Riservatezza funziona senza);
- Active Directory e Keycloak (Amministrazione → Accesso: c'è l'accesso locale);
- modello di embedding (la ricerca per parole funziona sempre), NocoBase separato;
- Normattiva (servizio pubblico con indirizzo predefinito), converter (servizio della stessa installazione).

Modello linguistico: l'API **non parte** con una configurazione LLM incompleta (`common/llm.py`), quindi il
registro segnala solo il caso tutto predefinito (Ollama sul server stesso, senza `LLM_BASE_URL` né `LLM_MODEL`),
che nei container non c'è.

Estensione: una riga in `REGISTRO` con una funzione `(Contesto) -> Requisito | None`; nel docstring del modulo
c'è l'esempio per `archivi.webhook` (Bitrix24, agente in parallelo): va aggiunto quando la scheda sarà in
`VOCI_MENU`. Un test controlla che ogni chiave del registro sia in `VOCI_MENU`.

### API

`GET /api/v1/configurazione/voci` (`api/src/routers/configurazione.py`), per ogni utente collegato:
- `voci`: per ogni voce che l'utente vede (permesso Mostra o Usa, principali comprese; l'amministratore tutte)
  `{configurata, limitata}`; **solo all'amministratore** anche `mancanti` e `limitazioni` (`[{cosa, dove}]`);
- `amministratore`, `validita_secondi` (60).
- Memoria di 60 secondi per ente; `?aggiorna=1` la rifà. Nessun valore di impostazioni, indirizzo o segreto.

Frontend (`frontend/src/lib/stato/configurazione_voci.dart`, `ConfigurazioneVoci.istanza`): letta all'avvio di
home_shell; uscendo da **Amministrazione** o **Archivi** (dove si configura) si rilegge con `aggiorna=1`; passando
da una voce all'altra si rilegge se ha più di 60 secondi; con un errore restano i colori del solo permesso.

### Amministrazione → Gruppi

- Le celle usano le costanti di `ColoriVoci`: Usa blu (prima verde), Mostra verde (prima blu), Inattivo grigio;
  «Misto» viola (prima arancio). La legenda ha la voce «Arancio».
- Accanto al nome di una voce non configurata (o, sulla riga principale, di una voce con una scheda non
  configurata) c'è un'icona arancio con il suggerimento «Funzione non ancora configurata: il «?» della voce dice
  che cosa configurare e dove». Scelta: un'icona piccola invece di colorare la riga, per non appesantire la tabella.

## Fatto

- `common/configurazione_voci.py` (registro), `api/src/routers/configurazione.py` (API), registrazione in
  `api/src/main.py`.
- `frontend/src/lib/ui/colori_voci.dart` (colori, stato, righe del «?»), `stato/configurazione_voci.dart`,
  `VoceAttiva` e `dentroScheda` in `ui/permessi.dart`, `BarraSchede` e selettore in `ui/comuni.dart`, menu laterale
  e hamburger in `ui/home_shell.dart`, `ui/admin/gruppi.dart`.
- Test Python: `common/tests/test_configurazione_voci.py` (registro con impostazioni finte, limitazioni,
  controllo rotto, nessun valore nel JSON, cartella montata), `api/tests/test_configurazione_voci_api.py`
  (ADMIN con dettagli, utente normale con le sole voci che vede e senza dettagli, nessun segreto, memoria e
  `aggiorna`, 401 senza accesso).
- Test Flutter: `frontend/src/test/colori_voci_test.dart` (costanti uguali per pulsanti e Gruppi, tre stati in una
  barra di schede e nel menu laterale, regola della voce principale e puntino, «?» con la riga di stato e i
  requisiti per ADMIN, segno arancio e colori delle celle nei Gruppi, HomeShell che legge la configurazione e la
  rilegge uscendo da Archivi).

## Resta / domande aperte

- Tema scuro: non c'è; servono le varianti chiare dei due colori se si aggiunge.
- Webhook Bitrix24: `archivi.webhook` è nel registro (webhook attivo con indirizzo e mappatura completa).
- Decisioni dell'utente (8/12 15:23): «I miei atti» senza cartella CONTRATTI **non** è arancio, la mancanza è
  solo segnalata nel «?»; Monitor convenzioni senza posta in uscita **resta arancio**.

## Per il CHANGELOG

Il punto è già nella voce `## 08/12/2026` del `CHANGELOG.md` (ultimo punto, «Colori dei pulsanti dei menu»).

## Per il file di aggiornamento

Da unire, a cura del coordinatore, alla parte C di `deploy/datitec/aggiornamenti/2026-12-08_rup.md` (rinumerando
i passi). Nessuna migrazione e nessun cambio al file `.env`. Dopo l'aggiornamento premi **Ctrl+F5**.

**C.x1 I colori del menu laterale (come amministratore)**
- Accedi come **amministratore** e guarda il menu a sinistra.
- **Esito giusto:** le voci sono blu-grigio come prima (l'amministratore ha «Usa» ovunque); se qualche funzione
  non è configurata, la sua voce ha un **puntino arancio** sull'icona (es. Archivi se non c'è un server MCP attivo,
  Patrimonio se manca `VISURA_API_URL`). Una voce è tutta arancio, con il bordo della pillola, solo se non funziona
  nessuna delle sue schede. Al passaggio del mouse il suggerimento dice «alcune schede non sono ancora configurate».
- **Se va male:** se tutto è come prima anche dove ti aspetti il puntino, premi Ctrl+F5; se resta, mandami
  l'uscita di `sudo docker compose logs --tail 40 api` cercando `configurazione`.

**C.x2 Le schede arancio e il «?» per l'amministratore**
- Apri **Archivi**: guarda la barra delle schede.
- **Esito giusto:** le schede configurate hanno il colore di sempre; quelle non configurate (es. **Server MCP** se
  nessun server è attivo, **Monitor convenzioni** se la posta in uscita non è configurata) hanno testo e icona
  **arancio** e, se aperte, la linea sotto arancio.
- Premi **«Guida»** (a destra delle schede) e poi una scheda arancio.
- **Esito giusto:** la finestra della guida inizia con «Stato: funzione non ancora configurata» e sotto
  «Da configurare:» con, per esempio, «• Almeno un server MCP attivo: Archivi → Server MCP: aggiungi e attiva un
  server». Nessun indirizzo, chiave o password compare.
- **Se va male:** se la guida non ha la riga «Stato», mandami il titolo della guida e il primo paragrafo.

**C.x3 Il colore si aggiorna dopo la configurazione**
- Configura una funzione arancio (es. attiva un server MCP in **Archivi → Server MCP**, o la posta in
  **Amministrazione → Posta in uscita**), poi passa a un'altra voce del menu (es. **Contratti**) e torna.
- **Esito giusto:** la scheda non è più arancio (il colore si rilegge uscendo da Archivi o Amministrazione).
- **Se va male:** aspetta un minuto e ricarica la pagina (F5); se è ancora arancio, apri il «?» della scheda e
  mandami l'elenco «Da configurare».

**C.x4 Le funzioni facoltative non sono arancio**
- Guarda **Amministrazione → Riservatezza** e **Amministrazione → Accesso**.
- **Esito giusto:** non sono arancio anche senza modello esterno e senza Active Directory/Keycloak (sono
  facoltativi).
- **Se va male:** mandami il «?» della scheda.

**C.x5 Un utente con «Mostra» (verde)**
- In **Amministrazione → Gruppi** dai a un gruppo di prova «Mostra» su una voce (es. Patrimonio) e «Usa» su
  un'altra (es. Contratti); accedi con un utente di quel gruppo (o chiedi a un collega) e premi Ctrl+F5.
- **Esito giusto:** nel menu **Patrimonio** è **verde** (nome, icona e bordo della pillola), **Contratti** è come
  prima; in Patrimonio le schede sono verdi. Il «?» di una scheda verde inizia con «Stato: sola consultazione
  (permesso Mostra)»; quello di una scheda arancio con «Stato: funzione non ancora configurata» e «Chiedi
  all'amministratore di configurarla.», **senza** l'elenco di cosa configurare.
- **Se va male:** mandami che cosa vedi (colore della voce e prima riga del «?»).

**C.x6 Amministrazione → Gruppi con gli stessi colori**
- Apri **Amministrazione → Gruppi**.
- **Esito giusto:** le celle **Usa** sono **blu** (lo stesso blu della scheda aperta), le celle **Mostra** sono
  **verdi** (lo stesso verde dei pulsanti in sola consultazione), **Inattivo** grigio, **Misto** viola; la legenda
  ha anche «Arancio». Accanto al nome delle voci non configurate (es. Archivi, se Server MCP lo è) c'è una piccola
  icona arancio; al passaggio del mouse: «Funzione non ancora configurata: il «?» della voce dice che cosa
  configurare e dove».
- **Se va male:** se Usa è ancora verde e Mostra blu, premi Ctrl+F5 (pagina vecchia in memoria); se resta,
  mandami un'immagine della legenda.

**C.x7 «?» sulla voce del menu**
- Apri una pagina con le schede, premi **«Guida»** e poi fai clic su una voce del **menu a sinistra**.
- **Esito giusto:** si apre la guida della voce con la riga «Stato: …» (e, come amministratore, le schede non
  configurate); la pagina non cambia.
- **Se va male:** se la modalità guida si annulla senza aprire nulla, premi Ctrl+F5 e riprova; poi mandami cosa vedi.

Nella tabella «Che cosa mandarmi»: C.x2 e C.x5, la prima riga del «?» delle schede arancio e l'elenco «Da
configurare» (senza valori); C.x6, se i colori di Gruppi e pulsanti non coincidono.
