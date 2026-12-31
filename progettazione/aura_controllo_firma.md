# AURA – Controllo dell'atto prima della firma (31/12/2026)

Macro M6. Dall'atto, pulsante «Prima della firma», o con la procedura «Controlla un atto prima della firma», che accetta anche un file. AURA non firma e non approva.

## Controlli

| Controllo | Come | Senza modello |
|---|---|---|
| CIG e CUP | uguali a quelli del contratto; mancanti | sì |
| Importi | «importo contrattuale», «importo del contratto»… uguali a quello in AURA | sì |
| Operatore e RUP | presenti nel testo | sì |
| Date | inesistenti; determina, inizio e fine diversi dal contratto | sì |
| Somme e IVA | imponibile × aliquota, totale, righe di un elenco, cifre e lettere | sì |
| Parti vuote | segnaposto, `____`, campi obbligatori della bozza | sì |
| Allegati | «allegato A», «allegato 1» fra i file del contratto o quelli dichiarati; esclusi gli allegati delle leggi | sì |
| Norme | `common/verifica.py`: inesistenti, abrogate; coerenza | in parte |
| Checklist | quella del tipo di atto e del modello | no |
| Dati personali | `common/dati_personali.py` | no |
| Premesse e dispositivo | contraddizioni, solo con le due frasi ritrovate | no |

## Esito

- **Non firmare prima di aver risolto**: c'è un rilievo che blocca (codici, importi, conti, parti vuote).
- **Da correggere**: altri rilievi aperti, un controllo non fatto, un rilievo che blocca ignorato, o l'atto corretto e non ancora ricontrollato.
- **Controlli superati**: tutti fatti, nessun rilievo aperto. Un controllo che non serve (l'atto non ha importi) non abbassa l'esito e lo si dice.

A ogni esito segue la nota che non è un giudizio di legittimità. Per ignorare un rilievo serve il motivo.

## Correzioni

Si accettano una per una. «Correggi l'atto» mostra prima i cambi; dopo la conferma conserva la versione com'è (`common/versioni.py`), cambia il dato compilato o il
capoverso, e chiede di ripetere il controllo. Se la copia non si può conservare, o l'atto è cambiato dopo il controllo, non si applica niente. Il valore sbagliato si
cambia in tutto l'atto. Quello che non si può cambiare da qui resta «a mano». Per un `.docx` caricato le correzioni accettate escono come revisioni di Word.

## Limiti

I numeri scritti in modo insolito e i conti che attraversano più capoversi non si riconoscono. Senza contratto, senza checklist per quel tipo di atto o con
Normattiva ferma, il controllo relativo è «non fatto». I modelli Excel non si controllano. La verifica delle norme tiene aperta la lettura del database mentre
aspetta la rete, come fa già la verifica degli atti (`common/verifica.py`).

## Ipotesi da rivedere con l'ufficio

1. Quali rilievi bloccano: `common/controllo_firma/controlli.py` (gravità) ed `esito.py` (esito).
2. Tolleranza di 2 centesimi su IVA e somme: `TOLLERANZA_IVA`.
3. Il numero dell'atto e gli altri dati assegnati dopo («……») non sono rilievi.
4. Parole con cui si riconoscono importo del contratto, inizio e fine: `_IMPORTO_CONTRATTO`, `_INIZIO`, `_FINE`.
5. I controlli di un atto li vede chi vede l'atto; quelli di un file solo chi lo ha caricato.
