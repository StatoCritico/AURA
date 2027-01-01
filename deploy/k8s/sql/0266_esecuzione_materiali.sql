-- AURA – Procedimento → Esecuzione → Materiali e CAM (31/12/2026, migrazione 0266; progettazione/aura_esecuzione_materiali_sicurezza.md).
--
-- Registro di accettazione dei materiali, edizione e verifica dei criteri ambientali minimi del contratto, documenti (usati anche dalla
-- Sicurezza di cantiere, 0267). Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS esec_materiali (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  nome VARCHAR(255) NOT NULL,
  fornitore VARCHAR(200) NULL,
  marca_modello VARCHAR(255) NULL,
  voce_codice VARCHAR(80) NULL,
  voce_descrizione VARCHAR(500) NULL,
  voce_fonte JSON NULL COMMENT 'Computo e numero della voce scelta',
  richiesta_il DATE NULL COMMENT 'Richiesta dell''impresa',
  esito VARCHAR(25) NOT NULL DEFAULT 'in_esame' COMMENT 'in_esame, accettato, accettato_prescrizioni, rifiutato',
  motivo VARCHAR(2000) NULL COMMENT 'Del rifiuto, o le prescrizioni',
  deciso_da VARCHAR(150) NULL,
  deciso_il DATE NULL,
  documenti_richiesti JSON NULL,
  posa_dove VARCHAR(500) NULL,
  posa_il DATE NULL,
  note TEXT NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_materiali_contratto_id (contratto_id),
  CONSTRAINT fk_esec_materiali_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Accettazione dei materiali. [AURA 0246]';

CREATE TABLE IF NOT EXISTS esec_cam_contratti (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  edizione VARCHAR(20) NOT NULL COMMENT 'common/esecuzione/dati/cam_edilizia.yaml',
  motivo VARCHAR(500) NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_cam_contratti_contratto_id (contratto_id),
  UNIQUE KEY uq_esec_cam_contratti (ente_id, contratto_id),
  CONSTRAINT fk_esec_cam_contratti_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Edizione dei CAM del contratto. [AURA 0246]';

CREATE TABLE IF NOT EXISTS esec_cam_verifiche (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  edizione VARCHAR(20) NOT NULL,
  criterio VARCHAR(20) NOT NULL,
  applicabile TINYINT(1) NULL COMMENT 'Vuoto: da decidere',
  motivo VARCHAR(1000) NULL,
  verificato TINYINT(1) NOT NULL DEFAULT 0,
  verificato_il DATE NULL,
  verificato_da VARCHAR(150) NULL,
  prova VARCHAR(1000) NULL,
  prova_documento_id CHAR(36) NULL COMMENT 'esec_documentazione.id',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_cam_verifiche_contratto_id (contratto_id),
  UNIQUE KEY uq_esec_cam_verifiche (ente_id, contratto_id, edizione, criterio),
  CONSTRAINT fk_esec_cam_verifiche_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Verifica dei CAM, un criterio per riga. [AURA 0246]';

CREATE TABLE IF NOT EXISTS esec_documentazione (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT 'contratti.id',
  ambito VARCHAR(12) NOT NULL COMMENT 'materiale, cam, impresa, cantiere',
  oggetto_id VARCHAR(36) NULL,
  tipo VARCHAR(20) NOT NULL,
  nome VARCHAR(255) NOT NULL,
  percorso VARCHAR(600) NULL COMMENT 'Dentro la cartella del contratto',
  sha256 CHAR(64) NULL,
  dimensione BIGINT NULL,
  numero VARCHAR(60) NULL,
  data DATE NULL,
  scadenza DATE NULL,
  esito VARCHAR(20) NULL COMMENT 'POS: idoneo, da_integrare',
  esito_il DATE NULL,
  esito_da VARCHAR(150) NULL,
  testo TEXT NULL,
  note VARCHAR(1000) NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  creato_da VARCHAR(150) NULL,
  modificato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_esec_documentazione_contratto_id (contratto_id),
  KEY ix_esec_documentazione_oggetto_id (oggetto_id),
  CONSTRAINT fk_esec_documentazione_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Documenti di materiali, CAM, imprese e cantiere. [AURA 0246]';

SELECT 'esecuzione' AS controllo, IF(COUNT(*) = 4, 'OK', 'MANCA') AS esito, COUNT(*) AS tabelle
  FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('esec_materiali', 'esec_cam_contratti', 'esec_cam_verifiche', 'esec_documentazione');
