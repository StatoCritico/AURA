-- AURA - Procedimento -> Fascicolo dell'opera (31/12/2026, progettazione/aura_esecuzione_varianti_fascicolo.md)
--
-- fascicolo_attesi      documenti attesi per fase: solo le righe cambiate o aggiunte dall'ente. Quelle di partenza stanno in
--                       common/procedimento/fascicolo_opera.yaml.
-- fascicolo_scelte      per contratto e documento atteso: file abbinati a mano, «non necessario» con il motivo.
-- fascicolo_pacchetti   registro dei pacchetti zip preparati: chi, quando, che cosa, impronta. Il file non si conserva.
-- Tabelle nuove e vuote: si puo' rilanciare.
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

CREATE TABLE IF NOT EXISTS fascicolo_attesi (
    id             BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    codice         VARCHAR(40) NOT NULL,
    fase           CHAR(2) NOT NULL,
    nome           VARCHAR(200) NOT NULL,
    parole         VARCHAR(500) NULL,                -- gruppi separati da «;», parole di un gruppo tutte presenti nel nome del file
    natura         VARCHAR(10) NOT NULL DEFAULT 'tutti',     -- tutti, lavori, altri
    obbligo        VARCHAR(12) NOT NULL DEFAULT 'regola',    -- regola (della fase), sempre, casi
    attivo         TINYINT(1) NOT NULL DEFAULT 1,
    modificato_da  VARCHAR(150) NULL,
    updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_fascicolo_attesi (ente_id, codice)
) ENGINE=InnoDB COMMENT='Documenti attesi per fase, scelte dell''ente. [AURA 0245]';

CREATE TABLE IF NOT EXISTS fascicolo_scelte (
    id             BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    contratto_id   BIGINT NOT NULL,
    atteso         VARCHAR(40) NOT NULL,             -- codice del documento atteso
    non_necessario TINYINT(1) NOT NULL DEFAULT 0,
    motivo         VARCHAR(1000) NULL,
    abbinati       JSON NULL,                        -- percorsi nella cartella del contratto
    versione       INT NOT NULL DEFAULT 1,
    modificato_da  VARCHAR(150) NULL,
    updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_fascicolo_scelte (ente_id, contratto_id, atteso)
) ENGINE=InnoDB COMMENT='Abbinamenti e documenti non necessari. [AURA 0245]';

CREATE TABLE IF NOT EXISTS fascicolo_pacchetti (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    contratto_id   BIGINT NOT NULL,
    destinatario   VARCHAR(20) NOT NULL,             -- collaudatore, enti, archivio, altro
    descrizione    VARCHAR(255) NULL,
    nome_file      VARCHAR(255) NOT NULL,
    fasi           JSON NULL,
    contenuto      JSON NULL,                        -- [{percorso, nome, sha256, byte}] dei file messi nello zip
    documenti      INT NOT NULL DEFAULT 0,
    mancanti       INT NOT NULL DEFAULT 0,           -- documenti attesi che mancavano quando si e' preparato
    dimensione     BIGINT NOT NULL,
    sha256         CHAR(64) NOT NULL,
    creato_da      VARCHAR(150) NULL,
    creato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_fascicolo_pacchetti_contratto (ente_id, contratto_id)
) ENGINE=InnoDB COMMENT='Registro dei pacchetti del fascicolo. [AURA 0245]';

-- Collazione della colonna enti.id e chiave esterna, senza le quali il collegamento non si crea
DROP PROCEDURE IF EXISTS aura_0265_chiavi;
DELIMITER $$
CREATE PROCEDURE aura_0265_chiavi(IN p_tabella VARCHAR(64))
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
CALL aura_0265_chiavi('fascicolo_attesi');
CALL aura_0265_chiavi('fascicolo_scelte');
CALL aura_0265_chiavi('fascicolo_pacchetti');
DROP PROCEDURE aura_0265_chiavi;

-- Controllo finale: tutte «OK»
SELECT 'fascicolo_attesi' AS controllo, IF(COUNT(*) = 11 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_fascicolo_attesi_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fascicolo_attesi'
UNION ALL SELECT 'fascicolo_scelte' AS controllo, IF(COUNT(*) = 10 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_fascicolo_scelte_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fascicolo_scelte'
UNION ALL SELECT 'fascicolo_pacchetti' AS controllo, IF(COUNT(*) = 14 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_fascicolo_pacchetti_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fascicolo_pacchetti';
