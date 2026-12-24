# AURA – Affitti (23/12/2026)

Voce del menu dopo Patrimonio. Richiesta: locazioni attive, locazioni passive, spese condominiali, immobili da reddito e aste, più funzioni proposte
dall'analisi delle attività patrimoniali.

## Dalle attività patrimoniali alle funzioni

| Attività dell'ufficio | Funzione | Dove |
|---|---|---|
| Tenere l'elenco dei contratti e delle controparti | griglie `affitti_attive`, `affitti_passive` | Contratti |
| Emettere, incassare e pagare le rate | creazione delle rate dell'anno, pagamenti | Crea rate, Incassi, Pagamenti |
| Seguire i morosi | arretrati, interessi legali, prescrizione | Arretrati |
| Aggiornare i canoni | ISTAT con storico e ricalcolo delle rate non pagate | ISTAT, Indici |
| Non perdere disdette, registro, garanzie | scadenzario ed e-mail del lunedì | Scadenze |
| Pagare i condomini e recuperare le quote | spese e rimborsi | Spese condominiali |
| Valutare la resa e il canone | stime, costi, resa lorda e netta, scostamento | Immobili da reddito |
| Vendere o locare con procedura pubblica | preparazione, offerte, controllo | Aste |
| Scrivere lettere, contratti, verbali e avvisi | 20 modelli già compilati | Documenti, Crea documento |
| Verificare i dati e trovare risparmi | controlli automatici | Indagini |
| Pubblicare i canoni (D.Lgs. 33/2013, art. 30) | elenco dell'anno senza nomi | Quadro |

## Regole applicate

- **ISTAT**: variazione annua FOI senza tabacchi × quota del contratto. L. 392/1978, art. 32: non oltre il 75% nei contratti con la durata minima di legge; AURA
  avvisa sopra il 75% per l'uso diverso, non blocca. Indice predefinito: due mesi prima della ricorrenza. Variazione negativa: canone invariato. Con più
  ricorrenze saltate si propone solo l'ultima.
- **Locazioni passive della PA**: l'aggiornamento ISTAT è stato sospeso dal 2012 (D.L. 95/2012, art. 3 c. 1), con proroghe fino al 2023 secondo ANCE e fino al
  2022 secondo il dossier della Camera. AURA propone l'aumento ma si applica solo dopo la richiesta del locatore. Il taglio del 15% non è calcolato: secondo ANCE (2012)
  non si applica in via diretta agli enti del servizio sanitario.
- **Imposta di registro** annuale: 30 giorni dalla ricorrenza (D.P.R. 131/1986, art. 17). La scadenza sparisce se c'è una rata «Imposta di registro» pagata.
- **Oneri accessori**: due mesi dalla richiesta (L. 392/1978, art. 9). **Deposito**: massimo 3 mensilità (art. 11). **Prescrizione**: 5 anni (art. 2948 c.c.).
- **Aste**: avviso almeno 15 giorni prima (R.D. 827/1924, art. 64); autorizzazione regionale per le vendite (D.Lgs. 502/1992, art. 5); verifica dell'interesse
  culturale oltre i 70 anni (D.Lgs. 42/2004). Le norme di questo punto e del precedente non sono state rilette sul testo ufficiale: da confermare con l'ufficio.
- **Dati iniziali**: FOI 2025-novembre 2026 da un riepilogo dei comunicati ISTAT (miolegale.it; novembre 2026 confermato da altre fonti); tasso legale 2026 1,6% e 2027
  3,4% (D.M. 14/12/2026, G.U. 291). I tassi 2022-2025 sono da ricontrollare.

## Scelte

- Attive e passive in due tabelle uguali, perché il permesso è per tabella. I selettori mostrano i conduttori solo alle schede che servono (`voci_da`).
- Rate anticipate, scadenza il giorno 5 del primo mese del periodo se non indicato. Rata = canone / 12 × mesi: con canoni non divisibili restano pochi centesimi l'anno.
- Il pagamento non è collegato a fatture o mandati: solo estremi scritti a mano.

## Indice FOI automatico (24/12/2026)

- Server MCP `ondata/istat_mcp_server` 0.2.2 (MIT). Serie: flusso `169_748_DF_DCSP_FOI1B2025_1`, filtri `M.IT.101.7.00ST` (mensile, Italia, FOI, variazione
  sull'anno prima, senza tabacchi). Provata il 24/12/2026: novembre 2026 = 5,2%, uguale ai dati iniziali di tutto il 2026.
- La serie in base 2025 comincia a gennaio 2026. Se l'ISTAT cambia base o flusso si aggiornano `FLUSSO` e `PRIMO_MESE` in `common/affitti/foi.py`.
- Il server rispetta il limite dell'ISTAT: la prima lettura è durata 94 e 119 secondi. Perciò la fa il worker, mai l'API.

## Documenti (24/12/2026)

- 20 modelli in `pacchetto/aura_affitti`, un solo vocabolario di campi, compilati da `common/affitti/documenti.py`. Nessun dato di un ente: nome, recapiti e firma vengono
  dalla struttura. Nel dubbio AURA non compila (es. condizioni della prelazione, atto di aggiudicazione).
- Norme rilette su fonti in linea: L. 392/1978, art. 38; R.D. 827/1924, artt. 64, 69, 73, 75-77; D.Lgs. 36/2023, art. 56, c. 1, lett. e). Le altre sono da confermare e tutte
  restano «da verificare» nel testo.
- Contratti attivi in tre modelli: uso diverso (L. 392/1978), abitativo a canone libero o concordato (L. 431/1998), fondo rustico con o senza patti in deroga (L. 203/1982). Mancano i
  transitori, per studenti e di edilizia pubblica; per il concordato può servire il contratto tipo ministeriale.

## Da fare

- Importatore dal foglio dell'ufficio, quando sarà noto (oggi: esporta Excel, compila, reimporta).
- Immagini e presentazioni del sito per la voce; collegamento con la Contabilità.
- Il server MCP dell'ISTAT può servire anche agli indici TOL della revisione prezzi.
