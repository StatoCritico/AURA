-- AURA - BIM: consegna as built (31/12/2026, progettazione/aura_bim_consegna.md, common/bim/{consegna,modelli_consegna}.py).
-- Va eseguita dopo la 0210.
--
-- bim_consegna_config      proprieta' -> colonna, classi degli asset e documenti attesi dell'ente
-- bim_consegne             una consegna per sede e contratto: versioni as built, controlli, locali e asset estratti, stato e storico
-- bim_consegne_documenti   file dell'archivio che ne fanno parte, con gli asset che coprono (il file resta dov'e')
-- Non e' un'anagrafica: locali e asset restano nel gestionale tecnico.
-- Collazione uguale a quella di enti.id. Si puo' rilanciare. Controlli finali: tutti «OK».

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

SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_consegna_config (
    ente_id           CHAR(36) NOT NULL PRIMARY KEY,
    dati              JSON NOT NULL,
    versione          INT NOT NULL DEFAULT 1,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_bim_consegna_config_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @aura_collazione, ' COMMENT=''Consegna as built: colonne e documenti attesi. [AURA 0251]''');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_consegne (
    id                CHAR(36) NOT NULL PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NOT NULL COMMENT ''sedi.id'',
    contratto_id      BIGINT NOT NULL COMMENT ''contratti.id'',
    titolo            VARCHAR(255) NOT NULL,
    note              TEXT NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT ''in_preparazione'' COMMENT ''in_preparazione, consegnata, accettata, respinta'',
    versioni          JSON NOT NULL COMMENT ''id di bim_versioni'',
    controllo         JSON NULL COMMENT ''Esito per punto e conteggi'',
    estratto          LONGTEXT NULL COMMENT ''Locali e asset letti dai modelli, compressi'',
    destinatario      VARCHAR(255) NULL,
    consegnata_il     DATE NULL,
    esito_il          DATE NULL,
    motivo            TEXT NULL COMMENT ''Perche respinta'',
    storico           JSON NULL,
    impianti          JSON NULL COMMENT ''Interventi aperti in Manutenzione, Nuovi impianti'',
    versione          INT NOT NULL DEFAULT 1 COMMENT ''Cresce a ogni modifica'',
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il      DATETIME NULL,
    KEY ix_bim_consegne_sede (ente_id, sede_id),
    KEY ix_bim_consegne_contratto (ente_id, contratto_id),
    CONSTRAINT fk_bim_consegne_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @aura_collazione, ' COMMENT=''Consegne as built al gestionale tecnico. [AURA 0251]''');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS bim_consegne_documenti (
    id                CHAR(36) NOT NULL PRIMARY KEY,
    consegna_id       CHAR(36) NOT NULL,
    tipo              VARCHAR(40) NOT NULL COMMENT ''Chiave dei documenti attesi, o altro'',
    nome              VARCHAR(255) NOT NULL,
    percorso          VARCHAR(1000) NOT NULL COMMENT ''Dalla radice dell archivio'',
    dimensione        BIGINT NULL,
    copre             JSON NOT NULL COMMENT ''{modo: tutto, tipi o asset, valori}'',
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    eliminato_il      DATETIME NULL,
    KEY ix_bim_consegne_documenti (consegna_id),
    CONSTRAINT fk_bim_consegne_documenti FOREIGN KEY (consegna_id) REFERENCES bim_consegne (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @aura_collazione, ' COMMENT=''Documenti delle consegne as built. [AURA 0251]''');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES x WHERE x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_consegna_config' AS nome UNION ALL SELECT 'bim_consegne' UNION ALL SELECT 'bim_consegne_documenti') t;
