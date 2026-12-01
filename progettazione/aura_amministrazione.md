# AURA – amministrazione: accesso, gruppi, utenti, strutture, percorsi

Area dell'agente *amministrazione* (branch `aura/amministrazione`). Vedi anche
[aura_keycloak.md](aura_keycloak.md).

## Decisioni

1. **Accesso**: restano LDAPS/Active Directory e utenti locali di atti-pa; si aggiunge
   **Keycloak** (OIDC, authorization code + PKCE S256, client confidential lato API).
   Configurazione per ente (Amministrazione → Accesso, segreto cifrato con
   `CHIAVE_CIFRATURA`) o dall'ambiente (`KEYCLOAK_*`). Pulsante *Accedi con Keycloak* nella
   pagina di login se configurato.
2. **Gruppi AURA** (tabella `gruppi`, uno per utente in `users.gruppo_id`): Admin,
   Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori, creati da soli per ogni
   ente (`common/gruppi.py: assicura_gruppi`) e dalla migrazione 0020 per gli enti esistenti.
   L'amministratore può aggiungere, rinominare ed eliminare altri gruppi (i predefiniti non si
   eliminano; eliminando un gruppo i suoi utenti tornano in Visitatori).
3. **Primo accesso** con AD o Keycloak: utente creato/aggiornato (username, email, nome) e
   messo in **Visitatori**. Il gruppo assegnato resta ai login successivi. I gruppi AD non
   danno più ruoli: tolta la mappatura ruolo → gruppo AD da Accesso (la pagina AD finisce con
   *Verifica il certificato del server*; la vecchia chiave `gruppi` in `ldap_json` si ignora).
