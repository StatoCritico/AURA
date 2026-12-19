-- AURA - Codici dei global service (GSNN) e delle gare (AAGNN) - 18/12/2026
-- (progettazione/aura_contratti.md, «Tabelle modificabili, Global e Gare – 18/12/2026»).
--
-- Decisione dell'utente del 18/12/2026: NocoBase non si usa più come interfaccia, AURA è l'unica
-- interfaccia dell'archivio; le migrazioni di AURA possono quindi cambiare vincoli, trigger e righe
-- delle tabelle dei dati dell'ufficio tecnico (contratti, tipi_contratto...), in modo prudente e
-- rieseguibile. Restano le regole: nessuna riga si cancella dove c'è valido_al; modificato_da e
-- origine; le copie notturne con Bitrix24 continuano a funzionare.
--
--   1. tipo di contratto GS «Global service» (riga di tipi_contratto, origine 'aura') se manca;
--   2. vincolo ck_contratti_codice_formato: accetta anche GSNN (global service, es. GS04) e AAGNN
--      (gara, es. 27G01), oltre ad AAXNN, utenze AAU.., AQNN e AQNNCANN (v9);
--   3. trigger trg_contratti_codice_ins (stessa struttura della v9, 09_migrazione_v9.sql):
--      - tipo GS: codice GSNN, numero successivo tra i GS (non si azzera ogni anno, come gli AQ);
--        si può scrivere a mano un GSNN libero (es. il GS04 che esiste già fuori dall'archivio);
--        niente padre, niente utenze, progressivo vuoto;
--      - tipo BG senza codice (o con un codice AAGNN): codice AA + G + numero successivo tra le gare
--        di quell'anno (2 cifre, 3 oltre 99); la categoria resta quella vera del contratto (L, S,
--        F, I...): la lettera G è solo nel codice; progressivo vuoto (le gare non consumano i numeri
--        AAXNN); niente padre, niente utenze. Un BG con un codice AAXNN scritto a mano (contratti
--        registrati prima del 18/12) segue le regole di prima;
--      - i codici GS.. e AAG.. sono riservati ai tipi GS e BG;
--   4. trigger trg_contratti_codice_upd: per i GS anche l'anno si può correggere (come per gli
--      AQ: non è nel codice); per i GS e le gare AAGNN il tipo di contratto e il padre sono fissi.
--   5. interventi.bitrix_id e ruoli.bitrix_id facoltativi: interventi e ruoli si creano anche in AURA
--      (decisione dell'utente del 18/12/2026: AURA autonoma anche da Bitrix24); bitrix_id resta unico.
--   Lo storico (trg_contratti_storico_upd) non cambia; il numero dei trigger non cambia.
--
-- Prerequisito: tabelle dell'archivio alla v9 (accordi quadro, codice fino a 10 caratteri).
-- Su un database senza la tabella contratti (installazione nuova, CI) i trigger si provano su una
-- tabella provvisoria che poi si cancella: non resta nulla.
-- Si può rilanciare. Esecuzione in produzione (vedi deploy/datitec/aggiornamenti):
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0109_contratti_global_gare.sql
SET NAMES utf8mb4;

SET @aura_0109_provvisoria = 0;

DROP PROCEDURE IF EXISTS aura_0109_prepara;
DELIMITER $$
CREATE PROCEDURE aura_0109_prepara()
BEGIN
  DECLARE v_colonne TEXT DEFAULT 'sigla, denominazione, origine, creato_da, modificato_da, note';
  DECLARE v_valori TEXT DEFAULT '''GS'', ''Global service'', ''aura'', ''migrazione 0109'', ''migrazione 0109'', ''Global service: codice GSNN (GS01, GS02...), numerato come gli accordi quadro (migrazione 0109 del 18/12/2026)''';
  DECLARE v_col VARCHAR(64);
  DECLARE v_fine INT DEFAULT 0;
  DECLARE c_date CURSOR FOR
    SELECT COLUMN_NAME FROM information_schema.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tipi_contratto'
       AND COLUMN_NAME IN ('createdAt', 'updatedAt', 'created_at', 'updated_at');
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_fine = 1;

  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') THEN
    -- prerequisito: v9 (codice fino a 10 caratteri, formato con gli AQ)
    IF (SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'codice') < 10
       OR NOT EXISTS (SELECT 1 FROM information_schema.CHECK_CONSTRAINTS
                       WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato'
                         AND CHECK_CLAUSE LIKE '%AQ%') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Tabella contratti non alla v9 (accordi quadro): eseguire prima 09_migrazione_v9.sql';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tipi_contratto') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Manca la tabella tipi_contratto';
    END IF;

    -- 1. tipo di contratto GS «Global service»
    IF NOT EXISTS (SELECT 1 FROM tipi_contratto WHERE sigla = 'GS') THEN
      OPEN c_date;
      leggi: LOOP
        FETCH c_date INTO v_col;
        IF v_fine = 1 THEN LEAVE leggi; END IF;
        SET v_colonne = CONCAT(v_colonne, ', `', v_col, '`');
        SET v_valori = CONCAT(v_valori, ', NOW()');
      END LOOP;
      CLOSE c_date;
      SET @aura_0109_sql = CONCAT('INSERT INTO tipi_contratto (', v_colonne, ') VALUES (', v_valori, ')');
      PREPARE istruzione FROM @aura_0109_sql;
      EXECUTE istruzione;
      DEALLOCATE PREPARE istruzione;
    END IF;

    -- 2. formato del codice con GSNN e AAGNN
    IF NOT EXISTS (SELECT 1 FROM information_schema.CHECK_CONSTRAINTS
                    WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato'
                      AND CHECK_CLAUSE LIKE '%GS%') THEN
      ALTER TABLE contratti DROP CHECK ck_contratti_codice_formato;
      ALTER TABLE contratti ADD CONSTRAINT ck_contratti_codice_formato
        CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^([0-9]{2}([FLISEPORA][0-9]{2,3}|G[0-9]{2,3}|U(MT|BT|GN|GC|AA))|AQ[0-9]{2}(CA[0-9]{2})?|GS[0-9]{2})$', 'c'));
    END IF;

    -- 2b. interventi e ruoli scritti anche da AURA (AURA autonoma da Bitrix24, 18/12/2026): bitrix_id
    -- facoltativo (vuoto per le righe create da AURA; resta unico per quelle di Bitrix24)
    IF EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'interventi'
                AND COLUMN_NAME = 'bitrix_id' AND IS_NULLABLE = 'NO') THEN
      ALTER TABLE interventi MODIFY bitrix_id INT NULL COMMENT 'Id dell elemento in Bitrix24; vuoto per gli interventi creati in AURA (0109)';
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ruoli'
                AND COLUMN_NAME = 'bitrix_id' AND IS_NULLABLE = 'NO') THEN
      ALTER TABLE ruoli MODIFY bitrix_id INT NULL COMMENT 'Id dell elemento in Bitrix24; vuoto per i ruoli creati in AURA (0109)';
    END IF;
  ELSE
    -- nessuna tabella contratti (installazione senza i dati dell'ufficio tecnico, CI): tabella
    -- provvisoria con le sole colonne usate dai trigger, cancellata alla fine (con i suoi trigger)
    CREATE TABLE contratti (
      id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
      codice VARCHAR(10) NULL, anno SMALLINT NOT NULL, categoria CHAR(1) NOT NULL, progressivo SMALLINT NULL,
      sigla_operatore VARCHAR(4) NULL, tipo_contratto_id BIGINT UNSIGNED NULL, padre_id BIGINT UNSIGNED NULL,
      rup_email VARCHAR(255) NULL
    ) ENGINE=InnoDB COMMENT='Provvisoria della migrazione 0109: si cancella alla fine';
    SET @aura_0109_provvisoria = 1;
  END IF;
END$$
DELIMITER ;
CALL aura_0109_prepara();
DROP PROCEDURE aura_0109_prepara;

DELIMITER $$
-- 3. codice alla creazione
DROP TRIGGER IF EXISTS trg_contratti_codice_ins$$
CREATE TRIGGER trg_contratti_codice_ins BEFORE INSERT ON contratti FOR EACH ROW
BEGIN
  DECLARE v_prog SMALLINT;
  DECLARE v_n SMALLINT;
  DECLARE v_aa CHAR(2);
  DECLARE v_tipo VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  DECLARE v_padre_codice VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  DECLARE v_padre_tipo VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  DECLARE v_padre_rup VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  DECLARE v_padre_anno SMALLINT DEFAULT NULL;
  IF NEW.tipo_contratto_id IS NOT NULL THEN
    SELECT sigla INTO v_tipo FROM tipi_contratto WHERE id = NEW.tipo_contratto_id;
  END IF;
  IF NEW.codice IS NOT NULL AND LEFT(NEW.codice, 2) = 'AQ' AND (v_tipo IS NULL OR v_tipo NOT IN ('AQ', 'CA')) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'I codici AQNN e AQNNCANN sono degli accordi quadro e dei contratti applicativi: scegliere il tipo di contratto';
  END IF;
  IF NEW.codice IS NOT NULL AND LEFT(NEW.codice, 2) = 'GS' AND (v_tipo IS NULL OR v_tipo <> 'GS') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'I codici GSNN sono dei global service: scegliere il tipo di contratto GS';
  END IF;
  IF NEW.codice IS NOT NULL AND REGEXP_LIKE(NEW.codice, '^[0-9]{2}G[0-9]{2,3}$', 'c') AND (v_tipo IS NULL OR v_tipo <> 'BG') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'I codici AAGNN sono delle gare: scegliere il tipo di contratto BG';
  END IF;
  IF v_tipo = 'AQ' THEN
    -- accordo quadro: AQNN, numero successivo tra gli AQ (non si azzera ogni anno), sempre lavori, senza padre
    IF NEW.padre_id IS NOT NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un accordo quadro non ha un contratto padre';
    END IF;
    SET NEW.categoria = COALESCE(NEW.categoria, 'L');
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    IF NEW.categoria <> 'L' THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Gli accordi quadro sono sempre lavori: categoria L';
    END IF;
    SET NEW.progressivo = NULL;
    IF NEW.codice IS NULL THEN
      SELECT COALESCE(MAX(CAST(SUBSTRING(codice, 3, 2) AS UNSIGNED)), 0) + 1 INTO v_n
        FROM contratti WHERE codice REGEXP '^AQ[0-9]{2}$';
      IF v_n > 99 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Numerazione degli accordi quadro esaurita (AQ99)';
      END IF;
      SET NEW.codice = CONCAT('AQ', LPAD(v_n, 2, '0'));
    ELSEIF NOT REGEXP_LIKE(NEW.codice, '^AQ[0-9]{2}$', 'c') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice di accordo quadro non valido: AQ seguito da 2 cifre (es. AQ03)';
    END IF;
  ELSEIF v_tipo = 'CA' THEN
    -- contratto applicativo: codice dell'AQ padre + CA + numero successivo tra i CA di quell'AQ
    IF NEW.padre_id IS NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un contratto applicativo deve indicare il suo accordo quadro (contratto padre)';
    END IF;
    SELECT c.codice, t.sigla, c.rup_email, c.anno INTO v_padre_codice, v_padre_tipo, v_padre_rup, v_padre_anno
      FROM contratti c LEFT JOIN tipi_contratto t ON t.id = c.tipo_contratto_id WHERE c.id = NEW.padre_id;
    IF v_padre_tipo IS NULL OR v_padre_tipo <> 'AQ' OR v_padre_codice IS NULL OR NOT REGEXP_LIKE(v_padre_codice, '^AQ[0-9]{2}$', 'c') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Il contratto padre di un contratto applicativo deve essere un accordo quadro (codice AQNN)';
    END IF;
    SET NEW.categoria = COALESCE(NEW.categoria, 'L');
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    IF NEW.categoria <> 'L' THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'I contratti applicativi sono sempre lavori: categoria L';
    END IF;
    SET NEW.progressivo = NULL;
    IF NEW.codice IS NULL THEN
      SELECT COALESCE(MAX(CAST(SUBSTRING(codice, 7, 2) AS UNSIGNED)), 0) + 1 INTO v_n
        FROM contratti WHERE codice REGEXP CONCAT('^', v_padre_codice, 'CA[0-9]{2}$');
      IF v_n > 99 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Numerazione dei contratti applicativi di questo accordo quadro esaurita (CA99)';
      END IF;
      SET NEW.codice = CONCAT(v_padre_codice, 'CA', LPAD(v_n, 2, '0'));
    ELSEIF NOT REGEXP_LIKE(NEW.codice, '^AQ[0-9]{2}CA[0-9]{2}$', 'c') OR LEFT(NEW.codice, 4) <> v_padre_codice THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice di contratto applicativo non valido: codice dell accordo quadro + CA + 2 cifre (es. AQ03CA08)';
    END IF;
    -- RUP predefinito del CA: quello dell'AQ (poi si puo' cambiare), D108
    IF NEW.rup_email IS NULL THEN
      SET NEW.rup_email = v_padre_rup;
    END IF;
  ELSEIF v_tipo = 'GS' THEN
    -- global service (0109): GSNN, numero successivo tra i GS (non si azzera ogni anno), senza padre
    IF NEW.padre_id IS NOT NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un global service non ha un contratto padre';
    END IF;
    IF NEW.categoria = 'U' THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un global service non e una utenza: scegliere un altra categoria';
    END IF;
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    SET NEW.progressivo = NULL;
    IF NEW.codice IS NULL THEN
      SELECT COALESCE(MAX(CAST(SUBSTRING(codice, 3, 2) AS UNSIGNED)), 0) + 1 INTO v_n
        FROM contratti WHERE codice REGEXP '^GS[0-9]{2}$';
      IF v_n > 99 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Numerazione dei global service esaurita (GS99)';
      END IF;
      SET NEW.codice = CONCAT('GS', LPAD(v_n, 2, '0'));
    ELSEIF NOT REGEXP_LIKE(NEW.codice, '^GS[0-9]{2}$', 'c') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice di global service non valido: GS seguito da 2 cifre (es. GS04)';
    END IF;
  ELSEIF v_tipo = 'BG' AND (NEW.codice IS NULL OR REGEXP_LIKE(NEW.codice, '^[0-9]{2}G[0-9]{2,3}$', 'c')) THEN
    -- gara (0109): AA + G + numero successivo tra le gare dell'anno; la categoria resta quella vera
    IF NEW.padre_id IS NOT NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Una gara non ha un contratto padre';
    END IF;
    IF NEW.categoria = 'U' THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Una gara non e una utenza: scegliere un altra categoria';
    END IF;
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    SET NEW.progressivo = NULL;
    -- l'anno a due cifre si confronta con un'espressione e non con v_aa: una variabile senza collazione
    -- prende quella del database, diversa da quella di contratti in produzione (errore 1267)
    SET v_aa = LPAD(MOD(NEW.anno, 100), 2, '0');
    IF NEW.codice IS NULL THEN
      SELECT COALESCE(MAX(CAST(SUBSTRING(codice, 4) AS UNSIGNED)), 0) + 1 INTO v_n
        FROM contratti WHERE codice REGEXP '^[0-9]{2}G[0-9]{2,3}$' AND LEFT(codice, 2) = LPAD(MOD(NEW.anno, 100), 2, '0');
      IF v_n > 999 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Numerazione delle gare dell anno esaurita (AAG999)';
      END IF;
      -- due inserimenti simultanei con lo stesso numero sono respinti da uq_contratti_codice
      SET NEW.codice = CONCAT(v_aa, 'G', LPAD(v_n, IF(v_n > 99, 3, 2), '0'));
    ELSEIF LEFT(NEW.codice, 2) <> LPAD(MOD(NEW.anno, 100), 2, '0') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice di gara incoerente con l anno: AAGNN (es. 27G01)';
    END IF;
  ELSE
    -- tutti gli altri contratti (anche i BG con un codice AAXNN scritto a mano): regole invariate
    IF NEW.categoria = 'U' THEN
      IF NEW.codice IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Utenze: il codice (AAU seguito da MT, BT, GN, GC o AA) va scritto da chi registra il contratto';
      END IF;
      SET NEW.progressivo = NULL;
    ELSE
      IF NEW.progressivo IS NULL AND NEW.codice IS NOT NULL THEN
        SET NEW.progressivo = CAST(SUBSTRING(NEW.codice, 4) AS UNSIGNED);
      END IF;
      IF NEW.progressivo IS NULL THEN
        SELECT COALESCE(MAX(progressivo), 0) + 1 INTO v_prog FROM contratti
         WHERE anno = NEW.anno AND categoria = NEW.categoria;
      -- due inserimenti simultanei con lo stesso numero sono respinti da uq_contratti_progressivo:
      -- chi riceve l'errore ripete il salvataggio
        SET NEW.progressivo = v_prog;
      END IF;
      IF NEW.codice IS NULL THEN
        SET NEW.codice = CONCAT(LPAD(MOD(NEW.anno, 100), 2, '0'), NEW.categoria, LPAD(NEW.progressivo, IF(NEW.progressivo > 99, 3, 2), '0'));
      END IF;
      IF CAST(SUBSTRING(NEW.codice, 4) AS UNSIGNED) <> NEW.progressivo THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice contratto incoerente con il progressivo';
      END IF;
    END IF;
    IF LEFT(NEW.codice, 2) <> LPAD(MOD(NEW.anno, 100), 2, '0') OR SUBSTRING(NEW.codice, 3, 1) <> NEW.categoria THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice contratto incoerente con anno o categoria: AAXNN';
    END IF;
  END IF;
  -- RUP: l'e-mail deve essere nella tabella rup (24/10/2026)
  IF NEW.rup_email IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM rup WHERE rup.email COLLATE utf8mb4_unicode_ci = NEW.rup_email COLLATE utf8mb4_unicode_ci) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)';
    END IF;
  END IF;
