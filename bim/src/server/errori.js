/** Errore con il codice HTTP da restituire: il messaggio è per l'utente, i dettagli per chi installa. */
export class ErroreServizio extends Error {
  constructor(codice, messaggio, dettagli = null) {
    super(messaggio);
    this.codice = codice;
    this.dettagli = dettagli;
  }
}
