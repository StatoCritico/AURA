# Aggiornamento del 20/12/2026 – Assistente specialistico: fonti citate come pulsanti, avviso senza fonti ufficiali – istruzioni passo per passo

**Cosa contiene**
- **Pulsanti delle fonti** nelle risposte dell'assistente specialistico: ogni etichetta scritta nella risposta
  ([N1] norma, [D1] documento, [R1] RAG, [W1] web) diventa un pulsante, come le citazioni dei documenti:
  **verde** = fonte tra quelle ricevute (clic: estremi e inizio del passaggio ricevuto), **rosso** = etichetta che
  non era tra le fonti ricevute (fonte forse inventata).
- **Avviso senza fonti ufficiali**: se per la domanda non si trova nessun passaggio di norme o documenti ufficiali,
  sotto la risposta compare in rosso «Per questa domanda non è stato trovato nessun passaggio delle fonti
  ufficiali: le norme eventualmente citate nella risposta non sono verificate sulle fonti.» (è il caso della domanda
  sull'APE del 19/12: il modello aveva citato norme a memoria, senza nessun avviso).
- Istruzioni della notte (`2026-12-18_mikeoss.md`): passo B.6 corretto (compaiono anche 0107-0109).
- **Controllo dei segreti** su GitHub: dai commit di visure, SearXNG e sito (19-20/12) il controllo «Segreti» segnalava
  14 falsi allarmi (valori finti dei test, segnaposto predefinito di SearXNG, un commento, la cache del sito): ora
  sono eccezioni motivate in `.gitleaks.toml` e il controllo torna verde. Nessuna chiave vera è stata pubblicata.

Nessuna migrazione, nessun cambio al file `.env`. Cambiano le immagini di **frontend** e **api**.

**Come arriva:** patch `AURA_specialistico_fonti_2012.patch`, **un commit** sopra **4329229** (v1 di GitHub: ricerca web con
SearXNG, sopra l'archivio della normativa e il giro con il battito del 20/12).

**Prima di cominciare:** su datitec deve funzionare **4329229** (SearXNG installato: tutti `Up`, `/api/v1/ready`
= `200`). Se non è ancora installato, completa prima `2026-12-20_normativa_rag_searxng.md`.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – Sul PC

Tutti i passi in **PowerShell**, nella cartella `pj\AURA`.

**A.1 Salva il file** `AURA_specialistico_fonti_2012.patch` dalla chat nella cartella **Download**.

**A.2 Entra nella cartella del progetto**
```powershell
cd $env:USERPROFILE\Documents\claude\pj\AURA
```

**A.3 Vai su v1 e aggiorna**
```powershell
git switch v1
```
```powershell
git pull
```
- **Esito giusto:** `Already on 'v1'` (o `Switched to branch 'v1'`) e poi `Already up to date.`

**A.4 Controlla il punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** inizia con `4329229 Ricerca web gratuita con SearXNG`.
- **Se va male:** un altro codice: fermati e mandamelo.

**A.5 Applica la patch**
```powershell
git am -3 --whitespace=nowarn "$env:USERPROFILE\Downloads\AURA_specialistico_fonti_2012.patch"
```
- **Esito giusto:** `Applying: Assistente specialistico: fonti citate come pulsanti …`.
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.6 Pubblica**
```powershell
git push origin v1
```
- **Esito giusto:** `4329229..xxxxxxx  v1 -> v1`. **Mandami il codice `xxxxxxx`.** Su GitHub, scheda **Actions**, il
  controllo **«Segreti»** di questo push deve essere verde.

---

## Parte B – Su datitec

Tutti i passi in **SSH su datitec**, nella cartella `/srv/aura`.

**B.1** `cd /srv/aura` → nessun messaggio.

**B.2** `sudo git pull` → elenco dei file cambiati e `Fast-forward`.

**B.3** `sudo git log --oneline -2` → in alto `… Assistente specialistico: fonti citate …`, sotto `4329229 …`.

**B.4 Ricostruisci frontend e api** (alcuni minuti)
```bash
sudo docker compose build frontend api
```
- **Esito giusto:** `Built` per i due servizi, senza `ERROR`.

**B.5** `sudo docker compose up -d` → `Recreated` / `Started` per frontend e api.

**B.6 Aspetta un minuto, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` (api con `(healthy)`) e `200`.
- **Se va male:** torna indietro con `sudo git checkout 4329229`, `sudo docker compose build frontend api`,
  `sudo docker compose up -d`, e mandami `sudo docker compose logs --tail 80 api`.

---

## Parte C – Prove nel browser (Ctrl+F5)

**C.1 Testi delle fonti dello specialistico**
- **Dove:** **Archivi → Argomenti → Aggiornamento e distribuzione** → **Aggiorna ora** (è il giro dell'assistente
  specialistico; quello di **Archivi → Aggiornamenti → Fonti → Normattiva** è un'altra cosa: aggiorna solo gli
  articoli della Libreria normativa già scaricati, vedi la nota in fondo).
- **Esito giusto:** il giro parte; la prima volta è lungo (scarica i testi di tutte le norme degli elenchi). A fine
  giro la scheda dice quante fonti sono state scaricate o aggiornate.
- **Mandami:** l'esito del giro (righe di riepilogo e eventuali errori).

**C.2 Domanda con le fonti** (dopo C.1)
- **Dove:** Atti → Assistente → **Energia**, domanda «Quali obblighi ci sono per l'attestato di prestazione energetica?».
- **Esito giusto:** nel testo della risposta le etichette ([N1], [N2]…) sono **pulsanti verdi** con gli estremi;
  clic su uno: «Citata come [N…]», «Fonte tra quelle ricevute dall'assistente» e l'inizio del passaggio.
- **Se** la risposta dice ancora che non ha trovato passaggi: sotto deve comparire in rosso l'avviso «Per questa
  domanda non è stato trovato nessun passaggio delle fonti ufficiali…». Mandamelo insieme all'esito di C.1.

---

## Nota – «Aggiorna ora» di Archivi → Aggiornamenti → Normattiva

È il servizio `normattiva-sync` della **Libreria normativa**: chiede a Normattiva gli atti **modificati dall'ultima
esecuzione** e riscarica solo gli **articoli già presenti nella libreria** (482 monitorati) che appartengono a quegli
atti. Per questo dura pochi secondi e di solito trova 0 o 1 atti modificati: è il comportamento previsto, non un
controllo mancato. Il riscaricamento completo dei testi delle norme dell'assistente specialistico è il giro di C.1.

## Nota – Server MCP che danno errore (facoltativo, quando vuoi)

- **Normattiva (normattiva-mcp)** – «Temporary failure in name resolution»: il contenitore non è acceso.
  Su datitec: `sudo docker compose --profile mcp up -d mcp-normattiva-adellorto`, poi
  `sudo docker compose --profile mcp ps mcp-normattiva-adellorto --format '{{.Name}} {{.Status}}'` → `Up`; in
  AURA **Prova connessione**. In alternativa scrivi nell'indirizzo il servizio pubblico dell'autore
  (`https://normattiva-mcp.adellorto.com/api/mcp`) e scegli **Esterno**.
- **AURA (questo server)** – «HTTP 401»: serve una chiave personale. Dal menu utente (in basso a sinistra) →
  **Chiavi per strumenti MCP** → crea una chiave, copiala e incollala nel campo **Chiave API** di AURA (questo
  server) con intestazione `Authorization`; **Salva** e **Prova connessione**. Non mandarmi la chiave.
- **Contratti pubblici (ANAC)** – mandami il messaggio d'errore che compare con **Prova connessione**.
- Dopo una prova riuscita, **Aggiorna elenco** nella sezione Strumenti mostra gli strumenti con «lettura» o
  «scrittura».
