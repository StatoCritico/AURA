-- AURA – Incentivi tecnici (31/12/2026, migrazione 0243). Rieseguibile.
-- Regole dell'ente, fondi dei contratti, persone, gruppo di lavoro con l'attestazione, liquidazioni.
-- Modelli: common/incentivi/modelli.py. Le regole nascono vuote: i valori di prova li scrive l'app, se richiesti. Dati personali: solo con il permesso della scheda.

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

CREATE TABLE IF NOT EXISTS incentivi_regolamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(255) NOT NULL COMMENT 'Atto, numero e data',
  dal DATE NOT NULL,
  al DATE NULL COMMENT 'Vuoto se in vigore',
  provvisorio TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Sì finché non sono quelli del regolamento approvato',
  calcolo VARCHAR(20) NOT NULL DEFAULT 'Per scaglioni' COMMENT 'Per scaglioni: ogni fascia ha la sua aliquota, come per le imposte',
  quota_personale DECIMAL(6,3) NOT NULL DEFAULT 80 COMMENT 'Art. 45, comma 3',
  quota_innovazione DECIMAL(6,3) NOT NULL DEFAULT 20 COMMENT 'Art. 45, comma 5',
  oneri DECIMAL(6,3) NOT NULL COMMENT 'Compresi nel fondo: si tolgono per avere il lordo della persona',
  irap DECIMAL(6,3) NOT NULL COMMENT 'Compresa nel fondo; le quote già liquidate non si ricalcolano (L. 242/2026, art. 1, comma 338)',
  bim TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Alza del 15% il limite individuale annuo',
  soglia_minima DECIMAL(14,2) NULL COMMENT 'Vuoto: nessuna soglia',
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
  UNIQUE KEY uq_incentivi_regolamenti_uuid (uuid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_aliquote (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  regolamento_id BIGINT UNSIGNED NOT NULL,
  settore VARCHAR(20) NOT NULL,
  oltre DECIMAL(14,2) NOT NULL DEFAULT 0,
  fino DECIMAL(14,2) NULL COMMENT 'Vuoto: senza limite',
  aliquota DECIMAL(6,3) NOT NULL COMMENT 'Al massimo 2',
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
  UNIQUE KEY uq_incentivi_aliquote_uuid (uuid),
  CONSTRAINT fk_incentivi_aliquote_regolamento FOREIGN KEY (regolamento_id) REFERENCES incentivi_regolamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_funzioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  regolamento_id BIGINT UNSIGNED NOT NULL,
  settore VARCHAR(20) NOT NULL,
  funzione VARCHAR(80) NOT NULL COMMENT 'Allegato I.10',
  quota DECIMAL(6,3) NOT NULL COMMENT 'Della parte al personale; la somma di ogni settore fa 100',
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
  UNIQUE KEY uq_incentivi_funzioni_uuid (uuid),
  CONSTRAINT fk_incentivi_funzioni_regolamento FOREIGN KEY (regolamento_id) REFERENCES incentivi_regolamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_riduzioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  regolamento_id BIGINT UNSIGNED NOT NULL,
  causa VARCHAR(20) NOT NULL,
  oltre DECIMAL(6,3) NOT NULL DEFAULT 0 COMMENT 'Dei tempi o dei costi previsti',
  fino DECIMAL(6,3) NULL COMMENT 'Vuoto: senza limite',
  riduzione DECIMAL(6,3) NOT NULL COMMENT 'Della parte al personale',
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
  UNIQUE KEY uq_incentivi_riduzioni_uuid (uuid),
  CONSTRAINT fk_incentivi_riduzioni_regolamento FOREIGN KEY (regolamento_id) REFERENCES incentivi_regolamenti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_fondi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto_id BIGINT UNSIGNED NOT NULL,
  codice VARCHAR(10) NULL COMMENT 'Del contratto: lo scrive AURA',
  settore VARCHAR(20) NOT NULL,
  data_avvio DATE NULL COMMENT 'Vuoto: quello del contratto. Decide codice e regolamento',
  base DECIMAL(14,2) NULL COMMENT 'Vuoto: importo a base di gara più oneri della sicurezza del contratto',
  dec_nominato TINYINT(1) NULL COMMENT 'Servizi e forniture: senza DEC l''incentivo non spetta',
  vincolato TINYINT(1) NULL COMMENT 'Vuoto: come in Finanziamenti. Sì: non si accantona il 20%',
  ritardo DECIMAL(6,3) NULL COMMENT 'Giorni in più sui giorni previsti: lo decide il responsabile',
  aumento DECIMAL(6,3) NULL COMMENT 'Lo decide il responsabile',
  atto VARCHAR(255) NULL COMMENT 'Costituzione del gruppo di lavoro',
  chiuso_il DATE NULL,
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
  UNIQUE KEY uq_incentivi_fondi_uuid (uuid),
  CONSTRAINT fk_incentivi_fondi_contratto FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_persone (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(150) NOT NULL,
  matricola VARCHAR(30) NULL,
  email VARCHAR(255) NULL,
  dipendente TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Gli esterni non prendono incentivi',
  dirigente TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Per funzioni svolte dal 31/12/2024',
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
  UNIQUE KEY uq_incentivi_persone_uuid (uuid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_limiti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  persona_id BIGINT UNSIGNED NOT NULL,
  anno SMALLINT NOT NULL,
  dichiara_verificato TINYINT(1) NULL COMMENT 'Sì: l''ufficio del personale ha controllato il limite',
  verificato_il DATE NULL,
  importo DECIMAL(14,2) NULL COMMENT 'Facoltativo, solo per chi è autorizzato: AURA confronta da sola',
  altri_incentivi DECIMAL(14,2) NULL COMMENT 'Contano nello stesso limite',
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
  UNIQUE KEY uq_incentivi_limiti_uuid (uuid),
  CONSTRAINT fk_incentivi_limiti_persona FOREIGN KEY (persona_id) REFERENCES incentivi_persone (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_incarichi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  fondo_id BIGINT UNSIGNED NOT NULL,
  persona_id BIGINT UNSIGNED NOT NULL,
  funzione VARCHAR(80) NOT NULL,
  parte DECIMAL(6,3) NOT NULL DEFAULT 100 COMMENT 'Se la svolgono più persone, o in più anni',
  atto VARCHAR(255) NULL COMMENT 'Atto di nomina',
  svolta_dal DATE NULL,
  svolta_al DATE NULL COMMENT 'Decide l''anno di competenza',
  svolta DECIMAL(6,3) NULL,
  attestata_il DATE NULL,
  attestata_da VARCHAR(150) NULL,
  maturato DECIMAL(14,2) NULL COMMENT 'Con contributi dell''ente e IRAP, fissato all''attestazione',
  lordo DECIMAL(14,2) NULL,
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
  UNIQUE KEY uq_incentivi_incarichi_uuid (uuid),
  CONSTRAINT fk_incentivi_incarichi_fondo FOREIGN KEY (fondo_id) REFERENCES incentivi_fondi (id),
  CONSTRAINT fk_incentivi_incarichi_persona FOREIGN KEY (persona_id) REFERENCES incentivi_persone (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incentivi_liquidazioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  persona_id BIGINT UNSIGNED NOT NULL,
  contratto_id BIGINT UNSIGNED NULL,
  funzione VARCHAR(80) NULL,
  anno SMALLINT NOT NULL,
  lordo DECIMAL(14,2) NOT NULL,
  oneri DECIMAL(14,2) NULL,
  irap DECIMAL(14,2) NULL,
  prospetto VARCHAR(20) NULL,
  data_prospetto DATE NULL,
  atto VARCHAR(255) NULL,
  data_liquidazione DATE NULL COMMENT 'Vuoto: solo nel prospetto',
  incarico_id BIGINT UNSIGNED NULL,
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
  UNIQUE KEY uq_incentivi_liquidazioni_uuid (uuid),
  KEY ix_incentivi_liquidazioni_anno (anno),
  CONSTRAINT fk_incentivi_liquidazioni_persona FOREIGN KEY (persona_id) REFERENCES incentivi_persone (id),
  CONSTRAINT fk_incentivi_liquidazioni_contratto FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  CONSTRAINT fk_incentivi_liquidazioni_incarico FOREIGN KEY (incarico_id) REFERENCES incentivi_incarichi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
