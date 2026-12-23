-- AURA, 23/12/2026: carta intestata dell'unità operativa, formato dei documenti creati da AURA, RUP con più
-- unità operative (incarichi ad interim). Si può rieseguire. Le migrazioni 0152-0159 sono libere.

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

DROP PROCEDURE IF EXISTS aura_0151;
DELIMITER //
CREATE PROCEDURE aura_0151()
BEGIN
  -- docx (predefinito), odt o pdf: Amministrazione → Organizzazione → Dati per gli atti
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'formato_documenti') THEN
    ALTER TABLE enti ADD COLUMN formato_documenti VARCHAR(5) NULL;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'strutture' AND COLUMN_NAME = 'fax') THEN
    ALTER TABLE strutture ADD COLUMN fax VARCHAR(50) NULL;
  END IF;
  -- [{"struttura_id": "...", "interim": false}, ...]; vuoto: vale unita_operativa (testo)
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'rup_anagrafica' AND COLUMN_NAME = 'unita_json') THEN
    ALTER TABLE rup_anagrafica ADD COLUMN unita_json JSON NULL;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'rup_anagrafica' AND COLUMN_NAME = 'qualifica') THEN
    ALTER TABLE rup_anagrafica ADD COLUMN qualifica VARCHAR(150) NULL;
  END IF;
  -- unità operativa per cui il RUP fa l'affidamento (strutture.id)
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'proposte_contratto' AND COLUMN_NAME = 'struttura_id') THEN
    ALTER TABLE proposte_contratto ADD COLUMN struttura_id VARCHAR(36) NULL;
  END IF;
END //
DELIMITER ;
CALL aura_0151();
DROP PROCEDURE aura_0151;

-- Controlli finali: tutte «OK»
SELECT CONCAT(n.tabella, '.', n.colonna) AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.COLUMNS c WHERE c.TABLE_SCHEMA = DATABASE()
                  AND c.TABLE_NAME = CONVERT(n.tabella USING utf8mb3) AND c.COLUMN_NAME = CONVERT(n.colonna USING utf8mb3)), 'OK', 'MANCA') AS esito
FROM (SELECT 'enti' AS tabella, 'formato_documenti' AS colonna UNION ALL SELECT 'strutture', 'fax' UNION ALL SELECT 'rup_anagrafica', 'unita_json'
      UNION ALL SELECT 'rup_anagrafica', 'qualifica' UNION ALL SELECT 'proposte_contratto', 'struttura_id') n;
