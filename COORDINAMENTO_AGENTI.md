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
  contratti 0050–0059 · atti 0060–0069.
- **Router API**: un file per area in `api/src/routers/` (`patrimonio.py`, `contratti.py`, `archivi.py`, `gruppi.py`…),
  registrato in `api/src/main.py` con una sola riga (conflitto di merge banale).
- **Frontend**: pagine nuove in `frontend/src/lib/ui/<area>/`. Il menu (`home_shell.dart`) è di proprietà dell'agente
  **generale**: gli altri agenti NON lo modificano; espongono una pagina radice con il nome indicato sotto, e il
  coordinatore la collega.
- Chiavi canoniche delle voci del menu principale (usate anche nella matrice permessi Gruppi):
  `home`, `patrimonio`, `contratti`, `atti`, `assistente`, `manutenzione`, `energia`, `archivi`,
  `trasparenza`, `anticorruzione`, `performance`, `feedback`, `strumenti`, `amministrazione`.
  Pagine radice: `PatrimonioPage` (ui/patrimonio/patrimonio_page.dart), `ContrattiPage` (ui/contratti/contratti_page.dart),
  `ArchiviPage` (ui/archivi/archivi_page.dart), `LavoriInCorsoPage` (ui/lavori_in_corso.dart, dell'agente generale).
- **Gruppi** (un utente = un gruppo): Admin, Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori.
  Permesso per voce: `mostra` | `usa` | `inattivo`. Backend: dipendenza `richiede_voce('<chiave>', 'usa'|'mostra')`
  fornita dall'agente amministrazione in `api/src/auth/gruppi.py`; finché non esiste, gli altri agenti la importano
  in modo tollerante o mettono un TODO.
- **Archivio file**: cartella montata `CONTRATTI` (variabile `AURA_ARCHIVIO_CONTRATTI`), sottocartelle configurabili in
  Archivi → Percorsi: affidamenti diretti, accordi quadro, gare, catasto (visure), energia. Leggerle con
  `common/percorsi.py` (agente amministrazione) – chiave → percorso.
- Upload/download documenti: accettare **docx xlsx pptx** oltre a odt/ods/odp (agente generale fornisce la costante comune).
- Dati mancanti (export NocoBase, modelli dell'utente): non inventare dati; progetta schema/import adattabili, metti
  un file `DOMANDE_<area>.md` con le domande aperte e le ipotesi fatte.
- Alla fine: aggiorna `progettazione/aura_<area>.md` con decisioni, cosa è fatto, cosa resta.

## Componenti condivisi proposti dagli agenti
- **contratti** – `frontend/src/lib/ui/comune/tabella_scheda.dart`: `TabellaScheda` (vista doppia Elenco = griglia con tutte le colonne, scorrimento orizzontale, celle modificabili, ordinamento / Scheda singola con doppio clic e righe precedente/successiva), `ColonnaTabella`, `TipoColonna`, `SchedaCampi` (scheda predefinita da riusare dentro schede con schede annidate). Da unificare con la vista di patrimonio (sedi).
- **contratti** – `frontend/src/lib/ui/navigazione.dart`: `NavigazioneAura.istanza` (ChangeNotifier) con `vai(voce, scheda:, parametri:)`, `prendiParametri(voce)` e la scorciatoia `NavigazioneAura.apriCreaAtto(contrattoId, ccnn:)` → voce `atti`, scheda `Crea atto`, parametri `contratto_id`, `ccnn`. Il menu (home_shell, agente generale/coordinatore) deve ascoltarla (esempio nel commento del file); la pagina Crea atto (agente atti) legge i parametri e chiama `GET /api/v1/contratti/contratti/<id>/dati-atto`.
