# S5 – Scansione dei segreti (ramo mikeoss/segreti, 11/12/2026)

Proposta S5 della relazione «Funzioni di MikeOSS utili ad AURA – rev. 2», con tutti i livelli
(decisione dell'utente dell'11/12): GitHub Actions, PC prima del commit, scansione della
cronologia già pubblicata, `SECURITY.md` e `.gitignore`. Ispirata a MikeOSS (`.gitleaks.toml`,
`.github/workflows/gitleaks.yml`, `SECURITY.md`); nessuna parte sostanziale di codice copiata
(sono ripresi l'approccio – binario ufficiale fissato e verificato, eccezioni per valore e non per
file – e la versione 8.30.1 con la sua impronta). Nessuna migrazione, nessun file condiviso
dell'applicazione toccato.

Il repository di AURA è pubblico: tutto ciò che entra in un commit (contenuto, nomi dei file,
messaggio, autore) resta leggibile anche dopo la cancellazione. Due categorie da proteggere:

- **segreti**: password, chiavi API, chiavi di cifratura, codici dei webhook;
- **nomi interni**: nomi dell'infrastruttura dell'azienda (domini, server, gruppi, cartelle di
  rete) che non sono segreti in senso stretto ma non vanno pubblicati. La loro lista **non può
  stare nel repository** (sarebbe essa stessa una pubblicazione): sta in un segreto di GitHub e in
  un file privato sul PC.

## File

