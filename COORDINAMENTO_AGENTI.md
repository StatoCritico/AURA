# AURA – coordinamento degli agenti (fase di avvio, 28/11/2026)

AURA = **A**zienda **U**SL **R**isorse e **A**utomazione (anche "Romagna Artificiale").
Fork di `francesco74/atti-pa` (Flask API + worker + converter LibreOffice + Flutter Web + MySQL 8 + RabbitMQ),
per l'Ufficio tecnico dell'AUSL della Romagna. Installazione sul server **dati-tec** usando il **MySQL già presente**
(niente container MySQL in produzione: il compose di produzione punta a un MySQL esterno via `DATABASE_URL`).

## Regole comuni
- Repository base locale: `/home/claude/AURA` (branch `v1`). Ogni agente lavora in un proprio clone
  `/home/claude/AURA/wt/<area>` sul branch `aura/<area>` e fa commit piccoli e descrittivi. Non fare push (lo fa il coordinatore).
- Lingua: italiano per UI, commenti, documentazione (stile di atti-pa).
- Flutter non è installato nel container: scrivi Dart con cura, coerente con il codice esistente; se riesci a installare
  l'SDK fallo, altrimenti segnala che la compilazione va verificata. Per Python esegui i test (`pytest`) dove possibile.
- **Migrazioni SQL** in `deploy/k8s/sql/` con numeri riservati per area (niente collisioni):
  generale 0016–0019 · amministrazione 0020–0029 · patrimonio 0030–0039 · pacchetti/archivi 0040–0049 ·
  contratti 0050–0059 · atti 0060–0069. Dal 29/11: 0030_aura_patrimonio_extra (visure, catasto_visure),
  0050_aura_contratti_extra (contratti_aura, ordini_lavoro; codici_appalti tolta il 29/11 sera: tabella unica di NocoBase),
  0062_fasi_v03, 0063_fasi_v04 (fasi 10 e 46, D108), 0108_fasi_v06 (18/12: fasi v06, file progettazione/fasi); le 0030–0032 e 0050–0052
  parallele a NocoBase sono state tolte. Dal 20/12/2026: **0120-0122** modulo RUP (ramo `aura/modulo-rup`: 0120 colonne
  nuove di `contratti`, `cig`, `cup`, `contratti_cup`, via `contratti_aura`; 0121 `proposte_contratto`, `proposte_allegati`,
  `users.sigla_contratti`, permessi; 0122 `email_destinatari`), 0125-0129 CPV, 0130-0134 CCNL.
- **Router API**: un file per area in `api/src/routers/` (`patrimonio.py`, `contratti.py`, `archivi.py`, `gruppi.py`…),
  registrato in `api/src/main.py` con una sola riga (conflitto di merge banale).
- **Frontend**: pagine nuove in `frontend/src/lib/ui/<area>/`. Il menu (`home_shell.dart`) è di proprietà dell'agente
  **generale**: gli altri agenti NON lo modificano; espongono una pagina radice con il nome indicato sotto, e il
  coordinatore la collega.
