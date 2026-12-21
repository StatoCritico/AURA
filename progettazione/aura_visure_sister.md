# Visure da SISTER e dalla Consultazione personale (Patrimonio → Visure) — contratto tra i pezzi

Stato: in sviluppo (19/12/2026), ramo `aura/visure-sister` sopra v1 8f08677. **Non pubblicare.**
Proposta per l'utente: `pj\Claude outputs\AURA_proposta_visure_sister_1812.md`.

## Decisioni dell'utente (18-19/12/2026)

- Le funzioni di visura-api (zornade, AGPL-3.0) vanno **dentro AURA**, nel pulsante **Visure** di Patrimonio.
- **Accesso assistito**: l'utente entra con il **proprio SPID (qualsiasi gestore) o la propria CIE** in una
  finestra di AURA che mostra il browser del server; AURA e il servizio non chiedono né conservano password
  (i tasti passano solo verso la pagina, mai registrati né scritti nei log).
- Gli operatori abilitati dell'AUSL entrano in SISTER con la **CIE**; come sia convenzionata l'AUSL non è noto:
  si sviluppano due **canali**: `sister` (convenzione, scelta dall'utente nella pagina dell'Agenzia) e
  `personale` (Consultazione personale, solo immobili dell'utente: è il canale delle prove con lo SPID personale).
- Documenti per ogni unità/particella: **visura aggiornata** (attuale) e **storica** in **PDF e XML** dove il
  canale li offre; **mappe**: planimetria di ogni subalterno, elaborato planimetrico, estratto/visura di mappa,
  export vettoriale della mappa (CXF/DXF) dove SISTER lo offre.
- Cartella: nuova chiave **`visure`** in `common/percorsi.py` (Amministrazione → Percorsi), predefinita `VISURE`,
  divisa per **ambito** `<numero>_<Nome>` (tabella `ambiti`) e per **sede** `<CODICE>_<Denominazione>`.
- Dopo: estrazione dei dati dagli XML (non in questo lavoro).

## 1. Servizio `visure-sister/` (nuovo container `aura-visure`, profilo compose `visure`)

Sostituisce il servizio `visura` (vendor/visura-api, mai attivato): `vendor/visura-api` resta come sorgente
dell'attribuzione. Python 3.12, FastAPI, Playwright Chromium headless, uvicorn **un solo processo**
(lo stato delle sessioni è in memoria). Porta 8000 solo sulla rete interna. Ogni richiesta (tranne `GET /health`)
porta `X-API-Key` = variabile `API_KEY` del servizio = `VISURA_API_KEY` dell'api.

Tutte le pagine e i selettori dell'Agenzia stanno in **un solo modulo** (`visure-sister/src/portale.py`), con il
commento `DA VERIFICARE` finché la ricognizione sul portale vero non li conferma.

### Sessioni (una per utente di AURA, al massimo `SESSIONI_MASSIME`=4)
| Metodo e percorso | Corpo / risposta |
|---|---|
| `POST /sessioni` | `{"utente": "<id utente AURA>", "canale": "sister"\|"personale"}` → `201 {"sessione_id", "stato": "accesso"}`; se l'utente ne ha già una la restituisce (200). Apre un contesto del browser 1280×800 sulla pagina di accesso dell'area riservata dell'Agenzia |
| `GET /sessioni?utente=<id>` | `{"sessione": <stato> \| null}` |
| `GET /sessioni/{id}` | `{"sessione_id", "utente", "canale", "stato": "accesso"\|"pronta"\|"occupata"\|"scaduta"\|"chiusa"\|"errore", "pagina": "<dominio e titolo>", "messaggio", "aperta_il", "ultima_attivita", "scade_il"}` |
| `GET /sessioni/{id}/schermo?dopo=<n>` | `image/jpeg` dell'ultima schermata, intestazione `X-Schermo-N` (numero crescente); con `dopo` aspetta fino a 10 s una schermata più nuova, altrimenti `204` |
| `POST /sessioni/{id}/input` | `{"tipo": "clic", "x", "y"}` (pixel della pagina 1280×800) \| `{"tipo": "doppio_clic", "x", "y"}` \| `{"tipo": "testo", "testo"}` \| `{"tipo": "tasto", "tasto": "Enter"\|"Tab"\|"Backspace"\|...}` \| `{"tipo": "rotella", "x", "y", "dy"}` \| `{"tipo": "indietro"}` \| `{"tipo": "ricarica"}` → `204`. Solo nello stato `accesso` o `pronta`; **mai registrato nei log** |
| `POST /sessioni/{id}/esci` | logout dall'Agenzia, chiude il contesto → `{"stato": "chiusa"}` |

`pronta` = l'utente ha finito l'accesso e il servizio riconosce la pagina dei servizi (canale `sister`: home di
SISTER / Consultazioni e certificazioni; canale `personale`: Consultazione personale). Inattività oltre
`INATTIVITA_MINUTI` (30) → logout e `scaduta`. Keep-alive leggero come visura-api.

### Lavori (scarico dei documenti; uno alla volta per sessione, `occupata` mentre gira)
`POST /sessioni/{id}/lavori`
```json
{"riferimento": "<id del lavoro in AURA>",
 "elementi": [{"chiave": "<id riga catasto o altro>", "catasto": "F", "provincia": "RA", "comune": "RAVENNA",
               "belfiore": "H199", "sezione": null, "foglio": "12", "particella": "345", "subalterno": "7",
               "documenti": ["attuale_pdf", "attuale_xml", "storica_pdf", "storica_xml",
                             "planimetria", "elaborato", "mappa", "mappa_vettoriale"]}],
 "pausa_secondi": 3}
```
→ `202 {"lavoro_id", "stato": "in_coda", "totale"}` (totale = coppie elemento×documento).
Canale `personale`: `"elementi": "tutti"` = tutti gli immobili dell'utente (il servizio li elenca da sé).

`GET /lavori/{lavoro_id}` →
```json
{"lavoro_id", "stato": "in_coda"|"in_corso"|"completato"|"fermato"|"errore", "totale", "fatti",
 "risultati": [{"chiave", "documento", "esito": "ok"|"non_disponibile"|"errore", "messaggio",
                "immobile": {"catasto", "belfiore", "comune", "sezione", "foglio", "particella", "subalterno"},
                "file": {"nome", "byte", "sha256", "tipo_mime", "estensione"}}]}
```
`GET /lavori/{lavoro_id}/file/{nome}` → i byte; `DELETE /lavori/{lavoro_id}` → ferma e cancella i file temporanei
(AURA lo chiama dopo averli copiati). `non_disponibile` = il canale non offre quel documento (es. XML o storica
nella Consultazione personale, planimetria di un terreno): non è un errore.
I file restano nel volume del servizio (`/dati/lavori/<lavoro_id>/`) al massimo `CONSERVA_ORE` (24).
`GET /health` → `{"status": "ok", "sessioni": n, "browser": true}`.

## 2. AURA: cartelle (`common/patrimonio/cartelle_visure.py`) e percorso

- `common/percorsi.py`: chiave `"visure": ("Visure (per ambito e sede: aggiornata, storica, mappe)", "VISURE")`.
- Ambito: `f"{numero}_{nome}"` (nome della tabella `ambiti`, caratteri ammessi da `percorsi._SEGMENTO`).
- Sede: `f"{codice}_{denominazione}"` con la denominazione ripulita (caratteri non ammessi → spazio, spazi
  ridotti, al massimo 60 caratteri). Se esiste già una cartella che inizia con `"{codice}_"` nella cartella
  dell'ambito **si riusa** (la denominazione può cambiare, la cartella no).
- Sottocartelle: `aggiornata/` (attuale_pdf, attuale_xml), `storica/` (storica_pdf, storica_xml),
  `mappe/` (planimetria, elaborato, mappa, mappa_vettoriale).
- Nome del file: `<BELFIORE>[<sezione>]_F<foglio>_P<particella>[_S<sub>]_<F|T>_<tipo>_<AAAAMMGG>.<ext>`, tipo =
  `attuale`, `storica`, `planimetria`, `elaborato`, `mappa`, `mappa_vettoriale`; se esiste un file con lo stesso
  nome e un'impronta diversa si aggiunge `_2`, `_3`…; con la stessa impronta non si riscrive.
- `indice.json` in ogni cartella di sede: elenco dei file con documento, immobile, sha256, byte, data, utente, lavoro.
- Canale `personale` o immobili senza sede: `_prove/<nome utente AURA>/` con la stessa divisione in sottocartelle.

## 3. AURA: database (migrazione `0113_visure_sister.sql`, rieseguibile)

- `visure_lavori`: id, ente_id, utente_id, canale, sessione_servizio, lavoro_servizio, stato, richiesta (JSON),
  totale, fatti, ok, non_disponibili, errori, creato_il, aggiornato_il, concluso_il.
- `visure_documenti`: id, ente_id, lavoro_id, sede_id (NULL per `_prove`), catasto_id (NULL), documento, formato
  (pdf/xml/cxf/dxf/zip), percorso (relativo alla cartella `visure`), sha256, byte, esito, messaggio, scaricato_il;
  unico (ente_id, percorso).
La tabella `visure` di 0030 resta per «Allinea dati».

## 4. AURA: rotte (`api/src/routers/patrimonio.py`, prefisso `/api/v1/patrimonio`)

Client del servizio: `common/patrimonio/visure_sister.py` (`VISURA_URL`, `VISURA_API_KEY`, httpx).
Permessi della voce Patrimonio, scheda `visure`: **mostra** = consultare stato e archivio, **usa** = accesso e lavori.

| Rotta | Permesso | Cosa fa |
|---|---|---|
| `GET /visure/servizio` | mostra | salute del servizio, cartella `visure` e se è scrivibile |
| `GET /visure/accesso` | usa | sessione dell'utente corrente (o `null`) |
| `POST /visure/accesso` `{"canale"}` | usa | apre la sessione (utente = utente AURA corrente) |
| `GET /visure/accesso/schermo?dopo=n` | usa | inoltra la schermata (jpeg, `X-Schermo-N`) |
| `POST /visure/accesso/input` | usa | inoltra clic/tasti (corpo mai registrato) |
| `POST /visure/accesso/esci` | usa | logout |
| `GET /visure/sedi` | mostra | (già esiste) + ambito, numero di righe catasto, ultimi documenti per tipo |
| `POST /visure/lavori` `{"sede_ids", "documenti", "catasto": ""\|"F"\|"T"}` | usa | costruisce gli elementi dalle righe `catasto` valide delle sedi (comune catastale → Belfiore e provincia), crea il lavoro nel servizio e in `visure_lavori` |
| `POST /visure/lavori/personale` `{"documenti"}` | usa | canale personale, `elementi: "tutti"` |
| `GET /visure/lavori` | mostra | ultimi lavori dell'ente |
| `GET /visure/lavori/{id}` | mostra | interroga il servizio, **archivia** i file pronti (idempotente), aggiorna `visure_lavori`/`visure_documenti`; a lavoro concluso e tutto copiato chiama `DELETE` sul servizio |
| `DELETE /visure/lavori/{id}` | usa | ferma il lavoro |
| `GET /visure/archivio?sede_id=` | mostra | file della cartella della sede (dalle tre sottocartelle) |
| `GET /visure/archivio/file?percorso=` | mostra | scarica un file (percorso confinato nella cartella `visure`) |

## 5. Interfaccia (`frontend/src/lib/ui/patrimonio/visure_page.dart` e nuovi file)

Schede di Visure: **Accedi** · **Scarica** · **Archivio** · **Allinea dati** (quella di oggi, invariata).
- *Accedi*: scelta del canale (SISTER dell'ente / Consultazione personale), «Apri l'accesso», riquadro con la
  schermata (scalata, rapporto 1280×800) aggiornata con `?dopo=n`; clic e rotella convertiti in coordinate della
  pagina; tastiera inoltrata quando il riquadro ha il fuoco (testo come `testo`, tasti speciali come `tasto`);
  pulsanti Indietro, Ricarica, Esci; stato della sessione sempre visibile in alto (anche nelle altre schede).
  Avviso: «Entra con il tuo SPID o la tua CIE come faresti sul sito dell'Agenzia. AURA non salva le credenziali.»
- *Scarica*: filtri ambito / comune / in uso–dismesse (come oggi), scelta delle sedi, caselle dei documenti
  (aggiornata PDF, XML; storica PDF, XML; planimetrie; elaborato; mappa; mappa vettoriale), catasto F/T/entrambi,
  «Scarica» (disattivo senza sessione `pronta`); canale personale: «Scarica tutti i miei immobili» (in `_prove`).
  Avanzamento del lavoro con interrogazione ogni 3 s: barra, ok / non disponibili / errori, elenco degli esiti.
- *Archivio*: scelta della sede, file per sottocartella con data e dimensione, scarica.

## Note dal servizio (agente servizio, 19/12/2026)

- Fatto in `visure-sister/` (FastAPI + Playwright, `src/portale.py` unico modulo dei selettori).
  Canale personale allineato alla ricognizione reale del 19/12 (Dispatcher → Avviso → Omonimi →
  Province → ElencoImmobili → modale `#modal_vis` → VisuraImmobile.do / Stampa A4 → CheckRichiesta →
  POST `metodo=Salva`). Canale sister ancora tutto DA VERIFICARE (selettori di visura-api + ipotesi).
- Aggiunte compatibili al contratto:
  - `POST /sessioni` e `GET /sessioni/{id}` restituiscono la descrizione completa (anche il 201 ha
    tutti i campi, più `lavoro_corrente`). `429` se si supera `SESSIONI_MASSIME`; `409` per input o
    lavori nello stato sbagliato; `502` se un comando non riesce sulla pagina.
  - Lavoro: `"documenti"` anche al livello del lavoro (predefinito per gli elementi senza i propri;
    **obbligatorio con `"elementi": "tutti"`**). Con `tutti` il `totale` del 202 è 0 e diventa noto
    dopo la lettura dell'elenco (`GET /lavori/{id}`).
  - `risultati` può avere **più righe per la stessa coppia** elemento×documento quando il portale dà
    più file (es. più planimetrie di un subalterno in SISTER): `fatti`/`totale` contano le coppie.
  - Canale personale: elementi letti dal servizio con chiave `"<cat>-<belfiore>-<sez>-<foglio>-<particella>-<sub>"`,
    `provincia` = nome della provincia della tabella (non la sigla); `mappa` è disponibile per i terreni.
  - `GET /lavori/{id}` aggiunge `sessione_id`, `riferimento`, `messaggio`, `creato_il`,
    `concluso_il`, `file_cancellati`; `DELETE` risponde `{"lavoro_id", "stato", "file_cancellati": true}`.
  - Variabile in più: `STORICA_PERSONALE` (`analitica`|`sintetica`).
- Inattività: contano i comandi di `/input` e i lavori, non le richieste di `/schermo` (la finestra
  aperta in AURA non tiene viva la sessione da sola).
## Note dall'API (agente api, 19/12/2026)

- Fatto: `common/percorsi.py` (chiave `visure`), `common/patrimonio/cartelle_visure.py`, `common/patrimonio/visure_sister.py`,
  `deploy/k8s/sql/0113_visure_sister.sql` (+ modelli `VisuraLavoro`, `VisuraDocumento` in `common/patrimonio/modelli.py`),
  rotte in `api/src/routers/patrimonio_visure.py` (stesso prefisso, blueprint `patrimonio_visure`), `GET /visure/sedi` esteso.
- Forme delle risposte (allineate al frontend): `GET/POST /visure/accesso` → `{"sessione"}`; `POST /visure/lavori[/personale]`
  → 201 con i campi del lavoro (`id` = `lavoro_id`, `stato`, `totale`, `fatti`, `ok`, `non_disponibili`, `errori`, `avvisi`…);
  `GET /visure/lavori/{id}` → gli stessi campi + `risultati` (con `percorso` del file archiviato o `errore_copia`) e
  `concluso`; `GET /visure/servizio` → `{"servizio", "cartella", "scrivibile", "errore_cartella"}`; `GET /visure/archivio`
  accetta anche `prove=1` (la propria `_prove\<utente>`); le cartelle di prova si scaricano solo dal loro utente.
- Scostamenti dal contratto: colonne in più `visure_lavori.utente` (nome per `_prove`) e `messaggio`,
  `visure_documenti.chiave` (idempotenza: elemento, documento, impronta); `ok` / `non_disponibili` / `errori` contano le
  coppie elemento×documento come `fatti`/`totale`; con `"elementi": "tutti"` i documenti vanno in `"documenti"` del lavoro;
  la schermata è letta a blocchi dal servizio (massimo 5 MB) e inoltrata intera (le viste girano sull'event loop condiviso).
- Regole degli elementi: catasto `""` = riga con subalterno → F; senza subalterno → T per le sedi di tipo terreno, F e T
  per le altre; planimetria ed elaborato solo F; elaborato, mappa, mappa vettoriale una volta per particella; la stessa
  unità in due sedi una sola volta (avviso); sezione da `catasto_visure` se nota.
- `DELETE /visure/lavori/{id}` copia prima i file pronti, poi chiede al servizio di fermare e cancellare.

## Elenco degli immobili dell'ente (21/12/2026)

Decisioni dell'utente: l'ente non usa SISTER; si entra nell'area riservata con lo SPID di una persona incaricata e si
sceglie l'utenza di lavoro dell'ente («Cambia utenza»): la Consultazione personale mostra allora gli immobili dell'ente.
Percorso deciso: (1) l'elenco popola e collega il Catasto di AURA alle sedi (all'inizio solo indirizzi geolocalizzati e
identificati a mano); (2) abbinamento a particelle e subalterni; (3) scarichi massivi periodici dei documenti con le
differenze da verificare (pratiche dei colleghi, subalterni cambiati dai comuni); (4) rendicontazioni (es. IMU). Primo
giro: solo l'elenco. Documenti voluti poi: visura attuale e storica, planimetrie, mappe dei terreni e, se ci sono, le
visure XML (dati strutturati per AURA; altrimenti si leggono i PDF con il lettore di EuGEnio).

- Servizio: la sessione riconosce «Stai operando per conto di NOME CF» o «Utenza di lavoro: NOME CF» (`per_conto_di`
  nella descrizione della sessione). Lavoro `{"elementi": "tutti", "solo_elenco": true}` (solo canale personale):
  elenco con le colonne visibili di ogni riga (`dati`), `note` (elenco forse diviso in pagine) e `ricognizione` dei
  comandi della finestra dell'immobile e della pagina della visura sul primo fabbricato (`xml`: true se c'è l'XML).
- API: `POST /visure/lavori/elenco_ente` (usa; solo se il codice fiscale di `per_conto_di` è quello del Profilo
  dell'ente o di `PATRIMONIO_CF_ENTE`); a lavoro completato il confronto (`common/patrimonio/elenco_ente.py`: abbinati,
  da abbinare con proposta di sede per stessa particella o indirizzo simile, solo in AURA) va in
  `visure/_elenco_ente/elenco_ente_<data>_<lavoro>.json` e `.csv`; `GET /visure/elenco_ente` (mostra) dà l'ultimo.
  Verso l'app `per_conto_di` è solo `{nome, ente}`, mai il codice fiscale.
- App: Visure → Scarica, pannello «Elenco degli immobili dell'ente» (con la Consultazione personale), barra della
  sessione con «per conto di …».
- 21/12 (sera), indicazioni dell'utente con l'esempio di 11 «Visure attuali sintetiche per soggetto» (una per
  denominazione × provincia, unite in un PDF): l'ente ha più denominazioni con lo stesso codice fiscale, ognuna con più
  province (anche ripetute): AURA percorre tutto l'albero (fatto per l'elenco e per la ricerca dell'immobile). Da
  verificare sul portale (ricognizione con Chrome): visura per soggetto dalla vista province, vista comuni per le mappe,
  area «Documenti richiesti» (le visure non si scaricano subito: quante ne accetta e per quanto tempo), contenuto degli
  XML (superfici di piani e corpi di fabbrica?). Alla fine dello scarico: dati aggiornati nel database, elenco delle
  modifiche da validare e un PDF unico con tutte le visure (lettore in `common/patrimonio/visura_soggetto.py`).
- 21/12 sera, ricognizione sul portale vero (agente con Chrome, accesso dell'utente; report fuori dal repository): 5
  denominazioni con un pulsante «Ricerca» ciascuna (`add_omonimoSel("id~0~den~sede~CF")`), 9 coppie denominazione ×
  provincia, 826 righe (423 F, 403 T); province con colonne Comuni (ElencoComuni.do, solo verso gli immobili), Immobili,
  Visura per soggetto Analitica/Sintetica (pronta in 3-5 s); elenco immobili senza paginazione (`#elencImmobTot`), foglio
  «RA/46» = sezione/foglio, «Ispezione Ipotecaria» con la stessa funzione di «Seleziona»; mappe solo per i terreni dalla
  finestra dell'immobile, nell'Archivio richieste dopo ~45 s («Espletata»; ci sono anche «Non evadibile»); Archivio
  (ArchivioRichieste.do) con Apri/Cancella, nessun limite indicato, una settimana; nessun XML. Fatto: elenco con le visure
  per soggetto lette (`visura_soggetto.py`), PDF unico, differenze da validare.
- Prossimi passi: abbinamento confermato dall'operatore (scrittura nel Catasto di AURA), scarico per sede con questo
  accesso, scarichi periodici e differenze.

