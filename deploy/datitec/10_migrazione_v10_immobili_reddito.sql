-- =====================================================================================================
-- 10_migrazione_v10_immobili_reddito.sql — Database del patrimonio (MySQL 8.4 su datitec, database nocobase)
-- AURA, 29 novembre 2026 (decisione dell'utente: gli immobili da reddito hanno un campo apposito, non si
-- ricavano da tipo o possesso).
--
--   sedi.da_reddito  TINYINT(1) NULL: 1 = immobile (o terreno) da reddito per l'Azienda (locazione attiva,
--                    affitto di fondi...). Vuoto = non indicato. Lo usa il sottomenu «Immobili da reddito»
--                    di AURA (Patrimonio -> Sedi).
--
-- Prerequisito: database alla v9 (accordi quadro, 09_migrazione_v9.sql del 9/11/2026) o almeno alla v8.
-- Si puo' rilanciare: se la colonna c'e' gia' non fa nulla. Non tocca dati, trigger ne' permessi.
-- Dopo: registrare il campo in NocoBase con registra_aura_v10.py (NocoBase non vede da solo le colonne
-- aggiunte con SQL, D99/D107; «Sincronizza dal database» non si usa piu').
--
-- Esecuzione su datitec (prima la copia del database):
--   sudo docker exec nocobase-mysql-1 sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers nocobase' | gzip > ~/nocobase_prima_v10_$(date +%F).sql.gz
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t nocobase' < ~/10_migrazione_v10_immobili_reddito.sql
-- =====================================================================================================

USE nocobase;
SET NAMES utf8mb4;

DELIMITER $$
DROP PROCEDURE IF EXISTS migrazione_v10$$
CREATE PROCEDURE migrazione_v10()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Manca la tabella sedi: database sbagliato?';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND COLUMN_NAME = 'da_reddito') THEN
    ALTER TABLE sedi
      ADD COLUMN da_reddito TINYINT(1) NULL
        COMMENT 'Immobile o terreno da reddito per l Azienda (locazione attiva, affitto): sottomenu Immobili da reddito di AURA (v10, 29/11/2026)'
        AFTER dismessa;
  END IF;
END$$
DELIMITER ;
CALL migrazione_v10();
DROP PROCEDURE migrazione_v10;

-- Verifica: deve comparire la colonna da_reddito (tinyint, NULL)
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND COLUMN_NAME IN ('dismessa', 'da_reddito');
