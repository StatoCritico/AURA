-- AURA - BIM -> Modelli -> Rilievi (25/12/2026, progettazione/aura_bim_2.md, common/bim/nuvole.py): nuvole di punti.
--
-- bim_nuvole   un rilievo (LAS, LAZ, PLY, E57) di una sede: chi e quando, file, sfoltimento, spazio occupato, allineamento con
--              il modello; e' anche la coda delle preparazioni del worker (worker/src/bim_nuvole.py), come bim_versioni.
-- I limiti dell'ente stanno in bim_impostazioni.dati, sotto «nuvole» (nessuna colonna nuova).
--
-- sede_id e padiglione_id sono id delle tabelle dei dati, senza chiave esterna (vedi 0210). Dopo la 0210. Si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS bim_nuvole (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    sede_id            BIGINT NULL,
    padiglione_id      BIGINT NULL,
    titolo             VARCHAR(255) NOT NULL,
    data_rilievo       DATE NULL,
    eseguito_da        VARCHAR(255) NULL,                -- impresa o tecnico che ha fatto il rilievo
    note               TEXT NULL,
    nome_file          VARCHAR(255) NOT NULL,
    formato            VARCHAR(10) NOT NULL,             -- las, laz, ply, e57
    dimensione         BIGINT NOT NULL,                  -- del file di partenza
    origine_percorso   VARCHAR(1000) NULL,               -- file gia' in archivio (relativo alla radice): si legge dov'e', senza copia
    conserva_originale TINYINT(1) NOT NULL DEFAULT 1,    -- 0 = il file caricato si toglie a preparazione riuscita
    unita              VARCHAR(5) NOT NULL DEFAULT 'm',  -- m, cm, mm, ft
    asse_su            CHAR(1) NOT NULL DEFAULT 'z',     -- z, y
    passo_mm           DECIMAL(8,2) NOT NULL DEFAULT 5,  -- sfoltimento chiesto; quello applicato e' in statistiche
    cartella           VARCHAR(400) NOT NULL,            -- relativa al percorso «bim»
    impronta           CHAR(36) NULL,                    -- sottocartella dei punti preparati in uso; NULL = mai preparata
    punti_originali    BIGINT NULL,
    punti              BIGINT NULL,                      -- dopo lo sfoltimento
    spazio_originale   BIGINT NOT NULL DEFAULT 0,        -- byte occupati ora
    spazio_dati        BIGINT NOT NULL DEFAULT 0,
    avanzamento        INT NOT NULL DEFAULT 0,           -- percentuale della preparazione in corso
    statistiche        JSON NULL,
    allineamento       JSON NULL,                        -- {modo, rotazione, perno, traslazione, coppie, scarti_mm, errore_mm}; NULL = coordinate del file
    stato              VARCHAR(20) NOT NULL DEFAULT 'in_coda',  -- in_coda, in_corso, pronto, errore
    errore             TEXT NULL,
    tentativi          INT NOT NULL DEFAULT 0,
    prossimo_il        DATETIME NULL,
    battito_il         DATETIME NULL,
    worker             VARCHAR(255) NULL,
    creato_da          VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    preparata_il       DATETIME NULL,
    aggiornato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il       DATETIME NULL,
    liberata_il        DATETIME NULL,                    -- file tolti dall'archivio con «Libera lo spazio»
    KEY ix_bim_nuvole_sede (ente_id, sede_id),
    KEY ix_bim_nuvole_stato (stato, prossimo_il)
) ENGINE=InnoDB;

-- Collazione della colonna enti.id e chiave esterna (vedi 0210)
DROP PROCEDURE IF EXISTS aura_bim_nuvole_chiavi;
DELIMITER $$
CREATE PROCEDURE aura_bim_nuvole_chiavi()
BEGIN
  DECLARE v_coll VARCHAR(64);
  DECLARE v_adesso VARCHAR(64);
  SELECT COLLATION_NAME INTO v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT COLLATION_NAME INTO v_adesso FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_nuvole' AND COLUMN_NAME = 'ente_id';
  IF v_coll IS NOT NULL AND v_coll <> v_adesso THEN
    SET @s = CONCAT('ALTER TABLE bim_nuvole CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(v_coll, '_', 1), ' COLLATE ', v_coll);
    PREPARE p FROM @s; EXECUTE p; DEALLOCATE PREPARE p;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'bim_nuvole' AND CONSTRAINT_NAME = 'fk_bim_nuvole_ente') THEN
    ALTER TABLE bim_nuvole ADD CONSTRAINT fk_bim_nuvole_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_nuvole_chiavi();
DROP PROCEDURE aura_bim_nuvole_chiavi;

-- Controllo finale: «OK»
SELECT 'bim_nuvole' AS controllo, IF(COUNT(*) = 37 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_bim_nuvole_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_nuvole';
