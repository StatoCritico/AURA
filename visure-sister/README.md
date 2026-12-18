# visure-sister – servizio delle visure catastali di AURA

Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only.

Questa è una **versione modificata** di visura-api: al posto del login automatico con credenziali
in variabili d'ambiente c'è l'**accesso assistito** (l'utente entra con il proprio SPID o la propria
CIE guardando le schermate del browser del server); in più lo scarico dei documenti (visure attuali e
storiche in PDF/XML, planimetrie, elaborato, mappe) e la Consultazione personale. Il codice derivato
porta l'intestazione AGPL di zornade; il sorgente della versione modificata è nel repository di AURA
(AGPL §13). Contratto delle rotte: `progettazione/aura_visure_sister.md`, sezione 1.

## Come funziona

- **Sessioni** (una per utente di AURA, al massimo `SESSIONI_MASSIME`): ogni sessione è un contesto
  di Chromium headless 1280×800 aperto sulla pagina di accesso dell'area riservata dell'Agenzia.
  L'interfaccia di AURA mostra `/schermo` (JPEG dallo screencast CDP, ripiego su `page.screenshot`) e
  inoltra clic e tasti con `/input`. **Il servizio non conosce né salva credenziali**; il corpo di
  `/input` non è mai registrato nei log (né nelle eccezioni) e non viene ripetuto nelle risposte di
  errore.
- **Stati**: `accesso` → `pronta` quando la pagina è riconosciuta (canale `sister`: dentro SISTER con
  «Consultazioni e certificazioni», dopo la scelta della convenzione fatta dall'utente; canale
  `personale`: home dell'area riservata o pagine della Consultazione personale) → `occupata` durante
  un lavoro. `scaduta` dopo `INATTIVITA_MINUTI` senza comandi né lavori (con logout) o se il portale
  chiude la sessione; `chiusa` dopo `/esci`; `errore` se il browser si chiude.
  Keep-alive leggero (movimento del mouse, come visura-api) e ogni 5 minuti una richiesta al portale
  fatta dalla pagina stessa, senza cambiare la schermata. Se SISTER risponde «Utente già in sessione»
  il servizio chiude la sessione rimasta aperta (`CloseSessionsSis`, come visura-api).
- **Logout pulito** su `/esci`, alla scadenza e allo spegnimento: pulsante «Esci», `CloseSessionsSis`
  (canale sister) e uscita dall'area riservata.
- **Lavori**: uno alla volta per sessione (gli altri restano `in_coda`), pausa `PAUSA_SECONDI` tra un
  documento e l'altro, file in `/dati/lavori/<lavoro_id>/` con sha256, cancellati da `DELETE` o dopo
  `CONSERVA_ORE`. `non_disponibile` = il canale non offre il documento (non è un errore).
- **Portale**: tutte le pagine, i testi e i selettori sono in `src/portale.py`, una riga per valore.
  Quelli con `DA VERIFICARE` non sono ancora stati visti dal vero; quelli con «visto il 19/12/2026»
  vengono dalla ricognizione con l'utente (canale personale).

## Documenti per canale

| documento | sister (convenzione) | personale (Consultazione personale) |
|---|---|---|
| `attuale_pdf` | visura per immobile, attuale, PDF | «Attuale» (VisuraImmobile.do) |
| `attuale_xml` | attuale, XML (solo convenzionati) | non disponibile (solo PDF) |
| `storica_pdf` | storica, PDF | «Storica Analitica» (o Sintetica, `STORICA_PERSONALE`) |
| `storica_xml` | storica, XML | non disponibile |
| `planimetria` | visura planimetrica, una per planimetria (solo F) | «Stampa A4» #bv2 (solo F) |
| `elaborato` | elaborato planimetrico (solo F) | non disponibile |
| `mappa` | visura/estratto di mappa | «Stampa A4» #bm2 (solo T) |
| `mappa_vettoriale` | estratto vettoriale CXF | non disponibile |

Consultazione personale: dopo il pulsante il portale apre `CheckRichiesta` («Il documento richiesto
è pronto»); il servizio fa il POST del form con `metodo=Salva` dentro la pagina (stessi cookie),
controlla che sia un PDF, poi «Indietro» torna all'elenco degli immobili. Ripieghi: download diretto,
PDF in una scheda nuova, «Documenti richiesti».
Con `"elementi": "tutti"` il servizio legge da sé gli immobili (tutte le province) dai pulsanti
«Seleziona» (`setHiddenFields("id#id#cat#foglio#particella#belfiore#sezione#sub#…#comune", …)`);
il lavoro accetta allora `"documenti"` al livello del lavoro e `totale` si conosce dopo l'elenco.

## Configurazione

| variabile | predefinito | |
|---|---|---|
| `API_KEY` | – | obbligatoria (almeno 16 caratteri), confrontata a tempo costante con `X-API-Key` |
| `SESSIONI_MASSIME` | 4 | sessioni attive contemporanee |
| `INATTIVITA_MINUTI` | 30 | poi logout e `scaduta` |
| `CONSERVA_ORE` | 24 | durata dei file dei lavori |
| `PAUSA_SECONDI` | 3 | pausa tra due documenti (il lavoro può indicarne un'altra) |
| `STORICA_PERSONALE` | analitica | `analitica` o `sintetica` |
| `LOG_LEVEL` | INFO | |
| `LOG_PAGES` | 0 | con 1 salva l'HTML delle pagine **dei lavori** in `/dati/log/pages/` (mai durante l'accesso) |
| `DATI_DIR` | /dati | volume |
| `CHROMIUM_PATH` | – | altro Chromium/Chrome (facoltativo) |

Nessuna porta pubblicata: lo raggiunge l'api di AURA sulla rete interna (porta 8000, `VISURA_URL` dell'api).

## Prove

```bash
cd visure-sister
pip install -r requirements-test.txt
python -m playwright install chromium        # una volta
python -m pytest -q
```

I test usano un Chromium vero contro un **portale finto** (`tests/portale_finto.py`, HTTPS su
127.0.0.1): Chromium vi arriva con `--host-resolver-rules` (ogni altro nome non si risolve) e senza
proxy, quindi il servizio usa gli indirizzi veri di `portale.py` senza mai raggiungere l'Agenzia.
L'accesso assistito è simulato solo con `/schermo` e `/input`.

Immagine: `docker build -t aura-visure visure-sister` (utente 1000, volume `/dati`, un solo processo
uvicorn).

## Ricognizione: cosa resta da guardare sul portale vero

1. Canale sister: pagina dopo «Cambia utenza di lavoro», scelta della convenzione, home di SISTER
   (testo per riconoscere `pronta`).
2. Modulo di ricerca per immobile (province, comuni, sezione, foglio/particella/sub) e tabella dei
   risultati; come si sceglie la riga.
3. Visura per immobile: scelta attuale/storica e formato PDF/XML, pulsante di invio, come arriva il
   documento.
4. Visura planimetrica: servizio, dichiarazione di legittimazione, collegamenti per planimetria ed
   elaborato.
5. Mappa ed estratto vettoriale (CXF/DXF): servizi e formati offerti alla convenzione.
6. Pagina «sessione scaduta» e pulsante «Esci» in SISTER e nell'area riservata.
7. Consultazione personale: testi di errore della pagina CheckRichiesta, pagina «Documenti richiesti».
