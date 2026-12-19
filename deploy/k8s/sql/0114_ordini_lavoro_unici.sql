-- AURA - Ordini di lavoro al posto degli interventi: struttura (19/12/2026, progettazione/aura_contratti.md,
-- «Ordini di lavoro al posto degli interventi»).
--
-- Decisione dell'utente del 19/12/2026: «gli OdL ci sono dappertutto. Nei CA non hanno contabilità propria,
-- negli altri casi sì. A questo punto gli interventi sono superati, diventano OdL per tutti».
--
--   1. ordini_lavoro: colonne nuove per accogliere gli interventi (la conversione è nella 0115):
--        categoria           lavori / servizi / forniture (come interventi.categoria)
--        classificazione_id  classificazione funzionale (classificazioni.id, come interventi.classificazione_id)
--        rup_nome            RUP per nome (come interventi.rup_nome)
--        codice_precedente   codice dell'intervento convertito (es. I25-12): «solo i nuovi» OdL prendono la
--                            numerazione nuova, il codice di prima resta per la tracciabilità
--        intervento_id       interventi.id dell'intervento convertito (unico per ente: la 0115 non duplica)
--        bitrix_id           id dell'elemento di Bitrix24 dell'intervento (solo tecnico)
--   2. bozze.ordine_id: ordine di lavoro dell'atto contabile (SAL, certificati di pagamento...) negli OdL con
--      contabilità propria (non nei contratti applicativi): sottocartella «OdL NN» in 49_Contab e numerazione
--      per OdL (common/contratti/contabilita_odl.py). Nessuna chiave esterna (come bozze.contratto_id).
--
-- Solo colonne e indici nuovi, vuoti: si può rilanciare. Va eseguita sul database di AURA (`aura`):
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0114_ordini_lavoro_unici.sql
SET NAMES utf8mb4;

DROP PROCEDURE IF EXISTS aura_0114;
DELIMITER $$
CREATE PROCEDURE aura_0114()
BEGIN
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ordini_lavoro') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Manca la tabella ordini_lavoro: eseguire prima 0050 e 0064';
  END IF;

  -- 1. ordini_lavoro
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'categoria') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN categoria VARCHAR(10) NULL COMMENT 'lavori, servizi, forniture (dagli interventi, 0114)' AFTER sede_id;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'classificazione_id') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN classificazione_id BIGINT UNSIGNED NULL COMMENT 'classificazioni.id (0114)' AFTER categoria;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'rup_nome') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN rup_nome VARCHAR(100) NULL COMMENT 'RUP per nome, dagli interventi (0114)' AFTER classificazione_id;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'codice_precedente') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN codice_precedente VARCHAR(30) NULL COMMENT 'codice dell intervento convertito, es. I25-12 (0115)' AFTER rup_nome;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'intervento_id') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN intervento_id BIGINT UNSIGNED NULL COMMENT 'interventi.id dell intervento convertito (0115)' AFTER codice_precedente;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'bitrix_id') THEN
    ALTER TABLE ordini_lavoro ADD COLUMN bitrix_id INT NULL COMMENT 'id Bitrix24 dell intervento convertito, solo tecnico (0115)' AFTER intervento_id;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND INDEX_NAME = 'uq_odl_intervento') THEN
    ALTER TABLE ordini_lavoro ADD UNIQUE KEY uq_odl_intervento (ente_id, intervento_id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.CHECK_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND CONSTRAINT_NAME = 'ck_odl_categoria') THEN
    ALTER TABLE ordini_lavoro ADD CONSTRAINT ck_odl_categoria CHECK (categoria IS NULL OR categoria IN ('lavori', 'servizi', 'forniture'));
  END IF;

  -- 2. bozze.ordine_id
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze')
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                      AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'ordine_id') THEN
    ALTER TABLE bozze ADD COLUMN ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id dell atto contabile (0114)' AFTER contratto_id,
                      ADD KEY ix_bozze_ordine (ordine_id);
  END IF;
END$$
DELIMITER ;
CALL aura_0114();
DROP PROCEDURE aura_0114;

-- Verifica: 8 righe «OK»
SELECT CONCAT('ordini_lavoro.', c.nome) AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = c.nome), 'OK', 'MANCA') AS esito
  FROM (SELECT 'categoria' AS nome UNION ALL SELECT 'classificazione_id' UNION ALL SELECT 'rup_nome'
        UNION ALL SELECT 'codice_precedente' UNION ALL SELECT 'intervento_id' UNION ALL SELECT 'bitrix_id') c
UNION ALL
SELECT 'ordini_lavoro.uq_odl_intervento',
       IF(EXISTS (SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'ordini_lavoro' AND INDEX_NAME = 'uq_odl_intervento'), 'OK', 'MANCA')
UNION ALL
SELECT 'bozze.ordine_id',
       IF(EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'ordine_id'), 'OK', 'MANCA');
