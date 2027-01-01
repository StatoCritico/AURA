-- AURA – Disciplinare tecnico e congruità dell'offerta (31/12/2026, migrazione 0277; progettazione/aura_computi_documenti.md).
--
-- contab_disc_paragrafi: archivio dei testi dell'ufficio; contab_disc_versioni: ogni versione di un testo, com'era; contab_disciplinari: i
-- documenti montati da un computo; contab_offerte: conto economico dell'offerta di un operatore. Tabelle nuove e vuote: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_disc_paragrafi (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  titolo VARCHAR(255) NOT NULL,
  testo LONGTEXT NOT NULL COMMENT 'Testo con i segni di common/contabilita/disciplinare.py',
  norme JSON NOT NULL COMMENT 'Norme citate, come testi',
  capitoli JSON NOT NULL COMMENT 'Capitoli del prezzario a cui si applica',
  codici JSON NOT NULL COMMENT 'Codici o inizi di codice',
  parole JSON NOT NULL COMMENT 'Parole della descrizione della voce',
  ordine INT NOT NULL DEFAULT 0,
  stato VARCHAR(12) NOT NULL DEFAULT 'bozza' COMMENT 'bozza, approvato',
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  versione_approvata INT NULL COMMENT 'La versione che va nei documenti',
  approvato_da VARCHAR(150) NULL,
  approvato_il DATETIME NULL,
  origine VARCHAR(12) NOT NULL DEFAULT 'scritto' COMMENT 'scritto, word, modello, esempio',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_disc_paragrafi_ente (ente_id, eliminato_il),
  CONSTRAINT fk_contab_disc_paragrafi_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Disciplinare tecnico: archivio dei testi. [AURA 0257]';

CREATE TABLE IF NOT EXISTS contab_disc_versioni (
  id CHAR(36) PRIMARY KEY,
  paragrafo_id CHAR(36) NOT NULL,
  versione INT NOT NULL,
  titolo VARCHAR(255) NOT NULL,
  testo LONGTEXT NOT NULL,
  norme JSON NOT NULL,
  salvato_da VARCHAR(150) NULL,
  salvato_il DATETIME NOT NULL,
  approvato_da VARCHAR(150) NULL,
  approvato_il DATETIME NULL,
  UNIQUE KEY uq_contab_disc_versioni (paragrafo_id, versione),
  CONSTRAINT fk_contab_disc_versioni_paragrafo FOREIGN KEY (paragrafo_id) REFERENCES contab_disc_paragrafi (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Disciplinare tecnico: versioni dei testi. [AURA 0257]';

CREATE TABLE IF NOT EXISTS contab_disciplinari (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NULL COMMENT 'contratti.id',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id',
  titolo VARCHAR(255) NOT NULL,
  oggetto VARCHAR(1000) NULL,
  computo_tipo VARCHAR(12) NOT NULL COMMENT 'bozza o file',
  computo_id CHAR(36) NOT NULL COMMENT 'contab_bozze.id o contab_file.id',
  dati JSON NOT NULL COMMENT 'Paragrafi scelti e il loro ordine',
  versione INT NOT NULL DEFAULT 1,
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_disciplinari_contratto_id (contratto_id),
  CONSTRAINT fk_contab_disciplinari_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Disciplinari tecnici montati da un computo. [AURA 0257]';

CREATE TABLE IF NOT EXISTS contab_offerte (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NULL COMMENT 'contratti.id; vuoto: gara senza contratto in AURA',
  titolo VARCHAR(255) NOT NULL,
  operatore VARCHAR(255) NULL,
  dati JSON NOT NULL COMMENT 'Dati del progetto e dell''offerta (common/contabilita/congruita.py)',
  versione INT NOT NULL DEFAULT 1,
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_offerte_contratto_id (contratto_id),
  CONSTRAINT fk_contab_offerte_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Congruità delle offerte: conto economico. [AURA 0257]';

SELECT t.tabella, IF(i.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
  FROM (SELECT 'contab_disc_paragrafi' AS tabella UNION ALL SELECT 'contab_disc_versioni' UNION ALL SELECT 'contab_disciplinari' UNION ALL SELECT 'contab_offerte') t
  LEFT JOIN information_schema.TABLES i ON i.TABLE_SCHEMA = DATABASE() AND i.TABLE_NAME = t.tabella;
