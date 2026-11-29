-- AURA: sottocartelle dell'archivio CONTRATTI (cartella montata, AURA_ARCHIVIO_CONTRATTI)
-- usate dalle funzioni: affidamenti_diretti, accordi_quadro, gare, catasto, energia
-- (common/percorsi.py). Senza riga vale il nome predefinito (AFFIDAMENTI_DIRETTI,
-- ACCORDI_QUADRO, GARE, CATASTO, ENERGIA). Tabella nuova: si può rilanciare.
CREATE TABLE IF NOT EXISTS percorsi (
    ente_id     CHAR(36) NOT NULL,
    chiave      VARCHAR(50) NOT NULL,
    percorso    VARCHAR(500) NOT NULL,          -- relativo alla cartella CONTRATTI, "/" tra i livelli
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (ente_id, chiave),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'percorsi';
