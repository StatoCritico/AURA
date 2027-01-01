-- AURA – Computi letti da un PDF (31/12/2026, migrazione 0276; progettazione/aura_computi_documenti.md).
--
-- contab_computi_pdf: il file, lo stato della lettura e le voci lette e corrette, prima di diventare un computo. Tabella nuova e vuota:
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

CREATE TABLE IF NOT EXISTS contab_computi_pdf (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NULL COMMENT 'contratti.id; vuoto: senza contratto',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id',
  nome_file VARCHAR(255) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT 'Nell''archivio dell''app',
  sha256 CHAR(64) NOT NULL,
  dimensione BIGINT NOT NULL,
  stato VARCHAR(12) NOT NULL DEFAULT 'in_coda' COMMENT 'in_coda, in_corso, pronto, errore',
  pagine INT NOT NULL DEFAULT 0,
  lette INT NOT NULL DEFAULT 0 COMMENT 'Pagine già lette',
  messaggio VARCHAR(1000) NULL,
  dati JSON NULL COMMENT 'Voci lette (common/contabilita/computo_pdf.py)',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  avviato_il DATETIME NULL,
  esito_tipo VARCHAR(12) NULL COMMENT 'bozza o file',
  esito_id CHAR(36) NULL COMMENT 'contab_bozze.id o contab_file.id',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_computi_pdf_contratto_id (contratto_id),
  KEY ix_contab_computi_pdf_stato (stato),
  CONSTRAINT fk_contab_computi_pdf_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Computi letti da un PDF. [AURA 0256]';

SELECT 'contab_computi_pdf' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_computi_pdf'),
          'OK', 'MANCA') AS esito;
