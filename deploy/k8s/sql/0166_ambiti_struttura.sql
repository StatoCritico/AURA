-- AURA - Patrimonio, Ambiti (23/12/2026): unita' operativa di riferimento di ogni ambito territoriale.
--   ambiti.struttura_id  una delle Strutture organizzative (Amministrazione); facoltativa. Si compila in Patrimonio -> Ambiti.
-- La colonna prende il tipo e la collazione di strutture.id (i due possono avere collazioni diverse). Si puo' rilanciare.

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

DROP PROCEDURE IF EXISTS aura_ambiti_struttura;
DELIMITER $$
CREATE PROCEDURE aura_ambiti_struttura()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ambiti' AND COLUMN_NAME = 'struttura_id') THEN
    SET @aura_sql = (SELECT CONCAT('ALTER TABLE ambiti ADD COLUMN struttura_id ', COLUMN_TYPE, ' CHARACTER SET ', CHARACTER_SET_NAME,
                                   ' COLLATE ', COLLATION_NAME, ' NULL COMMENT ''U.O. di riferimento dell''''ambito (strutture.id)'' AFTER percorso_manutenzione')
                     FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'strutture' AND COLUMN_NAME = 'id');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ambiti' AND CONSTRAINT_NAME = 'fk_ambiti_struttura') THEN
    ALTER TABLE ambiti ADD CONSTRAINT fk_ambiti_struttura FOREIGN KEY (struttura_id) REFERENCES strutture (id) ON DELETE SET NULL;
  END IF;
END$$
DELIMITER ;
CALL aura_ambiti_struttura();
DROP PROCEDURE aura_ambiti_struttura;

-- Verifica: la colonna e il vincolo
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ambiti' AND COLUMN_NAME = 'struttura_id';
