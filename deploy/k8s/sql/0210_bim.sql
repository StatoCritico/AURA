-- AURA - Voce BIM (24/12/2026, progettazione/aura_bim.md, common/bim/): modelli IFC delle sedi con le loro
-- versioni, viste e ricerche salvate, segnalazioni BCF, verifiche (clash, IDS, confronto), giornale dei lavori.
--
-- bim_modelli            un modello (disciplina, fase) di una sede, un padiglione o un contratto
-- bim_versioni           le consegne dell'IFC: 1..n; e' anche la coda delle conversioni del worker
-- bim_caricamenti        caricamenti a pezzi in corso (nginx ammette 25 MB per richiesta); scadono da soli
-- bim_viste, bim_ricerche  stati salvati del visualizzatore e di Esplora
-- bim_segnalazioni, bim_commenti  topic BCF 2.1/3.0 (guid unico per ente) e commenti
-- bim_verifiche, bim_esiti_stato  verifiche con gli esiti; stato e nota di ogni esito
-- bim_giornale, bim_giornale_allegati  giornale dei lavori (D.Lgs. 36/2023, allegato II.14, art. 12, c. 1, lett. a):
--                        numerazione per contratto, pagine chiuse immutabili, rettifiche
-- bim_impostazioni       impostazioni dell'ente
--
-- sede_id, padiglione_id e contratto_id sono gli id delle tabelle dei dati, SENZA chiave esterna: quelle tabelle
-- possono stare in un altro database. Collazione: quella della colonna enti.id (una chiave esterna tra colonne di
-- testo con collazioni diverse e' rifiutata, errore 3780), qualunque sia la predefinita del database.
-- «chiave» degli esiti e' in utf8mb4_bin: puo' contenere GUID IFC, che distinguono maiuscole e minuscole.
-- Si puo' rilanciare. Controlli finali: una riga per tabella con «OK» o «MANCA».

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

CREATE TABLE IF NOT EXISTS bim_modelli (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NULL,
    padiglione_id     BIGINT NULL,
    contratto_id      BIGINT NULL,
    titolo            VARCHAR(255) NOT NULL,
    disciplina        VARCHAR(20) NOT NULL DEFAULT 'altro',
    fase              VARCHAR(20) NOT NULL DEFAULT 'stato_di_fatto',
    note              TEXT NULL,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_bim_modelli_sede (ente_id, sede_id),
    KEY ix_bim_modelli_contratto (ente_id, contratto_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_versioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    modello_id        CHAR(36) NOT NULL,
    numero            INT NOT NULL,
    nome_file         VARCHAR(255) NOT NULL,
    sha256            CHAR(64) NOT NULL,                -- dell'IFC (estratto, se arrivato come .ifczip)
    dimensione        BIGINT NOT NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'in_coda',  -- in_coda, in_corso, pronto, errore
    errore            TEXT NULL,                        -- anche il motivo dell'attesa in coda
    schema_ifc        VARCHAR(30) NULL,
    statistiche       JSON NULL,
    componenti        JSON NULL,                        -- versioni della libreria usate per la conversione
    cartella          VARCHAR(400) NOT NULL,            -- relativa al percorso «bim»
    tentativi         INT NOT NULL DEFAULT 0,
    prossimo_il       DATETIME NULL,                    -- in coda: non prima di
    battito_il        DATETIME NULL,                    -- in corso: ultimo segno di vita del worker
    worker            VARCHAR(255) NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    convertito_il     DATETIME NULL,
    UNIQUE KEY uq_bim_versioni (modello_id, numero),
    KEY ix_bim_versioni_stato (stato, prossimo_il),
    KEY ix_bim_versioni_ente (ente_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_caricamenti (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    nome              VARCHAR(255) NOT NULL,
    dimensione        BIGINT NOT NULL,
    pezzo             INT NOT NULL,
    sha256            CHAR(64) NULL,                    -- dichiarata da chi carica
    stato             VARCHAR(20) NOT NULL DEFAULT 'aperto',   -- aperto, in_uso
    creato_da         VARCHAR(255) NOT NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    attivita_il       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_caricamenti (ente_id, attivita_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_viste (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    sede_id           BIGINT NULL,
    titolo            VARCHAR(255) NOT NULL,
    dati              JSON NOT NULL,
    condivisa         BOOLEAN NOT NULL DEFAULT FALSE,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_viste (ente_id, sede_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ricerche (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    titolo            VARCHAR(255) NOT NULL,
    dati              JSON NOT NULL,
    condivisa         BOOLEAN NOT NULL DEFAULT FALSE,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_ricerche (ente_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_segnalazioni (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    guid              CHAR(36) NOT NULL,                -- Topic/@Guid
    numero            INT NOT NULL,                     -- progressivo dell'ente
    sede_id           BIGINT NULL,
    contratto_id      BIGINT NULL,
    titolo            VARCHAR(500) NOT NULL,
    descrizione       TEXT NULL,
    tipo              VARCHAR(100) NOT NULL,
    stato             VARCHAR(100) NOT NULL,
    priorita          VARCHAR(100) NULL,
    assegnato_a       VARCHAR(255) NULL,
    scadenza          DATE NULL,
    etichette         JSON NULL,
    versioni          JSON NULL,                        -- id delle versioni dei modelli
    viste             LONGTEXT NULL,                    -- JSON: viewpoint BCF (Z in alto) con le immagini in base64
    extra             JSON NULL,                        -- altri campi del topic, per l'andata e ritorno
    origine           VARCHAR(20) NOT NULL DEFAULT 'utente',   -- utente, clash, ids, bcf
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NULL,
    UNIQUE KEY uq_bim_segnalazioni_guid (ente_id, guid),
    UNIQUE KEY uq_bim_segnalazioni_numero (ente_id, numero),
    KEY ix_bim_segnalazioni_sede (ente_id, sede_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_commenti (
    id                CHAR(36) PRIMARY KEY,
    segnalazione_id   CHAR(36) NOT NULL,
    guid              CHAR(36) NOT NULL,
    testo             TEXT NOT NULL,
    vista_guid        CHAR(36) NULL,
    autore            VARCHAR(255) NOT NULL,
    data              DATETIME NOT NULL,
    UNIQUE KEY uq_bim_commenti (segnalazione_id, guid)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_verifiche (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    tipo              VARCHAR(20) NOT NULL,             -- clash, ids, confronto, dati
    titolo            VARCHAR(255) NOT NULL,
    sede_id           BIGINT NULL,
    versioni          JSON NOT NULL,
    parametri         JSON NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'in_coda',  -- in_coda, in_corso, pronto, errore
    errore            TEXT NULL,
    riepilogo         JSON NULL,
    esiti             LONGTEXT NULL,                    -- JSON; se grande «gz:» + base64 (common/bim/verifiche.py)
    tentativi         INT NOT NULL DEFAULT 0,
    prossimo_il       DATETIME NULL,
    battito_il        DATETIME NULL,
    worker            VARCHAR(255) NULL,
    eliminato_il      DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finita_il         DATETIME NULL,
    KEY ix_bim_verifiche_sede (ente_id, sede_id),
    KEY ix_bim_verifiche_stato (stato, prossimo_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_esiti_stato (
    verifica_id       CHAR(36) NOT NULL,
    chiave            VARCHAR(191) NOT NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'nuovo',    -- nuovo, accettato, risolto, ignorato
    nota              TEXT NULL,
    segnalazione_id   CHAR(36) NULL,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (verifica_id, chiave)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_giornale (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    contratto_id      BIGINT NOT NULL,
    sede_id           BIGINT NULL,
    data              DATE NOT NULL,
    progressivo       INT NOT NULL,                     -- 1..n per contratto, rettifiche comprese
    giorno            VARCHAR(40) NULL,                 -- «contratto|data» della pagina del giorno; vuoto nelle rettifiche
    meteo             VARCHAR(255) NULL,
    temperatura_min   DECIMAL(4,1) NULL,
    temperatura_max   DECIMAL(4,1) NULL,
    operai            JSON NULL,                        -- art. 12, c. 1, lett. a), n. 2: impresa, qualifica, numero
    mezzi             JSON NULL,                        -- n. 3: attrezzatura tecnica
    lavorazioni       JSON NULL,                        -- n. 1: ordine, modo e attivita' (con i GUID degli elementi)
    forniture         TEXT NULL,                        -- n. 4: provviste con le fatture quietanzate
    disposizioni      TEXT NULL,                        -- n. 6: disposizioni e ordini di servizio
    osservazioni      TEXT NULL,
    annotazioni       JSON NULL,                        -- nn. 4, 5, 7-10: infortuni, circostanze, terreni, relazioni...
    compilato_da      VARCHAR(255) NULL,                -- chi tiene il giornale (c. 1: DL, direttore operativo, ispettore)
    ruolo_compilatore VARCHAR(30) NULL,
    stato             VARCHAR(20) NOT NULL DEFAULT 'bozza',    -- bozza, chiuso
    chiuso_da         VARCHAR(255) NULL,
    chiuso_il         DATETIME NULL,
    impronta          CHAR(64) NULL,                    -- SHA-256 del contenuto alla chiusura
    rettifica_di      CHAR(36) NULL,
    motivo_rettifica  TEXT NULL,
    dl_nome           VARCHAR(255) NULL,                -- c. 4: verifica del direttore dei lavori se ha delegato
    dl_osservazioni   TEXT NULL,
    dl_verificato_da  VARCHAR(255) NULL,
    dl_verificato_il  DATETIME NULL,
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NULL,
    UNIQUE KEY uq_bim_giornale_numero (ente_id, contratto_id, progressivo),
    UNIQUE KEY uq_bim_giornale_giorno (ente_id, giorno),
    KEY ix_bim_giornale_data (ente_id, contratto_id, data)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_giornale_allegati (
    id                CHAR(36) PRIMARY KEY,
    giornale_id       CHAR(36) NOT NULL,
    nome              VARCHAR(255) NOT NULL,
    tipo              VARCHAR(100) NOT NULL,
    dimensione        BIGINT NOT NULL,
    sha256            CHAR(64) NOT NULL,
    percorso          VARCHAR(400) NOT NULL,            -- relativo al percorso «bim»
    eliminato_il      DATETIME NULL,                    -- solo finche' la pagina e' in bozza
    creato_da         VARCHAR(255) NULL,
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_bim_giornale_allegati (giornale_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_impostazioni (
    ente_id           CHAR(36) PRIMARY KEY,
    dati              JSON NOT NULL,
    modificato_da     VARCHAR(255) NULL,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_bim_collazione;
DROP PROCEDURE IF EXISTS aura_bim_fk;
DELIMITER $$
CREATE PROCEDURE aura_bim_collazione(IN tabella VARCHAR(64))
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
CREATE PROCEDURE aura_bim_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE CASCADE');
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_bim_collazione('bim_modelli');
CALL aura_bim_collazione('bim_versioni');
CALL aura_bim_collazione('bim_caricamenti');
CALL aura_bim_collazione('bim_viste');
CALL aura_bim_collazione('bim_ricerche');
CALL aura_bim_collazione('bim_segnalazioni');
CALL aura_bim_collazione('bim_commenti');
CALL aura_bim_collazione('bim_verifiche');
CALL aura_bim_collazione('bim_esiti_stato');
CALL aura_bim_collazione('bim_giornale');
CALL aura_bim_collazione('bim_giornale_allegati');
CALL aura_bim_collazione('bim_impostazioni');
CALL aura_bim_fk('bim_modelli', 'fk_bim_modelli_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_versioni', 'fk_bim_versioni_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_versioni', 'fk_bim_versioni_modello', 'modello_id', 'bim_modelli');
CALL aura_bim_fk('bim_caricamenti', 'fk_bim_caricamenti_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_viste', 'fk_bim_viste_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_ricerche', 'fk_bim_ricerche_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_segnalazioni', 'fk_bim_segnalazioni_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_commenti', 'fk_bim_commenti_segnalazione', 'segnalazione_id', 'bim_segnalazioni');
CALL aura_bim_fk('bim_verifiche', 'fk_bim_verifiche_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_esiti_stato', 'fk_bim_esiti_stato_verifica', 'verifica_id', 'bim_verifiche');
CALL aura_bim_fk('bim_giornale', 'fk_bim_giornale_ente', 'ente_id', 'enti');
CALL aura_bim_fk('bim_giornale_allegati', 'fk_bim_giornale_allegati_pagina', 'giornale_id', 'bim_giornale');
CALL aura_bim_fk('bim_impostazioni', 'fk_bim_impostazioni_ente', 'ente_id', 'enti');
DROP PROCEDURE aura_bim_collazione;
DROP PROCEDURE aura_bim_fk;

ALTER TABLE bim_esiti_stato MODIFY chiave VARCHAR(191) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_modelli' AS nome UNION ALL SELECT 'bim_versioni' UNION ALL SELECT 'bim_caricamenti'
      UNION ALL SELECT 'bim_viste' UNION ALL SELECT 'bim_ricerche' UNION ALL SELECT 'bim_segnalazioni'
      UNION ALL SELECT 'bim_commenti' UNION ALL SELECT 'bim_verifiche' UNION ALL SELECT 'bim_esiti_stato'
      UNION ALL SELECT 'bim_giornale' UNION ALL SELECT 'bim_giornale_allegati' UNION ALL SELECT 'bim_impostazioni') t;