| File | Cosa |
|---|---|
| `.gitleaks.toml` | regole predefinite di gitleaks + regole di AURA + eccezioni motivate (nessun nome interno) |
| `.github/workflows/segreti.yml` | GitHub Actions: lavori `segreti` e `nomi-interni` |
| `deploy/sviluppo/hooks/pre-commit` | PC: gitleaks sulle modifiche in stage, nomi interni nel contenuto e nei nomi dei file |
| `deploy/sviluppo/hooks/commit-msg` | PC: segreti e nomi interni nel messaggio del commit |
| `deploy/sviluppo/hooks/nomi_interni.sh` | genera al volo la configurazione di gitleaks dalla lista privata (usato da Actions e dall'hook) |
| `deploy/sviluppo/LEGGIMI_segreti.md` | istruzioni passo per passo per l'utente (Windows, hook, segreto di GitHub) |
| `.gitattributes` | fine riga LF per gli hook e gli script `.sh` (con CRLF la bash di Git for Windows non li esegue) |
| `SECURITY.md` | come segnalare una vulnerabilità |
| `.gitignore` | regole più severe per file di ambiente, chiavi, copie dei database, dati locali |

## I livelli

### 1. GitHub Actions (`segreti.yml`)

- Gira a **ogni push e ogni pull request di qualunque ramo** (e a mano con *Run workflow*), separato
  da `ci.yml` (non toccato).
- Scarica il **binario ufficiale** di gitleaks 8.30.1 e ne verifica l'**impronta SHA-256** prima di
  eseguirlo; `actions/checkout` è fissata per SHA (v7.0.1). Non si usa `gitleaks/gitleaks-action`,
  che per i repository di un'organizzazione chiede una licenza a pagamento.
- `fetch-depth: 0`: si legge tutta la cronologia del ramo, non solo l'ultimo commit.
- Lavoro **segreti**: `.gitleaks.toml`. Le eccezioni valgono solo se scritte in `.gitleaks.toml`:
  i commenti in linea `gitleaks:allow` e i file `.gitleaksignore` sono ignorati
  (`--ignore-gitleaks-allow`, `-i` verso una cartella vuota), così ogni eccezione passa da una
  modifica visibile e motivata.
- Lavoro **nomi-interni**: legge il segreto `AURA_NOMI_INTERNI` (una espressione regolare per
  riga), genera la configurazione con `nomi_interni.sh` (regole `nome-interno-1`, `-2`…, descrizione
  generica) e controlla con gitleaks il contenuto della cronologia, poi a parte nomi dei file,
  messaggi e autori dei commit (gitleaks non li legge). Se il segreto manca (o non è disponibile,
  come nelle pull request dai fork) il controllo è **saltato con un avviso** nel riepilogo, senza
  far fallire l'esecuzione; il lavoro dei segreti è indipendente.
- **I log delle Actions di un repository pubblico sono pubblici**: tutti i risultati sono mascherati
  (`--redact`); il riepilogo mostra regola, file, riga e commit; per i nomi interni non si stampa il
  nome di un file che contiene un nome interno, e per nomi dei file, messaggi e autori solo i
  numeri e i commit. La lista e la configurazione generata si cancellano a fine passo.

### 2. PC prima del commit (hook)

- Attivazione una volta per clone: `git config core.hooksPath deploy/sviluppo/hooks`
  (gli hook sono versionati e si aggiornano con `git pull`).
- `pre-commit`: `gitleaks git --staged` con `.gitleaks.toml` (solo ciò che sta per entrare nel
  commit); con la lista privata dei nomi interni anche la seconda passata e il controllo dei nomi dei
  file in stage. `commit-msg`: `gitleaks stdin` e lista dei nomi sul messaggio.
- Se gitleaks **non è installato** il commit **non** è bloccato: compare un avviso chiaro (il
  controllo di GitHub resta). Se `AURA_NOMI_INTERNI_FILE` indica un file illeggibile: avviso e
  controllo dei nomi saltato.
- Lista privata: `.git/aura_nomi_interni.txt` del clone (mai versionata, perché sta dentro `.git`)
  oppure il file indicato da `AURA_NOMI_INTERNI_FILE`. File scritti su Windows (CRLF) accettati.
- Funziona con la bash di Git for Windows (percorsi convertiti con `cygpath -m` per `gitleaks.exe`),
  Linux e macOS. `git commit --no-verify` salta gli hook ma non il controllo di GitHub.

### 3. Scansione della cronologia già pubblicata

Fatta l'11/12/2026 su tutti i rami pubblicati (copia `--mirror` del repository) e sul clone locale
con i rami non ancora pubblicati, con le regole del repository e con quelle dei nomi interni, più
nomi dei file, messaggi e autori. **Il rapporto con i ritrovamenti NON sta nel repository**
(è stato consegnato al coordinatore fuori dal repository). In sintesi: nessun segreto vero e nessun
nome interno; i soli ritrovamenti erano valori finti, ora nelle eccezioni motivate.

Per ripeterla (Linux o bash di Git, con gitleaks installato):

```bash
git clone --mirror https://github.com/StatoCritico/AURA.git /tmp/aura_mirror
cd /tmp/aura_mirror
gitleaks git --redact -c <clone>/.gitleaks.toml --log-opts=--all .
bash <clone>/deploy/sviluppo/hooks/nomi_interni.sh <lista privata> /tmp/nomi.toml
gitleaks git --redact -c /tmp/nomi.toml --log-opts=--all .
rm /tmp/nomi.toml
```

### 4. `SECURITY.md` e `.gitignore`

- `SECURITY.md`: segnalazioni solo private (segnalazione privata di GitHub o posta elettronica,
  indirizzo `<indirizzo da definire>` da scegliere), versioni supportate = ramo `v1`, tempi
  indicativi, cosa fare con un segreto pubblicato per errore.
- `.gitignore`: `.env.*` e `*.env` (tranne `.env.example` e `*.env.example`; gli `env.<server>.esempio`
  non sono toccati), chiavi e certificati (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`…), lista dei
  nomi interni e configurazioni generate, copie dei database (`*.sql.gz`, `*.dump`, `dump*.sql`,
  `*.sqlite`, `*.db`…) e cartelle di dati locali (`/dati/`, `/esportazioni/`, `/backup/`…). Le
  migrazioni `.sql` versionate (`deploy/k8s/sql/`, `deploy/datitec/`) restano incluse: verificato con
  `git ls-files -ci --exclude-standard` (nessun file versionato escluso).

## Regole di AURA in `.gitleaks.toml`

| Regola | Cosa trova |
|---|---|
| `aura-variabile-segreta` | `NOME=valore` / `NOME: valore` per variabili in maiuscolo che finiscono con PASSWORD, SECRET, SEGRETO, API_KEY, CHIAVE_CIFRATURA, MCP_CHIAVE (JWT_SECRET, CHIAVE_CIFRATURA, LLM_API_KEY, ANTHROPIC_API_KEY, EMBEDDING_API_KEY, MYSQL_PASSWORD, SISTER_PASSWORD…); valore di almeno 8 caratteri con entropia ≥ 3, esclusi i riferimenti (`${…}`, `<…>`, `{{…}}`) |
| `aura-url-con-password` | password dentro `mysql://`, `mysql+aiomysql://`, `mariadb://`, `postgres://`, `amqp://`, `redis://` (DATABASE_URL, NOCOBASE_DATABASE_URL, RABBITMQ_URL) |
| `aura-zornade` | chiavi Zornade `zrn_` + almeno 16 caratteri |
| `aura-webhook-bitrix24` | codice dei webhook in entrata `https://<portale>/rest/<id>/<codice>/` |
| `aura-chiave-mcp` | chiavi personali MCP di AURA `aura_mcp_` + 43 caratteri (`common/mcp_server/chiavi.py`; accettate da 30 caratteri) |

Le chiavi Anthropic, OpenAI, Google, le chiavi private PEM, i JWT e gli altri formati noti sono
coperti dalle regole predefinite di gitleaks. Prova delle regole: un file con valori casuali nei
formati sopra viene segnalato riga per riga, i riferimenti `${JWT_SECRET}` e i segnaposti no.

## Falsi positivi

Principio (da MikeOSS): si ammette un **valore esatto**, con espressione ancorata `^…$` confrontata
con il segreto trovato, **mai un file o una cartella**. Un segreto vero aggiunto in un file di test
o in un `.env.example` viene così segnalato lo stesso. Le eccezioni attuali (tutte verificate una
per una nella scansione dell'11/12) sono raggruppate e commentate in `.gitleaks.toml`:

- segnaposti degli esempi e della configurazione di sviluppo (`sviluppo-locale-non-usare-in-produzione`,
  `CAMBIAMI`, `password`, `PASSWORD`, `SEGRETO_MYSQL_AURA`, `guest`);
- valori finti dei test Python (password degli utenti di prova, chiavi di cifratura di prova,
  RabbitMQ `nessuno`, webhook Bitrix24 finti);
- segnaposti di `vendor/visura-api`;
- un falso positivo della regola generica nel `Caddyfile` (indirizzo interno dell'API).

Per aggiungerne una:

1. verificare che il valore sia davvero finto (test, esempio, documentazione) e non sia mai stato
   usato in un'installazione;
2. aggiungere in `.gitleaks.toml` una voce `^valore$` con il commento: file in cui si trova e perché
   è finto;
3. far rivedere la modifica come ogni altra (il diff di `.gitleaks.toml` è il registro delle
   eccezioni).

Nei test nuovi conviene usare valori evidentemente finti e corti (sotto gli 8 caratteri o con
`prova` nel nome) o costruiti a tempo di esecuzione, per non dover aggiungere eccezioni.

## Quando scatta un allarme

| Chi | Cosa |
|---|---|
| chi fa il commit (hook sul PC) | togliere il valore dal file (`git restore --staged <file>`), spostarlo in `.env` o nelle variabili d'ambiente / Secret di Kubernetes; se finto, eccezione motivata |
| chi ha fatto il push (Actions rosso) | aprire il riepilogo dell'esecuzione: regola, file, riga, commit. Se il commit **non è ancora pubblicato altrove** (ramo personale): correggere e riscrivere il proprio ramo prima di unirlo. Se è già nel repository pubblico: avvisare subito l'amministratore del repository |
| amministratore del repository | 1) **cambiare subito** la password o la chiave nel servizio (LLM, Zornade, Bitrix24, MySQL, SISTER…): dal momento del push va considerata compromessa; 2) togliere il valore dai file attuali; 3) decidere sulla pulizia della cronologia (sotto); 4) controllare nei registri del servizio usi sospetti |
| nome interno | sostituirlo con un nome generico nei file attuali; la pulizia della cronologia è da valutare (il danno è minore di un segreto, il costo della riscrittura uguale) |

