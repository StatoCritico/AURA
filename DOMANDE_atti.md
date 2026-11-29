# Domande aperte – area Atti (AURA)

1. **Fasi**: qual è l'elenco reale delle sottocartelle di fase dentro la cartella di un
   contratto (codice, nome esatto della sottocartella, ordine)? Oggi c'è un elenco provvisorio
   di 15 fasi (01-14 e 99, vedi `deploy/k8s/sql/0060_fasi.sql`). Le sottocartelle esistono già
   in tutti i contratti o vanno create da AURA al primo salvataggio (oggi: create se mancano)?
2. **Contratti** (area Contratti): nomi delle colonne di `contratti` per cartella, tipo
   (chiave del percorso: affidamenti_diretti, accordi_quadro, gare…), numero, oggetto, CIG/CUP e
   codice applicato. La cartella è un percorso assoluto o relativo al percorso del tipo?
   Ipotesi attuale in `common/atti_aura.py` (`_C_CONTRATTI`).
3. **Codici appalti**: cosa contiene esattamente `ccnn` (es. "D.Lgs. 36/2023")? Le date di
   vigenza sono di entrata in vigore o di efficacia (per il D.Lgs. 36/2023: 1/4 o 1/7/2023)?
   Il codice predefinito di un atto per un contratto deve essere quello del **contratto**
   (se `contratti.codice_id` c'è) invece di quello vigente oggi? Oggi: vigente alla data
   dell'atto, modificabile.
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
