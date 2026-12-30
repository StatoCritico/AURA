-- AURA - Patrimonio, padiglioni in costruzione e promemoria della fine dei lavori (30/12/2026)
--   padiglioni.in_costruzione        come sedi.in_costruzione (0231) ma per il solo padiglione: lui e cio' che gli e' collegato
--                                    restano fuori dalle rendicontazioni, la sede ci resta; predefinito 0
--   padiglioni.fine_lavori_prevista  data facoltativa: passata, AURA avvisa il RUP del cantiere
--   cantieri_avvisi                  quando l'avviso e' stato mostrato a ogni utente (common/patrimonio/cantieri.py): una riga per
--                                    utente e cantiere, con la data di fine lavori a cui si riferisce
-- Senza la tabella padiglioni (installazione senza i dati dell'ufficio tecnico, CI) crea solo cantieri_avvisi. Si puo' rilanciare.
SET NAMES utf8mb4;

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase`.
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

DROP PROCEDURE IF EXISTS aura_0232;
DELIMITER $$
CREATE PROCEDURE aura_0232()
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni') THEN
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni' AND COLUMN_NAME = 'in_costruzione') THEN
      ALTER TABLE padiglioni ADD COLUMN in_costruzione TINYINT(1) NOT NULL DEFAULT 0
        COMMENT 'Vero se il padiglione e'' in costruzione: si usa ovunque ma non entra nelle rendicontazioni' AFTER centro_costo;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni' AND COLUMN_NAME = 'fine_lavori_prevista') THEN
      ALTER TABLE padiglioni ADD COLUMN fine_lavori_prevista DATE NULL
        COMMENT 'Fine lavori prevista di un padiglione in costruzione (facoltativa)' AFTER in_costruzione;
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_0232();
DROP PROCEDURE aura_0232;

CREATE TABLE IF NOT EXISTS cantieri_avvisi (
  id            CHAR(36)     NOT NULL PRIMARY KEY,
  ente_id       CHAR(36)     NOT NULL,
  utente        VARCHAR(100) NOT NULL COMMENT 'Nome utente a cui l''avviso e'' stato mostrato',
  oggetto       VARCHAR(20)  NOT NULL COMMENT 'sede o padiglione',
  oggetto_id    BIGINT       NOT NULL COMMENT 'sedi.id o padiglioni.id',
  scadenza      DATE         NOT NULL COMMENT 'Fine lavori prevista a cui si riferisce: con una data nuova si ricomincia',
  mostrato_il   DATE         NOT NULL COMMENT 'Ultimo giorno in cui e'' comparso',
  UNIQUE KEY uq_cantieri_avvisi (ente_id, utente, oggetto, oggetto_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Promemoria della fine dei lavori gia'' mostrati. [AURA 0232]';

-- controllo (atteso OK con la tabella padiglioni; «-» su un database senza)
SELECT IF(NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni'), '-',
          IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'padiglioni'
               AND COLUMN_NAME IN ('in_costruzione', 'fine_lavori_prevista')) = 2, 'OK', 'MANCA')) AS padiglioni_in_costruzione,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cantieri_avvisi'), 'OK', 'MANCA') AS avvisi;
