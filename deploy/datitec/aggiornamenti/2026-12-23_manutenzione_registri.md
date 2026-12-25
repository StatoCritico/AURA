# Aggiornamento del 25/12/2026 – Manutenzione: autorizzazioni, impianti e documenti; tabelle da scaricare (migrazioni 0160-0168) – istruzioni passo per passo

**Che cosa cambia**

- **Manutenzione** in otto gruppi: **Sedi** (Sedi, Padiglioni), **Fascicolo** (tutte le scadenze, fascicolo di una sede o di un padiglione), **Nuovi
  impianti**, **Autorizzazioni** (AUA ed emissioni; scarichi, fosse e pozzi), **Impianti elettrici** (Ascensori,
  Impianti di terra, ATEX, illuminazione di emergenza, rivelazione incendi, quadri, scariche atmosferiche, UPS e gruppi elettrogeni), **Impianti meccanici** (INAIL, PED, Apparecchi di sollevamento, CRITER,
  F-gas, UTA), **Sanità** (Locali medici, Acque a uso umano, Registro eventi, Accreditamento: solo la voce), **Referenti**.
- **Legionella**: frequenze della DGR 828/2017, importazione dei rapporti di prova in PDF, registro eventi in Excel.
- **Locali medici**: solo planimetrie e verbali. **F-gas**: anche le dichiarazioni annuali.
- **Barra di sinistra**: Contabilità e BIM stanno subito dopo Procedimento.
- **Referenti**: richieste di sottoscrizione dei locali medici per e-mail, solo dove si scrive la data.
- **Impianti censiti**: mappatura e documenti, con l'elenco di quelli che mancano. Le verifiche periodiche restano nel gestionale tecnico.
- **Pratiche degli edifici** (AUA, scarichi, INAIL, CRITER, acque): in AURA, con le scadenze.
- **Documenti**: AURA legge le cartelle di ogni ambito (`Ascensori`, `AUA`, `Illum`, `IRAI`, `Legionella`, `LocaliUsoMedico`, `Quadri`,
  `Scariche_atm`, `UPS_GE`, `UTA`) e mostra PDF e DWG sede per sede. La cartella `VVF` è in **Prev. incendi → Documenti VVF**.
  Documenti e pratiche degli impianti di terra si salvano nella cartella distinta `ImpiantiTerra`, creata al primo documento;
  quelli dei luoghi con pericolo di esplosione nella cartella nuova `ATEX`.
- **Patrimonio → Ambiti**: colonna nuova **U.O. di riferimento**.
- **Energia**: scheda nuova Cabine e depositi, prima di CER. **Sedi** di Manutenzione: simbolo con lo stato delle scadenze, anche sulla mappa.
- **Ogni tabella** si scarica in Excel, LibreOffice e CSV, solo con il permesso «Usa»; se a video c'è solo una parte delle righe, AURA chiede quali.
- **Assistente specialistico, correzione:** l'aggiornamento degli archivi teneva occupato il database per tutto lo scarico dei file. Ora salva atto per atto e
  non tiene niente aperto mentre aspetta un sito.
- **Database:** migrazioni **0160-0168**: tabelle nuove e una colonna facoltativa. Si ricostruiscono **frontend, api e worker**.
- **Chi le vede:** le schede nuove nascono con il permesso che ogni gruppo ha su Manutenzione → Sedi (passo C.1).
- Sito di documentazione: guida, novità e installazione aggiornate.

**Provato nel cloud:** migrazioni su MySQL 8 anche ripetute, test di common, api e Flutter, pagine aperte in Chrome con dati finti.
**Da provare qui:** le cartelle vere degli ambiti e la lettura dei rapporti di prova veri (parte C): nel cloud è provata solo su rapporti inventati.

**Prima di cominciare:** le cartelle degli ambiti stanno su condivisioni di rete diverse da `CONTRATTI`: vanno montate su datitec dall'IT
(passo B.3). Si può fare anche dopo: finché manca, AURA funziona e le pagine «Documenti» mostrano un avviso.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; altrimenti fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude, dopo il tuo via
Controlla la versione di v1 su GitHub, pubblica il commit, riallinea `pj\AURA` del PC e ti dà il codice del commit.

---

## Parte B – Su datitec (SSH)

