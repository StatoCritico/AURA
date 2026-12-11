-- AURA - R2 «Cronologia delle versioni con impronta SHA-256» (ramo mikeoss/versioni, 10/12/2026,
-- progettazione/mikeoss_versioni.md; idea presa da MikeOSS, docs/tamper-evident-exports.md).
--
-- Quando AURA scrive o consegna un documento di un atto (salvataggio nella cartella CONTRATTI,
-- scaricamento ODT/DOCX/PDF/PDF-A, verbale del controllo) registra qui una versione, ma solo se il
-- CONTENUTO è cambiato (decisione dell'utente dell'11/12/2026: impronta del testo normalizzato,
-- non dei byte), con l'impronta SHA-256 dei byte e una copia nella cartella dati di AURA
-- (AURA_VERSIONI_DIR, predefinita <ARCHIVIO_DIR>/versioni), per poterla verificare e ripristinare
-- anche se il file nella cartella condivisa viene cambiato fuori da AURA (common/versioni.py).
-- Le copie si conservano AURA_VERSIONI_ANNI anni (predefinito 10, 0 = per sempre): poi il worker
-- elimina la copia (mai i file della cartella CONTRATTI) e la riga resta, «copia eliminata per scadenza».
--   oggetto/oggetto_id  'bozza' (bozze.id), 'verbale' (verifiche.id); l'atto caricato in Controllo
--                       atti non è una versione
--   numero              progressivo per oggetto (1, 2, 3...), mai riusato
--   percorso            file nella cartella CONTRATTI (NULL per gli scaricamenti e gli atti caricati)
--   percorso_copia      copia conservata da AURA, relativa alla cartella delle versioni
--   sha256              impronta dei byte scritti; NULL = versione «non verificabile»
--   impronta_contenuto  impronta del testo normalizzato (NULL per le versioni pregresse: si calcola
--                       dalla copia quando serve); formati: formati prodotti con questo contenuto
--   copia_eliminata_il  copia eliminata per scadenza (la versione resta, non si scarica)
--   origine             'utente' | 'ia' | 'importazione' | 'sistema' (es. ripristino)
--   cancellata_il       le versioni cancellate restano, marcate come «cancellate»
-- Tabella nuova, collazione uguale a quella di `enti` (letta dal catalogo: MySQL 8 e MariaDB):
-- si può rilanciare.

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

-- collazione e set di caratteri di `enti` (le chiavi esterne CHAR(36) devono avere la stessa)
SET @aura_collazione := (SELECT TABLE_COLLATION FROM information_schema.TABLES
                         WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti');
SET @aura_collazione := COALESCE(@aura_collazione, 'utf8mb4_unicode_ci');
SET @aura_charset := SUBSTRING_INDEX(@aura_collazione, '_', 1);

SET @aura_sql := CONCAT('CREATE TABLE IF NOT EXISTS versioni_documento (
    id              CHAR(36) PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    oggetto         VARCHAR(20) NOT NULL,
    oggetto_id      VARCHAR(36) NOT NULL,
    numero          INT NOT NULL,
    nome_file       VARCHAR(255) NOT NULL,
    percorso        VARCHAR(1024) NULL,
    percorso_copia  VARCHAR(255) NULL,
    sha256          CHAR(64) NULL,
    impronta_contenuto CHAR(64) NULL,
    dimensione      BIGINT NULL,
    formato         VARCHAR(10) NULL,
    formati         JSON NULL,
    origine         VARCHAR(20) NOT NULL DEFAULT ''utente'',
    autore_id       CHAR(36) NULL,
    nota            VARCHAR(500) NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancellata_il   DATETIME NULL,
    copia_eliminata_il DATETIME NULL,
    UNIQUE KEY uq_versioni_documento_numero (ente_id, oggetto, oggetto_id, numero),
    KEY ix_versioni_documento_sha256 (sha256),
    CONSTRAINT fk_versioni_documento_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_versioni_documento_autore FOREIGN KEY (autore_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=', @aura_charset, ' COLLATE=', @aura_collazione);
PREPARE aura_crea FROM @aura_sql;
EXECUTE aura_crea;
DEALLOCATE PREPARE aura_crea;

-- Installazioni che avevano già la prima forma della tabella (10/12): colonne aggiunte l'11/12
-- (MySQL 8 non ha ADD COLUMN IF NOT EXISTS: si controlla il catalogo)
DROP PROCEDURE IF EXISTS aura_versioni_colonne;
DELIMITER $$
CREATE PROCEDURE aura_versioni_colonne()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'versioni_documento' AND COLUMN_NAME = 'impronta_contenuto') THEN
    ALTER TABLE versioni_documento ADD COLUMN impronta_contenuto CHAR(64) NULL AFTER sha256;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'versioni_documento' AND COLUMN_NAME = 'formati') THEN
    ALTER TABLE versioni_documento ADD COLUMN formati JSON NULL AFTER formato;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'versioni_documento' AND COLUMN_NAME = 'copia_eliminata_il') THEN
    ALTER TABLE versioni_documento ADD COLUMN copia_eliminata_il DATETIME NULL AFTER cancellata_il;
  END IF;
END$$
DELIMITER ;
CALL aura_versioni_colonne();
DROP PROCEDURE aura_versioni_colonne;

-- Documenti salvati nella cartella prima della cronologia (bozze.ultimo_file): versione 1 senza
-- impronta dei byte e senza impronta del contenuto, cioè «non verificabile» (AURA non può dire
-- se il file è ancora quello che aveva scritto e non ne ha la copia): il primo salvataggio dopo
-- l'aggiornamento sarà la versione 2. Solo per le bozze che non hanno ancora versioni: rieseguibile.
INSERT INTO versioni_documento (id, ente_id, oggetto, oggetto_id, numero, nome_file, percorso, formato,
                                formati, origine, autore_id, nota, created_at)
SELECT UUID(), b.ente_id, 'bozza', b.id, 1,
       LEFT(SUBSTRING_INDEX(REPLACE(b.ultimo_file, '\\', '/'), '/', -1), 255),
       b.ultimo_file,
       LEFT(LOWER(SUBSTRING_INDEX(b.ultimo_file, '.', -1)), 10),
       JSON_ARRAY(LEFT(LOWER(SUBSTRING_INDEX(b.ultimo_file, '.', -1)), 10)),
       'importazione', NULL,
       'salvato prima della cronologia delle versioni: impronta non disponibile',
       COALESCE(b.updated_at, CURRENT_TIMESTAMP)
FROM bozze b
WHERE b.ultimo_file IS NOT NULL AND b.ultimo_file <> ''
  AND NOT EXISTS (SELECT 1 FROM versioni_documento v WHERE v.oggetto = 'bozza' AND v.oggetto_id = b.id);

-- Le versioni degli atti caricati in Controllo atti (prima forma del 10/12) non sono più versioni:
-- restano nella tabella ma segnate «cancellate» (nessuna riga viene tolta).
UPDATE versioni_documento SET cancellata_il = CURRENT_TIMESTAMP
WHERE oggetto = 'atto' AND cancellata_il IS NULL;

-- Verifica: la tabella, la sua collazione e quella di `enti`
SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('enti', 'versioni_documento');
