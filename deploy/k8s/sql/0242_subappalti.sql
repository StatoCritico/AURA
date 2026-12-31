-- AURA – Subappalti (31/12/2026, migrazione 0242). Rieseguibile.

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

-- Registro dei subappalti, documenti ricevuti ed elenco modificabile dei documenti. Modelli: common/subappalti/modelli.py. Crea solo ciò che
-- manca; l'elenco iniziale dei documenti solo se la tabella è vuota.

CREATE TABLE IF NOT EXISTS subappalti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto VARCHAR(60) NULL COMMENT 'Codice o CIG: AURA trova il contratto',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Vuoto: riga da abbinare',
  tipo VARCHAR(30) NOT NULL DEFAULT 'Subappalto',
  natura VARCHAR(40) NULL,
  impresa VARCHAR(200) NOT NULL,
  impresa_cf VARCHAR(16) NULL,
  dimensione VARCHAR(20) NULL,
  affidante VARCHAR(200) NULL COMMENT 'Solo a cascata: il subappaltatore che affida',
  lavorazioni VARCHAR(500) NULL,
  categoria VARCHAR(40) NULL,
  importo DECIMAL(14,2) NULL COMMENT 'IVA esclusa, con gli oneri della sicurezza',
  sicurezza DECIMAL(14,2) NULL,
  manodopera DECIMAL(14,2) NULL,
  ccnl VARCHAR(160) NULL,
  protocollo VARCHAR(60) NULL,
  data_istanza DATE NULL,
  stato VARCHAR(20) NOT NULL DEFAULT 'Da istruire',
  proroga_giorni SMALLINT NULL,
  proroga_motivo VARCHAR(500) NULL,
  sospeso_dal DATE NULL,
  sospeso_al DATE NULL,
  sospeso_motivo VARCHAR(500) NULL,
  atto VARCHAR(255) NULL,
  data_atto DATE NULL,
  data_inizio DATE NULL,
  pagamento_diretto TINYINT(1) NULL,
  revisione_prezzi TINYINT(1) NULL,
  documento VARCHAR(400) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_subappalti_contratto_id (contratto_id),
  CONSTRAINT fk_subappalti_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Subappalti e subaffidamenti dei contratti. [AURA 0242]';

CREATE TABLE IF NOT EXISTS subappalti_tipi_documento (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(160) NOT NULL,
  momento VARCHAR(30) NOT NULL DEFAULT 'Autorizzazione',
  per_tipo VARCHAR(24) NOT NULL DEFAULT 'Tutti',
  obbligatorio TINYINT(1) NOT NULL DEFAULT 1,
  norma VARCHAR(160) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documenti da ricevere per i subappalti. [AURA 0242]';

CREATE TABLE IF NOT EXISTS subappalti_documenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  subappalto_id BIGINT UNSIGNED NOT NULL,
  tipo_id BIGINT UNSIGNED NOT NULL,
  ricevuto_il DATE NOT NULL,
  scadenza DATE NULL,
  protocollo VARCHAR(60) NULL,
  documento VARCHAR(400) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_subappalti_documenti_subappalto_id (subappalto_id),
  CONSTRAINT fk_subappalti_documenti_subappalto_id FOREIGN KEY (subappalto_id) REFERENCES subappalti (id),
  CONSTRAINT fk_subappalti_documenti_tipo_id FOREIGN KEY (tipo_id) REFERENCES subappalti_tipi_documento (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documenti ricevuti per ogni subappalto. [AURA 0242]';

INSERT INTO subappalti_tipi_documento (nome, momento, per_tipo, obbligatorio, norma)
SELECT x.nome, x.momento, x.per_tipo, x.obbligatorio, x.norma FROM (
    SELECT 'Istanza di autorizzazione' AS nome, 'Autorizzazione' AS momento, 'Solo subappalti' AS per_tipo, 1 AS obbligatorio, 'Art. 119 c. 4 e 16' AS norma
    UNION ALL SELECT 'Contratto di subappalto', 'Autorizzazione', 'Solo subappalti', 1, 'Art. 119 c. 5: almeno 20 giorni prima dell''inizio'
    UNION ALL SELECT 'Dichiarazione sui requisiti del subappaltatore', 'Autorizzazione', 'Solo subappalti', 1, 'Art. 119 c. 5'
    UNION ALL SELECT 'Dichiarazione su controllo o collegamento', 'Autorizzazione', 'Solo subappalti', 1, 'Art. 119 c. 16 (art. 2359 c.c.)'
    UNION ALL SELECT 'CCNL applicato dal subappaltatore', 'Autorizzazione', 'Solo subappalti', 1, 'Art. 119 c. 12 e art. 11'
    UNION ALL SELECT 'Comunicazione con nome, importo e oggetto', 'Inizio delle prestazioni', 'Solo subaffidamenti', 1, 'Art. 119 c. 2'
    UNION ALL SELECT 'Denuncia agli enti previdenziali, assicurativi e antinfortunistici', 'Inizio delle prestazioni', 'Solo subappalti', 1, 'Art. 119 c. 7'
    UNION ALL SELECT 'Piano di sicurezza', 'Inizio delle prestazioni', 'Solo subappalti', 1, 'Art. 119 c. 7 e 15'
    UNION ALL SELECT 'Tracciabilità dei flussi finanziari', 'Inizio delle prestazioni', 'Tutti', 1, 'L. 136/2010, art. 3'
    UNION ALL SELECT 'DURC del subappaltatore', 'Pagamento', 'Solo subappalti', 1, 'Art. 119 c. 7: lo chiede d''ufficio la stazione appaltante'
) x WHERE NOT EXISTS (SELECT 1 FROM subappalti_tipi_documento);
