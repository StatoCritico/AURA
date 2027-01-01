-- AURA – Computo che segue la pianta DXF (31/12/2026, migrazione 0279; progettazione/aura_computi_ifc_chat.md).
--
-- contab_computi_piante: le piante che l'utente ha scelto di conservare con un computo in preparazione, con i parametri di lettura e ciò
-- che AURA vi ha riconosciuto. Il file sta nell'archivio dell'app. Tabella nuova e vuota: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_computi_piante (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  bozza_id CHAR(36) NOT NULL COMMENT 'contab_bozze.id',
  radice_id CHAR(36) NOT NULL COMMENT 'La prima versione della stessa pianta',
  numero INT NOT NULL DEFAULT 1 COMMENT 'Versione della pianta, da 1',
  nome_file VARCHAR(255) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT 'Relativo all''archivio',
  sha256 CHAR(64) NOT NULL,
  dimensione BIGINT NOT NULL,
  parametri JSON NOT NULL COMMENT 'Unità, ruoli dei layer, altezze, lavori, correzioni',
  elementi JSON NOT NULL COMMENT 'Locali, aperture e muri riconosciuti, con la chiave stabile',
  chiavi JSON NOT NULL COMMENT 'Righe di misura prodotte per ogni lavoro',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_computi_piante_bozza_id (bozza_id),
  KEY ix_contab_computi_piante_radice_id (radice_id),
  CONSTRAINT fk_contab_computi_piante_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Piante DXF conservate con un computo. [AURA 0259]';

SELECT 'contab_computi_piante' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_computi_piante'),
          'OK', 'MANCA') AS esito;
