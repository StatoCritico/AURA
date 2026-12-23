-- AURA - Voce Procedimento: fasi e attivita' di un affidamento, riepilogo economico, CRE e collaudo, corrispondenza in ingresso
-- e in uscita, collegamento al protocollo informatico (23/12/2026, progettazione/aura_procedimento.md e aura_corrispondenza.md).
--
-- protocollo_impostazioni   per ente: web service SOAP del protocollo (indirizzo, utente, ruolo, CID cifrato). Nasce spento
-- protocollo_registrazioni  registrazioni lette dal protocollo e collegate, o da collegare, ai contratti
-- corrispondenza            uno scambio di un contratto per riga, ricostruito dal worker dai file delle cartelle
-- corrispondenza_documenti  file esaminati e scambio a cui appartengono
-- procedimento_fasi         scelte dell'utente sulle fasi di un contratto (necessaria, completata, motivo)
-- procedimento_dati         consegna, ultimazione, scelta del certificato finale
-- procedimento_voci         varianti, SAL, pagamenti scritti a mano per il riepilogo economico
-- server_mcp                voce «Protocollo» (servizio mcp-protocollo), attiva; il protocollo vero si collega a mano nella sua scheda
--
-- I permessi delle schede nuove vengono da quelli di Contratti e di «I miei atti» (common/gruppi.py): nessun dato qui.
-- I ruoli professionali stanno nella tabella `ruoli`, che c'e' gia'.
-- Tabelle nuove con chiave esterna su enti: set di caratteri e collazione del database (come 0135).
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

