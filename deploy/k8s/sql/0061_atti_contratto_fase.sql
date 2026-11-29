-- AURA - Atti: "I miei atti" (progettazione/aura_atti.md). L'atto (bozza) è legato a un
-- contratto (tabella contratti dell'agente Contratti, migrazioni 0050-0059) oppure è "libero",
-- a una fase (0060_fasi.sql) e al codice dei contratti pubblici applicato (tabella
-- codici_appalti, es. D.Lgs. 36/2023), e ricorda la cartella dell'archivio in cui si salva il
-- documento.
--
-- contratto_id e codice_id non hanno chiave esterna: le tabelle sono di un'altra area e il tipo
-- delle chiavi è tenuto largo (VARCHAR(36)); la coerenza la controlla l'API.
--
-- Aggiunge colonne vuote: le bozze esistenti restano "libere" senza cartella. Si può rieseguire.

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'contratto_id');
SET @sql := IF(@manca, 'ALTER TABLE bozze ADD COLUMN contratto_id VARCHAR(36) NULL AFTER modello_id, ADD KEY ix_bozze_contratto (contratto_id)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'fase_id');
SET @sql := IF(@manca, 'ALTER TABLE bozze ADD COLUMN fase_id CHAR(36) NULL AFTER contratto_id, ADD CONSTRAINT fk_bozze_fase FOREIGN KEY (fase_id) REFERENCES fasi(id) ON DELETE SET NULL', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'codice_id');
SET @sql := IF(@manca, 'ALTER TABLE bozze ADD COLUMN codice_id VARCHAR(36) NULL AFTER fase_id', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- cartella di destinazione, assoluta sul server (sotto l'archivio montato CONTRATTI)
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'percorso_salvataggio');
SET @sql := IF(@manca, 'ALTER TABLE bozze ADD COLUMN percorso_salvataggio VARCHAR(1024) NULL AFTER codice_id', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- ultimo documento salvato nella cartella (percorso completo del file)
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bozze' AND COLUMN_NAME = 'ultimo_file');
SET @sql := IF(@manca, 'ALTER TABLE bozze ADD COLUMN ultimo_file VARCHAR(1024) NULL AFTER percorso_salvataggio', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- Verifica: le colonne devono comparire
SHOW COLUMNS FROM bozze WHERE Field IN ('contratto_id', 'fase_id', 'codice_id', 'percorso_salvataggio', 'ultimo_file');
