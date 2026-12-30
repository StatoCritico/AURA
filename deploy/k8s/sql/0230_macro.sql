-- AURA - Macro e procedure guidate (26/12/2026, progettazione/aura_macro.md, common/macro/).
--
-- macro_procedure   macro scritte dagli utenti (le predefinite sono file del programma); `condivisa` = visibile a tutto l'ente
-- macro_esecuzioni  esecuzioni con il loro stato: si riprendono anche dopo aver chiuso il browser. Il worker le toglie dopo 90 giorni
-- macro_file        file caricati o prodotti da un'esecuzione (contenuto nell'archivio). Il worker li toglie dopo 7 giorni
--
-- vista e interno sono testi con JSON, non colonne JSON: MySQL riordina le chiavi degli oggetti JSON e l'ordine qui conta.
-- Si puo' rilanciare. Controlli finali: una riga per tabella.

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

CREATE TABLE IF NOT EXISTS macro_procedure (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    user_id        CHAR(36) NOT NULL,
    codice         VARCHAR(120) NOT NULL,
    titolo         VARCHAR(200) NOT NULL,
    sorgente       LONGTEXT NOT NULL,
    condivisa      BOOLEAN NOT NULL DEFAULT FALSE,
    creata_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornata_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_macro_procedure_codice (user_id, codice),
    KEY ix_macro_procedure_ente (ente_id, condivisa)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS macro_esecuzioni (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    user_id        CHAR(36) NOT NULL,
    codice         VARCHAR(120) NOT NULL,
    titolo         VARCHAR(200) NOT NULL,
    stato          VARCHAR(20) NOT NULL,                -- pronta, in_corso, in_attesa, da_verificare, conclusa, errore, annullata
    istruzione     INT NOT NULL DEFAULT 0,
    istruzioni     INT NOT NULL DEFAULT 0,
    vista          LONGTEXT NOT NULL,                   -- JSON: eventi, richiesta aperta, errore (cifrato)
    interno        LONGTEXT NOT NULL,                   -- JSON: contatore, variabili, pila (cifrato con CHIAVE_CIFRATURA)
    blocco         CHAR(36) NULL,                       -- chi la sta facendo avanzare
    blocco_fino    DATETIME NULL,                       -- rinnovato mentre lavora: passato = il processo e' caduto
    da_annullare   BOOLEAN NOT NULL DEFAULT FALSE,
    creata_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornata_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_macro_esecuzioni_utente (user_id, creata_il),
    KEY ix_macro_esecuzioni_ente (ente_id),
    KEY ix_macro_esecuzioni_pulizia (aggiornata_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS macro_file (
    id             CHAR(36) PRIMARY KEY,
    esecuzione_id  CHAR(36) NOT NULL,
    nome           VARCHAR(255) NOT NULL,
    mime           VARCHAR(150) NOT NULL,
    dimensione     INT NOT NULL,
    percorso       VARCHAR(255) NOT NULL,               -- relativo all'archivio (ARCHIVIO_DIR)
    caricato       BOOLEAN NOT NULL DEFAULT FALSE,      -- dall'utente; altrimenti prodotto da un'operazione
    creato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_macro_file_esecuzione (esecuzione_id),
    KEY ix_macro_file_pulizia (creato_il)
) ENGINE=InnoDB;

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_macro_collazione;
DROP PROCEDURE IF EXISTS aura_macro_fk;
DELIMITER $$
CREATE PROCEDURE aura_macro_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_macro_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_macro_collazione('macro_procedure');
CALL aura_macro_collazione('macro_esecuzioni');
CALL aura_macro_collazione('macro_file');
CALL aura_macro_fk('macro_procedure', 'fk_macro_procedure_ente', 'ente_id', 'enti');
CALL aura_macro_fk('macro_procedure', 'fk_macro_procedure_utente', 'user_id', 'users');
CALL aura_macro_fk('macro_esecuzioni', 'fk_macro_esecuzioni_ente', 'ente_id', 'enti');
CALL aura_macro_fk('macro_esecuzioni', 'fk_macro_esecuzioni_utente', 'user_id', 'users');
CALL aura_macro_fk('macro_file', 'fk_macro_file_esecuzione', 'esecuzione_id', 'macro_esecuzioni');
DROP PROCEDURE aura_macro_collazione;
DROP PROCEDURE aura_macro_fk;

-- Il permesso della voce strumenti.macro nasce da solo alla prima lettura dei gruppi (common/gruppi.py): «Usa», Visitatori «Inattivo».

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'macro_procedure' AS nome UNION ALL SELECT 'macro_esecuzioni' UNION ALL SELECT 'macro_file') t;
