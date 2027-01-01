# AURA – BIM: consegna as built, modelli sulla mappa, segnalazioni dal giornale (31/12/2026)

Migrazioni 0270 (segnalazioni dal giornale) e 0271 (consegna).

## Consegna as built

BIM → Consegna as built: a fine lavori, dai modelli ai dati per il gestionale tecnico. File: `common/bim/consegna.py` (regole, senza database),
`common/bim/modelli_consegna.py`, `api/src/routers/bim_consegna.py`, `ui/bim/consegna*.dart`. **AURA non diventa l'anagrafica**: tiene la consegna, cioè la
fotografia di che cosa è stato passato, quando e con quali controlli. Locali e asset estratti non si correggono qui: si correggono nel modello.

**Giro.** Sede, contratto e una versione per modello, solo modelli con fase «as built» → «Controlla ed estrai» → documenti → uscite → consegnata al gestore →
accettata o respinta con il motivo → eventualmente di nuovo in preparazione. Dalla consegna in poi non si modifica; lo storico tiene ogni passaggio. Se i
punti da vedere non sono tutti a posto la consegna si può fare, ma va confermata: i punti restano scritti.

**Controllo**, un esito per punto (a posto, da vedere, non eseguito, mai «a posto» per ciò che non si è potuto controllare): codici (`codici.controlla`),
proprietà obbligatorie dell'ontologia (`ontologia.controlla`), ultima verifica finita di ogni IDS su ogni versione, segnalazioni aperte della sede o del
contratto, approvazione delle versioni, dati obbligatori mancanti, documenti attesi. Le verifiche IDS non partono da qui: si leggono quelle di Verifica progetto.

**Estrazione.** Ogni colonna ha le sue fonti in ordine: vale la prima con un valore, e si conta quante righe vengono da ognuna. Un dato che manca resta vuoto.
- `@codice` è la regola dei formati dell'ente (BIM → Codici): dove la regola c'è ma il codice manca, un altro testo non lo sostituisce.
- `@locale` è l'IfcSpace che contiene l'elemento nell'albero spaziale dell'indice.
- La superficie di partenza è solo quella netta: la lorda non la sostituisce se l'ente non la aggiunge fra le fonti.
- Lo stesso GUID in due modelli vale una volta. Tubi, canali, cavi e raccordi non sono fra le classi di partenza degli asset.
- La configurazione usata sta con l'estrazione: un file riscaricato dopo mesi è uguale a quello consegnato, anche se le colonne sono cambiate.

**Documenti.** File della cartella del contratto o della sede (`_cartelle_ammesse` delle segnalazioni), collegati e non copiati, con il tipo e gli asset che coprono:
tutta la consegna, alcuni tipi (classe, tipo, marca, modello) o singoli asset (solo via API). Quali servono lo decide l'ente nella configurazione.

**Uscite.** Excel per il gestionale (due fogli; tutte le righe, solo le nuove, nuove e diverse secondo l'elenco già caricato); struttura COBie 2.4 (Facility, Floor,
Space, Type, Component, System, Document, con un foglio «Leggimi» che dice colonna per colonna che cosa manca); zip con IFC, elenchi, documenti e
`Indice.xlsx` con l'impronta SHA-256 di ciò che è entrato. Lo zip si compone mentre si scarica, senza file provvisori; un file sparito risulta «MANCA».
I sistemi (IfcSystem) non sono nell'indice dei modelli: il foglio System si riempie solo se si indica una proprietà.

**Nuovi impianti.** Dalla classe IFC si riconoscono caldaie, gruppi frigoriferi, gruppi elettrogeni, ascensori, apparecchi di sollevamento, trasformatori, moduli
fotovoltaici, serbatoi e terminali antincendio. L'utente sceglie, aggiunge date e potenza e conferma: nascono in Manutenzione → Nuovi impianti con i loro
adempimenti (`routers/manutenzione.crea_intervento`). Chi c'è già, per codice o per consegna, non si riapre.

**Permessi.** «Mostra» legge; «Usa» esporta e scrive, solo sui contratti visibili all'utente (come Procedimento). Ogni scrittura porta la `versione` (409 se è cambiata).

## Modelli BIM sulla mappa delle sedi

`GET /patrimonio/mappa/sedi` aggiunge `modelli_bim`, il numero dei modelli non eliminati della sede nell'ente della richiesta, **solo a chi vede la
voce BIM**: agli altri il campo non c'è, nemmeno a zero, e la pagina non mostra segno, filtro né pulsante. Se le tabelle del BIM mancano la mappa funziona.

- Patrimonio → Mappa: «Solo con modello BIM (n)» sta fra i livelli, non nella riga dei comandi, che resta una. «Apri nel BIM» è nella scheda sintetica.
- Manutenzione, Energia e Prev. incendi → Sedi (stesso componente): colonna con il segno, filtro «Con modello BIM» e «Apri nel BIM» sopra l'elenco.
- La pagina `web/mappa3d/aura_mappa.js` disegna il segno viola (strato `sedi-bim`) e applica il livello `solo_bim` a simboli, etichette e contorni. I file di
  `web/mappa3d/eugenio` non cambiano.
- `apriSedeNelBim` porta alla scheda Modelli con la sede scelta (la prima scheda visibile se Modelli non si vede).

## Dal giornale dei lavori a una segnalazione

`common/bim/giornale_segnalazioni.py`, tabella `bim_giornale_segnalazioni`.

- Da una lavorazione, dai testi (disposizioni, osservazioni, altre annotazioni) o da un allegato la bandierina apre la segnalazione già compilata: testo, luogo,
  GUID degli elementi, contratto, sede, giorno e foto della pagina, che si possono togliere. Responsabile e scadenza li mette l'utente. Titolo e
  descrizione vengono dal testo della pagina, senza IA.
- Il legame sta fuori dalla pagina: una pagina chiusa non cambia più, e l'impronta di chiusura nemmeno. Nel legame resta il testo com'era in quel momento.
- La foto è lo stesso file del giornale, collegato e non copiato.
- La segnalazione nasce con `segnalazioni.crea` e origine «giornale»; contratto e giorno sono quelli della pagina, chiunque li mandi. Se la pagina non ha una
  sede si usa quella di lavoro, perché le segnalazioni si leggono sede per sede.
- La pagina elenca le segnalazioni nate da lì con lo stato di adesso; la segnalazione mostra il giorno di origine e ci torna.
- La stampa le riporta solo con `segnalazioni=1` (casella spenta in partenza), in una tabella che dice la data dello stato e che non fanno parte della pagina.
