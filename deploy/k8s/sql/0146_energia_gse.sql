-- AURA – Energia (23/12/2026, migrazione 0146): pratiche con il GSE.
--
-- energia_gse_convenzioni: SSP, RID, Conto energia II-V, Conto termico, CER, con attività istituzionale o commerciale;
-- energia_gse_conto_termico: domande di Conto termico (2.0 e 3.0);
-- energia_gse_car: pratiche annuali di Cogenerazione ad Alto Rendimento.
-- Dopo la 0142 (energia_impianti). Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_gse_convenzioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tipo VARCHAR(20) NOT NULL COMMENT 'SSP, RID, Conto energia II, Conto energia III, Conto energia IV, Conto energia V, Conto termico, TIP/CER, Altro',
  numero VARCHAR(40) NULL COMMENT 'N. convenzione',
  impianto_id BIGINT UNSIGNED NULL COMMENT 'Se vuoti, sede e POD si prendono dall''impianto',
  sede_id BIGINT UNSIGNED NULL COMMENT 'Sede',
  pod VARCHAR(15) NULL COMMENT 'POD',
  attivita VARCHAR(15) NULL COMMENT 'istituzionale, commerciale',
  decorrenza DATE NULL COMMENT 'Decorrenza',
  scadenza DATE NULL COMMENT 'Scadenza',
  tariffa NUMERIC(10,6) NULL COMMENT 'Solo se la convenzione ne riporta una fissa',
  stato VARCHAR(20) NOT NULL DEFAULT 'attiva' COMMENT 'in attivazione, attiva, sospesa, scaduta, risolta',
  cartella_documenti VARCHAR(400) NULL COMMENT 'Percorso della cartella con i documenti',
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
  KEY ix_energia_gse_convenzioni_pod (pod),
  KEY ix_energia_gse_convenzioni_impianto (impianto_id),
  KEY ix_energia_gse_convenzioni_sede (sede_id),
  CONSTRAINT fk_energia_gse_convenzioni_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id),
  CONSTRAINT fk_energia_gse_convenzioni_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Convenzioni con il GSE. [AURA 0146]';

CREATE TABLE IF NOT EXISTS energia_gse_conto_termico (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NULL COMMENT 'Sede',
  versione VARCHAR(3) NULL COMMENT '2.0, 3.0',
  intervento_codice VARCHAR(20) NULL COMMENT 'Come nelle regole applicative (es. 1.A)',
  intervento VARCHAR(255) NOT NULL COMMENT 'Intervento',
  modalita VARCHAR(20) NULL COMMENT 'accesso diretto, prenotazione',
  codice_richiesta VARCHAR(40) NULL COMMENT 'Codice richiesta GSE',
  stato VARCHAR(25) NOT NULL DEFAULT 'da preparare' COMMENT 'da preparare, inviata, in istruttoria, integrazioni richieste, ammessa, in erogazione, conclusa, respinta, annullata',
  attivita VARCHAR(15) NULL COMMENT 'istituzionale, commerciale',
  data_invio DATE NULL COMMENT 'Invio',
  data_ammissione DATE NULL COMMENT 'Ammissione',
  data_avvio_lavori DATE NULL COMMENT 'Avvio lavori',
  data_fine_lavori DATE NULL COMMENT 'Fine lavori',
  prossima_scadenza DATE NULL COMMENT 'La scrive l''ufficio: AURA non la calcola',
  scadenza_descrizione VARCHAR(255) NULL COMMENT 'Che cosa scade',
  spesa_ammissibile NUMERIC(14,2) NULL COMMENT 'Spesa ammissibile €',
  incentivo_richiesto NUMERIC(14,2) NULL COMMENT 'Incentivo richiesto €',
  incentivo_riconosciuto NUMERIC(14,2) NULL COMMENT 'Incentivo riconosciuto €',
  rate SMALLINT NULL COMMENT 'N. rate',
  cartella_documenti VARCHAR(400) NULL COMMENT 'Percorso della cartella con i documenti',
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
  KEY ix_energia_gse_conto_termico_sede (sede_id),
  CONSTRAINT fk_energia_gse_conto_termico_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Domande di Conto termico. [AURA 0146]';

CREATE TABLE IF NOT EXISTS energia_gse_car (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto',
  anno SMALLINT NOT NULL COMMENT 'Anno di produzione',
  anno_avvio_pratica SMALLINT NULL COMMENT 'Se vuoto, quello della pratica CB dell''impianto',
  energia_elettrica_mwh NUMERIC(14,3) NULL COMMENT 'Energia elettrica prodotta MWh',
  calore_utile_mwh NUMERIC(14,3) NULL COMMENT 'Calore utile MWh',
  gas_smc NUMERIC(14,3) NULL COMMENT 'Gas Smc',
  pes NUMERIC(6,2) NULL COMMENT 'Risparmio di energia primaria, dal calcolo della pratica',
  car TINYINT(1) NULL COMMENT 'Qualifica di alto rendimento riconosciuta per l''anno',
  certificati_bianchi INTEGER NULL COMMENT 'Numero di titoli (TEE)',
  stato VARCHAR(25) NOT NULL DEFAULT 'da preparare' COMMENT 'da preparare, inviata, in istruttoria, integrazioni richieste, riconosciuta, non riconosciuta',
  data_invio DATE NULL COMMENT 'Invio',
  data_esito DATE NULL COMMENT 'Esito del GSE',
  cartella_documenti VARCHAR(400) NULL COMMENT 'Percorso della cartella con i documenti',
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
  KEY ix_energia_gse_car_anno (anno),
  KEY ix_energia_gse_car_impianto (impianto_id),
  CONSTRAINT fk_energia_gse_car_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Pratiche annuali CAR. [AURA 0146]';

SELECT t.nome AS tabella, IF(x.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
  FROM (SELECT 'energia_gse_convenzioni' AS nome
        UNION ALL SELECT 'energia_gse_conto_termico'
        UNION ALL SELECT 'energia_gse_car') t
  LEFT JOIN information_schema.TABLES x ON x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome;
