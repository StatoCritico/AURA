-- AURA - Copia locale dei dati di SISEPS (ReportER, Regione Emilia-Romagna) per il server MCP mcp-siseps
-- (19/12/2026, progettazione/aura_siseps.md, common/siseps/). Decisioni dell'utente del 19/12/2026: posti
-- letto e giornate di degenza dell'azienda dell'ente, copia periodica controllata ogni
-- notte e aggiornata almeno ogni settimana; dettaglio fino allo stabilimento (l'ospedale fisico: un presidio
-- può riunire più stabilimenti) con l'abbinamento alle sedi di AURA, modificabile.
--
-- siseps_impostazioni  per ente: azienda in ReportER (nome e codice dell'anagrafe Ospedali), anni da tenere, stato del
--                      controllo notturno per fonte, richiesta «Aggiorna ora»
-- siseps_versioni      storico dei controlli e degli scaricamenti (fonte, esito, data di aggiornamento
--                      pubblicata, impronta, richieste, durata)
-- siseps_strutture     presidi e stabilimenti dell'azienda (indirizzo, comune, distretto, pubblico/privato)
-- siseps_abbinamenti   stabilimento (o presidio) → sedi di AURA (sedi.id senza chiave esterna: le sedi sono
--                      tabelle ex NocoBase, forse in un altro database; codice e denominazione copiati)
-- siseps_posti_letto   posti letto per anno, stabilimento e disciplina (day hospital, ordinario, day surgery)
-- siseps_degenze       giornate di degenza, accessi in day hospital e dimessi per anno, stabilimento e disciplina
-- server_mcp           voce «Dati ospedalieri SISEPS» (codice siseps) per il servizio mcp-siseps (parte finale)
--
-- Tabelle nuove con chiave esterna su enti: set di caratteri e collazione del database (nessun COLLATE
-- esplicito, come 0096 e 0111). Si puo' rilanciare (CREATE TABLE IF NOT EXISTS). Controlli finali: una riga
-- per tabella con «OK» o «MANCA».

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

CREATE TABLE IF NOT EXISTS siseps_impostazioni (
    ente_id              CHAR(36) PRIMARY KEY,
    attivo               BOOLEAN NOT NULL DEFAULT TRUE,
    azienda              VARCHAR(100),                  -- nome in ReportER: PARMA, AOSPU PARMA...
    azienda_codice       VARCHAR(10),                   -- codice dell'anagrafe Ospedali (6 cifre)
    anni                 INT NOT NULL DEFAULT 5,        -- anni piu' recenti da tenere
    stato                JSON,                          -- {fonte: {impronta, data_aggiornamento, verificato_il, scaricato_il, esito...}}
    richiesto_il         DATETIME NULL,                 -- «Aggiorna ora»: scaricamento completo al prossimo giro
    in_corso_dal         DATETIME NULL,
    ultima_verifica      DATETIME NULL,
    ultima_variazione    DATETIME NULL,
    ultimo_scaricamento  DATETIME NULL,
    esito                VARCHAR(20),                   -- INVARIATO, SCARICATO, ERRORE
    messaggio            TEXT,
    modificato_da        VARCHAR(100),
    updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_siseps_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0096 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS siseps_versioni (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    fonte                VARCHAR(30) NOT NULL,          -- posti_letto, degenze, ospedali (azienda: errore di configurazione)
    controllato_il       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    esito                VARCHAR(20) NOT NULL,          -- INVARIATO, SCARICATO, ERRORE
    motivo               VARCHAR(30),                   -- primo, variato, settimanale, richiesto
    data_aggiornamento   VARCHAR(20),                   -- «Ultimo aggiornamento» pubblicato da ReportER (gg/mm/aaaa)
    impronta             VARCHAR(64),
    anni                 VARCHAR(200),
    righe                INT,
    richieste            INT,
    durata_ms            INT,
    messaggio            TEXT,
    KEY ix_siseps_versioni (ente_id, fonte, controllato_il),
    CONSTRAINT fk_siseps_versioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS siseps_strutture (
    id                   CHAR(36) PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    livello              VARCHAR(20) NOT NULL,          -- presidio, stabilimento
    nome                 VARCHAR(200) NOT NULL,         -- come in ReportER: OSPEDALE <NOME>
    presidio             VARCHAR(200),                  -- degli stabilimenti: PRESIDIO OSPEDALIERO <NOME>
    tipo                 VARCHAR(200),                  -- dall'anagrafe Ospedali
    pubblica             BOOLEAN NULL,
    indirizzo            VARCHAR(255),
    cap                  VARCHAR(5),
    comune               VARCHAR(100),
    provincia            VARCHAR(2),
    distretto_codice     VARCHAR(10),
    distretto            VARCHAR(100),
    telefono             VARCHAR(40),
    attiva               BOOLEAN NOT NULL DEFAULT TRUE,
    rivista              BOOLEAN NOT NULL DEFAULT FALSE, -- abbinamenti rivisti dall'utente: niente piu' proposte
    prima_vista          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ultima_vista         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_siseps_strutture (ente_id, livello, nome),
    CONSTRAINT fk_siseps_strutture_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS siseps_abbinamenti (
    id                   CHAR(36) PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    struttura_id         CHAR(36) NOT NULL,
    sede_id              BIGINT NOT NULL,               -- sedi.id (tabella ex NocoBase, nessuna chiave esterna)
    sede_codice          VARCHAR(10),
    sede_denominazione   VARCHAR(200),
    sede_comune          VARCHAR(100),
    origine              VARCHAR(20) NOT NULL DEFAULT 'manuale',  -- proposta (da AURA), manuale
    confermato           BOOLEAN NOT NULL DEFAULT FALSE,
    punteggio            DOUBLE,                        -- somiglianza della proposta (0-1)
    motivo               VARCHAR(300),
    modificato_da        VARCHAR(100),
    created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_siseps_abbinamenti (struttura_id, sede_id),
    KEY ix_siseps_abbinamenti_sede (ente_id, sede_id),
    CONSTRAINT fk_siseps_abbinamenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_siseps_abbinamenti_struttura FOREIGN KEY (struttura_id) REFERENCES siseps_strutture(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS siseps_posti_letto (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    anno                 SMALLINT NOT NULL,
    data_rilevazione     VARCHAR(10),                   -- 31/12/2025; anno in corso: ultimo giorno dell'ultimo mese
    presidio             VARCHAR(200) NOT NULL,
    stabilimento         VARCHAR(200) NOT NULL,
    disciplina_codice    VARCHAR(5) NOT NULL,
    disciplina           VARCHAR(100),
    day_hospital         INT NOT NULL DEFAULT 0,
    ordinario            INT NOT NULL DEFAULT 0,
    day_surgery          INT NOT NULL DEFAULT 0,
    totale               INT NOT NULL DEFAULT 0,
    versione_id          BIGINT,
    UNIQUE KEY uq_siseps_posti_letto (ente_id, anno, presidio, stabilimento, disciplina_codice),
    CONSTRAINT fk_siseps_posti_letto_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS siseps_degenze (
    id                   BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    anno                 SMALLINT NOT NULL,             -- anno di dimissione
    provvisorio          BOOLEAN NOT NULL DEFAULT FALSE,
    presidio             VARCHAR(200) NOT NULL,
    stabilimento         VARCHAR(200) NOT NULL,
    disciplina_codice    VARCHAR(5) NOT NULL,           -- disciplina di dimissione
    disciplina           VARCHAR(100),
    giornate_ordinario   INT NOT NULL DEFAULT 0,
    accessi_dh           INT NOT NULL DEFAULT 0,        -- in day hospital le «giornate» sono accessi
    dimessi_ordinario    INT NOT NULL DEFAULT 0,
    dimessi_dh           INT NOT NULL DEFAULT 0,
    versione_id          BIGINT,
    UNIQUE KEY uq_siseps_degenze (ente_id, anno, presidio, stabilimento, disciplina_codice),
    CONSTRAINT fk_siseps_degenze_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------------------------------------
-- AURA - Server MCP dei dati SISEPS (19/12/2026, progettazione/aura_siseps.md): voce «Dati ospedalieri
-- SISEPS» in Archivi → Server MCP per il servizio mcp-siseps (profilo mcp di Docker Compose), raggiunto
-- sulla rete interna. Il servizio legge la copia locale (tabelle siseps_* della 0117, aggiornate dal worker),
-- mai ReportER in tempo reale: strumenti elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento.
-- Interno (esterno = FALSE): le domande non escono dall'ente. Un server per ente (SISEPS_MCP_ENTE del servizio,
-- vuoto = NOCOBASE_ENTE o l'unico ente attivo); chiave facoltativa (SISEPS_MCP_CHIAVE, da incollare nella scheda).
-- Richiede 0066 e 0084 (colonna esterno); le tabelle siseps_* sono sopra. Solo INSERT IGNORE: si puo' rilanciare e non tocca una voce
-- gia' configurata. Controllo finale: una riga «OK» o «MANCA».
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, attivo, predefinito,
                               esterno, sorgente, licenza, note) VALUES
(UUID(), 'siseps', 'Dati ospedalieri SISEPS',
 'Posti letto, giornate di degenza e dimessi degli ospedali dell''azienda (SISEPS - ReportER, Regione Emilia-Romagna), per presidio, stabilimento, disciplina e sede di AURA: elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento.',
 'http://mcp-siseps:8000/mcp', NULL, 'Authorization', TRUE, TRUE,
 FALSE, 'mcp-siseps/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-siseps (docker compose --profile mcp up -d mcp-siseps), nessuna porta sull''host. Dati dalla copia locale aggiornata dal worker (controllo ogni notte, scaricamento se variati e almeno ogni 7 giorni). Chiave solo se nel servizio c''e'' SISEPS_MCP_CHIAVE.');


-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'siseps_impostazioni' AS nome UNION ALL SELECT 'siseps_versioni' UNION ALL SELECT 'siseps_strutture'
      UNION ALL SELECT 'siseps_abbinamenti' UNION ALL SELECT 'siseps_posti_letto' UNION ALL SELECT 'siseps_degenze') t
UNION ALL SELECT 'server_mcp siseps', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'siseps'), 'OK', 'MANCA');
