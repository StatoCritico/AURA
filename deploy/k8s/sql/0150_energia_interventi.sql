-- AURA – Energia (23/12/2026, migrazione 0150): interventi di efficientamento energetico.
--
-- energia_interventi: un intervento per riga, con l'anno di esercizio e i risparmi annui stimati (anche negativi: un
-- cogeneratore consuma più gas). La sede è facoltativa: alcuni interventi riguardano più sedi.
-- Modello: common/energia/interventi.py. Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_interventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NULL COMMENT 'Vuota se riguarda più sedi',
  struttura VARCHAR(255) NOT NULL COMMENT 'Come scritta dall''ufficio',
  intervento VARCHAR(255) NOT NULL,
  descrizione TEXT NULL,
  anno SMALLINT NULL COMMENT 'Anno di entrata in esercizio',
  stato VARCHAR(12) NOT NULL DEFAULT 'Realizzato' COMMENT 'Realizzato, In corso, Programmato',
  risparmio_termico_kwh DECIMAL(14,2) NULL COMMENT 'kWh/anno, negativo se consuma di più',
  risparmio_elettrico_kwh DECIMAL(14,2) NULL COMMENT 'kWh/anno',
  risparmio_prevalente_kwh DECIMAL(14,2) NULL COMMENT 'Il maggiore fra termico ed elettrico',
  risparmio_idrico_mc DECIMAL(14,2) NULL COMMENT 'm3/anno',
  risparmio_euro DECIMAL(14,2) NULL COMMENT 'Euro/anno',
  costo DECIMAL(14,2) NULL,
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
  KEY ix_energia_interventi_sede (sede_id, anno),
  CONSTRAINT fk_energia_interventi_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Interventi di efficientamento energetico. [AURA 0150]';

-- Verifica
SELECT 'energia_interventi' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_interventi'),
          'OK', 'MANCA') AS esito;
