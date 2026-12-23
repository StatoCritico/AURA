-- AURA – Coperture a falde nella vista «Modello» della mappa (23/12/2026, progettazione/aura_tetti_falde.md).
--
--   tetti_scelti.giro     quarti di giro della forma (0-3): dove scendono la capanna e la falda unica
--   tetti_scelti.gronda   quota di gronda corretta dall'utente, metri dal suolo (vuota: quella dell'archivio 3D)
--   tetti_scelti.falde    falde disegnate a mano (forma «falde»): elenco di {anello: [[lon, lat, quota]], lato,
--                         pendenza, gronda}
-- Colonne nuove e facoltative: i tetti gia' salvati restano come sono. Si puo' rilanciare. Richiede la 0111.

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

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

CALL aura_aggiungi_colonna('tetti_scelti', 'giro', 'TINYINT NOT NULL DEFAULT 0 AFTER inclinazione');
CALL aura_aggiungi_colonna('tetti_scelti', 'gronda', 'DOUBLE NULL AFTER giro');
CALL aura_aggiungi_colonna('tetti_scelti', 'falde', 'JSON NULL AFTER gronda');
DROP PROCEDURE aura_aggiungi_colonna;

-- Controlli finali: tutte «OK»
SELECT CONCAT('tetti_scelti.', n.nome) AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.COLUMNS c
                  WHERE c.TABLE_SCHEMA = DATABASE() AND c.TABLE_NAME = 'tetti_scelti' AND c.COLUMN_NAME = n.nome),
          'OK', 'MANCA') AS esito
FROM (SELECT 'giro' AS nome UNION ALL SELECT 'gronda' UNION ALL SELECT 'falde') n;
