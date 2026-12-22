# Aggiornamento del 22/12/2026 – Modelli Excel (certificato di pagamento) – istruzioni passo per passo

**Che cosa cambia**

- Un modello può produrre un **foglio Excel**: in «Scarica» ci sono Excel (.xlsx), OpenDocument (.ods), PDF e PDF/A,
  e gli stessi formati (Excel, ODS, PDF/A) in «Salva nella cartella». I modelli di testo restano come prima.
- Con un contratto scelto, oggetto del contratto e operatore economico si compilano da soli nei modelli che li chiedono.
- Nuovo tipo di dato «Percentuale» nell'editor dei modelli.
- Il primo modello, «Certificato di pagamento lavori (foglio Excel)», è nel pacchetto 2026.12-2 (parte C).
- **Nessuna migrazione.** Si ricostruiscono frontend, api, worker e converter.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; altrimenti fermati e mandami il testo.

---

## Parte A – La fa Claude

Claude controlla che v1 sia ancora **3722fa4**, pubblica il commit, riallinea `pj\AURA` e ti comunica il codice.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga con il codice della versione installata: **scrivila da parte**.
  - `3722fa4` o `c112777`: va bene.
  - `5859c77` o `d5b4deb`: va bene, ma ti manca anche il Catasto: con questo aggiornamento installi pure quello.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/foglio.py`.

**B.2b Controlla se la migrazione 0133 (Catasto) è già stata fatta**
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N aura -e "SHOW TABLES LIKE \"catasto_fogli\""'
```
- **Se compare `catasto_fogli`:** è già fatta, passa a B.3.
- **Se non compare nulla** (solo l'avviso sulla password): fai prima B.2 e B.4 di `2026-12-22_identifica_catasto.md`
  (copia di sicurezza e migrazione, esito 19 / 1 / 3), poi torna qui a B.3. Dopo la fine di questa parte B fai anche
  B.8 e la parte C di quel file.

**B.3 Ricostruisci i servizi** (alcuni minuti)
```bash
sudo docker compose build frontend api worker converter converter-consumatore
```
- **Esito giusto:** `Built` per tutti, senza `ERROR`.

**B.4 Riavvia**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per i servizi ricostruiti.

**B.5 Aspetta un minuto e controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`; in fondo `200`.
- **Se va male:** `sudo git checkout <codice di B.1>`, rifai B.3 e B.4, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Carica il pacchetto**
**Archivi → Pacchetti**, carica `aura-modelli-ufficio-tecnico-completo-2026.12-2.zip`. **Solo dopo la parte B**: la
versione precedente di AURA non riconosce il modello Excel.
- **Esito giusto:** l'analisi elenca 48 modelli. Gli avvisi «manca la checklist» sono normali.
- Conferma l'importazione.

**C.2 Crea un certificato**
**Atti → I miei atti → Nuovo atto**: scegli un contratto di lavori, la fase **49** e il modello «Certificato di
pagamento lavori (foglio Excel)».
- **Esito giusto:** CIG, oggetto, appaltatore, RUP e numero del certificato sono già compilati, se il contratto li ha.

**C.3 Compila e scarica**
Rispondi alle domande, scrivi gli importi, poi **Scarica → Excel (.xlsx)**.
- **Esito giusto:** il foglio si apre con i conteggi fatti e gli importi in lettere. Prova anche **.ods** e **PDF**.
- **Controllo consigliato:** rifai un certificato già emesso e confronta il credito dell'impresa.

**Cosa mandarmi:** esito di B.5 e le correzioni al certificato.
