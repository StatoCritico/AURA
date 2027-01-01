-- AURA - BIM: dati di un IFC corretti da Excel (31/12/2026, progettazione/aura_bim_correzioni_piante.md).
--
-- bim_correzioni  un giro di correzione: elementi e colonne scelti, Excel da compilare, Excel ricaricato, versione nuova del modello.
--                 E' anche la coda del worker (worker/src/bim_correzioni.py). Elementi, valori letti e modifiche stanno nell'archivio, in
--                 <bim>/_correzioni/<id>/; l'IFC di partenza non cambia mai.
--
-- sede_id e padiglione_id sono id delle tabelle dei dati, senza chiave esterna (vedi 0210). Dopo la 0210. Si puo' rilanciare.
-- Controllo finale: «OK» o «MANCA».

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

CREATE TABLE IF NOT EXISTS bim_correzioni (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    modello_id         CHAR(36) NOT NULL,
    versione_id        CHAR(36) NOT NULL,                -- la versione che si corregge
    titolo             VARCHAR(255) NOT NULL,
    origine            VARCHAR(20) NOT NULL DEFAULT 'filtro',   -- filtro, codici
    richiesta          JSON NOT NULL,                    -- {filtri, modo, colonne}
    elementi           INT NOT NULL DEFAULT 0,
    cartella           VARCHAR(400) NOT NULL,            -- relativa al percorso «bim»
    fase               VARCHAR(20) NOT NULL DEFAULT 'lettura',  -- lettura, da_compilare, anteprima, scrittura, fatta
    nome_file          VARCHAR(255) NULL,                -- l'Excel ricaricato
    riepilogo          JSON NULL,                        -- dell'anteprima
    svuota             TINYINT(1) NOT NULL DEFAULT 0,    -- 1 = le celle svuotate cancellano il valore
    nota               TEXT NULL,
    versione_nuova_id  CHAR(36) NULL,
    esito              JSON NULL,
    revisione          INT NOT NULL DEFAULT 1,           -- modifica concorrente
    stato              VARCHAR(20) NOT NULL DEFAULT 'in_coda',  -- in_coda, in_corso, pronto, errore
    errore             TEXT NULL,
    tentativi          INT NOT NULL DEFAULT 0,
    prossimo_il        DATETIME NULL,
    battito_il         DATETIME NULL,
    worker             VARCHAR(255) NULL,
    creato_da          VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    confermato_da      VARCHAR(255) NULL,
    confermato_il      DATETIME NULL,
    aggiornato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il       DATETIME NULL,
    KEY ix_bim_correzioni_modello (ente_id, modello_id),
    KEY ix_bim_correzioni_stato (stato, prossimo_il)
) ENGINE=InnoDB;

-- Collazione della colonna enti.id e chiavi esterne (vedi 0210)
DROP PROCEDURE IF EXISTS aura_bim_correzioni_chiavi;
DELIMITER $$
CREATE PROCEDURE aura_bim_correzioni_chiavi()
BEGIN
  DECLARE v_coll VARCHAR(64);
  DECLARE v_adesso VARCHAR(64);
  SELECT COLLATION_NAME INTO v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT COLLATION_NAME INTO v_adesso FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_correzioni' AND COLUMN_NAME = 'ente_id';
  IF v_coll IS NOT NULL AND v_coll <> v_adesso THEN
    SET @s = CONCAT('ALTER TABLE bim_correzioni CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(v_coll, '_', 1), ' COLLATE ', v_coll);
    PREPARE p FROM @s; EXECUTE p; DEALLOCATE PREPARE p;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'bim_correzioni' AND CONSTRAINT_NAME = 'fk_bim_correzioni_ente') THEN
    ALTER TABLE bim_correzioni ADD CONSTRAINT fk_bim_correzioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'bim_correzioni' AND CONSTRAINT_NAME = 'fk_bim_correzioni_modello') THEN
    ALTER TABLE bim_correzioni ADD CONSTRAINT fk_bim_correzioni_modello FOREIGN KEY (modello_id) REFERENCES bim_modelli (id) ON DELETE CASCADE;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_correzioni_chiavi();
DROP PROCEDURE aura_bim_correzioni_chiavi;

-- Controllo finale: «OK»
SELECT 'bim_correzioni' AS controllo, IF(COUNT(*) = 29 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_bim_correzioni_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_correzioni';
