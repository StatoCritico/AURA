-- AURA - S2, registro delle attività svolte con l'IA (11/12/2026, progettazione/mikeoss_registro.md).
-- Idea presa da MikeOSS (modulo audit: filtri, pagine da 50, esportazione CSV), a parole nostre.
--
-- registro_ia: una riga per ogni attività svolta con un modello di IA (richiesta al modello interno
--   o esterno, chiamata del server MCP di AURA da un client esterno, evento di sicurezza legato all'IA,
--   pulizia del registro stesso). SOLO metadati: funzione, compito (nome del prompt o dello
--   strumento), oggetto collegato, modello, destinazione (interno/esterno), livello di riservatezza,
--   pseudonimizzazione, caratteri inviati e ricevuti, durata, esito, segnalazioni (conteggi e codici
--   in JSON). MAI il contenuto dei testi né dati personali dei documenti.
--   uscita_id: la riga collegata del registro delle uscite (riservatezza_uscite, C8) per gli invii
--   al modello esterno, così il motivo del controllo delle uscite non si duplica.
--   Visibile solo all'amministratore dell'ente (Amministrazione -> Registro IA).
-- registro_ia_enti: giorni di conservazione scelti dall'ente (NULL = 90 predefiniti, 0 = mai
--   cancellare). La pulizia la fa il worker una volta al giorno e si registra nel registro stesso.
--
-- Collazione: come la colonna enti.id (letta da information_schema), così la chiave esterna verso
-- enti funziona anche dove il database ha una collazione predefinita diversa (MySQL 8.4 con
-- utf8mb4_0900_ai_ci, MariaDB con utf8mb4_unicode_ci o utf8mb4_general_ci).
-- Nessuna chiave esterna su registro_ia (come riservatezza_uscite): la registrazione non deve mai
-- fallire. Rieseguibile.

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

DROP PROCEDURE IF EXISTS aura_0104_registro_ia;
DELIMITER $$
CREATE PROCEDURE aura_0104_registro_ia()
BEGIN
  DECLARE v_collazione VARCHAR(64) DEFAULT NULL;
  DECLARE v_set VARCHAR(64) DEFAULT NULL;
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_collazione = NULL;

  SELECT COLLATION_NAME, CHARACTER_SET_NAME INTO v_collazione, v_set
    FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id'
   LIMIT 1;
  IF v_collazione IS NULL OR v_set IS NULL THEN
    SET v_set = 'utf8mb4';
    SET v_collazione = 'utf8mb4_unicode_ci';
  END IF;

  SET @aura_sql = CONCAT(
    'CREATE TABLE IF NOT EXISTS registro_ia (',
    '  id                 BIGINT AUTO_INCREMENT PRIMARY KEY,',
    '  creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,',
    '  ente_id            CHAR(36) NULL,',
    '  utente             VARCHAR(255) NULL,',
    '  funzione           VARCHAR(40) NOT NULL,',
    '  compito            VARCHAR(80) NULL,',
    '  oggetto            VARCHAR(40) NULL,',
    '  oggetto_id         VARCHAR(64) NULL,',
    '  modello            VARCHAR(120) NULL,',
    '  provider           VARCHAR(40) NULL,',
    '  destinazione       VARCHAR(10) NULL,',
    '  livello            VARCHAR(20) NULL,',
    '  pseudonimizzato    BOOLEAN NOT NULL DEFAULT FALSE,',
    '  caratteri_inviati  INT NOT NULL DEFAULT 0,',
    '  caratteri_ricevuti INT NOT NULL DEFAULT 0,',
    '  durata_ms          INT NOT NULL DEFAULT 0,',
    '  esito              VARCHAR(20) NOT NULL,',
    '  uscita_id          BIGINT NULL,',
    '  segnalazioni       JSON NULL,',
    '  KEY ix_registro_ia_ente_data (ente_id, creato_il),',
    '  KEY ix_registro_ia_ente_utente_data (ente_id, utente, creato_il)',
    ') ENGINE=InnoDB DEFAULT CHARSET=', v_set, ' COLLATE=', v_collazione);
  PREPARE istruzione FROM @aura_sql;
  EXECUTE istruzione;
  DEALLOCATE PREPARE istruzione;

  SET @aura_sql = CONCAT(
    'CREATE TABLE IF NOT EXISTS registro_ia_enti (',
    '  ente_id              CHAR(36) PRIMARY KEY,',
    '  conservazione_giorni INT NULL,',
    '  modificata_da        VARCHAR(255) NULL,',
    '  updated_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,',
    '  CONSTRAINT fk_registro_ia_enti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE',
    ') ENGINE=InnoDB DEFAULT CHARSET=', v_set, ' COLLATE=', v_collazione);
  PREPARE istruzione FROM @aura_sql;
  EXECUTE istruzione;
  DEALLOCATE PREPARE istruzione;
  SET @aura_sql = NULL;
END$$
DELIMITER ;
CALL aura_0104_registro_ia();
DROP PROCEDURE aura_0104_registro_ia;
