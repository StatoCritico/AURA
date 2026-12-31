-- AURA - Manutenzione, impianti di ogni pratica INAIL (31/12/2026)
--   mt_inail_impianti             legame fra pratiche e impianti: una pratica ha uno o piu' impianti della stessa tipologia e della sua
--                                 sede, un impianto puo' stare in piu' pratiche (common/manutenzione/inail_impianti.py)
--   mt_inail_pratiche.n_impianti  quanti impianti ha la pratica (lo scrive AURA)
--   mt_ped, mt_sollevamento, mt_terra: la colonna pratica_inail_id (0234) passa nella tabella nuova e si toglie; ci passano anche
--                                 gli impianti termici da cui AURA aveva creato la pratica
-- Dopo la 0234. Senza le tabelle di Manutenzione non fa nulla. Si puo' rilanciare. Con API e worker fermi.
SET NAMES utf8mb4;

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

DROP PROCEDURE IF EXISTS aura_0235;
DELIMITER $$
CREATE PROCEDURE aura_0235()
aura: BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_pratiche') THEN
    LEAVE aura;
  END IF;

  CREATE TABLE IF NOT EXISTS mt_inail_impianti (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    pratica_id BIGINT UNSIGNED NOT NULL COMMENT 'Pratica INAIL',
    tabella VARCHAR(40) NOT NULL COMMENT 'Registro dell''impianto: mt_ped, mt_sollevamento, mt_terra, mt_criter_impianti...',
    impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Riga del registro',
    uuid CHAR(36) NOT NULL DEFAULT (UUID()),
    valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
    valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
    origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
    creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    creato_da VARCHAR(60) NULL,
    modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
    modificato_da VARCHAR(60) NULL,
    note TEXT NULL,
    PRIMARY KEY (id),
    KEY ix_mt_inail_impianti_pratica_id (pratica_id),
    KEY ix_mt_inail_impianti_impianto (tabella, impianto_id),
    CONSTRAINT fk_mt_inail_impianti_pratica_id FOREIGN KEY (pratica_id) REFERENCES mt_inail_pratiche (id)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Impianti di ogni pratica INAIL [AURA 0235]';

  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_pratiche' AND COLUMN_NAME = 'n_impianti') THEN
    ALTER TABLE mt_inail_pratiche ADD COLUMN n_impianti INT NOT NULL DEFAULT 0 COMMENT 'Impianti collegati (lo scrive AURA)' AFTER protocollo;
    IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_criter_impianti') THEN
      INSERT INTO mt_inail_impianti (pratica_id, tabella, impianto_id, origine, creato_da)
        SELECT p.id, 'mt_criter_impianti', i.id, 'aura', p.creato_da FROM mt_inail_pratiche p
        JOIN mt_criter_impianti i ON i.id = p.impianto_termico_id AND i.sede_id = p.sede_id AND i.valido_al IS NULL
        WHERE p.valido_al IS NULL AND p.riguarda = 'riscaldamento ad acqua calda';
    END IF;
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_ped' AND COLUMN_NAME = 'pratica_inail_id') THEN
    INSERT INTO mt_inail_impianti (pratica_id, tabella, impianto_id, origine, creato_da)
      SELECT i.pratica_inail_id, 'mt_ped', i.id, 'aura', i.creato_da FROM mt_ped i
      WHERE i.pratica_inail_id IS NOT NULL AND i.valido_al IS NULL
        AND NOT EXISTS (SELECT 1 FROM mt_inail_impianti x WHERE x.pratica_id = i.pratica_inail_id AND x.tabella = 'mt_ped' AND x.impianto_id = i.id);
    ALTER TABLE mt_ped DROP FOREIGN KEY fk_mt_ped_pratica_inail_id;
    ALTER TABLE mt_ped DROP KEY ix_mt_ped_pratica_inail_id, DROP COLUMN pratica_inail_id;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_sollevamento' AND COLUMN_NAME = 'pratica_inail_id') THEN
    INSERT INTO mt_inail_impianti (pratica_id, tabella, impianto_id, origine, creato_da)
      SELECT i.pratica_inail_id, 'mt_sollevamento', i.id, 'aura', i.creato_da FROM mt_sollevamento i
      WHERE i.pratica_inail_id IS NOT NULL AND i.valido_al IS NULL
        AND NOT EXISTS (SELECT 1 FROM mt_inail_impianti x WHERE x.pratica_id = i.pratica_inail_id AND x.tabella = 'mt_sollevamento' AND x.impianto_id = i.id);
    ALTER TABLE mt_sollevamento DROP FOREIGN KEY fk_mt_sollevamento_pratica_inail_id;
    ALTER TABLE mt_sollevamento DROP KEY ix_mt_sollevamento_pratica_inail_id, DROP COLUMN pratica_inail_id;
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_terra' AND COLUMN_NAME = 'pratica_inail_id') THEN
    INSERT INTO mt_inail_impianti (pratica_id, tabella, impianto_id, origine, creato_da)
      SELECT i.pratica_inail_id, 'mt_terra', i.id, 'aura', i.creato_da FROM mt_terra i
      WHERE i.pratica_inail_id IS NOT NULL AND i.valido_al IS NULL
        AND NOT EXISTS (SELECT 1 FROM mt_inail_impianti x WHERE x.pratica_id = i.pratica_inail_id AND x.tabella = 'mt_terra' AND x.impianto_id = i.id);
    ALTER TABLE mt_terra DROP FOREIGN KEY fk_mt_terra_pratica_inail_id;
    ALTER TABLE mt_terra DROP KEY ix_mt_terra_pratica_inail_id, DROP COLUMN pratica_inail_id;
  END IF;

  UPDATE mt_inail_pratiche p SET p.modificato_il = p.modificato_il,
    p.n_impianti = (SELECT COUNT(*) FROM mt_inail_impianti x WHERE x.pratica_id = p.id AND x.valido_al IS NULL);
END$$
DELIMITER ;
CALL aura_0235();
DROP PROCEDURE aura_0235;

-- controllo (atteso OK e 0; «-» su un database senza le tabelle)
SELECT IF((SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_pratiche') = 0, '-',
          IF((SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_impianti') = 1
             AND (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_inail_pratiche'
                  AND COLUMN_NAME = 'n_impianti') = 1, 'OK', 'MANCA')) AS impianti_delle_pratiche,
       (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'pratica_inail_id') AS colonne_vecchie;
