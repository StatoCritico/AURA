-- AURA – Energia (23/12/2026, migrazione 0142): autoproduzione e officine elettriche.
--
-- 1. energia_officine: officine elettriche (licenze e codici ditta dell'Agenzia delle Dogane e dei Monopoli).
-- 2. energia_impianti: impianti di produzione delle sedi (fotovoltaico, cogenerazione, trigenerazione, fuel cell,
--    solare termico), dallo studio alla dismissione; geometria = superfici o punto disegnati sulla mappa (JSON).
-- Modelli: common/energia/produzione.py. La 0144 (curve) e la 0146 (GSE) hanno chiavi esterne su energia_impianti.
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

-- 1. officine elettriche
CREATE TABLE IF NOT EXISTS energia_officine (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  denominazione VARCHAR(200) NOT NULL,
  codice_ditta VARCHAR(20) NULL COMMENT 'Codice ditta della licenza',
  tipo VARCHAR(20) NULL COMMENT 'Produzione, Trasformazione, Acquisto, Solo fotovoltaico',
  articolo_tua VARCHAR(60) NULL COMMENT 'Articolo del testo unico delle accise (D.Lgs. 504/1995)',
  codice_tributo VARCHAR(20) NULL,
  ufficio_adm VARCHAR(120) NULL,
  provincia CHAR(2) NULL,
  pod VARCHAR(15) NULL,
  data_licenza DATE NULL,
  stato VARCHAR(20) NOT NULL DEFAULT 'Attiva' COMMENT 'In corso, Attiva, Sospesa, Cessata',
  matricola_contatore VARCHAR(60) NULL COMMENT 'Contatore di prelievo',
  uso_agevolazioni VARCHAR(255) NULL,
  cartella_documenti VARCHAR(400) NULL,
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
  KEY ix_energia_officine_sede (sede_id),
  KEY ix_energia_officine_ditta (codice_ditta),
  CONSTRAINT fk_energia_officine_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Officine elettriche delle sedi. [AURA 0142]';

-- 2. impianti di autoproduzione
CREATE TABLE IF NOT EXISTS energia_impianti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  padiglione_id BIGINT UNSIGNED NULL,
  codice VARCHAR(30) NULL COMMENT 'Codice interno, facoltativo',
  denominazione VARCHAR(200) NOT NULL,
  tipo VARCHAR(20) NOT NULL DEFAULT 'Fotovoltaico' COMMENT 'Fotovoltaico, Cogenerazione, Trigenerazione, Fuel cell, Solare termico, Altro',
  fv_tipologia VARCHAR(10) NULL COMMENT 'tetto, terra, pensilina (solo fotovoltaico)',
  copertura VARCHAR(100) NULL COMMENT 'Piano, falda lamiera, falda tegole...',
  ubicazione VARCHAR(255) NULL COMMENT 'Dove si trova: indirizzo, locale, blocco',
  riferimento_sede VARCHAR(200) NULL COMMENT 'Edificio o luogo scritto nel file importato (energia_codici_sede)',
  potenza_kw DECIMAL(10,2) NULL COMMENT 'Potenza elettrica (kWp per il fotovoltaico)',
  potenza_termica_kw DECIMAL(10,2) NULL,
  combustibile VARCHAR(60) NULL,
  pod VARCHAR(15) NULL,
  pdr VARCHAR(14) NULL,
  gaudi_impianto VARCHAR(40) NULL COMMENT 'Codice dell''impianto su GAUDI',
  gaudi_up VARCHAR(40) NULL COMMENT 'Codice dell''unita di produzione su GAUDI',
  censimp VARCHAR(40) NULL,
  stato VARCHAR(20) NOT NULL DEFAULT 'progetto' COMMENT 'studio, progetto, lavori, allacciamento, esercizio, dismesso',
  data_esercizio DATE NULL,
  anno_pratica_cb SMALLINT NULL COMMENT 'Anno di avvio della pratica dei certificati bianchi per la CAR',
  proprieta VARCHAR(10) NOT NULL DEFAULT 'Azienda' COMMENT 'Azienda, Terzi',
  proprietario VARCHAR(200) NULL,
  titolo_finanziamento VARCHAR(60) NULL COMMENT 'PNRR, PNC, Kyoto, art. 20...',
  cup VARCHAR(15) NULL,
  rup VARCHAR(200) NULL,
  valore DECIMAL(14,2) NULL,
  officina_id BIGINT UNSIGNED NULL,
  cartella_documenti VARCHAR(400) NULL COMMENT 'Relativa alla cartella energia, o percorso di rete',
  geometria JSON NULL COMMENT 'Superfici (fotovoltaico) o punto (altri impianti) disegnati sulla mappa',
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
  UNIQUE KEY uq_energia_impianti_codice (codice),
  KEY ix_energia_impianti_sede (sede_id, stato),
  KEY ix_energia_impianti_pod (pod),
  CONSTRAINT fk_energia_impianti_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_energia_impianti_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  CONSTRAINT fk_energia_impianti_officina FOREIGN KEY (officina_id) REFERENCES energia_officine (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Impianti di autoproduzione delle sedi. [AURA 0142]';

-- Verifica
SELECT 'energia_officine' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_officine'),
          'OK', 'MANCA') AS esito
UNION ALL SELECT 'energia_impianti',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_impianti'),
          'OK', 'MANCA');
