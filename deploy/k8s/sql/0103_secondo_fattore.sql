-- AURA - S1 «Secondo fattore TOTP per gli amministratori» (ramo mikeoss/accesso, 11/12/2026,
-- progettazione/mikeoss_accesso.md; idea presa da MikeOSS, backend/src/modules/user/user.mfa.ts).
--
-- Decisione dell'utente (11/12/2026): il secondo fattore (app di autenticazione, codici a 6
-- cifre TOTP) è OBBLIGATORIO per gli utenti amministratori (ruolo ADMIN, gruppo Admin di AURA);
-- per tutti gli altri l'accesso resta con utente e password (o Keycloak).
--   user_id             utente (uno solo per utente; si cancella con l'utente)
--   segreto_cifrato     segreto TOTP cifrato con CHIAVE_CIFRATURA (common/cifratura.py)
--   attivato_il         data di attivazione; NULL = attivazione iniziata e non ancora confermata
--   ultimo_passo        passo di 30 s dell'ultimo codice accettato (lo stesso codice non vale due volte)
--   codici_recupero     impronte SHA-256 dei codici di recupero non ancora usati (monouso, 10)
--   codici_generati_il  quando sono stati generati i codici di recupero
--   ultimo_uso          ultimo accesso con il secondo fattore
-- Azzerare il secondo fattore di un utente = cancellarne la riga (Amministrazione → Utenti,
-- oppure `python deploy/enti.py azzera-secondo-fattore CODICE UTENTE`).
-- Tabella nuova, collazione uguale a quella di `enti` (letta dal catalogo: MySQL 8 e MariaDB):
-- si può rilanciare. La tabella `users` non cambia.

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

SET @aura_sql := CONCAT('CREATE TABLE IF NOT EXISTS secondo_fattore (
    user_id             CHAR(36) PRIMARY KEY,
    segreto_cifrato     TEXT NOT NULL,
    attivato_il         DATETIME NULL,
    ultimo_passo        BIGINT NULL,
    codici_recupero     JSON NULL,
    codici_generati_il  DATETIME NULL,
    ultimo_uso          DATETIME NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_secondo_fattore_utente FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=', @aura_charset, ' COLLATE=', @aura_collazione);
PREPARE aura_crea FROM @aura_sql;
EXECUTE aura_crea;
DEALLOCATE PREPARE aura_crea;

-- Verifica: la tabella, la sua collazione e quella di `enti`
SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('enti', 'users', 'secondo_fattore');
