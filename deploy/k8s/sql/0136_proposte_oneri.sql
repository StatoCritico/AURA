-- AURA - Nuovi affidamenti (22/12/2026): oneri della sicurezza in euro o in percentuale, esclusi o compresi
-- nell'importo a base d'asta.
--   proposte_contratto.oneri_sicurezza_tipo         euro | percentuale (NULL = modulo di prima: euro)
--   proposte_contratto.oneri_sicurezza_percentuale  % dell'importo ribassabile (senza oneri)
--   proposte_contratto.oneri_inclusi                1 = l'importo a base d'asta comprende gli oneri; 0 o NULL = esclusi
-- `oneri_sicurezza` resta il valore in euro (calcolato quando il tipo e' percentuale).
-- Colonne nuove e facoltative: i moduli esistenti non cambiano; si puo' rilanciare.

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

CALL aura_aggiungi_colonna('proposte_contratto', 'oneri_sicurezza_tipo', 'VARCHAR(12) NULL AFTER oneri_sicurezza');
CALL aura_aggiungi_colonna('proposte_contratto', 'oneri_sicurezza_percentuale', 'DECIMAL(7,4) NULL AFTER oneri_sicurezza_tipo');
CALL aura_aggiungi_colonna('proposte_contratto', 'oneri_inclusi', 'TINYINT(1) NULL AFTER oneri_sicurezza_percentuale');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: le tre colonne
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'proposte_contratto'
  AND COLUMN_NAME IN ('oneri_sicurezza_tipo', 'oneri_sicurezza_percentuale', 'oneri_inclusi')
ORDER BY ORDINAL_POSITION;