4. **Permessi sulle voci** (tabella `gruppo_voci`): per ogni gruppo e voce canonica del menu
   (`home`, `patrimonio`, `contratti`, `atti`, `assistente`, `manutenzione`, `energia`,
   `archivi`, `trasparenza`, `anticorruzione`, `performance`, `feedback`, `strumenti`,
   `amministrazione`) `usa` | `mostra` | `inattivo`. Admin: tutto `usa` (bloccato).
   Visitatori e gli altri gruppi: modificabili. Permessi di partenza (1/12/2026,
   `G.PREDEFINITI_VOCI`, anche per i gruppi creati con «Nuovo gruppo»; migrazione 0081 per
   l'installazione esistente, applicata una volta sola): Strumenti `usa`, Archivi e
   Amministrazione `inattivo`, il resto `mostra`.
   **«Mostra» = sola consultazione in tutte le schede** (decisione dell'1/12/2026): si guardano
   voci e schede, si usano filtri e ricerche, si cambia la vista (Elenco/Scheda singola,
   ordinamento, colonne, espandi/comprimi, livelli e viste della mappa, 2D/3D), si aprono schede
   e dettagli, si usa «Guida»; niente modifiche né esportazioni (salva, nuovo, elimina,
   chiudi/riapri, importa, carica, scarica/esporta, crea atto, genera, avvii di Popola e MEF,
   aggiorna/controlla ora, prove, configurazioni). Frontend (`ui/permessi.dart`):
   `PermessoScheda` messo dalla navigazione intorno a ogni scheda (e in `home_shell.dart` alle
   voci senza schede), `soloConsultazione(context)` (fuori dall'albero della scheda, cioè nelle
   finestre e nelle pagine di dettaglio, vale l'ultima scheda in cui si è fatto clic) e
   `AzioneModifica(child: pulsante)`: visibile, attenuato, senza clic né fuoco, suggerimento
   «Solo consultazione: permesso Mostra», guida comunque raggiungibile. API
   (`auth/gruppi.py`): `richiede_voce(..., scheda=...)`, `controlla_voce(voce, livello=None,
   scheda=None)` sotto il decoratore di accesso del router (GET come prima, gli altri metodi
   `usa`; `usa` esplicito per le esportazioni), `con_voce(accesso, voce)`; 403 con
   «Solo consultazione: permesso Mostra». L'Assistente con «Mostra» (scelta prudente) mostra la
   scheda ma non apre sessioni, non invia messaggi, non carica documenti e non avvia azioni.
5. **Ruoli interni di atti-pa derivati dal gruppo** (`gruppi.ruoli`, ricopiati in
   `users.ruoli` a ogni assegnazione, a ogni modifica dei ruoli del gruppo e a ogni login):
   così `deps.autenticato(Ruolo.X)` e il resto del codice ereditato funzionano invariati.
   Admin = tutti i ruoli (ADMIN compreso); Visitatori = nessuno; partenza degli altri:
   Amministrativi = redattore, trasparenza, referente anticorruzione, responsabile
   performance; RUP = redattore, controllore, referente anticorruzione; Tecnici ed Energia =
   redattore; Provveditore = redattore, controllore, gestore modelli. Modificabili nella
   scheda Gruppi (colonna *Ruoli interni*), mai ADMIN fuori da Admin.
6. Utenti **senza gruppo** (precedenti ad AURA, creati da `deploy/enti.py`, dati dei test):
   valgono Admin se hanno il ruolo ADMIN, altrimenti Visitatori; i loro ruoli non si toccano
   finché l'amministratore non li sposta. La migrazione 0020 assegna comunque tutti gli utenti
   esistenti.
7. **Percorsi**: radice `AURA_ARCHIVIO_CONTRATTI` (predefinita `/mnt/CONTRATTI`),
   sottocartelle per ente nella tabella `percorsi`, poi `AURA_SOTTOCARTELLA_<CHIAVE>`, poi i
   nomi predefiniti `AFFIDAMENTI_DIRETTI`, `ACCORDI_QUADRO`, `GARE`, `CATASTO`, `ENERGIA`.
   Nomi relativi, fino a 5 livelli, senza `..`.
8. **Strutture**: eliminare una struttura con utenti richiede `?forza=1` (l'app chiede due
   conferme) e gli utenti tornano senza struttura; con strutture sottostanti resta vietato.
   Import CSV/Excel: aggiorna l'albero e i recapiti (se le colonne ci sono), non sposta utenti.
   Esportazione `GET /api/v1/ente/strutture/esporta`: CSV `;` UTF-8 con BOM, colonne
   `codice;descrizione;padre;telefono;peo;pec;sede;responsabile;qualifica` (solo
   intestazione se non ci sono strutture). Gli orari di apertura restano fuori dal CSV.

## API (per gli altri agenti)

- `GET /api/v1/auth/me` (e la risposta del login): in più `gruppo: {id, codice, nome}` e
  `voci: {chiave: "usa"|"mostra"|"inattivo"}` (ADMIN: tutto `usa`). Nel frontend:
  `utente.permessoVoce('contratti')`, `utente.vedeVoce(...)`, `utente.usaVoce(...)`
  (`stato/auth_state.dart`); il menu (`home_shell.dart`, agente generale) deve nascondere le
  voci `inattivo` e, per `mostra`, aprire la pagina in sola lettura.
- Backend: `from auth.gruppi import richiede_voce` → decoratore
  `@richiede_voce("contratti", "mostra"|"usa", modulo=None)` al posto di `@autenticato(...)`
  (autentica, imposta `deps.utente()`, ADMIN passa sempre). `await auth.gruppi.permesso(voce)`
  dentro una vista già autenticata.
- `common/percorsi.py`: `percorso(chiave, configurate=None) -> Path` (ambiente/predefiniti) e
  `await percorso_ente(sessione, ente_id, chiave)` (con la configurazione dell'ente);
  `SOTTOCARTELLE` elenca chiavi ed etichette.
- `routers/gruppi.py` (`/api/v1/amministrazione`): `GET/POST /gruppi`,
  `PUT/DELETE /gruppi/<id>` (`nome`, `ruoli`, `voci` parziali), `GET /utenti` (con
  `gruppo_id` effettivo, email, struttura), `PUT /utenti/<id>/gruppo` (`gruppo_id` o null =
  Visitatori; l'amministratore non può togliersi da Admin), `PUT /utenti/<id>/struttura`,
  `GET /percorsi` (tutti gli utenti), `PUT /percorsi`, `POST /percorsi/crea-cartelle`.
- `routers/auth.py`: `GET /auth/oidc/inizia`, `GET /auth/oidc/callback`; `GET /auth/ente`
  aggiunge `accesso_keycloak` ed `etichetta_keycloak`.
- `routers/ente.py`: `GET/PUT /ente/accesso` con `keycloak_attivo` e `keycloak`
  (senza gruppi AD), `POST /ente/accesso/keycloak/prova`; `POST /ente/utenti` accetta
  `gruppo_id` (senza: Visitatori; `ruoli` con ADMIN → Admin, per compatibilità);
  `PUT /ente/utenti/<id>` aggiorna struttura e ruoli solo se presenti.

## Frontend (schede di Amministrazione)

Profilo · Accesso · Strutture organizzative · **Gruppi** · Utenti · **Percorsi** · RAG · Posta…

- `ui/admin/gruppi.dart` – `GruppiPage`: matrice gruppi × voci, clic sulla cella =
  Usa → Mostra → Inattivo (salvato subito), Admin e Visitatori con lucchetto; nuovo gruppo,
  rinomina, elimina, ruoli interni.
- `ui/admin/utenti.dart` – `UtentiEntePage` a tre colonne (Visitatori | Gruppi con le frecce
  sopra | gruppo selezionato con i suoi utenti), selezione singola evidenziata, nome utente ed
  email; nuovo utente locale (nel gruppo selezionato), modifica (nome, email, attivo),
  reimpostazione password. Tolta la scelta dei ruoli.
- `ui/admin/strutture.dart` – `StrutturePage` a tre colonne (senza struttura | albero con le
  frecce | struttura selezionata con recapiti e utenti); pulsanti Nuova, Importa, **Scarica
  CSV**; doppia conferma per eliminare con utenti.
- `ui/admin/percorsi.dart` – `PercorsiPanel(modificabile: bool)` riutilizzabile (Archivi lo
  può mostrare in sola lettura) e `PercorsiPage`.
- `ui/admin/tre_colonne.dart` – elenchi selezionabili, frecce, layout responsivo.
- `ui/admin/ente_accesso.dart` – sezione Keycloak; AD senza gruppi.
- `ui/login_page.dart` – pulsante *Accedi con Keycloak*, errore da `?accesso_errore=`.

## Migrazioni

`0020_gruppi_aura.sql` (gruppi, gruppo_voci, users.gruppo_id, enti.oidc_json, seed per gli
enti esistenti, assegnazione degli utenti), `0021_percorsi_aura.sql`. Aggiunte a
`kustomization.yaml` e `sql/README.md`.

## Test

`api/tests/test_aura_amministrazione_api.py` (9 test: gruppi e matrice, AD → Visitatori e
frecce, richiede_voce, utente locale nel gruppo, Keycloak con realm simulato – PKCE, firma,
nonce, errori, configurazione per ente –, strutture/CSV/eliminazione forzata, percorsi).
Tutti i test API esistenti passano (`test_multi_ente_api.py` aggiornato: l'AD non dà più ruoli).

## Non verificato / da fare

- **Dart non compilato**: Flutter non è disponibile; i file sono stati solo controllati
  sintatticamente con `dart format`. Da provare con `flutter analyze` e a video.
- Migrazioni SQL non eseguite su MySQL reale (nessun MySQL nel container).
- Flusso Keycloak provato solo contro un realm simulato: da provare con il Keycloak aziendale.
- Il menu (`home_shell.dart`) non è stato toccato: deve usare `voci` (agente generale /
  coordinatore). Gli altri router devono adottare `richiede_voce`.
- Le frecce seguono la direzione visiva (→ verso il gruppo/struttura, ← verso
  Visitatori/senza struttura): vedi domande.
