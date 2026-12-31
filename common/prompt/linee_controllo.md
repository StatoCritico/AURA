Controlla il documento contro una sola regola dell'ufficio.

Regola:
<<<
Tema: ${tema}
Si vuole: ${posizione}
Si può accettare: ${accettabile}
Non si accetta: ${inaccettabile}
>>>

Documento:
<<<
${testo}
>>>

Rispondi nel JSON richiesto:
- `esito`: «conforme» se il documento dice ciò che si vuole; «accettabile» se dice ciò che si può accettare; «non_conforme» se dice qualcosa di diverso o che non si accetta; «assente» se non ne parla;
- `frase`: la frase del documento su cui si basa l'esito (null se assente);
- `motivo`: perché, in una frase;
- `testo_proposto`: solo se «non_conforme», la stessa frase riscritta secondo la regola, cambiando il meno possibile; se «assente», una clausola breve da aggiungere; altrimenti null.
