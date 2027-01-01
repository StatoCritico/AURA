-- AURA – Procedimento → Esecuzione, verbali e ordini (31/12/2026, migrazione 0260; progettazione/aura_esecuzione.md).
--
-- esec_verbali: consegna, sospensione, ripresa, proroga, ordini di servizio, ultimazione, constatazioni e altri verbali di un contratto.
-- esec_verbali_testi: testi di partenza cambiati dall'ente. Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS esec_verbali (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id; vuoto: tutto il contratto',
  tipo VARCHAR(20) NOT NULL COMMENT 'consegna, sospensione, ripresa, proroga, ordine_servizio, ultimazione, constatazione, altro',
  modalita VARCHAR(20) NULL COMMENT 'consegna: totale, parziale, urgenza; sospensione: totale, parziale',
  numero INT NOT NULL COMMENT 'Progressivo per contratto e tipo',
  chiave_numero VARCHAR(60) NULL COMMENT 'contratto:tipo:numero, vuota se la bozza è eliminata: il numero non si ripete',
  data DATE NOT NULL,
  oggetto VARCHAR(500) NOT NULL,
  testo TEXT NULL,
  motivo TEXT NULL COMMENT 'Motivo della sospensione, della proroga o dell''ordine',
  riferimento VARCHAR(300) NULL COMMENT 'Norma, atto o protocollo richiamato',
  giorni INT NULL COMMENT 'Proroga: giorni concessi. Consegna di un ordine di lavoro: durata. Ripresa di una sospensione parziale: giorni che spostano il termine',
  nuovo_termine DATE NULL COMMENT 'Termine scritto nel verbale: AURA lo confronta con il suo conto',
  sospensione_id CHAR(36) NULL COMMENT 'Ripresa: la sospensione che chiude',
  firmatari JSON NULL,
  fase VARCHAR(2) NOT NULL COMMENT 'Fase del contratto in cui sta il file',
  stato VARCHAR(12) NOT NULL DEFAULT 'bozza' COMMENT 'bozza, registrato, annullato',
  registrato_da VARCHAR(100) NULL,
  registrato_il DATETIME NULL,
  motivo_annullamento VARCHAR(1000) NULL,
  annullato_da VARCHAR(100) NULL,
  annullato_il DATETIME NULL,
  firmato_percorso VARCHAR(500) NULL COMMENT 'File firmato, relativo alla cartella del contratto',
  firmato_sha256 CHAR(64) NULL,
  firme JSON NULL COMMENT 'Firme digitali lette nel file',
  documento_percorso VARCHAR(500) NULL COMMENT 'Documento compilato da AURA, relativo alla cartella del contratto',
  giornale_id CHAR(36) NULL COMMENT 'bim_giornale.id: pagina dello stesso giorno',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni modifica',
  creato_da VARCHAR(100) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  UNIQUE KEY uq_esec_verbali_numero (ente_id, chiave_numero),
  KEY ix_esec_verbali_contratto (ente_id, contratto_id, data)
) ENGINE=InnoDB COMMENT='Verbali e ordini di servizio. [AURA 0240]';

CREATE TABLE IF NOT EXISTS esec_verbali_testi (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  chiave VARCHAR(41) NOT NULL COMMENT 'tipo o tipo.modalita',
  testo TEXT NOT NULL,
  modificato_da VARCHAR(100) NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_esec_verbali_testi (ente_id, chiave)
) ENGINE=InnoDB COMMENT='Testi di partenza dei verbali scelti dall''ente. [AURA 0240]';

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_verbali_collazione;
DROP PROCEDURE IF EXISTS aura_verbali_fk;
DELIMITER $$
CREATE PROCEDURE aura_verbali_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_verbali_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_verbali_collazione('esec_verbali');
CALL aura_verbali_collazione('esec_verbali_testi');
CALL aura_verbali_fk('esec_verbali', 'fk_esec_verbali_ente');
CALL aura_verbali_fk('esec_verbali_testi', 'fk_esec_verbali_testi_ente');
DROP PROCEDURE aura_verbali_collazione;
DROP PROCEDURE aura_verbali_fk;

SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES x WHERE x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
  FROM (SELECT 'esec_verbali' AS nome UNION ALL SELECT 'esec_verbali_testi') t;
