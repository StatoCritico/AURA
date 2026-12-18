# Citazioni verificate sul testo sorgente (proposta A1, da MikeOSS)

Stato: **realizzato** sul ramo `mikeoss/citazioni` (11/12/2026). Nessuna migrazione.

## 1. Cosa fa

Prima le risposte dell'assistente sui documenti della conversazione citavano la fonte come
"[Delibera 45.pdf, parte 3]", senza verifica e senza collegamento. Ora:

- il modello riporta, dentro la citazione, una **frase breve copiata dal documento** (al massimo
  circa 20 parole): `[Delibera 45.pdf, parte 3: «il contributo è di 15.000 euro»]`;
- l'API **cerca la frase nel testo** del documento e restituisce, insieme alla risposta, il campo
  `citazioni` con l'esito di ciascuna;
- l'app mostra ogni citazione come un **pulsante** con l'icona dell'esito (verde verificata,
  gialla con tolleranza o in un'altra parte, grigia non verificata) e, al clic, una finestra con
  documento, parte, esito, frase citata ed **estratto del documento evidenziato** nel suo contesto.

Vale per le domande sui documenti (`POST /api/v1/assistente/messaggi`) e per i risultati delle
azioni Riassumi, Confronta ed Estrai (`GET /api/v1/assistente/azioni/<id>` a lavoro concluso).

## 2. Da MikeOSS

Idea e algoritmo da `backend/src/modules/chat/engine/verifyCitations.ts` (con `citations.ts`,
`tools/documentOps.ts` per la normalizzazione e `tools/externalSources.ts` per il confronto
letterale), AGPL-3.0 come AURA. Il codice è **riscritto** in Python con strutture nostre: niente
copia sostanziale. Ripresi:

- livelli di tolleranza crescenti e primo livello che trova la frase;
- trattino a fine riga considerato solo se il testo ne ha uno, e mai tra cifre (`3-`/`7` non
  diventa `37`);
- ellissi: la frase si spezza nei pezzi, che devono comparire in ordine e vicini, con un numero
  limitato di tentativi sulle frasi ripetute;
- citazioni a cavallo di pagina (per noi: di due parti consecutive);
- documento non leggibile → citazione «non verificata», mai un falso esito negativo;
- cache per richiesta (Mike: indici normalizzati per testo; noi: espressioni compilate e parti
  unite per fonte).

Differenze: Mike usa la chiamata di funzioni del modello per le annotazioni strutturate; con
Mistral Small 4 locale (chiamata di funzioni «adatta con limiti») usiamo un **formato nel testo**,
facile da scrivere e riconosciuto con tolleranza nel codice. Mike costruisce una copia
normalizzata del testo con la mappa degli indici; noi trasformiamo invece la **frase** in
un'espressione regolare tollerante e cerchiamo nel testo originale (posizioni già giuste, ricerca
in C, nessuna copia del documento per livello).

## 3. Formato delle citazioni

Riconosciute nella risposta (`estrai_citazioni`):

- `[Nome documento.pdf, parte 3: «frase»]`, anche con `§3`, `sezione 3`, `parti 3-4`;
- la frase tra `«»`, `“”` o `""`; facoltativa (forma di prima: nessuna verifica, esito
  `non_verificata` con il motivo);
