# Aggiornamento del 22/12/2026 – Catasto dell'ente dall'Agenzia e Identifica in tre schede (Mappa, Tabelle, Controlli), nuova sede da una particella, planimetrie e mappe in finestra (migrazione 0133) – istruzioni passo per passo

**Che cosa cambia**

- **Il Catasto si popola dall'Agenzia.** In Visure → Scarica, «Leggi l'elenco degli immobili dell'ente» ha la casella
  **«e popola il Catasto con tutte le unità»** (accesa); per l'elenco già letto c'è **«Popola il Catasto da questo
  elenco»**. Tutte le unità che l'Agenzia intesta all'ente entrano nella tabella catasto con i dati della visura
  (tipo F/T, categoria, classe, consistenza, superficie, rendita, qualità e redditi dei terreni, indirizzo, piano,
  identificativi graffati):
  - quelle già nel catasto di AURA si aggiornano (la sede non cambia);
  - le nuove vanno sulla **sede di ambito NXXX** del loro comune (1XXX, 2XXX…: AURA la crea se manca, come
    raggruppamento), «da associare», con la sede proposta;
  - le poche fuori dai comuni dell'ente restano senza sede (nei Controlli).
  Ripetere il popolamento non raddoppia nulla.
- **Forme delle particelle.** Il servizio dell'Agenzia risponde solo per riquadro: AURA trova i fogli di ogni comune e
  poi le particelle che servono. Lo fa **di notte** (worker, dopo i contorni delle sedi, stessa finestra) oppure
  **subito** con «Cerca adesso le particelle di …» in Identifica (scegli il comune nei filtri). Con la forma AURA
  **propone la sede** il cui punto cade nella particella o a meno di 30 m.
- **Patrimonio → Identifica in tre schede**, con i filtri in alto per tipo (immobili, da reddito, terreni), possesso,
  regione, provincia, ambito e comune:
  - **Mappa**: sedi e particelle del catasto colorate (associate, con proposta, da associare, miste; livelli
    accendibili); clic su una particella del catasto → scheda con le sue unità: **Associa** a una sede, **Nuova
    sede**, **Planimetria/Mappa**, «Togli dalla sede». Con Ctrl il clic va alle particelle del WFS come prima.
  - **Tabelle**: a sinistra le sedi; a destra le unità della sede scelta, quelle proposte per lei e quelle da
    associare dello stesso comune, con «Associa alla sede» e «Togli dalla sede».
  - **Controlli**: sedi senza unità catastali, aree nel contorno che non sono nel catasto, unità non più intestate o
    che l'Agenzia non ha, unità lontane dalla sede, sedi senza punto, proposte da confermare, unità da associare,
    unità fuori dall'area dell'ente; con «Apri sulla mappa» e «Conferma la proposta».
