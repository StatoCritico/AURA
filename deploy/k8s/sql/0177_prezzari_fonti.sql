-- AURA – Contabilità (23/12/2026, migrazione 0177): controllo dei siti ufficiali dei prezzari regionali.
--
-- prezzari_fonti: le scelte dell'ente su una fonte del catalogo (common/contabilita/fonti_prezzari.yaml) e l'esito dell'ultimo
--   controllo. Nessuna riga = fonte spenta.
-- prezzari_edizioni: le edizioni trovate, con i file archiviati. Importate, diventano una riga di `prezzari` (0171).
-- Modello: common/contabilita/modelli.py. Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS prezzari_fonti (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sigla             VARCHAR(10) NOT NULL COMMENT 'Fonte del catalogo: ER, LOM, TOS…',
    attiva            TINYINT(1) NOT NULL DEFAULT 0,
    importa           TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1 = aggiunge da sola le edizioni lette senza dubbi',
    variante          VARCHAR(60) NULL COMMENT 'Zona, dove il prezzario ha un file per provincia',
    varianti          JSON NULL COMMENT 'Zone trovate nell''ultimo controllo',
    da_controllare    TINYINT(1) NOT NULL DEFAULT 0 COMMENT '«Controlla ora»',
    ultimo_controllo  DATETIME NULL,
    esito             VARCHAR(20) NULL COMMENT 'prima, nuova, corretta, invariata, scegli, errore',
    messaggio         TEXT NULL,
    errori            INT NOT NULL DEFAULT 0 COMMENT 'Controlli falliti di seguito',
    UNIQUE KEY uq_prezzari_fonti (ente_id, sigla),
    CONSTRAINT fk_prezzari_fonti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Prezzari regionali: fonti controllate. [AURA 0177]';

CREATE TABLE IF NOT EXISTS prezzari_edizioni (
    id            CHAR(36) PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    sigla         VARCHAR(10) NOT NULL,
    variante      VARCHAR(60) NULL,
    anno          SMALLINT NOT NULL,
    formato       VARCHAR(10) NULL,
    file          JSON NOT NULL COMMENT '[{url, nome, percorso, sha256, byte, firma}]',
    motivo        VARCHAR(20) NOT NULL COMMENT 'prima, nuova, corretta',
    stato         VARCHAR(20) NOT NULL COMMENT 'scaricata, in_coda, importata, da_vedere, annunciata, ignorata',
    voci          INT NULL,
    messaggio     TEXT NULL,
    prezzario_id  CHAR(36) NULL,
    trovata_il    DATETIME NOT NULL,
    KEY ix_prezzari_edizioni (ente_id, sigla, anno),
    KEY ix_prezzari_edizioni_stato (stato),
    CONSTRAINT fk_prezzari_edizioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_prezzari_edizioni_prezzario FOREIGN KEY (prezzario_id) REFERENCES prezzari(id) ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='Prezzari regionali: edizioni trovate. [AURA 0177]';

-- Verifica
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
  FROM (SELECT 'prezzari_fonti' AS nome UNION ALL SELECT 'prezzari_edizioni') t;
