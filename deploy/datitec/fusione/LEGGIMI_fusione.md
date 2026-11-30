# Fusione dei database e passaggio ad AURA (datitec) – 29/11/2026

**Obiettivo.** Un solo database, `aura`, con le tabelle di atti-pa/AURA **e** i dati dell'ufficio tecnico oggi nel database `nocobase` (patrimonio, contratti, RUP, operatori, servizio documenti…). Alla fine AURA (il fork di atti-pa) è l'unica applicazione: **NocoBase, la prova di atti-pa su app-ai e la vecchia Aura si spengono e si archiviano**.

**Regole.** Nessun dato si perde: il database `nocobase` non si modifica mai e resta come archivio; prima di scrivere si fanno le copie di entrambi i database. MySQL sempre con la variabile del contenitore, mai la password di root in chiaro. Chi installa da zero dal repository non fa nulla di tutto questo: l'installatore crea direttamente il database unico.

Tempo: circa 1 ora, più i giorni di prova in parallelo.

---

## Parte A – Inventario (sola lettura, 5 minuti)
```bash
cd /srv/aura && git pull
bash deploy/datitec/inventario_nocobase.sh
```
**Esito:** `~/inventario_aura_<data>.tgz`. Mandamelo (da PC: `scp datitec:~/inventario_aura_*.tgz .`). Serve a scrivere lo schema generico dell'installatore (`0070_dati_ufficio_tecnico.sql`) e a controllare l'elenco delle tabelle.

## Parte B – Prova della fusione (sola lettura, 2 minuti)
```bash
bash deploy/datitec/fusione/fondi_database.sh
```
**Esito giusto:** «Tabelle dei dati»: **31** (elenco in `deploy/datitec/fusione/tabelle_dati.txt`, ricavato dall'inventario del 30/11: patrimonio, contratti, RUP, operatori, servizio documenti, cartelle e documenti); «tabelle di NocoBase che restano nell'archivio» circa 106 (utenti, ruoli, interfaccia, AI, flussi, registri); l'eventuale riga «tabelle di collegamento di NocoBase» (es. `t_23s7fdsl37v`, 5 righe: a quale collezione serve); «Conflitti di nome: nessuno», righe totali e trigger (34). Mandami il `.tgz` che indica in fondo. **Non andare avanti finché non ti confermo l'elenco.**

Nota: i 3 file dei modelli Word del servizio documenti (`modelli_file` → allegati di NocoBase) sono nella cartella dei file di NocoBase, non nel database: restano nell'archivio di NocoBase (i modelli sono in attesa di revisione).

## Parte C – Fusione (10 minuti; NocoBase resta acceso)
Prima avvisa i colleghi di non modificare NocoBase per mezz'ora.
```bash
CONFERMA=1 bash deploy/datitec/fusione/fondi_database.sh
```
**Esito giusto:** copie `copia_nocobase_*.sql.gz` e `copia_aura_*.sql.gz`, poi «FUSIONE RIUSCITA» (stesse righe in tutte le tabelle, trigger copiati). Se scrive «CONTROLLO NON RIUSCITO» o «Mi fermo», non fare altro e mandami l'uscita: AURA continua a usare `nocobase`.

## Parte D – AURA sul database unico (5 minuti)
```bash
cd /srv/aura
sed -i 's/^NOCOBASE_DATABASE_URL=.*/NOCOBASE_DATABASE_URL=/' .env
sudo docker compose up -d api worker
sudo docker compose logs --since 2m api | tail -n 20
```
**Esito giusto:** nessun errore; in AURA Patrimonio → Sedi e Contratti mostrano gli stessi numeri di prima. Senza `NOCOBASE_DATABASE_URL` AURA legge e scrive le tabelle dei dati nel proprio database (non servono modifiche al codice).

## Parte E – Copie notturne (app-ai, 10 minuti)
1. Permessi dell'utente `flussi_patrimonio` sulle stesse tabelle, nel database `aura` (su datitec):
   ```bash
   bash deploy/datitec/fusione/copia_permessi.sh             # mostra
   CONFERMA=1 bash deploy/datitec/fusione/copia_permessi.sh  # applica
   ```
2. Su app-ai, in `copie_notturne.toml`, sezione `[mysql]`: `database = "aura"` (la password non cambia).
3. Prova senza scrivere: `./avvia.sh` (modalità prova, come da `LEGGIMI_copie_notturne.md`). **Esito giusto:** «invariati», 0 errori.

## Parte F – Periodo di prova (1-2 settimane)
NocoBase resta acceso **in sola lettura per gli utenti** (si toglie il permesso di modifica ai ruoli), per confronto. Si lavora solo in AURA. Ogni giorno le copie notturne girano su `aura`.

## Parte G – Spegnimento e archiviazione (dopo il periodo di prova)
1. **NocoBase**: copia finale `mysqldump` del database `nocobase` e della cartella `storage` di NocoBase, archiviate (con la data) nella cartella di archivio del progetto; poi in `/srv/nocobase` si ferma **solo il servizio dell'applicazione NocoBase** (`sudo docker compose stop <servizio app>`, nome da `docker compose config --services`). **Mai `docker compose down`** lì: il MySQL `nocobase-mysql-1` fa parte dello stesso progetto e ospita il database `aura`. Più avanti MySQL passerà in un progetto Docker suo.
2. **Prova di atti-pa su app-ai** (`atti-pa_prova`, 26/11): copia del suo database e `docker compose down`.
3. **Vecchia Aura** (`14_PORTALE_PATRIMONIO`, Aura 1.0.1 su app-ai, `ai-aura`): spenta; l'alias `ai-aura` passa ad AURA (richiesta all'IT con l'Apache di datitec).
4. **Activepieces**: oggi ha solo il flusso di prova «Prova collegamenti 2», che legge `contratti` dall'API di NocoBase con la chiave `activepieces`. Si disattiva quel flusso e si revoca la chiave; i flussi veri useranno l'API di AURA.

---

## Dopo la migrazione (da fare in AURA)
- **Atti al posto del servizio documenti**: le richieste di documenti, i segnaposti e i modelli di Word del servizio documenti diventano modelli e atti di AURA (pacchetto modelli dell'ufficio tecnico); i codici degli appalti (`codici_appalti`, con riferimenti normativi e collegamento ai modelli) restano e si integrano negli atti come nelle istruzioni originali (CCNN progressivi da D.Lgs. 36/2023 e 50/2016).
- **Strutture = albero aziendale**: la funzione Strutture di atti-pa mappa le UO dell'ufficio tecnico (oggi `unita_operative`) e l'intero albero aziendale; i RUP diventano utenti/strutture.
- **Installatore unico**: `0070_dati_ufficio_tecnico.sql` (schema generico delle tabelle dei dati, trigger compresi, senza dati) dallo schema dell'inventario; `NOCOBASE_DATABASE_URL` tolto da `env.datitec.esempio`.
