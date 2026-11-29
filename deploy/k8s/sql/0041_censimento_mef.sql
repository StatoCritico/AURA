-- Archivi → Censimento MEF (common/patrimonio/import_mef.py): righe del censimento «Patrimonio
-- della PA» del MEF (CC BY 4.0) dell'ente, tabella di appoggio da cui si popolano le sedi e il
-- catasto (tabelle `sedi` e `catasto_unita` del patrimonio, migrazioni 0030–0039). Ogni nuova
-- importazione dello stesso anno sostituisce le righe dell'ente. Non contiene il soggetto
-- cedente né il suo codice fiscale (possono essere persone fisiche).
-- Tabella nuova, nessun dato esistente toccato: si può rilanciare.
CREATE TABLE IF NOT EXISTS mef_immobili (
    id                 BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    anno               SMALLINT NOT NULL,
    id_bene            VARCHAR(40) NOT NULL,
    natura             VARCHAR(20),               -- FABBRICATO, TERRENO
    amministrazione    VARCHAR(300),
    amm_cf             VARCHAR(16),
    comune             VARCHAR(100),
    comune_cod         VARCHAR(4),
    provincia          VARCHAR(100),
    indirizzo          VARCHAR(300),
    civico             VARCHAR(30),
    lat                DOUBLE,
    lon                DOUBLE,
    geo_fonte          VARCHAR(40),
    id_catastale       VARCHAR(1000),
    tipologia          VARCHAR(200),
    superficie_mq      DOUBLE,
    cubatura_mc        DOUBLE,
    id_compendio       VARCHAR(40),
    compendio          VARCHAR(300),
    titolo_proprieta   VARCHAR(100),
    titolo_detenzione  VARCHAR(100),
    dati               JSON NOT NULL,             -- tutte le colonne della riga con i nomi brevi
    importato_il       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_mef_immobili_ente (ente_id, anno),
    KEY ix_mef_immobili_bene (ente_id, anno, id_bene),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'mef_immobili';
