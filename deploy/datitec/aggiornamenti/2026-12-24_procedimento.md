# Aggiornamento del 24/12/2026 – Voce «Procedimento» (migrazione 0153) – istruzioni passo per passo

**Che cosa cambia**

- Voce nuova **Procedimento**, fra Atti e Manutenzione. Scegli un contratto e vedi: **Fasi** (necessarie, fatte, saltate), **Attività** in sequenza,
  **Corrispondenza** in ingresso e in uscita, **Protocollo**, **Riepilogo economico**, **CRE e collaudo**, **Collegamenti** con gli incarichi.
- La corrispondenza si ricostruisce da sola dalle cartelle dei contratti. Il collegamento al protocollo di Maggioli è pronto
  ma va configurato con i dati dell'IT (parte D).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **02e8602**, pubblica il commit su GitHub, riallinea `pj\AURA` e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Con `02e8602` o `fd14612`** (Affitti già installato): scrivila da parte e vai a B.2, saltando B.3.
- **Con `7a15c07`** (Affitti non ancora installato): scrivila da parte. Il codice nuovo porta anche Affitti, quindi fai anche B.3.
- **Con un altro codice:** fermati e mandami la riga: prima vanno fatte le migrazioni precedenti.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 (solo se in B.1 c'era `7a15c07`) Migrazione di Affitti**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0200_affitti.sql
```
- **Esito giusto:** `tabelle 14`, `indici 23`, `tassi 6`, `server_istat 1`, `gruppo_patrimonio 1`.
- **Se va male:** fermati e mandami il testo. Si può rilanciare.

**B.4 Migrazione di Procedimento**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0153_procedimento.sql
```
- **Esito giusto:** otto righe, tutte `OK`. L'avviso sulla password si ignora. Si può rilanciare.
- **Se vedi** `MANCA` o `ERROR`: fermati e mandami il testo.

**B.5 Ricostruisci i servizi** (alcuni minuti)
```bash
sudo docker compose --profile mcp build frontend api worker mcp-protocollo
```
- **Esito giusto:** `Built` per i quattro servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe e **non** fare B.6: AURA continua a girare con la versione di prima.

**B.6 Riavvia**
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-protocollo
```
- **Esito giusto:** `Started` anche per `aura-mcp-protocollo`, senza errori.

**B.7 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se va male:** B.9.

**B.8 Dopo un quarto d'ora, controlla la corrispondenza**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -t aura' <<< "SELECT COUNT(*) AS lettere, SUM(verso='E') AS ingresso, SUM(verso='U') AS uscita, SUM(da_verificare) AS da_verificare FROM corrispondenza WHERE esclusa=0; SELECT ultimo_giro, messaggio FROM protocollo_impostazioni;"
```
- **Esito giusto:** un numero di lettere maggiore di zero e un ultimo giro di pochi minuti fa.
- **Se le lettere sono 0:** le cartelle dei contratti non sono ancora state lette dalla ricerca nei documenti, o sono vuote. Mandami il risultato.

**B.9 (solo se B.7 va male) Torna alla versione di prima**: al posto di `CODICE` scrivi quello annotato in B.1
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo docker stop aura-mcp-protocollo && sudo git checkout v1
```
- Mandami anche `sudo docker compose logs --tail 80 api`. Le tabelle nuove non danno fastidio alla versione vecchia.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Fasi**: Procedimento → Scegli → un contratto di lavori che conosci bene.
- **Esito giusto:** la tabella delle fasi. Tocca una fase con documenti: a destra ci sono i file, e un clic apre il PDF.
- Le fasi vuote non necessarie non compaiono. «Mostra le non necessarie» le riapre, se devi cambiarne una.
- **Guarda con attenzione** le fasi «Saltata»: dimmi quali secondo te sono sbagliate, così correggo la regola.

**C.2 Attività**: stessa pagina, scheda Attività, prima «Per data» poi «Per fase».
- **Esito giusto:** documenti, lettere e atti in ordine; per fase si vedono le fasi saltate al loro posto.

**C.3 Corrispondenza**: scorri la tabella, tocca una riga.
- **Esito giusto:** si apre la lettera. Prova con la matita a correggere una riga «da verificare»: la correzione resta dopo «Aggiorna ora».

**C.4 Riepilogo economico**: confronta contratto, SAL e pagato con i tuoi. Se manca una variante premi **Aggiungi**.

**C.5 Certificati**: Amministrazione → Pacchetti → `aura-certificati-2026.12-1.zip` → Applica il pacchetto (0 errori). Poi Procedimento → CRE e collaudo:
scrivi le date che mancano e premi **Redigi**.
- **Esito giusto:** si apre una bozza con oggetto, operatore, CIG, importi e date già scritti. Il testo è di partenza: correggilo con quello dell'ufficio.

**C.6 Collegamenti**: su un contratto di lavori premi **Collega un incarico**, scegli il ruolo e l'incarico.
- **Esito giusto:** il ruolo diventa «Coperto»; toccando l'incarico si passa al suo contratto, dove compare il lavoro.

**C.7 Permessi**: Amministrazione → Organizzazione → Gruppi, voce Procedimento. Le schede nascono con i permessi di Contratti e di «I miei atti»: controlla
che vadano bene. La corrispondenza si vede comunque solo per i propri contratti; tutta solo Admin e Amministrativi.

---

## Parte D – Protocollo (quando l'IT risponde)

**D.1 Chiedi all'IT o a Maggioli**: conferma del prodotto (J-Iride / Sicr@Web, servizio «Protocollo Iride compatibile»); indirizzo del WSDL; codice
amministrazione e AOO; il CID; che datitec possa raggiungere quell'indirizzo; un'utenza **di sola lettura, limitata alle unità operative dell'ufficio
tecnico**.
- **Perché limitata:** AURA si collega con quell'unica utenza. Chiunque cerchi un numero in AURA vede ciò che vede lei, non ciò che vedrebbe entrando
  nel protocollo con il proprio nome.

**D.2 Prova**: Archivi → Server MCP → Protocollo, riquadro «Collegamento al protocollo». Scrivi i dati, un numero di protocollo che conosci con il suo anno, e
premi **Salva e prova**.
- **Esito giusto:** «Il servizio risponde», e la data del numero è quella vera.
- **Se va male:** mandami il messaggio. Non scrivermi mai CID o password.

**D.3 Prova un numero di un altro ufficio** in Procedimento → Protocollo.
- **Esito giusto:** non lo trova. Se lo trova, l'utenza vede troppo: falla limitare prima di D.4.

**D.4 Accendi** l'interruttore di quel riquadro: la corrispondenza comincia a confrontarsi con il protocollo.

**L'assistente** è già collegato (interruttore del server MCP acceso): chi lo usa può leggere la corrispondenza di tutti i contratti, come deciso il 24/12. Fino a
D.4 usa solo quella ricavata dalle cartelle.

**Cosa mandarmi:** esiti di B.1, B.4 e B.8; le fasi sbagliate di C.1; una schermata di C.4.
