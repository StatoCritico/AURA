## Limiti, cose da sapere e funzioni in arrivo

**Funzioni segnate «In arrivo»** nel menu (non ancora disponibili):

{{IN_ARRIVO}}
- Manutenzione: le funzioni specifiche (per esempio interventi programmati); oggi la voce mostra l'elenco degli
  edifici con la mappa. → @/per/manutenzione-energia.html#in-breve

**Limiti e comportamenti da conoscere**:

- **Manutenzione** oggi mostra l'elenco degli edifici con la mappa 2D/3D; le funzioni specifiche sono in arrivo.
- **BIM**: si aprono solo file IFC (non i formati proprietari); misure, tavole e verifiche valgono quanto il modello; i modelli molto
  grandi dipendono dalla memoria data al servizio; il server MCP non applica i permessi del singolo utente
  (la Chat AI sì).
- **BIM, Tavole**: niente retini; i segni di sezione e i riquadri dei dettagli non seguono la pianta spostata; il foglio esce in PDF, non in DXF; PDF non
  firmati e non PDF/A; la stampa vuole la scheda del browser aperta; cambiare un cartiglio o l'ordine delle tavole non toglie l'approvazione alla serie.
- **BIM, Rilievi**: nessun colore per distanza dal modello; provati solo con nuvole generate al computer, fino a 25 milioni di punti.
- **ACDat**: in uscita solo gli IFC delle versioni BIM; segnalazioni BCF verso un ACDat provate solo con un servizio simulato; i documenti
  si scelgono nelle pagine dell'ACDat, perché lo standard non ha elenco né ricerca.
- **Energia**: Elyx ed Ento non si leggono ancora (mancano le API); la produzione degli impianti si importa da CSV; AURA non compila i moduli delle agevolazioni di IVA e accise; la comunicazione annuale alla
  Regione è solo un registro.
- **Performance** (Trasparenza) e **Ricerche e feedback** (Strumenti) oggi sono attive solo per gli
  amministratori; per gli altri risultano «in attesa di verifica».
- La **chat dell'assistente non ha cronologia salvata**: si perde ricaricando la pagina. Vale anche per la Chat AI.
- La **Chat AI** non modifica dati, non legge i moduli dei RUP non attivati né gli elenchi di referenti e non funziona con il solo modello esterno.
- Le **macro** non girano da sole né a orario: serve una persona collegata. Non leggono il contenuto di un foglio Excel: i fogli si
  caricano nelle importazioni di AURA. «Prova» nell'editor scrive davvero.
- Senza **RAG** l'assistente non legge documenti caricati (resta la chat e lo specialistico sulle fonti
  ufficiali). Senza **embedding** la ricerca è solo per parole. Senza **posta in uscita** AURA non manda email né
  avvisi. Senza **motore di ricerca** configurato non c'è l'integrazione con internet.
- Gli affidamenti diretti nascono solo dal modulo del RUP (Contratti → Nuovi affidamenti); «Aggiungi contratto»
  crea gli altri tipi. Le utenze (categoria U) non passano dal modulo.
- Le dichiarazioni di conflitto di interessi create da AURA contengono solo i dati anagrafici che AURA conosce
  (anagrafica dei RUP, Operatori): il resto si completa a mano prima della firma.
- **Proxy HTTP in uscita** non supportato: le uscite si consentono dal firewall.
- **Visure**: verificare la convenzione SISTER dell'ente prima di attivare il servizio automatico.
- Le **superfici delle sedi** oggi sono interna, pavimentata, verde, scoperta, catastale.
- AURA è in **sviluppo attivo**: leggere le Novità (@/novita.html) e il `CHANGELOG.md` del repository prima
  della produzione.
- Questo file e il sito descrivono la **versione generale**: un ente può avere gruppi, argomenti, server MCP,
  cartelle o modelli diversi.
