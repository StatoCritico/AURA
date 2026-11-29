-- AURA, integrazione Contratti ↔ Atti: cartella del contratto nell'archivio CONTRATTI,
-- relativa al percorso della sua famiglia (Archivi → Percorsi: affidamenti diretti, accordi
-- quadro...) o assoluta. Gli atti del contratto si salvano in <cartella>/<sottocartella fase>.
-- Si può rieseguire.

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'cartella');
SET @sql := IF(@manca, 'ALTER TABLE contratti ADD COLUMN cartella VARCHAR(500) NULL AFTER note', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;
