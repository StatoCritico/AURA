-- AURA - Copia locale dei contratti pubblici dell'ente da ANAC (22/12/2026, progettazione/aura_anac.md,
-- common/anac/) e voce «Contratti pubblici (ANAC)» di Archivi → Server MCP sul servizio mcp-anac.
--
-- anac_impostazioni  per ente: codice fiscale, primo anno, richiesta «Aggiorna ora», avanzamento ed esito.
--                    La copia nasce spenta: la riga si crea con il primo «Aggiorna ora» (circa 6,5 GB da
--                    leggere), poi il worker controlla ogni notte se ANAC ha pubblicato file nuovi
-- anac_file          file già letti (data di modifica e dimensione): un giro interrotto riprende da qui
-- anac_cig           CIG e SmartCIG dell'ente
-- anac_schede        dati collegati al CIG (aggiudicazione, aggiudicatari, CUP, avvio, SAL, fine...)
-- server_mcp         la voce `anac` puntava a un progetto esterno senza licenza: se l'indirizzo e' vuoto o
--                    porta a quel progetto passa a http://mcp-anac:8000/mcp; un altro indirizzo non si tocca
--
-- Tabelle nuove con chiave esterna su enti: set di caratteri e collazione del database (come 0117).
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

CREATE TABLE IF NOT EXISTS anac_impostazioni (
    ente_id              CHAR(36) PRIMARY KEY,
    attivo               BOOLEAN NOT NULL DEFAULT TRUE,
    codice_fiscale       VARCHAR(16),                   -- stazione appaltante; vuoto = Profilo dell'ente
    dal_anno             SMALLINT NOT NULL DEFAULT 2019,
    richiesto_il         DATETIME NULL,                 -- «Aggiorna ora»
    in_corso_dal         DATETIME NULL,
    avanzamento          VARCHAR(300),
    ultima_verifica      DATETIME NULL,
    ultimo_scaricamento  DATETIME NULL,
    esito                VARCHAR(20),                   -- COMPLETATO, PARZIALE, ERRORE
    messaggio            TEXT,
    modificato_da        VARCHAR(100),
    updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_anac_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS anac_file (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    nome                 VARCHAR(100) NOT NULL,         -- cig_csv_2025_08, 20261201-aggiudicatari_csv...
    dataset              VARCHAR(40) NOT NULL,
    data_fonte           DATE NULL,                     -- data di modifica del file di ANAC
    byte                 BIGINT NULL,
    righe                INT NOT NULL DEFAULT 0,        -- righe dell'ente trovate nel file
    letto_il             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_anac_file (ente_id, nome),
    CONSTRAINT fk_anac_file_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS anac_cig (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    cig                  VARCHAR(10) NOT NULL,
    smartcig             BOOLEAN NOT NULL DEFAULT FALSE,
    anno                 SMALLINT NULL,
    data_pubblicazione   DATE NULL,
    oggetto              TEXT,
    oggetto_gara         TEXT,
    natura               VARCHAR(30),                   -- LAVORI, SERVIZI, FORNITURE
    importo              DECIMAL(16,2) NULL,            -- importo del lotto
    importo_sicurezza    DECIMAL(16,2) NULL,
    procedura            VARCHAR(200),
    stato                VARCHAR(60),
    esito                VARCHAR(100),
    centro_costo         VARCHAR(255),
    numero_gara          VARCHAR(40),
    cig_accordo_quadro   VARCHAR(10),
    cpv                  VARCHAR(12),
    cui                  VARCHAR(40),
    pnrr                 BOOLEAN NULL,
    dati                 JSON,
    data_fonte           DATE NULL,
    aggiornato_il        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_anac_cig (ente_id, cig),
    KEY ix_anac_cig_anno (ente_id, anno),
    CONSTRAINT fk_anac_cig_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS anac_schede (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    cig                  VARCHAR(10) NOT NULL,
    tipo                 VARCHAR(30) NOT NULL,          -- aggiudicazioni, aggiudicatari, cup, avvio-contratto...
    chiave               VARCHAR(40) NOT NULL,          -- impronta dei campi che identificano la riga
    dati                 JSON NOT NULL,
    data_fonte           DATE NULL,
    UNIQUE KEY uq_anac_schede (ente_id, cig, tipo, chiave),
    KEY ix_anac_schede_tipo (ente_id, tipo),
    CONSTRAINT fk_anac_schede_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Voce di Archivi → Server MCP (creata dalla 0066)
INSERT IGNORE INTO server_mcp (id, codice, nome, attivo, predefinito, esterno) VALUES
(UUID(), 'anac', 'Contratti pubblici (ANAC)', TRUE, TRUE, FALSE);
UPDATE server_mcp SET
    descrizione = 'Contratti dell''ente nella Banca Dati Nazionale dei Contratti Pubblici di ANAC, dalla copia locale di AURA: ricerca, scheda e verifica del CIG, confronto con i contratti di AURA, contratti per operatore, schede mancanti.',
    url = 'http://mcp-anac:8000/mcp', url_alternativo = NULL, intestazione = 'Authorization', esterno = FALSE, attivo = TRUE,
    sorgente = 'mcp-anac/ (AURA)', licenza = 'AGPL-3.0',
    note = 'Contenitore aura-mcp-anac (docker compose --profile mcp up -d mcp-anac), nessuna porta sull''host. Dati dalla copia locale aggiornata dal worker. Chiave solo se nel servizio c''e'' ANAC_MCP_CHIAVE.'
WHERE codice = 'anac' AND (url IS NULL OR url = '' OR url LIKE '%github.com%');

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'anac_impostazioni' AS nome UNION ALL SELECT 'anac_file' UNION ALL SELECT 'anac_cig'
      UNION ALL SELECT 'anac_schede') t
UNION ALL SELECT 'server_mcp anac', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'anac'
                                               AND url = 'http://mcp-anac:8000/mcp'), 'OK', 'ALTRO INDIRIZZO');
