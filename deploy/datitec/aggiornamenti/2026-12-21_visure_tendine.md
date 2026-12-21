# Aggiornamento del 21/12/2026 (sera) – Visure: le caselle a discesa della pagina dell'Agenzia si aprono – istruzioni passo per passo

**Che cosa cambia**

- In **Patrimonio → Visure → Accedi** la pagina dell'Agenzia mostrata dentro AURA è disegnata da un browser senza
  finestra: l'elenco di una casella a discesa (per esempio «Cambia utenza di lavoro → Scegli», o la scelta dell'ente
  per SISTER) il browser lo apriva in una finestrella che AURA non vede, quindi la casella sembrava non aprirsi. Ora un
  clic sulla casella apre l'elenco **dentro la pagina**; un clic sulla voce la sceglie, Esc o un clic fuori lo chiude.
- Cambia solo il servizio **visure** (nessuna migrazione, nessun cambio nell'app). Va ricostruito e riavviato; le
  sessioni delle visure aperte in quel momento si chiudono (si rientra con SPID o CIE).

**Provato:** test del servizio visure (22, compreso il nuovo `test_tendine.py`: clic sulla casella, scelta di una voce,
Esc) con il portale finto e Chrome senza finestra.

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami
il testo che vedi.

---

## Parte A – La fa Claude

Quando gli dai il via, Claude controlla che v1 su GitHub sia ancora **3f4f931**, pubblica il commit e riallinea
`pj\AURA` del PC. Ti comunica il codice del commit pubblicato.

---

## Parte B – Su datitec

**B.1 Entra nella cartella di AURA e annota la versione**
```bash
cd /srv/aura && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `3f4f931`: **scrivila da parte**.

**B.2 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `visure-sister/src/tendine.py`.

**B.3 Ricostruisci il servizio delle visure** (un paio di minuti)
```bash
sudo docker compose --profile visure build visure
```
- **Esito giusto:** `Built`, senza `ERROR`.

**B.4 Riavvialo**
```bash
sudo docker compose --profile visure up -d visure
```
- **Esito giusto:** `Recreated` (o `Started`) per `aura-visure`.

**B.5 Controlla che sia acceso**
```bash
sudo docker compose --profile visure ps --format '{{.Name}} {{.Status}}' | grep visure
```
- **Esito giusto:** `aura-visure Up …`.
- **Se va male:** `sudo git checkout <codice di B.1>`, ripeti B.3 e B.4, poi `sudo git checkout v1`, e mandami
  `sudo docker compose --profile visure logs --tail 60 visure`.

---

## Parte C – Nel browser

**C.1 La casella a discesa**
**Patrimonio → Visure → Accedi** (Ctrl+F5 prima), apri l'accesso ed entra con SPID o CIE; vai su «Cambia utenza»
(o sulla scelta dell'ente per SISTER) e fai clic sulla casella «Scegli».
- **Esito giusto:** sotto (o sopra) la casella compare l'elenco delle utenze; un clic su una voce la scrive nella
  casella e l'elenco si chiude; poi **Conferma** funziona come sul sito dell'Agenzia.

**Cosa mandarmi:** esiti di B.2, B.5 e C.1.
