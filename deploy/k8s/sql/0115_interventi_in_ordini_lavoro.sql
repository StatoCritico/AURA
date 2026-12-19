-- AURA - Gli interventi diventano ordini di lavoro (19/12/2026, progettazione/aura_contratti.md,
-- «Ordini di lavoro al posto degli interventi»). Prerequisito: 0114.
--
-- Decisione dell'utente del 19/12/2026: «gli interventi sono superati, diventano OdL per tutti»; per la
-- numerazione «solo i nuovi» (gli OdL nuovi si chiamano «<codice> OdL NN»; il codice dell'intervento resta in
-- ordini_lavoro.codice_precedente).
--
-- Per ogni intervento valido (valido_al vuoto) con un contratto, non ancora convertito (ordini_lavoro.intervento_id):
--   A. se il suo campo testo «ordine di lavoro» finisce con un numero (OdL 1, AQ03CA04-OdL02, 4.02...) e il
--      contratto ha già l'OdL con quel numero, non ancora legato a un intervento, e nessun altro intervento del
--      contratto indica lo stesso numero: l'OdL esistente si collega all'intervento (intervento_id,
--      codice_precedente, bitrix_id) e prende dall'intervento solo i dati che non ha (importo, date, sede,
--      oggetto, categoria, classificazione, RUP);
--   B. altrimenti si crea un OdL nuovo: numero = successivo libero del contratto, in ordine di data di inizio
--      (gli interventi senza data per ultimi) e di id; oggetto = titolo; data_avvio/data_fine = inizio/fine;
--      importo, sede, categoria, classificazione, RUP copiati; stato dalla fase dell'intervento (esecuzione →
--      in corso, sospensione → sospeso, collaudo/verifica/consegna/chiusura → concluso, revoca → annullato,
--      altre o vuota → emesso); nelle note il codice, la fase e il testo «ordine di lavoro» di prima.
-- Gli interventi senza contratto e quelli chiusi non si convertono (le righe di controllo li contano).
-- Nemmeno quelli dei servizi professionali (categoria I o E, anche gare e global service): decisione
-- dell'utente del 19/12/2026, 00:45: «i servizi professionali non hanno gli OdL, hanno i ruoli».
-- La tabella interventi NON si cancella né si modifica (solo il commento): resta in sola lettura per la
-- tracciabilità; AURA non la scrive più.
--
-- Ente: quello dei dati dell'ufficio tecnico (NOCOBASE_ENTE); con un solo ente nella tabella enti si prende
-- quello, con più enti eseguire prima, nella stessa sessione:  SET @aura_0115_ente = 'codice';
-- (senza interventi da convertire, ad esempio in un'installazione nuova, l'ente non serve).
-- Si può rilanciare: un intervento già convertito non si converte di nuovo (indice unico uq_odl_intervento);
-- gli interventi arrivati dopo (es. da copie notturne non ancora spente) si convertono al giro successivo.
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t aura' < deploy/k8s/sql/0115_interventi_in_ordini_lavoro.sql
SET NAMES utf8mb4;
SET @aura_0115_ente = COALESCE(@aura_0115_ente, (SELECT IF(COUNT(*) = 1, MIN(codice), NULL) FROM enti));
SET @aura_0115_collegati = NULL;
SET @aura_0115_creati = NULL;

