-- AURA - Contratti: codice unico (18/12/2026). In produzione la tabella contratti non aveva gli indici unici
-- previsti dallo schema del piano (uq_contratti_codice, uq_contratti_progressivo): un GS04 scritto a mano è
-- stato inserito due volte, e due contratti creati nello stesso momento potrebbero prendere lo stesso numero.
--
-- Cosa fa (solo se c'è la tabella contratti):
--  1. se ci sono codici doppi, o terne anno/categoria/progressivo doppie, li elenca, si ferma e non cambia nulla;
--  2. altrimenti aggiunge gli indici unici che mancano: uq_contratti_codice (codice) e
--     uq_contratti_progressivo (anno, categoria, progressivo). I valori vuoti (NULL) non contano: AQ, CA, GS e
--     gare non hanno il progressivo.
-- Si può rilanciare.

DELIMITER $$
DROP PROCEDURE IF EXISTS aura_0110$$
CREATE PROCEDURE aura_0110()
BEGIN
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti') THEN
    -- doppioni: elencati solo se ci sono
    IF EXISTS (SELECT 1 FROM contratti WHERE codice IS NOT NULL GROUP BY codice HAVING COUNT(*) > 1) THEN
      SELECT codice AS codice_doppio, COUNT(*) AS volte, GROUP_CONCAT(id) AS id FROM contratti
       WHERE codice IS NOT NULL GROUP BY codice HAVING COUNT(*) > 1;
    END IF;
    IF EXISTS (SELECT 1 FROM contratti WHERE progressivo IS NOT NULL GROUP BY anno, categoria, progressivo HAVING COUNT(*) > 1) THEN
      SELECT anno, categoria, progressivo, COUNT(*) AS volte, GROUP_CONCAT(codice) AS codici FROM contratti
       WHERE progressivo IS NOT NULL GROUP BY anno, categoria, progressivo HAVING COUNT(*) > 1;
    END IF;
    IF EXISTS (SELECT 1 FROM contratti WHERE codice IS NOT NULL GROUP BY codice HAVING COUNT(*) > 1) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Ci sono codici di contratto doppi (elenco sopra): correggerli prima, poi rilanciare';
    END IF;
    IF EXISTS (SELECT 1 FROM contratti WHERE progressivo IS NOT NULL GROUP BY anno, categoria, progressivo HAVING COUNT(*) > 1) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Ci sono progressivi doppi nello stesso anno e categoria (elenco sopra): correggerli prima, poi rilanciare';
    END IF;
    -- un indice unico sul solo codice, con qualunque nome, basta
    IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS s
                    WHERE s.TABLE_SCHEMA = DATABASE() AND s.TABLE_NAME = 'contratti' AND s.NON_UNIQUE = 0
                      AND s.COLUMN_NAME = 'codice' AND s.SEQ_IN_INDEX = 1
                      AND NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS t
                                       WHERE t.TABLE_SCHEMA = s.TABLE_SCHEMA AND t.TABLE_NAME = s.TABLE_NAME
                                         AND t.INDEX_NAME = s.INDEX_NAME AND t.SEQ_IN_INDEX > 1)) THEN
      ALTER TABLE contratti ADD UNIQUE KEY uq_contratti_codice (codice);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.STATISTICS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND INDEX_NAME = 'uq_contratti_progressivo') THEN
      ALTER TABLE contratti ADD UNIQUE KEY uq_contratti_progressivo (anno, categoria, progressivo);
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_0110();
DROP PROCEDURE aura_0110;

-- controlli: attesi uq_contratti_codice e uq_contratti_progressivo con unico = SI (senza la tabella contratti, come
-- nella CI: nessuna riga)
SELECT INDEX_NAME AS indice, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS colonne,
       IF(MAX(NON_UNIQUE) = 0, 'SI', 'NO') AS unico
  FROM information_schema.STATISTICS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND INDEX_NAME IN ('uq_contratti_codice', 'uq_contratti_progressivo')
 GROUP BY INDEX_NAME ORDER BY INDEX_NAME;
