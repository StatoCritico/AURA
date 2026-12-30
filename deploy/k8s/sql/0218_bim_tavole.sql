-- AURA - BIM, serie di tavole (25/12/2026, progettazione/aura_bim_2.md, common/bim/tavole.py): fogli dello spazio carta
-- raccolti in serie, cartigli dell'ente, revisioni emesse (con il PDF nell'archivio BIM), registro delle stampe.
--
-- bim_cartigli             cartigli dell'ente (il contenuto e' il JSON «Cartiglio» di bim/src/web/dati/foglio.ts)
-- bim_tavole_serie         una serie di tavole di una sede, con il contratto facoltativo; lo stato di approvazione sta in
--                          bim_approvazioni (0216, oggetto_tipo = 'serie')
-- bim_tavole               una tavola: il foglio (JSON «Foglio»), numero e ordine nella serie. aggiornato_il ha i microsecondi:
--                          serve ad accorgersi che un altro l'ha cambiata nel frattempo
-- bim_tavole_revisioni     le emissioni: foglio, cartiglio e PDF di allora (percorso e SHA-256). Solo inserimenti: due trigger
--                          rifiutano modifiche ed eliminazioni
-- bim_stampe, bim_stampe_tavole  registro delle stampe e delle emissioni, tavola per tavola
--
-- sede_id e contratto_id: id delle tabelle dei dati, SENZA chiave esterna (vedi 0210). Collazione: quella di enti.id.
-- Si puo' rilanciare. Controlli finali: una riga per tabella con «OK» o «MANCA».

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

