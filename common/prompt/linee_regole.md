Questo è un pezzo (${parte}) di una procedura o di un documento tipo dell'ufficio. Ricava le regole con cui controllare i documenti che arrivano da fuori: solo quelle che il testo dice davvero, al massimo ${massimo}. Se non ce ne sono, restituisci un elenco vuoto.

Per ogni regola:
- `tema`: di che cosa parla, in poche parole (per esempio «Termine di pagamento»);
- `posizione`: che cosa si vuole trovare nel documento;
- `accettabile`: che cosa si può accettare al suo posto, se il testo lo dice, altrimenti vuoto;
- `inaccettabile`: che cosa non si accetta, se il testo lo dice, altrimenti vuoto;
- `perche`: il motivo, se il testo lo dice, altrimenti vuoto;
- `frase`: la frase del testo da cui viene la regola.

Testo:
<<<
${testo}
>>>
