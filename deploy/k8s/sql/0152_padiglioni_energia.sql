-- AURA - Energia (23/12/2026): padiglioni autonomi dal punto di vista energetico, con APE, diagnosi e contatori propri.
--   padiglioni.energia_autonoma                         il padiglione si valuta da solo nella copertura di APE e diagnosi
--   padiglioni.superficie_interna_mq, superficie_lorda_mq  per le soglie dell'obbligo
--   energia_interventi.padiglione_id                    padiglione dell'intervento (APE, diagnosi, contatori e impianti
--                                                       hanno gia' la colonna: 0141-0143)
-- Colonne nuove e facoltative. Si puo' rilanciare.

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

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

CALL aura_aggiungi_colonna('padiglioni', 'energia_autonoma', 'TINYINT(1) NULL COMMENT ''APE, diagnosi e contatori propri''');
CALL aura_aggiungi_colonna('padiglioni', 'superficie_interna_mq', 'DECIMAL(10,2) NULL');
CALL aura_aggiungi_colonna('padiglioni', 'superficie_lorda_mq', 'DECIMAL(10,2) NULL');
CALL aura_aggiungi_colonna('energia_interventi', 'padiglione_id', 'BIGINT UNSIGNED NULL COMMENT ''Facoltativo'' AFTER sede_id');
DROP PROCEDURE aura_aggiungi_colonna;

DROP PROCEDURE IF EXISTS aura_0152;
DELIMITER $$
CREATE PROCEDURE aura_0152()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'energia_interventi' AND CONSTRAINT_NAME = 'fk_energia_interventi_padiglione') THEN
    ALTER TABLE energia_interventi ADD CONSTRAINT fk_energia_interventi_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id);
  END IF;
END$$
DELIMITER ;
CALL aura_0152();
DROP PROCEDURE aura_0152;

-- Controlli finali: tutte «OK»
SELECT 'padiglioni.energia_autonoma' AS controllo, IF(COUNT(*) = 1, 'OK', 'MANCA') AS esito FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni' AND COLUMN_NAME = 'energia_autonoma'
UNION ALL
SELECT 'padiglioni: superfici', IF(COUNT(*) = 2, 'OK', 'MANCA') FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni' AND COLUMN_NAME IN ('superficie_interna_mq', 'superficie_lorda_mq')
UNION ALL
SELECT 'energia_interventi.padiglione_id', IF(COUNT(*) = 1, 'OK', 'MANCA') FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_interventi' AND COLUMN_NAME = 'padiglione_id';
