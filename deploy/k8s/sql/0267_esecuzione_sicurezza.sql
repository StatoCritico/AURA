-- AURA – Procedimento → Esecuzione → Sicurezza di cantiere (31/12/2026, migrazione 0267; progettazione/aura_esecuzione_materiali_sicurezza.md).
--
-- Dati del cantiere e imprese presenti. I documenti stanno in esec_documentazione (0266). Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS esec_cantieri (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  imprese_previste SMALLINT NULL COMMENT 'Imprese esecutrici, senza lavoratori autonomi',
  autonomi_previsti SMALLINT NULL,
  uomini_giorno INT NULL,
  lavoratori_max SMALLINT NULL,
  indirizzo VARCHAR(300) NULL,
  natura_opera VARCHAR(500) NULL,
  inizio DATE NULL,
  durata_giorni INT NULL,
  soggetti JSON NULL COMMENT 'Committente, responsabile dei lavori, CSP, CSE: nome e indirizzo',
  notifica_inviata_il DATE NULL,
  notifica_imprese JSON NULL COMMENT 'operatori.id nella notifica inviata',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_cantieri_contratto_id (contratto_id),
  UNIQUE KEY uq_esec_cantieri (ente_id, contratto_id),
  CONSTRAINT fk_esec_cantieri_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Dati del cantiere e notifica preliminare. [AURA 0247]';

CREATE TABLE IF NOT EXISTS esec_imprese (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  operatore_id BIGINT NOT NULL COMMENT 'operatori.id',
  ruolo VARCHAR(20) NOT NULL COMMENT 'affidataria, esecutrice, subappaltatrice, autonomo',
  in_cantiere TINYINT(1) NOT NULL DEFAULT 1,
  lavorazioni VARCHAR(500) NULL,
  inizio DATE NULL,
  fine DATE NULL,
  patente_numero VARCHAR(60) NULL,
  patente_punteggio SMALLINT NULL,
  patente_stato VARCHAR(10) NULL COMMENT 'attiva, sospesa, revocata',
  patente_controllo_il DATE NULL,
  patente_esenzione VARCHAR(20) NULL COMMENT 'Motivo per cui la patente non serve',
  note TEXT NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_imprese_contratto_id (contratto_id),
  KEY ix_esec_imprese_operatore_id (operatore_id),
  CONSTRAINT fk_esec_imprese_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Imprese del cantiere: nessun dato dei lavoratori. [AURA 0247]';

SELECT 'esecuzione' AS controllo, IF(COUNT(*) = 3, 'OK', 'MANCA') AS esito, COUNT(*) AS tabelle
  FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('esec_cantieri', 'esec_imprese', 'esec_documentazione');
