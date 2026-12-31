-- AURA – Accesso agli atti (31/12/2026, migrazione 0247). Rieseguibile.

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

-- Registro delle richieste di accesso, controinteressati, documenti scelti con la copia oscurata, bozze delle lettere. Modelli:
-- common/accesso_atti/modelli.py. Set di caratteri del database (chiave esterna su enti). `contratto_id` è contratti.id, senza vincolo: i dati
-- dell'ente possono stare in un database diverso.

CREATE TABLE IF NOT EXISTS accesso_richieste (
  id INT NOT NULL AUTO_INCREMENT,
  ente_id CHAR(36) NOT NULL,
  anno SMALLINT NOT NULL,
  numero INT NOT NULL,
  tipo VARCHAR(24) NOT NULL COMMENT 'documentale, civico_semplice, civico_generalizzato, gara',
  richiedente VARCHAR(255) NOT NULL,
  contatti VARCHAR(255) NULL,
  protocollo VARCHAR(60) NULL,
  data DATE NOT NULL,
  contratto_id BIGINT UNSIGNED NULL,
  oggetto TEXT NOT NULL,
  motivazione TEXT NULL,
  correzione_chiesta DATE NULL,
  correzione_ricevuta DATE NULL,
  aggiudicazione DATE NULL COMMENT 'Atti di gara: comunicazione digitale',
  oscuramento_negato TINYINT(1) NOT NULL DEFAULT 0,
  stato VARCHAR(20) NOT NULL DEFAULT 'Ricevuta',
  esito VARCHAR(24) NULL,
  esito_motivo TEXT NULL,
  esito_data DATE NULL,
  differita_al DATE NULL,
  note TEXT NULL,
  creata_da VARCHAR(100) NULL,
  creata_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  aggiornata_il DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_accesso_richieste_numero (ente_id, anno, numero),
  KEY ix_accesso_richieste_contratto_id (contratto_id),
  CONSTRAINT fk_accesso_richieste_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Richieste di accesso agli atti [AURA 0247]';

CREATE TABLE IF NOT EXISTS accesso_controinteressati (
  id INT NOT NULL AUTO_INCREMENT,
  richiesta_id INT NOT NULL,
  nome VARCHAR(255) NOT NULL,
  contatti VARCHAR(255) NULL,
  comunicazione DATE NULL,
  ricevuta DATE NULL,
  opposizione DATE NULL,
  opposizione_testo TEXT NULL,
  avviso_ricevuto DATE NULL COMMENT 'Accolta nonostante l''opposizione: ricezione dell''avviso',
  PRIMARY KEY (id),
  KEY ix_accesso_controinteressati_richiesta_id (richiesta_id),
  CONSTRAINT fk_accesso_controinteressati_richiesta FOREIGN KEY (richiesta_id) REFERENCES accesso_richieste (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Controinteressati delle richieste di accesso [AURA 0247]';

CREATE TABLE IF NOT EXISTS accesso_documenti (
  id INT NOT NULL AUTO_INCREMENT,
  richiesta_id INT NOT NULL,
  documento_id CHAR(36) NOT NULL COMMENT 'testi_documenti.id',
  nome VARCHAR(255) NOT NULL,
  percorso VARCHAR(1024) NOT NULL,
  formato VARCHAR(20) NULL,
  decisione VARCHAR(12) NOT NULL DEFAULT 'integrale' COMMENT 'integrale, oscurato, escluso',
  motivo TEXT NULL,
  sha256 CHAR(64) NULL COMMENT 'Impronta dell''originale analizzato',
  lavoro VARCHAR(255) NULL COMMENT 'PDF ricavato da un Word',
  analisi JSON NULL COMMENT 'Pagine, dati proposti e scelte',
  copia VARCHAR(255) NULL,
  copia_sha256 CHAR(64) NULL,
  copia_il DATETIME NULL,
  copia_da VARCHAR(100) NULL,
  PRIMARY KEY (id),
  KEY ix_accesso_documenti_richiesta_id (richiesta_id),
  CONSTRAINT fk_accesso_documenti_richiesta FOREIGN KEY (richiesta_id) REFERENCES accesso_richieste (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Documenti scelti per le richieste di accesso [AURA 0247]';

CREATE TABLE IF NOT EXISTS accesso_lettere (
  id INT NOT NULL AUTO_INCREMENT,
  richiesta_id INT NOT NULL,
  tipo VARCHAR(24) NOT NULL,
  titolo VARCHAR(255) NOT NULL,
  testo TEXT NOT NULL,
  creata_da VARCHAR(100) NULL,
  aggiornata_il DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_accesso_lettere_richiesta_id (richiesta_id),
  CONSTRAINT fk_accesso_lettere_richiesta FOREIGN KEY (richiesta_id) REFERENCES accesso_richieste (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Bozze delle lettere delle richieste di accesso [AURA 0247]';
