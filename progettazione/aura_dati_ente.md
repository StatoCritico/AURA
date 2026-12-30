# AURA – tabelle dei dati dell'ente (patrimonio e contratti)

> **Aggiornamento del 25/12/2026 (decisione dell'utente: «fai sparire nocobase del tutto da aura»).** Il secondo database non è più supportato: una sola
> sessione (`db_dati()` è `db()`), modelli in `common/dati_ente/`, ente dei dati in `ENTE_DATI`. Tutto ciò che segue è storia: spiega da dove vengono le
> tabelle. Le migrazioni già pubblicate non si toccano, perciò conservano il controllo «non sul vecchio database».

> **Aggiornamento del 18/12/2026 (decisioni dell'utente, vincolanti).** «nocobase va lasciato fuori, quindi le
> tabelle devono essere tutte modificabili in AURA»; «aura deve essere autonoma anche da bitrix24»; le copie notturne
> non hanno portato dati, quindi **il flusso si inverte** (solo AURA → Bitrix24, se servirà). Conseguenze:
> - AURA è l'unica interfaccia e l'unica fonte autorevole delle tabelle (nel database `aura` dopo la fusione del
>   29/11). La regola «le migrazioni di AURA non creano né alterano le tabelle di NocoBase» è **superata**: le
>   migrazioni di AURA possono cambiare vincoli, trigger e righe di queste tabelle, in modo prudente e rieseguibile
>   (prima: `0109_contratti_global_gare.sql`). Valgono ancora: nessuna cancellazione dove c'è `valido_al` (si chiude),
>   `origine`, `creato_da`/`modificato_da`, audit.
> - Nessun campo è più «deciso da Bitrix24» in sola lettura (fase e classificazione dei contratti, interventi, ruoli,
>   vocabolari): resta tecnico solo `bitrix_id`. Tabelle e regole: `progettazione/aura_contratti.md`, «Tabelle
>   modificabili, Global e Gare – 18/12/2026», con l'elenco «Da fare nelle copie notturne».
> - Il resto di questo documento descrive la situazione dal 29/11 al 18/12 e vale dove non contraddice questo riquadro.

**Decisione dell'utente (29/11/2026, vincolante).** AURA lavora **direttamente** sulle tabelle del
database NocoBase già in produzione su datitec (MySQL 8.4, porta 3307, database `nocobase`), che è
la fonte autorevole di sedi (366), catasto, padiglioni, contratti (140+), RUP, operatori,
classificazioni, tipi di contratto, ruoli, interventi, modelli, cartelle e documenti. Quel database
ha trigger e vincoli CHECK, è sincronizzato ogni notte con Bitrix24 (copie notturne) e **non va
alterato nella struttura**.

**Cambio di regola (decisione dell'utente del 10/12/2026).** Dal database unico `aura` (fusione) AURA
**modifica la struttura di `contratti`**, ma solo **aggiungendo colonne che possono restare vuote** (migrazione
`0098_contratti_cig_cup.sql`, colonne facoltative «v11»), e crea le tabelle `cig`, `cup` e `contratti_cup`.
Nessuna colonna si rinomina o si toglie: trigger, storico e copie notturne verso Bitrix24 (che leggono codice,
anno, categoria, …, cig, cup, importo, determina_*, data_inizio, data_fine, rup_email, percorso_cartella)
continuano a funzionare; `contratti.cig` e `contratti.cup` restano il CIG e il CUP principali, scritti da AURA. La
migrazione si ferma se eseguita sul vecchio database `nocobase`, che resta archivio. I trigger non si ricreano
senza la loro definizione esatta (accordi quadro di categoria S: vedi DOMANDE_contratti.md). Le tabelle parallele create all'inizio dagli agenti di AURA
(migrazioni 0030–0032 e 0050–0052) sono state tolte.

Fonti dello schema (sola lettura): `10_PORTFOLIO_BITRIX24/output/01_struttura.sql` (generato da
`schema.py`), `06_migrazione_v6.sql`, `07_migrazione_v7.sql` (eseguita il 26/10/2026),
`08_migrazione_v8.sql` (eseguita su datitec il 6/11/2026, D107), `09_migrazione_v9.sql` (accordi quadro e contratti
applicativi, consorziata esecutrice, D108: pronta il 9/11, esecuzione da verificare con `verifica_schema_nocobase.py`),
`deploy/datitec/10_migrazione_v10_immobili_reddito.sql` (AURA, 29/11), `superficie_scoperta_2026-10-28.sql`,
`12_CONTRATTI/script/tipologia_contratti_2026-10-28.sql`, `titolo_rup_2026-10-28.sql`; diario
delle decisioni D70, D73, D82, D87, D94, D98, D107 (NocoBase si modifica solo con script via API), D108.

## Architettura a due database

```
                 ┌─────────────── API AURA (Flask) ───────────────┐
                 │  db()           → database di AURA (aura)      │
                 │  db_nocobase()  → database nocobase (datitec)  │
                 └───────┬───────────────────────────┬────────────┘
                         │                           │ utente MySQL `aura`
           MySQL di AURA (DATABASE_URL)     MySQL di NocoBase (NOCOBASE_DATABASE_URL)
   utenti, gruppi, enti, bozze degli atti,   ambiti, comuni, sedi, catasto, padiglioni,
   fasi, percorsi, visure, catasto_visure,   tipi_contratto, operatori, contratti,
   codici_appalti (CCNN), proposte_contr.,    contratti_storico, classificazioni,
   ordini_lavoro, mef_immobili, tabelle      interventi, ruoli, rup, tipi_documento,
   di atti-pa                                modelli, richieste_documenti, cartelle,
                                             documenti (+ tabelle di sistema di NocoBase)
                                                       ▲
                                    NocoBase (utenti web)   copie notturne ↔ Bitrix24
```

- `common/config.py`: `NOCOBASE_DATABASE_URL` (es. `mysql+aiomysql://aura:…@datitec:3307/nocobase`)
  e `NOCOBASE_ENTE` (codice dell'ente AURA a cui appartengono i dati: le tabelle di NocoBase non
  hanno `ente_id`; vuoto = tutti gli enti dell'installazione).
- `common/nocobase/db.py`: motore dedicato (`crea_engine_nocobase`), colonne presenti
  (information_schema, copia di 10 minuti), confronto dello schema, messaggi dei trigger.
- `api/src/deps.py`: `db_nocobase()` (senza la variabile è **la stessa sessione** di `db()`: le
  tabelle stanno nel database di AURA, come nei test su SQLite), `richiede_ente_nocobase()`,
  `db_nocobase_ente()`.
- `common/nocobase/modelli.py`: modelli ORM su una **Base separata** (`BaseNocobase`): il
  `create_all` di AURA non li crea mai; li crea solo `common/nocobase/prova.py` su SQLite per i
  test, con un campione realistico (sedi e padiglioni dai CSV del 24/10, contratti del 25/10) e
  i trigger principali riprodotti in forma semplice.
- Nessuna migrazione di AURA crea o altera tabelle di NocoBase: `0030_aura_patrimonio_extra.sql` e
  `0050_aura_contratti_extra.sql` si fermano se eseguite per errore sul database `nocobase`.
  *Superato dal 18/12/2026 (AURA unica interfaccia: 0107, 0109, 0110 le modificano) e dal 19/12/2026:
  `0029_tabelle_dati_base.sql` le crea nelle installazioni nuove (su datitec non cambia nulla). Dal 20/12/2026
  la 0120 aggiunge colonne NULL a `contratti` e crea `cig`, `cup`, `contratti_cup` (modulo RUP).*

### Colonne facoltative (v7, v8, v9, v10)

I modelli funzionano con lo schema v7 e con le migrazioni successive. Le colonne che possono mancare hanno
`info["facoltativa"]` e si leggono/scrivono solo se information_schema le elenca:

| Tabella | Colonna | Origine |
|---|---|---|
| ruoli | `contratto_servito_id`, `collega_nome` | migrazione v8 (eseguita il 6/11/2026) |
| contratti | `esecutrice_id` (consorziata esecutrice); `codice` fino a 10 caratteri (AQNN, AQNNCANN) | migrazione v9 (D108) |
| sedi | `da_reddito` (immobile da reddito) | migrazione v10 (AURA, 29/11/2026) |
| codici_appalti | `riferimento_normativo`, `urn_normattiva` | registra_aura_v10.py (via API) |
| sedi | `superficie_scoperta_mq` | script del 28/10 |
| contratti | `classificazione_id` | tipologia_contratti_2026-10-28 (D98) |
| contratti | `codice_appalti_id`, `data_avvio_procedura` | campi creati dal servizio di documenti (D73); `data_avvio_procedura` aggiunta dalla 0098 se manca |
| contratti | `oggetto_rup`, `oggetto_esteso`, `proposta_id`, `ambito`, `referente_amministrativo`, `dec_*`, `importo_base/opzioni/sicurezza/incentivi`, `oneri_percentuale`, `procedura`, `operatori_invitati`, `provvedimento_tipo`, `finanziamento*`, `incentivi`, `data_stipula`, `durata_giorni`, `cui` | «v11»: migrazione 0098 di AURA (10/12/2026) |
| rup | `titolo`, `nome_firma`, `createdAt`, `updatedAt` | titolo_rup_2026-10-28, NocoBase |

Le SELECT usano `load_only` sulle colonne presenti, le INSERT si fanno con un `INSERT` esplicito
con le sole colonne presenti (`scrittura.inserisci`: l'ORM manderebbe NULL anche per le colonne
assenti), i conteggi con `scrittura.conta`. `superficie_lorda_mq` è nascosta (decisione del
28/10: "non usata da Aura").

## Regole di scrittura (`common/nocobase/scrittura.py`)

1. **Non si cancella mai una riga**: "Elimina" chiude la validità (`valido_al` = oggi); gli
   elenchi mostrano le righe valide, `storico=1` anche le chiuse.
2. Le righe create da AURA hanno `origine = 'aura'`, `creato_da` e `modificato_da` = nome utente
   AURA; ogni modifica scrive `modificato_da` (il trigger dello storico dei contratti lo usa
   quando non c'è l'utente NocoBase: `contratti_storico.modificato_da_utente`).
3. AURA non scrive mai: `codice` e `progressivo` dei contratti (li assegna
   `trg_contratti_codice_ins`; per le utenze il codice si scrive alla creazione), codice, anno,
   categoria, progressivo e sigla dopo la creazione (`trg_contratti_codice_upd`), `stato` (fase,
   D94) e `classificazione_id` (D98) dei contratti, decisi da Bitrix24; le colonne di sistema
   (`uuid`, `valido_dal`, `creato_il`, `bitrix_id`, `createdById`…); ruoli e interventi (specchi
   di Bitrix24); tipi di contratto e classificazioni (vocabolari di NocoBase/Bitrix24).
4. I vincoli CHECK e i formati (codice sede `^[1-9][0-9]?[A-Z0-9]{3}$` (0233: ambiti da 1 a 99), padiglione NXXXZZZ, partita
   IVA di 11 cifre, valori ammessi di tipo, categoria, possesso…) si controllano prima di
   scrivere, con messaggi in italiano; i rifiuti dei trigger (SIGNAL 45000) tornano come 422 con
   il loro testo, i doppioni come 409.
5. Il RUP si sceglie dalla tabella `rup` (il trigger rifiuta un'e-mail sconosciuta; collazione
   diversa: il confronto è senza maiuscole).

Tabelle che AURA scrive (`TABELLE_SCRITTE`): ambiti, comuni, sedi, catasto, padiglioni,
operatori, contratti, rup (dall'8/12), cig, cup, contratti_cup (dal 10/12). Le altre sono in sola lettura.

## Permessi (`deploy/datitec/permessi_nocobase.sql`)

Utente MySQL dedicato `aura` (password generata e custodita in OpenBao, mai nel file):
`SELECT` sulle tabelle dello schema e su `rup`, `INSERT, UPDATE` sulle sette tabelle scritte,
**nessun** `DELETE`, `CREATE`, `ALTER`, `DROP`, `TRIGGER`, `REFERENCES`, mai `nocobase.*` (nel
database ci sono utenti, hash e token di NocoBase). Lo storico dei contratti lo scrive il
trigger con i diritti del suo DEFINER. Le stesse regole di `03_permessi.sql` e
`flussi_patrimonio.sql`.

Verifica di compatibilità: `python deploy/manutenzione/verifica_schema_nocobase.py` confronta le
colonne attese dai modelli con information_schema (tabelle o colonne obbligatorie mancanti =
esito 1; facoltative assenti e colonne nuove sono solo elencate) e conta i trigger (29 attesi).
Da lanciare dopo ogni migrazione dell'IT e prima di ogni aggiornamento di AURA.

## Cosa resta nel database di AURA

| Tabella | Perché |
|---|---|
| `visure`, `catasto_visure` | visure e dati di visura che la tabella `catasto` non ha (F/T, classe, rendita, redditi, titolarità), per uuid dell'unità |
| ~~`contratti_aura`~~ | tolta dalla 0098 (10/12/2026): la data di nascita è `contratti.data_avvio_procedura` |
| `proposte_contratto` | proposte di contratto dei RUP (0099, 10/12/2026) |
| `ordini_lavoro` | NocoBase ha solo `interventi.ordine_di_lavoro` (testo) |
| `fasi` | cartelle di fase v04, 39 (NocoBase ha solo `modelli.fase_cartella`, testo) |
| `mef_immobili` | righe del censimento MEF, confrontate con sedi e catasto |
| utenti, gruppi, bozze, percorsi, tabelle di atti-pa | propri di AURA |

## Aree riscritte

- **Patrimonio** (`api/src/routers/patrimonio.py`, `common/patrimonio/`): stessa API e stessa
  griglia di prima, sulle colonne reali; sottomenu delle sedi mappati su `tipo`, `dismessa` e
  `da_reddito` (v10, 29/11); visure abbinate alla tabella `catasto` per
  comune (nome), foglio, particella e subalterno, allineamento con anteprima (nuove unità con
  origine "aura", categoria e superficie nella tabella reale, il resto in `catasto_visure`,
  unità non più in visura chiuse con `valido_al`).
- **Contratti** (`api/src/routers/contratti.py`, `common/contratti/`): contratti, operatori,
  tipi, classificazioni, ruoli, interventi e storico di NocoBase; famiglie Affidamenti, Accordi
  quadro (AQ), Contratti applicativi (CA o `padre_id`), Servizi professionali (categorie I ed E,
  D87); filtri anno, classificazione, categoria, operatore, fase, RUP.
- **Atti** (`common/atti_aura.py`): fasi = 39 cartelle v04 (accordi quadro `AQNN_Oggetto` nella radice, applicativi
  dentro il loro AQ); cartella del contratto =
  `<AURA_ARCHIVIO_CONTRATTI>/<percorso_cartella senza "CONTRATTI\">/<NN_Fase>` (ricavata da
  codice, sigla e oggetto breve se vuota); CCNN del contratto come codice predefinito dell'atto.
- **Percorsi** (`common/percorsi.py`): chiave `contratti` = la radice CONTRATTI (regole v03, al
  posto di affidamenti diretti, accordi quadro e gare); catasto ed energia restano configurabili.
- **Censimento MEF** (`common/archivi/mef.py`): solo proposte con anteprima e conferma
  (abbinamento delle sedi per particella o indirizzo, dati mancanti; unità catastali nuove delle
  sedi abbinate); nessuna sede creata.

## Convivenza con NocoBase e Bitrix24 durante la transizione

- **NocoBase resta in uso**: le stesse righe si modificano dalle sue pagine e da AURA. Non ci sono
  lock applicativi: vale l'ultima scrittura (come fra due utenti NocoBase); lo storico dei
  contratti registra chi ha cambiato cosa. Le colonne registrate a mano in NocoBase (D98: "Sync
  field changes from database" non vede le colonne aggiunte con SQL) restano invisibili a NocoBase
  finché non le registra l'utente: AURA non ne aggiunge.
- **Copie notturne** (`flussi_patrimonio`): scrivono `stato` e (dalla 1.2) `classificazione_id`
  dei contratti, `bitrix_id`, gli specchi di interventi e ruoli. In AURA queste colonne sono di
  sola lettura: una modifica fatta da AURA verrebbe comunque sovrascritta la notte. Le righe
  create da AURA hanno `bitrix_id` vuoto: la copia notturna crea lo specchio in Bitrix24 come per
  quelle create in NocoBase.
- **RUP (regola dell'8/12/2026): l'anagrafica dei RUP autorevole è in AURA; AURA alimenta Bitrix24**,
  mai il contrario. Tabella `rup` e `contratti.rup_email` si scrivono solo da AURA/NocoBase (le copie
  notturne non scrivono mai `rup`); ogni notte le copie notturne portano il RUP dei contratti verso
  Bitrix24 (processo 1044, campi `ufCrm13Rup` e `assignedById`, utente trovato da `rup_email`); AURA
  fa l'invio immediato dopo un cambio e la verifica manuale con le stesse regole (Archivi → Webhook,
  `progettazione/aura_bitrix.md`). Il RUP degli Interventi (1046) per ora resta deciso in Bitrix24;
  passerà ad AURA con il pulsante «crea nuovo» (vedi aura_bitrix.md, «In seguito»).
- **Servizio di documenti** (zgx): legge i contratti di NocoBase; non vede le bozze di AURA.
- **Cartelle e documenti**: li scrive l'agente del file server; AURA salva gli atti nelle
  cartelle di fase e non scrive `cartelle`/`documenti`.

## Rischi

| Rischio | Contromisura |
|---|---|
| Trigger che rifiutano una scrittura (codice incoerente, RUP sconosciuto, campi fissi) | controlli preventivi nell'API con lo stesso messaggio; il testo del trigger arriva comunque all'utente (422) |
| Vincoli CHECK cambiati da una migrazione futura | i valori ammessi stanno nei modelli: verifica dello schema dopo ogni migrazione; errore leggibile se il database rifiuta |
| Migrazione v8 o nuove colonne | colonne facoltative lette da information_schema (copia di 10 minuti: dopo una migrazione riavviare l'API o attendere) |
| Copie notturne che sovrascrivono | fase e classificazione in sola lettura in AURA; documentato nell'interfaccia ("Fase (Bitrix24)") |
| Progressivi in concorrenza (due contratti nello stesso istante) | il vincolo unico respinge il secondo: l'API restituisce l'errore, si ripete il salvataggio |
| Scrittura su due database non atomica (allineamento visure, censimento) | prima NocoBase poi AURA; un errore su AURA lascia al più dati di visura da riallineare (l'anteprima li ripropone) |
| Esecuzione per errore delle migrazioni di AURA su `nocobase` | 0030 e 0050 si fermano se trovano le tabelle di NocoBase; l'utente `aura` non ha CREATE/ALTER/DROP |
| Collazioni diverse (`rup` in utf8mb4_0900_ai_ci) | confronti delle e-mail senza maiuscole nell'applicazione |
| Dati di sistema di NocoBase (utenti, token) | permessi tabella per tabella, mai `nocobase.*` |

## Passaggio (installazioni di prova)

Chi aveva eseguito le vecchie 0030–0032 e 0050–0052 ha nel **database di AURA** tabelle
parallele (`ambiti`, `comuni`, `sedi`, `padiglioni`, `catasto_unita`, `visure` con la vecchia
struttura, `tipi_contratto`, `codici_appalti`, `tipi_ruolo`, `classificazioni_intervento`,
`categorie_contratto`, `operatori_economici`, `contratti`, `contratto_ruoli`, `ordini_lavoro`):
prima di eseguire le nuove 0030, 0050 e 0062 vanno cancellate a mano **dal database di AURA**
(dopo un backup, controllando con `SELECT DATABASE()` di non essere su `nocobase`). Le colonne
`codice_mef` della 0032 e `cartella` della 0052 spariscono con le tabelle.

## Test

- `common/tests/test_patrimonio.py` (colonne, CHECK, chiavi delle unità, campione con i trigger
  e confronto dello schema v7/v8), `common/tests/test_contratti.py` (famiglie, CCNN, operatori
  importati nella tabella di NocoBase);
- `api/tests/test_patrimonio_api.py` (CRUD, regole di scrittura, trigger, ente, fogli, mappa,
  visure; classe v7), `api/tests/test_contratti_api.py` (vocabolari, operatori, filtri e
  famiglie, scrittura, storico, ruoli v7/v8, dati per Crea atto), `api/tests/test_atti_aura_api.py`
  (fasi v03, cartella da `percorso_cartella`, CCNN del contratto), `api/tests/test_archivi_api.py`
  (censimento MEF con anteprima e conferma).
- Non verificato: connessione vera a datitec (MySQL 8.4 con trigger e CHECK reali), permessi
  dell'utente `aura`, comportamento con NocoBase aperto in contemporanea.
