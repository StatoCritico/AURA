-- AURA: gruppi di utenti e permessi sulle voci del menu principale (common/gruppi.py).
-- Ogni utente fa parte di un solo gruppo (users.gruppo_id); dal gruppo derivano i ruoli
-- interni di atti-pa (users.ruoli, ricopiati) e il permesso di ogni voce del menu:
-- 'usa' (la usa), 'mostra' (la vede in consultazione), 'inattivo' (non compare).
-- Gruppi predefiniti: Admin, Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori.
-- Per gli enti creati dopo, gruppi e matrice si creano da soli al primo uso (API).
-- Gli utenti esistenti vanno in Admin (se hanno il ruolo ADMIN) o in Visitatori, con i ruoli
-- del gruppo. Rieseguibile.

CREATE TABLE IF NOT EXISTS gruppi (
    id           CHAR(36) PRIMARY KEY,
    ente_id      CHAR(36) NOT NULL,
    codice       VARCHAR(50) NOT NULL,          -- ADMIN, AMMINISTRATIVI, RUP, TECNICI, ENERGIA, PROVVEDITORE, VISITATORI
    nome         VARCHAR(100) NOT NULL,
    ordine       INT NOT NULL DEFAULT 0,
    ruoli        JSON NOT NULL,                 -- ruoli interni (REDATTORE, CONTROLLORE, ..., ADMIN)
    predefinito  BOOLEAN NOT NULL DEFAULT FALSE, -- i predefiniti non si eliminano
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_gruppo_ente (ente_id, codice),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS gruppo_voci (
    gruppo_id  CHAR(36) NOT NULL,
    voce       VARCHAR(50) NOT NULL,            -- home, patrimonio, contratti, atti, ... amministrazione
    permesso   VARCHAR(10) NOT NULL DEFAULT 'mostra',  -- usa, mostra, inattivo
    PRIMARY KEY (gruppo_id, voce),
    FOREIGN KEY (gruppo_id) REFERENCES gruppi(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- users.gruppo_id
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'gruppo_id');
SET @sql := IF(@manca, 'ALTER TABLE users ADD COLUMN gruppo_id CHAR(36) NULL AFTER ruoli, ADD CONSTRAINT fk_users_gruppo FOREIGN KEY (gruppo_id) REFERENCES gruppi(id) ON DELETE SET NULL', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- enti.oidc_json: accesso con Keycloak configurato dall'amministratore dell'ente
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'oidc_json');
SET @sql := IF(@manca, 'ALTER TABLE enti ADD COLUMN oidc_json JSON NULL AFTER ldap_json', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- gruppi predefiniti degli enti esistenti
INSERT INTO gruppi (id, ente_id, codice, nome, ordine, ruoli, predefinito)
SELECT UUID(), e.id, p.codice, p.nome, p.ordine, p.ruoli, TRUE
FROM enti e
CROSS JOIN (
    SELECT 'ADMIN' AS codice, 'Admin' AS nome, 1 AS ordine,
           JSON_ARRAY('REDATTORE','CONTROLLORE','GESTORE_MODELLI','TRASPARENZA','ANTICORRUZIONE_REFERENTE',
                      'ANTICORRUZIONE_RPCT','PERFORMANCE_RESPONSABILE','PERFORMANCE_APPROVATORE',
                      'PERFORMANCE_AMMINISTRATORE','ANALISI_RICERCHE','ADMIN') AS ruoli
    UNION ALL SELECT 'AMMINISTRATIVI', 'Amministrativi', 2,
           JSON_ARRAY('REDATTORE','TRASPARENZA','ANTICORRUZIONE_REFERENTE','PERFORMANCE_RESPONSABILE')
    UNION ALL SELECT 'RUP', 'RUP', 3, JSON_ARRAY('REDATTORE','CONTROLLORE','ANTICORRUZIONE_REFERENTE')
    UNION ALL SELECT 'TECNICI', 'Tecnici', 4, JSON_ARRAY('REDATTORE')
    UNION ALL SELECT 'ENERGIA', 'Energia', 5, JSON_ARRAY('REDATTORE')
    UNION ALL SELECT 'PROVVEDITORE', 'Provveditore', 6, JSON_ARRAY('REDATTORE','CONTROLLORE','GESTORE_MODELLI')
    UNION ALL SELECT 'VISITATORI', 'Visitatori', 7, JSON_ARRAY()
) p
WHERE NOT EXISTS (SELECT 1 FROM gruppi g WHERE g.ente_id = e.id AND g.codice = p.codice);

-- matrice dei permessi: Admin tutto 'usa', gli altri 'mostra' (Visitatori resta così)
INSERT INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, v.voce, IF(g.codice = 'ADMIN', 'usa', 'mostra')
FROM gruppi g
CROSS JOIN (
    SELECT 'home' AS voce UNION ALL SELECT 'patrimonio' UNION ALL SELECT 'contratti' UNION ALL SELECT 'atti'
    UNION ALL SELECT 'assistente' UNION ALL SELECT 'manutenzione' UNION ALL SELECT 'energia'
    UNION ALL SELECT 'archivi' UNION ALL SELECT 'trasparenza' UNION ALL SELECT 'anticorruzione'
    UNION ALL SELECT 'performance' UNION ALL SELECT 'feedback' UNION ALL SELECT 'strumenti'
    UNION ALL SELECT 'amministrazione'
) v
WHERE NOT EXISTS (SELECT 1 FROM gruppo_voci x WHERE x.gruppo_id = g.id AND x.voce = v.voce);

-- utenti esistenti senza gruppo: Admin (ruolo ADMIN) o Visitatori, con i ruoli del gruppo
UPDATE users u
JOIN gruppi g ON g.ente_id = u.ente_id
             AND g.codice = IF(JSON_CONTAINS(u.ruoli, '"ADMIN"'), 'ADMIN', 'VISITATORI')
SET u.gruppo_id = g.id, u.ruoli = g.ruoli
WHERE u.gruppo_id IS NULL;

-- Verifica: 7 gruppi per ente
SELECT e.codice, COUNT(g.id) AS gruppi FROM enti e LEFT JOIN gruppi g ON g.ente_id = e.id GROUP BY e.codice;
