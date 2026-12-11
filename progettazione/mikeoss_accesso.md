# AURA – S1 secondo fattore TOTP per gli amministratori (ramo `mikeoss/accesso`)

Proposta S1 della relazione «Funzioni di MikeOSS utili ad AURA – rev. 2», con le decisioni
dell'utente dell'11/12/2026: **secondo fattore obbligatorio per gli utenti amministratori;
nessun secondo fattore per tutti gli altri** (in azienda le applicazioni usano solo utente e
password; il doppio fattore c'è solo sulla VPN). Idea ripresa da MikeOSS
(`backend/src/modules/user/user.mfa.ts`, `frontend/src/app/verify-mfa/`), riscritta in Python
e Dart (nessuna parte di codice copiata).

## Chi è «amministratore»

L'utente con il ruolo interno **ADMIN**: quelli del gruppo Admin (i ruoli derivano dal gruppo e
si riallineano a ogni accesso, `common/gruppi.py`) e gli utenti senza gruppo che hanno già il
ruolo ADMIN (es. `admin` creato da `deploy/enti.py`). `common/secondo_fattore.amministratore()`.

## Come funziona

1. **Prima verifica** come oggi (password locale, Active Directory, ritorno da Keycloak). Per un
   amministratore l'API **non emette la sessione** ma un **token intermedio** di 5 minuti:
   cookie HttpOnly `aura_secondo_fattore`, SameSite=Strict, percorso
   `/api/v1/auth/secondo-fattore`, scopo `secondo_fattore`, legato a utente, ente e
   `token_version`, firmato con una chiave derivata da JWT_SECRET **diversa** da quella della
   sessione (non apre nessun'altra API, né come cookie né come Bearer). Il login con password
   risponde `{"secondo_fattore": {"richiesto": true, "attivazione": bool, ...}}` senza
   `utente`/`token`; il ritorno da Keycloak rimanda all'app con il solo cookie intermedio e
   l'app, all'avvio, lo scopre con `GET /auth/secondo-fattore/stato`.
2. **Attivazione obbligatoria** se l'amministratore non ce l'ha: codice QR (PNG, `segno`) e chiave
   in chiaro a gruppi di 4 per l'inserimento manuale, emittente «AURA – <nome ente>», account =
   nome utente; il segreto proposto resta lo stesso finché non è confermato (ricaricare la
   pagina non invalida il QR già inquadrato); con il primo codice giusto si attiva, si
   consegnano **10 codici di recupero** (una sola volta: «Copia», «Scarica .txt», casella «Ho
   salvato i codici» prima di entrare) e si entra.
3. **Verifica**: codice a 6 cifre (RFC 6238, SHA-1, 30 s, finestra **±1 passo**, codice dello
   stesso passo o più vecchio dell'ultimo usato **rifiutato**) oppure un codice di recupero
   (XXXX-XXXX-XXXX-XXXX, 80 bit, monouso; maiuscole/minuscole e trattini indifferenti). Con 3 o
   meno codici rimasti l'app lo segnala.
4. **Tentativi falliti**: ogni codice sbagliato è un `FALLITO` del login in `audit_log` (motivo
   `secondo_fattore`) e conta nel blocco già esistente (LOGIN_TENTATIVI in
   LOGIN_FINESTRA_MINUTI, anche per la password). Codice sbagliato = 422; token intermedio
   mancante/scaduto/revocato = 401 (l'app torna all'accesso).
5. **Sessione con il secondo fattore verificato**: il token di sessione porta `sf: true`;
   `deps.utente_corrente` rifiuta (401) la sessione di un amministratore senza `sf`. Così:
   le sessioni degli amministratori aperte prima dell'aggiornamento si chiudono; un utente che
   **diventa amministratore** (cambio di gruppo) deve rientrare e attivarlo subito, senza
   aspettare la scadenza della sessione; il cambio della password iniziale conserva `sf`.
6. Un utente che **smette di essere amministratore** non è più obbligato: entra con la sola
   password; il segreto resta finché un amministratore non lo azzera.
7. **Attivazione e azzeramento incrementano `token_version`** (sessioni aperte chiuse). La
   rigenerazione dei codici di recupero no.

## Gestione

- **Menu utente → «Secondo fattore»** (solo amministratori): attivo dal…, codici di recupero
  rimasti e data di generazione, ultimo uso; «Genera nuovi codici di recupero» (serve un codice
  dell'app; i vecchi non valgono più).
- **Amministrazione → Utenti**: icona «Azzera secondo fattore» sugli utenti che l'hanno
  attivato, con conferma; registro `SECONDO_FATTORE_AZZERATO` (con `audit`). Il proprio non si
  azzera da qui (409).
- **Riga di comando** (unico amministratore che ha perso telefono e codici):
  `python deploy/enti.py azzera-secondo-fattore CODICE_ENTE [UTENTE]` (predefinito `admin`);
  registra l'azzeramento in `audit_log` e chiude le sessioni.
- **Emergenza/sviluppo**: `SECONDO_FATTORE_AMMINISTRATORI=false` (predefinita `true`): gli
  amministratori entrano come prima; avviso nel log all'avvio. Senza `CHIAVE_CIFRATURA` il
  secondo fattore non si attiva (errore nel log all'avvio, 503 all'attivazione).

## Dati: migrazione 0103

`deploy/k8s/sql/0103_secondo_fattore.sql`: tabella nuova `secondo_fattore` (una riga per
utente, FK su `users` con ON DELETE CASCADE; `users` non cambia): `segreto_cifrato` (Fernet con
CHIAVE_CIFRATURA, `common/cifratura.py`), `attivato_il` (NULL = attivazione non confermata),
`ultimo_passo`, `codici_recupero` (JSON con le sole impronte SHA-256 dei codici non usati),
`codici_generati_il`, `ultimo_uso`, `created_at`. Collazione di `enti`, rieseguibile, fermo sul
database `nocobase`. Modello `SecondoFattore` in fondo a `common/models.py` (blocco «S1»).
Se CHIAVE_CIFRATURA cambia, i segreti non si leggono più: gli amministratori vanno azzerati.

## API (`api/src/routers/secondo_fattore.py`)

| Metodo e percorso | Con | Cosa |
|---|---|---|
| `GET /api/v1/auth/secondo-fattore/stato` | token intermedio (facoltativo) | `{richiesto, attivazione, username, modo}` |
| `POST /api/v1/auth/secondo-fattore/attivazione` | token intermedio | `{emittente, account, segreto, uri, qr_png}` |
| `POST /api/v1/auth/secondo-fattore/attivazione/conferma` `{codice}` | token intermedio | sessione + `codici_recupero`, `testo_codici` |
| `POST /api/v1/auth/secondo-fattore/verifica` `{codice}` | token intermedio | sessione (+ `codici_recupero_rimasti` se recupero) |
| `POST /api/v1/auth/secondo-fattore/annulla` | — | cancella il cookie intermedio |
| `GET /api/v1/auth/secondo-fattore` | sessione | il mio stato (`obbligatorio`, `attivo`, date, codici rimasti) |
| `POST /api/v1/auth/secondo-fattore/codici-recupero` `{codice}` | sessione | 10 nuovi codici |
| `GET /api/v1/amministrazione/secondo-fattore` | ADMIN | `{obbligatorio, utenti: {id: attivato_il}}` |
| `DELETE /api/v1/amministrazione/secondo-fattore/<id>` | ADMIN | azzeramento di un altro utente |

Registro (`audit_log`): `LOGIN` con `{modo, secondo_fattore: attivazione|codice|recupero}`,
`SECONDO_FATTORE_ATTIVATO`, `SECONDO_FATTORE_RECUPERO`, `SECONDO_FATTORE_CODICI`,
`SECONDO_FATTORE_AZZERATO`, `FALLITO` (motivo `secondo_fattore`).

## File

Nuovi: `common/secondo_fattore.py`, `api/src/auth/secondo_fattore.py`,
`api/src/routers/secondo_fattore.py`, `frontend/src/lib/ui/secondo_fattore.dart`, test.
Condivisi (modifiche a «ganci», poche righe): `common/models.py` (blocco S1 in fondo),
`common/config.py` (variabile), `api/src/auth/token.py` (claim `sf`), `api/src/deps.py`
(controllo in `utente_corrente`), `api/src/routers/auth.py` (due deviazioni prima della
sessione, `sf` conservato, logout), `api/src/main.py` (una riga e avvisi),
`api/requirements.txt` (`pyotp`, `segno`), `deploy/enti.py`, `docker-compose.yml`,
`.env.example`, `deploy/k8s/configmap.yaml`, `deploy/datitec/env.datitec.esempio`;
frontend `api_client.dart` (`login` restituisce la risposta intera), `auth_state.dart` (stato
`secondoFattore`, `entra`, `annullaSecondoFattore`), `main.dart` (un caso), `home_shell.dart`
(voce del menu), `admin/utenti.dart` (azione). I test API esistenti che entrano come admin
con la sola password passano `secondo_fattore_amministratori=False` (una riga per file).

## Test

- `common/tests/test_secondo_fattore.py` (10): vettori RFC 6238, finestra ±1, codice riusato o
  più vecchio, formato, cifratura, codici di recupero monouso, URI/emittente, PNG, ruolo ADMIN.
- `api/tests/test_secondo_fattore_api.py` (11): non amministratore come prima; amministratore
  locale → attivazione obbligatoria, codice giusto/sbagliato/riusato, finestra; codici di
  recupero monouso e rigenerati; token intermedio (Bearer, cookie di sessione, altro dominio,
  scaduto, annullato, sessione usata come intermedio); sessione senza `sf` rifiutata; funzione
  spenta; blocco dei tentativi (anche per la password); AD finto con cambio di gruppo,
  azzeramento da Amministrazione e ritorno in Visitatori; Keycloak finto; cambio della password
  iniziale; `enti.py azzera-secondo-fattore`.
- Frontend `test/secondo_fattore_test.dart` (4): verifica con errore e incolla, codice di
  recupero e accesso scaduto, attivazione con i codici di recupero, ripresa all'avvio.

## Istruzioni operative (per il file di aggiornamento)

1. Eseguire `0103_secondo_fattore.sql` sul database di AURA; aggiornare l'immagine dell'API
   (nuove dipendenze `pyotp`, `segno`). Verificare che CHIAVE_CIFRATURA sia impostata (all'avvio
   l'API scrive un errore se manca).
2. Dopo l'aggiornamento **le sessioni aperte degli amministratori si chiudono**. Al primo accesso
   ogni amministratore, dopo la password (o Keycloak), trova la pagina «Attiva il secondo
   fattore»: installa sul telefono un'app di autenticazione (Microsoft Authenticator, Google
   Authenticator, FreeOTP, Aegis…), inquadra il codice QR (o inserisce la chiave), scrive il
   codice a 6 cifre, **salva i 10 codici di recupero** (Copia o Scarica .txt, in un posto separato
   dal telefono) ed entra. Dagli accessi successivi: password + codice a 6 cifre.
3. Gli altri utenti non vedono nessuna differenza.
4. Telefono perso o cambiato: entrare con un codice di recupero e, se serve, generarne di nuovi
   (menu utente → Secondo fattore); oppure chiedere a un altro amministratore «Azzera secondo
   fattore» (Amministrazione → Utenti): al prossimo accesso si riattiva con un QR nuovo.
5. Unico amministratore senza telefono né codici: sul server
   `python deploy/enti.py azzera-secondo-fattore ausl <utente>` (nel container dell'API).
   Emergenza estrema: `SECONDO_FATTORE_AMMINISTRATORI=false` nel `.env` e riavvio dell'API, da
   rimettere a `true` subito dopo.
6. Chi viene messo nel gruppo Admin deve rientrare e attivare il secondo fattore subito.

## Domande aperte / da verificare

- Migrazione non eseguita su MySQL 8/MariaDB reali (nessun database nel container).
- Prova a video da fare (codice QR con le app reali, download .txt in Chrome/Edge, ritorno da
  Keycloak aziendale).
- Gli utenti Keycloak hanno forse già l'MFA del realm: per ora gli amministratori fanno anche il
  secondo fattore di AURA (decisione: «per qualsiasi origine»).
- I test di altri rami (versioni, ricerca, strumenti, registro, specialistica, contratti-proposte)
  che entrano come admin con la sola password andranno aggiornati dopo l'unione con
  `secondo_fattore_amministratori=False` nelle loro `Settings(...)`.
