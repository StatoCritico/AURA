# Correzione del 23/12/2026 – build del frontend fermo su telefono_test (Curve di carico) – istruzioni passo per passo

**Che cosa cambia:** in Energia → Curve di carico il controllo delle quattro sottoschede si crea all'apertura della pagina. Prima si creava
solo quando arrivavano i dati: chiudendo la pagina prima (come fa `telefono_test`, che apre e chiude tutte le schede) si creava durante la
chiusura, il test falliva e `docker compose build frontend` si fermava. Stessa correzione, preventiva, nella finestra di revisione dei testi
delle norme. Nessun'altra differenza e nessuna migrazione.

**Provato:** errore riprodotto con Flutter 3.44 (la serie usata su datitec); con la correzione analyze, 351 test e compilazione web riusciti.
**Non provato:** la costruzione dell'immagine Docker.

**A che punto sei:** B.1-B.5 di `2026-12-23_energia.md` sono fatti e non vanno ripetuti. AURA sta ancora girando con la versione di prima.
**Non** eseguire `docker compose up -d` prima che B.2 sia riuscito: ripartirebbero api e worker nuovi con il frontend vecchio.

---

## Parte A – La fa Claude
Claude controlla che v1 sia ancora **4b68eac**, pubblica la correzione e ti comunica il codice.

## Parte B – Su datitec

**B.1 Scarica la correzione**
```bash
cd /srv/aura && sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward` con `curve.dart`; l'ultima riga inizia con il codice che ti ha dato Claude.

**B.2 Ricostruisci i servizi** (è il passo B.6 di prima, uguale)
```bash
sudo docker compose build frontend api worker && sudo docker compose --profile portali-energia build portali-energia && sudo docker compose --profile mcp build mcp-energia mcp-specialistica
```
- **Esito giusto:** `Built` per i sei servizi, senza `ERROR`.
- **Se va male:** mandami le ultime righe e non andare avanti.

**B.3 Continua** da **B.7** di `2026-12-23_energia.md` (riavvio, servizi nuovi, controlli), poi la parte C dello stesso file.
