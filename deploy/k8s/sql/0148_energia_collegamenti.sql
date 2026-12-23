-- AURA – Energia (23/12/2026, migrazione 0148): collegamenti ai gestionali dell'energia e server MCP dell'energia.
--
-- energia_collegamenti  configurazione per fonte (Elyx, Ento): indirizzi, tipo di accesso, segreti cifrati con
--                       CHIAVE_CIFRATURA, ultimo controllo. Nascono disattivati: le API non sono ancora state consegnate.
-- energia_fonti_ordine  fonte che prevale per le curve e per i consumi (la sceglie l'amministratore); senza righe vale
--                       l'ordine predefinito di common/energia/fonti.py: curve da Ento, consumi e bollette da Elyx.
-- energia_codici_impianto  impianti di produzione come li chiama la fonte -> energia_impianti (0142, serve prima).
-- server_mcp            voce «Energia» (servizio mcp-energia, sola lettura), DISATTIVATA: si attiva a mano da Archivi → Server MCP dopo l'avvio del servizio.
--                       Per decisione dell'ufficio la legge chi usa l'assistente, anche senza permessi su Energia.
-- Rieseguibile: nessun dato esistente cambia (una configurazione già scritta non si tocca).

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

CREATE TABLE IF NOT EXISTS energia_collegamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  fonte VARCHAR(10) NOT NULL COMMENT 'elyx, ento',
  url VARCHAR(500) NULL COMMENT 'Indirizzo base delle API',
  autenticazione VARCHAR(12) NOT NULL DEFAULT 'nessuna' COMMENT 'nessuna, chiave, bearer, utente, oauth',
  intestazione VARCHAR(60) NULL COMMENT 'Intestazione HTTP della chiave',
  utente VARCHAR(200) NULL COMMENT 'Nome utente o client ID',
  url_token VARCHAR(500) NULL COMMENT 'Indirizzo del token OAuth 2.0',
  segreto_cifrato TEXT NULL COMMENT 'Cifrato con CHIAVE_CIFRATURA: mai restituito',
  url_mcp VARCHAR(500) NULL COMMENT 'Server MCP della fonte (Ento)',
  segreto_mcp_cifrato TEXT NULL COMMENT 'Cifrato con CHIAVE_CIFRATURA: mai restituito',
  attivo TINYINT(1) NOT NULL DEFAULT 0,
  ultimo_controllo DATETIME NULL,
  ultimo_esito VARCHAR(20) NULL COMMENT 'OK, PARZIALE, ERRORE',
  ultimo_messaggio TEXT NULL,
  ultima_sincronizzazione DATETIME NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_collegamenti_fonte (fonte)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Collegamenti ai gestionali dell''energia. [AURA 0148]';

CREATE TABLE IF NOT EXISTS energia_fonti_ordine (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  ambito VARCHAR(10) NOT NULL COMMENT 'curve, consumi',
  ordine VARCHAR(200) NOT NULL COMMENT 'Fonti separate da virgole: la prima prevale',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_fonti_ordine (ambito)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Fonte prevalente dei dati dell''energia. [AURA 0148]';

CREATE TABLE IF NOT EXISTS energia_codici_impianto (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  fonte VARCHAR(10) NOT NULL COMMENT 'elyx, ento',
  riferimento VARCHAR(200) NOT NULL COMMENT 'Codice o nome usato dalla fonte',
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_energia_codici_impianto (fonte, riferimento),
  CONSTRAINT fk_energia_codici_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Impianti di produzione nelle altre fonti. [AURA 0148]';

INSERT INTO energia_collegamenti (fonte, origine)
SELECT f.fonte, 'import' FROM (SELECT CONVERT('elyx' USING utf8mb4) COLLATE utf8mb4_unicode_ci AS fonte
                               UNION ALL SELECT CONVERT('ento' USING utf8mb4) COLLATE utf8mb4_unicode_ci) f
WHERE NOT EXISTS (SELECT 1 FROM energia_collegamenti c WHERE c.fonte = f.fonte);

INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, intestazione, attivo, predefinito, esterno, sorgente, licenza, note) VALUES
(UUID(), 'energia', 'Energia',
 'Dati dell''energia dagli archivi di AURA, in sola lettura: sedi, APE e diagnosi, impianti di autoproduzione, consumi, comunità energetiche, pratiche GSE. Nessun nominativo.',
 'http://mcp-energia:8000/mcp', 'Authorization', FALSE, TRUE, FALSE, 'mcp-energia/ (AURA)', 'AGPL-3.0',
 'Contenitore aura-mcp-energia (docker compose --profile mcp up -d mcp-energia), nessuna porta sull''host. Chiave solo se nel servizio c''e'' ENERGIA_MCP_CHIAVE.');

-- Controlli finali: tutte «OK»
SELECT 'energia_collegamenti' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_collegamenti'),
          'OK', 'MANCA') AS esito
UNION ALL SELECT t.nome, IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
                                    AND CONVERT(TABLE_NAME USING utf8mb4) COLLATE utf8mb4_unicode_ci = t.nome), 'OK', 'MANCA')
FROM (SELECT CONVERT('energia_fonti_ordine' USING utf8mb4) COLLATE utf8mb4_unicode_ci AS nome
      UNION ALL SELECT CONVERT('energia_codici_impianto' USING utf8mb4) COLLATE utf8mb4_unicode_ci) t
UNION ALL SELECT 'collegamenti elyx ed ento', IF((SELECT COUNT(*) FROM energia_collegamenti WHERE fonte IN ('elyx', 'ento')) = 2, 'OK', 'MANCA')
UNION ALL SELECT 'server_mcp energia', IF(EXISTS (SELECT 1 FROM server_mcp WHERE codice = 'energia'), 'OK', 'MANCA');
