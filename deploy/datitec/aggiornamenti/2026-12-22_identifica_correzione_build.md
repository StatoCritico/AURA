# Correzione del 22/12/2026 – build del frontend fermo su telefono_test (Identifica) – istruzioni passo per passo

**Che cosa cambia:** nella pagina Identifica il controllo delle tre schede si crea all'apertura della pagina. Prima
si creava solo quando serviva: se la pagina si chiudeva prima di aver caricato i dati (come in `telefono_test`, che
apre e chiude tutte le schede), si creava durante la chiusura e il test falliva, fermando `docker compose build
frontend`. Nessun'altra differenza: stessa migrazione 0133, stesse istruzioni di `2026-12-22_identifica_catasto.md`.

**Provato:** Flutter completo (277 test, compreso telefono_test), analyze senza errori.

---

## Parte A – La fa Claude
Claude controlla che v1 sia ancora **c112777**, pubblica la correzione e riallinea `pj\AURA`.

## Parte B – Su datitec (riprendi da qui l'aggiornamento del 22/12)

**B.1 Scarica la correzione**
```bash
cd /srv/aura && sudo git pull && sudo git --no-pager log --oneline -1
```
- **Esito giusto:** `Fast-forward` con `identifica_schede.dart`; l'ultima riga è il codice che ti ha dato Claude.

**B.2 Se non l'hai ancora fatta, esegui la migrazione 0133** (passi B.2 e B.4 di `2026-12-22_identifica_catasto.md`:
prima la copia di sicurezza, poi la migrazione; esito 19 / 1 / 3). Se l'hai già fatta, salta questo passo.

**B.3 Ricostruisci frontend, api e worker** (alcuni minuti)
```bash
sudo docker compose build frontend api worker
```
- **Esito giusto:** `Built` per i tre servizi, senza `ERROR` (nel frontend: `All tests passed!`).

**B.4 Riavvia e controlla**: passi B.6, B.7 e B.8 di `2026-12-22_identifica_catasto.md`; poi la parte C di quel file.