- Chiavi canoniche delle voci del menu principale (dal 30/11): `home`, `patrimonio`, `contratti`, `atti`,
  `manutenzione`, `energia`, `archivi`, `trasparenza`, `strumenti`, `amministrazione`. Dal 01/12 la matrice dei
  Gruppi ha i permessi per scheda della barra orizzontale (`patrimonio.sedi`, `atti.assistente`,
  `trasparenza.anticorruzione`, `strumenti.feedback`...): tabella unica `VOCI_MENU` in `common/gruppi.py` =
  `vociMenu` in `frontend/src/lib/stato/voci_menu.dart` (un test le confronta). **Chi aggiunge una scheda di primo
  livello la aggiunge in entrambe** (riga nuova nella pagina Gruppi; le pagine filtrano le schede per etichetta).
  Pagine radice: `PatrimonioPage` (ui/patrimonio/patrimonio_page.dart), `ContrattiPage` (ui/contratti/contratti_page.dart),
  `ArchiviPage` (ui/archivi/archivi_page.dart), `LavoriInCorsoPage` (ui/lavori_in_corso.dart, dell'agente generale).
- **Gruppi** (un utente = un gruppo): Admin, Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori.
  Permesso per voce: `mostra` | `usa` | `inattivo`. Backend: dipendenza `richiede_voce('<chiave>', 'usa'|'mostra', scheda=...)`
  fornita dall'agente amministrazione in `api/src/auth/gruppi.py`; finché non esiste, gli altri agenti la importano
  in modo tollerante o mettono un TODO.
- **Archivio file**: cartella montata `CONTRATTI` (variabile `AURA_ARCHIVIO_CONTRATTI`) con la struttura delle regole
  v04 (`AA\X\AAXNN_SIGLA_OggettoBreve\NN_Fase`; accordi quadro `AQNN_Oggetto` nella radice e applicativi
  `AQNN_Oggetto\AQNNCANN_Oggetto`, D108): la chiave `contratti` è la radice stessa e la cartella di ogni
  contratto è `contratti.percorso_cartella` di NocoBase; catasto (visure) ed energia hanno una sottocartella
  configurabile in Archivi → Percorsi. Leggerle con `common/percorsi.py` – chiave → percorso.
- **AURA unica interfaccia e autonoma da Bitrix24 (18/12/2026, decisioni dell'utente)**: NocoBase non si usa più;
  tutte le tabelle dei dati si modificano in AURA (tranne ciò che è calcolato o di sistema: codici assegnati dai
  trigger, id, date, `bitrix_id`); le migrazioni di AURA **possono** cambiare vincoli, trigger e righe di quelle
  tabelle, prudenti e rieseguibili (con una tabella provvisoria se servono trigger e la tabella manca, come la 0109,
  perché la CI esegue le migrazioni su un database senza le tabelle dei dati). Flusso invertito: nessun dato da
  Bitrix24 verso AURA. Dettagli: `progettazione/aura_nocobase.md` (riquadro iniziale), `progettazione/aura_contratti.md`.
- **Database NocoBase (29/11/2026, decisione dell'utente; superata in parte il 18/12, punto sopra)**: patrimonio e contratti sono le tabelle REALI del database
  `nocobase` su datitec (MySQL 8.4, porta 3307), fonte autorevole con trigger, CHECK e copie notturne di Bitrix24:
  AURA le legge e le scrive (`NOCOBASE_DATABASE_URL`, `common/nocobase/`, `db_nocobase()` in `api/src/deps.py`) senza
  mai alterarne la struttura né cancellare righe (`valido_al`), con `origine='aura'` e `modificato_da` = utente AURA.
  Nel database di AURA solo ciò che NocoBase non ha. Regole, permessi (`deploy/datitec/permessi_nocobase.sql`),
  colonne v7/v8/v9/v10 e rischi: `progettazione/aura_nocobase.md`. Migrazioni del database `nocobase` preparate da AURA
  in `deploy/datitec/` (v10 `sedi.da_reddito`), con la registrazione in NocoBase SOLO via API (`registra_aura_v10.py`, D107). **Nessuna migrazione AURA crea tabelle che esistono in
  NocoBase**; per i test: `common/nocobase/prova.py` (tabelle su SQLite + campione).
- Upload/download documenti: accettare **docx xlsx pptx** oltre a odt/ods/odp (agente generale fornisce la costante comune).
- Dati mancanti (export NocoBase, modelli dell'utente): non inventare dati; progetta schema/import adattabili, metti
  un file `DOMANDE_<area>.md` con le domande aperte e le ipotesi fatte.
- Alla fine: aggiorna `progettazione/aura_<area>.md` con decisioni, cosa è fatto, cosa resta.

## Componenti condivisi proposti dagli agenti
- **contratti** – `frontend/src/lib/ui/comune/tabella_scheda.dart`: `TabellaScheda` (vista doppia Elenco = griglia con tutte le colonne, scorrimento orizzontale, celle modificabili, ordinamento / Scheda singola con doppio clic e righe precedente/successiva), `ColonnaTabella`, `TipoColonna`, `SchedaCampi` (scheda predefinita da riusare dentro schede con schede annidate). Da unificare con la vista di patrimonio (sedi).
- **nocobase** – `common/nocobase/` (modelli delle tabelle reali su `BaseNocobase`, `db.py` con le colonne presenti e
  il confronto dello schema, `scrittura.py` con `seleziona`/`leggi`/`inserisci`/`chiudi`/`segna_modifica`/`conta`,
  `prova.py` per i test); `deploy/manutenzione/verifica_schema_nocobase.py`.
- **contratti** – `frontend/src/lib/ui/navigazione.dart`: `NavigazioneAura.istanza` (ChangeNotifier) con `vai(voce, scheda:, parametri:)`, `prendiParametri(voce)` e la scorciatoia `NavigazioneAura.apriCreaAtto(contrattoId, ccnn:)` → voce `atti`, scheda `Crea atto`, parametri `contratto_id`, `ccnn`. Il menu (home_shell, agente generale/coordinatore) deve ascoltarla (esempio nel commento del file); la pagina Crea atto (agente atti) legge i parametri e chiama `GET /api/v1/contratti/contratti/<id>/dati-atto`.
