-- AURA – Contabilità, revisione dei prezzi (23/12/2026, migrazione 0174; progettazione/aura_contabilita.md).
--
-- contab_revisioni: SAL revisionali per contratto, con i parametri e gli indici scritti dall'ufficio e i passaggi del
-- calcolo. Tabella nuova e vuota: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_revisioni (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id',
  sal_numero SMALLINT NULL,
  titolo VARCHAR(150) NOT NULL,
  data DATE NULL,
  dati JSON NOT NULL,
  calcolo JSON NOT NULL,
  importo DECIMAL(16,2) NULL COMMENT 'Negativo: a favore dell''ente',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_revisioni_contratto (contratto_id),
  CONSTRAINT fk_contab_revisioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB;

SELECT 'contab_revisioni' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_revisioni'),
          'OK', 'MANCA') AS esito;
