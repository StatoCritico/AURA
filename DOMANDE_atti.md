# Domande aperte – area Atti (AURA)

1. **Fasi** (risolto il 29/11; regole v04 dal 29/11 sera: 39 fasi, `0063_fasi_v04.sql`; **dal 18/12 le 52 fasi v06**,
   `0108_fasi_v06.sql`, file `progettazione/fasi/fasi_contratti_v06.xlsx`; domande aperte in `progettazione/aura_atti.md`,
   «Fasi v06 – 18/12/2026»): erano le 37 cartelle di fase delle regole v03
   (`01_Istruttoria` … `99_Archivio`, confermate dall'utente), in `0060_fasi.sql` e, per chi
   aveva l'elenco provvisorio, `0062_fasi_v03.sql`. Le sottocartelle si creano al primo
   salvataggio se mancano: va bene, o le crea solo l'agente del file server?
2. **Contratti** (risolto il 29/11): tabella `contratti` di NocoBase; cartella =
   `percorso_cartella` (`CONTRATTI\AA\X\AAXNN_SIGLA_OggettoBreve`, si toglie tutto fino a
   `CONTRATTI` compreso e si aggiunge la radice montata `AURA_ARCHIVIO_CONTRATTI`); se è vuoto,
   la cartella si ricava da codice, sigla e oggetto breve. Il "tipo" del contratto per i modelli
   è la famiglia (affidamento, accordo_quadro, contratto_applicativo, servizio_professionale).
3. **Codici appalti**: cosa contiene esattamente `ccnn` (es. "D.Lgs. 36/2023")? Le date di
   vigenza sono di entrata in vigore o di efficacia (per il D.Lgs. 36/2023: 1/4 o 1/7/2023)?
   Dal 29/11 il codice predefinito di un atto per un contratto è il CCNN assegnato al contratto
   alla nascita (`contratti_aura`), se c'è; altrimenti quello vigente alla data dell'atto.
4. **Atto libero**: tra quali percorsi si sceglie (tutti quelli di Archivi → Percorsi, o solo
   alcuni)? Serve sfogliare le cartelle esistenti invece di scrivere la sottocartella?
5. **Formato del file salvato**: ODT, DOCX o PDF/A come predefinito? Nome del file
   (oggi `AAAA-MM-GG <oggetto>`): c'è una convenzione dell'ufficio (numero di protocollo,
   numero di determina)?
6. **Modelli**: chi adotta gli atti dell'Ufficio tecnico (Direttore U.O. Attività Tecniche,
   Direttore di Area, dirigente delegato)? Estremi delle deliberazioni su assetto, incarichi e
   tipologie di atti, regolamento sotto soglia, regolamento incentivi; la trasmissione al
   Collegio Sindacale (art. 18 L.R. 9/2018) va in tutti gli atti? Imputazione della spesa:
   conto economico, piano investimenti, budget/autorizzazione di spesa?
7. **Contratti nati con il D.Lgs. 50/2016**: servono varianti dei modelli (es. liquidazione SAL
   con art. 113-bis) o si usano i testi dell'ufficio già esistenti?
8. **Permessi**: con i gruppi AURA chi modifica le fasi (solo Admin?) e chi crea atti
   (RUP, Tecnici, Amministrativi)?
