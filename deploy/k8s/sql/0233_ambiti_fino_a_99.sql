-- AURA - Patrimonio, ambiti da 1 a 99 (30/12/2026, decisione dell'utente)
--
-- Il codice della sede e' il numero dell'ambito + 3 caratteri: 4 caratteri per gli ambiti 1-9 (1ABC), 5 per 10-99 (12ABC).
-- L'ambito si ricava da cio' che resta tolti gli ultimi 3 caratteri, mai dal primo (common/patrimonio/codici_sede.py). I codici di
-- oggi non cambiano e nessuna riga viene modificata. La migrazione:
--   - allarga i vincoli CHECK di ambiti.numero (era 1-6), sedi.codice, padiglioni.codice, asset.codice e asset.locale (erano
--     [1-6]). I vincoli vecchi si cercano da cio' che dicono, non dal nome: in un'installazione possono chiamarsi in altro modo;
--   - porta asset.codice da 12 a 13 caratteri (12ABC_YYY0000);
--   - ricrea i sei trigger di coerenza della 0029 (trg_{sedi,asset,padiglioni}_coerenza_{ins,upd}).
-- Se una riga di oggi non rispetta il vincolo nuovo (non l'avrebbe rispettato nemmeno prima) il vincolo NON si mette e il
-- controllo in fondo lo dice. MySQL non permette di togliere un trigger di cui non si conosce il nome: se ne resta uno con la
-- regola vecchia sotto un altro nome, il controllo lo elenca (vale solo per gli ambiti da 10 in su: gli altri funzionano).
-- Su un database senza queste tabelle (installazione senza i dati dell'ufficio tecnico, CI) i trigger si provano su tabelle
-- provvisorie, poi cancellate. Si puo' rilanciare.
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

SET @aura_0233_provvisorie = '';
DROP PROCEDURE IF EXISTS aura_0233_prepara;
DELIMITER $$
CREATE PROCEDURE aura_0233_prepara()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ambiti') THEN
    CREATE TABLE ambiti (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, numero TINYINT NOT NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'ambiti');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'comuni') THEN
    CREATE TABLE comuni (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, ambito_id BIGINT UNSIGNED NOT NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'comuni');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi') THEN
    CREATE TABLE sedi (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, codice VARCHAR(10) NOT NULL, ambito_id BIGINT UNSIGNED NOT NULL, comune_id BIGINT UNSIGNED NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'sedi');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni') THEN
    CREATE TABLE padiglioni (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, codice VARCHAR(10) NOT NULL, sede_id BIGINT UNSIGNED NOT NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'padiglioni');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'categorie_asset') THEN
    CREATE TABLE categorie_asset (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, codice CHAR(3) NOT NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'categorie_asset');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asset') THEN
    CREATE TABLE asset (id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, codice VARCHAR(12) NOT NULL, sede_id BIGINT UNSIGNED NOT NULL, categoria_asset_id BIGINT UNSIGNED NOT NULL, locale VARCHAR(20) NULL) ENGINE=InnoDB
      DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Provvisoria della migrazione 0233: si cancella alla fine';
    SET @aura_0233_provvisorie = CONCAT(@aura_0233_provvisorie, IF(@aura_0233_provvisorie = '', '', ', '), 'asset');
  END IF;
END$$
DELIMITER ;
CALL aura_0233_prepara();
DROP PROCEDURE aura_0233_prepara;

DROP PROCEDURE IF EXISTS aura_0233_vincolo;
DROP PROCEDURE IF EXISTS aura_0233;
DELIMITER $$
-- toglie da p_tabella i vincoli CHECK che nominano p_colonna e contengono p_vecchio (o hanno il nome nuovo) e mette quello nuovo,
-- se tutte le righe lo rispettano
CREATE PROCEDURE aura_0233_vincolo(p_tabella VARCHAR(64), p_colonna VARCHAR(64), p_vecchio VARCHAR(40), p_nome VARCHAR(64), p_regola VARCHAR(400))
BEGIN
  DECLARE v_nome VARCHAR(64);
  DECLARE v_fine INT DEFAULT 0;
  DECLARE c CURSOR FOR
    SELECT cc.CONSTRAINT_NAME FROM information_schema.CHECK_CONSTRAINTS cc
      JOIN information_schema.TABLE_CONSTRAINTS t ON t.CONSTRAINT_SCHEMA = cc.CONSTRAINT_SCHEMA AND t.CONSTRAINT_NAME = cc.CONSTRAINT_NAME
     WHERE cc.CONSTRAINT_SCHEMA = DATABASE() AND BINARY t.TABLE_NAME = BINARY p_tabella AND t.CONSTRAINT_TYPE = 'CHECK'
       AND ((INSTR(BINARY cc.CHECK_CLAUSE, BINARY CONCAT('`', p_colonna, '`')) > 0 AND INSTR(BINARY cc.CHECK_CLAUSE, BINARY p_vecchio) > 0)
            OR BINARY cc.CONSTRAINT_NAME = BINARY p_nome);
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_fine = 1;
  SET @fuori = 0;
  SET @q = CONCAT('SELECT COUNT(*) INTO @fuori FROM `', p_tabella, '` WHERE NOT (', p_regola, ')');
  PREPARE s FROM @q; EXECUTE s; DEALLOCATE PREPARE s;
  IF @fuori = 0 THEN
    OPEN c;
    giro: LOOP
      FETCH c INTO v_nome;
      IF v_fine THEN LEAVE giro; END IF;
      SET @q = CONCAT('ALTER TABLE `', p_tabella, '` DROP CHECK `', v_nome, '`');
      PREPARE s FROM @q; EXECUTE s; DEALLOCATE PREPARE s;
    END LOOP;
    CLOSE c;
    SET @q = CONCAT('ALTER TABLE `', p_tabella, '` ADD CONSTRAINT `', p_nome, '` CHECK (', p_regola, ')');
    PREPARE s FROM @q; EXECUTE s; DEALLOCATE PREPARE s;
  ELSE
    SET @aura_0233_righe = CONCAT(@aura_0233_righe, IF(@aura_0233_righe = '', '', ', '), p_tabella, '.', p_colonna, ' (', @fuori, ')');
  END IF;
END$$
CREATE PROCEDURE aura_0233()
BEGIN
  DECLARE v_collazione VARCHAR(64);
  SET @aura_0233_righe = '';
  CALL aura_0233_vincolo('ambiti', 'numero', ' 6)', 'ck_ambiti_numero', 'numero BETWEEN 1 AND 99');
  CALL aura_0233_vincolo('sedi', 'codice', '[1-6]', 'ck_sedi_codice_formato',
    'codice IS NULL OR REGEXP_LIKE(codice, \'^[1-9][0-9]?[A-Z0-9]{3}$\', \'c\')');
  CALL aura_0233_vincolo('padiglioni', 'codice', '[1-6]', 'ck_padiglioni_codice_formato',
    'codice IS NULL OR REGEXP_LIKE(codice, \'^[1-9][0-9]?[A-Z0-9]{6}$\', \'c\')');
  SELECT COLLATION_NAME INTO v_collazione FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asset' AND COLUMN_NAME = 'codice' AND CHARACTER_MAXIMUM_LENGTH < 13;
  IF v_collazione IS NOT NULL THEN
    SET @q = CONCAT('ALTER TABLE asset MODIFY codice VARCHAR(13) COLLATE ', v_collazione, ' NOT NULL COMMENT ',
      QUOTE('Codice della sede, trattino basso, codice della categoria (3), progressivo (4 cifre): 1ABC_YYY0000, 12ABC_YYY0000'));
    PREPARE s FROM @q; EXECUTE s; DEALLOCATE PREPARE s;
  END IF;
  CALL aura_0233_vincolo('asset', 'codice', '[1-6]', 'ck_asset_codice_formato',
    'codice IS NULL OR REGEXP_LIKE(codice, \'^[1-9][0-9]?[A-Z0-9]{3}_[A-Z0-9]{3}[0-9]{4}$\', \'c\')');
  CALL aura_0233_vincolo('asset', 'locale', '[1-6]', 'ck_asset_locale_formato',
    'locale IS NULL OR REGEXP_LIKE(locale, \'^[1-9][0-9]?[A-Z0-9]{3}(_[A-Z0-9]{3})?_[PI][0-9]{2}_[A-Z0-9]{3}$\', \'c\')');
END$$
DELIMITER ;
CALL aura_0233();
DROP PROCEDURE aura_0233;
DROP PROCEDURE aura_0233_vincolo;

DELIMITER $$
DROP TRIGGER IF EXISTS trg_sedi_coerenza_ins$$
CREATE TRIGGER trg_sedi_coerenza_ins BEFORE INSERT ON sedi FOR EACH ROW
BEGIN
  DECLARE v_numero TINYINT;
  SELECT numero INTO v_numero FROM ambiti WHERE id = NEW.ambito_id;
  IF v_numero IS NOT NULL AND BINARY LEFT(NEW.codice, CHAR_LENGTH(NEW.codice) - 3) <> BINARY CAST(v_numero AS CHAR) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice sede incoerente con l ambito: deve cominciare con il numero dell ambito, seguito da 3 caratteri';
  END IF;
  IF NEW.comune_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM comuni WHERE id = NEW.comune_id AND ambito_id = NEW.ambito_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comune incoerente con l ambito: il comune della sede deve appartenere allo stesso ambito';
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_sedi_coerenza_upd$$
CREATE TRIGGER trg_sedi_coerenza_upd BEFORE UPDATE ON sedi FOR EACH ROW
BEGIN
  DECLARE v_numero TINYINT;
  SELECT numero INTO v_numero FROM ambiti WHERE id = NEW.ambito_id;
  IF v_numero IS NOT NULL AND BINARY LEFT(NEW.codice, CHAR_LENGTH(NEW.codice) - 3) <> BINARY CAST(v_numero AS CHAR) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice sede incoerente con l ambito: deve cominciare con il numero dell ambito, seguito da 3 caratteri';
  END IF;
  IF NEW.comune_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM comuni WHERE id = NEW.comune_id AND ambito_id = NEW.ambito_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comune incoerente con l ambito: il comune della sede deve appartenere allo stesso ambito';
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_asset_coerenza_ins$$
CREATE TRIGGER trg_asset_coerenza_ins BEFORE INSERT ON asset FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  DECLARE v_cat CHAR(3) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  SELECT codice INTO v_cat FROM categorie_asset WHERE id = NEW.categoria_asset_id;
  IF v_sede IS NOT NULL AND SUBSTRING_INDEX(NEW.codice, '_', 1) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la sede: prima del trattino basso va il codice della sede';
  END IF;
  IF v_cat IS NOT NULL AND LEFT(SUBSTRING_INDEX(NEW.codice, '_', -1), 3) <> v_cat THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la categoria: dopo il trattino basso va il codice della categoria';
  END IF;
  IF NEW.locale IS NOT NULL AND v_sede IS NOT NULL AND SUBSTRING_INDEX(NEW.locale, '_', 1) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice locale incoerente con la sede: prima del trattino basso va il codice della sede';
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_asset_coerenza_upd$$
CREATE TRIGGER trg_asset_coerenza_upd BEFORE UPDATE ON asset FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  DECLARE v_cat CHAR(3) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  SELECT codice INTO v_cat FROM categorie_asset WHERE id = NEW.categoria_asset_id;
  IF v_sede IS NOT NULL AND SUBSTRING_INDEX(NEW.codice, '_', 1) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la sede: prima del trattino basso va il codice della sede';
  END IF;
  IF v_cat IS NOT NULL AND LEFT(SUBSTRING_INDEX(NEW.codice, '_', -1), 3) <> v_cat THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la categoria: dopo il trattino basso va il codice della categoria';
  END IF;
  IF NEW.locale IS NOT NULL AND v_sede IS NOT NULL AND SUBSTRING_INDEX(NEW.locale, '_', 1) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice locale incoerente con la sede: prima del trattino basso va il codice della sede';
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_padiglioni_coerenza_ins$$
CREATE TRIGGER trg_padiglioni_coerenza_ins BEFORE INSERT ON padiglioni FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, CHAR_LENGTH(NEW.codice) - 3) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice padiglione incoerente con la sede: deve essere il codice della sede seguito da 3 caratteri';
  END IF;
