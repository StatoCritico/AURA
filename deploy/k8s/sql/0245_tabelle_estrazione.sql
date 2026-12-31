-- AURA – Tabelle di estrazione (31/12/2026, migrazione 0245). Rieseguibile.

DROP PROCEDURE IF EXISTS aura_non_su_nocobase;
DELIMITER $$
CREATE PROCEDURE aura_non_su_nocobase()
BEGIN
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
END$$
DELIMITER ;
CALL aura_non_su_nocobase();
DROP PROCEDURE aura_non_su_nocobase;

-- Atti → Tabelle (progettazione/aura_tabelle_estrazione.md, common/tabelle_estrazione): le stesse domande a molti documenti.

CREATE TABLE IF NOT EXISTS tabelle_estrazione (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    utente_id      CHAR(36) NOT NULL,
    titolo         VARCHAR(200) NOT NULL,
    colonne        JSON NOT NULL,                      -- [{id, titolo, domanda, tipo, opzioni, campo}]
    stato          VARCHAR(20) NOT NULL DEFAULT 'bozza', -- bozza, in_coda, completata, annullata
    toccata_il     DATETIME NULL,                      -- ultimo passo del worker
    creata_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornata_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_tabelle_estrazione_utente (ente_id, utente_id),
    KEY ix_tabelle_estrazione_stato (stato),
    CONSTRAINT fk_tabelle_estrazione_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_tabelle_estrazione_utente FOREIGN KEY (utente_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tabelle_estrazione_righe (
    id             CHAR(36) PRIMARY KEY,
    tabella_id     CHAR(36) NOT NULL,
    posizione      INT NOT NULL DEFAULT 0,
    nome           VARCHAR(255) NOT NULL,
    origine        VARCHAR(20) NOT NULL DEFAULT 'file', -- file, contratti, atto
    documento_id   CHAR(36) NULL,                      -- testi_documenti (senza vincolo: li' un file spostato cambia riga)
    contratto_id   VARCHAR(36) NULL,
    bozza_id       CHAR(36) NULL,
    fase           VARCHAR(200) NULL,
    file_percorso  VARCHAR(500) NULL,                  -- file caricato, nell'archivio
    stato          VARCHAR(20) NOT NULL DEFAULT 'da_leggere', -- da_leggere, letto, non_letto
    errore         VARCHAR(1000) NULL,
    tentativi      INT NOT NULL DEFAULT 0,
    testo          LONGTEXT NULL,
    sezioni        JSON NULL,
    KEY ix_tabelle_estrazione_righe (tabella_id, posizione),
    CONSTRAINT fk_tabelle_estrazione_righe FOREIGN KEY (tabella_id) REFERENCES tabelle_estrazione (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tabelle_estrazione_celle (
    id              CHAR(36) PRIMARY KEY,
    tabella_id      CHAR(36) NOT NULL,
    riga_id         CHAR(36) NOT NULL,
    colonna_id      VARCHAR(20) NOT NULL,
    stato           VARCHAR(20) NOT NULL DEFAULT 'da_fare', -- da_fare, in_coda, in_corso, fatta, errore, annullata
    esito           VARCHAR(20) NULL,                  -- verificata, da_controllare, vuota
    valore          TEXT NULL,                         -- proposta del modello
    frase           TEXT NULL,
    pagina          INT NULL,
    inizio          INT NULL,
    fine            INT NULL,
    motivo          VARCHAR(500) NULL,
    corretta        BOOLEAN NOT NULL DEFAULT FALSE,
    valore_corretto TEXT NULL,                         -- scritto a mano: la proposta resta in `valore`
    controllata     BOOLEAN NOT NULL DEFAULT FALSE,
    controllata_da  CHAR(36) NULL,
    controllata_il  DATETIME NULL,
    tentativi       INT NOT NULL DEFAULT 0,
    avviata_il      DATETIME NULL,
    modello_llm     VARCHAR(100) NULL,
    UNIQUE KEY uq_tabelle_estrazione_celle (riga_id, colonna_id),
    KEY ix_tabelle_estrazione_celle (tabella_id, stato),
    CONSTRAINT fk_tabelle_estrazione_celle_t FOREIGN KEY (tabella_id) REFERENCES tabelle_estrazione (id) ON DELETE CASCADE,
    CONSTRAINT fk_tabelle_estrazione_celle_r FOREIGN KEY (riga_id) REFERENCES tabelle_estrazione_righe (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tabelle_estrazione_modelli (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    utente_id      CHAR(36) NOT NULL,
    titolo         VARCHAR(200) NOT NULL,
    colonne        JSON NOT NULL,
    condiviso      BOOLEAN NOT NULL DEFAULT FALSE,
    creato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_tabelle_estrazione_modelli (ente_id),
    CONSTRAINT fk_tabelle_estrazione_modelli_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_tabelle_estrazione_modelli_utente FOREIGN KEY (utente_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;
