# AURA – Bitrix24: Archivi → Webhook e RUP dei contratti (08/12/2026)

## Regola

> **18/12/2026 (decisione dell'utente):** le copie notturne non hanno portato dati da Bitrix24, quindi **il flusso
> si inverte per tutti i dati**: AURA è l'unica fonte autorevole (fase e classificazione dei contratti, interventi,
> ruoli, tipi di ruolo, classificazioni compresi) e un'eventuale sincronizzazione va solo AURA → Bitrix24. In AURA
> resta solo l'invio dei RUP descritto qui; il resto spetta alle copie notturne, da riscrivere da parte dell'utente
> (elenco in `progettazione/aura_contratti.md`, «Da fare nelle copie notturne – flusso invertito»). Anche il RUP degli
> Interventi (`interventi.rup_nome`) si scrive ora in AURA.

**L'anagrafica dei RUP autorevole è in AURA; AURA alimenta Bitrix24, mai il contrario** (decisione
dell'utente dell'8/12/2026). La tabella `rup` e `contratti.rup_email` dell'archivio (NocoBase) si scrivono
solo da AURA/NocoBase; per i RUP che sono utenti di Bitrix24, il campo RUP degli elementi dei contratti in
Bitrix24 segue AURA.

Stato delle copie notturne (servizio esterno, `copie_notturne.py`, mantenuto dall'utente; dal codice):

- **già oggi** scrivono il RUP da MySQL verso Bitrix24: processo **Contratti = SPA entityTypeId 1044**,
  campi `ufCrm13Rup` (campo utente RUP) e `assignedById` (Responsabile = RUP, D86), con l'utente Bitrix24
  trovato da `contratti.rup_email`: confronto in minuscolo, dominio obbligatorio aziendale, riga di `rup` con
  `attivo` vero, un solo utente Bitrix24 attivo con quell'e-mail; altrimenti il contratto non si copia né si
  aggiorna ed è segnalato (un contratto già copiato che perde i requisiti resta «congelato»). Chiave:
  `contratti.bitrix_id` = ID dell'elemento 1044. Si scrive solo ciò che cambia; batch da 50, circa 2
  richieste/s, nuovo tentativo su QUERY_LIMIT_EXCEEDED;
- **non scrivono mai** la tabella `rup`;
- gli **Interventi (1046)** vanno da Bitrix24 verso MySQL (`ufCrm15Rup` → `interventi.rup_nome`): oggi il RUP
  dell'intervento lo decide Bitrix24 (D70) e AURA non lo tocca (vedi «In seguito»).

Quindi AURA non sostituisce le copie notturne: aggiunge **l'invio immediato** dopo un cambio e la
**verifica manuale** (anteprima/applica), con **le stesse identiche regole**, così i due scrittori danno
sempre lo stesso risultato e non si contraddicono. Nessun giro notturno in AURA: il riallineamento notturno
lo fanno le copie notturne.

## Cosa c'è

- **Archivi → Webhook** (`archivi.webhook` in `VOCI_MENU` e `vociMenu`, dopo Server MCP;
  `frontend/src/lib/ui/archivi/webhook.dart`, API `api/src/routers/webhook.py`, `/api/v1/archivi/webhook`):
  elenco dei webhook in uscita (tipo per ora unico: Bitrix24), una sottoscheda per webhook con
  - nome, interno/esterno, attivo, **invio immediato** (dopo un cambio dei RUP);
  - indirizzo del webhook in ingresso `https://<portale>/rest/<utente>/<codice>/`: solo https, formato
    controllato, salvato **cifrato** (`common/cifratura.py`), mostrato **mascherato**
    (`https://<portale>/rest/<utente>/••••••/`), mai nelle risposte, nei log o nell'audit; cambiare
    l'indirizzo azzera prova e utenti già abbinati; toglierlo disattiva il webhook;
  - **prova di connessione** (sola lettura): `profile` (utente del webhook, amministratore), `scope`
    (permessi: avviso se mancano `crm` o `user`), `crm.type.list` (processi intelligenti, più le Trattative,
    entityTypeId 2), `user.get` (solo il numero di utenti attivi), `crm.item.fields` dell'entità scelta (campi
    di tipo utente); avvisi se i campi della mappatura non ci sono o non sono di tipo utente;
  - **mappatura**: entità dei contratti (predefinita **1044**), campi in cui scrivere il RUP (predefiniti
    **`ufCrm13Rup`** e **`assignedById`**, ciascuno disattivabile; campi utente multipli supportati),
    dominio obbligatorio delle e-mail (predefinito quello aziendale, come le copie notturne). Il contratto si
    trova con `contratti.bitrix_id` = ID dell'elemento (verificato nel modello: `Contratto.bitrix_id`,
    colonna di sistema scritta dalle copie notturne; confermato dal codice delle copie notturne);
  - **anteprima** e **applica** (vedi sotto), con la tabella delle righe e i conteggi;
  - **registro** dei giri (chi, quando, modalità, origine, stato, conteggi, errori sintetici), dettaglio
    consultabile; avviso sulle copie notturne in testa alla pagina.
