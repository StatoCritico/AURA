-- AURA Contratti, tabelle che NocoBase non ha (progettazione/aura_nocobase.md).
-- Contratti, operatori, tipi di contratto, classificazioni, ruoli e interventi sono le tabelle
-- REALI del database NocoBase su datitec (NOCOBASE_DATABASE_URL). Qui restano:
--   codici_appalti  evoluzioni del codice degli appalti dal D.Lgs. 50/2016 (CC01-CC06): il CCNN
--                   si assegna al contratto quando nasce, così i modelli di atto seguono la
--                   disciplina vigente alla sua nascita (fonti in progettazione/aura_contratti.md;
--                   per il D.Lgs. 36/2023 la data di efficacia, 1/7/2023). NB: NocoBase ha una sua
--                   tabella codici_appalti (servizio di documenti, D73) che AURA non usa;
--   contratti_aura  dati di AURA per contratto di NocoBase (contratto_id e uuid): CCNN e nascita;
--   ordini_lavoro   ordini di lavoro di affidamenti e contratti applicativi di NocoBase.
-- Le categorie (lettera del codice AAXNN), i tipi di ruolo (ruoli.tipo_ruolo) e le
-- classificazioni sono quelli di NocoBase: nessuna tabella qui.
-- Sostituisce 0050_contratti_riferimenti, 0051_contratti_operatori e 0052_contratti_cartella
-- (tabelle parallele a quelle di NocoBase, tolte). Tabelle nuove: si può rilanciare.

-- Sicurezza: questo file va eseguito sul database di AURA, MAI sul database `nocobase` di datitec
-- (AURA non crea né altera le tabelle di NocoBase): si ferma se trova le tabelle di NocoBase.
DROP PROCEDURE IF EXISTS aura_non_su_nocobase;
DELIMITER $$
CREATE PROCEDURE aura_non_su_nocobase()
BEGIN
  IF DATABASE() = 'nocobase' OR EXISTS (SELECT 1 FROM information_schema.TABLES
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('contratti_storico', 'rup', 'richieste_documenti')) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
END$$
DELIMITER ;
CALL aura_non_su_nocobase();
DROP PROCEDURE aura_non_su_nocobase;

CREATE TABLE IF NOT EXISTS codici_appalti (
    id                     INT AUTO_INCREMENT PRIMARY KEY,
    ccnn                   VARCHAR(10) NOT NULL,
    denominazione          VARCHAR(255) NOT NULL,
    riferimento_normativo  VARCHAR(500),
    urn_normattiva         VARCHAR(255),
    vigenza_inizio         DATE,
    vigenza_fine           DATE,
    note                   TEXT,
    UNIQUE KEY uq_codici_appalti_ccnn (ccnn)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS contratti_aura (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    contratto_id       BIGINT UNSIGNED NOT NULL,              -- contratti.id di NocoBase
    contratto_uuid     CHAR(36),                              -- contratti.uuid di NocoBase
    codice_appalti_id  INT NULL,
    data_nascita       DATE,                                  -- avvio del procedimento: decide il CCNN
    note               TEXT,
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_contratti_aura_contratto (ente_id, contratto_id),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    FOREIGN KEY (codice_appalti_id) REFERENCES codici_appalti(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Voci iniziali dei codici degli appalti --------------------------------------------------------

INSERT IGNORE INTO codici_appalti (ccnn, denominazione, riferimento_normativo, urn_normattiva, vigenza_inizio, vigenza_fine, note) VALUES
    ('CC01', 'Codice dei contratti pubblici (D.Lgs. 50/2016)',
     'D.Lgs. 18 aprile 2016, n. 50 (GU n. 91 del 19/04/2016)',
     'urn:nir:stato:decreto.legislativo:2016-04-18;50', '2016-04-19', '2019-04-18',
     'In vigore dal giorno della pubblicazione; abrogato dal 1/7/2023 (art. 226 D.Lgs. 36/2023), si applica ai procedimenti in corso.'),
    ('CC02', 'D.Lgs. 50/2016 come modificato dallo "Sblocca cantieri" (D.L. 32/2019)',
     'D.L. 18 aprile 2019, n. 32 (GU n. 92 del 18/04/2019), conv. L. 14 giugno 2019, n. 55',
     'urn:nir:stato:decreto.legge:2019-04-18;32', '2019-04-19', '2020-07-16',
     'Legge di conversione in vigore dal 18/6/2019.'),
    ('CC03', 'D.Lgs. 50/2016 come modificato dal D.L. Semplificazioni (D.L. 76/2020)',
     'D.L. 16 luglio 2020, n. 76 (GU n. 178 del 16/07/2020), conv. L. 11 settembre 2020, n. 120',
     'urn:nir:stato:decreto.legge:2020-07-16;76', '2020-07-17', '2021-05-31',
     'Legge di conversione in vigore dal 15/9/2020.'),
    ('CC04', 'D.Lgs. 50/2016 come modificato dal D.L. Semplificazioni-bis/PNRR (D.L. 77/2021)',
     'D.L. 31 maggio 2021, n. 77 (GU n. 129 del 31/05/2021), conv. L. 29 luglio 2021, n. 108',
     'urn:nir:stato:decreto.legge:2021-05-31;77', '2021-06-01', '2023-06-30', NULL),
    ('CC05', 'Nuovo codice dei contratti pubblici (D.Lgs. 36/2023)',
     'D.Lgs. 31 marzo 2023, n. 36 (GU n. 77 del 31/03/2023, S.O. n. 12)',
     'urn:nir:stato:decreto.legislativo:2023-03-31;36', '2023-07-01', '2024-12-30',
     'In vigore dal 1/4/2023, efficace dal 1/7/2023 (art. 229): si usa la data di efficacia.'),
    ('CC06', 'D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)',
     'D.Lgs. 31 dicembre 2024, n. 209 (GU n. 305 del 31/12/2024, S.O. n. 45)',
     'urn:nir:stato:decreto.legislativo:2024-12-31;209', '2024-12-31', NULL,
     'In vigore il giorno della pubblicazione, senza disciplina transitoria generale.');


-- Verifica
SELECT ccnn, denominazione, vigenza_inizio, vigenza_fine FROM codici_appalti ORDER BY ccnn;
