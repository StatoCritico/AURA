-- AURA - BIM, archivio degli IDS e controlli automatici (25/12/2026, progettazione/aura_bim_2.md, common/bim/ids.py e
-- common/bim/automazioni.py). Dopo la 0210.
--
-- bim_ids                     requisiti informativi dell'ente (IDS 1.0 di buildingSMART): titolo e note
-- bim_ids_versioni            i file .ids, com'erano, uno per versione
-- bim_automazioni             che cosa controllare quando arriva una versione nuova di un modello
-- bim_automazioni_seguaci     chi vuole l'avviso, e quando (sempre o solo con problemi nuovi)
-- bim_automazioni_esecuzioni  registro: e' anche la coda del worker; «chiave» unica = una sola esecuzione per versione
--
-- sede_id, modello_id, versione_id e user_id sono senza chiave esterna: il registro resta leggibile anche dopo.
-- Collazione: quella della colonna enti.id, come nella 0210.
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

CREATE TABLE IF NOT EXISTS bim_ids (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    titolo            VARCHAR(255) NOT NULL,
    note              TEXT NULL,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME NULL,
    KEY ix_bim_ids_ente (ente_id, eliminato_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ids_versioni (
    id                CHAR(36) PRIMARY KEY,
    ids_id            CHAR(36) NOT NULL,
    numero            INT NOT NULL,
    nome_file         VARCHAR(255) NOT NULL,
    sha256            CHAR(64) NOT NULL,                -- del file com'e' arrivato
    dimensione        INT NOT NULL,                     -- idem
    contenuto         LONGBLOB NOT NULL,                -- il file, compresso con gzip (al massimo 10 MB prima)
    riassunto         JSON NOT NULL,                    -- titolo, autore, quante specifiche, impronta delle specifiche
    nota              TEXT NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_ids_versioni (ids_id, numero)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_automazioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    titolo            VARCHAR(255) NOT NULL,
    sede_id           BIGINT NULL,                      -- con modello_id vuoto: tutti i modelli della sede
    modello_id        CHAR(36) NULL,                    -- vuoti tutti e due: tutti i modelli dell'ente
    passi             JSON NOT NULL,                    -- {confronto, ontologia, codici, solo_cambiati, matrici:[id], ids:[id]}
    segnalazioni      BOOLEAN NOT NULL DEFAULT FALSE,   -- crea una segnalazione per ogni gruppo di interferenze nuove
    attiva            BOOLEAN NOT NULL DEFAULT TRUE,
    attiva_dal        DATETIME NULL,                    -- vale per le versioni caricate da qui in poi
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NULL,
    KEY ix_bim_automazioni_ente (ente_id, attiva)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_automazioni_seguaci (
    automazione_id    CHAR(36) NOT NULL,
    user_id           CHAR(36) NOT NULL,
    quando            VARCHAR(20) NOT NULL DEFAULT 'problemi',  -- tutte, problemi
    PRIMARY KEY (automazione_id, user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_automazioni_esecuzioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    automazione_id    CHAR(36) NOT NULL,
    versione_id       CHAR(36) NOT NULL,
    chiave            VARCHAR(80) NOT NULL,             -- l'id della versione, o «utente:...» per «Esegui adesso»
    origine           VARCHAR(20) NOT NULL DEFAULT 'versione',  -- versione, utente
    stato             VARCHAR(20) NOT NULL DEFAULT 'in_coda',   -- in_coda, in_corso, finita, errore
    passi             JSON NULL,                        -- [{tipo, titolo, stato, esito, verifiche:[id], problemi, nuovi}]
    problemi          INT NULL,
    nuovi             INT NULL,
    segnalazioni      JSON NULL,                        -- create da questa esecuzione: [{id, numero, titolo, interferenze}]
    errore            TEXT NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finita_il         DATETIME NULL,
    UNIQUE KEY uq_bim_automazioni_esecuzioni (automazione_id, chiave),
    KEY ix_bim_automazioni_esecuzioni_stato (stato, creato_il),
    KEY ix_bim_automazioni_esecuzioni_ente (ente_id, creato_il)
) ENGINE=InnoDB;

-- collazione delle colonne di testo e chiavi esterne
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
CALL aura_bim_collazione('bim_ids');
CALL aura_bim_collazione('bim_ids_versioni');
CALL aura_bim_collazione('bim_automazioni');
CALL aura_bim_collazione('bim_automazioni_seguaci');
CALL aura_bim_collazione('bim_automazioni_esecuzioni');
CALL aura_bim_fk('bim_ids', 'fk_bim_ids_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_ids_versioni', 'fk_bim_ids_versioni_ids', 'ids_id', 'bim_ids');
CALL aura_bim_fk('bim_automazioni', 'fk_bim_automazioni_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_automazioni_seguaci', 'fk_bim_automazioni_seguaci', 'automazione_id', 'bim_automazioni');
CALL aura_bim_fk('bim_automazioni_esecuzioni', 'fk_bim_automazioni_esecuzioni_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_automazioni_esecuzioni', 'fk_bim_automazioni_esecuzioni_aut', 'automazione_id', 'bim_automazioni');
DROP PROCEDURE aura_bim_collazione;
DROP PROCEDURE aura_bim_fk;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_ids' AS nome UNION ALL SELECT 'bim_ids_versioni' UNION ALL SELECT 'bim_automazioni' UNION ALL SELECT 'bim_automazioni_seguaci' UNION ALL SELECT 'bim_automazioni_esecuzioni') t;
