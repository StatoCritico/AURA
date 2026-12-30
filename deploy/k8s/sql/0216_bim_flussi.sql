-- AURA - BIM: note di versione, segnalazioni, avvisi, revisione e approvazione (25/12/2026, progettazione/aura_bim_2.md,
-- common/bim/{flussi,avvisi,modelli_flussi}.py). Va eseguita dopo la 0210.
--
-- bim_versioni                 + nota, nota_da, nota_il: che cosa cambia in questa versione
-- bim_segnalazioni             + assegnato_id (utente di AURA; assegnato_a resta il nome, per il BCF), tavola {tavola_id, x, y}
-- bim_segnalazioni_storico     chi ha cambiato che cosa, quando, da, a
-- bim_segnalazioni_documenti   file dell'archivio dell'ente collegati e allegati caricati (<bim>/_segnalazioni/<id>/)
-- bim_avvisi                   coda degli avvisi per persona: il worker li raggruppa e usa la posta dell'ente (notifiche_email)
-- bim_avvisi_preferenze        chi li ha spenti (senza riga: accesi)
-- bim_approvazioni             stato di una versione o di una serie di tavole (senza riga: in lavorazione)
-- bim_approvazioni_registro    i passaggi: due trigger rifiutano modifiche ed eliminazioni
--
-- user_id, verifica_id, approva_id, assegnato_id sono id di `users`, senza chiave esterna: togliendo un utente la storia resta.
-- Collazione delle tabelle nuove uguale a quella di enti.id. Si puo' rilanciare. Controlli finali: tutte «OK».

-- Se AURA tiene occupata una tabella ci si ferma dopo un minuto con «Lock wait timeout» (e non si blocca AURA): rilanciare il file.
SET SESSION lock_wait_timeout = 60;

-- Sicurezza: va eseguito sul database di AURA, mai sul database `nocobase`.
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

