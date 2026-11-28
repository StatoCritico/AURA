-- Patrimonio (AURA): visure catastali e unità catastali allineate dalle visure.
-- I file delle visure (PDF, o JSON di visura-api) stanno nella cartella del catasto
-- (Archivi → Percorsi, chiave "catasto"); qui stato, collegamento alla sede e impronta.
-- Dati personali: gli intestatari NON si salvano (restano nei PDF); di ogni unità solo la
-- titolarità ("Proprietà per 1/1") e se è intestata all'ente.
-- Tabelle nuove, nessun dato esistente toccato: si può rilanciare.

CREATE TABLE IF NOT EXISTS visure (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    sede_id       INT NULL,
    tipo          VARCHAR(10) NOT NULL DEFAULT 'attuale',   -- attuale, storica
    catasto       CHAR(1),                                   -- F fabbricati, T terreni
    provincia     VARCHAR(100),
    comune        VARCHAR(150),
    sezione       VARCHAR(5),
    foglio        VARCHAR(10),
    particella    VARCHAR(20),
    subalterno    VARCHAR(10),
    stato         VARCHAR(20) NOT NULL DEFAULT 'da_scaricare',  -- da_scaricare, in_coda, scaricata, allineata, errore
    richiesta_id  VARCHAR(100),
    percorso      VARCHAR(500),
    formato       VARCHAR(10),
    impronta      CHAR(64),
    unita_lette   INT,
    errore        TEXT,
    data_visura   DATE,
    scaricata_il  TIMESTAMP NULL,
    allineata_il  TIMESTAMP NULL,
    utente_id     CHAR(36) NULL,
    note          TEXT,
    nocobase_id   VARCHAR(64),
    extra         JSON,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_visure_stato (ente_id, stato),
    KEY ix_visure_sede (sede_id),
    UNIQUE KEY uq_visure_impronta (ente_id, impronta),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (sede_id) REFERENCES sedi(id) ON DELETE SET NULL,
    FOREIGN KEY (utente_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS catasto_unita (
    id                    INT AUTO_INCREMENT PRIMARY KEY,
    ente_id               CHAR(36) NOT NULL,
    sede_id               INT NULL,
    padiglione_id         INT NULL,
    catasto               CHAR(1) NOT NULL DEFAULT 'F',
    comune                VARCHAR(150),
    codice_comune         VARCHAR(4) NOT NULL DEFAULT '',
    sezione               VARCHAR(5) NOT NULL DEFAULT '',
    foglio                VARCHAR(10) NOT NULL,
    particella            VARCHAR(20) NOT NULL,
    subalterno            VARCHAR(10) NOT NULL DEFAULT '',
    categoria             VARCHAR(10),
    classe                VARCHAR(10),
    consistenza           DOUBLE,
    unita_consistenza     VARCHAR(10),
    superficie_catastale  DOUBLE,
    rendita               DOUBLE,
    zona_censuaria        VARCHAR(10),
    microzona             VARCHAR(10),
    indirizzo             VARCHAR(255),
    piano                 VARCHAR(100),
    qualita               VARCHAR(100),
    classe_terreno        VARCHAR(10),
    superficie_m2         DOUBLE,
    reddito_dominicale    DOUBLE,
    reddito_agrario       DOUBLE,
    titolarita            VARCHAR(150),
    intestata_ente        BOOLEAN NULL,
    soppressa             BOOLEAN NOT NULL DEFAULT FALSE,
    fonte                 VARCHAR(20),          -- visura_pdf, visura_api, manuale, nocobase
    visura_id             INT NULL,
    data_visura           DATE,
    note                  TEXT,
    nocobase_id           VARCHAR(64),
    extra                 JSON,
    created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_catasto_unita (ente_id, catasto, codice_comune, sezione, foglio, particella, subalterno),
    KEY ix_catasto_sede (sede_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (sede_id) REFERENCES sedi(id) ON DELETE SET NULL,
    FOREIGN KEY (padiglione_id) REFERENCES padiglioni(id) ON DELETE SET NULL,
    FOREIGN KEY (visura_id) REFERENCES visure(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SHOW TABLES LIKE 'catasto_unita';
