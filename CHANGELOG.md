# Novità di AURA

AURA – Azienda USL Risorse e Automazione: fork di [atti-pa](https://github.com/francesco74/atti-pa) per l'Ufficio
tecnico dell'AUSL della Romagna (AGPL-3.0). Ramo principale `v1`. Le novità di atti-pa a monte non sono elencate qui.

## 01/12/2026 – Mappa: categorie delle sedi, nomi e codici, nomi dei comuni, contorni con il retino

- **Categorie delle sedi** sulla mappa (`sedi.categoria`): ospedali più grandi del 25% e più chiari, distretto come
  sono, territorio (con supporto, terreni e sedi senza categoria) più piccoli del 25% e più scuri; legenda nel
  pannello dei livelli.
- **Riga dei comandi unica**: Romagna, Inquadra le sedi, 2D/3D, numero delle sedi, poi le tre caselle filtro a
  larghezza fissa (Ambito, Nomi delle sedi, Codici delle sedi): più spazio per la mappa.
- **Nomi e codici delle sedi**: due scelte, «Nomi delle sedi» (predefinito Ospedali) e «Codici delle
  sedi» (predefinito Distretto), da Nessuno a Ospedali, Distretto, Territorio (tutti). Caratteri Noto Sans serviti
  dalla pagina della mappa (`web/mappa3d/glyphs`, SIL OFL 1.1).
- **Nomi dei comuni**: nuovo livello acceso; da lontano i comuni sopra i 10.000 abitanti, dallo zoom 11 tutti
  (`web/mappa3d/dati/comuni_nomi.json`, generato da `deploy/manutenzione/genera_nomi_comuni.py`).
- **Contorni delle sedi** dallo zoom 15 con un retino del colore della sede (velatura uniforme semitrasparente): particelle catastali dal WFS INSPIRE
  dell'Agenzia delle Entrate (`GET /api/v1/patrimonio/mappa/contorni`, `common/patrimonio/contorni.py`; risultato
  conservato per sede nella cartella dell'archivio) e, per gli edifici dove EuGEnio ha gli archivi DBTR, i corpi di
  fabbrica delle stesse particelle (la particella resta tratteggiata). Clic sul retino: scheda della sede. Nuova
  variabile facoltativa `PATRIMONIO_CATASTO_WFS` (vuota = contorni spenti). Nessuna migrazione.

## 01/12/2026 – «Mostra» = sola consultazione in tutte le schede; permessi predefiniti dei gruppi

- **Permesso «Mostra»** uguale in tutte le schede di tutte le voci: si guarda, si filtra, si cerca, si cambia la
  vista e si usa «Guida»; non si modifica né si esporta niente. I pulsanti di modifica e di esportazione restano
  visibili ma disattivati, con il suggerimento «Solo consultazione: permesso Mostra» (`ui/permessi.dart`:
  `PermessoScheda`, `soloConsultazione`, `AzioneModifica`). L'API rifiuta con 403 le scritture e le
  esportazioni a chi ha solo «Mostra» sulla scheda (`auth/gruppi.py`: `controlla_voce`, `con_voce`), in
  Patrimonio, Contratti, Atti, Archivi, Trasparenza (Verifiche ANAC, Anticorruzione, Performance) e Strumenti.
- **Permessi predefiniti dei gruppi**: Strumenti «Usa» per tutti (Visitatori compreso), Archivi e Amministrazione
  «Inattivo» tranne Admin, il resto «Mostra»; anche per i gruppi nuovi. Migrazione
  `0081_gruppi_permessi_predefiniti.sql` per le installazioni esistenti, applicata una volta sola.

## 01/12/2026 – Posizioni delle sedi dall'ANNCSU

- **Archivi → Popola da banche dati → Posizioni (ANNCSU)**: latitudine e longitudine delle sedi già presenti dai
  numeri civici dell'Archivio nazionale ANNCSU (Agenzia delle Entrate e ISTAT, indirizzari regionali open data,
  CC BY 4.0). Il worker scarica il file della regione e abbina l'indirizzo di ogni sede (civico esatto, civico
  vicino, solo via, non trovata); l'anteprima mostra le coordinate proposte, quelle attuali e la distanza, con il
  filtro per tipo; «Importa» scrive solo le coordinate delle sedi spuntate, poi la mappa le mostra. Nessuna
  migrazione (tabella `popola_dati` della 0067).

## 29/11/2026 (sera) – riallineamento ai materiali del piano di sviluppo e installazione su datitec

Allineamento a schema del database, regole delle cartelle e decisioni del piano (D107-D111) aggiornati al 27/11/2026.

- **Database NocoBase v8/v9.** v8 eseguita il 6/11 (D107). v9 (D108): `contratti.codice` fino a 10 caratteri con il
  formato `AQNN` (accordo quadro) e `AQNNCANN` (contratto applicativo) e la colonna facoltativa
  `contratti.esecutrice_id` (consorziata esecutrice).
- **Regole delle cartelle v04** (D108): fasi `10_AccessoAtti` e `46_Subaffidamenti` (39 fasi, migrazione
  `0063_fasi_v04.sql`); cartelle degli accordi quadro nella radice CONTRATTI e dei contratti applicativi dentro il
  loro accordo quadro.
- **Immobili da reddito** (decisione del 29/11): campo apposito `sedi.da_reddito`, migrazione v10
  (`deploy/datitec/10_migrazione_v10_immobili_reddito.sql`) e registrazione in NocoBase via API
  (`deploy/datitec/registra_aura_v10.py`, regola D107). Il sottomenu filtra su quel campo; prima della v10 è vuoto.
- **Codici degli appalti unificati** (decisione del 29/11): una sola tabella, `codici_appalti` di NocoBase (voci
  D163-D36C del servizio di documenti), e il codice del contratto in `contratti.codice_appalti_id`. Tolta la tabella
  di AURA (CC01-CC06) da `0050`; in AURA i codici sono in sola lettura.
- **Installazione su datitec:** database `aura` nel MySQL di NocoBase (`crea_database_aura.sql`), permessi anche su
  `codici_appalti`, `compose.datitec.yml` riscritto (nessuna chiave di sviluppo, porte solo su 127.0.0.1, LiteLLM di
  app-ai, contenitori `aura-*`, limiti di memoria), modello `env.datitec.esempio` e istruzioni
  `deploy/datitec/LEGGIMI_installazione_datitec.md`.
- **Correzioni:** migrazioni `0030` e `0050` con chiavi esterne incompatibili su MySQL 8 (collazione diversa da
  `enti`); `0062` con un errore di sintassi (`JOIN … ON DUPLICATE KEY`); pagina Visure che usciva dallo schermo sul
  telefono; 4 test d'interfaccia rimasti indietro rispetto al codice. Python, Flutter (106 test) e lo schema su
  MySQL 8.0 verificati.

## 29/11/2026 – v1

Tutte le aree unite nel ramo `v1` (generale, amministrazione, patrimonio, pacchetti, contratti, atti, integrazione) e
riscrittura sulle tabelle reali di NocoBase (commit 906f394).
