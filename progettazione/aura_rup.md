# AURA – Anagrafica dei RUP: importazione e aggiornamento da Word, Excel, LibreOffice o CSV (area «rup», 08/12/2026)

> **23/12/2026:** la scheda RUP è in **Amministrazione → Organizzazione → RUP**, permesso `amministrazione.rup` (prima Contratti → RUP,
> `contratti.rup`). Dove sotto si legge «Contratti → RUP» si intende questa. Gli indirizzi dell'API non cambiano.

Richiesta dell'utente: importare in AURA l'anagrafica completa dei RUP dell'Ufficio tecnico, per la
preparazione degli atti. La fonte è **un solo documento Word (.docx)** con l'elenco dei RUP; per ogni RUP le
righe che oggi si copiano a mano nei modelli di Word degli atti:

```
Il sottoscritto [Titolo] [Nome Cognome],
nato a [luogo] il [data] codice fiscale [CF],
in servizio presso l’U.O. [unità operativa] individuato quale
```

Il formato esatto del file reale non è noto (l'esempio è arrivato con i dati sostituiti da segnaposto): il
lettore è tollerante e **non indovina** — ciò che non riconosce resta visibile con il testo originale.

Seconda richiesta (stesso giorno): «l'elenco deve poter essere accettato in docx, excel, libreoffice o csv (il
codice riconosce automaticamente la forma) e deve permettere aggiornamento oltre che importazione (aggiornamento
tiene fissi i nomi+cognomi esistenti e aggiorna il resto, importazione analizza e se ci sono cambiamenti propone
di sovrascriverli)».

## Decisioni

1. **La tabella `rup` non si altera** (deviazione motivata dal compito, che chiedeva colonne nuove in `rup`).
   `rup` è una tabella dei dati dell'ufficio tecnico creata da NocoBase; la regola vincolante del 29/11
   (`progettazione/aura_dati_ente.md`, `deploy/k8s/sql/README.md`) dice che nessuna migrazione di AURA ne crea
   o ne altera la struttura, e su datitec la migrazione si esegue sul database `aura`, dove `rup` (finché AURA
   usa `NOCOBASE_DATABASE_URL`) non c'è. La 0093 crea quindi **`rup_anagrafica`** nel database di AURA,
   collegata per `rup.id` (vale anche con il database unico dopo la fusione), più `rup_impostazioni`.
   Il modello `Rup` resta com'è; i campi nuovi sono in `RupAnagrafica` (`common/contratti/modelli.py`).
   Il vantaggio in più: i dati personali stanno separati dalla tabella che leggono le copie notturne.
2. **Codice fiscale e data di nascita cifrati a riposo** con `common/cifratura.py` (CHIAVE_CIFRATURA),
   come i segreti: `codice_fiscale_cifrato`, `data_nascita_cifrata` (data ISO cifrata, perciò TEXT e non DATE),
   più `codice_fiscale_impronta` (HMAC-SHA256 con la stessa chiave) per riconoscere lo stesso codice senza
   decifrare. Non rompe gli atti: l'API decifra al momento di comporre i testi. Senza CHIAVE_CIFRATURA
   l'importazione si ferma (503) invece di salvare in chiaro. Se la chiave cambiasse, i due campi andrebbero
   reimportati (lo dice il messaggio di errore).
3. **Scrittura nella tabella `rup`**: nome («Nome Cognome»), e-mail, titolo, nome per i documenti
   («Titolo Nome Cognome»), attivo; righe nuove e aggiornamenti, **mai** cancellazioni né disattivazioni
   dall'importazione (dal 18/12/2026 solo l'amministratore elimina un RUP, con «Elimina RUP…»: vedi sotto).
   Con il database `nocobase` separato serve `GRANT INSERT, UPDATE ON nocobase.rup` (DELETE per «Elimina RUP»; file
   `deploy/datitec/permessi_nocobase_rup.sql`, aggiunto anche a `permessi_nocobase.sql`; `rup` in
   `TABELLE_SCRITTE`). Senza il permesso la conferma risponde 403 con un messaggio chiaro e non scrive nulla.
4. **E-mail di un RUP esistente, con i contratti a cascata**: in Importazione resta quella presente e un'e-mail
   diversa (dal file o da Active Directory) è una modifica proposta, non spuntata; in Aggiornamento si applica
   come gli altri campi. L'anteprima dice «N contratti passeranno alla nuova e-mail»; alla conferma si
   aggiornano `rup.email` e poi `contratti.rup_email` (con `modificato_da`) nella stessa transazione, audit con
   i conteggi (`email_cambiate`, `contratti_aggiornati`). Se ci sono contratti serve anche «Usa» su Contratti →
   Contratti. I permessi SQL su `contratti` (INSERT, UPDATE) e `TABELLE_SCRITTE` c'erano già. Dalla scheda RUP
   l'e-mail non si modifica a mano. **Regola (8/12/2026): l'anagrafica dei RUP autorevole è in AURA; AURA
   alimenta Bitrix24**, mai il contrario: le copie notturne non scrivono né `rup` né `contratti.rup_email`, e
   portano ogni notte il RUP dei contratti verso Bitrix24; dopo un cambio di e-mail AURA accoda subito l'invio
   dei contratti toccati (Archivi → Webhook, `progettazione/aura_bitrix.md`), se il webhook è attivo con
   l'invio immediato acceso.
