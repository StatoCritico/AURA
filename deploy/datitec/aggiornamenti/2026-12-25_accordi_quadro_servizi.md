# Aggiornamento del 25/12/2026 – Accordi quadro anche di servizi (migrazione 0220) e regolamento del 07/08/2025 – istruzioni passo per passo

**Che cosa cambia**

- Gli **accordi quadro** si possono registrare di **lavori (L) o di servizi (S)**, come deciso il 10/12. Il **contratto applicativo** prende la categoria del
  suo accordo quadro e non può averne un'altra. Prima il database rifiutava ogni accordo quadro che non fosse di lavori.
- Nei modelli della **dichiarazione del gruppo tecnico** e della **M33 (seggio di gara)** la scelta del regolamento ora dice la data: affidamenti **prima del
  07/08/2025** regolamento del 2022/2023, **dal 07/08/2025** quello della deliberazione n. 240/2025 (pacchetto `aura-modelli-ufficio-tecnico-completo-2026.12-6.zip`).
- **Compilazione del frontend con meno memoria** (`--no-wasm-dry-run` nel Dockerfile): il picco scende da quasi 5 GB a circa 1,5 GB, così il server non si blocca.
  I test restano tutti e l'app non cambia. Vale dalla prossima compilazione.
- Nessuna ricostruzione dei servizi: per questo aggiornamento bastano la migrazione e il pacchetto dei modelli.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **6bd1fe5** (Prevenzione incendi), pubblica il commit su GitHub, riallinea `pj\AURA` e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**Prima finisci Prevenzione incendi** (`2026-12-23_strategia_antincendio.md`), compresi il riavvio e il controllo finale.

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Con `6bd1fe5`** (Prevenzione incendi): scrivila da parte e vai a B.2.
- **Con il codice che ti ha dato Claude:** il `git pull` di Prevenzione incendi ha già portato anche questo. Salta B.2 e vai a B.3.
- **Con un altro codice:** fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 Guarda il trigger di adesso** (solo lettura)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' <<< "SELECT TRIGGER_NAME, CREATED FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE = 'contratti' ORDER BY TRIGGER_NAME;"
```
- **Esito giusto:** quattro righe, fra cui `trg_contratti_codice_ins` e `trg_contratti_codice_upd`. L'avviso sulla password si ignora.
- **Se le righe sono diverse:** fermati e mandami il risultato.

**B.4a Ferma api e worker** (così nessuna transazione di AURA tiene ferma la migrazione)
```bash
cd /srv/aura && sudo docker compose stop api worker
```
- **Esito giusto:** `Stopped` per api e worker. Per qualche minuto AURA non risponde: è normale.

**B.4 Migrazione 0220**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0220_accordi_quadro_servizi.sql
```
- **Esito giusto:** una riga `trigger_accordi_quadro_L_o_S` con `OK`.
- **Se vedi** `MANCA` o `ERROR`: fermati e mandami il testo. Si può rilanciare.
- **Se sembra ferma** per più di un minuto: **non** premere Ctrl+C. Da una seconda finestra SSH mandami il risultato di
  `sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -t' <<< "SELECT * FROM sys.schema_table_lock_waits\G"`.

**B.5 Rifai il controllo di B.3**
- **Esito giusto:** sempre quattro righe; `trg_contratti_codice_ins` ha la data di oggi in `CREATED`.

**B.6 Riavvia api e worker e controlla che AURA risponda** (dopo un minuto)
```bash
sudo docker compose start api worker && sleep 60 && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `Started` per api e worker e in fondo `200`.

**B.7 (solo se qualcosa va male) Torna al trigger di prima**: rilancia la 0109, che lo riscrive com'era (solo lavori)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0109_contratti_global_gare.sql
```
- La 0109 si può rilanciare e non cambia i dati. Poi `sudo docker compose start api worker`. Mandami il testo dell'errore che avevi visto.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Pacchetto dei modelli**: Amministrazione → Pacchetti → carica `aura-modelli-ufficio-tecnico-completo-2026.12-6.zip` → Applica il pacchetto.
- **Esito giusto:** 0 errori; cambiano solo «Dichiarazione dei componenti del gruppo tecnico» e la M33 (versione 3).

**C.2 Accordo quadro di servizi**: Contratti → Aggiungi contratto → tipo «Accordo quadro», categoria **S**, un oggetto di prova → Salva.
- **Esito giusto:** il contratto nasce con il codice AQ successivo (es. AQ10) e categoria S.
- **Se esce** «Gli accordi quadro sono sempre lavori»: B.4 non è stata fatta; fermati.
- Se era solo una prova, eliminalo (o lascialo e dimmelo: lo segno come prova).

**C.3 Contratto applicativo**: dallo stesso accordo quadro aggiungi un contratto applicativo.
- Scegli la categoria **S** (la stessa dell'accordo quadro).
- **Esito giusto:** codice `AQ..CA01` e categoria S. Se invece scegli L, AURA risponde che l'applicativo ha la categoria del suo accordo quadro e non salva.

**C.4 Regolamento**: Atti → Nuovo atto → «Dichiarazione dei componenti del gruppo tecnico».
- **Esito giusto:** la domanda sul regolamento propone «Affidamento prima del 07/08/2025» e «Affidamento dal 07/08/2025».

**Cosa mandarmi:** esiti di B.1, B.4 e C.2.
