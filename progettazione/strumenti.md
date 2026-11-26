# Strumenti

Stato: **fatto** il primo strumento, "Da PDF a documento modificabile" (24/11/2026).

## 1. Cosa sono

Voce **Strumenti** del menu, visibile a **tutti gli utenti** dell'ente, qualunque modulo
abbia l'ente: funzioni di uso quotidiano per gli uffici, una per scheda. Come l'assistente
(vedi `assistente_documenti.md`), servono anche a non portare i documenti dell'ente su
servizi esterni (convertitori online), con i rischi per la riservatezza che comportano.

## 2. Da PDF a documento modificabile

L'utente carica un PDF (anche firmato `.p7m`), sceglie Word (DOCX) oppure OpenDocument (ODT)
e scarica il documento quando è pronto. Ogni utente vede solo le proprie conversioni.

**Cosa si conserva**: testo con titoli, elenchi, tabelle, grassetti e corsivi; le immagini
(loghi, grafici, foto) con le loro dimensioni; intestazione e piè di pagina; il numero di
pagina (come campo del documento). **Cosa no**: l'impaginazione identica (il documento va
ricontrollato), i caratteri, le immagini dentro le pagine scansionate.

### Come funziona

```
app ── POST /api/v1/strumenti/conversioni ──> API ── PDF nell'archivio (strumenti/<id>/originale.pdf)
                                               └─ strumenti_lavori (IN_CODA) ── coda "strumenti" ──> worker
worker ── HTTP /editabile (PDF) ──> converter ── DOCX/ODT ──> worker ── archivio (strumenti/<id>/risultato.docx)
         (pagine scansionate: 422 con l'elenco ── PDF al RAG dell'ente ── testo pagina per pagina
          ── /editabile con le trascrizioni)
app ── GET /conversioni (ogni 3 s finché qualcosa è in coda) ── GET /conversioni/<id>/file
```

- **Coda dei lavori**, come il resto di atti-pa: tabella `strumenti_lavori`
  (`deploy/k8s/sql/0015_strumenti_lavori.sql`), coda `strumenti`, modulo `worker/src/strumenti.py`
  con un turno proprio (una conversione lunga non ferma verifiche e assistente). Presa in
  carico con `SELECT ... FOR UPDATE SKIP LOCKED`, nuovi tentativi per gli errori temporanei
  (converter o RAG occupati o non raggiungibili) fino a `WORKER_MAX_TENTATIVI`, lavori fermi
  reinviati, lavori in corso abbandonati rimessi in coda.
- **Il converter non scrive**: monta l'archivio in sola lettura. Il worker gli manda il PDF
  via HTTP (`/editabile`, attesa massima `STRUMENTI_TIMEOUT`, 1800 s) e salva lui il
  documento prodotto.
- **Conservazione**: lavori e file si cancellano dopo un giorno (sono documenti degli
  uffici); l'utente può eliminarli prima. Al massimo 5 conversioni in attesa per utente.

### La conversione (`converter/src/editabile.py`)

Pagina per pagina, con le stesse regole della conversione in Markdown di pa-common:

1. **Pagine con testo**: PyMuPDF4LLM con il layout AI e le immagini incorporate. Le immagini
   in cui il layout riconosce molto testo (oltre 60 caratteri: per esempio una nota stampata
   come immagine con il testo sovrapposto) diventano testo modificabile; quelle con poco testo
   (loghi, timbri) restano immagini; le immagini minuscole (punti elenco disegnati) si tolgono.
2. **Pagine scansionate**: atti-pa non ha un OCR. Il converter risponde con l'elenco delle
   pagine scansionate; il worker manda il PDF alla conversione del RAG dell'ente
   (`POST /external/v1/convert`, `common/scansioni.py`), che usa l'OCR configurato nel RAG e
   restituisce il testo pagina per pagina (`pages`); il worker rimanda al converter il testo
   di quelle pagine, che va al suo posto. Se ne ricava il testo, non le immagini. Senza
   collegamento al RAG il PDF con pagine scansionate è rifiutato. Il ripiego del RAG sull'OCR
   esterno e su Google Vision resta solo su richiesta del revisore del RAG.
3. **Intestazione e piè di pagina**: le righe ai bordi della pagina (testo o immagini) che si
   ripetono in almeno metà delle pagine si tolgono dal testo e vanno, una volta sola, in
   intestazione e piè di pagina, prese dalla prima pagina in cui compaiono; i numeri di
   pagina diventano il campo "numero di pagina". Le righe delle tabelle non sono intestazioni
   (l'intestazione di una tabella si ripete in ogni pagina).
4. **Note a piè di pagina**: non si ripetono, quindi restano nel testo, in fondo alla loro
   pagina, cioè subito dopo il testo che le richiama.
5. **Pagine di seguito**, senza interruzioni forzate (il testo modificabile non occupa lo stesso
   spazio del PDF e lascerebbe pagine quasi vuote); un paragrafo spezzato tra due pagine si
   ricompone (la pagina finisce senza punteggiatura di chiusura e la successiva inizia con una
   minuscola).
6. **Documento**: Markdown → HTML (markdown-it) → LibreOffice; `<div title="header">` e
   `<div title="footer">` diventano intestazione e piè di pagina del documento.

La lettura delle pagine gira in un processo separato con un tempo massimo
(`EDITABILE_TIMEOUT`, 900 s, nel converter).

## 3. Decisioni

1. **Voce Strumenti per tutti** (24/11/2026), non dentro un modulo: è il posto per le funzioni
   di uso quotidiano che verranno.
2. **Coda dei lavori** invece della conversione al momento: è il modo in cui lavora tutta
   atti-pa, e un PDF scansionato lungo supera il tempo di una richiesta.
3. **Immagini, intestazioni e piè di pagina** conservati; l'impaginazione identica non è un
   obiettivo.
4. **Codice nel converter di atti-pa**, sulle funzioni di pa-common (classificazione delle
   pagine, processo separato): se servisse anche al RAG si sposta in pa-common.
5. **Niente OCR in atti-pa** (24/11/2026): le pagine scansionate le legge il RAG dell'ente,
   che ha già l'OCR configurato; vale anche per atti, norme e documenti della trasparenza.
   Vision non si usa in automatico.

## 4. Possibili sviluppi

- Note a piè di pagina come vere note del documento, collegate al richiamo.
- Intestazioni diverse tra le pagine (prima pagina, pagine pari e dispari).
- Altri strumenti nella stessa voce.
