-- AURA – Contabilità → Liquidazione (23/12/2026, migrazione 0175; progettazione/aura_contabilita.md).
--
-- liquidazione_pratiche      giro di una fattura: da esaminare, in firma, firmata, trasmessa, liquidata, respinta, contestata;
-- liquidazione_lotti         documenti scaricati insieme per la firma, con le frasi dell'attestazione confermate dal RUP;
-- liquidazione_documenti     file da firmare e file firmato, con impronte ed esito dei controlli sulla firma;
-- liquidazione_trasmissioni  invii agli amministrativi: destinatari, messaggi, allegati;
-- liquidazione_prese         file già presi dalla cartella o dal gestionale, per impronta;
-- liquidazione_eventi        registro di ogni fattura: chi, quando, che cosa;
-- liquidazione_impostazioni  scelte dell'ente.
-- Modello: common/contabilita/liquidazione_modelli.py. Serve la 0172 (fatture). Tabelle nuove e vuote: si può rilanciare.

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

-- Set di caratteri e collazione del database (come 0172): le chiavi esterne puntano a enti e fatture.
CREATE TABLE IF NOT EXISTS liquidazione_pratiche (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    fattura_id          VARCHAR(36) NOT NULL,
    codice              VARCHAR(8) NOT NULL,             -- codice breve nei nomi dei file, es. F-7K3Q
    stato               VARCHAR(12) NOT NULL DEFAULT 'da_esaminare',
    motivo              TEXT NULL,                       -- di contestazione, rifiuto o rinvio al RUP
    rimandata           TINYINT(1) NOT NULL DEFAULT 0,   -- dagli amministrativi
    senza_cig_motivo    TEXT NULL,                       -- perché si trasmette senza un contratto
    documento_id        VARCHAR(36) NULL,                -- liquidazione_documenti.id
    trasmissione_id     VARCHAR(36) NULL,                -- liquidazione_trasmissioni.id, l'ultima
    data_liquidazione   DATE NULL,
    atto                VARCHAR(100) NULL,               -- numero dell'atto di liquidazione
    importo_liquidato   DECIMAL(16,2) NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    aggiornato_da       VARCHAR(150) NULL,
    UNIQUE KEY uq_liquidazione_pratiche_fattura (fattura_id),
    UNIQUE KEY uq_liquidazione_pratiche_codice (ente_id, codice),
    KEY ix_liquidazione_pratiche_stato (ente_id, stato),
    CONSTRAINT fk_liquidazione_pratiche_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
    CONSTRAINT fk_liquidazione_pratiche_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Giro di liquidazione di una fattura. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_lotti (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    nome                VARCHAR(40) NOT NULL,            -- aaaa-mm-gg_NN
    utente              VARCHAR(150) NOT NULL,
    firmatario          VARCHAR(255) NULL,
    contenuto           VARCHAR(12) NOT NULL DEFAULT 'pdf',  -- pdf, attestazione, originale
    attestazione        JSON NULL,                       -- frasi confermate dal RUP
    stato               VARCHAR(10) NOT NULL DEFAULT 'aperto',  -- aperto, chiuso, annullato
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    chiuso_il           DATETIME NULL,
    KEY ix_liquidazione_lotti_utente (utente),
    CONSTRAINT fk_liquidazione_lotti_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Documenti scaricati insieme per la firma. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_documenti (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    lotto_id            VARCHAR(36) NOT NULL,
    fattura_id          VARCHAR(36) NOT NULL,
    nome_file           VARCHAR(200) NOT NULL,
    percorso            VARCHAR(400) NULL,               -- relativo all'archivio dell'app; vuoto = da preparare
    sha256              VARCHAR(64) NULL,
    dimensione          BIGINT NULL,
    errore              TEXT NULL,
    annullato           TINYINT(1) NOT NULL DEFAULT 0,
    firmato_nome        VARCHAR(255) NULL,
    firmato_percorso    VARCHAR(400) NULL,
    firmato_sha256      VARCHAR(64) NULL,
    firmato_dimensione  BIGINT NULL,
    verifica            JSON NULL,
    firmato_il          DATETIME NULL,                   -- quando è stato ricaricato
    firmato_da          VARCHAR(150) NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_liquidazione_documenti_lotto_id (lotto_id),
    KEY ix_liquidazione_documenti_fattura_id (fattura_id),
    KEY ix_liquidazione_documenti_sha256 (sha256),
    CONSTRAINT fk_liquidazione_documenti_lotto FOREIGN KEY (lotto_id) REFERENCES liquidazione_lotti (id) ON DELETE CASCADE,
    CONSTRAINT fk_liquidazione_documenti_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='File da firmare e file firmati. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_trasmissioni (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    chiave              VARCHAR(64) NOT NULL,            -- la stessa chiave non invia due volte
    canale              VARCHAR(12) NOT NULL DEFAULT 'email',  -- email, gestionale
    stato               VARCHAR(12) NOT NULL DEFAULT 'in_corso',  -- in_corso, inviata, parziale, non_inviata
    nuovo_invio         TINYINT(1) NOT NULL DEFAULT 0,
    utente              VARCHAR(150) NOT NULL,
    mittente            VARCHAR(255) NULL,
    rispondi_a          VARCHAR(255) NULL,
    destinatari         JSON NULL,
    oggetto             VARCHAR(255) NULL,
    testo               TEXT NULL,
    messaggi            JSON NULL,                       -- parti inviate, con gli allegati e le loro impronte
    precedenti          JSON NULL,                       -- con «Invia di nuovo»: trasmissione di prima di ogni pratica
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    conclusa_il         DATETIME NULL,
    UNIQUE KEY uq_liquidazione_trasmissioni_chiave (ente_id, chiave),
    KEY ix_liquidazione_trasmissioni_utente (utente),
    CONSTRAINT fk_liquidazione_trasmissioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Trasmissioni agli amministrativi. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_prese (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    sha256              VARCHAR(64) NOT NULL,
    fonte               VARCHAR(10) NOT NULL,            -- cartella, soap
    riferimento         VARCHAR(400) NOT NULL,
    versione            VARCHAR(40) NULL,                -- dimensione e data del file
    esito               VARCHAR(12) NOT NULL,            -- registrata, ignorata, scartata
    messaggio           TEXT NULL,
    fatture             JSON NULL,
    presa_il            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    utente              VARCHAR(150) NULL,
    UNIQUE KEY uq_liquidazione_prese (ente_id, sha256),
    CONSTRAINT fk_liquidazione_prese_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='File delle fatture già presi. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_eventi (
    id                  BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    fattura_id          VARCHAR(36) NOT NULL,
    azione              VARCHAR(40) NOT NULL,
    descrizione         TEXT NOT NULL,
    dettaglio           JSON NULL,
    utente              VARCHAR(150) NULL,
    quando              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_liquidazione_eventi_fattura_id (fattura_id),
    CONSTRAINT fk_liquidazione_eventi_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Registro della liquidazione. [AURA 0175]';

CREATE TABLE IF NOT EXISTS liquidazione_impostazioni (
    ente_id             CHAR(36) NOT NULL PRIMARY KEY,
    contenuto           VARCHAR(12) NOT NULL DEFAULT 'pdf',
    attestazione        JSON NULL,                       -- testo proposto; vuoto = quello di AURA
    max_mb              SMALLINT NOT NULL DEFAULT 15,    -- di una e-mail
    oltre               VARCHAR(12) NOT NULL DEFAULT 'dividi',  -- dividi, collegamento
    salva_nel_contratto TINYINT(1) NOT NULL DEFAULT 0,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    aggiornato_da       VARCHAR(150) NULL,
    CONSTRAINT fk_liquidazione_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Scelte dell''ente per la liquidazione. [AURA 0175]';

-- Verifica
SELECT COUNT(*) AS tabelle, IF(COUNT(*) = 7, 'OK', 'MANCANO TABELLE') AS esito
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('liquidazione_pratiche', 'liquidazione_lotti', 'liquidazione_documenti', 'liquidazione_trasmissioni',
                     'liquidazione_prese', 'liquidazione_eventi', 'liquidazione_impostazioni');
