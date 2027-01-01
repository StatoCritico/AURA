-- AURA - BIM: segnalazioni nate dal giornale dei lavori (31/12/2026, progettazione/aura_bim_consegna.md,
-- common/bim/giornale_segnalazioni.py). Va eseguita dopo la 0210.
--
-- bim_giornale_segnalazioni   quale segnalazione e' nata da quale pagina e da quale riga o foto. Sta fuori dalla pagina
--                             perche' una pagina chiusa non cambia piu'.
-- Collazione uguale a quella di enti.id. Si puo' rilanciare. Controllo finale: «OK».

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

SET @aura_collazione = (SELECT COLLATION_NAME FROM information_schema.COLUMNS
                        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id');
SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_giornale_segnalazioni (
    id                CHAR(36) NOT NULL PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    giornale_id       CHAR(36) NOT NULL COMMENT ''bim_giornale.id'',
    segnalazione_id   CHAR(36) NOT NULL COMMENT ''bim_segnalazioni.id'',
    parte             VARCHAR(40) NOT NULL COMMENT ''lavorazioni, disposizioni, osservazioni, annotazioni.<chiave>, allegato'',
    riga              INT NULL COMMENT ''Lavorazioni: posizione nella pagina, da 0'',
    allegato_id       CHAR(36) NULL COMMENT ''bim_giornale_allegati.id'',
    testo             TEXT NULL COMMENT ''La riga come era all''''apertura della segnalazione'',
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_giornale_segnalazioni (segnalazione_id),
    KEY ix_bim_giornale_segnalazioni_pagina (giornale_id),
    CONSTRAINT fk_bim_giornale_segn_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_bim_giornale_segn_pagina FOREIGN KEY (giornale_id) REFERENCES bim_giornale (id) ON DELETE CASCADE,
    CONSTRAINT fk_bim_giornale_segn_segnalazione FOREIGN KEY (segnalazione_id) REFERENCES bim_segnalazioni (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @aura_collazione, ' COMMENT=''Segnalazioni nate dal giornale dei lavori. [AURA 0250]''');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SELECT 'bim_giornale_segnalazioni' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_giornale_segnalazioni'),
          'OK', 'MANCA') AS esito;
