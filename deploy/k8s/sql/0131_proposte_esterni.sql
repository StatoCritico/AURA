-- AURA - Nuovi affidamenti (21/12/2026): DEC/DL e CSE interni o esterni nel modulo RUP.
--
-- La dichiarazione di assenza di conflitto di interessi cambia se il dichiarante e' un dipendente
-- dell'ente o un professionista esterno (modello unico AURA_DICH_CONFLITTO, pacchetto
-- pacchetto/aura_dichiarazioni). Il RUP indica nel modulo, accanto a DEC/DL e CSE:
--   proposte_contratto.dec_esterno   1 = professionista esterno, 0 = dipendente, NULL = non indicato
--   proposte_contratto.cse_esterno   come sopra, per il CSE (solo lavori)
-- Con il nome indicato la scelta e' obbligatoria per «Invia». Il RUP e' sempre un dipendente.
-- Colonne nuove e facoltative: si puo' rilanciare (ogni colonna si aggiunge solo se manca).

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

CALL aura_aggiungi_colonna('proposte_contratto', 'dec_esterno', 'TINYINT(1) NULL AFTER dec_email');
CALL aura_aggiungi_colonna('proposte_contratto', 'cse_esterno', 'TINYINT(1) NULL AFTER cse_email');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: le due colonne
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'proposte_contratto'
  AND COLUMN_NAME IN ('dec_esterno', 'cse_esterno');
