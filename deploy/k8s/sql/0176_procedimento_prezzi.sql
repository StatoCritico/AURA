-- AURA – Procedimento → Prezzi (23/12/2026, migrazione 0176; progettazione/aura_contabilita.md).
--
-- contab_adeguamenti: adeguamento straordinario dei prezzi di un periodo (L. 199/2025, art. 1, c. 490), con le righe del
--   file di contabilità, le scelte dell'ufficio e i passaggi del calcolo.
-- contab_indici_tol: indici ISTAT delle TOL importati o scritti dall'ente (base 2022 = 100), un valore per mese.
-- Le revisioni dell'art. 60 restano in contab_revisioni (0174). Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_adeguamenti (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  prezzario_id CHAR(36) NULL COMMENT 'prezzari.id, edizione usata per i prezzi aggiornati',
  sal_numero SMALLINT NULL,
  titolo VARCHAR(150) NOT NULL,
  nome_file VARCHAR(255) NULL,
  dati JSON NOT NULL,
  calcolo JSON NOT NULL,
  importo DECIMAL(16,2) NULL COMMENT 'Riconosciuto all''impresa, IVA esclusa',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_adeguamenti_contratto (contratto_id),
  CONSTRAINT fk_contab_adeguamenti_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS contab_indici_tol (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  tol SMALLINT NOT NULL COMMENT '1-20, tabella A.1 dell''allegato II.2-bis',
  mese CHAR(7) NOT NULL COMMENT 'aaaa-mm',
  valore DECIMAL(9,3) NOT NULL,
  fonte VARCHAR(255) NULL,
  modificato_da VARCHAR(150) NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_contab_indici_tol (ente_id, tol, mese),
  CONSTRAINT fk_contab_indici_tol_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB;

SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
  FROM (SELECT 'contab_adeguamenti' AS nome UNION ALL SELECT 'contab_indici_tol') t;
