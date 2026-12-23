# Aggiornamento del 23/12/2026 – Nuovo atto, RUP in Amministrazione, nota delle mappe – istruzioni passo per passo

**Che cosa cambia**

- **Nuovo atto**: finestra più larga; il modello si cerca per parole anche senza fase e porta la sua; con una fase scelta è a discesa.
- **Dati già compilati**: domande e campi si riempiono con ciò che AURA sa del contratto. Restano da controllare e si possono cambiare.
- **Dichiarazioni di conflitto di interessi**: più ruoli insieme; ruoli e dati di chi dichiara già pronti.
- **RUP** è in Amministrazione → Organizzazione. I gruppi con «Usa» la conservano; quelli con «Mostra» non la vedono più.
- **Dati strutture**, in Amministrazione → Organizzazione: tutti i dati delle strutture in tabella, con l'albero, o in scheda.
- **Mappe**: la nota delle fonti si riduce a un'icona nell'angolo, e AURA lo ricorda in quel browser.

**Database:** nessuna migrazione in questo aggiornamento. Nessun cambio al file `.env`. Si ricostruiscono **frontend, api e worker**.

**Prima guarda che versione c'è su datitec (B.1):**
- **`311f0a7`** (padiglioni ed Energia già installati): segui la parte B di questo file.
- **`acb16b4` o `4b68eac`** (padiglioni ancora da installare): segui la **parte B di `2026-12-23_padiglioni_energia.md`**, dall'inizio alla fine. Il suo
  `git pull` porta anche questo aggiornamento e la sua costruzione vale per tutti e due: dopo torna qui solo per la **parte C**.
- **`df13ea9`, `3c67b58` o `8f2e4ff`** (Energia non iniziata): segui `2026-12-23_energia.md`, poi torna qui per la parte C.

---

## Parte A – La fa Claude
Claude controlla che v1 sia ancora **311f0a7**, pubblica e ti comunica il codice.

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `311f0a7`: scrivila da parte e vai a B.2. Con un altro codice dell'elenco qui sopra segui l'altro file.
- **Se va male:** un codice che non è in elenco: fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 Ricostruisci**
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe e non andare avanti.

**B.4 Riavvia**
```bash
sudo docker compose up -d
```

**B.5 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se va male:** B.6.

**B.6 (solo se B.5 va male) Torna alla versione di prima**: al posto di `CODICE` scrivi quello annotato in B.1
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo git checkout v1
```
- Mandami anche `sudo docker compose logs --tail 80 api`.
- Tornando indietro i permessi della scheda RUP ripartono da quelli predefiniti: vanno rimessi in Gruppi.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Carica i modelli**: Amministrazione → Pacchetti → `aura-modelli-ufficio-tecnico-completo-2026.12-5.zip` → Applica il pacchetto. Contiene le due
dichiarazioni con più ruoli (quella generale e quella PNRR); gli altri modelli non cambiano.
- **Esito giusto:** 0 errori.

**C.2 Modello per parole**: Atti → I miei atti → Nuovo atto, scegli un contratto, lascia vuota la Fase e scrivi «consegna» nel Modello.
- **Esito giusto:** compaiono i modelli correlati; scegliendone uno la Fase e la cartella si compilano. Il codice dei contratti pubblici si legge intero.

**C.3 Modello a discesa**: premi la ✕ accanto alla Fase, poi scegli una fase.
- **Esito giusto:** il Modello diventa una casella a discesa con i soli modelli di quella fase.

**C.4 Dati già compilati**: crea un atto per un contratto nato dal modulo del RUP.
- **Esito giusto:** un messaggio dice quanti dati sono pronti; oggetto, operatore, importi e RUP sono compilati. **Controlla gli importi.**

**C.5 Dichiarazione**: rifai la dichiarazione di conflitto di interessi per un contratto in cui il RUP è anche DEC.
- **Esito giusto:** RUP e DEC sono già spuntati. Se RUP e DEC sono persone diverse, in Nuovo atto compare «Chi dichiara».

**C.6 RUP**: Amministrazione → Organizzazione → RUP. Poi in Gruppi controlla la riga RUP sotto Amministrazione.
- **Esito giusto:** la scheda si apre; «Usa» è rimasto ai gruppi che l'avevano. Se un gruppo deve consultarla, metti «Mostra».

**C.7 Dati strutture**: Amministrazione → Organizzazione → Dati strutture.
- **Esito giusto:** la tabella mostra l'albero nella prima colonna e i dati nelle altre; con **Scheda** l'albero sta a sinistra e la struttura a destra.

**C.8 Nota della mappa**: Patrimonio → Mappa, premi la ✕ a destra della nota in basso, poi apri Energia → Sedi, esci e rientra.
- **Esito giusto:** resta ridotta a un'icona «i» nell'angolo; premendola la nota torna.