- **Giri** (`common/webhook/giri.py`, tabella `webhook_giri`): li esegue il worker (coda «archivi», messaggio
  `{"giro_webhook_id"}`; `worker/src/webhook.py`, un giro alla volta); la manutenzione di ogni minuto esegue i
  giri rimasti in coda da più di 2 minuti (messaggio perso) e chiude con errore quelli in corso da più di
  un'ora (worker fermato).
- **Regole** (`common/webhook/rup.py`), uguali alle copie notturne: solo contratti validi (`valido_al`
  vuoto) con `rup_email`; senza `bitrix_id` → «senza bitrix_id» (lo specchio lo crea la copia notturna);
  e-mail fuori dal dominio, RUP non in `rup` o non attivo → «RUP non valido»; in Bitrix24 nessun utente
  attivo con quell'e-mail → «non in Bitrix24» (con nota se c'è un utente disattivato), più di uno →
  «ambiguo»; altrimenti `crm.item.get` dell'elemento e confronto dei campi scelti: uguali → «già allineato»,
  diversi → «da aggiornare» (anteprima) o `crm.item.update` dei soli campi diversi (applica). Ricerca degli
  utenti con `user.get` filtro `EMAIL` (una per e-mail diversa, cache per giro, confronto in minuscolo e
  attivi filtrati in AURA). Letture e scritture con `batch` (50 comandi per chiamata); un errore su un
  elemento non ferma gli altri. Niente creazione di utenti o di elementi; nessuna scrittura su altre entità.
- **Limite di velocità** (`common/webhook/bitrix24.py`): almeno 0,5 s fra due richieste (circa 2/s per
  webhook), attesa e nuovo tentativo su QUERY_LIMIT_EXCEEDED/503; orologio e attesa sostituibili (test senza
  attese vere). Gli errori non contengono mai l'indirizzo (le eccezioni di rete si riducono al tipo).
- **Invio immediato**: dopo la conferma di un'importazione/aggiornamento dei RUP che cambia e-mail
  (`rup_anagrafica.conferma` restituisce le e-mail nuove, che il router toglie dalla risposta) e dopo un cambio
  del RUP di un contratto da AURA (`PUT /contratti/contratti/<id>`), il router accoda un giro APPLICA dei soli
  contratti toccati (per e-mail o per ID) per ogni webhook Bitrix24 attivo con l'invio immediato acceso e la
  mappatura completa (`routers.webhook.accoda_dopo_modifica`, dopo il commit: un errore non tocca la modifica
  salvata). Un contratto nuovo non si accoda (non ha ancora `bitrix_id`).
- Migrazione **0095_webhook.sql** (tabelle nuove `webhook`, `webhook_giri`; rieseguibile; si ferma sul database
  `nocobase`).

## Decisioni