**B.1 Annota la versione installata**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che comincia con `65f8b9a` (BIM): **scrivila da parte**, serve per tornare indietro.
- **Se il codice è un altro:** fermati e mandami la riga: prima va finito l'aggiornamento precedente
  (`2026-12-24_bim.md`, che viene dopo Procedimento, Contabilità e Prezzi).

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0168_registro_eventi_referenti.sql`.

**B.3 Le condivisioni degli ambiti** (se non sono pronte salta il passo: si fa in seguito, ripetendo solo B.3 e B.8)

**B.3.1** Su un PC dell'ufficio che vede il disco (per esempio `T:`), apri il **Prompt dei comandi** e scrivi:
```bat
net use
```
- **Esito giusto:** accanto a `T:` c'è il percorso di rete, `\\server\condivisione`. Scrivilo da parte. Ripeti per ogni ambito che ha un altro
  disco.

**B.3.2** Chiedi all'IT di montare ogni condivisione su datitec, **in lettura e scrittura, con uid e gid 10001** (come `CONTRATTI`), in una
sottocartella di `/mnt/archivi`, per esempio `/mnt/archivi/rimini`.

**B.3.3** Controlla su datitec:
```bash
ls /mnt/archivi/*
```
- **Esito giusto:** si vedono le cartelle che vedi dal PC. Se è vuoto o dà errore, fermati e avvisa l'IT.

**B.3.4** Apri il file delle impostazioni:
```bash
sudo nano /srv/aura/.env
```
Aggiungi in fondo una riga sola, con i tuoi percorsi e un «;» fra un ambito e l'altro, poi salva (Ctrl+O, Invio, Ctrl+X):
```
AURA_ARCHIVI_RETE='\\server\condivisione=/mnt/archivi/rimini;\\altroserver\condivisione=/mnt/archivi/cesena'
```
- Gli apici servono: senza, le barre si perdono.

**B.4 Controlla che ci sia la colonna del percorso (migrazione 0137)**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N aura -e "SHOW COLUMNS FROM ambiti LIKE \"percorso_manutenzione\""'
```
- **Esito giusto:** una riga che comincia con `percorso_manutenzione` (l'avviso sulla password si ignora).
- **Se non esce nulla:** fermati e scrivimi: manca un aggiornamento precedente.

**B.5 Ferma il worker** (se sta aggiornando gli archivi dell'assistente tiene occupato il database e le migrazioni resterebbero ferme)
```bash
sudo docker compose stop worker
```
- **Esito giusto:** `Stopped`. Riparte da solo in B.8; un aggiornamento interrotto torna in coda e riprende.

**B.6 Esegui le nove migrazioni**
```bash
for f in 0160_autorizzazioni 0161_inail 0162_criter_fgas_cabine 0163_aua_scarichi 0164_locali_medici_acqua 0165_documenti_nuovi_impianti 0166_ambiti_struttura 0167_impianti_tecnici 0168_registro_eventi_referenti; do sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/$f.sql > /dev/null && echo "ok $f" || { echo "FERMO su $f"; break; }; done
```
- **Esito giusto:** nove righe `ok …`, da 0160 a 0168.
- **Se esce `FERMO su …`:** mandami il messaggio sopra quella riga. Le migrazioni si possono rilanciare.

**B.7 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.

**B.8 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.

**B.9 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; poi `200`.
- **Se va male, torna indietro:** `sudo git checkout <codice di B.1>`, rifai B.7 e B.8, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api`. Le tabelle nuove non danno fastidio alla versione vecchia.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Permessi**
**Amministrazione → Gruppi**: sotto Manutenzione, Prev. incendi ed Energia controlla le schede nuove; metti **Inattivo** dove non servono.
- **Esito giusto:** le schede nuove hanno lo stesso permesso di «Sedi».

**C.2 Ambiti**
**Patrimonio → Ambiti**: in ogni riga scrivi **Percorso documenti manutenzione**, cioè il percorso di
rete della cartella che contiene `Ascensori`, `AUA`, `VVF`… (per esempio `\\server\condivisione\AttivTecniche\RIMINI`), scegli
la **U.O. di riferimento** e premi **Salva**.
- **Esito giusto:** «Salvato»; ricaricando, i valori restano. Se l'elenco delle U.O. è vuoto, vanno prima inserite in Amministrazione →
  Strutture organizzative.

**C.3 Documenti**
**Manutenzione → Impianti elettrici → Quadri elettrici → Documenti**.
- **Esito giusto:** le sedi con codice e nome. Aprine una: si vedono PDF e DWG; un PDF si apre, un DWG si scarica. In fondo ci sono le cartelle
  senza una sede.
- **Se compare un avviso** sul percorso o sulla cartella mancante: mandamelo com'è.
- **Se una sede manca** ma la sua cartella è fra quelle senza sede: il codice nel nome non è fra quelli di Patrimonio → Sedi. Mandami il nome.

**C.3 bis Impianti di terra**
**Manutenzione → Impianti elettrici → Impianti di terra → Documenti**.
- **Esito giusto:** un avviso per ogni ambito dice che manca la cartella `ImpiantiTerra`: è nuova. AURA la crea al primo documento caricato
  su un impianto di terra; se vuoi, creala tu. Vale lo stesso per **ATEX** e la cartella `ATEX`.

**C.4 Vigili del fuoco**
**Prev. incendi → Documenti VVF**: come C.3, per la cartella `VVF`.

**C.5 Un oggetto di prova**
**Manutenzione → Impianti elettrici → UPS e gruppi elettrogeni → Macchine**: aggiungi una riga (sede, tipo UPS) e salva.
- **Esito giusto:** «Salvato»; in fondo alla riga «Documenti mancanti» dice «dichiarazione di conformità, libretto».

**C.6 Carica e togli un documento**
Apri la scheda singola della riga di prova, in fondo **Carica documenti…** e scegli un PDF di prova. In «Dove» controlla la cartella proposta.
- **Esito giusto:** il file compare nell'elenco e in quella cartella; se il tipo è «libretto», non è più fra i mancanti. Poi **Togli**, spunta **Cancella anche il file dalla cartella** e conferma:
  il file sparisce da entrambe le parti. Senza la spunta il file resta.

**C.7 Scaricamento**
In tre pagine con una tabella a tua scelta premi **Scarica** e prova Excel, LibreOffice e CSV.
- **Esito giusto:** il file contiene tutte le righe filtrate. Con un utente che ha solo «Mostra» il pulsante è disattivato.
  RUP e utenti si scaricano solo da amministratore.

**C.8 Scadenze e fascicolo**
**Manutenzione → Fascicolo**.
- **Esito giusto:** l'elenco di tutte le scadenze, con quelle di Prev. incendi. All'inizio ci sono solo quelle: gli altri registri sono vuoti.

**C.9 Doppio clic**
**Manutenzione → Sedi**: doppio clic su una sede. Poi **Padiglioni**: un clic su una sede a sinistra, doppio clic su un padiglione a destra.
- **Esito giusto:** ogni volta si apre il fascicolo giusto. **Scarica il fascicolo** è attivo se la sede ha almeno una riga nei registri, e dà uno ZIP con
  l'indice in Excel. **Tutte le scadenze** torna all'elenco generale.

**C.10 Rapporti della legionella**
**Manutenzione → Sanità → Acque a uso umano → Importa rapporti**: scegli l'ambito, apri la cartella di un campionamento e premi **Leggi**. **Non importare ancora.**
- **Esito giusto:** per ogni PDF si vedono data, punto, legionella e temperatura uguali a quelli del rapporto. Confrontane almeno tre, uno positivo.
- **Se un valore è sbagliato o manca:** mandami quel PDF e scrivi quale valore.
- Se i valori sono giusti: scegli la sede, premi **Importa** e controlla le schede **Campagne** e **Campioni**.

**C.11 Registro eventi**
**Manutenzione → Sanità → Registro eventi → Registro in Excel**: scegli la sede e **Importa un registro…** con il foglio dell'ospedale.
- **Esito giusto:** l'anteprima elenca gli eventi e gli avvisi sulle date da controllare. Conferma, correggi in **Eventi**, poi **Scarica il registro**: il foglio ha le stesse
  colonne.

**C.12 Referenti**
**Manutenzione → Referenti**: prima aggiungi una planimetria in **Sanità → Locali medici**; poi una riga con la stessa sede, il tuo nome e **la tua e-mail**; in **Prossima richiesta il** metti la data di domani. Salva.
- **Esito giusto:** domani, dopo le 7, ti arriva l'e-mail con il modulo da firmare in PDF e in **Richieste di sottoscrizione** c'è una riga «inviata».
- **Se non arriva:** guarda **Stato** e **Motivo** della riga e mandameli. Se non c'è nessuna riga, manca la posta dell'ente in Amministrazione.
- Poi chiudi la riga di prova. Metti le date vere solo quando gli indirizzi sono controllati: da lì le e-mail partono da sole.

**C.13 Righe visibili o tutte**
In un elenco lungo che a video è tagliato premi **Scarica**.
- **Esito giusto:** AURA chiede se vuoi le righe visibili o tutte.

**C.14 Archivi dell'assistente specialistico**
**Archivi → Argomenti → Aggiorna ora**. Aspetta cinque minuti, poi su datitec:
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -e "SELECT COUNT(*) FROM information_schema.innodb_trx WHERE trx_started < NOW() - INTERVAL 2 MINUTE"'
```
- **Esito giusto:** `0`, mentre l'aggiornamento va avanti. Ripeti il comando quando lo stato dice «archivio dei file»: ancora `0`.
- **Se è 1 o più:** mandami il numero e la fase scritta in Archivi → Argomenti.

**Cosa mandarmi:** la riga di B.1, l'esito di B.6 e B.9, gli avvisi di C.3 e C.4, l'esito di C.10 e di C.14.