-- I trigger che proteggono le revisioni emesse: se l'utente non li puo' creare ci si ferma qui, prima di toccare qualcosa (e senza togliere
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

CREATE TABLE IF NOT EXISTS bim_cartigli (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    nome              VARCHAR(255) NOT NULL,
    dati              JSON NOT NULL,
    predefinito       TINYINT(1) NOT NULL DEFAULT 0,    -- quello proposto per le serie nuove: uno solo per ente
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME(6) NOT NULL,
    KEY ix_bim_cartigli_ente (ente_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_tavole_serie (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NOT NULL,
    contratto_id      BIGINT NULL,
    codice            VARCHAR(40) NULL,                 -- es. «PE-ARCH»
    titolo            VARCHAR(255) NOT NULL,
    disciplina        VARCHAR(20) NOT NULL DEFAULT 'altro',
    cartiglio_id      CHAR(36) NULL,                    -- quello delle tavole nuove; NULL = cartiglio di AURA
    indici            VARCHAR(10) NOT NULL DEFAULT 'numeri',   -- numeri (00, 01...) o lettere (A, B...)
    campi             JSON NULL,                        -- valori del cartiglio uguali per tutta la serie (progettista...)
    note              TEXT NULL,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_bim_tavole_serie_sede (ente_id, sede_id),
    KEY ix_bim_tavole_serie_contratto (ente_id, contratto_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_tavole (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    serie_id          CHAR(36) NOT NULL,
    numero            VARCHAR(40) NOT NULL,             -- es. «A-101»
    numero_vivo       VARCHAR(40) NULL,                 -- = numero; NULL dopo l'eliminazione: il numero si puo' riusare
    titolo            VARCHAR(255) NOT NULL,
    ordine            INT NOT NULL,
    formato           VARCHAR(40) NOT NULL DEFAULT '',  -- dal foglio, per gli elenchi
    scale             VARCHAR(120) NOT NULL DEFAULT '',
    foglio            JSON NOT NULL,
    miniatura         MEDIUMTEXT NULL,                  -- PNG in base64, data dal visualizzatore
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME(6) NOT NULL,
    UNIQUE KEY uq_bim_tavole_numero (serie_id, numero_vivo),
    KEY ix_bim_tavole_ordine (serie_id, ordine),
    KEY ix_bim_tavole_ente (ente_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_stampe (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    scopo             VARCHAR(20) NOT NULL DEFAULT 'stampa',   -- stampa, emissione
    sorgente          VARCHAR(20) NOT NULL DEFAULT 'attuale',  -- attuale (ricalcolata), emessa (dai PDF in archivio)
    opzioni           JSON NOT NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'aperta',   -- aperta, in_corso, pronta, errore, emessa, annullata
    totale            INT NOT NULL DEFAULT 0,
    riuscite          INT NOT NULL DEFAULT 0,
    file              JSON NULL,                        -- [{nome, percorso, dimensione, sha256, pagine}]
    errore            TEXT NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    battito_il        DATETIME NULL,
    finita_il         DATETIME NULL,
    file_tolti_il     DATETIME NULL,                    -- i PDF delle stampe si tengono pochi giorni, la riga resta
    KEY ix_bim_stampe_ente (ente_id, creato_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_stampe_tavole (
    stampa_id         CHAR(36) NOT NULL,
    tavola_id         CHAR(36) NOT NULL,
    posizione         INT NOT NULL,
    numero            VARCHAR(40) NOT NULL,
    titolo            VARCHAR(255) NOT NULL,
    indice            VARCHAR(10) NULL,                 -- revisione stampata o da emettere
    revisione_id      CHAR(36) NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'da_fare',  -- da_fare, fatta, errore
    errore            TEXT NULL,
    dimensione        BIGINT NULL,
    sha256            CHAR(64) NULL,
    foglio_del        DATETIME(6) NULL,                 -- aggiornato_il del foglio disegnato
    PRIMARY KEY (stampa_id, tavola_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_tavole_revisioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    tavola_id         CHAR(36) NOT NULL,
    indice            VARCHAR(10) NOT NULL,
    ordine            INT NOT NULL,                     -- 1..n per tavola
    descrizione       VARCHAR(500) NOT NULL,
    data              DATE NOT NULL,
    autore            VARCHAR(255) NOT NULL,            -- il nome di allora
    numero            VARCHAR(40) NOT NULL,
    titolo            VARCHAR(255) NOT NULL,
    formato           VARCHAR(40) NOT NULL DEFAULT '',
    scale             VARCHAR(120) NOT NULL DEFAULT '',
    stato_serie       VARCHAR(20) NOT NULL DEFAULT 'in_lavorazione',
    foglio            JSON NOT NULL,
    contorno          JSON NOT NULL,                    -- cartiglio e valori di allora
    percorso          VARCHAR(400) NOT NULL,            -- relativo al percorso «bim»
    dimensione        BIGINT NOT NULL,
    sha256            CHAR(64) NOT NULL,
    stampa_id         CHAR(36) NULL,
    emessa_da         VARCHAR(255) NULL,
    emessa_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_tavole_revisioni (tavola_id, indice),
    KEY ix_bim_tavole_revisioni_ente (ente_id, emessa_il)
) ENGINE=InnoDB;

DROP PROCEDURE IF EXISTS aura_bim_collazione;
DROP PROCEDURE IF EXISTS aura_bim_fk;
DELIMITER $$
CREATE PROCEDURE aura_bim_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_bim_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_collazione('bim_cartigli');
CALL aura_bim_collazione('bim_tavole_serie');
CALL aura_bim_collazione('bim_tavole');
CALL aura_bim_collazione('bim_stampe');
CALL aura_bim_collazione('bim_stampe_tavole');
CALL aura_bim_collazione('bim_tavole_revisioni');
CALL aura_bim_fk('bim_cartigli', 'fk_bim_cartigli_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_tavole_serie', 'fk_bim_tavole_serie_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_tavole', 'fk_bim_tavole_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_tavole', 'fk_bim_tavole_serie', 'serie_id', 'bim_tavole_serie');
CALL aura_bim_fk('bim_stampe', 'fk_bim_stampe_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_stampe_tavole', 'fk_bim_stampe_tavole_stampa', 'stampa_id', 'bim_stampe');
CALL aura_bim_fk('bim_tavole_revisioni', 'fk_bim_tavole_revisioni_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_tavole_revisioni', 'fk_bim_tavole_revisioni_tavola', 'tavola_id', 'bim_tavole');
DROP PROCEDURE aura_bim_collazione;
DROP PROCEDURE aura_bim_fk;

-- Una revisione emessa non cambia piu' (l'eliminazione a cascata dell'intero ente non passa dai trigger).
DROP TRIGGER IF EXISTS trg_bim_tavole_revisioni_upd;
DROP TRIGGER IF EXISTS trg_bim_tavole_revisioni_del;
DELIMITER $$
CREATE TRIGGER trg_bim_tavole_revisioni_upd BEFORE UPDATE ON bim_tavole_revisioni FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Le revisioni emesse non si modificano';
END$$
CREATE TRIGGER trg_bim_tavole_revisioni_del BEFORE DELETE ON bim_tavole_revisioni FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Le revisioni emesse non si eliminano';
END$$
DELIMITER ;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_cartigli' AS nome UNION ALL SELECT 'bim_tavole_serie' UNION ALL SELECT 'bim_tavole' UNION ALL SELECT 'bim_stampe' UNION ALL SELECT 'bim_stampe_tavole' UNION ALL SELECT 'bim_tavole_revisioni') t
UNION ALL
SELECT 'trigger di bim_tavole_revisioni', IF(COUNT(*) = 2, 'OK', 'MANCA') FROM information_schema.TRIGGERS
 WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME IN ('trg_bim_tavole_revisioni_upd', 'trg_bim_tavole_revisioni_del');
