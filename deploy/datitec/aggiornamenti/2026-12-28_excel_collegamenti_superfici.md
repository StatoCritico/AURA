# Aggiornamento del 28/12/2026 – Comandi di Excel, collegamenti, superfici – istruzioni passo per passo

**Che cosa cambia**

- **Tabelle**: taglia, copia, incolla, riempi, trascina, annulla, seleziona, nella barra e nel tasto destro. **Filtro automatico** dalla freccia nelle intestazioni.
- **Il doppio clic non apre più la scheda**: entra nella cella. Per la scheda c'è **Vai a scheda**, in alto e nel tasto destro.
- **Un collegamento per ogni pagina**: la catena in alto a destra lo copia. Le e-mail di AURA portano alla pagina giusta.
- **Elenco delle sedi** (Manutenzione, Prev. incendi, Energia): ospedali e distretto, dalla superficie interna più grande.
- **Patrimonio → Sedi**: nella scheda di una sede c'è anche **Superfici**.

Nessuna migrazione e nessuna riga nuova nel `.env`. Si ricostruiscono **frontend, api e worker**.

---

## Parte A – Già fatta da Claude

Pubblicata su GitHub il 30/12/2026, sopra la BIM seconda parte (`86bbfc0`).

## Parte B – Su datitec (SSH)

**Prima di cominciare:** la BIM seconda parte (`2026-12-26_bim_seconda_parte.md`) deve essere finita, **migrazioni comprese**. Questa non ha migrazioni sue.

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `86bbfc0 BIM, seconda parte…`.
- **Se vedi già la versione nuova** («Tabelle con i comandi di Excel…»): il codice è arrivato con un `git pull` precedente. Va bene: salta B.2.
- **Se vedi un altro codice** (per esempio `c0f846d`): fermati e mandamelo, manca un aggiornamento prima.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.
- **Se va male:** fermati e mandami il messaggio.

**B.3 Ricostruisci api e worker** (qualche minuto; lascialo finire)
```bash
sudo docker compose build api worker
```
- **Esito giusto:** due righe `Built`, senza `ERROR`.
- **Se va male:** mandami le ultime righe; AURA continua a funzionare com'era.

**B.4 Ricostruisci il frontend, da solo** (15-20 minuti; comprende i test)
```bash
sudo docker compose build frontend
```
- **Esito giusto:** `Built`.
- **Se resta fermo alcuni minuti su «Compiling lib/main.dart»:** è normale, lascialo lavorare.
- **Se cade la connessione SSH:** rientra e ripeti lo stesso comando.
- **Se si ferma con `ERROR`:** niente è cambiato in AURA. Mandami le ultime 30 righe.

**B.5 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.

**B.6 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se va male:** B.7.

**B.7 (solo se B.6 va male) Torna alla versione di prima**: al posto di `CODICE` scrivi quello di B.1
```bash
sudo git checkout CODICE && sudo docker compose build api worker && sudo docker compose build frontend && sudo docker compose up -d && sudo git checkout v1
```

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Patrimonio → Sedi**: trascina il mouse su sei celle, premi Ctrl+C, apri Excel e premi Ctrl+V.
- **Esito giusto:** in Excel ci sono le stesse sei celle, nelle loro righe e colonne.
- **Se il browser chiede il permesso per gli appunti:** premi Consenti.

**C.2 Doppio clic** su una denominazione, poi Esc.
- **Esito giusto:** si entra nel testo della cella e la scheda non si apre. Con Esc non cambia niente.

**C.3 Tasto destro** sulla stessa cella → **Vai a scheda**.
- **Esito giusto:** si apre la scheda di quella sede.

**C.4 Superfici**: nella scheda premi **Superfici**, poi un numero del disegno.
- **Esito giusto:** resta acceso solo quello che misura e la voce è evidenziata nell'elenco. Leggi le definizioni: dimmi se una non corrisponde a come le usate.

**C.5 Collegamento**: premi la catena in alto a destra. Esci da AURA, incolla l'indirizzo nella barra del browser, premi Invio e fai l'accesso.
- **Esito giusto:** arrivi alla scheda Superfici della stessa sede.
- **Se arrivi ad AURA-Home:** mandami l'indirizzo copiato e dimmi se sei entrato con Keycloak.

**C.6 Filtro**: in Sedi → Elenco premi la freccia di **Categoria**, togli «(Seleziona tutto)», spunta «ospedale», OK.
- **Esito giusto:** solo gli ospedali. Per togliere il filtro: freccia → Cancella filtro.

**C.7 Annulla**: scrivi una nota di prova in una cella vuota di «Note», premi Invio, poi Ctrl+Z.
- **Esito giusto:** compare «Salvato» e dopo Ctrl+Z la cella torna vuota.
- **Se va male:** cancella la nota a mano con Canc e mandami la riga di errore.

**C.8 Collegamento del BIM**: apri un'e-mail di avviso di una segnalazione BIM, se ne hai una, e premi il collegamento.
- **Esito giusto:** si apre BIM → Cantiere e BCF sulla segnalazione. Vale anche per le e-mail già ricevute.

**C.9 Energia → Sedi**, poi Manutenzione e Prev. incendi.
- **Esito giusto:** Ospedali e Distretto accesi, Territorio spento, sedi dalla più grande.
- **Le sedi senza superficie** stanno in fondo.

**Cosa mandarmi:** esiti di B.1, B.6, C.5 e quello che non torna.
