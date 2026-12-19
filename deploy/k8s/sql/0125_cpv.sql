-- AURA - Vocabolario comune per gli appalti pubblici (CPV) e assistenza nella scelta del codice
-- (20/12/2026, common/cpv/, deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md).
--
-- Tabelle nuove, comuni a tutti gli enti (il vocabolario è unico, regolamento (CE) 213/2008):
--   cpv_codici        un codice del vocabolario principale per riga: 8 cifre, cifra di controllo,
--                     livello (1 divisione, 2 gruppo, 3 classe, 4 categoria, 5 sottocategoria),
--                     padre, natura della divisione (forniture 03-44 e 48, lavori 45, servizi 50-98),
--                     `proponibile` (almeno la categoria: comunicato ANAC del 9/5/2023), descrizione
--                     italiana e descrizioni in tutte le lingue (JSON {"it": ..., "en": ...}),
--                     `valido` = 0 per i codici tolti da una versione nuova (mai cancellati: possono
--                     essere già usati da contratti e proposte), versione della fonte
--   cpv_aggiornamenti  storico e coda degli aggiornamenti: seme incluso in AURA, controllo del seme
--                     pubblicato nel repository di AURA (dal worker, mensile o «Controlla ora»: versione.json
--                     con sha256), file di TED caricato dall'amministratore; con i conteggi di aggiunti,
--                     modificati, ritirati
-- I codici si caricano dopo la migrazione (seme incluso in AURA: il worker lo carica da solo se la
-- tabella è vuota, oppure `python -m common.cpv.aggiornamento --seme`).
-- Colonna sha256 di cpv_aggiornamenti: aggiunta anche a una tabella creata da una prima stesura (sotto).
-- Set di caratteri e collazione del database (come 0113): i confronti con altre tabelle si fanno
-- nel codice, nessuna chiave esterna. Si può rilanciare.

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

CREATE TABLE IF NOT EXISTS cpv_codici (
    codice               CHAR(8) NOT NULL PRIMARY KEY,           -- 8 cifre, senza cifra di controllo
    controllo            CHAR(1) NOT NULL,                       -- cifra di controllo (dopo il trattino)
    controllo_calcolato  TINYINT(1) NOT NULL DEFAULT 0,          -- 1: non data dalla fonte, calcolata (pesi 3-7-1)
    livello              TINYINT NOT NULL,                       -- 1 divisione .. 5 sottocategoria
    padre                CHAR(8) NULL,                           -- codice del livello superiore (NULL per le divisioni)
    divisione            CHAR(2) NOT NULL,
    natura               VARCHAR(10) NOT NULL,                   -- forniture | lavori | servizi
    proponibile          TINYINT(1) NOT NULL DEFAULT 0,          -- 1: categoria o sottocategoria (ANAC)
    descrizione_it       VARCHAR(500) NOT NULL,
    descrizioni          JSON NULL,                              -- {"bg": ..., "cs": ..., ..., "sv": ...}
    valido               TINYINT(1) NOT NULL DEFAULT 1,          -- 0: non più nel vocabolario della fonte
    versione             VARCHAR(40) NULL,                       -- versione della fonte dell'ultima modifica
    aggiunto_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_il        DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    ritirato_il          DATETIME NULL,
    KEY ix_cpv_codici_padre (padre),
    KEY ix_cpv_codici_divisione (divisione, livello)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS cpv_aggiornamenti (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    fonte            VARCHAR(10) NOT NULL,                       -- seme | repository | file
    stato            VARCHAR(10) NOT NULL DEFAULT 'in_coda',     -- in_coda | in_corso | fatto | errore
    richiesto_da     VARCHAR(100) NULL,                          -- utente («Aggiorna ora», importazione); NULL = pianificato
    file_nome        VARCHAR(255) NULL,                          -- file di TED caricato
    versione         VARCHAR(40) NULL,                           -- es. «2008 (2026-05-20)»
    data_fonte       DATE NULL,                                  -- data di pubblicazione della fonte
    sha256           CHAR(64) NULL,                              -- del seme caricato (seme incluso o repository)
    lingue           VARCHAR(120) NULL,                          -- es. «bg,cs,...,sv»
    codici           INT NULL,                                   -- codici validi dopo l'aggiornamento
    aggiunti         INT NULL,
    modificati       INT NULL,
    ritirati         INT NULL,
    ripristinati     INT NULL,
    messaggio        VARCHAR(1000) NULL,
    creato_il        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    iniziato_il      DATETIME NULL,
    concluso_il      DATETIME NULL,
    KEY ix_cpv_aggiornamenti_stato (stato, creato_il)
) ENGINE=InnoDB;

-- prima stesura (19/12/2026, senza sha256): si aggiunge la colonna
DROP PROCEDURE IF EXISTS aura_0125_sha256;
DELIMITER $$
CREATE PROCEDURE aura_0125_sha256()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'cpv_aggiornamenti' AND COLUMN_NAME = 'sha256') THEN
    ALTER TABLE cpv_aggiornamenti ADD COLUMN sha256 CHAR(64) NULL AFTER data_fonte;
  END IF;
END$$
DELIMITER ;
CALL aura_0125_sha256();
DROP PROCEDURE aura_0125_sha256;

-- Verifica: le due tabelle e il numero di codici (0 prima del caricamento del seme)
SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('cpv_codici', 'cpv_aggiornamenti');
SELECT COUNT(*) AS codici_cpv FROM cpv_codici;
