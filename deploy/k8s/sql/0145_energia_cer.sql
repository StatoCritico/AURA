-- AURA – Energia (23/12/2026, migrazione 0145): comunità energetiche rinnovabili (CER) a cui l'ente aderisce.
--
-- energia_cer: la comunità, con l'atto di adesione e i link ai documenti;
-- energia_cer_cabine: cabine primarie (codice dell'area convenzionale del GSE);
-- energia_cer_ruoli: ruoli dell'ente nella comunità; energia_cer_pod: i POD dell'ente presenti nella comunità.
-- Dopo la 0142 (energia_impianti) e la 0143 (energia_contatori). Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_cer (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  denominazione VARCHAR(200) NOT NULL COMMENT 'Denominazione',
  forma_giuridica VARCHAR(80) NULL COMMENT 'Es. associazione, cooperativa, fondazione di partecipazione',
  codice_fiscale VARCHAR(11) NULL COMMENT '11 cifre, quello della comunità',
  referente VARCHAR(200) NULL COMMENT 'Referente della CER e recapito',
  data_costituzione DATE NULL COMMENT 'Data di costituzione',
  data_adesione DATE NULL COMMENT 'Adesione dell''ente',
  stato VARCHAR(20) NOT NULL DEFAULT 'attiva' COMMENT 'in valutazione, in costituzione, attiva, recesso, cessata',
  atto_adesione VARCHAR(255) NULL COMMENT 'Tipo, numero e data (es. deliberazione n. 1 del 01/01/2026)',
  atto_link VARCHAR(500) NULL COMMENT 'Indirizzo che comincia con http:// o https://',
  cartella_documenti VARCHAR(400) NULL COMMENT 'Percorso della cartella con statuto, regolamento, contratti',
  documenti_link VARCHAR(500) NULL COMMENT 'Indirizzo che comincia con http:// o https://',
  sito VARCHAR(255) NULL COMMENT 'Indirizzo che comincia con http:// o https://',
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Comunità energetiche a cui l''ente aderisce. [AURA 0145]';

CREATE TABLE IF NOT EXISTS energia_cer_cabine (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cer_id BIGINT UNSIGNED NOT NULL COMMENT 'CER',
  codice_ac VARCHAR(11) NOT NULL COMMENT 'Codice dell''area convenzionale nella mappa del GSE: 11 caratteri, lettere maiuscole e cifre',
  denominazione VARCHAR(150) NULL COMMENT 'Nome o zona della cabina',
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
  KEY ix_energia_cer_cabine_codice_ac (codice_ac),
  KEY ix_energia_cer_cabine_cer (cer_id),
  CONSTRAINT fk_energia_cer_cabine_cer FOREIGN KEY (cer_id) REFERENCES energia_cer (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cabine primarie delle CER. [AURA 0145]';

CREATE TABLE IF NOT EXISTS energia_cer_ruoli (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cer_id BIGINT UNSIGNED NOT NULL COMMENT 'CER',
  ruolo VARCHAR(20) NOT NULL COMMENT 'socio fondatore, prosumer, produttore, consumer',
  dal DATE NULL COMMENT 'Dal',
  al DATE NULL COMMENT 'Al',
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
  KEY ix_energia_cer_ruoli_cer (cer_id),
  CONSTRAINT fk_energia_cer_ruoli_cer FOREIGN KEY (cer_id) REFERENCES energia_cer (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Ruoli dell''ente nelle CER. [AURA 0145]';

CREATE TABLE IF NOT EXISTS energia_cer_pod (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cer_id BIGINT UNSIGNED NOT NULL COMMENT 'CER',
  pod VARCHAR(15) NOT NULL COMMENT 'Es. IT001E00000001',
  ruolo VARCHAR(20) NOT NULL COMMENT 'prosumer, produttore, consumer',
  cabina_id BIGINT UNSIGNED NULL COMMENT 'Una delle cabine della stessa CER',
  sede_id BIGINT UNSIGNED NULL COMMENT 'Se vuota, AURA la prende dal contatore o dall''impianto con lo stesso POD',
  contatore_id BIGINT UNSIGNED NULL COMMENT 'Contatore',
  impianto_id BIGINT UNSIGNED NULL COMMENT 'Per prosumer e produttori',
  potenza_kw NUMERIC(12,3) NULL COMMENT 'Potenza dell''impianto kW',
  dal DATE NULL COMMENT 'Dal',
  al DATE NULL COMMENT 'Al',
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
  KEY ix_energia_cer_pod_pod (pod),
  KEY ix_energia_cer_pod_cer (cer_id),
  KEY ix_energia_cer_pod_cabina (cabina_id),
  KEY ix_energia_cer_pod_sede (sede_id),
  KEY ix_energia_cer_pod_contatore (contatore_id),
  KEY ix_energia_cer_pod_impianto (impianto_id),
  CONSTRAINT fk_energia_cer_pod_cer FOREIGN KEY (cer_id) REFERENCES energia_cer (id),
  CONSTRAINT fk_energia_cer_pod_cabina FOREIGN KEY (cabina_id) REFERENCES energia_cer_cabine (id),
  CONSTRAINT fk_energia_cer_pod_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_energia_cer_pod_contatore FOREIGN KEY (contatore_id) REFERENCES energia_contatori (id),
  CONSTRAINT fk_energia_cer_pod_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='POD presenti nelle CER. [AURA 0145]';

SELECT t.nome AS tabella, IF(x.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
  FROM (SELECT 'energia_cer' AS nome
        UNION ALL SELECT 'energia_cer_cabine'
        UNION ALL SELECT 'energia_cer_ruoli'
        UNION ALL SELECT 'energia_cer_pod') t
  LEFT JOIN information_schema.TABLES x ON x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome;
