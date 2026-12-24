-- AURA – Contabilità (23/12/2026, migrazione 0173): collegamento al gestionale contabile e server MCP della contabilità.
--
-- contab_collegamento      configurazione, una riga per ente: tipo (cartella di file o web service SOAP), WSDL, indirizzo, accesso,
--                          segreto cifrato con CHIAVE_CIFRATURA, mappatura delle operazioni. Nasce vuota: la crea l'app al
--                          primo salvataggio. I riferimenti del web service non sono ancora stati consegnati.
-- contab_sincronizzazioni  registro dei giri: periodo, conteggi, errori.
-- server_mcp               voce «Contabilità» (servizio mcp-contabilita, sola lettura), DISATTIVATA: si attiva a mano da
--                          Archivi → Server MCP dopo l'avvio del servizio.
-- Servono prima 0170-0172 (fatture). Rieseguibile: nessun dato esistente cambia.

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

-- Set di caratteri e collazione del database, come enti (chiave esterna): vedi 0121
CREATE TABLE IF NOT EXISTS contab_collegamento (
  id CHAR(36) NOT NULL,
  ente_id CHAR(36) NOT NULL,
  nome VARCHAR(100) NULL COMMENT 'Nome del gestionale, per l''interfaccia',
  tipo VARCHAR(10) NOT NULL DEFAULT 'cartella' COMMENT 'cartella, soap',
  cartella VARCHAR(400) NULL COMMENT 'Sottocartella dell''archivio con XML e p7m',
  url_wsdl VARCHAR(500) NULL,
  endpoint VARCHAR(500) NULL COMMENT 'Vuoto = indirizzo del WSDL, se sullo stesso sito',
  autenticazione VARCHAR(12) NOT NULL DEFAULT 'nessuna' COMMENT 'nessuna, basic, chiave, wsse_testo, wsse_digest, sessione',
  utente VARCHAR(200) NULL,
  intestazione VARCHAR(60) NULL COMMENT 'Intestazione HTTP della chiave',
  segreto_cifrato TEXT NULL COMMENT 'Cifrato con CHIAVE_CIFRATURA: mai restituito',
  mappatura JSON NULL COMMENT 'Funzioni di AURA -> operazioni e campi del servizio',
  struttura JSON NULL COMMENT 'Operazioni lette dal WSDL',
  wsdl_letto_il DATETIME NULL,
  attivo TINYINT(1) NOT NULL DEFAULT 0,
  intervallo_ore SMALLINT NULL COMMENT 'Giro periodico; vuoto = solo a mano',
  ora SMALLINT NULL COMMENT 'Non prima di quest''ora (0-23)',
  automatico TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Il giro registra da solo; altrimenti segnala soltanto',
  ultimo_controllo DATETIME NULL,
  ultimo_esito VARCHAR(10) NULL COMMENT 'OK, PARZIALE, ERRORE',
  ultimo_messaggio TEXT NULL,
  ultimo_giro DATETIME NULL,
  note TEXT NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  aggiornato_da VARCHAR(150) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contab_collegamento (ente_id),
  CONSTRAINT fk_contab_collegamento_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Collegamento al gestionale contabile. [AURA 0173]';

CREATE TABLE IF NOT EXISTS contab_sincronizzazioni (
  id CHAR(36) NOT NULL,
  ente_id CHAR(36) NOT NULL,
  tipo VARCHAR(10) NOT NULL COMMENT 'cartella, soap',
  origine VARCHAR(10) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, periodica',
  contratto_id BIGINT NULL,
  dal DATE NULL,
  al DATE NULL,
  esito VARCHAR(10) NOT NULL COMMENT 'OK, PARZIALE, ERRORE',
  conteggi JSON NULL,
  errori JSON NULL,
  avviata_il DATETIME NOT NULL,
  conclusa_il DATETIME NULL,
  utente VARCHAR(150) NULL COMMENT 'Vuoto = giro periodico',
  PRIMARY KEY (id),
  KEY ix_contab_sincronizzazioni_ente_id (ente_id),
  CONSTRAINT fk_contab_sincronizzazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Registro delle sincronizzazioni con il gestionale contabile. [AURA 0173]';

INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, intestazione, attivo, predefinito, esterno, sorgente, licenza, note) VALUES
(UUID(), 'contabilita', 'Contabilità',
 'Contabilità dei contratti dagli archivi di AURA, in sola lettura: fatture, quadro economico, SAL e certificati, prezzari, computi; se configurato, anche il gestionale contabile. Nessun IBAN né codice fiscale di persone.',
 'http://mcp-contabilita:8000/mcp', 'Authorization', FALSE, TRUE, FALSE, 'mcp-contabilita/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-contabilita (docker compose --profile mcp up -d mcp-contabilita), nessuna porta sull''host. Chiave solo se nel servizio c''e'' CONTABILITA_MCP_CHIAVE.');

-- Controlli finali: tutte «OK»
SELECT 'contab_collegamento' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_collegamento'), 'OK', 'MANCA') AS esito
UNION ALL SELECT 'contab_sincronizzazioni',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_sincronizzazioni'), 'OK', 'MANCA')
UNION ALL SELECT 'server_mcp contabilita', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'contabilita'), 'OK', 'MANCA');
