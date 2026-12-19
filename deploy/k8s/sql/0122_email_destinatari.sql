-- AURA - Amministrazione -> Gruppi -> «Destinatari delle e-mail» (20/12/2026, modulo RUP): per ogni tipo
-- di e-mail inviata da AURA gli utenti che la ricevono (common/destinatari_email.py). Primo tipo
-- «attivatori»: chi riceve l'avviso che un affidamento del modulo RUP e' pronto e lo attiva come
-- contratto. Finche' per un tipo non e' scelto nessuno vale il gruppo di ripiego (Amministrativi).
-- Tabella nuova: si puo' rilanciare.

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

-- set di caratteri del database come users ed enti (chiavi esterne)
CREATE TABLE IF NOT EXISTS email_destinatari (
    id          CHAR(36) PRIMARY KEY,
    ente_id     CHAR(36) NOT NULL,
    tipo        VARCHAR(40) NOT NULL,                -- attivatori, ...
    user_id     CHAR(36) NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_email_destinatari (ente_id, tipo, user_id),
    CONSTRAINT fk_email_destinatari_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_email_destinatari_utente FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SELECT COUNT(*) AS tabella_email_destinatari FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'email_destinatari';
