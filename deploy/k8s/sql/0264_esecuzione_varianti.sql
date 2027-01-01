-- AURA - Procedimento -> Esecuzione -> Varianti (31/12/2026, progettazione/aura_esecuzione_varianti_fascicolo.md)
--
-- esec_varianti   registro delle modifiche del contratto. Computi, quadro economico, nuovi prezzi e atti restano nelle loro tabelle:
--                 qui c'e' solo il riferimento, senza chiave esterna (come contab_bozze). Tabella nuova e vuota: si puo' rilanciare.
--
-- Se AURA tiene occupata una tabella ci si ferma dopo un minuto con «Lock wait timeout» (e non si blocca AURA): rilanciare il file.
SET NAMES utf8mb4;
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

CREATE TABLE IF NOT EXISTS esec_varianti (
    id                  CHAR(36) PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    contratto_id        BIGINT NOT NULL,                       -- contratti.id
    numero              SMALLINT NOT NULL,                     -- unico fra le modifiche non eliminate (controllo nell'API)
    tipo                VARCHAR(20) NOT NULL,                  -- common/esecuzione/varianti.py, TIPI
    titolo              VARCHAR(255) NOT NULL,
    motivo              TEXT NULL,
    stato               VARCHAR(15) NOT NULL DEFAULT 'istruttoria',  -- istruttoria, approvata, respinta, sottoscritta
    in_piu              DECIMAL(16,2) NULL,                    -- netti, IVA esclusa
    in_meno             DECIMAL(16,2) NULL,                    -- positivo
    ribasso             DECIMAL(9,5) NULL,                     -- dal raffronto agli importi netti
    giorni              SMALLINT NULL,                         -- sul termine: AURA non lo cambia da sola
    prevista_in_gara    TINYINT(1) NULL,
    errore_progetto     TINYINT(1) NOT NULL DEFAULT 0,
    data_proposta       DATE NULL,
    data_approvazione   DATE NULL,
    data_sottoscrizione DATE NULL,
    data_pubblicazione  DATE NULL,
    data_anac           DATE NULL,
    data_anac_documenti DATE NULL,
    prima_tipo          VARCHAR(10) NULL,                      -- file (contab_file) o bozza (contab_bozze)
    prima_id            CHAR(36) NULL,
    dopo_tipo           VARCHAR(10) NULL,
    dopo_id             CHAR(36) NULL,
    quadro_id           CHAR(36) NULL,                         -- quadri_economici.id
    atti                JSON NULL,
    nuovi_prezzi        JSON NULL,                             -- voci di prezzari_voci con l'analisi
    note                TEXT NULL,
    versione            INT NOT NULL DEFAULT 1,                -- cresce a ogni salvataggio
    creato_da           VARCHAR(150) NULL,
    modificato_da       VARCHAR(150) NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il        DATETIME NULL,
    KEY ix_esec_varianti_contratto (ente_id, contratto_id)
) ENGINE=InnoDB COMMENT='Modifiche del contratto. [AURA 0244]';

-- Collazione della colonna enti.id e chiave esterna, senza le quali il collegamento non si crea
DROP PROCEDURE IF EXISTS aura_0264_chiavi;
DELIMITER $$
CREATE PROCEDURE aura_0264_chiavi(IN p_tabella VARCHAR(64))
BEGIN
  DECLARE v_coll VARCHAR(64);
  DECLARE v_adesso VARCHAR(64);
  SELECT COLLATION_NAME INTO v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT COLLATION_NAME INTO v_adesso FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = p_tabella AND COLUMN_NAME = 'ente_id';
  IF v_coll IS NOT NULL AND v_coll <> v_adesso THEN
    SET @s = CONCAT('ALTER TABLE `', p_tabella, '` CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(v_coll, '_', 1), ' COLLATE ', v_coll);
    PREPARE p FROM @s; EXECUTE p; DEALLOCATE PREPARE p;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = p_tabella AND CONSTRAINT_NAME = CONCAT('fk_', p_tabella, '_ente')) THEN
    SET @s = CONCAT('ALTER TABLE `', p_tabella, '` ADD CONSTRAINT `fk_', p_tabella, '_ente` FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE');
    PREPARE p FROM @s; EXECUTE p; DEALLOCATE PREPARE p;
  END IF;
END$$
DELIMITER ;
CALL aura_0264_chiavi('esec_varianti');
DROP PROCEDURE aura_0264_chiavi;

-- Controllo finale: tutte «OK»
SELECT 'esec_varianti' AS controllo, IF(COUNT(*) = 34 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_esec_varianti_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'esec_varianti';
