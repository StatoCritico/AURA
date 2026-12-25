# Aggiornamento del 25/12/2026 – Correzioni dai controlli nel browser – istruzioni passo per passo

**Che cosa cambia**

- **Trasparenza → Obblighi** legge anche il sito dell'ente quando, visto dal server, ha un indirizzo interno (prima: «Host non consentito»).
- **Menu «Scarica»** e gli altri menu a tendina: si può premere su tutta la riga, non solo sul testo.
- **Contratti pubblicati**: i contratti senza CIG si vedono anche se il sito non è stato letto.
- **Procedimento**: fasi facoltative vuote nascoste in partenza; Collegamenti dopo Quadro economico, Revisione prezzi prima di Riepilogo.
- **Elenco delle sedi con la mappa** (Manutenzione, Prev. incendi, Energia): filtro Comune e pulsanti Ospedali, Distretto, Territorio.
- **AURA-Home** la vedono tutti gli utenti: non è più fra i permessi.
- **Ctrl+rotella** ingrandisce e rimpicciolisce la pagina, come negli altri siti.

Nessuna migrazione. Si ricostruiscono **frontend, api e worker**.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **18e3b99**, pubblica e ti dà il codice nuovo.

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `18e3b99` oppure `6bd1fe5`: scrivila da parte.
- **Con un altro codice:** fermati e mandami la riga.
- **Con `6bd1fe5`:** il passo B.2 porta anche gli accordi quadro di servizi. La migrazione 0220 si può fare dopo, con `2026-12-25_accordi_quadro_servizi.md`.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 Autorizza il sito della trasparenza nel file `.env`** (si può ripetere: non crea doppioni)
```bash
sudo grep -q '^TRASPARENZA_HOST_INTERNI=' .env || printf '\nTRASPARENZA_HOST_INTERNI=amministrazionetrasparente.auslromagna.it\n' | sudo tee -a .env > /dev/null; sudo grep '^TRASPARENZA_HOST_INTERNI=' .env
```
- **Esito giusto:** `TRASPARENZA_HOST_INTERNI=amministrazionetrasparente.auslromagna.it`.
- **Se dopo `=` c'è altro o niente:** fermati e mandami la riga.

**B.4 Ricostruisci** (alcuni minuti; ora con meno memoria)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe; AURA continua a funzionare com'era.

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
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo git checkout v1
```
- La riga nel `.env` può restare: la versione di prima non la usa.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Trasparenza → Obblighi**: premi **Controlla ora il sito** e aspetta qualche minuto, poi **Aggiorna**.
- **Esito giusto:** nessuna riga «Host non consentito»; gli affidamenti diretti con circa 3.000 elementi.
- **Se una riga dice ancora «Pagina non letta»:** mandami il motivo scritto sotto.

**C.2 Contratti pubblicati → Senza CIG in AURA → Scarica**: premi su Excel, nello spazio a destra del testo.
- **Esito giusto:** il file si scarica.

**C.3 Procedimento**: scegli un contratto.
- **Esito giusto:** ordine Quadro economico, Collegamenti, Fasi, Attività, Corrispondenza, Protocollo, Revisione prezzi, Riepilogo, CRE e collaudo;
  in Fasi «Nascondi le facoltative vuote» è già attivo.

**C.4 Energia → Sedi**: prova Comune, poi spegni e riaccendi Ospedali, Distretto e Territorio.
- **Esito giusto:** l'elenco e il conteggio cambiano. Territorio comprende supporto e sedi senza categoria.

**C.5 Amministrazione → Organizzazione → Gruppi**
- **Esito giusto:** AURA-Home non c'è più nell'elenco; un utente qualunque, uscendo e rientrando, vede AURA-Home con il messaggio di benvenuto.

**C.6 Zoom**: in Chrome tieni premuto Ctrl e gira la rotella; Ctrl+0 torna al 100%.
- **Esito giusto:** testi, pulsanti e tabelle cambiano dimensione; Chrome ricorda lo zoom per AURA. Sopra una mappa la rotella continua a ingrandire la mappa.

**Cosa mandarmi:** esiti di B.1, B.6 e C.1.
