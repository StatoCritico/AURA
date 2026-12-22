-- AURA - Modulo RUP (22/12/2026, Contratti -> Nuovi affidamenti).
--
--   proposte_contratto.cpv_rup           codice CPV proposto dal RUP (facoltativo); `cpv` e' quello confermato
--                                        o cambiato dall'ufficio amministrativo
--   proposte_contratto.importo_offerto   importo totale offerto a prezzi unitari (sconto_tipo 'offerta_pu'): lo
--                                        sconto si calcola all'indietro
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

CALL aura_aggiungi_colonna('proposte_contratto', 'cpv_rup', 'VARCHAR(12) NULL AFTER cpv');
CALL aura_aggiungi_colonna('proposte_contratto', 'importo_offerto', 'DECIMAL(14,2) NULL AFTER sconto_percentuale');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: le due colonne
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'proposte_contratto' AND COLUMN_NAME IN ('cpv_rup', 'importo_offerto')
ORDER BY ORDINAL_POSITION;
