-- AURA - BIM: codici di locali e asset scritti nei modelli (25/12/2026, progettazione/aura_bim_2.md, common/bim/codici.py).
--
-- L'anagrafica di locali e asset resta nel gestionale tecnico dell'ente: qui non c'e' un registro.
-- bim_codici          formati dei codici, regole per classe IFC e nomi dei piani, una riga per ente (configurazione)
-- bim_codici_elenchi  ultimo elenco esportato dal gestionale, per il confronto con i modelli; di quelli superati restano
--                     nome del file, data e colonne associate, non le righe
--
-- Gli esiti del controllo sono bim_verifiche di tipo `dati` (0210): nessuna tabella nuova.
-- Tabelle nuove con chiave esterna su enti: set di caratteri e collazione della colonna enti.id.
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

DROP PROCEDURE IF EXISTS aura_0219;
DELIMITER $$
CREATE PROCEDURE aura_0219()
BEGIN
  DECLARE v_set VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  DECLARE v_coll VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT CHARACTER_SET_NAME, COLLATION_NAME INTO v_set, v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';

  SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_codici (
    ente_id        CHAR(36) NOT NULL PRIMARY KEY,
    dati           JSON NOT NULL,
    modificato_da  VARCHAR(255) NULL,
    aggiornato_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_bim_codici_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
  ) ENGINE=InnoDB DEFAULT CHARSET=', v_set, ' COLLATE=', v_coll);
  PREPARE s FROM @aura_sql; EXECUTE s; DEALLOCATE PREPARE s;

  SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_codici_elenchi (
    id             CHAR(36) NOT NULL PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    tipo           VARCHAR(10) NOT NULL COMMENT ''locali, asset'',
    nome_file      VARCHAR(255) NOT NULL,
    sha256         CHAR(64) NOT NULL,
    estratto_il    DATE NULL COMMENT ''data di esportazione dal gestionale, se indicata'',
    associazione   JSON NOT NULL COMMENT ''colonne del file associate dall''''utente: si ripropongono al prossimo file'',
    numero_righe   INT NOT NULL,
    righe          LONGTEXT NULL COMMENT ''JSON, compresso se grande; vuoto negli elenchi superati'',
    eliminato_il   DATETIME NULL,
    creato_da      VARCHAR(255) NULL,
    creato_il      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_codici_elenchi (ente_id, tipo, eliminato_il),
    CONSTRAINT fk_bim_codici_elenchi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
  ) ENGINE=InnoDB DEFAULT CHARSET=', v_set, ' COLLATE=', v_coll);
  PREPARE s FROM @aura_sql; EXECUTE s; DEALLOCATE PREPARE s;
END$$
DELIMITER ;
CALL aura_0219();
DROP PROCEDURE aura_0219;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_codici' AS nome UNION ALL SELECT 'bim_codici_elenchi') t;
