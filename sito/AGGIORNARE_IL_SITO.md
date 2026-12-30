# Aggiornare il sito di AURA

**Regola: ogni modifica di AURA aggiorna anche il sito** (https://aura.statocritico.it), nello stesso
commit o nella stessa richiesta di modifica. Una funzione nuova, un pulsante rinominato, una variabile
del `.env` in più o un indirizzo esterno cambiato non sono finiti finché il sito non li descrive.

Il sito presenta la **versione generale** di AURA: niente riferimenti a un ente reale, ai suoi server,
persone, contratti o codici; dati degli screenshot sempre fittizi («Azienda USL di Esempio»).
Formati dei file: [`_build/FORMATI.md`](_build/FORMATI.md). Specifica: [`_build/SPEC.md`](_build/SPEC.md).

## Se cambi X → aggiorna Y

| Se cambi… | Aggiorna… |
|---|---|
| Voci, schede o sotto-schede del menu (`frontend/src/lib/stato/voci_menu.dart`, pagine `ui/*`) | `_build/dati/menu.json` e la pagina della Guida `_build/pagine/guida/<voce>.html` (un'ancora per scheda e sotto-scheda); il mockup (`_build/mockup/`) |
| Etichette di pulsanti, campi, colonne, suggerimenti (`ui/guida.dart`) | Guida, Manuale e caroselli che le citano (cerca il vecchio testo in `_build/`); il mockup |
| Una funzione nuova o cambiata | Guida della voce; il flusso del Manuale (`_build/pagine/manuale/`) e i ruoli di «AURA per…» (`_build/pagine/per/`, caroselli `per-*`) che la usano; `_build/pagine/novita.html`; se cambia l'avvio, i caroselli `avvio-*` |
| Una funzione «in arrivo» che diventa disponibile | Togli `in_arrivo` da `menu.json` e `<span class="in-arrivo">` dalle pagine; Novità |
| Procedure guidate e linguaggio macro (`common/macro/procedure/*.aura`, `common/macro/pagine/*.yaml`, `common/macro/guida.md`) | Niente a mano: `genera.py` rilegge i file e riscrive `procedure.html`, la guida del linguaggio in `macro.html` e il riquadro «Procedure guidate» in fondo a ogni voce della Guida. A mano solo l'uso (`_build/pagine/macro.html`) e la scheda Strumenti → Macro |
| L'assistente, i modelli, il RAG, la riservatezza, i server MCP | `_build/pagine/assistente-ai.html` (e lo schema `assets/img/assistente-ai/schema.svg` se cambia il percorso) |
| `.env.example`, `deploy/docker/.env.example`, `docker-compose.yml`, `deploy/` | `_build/pagine/installazione.html` (tabelle delle variabili per tema, profili, comandi); requisiti e `assets/img/installazione/architettura.svg` se cambiano servizi o limiti di memoria; «AURA per i servizi IT» |
| Porte, domini in uscita, certificati, Keycloak, Active Directory | Installazione (sezioni Rete e Keycloak e Active Directory) e `_build/pagine/per/servizi-it.html` |
| Indirizzi di piattaforme esterne (grep di `https://` nel codice), crediti (`ui/crediti.dart`) | `_build/dati/link.json` (con la data `verificato` dopo il controllo dell'indirizzo) |
| `CHANGELOG.md` | `_build/pagine/novita.html`: le voci in linguaggio utente, raggruppate per mese, senza dettagli interni |
| L'interfaccia (aspetto, schede, dialoghi) | Il mockup `_build/mockup/` e le scene `_build/scene/*.json`; poi gli screenshot |
| Qualsiasi contenuto di Guida, Manuale, Avvio rapido o «AURA per…» | I deck di Formazione (vedi sotto) |
| Strumenti del server MCP di AURA (`api/src/strumenti_mcp.py`) | Niente a mano: nomi, titoli, descrizioni, parametri e permessi si leggono dal codice. Le descrizioni del codice devono restare generiche (nessun ente reale): `genera.py` dà errore se `AURA_PER_AGENTI.md` contiene riferimenti non ammessi |
| Regole di dominio, assistente, installazione, limiti, glossario | Il testo fisso corrispondente in `_build/pagine/agenti/NN_*.md` (file per gli assistenti AI, vedi sotto) |

## Comandi

Dalla radice del repository:

```bash
# rigenera le pagine e rifotografa solo le scene cambiate (o tutte, se è cambiato il mockup)
python3 sito/_build/genera.py && python3 sito/_build/screenshot.py --cambiate

# durante il lavoro: tollera immagini e ancore mancanti (solo avvisi)
python3 sito/_build/genera.py --bozza

# una sola scena, o le scene di un file
python3 sito/_build/screenshot.py --id contratto-ordini-di-lavoro
python3 sito/_build/screenshot.py --file scene/avvio.json

# deck PDF della pagina Formazione (sito/formazione/*.pdf)
python3 sito/_build/genera_deck.py

# anteprima locale
python3 -m http.server -d sito 8000     # http://localhost:8000/
```

Prima del commit `python3 sito/_build/genera.py` (senza `--bozza`) non deve dare errori: ogni link,
ancora e immagine deve esistere. Le pagine HTML in `sito/` sono generate: si modificano i file in
`sito/_build/`, mai le pagine. La pubblicazione è automatica al `git push` ([PUBBLICAZIONE.md](PUBBLICAZIONE.md)).

## Formazione

I deck in PDF della pagina Formazione (guide di riferimento per voce del menu, guide all'uso per flussi
del Manuale, Avvio rapido e ruoli) si **rigenerano** con `python3 sito/_build/genera_deck.py` ogni
volta che cambiano Guida, Manuale, caroselli o screenshot: sono costruiti dagli stessi dati del sito.

## File per gli assistenti AI (AURA_PER_AGENTI.md, llms.txt)

`sito/AURA_PER_AGENTI.md` (scaricabile dalla pagina «Per gli LLM») e `sito/llms.txt` **si rigenerano da
soli** con `python3 sito/_build/genera.py` (script `_build/genera_agenti.py`). Si aggiornano da soli:

- l'elenco completo di voci, schede, sotto-schede, permessi, comandi e ancore (da `menu.json`);
- la mappa del sito e l'indice di `llms.txt` (titoli, descrizioni e ancore delle pagine generate);
- gli strumenti del server MCP (nomi, titoli, descrizioni, parametri, permessi letti da `api/src/strumenti_mcp.py`), le
  fasi 00-99 (da `common/fasi_contratti.py`), i limiti MCP (da `common/config.py`), la data delle ultime
  novità (da `CHANGELOG.md`) e la data del file (ultima modifica delle fonti).

**A mano** si aggiornano solo i testi fissi in `_build/pagine/agenti/`: `00_testa.md` (intestazione),
`NN_*.md` (una sezione ciascuno, numerata nell'ordine dei nomi; cominciano con `## Titolo`; collegamenti
interni con `@/percorso#ancora`, controllati come nelle pagine) e `llms.txt` (modello). Vanno toccati quando cambiano le regole
di dominio (codici, OdL, RUP e assistenti, visure), l'assistente e la riservatezza, l'installazione, i limiti o
il glossario. Il generatore dà errore per ancore inesistenti, segnaposti sconosciuti, strumenti MCP non
leggibili dal codice e riferimenti a un ente reale.

## Controlli prima di chiudere

- Nessun riferimento all'ente reale, a server interni o a dati personali veri (`grep -ri` dei nomi interni in `sito/_build/`).
- Nomi di pulsanti e schede identici a quelli dell'app.
- Le pagine cambiate guardate a 1280 e a 375 px di larghezza.
