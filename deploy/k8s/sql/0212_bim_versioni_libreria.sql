-- AURA - BIM -> Configurazione -> Aggiornamenti (24/12/2026): versioni della libreria aperta di That Open usata dal
-- servizio `bim`. Il worker le confronta ogni notte con il registro npm; il lunedi' dalle 7 avvisa gli amministratori
-- per e-mail SOLO se c'e' una versione piu' nuova di quella installata (common/bim/aggiornamenti.py).
--   bim_versioni_libreria    una riga per pacchetto: versione installata, disponibile, note di rilascio, compatibilita'
--   bim_controllo_versioni   una riga sola (id = 1): ultimo controllo, errore, settimana dell'ultimo avviso (cosi' dopo un
--                            riavvio del worker l'e-mail non si ripete)
-- Valgono per l'installazione, non per il singolo ente: il servizio e' uno. Tabelle nuove: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS bim_versioni_libreria (
    pacchetto       VARCHAR(100) PRIMARY KEY,            -- nome npm, es. @thatopen/fragments
    installata      VARCHAR(40) NULL,                    -- dal servizio bim (GET /versione); NULL = mai letta
    disponibile     VARCHAR(40) NULL,                    -- ultima stabile nel registro npm
    pubblicata_il   DATETIME NULL,                       -- data di pubblicazione della disponibile
    note            VARCHAR(300) NULL,                   -- indirizzo delle note di rilascio
    compatibilita   JSON NULL,                           -- {"incompatibile": ["..."], "insieme": ["pacchetto", ...]}
    controllata_il  DATETIME NULL,
    avvisata        VARCHAR(40) NULL,                    -- ultima versione gia' segnalata per e-mail
    avvisata_il     DATETIME NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS bim_controllo_versioni (
    id              TINYINT UNSIGNED PRIMARY KEY,        -- sempre 1
    controllato_il  DATETIME NULL,                       -- ultimo tentativo
    riuscito_il     DATETIME NULL,                       -- ultimo controllo completo (servizio e registro)
    errore          TEXT NULL,                           -- perche' l'ultimo controllo non e' completo; NULL = riuscito
    settimana       DATE NULL                            -- lunedi' dell'ultima settimana gia' valutata per l'avviso
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO bim_controllo_versioni (id) VALUES (1);

-- Controlli finali: tutte «OK»
SELECT 'bim_versioni_libreria' AS controllo, IF(COUNT(*) = 9, 'OK', 'MANCA') AS esito FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_versioni_libreria'
UNION ALL
SELECT 'bim_controllo_versioni', IF(COUNT(*) = 1, 'OK', 'MANCA') FROM bim_controllo_versioni WHERE id = 1;
