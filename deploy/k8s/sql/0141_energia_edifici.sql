-- AURA – Energia (23/12/2026, migrazione 0141): edifici.
--
-- 1. energia_ape: attestati di prestazione energetica delle sedi (o di un loro padiglione).
-- 2. energia_diagnosi: diagnosi energetiche.
-- 3. energia_clienti_nascosti: utenze di terzi dentro le sedi (separazione elettrica e catastale).
-- Modelli e soglie dell'obbligo (APE 250 m2, diagnosi 500 m2): common/energia/edifici.py.
-- Rieseguibile: nessun dato esistente cambia.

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

-- 1. APE
CREATE TABLE IF NOT EXISTS energia_ape (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  padiglione_id BIGINT UNSIGNED NULL,
  descrizione VARCHAR(255) NULL,
  data_redazione DATE NULL,
  data_scadenza DATE NULL COMMENT 'Se non indicata: redazione + 10 anni',
  stato VARCHAR(20) NOT NULL DEFAULT 'Valido' COMMENT 'Valido, Da aggiornare, Redazione, Annullato',
  codice_sace VARCHAR(40) NULL COMMENT 'Codice dell''attestato nel catasto regionale SACE',
  professionista VARCHAR(200) NULL,
  classe_energetica VARCHAR(4) NULL,
  epgl DECIMAL(10,2) NULL COMMENT 'EPgl,nren (kWh/m2 anno)',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file o della cartella',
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
  KEY ix_energia_ape_sede (sede_id, data_scadenza),
  KEY ix_energia_ape_sace (codice_sace),
  CONSTRAINT fk_energia_ape_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_energia_ape_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Attestati di prestazione energetica. [AURA 0141]';

-- 2. diagnosi energetiche
CREATE TABLE IF NOT EXISTS energia_diagnosi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  padiglione_id BIGINT UNSIGNED NULL,
  descrizione VARCHAR(255) NULL,
  data_redazione DATE NULL,
  stato VARCHAR(15) NOT NULL DEFAULT 'Vigente' COMMENT 'Vigente, Da verificare, Superata',
  revisione VARCHAR(20) NULL,
  data_revisione DATE NULL,
  professionista VARCHAR(200) NULL,
  superficie_utile_mq DECIMAL(12,2) NULL COMMENT 'Come nella diagnosi',
  volume_lordo_mc DECIMAL(12,2) NULL,
  consumo_termico_kwh DECIMAL(14,2) NULL COMMENT 'Consumo reale riportato nella diagnosi',
  consumo_elettrico_kwh DECIMAL(14,2) NULL COMMENT 'Consumo reale riportato nella diagnosi',
  relazione_tecnica TINYINT(1) NULL COMMENT 'Relazione tecnica (RT) presente',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file o della cartella',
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
  KEY ix_energia_diagnosi_sede (sede_id, data_redazione),
  CONSTRAINT fk_energia_diagnosi_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_energia_diagnosi_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Diagnosi energetiche. [AURA 0141]';

-- 3. clienti finali nascosti
CREATE TABLE IF NOT EXISTS energia_clienti_nascosti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NULL,
  riferimento_sede VARCHAR(20) NULL COMMENT 'Codice (o ambito) scritto nel file dell''ufficio',
  separato TINYINT(1) NULL COMMENT 'Colonna OK: separazione completata o non necessaria',
  uso VARCHAR(120) NOT NULL COMMENT 'Bar, edicola, mensa...',
  destinatario VARCHAR(200) NULL,
  comune VARCHAR(100) NULL,
  indirizzo VARCHAR(200) NULL,
  fornitore VARCHAR(120) NULL,
  potenza_kw DECIMAL(10,2) NULL,
  data_allacciamento DATE NULL,
  lettura_kwh DECIMAL(14,2) NULL,
  pod VARCHAR(15) NULL,
  pod_note VARCHAR(255) NULL COMMENT 'Indicazioni al posto del POD (es. POD dedicato, non necessario)',
  codice_contatore VARCHAR(40) NULL,
  data_voltura DATE NULL,
  voltura_stato VARCHAR(60) NULL COMMENT 'Stato della voltura quando manca la data (es. ok, da fare)',
  foglio VARCHAR(10) NULL,
  particella VARCHAR(20) NULL,
  subalterno VARCHAR(20) NULL,
  categoria VARCHAR(10) NULL,
  classe VARCHAR(10) NULL,
  rendita DECIMAL(14,2) NULL,
  attivita VARCHAR(255) NULL COMMENT 'In corso o da fare',
  stima_costi DECIMAL(14,2) NULL,
  riferimento VARCHAR(120) NULL COMMENT 'Chi segue la pratica',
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
  KEY ix_energia_clienti_sede (sede_id),
  KEY ix_energia_clienti_pod (pod),
  CONSTRAINT fk_energia_clienti_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Clienti finali nascosti: utenze di terzi nelle sedi. [AURA 0141]';

-- Verifica
SELECT 'energia_ape' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_ape'),
          'OK', 'MANCA') AS esito
UNION ALL SELECT 'energia_diagnosi',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_diagnosi'),
          'OK', 'MANCA')
UNION ALL SELECT 'energia_clienti_nascosti',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_clienti_nascosti'),
          'OK', 'MANCA');