END$$

DROP TRIGGER IF EXISTS trg_padiglioni_coerenza_upd$$
CREATE TRIGGER trg_padiglioni_coerenza_upd BEFORE UPDATE ON padiglioni FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, CHAR_LENGTH(NEW.codice) - 3) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice padiglione incoerente con la sede: deve essere il codice della sede seguito da 3 caratteri';
  END IF;
END$$

DELIMITER ;

DROP PROCEDURE IF EXISTS aura_0233_pulisci;
DELIMITER $$
CREATE PROCEDURE aura_0233_pulisci()
BEGIN
  IF @aura_0233_provvisorie <> '' THEN
    SET @q = CONCAT('DROP TABLE ', @aura_0233_provvisorie);
    PREPARE s FROM @q; EXECUTE s; DEALLOCATE PREPARE s;
  END IF;
END$$
DELIMITER ;
CALL aura_0233_pulisci();
DROP PROCEDURE aura_0233_pulisci;

-- controllo (atteso: OK, 0 e 0; «-» su un database senza la tabella sedi)
SELECT IF(NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi'), '-',
          IF(@aura_0233_righe = '', 'OK', CONCAT('RIGHE FUORI DAL FORMATO: ', @aura_0233_righe))) AS vincoli_0233,
       (SELECT COUNT(*) FROM information_schema.CHECK_CONSTRAINTS cc
          JOIN information_schema.TABLE_CONSTRAINTS t ON t.CONSTRAINT_SCHEMA = cc.CONSTRAINT_SCHEMA AND t.CONSTRAINT_NAME = cc.CONSTRAINT_NAME
         WHERE cc.CONSTRAINT_SCHEMA = DATABASE() AND t.TABLE_NAME IN ('ambiti', 'sedi', 'padiglioni', 'asset')
           AND INSTR(cc.CHECK_CLAUSE, '[1-6]') > 0) AS vincoli_vecchi,
       (SELECT CONCAT(COUNT(*), COALESCE(CONCAT(': ', GROUP_CONCAT(TRIGGER_NAME)), '')) FROM information_schema.TRIGGERS
         WHERE TRIGGER_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE IN ('sedi', 'padiglioni', 'asset')
           AND REGEXP_LIKE(ACTION_STATEMENT, 'LEFT\\s*\\(\\s*NEW\\.`?(codice|locale)`?\\s*,\\s*[14]\\s*\\)', 'i')) AS trigger_vecchi;
