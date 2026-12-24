-- AURA – Contabilità (23/12/2026, migrazione 0171): prezzari ed elenchi prezzi.
--
-- prezzari: un'edizione di un prezzario regionale, l'elenco prezzi di un contratto, i nuovi prezzi o un altro elenco. Le
--   edizioni restano tutte: un computo si confronta con quella del suo progetto.
-- prezzari_voci: le voci. `chiave` è il codice senza il prefisso dell'edizione (RER26-A01.001 → a01.001) e trova la stessa
--   voce negli altri prezzari; `analisi` è l'analisi di un nuovo prezzo.
-- Nessun indice FULLTEXT: misurato, rallenta (vedi common/contabilita/prezzari.py). La ricerca è un LIKE nei prezzari scelti.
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

-- Set di caratteri e collazione del database, come le altre tabelle con la chiave verso enti (0001, 0121).
CREATE TABLE IF NOT EXISTS prezzari (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    nome           VARCHAR(255) NOT NULL,
    territorio     VARCHAR(100) NULL COMMENT 'Regione o ente',
    anno           SMALLINT NULL,
    valido_dal     DATE NULL,
    valido_al      DATE NULL,
    tipo           VARCHAR(20) NOT NULL DEFAULT 'regionale' COMMENT 'regionale, contratto, nuovi_prezzi, altro',
    contratto_id   BIGINT UNSIGNED NULL COMMENT 'contratti.id, per gli elenchi prezzi di un contratto',
    fonte          VARCHAR(500) NULL,
    nome_file      VARCHAR(255) NULL,
    percorso       VARCHAR(400) NULL COMMENT 'File importato, nell''archivio dell''app',
    sha256         CHAR(64) NULL,
    numero_voci    INT NOT NULL DEFAULT 0,
    note           TEXT NULL,
    creato_da      VARCHAR(150) NULL,
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il   DATETIME NULL,
    KEY ix_prezzari_ente (ente_id, eliminato_il, anno),
    KEY ix_prezzari_contratto (contratto_id),
    CONSTRAINT fk_prezzari_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Prezzari ed elenchi prezzi. [AURA 0171]';

CREATE TABLE IF NOT EXISTS prezzari_voci (
    id                   BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    prezzario_id         CHAR(36) NOT NULL,
    codice               VARCHAR(80) NOT NULL,
    chiave               VARCHAR(80) NOT NULL COMMENT 'Codice senza il prefisso dell''edizione',
    articolo             VARCHAR(80) NULL,
    descrizione          TEXT NOT NULL,
    descrizione_ridotta  VARCHAR(500) NULL,
    um                   VARCHAR(30) NULL,
    prezzo               DECIMAL(18,5) NULL COMMENT 'Vuoto se il file non lo porta',
    altri_prezzi         JSON NULL,
    manodopera           DECIMAL(9,5) NULL COMMENT 'Incidenza percentuale: 35 = 35%',
    sicurezza            DECIMAL(9,5) NULL,
    materiali            DECIMAL(9,5) NULL,
    attrezzature         DECIMAL(9,5) NULL,
    capitolo             VARCHAR(500) NULL COMMENT 'Percorso dei capitoli, separati da « > »',
    ordine               INT NOT NULL DEFAULT 0,
    analisi              JSON NULL COMMENT 'Analisi del nuovo prezzo',
    UNIQUE KEY uq_prezzari_voci (prezzario_id, codice),
    KEY ix_prezzari_voci_chiave (chiave, prezzario_id),
    KEY ix_prezzari_voci_ordine (prezzario_id, ordine),
    CONSTRAINT fk_prezzari_voci FOREIGN KEY (prezzario_id) REFERENCES prezzari(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Voci dei prezzari. [AURA 0171]';

-- Verifica
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
  FROM (SELECT 'prezzari' AS nome UNION ALL SELECT 'prezzari_voci') t;
