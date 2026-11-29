-- AURA, integrazione Patrimonio ↔ Archivi (censimento MEF): chiave stabile del censimento su
-- sedi (C<ID compendio> o A<impronta indirizzo>) e unità catastali (<ID bene>-<n>), così il
-- popolamento da Archivi → Censimento MEF non crea doppioni ed è rilanciabile. Si può rieseguire.

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi' AND COLUMN_NAME = 'codice_mef');
SET @sql := IF(@manca, 'ALTER TABLE sedi ADD COLUMN codice_mef VARCHAR(40) NULL AFTER id_bene_mef, ADD KEY ix_sedi_codice_mef (ente_id, codice_mef)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catasto_unita' AND COLUMN_NAME = 'codice_mef');
SET @sql := IF(@manca, 'ALTER TABLE catasto_unita ADD COLUMN codice_mef VARCHAR(40) NULL AFTER fonte, ADD KEY ix_catasto_codice_mef (ente_id, codice_mef)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;
