-- AURA Patrimonio, tabelle che NocoBase non ha (progettazione/aura_nocobase.md).
-- Ambiti, comuni, sedi, padiglioni e catasto sono le tabelle REALI del database NocoBase su
-- datitec (NOCOBASE_DATABASE_URL), lette e scritte direttamente da AURA: qui restano solo
--   visure          visure richieste a visura-api o archiviate nella cartella del catasto
--                   (Archivi → Percorsi, chiave "catasto"); sede_id = sedi.id di NocoBase;
--   catasto_visure  dati dell'ultima visura di un'unità della tabella catasto di NocoBase che la
--                   tabella reale non ha (catasto F/T, classe, rendita, redditi, titolarità...).
-- Dati personali: gli intestatari NON si salvano (restano nei PDF), solo la titolarità
-- ("Proprietà per 1/1") e se l'unità è intestata all'ente.
-- Sostituisce 0030_patrimonio, 0031_catasto_visure e 0032_patrimonio_codice_mef (tabelle
-- parallele a quelle di NocoBase, tolte). Tabelle nuove: si può rilanciare.

-- Sicurezza: questo file va eseguito sul database di AURA, MAI sul database `nocobase` di datitec
-- (AURA non crea né altera le tabelle di NocoBase): si ferma se trova le tabelle di NocoBase.
DROP PROCEDURE IF EXISTS aura_non_su_nocobase;
DELIMITER $$
CREATE PROCEDURE aura_non_su_nocobase()
BEGIN
  -- dal 29/11/2026 (database unico) il database di AURA contiene anche le tabelle dei dati
  -- dell'ufficio tecnico (rup, contratti...): si ferma solo sul vecchio database `nocobase`
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
END$$
DELIMITER ;
CALL aura_non_su_nocobase();
DROP PROCEDURE aura_non_su_nocobase;

CREATE TABLE IF NOT EXISTS visure (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    sede_id       BIGINT UNSIGNED NULL,                      -- sedi.id di NocoBase (altro database)
    tipo          VARCHAR(10) NOT NULL DEFAULT 'attuale',    -- attuale, storica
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
    extra         JSON,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_visure_stato (ente_id, stato),
    KEY ix_visure_sede (sede_id),
    UNIQUE KEY uq_visure_impronta (ente_id, impronta),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (utente_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;  -- set di caratteri del database, come 0001_schema.sql (chiavi esterne su enti e users)

CREATE TABLE IF NOT EXISTS catasto_visure (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    catasto_id          BIGINT UNSIGNED NOT NULL,            -- catasto.id di NocoBase
    catasto_uuid        CHAR(36) NOT NULL,                   -- catasto.uuid di NocoBase (chiave stabile)
    tipo_catasto        CHAR(1),                             -- F fabbricati, T terreni
    comune              VARCHAR(150),
    codice_comune       VARCHAR(4),                          -- codice Belfiore (dalla visura)
    sezione             VARCHAR(5),
    classe              VARCHAR(10),
    consistenza         DOUBLE,
    unita_consistenza   VARCHAR(10),
    rendita             DOUBLE,
    zona_censuaria      VARCHAR(10),
    microzona           VARCHAR(10),
    indirizzo           VARCHAR(255),
    piano               VARCHAR(100),
    qualita             VARCHAR(100),
    classe_terreno      VARCHAR(10),
    superficie_m2       DOUBLE,
    reddito_dominicale  DOUBLE,
    reddito_agrario     DOUBLE,
    titolarita          VARCHAR(150),                        -- es. "Proprietà per 1/1" (nessun nome)
    intestata_ente      TINYINT(1),
    soppressa           TINYINT(1) NOT NULL DEFAULT 0,       -- non più in visura (la riga di NocoBase si chiude)
    fonte               VARCHAR(20),                         -- visura_pdf, visura_api
    visura_id           INT NULL,
    data_visura         DATE,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_catasto_visure_uuid (ente_id, catasto_uuid),
    KEY ix_catasto_visure_catasto (catasto_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (visura_id) REFERENCES visure(id) ON DELETE SET NULL
) ENGINE=InnoDB;  -- set di caratteri del database, come 0001_schema.sql (chiavi esterne su enti e users)

-- Verifica
SHOW TABLES LIKE 'visure';
SHOW TABLES LIKE 'catasto_visure';
