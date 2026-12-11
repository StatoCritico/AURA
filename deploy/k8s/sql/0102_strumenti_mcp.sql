-- AURA - A5 «Approvazione delle azioni di scrittura dei connettori» e A6 validazione degli argomenti
-- (ramo mikeoss/strumenti, 10/12/2026, progettazione/mikeoss_strumenti.md; idea presa da MikeOSS,
-- docs/connectors.md «Write actions and approvals» e docs/tool-call-validation.md).
--
-- strumenti_mcp: gli strumenti di ogni server di Archivi -> Server MCP, per ente, letti con
-- «Aggiorna elenco» (tools/list):
--   classificazione_auto     'lettura' | 'scrittura' dalle annotazioni MCP (readOnlyHint vero e
--                            destructiveHint non vero = lettura; altrimenti, anche senza annotazioni,
--                            prudenzialmente scrittura)
--   classificazione_manuale  correzione dell'amministratore (NULL = vale quella automatica)
--   attivo                   l'amministratore puo' disattivare uno strumento: non si chiama mai
--   impronta                 SHA-256 di descrizione, schema e annotazioni: se cambia, le richieste in
--                            attesa per quello strumento non si eseguono piu'
-- richieste_scrittura_mcp: ogni chiamata di uno strumento di scrittura diventa una richiesta
-- 'in_attesa'; la esegue solo l'approvazione dell'utente che l'ha generata, una volta sola.
--   stato  'in_attesa' | 'approvata' (in esecuzione) | 'rifiutata' | 'eseguita' | 'fallita' | 'scaduta'
--   argomenti  quelli esatti mostrati all'utente e poi eseguiti (mai quelli rimandati dal browser)
--   avviso     istruzioni ostili rilevate nei risultati letti nella stessa risposta (A7)
-- Tabelle nuove, collazione uguale a quella di `enti` (letta dal catalogo: MySQL 8 e MariaDB):
-- si puo' rilanciare.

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

-- collazione e set di caratteri di `enti` (le chiavi esterne CHAR(36) devono avere la stessa)
SET @aura_collazione := (SELECT TABLE_COLLATION FROM information_schema.TABLES
                         WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti');
SET @aura_collazione := COALESCE(@aura_collazione, 'utf8mb4_unicode_ci');
SET @aura_charset := SUBSTRING_INDEX(@aura_collazione, '_', 1);

SET @aura_sql := CONCAT('CREATE TABLE IF NOT EXISTS strumenti_mcp (
    id                       CHAR(36) PRIMARY KEY,
    ente_id                  CHAR(36) NOT NULL,
    server_id                CHAR(36) NOT NULL,
    nome                     VARCHAR(200) NOT NULL,
    descrizione              TEXT NULL,
    schema_json              JSON NULL,
    annotazioni_json         JSON NULL,
    classificazione_auto     VARCHAR(10) NOT NULL DEFAULT ''scrittura'',
    classificazione_manuale  VARCHAR(10) NULL,
    attivo                   BOOLEAN NOT NULL DEFAULT TRUE,
    impronta                 CHAR(64) NULL,
    aggiornato_il            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_da            CHAR(36) NULL,
    UNIQUE KEY uq_strumenti_mcp_nome (ente_id, server_id, nome),
    KEY ix_strumenti_mcp_server (server_id),
    CONSTRAINT fk_strumenti_mcp_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=', @aura_charset, ' COLLATE=', @aura_collazione);
PREPARE aura_crea FROM @aura_sql;
EXECUTE aura_crea;
DEALLOCATE PREPARE aura_crea;

SET @aura_sql := CONCAT('CREATE TABLE IF NOT EXISTS richieste_scrittura_mcp (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    utente_id         CHAR(36) NOT NULL,
    server_id         CHAR(36) NOT NULL,
    server_nome       VARCHAR(200) NOT NULL,
    strumento         VARCHAR(200) NOT NULL,
    argomenti_json    JSON NULL,
    motivo            TEXT NULL,
    avviso_json       JSON NULL,
    impronta          CHAR(64) NOT NULL,
    stato             VARCHAR(12) NOT NULL DEFAULT ''in_attesa'',
    esito_json        JSON NULL,
    creata_il         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    scade_il          DATETIME NOT NULL,
    decisa_il         DATETIME NULL,
    eseguita_il       DATETIME NULL,
    KEY ix_richieste_scrittura_mcp_utente (ente_id, utente_id, stato),
    KEY ix_richieste_scrittura_mcp_stato (stato, scade_il),
    CONSTRAINT fk_richieste_scrittura_mcp_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_richieste_scrittura_mcp_utente FOREIGN KEY (utente_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=', @aura_charset, ' COLLATE=', @aura_collazione);
PREPARE aura_crea FROM @aura_sql;
EXECUTE aura_crea;
DEALLOCATE PREPARE aura_crea;

-- Verifica: le tabelle, la loro collazione e quella di `enti`
SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('enti', 'strumenti_mcp', 'richieste_scrittura_mcp');