1. **Riservatezza** (`common/riservatezza`). Destinazione = il portale (solo l'host, mai il percorso con il
   codice), interna o esterna come scelto nella pagina (predefinito esterno). Dati inviati: per la ricerca
   degli utenti **solo le e-mail dei RUP** (dati personali «deboli»: i nomi non si inviano); per letture e
   scritture solo ID numerici (elementi, utenti) e nomi di campo. Comportamento scelto:
   - **giro dalla pagina** (anteprima o applica): per un webhook esterno la pagina chiede sempre la conferma
     («escono le e-mail dei RUP verso <portale>») e il giro passa `confermato=True` con il nome di chi ha
     confermato. Modalità **bilanciata**: «chiedi» confermato → l'invio avviene e il registro delle uscite
     scrive `confermato` con l'utente; **rigida**: bloccato (il giro finisce con il motivo); **aperta**:
     consentito. Se l'utente non conferma, il giro non parte;
   - **giro automatico** (invio immediato): nessuno può confermare, quindi vale la regola dei lavori
     («chiedi» = blocca). Per non rendere inutile l'invio immediato, le e-mail già abbinate a un utente in
     un giro **confermato** (o verso un portale interno) sono salvate come `utenti_noti` (e-mail → ID) e **non
     si rimandano**: escono solo ID numerici, che il controllo consente. Le e-mail nuove restano «da
     confermare» (contratto saltato e segnalato) finché non si fa un giro dalla pagina. La prova di
     connessione e la lettura dei campi non mandano dati personali ma passano comunque dal controllo e dal
     registro;
   - la protezione SSRF di `common/rete.py` non si applica (indirizzo scelto dall'amministratore), ma solo
     https.
2. **Applica** solo con il webhook **attivo** (anche dalla pagina); l'anteprima si può fare prima di attivarlo.
   Attivare richiede indirizzo e mappatura completa.
3. **Nessun giro notturno** in AURA (indicazione dell'8/12): lo fanno le copie notturne.
4. **Un registro unico**: `webhook_giri` è sia il registro sia il lavoro del worker (niente `archivi_lavori`,
   che è per fonti e censimento). Il dettaglio delle righe (al più 2000) contiene le e-mail dei RUP già
   presenti nell'archivio e il nome dell'utente Bitrix24 trovato.
5. **Permessi**: scheda `archivi.webhook`: «Mostra» vede configurazione e registro; «Usa» aggiunge, modifica,
   prova, legge i campi, avvia anteprima e applica. Audit: `CREATO`, `MODIFICATO` (solo i nomi dei campi),
   `ELIMINATO`, `APPLICA`; mai l'indirizzo.
6. **API crm.item** per tutte le entità (anche le Trattative, entityTypeId 2), al posto di `crm.deal.*`:
   nomi dei campi in camelCase come restituiti da `crm.item.fields`/`crm.item.get`.
7. Dominio aziendale come valore predefinito in `common/webhook/modelli.py` (`DOMINIO_EMAIL`, già presente
   nei dati di prova del repository); si cambia nella pagina.

## Funzione di controllo per `archivi.webhook` (registro `common/configurazione_voci.py`)

Configurata = almeno un webhook Bitrix24 **attivo**, con l'indirizzo (chiave) salvato e la mappatura dei campi
**completa** (entità scelta e almeno un campo RUP). La funzione c'è già: `common.webhook.modelli.configurato`.
Da registrare (il coordinatore la unisce al registro):

```python
from common.webhook import modelli as webhook_modelli

async def _webhook_configurato(sessione, ente_id: str | None) -> bool:
    """Archivi → Webhook: un webhook Bitrix24 attivo con indirizzo e mappatura completa."""
    return await webhook_modelli.configurato(sessione, ente_id)

# nel registro: "archivi.webhook": _webhook_configurato
```

(la sessione è quella del database di AURA; adattare la firma a quella del registro.)

## Da fare nelle copie notturne (piano di sviluppo)

Le copie notturne sono fuori da questo repository e le mantiene l'utente.

- **Confermare** che restano lo scrittore notturno del RUP dei contratti con le **stesse regole** di AURA
  (entità 1044, `ufCrm13Rup` + `assignedById`, dominio aziendale, RUP attivo in `rup`, un solo utente
  Bitrix24 attivo, contratti chiusi saltati, solo i campi diversi). Se una regola cambia da una parte, va
  cambiata anche nell'altra (in AURA: `common/webhook/rup.py` e i valori predefiniti in
  `common/webhook/modelli.py`; nella pagina: mappatura e dominio).
- **Eventuale funzione comune** delle regole (stesso modulo Python usato da entrambi, o un file di
  configurazione condiviso con entità, campi e dominio), per non tenerle in due posti.
- **Nessuna scrittura su `rup`** (e su `contratti.rup_email`) da Bitrix24: resta così.
- Un contratto «congelato» nelle copie notturne (perde i requisiti) in AURA risulta «RUP non valido» /
  «non in Bitrix24» / «ambiguo» nell'anteprima: stesse segnalazioni, nessuna scrittura.

## In seguito

- **RUP degli Interventi** (decisione dell'utente dell'8/12, 13:11): anche il RUP degli Interventi si deciderà
  in AURA, ma quando si attiverà il pulsante «crea nuovo» (oggi «Aggiungi contratto» è disattivato). Allora:
  AURA scrive `ufCrm15Rup` degli interventi (entità 1046) con le stesse regole (dominio, RUP attivo, utente
  unico e attivo, solo se diverso) e le copie notturne smettono di copiare `ufCrm15Rup` → `interventi.rup_nome`.
  Oggi AURA non scrive nulla sugli Interventi.

## Resta / domande aperte

- Provare su datitec con il portale vero: permessi del webhook (se `user_basic` basta al posto di `user` per
  `user.get` con il filtro EMAIL), nomi dei campi restituiti da `crm.item.fields` per l'entità 1044
  (`ufCrm13Rup` atteso), tipo del campo RUP (singolo o multiplo).
- Portale interno o esterno: se Bitrix24 è nella rete dell'ente (installazione «box»), segnarlo Interno nella
  pagina; se è un portale in cloud, resta Esterno (predefinito).
- Le e-mail già note (`utenti_noti`) non si rinfrescano nei giri automatici: un utente Bitrix24 disattivato
  dopo l'abbinamento si scopre al primo giro dalla pagina (che rifà tutte le ricerche) o dalle copie notturne.
- L'invio immediato dopo l'importazione è accodato solo se il webhook ha «Invio immediato» acceso (spento
  quando si crea il webhook).

## Per il CHANGELOG (già riportato in `CHANGELOG.md`, voce 08/12/2026)

- **Archivi → Webhook** (nuova scheda `archivi.webhook`): l'elenco dei RUP autorevole è quello di AURA, che
  alimenta Bitrix24 e mai il contrario. Webhook in ingresso di Bitrix24 salvato cifrato e mostrato mascherato,
  prova di connessione, mappatura con i valori delle copie notturne, anteprima e applica, invio immediato dei
  contratti toccati, registro e audit. Migrazione `0095_webhook.sql`.

## Per il file di aggiornamento

Da unire alle istruzioni dell'8/12 (`deploy/datitec/aggiornamenti/2026-12-08_rup.md`).

### Parte B – migrazione (dopo B.5 della 0093)

**B.5bis Esegui la migrazione dei webhook** (un file, rieseguibile)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0095_webhook.sql && echo "ok 0095"
```
- **Esito giusto:** `ok 0095`. L'avviso «Using a password on the command line interface can be insecure» va ignorato.
- **Se va male:** fermati e mandami la riga dell'errore.

Immagini e riavvio come ai passi B.8-B.10 (api, worker e frontend cambiano anche per i webhook).

### Parte C – collegare Bitrix24 (dopo le prove dei RUP)

**C.W1 Crea il webhook in ingresso in Bitrix24**
- **Dove:** nel portale Bitrix24, con un utente amministratore: *Sviluppatori* (o *Applicazioni* →
  *Sviluppatori*) → *Altro* → **Webhook in ingresso**.
- **Azione:** dai un nome (es. «AURA RUP») e, in *Impostazione dei permessi*, spunta **solo** **CRM (crm)** e
  **Utenti (user)**. Nient'altro. Salva.
- **Esito giusto:** compare l'indirizzo `https://<portale>/rest/<numero>/<codice>/`. Copialo (non mandarmelo:
  contiene un codice segreto).
