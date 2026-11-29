-- AURA, area contratti: operatori economici, contratti, ruoli e ordini di lavoro (per ente).
-- `sede_id` punta a un immobile del patrimonio senza vincolo (tabella di un'altra area).
-- `nocobase_id` e `dati_extra` servono all'importazione da NocoBase: id di origine per
-- reimportare senza duplicati e colonne non ancora mappate. Tabelle nuove: si può rilanciare.

CREATE TABLE IF NOT EXISTS operatori_economici (
    id               CHAR(36) PRIMARY KEY,
    ente_id          CHAR(36) NOT NULL,
    ragione_sociale  VARCHAR(255) NOT NULL,
    codice_fiscale   VARCHAR(16),
    partita_iva      VARCHAR(11),
    forma_giuridica  VARCHAR(100),
    indirizzo        VARCHAR(255),
    cap              VARCHAR(10),
    comune           VARCHAR(100),
    provincia        VARCHAR(5),
    pec              VARCHAR(255),
    email            VARCHAR(255),
    telefono         VARCHAR(50),
    referente        VARCHAR(255),
    note             TEXT,
    nocobase_id      VARCHAR(64),
    dati_extra       JSON,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_operatori_ragione (ente_id, ragione_sociale),
    KEY ix_operatori_piva (ente_id, partita_iva),
    KEY ix_operatori_cf (ente_id, codice_fiscale),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS contratti (
    id                    CHAR(36) PRIMARY KEY,
    ente_id               CHAR(36) NOT NULL,
    tipo_id               INT NOT NULL,
    parent_id             CHAR(36),            -- accordo quadro del contratto applicativo
    codice_id             INT,                 -- codice degli appalti vigente alla nascita
    categoria_id          INT,
    classificazione_id    INT,
    operatore_id          CHAR(36),
    sede_id               CHAR(36),            -- immobile del patrimonio (facoltativo)
    anno                  INT,
    numero                VARCHAR(50),
    cig                   VARCHAR(20),
    cup                   VARCHAR(20),
    oggetto               TEXT NOT NULL,
    importo_base          DECIMAL(14,2),
    importo_aggiudicato   DECIMAL(14,2),
    oneri_sicurezza       DECIMAL(14,2),
    importo_contrattuale  DECIMAL(14,2),
    data_nascita          DATE,                -- avvio del procedimento
    data_stipula          DATE,
    data_inizio           DATE,
    data_fine             DATE,
    stato                 VARCHAR(30),
    note                  TEXT,
    nocobase_id           VARCHAR(64),
    dati_extra            JSON,
    created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_contratti_anno (ente_id, anno),
    KEY ix_contratti_tipo (ente_id, tipo_id),
    KEY ix_contratti_cig (cig),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (tipo_id) REFERENCES tipi_contratto(id),
    FOREIGN KEY (parent_id) REFERENCES contratti(id) ON DELETE SET NULL,
    FOREIGN KEY (codice_id) REFERENCES codici_appalti(id),
    FOREIGN KEY (categoria_id) REFERENCES categorie_contratto(id),
    FOREIGN KEY (classificazione_id) REFERENCES classificazioni_intervento(id),
    FOREIGN KEY (operatore_id) REFERENCES operatori_economici(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS contratto_ruoli (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    contratto_id   CHAR(36),                   -- contratto su cui si svolge il ruolo
    tipo_ruolo_id  INT NOT NULL,
    incarico_id    CHAR(36),                   -- incarico professionale che affida il ruolo
    persona        VARCHAR(255),
    utente_id      CHAR(36),
    operatore_id   CHAR(36),
    data_inizio    DATE,
    data_fine      DATE,
    note           TEXT,
    nocobase_id    VARCHAR(64),
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_ruoli_contratto (contratto_id),
    KEY ix_ruoli_incarico (incarico_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (contratto_id) REFERENCES contratti(id) ON DELETE CASCADE,
    FOREIGN KEY (tipo_ruolo_id) REFERENCES tipi_ruolo(id),
    FOREIGN KEY (incarico_id) REFERENCES contratti(id) ON DELETE SET NULL,
    FOREIGN KEY (utente_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (operatore_id) REFERENCES operatori_economici(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ordini_lavoro (
    id            CHAR(36) PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    contratto_id  CHAR(36) NOT NULL,           -- affidamento o contratto applicativo
    numero        INT NOT NULL,
    oggetto       TEXT,
    progetto      VARCHAR(255),
    cup           VARCHAR(20),
    data_avvio    DATE,
    data_fine     DATE,
    importo       DECIMAL(14,2),
    capitolo      VARCHAR(100),                -- capitolo contabile
    sede_id       CHAR(36),
    note          TEXT,
    nocobase_id   VARCHAR(64),
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_odl_contratto_numero (contratto_id, numero),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (contratto_id) REFERENCES contratti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'contratt%';
