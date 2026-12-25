-- AURA - Collegamento con ACDat (CDE) esterni secondo OpenCDE di buildingSMART (24/12/2026, progettazione/aura_acdat.md,
-- common/acdat/). Va eseguita dopo 0210 (usa le tabelle bim_*, senza chiavi esterne verso di loro).
--
-- acdat_collegamenti   gli ACDat dell'ente: indirizzo, modo di accesso, capacita' verificate; piu' di uno per ente
-- acdat_accessi        token OAuth2 delle persone (o del servizio), cifrati; uno per persona e collegamento
-- acdat_progetti       progetto dell'ACDat <-> sede e contratto di AURA
-- acdat_documenti      versione di un documento esterno <-> versione BIM o file in archivio; anche coda del worker
-- acdat_segnalazioni   topic BCF <-> bim_segnalazioni, con i campi dell'ultimo allineamento (per riconoscere i conflitti)
-- acdat_operazioni     anteprime da confermare e passaggi nel browser dell'ACDat; scadono da sole
-- acdat_registro       chi, che cosa, verso dove, con che esito
--
-- I segreti sono cifrati con CHIAVE_CIFRATURA (common/cifratura.py), come quelli del RAG, della posta e dei webhook.
-- sede_id e contratto_id sono id delle tabelle dei dati, senza chiave esterna. Gli identificativi degli altri sistemi sono in
-- utf8mb4_bin: distinguono maiuscole e minuscole. Si puo' rilanciare. Controlli finali: una riga per tabella.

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