4bis. **Due modalità** (`modalita`): **Importazione** aggiunge i nuovi e propone le modifiche dei presenti
   (riconosciuti da codice fiscale, nome o e-mail), con «Accetta tutte le modifiche» per riga e globale;
   **Aggiornamento** lavora solo sui RUP presenti, riconosciuti da nome+cognome (senza maiuscole, accenti e spazi
   doppi, nell'ordine risolto dal lettore: «Nome Cognome» di `rup.nome` o nome e cognome separati
   dell'anagrafica), non cambia mai nome e cognome (completa solo i campi separati ancora vuoti, scritti come in
   `rup.nome`), sovrascrive tutti gli altri campi presenti nel file con una sola conferma; le righe senza
   corrispondenza sono «non presenti in AURA» e non si aggiungono; due RUP con lo stesso nome → «da sistemare».
   La conferma in Aggiornamento rifiuta righe nuove e ignora una richiesta di cambiare il nome. In entrambe: un
   campo vuoto nel file non cancella il dato in AURA (lo dice l'anteprima) e nessun RUP assente si tocca.
   In Aggiornamento Active Directory e il modello dell'e-mail non si usano: vale l'e-mail del file, se c'è.
5. **Active Directory senza account di servizio**: la configurazione dell'ente (Amministrazione → Accesso) ha
   solo il bind con le credenziali dell'utente. Nell'anteprima chi importa può scrivere il proprio utente e la
   propria password AD (facoltativi): bind in sola lettura, ricerca per `givenName`+`sn` e poi `displayName`
   nei due ordini, al massimo 5 risultati per persona, tempo per ricerca = `timeout` della configurazione,
   60 s in tutto (90 s di limite esterno); la password non si salva, non va nei log e il campo si svuota.
6. **Permessi**: nuova scheda `contratti.rup` («RUP», in `VOCI_MENU` e `vociMenu`). «Mostra» per consultare
   (codice fiscale e data di nascita mascherati), «Usa» per importare e modificare. Nasce con il permesso
   iniziale (Admin «Usa», gli altri «Mostra»): chi deve importare va abilitato in Amministrazione → Gruppi.
   In `/contratti/<id>/dati-atto` codice fiscale e data di nascita compaiono a chi ha «Usa» sulla scheda RUP
   o su «I miei atti» (chi scrive gli atti).
7. **Nessun dato al modello linguistico**: il flusso non chiama l'LLM. Nei log solo conteggi; nell'audit
   (`contratti.rup`, `IMPORTA`) utente, data, nome del file e numeri di nuovi/aggiornati/invariati.
   Nota: i valori precompilati in una bozza (es. `rup_codice_fiscale`) stanno nella bozza come gli altri
   campi; se l'atto viene poi verificato con un modello esterno vale la pseudonimizzazione della Riservatezza.
8. **Il file non si salva**: si legge in memoria nella sola richiesta di anteprima (massimo 10 MB, 5000 righe,
   60 colonne). Formati e lettura in `common/contratti/rup_formati.py` (sezione sotto). python-docx NON è una
   dipendenza dell'API (si usa solo nei test se installato); openpyxl sì (già nei requisiti dell'API).

## Come si legge il documento (`common/contratti/rup_import.py`)

Testo: tutti i paragrafi del corpo nell'ordine, anche dentro le tabelle; tabulazioni = spazio, a capo manuale
= a capo; il testo cancellato con le revisioni non conta. Il testo si divide in blocchi a ogni «Il
sottoscritto» / «La sottoscritta» (maiuscole indifferenti, spazi e a capo qualsiasi).

