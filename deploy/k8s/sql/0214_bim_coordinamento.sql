-- AURA - BIM -> Verifica progetto: coordinamento delle interferenze (25/12/2026, progettazione/aura_bim_2.md).
--   bim_gruppi          gruppi di elementi salvati: modelli (non versioni) e filtri come quelli di Esplora
--   bim_matrici         matrici: le coppie di gruppi da controllare, con tipo, tolleranza e distanza
--   bim_matrici_prove   quale verifica e' stata fatta per quale coppia di una matrice
--   bim_ricontrolli     verifiche di tipo «ricontrollo»: riprovano solo le interferenze di una segnalazione o di un esito
--   ix_bim_esiti_stato_segnalazione   dalla segnalazione ai suoi esiti (una segnalazione puo' averne molti)
-- Dopo la 0210. Collazione: quella della colonna enti.id, come nella 0210. Si puo' rilanciare.

-- Se AURA tiene occupata una tabella ci si ferma dopo un minuto con «Lock wait timeout» (e non si blocca AURA): rilanciare il file.
SET SESSION lock_wait_timeout = 60;

-- Sicurezza: va eseguito sul database di AURA, mai sul database `nocobase`.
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

CREATE TABLE IF NOT EXISTS bim_gruppi (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NULL,
    titolo            VARCHAR(255) NOT NULL,
    dati              JSON NOT NULL,                    -- {modelli, filtri, modo}
    condivisa         TINYINT(1) NOT NULL DEFAULT 0,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_bim_gruppi_sede (ente_id, sede_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_matrici (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NULL,
    titolo            VARCHAR(255) NOT NULL,
    dati              JSON NOT NULL,                    -- {tipo, tolleranza_mm, distanza_mm, coppie}
    condivisa         TINYINT(1) NOT NULL DEFAULT 0,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_bim_matrici_sede (ente_id, sede_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_matrici_prove (
    verifica_id       CHAR(36) PRIMARY KEY,
    matrice_id        CHAR(36) NOT NULL,
    coppia            VARCHAR(36) NOT NULL,             -- id della coppia in bim_matrici.dati
    origine           VARCHAR(20) NOT NULL DEFAULT 'utente',   -- utente, automazione...
    creato_il         DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),   -- due nello stesso secondo restano in ordine
    KEY ix_bim_matrici_prove (matrice_id, coppia, creato_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ricontrolli (
    verifica_id       CHAR(36) PRIMARY KEY,
    segnalazione_id   CHAR(36) NULL,
    da_verifica_id    CHAR(36) NULL,
    creato_il         DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),   -- due nello stesso secondo restano in ordine
    KEY ix_bim_ricontrolli_segnalazione (segnalazione_id, creato_il)
) ENGINE=InnoDB;

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_bim2a_collazione;
DROP PROCEDURE IF EXISTS aura_bim2a_fk;
DELIMITER $$
CREATE PROCEDURE aura_bim2a_collazione(IN tabella VARCHAR(64))
BEGIN
  DECLARE voluta VARCHAR(64);
  DECLARE attuale VARCHAR(64);
  SELECT COLLATION_NAME INTO voluta FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT TABLE_COLLATION INTO attuale FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella;
  IF voluta <> attuale THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(voluta, '_', 1), ' COLLATE ', voluta);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
CREATE PROCEDURE aura_bim2a_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_bim2a_collazione('bim_gruppi');
CALL aura_bim2a_collazione('bim_matrici');
CALL aura_bim2a_collazione('bim_matrici_prove');
CALL aura_bim2a_collazione('bim_ricontrolli');
CALL aura_bim2a_fk('bim_gruppi', 'fk_bim_gruppi_ente', 'ente_id', 'enti');
CALL aura_bim2a_fk('bim_matrici', 'fk_bim_matrici_ente', 'ente_id', 'enti');
CALL aura_bim2a_fk('bim_matrici_prove', 'fk_bim_matrici_prove_verifica', 'verifica_id', 'bim_verifiche');
CALL aura_bim2a_fk('bim_matrici_prove', 'fk_bim_matrici_prove_matrice', 'matrice_id', 'bim_matrici');
CALL aura_bim2a_fk('bim_ricontrolli', 'fk_bim_ricontrolli_verifica', 'verifica_id', 'bim_verifiche');
CALL aura_bim2a_fk('bim_ricontrolli', 'fk_bim_ricontrolli_segnalazione', 'segnalazione_id', 'bim_segnalazioni');
DROP PROCEDURE aura_bim2a_collazione;
DROP PROCEDURE aura_bim2a_fk;

DROP PROCEDURE IF EXISTS aura_bim2a_indice;
DELIMITER $$
CREATE PROCEDURE aura_bim2a_indice()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'bim_esiti_stato' AND INDEX_NAME = 'ix_bim_esiti_stato_segnalazione') THEN
    ALTER TABLE bim_esiti_stato ADD KEY ix_bim_esiti_stato_segnalazione (segnalazione_id);
  END IF;
END$$
DELIMITER ;
CALL aura_bim2a_indice();
DROP PROCEDURE aura_bim2a_indice;

-- Controlli finali: tutte «OK»
SELECT t.nome AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_gruppi' AS nome UNION ALL SELECT 'bim_matrici' UNION ALL SELECT 'bim_matrici_prove' UNION ALL SELECT 'bim_ricontrolli') t
UNION ALL
SELECT 'chiavi esterne', IF(COUNT(*) = 6, 'OK', 'MANCA') FROM information_schema.TABLE_CONSTRAINTS
 WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_TYPE = 'FOREIGN KEY'
   AND TABLE_NAME IN ('bim_gruppi', 'bim_matrici', 'bim_matrici_prove', 'bim_ricontrolli')
UNION ALL
SELECT 'ix_bim_esiti_stato_segnalazione', IF(COUNT(*) > 0, 'OK', 'MANCA') FROM information_schema.STATISTICS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_esiti_stato' AND INDEX_NAME = 'ix_bim_esiti_stato_segnalazione';