CREATE TABLE IF NOT EXISTS acdat_collegamenti (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    nome               VARCHAR(150) NOT NULL,
    url_base           VARCHAR(500) NOT NULL,
    tipo_accesso       VARCHAR(30) NOT NULL DEFAULT 'oauth2',  -- oauth2, client_credentials, bearer, basic
    client_id          VARCHAR(255) NULL,                      -- o nome utente, con basic
    segreto_cifrato    TEXT NULL,                              -- client secret, token o password
    ambito             VARCHAR(500) NULL,                      -- scope di OAuth2
    segreto_nel_corpo  BOOLEAN NOT NULL DEFAULT FALSE,         -- client_secret_post al posto di HTTP Basic
    host_ammessi       JSON NULL,                              -- altri host del servizio (accesso, API, deposito dei file)
    rete_interna       BOOLEAN NOT NULL DEFAULT FALSE,         -- eccezione: indirizzi privati e http
    attivo             BOOLEAN NOT NULL DEFAULT TRUE,
    massimo_mb         INT NOT NULL DEFAULT 500,               -- file piu' grande da prendere
    accesso_servizio   CHAR(36) NULL,                          -- acdat_accessi usato dai lavori automatici
    capacita           JSON NULL,                              -- ultima matrice riuscita
    prove              JSON NULL,                              -- capacita' provate usandole
    stato              VARCHAR(20) NOT NULL DEFAULT 'mai',     -- mai, ok, parziale, da_collegare, non_raggiungibile, non_valido
    esito              TEXT NULL,
    verificato_il      DATETIME NULL,
    riuscito_il        DATETIME NULL,
    prossima_verifica  DATETIME NULL,
    eliminato_il       DATETIME NULL,
    creato_da          VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da      VARCHAR(255) NULL,
    aggiornato_il      DATETIME NULL,
    KEY ix_acdat_collegamenti_ente (ente_id, eliminato_il),
    KEY ix_acdat_collegamenti_verifica (attivo, prossima_verifica)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_accessi (
    id                 CHAR(36) PRIMARY KEY,
    collegamento_id    CHAR(36) NOT NULL,
    user_id            CHAR(36) NOT NULL DEFAULT '',           -- vuoto = del servizio (client credentials)
    username           VARCHAR(255) NULL,
    account            VARCHAR(255) NULL,                      -- chi e' nell'ACDat
    token_cifrato      TEXT NULL,
    ambito             VARCHAR(500) NULL,
    scade_il           DATETIME NULL,
    valido             BOOLEAN NOT NULL DEFAULT TRUE,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rinnovato_il       DATETIME NULL,
    UNIQUE KEY uq_acdat_accessi (collegamento_id, user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_progetti (
    id                   CHAR(36) PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    collegamento_id      CHAR(36) NOT NULL,
    esterno_id           VARCHAR(191) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL,  -- project_id della BCF API
    nome                 VARCHAR(255) NOT NULL,
    sede_id              BIGINT NULL,
    contratto_id         BIGINT NULL,
    disciplina           VARCHAR(20) NOT NULL DEFAULT 'altro',
    fase                 VARCHAR(20) NOT NULL DEFAULT 'progetto',
    contesto_documenti   TEXT NULL,                            -- server_context della Documents API
    importa_nuovi        BOOLEAN NOT NULL DEFAULT FALSE,       -- versioni nuove dei documenti seguiti: da sole
    allinea_segnalazioni BOOLEAN NOT NULL DEFAULT TRUE,
    ogni_minuti          INT NOT NULL DEFAULT 60,              -- 0 = solo a mano
    prossimo_il          DATETIME NULL,
    allineato_il         DATETIME NULL,
    esito                TEXT NULL,
    estensioni           JSON NULL,                            -- vocabolari e permessi dichiarati dal progetto
    eliminato_il         DATETIME NULL,
    creato_da            VARCHAR(255) NULL,
    creato_il            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_acdat_progetti_ente (ente_id, sede_id),
    KEY ix_acdat_progetti_coda (prossimo_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_documenti (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    collegamento_id    CHAR(36) NOT NULL,
    progetto_id        CHAR(36) NULL,
    esterno_id         VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,  -- document_id
    versione_esterna   VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,  -- version_number
    indice_esterno     INT NOT NULL DEFAULT 0,                 -- version_index
    titolo             VARCHAR(255) NOT NULL,
    nome_file          VARCHAR(255) NOT NULL,
    dimensione         BIGINT NULL,
    creato_esterno     DATETIME NULL,
    link               JSON NULL,
    metadati           JSON NULL,
    direzione          VARCHAR(10) NOT NULL DEFAULT 'entrata',  -- entrata, uscita
    segue              BOOLEAN NOT NULL DEFAULT TRUE,          -- si controllano le versioni nuove
    opzioni            JSON NULL,
    stato              VARCHAR(20) NOT NULL DEFAULT 'proposto', -- proposto, in_coda, in_corso, importato, errore, inviato, ignorato
    errore             TEXT NULL,
    tentativi          INT NOT NULL DEFAULT 0,
    prossimo_il        DATETIME NULL,
    battito_il         DATETIME NULL,
    worker             VARCHAR(255) NULL,
    modello_id         CHAR(36) NULL,                          -- bim_modelli
    versione_id        CHAR(36) NULL,                          -- bim_versioni
    percorso           VARCHAR(600) NULL,                      -- altri file: relativo alla cartella «bim» dell'archivio
    sha256             CHAR(64) NULL,
    richiesto_da       CHAR(36) NULL,
    richiesto_nome     VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finito_il          DATETIME NULL,
    UNIQUE KEY uq_acdat_documenti (collegamento_id, esterno_id, versione_esterna),
    KEY ix_acdat_documenti_coda (stato, prossimo_il),
    KEY ix_acdat_documenti_ente (ente_id, creato_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_segnalazioni (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    progetto_id        CHAR(36) NOT NULL,
    guid               CHAR(36) NOT NULL,
    guid_esterno       VARCHAR(100) NOT NULL,                  -- come lo scrive il servizio
    segnalazione_id    CHAR(36) NULL,                          -- bim_segnalazioni
    id_server          VARCHAR(100) NULL,                      -- server_assigned_id
    base               JSON NULL,                              -- campi all'ultimo allineamento
    remota             JSON NULL,                              -- campi letti l'ultima volta
    remoto_modificato  VARCHAR(50) NULL,                       -- modified_date
    stato              VARCHAR(20) NOT NULL DEFAULT 'allineata', -- allineata, modificata_qui, conflitto, eliminata_qui, sparita
    guid_diversi       JSON NULL,
    allineata_il       DATETIME NULL,
    UNIQUE KEY uq_acdat_segnalazioni (progetto_id, guid),
    KEY ix_acdat_segnalazioni_locale (segnalazione_id),
    KEY ix_acdat_segnalazioni_ente (ente_id, stato)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_operazioni (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    collegamento_id    CHAR(36) NOT NULL,
    progetto_id        CHAR(36) NULL,
    user_id            CHAR(36) NOT NULL,
    username           VARCHAR(255) NOT NULL,
    tipo               VARCHAR(30) NOT NULL,                   -- accesso, selezione, invio_documenti, invio_segnalazioni
    stato              VARCHAR(20) NOT NULL DEFAULT 'attesa',  -- anteprima, attesa, pronta, in_corso, fatta, errore, annullata
    impronta           CHAR(64) NULL,                          -- dell'anteprima mostrata: la conferma vale solo per quella
    gettone            CHAR(64) NULL,                          -- SHA-256 del gettone nel cookie del browser
    dati               JSON NULL,
    segreti_cifrati    TEXT NULL,
    esito              JSON NULL,
    errore             TEXT NULL,
    scade_il           DATETIME NOT NULL,
    battito_il         DATETIME NULL,
    worker             VARCHAR(255) NULL,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finita_il          DATETIME NULL,
    KEY ix_acdat_operazioni_stato (stato, tipo),
    KEY ix_acdat_operazioni_scadenza (scade_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS acdat_registro (
    id                 BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    collegamento_id    CHAR(36) NULL,                          -- senza chiave esterna: il registro resta
    collegamento       VARCHAR(150) NULL,
    utente             VARCHAR(255) NULL,                      -- vuoto = lavoro automatico
    azione             VARCHAR(40) NOT NULL,
    direzione          VARCHAR(10) NULL,                       -- entrata, uscita
    destinazione       VARCHAR(255) NULL,                      -- host
    oggetto            VARCHAR(500) NULL,
    dettaglio          JSON NULL,                              -- mai contenuti ne' segreti
    esito              VARCHAR(20) NOT NULL DEFAULT 'ok',      -- ok, parziale, errore
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_acdat_registro_ente (ente_id, creato_il)
) ENGINE=InnoDB;

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_acdat_collazione;
DROP PROCEDURE IF EXISTS aura_acdat_fk;
DELIMITER $$
CREATE PROCEDURE aura_acdat_collazione(IN tabella VARCHAR(64))
BEGIN
  DECLARE voluta VARCHAR(64);
  DECLARE attuale VARCHAR(64);
  SELECT COLLATION_NAME INTO voluta FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT TABLE_COLLATION INTO attuale FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella;
  IF voluta <> attuale THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(voluta, '_', 1), ' COLLATE ', voluta);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
CREATE PROCEDURE aura_acdat_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_acdat_collazione('acdat_collegamenti');
CALL aura_acdat_collazione('acdat_accessi');
CALL aura_acdat_collazione('acdat_progetti');
CALL aura_acdat_collazione('acdat_documenti');
CALL aura_acdat_collazione('acdat_segnalazioni');
CALL aura_acdat_collazione('acdat_operazioni');
CALL aura_acdat_collazione('acdat_registro');
CALL aura_acdat_fk('acdat_collegamenti', 'fk_acdat_collegamenti_ente', 'ente_id', 'enti');
CALL aura_acdat_fk('acdat_accessi', 'fk_acdat_accessi_collegamento', 'collegamento_id', 'acdat_collegamenti');
CALL aura_acdat_fk('acdat_progetti', 'fk_acdat_progetti_ente', 'ente_id', 'enti');
CALL aura_acdat_fk('acdat_progetti', 'fk_acdat_progetti_collegamento', 'collegamento_id', 'acdat_collegamenti');
CALL aura_acdat_fk('acdat_documenti', 'fk_acdat_documenti_ente', 'ente_id', 'enti');
CALL aura_acdat_fk('acdat_documenti', 'fk_acdat_documenti_collegamento', 'collegamento_id', 'acdat_collegamenti');
CALL aura_acdat_fk('acdat_segnalazioni', 'fk_acdat_segnalazioni_ente', 'ente_id', 'enti');
CALL aura_acdat_fk('acdat_segnalazioni', 'fk_acdat_segnalazioni_progetto', 'progetto_id', 'acdat_progetti');
CALL aura_acdat_fk('acdat_operazioni', 'fk_acdat_operazioni_ente', 'ente_id', 'enti');
CALL aura_acdat_fk('acdat_operazioni', 'fk_acdat_operazioni_collegamento', 'collegamento_id', 'acdat_collegamenti');
CALL aura_acdat_fk('acdat_registro', 'fk_acdat_registro_ente', 'ente_id', 'enti');
DROP PROCEDURE aura_acdat_collazione;
DROP PROCEDURE aura_acdat_fk;

-- la conversione qui sopra toglie utf8mb4_bin: si rimette
ALTER TABLE acdat_progetti MODIFY esterno_id VARCHAR(191) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL;
ALTER TABLE acdat_documenti MODIFY esterno_id VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
                            MODIFY versione_esterna VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL;

-- Voce di Archivi -> Server MCP: nasce disattivata; se c'e' gia' (rilancio) non si tocca niente
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, intestazione, attivo, predefinito, esterno, sorgente, licenza, note) VALUES
(UUID(), 'acdat', 'ACDat',
 'ACDat (CDE) esterni collegati ad AURA (sola lettura): collegamenti con le funzioni che offrono davvero, progetti, documenti presi o inviati, segnalazioni e conflitti. Legge i dati gia'' in AURA, non l''ACDat; vede tutti i collegamenti dell''ente.',
 'http://mcp-acdat:8000/mcp', 'Authorization', FALSE, TRUE, FALSE, 'mcp-acdat/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-acdat (docker compose --profile mcp up -d mcp-acdat), nessuna porta sull''host, nessun segreto. Chi puo'' usare i server MCP legge i dati di tutti i collegamenti. Chiave solo se nel servizio c''e'' ACDAT_MCP_CHIAVE.');

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'acdat_collegamenti' AS nome UNION ALL SELECT 'acdat_accessi' UNION ALL SELECT 'acdat_progetti'
      UNION ALL SELECT 'acdat_documenti' UNION ALL SELECT 'acdat_segnalazioni' UNION ALL SELECT 'acdat_operazioni'
      UNION ALL SELECT 'acdat_registro') t
UNION ALL SELECT 'server_mcp acdat', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'acdat'), 'OK', 'MANCA');
