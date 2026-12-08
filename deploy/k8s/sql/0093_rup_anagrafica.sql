-- AURA - Anagrafica dei RUP per gli atti (08/12/2026, progettazione/aura_rup.md).
-- Importazione da Word (Contratti -> RUP -> «Importa o aggiorna RUP»): per ogni RUP della tabella
-- `rup` dell'archivio, i dati che quella tabella non ha. La tabella `rup` NON si altera (regola
-- del 29/11: AURA non cambia la struttura delle tabelle dei dati dell'ufficio tecnico): qui,
-- collegati per rup.id, nome e cognome separati, forma del testo (maschile/femminile, come
-- scritta nel documento), luogo e data di nascita, codice fiscale, unita' operativa, origine.
-- Codice fiscale e data di nascita sono CIFRATI con CHIAVE_CIFRATURA (common/cifratura.py);
-- l'impronta HMAC-SHA256 del codice fiscale serve a riconoscere un RUP gia' presente.
-- rup_impostazioni: modello dell'e-mail e regole per nomi e cognomi multipli, per ente.
-- Tabelle nuove: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS rup_anagrafica (
    id                       CHAR(36) PRIMARY KEY,
    ente_id                  CHAR(36) NOT NULL,
    rup_id                   BIGINT UNSIGNED NOT NULL,     -- rup.id della tabella dell'archivio
    email                    VARCHAR(255),                 -- copia di rup.email alla scrittura
    nome                     VARCHAR(100),
    cognome                  VARCHAR(150),
    titolo                   VARCHAR(30),
    forma                    VARCHAR(10),                  -- maschile / femminile (dal documento)
    luogo_nascita            VARCHAR(150),
    data_nascita_cifrata     TEXT,                         -- data ISO cifrata
    data_nascita_formato     VARCHAR(20),                  -- gg/mm/aaaa, g mese aaaa...
    codice_fiscale_cifrato   TEXT,
    codice_fiscale_impronta  CHAR(64),                     -- HMAC-SHA256 con CHIAVE_CIFRATURA
    unita_operativa          VARCHAR(255),
    articolo_uo              VARCHAR(10),                  -- «l’», «la »... come nel documento
    testo_seguente           VARCHAR(500),                 -- testo dopo «individuato quale»
    fonte_import             VARCHAR(255),                 -- nome del file Word
    importato_il             DATETIME NULL,
    created_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_rup_anagrafica_rup (ente_id, rup_id),
    KEY ix_rup_anagrafica_cf (ente_id, codice_fiscale_impronta),
    KEY ix_rup_anagrafica_email (ente_id, email),
    CONSTRAINT fk_rup_anagrafica_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS rup_impostazioni (
    ente_id            CHAR(36) PRIMARY KEY,
    impostazioni_json  JSON,
    updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_rup_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;