END$$

-- 4. modifiche: per AQ, CA, GS e gare AAGNN anche tipo di contratto e padre sono fissi
DROP TRIGGER IF EXISTS trg_contratti_codice_upd$$
CREATE TRIGGER trg_contratti_codice_upd BEFORE UPDATE ON contratti FOR EACH ROW
BEGIN
  DECLARE v_tipo_nuovo VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  -- per AQ, CA e GS l'anno non fa parte del codice: si puo' correggere (D108, 0109)
  IF NOT (NEW.codice <=> OLD.codice)
     OR (NOT (NEW.anno <=> OLD.anno) AND NOT (LEFT(OLD.codice, 2) <=> 'AQ') AND NOT (LEFT(OLD.codice, 2) <=> 'GS'))
     OR NOT (NEW.categoria <=> OLD.categoria)
     OR NOT (NEW.progressivo <=> OLD.progressivo) OR NOT (NEW.sigla_operatore <=> OLD.sigla_operatore) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice, anno, categoria, progressivo e sigla del contratto sono fissi dalla creazione';
  END IF;
  IF NOT (NEW.tipo_contratto_id <=> OLD.tipo_contratto_id) OR NOT (NEW.padre_id <=> OLD.padre_id) THEN
    IF NEW.tipo_contratto_id IS NOT NULL THEN
      SELECT sigla INTO v_tipo_nuovo FROM tipi_contratto WHERE id = NEW.tipo_contratto_id;
    END IF;
    IF LEFT(OLD.codice, 2) = 'AQ' OR v_tipo_nuovo IN ('AQ', 'CA') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Accordi quadro e contratti applicativi: tipo di contratto e accordo quadro padre sono fissi dalla creazione';
    END IF;
    IF LEFT(OLD.codice, 2) = 'GS' OR v_tipo_nuovo = 'GS' OR REGEXP_LIKE(COALESCE(OLD.codice, ''), '^[0-9]{2}G[0-9]{2,3}$', 'c') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Global service e gare: tipo di contratto e padre sono fissi dalla creazione (il codice dipende dal tipo)';
    END IF;
  END IF;
  IF NEW.rup_email IS NOT NULL AND NOT (NEW.rup_email <=> OLD.rup_email) THEN
    IF NOT EXISTS (SELECT 1 FROM rup WHERE rup.email COLLATE utf8mb4_unicode_ci = NEW.rup_email COLLATE utf8mb4_unicode_ci) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)';
    END IF;
  END IF;
