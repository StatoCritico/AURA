# AURA – Linee guida di revisione (31/12/2026)

Atti → Linee guida. Le regole dell'ufficio con cui controllare un documento ricevuto. Idea dai «playbook» di MikeOSS (MIT); codice nuovo.

## Come funziona

1. Da una procedura o da un documento tipo il modello **propone** le regole, un pezzo per volta: tema, che cosa si vuole, che cosa si può accettare, che cosa no,
   perché, frase e pagina. Una frase non ritrovata nel documento si segnala. Si può anche partire da zero.
2. Una persona le corregge e le **approva**: nasce una versione che non cambia più. Cambiare le regole riporta la linea guida in bozza e non si può usare
   finché non è approvata di nuovo. Le procedure guidate non approvano mai.
3. Un documento si controlla **una regola per volta**: conforme, accettabile, non conforme, assente, da controllare. Un giudizio senza una frase ritrovata nel
   documento diventa «da controllare». Il documento controllato è legato alla versione usata.
4. Si scarica l'elenco o, per i `.docx`, una copia con le proposte come **revisioni di Word** (`common/linee_guida/word.py`).

## Revisioni di Word

- Autore «AURA (proposta)»; si cancellano e aggiungono solo le parole che cambiano, con il formato del testo intorno; il motivo è in un commento.
- La frase deve comparire una volta sola, in un capoverso, in testo semplice. Se è ripetuta, o attraversa collegamenti, campi, note o revisioni già presenti,
  diventa un **commento** sul capoverso; se non si trova va in un commento **in fondo al documento**, come le clausole mancanti.
- L'originale non cambia. Accettando tutto si ottiene il testo proposto, rifiutando tutto quello di partenza: provato nei test e con i
  comandi «Accetta tutto» e «Rifiuta tutto» di LibreOffice. Con Microsoft Word non è stato provato.
- Non si toccano intestazioni, piè di pagina, note e caselle di testo.

## Limiti

40 regole per linea guida, 5 controlli insieme per utente. Con un documento lungo il modello legge i brani più vicini alla regola: se non trova niente l'esito è
«da controllare», non «assente».

## Ipotesi da rivedere con l'ufficio

1. Approva chiunque abbia «Usa» su Atti → Linee guida (`routers/linee_guida.py`, `approva`). Restano nome e data.
2. Le linee guida le vede tutto l'ente; il documento controllato solo chi l'ha caricato.
3. Per i punti «accettabile» AURA non propone un testo.
4. Le clausole mancanti non entrano nel testo: restano in un commento finale, perché il punto lo sceglie una persona.
