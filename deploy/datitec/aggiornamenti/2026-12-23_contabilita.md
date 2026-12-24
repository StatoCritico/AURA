# Aggiornamento del 23/12/2026 – Contabilità (migrazioni 0170-0175, servizio nuovo facoltativo mcp-contabilita) – istruzioni passo per passo

**Che cosa cambia**

- Voce nuova **Contabilità**, dopo Contratti: Quadro economico, Fatture, Liquidazione, Computi e SAL, Certificati di pagamento, Revisione prezzi, Prezzari, Gestionale contabile.
- Archivi → Percorsi: una cartella nuova, **FATTURE** (fatture in arrivo).
- Menu: **Affitti** passa dopo Procedimento; quando le voci non ci stanno in altezza la barra di scorrimento sta di fianco alle icone. Icone nuove per Collegamenti, CER e Ambiti.
- Destinatari delle e-mail: tipo nuovo **Liquidazioni**, cioè gli Amministrativi che liquidano.
- I servizi `api` e `worker` contengono Tesseract, che legge le fatture scansionate sul server.
- AURA **non scrive** in NFS: la liquidazione lì resta a mano.
- Lo scaricamento automatico dei prezzari regionali **non** c'è: arriverà con un altro aggiornamento.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **3c15685**, pubblica il commit su GitHub e riallinea `pj\AURA`.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `3c15685`: scrivila da parte.
- **Se vedi un altro codice:** non hai finito gli aggiornamenti precedenti. Con `02e8602` fai prima la parte B di `2026-12-24_procedimento.md`, poi torna qui.
  Con un codice ancora diverso fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward`, con i file da `0170_contabilita_computi.sql` a `0175_liquidazione_fatture.sql`.

**B.3 Esegui le sei migrazioni**
```bash
for f in deploy/k8s/sql/017[0-5]_*.sql; do echo "== $f"; sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < "$f" || break; done
```
- **Esito giusto:** sei blocchi, uno per file, e in tutte le tabelle solo `OK`. L'avviso sulla password si ignora. Si può rilanciare.
- **Se compare** `ERROR` o `MANCA`: fermati e mandami tutto il testo. Le tabelle nuove non danno fastidio alla versione vecchia.

**B.4 Ricostruisci i servizi** (5-15 minuti: la prima volta scarica anche Tesseract)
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

**B.6 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`; poi `200`.
- **Controlla Tesseract:** `sudo docker exec aura-api tesseract --list-langs` deve elencare `ita`. Se dà errore il resto funziona, ma le scansioni si compilano a mano: mandami il testo.
- **Se va male:** `sudo git checkout 3c15685`, rifai B.4 e B.5, poi `sudo git checkout v1`, e mandami `sudo docker compose logs --tail 80 api`.

**B.7 (facoltativo) Server MCP della contabilità**, solo se vuoi che l'assistente risponda su contratti, fatture e SAL
```bash
sudo docker compose --profile mcp build mcp-contabilita && sudo docker compose --profile mcp up -d mcp-contabilita
```
- **Esito giusto:** `Started` per `aura-mcp-contabilita`. Resta spento finché non lo accendi in Archivi → Server MCP → Contabilità. Chi usa l'assistente vedrebbe questi dati
  anche senza permessi sulla Contabilità: accendilo solo se va bene.

---

## Parte C – Nel browser (Ctrl+F5), da amministratore

**C.1 Permessi**
**Amministrazione → Organizzazione → Gruppi**: per RUP e Amministrativi metti **Usa** sulle schede di Contabilità che servono, almeno Fatture, Liquidazione, Computi e SAL,
Certificati di pagamento. Per gli altri gruppi decidi se lasciarle visibili: le ricevono con il permesso che avevano su Contratti.
- **Esito giusto:** un RUP vede la voce Contabilità.

**C.2 Cartelle**
**Archivi → Percorsi**: controlla **Fatture in arrivo**, poi premi **Crea le cartelle mancanti**.
- **Esito giusto:** nella cartella CONTRATTI compare `FATTURE`.

**C.3 Chi liquida**
**Amministrazione → Organizzazione → Destinatari delle e-mail → Liquidazioni**: scegli gli Amministrativi che liquidano. Solo loro (e gli amministratori di AURA) avranno la pagina
«Da liquidare» e riceveranno le e-mail. Senza scelte vale tutto il gruppo Amministrativi.
- **Esito giusto:** uno scelto vede **Contabilità → Liquidazione → Da liquidare**, un altro Amministrativo no.

**C.4 Partita IVA dell'ente e scadenze**
**Contabilità → Fatture → ⋮ → Termini di pagamento e tolleranza**: scrivi la partita IVA dell'ente. La scadenza è già a 60 giorni data fattura fine mese.

**C.5 Prova del SAL e del certificato** (quando hai un file di PriMus; non blocca il resto)
Scegli un contratto di lavori vero. **Computi e SAL → Carica XPWE** con la contabilità salvata da PriMus in XPWE; poi **Nuovo SAL**, l'ultima voce del SAL e il totale della stampa.
- **Esito giusto:** il totale di AURA è uguale alla stampa di PriMus. Poi **Certificati di pagamento → Nuovo certificato → Calcola** e confronta con un certificato vero.
- **Se il totale è diverso:** mandami il file XPWE e la stampa. È la prova più importante: finora non ho avuto una contabilità di PriMus.

**C.6 Prova del prezzario in PriMus** (su un computer con PriMus, quando puoi)
Apri in PriMus `Prezzario_Emilia-Romagna_2026_A01_movimenti_di_terra.xpwe` (nello zip consegnato).
- **Esito giusto:** 27 voci con codice, descrizione, prezzo e manodopera. Se va bene prova quello completo.

**C.7 Prova della liquidazione**
1. Copia in `CONTRATTI\FATTURE` due fatture: un XML e una stampa scansionata. **Contabilità → Liquidazione → Preleva le fatture**.
2. Per la scansione apri **Contabilità → Fatture**, controlla numero, data e importi accanto al documento e premi **Conferma**.
3. Firma le fatture con il programma dell'azienda e ricaricale: in blocco (**Prepara per la firma**, **Salva in una cartella del computer**, firma lì, **Rileggi la cartella**; serve Chrome o Edge) o una alla volta dalla scheda (**Carica il firmato**).
4. **Assegna e trasmetti → Trasmetti**: per la prova scegli **Solo nella pagina «Da liquidare», senza e-mail**.
5. **Da liquidare → Scarica tutte**, poi **Segna liquidate**.
- **Esito giusto:** i dati della scansione sono giusti, le firme sono riconosciute, AURA salva tutti i file firmati nella cartella che scegli e le fatture passano in **Esiti** come liquidate.
- **Se la scansione è letta male o il firmato non è riconosciuto:** mandami il messaggio e, se puoi, il file.

**Cosa mandarmi:** esiti di B.1, B.3 e B.6; risultato di C.7. C.5 e C.6 quando puoi.
