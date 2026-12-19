-- AURA - Contratti: struttura della v9 dell'archivio (accordi quadro e contratti applicativi, D108 del 9/11/2026)
-- nel database di AURA. La v9 del piano di sviluppo (09_migrazione_v9.sql) era scritta per il database
-- «nocobase» e in produzione non era mai stata eseguita (18/12/2026: codice di 6 caratteri, formato senza AQ).
-- Dal 18/12/2026 (decisione dell'utente, D114) le tabelle dei dati sono di AURA: la v9 entra qui.
--
-- Cosa fa (solo se c'è la tabella contratti; senza, come nella CI, non fa nulla):
--  1. contratti.codice da 6 a 10 caratteri (AQNN e AQNNCANN), con la stessa collazione di prima;
--  2. formato del codice con AQNN e AQNNCANN (la 0109 lo amplia poi con GSNN e AAGNN);
--  3. colonna esecutrice_id (consorziata esecutrice indicata dal consorzio, su AQ e CA), con indice e
--     collegamento agli operatori.
-- I trigger del codice (trg_contratti_codice_ins/upd) li sostituisce la 0109, che contiene già le regole
-- della v9; il trigger dello storico resta quello di prima (il cambio della consorziata non vi compare).
-- Si può rilanciare: le modifiche già fatte non si ripetono.

DELIMITER $$
DROP PROCEDURE IF EXISTS aura_0107$$
CREATE PROCEDURE aura_0107()
BEGIN
  DECLARE v_coll VARCHAR(64);
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') THEN
    IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tipi_contratto')
       AND (NOT EXISTS (SELECT 1 FROM tipi_contratto WHERE sigla = 'AQ') OR NOT EXISTS (SELECT 1 FROM tipi_contratto WHERE sigla = 'CA')) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Mancano i tipi di contratto AQ e CA nella tabella tipi_contratto';
    END IF;

    -- 1. codice fino a 10 caratteri (stessa collazione della colonna)
    IF (SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'codice') < 10 THEN
      SELECT COLLATION_NAME INTO v_coll FROM information_schema.COLUMNS
       WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'codice';
      SET @aura_0107_sql = CONCAT('ALTER TABLE contratti MODIFY codice VARCHAR(10) CHARACTER SET utf8mb4 COLLATE ', v_coll,
        ' NULL COMMENT ''AAXNN: anno, categoria, progressivo assegnato dal trigger; utenze AAU + MT, BT, GN, GC o AA, scritto a mano;',
        ' accordo quadro AQNN e contratto applicativo AQNNCANN (D108), global service GSNN e gare AAGNN (0109), assegnati dal trigger.',
        ' Non si cambia''');
      PREPARE istruzione FROM @aura_0107_sql;
      EXECUTE istruzione;
      DEALLOCATE PREPARE istruzione;
    END IF;

    -- 2. formato con AQ (solo se il vincolo non conosce già gli AQ: la 0109 lo amplia ancora)
    IF NOT EXISTS (SELECT 1 FROM information_schema.CHECK_CONSTRAINTS
                    WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato'
                      AND CHECK_CLAUSE LIKE '%AQ%') THEN
      IF EXISTS (SELECT 1 FROM information_schema.CHECK_CONSTRAINTS
                  WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato') THEN
        ALTER TABLE contratti DROP CHECK ck_contratti_codice_formato;
      END IF;
      ALTER TABLE contratti ADD CONSTRAINT ck_contratti_codice_formato
        CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^([0-9]{2}([FLISEPORA][0-9]{2,3}|U(MT|BT|GN|GC|AA))|AQ[0-9]{2}(CA[0-9]{2})?)$', 'c'));
    END IF;

    -- 3. consorziata esecutrice
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'esecutrice_id') THEN
      ALTER TABLE contratti
        ADD COLUMN esecutrice_id BIGINT UNSIGNED NULL COMMENT 'Consorziata esecutrice indicata dal consorzio aggiudicatario (D108): operatore economico; su AQ e CA',
        ADD KEY ix_contratti_esecutrice_id (esecutrice_id);
      IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'operatori') THEN
        ALTER TABLE contratti ADD CONSTRAINT fk_contratti_esecutrice_id FOREIGN KEY (esecutrice_id) REFERENCES operatori (id);
      END IF;
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_0107();
DROP PROCEDURE aura_0107;

-- controlli (attesi: 10, OK, OK; senza la tabella contratti, come nella CI: nessuna lunghezza e MANCA, va bene)
SELECT CHARACTER_MAXIMUM_LENGTH AS lunghezza_codice, COLLATION_NAME AS collazione FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'codice';
SELECT IF(COUNT(*) = 1, 'OK', 'MANCA') AS formato_codice_con_AQ FROM information_schema.CHECK_CONSTRAINTS
 WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato' AND CHECK_CLAUSE LIKE '%AQ%'
   AND EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti');
SELECT IF(COUNT(*) = 1, 'OK', 'MANCA') AS colonna_esecutrice_id FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'esecutrice_id'
   AND EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti');
