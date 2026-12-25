# Aggiornamento del 25/12/2026 – Documenti: cartelle delle sedi scritte `d1ABC` – istruzioni passo per passo

**Che cosa cambia:** nelle pagine «Documenti» di Manutenzione e di Prev. incendi AURA riconosce la sede anche quando la lettera del distretto (`d`) o del
territorio (`t`) è attaccata al codice (`d1ABC`), oltre che con il trattino basso (`d_1ABC`). I nomi delle cartelle non cambiano.
**Nessuna migrazione**; si ricostruiscono **api e worker**.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; altrimenti fermati e mandami il testo che vedi.

---

## Parte A – La fa Claude
Pubblica il commit su v1 sopra **370bd44**, riallinea `pj\AURA` del PC e ti dà il codice.

---

## Parte B – Su datitec (SSH)

**B.1 Annota la versione installata**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Se comincia con `370bd44`** (Manutenzione già installata): scrivila da parte e vai a B.2.
- **Se comincia con `65f8b9a`** (Manutenzione da installare): **non seguire questo file**. Segui tutto
  `2026-12-23_manutenzione_registri.md`: il suo `git pull` porta anche questa correzione. Alla fine fai solo la parte C qui sotto.
- **Se il codice è un altro:** fermati e mandami la riga.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con `common/manutenzione/archivio.py`.

**B.3 Ricostruisci api e worker**
```bash
sudo docker compose build api worker
```
- **Esito giusto:** `Built` per i due servizi, senza `ERROR`.

**B.4 Riavvia**
```bash
sudo docker compose up -d api worker
```
- **Esito giusto:** `Started` per api e worker.

**B.5 Aspetta un minuto e controlla**
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** `200`.
- **Se va male, torna indietro:** `sudo git checkout 370bd44`, rifai B.3 e B.4, poi `sudo git checkout v1`, e mandami
  `sudo docker compose logs --tail 80 api`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1** Serve almeno un ambito con il percorso dei documenti compilato e raggiungibile dal server. Apri **Manutenzione → Impianti elettrici →
Quadri elettrici → Documenti**.
- **Esito giusto:** le sedi con la cartella scritta `d1ABC` o `d_1ABC` compaiono fra le sedi, non fra le cartelle senza una sede.
- **Se una resta fra quelle senza sede:** mandami il nome della cartella com'è scritto.
