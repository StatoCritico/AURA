-- Strumenti (progettazione/strumenti.md): lavori eseguiti dal worker sulla coda "strumenti",
-- oggi la conversione di un PDF in documento modificabile (DOCX o ODT). Il PDF caricato e il
-- documento prodotto stanno nell'archivio (strumenti/<id>/); il worker cancella lavori e file
-- dopo un giorno, perché sono documenti degli uffici.
-- Tabella nuova, nessun dato esistente toccato: si può rilanciare.
CREATE TABLE IF NOT EXISTS strumenti_lavori (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    utente_id      CHAR(36) NOT NULL,
    tipo           VARCHAR(20) NOT NULL,        -- PDF_EDITABILE
    stato          VARCHAR(20) NOT NULL DEFAULT 'IN_CODA',  -- IN_CODA, IN_CORSO, COMPLETATA, ERRORE
    richiesta      JSON NOT NULL,               -- file caricato (nome, percorso) e formato
    risultato      JSON,                        -- file prodotto (nome, percorso, dimensione), pagine, immagini
    errore         TEXT,
    tentativi      INT NOT NULL DEFAULT 0,
    worker         VARCHAR(100),
    avviato_il     TIMESTAMP NULL,
    completato_il  TIMESTAMP NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_strumenti_lavori_stato (stato, created_at),
    KEY ix_strumenti_lavori_utente (ente_id, utente_id, created_at),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (utente_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Verifica: la tabella deve comparire
SHOW TABLES LIKE 'strumenti_lavori';
