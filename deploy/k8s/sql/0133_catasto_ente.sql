-- AURA – Catasto dell'ente dall'Agenzia delle Entrate e Identifica in tre schede (22/12/2026, migrazione 0133).
--
-- 1. catasto: tutte le unità intestate all'ente lette dalla Consultazione personale (Visure → «Leggi l'elenco degli
--    immobili dell'ente» con «Popola il Catasto»). Le unità non ancora associate a una sede stanno sulla sede di
--    ambito NXXX del comune (decisione dell'utente del 22/12/2026); `associata` = 0 finché non si associano in
--    Patrimonio → Identifica. sede_id diventa facoltativa solo per le poche unità fuori dai comuni dell'ente.
--    Colonne nuove con i dati della visura per soggetto: tipo (F/T), codice catastale del comune, sezione, classe,
--    consistenza, rendita, qualità e redditi dei terreni, indirizzo e piano, identificativi graffati, dati completi
--    (JSON), sede proposta con il motivo, data dell'ultima lettura dall'Agenzia, riferimento della particella nel WFS.
-- 2. catasto_fogli: fogli di mappa (CadastralZoning del WFS dell'Agenzia) con il riquadro, trovati a riquadri sul
--    comune; servono a cercare le particelle di un foglio.
-- 3. catasto_particelle: forma (GeoJSON) e centro delle particelle delle unità del catasto, dal WFS.
-- 4. catasto_ricerche: avanzamento della ricerca dei fogli e delle particelle per comune (di notte o col pulsante).
-- Tutto rieseguibile: colonne e tabelle si aggiungono solo se mancano; i dati esistenti non cambiano (le righe già
-- presenti restano associate).

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase`.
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

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

-- 1. catasto
ALTER TABLE catasto MODIFY sede_id BIGINT UNSIGNED NULL
  COMMENT 'Sede (vera, o di ambito NXXX se non ancora associata); vuota solo fuori dai comuni dell''ente';
CALL aura_aggiungi_colonna('catasto', 'tipo_catasto', 'CHAR(1) NULL COMMENT ''F fabbricati, T terreni''');
CALL aura_aggiungi_colonna('catasto', 'belfiore', 'CHAR(4) NULL COMMENT ''Codice catastale del comune''');
CALL aura_aggiungi_colonna('catasto', 'sezione', 'VARCHAR(5) NULL COMMENT ''Sezione (urbana o censuaria)''');
CALL aura_aggiungi_colonna('catasto', 'classe', 'VARCHAR(10) NULL');
CALL aura_aggiungi_colonna('catasto', 'consistenza', 'VARCHAR(40) NULL');
CALL aura_aggiungi_colonna('catasto', 'rendita_euro', 'DECIMAL(14,2) NULL');
CALL aura_aggiungi_colonna('catasto', 'qualita', 'VARCHAR(60) NULL COMMENT ''Qualita colturale (terreni)''');
CALL aura_aggiungi_colonna('catasto', 'superficie_terreno_mq', 'DECIMAL(12,2) NULL COMMENT ''Superficie del terreno (m2)''');
CALL aura_aggiungi_colonna('catasto', 'reddito_dominicale_euro', 'DECIMAL(12,2) NULL');
CALL aura_aggiungi_colonna('catasto', 'reddito_agrario_euro', 'DECIMAL(12,2) NULL');
CALL aura_aggiungi_colonna('catasto', 'indirizzo_catastale', 'VARCHAR(255) NULL COMMENT ''Indirizzo della visura''');
CALL aura_aggiungi_colonna('catasto', 'piano', 'VARCHAR(60) NULL');
CALL aura_aggiungi_colonna('catasto', 'graffati', 'JSON NULL COMMENT ''Altri identificativi della stessa unita''');
CALL aura_aggiungi_colonna('catasto', 'dati_agenzia', 'JSON NULL COMMENT ''Dati della visura per soggetto''');
CALL aura_aggiungi_colonna('catasto', 'associata', 'TINYINT(1) NOT NULL DEFAULT 1 COMMENT ''0 = sulla sede di ambito, da associare''');
CALL aura_aggiungi_colonna('catasto', 'sede_proposta_id', 'BIGINT UNSIGNED NULL COMMENT ''Sede proposta da AURA''');
CALL aura_aggiungi_colonna('catasto', 'proposta_motivo', 'VARCHAR(200) NULL');
CALL aura_aggiungi_colonna('catasto', 'agenzia_visto_il', 'DATE NULL COMMENT ''Ultima lettura dell''''elenco dell''''Agenzia che la contiene''');
CALL aura_aggiungi_colonna('catasto', 'rif_particella', 'VARCHAR(40) NULL COMMENT ''Riferimento della particella nel WFS, es. H199A007600.10''');
DROP PROCEDURE aura_aggiungi_colonna;

SET @aura_ix := (SELECT COUNT(*) FROM information_schema.STATISTICS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catasto' AND INDEX_NAME = 'ix_catasto_identificativo');
SET @aura_sql := IF(@aura_ix = 0, 'ALTER TABLE catasto ADD KEY ix_catasto_identificativo (belfiore, foglio, particella)', 'SELECT 1');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- 2-4. tabelle della ricerca delle particelle (come catasto_mappa, 0111: chiave esterna su enti)
CREATE TABLE IF NOT EXISTS catasto_fogli (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    rif             VARCHAR(20) NOT NULL,                 -- es. H199A007600 (comune, sezione, foglio, allegato, sviluppo)
    belfiore        CHAR(4) NOT NULL,
    foglio          INT NOT NULL,
    riquadro        JSON NOT NULL,                        -- [ovest, sud, est, nord] in gradi
    letto_il        DATETIME NOT NULL,
    UNIQUE KEY uq_catasto_fogli (ente_id, rif),
    KEY ix_catasto_fogli_foglio (ente_id, belfiore, foglio),
    CONSTRAINT fk_catasto_fogli_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS catasto_particelle (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    rif             VARCHAR(40) NOT NULL,                 -- es. H199A007600.10
    belfiore        CHAR(4) NOT NULL,
    foglio          INT NOT NULL,
    numero          VARCHAR(10) NOT NULL,
    geometria       JSON,                                 -- GeoJSON MultiPolygon (lon, lat)
    lat             DOUBLE,
    lon             DOUBLE,
    letta_il        DATETIME NOT NULL,
    UNIQUE KEY uq_catasto_particelle (ente_id, rif),
    KEY ix_catasto_particelle_numero (ente_id, belfiore, foglio, numero),
    CONSTRAINT fk_catasto_particelle_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS catasto_ricerche (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    belfiore        CHAR(4) NOT NULL,
    stato           VARCHAR(12) NOT NULL DEFAULT 'da_fare',  -- da_fare | in_corso | fatta | errore
    riquadri_fatti  INT NOT NULL DEFAULT 0,
    riquadri_totali INT NOT NULL DEFAULT 0,
    trovate         INT NOT NULL DEFAULT 0,
    mancanti        INT NOT NULL DEFAULT 0,
    iniziata_il     DATETIME NULL,
    finita_il       DATETIME NULL,
    errore          VARCHAR(500),
    UNIQUE KEY uq_catasto_ricerche (ente_id, belfiore),
    CONSTRAINT fk_catasto_ricerche_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Verifica
SELECT 'colonne nuove di catasto' AS controllo, COUNT(*) AS valore FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catasto'
    AND COLUMN_NAME IN ('tipo_catasto','belfiore','sezione','classe','consistenza','rendita_euro','qualita',
                        'superficie_terreno_mq','reddito_dominicale_euro','reddito_agrario_euro','indirizzo_catastale',
                        'piano','graffati','dati_agenzia','associata','sede_proposta_id','proposta_motivo',
                        'agenzia_visto_il','rif_particella')
UNION ALL SELECT 'catasto.sede_id facoltativa', IF(IS_NULLABLE = 'YES', 1, 0) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catasto' AND COLUMN_NAME = 'sede_id'
UNION ALL SELECT 'tabelle nuove', COUNT(*) FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('catasto_fogli','catasto_particelle','catasto_ricerche');