- **Se va male:** se non vedi la voce Sviluppatori, l'utente non è amministratore del portale.

**C.W2 Incolla il webhook in AURA**
- **Dove:** AURA → **Archivi → Webhook** (con un utente Admin o con «Usa» sulla scheda Webhook).
- **Azione:** **Aggiungi webhook**, nome «Bitrix24», incolla l'indirizzo, **Aggiungi**.
- **Esito giusto:** la sottoscheda mostra `Indirizzo: https://<portale>/rest/<numero>/••••••/` (codice nascosto).
- **Se va male:** «deve cominciare con https://» o «Indirizzo del webhook non riconosciuto»: ricopia l'indirizzo
  intero dal portale.

**C.W3 Interno o esterno**
- **Azione:** se il portale Bitrix24 è nella rete dell'azienda, scegli **Interno**; se è un portale in cloud
  (`…bitrix24.it`/`.com`), lascia **Esterno**.
- **Esito giusto:** la scelta resta evidenziata.

**C.W4 Prova connessione**
- **Azione:** **Prova connessione**.
- **Esito giusto:** «Ultima prova: … » in verde, `Portale: <portale> · utente del webhook: <nome>`,
  `Permessi: crm, user`, un numero di utenti attivi, nessun avviso.
- **Se va male:** «Webhook non valido o revocato» = indirizzo sbagliato; avviso «non ha il permesso «user»» =
  torna a C.W1 e aggiungi il permesso; mandami gli avvisi.