| Variante | Come la tratto |
|---|---|
| «La sottoscritta», «nata», «individuata» | forma **femminile** presa dal testo, mai dal nome. Se nello stesso blocco le forme sono mescolate: forma vuota, avviso di errore, si sceglie nell'anteprima. Il codice fiscale di sesso diverso dà solo un avviso |
| Titolo davanti al nome | riconosciuti (con o senza punti/spazi): Ing., Arch., Geom., Dott., Dott.ssa, D.ssa, Dr., Dr.ssa, Dott. Ing., Dott. Arch., Per. Ind., P.I., P. Ind., Perito industriale/edile, Avv., Rag., Prof., Prof.ssa, Sig., Sig.ra, Ingegnere, Architetto, Geometra, Dottore/Dottoressa; anche più titoli di fila. Si conserva **come è scritto**. Una parola breve col punto non in elenco («Ingg.») si tiene come titolo con un avviso |
| Nome e cognome | prima con le **lettere del codice fiscale** (prova tutte le divisioni, anche «Cognome Nome»); poi le parole tutte in MAIUSCOLO = cognome (ROSSI Mario); poi le particelle (De, Del, Della, Di, Da, Dal, Dalla, Lo, La, Van, Von, San…) aprono il cognome; con tre o più parole senza altro aiuto vale la regola scelta nella pagina («l'ultima è il cognome» predefinita, oppure «la prima è il nome») **con un avviso** |
| Tutto in maiuscolo | parole riportate con l'iniziale maiuscola (D'ANGELO → D'Angelo), con una nota |
| Apostrofi tipografici (’ ‘ ʼ ` ´) e l'apostrofo semplice | riconosciuti ovunque; «l’» davanti all'U.O. si conserva com'è (anche «la », «il »…) per riscriverlo uguale |
| Spazi doppi, spazi non separabili, a capo, testo spezzato in più run | normalizzati per la lettura; il **testo originale** del blocco resta per l'anteprima |
| «nato a … il …» | luogo = testo tra «nato a/ad/in» e la data (la sigla della provincia resta: «Forlì (FC)»); «il» o «in data» facoltativi (nota se manca) |
| Data | 01/03/1970, 1.3.1970, 1-3-70 (anno a due cifre: secolo che rende la persona maggiorenne, con avviso), 1 marzo 1970, 1° marzo 1970, mesi abbreviati (gen, feb., sett.…). Data impossibile = errore. Il **formato** si ricorda (gg/mm/aaaa, g.m.aaaa, g mese aaaa, g° mese aaaa) per riscriverla uguale |
| Codice fiscale | dopo «codice fiscale», «cod. fisc.», «C.F.», «CF» (anche senza etichetta, con avviso); controlli: 16 caratteri, forma di persona fisica (con omocodia), carattere di controllo (`carattere_controllo_cf` di `common/riservatezza`); coerenza con la data di nascita e con la forma (avvisi). Codice non valido = errore, riga «da sistemare» |
| «in servizio presso l’U.O. …» | U.O. = testo fino a «individuato/a quale», senza l'articolo (salvato a parte) |
| Testo dopo «individuato/a quale» | conservato (`testo_seguente`) e mostrato come nota; le righe dopo, se contengono una nascita o un codice fiscale, diventano un blocco a parte «non riconosciuto» |
| Testo fuori dai blocchi (titoli, intestazioni) | blocco **«non riconosciuto»** con il testo, mai scartato |
| Blocco senza nome o senza nascita, codice fiscale e «individuato» | **«non riconosciuto»** con il testo originale |
| Parti mancanti (luogo, data, CF, U.O.) | il RUP resta, con un avviso di errore per ogni parte: riga «da sistemare» |
| Testo tra le parti non interpretato | avviso «testo non interpretato: «…»» |

**Se il formato reale è diverso**: nulla si perde e nulla si scrive senza conferma. Un documento senza «Il
sottoscritto/La sottoscritta» dà un solo blocco «non riconosciuto» con tutto il testo; parti scritte in
altro modo (es. «residente», «matricola», un'altra etichetta del codice fiscale) compaiono come avvisi «testo
non interpretato» o come dati mancanti da completare a mano nell'anteprima. In quel caso basta mandarmi un
blocco anonimizzato del formato vero per aggiungere la variante (le regole sono tutte in `rup_import.py`).
I vecchi `.doc` e `.xls` si convertono con LibreOffice (servizio documenti); se il servizio non risponde, il
messaggio chiede di salvarli come `.docx` o `.xlsx`. Per i fogli: un'intestazione con nomi di colonna diversi da
quelli previsti si vede subito nella mappa delle colonne («non riconosciuta»); basta rinominare l'intestazione.

## Formati (`common/contratti/rup_formati.py`)

Il formato si riconosce **dal contenuto**: archivio zip → `mimetype` OpenDocument (testo → .odt, foglio → .ods)
o parte principale Office (`word/document.xml` → .docx, `xl/workbook.xml` → .xlsx/.xlsm); contenitore OLE dei
vecchi Office → .doc (flusso «WordDocument») o .xls («Workbook»), convertiti con il servizio documenti
(LibreOffice, `DocumentiClient.converti`; se non risponde: 503 «salva il file come .docx o .xlsx»); PDF → errore
chiaro; il resto è testo: CSV se un separatore (`;`, tabulazione, `,`) dà lo stesso numero di colonne su
almeno il 60% delle righe (e le righe sono almeno due, o la sola riga è un'intestazione), altrimenti testo
semplice letto come il Word. Codifica: UTF-8 con o senza BOM, altrimenti Windows-1252. L'estensione serve
solo per i vecchi .doc/.xls ambigui. Sicurezza: openpyxl con `keep_vba=False` e `data_only=True` (nessuna macro
né formula eseguita), XML con `resolve_entities=False`, `no_network=True`; limiti di dimensione, righe,
colonne e ripetizioni di Calc (`number-columns-repeated`, `number-rows-repeated`).

- **Testo** (.docx, .odt, testo): lo stesso lettore dei blocchi «Il sottoscritto…» (sotto). Nell'.odt contano
  `text:p` e `text:h` anche nelle tabelle, `text:s`, tabulazioni e a capo; note, commenti e revisioni no.
- **Tabelle** (.xlsx/.xlsm, .ods, CSV): il primo foglio con dati; la **riga di intestazione** è quella, fra le prime
  20, con più colonne riconosciute (almeno due, o una «nome e cognome»); il testo sopra resta visibile come «non
  riconosciuto». Sinonimi (senza maiuscole, accenti e punteggiatura): titolo; nome; cognome; nome e cognome,
  cognome e nome, nominativo, RUP, dipendente, responsabile; sesso, genere, forma; luogo di nascita, nato a,
  comune di nascita, luogo; data di nascita, nato il, nascita, data; codice fiscale, C.F., CF, cod. fisc.;
  unità operativa, U.O., servizio, struttura, ufficio, reparto, in servizio presso; e-mail, mail, posta,
  posta elettronica. Le colonne non riconosciute compaiono nell'anteprima («→ non riconosciuta»), con la mappa
  colonne → campi, il formato e (CSV) separatore e codifica. Valori: data di Excel/Calc come data, numero
  seriale di Excel, testo italiano come nel Word; sesso M/F, maschio/femmina, maschile/femminile, uomo/donna,
  «Il sottoscritto»/«La sottoscritta» (altro: errore); «Ing. Mario» nella cella del nome → titolo separato;
  colonna «nome e cognome» divisa come nel Word (codice fiscale, maiuscolo, particelle, regola); «l’» davanti
  all'U.O. separato; e-mail del file controllata. Una cella con il testo «Il sottoscritto … individuato quale»
  passa dal lettore del testo e le altre colonne lo completano; senza intestazione ma con quel testo nelle celle
  si legge il testo; senza intestazione e senza testo, ogni riga è «non riconosciuta». Righe vuote ignorate.

## E-mail

Ordine della proposta (`proponi_email` in `common/contratti/rup_anagrafica.py`), in Importazione:

0. **colonna e-mail del file**, se c'è (provenienza `file`, stato `dal_file`; AD la conferma o dà un avviso).

1. **modello** impostato dall'utente nella finestra e ricordato per l'ente (`rup_impostazioni`); **nessun
   modello predefinito** né dominio inventato. Segnaposto: `{nome}`, `{cognome}`, `{iniziale_nome}`,
   `{iniziale_cognome}`; ogni parte in minuscolo, senza accenti, apostrofi, spazi e segni
   (D’Àmico → damico). Regole configurabili: nomi doppi «tutti» (mariagrazia) o «solo il primo» (maria);
   cognomi doppi «tutti» (delucarossi) o «solo il primo» (deluca: la particella resta con il suo cognome);
   separatore fra le parti (niente, «.», «-», «_»).
2. **Active Directory** (se configurato e se chi importa dà le credenziali): una sola e-mail trovata la
   conferma (`confermata_ad`) o la corregge (`corretta_ad`, avviso); più persone: si tiene il modello se è fra
   quelle, altrimenti avviso (`ad_ambigua`); nessuna: `non_trovata_ad`.
3. **RUP già presente** (stesso codice fiscale, poi stesso nome in un solo RUP, poi stessa e-mail): tiene la
   sua e-mail (`esistente`).

Ogni proposta ha `provenienza` (modello / ad / esistente) e `stato`; senza e-mail la riga è «da sistemare».

## Flusso e API (`api/src/routers/contratti.py`)

| Metodo | Percorso | Permesso | Cosa |
|---|---|---|---|
| GET | `/api/v1/contratti/rup` | Mostra (scheda RUP) | RUP con anagrafica; CF e data in chiaro solo con Usa |
| PUT | `/api/v1/contratti/rup/<id>` | Usa | modifica a mano (non l'e-mail) |
| GET/PUT | `/api/v1/contratti/rup/import/impostazioni` | Mostra / Usa | modello dell'e-mail e regole |
| POST | `/api/v1/contratti/rup/import/anteprima` | Usa | multipart `file` (qualunque formato sopra), `modalita` (importazione/aggiornamento) + facoltativi regole, `ad_utente`, `ad_password`; risposta con `lettura` (formato, colonne, intestazione, dettagli), `righe`, `conteggi`, `nota`; non scrive |
| POST | `/api/v1/contratti/rup/import/conferma` | Usa (+ Usa su Contratti se cambia un'e-mail con contratti) | `{file, modalita, righe: [{indice, rup_id, dati, campi}]}`; tutto o niente; esito con `email_cambiate`, `contratti_aggiornati` |

Azioni dell'anteprima: **nuovo**, **aggiorna** (differenze campo per campo: titolo, nome e cognome nella tabella
RUP, nome, cognome, e-mail, forma, luogo e data di nascita, codice fiscale, unità operativa; un dato assente dal
documento non cancella quello presente), **invariato**, **da sistemare** (errori o e-mail mancante: non
selezionata), **non riconosciuto** (non importabile), **non presente in AURA** (solo Aggiornamento). Le
differenze sull'e-mail hanno `contratti` (quanti passeranno alla nuova). Conferma: un RUP esistente si aggiorna solo nei campi
spuntati; controlli ripetuti sui valori corretti a mano; e-mail o codice fiscale già di un altro RUP, righe con la
stessa e-mail, CF non valido → 422 con l'elenco delle righe e nulla scritto.

## Interfaccia (`frontend/src/lib/ui/contratti/rup.dart`)

Contratti → **RUP** (nuova scheda): elenco/scheda con titolo, nome e cognome, forma, luogo, data e CF (mascherati
senza «Usa»), U.O., attivo, nome per i documenti, i due testi composti, origine dell'importazione. Pulsante
**«Importa o aggiorna RUP»**: scelta Importazione / Aggiornamento, «Scegli file» (Word, Excel, LibreOffice, CSV,
anche .doc e .xls) con accanto il **«?»** che apre la guida «Come preparare il file» (`rup_guida.dart`, unica
fonte del testo: formati, esempio del testo Word, intestazioni consigliate e sinonimi, date e CSV, Importazione e
Aggiornamento, righe non riconosciute; la stessa guida si apre in modalità guida cliccando sulla zona del file; un
test Python controlla che le intestazioni e i sinonimi citati siano riconosciuti dal lettore), formato riconosciuto e
mappa delle colonne, modello dell'e-mail e regole, credenziali AD facoltative, «Mostra
l'anteprima», filtri per azione, una scheda per blocco con casella per includere, campi correggibili (titolo, nome,
cognome, forma, e-mail con il suo stato, U.O.), differenze da spuntare con «Accetta tutte le modifiche» per riga e globale, avvisi, testi composti, testo
originale; «Importa le righe selezionate» e riepilogo. In Aggiornamento le schede sono in sola lettura, le
modifiche si applicano tutte e il pulsante è «Aggiorna i RUP».

### Correzioni al volo nell'anteprima (18/12/2026)

- In ogni riga sono correggibili anche **luogo di nascita**, **data di nascita** (si scrive come
  24/05/1979 o 24 maggio 1979) e **codice fiscale**; in Aggiornamento tutto tranne nome e cognome (la chiave).
- Ogni correzione, dopo una breve pausa di scrittura, si ricontrolla con
  `POST /rup/import/ricontrolla` (`ra.ricontrolla`, nulla si scrive): data esistente e non futura, codice
  fiscale (lunghezza, forma, carattere di controllo), coerenza fra codice fiscale e nome, cognome, data e
  forma, dati mancanti. Tornano i dati normalizzati (data ISO, codice fiscale maiuscolo), gli avvisi, i
  testi dell'atto e i **bloccanti** (i motivi per cui la conferma rifiuterebbe la riga): stato della riga e
  conteggi si aggiornano; una riga «da sistemare» corretta si propone per l'importazione e resta visibile
  anche sotto il filtro. «Importa» ricontrolla prima le correzioni in sospeso e si ferma se una riga scelta
  ha ancora bloccanti, dicendo quali.
- **Unità operativa**: si scrive o si sceglie dall'elenco delle **strutture attive** dell'ente
  (Amministrazione → Strutture); se manca o non è fra le strutture, il campo lo dice e l'elenco si apre al
  clic, filtrato da ciò che si scrive. Scegliendola, se il documento non aveva l'articolo, AURA propone
  «l’» davanti a vocale e «il »/«la » per i nomi più comuni.
- Un blocco **non riconosciuto** si può «Compilare a mano come nuovo RUP».

### Correzioni a mano e unione dei doppioni (18/12/2026, sera)

- **Codice fiscale con caratteri in mezzo**: `pulisci_cf` tiene solo lettere e cifre (spazi, punti, trattini,
  spazi unificatori, trattini morbidi e spazi a larghezza zero che Word lascia nei documenti); i blocchi del
  documento si leggono senza i caratteri invisibili. Un codice giusto ma scritto con spazi resta valido (solo
  un avviso informativo).
- **Scheda RUP**: con «Usa» si cambiano titolo, nome, cognome (che aggiornano anche il nome della tabella RUP
  e il nome per i documenti), forma, luogo e data di nascita, codice fiscale, unità operativa, attivo;
  **l'amministratore** cambia anche «Nome e cognome» della tabella RUP (testo libero) e l'**e-mail**, che
  sposta sulla nuova i contratti del RUP nella stessa transazione e li invia subito a Bitrix24 se il webhook
  è attivo. Un'e-mail o un codice fiscale già di un altro RUP si rifiutano, con il suggerimento di unirli.
- **Unisci RUP** (amministratore; `GET /rup/unione?tieni=&doppione=`, `POST /rup/<id>/unisci`): la stessa
  persona inserita due volte. Resta la riga selezionata, con la sua e-mail («Scambia chi resta» per tenere
  l'altra); campo per campo si sceglie quale valore tenere (proposto quello di chi resta, o dell'altra se il
  primo è vuoto). I contratti con l'e-mail del doppione passano a chi resta; il doppione non si cancella:
  diventa non attivo, senza codice fiscale e data di nascita, con «unito nel RUP id …» in «Importato da».
- **Tabelle**: l'evidenziazione al passaggio del mouse si vede su tutte le righe (riga su `Material`, non su
  un `Container` colorato che la nascondeva nelle righe a fondo alterno).

### Colonna «Contratti», Elimina RUP ed eliminazione del doppione (18/12/2026, notte)

Richiesta: «i rup li ha uniti ma non ha cancellato quello doppio, va aggiunta anche una funzione elimina rup
(che verifica quanti contratti ha collegati e chiede a chi "riversarli"); il numero dei contratti associati va
mostrato nella tabella rup in una colonna Contratti a destra di Attivo».

- **Colonna «Contratti»** (subito dopo «Attivo», sola lettura): `GET /rup` aggiunge `contratti` a ogni riga,
  calcolato con **una sola query raggruppata** (`ra.contratti_per_email(..., solo_correnti=True)`: `GROUP BY
  lower(rup_email)`). Tutti i tipi insieme (affidamenti diretti, accordi quadro, contratti applicativi, bandi
  di gara, servizi professionali, utenze: ognuno vale 1), confronto dell'e-mail in minuscolo.
  **Scelta: si contano solo le righe correnti** (`valido_al` vuoto o futuro), come gli elenchi dei contratti
  (`scrittura.seleziona`: le righe chiuse si vedono solo con «storico»). Le righe chiuse non sono versioni (lo
  storico delle modifiche è in `contratti_storico`) ma contratti «tolti»: non si mostrano nella colonna, però
  contano per l'eliminazione (sotto).
- **Elimina RUP…** (solo amministratore, come Unisci; pulsante accanto a «Unisci RUP…», sulla riga
  selezionata). Eccezione voluta alla regola «non si cancella mai una riga», chiesta dall'utente per i doppioni.
  - `GET /rup/<id>/eliminazione` (`ra.anteprima_eliminazione`, non scrive): `contratti` (correnti),
    `contratti_chiusi`, `da_riversare` (tutti), `altri_riferimenti`.
  - `DELETE /rup/<id>?riversa_a=<id>` (anche nel corpo JSON): se il RUP ha contratti, **anche chiusi**,
    `riversa_a` è obbligatorio (422 senza): `contratti.rup_email` deve sempre essere un RUP della tabella (il
    trigger dell'archivio lo controlla a ogni modifica, e un contratto chiuso con un RUP inesistente
    bloccherebbe una sua futura correzione). Non si riversa sullo stesso RUP né su un RUP inesistente o senza
    e-mail valida (422). I contratti passano all'e-mail del RUP scelto, poi si cancellano la riga di `rup` e
    le sue righe di `rup_anagrafica`, tutto nella stessa transazione (`_salva` dopo; se il database rifiuta,
    rollback delle due sessioni e messaggio «nulla è cambiato»; se manca il permesso DELETE, il messaggio
    indica `deploy/datitec/permessi_nocobase_rup.sql`). Audit `ELIMINA` con soli id e conteggi; invio a
    Bitrix24 dei contratti spostati se il webhook è attivo (`accoda_dopo_modifica`, come in Unisci).
  - Finestra (`EliminaRupDialog`): dice quanti contratti ha (e quanti chiusi); se ne ha, l'elenco «Riversa i
    contratti su» con gli **altri RUP attivi con e-mail**, quelli con lo stesso cognome in cima
    (`altriRupPerCognome`, la stessa regola di Unisci); «Riversa ed elimina» resta spento finché non si
    sceglie. Senza contratti basta «Elimina».
  - **Altri riferimenti al RUP** (controllati in `common/dati_ente/modelli.py` e nelle migrazioni): per id o
    e-mail solo `contratti.rup_email` (riversati) e `rup_anagrafica.rup_id` (cancellata). Gli **interventi**
    di Bitrix24 riportano il RUP solo per **nome** (`interventi.rup_nome`, copia notturna in sola lettura):
    AURA non li tocca; la finestra dice quanti sono, se ce ne sono. I **ruoli** (`ruoli.collega_nome`) e lo
    storico dei giri del webhook (e-mail scritte come registro) non sono riferimenti da aggiornare. Gli
    utenti di AURA con la stessa e-mail del RUP vedono gli atti dei contratti di cui sono RUP: dopo il
    riversamento seguono la nuova e-mail, come in Unisci.
- **Unisci RUP**: casella **«Elimina il doppione dopo l'unione»**, spuntata per impostazione
  (`elimina_doppione` in `POST /rup/<id>/unisci`): dopo l'unione il doppione, rimasto senza contratti, si
  elimina nella stessa transazione (`ra.elimina` con `riversa_a` = chi resta, che copre anche il caso di due
  righe con la stessa e-mail). Senza spunta resta com'era: non attivo, con «unito nel RUP id …».
- **Il caso 7 e 59**: l'unione fatta prima di questa versione ha lasciato la 59 non attiva, senza contratti.
  Per toglierla: seleziona la riga **59** → **Elimina RUP…** → «Non ha contratti» → **Elimina**.

## Assistenti al RUP (19/12/2026)

Richiesta dell'utente del 19/12/2026: «ogni RUP può associare a ciascuno dei suoi contratti un assistente al
RUP, che assume gli stessi poteri: occorre un campo apposta nella tabella contratti, e una pagina Assistenti,
dove ogni RUP vede tutte le associazioni contratti-assistenti e tramite caselle a discesa ricercabili può fare
una nuova associazione; gli assistenti stanno a loro volta nell'elenco dei RUP». Risposte: associa solo il RUP
del contratto; alle 00:10 l'utente ha aggiunto «anche gli admin possono associare gli assistenti ai RUP».

**Dati** (migrazione `0116_assistenti_rup.sql`, colonne facoltative del modello `Contratto`):
- `contratti.assistente_rup_email` (VARCHAR 255, stessa collazione di `rup_email`, indice
  `ix_contratti_assistente_rup`): un solo assistente per contratto, e-mail scritta come nella tabella `rup`;
- `contratti.assistente_rup_conferma`: l'e-mail del RUP del contratto quando l'assistente è stato associato
  o confermato (scelta dell'agente: serve a segnalare il cambio del RUP senza un'altra tabella).
Nessun trigger e nessun vincolo verso `rup`: i controlli li fa AURA (`common/contratti/assistenti.py`).

**Chi associa**: il RUP del contratto (e-mail dell'utente riconosciuta come in I miei atti,
`atti_aura.rup_dell_utente`, confronto senza maiuscole) e l'amministratore (ruolo ADMIN) su qualunque
contratto; nessun altro, nemmeno gli Amministrativi. L'assistente è un RUP **attivo** dell'elenco, diverso dal
RUP del contratto. Scheda «Assistenti» (`contratti.assistenti`): «Mostra» per vedere, «Usa» per scrivere; nasce
con il permesso della scheda Contratti del gruppo (`gruppi.voci_precedenti`). Nel generico elenco dei
contratti e nella scheda del contratto la colonna «Assistente al RUP» è in sola lettura (PUT `/contratti`
risponde 422 con il rimando alla scheda Assistenti).

**Poteri**: l'assistente ha sul contratto i poteri del RUP. Un solo punto: `atti_aura.contratti_del_rup(...,
anche_assistente=True)` (predefinito) → `assistenti.ids_del_rup`. Ne seguono: I miei atti (elenco, apertura,
modifica, verifiche, contatore della Home, strumento MCP `atti_del_contratto`), eliminazione nelle fasi con
gestione «RUP» e «Mista» (`puo_eliminare`). Il filtro «per RUP» di Admin e Amministrativi conta il solo RUP
(`anche_assistente=False`). Quando l'utente opera su un atto solo come assistente (non RUP, non autore)
`ambito_bozze.accessibile` lo segna e `deps.audit` aggiunge `come_assistente_rup: true` e `contratto_id` al
dettaglio di ogni registrazione della richiesta. Le associazioni vanno nell'audit `contratti.assistenti`
(ASSOCIA, CAMBIA, CONFERMA, TOGLIE) con prima/dopo, RUP e `da_amministratore`.

**Restano del RUP** (non sono poteri): i segnaposto `rup_*` degli atti e l'invio del RUP a Bitrix24.
**Avvisi normativi** (decisione dell'utente del 19/12/2026, 07:10: «vanno anche all'assistente al RUP»): quando
cambia un articolo citato negli atti del contratto, l'avviso va all'autore, al RUP e all'assistente al RUP
(`common/monitoraggio/avvisi.py`, ruolo «assistente al RUP del contratto»), solo se l'assistente è un RUP attivo
dell'elenco, come per i poteri; un avviso per persona anche se ha più ruoli. Le scritture su contratti,
interventi, ruoli e OdL dipendono, come prima, dai permessi del gruppo e non dal RUP: nulla da estendere.

**Casi particolari**:
- il RUP del contratto cambia: l'assistente resta, con i poteri, ma la pagina segnala «da confermare»
  finché il nuovo RUP (o l'amministratore) non lo conferma («Conferma», stesso assistente) o lo cambia; la
  risposta del PUT del contratto porta `avviso_assistente`. Se il nuovo RUP è proprio l'assistente,
  l'associazione si toglie;
- l'assistente disattivato nell'elenco dei RUP: perde i poteri, l'associazione resta scritta e la pagina la
  segnala («associazione ignorata»); riattivato, li riprende;
- cambio di e-mail, «Unisci RUP» ed «Elimina RUP» (con riversamento): le associazioni seguono la persona
  come i contratti; «Elimina RUP» senza riversamento le toglie (l'anteprima lo dice).

**API** (`api/src/routers/assistenti_rup.py`): GET `/api/v1/contratti/assistenti` (associazioni dei contratti
dell'utente o, per l'amministratore, di tutti; contratti in cui l'utente è assistente; contratti e RUP attivi
per le caselle a discesa), PUT `/api/v1/contratti/assistenti/<id>` `{assistente_email}`, DELETE
`/api/v1/contratti/assistenti/<id>`; 409 senza la migrazione 0116 (la pagina lo dice).

**Interfaccia** (`frontend/src/lib/ui/contratti/assistenti.dart`): scheda Contratti → Assistenti con le due
caselle a discesa ricercabili (contratto, assistente), la tabella delle associazioni con le segnalazioni e i
pulsanti Conferma / Cambia / Togli, e in sola lettura i contratti di cui l'utente è assistente.

## Uso negli atti

`GET /contratti/<id>/dati-atto` → `rup`: `email`, `nome`, `nome_firma`, `titolo`, `dichiarazione`, `servizio`
e `segnaposto` (tutti i valori qui sotto). In **Crea atto** (`api/src/routers/bozze.py`, `_precompila`) i campi
del modello di atto che si chiamano come un segnaposto si precompilano con i dati del RUP del contratto. I modelli
esistenti (YAML e Word) **non sono stati toccati**: per usarli basta aggiungere al modello un campo con uno di
questi nomi (es. `rup_dichiarazione: {etichetta: Dichiarazione del RUP, tipo: testo_lungo}`) e scrivere
`{{rup_dichiarazione}}` nel testo.

| Segnaposto | Valore |
|---|---|
| `rup_dichiarazione` | «Il sottoscritto Ing. Mario Rossi, nato a Forlì il 01/03/1970 codice fiscale …,» (al femminile «La sottoscritta …, nata a …») |
| `rup_servizio` | «in servizio presso l’U.O. … individuato quale» (al femminile «individuata quale») |
| `rup_titolo` | titolo |
| `rup_nome` | nome e cognome |
| `rup_nome_completo` | titolo, nome e cognome |
| `rup_nome_proprio` / `rup_cognome` | solo il nome / solo il cognome |
| `rup_email` | e-mail |
| `rup_luogo_nascita` | luogo di nascita |
| `rup_data_nascita` | data, nel formato del documento importato |
| `rup_codice_fiscale` | codice fiscale (vuoto per chi non può vederlo) |
| `rup_unita_operativa` | U.O. senza l'articolo |
| `rup_sottoscritto` / `rup_nato` / `rup_individuato` | «Il sottoscritto»/«La sottoscritta», «nato»/«nata», «individuato»/«individuata» |

Forma non nota: «Il/La sottoscritto/a», «nato/a», «individuato/a» (visibile, da correggere). Parti mancanti:
tolte dal testo, senza segnaposto vuoti.

## Fatto

- Migrazione `0093_rup_anagrafica.sql` (rieseguibile, si ferma sul database `nocobase`; kustomization e README
  delle migrazioni); modelli `RupAnagrafica`, `RupImpostazioni`.
- `common/contratti/rup_import.py` (lettore e regole) e `common/contratti/rup_anagrafica.py` (anteprima,
  conferma, segnaposto); `LdapAuthenticator.cerca_email` in `api/src/auth/ldap.py`.
- API, scheda RUP con importazione, `dati-atto` e precompilazione di Crea atto.
- `deploy/datitec/permessi_nocobase_rup.sql`; istruzioni `deploy/datitec/aggiornamenti/2026-12-08_rup.md`.
- `common/contratti/rup_formati.py` (riconoscimento e lettura dei formati), due modalità, e-mail a cascata sui
  contratti.
- Test: `common/tests/test_rup_import.py` (20), `common/tests/test_rup_formati.py` (10, compresa la coerenza con la guida: docx, odt, xlsx con
  openpyxl, ods a mano, CSV con ; , tabulazione in UTF-8 con/senza BOM e Windows-1252, .doc/.xls riconosciuti),
  `api/tests/test_rup_api.py` (9, anche in CI: Aggiornamento da CSV, e-mail a cascata), `frontend/src/test/rup_test.dart` (4, compreso il «?»).

## Resta / domande aperte

- Provare con il **file vero** e mandarmi gli avvisi «non riconosciuto» / «testo non interpretato» (anonimizzati).
- Il formato esatto delle e-mail aziendali (lo imposta l'utente nella finestra) e se nomi/cognomi doppi si scrivono
  uniti o con il punto.
- Se servisse un account di servizio AD in sola lettura per non chiedere la password a chi importa (oggi non
  c'è nella configurazione dell'ente).
- Quando i modelli di Word degli atti saranno rivisti: aggiungere i campi `rup_dichiarazione` e `rup_servizio`.
- Bitrix24: risolto con la regola dell'8/12 (AURA alimenta Bitrix24; decisione 4 e `progettazione/aura_bitrix.md`).
- Pagina Crea atto: oggi non chiama `dati-atto` (la precompilazione avviene alla creazione della bozza); se si
  vuole vedere il testo del RUP prima di creare l'atto, va aggiunto lì (agente atti).

## Per il file di aggiornamento (18/12/2026, notte: colonna Contratti ed Elimina RUP)

Testo da inserire nella **Parte C – Nel browser (come amministratore)** del file di aggiornamento in
`deploy/datitec/aggiornamenti/` (Parti A e B come in `2026-12-18_rup_unisci.md`: patch, `git am`, `git push`;
`git pull`, `sudo docker compose build frontend api`, `up -d`, verifica). Nessuna migrazione, nessun cambio al
`.env`. Cambiano le immagini di **frontend** e **api**.

**Prima, solo se AURA usa ancora il database `nocobase` separato** (`NOCOBASE_DATABASE_URL` non vuota nel `.env`):
dare all'utente `aura` il permesso di cancellare righe della tabella `rup`.

**B.x Permesso DELETE sulla tabella rup** (SSH su datitec, cartella `/srv/aura`, dopo `git pull`)
```bash
sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t' < deploy/datitec/permessi_nocobase_rup.sql
```
- **Esito giusto:** la tabella `SHOW GRANTS` con la riga `GRANT INSERT, UPDATE, DELETE ON nocobase.rup TO 'aura'@'%'`.
- **Se va male:** mandami il messaggio. Con il database unico (fusione) questo passo non serve.

Apri AURA e premi **Ctrl+F5**.

**C.1 Colonna Contratti**
- **Dove:** Contratti → RUP.
- **Azione:** guarda la colonna **Contratti**, subito a destra di **Attivo**.
- **Esito giusto:** per ogni RUP un numero (0 se non ne ha). Per un RUP che conosci, il numero è quello dei suoi
  contratti in Contratti (tutti i tipi insieme: diretti, accordi quadro, applicativi, gare; i contratti chiusi
  non si contano).
- **Se va male:** colonna vuota o numeri sbagliati: mandami il nome del RUP e i due numeri (colonna e quelli che vedi
  in Contratti filtrando per RUP).

**C.2 Elimina la 59 (doppione rimasto dall'unione con la 7)**
- **Dove:** Contratti → RUP.
- **Azione:** seleziona con un clic la riga con ID **59** (non attiva), premi **Elimina RUP…**.
- **Esito giusto:** la finestra «Elimina RUP» dice «Non ha contratti: si può eliminare…». Premi **Elimina**: il
  messaggio «RUP id 59 eliminato.»; la riga 59 non c'è più nell'elenco; la 7 è al suo posto con i suoi contratti.
- **Se va male:** se la finestra dice che ha dei contratti, non confermare: premi Annulla e mandami il numero. Se
  il messaggio dice «Il database ha rifiutato l'eliminazione, nulla è cambiato…» mandami il testo (se parla di
  permesso DELETE, fai prima il passo B.x).

**C.3 Elimina un RUP con contratti (solo se serve davvero, oppure con un RUP di prova)**
- **Azione:** seleziona il RUP, **Elimina RUP…**.
- **Esito giusto:** «Ha N contratti…: prima di eliminarlo scegli a quale RUP riversarli»; il pulsante **Riversa ed
  elimina** è spento finché non scegli un RUP in «Riversa i contratti su» (in cima quelli con lo stesso cognome;
  ci sono solo RUP attivi). Dopo la conferma: «RUP id … eliminato; N contratti riversati sull'id …»; nella colonna
  Contratti il RUP scelto ha N in più.
- **Se va male:** mandami il messaggio.

**C.4 Unisci con eliminazione del doppione**
- **Azione:** Unisci RUP… su due RUP di prova (o su un vero doppione): sotto la tabella dei campi c'è la casella
  **«Elimina il doppione dopo l'unione»**, già spuntata.
- **Esito giusto:** con la spunta, dopo **Unisci** il messaggio finisce con «L'id … è stato eliminato.» e il doppione
  sparisce dall'elenco; togliendo la spunta il doppione resta, non attivo (come prima).

**C.5 Utente non amministratore** (facoltativo)
- **Esito giusto:** non ci sono i pulsanti «Unisci RUP…» ed «Elimina RUP…»; la colonna Contratti c'è.

| Passo | Cosa mandarmi |
|---|---|
| B.x | solo se va male |
| C.2 | il messaggio dopo «Elimina» o l'errore |
| C.1-C.5 | solo ciò che non va come descritto |

## Per il CHANGELOG (18/12/2026, notte)

## 18/12/2026 – RUP: colonna Contratti, Elimina RUP, Unisci con eliminazione del doppione

- **Contratti → RUP**: nuova colonna **Contratti** a destra di «Attivo» con il numero dei contratti correnti del
  RUP, di tutti i tipi (affidamenti diretti, accordi quadro, contratti applicativi, bandi di gara, servizi
  professionali: ognuno vale uno); i contratti chiusi non si contano.
- **Elimina RUP…** (solo amministratore): dice quanti contratti ha il RUP selezionato e, se ne ha (anche chiusi),
  chiede a quale altro RUP attivo **riversarli** (prima quelli con lo stesso cognome); senza scelta non si conferma.
  Contratti spostati e RUP cancellato (con la sua anagrafica) in un'unica transazione; i contratti spostati vanno
  subito a Bitrix24 se il webhook è attivo; audit senza dati personali.
- **Unisci RUP**: casella **«Elimina il doppione dopo l'unione»** (spuntata): il doppione non resta più nella tabella.
  I doppioni rimasti dalle unioni di prima (es. id 59) si tolgono con «Elimina RUP…».
- Database `nocobase` separato: `deploy/datitec/permessi_nocobase_rup.sql` dà anche il permesso DELETE sulla
  tabella `rup`.

## Per il CHANGELOG (già riportato in `CHANGELOG.md`)

## 08/12/2026 – RUP: anagrafica per gli atti, importazione e aggiornamento da Word, Excel, LibreOffice o CSV

- **Contratti → RUP** (nuova scheda `contratti.rup`): anagrafica dei RUP per gli atti con titolo, nome e cognome,
  forma del testo (maschile/femminile), luogo e data di nascita, codice fiscale, unità operativa e i due testi
  pronti «Il sottoscritto … codice fiscale …,» e «in servizio presso l’U.O. … individuato quale». Codice fiscale
  e data di nascita **cifrati** nel database e visibili solo con «Usa».
- **Importa o aggiorna RUP**: l'elenco in Word (.docx, .doc), Writer (.odt), Excel (.xlsx, .xlsm, .xls), Calc
  (.ods) o CSV, **riconosciuto dal contenuto** (CSV: separatore e codifica da soli); nei fogli la riga di
  intestazione e le colonne si trovano da sole (sinonimi), con la mappa colonne → campi nell'anteprima; il testo
  «Il sottoscritto / La sottoscritta … individuato/a quale» si legge con tolleranza (titoli, date con il mese in
  lettere, apostrofi tipografici, spazi e a capo irregolari). Controllo del codice fiscale e della coerenza con la
  data. Il file non si salva; nessuna macro eseguita; nessun dato va al modello linguistico.
- **Due modalità** con anteprima: **Importazione** aggiunge i nuovi e propone le modifiche dei RUP presenti campo
  per campo («Accetta tutte le modifiche» per riga e globale); **Aggiornamento** aggiorna solo i RUP presenti,
  riconosciuti da nome e cognome (che non cambiano), con tutti gli altri dati del file e una sola conferma; le
  righe senza corrispondenza restano «non presenti in AURA». Testo non riconosciuto sempre visibile con
  l'originale; un campo vuoto non cancella; nessun RUP si disattiva o si cancella.
- **E-mail**: dal file, dal modello impostato per l'ente (`{nome}.{cognome}@…`, regole per nomi e cognomi doppi),
  confermata o corretta da Active Directory (credenziali di chi importa, non salvate), o quella del RUP presente.
  Il **cambio di e-mail** di un RUP sposta anche i suoi contratti (`contratti.rup_email`) nella stessa
  transazione, con il numero nell'anteprima e nell'audit.
- **Atti**: `dati-atto` del contratto e Crea atto offrono i segnaposto `rup_dichiarazione`, `rup_servizio`,
  `rup_codice_fiscale`, `rup_data_nascita`… (elenco in `progettazione/aura_rup.md`); i modelli esistenti non cambiano.
- Migrazione `0093_rup_anagrafica.sql` (tabelle nuove; la tabella `rup` non si altera); con il database `nocobase`
  separato, permesso di scrittura sulla tabella `rup` (`deploy/datitec/permessi_nocobase_rup.sql`). Istruzioni:
  `deploy/datitec/aggiornamenti/2026-12-08_rup.md`.
