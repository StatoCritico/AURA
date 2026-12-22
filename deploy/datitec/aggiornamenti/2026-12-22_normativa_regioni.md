# Aggiornamento del 22/12/2026 – Normativa: Urbanistica, Fisco, tutte le regioni, norme europee di prodotto – istruzioni passo per passo

**Che cosa cambia**

- **Due argomenti nuovi** nell'assistente specialistico: **Urbanistica** e **Fisco**.
- **Elenchi 2026.12.7**: 6.789 voci (prima circa 2.100), con le norme di tutte le regioni e province autonome e gli atti
  europei su prodotti e classificazioni (CPR ed Euroclassi, ecodesign ed etichette energetiche, marcatura CE).
- **Sottoargomenti**: accanto agli argomenti c'è un menu per scegliere una parte (per esempio Sicurezza → Cantieri,
  Energia → Incentivi) oppure «Tutto l'argomento».
- **Atti segnalati da Reteambiente**: 430 voci in più, dalle pagine che hai salvato; presi solo gli estremi, titolo e
  indirizzo vengono dalle fonti ufficiali.
- **TecnoDB** si scrive senza H.
- **Testi che prima mancavano**: norme europee (EUR-Lex dava una pagina vuota) e decreti senza numero presi dalla
  Gazzetta Ufficiale (si leggeva solo la cornice della pagina).
- **Ogni notte** AURA legge 293 pagine ufficiali e cerca gli atti europei nuovi collegati a quelli in elenco. Rispetta i
  divieti dei siti (robots.txt) e rilegge i testi dei siti a scaglioni, ognuno una volta ogni 7 giorni.

**Database:** migrazione **0138** (una colonna nuova, facoltativa). Nessun cambio al file `.env`. Si ricostruiscono
**frontend, api, worker e mcp-specialistica**. Gli elenchi arrivano con
il pacchetto `aura-specialistica-2026.12.7.zip` (parte C).

**Prima di cominciare:** su datitec deve essere installato l'aggiornamento `2026-12-22_modulo_rup_ambiti.md`
(migrazioni 0136 e 0137), che è già su v1: con `git pull` arriva anche quello. Se non l'hai ancora fatto, segui prima
quel file.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il
testo che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **6b7ea5a**, pubblica il commit, riallinea `pj\AURA` del PC e ti comunica il
codice del commit.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve per tornare indietro)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `6b7ea5a`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Fai una copia di sicurezza degli elenchi**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura spec_argomenti spec_fonti spec_regioni spec_elenchi_regionali spec_impostazioni' > ~/copia_elenchi_2026-12-22.sql && ls -l ~/copia_elenchi_2026-12-22.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga con il file e la sua dimensione (più di 0).
- **Se va male:** mandami il messaggio.

**B.4 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/specialistica/gazzetta.py`.
- **Se va male:** un conflitto: fermati e mandami l'uscita.

**B.5 Esegui la migrazione 0138**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0138_sottoargomenti.sql && echo "ok 0138"
```
- **Esito giusto:** l'avviso sulla password (da ignorare), una tabella con una riga (`sottoargomenti | json`), poi `ok 0138`.
- **Se va male:** mandami il messaggio e non andare avanti (la migrazione si può rilanciare).

**B.6 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` per i quattro servizi, senza `ERROR`.

**B.7 Riavvia i servizi**
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api, worker e mcp-specialistica.

**B.8 Aspetta due minuti, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` e `aura-mcp-specialistica` con `(healthy)`.

**B.9 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Vai alla parte C.
- **Se va male:** fai B.10.

**B.10 (solo se B.8 o B.9 vanno male) Torna alla versione di prima**
```bash
sudo git checkout 6b7ea5a && sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- La migrazione 0138 si può lasciare: la versione di prima la ignora.
- Mandami anche l'uscita di `sudo docker compose logs --tail 80 api worker`.

**B.11 Controlla lo spazio per i testi**
```bash
df -h /mnt/contratti /var/lib/docker
```
- **Esito giusto:** almeno **5 GB** liberi (colonna `Avail`) in entrambe le righe.
- **Se va male:** meno spazio: fermati prima di C.4 e mandami l'uscita.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Carica gli elenchi**
In **Archivi → Pacchetti** premi **Carica un pacchetto (.zip)**, scegli `aura-specialistica-2026.12.7.zip` e conferma
l'importazione proposta.
- **Esito giusto:** versione **2026.12.7**; in **Archivi → Argomenti** ci sono anche **Urbanistica** e **Fisco**.
- **Se va male:** mandami il messaggio.

**C.2 Controlla le regioni**
In **Atti → Assistente** scegli **Urbanistica** e apri il menu **Regione**.
- **Esito giusto:** tutte le regioni si possono scegliere; la predefinita resta l'Emilia-Romagna.

**C.3 Prova un sottoargomento**
Scegli **Sicurezza**, poi nel menu accanto **Cantieri**, e fai una domanda.
- **Esito giusto:** sopra la domanda compare `Sicurezza · Cantieri`; le fonti usate riguardano i cantieri.
- **Se va male:** se il menu non c'è, C.1 non è riuscito: mandami la schermata di Archivi → Pacchetti.

**C.4 Avvia lo scaricamento dei testi** (meglio la sera)
In **Archivi → Argomenti** premi **«Aggiorna ora»**.
- **Esito giusto:** il giro è «in corso» e mostra la fase. **Il primo giro dura molte ore**: scarica i testi di migliaia di
  atti con una pausa tra le richieste. Non ricostruire il worker finché non è finito (se succede, riparte da solo).
- L'esito finale sarà **PARZIALE**: è normale, alcuni siti non danno i documenti ai programmi (per esempio le banche
  dati di Bolzano, Lombardia e Veneto) e alcune circolari sono scansioni senza testo.

**C.5 Il giorno dopo, guarda il risultato**
In Archivi → Argomenti apri **«Dettagli per argomento e raccoglitore»**.
- **Esito giusto:** `eurlex_novita` e `portali` con esito OK; `archivio` con molti `scritti`; in Esplora risorse, dentro
  NORMATIVA, le cartelle `09_Urbanistica` e `10_Fisco` e le sottocartelle `3_Regionale_…`.
- **Mandami** i dettagli del giro: servono a togliere o correggere i siti che non rispondono dalla vostra rete.

---

## Da sapere

- **«da verificare»** (1.581 voci, in gran parte circolari antincendio storiche e decreti ministeriali trovati per data nella Gazzetta Ufficiale): nessuna fonte ufficiale ne ha confermato
  la vigenza. L'etichetta **`vigenza_non_certificata`** segna le delibere e le circolari che esistono e non risultano
  superate, ma per le quali nessun sito dichiara la vigenza.
- **`trascrizione_non_ufficiale`**: il collegamento apre un testo ribattuto da un sito privato, non l'atto originale.
- **Da Reteambiente restano fuori**: 2.879 sentenze, interpelli e circolari ministeriali non pubblicati in Gazzetta, sei
  delibere dell'Assemblea legislativa dell'Emilia-Romagna, gli atti che non riguardano l'ufficio (navi, aerei, quote di
  emissione, agricoltura, fondi) e i decreti anteriori al 1986.
- **Scadenze da ricontrollare a gennaio 2027**: testi unici fiscali (si applicano dal 1/1/2027), legge di bilancio 2027,
  accreditamento sanitario (sospensione fino al 31/12/2026), prezzari regionali 2027.
