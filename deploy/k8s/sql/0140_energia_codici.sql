-- AURA – Energia (23/12/2026, migrazione 0140): riferimenti delle sedi nelle altre fonti.
--
-- energia_codici_sede: codici vecchi e denominazioni dei file dell'ufficio, siti di Elyx ed Ento -> sede di AURA.
-- Le altre tabelle della voce Energia: 0141 (edifici), 0142 (produzione), 0143 (forniture), 0144 (curve e portali),
-- 0145 (CER), 0146 (GSE), 0147 (ARERA e rendicontazioni), 0148 (collegamenti Elyx ed Ento).
-- Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_codici_sede (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  fonte VARCHAR(10) NOT NULL DEFAULT 'file' COMMENT 'file, elyx, ento, altro',
  riferimento VARCHAR(200) NOT NULL COMMENT 'Codice o nome usato dalla fonte',
  sede_id BIGINT UNSIGNED NOT NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_codici_sede (fonte, riferimento),
  KEY ix_energia_codici_sede_sede (sede_id),
  CONSTRAINT fk_energia_codici_sede_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Riferimenti delle sedi nelle altre fonti. [AURA 0140]';

SELECT 'energia_codici_sede' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_codici_sede'),
          'OK', 'MANCA') AS esito;
