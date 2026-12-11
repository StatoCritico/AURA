-- AURA - A2, ricerca testuale nei documenti accessibili (10/12/2026, progettazione/mikeoss_ricerca.md).
-- Idea presa da MikeOSS (docs/document-text-search.md): per ogni documento (ogni versione = impronta
-- SHA-256 del contenuto) si conserva il testo estratto, aggiornato dal worker a ogni modifica; la
-- ricerca applica prima i permessi e poi restituisce estratti e posizioni, dichiarando la copertura.
--
-- testi_documenti: una riga per documento dell'ente.
--   origine 'contratti' = file della cartella CONTRATTI (AURA_ARCHIVIO_CONTRATTI) sotto la cartella di
--   un contratto (contratti.percorso_cartella di NocoBase); `fase` = sottocartella NN_Fase;
--   origine 'atto' = testo di un atto (bozza) di AURA (bozze.contenuto_testo).
--   chiave = SHA-256 di origine e percorso (o id della bozza): univoca per ente.
--   mtime in millisecondi dall'epoca (file) o dall'ultima modifica della bozza; sha256 del contenuto.
--   sezioni: JSON [{"pagina": 1, "inizio": 0, "fine": 1234}, ...] con gli scostamenti (caratteri
--   Unicode, da 0) delle pagine nel testo; vuoto per i documenti senza pagine.
--   stato: in_attesa, indicizzato, fallito, ocr_incompleto (scansioni non lette), troppo_grande, escluso.
--   ultimo_esito: lo stato dell'ultima estrazione, ripreso senza rileggere il file se il contenuto
--   (sha256) non è cambiato.
--
-- Collazione: come la colonna enti.id (letta da information_schema), così la chiave esterna verso
-- enti funziona anche dove il database ha una collazione predefinita diversa (MySQL 8.4 con
-- utf8mb4_0900_ai_ci, MariaDB con utf8mb4_unicode_ci o utf8mb4_general_ci).
--
-- Indice FULLTEXT: solo su MySQL (non MariaDB) con il parser ngram attivo, creato con le parole
-- vuote disattivate (il parser ngram scarta ogni ngram che CONTIENE una parola vuota, come «a» o
-- «i»: con l'elenco predefinito l'indice perderebbe buona parte del testo italiano). L'applicazione
-- lo usa solo come prefiltro e conferma sempre con LIKE; senza indice (MariaDB, ngram assente) la
-- ricerca è un LIKE sui documenti che i permessi lasciano. Vedi progettazione/mikeoss_ricerca.md.
-- Rieseguibile.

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

DROP PROCEDURE IF EXISTS aura_0101_testi_documenti;
DELIMITER $$
CREATE PROCEDURE aura_0101_testi_documenti()
BEGIN
  DECLARE v_collazione VARCHAR(64) DEFAULT NULL;
  DECLARE v_set VARCHAR(64) DEFAULT NULL;
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_collazione = NULL;

  SELECT COLLATION_NAME, CHARACTER_SET_NAME INTO v_collazione, v_set
    FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id'
   LIMIT 1;
  IF v_collazione IS NULL OR v_set IS NULL THEN
    SET v_set = 'utf8mb4';
    SET v_collazione = 'utf8mb4_unicode_ci';
  END IF;

  SET @aura_sql = CONCAT(
    'CREATE TABLE IF NOT EXISTS testi_documenti (',
    '  id             CHAR(36) PRIMARY KEY,',
    '  ente_id        CHAR(36) NOT NULL,',
    '  chiave         CHAR(64) NOT NULL,',
    '  origine        VARCHAR(20) NOT NULL,',
    '  contratto_id   VARCHAR(36) NULL,',
    '  bozza_id       CHAR(36) NULL,',
    '  fase           VARCHAR(200) NULL,',
    '  percorso       VARCHAR(1024) NULL,',
    '  nome           VARCHAR(255) NOT NULL,',
    '  formato        VARCHAR(20) NULL,',
    '  dimensione     BIGINT NULL,',
    '  mtime          BIGINT NULL,',
    '  sha256         CHAR(64) NULL,',
    '  testo          LONGTEXT NULL,',
    '  caratteri      INT NULL,',
    '  sezioni        JSON NULL,',
    '  stato          VARCHAR(20) NOT NULL DEFAULT ''in_attesa'',',
    '  ultimo_esito   VARCHAR(20) NULL,',
    '  errore         VARCHAR(1000) NULL,',
    '  tentativi      INT NOT NULL DEFAULT 0,',
    '  indicizzato_il DATETIME NULL,',
    '  created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,',
    '  aggiornato_il  TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,',
    '  UNIQUE KEY uq_testi_documenti_chiave (ente_id, chiave),',
    '  KEY ix_testi_documenti_contratto (ente_id, contratto_id, fase),',
    '  KEY ix_testi_documenti_stato (ente_id, origine, stato),',
    '  KEY ix_testi_documenti_bozza (bozza_id),',
    '  CONSTRAINT fk_testi_documenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,',
    '  CONSTRAINT fk_testi_documenti_bozza FOREIGN KEY (bozza_id) REFERENCES bozze(id) ON DELETE CASCADE',
    ') ENGINE=InnoDB DEFAULT CHARSET=', v_set, ' COLLATE=', v_collazione);
  PREPARE istruzione FROM @aura_sql;
  EXECUTE istruzione;
  DEALLOCATE PREPARE istruzione;

  -- FULLTEXT con il parser ngram: solo MySQL con il plugin attivo, una volta sola
  IF VERSION() NOT LIKE '%MariaDB%'
     AND EXISTS (SELECT 1 FROM information_schema.PLUGINS
                  WHERE PLUGIN_NAME = 'ngram' AND PLUGIN_STATUS = 'ACTIVE')
     AND NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS
                      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'testi_documenti'
                        AND INDEX_NAME = 'ft_testi_documenti_testo') THEN
    -- istruzioni dinamiche: MariaDB non le analizza nemmeno
    SET @aura_sql = 'SET SESSION innodb_ft_enable_stopword = OFF';
    PREPARE istruzione FROM @aura_sql;
    EXECUTE istruzione;
    DEALLOCATE PREPARE istruzione;
    SET @aura_sql = 'ALTER TABLE testi_documenti ADD FULLTEXT INDEX ft_testi_documenti_testo (testo) WITH PARSER ngram';
    PREPARE istruzione FROM @aura_sql;
    EXECUTE istruzione;
    DEALLOCATE PREPARE istruzione;
    SET @aura_sql = 'SET SESSION innodb_ft_enable_stopword = ON';
    PREPARE istruzione FROM @aura_sql;
    EXECUTE istruzione;
    DEALLOCATE PREPARE istruzione;
  END IF;
  SET @aura_sql = NULL;
END$$
DELIMITER ;
CALL aura_0101_testi_documenti();
DROP PROCEDURE aura_0101_testi_documenti;