**C.W5 Mappatura**
- **Azione:** controlla che **Entità dei contratti** sia «Contratti (1044)», che fra i campi siano spuntati
  **RUP** (`ufCrm13Rup`) e **Responsabile** (`assignedById`) e che il dominio sia quello aziendale; **Salva
  mappatura**.
- **Esito giusto:** «Mappatura salvata», nessun testo rosso sotto l'indirizzo.
- **Se va male:** se l'entità 1044 o i campi non compaiono, mandami gli avvisi della prova (C.W4).

**C.W6 Anteprima** (sola lettura: non cambia niente in Bitrix24)
- **Azione:** **Anteprima**; se il webhook è esterno compare «Invio verso Bitrix24»: **Conferma**.
- **Esito giusto:** dopo qualche secondo i conteggi (Da aggiornare, Già allineati, RUP non in Bitrix24,
  Ambigui, RUP non validi, Senza bitrix_id, Errori) e la tabella. Ci si aspetta quasi tutto «Già allineati»
  (le copie notturne scrivono già il RUP ogni notte).
- **Se va male:** «Elemento … non trovato nell'entità 1044» su molte righe = mappatura sbagliata; «Dati
  rilevati … modalità rigida» = la riservatezza è in modalità rigida: dimmelo. Mandami i conteggi (senza nomi
  né e-mail).

**C.W7 Applica** (solo dopo aver controllato l'anteprima)
- **Azione:** attiva l'interruttore del webhook (in alto a destra), poi **Applica** → **Conferma** →
  **Conferma** (invio verso Bitrix24).
- **Esito giusto:** «N aggiornati, … errori» con N uguale ai «Da aggiornare» dell'anteprima; in Bitrix24 il
  RUP e il Responsabile di uno di quei contratti sono quelli di AURA.
- **Se va male:** mandami il messaggio del giro (Registro, in fondo alla pagina).

**C.W8 Invio immediato** (facoltativo)
- **Azione:** accendi **Invio immediato dopo un cambio dei RUP**. Poi in Contratti cambia il RUP di un contratto
  che ha già lo specchio in Bitrix24, aspetta un minuto.
- **Esito giusto:** nel Registro un giro «Applica · contratto · automatico» completato; in Bitrix24 il nuovo RUP.
- **Se va male:** «da confermare»: l'e-mail del nuovo RUP non era ancora stata cercata; fai un'Anteprima dalla
  pagina (C.W6) e riprova.
