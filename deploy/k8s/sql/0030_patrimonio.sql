-- Patrimonio (AURA, progettazione/aura_patrimonio.md): ambiti, comuni, sedi e padiglioni
-- dell'AUSL. Schema ispirato al censimento MEF «Patrimonio della PA»; le colonne dell'export
-- NocoBase che non hanno un posto vanno in `extra` (deploy/manutenzione/importa_nocobase.py).
-- Id interi come NocoBase (nocobase_id conserva l'id d'origine). Modelli ORM in
-- common/patrimonio/modelli.py. Tabelle nuove, nessun dato esistente toccato: si può rilanciare.

CREATE TABLE IF NOT EXISTS ambiti (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    codice        VARCHAR(30),
    nome          VARCHAR(150) NOT NULL,
    descrizione   TEXT,
    responsabile  VARCHAR(150),
    note          TEXT,
    nocobase_id   VARCHAR(64),
    extra         JSON,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_ambiti_codice (ente_id, codice),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS comuni (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    ambito_id         INT NULL,
    nome              VARCHAR(150) NOT NULL,
    codice_istat      VARCHAR(6),
    codice_catastale  VARCHAR(4),                -- Belfiore, es. H294 Rimini
    provincia         VARCHAR(2),                -- sigla
    provincia_nome    VARCHAR(100),              -- per visura-api (provincia per nome)
    cap               VARCHAR(5),
    lat               DOUBLE,
    lon               DOUBLE,
    note              TEXT,
    nocobase_id       VARCHAR(64),
    extra             JSON,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_comuni_istat (ente_id, codice_istat),
    KEY ix_comuni_ambito (ambito_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (ambito_id) REFERENCES ambiti(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS sedi (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    codice              VARCHAR(30),
    denominazione       VARCHAR(255) NOT NULL,
    tipologia           VARCHAR(20) NOT NULL DEFAULT 'immobile',  -- immobile, terreno, reddito
    dismesso            BOOLEAN NOT NULL DEFAULT FALSE,
    ha_padiglioni       BOOLEAN NOT NULL DEFAULT FALSE,
    ambito_id           INT NULL,
    comune_id           INT NULL,
    indirizzo           VARCHAR(255),
    civico              VARCHAR(20),
    cap                 VARCHAR(5),
    lat                 DOUBLE,
    lon                 DOUBLE,
    destinazione_uso    VARCHAR(150),
    utilizzo            VARCHAR(150),            -- "Utilizzo del bene" del MEF
    titolo_possesso     VARCHAR(100),            -- proprietà, locazione, comodato...
    quota_proprieta     DOUBLE,
    canone_annuo        DOUBLE,
    superficie_lorda    DOUBLE,
    superficie_utile    DOUBLE,
    superficie_terreno  DOUBLE,
    volume              DOUBLE,
    anno_costruzione    INT,
    epoca_costruzione   VARCHAR(50),
    piani_fuori_terra   INT,
    piani_interrati     INT,
    vincolo             VARCHAR(100),
    sezione             VARCHAR(5),
    foglio              VARCHAR(10),
    particella          VARCHAR(20),
    altre_particelle    TEXT,                    -- "foglio/particella; ..."
    id_bene_mef         VARCHAR(50),
    data_dismissione    DATE,
    note                TEXT,
    nocobase_id         VARCHAR(64),
    extra               JSON,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_sedi_codice (ente_id, codice),
    KEY ix_sedi_filtri (ente_id, tipologia, dismesso),
    KEY ix_sedi_ambito (ambito_id),
    KEY ix_sedi_comune (comune_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (ambito_id) REFERENCES ambiti(id) ON DELETE SET NULL,
    FOREIGN KEY (comune_id) REFERENCES comuni(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS padiglioni (
    id                 INT AUTO_INCREMENT PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    sede_id            INT NOT NULL,
    codice             VARCHAR(30),
    denominazione      VARCHAR(255) NOT NULL,
    destinazione_uso   VARCHAR(150),
    dismesso           BOOLEAN NOT NULL DEFAULT FALSE,
    piani_fuori_terra  INT,
    piani_interrati    INT,
    superficie_lorda   DOUBLE,
    superficie_utile   DOUBLE,
    volume             DOUBLE,
    anno_costruzione   INT,
    foglio             VARCHAR(10),
    particella         VARCHAR(20),
    subalterni         VARCHAR(255),
    lat                DOUBLE,
    lon                DOUBLE,
    note               TEXT,
    nocobase_id        VARCHAR(64),
    extra              JSON,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_padiglioni_codice (ente_id, sede_id, codice),
    KEY ix_padiglioni_sede (sede_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (sede_id) REFERENCES sedi(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SHOW TABLES LIKE 'sedi';
