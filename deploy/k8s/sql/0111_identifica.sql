-- AURA, Patrimonio → Identifica (18/12/2026, progettazione/aura_patrimonio.md): particelle catastali scelte
-- sulla mappa per una sede. La pagina Identifica scrive le righe nella tabella `catasto` (foglio e particella,
-- subalterno vuoto o quelli indicati) e qui tiene, per ogni particella scelta o tolta:
--   - il riferimento nazionale dell'Agenzia delle Entrate (codice Belfiore, sezione, foglio, numero), che la
--     tabella catasto non ha (manca il comune catastale come codice catastale);
--   - la geometria della particella presa dal WFS dell'AdE al momento della scelta (GeoJSON MultiPolygon,
--     lon/lat): il contorno della sede sulla mappa si disegna da qui, senza cercare le particelle entro
--     250 m dal punto (contorni.py, VERSIONE 3); il giro notturno la rinnova;
--   - lo stato: `inclusa` (fa parte della sede) o `esclusa` (non va disegnata per la sede, anche se la
--     tabella catasto la ha o se contiene il punto della sede);
--   - chi l'ha scelta e quando, e gli uuid delle righe della tabella catasto create (catasto_uuid).
-- Nella stessa migrazione (18/12/2026 sera) la tabella `tetti_scelti`: i tetti disegnati dagli utenti nella vista
-- «Modello» della mappa (tegola, come in EuGEnio): per ogni corpo degli archivi 3D di EuGEnio (archivio + id del corpo)
-- forma (auto, capanna, padiglione, monofalda, piano) e inclinazione in gradi; valgono per tutti gli utenti dell'ente e
-- prevalgono sulle stime (rilievo, LiDAR, colmo, ipotesi).
-- Tabelle nuove, nessuna modifica alle altre: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS catasto_mappa (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    sede_id         BIGINT UNSIGNED NOT NULL,             -- sedi.id della tabella sedi
    rif             VARCHAR(40) NOT NULL,                 -- riferimento nazionale AdE, es. H199A012400.308
    belfiore        CHAR(4) NOT NULL,                     -- codice catastale del comune (ISTAT)
    sezione         VARCHAR(2),
    foglio          INT NOT NULL,
    numero          VARCHAR(10) NOT NULL,                 -- numero di particella
    stato           VARCHAR(10) NOT NULL DEFAULT 'inclusa',  -- inclusa | esclusa
    geometria       JSON,                                 -- GeoJSON MultiPolygon (lon, lat)
    geometria_il    DATETIME NULL,                        -- ultima lettura della geometria dal WFS
    catasto_uuid    JSON,                                 -- uuid delle righe della tabella catasto create da qui
    utente_id       CHAR(36) NULL,
    utente          VARCHAR(100),
    note            VARCHAR(500),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_catasto_mappa (ente_id, sede_id, rif),
    KEY ix_catasto_mappa_particella (ente_id, belfiore, foglio, numero),
    KEY ix_catasto_mappa_sede (sede_id),
    CONSTRAINT fk_catasto_mappa_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri del database, come 0095_webhook.sql (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS tetti_scelti (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    archivio        VARCHAR(200) NOT NULL,                -- archivio di EuGEnio, es. cc-by/er/cesena (come la chiave di EuGEnio)
    corpo_id        VARCHAR(80) NOT NULL,                 -- id del corpo nell'archivio
    forma           VARCHAR(12) NOT NULL DEFAULT 'auto',  -- auto | capanna | padiglione | monofalda | piano
    inclinazione    DOUBLE,                               -- gradi, da 5 a 60 (vuota per «piano»)
    utente_id       CHAR(36) NULL,
    utente          VARCHAR(100),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_tetti_scelti (ente_id, archivio, corpo_id),
    CONSTRAINT fk_tetti_scelti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Verifica
SHOW TABLES LIKE 'catasto_mappa';
SHOW TABLES LIKE 'tetti_scelti';
