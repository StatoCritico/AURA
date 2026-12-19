# Aggiornamento del 19/12/2026 (sera) – Ordine delle schede e visure – istruzioni passo per passo

**Cosa cambia:** in Patrimonio la scheda **Sedi** è subito a destra di Mappa; in Contratti **Contratti** è la prima;
in Atti **Assistente** è la seconda, dopo «I miei atti». Il servizio visure arriva all'elenco delle province a passi
e, se non lo trova, dice su quale pagina si è fermato. Il sito aura.statocritico.it segue il nuovo ordine.
Nessuna migrazione, nessuna variabile nuova.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male fermati e mandami
il testo.

---

## Parte A – Sul PC (PowerShell, cartella `pj\AURA`)

**A.1 Punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** `dee0284 Sito: menu riordinato …`

**A.2 Applica**
```powershell
git am -3 --whitespace=nowarn "..\Claude outputs\AURA_menu_visure_1912.patch"
```
- **Esito giusto:** `Applying: Ordine delle schede …`
- **Se va male:** `git am --abort` e mandami il messaggio.

**A.3 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`. Dopo 2 minuti il sito è aggiornato da solo.

---

## Parte B – Su datitec (SSH, cartella `/srv/aura`)

**B.1 Scarica**
```bash
cd /srv/aura && sudo git pull
```
- **Esito giusto:** `Fast-forward` con `visure-sister/src/flussi.py`, `frontend/…`, `sito/…`.

**B.2 Ricostruisci** (alcuni minuti)
```bash
sudo docker compose build frontend api && sudo docker compose --profile visure build visure
```
- **Esito giusto:** `Built` senza `ERROR`.

**B.3 Riavvia**
```bash
sudo docker compose up -d && sudo docker compose --profile visure up -d visure
```
- **Esito giusto:** `Recreated` / `Started`.

**B.4 Controlla** (aspetta un minuto)
```bash
sudo docker compose --profile visure ps --format '{{.Name}} {{.Status}}' && curl -s -o /dev/null -w "%{http_code}\n" https://aura.auslromagna.it/api/v1/ready
```
- **Esito giusto:** tutti `Up`, `aura-api` `(healthy)`, c'è `aura-visure`; poi `200`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1** Patrimonio: le schede sono Mappa · **Sedi** · Identifica · Ambiti · …

**C.2** Contratti: la prima scheda è **Contratti** e si apre lì.

**C.3** Atti: I miei atti · **Assistente** · Fasi · …

**C.4** Visure → Accedi (SPID) → Scarica → «Scarica tutti i miei immobili».
- **Esito giusto:** l'elenco degli immobili viene letto e lo scarico parte.
- **Se compare ancora «elenco delle province … non trovato (pagina: «…»)»:** mandami il testo completo, con il nome
  della pagina tra parentesi.
