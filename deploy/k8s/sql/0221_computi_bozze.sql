-- AURA – Contabilità, computi in preparazione (25/12/2026, migrazione 0221; progettazione/aura_contabilita.md).
--
-- contab_bozze: voci scelte da un prezzario con le misure, prima di diventare un file di Computi e SAL. Tabella nuova e vuota:
-- si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_bozze (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NULL COMMENT 'contratti.id; vuoto: computo senza contratto',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id',
  prezzario_id CHAR(36) NOT NULL COMMENT 'prezzari.id',
  titolo VARCHAR(255) NOT NULL,
  oggetto VARCHAR(1000) NULL,
  dati JSON NOT NULL COMMENT 'Voci e misure (common/contabilita/computo_bozza.py)',
  totale DECIMAL(16,2) NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_bozze_contratto_id (contratto_id),
  KEY ix_contab_bozze_prezzario_id (prezzario_id),
  CONSTRAINT fk_contab_bozze_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Computi in preparazione. [AURA 0221]';

SELECT 'contab_bozze' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_bozze'),
          'OK', 'MANCA') AS esito;
