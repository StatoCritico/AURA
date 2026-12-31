# AURA – Tabelle di estrazione (31/12/2026)

Atti → Tabelle. Le stesse domande a molti documenti: righe = documenti, colonne = domande. Idea dalle «tabular review» di MikeOSS (MIT); codice nuovo.

## Come funziona

- **Documenti**: file caricati (PDF, Word, OpenDocument, fogli, testi, immagini, anche `.p7m`) o presi da un contratto, con i suoi applicativi. Quelli dei
  contratti sono i testi già letti per la ricerca (`testi_documenti`) e valgono gli stessi permessi, ricontrollati a ogni apertura.
- **Domande**: tipo testo, importo, data, sì/no, scelta. Modelli pronti in `common/tabelle_estrazione/colonne.py` e modelli propri, anche condivisi.
- **Lavoro**: coda «assistente», un passo per messaggio (`worker/src/documentali.py`): legge un documento o riempie una cella, poi rimette il messaggio in fondo.
  Lo stato è nel database: dopo un arresto si riparte dalla prima cella non fatta. Tre tentativi per cella.
- **Una cella**: una domanda breve al modello, con i brani giusti se il documento è lungo. Il modello copia valore e frase; Python interpreta il valore,
  cerca la frase nel testo (`common/citazioni.py`) e controlla che il valore sia nella frase. Senza frase ritrovata la cella non è mai «verificata».
- **Correzione**: `valore_corretto` accanto a `valore`: la proposta resta. «È giusta» conferma una cella incerta.
- **Uscita**: Excel con celle incerte in giallo e foglio «Fonti»; ODS e CSV con i soli valori. «Per Garanzie…» dà un Excel da importare nel registro: le celle
  ancora incerte restano vuote.

## Limiti

100 documenti e 15 domande per tabella, 50 tabelle per utente, 400.000 caratteri letti per documento, 18.000 dati al modello per domanda. Se il modello non
trova la risposta in un documento letto solo in parte, la cella è «da controllare», non vuota. I tempi con il modello interno non sono misurati. Le scansioni
si leggono solo se l'OCR del RAG è collegato.

## Ipotesi da rivedere con l'ufficio

1. La tabella la vede solo chi l'ha creata (`routers/tabelle_estrazione.py`, `_tabella`).
2. Domande dei modelli pronti e valori delle scelte: `colonne.py`, `PRONTI`.
3. Intestazioni dei fogli per Garanzie e Subappalti: `colonne.py`, `REGISTRI`. Vanno allineate alle colonne vere dei due registri.
4. File e testi restano finché non si elimina la tabella: nessuna scadenza automatica.
5. Limiti: `MAX_DOCUMENTI` e `MAX_COLONNE` in `colonne.py`, `MAX_BRANI` in `common/letture.py`.