DROP PROCEDURE IF EXISTS aura_0115;
DELIMITER $$
CREATE PROCEDURE aura_0115()
BEGIN
  DECLARE v_mancano TEXT DEFAULT NULL;
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'intervento_id') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Eseguire prima la migrazione 0114';
  END IF;

  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'interventi') THEN
    -- colonne dell'intervento che la conversione legge (schema reale controllato, non presunto)
    SELECT GROUP_CONCAT(n.nome ORDER BY n.nome SEPARATOR ', ') INTO v_mancano
      FROM (SELECT 'id' AS nome UNION ALL SELECT 'contratto_id' UNION ALL SELECT 'codice' UNION ALL SELECT 'titolo'
            UNION ALL SELECT 'categoria' UNION ALL SELECT 'stato' UNION ALL SELECT 'sede_id' UNION ALL SELECT 'classificazione_id'
            UNION ALL SELECT 'data_inizio' UNION ALL SELECT 'data_fine' UNION ALL SELECT 'importo' UNION ALL SELECT 'ordine_di_lavoro'
            UNION ALL SELECT 'rup_nome' UNION ALL SELECT 'bitrix_id' UNION ALL SELECT 'valido_al' UNION ALL SELECT 'note') n
     WHERE NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS c WHERE c.TABLE_SCHEMA = DATABASE()
                        AND c.TABLE_NAME = 'interventi' AND c.COLUMN_NAME = n.nome);
    IF v_mancano IS NOT NULL THEN
      SET @aura_0115_msg = CONCAT('Tabella interventi senza le colonne: ', v_mancano);
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = @aura_0115_msg;
    END IF;
    IF EXISTS (SELECT 1 FROM interventi WHERE valido_al IS NULL AND contratto_id IS NOT NULL)
       AND NOT EXISTS (SELECT 1 FROM enti WHERE CAST(codice AS BINARY) = CAST(@aura_0115_ente AS BINARY)) THEN
      SET @aura_0115_msg = CONCAT('Ente «', COALESCE(@aura_0115_ente, '?'), '» non trovato o più enti: SET @aura_0115_ente = ''codice'' e rilanciare');
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = @aura_0115_msg;
    END IF;

    -- A. collegamento agli OdL già presenti (tabella d'appoggio con le collazioni delle colonne d'origine)
    DROP TEMPORARY TABLE IF EXISTS aura_0115_legami;
    CREATE TEMPORARY TABLE aura_0115_legami ENGINE=InnoDB AS
      SELECT l.ordine_id, l.intervento_id
        FROM (SELECT o.id AS ordine_id, i.id AS intervento_id,
                     ROW_NUMBER() OVER (PARTITION BY o.id ORDER BY i.id) AS r
                FROM interventi i
                JOIN (SELECT contratto_id, CAST(REGEXP_SUBSTR(ordine_di_lavoro, '[0-9]+(?=[^0-9]*$)') AS UNSIGNED) AS n
                        FROM interventi
                       WHERE valido_al IS NULL AND contratto_id IS NOT NULL AND ordine_di_lavoro REGEXP '[0-9]'
                       GROUP BY contratto_id, n HAVING COUNT(*) = 1) u
                  ON u.contratto_id = i.contratto_id
                 AND u.n = CAST(REGEXP_SUBSTR(i.ordine_di_lavoro, '[0-9]+(?=[^0-9]*$)') AS UNSIGNED)
                JOIN ordini_lavoro o ON o.contratto_id = i.contratto_id AND o.numero = u.n AND o.intervento_id IS NULL
                JOIN enti e ON e.id = o.ente_id AND CAST(e.codice AS BINARY) = CAST(@aura_0115_ente AS BINARY)
               WHERE i.valido_al IS NULL
                 AND NOT EXISTS (SELECT 1 FROM contratti sp WHERE sp.id = i.contratto_id AND CAST(sp.categoria AS BINARY) IN (CAST('I' AS BINARY), CAST('E' AS BINARY)))
                 AND NOT EXISTS (SELECT 1 FROM ordini_lavoro x WHERE x.ente_id = o.ente_id AND x.intervento_id = i.id)) l
       WHERE l.r = 1;
    UPDATE ordini_lavoro o
      JOIN aura_0115_legami l ON l.ordine_id = o.id
      JOIN interventi i ON i.id = l.intervento_id
       SET o.intervento_id = i.id,
           o.codice_precedente = i.codice,
           o.bitrix_id = i.bitrix_id,
           o.oggetto = COALESCE(NULLIF(o.oggetto, ''), i.titolo),
           o.data_avvio = COALESCE(o.data_avvio, i.data_inizio),
           o.data_fine = COALESCE(o.data_fine, i.data_fine),
           o.importo = COALESCE(o.importo, i.importo),
           o.sede_id = COALESCE(o.sede_id, i.sede_id),
           o.categoria = COALESCE(o.categoria, LOWER(i.categoria)),
           o.classificazione_id = COALESCE(o.classificazione_id, i.classificazione_id),
           o.rup_nome = COALESCE(o.rup_nome, i.rup_nome),
           o.note = CONCAT_WS('\n', NULLIF(o.note, ''),
                              CONCAT('Collegato all''intervento ', COALESCE(i.codice, CONCAT('n. ', i.id)),
                                     ' (migrazione 0115, 19/12/2026)'));
    SET @aura_0115_collegati = ROW_COUNT();
    DROP TEMPORARY TABLE IF EXISTS aura_0115_legami;

    -- B. OdL nuovi per gli altri interventi con un contratto
    INSERT INTO ordini_lavoro (id, ente_id, contratto_id, contratto_uuid, numero, stato, oggetto, data_avvio, data_fine,
                               importo, sede_id, note, categoria, classificazione_id, rup_nome, codice_precedente,
                               intervento_id, bitrix_id)
    SELECT UUID(), n.ente_id, n.contratto_id, n.contratto_uuid, COALESCE(m.massimo, 0) + n.riga,
           CASE LOWER(COALESCE(n.stato, ''))
             WHEN 'esecuzione' THEN 'in corso'
             WHEN 'sospensione' THEN 'sospeso'
             WHEN 'collaudo' THEN 'concluso' WHEN 'verifica' THEN 'concluso'
             WHEN 'consegna' THEN 'concluso' WHEN 'chiusura' THEN 'concluso'
             WHEN 'revoca' THEN 'annullato'
             ELSE 'emesso' END,
           n.titolo, n.data_inizio, n.data_fine, n.importo, n.sede_id,
           CONCAT_WS('\n', NULLIF(n.note, ''),
                     CONCAT('Dall''intervento ', COALESCE(n.codice, CONCAT('n. ', n.id)),
                            IF(n.stato IS NULL OR n.stato = '', '', CONCAT(', fase «', n.stato, '»')),
                            IF(n.ordine_di_lavoro IS NULL OR n.ordine_di_lavoro = '', '', CONCAT(', ordine di lavoro «', n.ordine_di_lavoro, '»')),
                            ' (migrazione 0115, 19/12/2026)')),
           CASE WHEN LOWER(n.categoria) IN ('lavori', 'servizi', 'forniture') THEN LOWER(n.categoria) END,
           n.classificazione_id, n.rup_nome, n.codice, n.id, n.bitrix_id
      FROM (SELECT i.id, i.contratto_id, i.codice, i.titolo, i.categoria, i.stato, i.sede_id, i.classificazione_id,
                   i.data_inizio, i.data_fine, i.importo, i.ordine_di_lavoro, i.rup_nome, i.bitrix_id, i.note,
                   c.uuid AS contratto_uuid, e.id AS ente_id,
                   ROW_NUMBER() OVER (PARTITION BY i.contratto_id ORDER BY i.data_inizio IS NULL, i.data_inizio, i.id) AS riga
              FROM interventi i
              JOIN enti e ON CAST(e.codice AS BINARY) = CAST(@aura_0115_ente AS BINARY)
              LEFT JOIN contratti c ON c.id = i.contratto_id
             WHERE i.contratto_id IS NOT NULL AND i.valido_al IS NULL
               AND NOT EXISTS (SELECT 1 FROM contratti sp WHERE sp.id = i.contratto_id AND CAST(sp.categoria AS BINARY) IN (CAST('I' AS BINARY), CAST('E' AS BINARY)))
               AND NOT EXISTS (SELECT 1 FROM ordini_lavoro x WHERE x.ente_id = e.id AND x.intervento_id = i.id)) n
      LEFT JOIN (SELECT o.contratto_id, MAX(o.numero) AS massimo
                   FROM ordini_lavoro o JOIN enti e ON e.id = o.ente_id AND CAST(e.codice AS BINARY) = CAST(@aura_0115_ente AS BINARY)
                  GROUP BY o.contratto_id) m ON m.contratto_id = n.contratto_id;
    SET @aura_0115_creati = ROW_COUNT();

    -- la tabella resta, solo in lettura per AURA (commento per chi la apre con un client)
    ALTER TABLE interventi COMMENT = 'SUPERATA dal 19/12/2026: gli interventi sono ordini di lavoro (ordini_lavoro.intervento_id, migrazione 0115). Solo lettura.';
  END IF;
