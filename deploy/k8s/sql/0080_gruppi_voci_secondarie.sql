-- AURA: permessi dei gruppi per voce secondaria (scheda della barra orizzontale), richiesta
-- dell'utente del 01/12/2026 per Amministrazione -> Gruppi (common/gruppi.py, VOCI_MENU).
-- Prima la matrice aveva una riga per voce del menu verticale del 29/11 (home, patrimonio, ...,
-- assistente, anticorruzione, performance, feedback); ora ha una riga per scheda (chiave
-- 'patrimonio.sedi') e per le voci senza schede (home, manutenzione, energia). Ogni scheda nasce
-- con il permesso della vecchia voce che la conteneva o che è diventata lei (assistente ->
-- atti.assistente, trasparenza -> trasparenza.verifiche_anac, anticorruzione e performance ->
-- trasparenza.*, feedback -> strumenti.feedback, strumenti -> strumenti.da_pdf); Admin ha tutto
-- 'usa'. Poi le righe delle vecchie voci si tolgono. L'API fa lo stesso da sola per le righe che
-- mancano (assicura_gruppi), anche per le schede aggiunte in seguito. Rieseguibile.

-- colonna abbastanza larga per le chiavi composte (già VARCHAR(50) dalla 0020)
SET @stretta := (SELECT COUNT(*) > 0 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'gruppo_voci' AND COLUMN_NAME = 'voce'
                   AND CHARACTER_MAXIMUM_LENGTH < 50);
SET @sql := IF(@stretta, 'ALTER TABLE gruppo_voci MODIFY voce VARCHAR(50) NOT NULL', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

INSERT IGNORE INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, v.voce, IF(g.codice = 'ADMIN', 'usa', COALESCE(x.permesso, 'mostra'))
FROM gruppi g
CROSS JOIN (
    SELECT 'home' AS voce, 'home' AS precedente
    UNION ALL SELECT 'patrimonio.mappa', 'patrimonio'
    UNION ALL SELECT 'patrimonio.ambiti', 'patrimonio'
    UNION ALL SELECT 'patrimonio.comuni', 'patrimonio'
    UNION ALL SELECT 'patrimonio.sedi', 'patrimonio'
    UNION ALL SELECT 'patrimonio.padiglioni', 'patrimonio'
    UNION ALL SELECT 'patrimonio.catasto', 'patrimonio'
    UNION ALL SELECT 'patrimonio.visure', 'patrimonio'
    UNION ALL SELECT 'patrimonio.rendicontazioni', 'patrimonio'
    UNION ALL SELECT 'contratti.tipi', 'contratti'
    UNION ALL SELECT 'contratti.codici', 'contratti'
    UNION ALL SELECT 'contratti.tipi_ruolo', 'contratti'
    UNION ALL SELECT 'contratti.classificazioni', 'contratti'
    UNION ALL SELECT 'contratti.categorie', 'contratti'
    UNION ALL SELECT 'contratti.contratti', 'contratti'
    UNION ALL SELECT 'contratti.operatori', 'contratti'
    UNION ALL SELECT 'atti.miei_atti', 'atti'
    UNION ALL SELECT 'atti.fasi', 'atti'
    UNION ALL SELECT 'atti.libreria', 'atti'
    UNION ALL SELECT 'atti.controllo', 'atti'
    UNION ALL SELECT 'atti.modelli', 'atti'
    UNION ALL SELECT 'atti.assistente', 'assistente'
    UNION ALL SELECT 'manutenzione', 'manutenzione'
    UNION ALL SELECT 'energia', 'energia'
    UNION ALL SELECT 'archivi.pacchetti', 'archivi'
    UNION ALL SELECT 'archivi.censimento_mef', 'archivi'
    UNION ALL SELECT 'archivi.popola', 'archivi'
    UNION ALL SELECT 'archivi.aggiornamenti', 'archivi'
    UNION ALL SELECT 'archivi.monitor_convenzioni', 'archivi'
    UNION ALL SELECT 'archivi.server_mcp', 'archivi'
    UNION ALL SELECT 'archivi.percorsi', 'archivi'
    UNION ALL SELECT 'trasparenza.verifiche_anac', 'trasparenza'
    UNION ALL SELECT 'trasparenza.anticorruzione', 'anticorruzione'
    UNION ALL SELECT 'trasparenza.performance', 'performance'
    UNION ALL SELECT 'strumenti.da_pdf', 'strumenti'
    UNION ALL SELECT 'strumenti.feedback', 'feedback'
    UNION ALL SELECT 'amministrazione.profilo', 'amministrazione'
    UNION ALL SELECT 'amministrazione.accesso', 'amministrazione'
    UNION ALL SELECT 'amministrazione.strutture', 'amministrazione'
    UNION ALL SELECT 'amministrazione.gruppi', 'amministrazione'
    UNION ALL SELECT 'amministrazione.utenti', 'amministrazione'
    UNION ALL SELECT 'amministrazione.percorsi', 'amministrazione'
    UNION ALL SELECT 'amministrazione.rag', 'amministrazione'
    UNION ALL SELECT 'amministrazione.posta', 'amministrazione'
    UNION ALL SELECT 'amministrazione.dati_atti', 'amministrazione'
    UNION ALL SELECT 'amministrazione.pacchetti', 'amministrazione'
) v
LEFT JOIN gruppo_voci x ON x.gruppo_id = g.id AND x.voce = v.precedente
WHERE NOT EXISTS (SELECT 1 FROM gruppo_voci y WHERE y.gruppo_id = g.id AND y.voce = v.voce);

-- Admin: sempre tutto 'usa'
UPDATE gruppo_voci gv JOIN gruppi g ON g.id = gv.gruppo_id SET gv.permesso = 'usa'
WHERE g.codice = 'ADMIN' AND gv.permesso <> 'usa';

-- le righe delle voci che non esistono più (vecchie voci principali con schede)
DELETE FROM gruppo_voci WHERE voce NOT IN ('home', 'patrimonio.mappa', 'patrimonio.ambiti', 'patrimonio.comuni', 'patrimonio.sedi', 'patrimonio.padiglioni', 'patrimonio.catasto', 'patrimonio.visure', 'patrimonio.rendicontazioni', 'contratti.tipi', 'contratti.codici', 'contratti.tipi_ruolo', 'contratti.classificazioni', 'contratti.categorie', 'contratti.contratti', 'contratti.operatori', 'atti.miei_atti', 'atti.fasi', 'atti.libreria', 'atti.controllo', 'atti.modelli', 'atti.assistente', 'manutenzione', 'energia', 'archivi.pacchetti', 'archivi.censimento_mef', 'archivi.popola', 'archivi.aggiornamenti', 'archivi.monitor_convenzioni', 'archivi.server_mcp', 'archivi.percorsi', 'trasparenza.verifiche_anac', 'trasparenza.anticorruzione', 'trasparenza.performance', 'strumenti.da_pdf', 'strumenti.feedback', 'amministrazione.profilo', 'amministrazione.accesso', 'amministrazione.strutture', 'amministrazione.gruppi', 'amministrazione.utenti', 'amministrazione.percorsi', 'amministrazione.rag', 'amministrazione.posta', 'amministrazione.dati_atti', 'amministrazione.pacchetti');

-- Verifica: 46 righe per gruppo
SELECT g.codice, COUNT(gv.voce) AS voci FROM gruppi g LEFT JOIN gruppo_voci gv ON gv.gruppo_id = g.id GROUP BY g.id, g.codice;
