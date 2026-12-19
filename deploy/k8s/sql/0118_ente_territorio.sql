-- AURA - Profilo dell'ente: territorio (19/12/2026, versione generale riusabile da qualsiasi ente).
--
-- Valori che prima erano scritti nel codice per il primo ente che ha usato AURA e che ora si
-- impostano in Amministrazione -> Profilo dell'ente:
--   enti.codice_fiscale       codice fiscale dell'ente, predefinito negli import del censimento MEF
--                             e dei contratti ANAC (Archivi -> Popola le banche dati); NULL = da
--                             indicare a ogni import (oppure il primo di PATRIMONIO_CF_ENTE)
--   enti.territorio           nome breve del territorio, etichetta del pulsante della mappa del
--                             Patrimonio che torna alla vista d'insieme (es. «Provincia»); NULL = «Territorio»
--   enti.mappa_riquadro_json  vista d'apertura della mappa [[sud, ovest], [nord, est]] in gradi
--                             decimali; NULL = l'Italia intera
-- Colonne nuove e facoltative: si può rilanciare (ogni colonna si aggiunge solo se manca).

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

CALL aura_aggiungi_colonna('enti', 'codice_fiscale', 'VARCHAR(16) NULL AFTER dichiarazione_accessibilita');
CALL aura_aggiungi_colonna('enti', 'territorio', 'VARCHAR(100) NULL AFTER codice_fiscale');
CALL aura_aggiungi_colonna('enti', 'mappa_riquadro_json', 'JSON NULL AFTER territorio');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: le tre colonne
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti'
  AND COLUMN_NAME IN ('codice_fiscale', 'territorio', 'mappa_riquadro_json');
