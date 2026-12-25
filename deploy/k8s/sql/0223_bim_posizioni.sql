-- AURA - BIM: posizione dei modelli nel «Contesto» del visualizzatore (26/12/2026, progettazione/aura_bim.md).
--
-- bim_posizioni  una riga per modello posizionato a mano: latitudine e longitudine del punto (x, y) dell'IFC, rotazione
--                dell'asse Y dal nord (gradi, in senso orario) e quota Z dell'IFC che sta a terra. Senza riga la posizione
--                viene dall'IFC (georeferenziazione) o dalle coordinate della sede.
--
-- Dopo la 0210. Si puo' rilanciare. Controllo finale: «OK» o «MANCA».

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

CREATE TABLE IF NOT EXISTS bim_posizioni (
    modello_id     CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    x              DOUBLE NOT NULL,
    y              DOUBLE NOT NULL,
    lat            DOUBLE NOT NULL,
    lon            DOUBLE NOT NULL,
    rotazione      DOUBLE NOT NULL DEFAULT 0,
    quota          DOUBLE NOT NULL DEFAULT 0,
    aggiornato_da  VARCHAR(255) NULL,
    aggiornato_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_bim_posizioni_ente (ente_id)
) ENGINE=InnoDB;

-- Collazione come quella di enti(id) e chiavi esterne, che la vogliono uguale (come 0210); rieseguibile
DROP PROCEDURE IF EXISTS aura_bim_posizioni;
DELIMITER $$
CREATE PROCEDURE aura_bim_posizioni()
BEGIN
  DECLARE giusta VARCHAR(64);
  SELECT COLLATION_NAME INTO giusta FROM information_schema.columns
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  IF giusta IS NOT NULL AND giusta <> (SELECT COLLATION_NAME FROM information_schema.columns
       WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_posizioni' AND COLUMN_NAME = 'modello_id') THEN
    SET @aura_sql = CONCAT('ALTER TABLE bim_posizioni CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(giusta, '_', 1), ' COLLATE ', giusta);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
       AND TABLE_NAME = 'bim_posizioni' AND CONSTRAINT_NAME = 'fk_bim_posizioni_modello') THEN
    ALTER TABLE bim_posizioni ADD CONSTRAINT fk_bim_posizioni_modello FOREIGN KEY (modello_id) REFERENCES bim_modelli(id) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
       AND TABLE_NAME = 'bim_posizioni' AND CONSTRAINT_NAME = 'fk_bim_posizioni_ente') THEN
    ALTER TABLE bim_posizioni ADD CONSTRAINT fk_bim_posizioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_posizioni();
DROP PROCEDURE aura_bim_posizioni;

SELECT 'bim_posizioni' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'bim_posizioni'), 'OK', 'MANCA') AS esito;
