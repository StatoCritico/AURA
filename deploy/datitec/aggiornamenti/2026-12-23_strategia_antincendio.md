# Aggiornamento del 25/12/2026 – Prev. incendi: adeguamento, SGSA e documento di strategia – istruzioni passo per passo

**Che cosa cambia**

- **Prev. incendi** ha otto schede: Sedi, Adeguamento, Attività soggette, Documenti VVF, SGSA, Programma e risorse, Documento di strategia,
  Riferimenti. Scadenze ed Elenco DPR 151 sono ora dentro Attività soggette; Squadra antincendio è in SGSA → Calcolo squadra.
- **Adeguamento → Albero**: ambiti, sedi, attività e stato, con gli interruttori «Attività sanitarie» e «Altre attività».
- **Documento di strategia**: si scrive, si controlla e si scarica in Word da AURA.
- **Importa da Excel**: carica in una volta strutture, interventi, squadre, spese e testi.
- Le tabelle nuove si scaricano in Excel, LibreOffice e CSV, con il permesso «Usa».

**Database:** migrazione **0190** (17 tabelle nuove; nessuna tabella esistente cambia). Nessun cambio al file `.env`. Si ricostruiscono
**frontend, api e worker**.

---

## Parte A – La fa Claude
Claude controlla che v1 sia ancora **1bb3b56**, pubblica e ti comunica il codice.

## Parte B – Su datitec (SSH)

**B.1 Annota la versione di adesso** (serve per tornare indietro)
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `1bb3b56`: scrivila da parte.
- **Se va male:** con un codice diverso fermati e mandami la riga: prima vanno installati gli aggiornamenti precedenti.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.3 Ferma api e worker** (se AURA sta usando il database la migrazione può restare ferma)
```bash
sudo docker compose stop api worker
```
- **Esito giusto:** `Stopped` per tutti e due. Fino a B.5 AURA non risponde: avvisa i colleghi.

**B.4 Crea le tabelle nuove**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0190_strategia_antincendio.sql
```
- **Esito giusto:** `tabelle della strategia 17` e `pi_scadenze_legge 12`. L'avviso sulla password è normale.
- **Se va male:** fai lo stesso B.5, così AURA riparte, poi mandami il messaggio e non andare oltre. Si può rilanciare senza danni.
- **Se resta ferma più di un minuto:** non premere Ctrl+C e scrivimi.

**B.5 Fai ripartire l'api** (la versione di prima, mentre si costruisce quella nuova)
```bash
sudo docker compose start api
```
- **Esito giusto:** `Started`. Il worker riparte in B.7.

**B.6 Ricostruisci**
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** `sudo docker compose start worker`, poi mandami le ultime righe e non andare avanti.

**B.7 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Started` per frontend, api e worker.

**B.8 Dopo due minuti, controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up` e in fondo `200`.
- **Se va male:** B.9.

**B.9 (solo se B.8 va male) Torna alla versione di prima**: al posto di `CODICE` scrivi quello annotato in B.1
```bash
sudo git checkout CODICE && sudo docker compose build frontend api worker && sudo docker compose up -d && sudo git checkout v1
```
- Le tabelle nuove possono restare: la versione di prima non le usa. Mandami anche `sudo docker compose logs --tail 80 api`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Menu**: apri Prev. incendi.
- **Esito giusto:** otto schede. Se a un gruppo ne mancano, controlla Amministrazione → Gruppi.

**C.2 Importa i dati** (con un utente **amministratore**: il file contiene un'edizione già firmata): in alto a destra «Importa da Excel», scegli il
file della strategia che ti ha dato Claude.
- **Esito giusto:** l'anteprima mostra le righe nuove; quelle con «sede da indicare» si completano scrivendo il codice nella colonna Sede del foglio
  Strutture e ricaricando il file. Poi **Conferma**. L'edizione 2026 risulta «Firmata».
- **Se va male:** mandami la schermata dell'anteprima.

**C.3 Albero**: Adeguamento → Albero. Spegni «Altre attività», poi riaccendila e spegni «Attività sanitarie».
- **Esito giusto:** i rami e i conteggi cambiano; con tutte e due spente un messaggio dice che cosa fare. «Scarica» dà un file con ciò che si vede.

**C.4 Fabbisogno**: Programma e risorse → Fabbisogno.
- **Esito giusto:** una riga per ogni scadenza di legge, con ospedali e territorio, accanto alle stime comunicate.

**C.5 Squadre**: SGSA → Squadre e CGE.
- **Esito giusto:** i totali di ospedali e altre strutture; le righe in cui la somma non torna sono segnalate.

**C.6 Chi firma**: Riferimenti → Gruppo di lavoro, apri la riga del RTA e scrivi in «Utente di AURA» il suo nome utente o la sua e-mail (solo
l'amministratore può farlo).
- **Esito giusto:** quando il RTA entra, in Documento di strategia → Edizioni vede «Firma» e «Riapri». Gli altri con «Usa» scrivono, ma non li vedono.

**C.7 Edizione nuova**: Documento di strategia → Edizioni → «Nuova da questa» sull'edizione 2026.
- **Esito giusto:** nasce l'edizione 2027, revisione 01, in bozza, con gli stessi testi.

**C.8 Controlli**: con l'edizione 2027 scelta apri Controlli.
- **Esito giusto:** l'elenco delle cose da sistemare (anche l'anno vecchio rimasto nei testi); «Vai a correggere» apre la riga giusta.

**C.9 Word**: Anteprima → Word.
- **Esito giusto:** il file si apre in Word con intestazione, sommario e tabelle. Se Word chiede di aggiornare i campi, rispondi Sì.

**C.10 Rinnovi**: Attività soggette → Attività delle sedi, apri un'attività con SCIA e rinnovo e risalva una delle due date.
- **Esito giusto:** con il rinnovo presentato in ritardo il prossimo conta dalla scadenza che aveva; in anticipo, dalla presentazione. Le attività
  già scritte tengono la data che hanno finché non le risalvi.
