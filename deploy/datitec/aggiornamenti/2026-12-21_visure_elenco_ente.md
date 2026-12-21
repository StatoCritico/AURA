# Aggiornamento del 21/12/2026 (sera) – Visure: elenco di tutti gli immobili dell'ente e confronto con il Catasto di AURA – istruzioni passo per passo

**Che cosa cambia**

- In **Patrimonio → Visure**, con il canale «Consultazione personale» e l'accesso come **incaricato dell'ente** (il
  tuo SPID, poi «Cambia utenza» → l'utenza dell'AUSL), la barra della sessione mostra **«per conto di …»**.
- In **Visure → Scarica** c'è in cima il pannello **«Elenco degli immobili dell'ente»** con il pulsante
  **«Leggi l'elenco degli immobili dell'ente»**: AURA percorre **tutte le denominazioni** con cui l'ente compare nella
  pagina degli omonimi e, per ognuna, **tutte le province**. Legge l'elenco degli immobili **senza scaricare documenti**
  e lo confronta con il Catasto di AURA:
  - **già nel Catasto di AURA**;
  - **da abbinare**, con la **sede proposta** (stessa particella già in una sede, oppure indirizzo simile a quello di
    una sede o di un padiglione dello stesso comune);
  - **solo in AURA**, da verificare.
  Con l'elenco AURA chiede anche la **visura per soggetto sintetica** di ogni denominazione in ogni provincia (9
  coppie per l'AUSL), la **legge** (classamento, superfici, rendite, indirizzi, piani), segnala le **differenze da
  validare** con il Catasto di AURA e le riunisce in un **PDF unico** con un segnalibro per denominazione e provincia,
  come quello che mi hai mandato.
  Tutto si salva nella cartella delle visure, sottocartella `_elenco_ente`: **JSON** (per AURA), **CSV** (pulsante
  «Scarica il confronto (CSV)») e **PDF unico** (pulsante «Scarica tutte le visure (PDF unico)»). Con questo accesso la
  visura è solo in PDF (verificato: il portale non dà XML).
- Serve il **codice fiscale dell'ente** in Amministrazione → Profilo dell'ente (o in `PATRIMONIO_CF_ENTE`): AURA
  accetta l'elenco solo se «per conto di» è l'ente.
- Nessuna migrazione. Si ricostruiscono **frontend, api** e il servizio **visure**.

**Provato:** ricognizione sul portale vero (21/12, con il tuo accesso in Chrome: 5 denominazioni, 9 province, 826
righe, nessuna paginazione, nessun XML); lettore delle visure per soggetto sul tuo PDF (11 visure su 11, tutte le unità
tornano con i totali dichiarati); servizio visure (test con il portale finto: «per conto di», più denominazioni,
visure per soggetto), API (confronto, differenze, JSON, CSV e PDF unico), app (pannello e barra), Flutter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – La fa Claude

Quando gli dai il via, Claude controlla che v1 su GitHub sia ancora **d49539a**, pubblica il commit e riallinea
`pj\AURA` del PC. Ti comunica il codice del commit pubblicato.

---

## Parte B – Su datitec

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `d49539a`: **scrivila da parte**.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/patrimonio/elenco_ente.py`.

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

**C.1 Codice fiscale dell'ente**
**Amministrazione → Profilo dell'ente**: controlla che il **codice fiscale** dell'AUSL ci sia; se manca scrivilo e salva.

**C.2 Accesso come incaricato**
**Patrimonio → Visure → Accedi**, canale **Consultazione personale**, entra con SPID; nella pagina dell'Agenzia
«Cambia utenza» → l'utenza dell'AUSL → Conferma; torna alla pagina iniziale dell'area riservata.
- **Esito giusto:** nella barra in alto «… · Consultazione personale · **per conto di AZIENDA …** · …».

**C.3 Elenco degli immobili dell'ente**
**Visure → Scarica** → **Leggi l'elenco degli immobili dell'ente**.
- **Esito giusto:** «Lettura dell'elenco degli immobili in corso», poi «completato»; il pannello mostra quanti immobili
  ha l'Agenzia, quanti sono già nel Catasto di AURA, quanti da abbinare (con quante proposte) e quante unità sono solo
  in AURA, quante **differenze da validare**, quante visure per soggetto lette. Il giro dura parecchi minuti (5
  denominazioni × province, poi 9 visure per soggetto).
- **Scarica tutte le visure (PDF unico)**: un PDF con le 9 visure, un segnalibro ciascuna.
- **Scarica il confronto (CSV)** e aprilo: una riga per immobile con esito, dati catastali, indirizzo, sede abbinata o
  proposta.
- Se compare in arancio «l'elenco sembra diviso in più pagine», mandamelo: va completato.

**Cosa mandarmi:** esiti di B.2, B.6, C.2 e C.3 (i numeri del riepilogo), il CSV e il file JSON del confronto (nella
cartella delle visure, `_elenco_ente`), che contiene anche la ricognizione delle pagine.
