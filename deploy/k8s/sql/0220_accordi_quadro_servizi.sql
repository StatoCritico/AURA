-- AURA - Accordi quadro e contratti applicativi anche di servizi (categoria L o S) - 25/12/2026
--
-- Decisione dell'utente del 10/12/2026 (confermata il 25/12): gli accordi quadro possono essere di lavori (L)
-- o di servizi (S), le altre categorie non sono previste. AURA lo ammetteva già nelle API
-- (api/src/routers/contratti.py, _controlla_categoria_aq; common/contratti/proposte.py, CATEGORIE_ACCORDO_QUADRO),
-- ma il trigger trg_contratti_codice_ins della 0109 rifiutava ogni accordo quadro e ogni contratto applicativo
-- che non fosse di categoria L.
--
-- Questa migrazione ricrea SOLO trg_contratti_codice_ins, uguale a quello della 0109 tranne:
--   - accordo quadro (tipo AQ): categoria L o S (predefinita L);
--   - contratto applicativo (tipo CA): categoria L o S, predefinita quella del suo accordo quadro, e deve
--     essere uguale a quella dell'accordo quadro.
-- Codici (AQNN, AQNNCANN), numerazione, RUP predefinito del CA e tutte le altre regole non cambiano.
-- trg_contratti_codice_upd (la categoria resta fissa dalla creazione) e lo storico non cambiano; il numero
-- dei trigger non cambia. Nessun dato viene modificato.
--
-- Su un database senza la tabella contratti (installazione nuova, CI) il trigger si prova su una tabella
-- provvisoria che poi si cancella: non resta nulla.
-- Si può rilanciare. Esecuzione in produzione (vedi deploy/datitec/aggiornamenti):
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 aura' < deploy/k8s/sql/0220_accordi_quadro_servizi.sql
SET NAMES utf8mb4;

SET @aura_0220_provvisoria = 0;

DROP PROCEDURE IF EXISTS aura_0220_prepara;
DELIMITER $$
CREATE PROCEDURE aura_0220_prepara()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') THEN
    -- nessuna tabella contratti (installazione senza i dati dell'ufficio tecnico, CI): tabella
    -- provvisoria con le sole colonne usate dal trigger, cancellata alla fine (con i suoi trigger)
    CREATE TABLE contratti (
      id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
      codice VARCHAR(10) NULL, anno SMALLINT NOT NULL, categoria CHAR(1) NOT NULL, progressivo SMALLINT NULL,
      sigla_operatore VARCHAR(4) NULL, tipo_contratto_id BIGINT UNSIGNED NULL, padre_id BIGINT UNSIGNED NULL,
      rup_email VARCHAR(255) NULL
    ) ENGINE=InnoDB COMMENT='Provvisoria della migrazione 0220: si cancella alla fine';
    SET @aura_0220_provvisoria = 1;
  END IF;
END$$
DELIMITER ;
CALL aura_0220_prepara();
DROP PROCEDURE aura_0220_prepara;

DELIMITER $$
-- codice alla creazione (come nella 0109, con gli accordi quadro di lavori o di servizi)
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
  DECLARE v_padre_cat CHAR(1) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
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
    -- accordo quadro: AQNN, numero successivo tra gli AQ (non si azzera ogni anno), lavori o servizi (0220), senza padre
    IF NEW.padre_id IS NOT NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un accordo quadro non ha un contratto padre';
    END IF;
    SET NEW.categoria = COALESCE(NEW.categoria, 'L');
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    IF NEW.categoria NOT IN ('L', 'S') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Gli accordi quadro sono di lavori o di servizi: categoria L o S';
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
    SELECT c.codice, t.sigla, c.rup_email, c.anno, c.categoria INTO v_padre_codice, v_padre_tipo, v_padre_rup, v_padre_anno, v_padre_cat
      FROM contratti c LEFT JOIN tipi_contratto t ON t.id = c.tipo_contratto_id WHERE c.id = NEW.padre_id;
    IF v_padre_tipo IS NULL OR v_padre_tipo <> 'AQ' OR v_padre_codice IS NULL OR NOT REGEXP_LIKE(v_padre_codice, '^AQ[0-9]{2}$', 'c') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Il contratto padre di un contratto applicativo deve essere un accordo quadro (codice AQNN)';
    END IF;
    -- il contratto applicativo ha la categoria del suo accordo quadro (L o S, 0220)
    SET NEW.categoria = COALESCE(NEW.categoria, v_padre_cat, 'L');
    SET NEW.anno = COALESCE(NEW.anno, YEAR(CURRENT_DATE));
    IF NEW.categoria NOT IN ('L', 'S') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'I contratti applicativi sono di lavori o di servizi: categoria L o S';
    END IF;
    IF v_padre_cat IS NOT NULL AND NEW.categoria <> v_padre_cat THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Il contratto applicativo ha la categoria del suo accordo quadro';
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
DELIMITER ;

DROP PROCEDURE IF EXISTS aura_0220_chiudi;
DELIMITER $$
CREATE PROCEDURE aura_0220_chiudi()
BEGIN
  IF @aura_0220_provvisoria = 1 THEN
    DROP TABLE contratti;
  END IF;
END$$
DELIMITER ;
CALL aura_0220_chiudi();
DROP PROCEDURE aura_0220_chiudi;

-- controllo (atteso OK con la tabella contratti; «-» su un database senza)
SELECT IF(COUNT(*) = 1, 'OK', IF(@aura_0220_provvisoria = 1, '-', 'MANCA')) AS trigger_accordi_quadro_L_o_S
  FROM information_schema.TRIGGERS
 WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME = 'trg_contratti_codice_ins'
   AND ACTION_STATEMENT LIKE '%Gli accordi quadro sono di lavori o di servizi%';