-- I trigger che proteggono il registro delle approvazioni: se l'utente non li puo' creare ci si ferma qui, prima di toccare qualcosa (e senza togliere
-- quelli che ci sono gia'). Con il log binario acceso MySQL vuole il privilegio SUPER o log_bin_trust_function_creators = 1.
DROP PROCEDURE IF EXISTS aura_puo_creare_trigger;
DELIMITER $$
CREATE PROCEDURE aura_puo_creare_trigger() SQL SECURITY INVOKER
BEGIN
  DECLARE chi VARCHAR(400) DEFAULT CONCAT('''', SUBSTRING_INDEX(CURRENT_USER(), '@', 1), '''@''', SUBSTRING_INDEX(CURRENT_USER(), '@', -1), '''');
  IF CURRENT_ROLE() = 'NONE' THEN   -- i privilegi avuti da un ruolo qui non si leggono: in quel caso decide MySQL, alla fine
    IF NOT EXISTS (SELECT 1 FROM information_schema.USER_PRIVILEGES WHERE GRANTEE = chi AND PRIVILEGE_TYPE = 'TRIGGER')
       AND NOT EXISTS (SELECT 1 FROM information_schema.SCHEMA_PRIVILEGES WHERE GRANTEE = chi AND PRIVILEGE_TYPE = 'TRIGGER' AND DATABASE() LIKE TABLE_SCHEMA)
       AND NOT EXISTS (SELECT 1 FROM information_schema.TABLE_PRIVILEGES WHERE GRANTEE = chi AND PRIVILEGE_TYPE = 'TRIGGER' AND TABLE_SCHEMA = DATABASE()) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Questo utente MySQL non puo'' creare trigger (privilegio TRIGGER): rilanciare il file con root';
    END IF;
    IF @@GLOBAL.log_bin AND NOT @@GLOBAL.log_bin_trust_function_creators
       AND NOT EXISTS (SELECT 1 FROM information_schema.USER_PRIVILEGES WHERE GRANTEE = chi AND PRIVILEGE_TYPE = 'SUPER') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Log binario acceso: rilanciare il file con root, o dopo SET GLOBAL log_bin_trust_function_creators=1 (dato da root)';
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_puo_creare_trigger();
DROP PROCEDURE aura_puo_creare_trigger;

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE `', tabella, '` ADD COLUMN `', colonna, '` ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_aggiungi_colonna('bim_versioni', 'nota', 'TEXT NULL AFTER cartella');
CALL aura_aggiungi_colonna('bim_versioni', 'nota_da', 'VARCHAR(255) NULL AFTER nota');
CALL aura_aggiungi_colonna('bim_versioni', 'nota_il', 'DATETIME NULL AFTER nota_da');
CALL aura_aggiungi_colonna('bim_segnalazioni', 'assegnato_id', 'CHAR(36) NULL AFTER assegnato_a');
CALL aura_aggiungi_colonna('bim_segnalazioni', 'tavola', 'JSON NULL AFTER assegnato_id');
DROP PROCEDURE aura_aggiungi_colonna;

CREATE TABLE IF NOT EXISTS bim_segnalazioni_storico (
    id                BIGINT AUTO_INCREMENT PRIMARY KEY,
    segnalazione_id   CHAR(36) NOT NULL,
    campo             VARCHAR(30) NOT NULL,             -- titolo, stato, assegnato_a...; documento
    prima             TEXT NULL,
    dopo              TEXT NULL,
    utente            VARCHAR(255) NULL,
    quando            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_segnalazioni_storico (segnalazione_id, id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_segnalazioni_documenti (
    id                CHAR(36) PRIMARY KEY,
    segnalazione_id   CHAR(36) NOT NULL,
    origine           VARCHAR(10) NOT NULL,             -- archivio (il file resta dov'e'), allegato (caricato)
    nome              VARCHAR(255) NOT NULL,
    tipo              VARCHAR(100) NOT NULL,
    dimensione        BIGINT NULL,
    sha256            CHAR(64) NULL,                    -- solo gli allegati
    percorso          VARCHAR(1000) NOT NULL,           -- archivio: dalla radice; allegato: dalla cartella «bim»
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_segnalazioni_documenti (segnalazione_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_avvisi (
    id                BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    user_id           CHAR(36) NOT NULL,
    tipo              VARCHAR(40) NOT NULL,             -- assegnazione, stato, da_verificare, commento, scadenza, approvazione...
    titolo            VARCHAR(500) NOT NULL,
    testo             TEXT NOT NULL,
    scheda            VARCHAR(100) NULL,                -- scheda della voce BIM da aprire
    oggetto_id        VARCHAR(100) NULL,
    chiave            VARCHAR(191) NULL,                -- avvisi che si danno una volta sola
    stato             VARCHAR(15) NOT NULL DEFAULT 'in_coda',  -- in_coda, inviato (alla posta), non_inviato
    motivo            VARCHAR(255) NULL,
    prossimo_il       DATETIME NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    chiuso_il         DATETIME NULL,
    UNIQUE KEY uq_bim_avvisi_chiave (chiave),
    KEY ix_bim_avvisi_coda (stato, user_id),
    KEY ix_bim_avvisi_ente (ente_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_avvisi_preferenze (
    user_id           CHAR(36) PRIMARY KEY,
    attivi            BOOLEAN NOT NULL DEFAULT TRUE,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_approvazioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    oggetto_tipo      VARCHAR(20) NOT NULL,             -- versione, serie
    oggetto_id        CHAR(36) NOT NULL,
    gruppo            CHAR(36) NOT NULL,                -- il modello della versione, o la serie
    ordine            INT NOT NULL DEFAULT 0,           -- numero della versione
    stato             VARCHAR(20) NOT NULL,             -- in_lavorazione, condivisa, in_verifica, approvata, respinta, superata
    verifica_id       CHAR(36) NULL,
    approva_id        CHAR(36) NULL,
    verificata_il     DATETIME NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_approvazioni (oggetto_tipo, oggetto_id),
    KEY ix_bim_approvazioni_gruppo (ente_id, oggetto_tipo, gruppo)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_approvazioni_registro (
    id                BIGINT AUTO_INCREMENT PRIMARY KEY,
    approvazione_id   CHAR(36) NOT NULL,
    azione            VARCHAR(20) NOT NULL,
    da                VARCHAR(20) NOT NULL,
    a                 VARCHAR(20) NOT NULL,
    user_id           CHAR(36) NULL,
    utente            VARCHAR(255) NOT NULL,            -- il nome di allora
    nota              TEXT NULL,
    persone           VARCHAR(600) NULL,                -- chi deve verificare e approvare, quando si manda in verifica
    quando            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_approvazioni_registro (approvazione_id, id)
) ENGINE=InnoDB;

DROP PROCEDURE IF EXISTS aura_flussi_collazione;
DROP PROCEDURE IF EXISTS aura_flussi_fk;
DELIMITER $$
CREATE PROCEDURE aura_flussi_collazione(IN tabella VARCHAR(64))
BEGIN
  DECLARE voluta VARCHAR(64);
  DECLARE attuale VARCHAR(64);
  SELECT COLLATION_NAME INTO voluta FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT TABLE_COLLATION INTO attuale FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella;
  IF voluta <> attuale THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(voluta, '_', 1), ' COLLATE ', voluta);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
CREATE PROCEDURE aura_flussi_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_flussi_collazione('bim_segnalazioni_storico');
CALL aura_flussi_collazione('bim_segnalazioni_documenti');
CALL aura_flussi_collazione('bim_avvisi');
CALL aura_flussi_collazione('bim_avvisi_preferenze');
CALL aura_flussi_collazione('bim_approvazioni');
CALL aura_flussi_collazione('bim_approvazioni_registro');
CALL aura_flussi_fk('bim_segnalazioni_storico', 'fk_bim_segnalazioni_storico', 'segnalazione_id', 'bim_segnalazioni');
CALL aura_flussi_fk('bim_segnalazioni_documenti', 'fk_bim_segnalazioni_documenti', 'segnalazione_id', 'bim_segnalazioni');
CALL aura_flussi_fk('bim_avvisi', 'fk_bim_avvisi_ente', 'ente_id', 'enti');
CALL aura_flussi_fk('bim_approvazioni', 'fk_bim_approvazioni_ente', 'ente_id', 'enti');
CALL aura_flussi_fk('bim_approvazioni_registro', 'fk_bim_approvazioni_registro', 'approvazione_id', 'bim_approvazioni');
DROP PROCEDURE aura_flussi_collazione;
DROP PROCEDURE aura_flussi_fk;

-- Il registro si aggiunge soltanto (l'eliminazione di un ente, a cascata, non passa dai trigger)
DROP TRIGGER IF EXISTS trg_bim_approvazioni_registro_upd;
DROP TRIGGER IF EXISTS trg_bim_approvazioni_registro_del;
DELIMITER $$
CREATE TRIGGER trg_bim_approvazioni_registro_upd BEFORE UPDATE ON bim_approvazioni_registro FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Il registro delle approvazioni non si modifica'$$
CREATE TRIGGER trg_bim_approvazioni_registro_del BEFORE DELETE ON bim_approvazioni_registro FOR EACH ROW
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Dal registro delle approvazioni non si elimina'$$
DELIMITER ;

-- Controlli finali: tutte «OK»
SELECT t.nome AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_segnalazioni_storico' AS nome UNION ALL SELECT 'bim_segnalazioni_documenti' UNION ALL SELECT 'bim_avvisi'
      UNION ALL SELECT 'bim_avvisi_preferenze' UNION ALL SELECT 'bim_approvazioni' UNION ALL SELECT 'bim_approvazioni_registro') t
UNION ALL SELECT 'colonne nuove', IF(COUNT(*) = 5, 'OK', 'MANCA') FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND ((TABLE_NAME = 'bim_versioni' AND COLUMN_NAME IN ('nota', 'nota_da', 'nota_il'))
    OR (TABLE_NAME = 'bim_segnalazioni' AND COLUMN_NAME IN ('assegnato_id', 'tavola')))
UNION ALL SELECT 'registro immutabile', IF(COUNT(*) = 2, 'OK', 'MANCA') FROM information_schema.TRIGGERS
 WHERE TRIGGER_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE = 'bim_approvazioni_registro';
