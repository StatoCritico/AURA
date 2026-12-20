# Aggiornamento del 20/12/2026 – Visure (pulsanti del portale) e webhook Bitrix24 – istruzioni passo per passo

**Cosa cambia:** il servizio visure riconosce i pulsanti reali della Consultazione personale (sono `<button>`, non
`<input>`: per questo si fermava su «Omonimi»); il webhook accetta il campo RUP di tipo «Dipendente» di Bitrix24.
Nessuna migrazione, nessuna variabile nuova.

**Ordine:** questa patch va **dopo** `AURA_menu_visure_1912.patch`. Se non l'hai ancora applicata, applicale tutte e
due in A.2 e A.3: il server si aggiorna una volta sola.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male fermati e mandami
il testo.

---

## Parte A – Sul PC (PowerShell, cartella `pj\AURA`)

**A.1 Punto di partenza**
```powershell
git --no-pager log --oneline -1
```
- **Esito giusto:** `dee0284 Sito: menu riordinato …` (patch del 19 sera non ancora applicata) **oppure**
  `… Ordine delle schede …` (già applicata: salta A.2).

**A.2 Solo se A.1 ha dato `dee0284`: applica la patch del 19 sera**
```powershell
git am -3 --whitespace=nowarn "..\Claude outputs\AURA_menu_visure_1912.patch"
```
- **Esito giusto:** `Applying: Ordine delle schede …`

**A.3 Applica questa patch**
```powershell
git am -3 --whitespace=nowarn "..\Claude outputs\AURA_visure_webhook_2012.patch"
```
- **Esito giusto:** `Applying: Visure con i pulsanti reali del portale …`
- **Se va male (A.2 o A.3):** `git am --abort` e mandami il messaggio.

**A.4 Pubblica**
```powershell
git push
```
- **Esito giusto:** l'ultima riga contiene `v1 -> v1`.

---

## Parte B – Su datitec (SSH, cartella `/srv/aura`)

**B.1 Scarica**
```bash
cd /srv/aura && sudo git pull
```
- **Esito giusto:** `Fast-forward` con `visure-sister/src/portale.py` (e, se c'era anche la patch del 19 sera,
  `frontend/…`).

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

**C.1 Visure:** Patrimonio → Visure → **Accedi** → SPID → quando la barra è «pronta», **Scarica** → **Scarica tutti i
miei immobili**.
- **Esito giusto:** «ok N» cresce; i PDF finiscono in Archivio → «Le mie prove».
- **Se va male:** mandami il messaggio d'errore completo (dice su quale pagina si è fermato).

**C.2 Webhook:** Archivi → Webhook → Bitrix24 → **Prova connessione**.
- **Esito giusto:** nessun avviso rosso su `ufCrm13Rup`. Se l'avviso resta, ora dice il tipo dichiarato da Bitrix24:
  mandamelo.

**C.3 Webhook, dominio:** nel campo **Dominio obbligatorio delle e-mail** scrivi `auslromagna.it` → **Salva mappatura**.

**C.4 Webhook, anteprima:** **Anteprima** (non scrive nulla) → mandami il riepilogo prima di **Applica**.