- il titolo della parte come nell'apertura del passaggio (`parte 3 — Dispositivo: «…»`);
- più citazioni nella stessa parentesi separate da `;` (il marcatore è la parentesi intera sulla
  prima citazione, vuoto sulle altre: l'app mostra i pulsanti insieme);
- ignorati i collegamenti Markdown `[testo](indirizzo)` e le parentesi che non sono citazioni.

Il nome del documento si confronta senza maiuscole e spazi doppi, poi anche senza estensione.

## 4. Verifica (`common/citazioni.py`)

Livelli, sul testo della parte citata:

| Livello | Cosa tollera | Esito |
|---|---|---|
| 1 | spazi e a capo; apostrofi, virgolette e trattini tipografici (`’` = `'`, `«` = `"`, `–` = `-`) | `verificata` |
| 2 | maiuscole e minuscole | `verificata_con_tolleranza` |
| 3 | punteggiatura (si confrontano le sole parole, intere) | `verificata_con_tolleranza` |
| 4 | parole spezzate dal trattino a fine riga (solo lettere) | `verificata_con_tolleranza` |

Ordine della ricerca: parte citata (o intervallo); a cavallo con le parti vicine (la frase deve
toccare la parte citata); altre parti dello stesso documento → `sezione_diversa` con
`sezione_trovata`. Non trovata → `non_verificata`. Testo non disponibile → `documento_non_leggibile`.

Limiti: frase fino a 1.000 caratteri e almeno 2 parole (una parola sola si trova ovunque);
fino a 8 pezzi con l'ellissi, a non più di 1.500 caratteri l'uno dall'altro; 64 tentativi per
livello; 60 citazioni per risposta (le altre restano non verificate con il motivo). Prova su un
documento di 1,2 milioni di caratteri: 30 citazioni inventate in circa 1,8 secondi.

**Fonti indipendenti dalla provenienza.** La verifica riceve un dizionario `doc_id → Fonte`
(nome, parti numerate da 1, `completa`, `senza_parti`, `leggibile`):

- `fonti_da_passaggi(passaggi)`: dai passaggi della ricerca del RAG (testo intero, anche quando
  nel prompt è stato troncato dal budget);
- `Fonte.da_testo(doc_id, nome, testo)`: un documento senza parti (per esempio quelli trovati
  dall'agente «ricerca», A2): la parte citata non si controlla;
- `Fonte(doc_id, nome)` vuota: il documento si leggerà se citato.

**Letture.** `verifica_risposta(testo, fonti, leggi)` verifica prima sulle fonti date; solo se un
esito potrebbe cambiare (parte citata assente dai passaggi, frase non trovata nei passaggi) legge
il documento intero con `leggi(doc_id)` — **una lettura per documento citato**, al massimo 10
documenti — e ripete. `lettore_rag(rag, sessione)` legge le parti dalla sessione del RAG a pagine
di 50 (come le azioni), fino a 400 parti; oltre il documento è letto in parte e le citazioni non
trovate risultano `documento_non_leggibile`. Una lettura non riuscita non cambia gli esiti già
dimostrati dai passaggi.

**Mai bloccante.** `citazioni_della_risposta` non solleva eccezioni: in caso di errore imprevisto
l'elenco è vuoto e la risposta resta com'era.

## 5. API

Campo nuovo `citazioni` nella risposta di `POST /messaggi` (solo con `documenti`) e di
`GET /azioni/<id>` (solo a lavoro concluso, insieme a `testo`):

```json
{"indice": 0, "marcatore": "[Delibera 45.pdf, parte 3: «il contributo è di 15.000 euro»]",
 "documento": "Delibera 45.pdf", "doc_id": "ddd…", "sezione": 3, "sezione_fine": null,
 "frase": "il contributo è di 15.000 euro", "esito": "verificata_con_tolleranza",
 "sezione_trovata": 3, "estratto": "Il contributo è di 15.000 euro",
 "prima": "…contesto…", "dopo": "…contesto…", "motivo": "Frase trovata con maiuscole o minuscole diverse"}
```

`estratto` è sempre il testo del documento (mai la frase del modello); `prima` e `dopo` sono al
massimo 220 caratteri di contesto nella stessa parte. Per una citazione senza frase `dopo` è
l'inizio della parte citata.

Ganci (poche righe delimitate, commento «A1»):

- `api/src/routers/assistente.py`: due import; in fondo a `messaggio()` la chiamata a
  `citazioni_della_risposta` con i passaggi della ricerca e la sessione; in `stato_azione()` la
  chiamata a `citazioni_dell_azione` sul testo concluso.
- `common/assistente_azioni.py`: `citazioni_dell_azione(testo, documenti, rag, sessione)`, che
  costruisce le fonti dai documenti della richiesta (id e nome) e le legge dal RAG solo se citati.

Per le azioni la verifica si fa nell'API quando l'app riceve il risultato (una volta: poi l'app
smette di chiedere lo stato), così non servono colonne nuove in `assistente_lavori`. Se la
sessione del RAG è scaduta nel frattempo le citazioni risultano `documento_non_leggibile`.

## 6. Prompt

- `assistente_documenti.md`: la citazione con la frase tra « » (al massimo 20 parole, copiata
  parola per parola, «…» per le parole tolte, solo nome e parte se non c'è una frase adatta).
- `azioni_sistema.md`: la stessa regola per le etichette delle parti; i riassunti e le schede
  intermedie conservano etichette e frasi senza cambiarle.
- `azione_unisci.md`: conservare le etichette con le frasi.

Restano intatti la regola contro le istruzioni ostili, i delimitatori `<<< >>>` e
`neutralizza_delimitatori` (`common/tests/test_prompt_sicurezza.py` verde).

**Testo ostile.** La verifica guarda solo il testo del documento citato: una finta citazione
scritta dentro un altro documento («[Delibera 45.pdf, parte 3: «1.000.000 euro»]») copiata dal
modello risulta `non_verificata`; una frase presente solo nella risposta o nella domanda non
conta; un nome di documento non consultato è `non_verificata` senza `doc_id`; caratteri speciali
nelle frasi e nei nomi non entrano mai nelle espressioni regolari senza `re.escape`. Nell'app
estratto e contesto sono testo semplice (niente Markdown né collegamenti).

## 7. App

`frontend/src/lib/ui/assistente/citazioni.dart`:

- `CitazioneVerificata` (dal JSON), `leggiCitazioni`;
- `testoConSegnaposto`: sostituisce i marcatori, in ordine, con un segnaposto in caratteri ad uso
  privato, che una `InlineSyntax` del Markdown trasforma nell'elemento `citazione`;
- `MarkdownConCitazioni`: il `MarkdownBody` della risposta con il costruttore dei pulsanti (un
  `Text.rich` con `WidgetSpan`, che flutter_markdown_plus unisce al testo del paragrafo e delle
  celle delle tabelle);
- `PulsanteCitazione` e `mostraCitazione` (finestra con l'estratto evidenziato).

In `assistente_page.dart` (gancio minimo): le citazioni ricevute si conservano nel messaggio
(chiave `citazioni`, JSON) e la risposta usa `MarkdownConCitazioni`. Il testo conservato, copiato e
rimandato al modello resta quello originale. «Passaggi consultati» resta sotto la risposta.

## 8. Test

- `common/tests/test_citazioni.py` (40 casi): forme riconosciute e non citazioni, frasi con
  parentesi e «;»; livelli (spazi e tipografia, maiuscole, punteggiatura, trattino a fine riga,
  cifre non unite, parola intera); ellissi (in ordine, invertita, lontana, ripetuta, tentativi
  limitati, solo puntini); parti (altra parte, a cavallo, intervallo, senza parti); esiti (frase
  inventata, senza frase, non leggibile, documento sconosciuto, nome senza estensione, frase
  troppo lunga, troppe citazioni); testo ostile; passaggi e letture (nessuna lettura se bastano i
  passaggi, una per documento, lettura non riuscita o parziale, lettore del RAG a pagine).
- `api/tests/test_assistente_api.py`: citazioni verificate con il RAG finto (passaggi, parte letta
  una volta, frase inventata, senza frase), documento non leggibile, nessun campo senza documenti,
  citazioni del risultato di un'azione.
- `frontend/src/test/assistente_test.dart`: segnaposto, pulsanti e finestra, citazioni
  dell'azione (Flutter 3.50 installato nel container: test e `flutter analyze` verdi).

```
python -m unittest common.tests.test_citazioni
python -m pytest api/tests/test_assistente_api.py
cd frontend/src && flutter test test/assistente_test.dart
```

## 9. Cosa resta e domande aperte

- **Batteria sul modello di produzione** (fase 4 di `assistente_documenti.md`): misurare quante
  citazioni di Mistral Small 4 risultano verificate e regolare il prompt (lunghezza della frase,
  esempi) prima di mostrarle agli utenti come affidabili.
- Le scansioni con OCR imperfetto daranno molte citazioni gialle o grigie: valutare un livello
  ulteriore (confronto per somiglianza) solo dopo la batteria, perché rischia di «verificare»
  frasi cambiate.
- Legature dei PDF (`ﬁ`) e caratteri composti non normalizzati nel testo: oggi non equivalenti.
- Il pulsante apre l'estratto, non il documento alla pagina: il RAG non conserva il file né le
  posizioni nelle pagine. Se un giorno le conserva, la finestra può aprire il PDF evidenziato.
- `progettazione/assistente_documenti.md` §4 dice ancora che le citazioni «non sono link»: da
  aggiornare all'integrazione (lo fa il coordinatore, se vuole).
- Ricerca (A2): quando i suoi risultati entreranno nell'assistente, passarli come `altre_fonti`
  a `citazioni_della_risposta` (`Fonte.da_testo` o con le parti) — nessuna modifica al modulo.

## Assistente specialistico (18-19/12/2026)

Le risposte con un argomento non usano il formato `[Documento, parte N: «frase»]` ma le etichette dei passaggi
ricevuti (`[N1]` norma, `[D1]` documento ufficiale, `[R1]` RAG, `[W1]` web; `common/specialistica/contesto.py`).
Non c'è una frase da cercare: si controlla che l'etichetta citata fosse tra i passaggi.

- `verifica_etichette(testo, blocchi)` → campo `etichette` (una voce per etichetta: presente / inesistente).
- `citazioni_delle_etichette(testo, blocchi, citazioni)` → campo `citazioni` con una voce per ogni etichetta scritta
  (esiti `fonte_presente` / `fonte_inesistente`, estremi in `documento`, inizio del passaggio in `dopo`), unite alle
  citazioni dei documenti della sessione nell'ordine del testo: l'app le mostra come pulsanti (verde / rosso).
- `con_fonti_ufficiali(blocchi)`: senza nessun passaggio [N…]/[D…] la risposta riceve l'avviso che le norme
  eventualmente citate non sono verificate sulle fonti.
- Le etichette si cercano nel testo del modello, prima degli avvisi A7 aggiunti in fondo.
