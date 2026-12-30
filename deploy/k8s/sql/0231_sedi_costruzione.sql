-- AURA - Patrimonio, sedi in costruzione (26/12/2026)
--   sedi.in_costruzione        1 = la sede si usa in tutte le pagine ma non entra nelle rendicontazioni e nei documenti
--                              ufficiali (common/patrimonio/in_costruzione.py); predefinito 0: le sedi di oggi non cambiano
--   sedi.fine_lavori_prevista  data facoltativa, solo informativa
--   ck_sedi_costruzione        in costruzione e dismessa non stanno insieme
-- Senza la tabella sedi (installazione senza i dati dell'ufficio tecnico, CI) non fa nulla. Si puo' rilanciare.
SET NAMES utf8mb4;

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase`.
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

DROP PROCEDURE IF EXISTS aura_0231;
DELIMITER $$
CREATE PROCEDURE aura_0231()
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi') THEN
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND COLUMN_NAME = 'in_costruzione') THEN
      ALTER TABLE sedi ADD COLUMN in_costruzione TINYINT(1) NOT NULL DEFAULT 0
        COMMENT 'Vero se la sede e'' in costruzione: si usa ovunque ma non entra nelle rendicontazioni' AFTER dismessa;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND COLUMN_NAME = 'fine_lavori_prevista') THEN
      ALTER TABLE sedi ADD COLUMN fine_lavori_prevista DATE NULL
        COMMENT 'Fine lavori prevista di una sede in costruzione (facoltativa)' AFTER in_costruzione;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND CONSTRAINT_NAME = 'ck_sedi_costruzione') THEN
      ALTER TABLE sedi ADD CONSTRAINT ck_sedi_costruzione CHECK (in_costruzione = 0 OR dismessa = 0);
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_0231();
DROP PROCEDURE aura_0231;

-- controllo (atteso OK con la tabella sedi; «-» su un database senza)
SELECT IF(NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi'), '-',
          IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi'
               AND COLUMN_NAME IN ('in_costruzione', 'fine_lavori_prevista')) = 2, 'OK', 'MANCA')) AS sedi_in_costruzione;
