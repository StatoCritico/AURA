-- AURA - BIM: piante DXF sotto il modello (31/12/2026, progettazione/aura_bim_correzioni_piante.md).
--
-- bim_piante   un disegno DXF di una sede e di un piano, da vedere nel visualizzatore alla quota del piano: file, unita' di misura, layer,
--              aspetto, posizione. E' anche la coda della lettura (worker/src/bim_piante.py). I file stanno in <bim>/_piante/<id>/.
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

CREATE TABLE IF NOT EXISTS bim_piante (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    sede_id            BIGINT NOT NULL,
    padiglione_id      BIGINT NULL,
    titolo             VARCHAR(255) NOT NULL,
    piano              VARCHAR(255) NULL,                -- il nome del piano nell'IFC, se scelto da un modello
    quota              DOUBLE NOT NULL DEFAULT 0,        -- metri, coordinate dell'IFC
    note               TEXT NULL,
    nome_file          VARCHAR(255) NOT NULL,
    dimensione         BIGINT NOT NULL,
    sha256             CHAR(64) NOT NULL,
    origine_percorso   VARCHAR(1000) NULL,               -- da dove si e' copiata, se era gia' nell'archivio
    cartella           VARCHAR(400) NOT NULL,            -- relativa al percorso «bim»
    unita_file         VARCHAR(5) NULL,                  -- scritta nel file; NULL = il file non la dice
    unita              VARCHAR(5) NULL,                  -- quella usata: mm, cm, dm, m, in, ft
    layer              JSON NULL,                        -- [{nome, colore, spento, linee, testi}]
    aspetto            JSON NULL,                        -- {colore, opacita, layer_spenti, testi, davanti}
    posizione          JSON NULL,                        -- {rotazione, scala, traslazione, punti…}; NULL = coordinate del file
    statistiche        JSON NULL,
    impronta           CHAR(36) NULL,                    -- sottocartella del disegno preparato; NULL = mai letto
    revisione          INT NOT NULL DEFAULT 1,           -- modifica concorrente
    stato              VARCHAR(20) NOT NULL DEFAULT 'in_coda',  -- in_coda, in_corso, pronto, errore
    errore             TEXT NULL,
    tentativi          INT NOT NULL DEFAULT 0,
    prossimo_il        DATETIME NULL,
    battito_il         DATETIME NULL,
    worker             VARCHAR(255) NULL,
    creato_da          VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da      VARCHAR(255) NULL,
    aggiornato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il       DATETIME NULL,
    KEY ix_bim_piante_sede (ente_id, sede_id),
    KEY ix_bim_piante_stato (stato, prossimo_il)
) ENGINE=InnoDB;

-- Collazione della colonna enti.id e chiavi esterne (vedi 0210)
DROP PROCEDURE IF EXISTS aura_bim_piante_chiavi;
DELIMITER $$
CREATE PROCEDURE aura_bim_piante_chiavi()
BEGIN
  DECLARE v_coll VARCHAR(64);
  DECLARE v_adesso VARCHAR(64);
  SELECT COLLATION_NAME INTO v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT COLLATION_NAME INTO v_adesso FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_piante' AND COLUMN_NAME = 'ente_id';
  IF v_coll IS NOT NULL AND v_coll <> v_adesso THEN
    SET @s = CONCAT('ALTER TABLE bim_piante CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(v_coll, '_', 1), ' COLLATE ', v_coll);
    PREPARE p FROM @s; EXECUTE p; DEALLOCATE PREPARE p;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'bim_piante' AND CONSTRAINT_NAME = 'fk_bim_piante_ente') THEN
    ALTER TABLE bim_piante ADD CONSTRAINT fk_bim_piante_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_piante_chiavi();
DROP PROCEDURE aura_bim_piante_chiavi;

-- Controllo finale: «OK»
SELECT 'bim_piante' AS controllo, IF(COUNT(*) = 32 AND EXISTS (
         SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'fk_bim_piante_ente'),
       'OK', 'MANCA') AS esito
  FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_piante';