CREATE TABLE IF NOT EXISTS protocollo_impostazioni (
    ente_id                CHAR(36) PRIMARY KEY,
    attivo                 BOOLEAN NOT NULL DEFAULT FALSE,
    url                    VARCHAR(500),                  -- http://<server>:50080/client/services/ProtocolloSoap
    utente                 VARCHAR(100),
    ruolo                  VARCHAR(100),
    codice_amministrazione VARCHAR(100),
    codice_aoo             VARCHAR(100),
    segreto_cifrato        TEXT,                          -- CID (puo' contenere una password), con CHIAVE_CIFRATURA
    operazioni             JSON,                          -- dal WSDL, all'ultima prova
    provato_il             DATETIME NULL,
    richiesto_il           DATETIME NULL,                 -- «Aggiorna ora»
    in_corso_dal           DATETIME NULL,
    operatori_il           DATE NULL,                     -- ultima ricerca per operatore (una al giorno)
    ultimo_giro            DATETIME NULL,
    messaggio              TEXT,
    errore                 BOOLEAN NOT NULL DEFAULT FALSE,
    modificato_da          VARCHAR(100),
    updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_protocollo_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS protocollo_registrazioni (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id                CHAR(36) NOT NULL,
    anno                   SMALLINT NOT NULL,
    numero                 INT NOT NULL,
    id_documento           BIGINT NULL,                   -- IdDocumento del protocollo
    data                   DATETIME NULL,
    verso                  CHAR(1) NULL,                  -- E ingresso, U uscita, I interna
    oggetto                TEXT,                          -- NULL se riservato
    corrispondenti         JSON,
    classifica             VARCHAR(255),
    riservato              BOOLEAN NOT NULL DEFAULT FALSE,
    allegati               JSON,                          -- id, nome, tipo: mai il contenuto
    completa               BOOLEAN NOT NULL DEFAULT TRUE,
    operatore_id           INT NULL,                      -- operatori.id, se trovata con la ricerca per partita IVA
    letto_il               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_protocollo_registrazioni (ente_id, anno, numero),
    KEY ix_protocollo_registrazioni_operatore (ente_id, operatore_id),
    CONSTRAINT fk_protocollo_registrazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS corrispondenza (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id                CHAR(36) NOT NULL,
    contratto_id           VARCHAR(36) NOT NULL,          -- contratti.id
    chiave                 VARCHAR(80) NOT NULL,          -- p:anno/numero oppure f:impronta di cartella e nome
    verso                  CHAR(1) NULL,                  -- E, U, I; NULL = da verificare
    data                   DATE NULL,
    precisione             VARCHAR(10) NOT NULL DEFAULT 'giorno',
    fonte_data             VARCHAR(12),                   -- protocollo, email, nome, testo, file, utente
    numero                 INT NULL,
    anno                   SMALLINT NULL,
    oggetto                TEXT,
    corrispondente         VARCHAR(300),
    citati                 JSON,                          -- protocolli citati nel testo
    email                  BOOLEAN NOT NULL DEFAULT FALSE,
    da_verificare          BOOLEAN NOT NULL DEFAULT FALSE,
    registrazione_id       BIGINT NULL,
    esito_protocollo       VARCHAR(12),                   -- TROVATO, NON_TROVATO, DIVERSO, ERRORE
    controllato_il         DATETIME NULL,
    collegata              BOOLEAN NOT NULL DEFAULT FALSE, -- aggiunta dal protocollo: resta anche senza file
    esclusa                BOOLEAN NOT NULL DEFAULT FALSE, -- «non e' corrispondenza»
    manuale                JSON,                          -- correzioni dell'utente, valgono sempre
    nota                   VARCHAR(1000),
    modificato_da          VARCHAR(100),
    updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_corrispondenza (ente_id, contratto_id, chiave),
    KEY ix_corrispondenza_data (ente_id, data),
    KEY ix_corrispondenza_numero (ente_id, anno, numero),
    CONSTRAINT fk_corrispondenza_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_corrispondenza_registrazione FOREIGN KEY (registrazione_id) REFERENCES protocollo_registrazioni(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS corrispondenza_documenti (
    documento_id           CHAR(36) PRIMARY KEY,          -- testi_documenti.id
    ente_id                CHAR(36) NOT NULL,
    contratto_id           VARCHAR(36) NOT NULL,
    corrispondenza_id      BIGINT NULL,                   -- NULL = non e' corrispondenza
    percorso               VARCHAR(1024) NOT NULL,
    nome                   VARCHAR(255) NOT NULL,
    fase                   VARCHAR(200),
    formato                VARCHAR(20),
    versione               VARCHAR(80) NOT NULL,          -- se cambia il documento si rilegge
    analisi                JSON,
    KEY ix_corrispondenza_documenti_contratto (ente_id, contratto_id),
    CONSTRAINT fk_corrispondenza_documenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_corrispondenza_documenti_scambio FOREIGN KEY (corrispondenza_id) REFERENCES corrispondenza(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS procedimento_fasi (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id                CHAR(36) NOT NULL,
    contratto_id           VARCHAR(36) NOT NULL,
    fase                   CHAR(2) NOT NULL,
    necessaria             BOOLEAN NULL,                  -- NULL = vale la regola del codice dei contratti
    completata             BOOLEAN NULL,                  -- NULL = si guarda se ci sono documenti
    motivo                 VARCHAR(1000),
    modificato_da          VARCHAR(100),
    updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_procedimento_fasi (ente_id, contratto_id, fase),
    CONSTRAINT fk_procedimento_fasi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS procedimento_dati (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id                CHAR(36) NOT NULL,
    contratto_id           VARCHAR(36) NOT NULL,
    data_consegna          DATE NULL,
    data_ultimazione       DATE NULL,
    giorni_sospensione     SMALLINT NULL,
    giorni_proroga         SMALLINT NULL,
    tipo_certificato       VARCHAR(20),                   -- cre, collaudo, verifica_conformita
    esclusioni             JSON,                          -- allegato II.14, art. 28 c. 1 lett. b)
    importo_finale         DECIMAL(16,2) NULL,            -- dal conto finale, IVA esclusa
    data_certificato       DATE NULL,
    modificato_da          VARCHAR(100),
    updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_procedimento_dati (ente_id, contratto_id),
    CONSTRAINT fk_procedimento_dati_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS procedimento_voci (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id                CHAR(36) NOT NULL,
    contratto_id           VARCHAR(36) NOT NULL,
    tipo                   VARCHAR(20) NOT NULL,          -- variante, modifica, opzione, sal, pagamento...
    data                   DATE NULL,
    numero                 VARCHAR(40),
    descrizione            VARCHAR(300),
    importo                DECIMAL(16,2) NOT NULL,        -- IVA esclusa
    modificato_da          VARCHAR(100),
    created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_procedimento_voci_contratto (ente_id, contratto_id),
    CONSTRAINT fk_procedimento_voci_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Voce di Archivi → Server MCP: attiva (decisione del 24/12/2026), una voce gia' configurata non si tocca
INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, attivo, predefinito,
                               esterno, sorgente, licenza, note) VALUES
(UUID(), 'protocollo', 'Protocollo',
 'Corrispondenza dei contratti in ingresso e in uscita e protocollo informatico dell''ente (web service SOAP di Maggioli), in sola lettura: ricerca, cronologia di un contratto, scheda e verifica di un numero, lettere senza risposta.',
 'http://mcp-protocollo:8000/mcp', NULL, 'Authorization', TRUE, TRUE,
 FALSE, 'mcp-protocollo/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-protocollo (docker compose --profile mcp up -d mcp-protocollo), nessuna porta sull''host. Indirizzo e accesso del protocollo nel riquadro «Collegamento al protocollo» di questa scheda. Chiave solo se nel servizio c''e'' PROTOCOLLO_MCP_CHIAVE.');

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'protocollo_impostazioni' AS nome UNION ALL SELECT 'protocollo_registrazioni' UNION ALL SELECT 'corrispondenza'
      UNION ALL SELECT 'corrispondenza_documenti' UNION ALL SELECT 'procedimento_fasi' UNION ALL SELECT 'procedimento_dati'
      UNION ALL SELECT 'procedimento_voci') t
UNION ALL SELECT 'server_mcp protocollo', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'protocollo'), 'OK', 'MANCA');