END$$
DELIMITER ;
CALL aura_0115();
DROP PROCEDURE aura_0115;

-- Verifica. Con la tabella interventi: «collegati» e «creati» di questa esecuzione (0 al secondo giro), i conteggi
-- e due righe OK; senza la tabella interventi (installazione nuova): una riga «nessuna tabella interventi».
DROP PROCEDURE IF EXISTS aura_0115_verifica;
DELIMITER $$
CREATE PROCEDURE aura_0115_verifica()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'interventi') THEN
    SELECT 'nessuna tabella interventi: niente da convertire' AS controllo, 'OK' AS esito;
  ELSE
    SELECT 'OdL esistenti collegati a un intervento (questa esecuzione)' AS controllo, CAST(COALESCE(@aura_0115_collegati, 0) AS CHAR) AS esito
    UNION ALL SELECT 'OdL creati dagli interventi (questa esecuzione)', CAST(COALESCE(@aura_0115_creati, 0) AS CHAR)
    UNION ALL SELECT 'interventi validi (valido_al vuoto)', CAST((SELECT COUNT(*) FROM interventi WHERE valido_al IS NULL) AS CHAR)
    UNION ALL SELECT 'interventi chiusi (non convertiti)', CAST((SELECT COUNT(*) FROM interventi WHERE valido_al IS NOT NULL) AS CHAR)
    UNION ALL SELECT 'interventi validi SENZA contratto (non convertiti)',
                     CAST((SELECT COUNT(*) FROM interventi WHERE valido_al IS NULL AND contratto_id IS NULL) AS CHAR)
    UNION ALL SELECT 'interventi di servizi professionali, categoria I o E (non convertiti: hanno i ruoli)',
                     CAST((SELECT COUNT(*) FROM interventi i WHERE i.valido_al IS NULL AND i.contratto_id IS NOT NULL
                            AND EXISTS (SELECT 1 FROM contratti sp WHERE sp.id = i.contratto_id AND CAST(sp.categoria AS BINARY) IN (CAST('I' AS BINARY), CAST('E' AS BINARY)))) AS CHAR)
    UNION ALL SELECT 'OdL con intervento (convertiti in tutto)',
                     CAST((SELECT COUNT(*) FROM ordini_lavoro WHERE intervento_id IS NOT NULL) AS CHAR)
    UNION ALL SELECT 'convertiti con un contratto che non esiste nella tabella contratti',
                     CAST((SELECT COUNT(*) FROM ordini_lavoro o WHERE o.intervento_id IS NOT NULL
                            AND NOT EXISTS (SELECT 1 FROM contratti c WHERE c.id = o.contratto_id)) AS CHAR)
    UNION ALL SELECT 'convertiti su un accordo quadro (OdL non visibili: da spostare su un CA)',
                     CAST((SELECT COUNT(*) FROM ordini_lavoro o JOIN contratti c ON c.id = o.contratto_id
                            WHERE o.intervento_id IS NOT NULL AND c.codice REGEXP '^AQ[0-9]{2}$') AS CHAR)
    UNION ALL SELECT 'ogni intervento valido con contratto (non di servizi professionali) ha il suo OdL',
                     IF((SELECT COUNT(*) FROM interventi i WHERE i.valido_al IS NULL AND i.contratto_id IS NOT NULL
                          AND NOT EXISTS (SELECT 1 FROM contratti sp WHERE sp.id = i.contratto_id AND CAST(sp.categoria AS BINARY) IN (CAST('I' AS BINARY), CAST('E' AS BINARY)))
                          AND NOT EXISTS (SELECT 1 FROM ordini_lavoro o WHERE o.intervento_id = i.id)) = 0, 'OK', 'MANCA')
    UNION ALL SELECT 'nessun numero di OdL doppio nello stesso contratto',
                     IF((SELECT COUNT(*) FROM (SELECT ente_id, contratto_id, numero FROM ordini_lavoro
                                                GROUP BY ente_id, contratto_id, numero HAVING COUNT(*) > 1) d) = 0, 'OK', 'MANCA');
  END IF;
END$$
DELIMITER ;
CALL aura_0115_verifica();
DROP PROCEDURE aura_0115_verifica;
