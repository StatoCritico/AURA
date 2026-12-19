-- AURA Contratti, tabelle che NocoBase non ha (progettazione/aura_nocobase.md).
-- Contratti, operatori, tipi di contratto, classificazioni, ruoli e interventi sono le tabelle
-- REALI del database NocoBase in produzione (NOCOBASE_DATABASE_URL). Qui restano:
--   contratti_aura  dati di AURA per contratto di NocoBase (contratto_id e uuid): data di nascita;
--   ordini_lavoro   ordini di lavoro di affidamenti e contratti applicativi di NocoBase.
-- Le categorie (lettera del codice AAXNN), i tipi di ruolo (ruoli.tipo_ruolo), le
-- classificazioni e i CODICI DEGLI APPALTI sono quelli di NocoBase: nessuna tabella qui.
-- 29/11/2026 (decisione dell'utente): la tabella codici_appalti di AURA (CC01-CC06) è tolta, si usa
-- quella unica di NocoBase (servizio di documenti, D73: D163, D50, D50C, D36, D36C) e il codice del
-- contratto è contratti.codice_appalti_id di NocoBase (deploy/datitec/codici_appalti_unificati.py).
-- Sostituisce 0050_contratti_riferimenti, 0051_contratti_operatori e 0052_contratti_cartella
-- (tabelle parallele a quelle di NocoBase, tolte). Tabelle nuove: si può rilanciare.

-- Sicurezza: questo file va eseguito sul database di AURA, MAI sul database `nocobase` di produzione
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

CREATE TABLE IF NOT EXISTS contratti_aura (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    contratto_id       BIGINT UNSIGNED NOT NULL,              -- contratti.id di NocoBase
    contratto_uuid     CHAR(36),                              -- contratti.uuid di NocoBase
    data_nascita       DATE,                                  -- avvio del procedimento: decide il CCNN
    note               TEXT,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_contratti_aura_contratto (ente_id, contratto_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri del database, come 0001_schema.sql (chiavi esterne su enti e users)

CREATE TABLE IF NOT EXISTS ordini_lavoro (
    id              CHAR(36) PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    contratto_id    BIGINT UNSIGNED NOT NULL,                 -- contratti.id di NocoBase
    contratto_uuid  CHAR(36),
    numero          INT NOT NULL,
    oggetto         TEXT,
    progetto        VARCHAR(255),
    cup             VARCHAR(20),
    data_avvio      DATE,
    data_fine       DATE,
    importo         DECIMAL(14,2),
    capitolo        VARCHAR(100),
    sede_id         BIGINT UNSIGNED NULL,                     -- sedi.id di NocoBase
    note            TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_odl_contratto_numero (ente_id, contratto_id, numero),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri del database, come 0001_schema.sql (chiavi esterne su enti e users)

-- Verifica
SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
 AND TABLE_NAME IN ('contratti_aura', 'ordini_lavoro');
