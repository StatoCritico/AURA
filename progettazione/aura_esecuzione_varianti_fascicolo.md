# Varianti e fascicolo dell'opera

31/12/2026. Due pagine di Procedimento: **Esecuzione → Varianti** e **Fascicolo dell'opera**.

## Varianti

Registro delle modifiche del contratto: numero, tipo, motivo, stato (in istruttoria, approvata, respinta, sottoscritta), importi netti in più e in meno,
giorni, date, atti e file, due computi, nuovi prezzi, versione del quadro economico. Tabella `esec_varianti` (0264).

- `common/esecuzione/varianti.py`: tipi, verifiche, importi dal raffronto, confronto con la Contabilità. Modulo puro.
- `api/src/routers/esecuzione_varianti.py`: rotte sotto `/api/v1/esecuzione/varianti`.
- `frontend/src/lib/ui/procedimento/esecuzione/varianti.dart` e `varianti_modulo.dart`.

### Che cosa si legge e non si copia

| Dato | Da dove |
|---|---|
| Importo iniziale, varianti note alla Contabilità | `quadro.varianti` (quadro di affidamento, quadro di variante, voci a mano) |
| Raffronto | `confronti.raffronta` sui file di Computi e SAL o sulle bozze del contratto |
| Nuovi prezzi | voci di `prezzari_voci` con l'analisi, dei prezzari del contratto o senza contratto |
| Quadro di variante | `quadri_economici`, versione scelta e quella precedente |
| Termini | `common/esecuzione/termini.py` |

Il registro non cambia mai contratto, quadro, Riepilogo o termini. Se la somma delle modifiche sottoscritte o approvate non coincide con la Contabilità,
la pagina lo dice. Una voce «variante» scritta a mano nel Riepilogo che ripete una modifica (stesso importo, e stesso numero o stessa data) è segnalata e
non si somma. I giorni non spostano la scadenza: la pagina porta a Verbali e ordini per il verbale di proroga.

Dal raffronto agli importi netti: il ribasso si applica ai totali in più e in meno dei lavori; le voci segnate come sicurezza nel computo non si ribassano.

### Verifiche

Esito rispettata, superata o non verificabile, con spiegazione e riferimento. Una regola che non riguarda la modifica non compare. Sono avvisi: decide il RUP.

| Verifica | D.Lgs. 36/2023 | D.Lgs. 50/2016 |
|---|---|---|
| Aumento fino al 50% del contratto iniziale, per ciascuna modifica (supplementari, cause impreviste) | art. 120, c. 2 | art. 106, c. 7 |
| Modifiche di valore limitato: sotto la soglia europea e sotto il 15% (lavori) o il 10%, tutte insieme | art. 120, c. 3 | art. 106, c. 2 |
| Quinto: la singola modifica e tutte insieme | art. 120, c. 9; all. II.14, art. 5, c. 6 | art. 106, c. 12 |
| Clausola, opzione o quinto nei documenti di gara | art. 120, c. 1, lett. a), e c. 9 | art. 106, c. 1, lett. a) |
| Copertura nel quadro economico | art. 120, c. 7; all. II.14, art. 5 | art. 106 |
| Autorizzazione con data e atto | art. 120, c. 13 | art. 106, c. 1 |
| Nuovi prezzi concordati e approvati | all. II.14, art. 5, cc. 7-8 | D.M. 49/2018, art. 8 |
| Errore di progetto | art. 120, c. 15-bis | art. 106, cc. 2, 9 e 10 |
| Avviso della modifica | art. 120, c. 14 | art. 106, c. 5 |
| Comunicazione ad ANAC | art. 120, c. 15; all. II.14, art. 5, c. 11 | art. 106, cc. 8 e 14 (30 giorni) |
| Documenti ad ANAC: contratto sopra soglia, variante oltre il 10%, 30 giorni | all. II.14, art. 5, c. 12 | art. 106, c. 14 |

Scelte di calcolo:

- il valore di una modifica è «in più» meno «in meno»; senza importi non è zero, è «non verificabile»;
- per una modifica decisa contano quelle decise prima (data di approvazione); per una in istruttoria tutte quelle decise. Le respinte non contano;
- il quinto della singola modifica si calcola sul contratto con le modifiche già intervenute; quello di tutte insieme sul contratto iniziale, più prudente;
  opzioni e cambio del contraente ne restano fuori;
- «sopra soglia» confronta il maggiore fra importo del contratto con le opzioni e importo a base con la soglia alla data di avvio (`regole.SOGLIE`).

## Fascicolo dell'opera

L'indice dei documenti di un contratto, fase per fase, e un pacchetto zip per collaudatore, enti o archivio. Tabelle `fascicolo_attesi`,
`fascicolo_scelte`, `fascicolo_pacchetti` (0265).

- `common/procedimento/fascicolo_opera.yaml`: documenti attesi di partenza e fasi proposte per destinatario.
- `common/procedimento/fascicolo_opera.py`: stati, firme, pacchetto.
- `api/src/routers/fascicolo_opera.py`: rotte sotto `/api/v1/fascicolo`.
- `frontend/src/lib/ui/procedimento/fascicolo.dart` e `fascicolo_finestre.dart`.

### Stati

| Stato | Quando |
|---|---|
| Presente | un file abbinato a mano, o riconosciuto dalle parole del nome fra quelli della fase |
| Mancante | la fase è necessaria e la sua cartella è vuota |
| Non necessario | lo ha detto l'utente, con il motivo, o la fase non serve |
| Da verificare | serve solo in alcuni casi; ci sono file ma nessuno si riconosce; c'è solo un atto scritto in AURA; il file abbinato è sparito |

Se la fase serve lo dicono `regole.py` e le scelte in Fasi (`stato.Fase.esito`). Ogni documento atteso ha un obbligo: quando serve la fase, sempre, in alcuni
casi. L'amministratore cambia, spegne o aggiunge documenti per tutto l'ente; quelli di partenza si possono ripristinare. Con «Con gli incarichi collegati» si
aggiungono i contratti della scheda Collegamenti: le scelte su quei documenti restano di chi ha quel contratto.

La firma digitale si cerca solo su richiesta e nell'indice del pacchetto (`common/contabilita/firma.py`): si dice se c'è e di chi, mai che è valida.

### Pacchetto

`scrivi_zip` copia i file a pezzi in un file temporaneo, con l'impronta di ognuno; in fondo `Indice.xlsx` e `Indice.html`: i file, e i documenti attesi con
lo stato. I nomi sono ripuliti e senza doppioni, anche fra maiuscole e minuscole. Un file sparito, o un collegamento che porta fuori dalla cartella, resta
nell'indice come non copiato. Il limite è quello del fascicolo di Manutenzione (`AURA_FASCICOLO_MAX_MB`, 500).

Il registro tiene chi, quando, per chi, i file e l'impronta SHA-256 dello zip. Lo zip non si conserva e non si invia.
