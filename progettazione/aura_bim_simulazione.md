# Simulazione 4D e 5D (31/12/2026)

BIM → Visualizzatore → Simulazione. Le attività del cronoprogramma vigente del contratto (`aura_esecuzione_cronoprogramma.md`) si legano agli elementi dei
modelli aperti; un cursore delle date mostra il modello com'è previsto quel giorno, con gli importi previsti e i SAL registrati. Niente video.

## Dove sta

| Parte | File |
|---|---|
| Regole degli stati, attività ritrovate, elementi, proposta dal computo | `common/bim/simulazione.py` (pura) |
| Tabelle | `common/bim/modelli_simulazione.py`, migrazione `0280_bim_simulazione.sql` |
| API | `api/src/routers/bim_simulazione.py`, `/api/v1/bim/simulazione` |
| Stati nel browser | `bim/src/web/dati/simulazione.ts`; chiamate in `dati/simulazione_api.ts` |
| Pannello | `bim/src/web/pannelli/simulazione*.ts` (pannello, barra delle date, regola, computo, immagine) |

Le regole degli stati sono scritte due volte, in Python per la tabella e in TypeScript per far scorrere le date senza chiamare il server. I casi di
`bim/tests/dati/simulazione_casi.json` provano tutte e due: chi cambia una regola aggiunge il caso.

## Stato di un elemento a una data

Il primo e l'ultimo giorno di un'attività sono lavorati: «in corso» vale da inizio a fine compresi, «finito» dal giorno dopo.

| Tipo di attività | Prima | Durante | Dopo |
|---|---|---|---|
| Costruzione | nascosto (o trasparente) | blu | colori del modello |
| Demolizione | colori del modello | rosso | nascosto |
| Opera provvisoria | nascosto (o trasparente) | viola | nascosto |
| Solo tempo | non ha elementi | | |

Con più attività sullo stesso elemento conta quella in corso (prima la demolizione, poi la costruzione); altrimenti l'ultima finita, dove un'opera
provvisoria finita non toglie ciò che è stato costruito; altrimenti la prima che comincerà.

Restano sempre visibili, e contati: gli elementi senza attività (grigio) e quelli la cui attività non ha date (ocra). Locali, fori e volumi vuoti non sono cose
che si costruiscono e non si contano, a meno che non siano collegati. Collegare un insieme (scala, facciata) collega le sue parti.

## Collegamenti

Una simulazione per contratto (`bim_simulazioni`), con `versione` contro le modifiche contemporanee (409). Per ogni attività il tipo e, modello per modello:

- una **regola** con i filtri di Esplora: prende anche gli elementi nuovi delle versioni che verranno;
- gli elementi **scelti a mano** o confermati **dal computo**, con il GUID. Si aggiungono e si tolgono: la lista intera non si riscrive.

Dal computo: gli elementi vengono dalle misure con `origine` IFC, di qualunque versione dello stesso modello; l'attività proposta è quella con lo stesso nome
della categoria o del capitolo. Con più attività uguali non si propone niente. Le detrazioni restano fuori. Niente si salva prima della conferma.

**Versione nuova del modello.** Gli elementi si ritrovano dal GUID. Quelli scelti a mano che non ci sono più si elencano con il nome letto dalla versione in
cui c'erano, e restano salvati finché non si tolgono.

**Versione nuova del cronoprogramma.** Gli id cambiano: l'attività si ritrova per id, poi per codice e nome, poi per il solo nome se è uno solo, poi per il
solo codice, segnata «da controllare». «Vanno bene» scrive i riferimenti nuovi, così la versione dopo si confronta con questa. Chi non si ritrova, o è
diventato un gruppo, sta fra i persi: si passa a un'altra attività o si elimina.

## Previsto ed effettivo

«Tempo» è la parte di durata trascorsa, uniforme come nella curva degli importi. «Fatto» è l'avanzamento scritto nel cronoprogramma. Tre limiti, detti anche a
video: l'avanzamento è dell'attività e non del singolo elemento; è quello registrato adesso, non quello della data scelta; per una data futura il confronto
non c'è. Sotto un punto di differenza l'attività è «in linea». Con il confronto acceso il colore dice indietro (rosso) o avanti (verde).

## 5D

L'importo previsto a una data è `cronoprogramma_economia.maturato`, la stessa curva di Procedimento → Esecuzione: l'API manda un valore per giorno e il
browser lo legge soltanto. Un test controlla che i punti siano quelli della curva. I SAL sono i progressivi di `serie_sal`, l'ultimo registrato fino a quella
data. Un importo è dell'attività: non si divide mai fra i suoi elementi, e l'elenco degli elementi non ha importi.

## Permessi

| Che cosa | Serve |
|---|---|
| Vedere una simulazione già preparata: attività collegate, date, stati | «Mostra» su BIM → Visualizzatore |
| Le altre attività, l'avanzamento, il confronto | anche «Mostra» su Procedimento → Esecuzione |
| Importi previsti e SAL; proposta dal computo | anche «Mostra» su Contabilità → Computi e SAL |
| Collegare | «Usa» sul Visualizzatore, «Mostra» su Esecuzione, contratto fra i propri |
| Immagine e tabelle | «Usa» sul Visualizzatore; le colonne sono quelle che si possono vedere |

Chi non ha un permesso non riceve quei dati dall'API: non sono solo nascosti a video.

## Uscite

Immagine PNG alla data con contratto e legenda; tabella delle attività (stato, elementi, tempo, avanzamento, importi, totale previsto e SAL) o degli elementi
(una riga per ogni coppia elemento-attività), in xlsx, ods o csv.

## Limiti

- Un elemento senza GUID non si può collegare; lo si dice.
- Una vista salvata non conserva la data della simulazione né i suoi colori. Una segnalazione sì: chi la riapre vede gli stessi colori e gli stessi elementi
  nascosti; quelli trasparenti li vede pieni.
- Ogni data vale per i modelli aperti: un'attività con elementi in un modello chiuso lo dice, con il titolo del modello.
- Il cronoprogramma è quello vigente: le altre versioni non si simulano.
