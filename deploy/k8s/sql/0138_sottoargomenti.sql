-- AURA - Sottoargomenti dell'assistente specialistico (22/12/2026, Assistente).
--
--   spec_argomenti.sottoargomenti   elenco dei sottoargomenti dell'argomento, dal pacchetto
--                                   (specialistica/argomenti.yaml): codice, nome, parole che li
--                                   riconoscono, norme di base sempre usate. NULL: l'argomento non ha
--                                   sottoargomenti e nell'Assistente il menu non c'e'.
-- Colonna nuova e facoltativa, si riempie importando gli elenchi aggiornati. Si puo' rilanciare.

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

CALL aura_aggiungi_colonna('spec_argomenti', 'sottoargomenti', 'JSON NULL AFTER sorveglianza');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: la colonna
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'spec_argomenti' AND COLUMN_NAME = 'sottoargomenti';
