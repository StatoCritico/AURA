# Schema del database

File SQL da eseguire **in ordine**, una sola volta ciascuno, sul database MySQL 8.

| File | Contenuto |
|---|---|
| `0001_schema.sql` | tutte le tabelle, la tipologia di atto "Determinazione dirigenziale" e la riga dei dati dell'ente |
| `0002_proposte_performance.sql` | proposte sugli obiettivi della performance (iter di approvazione) |
| `0003_indicatori_performance.sql` | indicatori delle azioni e misure degli obiettivi della performance |
| `0004_password_amministratori.sql` | gli amministratori locali cambiano la password al prossimo accesso (minimo 16 caratteri) |
| `0005_assistente_lavori.sql` | azioni dell'assistente sui documenti (Riassumi, Confronta, Estrai) eseguite dal worker |
| `0006_azioni_da_mappatura.sql` | azioni degli obiettivi della performance copiate dalle attività della mappatura dei rischi; rieseguibile |
| `0007_strutture_coinvolte.sql` | strutture coinvolte nei processi e nelle attività della mappatura (oltre alla responsabile); rieseguibile |
| `0008_catalogo_mappatura.sql` | catalogo della mappatura (voci di attività, rischi e misure) e collegamento degli elementi; rieseguibile |
| `0009_radici_negli_obiettivi.sql` | azioni e misure degli obiettivi collegate alla loro voce del catalogo (radice); rieseguibile |
| `0010_messaggio_benvenuto.sql` | messaggio dell'amministratore nella pagina iniziale (Home); rieseguibile |
| `0011_motivazione_valutazione.sql` | motivazione della valutazione del rischio (anche proposta dall'IA); rieseguibile |
| `0012_catalogo_procedimenti.sql` | catalogo dei procedimenti (P.n) separato dai processi; l'attività può essere un procedimento; converte i procedimenti esistenti e toglie dai processi tipo, termine, norma e dati art. 35; rieseguibile |
| `0013_procedimento_adattato.sql` | adattamento del procedimento nell'attività (unità responsabile, uffici, termine); rieseguibile |
| `0014_procedimenti_standard.sql` | procedimenti standard dei pacchetti (codice PRC e pacchetto di provenienza); rieseguibile |
| `0015_strumenti_lavori.sql` | lavori degli strumenti (conversione di un PDF in documento modificabile) eseguiti dal worker; rieseguibile |
| `0020_gruppi_aura.sql` | AURA: gruppi di utenti (uno per utente), permessi sulle voci del menu, `users.gruppo_id`, `enti.oidc_json` (Keycloak); utenti esistenti in Admin o Visitatori; rieseguibile |
| `0021_percorsi_aura.sql` | AURA: sottocartelle dell'archivio CONTRATTI per funzione; rieseguibile |
| `0030_patrimonio.sql` | AURA Patrimonio: ambiti, comuni, sedi, padiglioni; rieseguibile |
| `0031_catasto_visure.sql` | AURA Patrimonio: visure catastali e unità catastali (senza intestatari); rieseguibile |
| `0032_patrimonio_codice_mef.sql` | AURA: chiave del censimento MEF su sedi e unità catastali (popolamento da Archivi senza doppioni); rieseguibile |
| `0040_archivi_aggiornamenti.sql` | AURA, Archivi: fonti da aggiornare (predefinita Normattiva) e lavori di Archivi eseguiti dal worker; rieseguibile |
| `0041_censimento_mef.sql` | AURA, Archivi: righe del censimento MEF dell'ente, da cui si popolano sedi e catasto; rieseguibile |
| `0050_contratti_riferimenti.sql` | AURA contratti: tipi di contratto, codici degli appalti (CCNN), tipi di ruolo, classificazioni, categorie, con le voci iniziali; rieseguibile |
| `0051_contratti_operatori.sql` | AURA contratti: operatori economici, contratti, ruoli, ordini di lavoro; rieseguibile |
| `0052_contratti_cartella.sql` | AURA: cartella del contratto nell'archivio CONTRATTI (dove Atti salva i documenti per fase); rieseguibile |
| `0060_fasi.sql` | AURA: fasi del contratto 01-99 (sottocartelle della cartella del contratto), con elenco provvisorio; rieseguibile |
| `0061_atti_contratto_fase.sql` | AURA: atti (bozze) legati a contratto, fase e codice dei contratti, cartella di salvataggio; rieseguibile |

Nuova installazione: MySQL li esegue da solo, in ordine, al primo avvio con il volume vuoto
(in Kubernetes: ConfigMap `mysql-schema` generata in `kustomization.yaml` e montata in
`mysql.yaml`; in docker compose: la cartella montata). Ogni nuovo file va aggiunto anche a
`configMapGenerator` in `kustomization.yaml`. Aggiornamento: eseguire solo quelli non ancora applicati. Le modifiche
allo schema vanno in nuovi file (`0002_...sql`), riportate nei modelli ORM
(`common/models.py`); i file già distribuiti non vanno modificati né cancellati.

Il database nasce senza modelli di atto, specificità e checklist: si caricano con il
pacchetto standard (vedi il README principale, "Modelli di atto").
