# Istruzioni comuni agli agenti dei contenuti (fase 2)

Leggi prima, per intero: `sito/_build/SPEC.md` (vincolante), `sito/_build/FORMATI.md` (formati di pagine,
caroselli, figure, ancore), `sito/_build/mockup/LEGGIMI.md` (hash, stati, selettori `data-ui`, formato scene),
`sito/_build/dati/funzioni.md` (schede tecniche con le fonti), `sito/_build/dati/note_progetto.md`,
`sito/_build/dati/menu.json`. Codice in `/home/claude/aura`. Esempi di scene in `sito/_build/scene/esempio.json`.

Regole:
- Scrivi SOLO i file della tua area (elencati nel tuo compito): corpi in `_build/pagine/...`, caroselli in
  `_build/dati/caroselli/<tuoi>.json`, scene in `_build/scene/<tua-area>.json`, immagini in
  `assets/img/<tua-area>/`. Non modificare genera.py, style.css, main.js (se serve una modifica, scrivila
  nel riepilogo finale). Il mockup è condiviso: usa gli stati esistenti; se manca uno stato indispensabile
  puoi aggiungerlo con modifiche piccole e mirate (rileggi il file subito prima di modificarlo, non
  riformattare, non rompere gli stati esistenti) e annotalo nel riepilogo.
- Screenshot in abbondanza: ogni passo operativo con uno spezzone di schermo (ritaglio sul punto
  dell'operazione + `evidenzia` sul controllo da usare). Scegli viewport 1440 per Archivi e Amministrazione.
  Controlla che non restino suggerimenti (tooltip) aperti per caso sopra altri controlli, salvo che siano il
  soggetto della scena. Guarda le tue immagini (Read) e rifai quelle confuse. `alt` sempre descrittivo.
- Fotografa con `python3 sito/_build/screenshot.py --file sito/_build/scene/<tua-area>.json` (lanciato da
  `/home/claude/aura`), poi `python3 sito/_build/genera.py --bozza` e verifica che le tue pagine non abbiano
  avvisi; guarda le tue pagine con Playwright a 1280 e 375 px.
- Contenuti: versione generale (nessun riferimento al primo ente che usa AURA, a Bitrix24 come prodotto dell'ente,
  a datitec); nomi di pulsanti e schede ESATTI come nel mockup/codice; frasi brevi; italiano corretto.
  Il progetto è work in progress: se una funzione è incerta, descrivi solo ciò che è sicuro.
- Riepilogo finale breve: file scritti, numero di scene, modifiche al mockup, dubbi.
