# AURA intera in locale, per provare il BIM come un utente

Avvia insieme API, worker del BIM, servizio Node, app Flutter compilata e un proxy che fa le parti di nginx (indirizzi, CSP, limite di 25 MB per richiesta).
Dati, sedi e utenti sono inventati; nessuna rete verso l'esterno.

**Serve:** MySQL 8 con utente senza password (o `PROVA_DB_*`), Python con le dipendenze di `api` e `worker`, Node 22, `npm run build` in `bim/`, e
`flutter build web --release --no-web-resources-cdn --no-wasm-dry-run` in `frontend/src`.

    ./avvia.sh          avvia o riavvia (database e archivio restano) → http://localhost:8500
    ./avvia.sh nuovo    ricomincia da vuoto, con tutte le migrazioni
    ./avvia.sh ferma    ferma solo ciò che ha avviato

| Variabile | Se manca |
|---|---|
| `PROVA_PORTA` | 8500 (usa anche le tre porte dopo) |
| `PROVA_CARTELLA` | `/tmp/aura_insieme` (registri `*.log`, archivio) |
| `PROVA_DB`, `PROVA_DB_UTENTE`, `PROVA_DB_HOST`, `PROVA_DB_PORTA` | `aura_insieme`, `root`, `127.0.0.1`, `33306` |
| `PYTHON` | `python` |

**Utenti** (la password di prova è in `dati.py`): `admin`; `tecnico` e `collega` con «Usa» sul BIM; `lettore` con «Mostra».

**File:** `dati.py` ente, sedi, gruppi e utenti · `worker_bim.py` solo i cicli del BIM · `modello_finto.mjs` risponde alla Chat AI al posto del modello ·
`proxy.mjs` · `pagina.mjs` aiuti per Puppeteer: `entra`, `premi`, `scrivi`, `testi`, `foto` trovano i comandi dell'app dall'albero di accessibilità.

I modelli da caricare sono in `../modelli` (`impianti_v2.ifc` è la versione corretta di `impianti.ifc`: due tubi non toccano più i muri).
