-- AURA – Garanzie e polizze (31/12/2026, migrazione 0241). Rieseguibile.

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

-- Modelli: common/garanzie/modelli.py. Nessun dato esistente cambia.
CREATE TABLE IF NOT EXISTS garanzie (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto_id BIGINT UNSIGNED NOT NULL,
  tipo VARCHAR(40) NOT NULL DEFAULT 'Definitiva',
  stato VARCHAR(20) NOT NULL DEFAULT 'Attiva' COMMENT 'Non richiesta: garanzia definitiva non chiesta sotto soglia, con la motivazione nelle note',
  forma VARCHAR(30) NULL,
  garante VARCHAR(255) NULL,
  numero VARCHAR(80) NULL,
  importo_dovuto DECIMAL(14,2) NULL COMMENT 'Vuoto: lo calcola AURA',
  importo_prestato DECIMAL(14,2) NULL COMMENT 'Quello iniziale, prima degli svincoli',
  decorrenza DATE NULL,
  scadenza DATE NULL COMMENT 'Vuoto se vale fino al collaudo o allo svincolo',
  svincolato DECIMAL(14,2) NULL,
  svincolato_il DATE NULL,
  base_importo DECIMAL(14,2) NULL COMMENT 'Anticipazione erogata o rata di saldo',
  mesi_interessi INT NULL,
  massimale_rct DECIMAL(14,2) NULL,
  ribasso DECIMAL(6,3) NULL COMMENT 'Vuoto: dagli importi del contratto',
  riduzione VARCHAR(40) NULL COMMENT 'Art. 106 c. 8 D.Lgs. 36/2023, solo sopra soglia',
  digitale TINYINT(1) NULL,
  altre_certificazioni DECIMAL(6,3) NULL,
  controllo VARCHAR(20) NOT NULL DEFAULT 'Da fare' COMMENT 'Esito del controllo presso il garante',
  controllo_data DATE NULL,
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
  KEY ix_garanzie_contratto_id (contratto_id),
  KEY ix_garanzie_scadenza (scadenza),
  CONSTRAINT fk_garanzie_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Garanzie e polizze dei contratti. [AURA 0241]';

-- Esami delle polizze: set di caratteri e collazione del database, per la chiave esterna su enti
CREATE TABLE IF NOT EXISTS garanzie_esami (
  id CHAR(36) NOT NULL,
  ente_id CHAR(36) NOT NULL,
  utente_id CHAR(36) NULL,
  contratto_id BIGINT NOT NULL,
  garanzia_id BIGINT NULL COMMENT 'Riga del registro (garanzie.id), quando c''è',
  tipo VARCHAR(40) NULL COMMENT 'Vuoto: lo cerca AURA nel testo',
  nome VARCHAR(255) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT 'Nell''archivio dell''app',
  sha256 CHAR(64) NOT NULL,
  stato VARCHAR(20) NOT NULL DEFAULT 'IN_CODA',
  esito JSON NULL,
  errore TEXT NULL,
  tentativi INT NOT NULL DEFAULT 0,
  creato_da VARCHAR(150) NULL,
  avviato_il DATETIME NULL,
  completato_il DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  PRIMARY KEY (id),
  KEY ix_garanzie_esami_ente_id (ente_id, created_at),
  KEY ix_garanzie_esami_contratto_id (contratto_id),
  KEY ix_garanzie_esami_garanzia_id (garanzia_id),
  KEY ix_garanzie_esami_stato (stato),
  CONSTRAINT fk_garanzie_esami_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Esame di polizze e fideiussioni, punto per punto. [AURA 0241]';

-- Verifica: 2 tabelle
SELECT COUNT(*) AS tabelle FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_COMMENT LIKE '%[AURA 0241]';
