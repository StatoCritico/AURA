-- AURA – Finanziamenti (31/12/2026, migrazione 0240). Rieseguibile.
-- Fonti, quote sui contratti, fonte delle fatture con più finanziamenti, scadenze, documenti per la rendicontazione.
-- Modelli: common/finanziamenti/modelli.py. fattura_id è fatture.id, senza chiave esterna come in bozze e proposte. Nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS finanziamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(255) NOT NULL,
  codice VARCHAR(60) NULL,
  fonte VARCHAR(20) NOT NULL,
  programma VARCHAR(150) NULL COMMENT 'Es. art. 20 L. 67/1988, PNRR, fondi propri',
  atto VARCHAR(255) NULL,
  data_atto DATE NULL,
  importo DECIMAL(14,2) NULL,
  iva VARCHAR(12) NOT NULL DEFAULT 'IVA compresa' COMMENT 'Come si contano contratti e fatture su questo finanziamento',
  vincolato TINYINT(1) NULL COMMENT 'Sì per i fondi europei o vincolati: non si accantona il 20% degli incentivi tecnici',
  cup VARCHAR(15) NULL COMMENT '15 caratteri; vuoto se serve più progetti',
  responsabile VARCHAR(255) NULL COMMENT 'Riceve le scadenze',
  stato VARCHAR(20) NOT NULL DEFAULT 'Assegnato',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file o della cartella',
  pi_finanziamento_id BIGINT UNSIGNED NULL,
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
  UNIQUE KEY uq_finanziamenti_uuid (uuid),
  CONSTRAINT fk_finanziamenti_pi_finanziamento FOREIGN KEY (pi_finanziamento_id) REFERENCES pi_finanziamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS finanziamenti_riparto (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  finanziamento_id BIGINT UNSIGNED NOT NULL,
  contratto_id BIGINT UNSIGNED NOT NULL,
  importo DECIMAL(14,2) NULL COMMENT 'Vuoto se copre tutto il contratto',
  atto VARCHAR(255) NULL,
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
  UNIQUE KEY uq_finanziamenti_riparto_uuid (uuid),
  CONSTRAINT fk_finanziamenti_riparto_finanziamento FOREIGN KEY (finanziamento_id) REFERENCES finanziamenti (id),
  CONSTRAINT fk_finanziamenti_riparto_contratto FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS finanziamenti_fatture (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  fattura_id VARCHAR(36) NOT NULL,
  contratto_id BIGINT UNSIGNED NOT NULL,
  finanziamento_id BIGINT UNSIGNED NOT NULL,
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
  UNIQUE KEY uq_finanziamenti_fatture_uuid (uuid),
  KEY ix_finanziamenti_fatture_fattura (fattura_id),
  CONSTRAINT fk_finanziamenti_fatture_contratto FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  CONSTRAINT fk_finanziamenti_fatture_finanziamento FOREIGN KEY (finanziamento_id) REFERENCES finanziamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS finanziamenti_scadenze (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  finanziamento_id BIGINT UNSIGNED NOT NULL,
  tipo VARCHAR(20) NOT NULL,
  data DATE NOT NULL,
  importo DECIMAL(14,2) NULL COMMENT 'Vuoto: tutto l''assegnato',
  descrizione VARCHAR(255) NULL,
  fatto_il DATE NULL COMMENT 'Chiude la scadenza',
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
  UNIQUE KEY uq_finanziamenti_scadenze_uuid (uuid),
  KEY ix_finanziamenti_scadenze_data (data),
  CONSTRAINT fk_finanziamenti_scadenze_finanziamento FOREIGN KEY (finanziamento_id) REFERENCES finanziamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS finanziamenti_documenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  finanziamento_id BIGINT UNSIGNED NOT NULL,
  documento VARCHAR(255) NOT NULL,
  quando VARCHAR(20) NOT NULL DEFAULT 'Una volta' COMMENT 'Per ogni contratto: una riga per contratto, con il contratto indicato, quando c''è',
  contratto_id BIGINT UNSIGNED NULL,
  disponibile_il DATE NULL COMMENT 'Vuoto: manca ancora',
  percorso VARCHAR(400) NULL COMMENT 'Dove si trova il file',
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
  UNIQUE KEY uq_finanziamenti_documenti_uuid (uuid),
  CONSTRAINT fk_finanziamenti_documenti_finanziamento FOREIGN KEY (finanziamento_id) REFERENCES finanziamenti (id),
  CONSTRAINT fk_finanziamenti_documenti_contratto FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
