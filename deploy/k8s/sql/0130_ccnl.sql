-- AURA - Contratti collettivi nazionali di lavoro (CCNL) dall'Archivio del CNEL e assistenza nella scelta
-- del CCNL degli affidamenti (20/12/2026, common/ccnl/, deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md).
--
-- Tabelle nuove, comuni a tutti gli enti (l'archivio nazionale è unico, art. 17 l. 936/1986):
--   ccnl_contratti      un CCNL per riga con il codice alfanumerico unico del CNEL (art. 16-quater d.l.
--                       76/2020, lo stesso del flusso UniEmens dell'INPS): titolo, macrosettore (lettera
--                       iniziale del codice), sottosezione dell'archivio, tipo, stato (vigente | confluito |
--                       cessato), «di settore» (CCNL di settore vigenti o ultrattivi), firmatari, firme delle
--                       confederazioni (JSON), `principale` (firmato da CGIL, CISL e UIL: indicatore della
--                       rappresentatività comparativa, art. 11 d.lgs. 36/2023), inizio e scadenza, datori di
--                       lavoro e dipendenti (INPS), divisioni ATECO 2025 del campo di applicazione; `valido` =
--                       0 per i codici tolti dall'archivio (mai cancellati: possono essere già usati)
--   ccnl_ateco          collegamento CCNL - attività ATECO 2025 dell'elaborazione del CNEL per le stazioni
--                       appaltanti (all. I.01 art. 2 d.lgs. 36/2023): divisione (2 cifre) e sottocategoria
--                       (es. 43.21.01) con la descrizione
--   ccnl_aggiornamenti  storico e coda degli aggiornamenti: scaricamento dal CNEL (worker, mensile o
--                       «Aggiorna ora») e file caricati dall'amministratore; conteggi di aggiunti, modificati,
--                       ritirati
-- I CCNL si caricano dopo la migrazione (il worker li scarica dal CNEL; finché la tabella è vuota
-- l'assistenza usa il seme minimo incluso in AURA). Set di caratteri e collazione del database (come
-- 0113 e 0125): i confronti con altre tabelle si fanno nel codice, nessuna chiave esterna. Si può rilanciare.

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

CREATE TABLE IF NOT EXISTS ccnl_contratti (
    codice               VARCHAR(8) NOT NULL PRIMARY KEY,        -- codice alfanumerico unico CNEL (es. F012)
    titolo               VARCHAR(500) NOT NULL,
    macrosettore         CHAR(1) NOT NULL,                       -- lettera iniziale del codice (F edilizia...)
    sottosezione         VARCHAR(80) NULL,                       -- sottosezione dell'archivio CNEL
    tipo                 VARCHAR(40) NULL,                       -- dipendenti | accordo economico collettivo | parasubordinati
    stato                VARCHAR(20) NOT NULL DEFAULT 'vigente', -- vigente | confluito | cessato
    di_settore           TINYINT(1) NOT NULL DEFAULT 0,          -- CCNL di settore vigente o ultrattivo
    dirigenti            TINYINT(1) NOT NULL DEFAULT 0,          -- CCNL dei soli dirigenti
    firmatari_datoriali  TEXT NULL,
    firmatari_sindacali  TEXT NULL,
    firmatari_altri      TEXT NULL,                              -- tavolo separato o adesione
    confederazioni       JSON NULL,                              -- {"cgil_cisl_uil": true, "confindustria": false, ...}
    principale           TINYINT(1) NOT NULL DEFAULT 0,          -- firmato da CGIL, CISL e UIL
    inizio               DATE NULL,                              -- inizio della storia del CCNL
    scadenza             DATE NULL,                              -- scadenza contrattuale (dopo: ultrattivo)
    datori               INT NULL,                               -- datori di lavoro che lo applicano (INPS)
    dipendenti           INT NULL,                               -- dipendenti a cui si applica (INPS)
    anno_dati            SMALLINT NULL,                          -- anno dei dati INPS
    divisioni_ateco      VARCHAR(400) NULL,                      -- divisioni ATECO 2025, es. «41,42,43»
    valido               TINYINT(1) NOT NULL DEFAULT 1,          -- 0: non più nell'archivio della fonte
    versione             VARCHAR(40) NULL,                       -- versione della fonte dell'ultima modifica
    aggiunto_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modificato_il        DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    ritirato_il          DATETIME NULL,
    KEY ix_ccnl_contratti_macrosettore (macrosettore, stato),
    KEY ix_ccnl_contratti_settore (di_settore, stato)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ccnl_ateco (
    ccnl         VARCHAR(8) NOT NULL,                             -- codice CNEL
    ateco        VARCHAR(10) NOT NULL,                            -- divisione «43» o sottocategoria «43.21.01»
    livello      TINYINT NOT NULL,                                -- 2 divisione, 6 sottocategoria
    descrizione  VARCHAR(500) NULL,
    PRIMARY KEY (ccnl, ateco),
    KEY ix_ccnl_ateco_ateco (ateco)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ccnl_aggiornamenti (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    fonte            VARCHAR(10) NOT NULL,                       -- cnel (scaricamento) | file (caricato)
    stato            VARCHAR(10) NOT NULL DEFAULT 'in_coda',     -- in_coda | in_corso | fatto | errore
    richiesto_da     VARCHAR(100) NULL,                          -- utente («Aggiorna ora», caricamento); NULL = pianificato
    file_nome        VARCHAR(255) NULL,                          -- file caricati (nomi separati da virgola)
    versione         VARCHAR(40) NULL,                           -- es. «CNEL 2026-11-30»
    data_fonte       DATE NULL,                                  -- «aggiornamento al» dei file del CNEL
    contratti        INT NULL,                                   -- CCNL validi dopo l'aggiornamento
    aggiunti         INT NULL,
    modificati       INT NULL,
    ritirati         INT NULL,
    ripristinati     INT NULL,
    collegamenti     INT NULL,                                   -- righe di ccnl_ateco
    messaggio        VARCHAR(1000) NULL,
    creato_il        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    iniziato_il      DATETIME NULL,
    concluso_il      DATETIME NULL,
    KEY ix_ccnl_aggiornamenti_stato (stato, creato_il)
) ENGINE=InnoDB;

-- Verifica: le tre tabelle e il numero di CCNL (0 prima del primo scaricamento)
SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('ccnl_contratti', 'ccnl_ateco', 'ccnl_aggiornamenti');
SELECT COUNT(*) AS ccnl FROM ccnl_contratti;