END$$
DELIMITER ;

-- tabella provvisoria (solo senza la tabella contratti): si cancella con i suoi trigger
DROP PROCEDURE IF EXISTS aura_0109_chiudi;
DELIMITER $$
CREATE PROCEDURE aura_0109_chiudi()
BEGIN
  IF @aura_0109_provvisoria = 1 THEN
    DROP TABLE contratti;
  END IF;
END$$
DELIMITER ;
CALL aura_0109_chiudi();
DROP PROCEDURE aura_0109_chiudi;

-- 6. controlli (attesi, con la tabella contratti: tipo GS presente, formato con GS, i due trigger)
SELECT IF(@aura_0109_provvisoria = 1, 'nessuna tabella contratti: solo prova dei trigger', 'tabelle dell archivio') AS database_0109;
DROP PROCEDURE IF EXISTS aura_0109_controlla;
DELIMITER $$
CREATE PROCEDURE aura_0109_controlla()
BEGIN
  IF @aura_0109_provvisoria = 0 THEN
    SELECT id, sigla, denominazione, IF(valido_al IS NULL, 'valido', 'CHIUSO') AS stato,
           (SELECT COUNT(*) FROM contratti c WHERE c.tipo_contratto_id = t.id) AS contratti
      FROM tipi_contratto t WHERE sigla IN ('GS', 'BG') ORDER BY sigla;
    SELECT SUM(codice REGEXP '^GS[0-9]{2}$') AS codici_GS, SUM(codice REGEXP '^[0-9]{2}G[0-9]{2,3}$') AS codici_gara,
           COUNT(*) AS contratti FROM contratti;
  END IF;
END$$
DELIMITER ;
CALL aura_0109_controlla();
DROP PROCEDURE aura_0109_controlla;
SELECT IF(COUNT(*) = 1, 'OK', IF(@aura_0109_provvisoria = 1, '-', 'MANCA')) AS formato_codice_con_GS_e_G
  FROM information_schema.CHECK_CONSTRAINTS
 WHERE CONSTRAINT_SCHEMA = DATABASE() AND CONSTRAINT_NAME = 'ck_contratti_codice_formato' AND CHECK_CLAUSE LIKE '%GS%';
SELECT TABLE_NAME AS tabella, IS_NULLABLE AS bitrix_id_facoltativo FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('interventi', 'ruoli') AND COLUMN_NAME = 'bitrix_id';
SELECT TRIGGER_NAME AS trigger_contratti, IF(ACTION_STATEMENT LIKE '%''GS''%', 'OK 0109', 'VECCHIO') AS esito
  FROM information_schema.TRIGGERS
 WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME IN ('trg_contratti_codice_ins', 'trg_contratti_codice_upd');
