-- AURA - Assistenti al RUP dei contratti - 19/12/2026
-- (progettazione/aura_rup.md, «Assistenti al RUP – 19/12/2026»; regole in common/contratti/assistenti.py).
--
-- Decisione dell'utente del 19/12/2026: «ogni RUP può associare a ciascuno dei suoi contratti un
-- assistente al RUP, che assume gli stessi poteri»; l'assistente si sceglie dall'elenco dei RUP (tabella
-- rup). Associano il RUP del contratto e l'amministratore (00:10 del 19/12/2026), dalla scheda
-- Contratti → Assistenti. Un solo assistente per contratto.
--
--   1. contratti.assistente_rup_email   VARCHAR(255) NULL: e-mail dell'assistente (come rup.email);
--   2. contratti.assistente_rup_conferma VARCHAR(255) NULL: e-mail del RUP del contratto quando
--      l'assistente è stato associato o confermato (se il RUP cambia, l'associazione è da confermare);
--   3. indice ix_contratti_assistente_rup (assistente_rup_email).
-- Le due colonne prendono set di caratteri e collazione della colonna rup_email (letti da
-- information_schema: le tabelle ex NocoBase sono utf8mb4_unicode_ci, il database utf8mb4_0900_ai_ci),
-- così i confronti con rup_email e con la tabella rup non danno ERROR 1267.
-- Nessun trigger, nessun vincolo verso la tabella rup (i controlli li fa AURA: RUP attivo, diverso dal RUP
-- del contratto); lo storico (trg_contratti_storico_upd) non cambia: le associazioni vanno nell'audit di AURA.
--
-- Senza la tabella contratti (installazione senza i dati dell'ufficio tecnico, CI) non fa nulla.
-- Si può rilanciare. Esecuzione su datitec (vedi deploy/datitec/aggiornamenti):
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0116_assistenti_rup.sql
SET NAMES utf8mb4;

DROP PROCEDURE IF EXISTS aura_0116_assistenti;
DELIMITER $$
CREATE PROCEDURE aura_0116_assistenti()
BEGIN
  DECLARE v_charset VARCHAR(64) DEFAULT NULL;
  DECLARE v_collazione VARCHAR(64) DEFAULT NULL;

  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') THEN
    -- set di caratteri e collazione della colonna rup_email (altrimenti quelli della tabella)
    SELECT CHARACTER_SET_NAME, COLLATION_NAME INTO v_charset, v_collazione
      FROM information_schema.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'rup_email'
     LIMIT 1;
    IF v_collazione IS NULL THEN
      SELECT c.CHARACTER_SET_NAME, t.TABLE_COLLATION INTO v_charset, v_collazione
        FROM information_schema.TABLES t
        JOIN information_schema.COLLATIONS c ON c.COLLATION_NAME = t.TABLE_COLLATION
       WHERE t.TABLE_SCHEMA = DATABASE() AND t.TABLE_NAME = 'contratti';
    END IF;

    -- 1. e-mail dell'assistente
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
                    AND COLUMN_NAME = 'assistente_rup_email') THEN
      SET @aura_0116_sql = CONCAT('ALTER TABLE contratti ADD COLUMN assistente_rup_email VARCHAR(255) CHARACTER SET ', v_charset,
        ' COLLATE ', v_collazione, ' NULL COMMENT ''Assistente al RUP: e-mail dalla tabella rup, stessi poteri del RUP sul contratto; ',
        'la scrivono solo il RUP del contratto e l amministratore da AURA (0116)''',
        IF(EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
                    AND COLUMN_NAME = 'rup_email'), ' AFTER rup_email', ''));
      PREPARE istruzione FROM @aura_0116_sql;
      EXECUTE istruzione;
      DEALLOCATE PREPARE istruzione;
    END IF;

    -- 2. RUP che ha associato o confermato l'assistente
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
                    AND COLUMN_NAME = 'assistente_rup_conferma') THEN
      SET @aura_0116_sql = CONCAT('ALTER TABLE contratti ADD COLUMN assistente_rup_conferma VARCHAR(255) CHARACTER SET ', v_charset,
        ' COLLATE ', v_collazione, ' NULL COMMENT ''E-mail del RUP del contratto quando l assistente e stato associato o ',
        'confermato: se il RUP cambia, l associazione e da confermare (0116)'' AFTER assistente_rup_email');
      PREPARE istruzione FROM @aura_0116_sql;
      EXECUTE istruzione;
      DEALLOCATE PREPARE istruzione;
    END IF;

    -- 3. indice per «i contratti di cui sono assistente»
    IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
                    AND INDEX_NAME = 'ix_contratti_assistente_rup') THEN
      ALTER TABLE contratti ADD INDEX ix_contratti_assistente_rup (assistente_rup_email);
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_0116_assistenti();
DROP PROCEDURE aura_0116_assistenti;

-- 4. controlli (attesi con la tabella contratti: tre righe «OK»; senza: «-»)
SELECT IF(COUNT(*) = 1, 'OK', 'nessuna tabella contratti: nulla da fare') AS database_0116
  FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti';
SELECT c.COLUMN_NAME AS colonna,
       IF(c.COLUMN_NAME IS NULL, 'MANCA', 'OK') AS esito,
       c.COLLATION_NAME AS collazione,
       IF(c.COLLATION_NAME = r.COLLATION_NAME, 'OK stessa di rup_email', 'MANCA: collazione diversa da rup_email') AS collazione_esito
  FROM information_schema.COLUMNS c
  LEFT JOIN information_schema.COLUMNS r
         ON r.TABLE_SCHEMA = c.TABLE_SCHEMA AND r.TABLE_NAME = 'contratti' AND r.COLUMN_NAME = 'rup_email'
 WHERE c.TABLE_SCHEMA = DATABASE() AND c.TABLE_NAME = 'contratti'
   AND c.COLUMN_NAME IN ('assistente_rup_email', 'assistente_rup_conferma')
 ORDER BY c.ORDINAL_POSITION;
SELECT IF(COUNT(*) = 2, 'OK', IF((SELECT COUNT(*) FROM information_schema.TABLES
                                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') = 0, '-', 'MANCA')) AS colonne_assistente
  FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
   AND COLUMN_NAME IN ('assistente_rup_email', 'assistente_rup_conferma');
SELECT IF(COUNT(*) >= 1, 'OK', IF((SELECT COUNT(*) FROM information_schema.TABLES
                                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') = 0, '-', 'MANCA')) AS indice_assistente
  FROM information_schema.STATISTICS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND INDEX_NAME = 'ix_contratti_assistente_rup';
