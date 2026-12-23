-- AURA – Energia (23/12/2026, migrazione 0143): forniture.
--
-- 1. energia_contatori: punti di fornitura di energia elettrica, gas, acqua e teleriscaldamento (unico per vettore e
--    codice), con i dati tecnici, dell'indirizzo, della fatturazione e delle agevolazioni IVA e accise.
-- 2. energia_consumi: consumi per contatore, anno, mese (0 = anno intero) e fonte.
-- 3. energia_convenzioni: convenzioni di fornitura a cui l'ente aderisce, con la mappatura del modulo Excel di adesione.
-- 4. energia_convenzioni_punti: contatori serviti da ogni convenzione, con il volume stimato.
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

CREATE TABLE IF NOT EXISTS energia_contatori (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Padiglione: Facoltativo: il padiglione servito',
  vettore VARCHAR(30) NOT NULL COMMENT 'Vettore (Energia elettrica, Gas, Acqua, Teleriscaldamento, Teleraffrescamento, Vapore)',
  codice VARCHAR(40) NOT NULL COMMENT 'Codice del punto: POD, PDR (14 cifre), contratto dell''acqua, punto del teleriscaldamento',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  stato VARCHAR(10) NOT NULL DEFAULT 'attivo' COMMENT 'Stato (attivo, cessato)',
  matricola VARCHAR(40) NULL COMMENT 'Matricola del contatore',
  codice_impianto VARCHAR(40) NULL COMMENT 'Codice impianto: Del distributore o gestore',
  toponimo VARCHAR(40) NULL COMMENT 'Toponimo: Via, viale, piazza…',
  indirizzo VARCHAR(200) NULL COMMENT 'Indirizzo di fornitura: Senza toponimo né civico',
  civico VARCHAR(20) NULL COMMENT 'Civico',
  cap VARCHAR(5) NULL COMMENT 'CAP: 5 cifre',
  comune VARCHAR(100) NULL COMMENT 'Comune di fornitura',
  provincia VARCHAR(2) NULL COMMENT 'Provincia: Sigla, 2 lettere',
  tensione_v INT NULL COMMENT 'Tensione (V): Es. 220, 380, 15000',
  classe_tensione VARCHAR(2) NULL COMMENT 'Bassa, media o alta tensione (BT, MT, AT): Vuota: ricavata dalla tensione in V',
  trifase TINYINT(1) NULL COMMENT 'Trifase',
  potenza_impegnata_kw DECIMAL(12,2) NULL COMMENT 'Potenza impegnata (kW)',
  potenza_disponibile_kw DECIMAL(12,2) NULL COMMENT 'Potenza disponibile (kW)',
  distributore VARCHAR(150) NULL COMMENT 'Distributore',
  remi VARCHAR(20) NULL COMMENT 'REMI: Codice della cabina del gas',
  uso VARCHAR(100) NULL COMMENT 'Uso: Es. CAR, servizio energia, antincendio, uso diverso da domestico',
  tipo_utilizzo VARCHAR(60) NULL COMMENT 'Tipo di utilizzo: Es. Servizio pubblico, Usi diversi',
  categoria_uso VARCHAR(150) NULL COMMENT 'Categoria d''uso: Gas: es. C1 - Riscaldamento',
  disalimentabile TINYINT(1) NULL COMMENT 'Disalimentabile',
  classe_misuratore VARCHAR(40) NULL COMMENT 'Classe del misuratore: Gas: es. G25; acqua: calibro',
  cifre_contatore SMALLINT NULL COMMENT 'Cifre del contatore',
  matricola_correttore VARCHAR(40) NULL COMMENT 'Matricola del correttore',
  cifre_correttore SMALLINT NULL COMMENT 'Cifre del correttore',
  capacita_giornaliera DECIMAL(12,2) NULL COMMENT 'Capacità giornaliera (Smc)',
  cogeneratore TINYINT(1) NULL COMMENT 'Cogeneratore',
  consumo_annuo DECIMAL(16,2) NULL COMMENT 'Consumo annuo stimato: kWh, Smc, m³ o kWh termici secondo il vettore',
  fornitore VARCHAR(150) NULL COMMENT 'Fornitore attuale',
  cuu VARCHAR(6) NULL COMMENT 'CUU: Codice univoco ufficio: 6 caratteri',
  centro_costo VARCHAR(40) NULL COMMENT 'Centro di costo',
  aliquota_iva SMALLINT NULL COMMENT 'Aliquota IVA (%)',
  accise VARCHAR(12) NULL COMMENT 'Accise (Ordinarie, Agevolate, Esente)',
  attivita_agevolata VARCHAR(255) NULL COMMENT 'Attività nel sito (agevolazioni): Attività esercitata nel sito, per l''elenco delle agevolazioni IVA e accise',
  licenza VARCHAR(150) NULL COMMENT 'Licenza: Licenza o titolo dell''accisa agevolata',
  ufficio_adm VARCHAR(100) NULL COMMENT 'Ufficio delle dogane',
  data_attivazione DATE NULL COMMENT 'Attivazione',
  data_cessazione DATE NULL COMMENT 'Cessazione',
  fonte_sincronizzazione VARCHAR(10) NOT NULL DEFAULT 'manuale' COMMENT 'Sincronizzazione (manuale, elyx, ento)',
  id_elyx VARCHAR(60) NULL COMMENT 'ID in Elyx',
  id_ento VARCHAR(60) NULL COMMENT 'ID in Ento',
  ultimo_aggiornamento DATETIME NULL COMMENT 'Ultima sincronizzazione',
  note TEXT NULL COMMENT 'Note',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_contatori (vettore, codice),
  KEY ix_energia_contatori_sede (sede_id),
  KEY ix_energia_contatori_padiglione (padiglione_id),
  CONSTRAINT fk_energia_contatori_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_energia_contatori_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Punti di fornitura e contatori. [AURA 0143]';

CREATE TABLE IF NOT EXISTS energia_consumi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contatore_id BIGINT UNSIGNED NOT NULL COMMENT 'Contatore',
  anno SMALLINT NOT NULL COMMENT 'Anno',
  mese SMALLINT NOT NULL DEFAULT 0 COMMENT 'Mese: 0 = anno intero',
  consumo DECIMAL(16,3) NULL COMMENT 'Consumo',
  unita VARCHAR(10) NOT NULL COMMENT 'Unità (kWh, kWh t, Smc, m³, t)',
  f1 DECIMAL(16,3) NULL COMMENT 'F1',
  f2 DECIMAL(16,3) NULL COMMENT 'F2',
  f3 DECIMAL(16,3) NULL COMMENT 'F3',
  reattiva DECIMAL(16,3) NULL COMMENT 'Energia reattiva (kvarh)',
  potenza_max DECIMAL(12,3) NULL COMMENT 'Potenza massima (kW)',
  costo DECIMAL(14,2) NULL COMMENT 'Costo (€): Come nella fonte; dal foglio dei consumi, IVA compresa',
  fonte VARCHAR(20) NOT NULL DEFAULT 'foglio' COMMENT 'Fonte: foglio, elyx, ento, distributore…',
  note TEXT NULL COMMENT 'Note',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_consumi (contatore_id, anno, mese, fonte),
  CONSTRAINT fk_energia_consumi_contatore FOREIGN KEY (contatore_id) REFERENCES energia_contatori (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Consumi per contatore, anno, mese (0 = anno intero) e fonte. [AURA 0143]';

CREATE TABLE IF NOT EXISTS energia_convenzioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(150) NOT NULL COMMENT 'Convenzione',
  vettore VARCHAR(30) NOT NULL COMMENT 'Vettore (Energia elettrica, Gas, Acqua, Teleriscaldamento, Teleraffrescamento, Vapore)',
  centrale VARCHAR(150) NULL COMMENT 'Centrale di committenza: Soggetto aggregatore',
  lotto VARCHAR(20) NULL COMMENT 'Lotto',
  classe_tensione VARCHAR(2) NULL COMMENT 'Classe di tensione del lotto (BT, MT, AT): Solo energia elettrica, se il lotto è di una classe sola',
  fornitore VARCHAR(150) NULL COMMENT 'Fornitore',
  stato VARCHAR(12) NOT NULL DEFAULT 'in adesione' COMMENT 'Stato (in adesione, attiva, scaduta, chiusa)',
  cig VARCHAR(10) NULL COMMENT 'CIG: 10 caratteri',
  cig_derivato VARCHAR(10) NULL COMMENT 'CIG derivato: 10 caratteri',
  numero_ordine VARCHAR(40) NULL COMMENT 'Numero dell''ordine',
  determina VARCHAR(60) NULL COMMENT 'Determina: Numero',
  data_determina DATE NULL COMMENT 'Data della determina',
  data_inizio DATE NULL COMMENT 'Inizio della fornitura',
  data_fine DATE NULL COMMENT 'Fine della fornitura',
  tipo_prezzo VARCHAR(12) NULL COMMENT 'Tipo di prezzo (Fisso, Variabile, Misto)',
  contratto VARCHAR(10) NULL COMMENT 'Contratto di AURA: Codice del contratto in AURA, se c''è',
  cartella_documenti VARCHAR(400) NULL COMMENT 'Cartella dei documenti',
  mappatura JSON NULL COMMENT 'Mappatura del modulo di adesione',
  note TEXT NULL COMMENT 'Note',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_energia_convenzioni_vettore (vettore, stato)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Convenzioni di fornitura. [AURA 0143]';

CREATE TABLE IF NOT EXISTS energia_convenzioni_punti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  convenzione_id BIGINT UNSIGNED NOT NULL COMMENT 'Convenzione',
  contatore_id BIGINT UNSIGNED NOT NULL COMMENT 'Contatore',
  data_inizio DATE NULL COMMENT 'Inizio: Vuoto = quello della convenzione',
  data_fine DATE NULL COMMENT 'Fine: Vuoto = quella della convenzione',
  volume_stimato DECIMAL(16,2) NULL COMMENT 'Volume annuo stimato',
  note TEXT NULL COMMENT 'Note',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_convenzioni_punti (convenzione_id, contatore_id),
  KEY ix_energia_convenzioni_punti_contatore (contatore_id),
  CONSTRAINT fk_energia_convenzioni_punti_convenzione FOREIGN KEY (convenzione_id) REFERENCES energia_convenzioni (id),
  CONSTRAINT fk_energia_convenzioni_punti_contatore FOREIGN KEY (contatore_id) REFERENCES energia_contatori (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Contatori serviti da ogni convenzione. [AURA 0143]';

SELECT t.nome AS tabella, IF(x.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
FROM (SELECT 'energia_contatori' AS nome
      UNION ALL SELECT 'energia_consumi'
      UNION ALL SELECT 'energia_convenzioni'
      UNION ALL SELECT 'energia_convenzioni_punti') t
LEFT JOIN information_schema.TABLES x
       ON x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = CONVERT(t.nome USING utf8mb3);
