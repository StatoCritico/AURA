-- AURA - Voce BIM, lenti (25/12/2026, progettazione/aura_bim_2.md, common/bim/lenti.py): regole ordinate che danno un
-- colore agli elementi dei modelli, con l'aspetto di tutti gli altri. Personali o condivise, dell'ente o di una sede.
-- Le lenti pronte (dati mancanti, disciplina, piano, IDS, interferenze, fase) non stanno qui: le calcola il visualizzatore.
--
-- sede_id e' l'id della tabella dei dati, SENZA chiave esterna (puo' stare in un altro database). Collazione: quella
-- della colonna enti.id (vedi 0210). Si puo' rilanciare. Controllo finale: «OK» o «MANCA».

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

CREATE TABLE IF NOT EXISTS bim_lenti (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NULL,                      -- NULL = vale per tutto l'ente
    titolo            VARCHAR(255) NOT NULL,
    descrizione       VARCHAR(2000) NULL,
    dati              JSON NOT NULL,                    -- {formato, regole: [...], altri: {colore, opacita}}
    condivisa         BOOLEAN NOT NULL DEFAULT FALSE,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NOT NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NULL,
    KEY ix_bim_lenti (ente_id, sede_id)
) ENGINE=InnoDB;

-- Collazione di enti.id e chiave esterna (solo se mancano)
DROP PROCEDURE IF EXISTS aura_bim_collazione;
DROP PROCEDURE IF EXISTS aura_bim_fk;
DELIMITER $$
CREATE PROCEDURE aura_bim_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_bim_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_collazione('bim_lenti');
CALL aura_bim_fk('bim_lenti', 'fk_bim_lenti_ente', 'ente_id', 'enti');
DROP PROCEDURE aura_bim_collazione;
DROP PROCEDURE aura_bim_fk;

-- Controllo finale: «OK»
SELECT 'bim_lenti' AS tabella,
       IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_lenti') = 12
          AND EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                      WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_bim_lenti_ente'), 'OK', 'MANCA') AS esito;
