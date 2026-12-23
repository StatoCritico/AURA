# Aggiornamento del 23/12/2026 – Modulo del RUP: motivazione dal preventivo, pulsanti di conferma, sigle mancanti – istruzioni passo per passo

**Che cosa cambia**

- **Modulo del RUP – motivazione**: sotto la casella c'è **«Proponi la motivazione dal preventivo»**. AURA legge il preventivo,
  i dati del modulo e gli appunti già scritti e propone una bozza, da correggere e accettare. Quello che il preventivo non
  dice resta «[DA COMPLETARE: …]» e il modulo non si invia finché c'è.
- **Pulsanti di conferma dell'ufficio amministrativo** («Conferma l'oggetto» e «Usa questo codice»): bianchi e senza spunta finché
  non si premono, poi azzurri con la spunta. Se si cambia l'oggetto, la spunta sparisce e va confermato di nuovo.
- **Amministrativi senza sigla**: quando un amministratore entra in AURA, una finestra li elenca e permette di assegnare la sigla.
- **Dichiarazioni di conflitto di interessi**: non cambiano. Chi è RUP e DEC ne firma una sola.

**Database:** nessuna migrazione. Nessun cambio al file `.env`. Si ricostruiscono **frontend, api e worker**, più
**mcp-specialistica** per l'aggiornamento della normativa dello stesso giorno, che è compreso qui.

**Se hai già fatto `2026-12-23_normativa_reteambiente_regioni.md`** va bene lo stesso: segui tutti i passi. **Se non l'hai ancora
fatto**, la sua parte B è sostituita da questa; resta da fare la sua **parte C** (elenchi `2026.12.8` e «Aggiorna ora»).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo
che vedi.

---

## Parte A – La fa Claude

Claude controlla che v1 su GitHub sia ancora **3c67b58**, pubblica il commit e ti comunica il suo codice.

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
- **Esito giusto:** una riga che inizia con `3c67b58` oppure `8f2e4ff`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/contratti/motivazione.py`.
- **Se va male:** un conflitto: fermati e mandami l'uscita.

**B.4 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica
```
- **Esito giusto:** `Built` per i quattro servizi, senza `ERROR`.

**B.5 Riavvia i servizi** (se è in corso un giro di «Aggiorna ora», aspetta che finisca)
```bash
sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- **Esito giusto:** `Recreated` / `Started` per i quattro servizi.

**B.6 Aspetta due minuti, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` e `aura-mcp-specialistica` con `(healthy)`.

**B.7 Prova il server senza browser**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Vai alla parte C.
- **Se va male:** fai B.8.

**B.8 (solo se B.6 o B.7 vanno male) Torna alla versione di prima**: al posto di `CODICE` scrivi quello annotato in B.2
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose --profile mcp build mcp-specialistica && sudo docker compose up -d && sudo docker compose --profile mcp up -d mcp-specialistica
```
- Mandami anche l'uscita di `sudo docker compose logs --tail 80 api worker`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Prova l'avviso delle sigle**
Esci da AURA e rientra con un utente amministratore.
- **Esito giusto:** se qualche amministrativo non ha la sigla si apre **Amministrativi senza sigla**; con **Assegna la sigla** la scrivi
  subito. Se le hanno tutti, non compare nulla.

**C.2 Prova la motivazione** (con un utente che è RUP)
In **Contratti → Nuovi affidamenti** apri o crea un modulo in bozza, allega un preventivo in PDF con il testo selezionabile,
scrivi due appunti nella casella **Motivazione** (per esempio «infiltrazioni in corsia da ottobre») e premi **Proponi la
motivazione dal preventivo**.
- **Esito giusto:** entro un minuto e mezzo si apre **Motivazione proposta da AURA**, con il testo e l'elenco di quello che manca.
  **Annulla** lascia tutto com'era; **Usa questo testo** lo mette nella casella.
- **Se va male:** «AURA non è riuscita a scrivere la bozza»: riprova una volta, poi mandami l'uscita di
  `sudo docker compose logs --tail 80 api`.

**C.3 Prova il blocco dell'invio**
Lascia nella motivazione una parte «[DA COMPLETARE: …]» e premi **Invia**.
- **Esito giusto:** la casella diventa rossa con «Completa le parti segnate…».

**C.4 Prova i pulsanti di conferma** (con un utente amministrativo)
In **Contratti → Nuovi affidamenti** apri un affidamento preso in carico, con l'oggetto ancora da confermare.
- **Esito giusto:** **Conferma l'oggetto** è bianco e senza spunta; dopo il clic diventa **Oggetto confermato**, azzurro con la spunta.

---

## Da sapere

- **L'avviso delle sigle** compare a ogni accesso finché ne manca qualcuna, non ricaricando la pagina.
- **La qualità della bozza dipende dagli appunti**: un preventivo dice che cosa si compra, quasi mai perché serve.
- **Scansioni e foto** senza testo: AURA non le legge e lo dice; la motivazione si scrive a mano.
- Ogni richiesta resta nel **Registro IA**, alla voce «Nuovi affidamenti (importi del preventivo e motivazione)».
