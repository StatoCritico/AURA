-- AURA – Controllo dell'atto prima della firma (31/12/2026, migrazione 0249). Rieseguibile.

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

-- Controllo di un atto prima della firma (progettazione/aura_controllo_firma.md, common/controllo_firma).

CREATE TABLE IF NOT EXISTS controlli_firma (
    id               CHAR(36) PRIMARY KEY,
    ente_id          CHAR(36) NOT NULL,
    utente_id        CHAR(36) NOT NULL,
    bozza_id         CHAR(36) NULL,                    -- atto di «I miei atti»; vuoto = file caricato
    contratto_id     VARCHAR(36) NULL,
    titolo           VARCHAR(300) NOT NULL,
    file_nome        VARCHAR(255) NULL,
    file_percorso    VARCHAR(500) NULL,
    data_riferimento DATE NOT NULL,
    richiesta        JSON NOT NULL,                    -- schede di controllo, allegati dichiarati, dati mancanti della bozza
    testo            LONGTEXT NULL,
    sezioni          JSON NULL,
    stato            VARCHAR(20) NOT NULL DEFAULT 'in_coda', -- in_coda, completato, errore
    passo            INT NOT NULL DEFAULT 0,
    controlli        JSON NOT NULL,
    rilievi          JSON NOT NULL,
    superato         BOOLEAN NOT NULL DEFAULT FALSE,   -- l'atto e' cambiato dopo il controllo
    errore           VARCHAR(1000) NULL,
    tentativi        INT NOT NULL DEFAULT 0,
    toccato_il       DATETIME NULL,
    creato_il        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completato_il    DATETIME NULL,
    KEY ix_controlli_firma_bozza (bozza_id, creato_il),
    KEY ix_controlli_firma_utente (ente_id, utente_id),
    KEY ix_controlli_firma_stato (stato),
    CONSTRAINT fk_controlli_firma_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_controlli_firma_utente FOREIGN KEY (utente_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_controlli_firma_bozza FOREIGN KEY (bozza_id) REFERENCES bozze (id) ON DELETE CASCADE
) ENGINE=InnoDB;
