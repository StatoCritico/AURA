-- AURA: permessi predefiniti dei gruppi (richiesta dell'utente dell'1/12/2026, common/gruppi.py
-- PREDEFINITI_VOCI): per tutti i gruppi diversi da Admin la voce Strumenti con tutte le sue schede
-- è «Usa» (Visitatori compreso), le voci Archivi e Amministrazione con tutte le loro schede sono
-- «Inattivo»; Admin resta tutto «Usa». I gruppi nuovi nascono già così (API).
--
-- Si applica UNA SOLA VOLTA: l'applicazione si registra in aura_migrazioni_una_volta e, se il
-- file viene rieseguito, l'aggiornamento non si ripete, così le scelte fatte dopo
-- dall'amministratore in Amministrazione -> Gruppi restano. Rieseguibile senza effetti.

CREATE TABLE IF NOT EXISTS aura_migrazioni_una_volta (
    nome          VARCHAR(100) PRIMARY KEY,
    applicata_il  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @gia := (SELECT COUNT(*) FROM aura_migrazioni_una_volta WHERE nome = '0081_gruppi_permessi_predefiniti');

UPDATE gruppo_voci gv JOIN gruppi g ON g.id = gv.gruppo_id
SET gv.permesso = 'usa'
WHERE @gia = 0 AND g.codice <> 'ADMIN' AND gv.voce LIKE 'strumenti.%';

UPDATE gruppo_voci gv JOIN gruppi g ON g.id = gv.gruppo_id
SET gv.permesso = 'inattivo'
WHERE @gia = 0 AND g.codice <> 'ADMIN' AND (gv.voce LIKE 'archivi.%' OR gv.voce LIKE 'amministrazione.%');

INSERT IGNORE INTO aura_migrazioni_una_volta (nome) VALUES ('0081_gruppi_permessi_predefiniti');

-- Verifica: permessi di Strumenti, Archivi e Amministrazione per gruppo
SELECT g.codice, SUBSTRING_INDEX(gv.voce, '.', 1) AS voce, GROUP_CONCAT(DISTINCT gv.permesso) AS permessi
FROM gruppi g JOIN gruppo_voci gv ON gv.gruppo_id = g.id
WHERE SUBSTRING_INDEX(gv.voce, '.', 1) IN ('strumenti', 'archivi', 'amministrazione')
GROUP BY g.codice, SUBSTRING_INDEX(gv.voce, '.', 1) ORDER BY g.codice, voce;
