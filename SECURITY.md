# Sicurezza di AURA

AURA è il software dell'Ufficio tecnico di un'azienda sanitaria e tratta dati di lavoro e,
indirettamente, dati personali. Le segnalazioni di problemi di sicurezza sono benvenute e vanno
fatte **in privato**.

## Versioni supportate

| Versione | Correzioni di sicurezza |
|---|---|
| ramo `v1` (ultima versione) | sì |
| altri rami (`aura/…`, `mikeoss/…`: lavori in corso) | no: le correzioni arrivano in `v1` |
| codice di origine `atti-pa` | segnalare al progetto originale |

Prima di segnalare, verificare se possibile che il problema sia ancora presente nell'ultima
versione del ramo `v1`.

## Come segnalare una vulnerabilità

**Non aprire una issue pubblica, una discussione o una pull request** per un problema di
sicurezza: il repository è pubblico e la segnalazione sarebbe visibile a tutti prima della
correzione.

Canali privati:

1. **GitHub**: scheda *Security* del repository → *Report a vulnerability* (segnalazione privata
   di GitHub), se attivata;
2. **posta elettronica**: `<indirizzo da definire>`.

Nella segnalazione indicare, per quanto possibile:

- la parte coinvolta (API, worker, app web, installazione, documentazione) e la versione o il commit;
- come riprodurre il problema, con passi minimi e senza dati personali reali;
- l'effetto (accesso a dati di altri utenti o di altri enti, esecuzione di codice, uscita di dati
  verso servizi esterni, istruzioni ostili ai modelli linguistici, ecc.).

Le prove vanno fatte solo su installazioni proprie o di sviluppo, senza interrompere il servizio e
senza leggere dati altrui oltre il minimo necessario a dimostrare il problema.

## Tempi indicativi

| Fase | Tempo indicativo |
|---|---|
| conferma di ricevimento | entro 5 giorni lavorativi |
| prima valutazione (gravità, versioni coinvolte) | entro 10 giorni lavorativi |
| correzione dei problemi gravi | appena possibile, di norma entro 30 giorni |
| pubblicazione della correzione e ringraziamenti (se graditi) | dopo l'aggiornamento delle installazioni |

Sono tempi di massima: AURA è mantenuto da un ufficio tecnico, non da un servizio di sicurezza
dedicato.

## Segreti pubblicati per errore

Una password, una chiave o un nome interno finito nel repository, **anche in un commit vecchio o
in un ramo**, va segnalato in privato come una vulnerabilità. Il repository ha controlli
automatici (gitleaks nelle GitHub Actions e prima del commit sul PC, vedi
`progettazione/mikeoss_segreti.md`), ma non sostituiscono la segnalazione.

Chi gestisce il repository, quando riceve la segnalazione:

1. **cambia subito** la password o la chiave nel servizio a cui appartiene (cancellarla dal
   repository non basta: chi l'ha già copiata può usarla);
2. la toglie dai file attuali e sistema la configurazione;
3. valuta la pulizia della cronologia (operazione delicata, da concordare con chi ha rami aperti).

## Ambito

Sono nell'ambito il codice, la configurazione predefinita e le istruzioni di installazione di
questo repository, comprese le regole di riservatezza verso i modelli linguistici
(`common/riservatezza/`). I problemi di un'installazione particolare gestita da altri (server,
rete, configurazione locale) vanno segnalati a chi la gestisce.
