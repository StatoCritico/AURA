-- AURA – Esecuzione, cronoprogramma dei lavori (31/12/2026, migrazione 0262; progettazione/aura_esecuzione_cronoprogramma.md).
--
-- esec_cronoprogrammi: versioni del cronoprogramma di un contratto (una sola vigente). esec_attivita: le loro attività, con i legami e le
-- date calcolate. Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS esec_cronoprogrammi (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  numero SMALLINT NOT NULL COMMENT 'Progressivo nel contratto',
  nome VARCHAR(150) NOT NULL,
  tipo VARCHAR(12) NOT NULL DEFAULT 'contrattuale' COMMENT 'progetto, contrattuale, aggiornato',
  stato VARCHAR(12) NOT NULL DEFAULT 'preparazione' COMMENT 'preparazione, vigente, superato',
  inizio DATE NOT NULL COMMENT 'Da qui partono le attività senza legami e senza una data propria',
  data DATE NULL COMMENT 'Data del documento',
  atto VARCHAR(255) NULL,
  giorni_termini INT NOT NULL DEFAULT 0 COMMENT 'Giorni di sospensione e proroga già compresi nelle date',
  documento VARCHAR(500) NULL COMMENT 'File caricato, relativo alla cartella del contratto',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni modifica',
  note TEXT NULL,
  vigente_dal DATETIME NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_cronoprogrammi_contratto_id (contratto_id)
) ENGINE=InnoDB COMMENT='Versioni del cronoprogramma dei lavori. [AURA 0242]';

CREATE TABLE IF NOT EXISTS esec_attivita (
  id CHAR(36) PRIMARY KEY,
  cronoprogramma_id CHAR(36) NOT NULL,
  padre_id CHAR(36) NULL COMMENT 'Gruppo di cui fa parte (esec_attivita.id)',
  ordine INT NOT NULL DEFAULT 0,
  codice VARCHAR(40) NOT NULL,
  nome VARCHAR(500) NOT NULL,
  durata INT NULL COMMENT 'Giorni naturali; vuota: da indicare',
  vincolo DATE NULL COMMENT 'Non prima del; con fissa=1 la data di inizio',
  fissa TINYINT(1) NOT NULL DEFAULT 0,
  cardine TINYINT(1) NOT NULL DEFAULT 0,
  predecessori JSON NULL COMMENT '[{da, tipo FI o II, ritardo in giorni}]',
  importo DECIMAL(16,2) NULL,
  avanzamento DECIMAL(5,2) NOT NULL DEFAULT 0 COMMENT 'Percentuale',
  inizio DATE NULL COMMENT 'Calcolata',
  fine DATE NULL COMMENT 'Calcolata',
  margine INT NULL COMMENT 'Giorni di cui può slittare senza spostare la fine',
  critica TINYINT(1) NOT NULL DEFAULT 0,
  KEY ix_esec_attivita_cronoprogramma_id (cronoprogramma_id)
) ENGINE=InnoDB COMMENT='Attività dei cronoprogrammi. [AURA 0242]';

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_esec_collazione;
DROP PROCEDURE IF EXISTS aura_esec_fk;
DELIMITER $$
CREATE PROCEDURE aura_esec_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_esec_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_esec_collazione('esec_cronoprogrammi');
CALL aura_esec_collazione('esec_attivita');
CALL aura_esec_fk('esec_cronoprogrammi', 'fk_esec_cronoprogrammi_ente', 'ente_id', 'enti');
CALL aura_esec_fk('esec_attivita', 'fk_esec_attivita_cronoprogramma', 'cronoprogramma_id', 'esec_cronoprogrammi');
DROP PROCEDURE aura_esec_collazione;
DROP PROCEDURE aura_esec_fk;

SELECT t.nome AS tabella, IF(x.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
FROM (SELECT 'esec_cronoprogrammi' AS nome UNION ALL SELECT 'esec_attivita') t
LEFT JOIN information_schema.TABLES x ON x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome;
