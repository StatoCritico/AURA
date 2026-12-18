-- AURA - Assistente specialistico: normativa regionale (11/12/2026, progettazione/aura_specialistica.md,
-- sezione «Normativa regionale»). L'assistente sa in quale regione opera l'ente (predefinita
-- l'Emilia-Romagna, modificabile in Archivi -> Argomenti e, per la conversazione, nell'Assistente) e
-- recupera, oltre alle fonti nazionali e UE dell'argomento, quelle della regione scelta.
--
-- spec_regioni            regioni e province autonome dal pacchetto (specialistica/regioni.yaml), per
--                         ente: nome, ordine, `elenchi` (esistono gli elenchi regionali), siti
--                         ufficiali (fonti) usati dai raccoglitori notturni e dalla ricerca web
-- spec_elenchi_regionali  elenco regionale di un argomento come importato
--                         (specialistica/regioni/<regione>/<argomento>.yaml): versione, impronta,
--                         fonti da sorvegliare la notte (fonti_aggiornamento)
-- spec_fonti              + `ambito` (nazionale | ue | regionale) e `regione` (codice; '' per le
--                         fonti non regionali, perche' in MySQL l'unicita' non vale con NULL);
--                         l'unicita' diventa (argomento, regione, chiave): la stessa chiave puo'
--                         stare nell'elenco nazionale e in quello di una regione.
--                         Bandi (documenti con tipo `bando`): scadenza, apertura, destinatari (JSON),
--                         stato_bando (aperto | chiuso | in_arrivo), programma, dotazione. Il giro
--                         notturno chiude i bandi scaduti.
-- spec_impostazioni       + `regione` dell'ente (predefinita emilia_romagna)
--
-- Si puo' rilanciare: colonne e indici si aggiungono solo se mancano.

-- Sicurezza: va eseguito sul database di AURA, mai sul database `nocobase`.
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

-- colonna `colonna` aggiunta a `tabella` solo se manca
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

-- spec_fonti: ambito, regione e campi dei bandi
CALL aura_aggiungi_colonna('spec_fonti', 'ambito', "VARCHAR(20) NOT NULL DEFAULT 'nazionale' AFTER valido_al");
CALL aura_aggiungi_colonna('spec_fonti', 'regione', "VARCHAR(40) NOT NULL DEFAULT '' AFTER ambito");
CALL aura_aggiungi_colonna('spec_fonti', 'scadenza', 'DATE NULL AFTER regione');
CALL aura_aggiungi_colonna('spec_fonti', 'apertura', 'DATE NULL AFTER scadenza');
CALL aura_aggiungi_colonna('spec_fonti', 'destinatari', 'JSON NULL AFTER apertura');
CALL aura_aggiungi_colonna('spec_fonti', 'stato_bando', 'VARCHAR(20) NULL AFTER destinatari');
CALL aura_aggiungi_colonna('spec_fonti', 'programma', 'VARCHAR(200) NULL AFTER stato_bando');
CALL aura_aggiungi_colonna('spec_fonti', 'dotazione', 'VARCHAR(500) NULL AFTER programma');
-- spec_impostazioni: regione dell'ente
CALL aura_aggiungi_colonna('spec_impostazioni', 'regione', "VARCHAR(40) NOT NULL DEFAULT 'emilia_romagna' AFTER raccoglitori");
DROP PROCEDURE aura_aggiungi_colonna;

-- le fonti gia' importate: UE se hanno il CELEX o sono atti UE, nazionali le altre (le norme
-- regionali che stavano negli elenchi nazionali restano nazionali finche' il pacchetto nuovo non le
-- porta negli elenchi regionali)
UPDATE spec_fonti SET ambito = 'ue'
 WHERE ambito = 'nazionale' AND regione = ''
   AND (celex IS NOT NULL OR tipo IN ('regolamento_ue', 'direttiva_ue', 'decisione_ue'));

-- unicita' (argomento, regione, chiave): prima il nuovo indice (serve anche alla chiave esterna su
-- argomento_id), poi si toglie il vecchio (argomento, chiave)
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.STATISTICS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'spec_fonti' AND INDEX_NAME = 'uq_spec_fonti_regione');
SET @sql := IF(@manca, 'ALTER TABLE spec_fonti ADD UNIQUE KEY uq_spec_fonti_regione (argomento_id, regione, chiave)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;
SET @vecchio := (SELECT COUNT(*) > 0 FROM information_schema.STATISTICS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'spec_fonti' AND INDEX_NAME = 'uq_spec_fonti');
SET @sql := IF(@vecchio, 'ALTER TABLE spec_fonti DROP INDEX uq_spec_fonti', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;
-- bandi da chiudere la notte
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.STATISTICS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'spec_fonti' AND INDEX_NAME = 'ix_spec_fonti_bandi');
SET @sql := IF(@manca, 'ALTER TABLE spec_fonti ADD KEY ix_spec_fonti_bandi (stato_bando, scadenza)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

CREATE TABLE IF NOT EXISTS spec_regioni (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    codice         VARCHAR(40) NOT NULL,             -- emilia_romagna, lombardia, trentino_trento...
    nome           VARCHAR(100) NOT NULL,
    ordine         INT NOT NULL DEFAULT 0,
    elenchi        BOOLEAN NOT NULL DEFAULT FALSE,   -- esistono gli elenchi regionali degli argomenti
    fonti          JSON,                             -- siti ufficiali: [{nome, url, raccoglitore}]
    versione       VARCHAR(50),
    pacchetto      VARCHAR(200),
    impronta       CHAR(64),                         -- regioni.yaml come importato
    aggiornato_il  DATETIME NULL,
    UNIQUE KEY uq_spec_regioni (ente_id, codice),
    CONSTRAINT fk_spec_regioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS spec_elenchi_regionali (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    argomento_id   CHAR(36) NOT NULL,
    regione        VARCHAR(40) NOT NULL,
    attivo         BOOLEAN NOT NULL DEFAULT TRUE,
    versione       VARCHAR(50),
    pacchetto      VARCHAR(200),
    impronta       CHAR(64),                         -- elenco come importato
    sorveglianza   JSON,                             -- fonti_aggiornamento: raccoglitori e parole chiave
    aggiornato_il  DATETIME NULL,
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_spec_elenchi_regionali (argomento_id, regione),
    KEY ix_spec_elenchi_regionali_ente (ente_id, regione),
    CONSTRAINT fk_spec_elenchi_regionali_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_spec_elenchi_regionali_argomento FOREIGN KEY (argomento_id) REFERENCES spec_argomenti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

SHOW COLUMNS FROM spec_fonti LIKE 'regione';
