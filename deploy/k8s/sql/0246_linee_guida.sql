-- AURA – Linee guida di revisione (31/12/2026, migrazione 0246). Rieseguibile.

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

-- Atti → Linee guida (progettazione/aura_linee_guida.md, common/linee_guida): regole dell'ufficio e documenti controllati.

CREATE TABLE IF NOT EXISTS linee_guida (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    creata_da      CHAR(36) NULL,
    titolo         VARCHAR(200) NOT NULL,
    descrizione    VARCHAR(1000) NULL,
    stato          VARCHAR(20) NOT NULL DEFAULT 'bozza', -- in_lettura, bozza, approvata, errore
    regole         JSON NOT NULL,
    versione       INT NOT NULL DEFAULT 0,             -- ultima approvata
    file_nome      VARCHAR(255) NULL,
    file_percorso  VARCHAR(500) NULL,
    testo          LONGTEXT NULL,
    sezioni        JSON NULL,
    pezzi_fatti    INT NOT NULL DEFAULT 0,
    pezzi_totali   INT NOT NULL DEFAULT 0,
    errore         VARCHAR(1000) NULL,
    tentativi      INT NOT NULL DEFAULT 0,
    toccata_il     DATETIME NULL,
    approvata_da   CHAR(36) NULL,
    approvata_il   DATETIME NULL,
    creata_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornata_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_linee_guida_ente (ente_id),
    CONSTRAINT fk_linee_guida_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_linee_guida_creata FOREIGN KEY (creata_da) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT fk_linee_guida_approvata FOREIGN KEY (approvata_da) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- le regole com'erano quando una persona le ha approvate
CREATE TABLE IF NOT EXISTS linee_guida_versioni (
    id             CHAR(36) PRIMARY KEY,
    linea_guida_id CHAR(36) NOT NULL,
    numero         INT NOT NULL,
    regole         JSON NOT NULL,
    approvata_da   CHAR(36) NULL,
    approvata_il   DATETIME NOT NULL,
    UNIQUE KEY uq_linee_guida_versioni (linea_guida_id, numero),
    CONSTRAINT fk_linee_guida_versioni FOREIGN KEY (linea_guida_id) REFERENCES linee_guida (id) ON DELETE CASCADE,
    CONSTRAINT fk_linee_guida_versioni_da FOREIGN KEY (approvata_da) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS linee_guida_revisioni (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    utente_id      CHAR(36) NOT NULL,
    linea_guida_id CHAR(36) NULL,
    titolo_linea   VARCHAR(200) NOT NULL,
    versione       INT NOT NULL,
    file_nome      VARCHAR(255) NOT NULL,
    file_percorso  VARCHAR(500) NULL,
    testo          LONGTEXT NULL,
    sezioni        JSON NULL,
    stato          VARCHAR(20) NOT NULL DEFAULT 'in_coda', -- in_coda, completata, annullata, errore
    esiti          JSON NOT NULL,
    errore         VARCHAR(1000) NULL,
    tentativi      INT NOT NULL DEFAULT 0,
    toccata_il     DATETIME NULL,
    modello_llm    VARCHAR(100) NULL,
    creata_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completata_il  DATETIME NULL,
    KEY ix_linee_guida_revisioni (ente_id, utente_id, creata_il),
    KEY ix_linee_guida_revisioni_stato (stato),
    CONSTRAINT fk_linee_guida_revisioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_linee_guida_revisioni_utente FOREIGN KEY (utente_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_linee_guida_revisioni_linea FOREIGN KEY (linea_guida_id) REFERENCES linee_guida (id) ON DELETE SET NULL
) ENGINE=InnoDB;
