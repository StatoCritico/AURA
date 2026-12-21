# Aggiornamento del 21/12/2026 (sera, 2) – Visure: elenco dell'ente corretto (Forlì, sezioni, graffati), avanzamento e scheda Scarica in due colonne – istruzioni passo per passo

**Che cosa cambia**

- **Elenco dell'ente corretto.** Il primo giro (19:07) dava 1138 immobili invece di circa 820:
  - le unità del **comune di FORLI'** non si leggevano dall'elenco del portale (l'apostrofo nel nome del comune):
    erano le due righe arancioni «la pagina dice 278 immobili, lette 237 righe» e «19 / 17»;
  - circa **300 unità** comparivano **due volte** (una dal portale, una dalla visura per soggetto): per i terreni il
    portale mette nel posto della sezione un numero che non è la sezione (la visura ha «A», «B» o niente);
  - **8 unità graffate** (più particelle) avevano nel portale una particella e nella visura un'altra.
  Ora AURA legge anche le righe di Forlì, tiene a parte quel numero, e riconosce la stessa unità anche senza la
  sezione, con zeri iniziali diversi o da una particella graffata. Sui file del primo giro l'unione dà **823 unità**.
- **Avanzamento:** durante la lettura AURA scrive che cosa sta leggendo («denominazione 2 di 5, provincia RIMINI…»),
  poi «Visura per soggetto 3 di 10…», invece di «0 di 0».
- **Per conto dell'ente** il pulsante «Scarica tutti i miei immobili» non c'è più: l'elenco si legge con «Leggi
  l'elenco degli immobili dell'ente».
- **Scheda Scarica in due colonne** (schermi larghi): a sinistra l'elenco dell'ente, lo scarico in corso e gli esiti;
  a destra l'elenco delle sedi (a tutta altezza) e i tipi di documento. Sugli schermi stretti resta una colonna sola.
- Nessuna migrazione. Si ricostruiscono **frontend, api** e il servizio **visure**.

**Provato:** unione sui tuoi file del primo giro (CSV e PDF unico: 823 unità, nessun doppione, restano solo le 43 di
Forlì che ora si leggono dal portale); servizio visure con il portale finto (comune con l'apostrofo, terreno con il
numero al posto della sezione); test common, API e Flutter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – La fa Claude

Quando gli dai il via, Claude controlla che v1 su GitHub sia ancora **4ca475b**, pubblica il commit e riallinea
`pj\AURA` del PC. Ti comunica il codice del commit pubblicato.

---

## Parte B – Su datitec

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `4ca475b`: **scrivila da parte**.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/patrimonio/elenco_ente.py` e `visure-sister/src/flussi.py`.

**B.3 Ricostruisci frontend e api** (alcuni minuti)
```bash
sudo docker compose build frontend api
```
- **Esito giusto:** `Built` per i due servizi, senza `ERROR`.

**B.4 Ricostruisci il servizio delle visure**
```bash
sudo docker compose --profile visure build visure
```
- **Esito giusto:** `Built`, senza `ERROR`.

**B.5 Riavvia** (le sessioni delle visure aperte si chiudono)
```bash
sudo docker compose up -d && sudo docker compose --profile visure up -d visure
```
- **Esito giusto:** `Recreated` o `Started` per frontend, api e `aura-visure`.

**B.6 Controlla** (aspetta un minuto)
```bash
sudo docker compose --profile visure ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`, c'è `aura-visure`; poi `200`.
- **Se va male:** `sudo git checkout <codice di B.1>`, rifai B.3-B.5, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api` e `sudo docker compose --profile visure logs --tail 60 visure`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Accesso come incaricato** (la sessione di prima si è chiusa con B.5)
**Patrimonio → Visure → Accedi**, canale **Consultazione personale**, SPID, «Cambia utenza» → l'utenza dell'AUSL →
Conferma, torna alla pagina iniziale dell'area riservata.
- **Esito giusto:** nella barra «… · per conto di AZIENDA USL DELLA ROMAGNA · …».

**C.2 Scheda Scarica**
**Visure → Scarica**.
- **Esito giusto:** due colonne: a sinistra «Elenco degli immobili dell'ente» e «3. Scarico», a destra «1. Sedi» con
  l'elenco a tutta altezza e «2. Documenti». Il pulsante «Scarica tutti i miei immobili» non c'è.

**C.3 Rileggi l'elenco**
**Leggi l'elenco degli immobili dell'ente**.
- **Esito giusto:** sotto «3. Scarico» le scritte cambiano («Lettura dell'elenco: denominazione 1 di 5, provincia …»,
  poi «Visura per soggetto 1 di 10 …»), poi «completato». Nel riepilogo **circa 820 immobili dell'Agenzia** (non più
  1138) e **nessuna riga arancione** «elenco forse diviso in pagine».
- **Scarica il confronto (CSV)**: le unità del comune di FORLI' hanno le colonne del portale (Ubicazione, Titolarità…)
  e quelle della visura insieme.

**Cosa mandarmi:** esiti di B.1, B.6, C.2 e C.3 (il numero del riepilogo) e il nuovo CSV.
