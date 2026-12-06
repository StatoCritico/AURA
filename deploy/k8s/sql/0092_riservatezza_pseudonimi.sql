-- AURA - Riservatezza, pseudonimizzazione (06/12/2026, progettazione/aura_riservatezza.md, C4).
-- Ogni ente puo' attivare o disattivare la pseudonimizzazione dei testi inviati al modello
-- esterno (Amministrazione -> Riservatezza, solo ADMIN): NULL = RISERVATEZZA_PSEUDONIMI
-- (predefinita: attiva). La modalita' diventa facoltativa (NULL = RISERVATEZZA_MODALITA), cosi'
-- un ente puo' scegliere solo la pseudonimizzazione. Nessuna tabella nuova. Si puo' rilanciare.
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'riservatezza_enti' AND COLUMN_NAME = 'pseudonimi');
SET @sql := IF(@manca, 'ALTER TABLE riservatezza_enti ADD COLUMN pseudonimi BOOLEAN NULL AFTER modalita', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

ALTER TABLE riservatezza_enti MODIFY modalita VARCHAR(20) NULL;
