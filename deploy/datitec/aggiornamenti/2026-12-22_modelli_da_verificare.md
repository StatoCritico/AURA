# Aggiornamento del 22/12/2026 – Testi «da verificare» in giallo, «_» nell'oggetto compatto, modelli corretti – istruzioni passo per passo

**Che cosa cambia**

- **Testi da verificare in giallo**: nell'atto e nei file Word e ODT, con una nota. Il giallo si toglie cambiando il testo
  o premendo **Verificato: togli il giallo**. Nel PDF non compare mai.
- **Oggetto compatto** (nome della cartella): ammesso anche «_», per esempio `Copertura_Padiglione_A`.
- **Modelli e checklist corretti**: arrivano con il pacchetto `aura-modelli-ufficio-tecnico-completo-2026.12-4.zip` (parte C).

**Database:** nessuna migrazione. Nessun cambio al file `.env`. Si ricostruiscono **frontend, api e worker**.

**Importante:** il pacchetto 2026.12-4 si carica **dopo** la parte B. La versione di prima non conosce il giallo e lo rifiuta.

**Prima di cominciare:** deve essere installato `2026-12-22_modulo_rup_correzioni.md` (migrazione 0139).

**Regole:** un comando per passo; vai avanti solo se l'esito è quello giusto; se qualcosa va male, fermati e mandami il testo.

---

## Parte A – L'ha fatta Claude

Il commit è pubblicato su v1 e `pj\AURA` del PC è allineato.

---

## Parte B – Su datitec (SSH)

**B.1 Entra nella cartella di AURA**
```bash
cd /srv/aura
```

**B.2 Annota la versione di adesso** (serve per tornare indietro)
```bash
sudo git --no-pager log --oneline -1
```
- **Esito giusto:** una riga che inizia con `c61f3f1`.
- **Se va male:** un altro codice: fermati e mandami la riga.

**B.3 Scarica il codice nuovo**
```bash
sudo git pull
```
- **Esito giusto:** `Fast-forward` con, tra gli altri, `common/odt.py`.
- **Se va male:** un conflitto: fermati e mandami l'uscita.

**B.4 Ricostruisci le immagini** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe; AURA continua a funzionare con la versione di prima.

**B.5 Riavvia i servizi**
```bash
sudo docker compose up -d
```
- **Esito giusto:** `Recreated` / `Started` per frontend, api e worker.
- **Se va male:** mandami il messaggio.

**B.6 Aspetta due minuti, poi controlla**
```bash
sudo docker compose ps --format '{{.Name}} {{.Status}}'
```
- **Esito giusto:** tutti `Up`; `aura-api` con `(healthy)`. Vai alla parte C.
- **Se va male:** fai B.7.

**B.7 (solo se B.6 va male) Torna alla versione di prima**
```bash
sudo git checkout c61f3f1 && sudo docker compose build frontend api worker && sudo docker compose up -d
```
- Mandami anche l'uscita di `sudo docker compose logs --tail 80 api worker`.

---

## Parte C – Nel browser (Ctrl+F5)

**C.1 Carica i modelli** – Archivi → Pacchetti → **Carica un pacchetto (.zip)** → `aura-modelli-ufficio-tecnico-completo-2026.12-4.zip`,
lasciando le azioni proposte.
- **Esito giusto:** 0 errori; versione **2026.12-4**. Gli applicati sono 103 se avevi la 2026.12-2; di meno se avevi già
  caricato la 2026.12-3 o le sole checklist.
- **Se va male:** «Extra inputs are not permitted» o simili: la parte B non è completa. Se un modello è «in conflitto» (l'avete
  modificato in AURA) fermati e dimmelo.

**C.2 Dati dell'ente** – compila la sede del TAR (serve per la clausola di ricorso).
- **Esito giusto:** il dato si salva.
- **Se va male:** mandami il messaggio.

**C.3 Il giallo** – crea un atto di prova con il modello **M48** e guarda la delibera 186/2022.
- **Esito giusto:** è in giallo con «Da verificare: …»; anche nel Word scaricato è in giallo, nel PDF no. Con **Verificato** il
  giallo sparisce.
- **Se va male:** mandami una schermata.

**C.4 Il certificato di pagamento** – crea un certificato di prova, scaricalo in Excel e controlla gli importi.
- **Esito giusto:** ritenute e recupero dell'anticipazione tolti dalla quota al 22%.
- **Se va male:** mandami il file.

**C.5 L'oggetto compatto** – in Nuovi affidamenti, da amministrativo, scrivi un oggetto compatto con «_».
- **Esito giusto:** si salva.
- **Se va male:** mandami il messaggio.
