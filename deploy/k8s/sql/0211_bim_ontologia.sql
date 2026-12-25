-- AURA - Voce BIM: classi openBIM, ontologia dell'ente e voce «BIM» di Archivi → Server MCP (24/12/2026,
-- progettazione/aura_bim.md, common/bim/ontologia.py e classi.py).
--
-- bim_classi               classi importate: IFC (file incluso in common/bim/dati), dizionari di bSDD, file JSON/CSV
-- bim_ontologia_classi     classi dell'ente (gerarchia con padre_id), con la classe IFC e la categoria degli asset
-- bim_ontologia_proprieta  proprietà attese di ogni classe (Pset, tipo, unità, obbligatorietà, valori ammessi)
-- bim_ontologia_relazioni  relazioni fra classi (parte_di, alimenta, serve, si_trova_in, controllata_da o altre)
-- server_mcp               riga `bim` DISATTIVATA: si accende da Archivi → Server MCP quando c'e' il contenitore mcp-bim
--
-- I codici delle classi importate e i nomi di Pset e proprietà distinguono maiuscole e minuscole (collazione binaria).
-- Tabelle nuove con chiave esterna su enti: set di caratteri e collazione del database (come 0117 e 0135).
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

CREATE TABLE IF NOT EXISTS bim_classi (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    sistema        VARCHAR(10) NOT NULL,          -- ifc, bsdd, altro
    versione       VARCHAR(120) NOT NULL,         -- IFC4, IFC4X3; bSDD: organizzazione/dizionario/versione
    codice         VARCHAR(150) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    nome           VARCHAR(400) NOT NULL,
    nome_it        VARCHAR(400) NULL,             -- solo se sicuro: vuoto = si mostra il nome originale
    padre          VARCHAR(150) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL,  -- codice, stesso sistema e versione
    uri            VARCHAR(500) NULL,
    dati           JSON NULL,                     -- astratta, tipi predefiniti, Pset, proprietà, licenza...
    aggiornato_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_classi (ente_id, sistema, versione, codice),
    KEY ix_bim_classi_padre (ente_id, sistema, versione, padre),
    CONSTRAINT fk_bim_classi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ontologia_classi (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    codice            VARCHAR(60) NOT NULL,
    nome              VARCHAR(255) NOT NULL,
    descrizione       TEXT NULL,
    padre_id          CHAR(36) NULL,
    classe_ifc        VARCHAR(100) NULL,          -- es. IfcPump; vuota = quella della classe padre
    tipo_predefinito  VARCHAR(100) NULL,          -- es. CIRCULATOR
    codice_categoria  VARCHAR(20) NULL,           -- categoria degli asset dell'ente
    colore            VARCHAR(9) NULL,            -- #RRGGBB
    creato_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_bim_ontologia_classi (ente_id, codice),
    KEY ix_bim_ontologia_classi_padre (padre_id),
    CONSTRAINT fk_bim_ontologia_classi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_bim_ontologia_classi_padre FOREIGN KEY (padre_id) REFERENCES bim_ontologia_classi(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ontologia_proprieta (
    id             CHAR(36) PRIMARY KEY,
    classe_id      CHAR(36) NOT NULL,
    pset           VARCHAR(150) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    nome           VARCHAR(150) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    tipo           VARCHAR(60) NOT NULL DEFAULT 'testo',  -- testo, numero, intero, booleano, data o un tipo IFC
    unita          VARCHAR(30) NULL,
    obbligatoria   BOOLEAN NOT NULL DEFAULT FALSE,
    valori         JSON NULL,                     -- {"ammessi": [...], "minimo": n, "massimo": n, "modello": "regex"}
    uri            VARCHAR(500) NULL,
    UNIQUE KEY uq_bim_ontologia_proprieta (classe_id, pset, nome),
    CONSTRAINT fk_bim_ontologia_proprieta_classe FOREIGN KEY (classe_id) REFERENCES bim_ontologia_classi(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS bim_ontologia_relazioni (
    id             CHAR(36) PRIMARY KEY,
    da_id          CHAR(36) NOT NULL,
    tipo           VARCHAR(60) NOT NULL,
    a_id           CHAR(36) NOT NULL,
    UNIQUE KEY uq_bim_ontologia_relazioni (da_id, tipo, a_id),
    KEY ix_bim_ontologia_relazioni_a (a_id),
    CONSTRAINT fk_bim_ontologia_relazioni_da FOREIGN KEY (da_id) REFERENCES bim_ontologia_classi(id) ON DELETE CASCADE,
    CONSTRAINT fk_bim_ontologia_relazioni_a FOREIGN KEY (a_id) REFERENCES bim_ontologia_classi(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Voce di Archivi → Server MCP: nasce disattivata; se c'e' gia' (rilancio) non si tocca niente
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, intestazione, attivo, predefinito, esterno, sorgente, licenza, note) VALUES
(UUID(), 'bim', 'BIM',
 'Modelli IFC dell''ente (sola lettura): elenco, ricerca degli elementi, quantità, segnalazioni BCF, esiti delle verifiche, giornale dei lavori, ontologia. Vede TUTTI i modelli dell''ente, senza i permessi del singolo utente.',
 'http://mcp-bim:8000/mcp', 'Authorization', FALSE, TRUE, FALSE, 'mcp-bim/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-bim (docker compose --profile mcp up -d mcp-bim), nessuna porta sull''host. Chi puo'' usare i server MCP legge i dati di tutti i modelli dell''ente. Chiave solo se nel servizio c''e'' BIM_MCP_CHIAVE.');

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_classi' AS nome UNION ALL SELECT 'bim_ontologia_classi' UNION ALL SELECT 'bim_ontologia_proprieta'
      UNION ALL SELECT 'bim_ontologia_relazioni') t
UNION ALL SELECT 'server_mcp bim', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'bim'), 'OK', 'MANCA');
