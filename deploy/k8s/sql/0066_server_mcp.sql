-- AURA - Archivi > Server MCP (29/11/2026): server Model Context Protocol da configurare e
-- provare (common/mcp_client.py), comuni a tutta l'installazione. La chiave API e' cifrata con
-- CHIAVE_CIFRATURA. Tabella nuova e voci predefinite con INSERT IGNORE: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS server_mcp (
    id                CHAR(36) PRIMARY KEY,
    codice            VARCHAR(40) NOT NULL,
    nome              VARCHAR(200) NOT NULL,
    descrizione       TEXT,
    url               VARCHAR(500),
    url_alternativo   VARCHAR(500),
    intestazione      VARCHAR(60),
    segreto_cifrato   TEXT,
    attivo            BOOLEAN NOT NULL DEFAULT FALSE,
    predefinito       BOOLEAN NOT NULL DEFAULT FALSE,
    sorgente          VARCHAR(300),
    licenza           VARCHAR(60),
    note              TEXT,
    ultima_prova      TIMESTAMP NULL,
    ultimo_esito      VARCHAR(20),
    ultimo_messaggio  TEXT,
    strumenti         JSON,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_server_mcp_codice (codice)
) ENGINE=InnoDB;

INSERT IGNORE INTO server_mcp (id, codice, nome, descrizione, url, url_alternativo, intestazione, predefinito,
                               sorgente, licenza, note) VALUES
(UUID(), 'normattiva-aura', 'Normattiva (server di AURA)',
 'Norme vigenti dalle API OpenData di Normattiva, con lo stesso client della libreria normativa di AURA.',
 'http://mcp-normattiva:8010/mcp', NULL, NULL, TRUE,
 'https://github.com/StatoCritico/AURA/tree/v1/mcp-normattiva', 'AGPL-3.0-or-later',
 'Contenitore mcp-normattiva (docker compose --profile mcp).'),
(UUID(), 'normattiva', 'Normattiva (normattiva-mcp)',
 'Ricerca atti, lettura di articoli e atti interi, atti modificati di recente (API OpenData di Normattiva, nessuna chiave).',
 'http://mcp-normattiva-adellorto:8000/mcp', 'https://normattiva-mcp.adellorto.com/api/mcp', NULL, TRUE,
 'https://github.com/adellorto/normattiva-mcp', 'MIT',
 'Versione 0.1.4 (quella supportata dall''autore) nel contenitore mcp-normattiva-adellorto (profilo mcp). In alternativa il servizio pubblico dell''autore.'),
(UUID(), 'zornade', 'Dati catastali e territoriali (Zornade)',
 'Geocodifica (ANNCSU), particelle catastali per comune/foglio/punto, rischi, valori immobiliari, elenchi amministrativi.',
 'https://mcp.zornade.com/mcp', NULL, 'x-api-key', TRUE,
 'https://github.com/zornade/zornade-mcp', 'MIT',
 'Servizio di Zornade: serve una chiave API (zrn_..., gratuita su app.zornade.com/api, 10.000 richieste/ora). Escono verso Zornade solo indirizzi, coordinate e riferimenti catastali.'),
(UUID(), 'anac', 'Contratti pubblici (ANAC)',
 'Banca dati nazionale dei contratti pubblici (BDNCP, open data CC-BY 4.0): ricerca contratti, dettaglio CIG, analisi di mercato (art. 14 D.Lgs. 36/2023), profilo delle stazioni appaltanti.',
 NULL, NULL, NULL, TRUE,
 'https://github.com/SimonBerg255/anac-mcp', 'non dichiarata',
 'Il repository non ha una licenza: finché l''autore non la pubblica non lo includiamo nell''installazione. Indicare l''indirizzo di un''istanza esistente.');
