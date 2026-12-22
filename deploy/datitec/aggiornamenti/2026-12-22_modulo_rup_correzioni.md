# Aggiornamento del 22/12/2026 – Correzioni al modulo del RUP (migrazione 0139) – istruzioni passo per passo

**Che cosa cambia**

- **Preventivi** subito dopo il DEC/DL: caricato il file, AURA lo legge e compila gli importi che trova.
- **Date** con tre caselle (giorno, mese, anno): data per eseguire le prestazioni e scadenza con le opzioni.
- **DEC/DL** in rosso finché manca; **CUP** facoltativo; **IVA** 4, 5, 10, 22%; sconto anche come **Offerta a PU**
  (totale senza IVA, con gli oneri solo se li comprende la base d'asta).
- **CPV** proposto dal RUP (obbligatorio); **oneri e manodopera** maggiori di zero in L, S e F con posa; oggetto **completo** dal RUP, **compatto** dall'ufficio amministrativo.
- **Respingi**: motivo obbligatorio, e-mail al RUP, affidamento in rosso in cima al suo elenco.
- **Archivi → Argomenti → «Aggiorna ora»**: barra e contatore dell'avanzamento, con l'atto che AURA sta leggendo.
- **Archivi → Pacchetti**: importando i soli elenchi normativi non compare più l'elenco «manca la checklist».
- **Campi non modificabili** più scuri per gli amministrativi.

**Database:** migrazione **0139** (due colonne nuove, facoltative). Nessun cambio al file `.env`. Si ricostruiscono
**frontend, api e worker**.

**Se hai già installato la versione 75c4b95** (stesso aggiornamento, prima delle ultime precisazioni): in B.2 vedrai
`75c4b95`; fai B.3, salta B.4 e continua da B.5.

**Prima di cominciare:** se non hai ancora installato `2026-12-22_normativa_regioni.md` (migrazione 0138), segui prima
quel file fino in fondo: il suo `git pull` scarica anche questo aggiornamento. Poi qui parti da **B.4**.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il
testo che vedi.

---

## Parte A – L'ha fatta Claude

Il commit è pubblicato su v1 e `pj\AURA` del PC è allineato.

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
- **Esito giusto:** una riga che inizia con `b76b4ec`.
- **Se va male:** se inizia con `6b7ea5a` manca l'aggiornamento della normativa: leggi «Prima di cominciare». Con un altro
  codice fermati e mandami la riga.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0139_proposte_cpv_offerta.sql`.
- **Se va male:** un conflitto: fermati e mandami l'uscita.

**B.4 Esegui la migrazione 0139**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0139_proposte_cpv_offerta.sql && echo "ok 0139"
```
- **Esito giusto:** l'avviso sulla password (da ignorare), una tabella con due righe (`cpv_rup` e `importo_offerto`), poi `ok 0139`.
- **Se va male:** mandami il messaggio e non andare avanti (la migrazione si può rilanciare).

**B.5 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe; AURA continua a funzionare con la versione di prima.

**B.6 Riavvia i servizi**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker. Se era in corso un «Aggiorna ora», riparte da solo.
- **Se va male:** mandami il messaggio.

**B.7 Aspetta due minuti, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`.
- **Se va male:** fai B.8.

**B.8 (solo se B.7 va male) Torna alla versione di prima**
```bash
sudo git checkout b76b4ec && sudo docker compose build frontend api worker && sudo docker compose up -d
```
- La migrazione 0139 si può lasciare: la versione di prima la ignora.
- Mandami anche l'uscita di `sudo docker compose logs --tail 80 api worker`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Il modulo del RUP** – Contratti → Nuovi affidamenti → **Nuovo affidamento**, categoria **L**.
- **Esito giusto:** DL e CPV sono in rosso; sotto c'è subito **Preventivi**; date con giorno, mese, anno; IVA 22%.
- **Se va male:** mandami una schermata.

**C.2 Il preventivo** – **Allega il preventivo** con un PDF che contiene testo (non una scansione).
- **Esito giusto:** «AURA sta leggendo il preventivo…», poi gli importi trovati compaiono nella sezione Importi. Controllali.
- **Se va male:** mandami il messaggio che compare e, se puoi, il preventivo.

**C.3 Il CPV** – scrivi l'oggetto completo, poi **Scegli** accanto a «CPV proposto dal RUP».
- **Esito giusto:** le proposte compaiono in pochi secondi; se il modello risponde, compare anche «Mostra le proposte affinate da AURA».
- **Se va male:** dimmi dopo quanti secondi e che cosa vedi.

**C.4 Il respinto** – invia il modulo; da amministrativo **Prendi in carico**, poi **Respingi** scrivendo il motivo.
- **Esito giusto:** compare l'indirizzo a cui parte l'e-mail; il RUP la riceve entro qualche minuto e trova l'affidamento
  in rosso, **Respinto**, in cima al suo elenco.
- **Se va male:** fai C.6.

**C.5 L'avanzamento** – Archivi → Argomenti → **Aggiornamento e distribuzione** → **Aggiorna ora** (meglio la sera).
- **Esito giusto:** «Giro in coda», poi entro un minuto «Passo … di 5» con la barra e il contatore che sale.
- **Se va male:** mandami una schermata.

**C.6 (solo se l'e-mail non arriva) Guarda la coda delle e-mail**, su datitec
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura -e "SELECT created_at, destinatario, LEFT(oggetto,50) AS oggetto, stato, tentativi, LEFT(errore,120) AS errore FROM notifiche_email ORDER BY created_at DESC LIMIT 10"'
```
- **Come si legge:** `INVIATA` = partita (guarda anche nella posta indesiderata); `DA_INVIARE` o `ERRORE` = la colonna
  `errore` dice perché; nessuna riga «affidamento respinto» = non è stata creata. Mandami la tabella.
