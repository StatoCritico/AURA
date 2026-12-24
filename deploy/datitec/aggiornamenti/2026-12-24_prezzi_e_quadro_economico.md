# Aggiornamento del 24/12/2026 – Quadro economico, Riepilogo, prezzi e prezzari regionali (migrazioni 0176-0178) – istruzioni passo per passo

**Prima servono** Procedimento (0153) e Contabilità (0170-0175), già installati.

**Che cosa cambia**

- **Procedimento → Quadro economico**, prima scheda: si crea prima dell'appalto, nella tabella o con il modello Excel, e poi si collega al contratto.
- **Riepilogo**, la stessa scheda in Procedimento (al posto di «Riepilogo economico») e in Contabilità (al posto di «Quadro economico»): mette ogni fattura in una voce del quadro e verifica
  separatamente lavori e somme a disposizione. Le economie da ribasso allargano il limite delle somme a disposizione.
- **Revisione prezzi**, uguale nelle due voci: adeguamento 2026, revisione, indici TOL.
- **Contabilità → Prezzari**: albero per categorie e scheda **Aggiornamenti**, che controlla i siti di tutte le Regioni la domenica dalle 3. Le edizioni superate restano.
- Campo nuovo **Prezzario** nei contratti: affidamenti, accordi quadro, gare e contratti applicativi.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Pubblica il commit su GitHub sopra **8461925** (Contabilità), riallinea `pj\AURA` e ti dà il codice nuovo.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `8461925`: scrivila da parte, serve per tornare indietro.
- **Se vedi** `3c15685`: Contabilità non è ancora installata. Fai prima la parte B di `2026-12-23_contabilita.md`, **ma salta il suo passo B.2** e al suo posto usa il comando qui sotto, che scarica
  solo Contabilità; poi torna qui.
```bash
sudo git fetch && sudo git merge --ff-only 8461925
```
- **Con un altro codice:** fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 Esegui le tre migrazioni**
```bash
for f in deploy/k8s/sql/017[6-8]_*.sql; do echo "== $f"; sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < "$f" || break; done
```
- **Esito giusto:** tre blocchi, `0176`, `0177` e `0178`, e in tutte le tabelle solo `OK`. L'avviso sulla password si ignora. Si può rilanciare.
- **Se compare** `ERROR` o `MANCA`: fermati e mandami tutto il testo. Le tabelle nuove non danno fastidio alla versione vecchia.

**B.4 Ricostruisci i servizi** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe e **non** fare B.5: AURA continua a girare con la versione di prima.

**B.5 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started`, senza errori.

**B.6 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; in fondo `200`.
- **Se va male:** al posto di `CODICE` scrivi quello di B.1 e lancia il comando qui sotto; poi mandami `sudo docker compose logs --tail 80 api worker`.
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo git checkout v1
```

**B.7 Se usi il server MCP della contabilità**, ricostruisci anche quello
```bash
sudo docker compose --profile mcp build mcp-contabilita && sudo docker compose --profile mcp up -d mcp-contabilita
```
- **Esito giusto:** `Started` per `aura-mcp-contabilita`. Se non l'hai mai installato, salta il passo.

---

## Parte C – Nel browser (Ctrl+F5), da amministratore

**C.1 Permessi**: **Amministrazione → Organizzazione → Gruppi**. **Riepilogo** ha già il permesso delle due schede che sostituisce. Controlla **Quadro economico** e **Revisione prezzi** di Procedimento:
per i RUP metti **Usa**.

**C.2 Prezzari**: **Contabilità → Prezzari → Aggiornamenti**, accendi **Emilia-Romagna** e aspetta qualche minuto.
- **Esito giusto:** «Edizione 2026 · fra i prezzari · 23.170 voci»; in **Prezzari → Categorie** si apre l'albero. Per conservare anche le altre Regioni premi **Accendi tutte le Regioni**: ci vogliono alcune ore.
- **Se dice che il sito non risponde:** mandami il messaggio. Per **Friuli Venezia Giulia** e **Umbria** premi **Controlla ora** e mandami l'esito: dal mio ambiente quei due siti non rispondono.
- Gli avvisi arrivano a chi scegli in **Amministrazione → Organizzazione → Destinatari delle e-mail → Prezzari regionali**; senza scelte, al gruppo Tecnici.

**C.3 Prezzario del contratto**: apri un accordo quadro in **Contratti**, scheda **Dati**, campo **Prezzario**, e scegli la sua edizione.
- **Esito giusto:** aprendo un suo contratto applicativo il campo mostra lo stesso prezzario con «(accordo quadro)».

**C.4 Quadro economico**: **Procedimento → Quadro economico**, scarica **Modello Excel → Lavori**, scrivi qualche importo, salvalo e ricaricalo con **Da foglio Excel**.
- **Esito giusto:** il totale è quello del foglio, e il quadro compare fra quelli «da collegare».

**C.5 Riepilogo**: scegli un contratto di lavori con fatture. Controlla dove AURA ha messo ogni fattura e i due limiti, lavori e somme a disposizione.
- **Se una fattura è nella voce sbagliata:** cambiala con l'etichetta accanto e dimmi quale era: correggo la regola.

**C.6 Adeguamento**: un contratto di lavori con offerte entro il 30/6/2023 di cui hai già il calcolo. **Procedimento → Revisione prezzi → Adeguamento → Nuovo adeguamento**: carica la contabilità, indica
date, ribasso e prezzario (AURA propone quello in vigore della Regione), premi **Calcola**.
- **Esito giusto:** voci e totale del file sono quelli della tua contabilità, e l'adeguamento coincide con il tuo.
- **Se il file non si legge o il totale è diverso:** mandami il file. È la prova più importante.

**C.7 Indici**: **Procedimento → Revisione prezzi → Indici TOL**. Confronta settembre 2026 con IstatData; per i mesi prima di aprile 2026 premi **Importa dal file ISTAT**.

**Cosa mandarmi:** esiti di B.1 e B.3; risultato di C.2, C.5 e C.6.