- **Nuova sede da una particella**: codice proposto (primo libero nell'ambito del comune), nome dall'indirizzo, tipo
  edificio o terreno, punto al centro della particella; le unità della particella si associano subito.
- **Planimetrie (fabbricati) e mappe (terreni) in PDF in una finestra separata**, da confrontare con l'ortofoto: se il
  documento è già in archivio si apre subito, altrimenti AURA lo chiede al portale con la sessione Visure aperta per
  conto dell'ente (planimetria in pochi secondi, mappa in circa un minuto). In Visure → Scarica c'è anche **«Scarica
  planimetrie e mappe che mancano»** (tutte le unità, qualche ora). I documenti vanno nella cartella della sede (quelli
  delle unità non associate nella cartella della sede di ambito) e, associando, si copiano nella cartella della sede.
- Associando, la particella entra nel **contorno della sede** sulla mappa.
- Visure → Accedi: corretta la spiegazione della «Consultazione personale» (SPID o CIE, «Cambia utenza»).
- **Database:** migrazione **0133** (colonne nuove della tabella catasto, sede facoltativa solo per le unità fuori
  dall'ente; tabelle `catasto_fogli`, `catasto_particelle`, `catasto_ricerche`). Si ricostruiscono **frontend, api e
  worker**.

**Provato:** migrazione 0133 su MySQL 8.0.46 (due volte, la seconda senza cambiare nulla); servizio WFS dell'Agenzia
dal cloud (fogli di Ravenna a riquadri e particella H199A007600.10 trovata in 3 s); test common, api (popolamento,
dati, forme, associa e dissocia, nuova sede, controlli, planimetria dall'archivio e chiesta al portale), worker,
Flutter (tre schede, filtri, scheda della particella, tabelle, nuova sede, controlli).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male (anche un numero
diverso da quello atteso), fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **5859c77**, pubblica il commit e riallinea `pj\AURA` del PC. Ti
comunica il codice del commit pubblicato.

---

## Parte B – Su datitec

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `5859c77`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.2 Copia di sicurezza delle tabelle che la migrazione tocca** (pochi secondi)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction aura catasto sedi' > ~/copia_aura_2026-12-22.sql && ls -l ~/copia_aura_2026-12-22.sql
```
- **Esito giusto:** l'avviso sulla password (da ignorare) e una riga con il file e la sua dimensione (più di 0).

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `deploy/k8s/sql/0133_catasto_ente.sql` e
  `common/patrimonio/catasto_ricerca.py`.

**B.4 Esegui la migrazione 0133**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0133_catasto_ente.sql && echo "ok 0133"
```
- **Esito giusto:** l'avviso sulla password, una tabella con tre righe: `colonne nuove di catasto | 19`,
  `catasto.sede_id facoltativa | 1`, `tabelle nuove | 3`; poi `ok 0133`.
- **Se va male:** mandami il messaggio (la migrazione si può rilanciare).

**B.5 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.

**B.6 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.

**B.7 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; poi `200`.
- **Se va male:** `sudo git checkout <codice di B.1>`, rifai B.5-B.6, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api`. Le colonne della 0133 non danno fastidio alla versione vecchia.

**B.8 Controlla che l'api raggiunga il servizio delle particelle dell'Agenzia**
```bash
sudo docker exec aura-api python -c "import httpx; print(httpx.get('https://wfs.cartografia.agenziaentrate.gov.it/inspire/wfs/owfs01.php?SERVICE=WFS&REQUEST=GetCapabilities&VERSION=2.0.0', timeout=30).status_code)"
```
- **Esito giusto:** `200`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Popola il Catasto**
**Patrimonio → Visure → Accedi** (Consultazione personale, SPID, «Cambia utenza» → utenza dell'AUSL), poi
**Scarica**. Nel riquadro dell'elenco premi **«Popola il Catasto da questo elenco»**.
- **Esito giusto:** il messaggio «Catasto: N unità nuove (sulle sedi di ambito…), M aggiornate…» con N + M circa 820.
  In Patrimonio → Sedi compaiono le sedi **1XXX … 6XXX** («Ambito … – unità catastali da associare»).

**C.2 Identifica – Mappa**
**Patrimonio → Identifica**.
- **Esito giusto:** in alto i filtri; sotto le schede **Mappa**, **Tabelle (… da associare)**, **Controlli**. Sulla
  mappa per ora poche particelle colorate (le forme arrivano di notte).

**C.3 Cerca subito le forme di un comune**
Nei filtri scegli **Comune: Ravenna**, poi **«Cerca adesso le particelle di Ravenna»**.
- **Esito giusto:** il messaggio «Ricerca … avviata»; dopo qualche minuto la mappa si ricarica con le particelle
  colorate di Ravenna e la riga «ultima ricerca: fatta, N trovate, M mancanti».

**C.4 Associa dalla mappa**
Clic su una particella **viola** (da associare) o **gialla** (con proposta).
- **Esito giusto:** la scheda «Particella …» con le unità; scegli la sede (la proposta è già scelta) e **Associa**:
  la particella diventa verde acqua.

**C.5 Planimetria**
Nella stessa scheda (o nelle Tabelle) premi l'icona del PDF di un fabbricato. Se non è in archivio, **Chiedi**
(serve la sessione di Visure aperta per conto dell'ente).
- **Esito giusto:** dopo pochi secondi si apre una **finestra separata** con la planimetria (consenti i popup del
  sito se il browser li blocca).

**C.6 Tabelle e nuova sede**
Scheda **Tabelle**: scegli una sede a sinistra; a destra le sue unità, quelle proposte e quelle da associare dello
stesso comune. Su un'unità che non ha una sede in AURA, icona **«Crea una sede da questa particella»**.
- **Esito giusto:** il modulo con codice e nome proposti; con «Crea la sede» la sede nasce e l'unità le è associata.

**C.7 Controlli**
Scheda **Controlli**.
- **Esito giusto:** l'elenco con i gruppi (sedi senza unità catastali, proposte da confermare, unità da associare…);
  «Apri sulla mappa» porta la mappa sul punto.

**C.8 (mattina dopo) Ricerca notturna**
```bash
sudo docker compose logs --since 12h worker | grep -i "particelle del catasto"
```
- **Esito giusto:** una riga «Particelle del catasto: N comuni, M particelle nuove».

**Cosa mandarmi:** esiti di B.1, B.4, B.7, B.8 e C.1 (i numeri), più eventuali schermate di Identifica.
