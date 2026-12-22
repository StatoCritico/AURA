# Correzione del 22/12/2026 – «Errore interno del server» in Nuovi affidamenti – istruzioni passo per passo

**Che cosa cambia:** Contratti → Nuovi affidamenti si apre. AURA cercava il RUP collegato chiedendo alla tabella `rup`
anche colonne facoltative che nel database possono non esserci. **Nessuna migrazione**; si ricostruisce solo l'**api**.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; altrimenti fermati e mandami il testo.

---

## Parte A – La fa Claude

Controlla che v1 sia ancora **850b5ae**, pubblica il commit, riallinea `pj\AURA` e ti comunica il codice.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `850b5ae`: **scrivila da parte**.
- **Se va male:** un altro codice: fermati e mandami la riga (prima va completato `2026-12-22_modelli_excel.md`).

**B.2 Conferma la causa nel registro dell'api** (sola lettura)
```bash
sudo docker compose logs --tail 5000 api | grep -o "Unknown column '[^']*'" | sort | uniq -c
```
- **Esito giusto:** una riga come `Unknown column 'rup.createdAt'` (o un'altra colonna che inizia con `rup.`).
- **Se non esce nulla:** apri Nuovi affidamenti nel browser e ripeti il comando.
- **Se ancora nulla, o la colonna non inizia con `rup.`:** la causa è un'altra: fermati e mandami l'uscita di
  `sudo docker compose logs --tail 80 api`.

**B.3 Scarica la correzione**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con `api/src/routers/proposte.py`.

**B.4 Ricostruisci l'api**
```bash
sudo docker compose build api
```
- **Esito giusto:** `Built`, senza `ERROR`.

**B.5 Riavvia l'api**
```bash
sudo docker compose up -d api
```
- **Esito giusto:** `Started` per `aura-api`.

**B.6 Aspetta un minuto e controlla**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`. Vai alla parte C.
- **Se va male:** aspetta un altro minuto e ripeti; se non è ancora `200`, vai a B.7.

**B.7 Solo se serve tornare indietro**
```bash
sudo git checkout 850b5ae && sudo docker compose build api && sudo docker compose up -d api; sudo git checkout v1
```
- Poi mandami l'uscita di `sudo docker compose logs --tail 80 api`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1** Apri **Contratti → Nuovi affidamenti**.
- **Esito giusto:** si apre la pagina (anche con l'elenco vuoto). Un utente che non è RUP vede l'avviso che non è
  registrato come RUP: è normale.
- **Se va male:** mandami la schermata e l'uscita di `sudo docker compose logs --tail 80 api`.

**C.2** Con l'utente di un RUP, crea un affidamento in bozza e premi **Salva**.
- **Esito giusto:** la bozza compare nell'elenco. Poi puoi riprendere le prove C.1-C.17 di
  `2026-12-20_nuovi_affidamenti.md`.