**Pulizia della cronologia** (solo l'amministratore, d'accordo con tutti): `git filter-repo
--replace-text` su un clone `--mirror`, poi push forzato di tutti i rami e avviso a chi ha cloni o
rami aperti (devono ripartire da un clone nuovo). Rischi: i commit cambiano identificativo, i rami
aperti degli altri non si uniscono più senza ricostruirli, le copie già fatte (fork, cloni, cache)
conservano il valore. Per questo il primo passo resta **sempre** cambiare il segreto; la riscrittura
è un complemento, non una soluzione. Dopo la riscrittura chiedere al supporto di GitHub di eliminare
le viste in cache dei commit vecchi, se il valore era grave.

## Cosa deve fare l'utente

Istruzioni passo per passo in `deploy/sviluppo/LEGGIMI_segreti.md`:

1. installare gitleaks sul PC (winget o rilascio con verifica dell'impronta);
2. attivare gli hook nel clone (`git config core.hooksPath deploy/sviluppo/hooks`);
3. mettere la lista dei nomi interni in `.git/aura_nomi_interni.txt` del clone;
4. creare il segreto `AURA_NOMI_INTERNI` in GitHub (Settings → Secrets and variables → Actions);
5. attivare la segnalazione privata delle vulnerabilità e scegliere l'indirizzo per `SECURITY.md`.

## Test eseguiti

- gitleaks 8.30.1 (impronta verificata) con `.gitleaks.toml` sul ramo (`gitleaks dir` e `gitleaks git`):
  nessun ritrovamento dopo le eccezioni; file con valori casuali nei formati di AURA: 8 righe su 8
  segnalate, riferimenti e segnaposti no.
- Passi del flusso eseguiti in locale con `bash -eo pipefail` come in GitHub Actions: senza segreto
  (avviso e uscita 0), con la lista (nessun ritrovamento), con un commit di prova contenente una
  chiave finta, un nome interno nel contenuto e uno nel nome di un file (lavori falliti, riepilogo
  mascherato). Sintassi YAML verificata.
- Hook in un clone temporaneo: senza gitleaks (avviso, commit passa); file pulito (passa); chiave
  finta (bloccato); chiave nel messaggio (bloccato); nome interno nel contenuto, nel nome del file e
  nel messaggio (bloccato); lista con fine riga CRLF; `AURA_NOMI_INTERNI_FILE` valido e non leggibile.
- Non provati: l'esecuzione reale su GitHub (serve il push) e la bash di Git for Windows (provata
  la stessa bash su Linux; i percorsi per `gitleaks.exe` passano da `cygpath -m`).

## Domande aperte

1. Indirizzo di posta per le segnalazioni di sicurezza (`SECURITY.md`).
2. Rendere il controllo `Segreti` obbligatorio per l'unione in `v1` (regola di protezione del ramo
   in Settings → Branches)? Consigliato, dopo una prima esecuzione verde.
3. Aggiornamento di gitleaks: chi controlla i nuovi rilasci (stesso giro degli aggiornamenti delle
   dipendenze)?
