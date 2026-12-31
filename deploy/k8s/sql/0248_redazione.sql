-- AURA – Relazioni guidate (31/12/2026, migrazione 0248). Rieseguibile.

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

CREATE TABLE IF NOT EXISTS relazioni_guidate (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  tipo VARCHAR(30) NOT NULL COMMENT 'common/redazione/base.py, MODULI',
  titolo VARCHAR(300) NOT NULL,
  sottotitolo VARCHAR(500) NULL,
  stato VARCHAR(15) NOT NULL DEFAULT 'domande' COMMENT 'domande, raccolta, scrittura, pronta, archiviata',
  contratto_id BIGINT NULL COMMENT 'contratti.id',
  sede_id BIGINT NULL COMMENT 'sedi.id',
  fase CHAR(2) NULL COMMENT 'Fase del contratto in cui archiviare',
  riservata TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Solo autore e Admin; solo modello interno',
  domande JSON NOT NULL,
  risposte JSON NOT NULL,
  sezioni JSON NOT NULL COMMENT 'Dati, testo, fonti e avvisi di ogni sezione',
  mancanti JSON NOT NULL,
  ipotesi JSON NOT NULL COMMENT 'Valori usati al posto delle risposte: [{domanda, valore}]',
  voci JSON NOT NULL COMMENT 'Schede lette per raccogliere i dati: servono anche a chi apre la bozza',
  versione INT NOT NULL DEFAULT 1,
  file VARCHAR(1024) NULL COMMENT 'Ultimo file archiviato',
  atto_id CHAR(36) NULL COMMENT 'bozze.id',
  creato_da CHAR(36) NOT NULL COMMENT 'users.id',
  autore VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_relazioni_guidate_ente_id (ente_id),
  KEY ix_relazioni_guidate_contratto_id (contratto_id),
  KEY ix_relazioni_guidate_sede_id (sede_id),
  CONSTRAINT fk_relazioni_guidate_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Relazioni guidate. [AURA 0248]';

CREATE TABLE IF NOT EXISTS relazioni_versioni (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  relazione_id CHAR(36) NOT NULL,
  versione INT NOT NULL,
  motivo VARCHAR(200) NULL,
  dati JSON NOT NULL COMMENT 'Titolo, risposte, sezioni e mancanti prima della riscrittura',
  utente VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_relazioni_versioni (relazione_id, versione),
  CONSTRAINT fk_relazioni_versioni_relazione FOREIGN KEY (relazione_id) REFERENCES relazioni_guidate (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Versioni precedenti delle relazioni guidate. [AURA 0248]';

SELECT 'relazioni_guidate' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'relazioni_guidate'), 'OK', 'MANCA') AS esito
UNION ALL
SELECT 'relazioni_versioni',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'relazioni_versioni'), 'OK', 'MANCA');
