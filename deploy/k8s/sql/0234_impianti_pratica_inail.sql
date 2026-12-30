-- AURA - Manutenzione, pratica INAIL del singolo impianto (30/12/2026)
--   mt_ped, mt_sollevamento, mt_terra: pratica_inail_id, facoltativa. Sta sull'impianto e non sulla pratica: una
--   denuncia puo' riguardare piu' impianti. Le righe di oggi restano senza collegamento.
-- Senza le tabelle di Manutenzione non fa nulla. Si puo' rilanciare. Prima del riavvio di API e worker.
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

DROP PROCEDURE IF EXISTS aura_0234;
DELIMITER $$
CREATE PROCEDURE aura_0234()
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_ped')
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_ped' AND COLUMN_NAME = 'pratica_inail_id') THEN
    ALTER TABLE mt_ped ADD COLUMN pratica_inail_id BIGINT UNSIGNED NULL COMMENT 'Pratica INAIL dell''impianto (facoltativa)',
      ADD KEY ix_mt_ped_pratica_inail_id (pratica_inail_id),
      ADD CONSTRAINT fk_mt_ped_pratica_inail_id FOREIGN KEY (pratica_inail_id) REFERENCES mt_inail_pratiche (id);
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_sollevamento')
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_sollevamento' AND COLUMN_NAME = 'pratica_inail_id') THEN
    ALTER TABLE mt_sollevamento ADD COLUMN pratica_inail_id BIGINT UNSIGNED NULL COMMENT 'Pratica INAIL dell''impianto (facoltativa)',
      ADD KEY ix_mt_sollevamento_pratica_inail_id (pratica_inail_id),
      ADD CONSTRAINT fk_mt_sollevamento_pratica_inail_id FOREIGN KEY (pratica_inail_id) REFERENCES mt_inail_pratiche (id);
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_terra')
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_terra' AND COLUMN_NAME = 'pratica_inail_id') THEN
    ALTER TABLE mt_terra ADD COLUMN pratica_inail_id BIGINT UNSIGNED NULL COMMENT 'Pratica INAIL dell''impianto (facoltativa)',
      ADD KEY ix_mt_terra_pratica_inail_id (pratica_inail_id),
      ADD CONSTRAINT fk_mt_terra_pratica_inail_id FOREIGN KEY (pratica_inail_id) REFERENCES mt_inail_pratiche (id);
  END IF;
END$$
DELIMITER ;
CALL aura_0234();
DROP PROCEDURE aura_0234;

-- controllo (atteso OK; «-» su un database senza le tabelle)
SELECT IF((SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'mt_ped') = 0, '-',
          IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'pratica_inail_id'
               AND TABLE_NAME IN ('mt_ped', 'mt_sollevamento', 'mt_terra')) = 3, 'OK', 'MANCA')) AS impianti_pratica_inail;
