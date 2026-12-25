-- AURA – Manutenzione (23/12/2026, migrazione 0163): impianti di combustione ed emissioni, scarichi e fosse, pozzi
-- (common/manutenzione/emissioni.py e scarichi.py). Richiede la 0160. Tabelle nuove, si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS mt_emissioni_impianti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  codice_impianto VARCHAR(30) NULL COMMENT 'Codice dell''impianto nel gestionale tecnico dell''ente (non si censisce due volte)',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  ubicazione VARCHAR(150) NULL COMMENT 'Piano, locale tecnico',
  stato VARCHAR(20) NOT NULL DEFAULT 'in esercizio' COMMENT 'Stato',
  sigla VARCHAR(30) NULL COMMENT 'Sigla nell''autorizzazione (es. E1)',
  tipo VARCHAR(30) NOT NULL COMMENT 'Tipo',
  combustibile VARCHAR(30) NULL COMMENT 'Combustibile',
  potenza_mw NUMERIC(8, 3) NULL COMMENT 'Al focolare, in MW (1.200 kW = 1,2), non la potenza elettrica: art. 268 c. 1 hh D.Lgs. 152/2006',
  potenza_aggregata_mw NUMERIC(8, 3) NULL COMMENT 'Solo se l''autorizzazione o l''ente considera più impianti come uno solo (art. 273-bis c. 8, art. 270): non se ciascuno è sotto 1 MW e non hanno un camino comune (c. 10 q-bis)',
  uso VARCHAR(30) NOT NULL DEFAULT 'altro uso' COMMENT 'Impianto termico civile: solo riscaldamento, climatizzazione e acqua sanitaria (art. 283); vapore per sterilizzazione o cucine e cogenerazione: altro uso',
  servizio VARCHAR(20) NOT NULL DEFAULT 'ordinario' COMMENT 'Riserva: funziona solo al posto di un altro spento. Emergenza: gruppi di soccorso',
  data_esercizio DATE NULL COMMENT 'Prima del 20/12/2018: impianto esistente (art. 268 c. 1 gg-bis)',
  autorizzazione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativa: il titolo che comprende l''impianto',
  frequenza_analisi_mesi SMALLINT NULL COMMENT 'Come scritto nell''autorizzazione; vuoto se non prevista',
  esenzione_500 VARCHAR(15) NULL COMMENT 'Per i gruppi di riserva o emergenza da 1 MW: AURA lo chiede finché non si sa',
  esenzione_ore_dal DATE NULL COMMENT 'Data dell''autorizzazione che riconosce l''esenzione (art. 273-bis c. 15 e 16): da qui le comunicazioni delle ore entro l''1 marzo. Non è automatica per gli impianti di emergenza',
  adeguamento VARCHAR(30) NOT NULL DEFAULT 'da valutare' COMMENT 'Domanda o comunicazione dell''art. 273-bis c. 6-7, o atto per il registro dell''art. 284',
  classificazione VARCHAR(60) NULL COMMENT 'Classificazione',
  esistente VARCHAR(20) NULL COMMENT 'Esistente o nuovo',
  termine_domanda DATE NULL COMMENT 'Due anni prima dei nuovi limiti (art. 273-bis c. 6); 31/10/2028 per i medi impianti termici civili esistenti',
  termine_limiti DATE NULL COMMENT '1/1/2025, 1/1/2030 fino a 5 MW (art. 273-bis c. 5); 1/1/2029 per i termici civili (art. 286 c. 1-bis)',
  ultima_analisi DATE NULL COMMENT 'Dai controlli registrati',
  prossima_analisi DATE NULL COMMENT 'Prossima analisi',
  prossima_comunicazione DATE NULL COMMENT 'Comunicare le ore entro',
  prossima_scadenza DATE NULL COMMENT 'Prossima scadenza',
  prossimo_adempimento VARCHAR(120) NULL COMMENT 'Che cosa scade',
  da_completare VARCHAR(255) NULL COMMENT 'Da completare',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_emissioni_impianti_sede_id (sede_id),
  CONSTRAINT fk_mt_emissioni_impianti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_emissioni_impianti_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_emissioni_impianti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_emissioni_impianti_autorizzazione_id (autorizzazione_id),
  CONSTRAINT fk_mt_emissioni_impianti_autorizzazione_id FOREIGN KEY (autorizzazione_id) REFERENCES mt_autorizzazioni (id),
  KEY ix_mt_emissioni_impianti_prossima_scadenza (prossima_scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Impianti di combustione e punti di emissione [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_emissioni_controlli (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto',
  tipo VARCHAR(40) NOT NULL DEFAULT 'analisi alle emissioni' COMMENT 'Tipo',
  data DATE NOT NULL COMMENT 'Del campionamento, o dell''invio della comunicazione',
  esito VARCHAR(30) NULL COMMENT 'Esito',
  ore_operative SMALLINT NULL COMMENT 'Dell''anno precedente, per la comunicazione delle ore',
  laboratorio VARCHAR(100) NULL COMMENT 'Laboratorio o ente',
  rapporto VARCHAR(100) NULL COMMENT 'Rapporto di prova o protocollo',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_emissioni_controlli_impianto_id (impianto_id),
  CONSTRAINT fk_mt_emissioni_controlli_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_emissioni_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Analisi e comunicazioni sulle emissioni [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_scarichi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  codice_impianto VARCHAR(30) NULL COMMENT 'Codice dell''impianto nel gestionale tecnico dell''ente (non si censisce due volte)',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  ubicazione VARCHAR(150) NULL COMMENT 'Piano, locale tecnico',
  stato VARCHAR(20) NOT NULL DEFAULT 'in esercizio' COMMENT 'Stato',
  sigla VARCHAR(30) NULL COMMENT 'Sigla nell''autorizzazione (es. S1)',
  acque VARCHAR(40) NOT NULL COMMENT 'Acque reflue',
  recapito VARCHAR(40) NOT NULL COMMENT 'Recapito',
  trattamento VARCHAR(30) NOT NULL DEFAULT 'nessuno' COMMENT 'Trattamento',
  volume_mc NUMERIC(8, 2) NULL COMMENT 'Volume della vasca (m³)',
  autorizzazione_id BIGINT UNSIGNED NULL COMMENT 'Autorizzazione allo scarico (48 mesi, rinnovo 12 mesi prima) o AUA (180 e 6)',
  titolo VARCHAR(120) NULL COMMENT 'Art. 124 D.Lgs. 152/2006, c. 1 e 4',
  autocontrollo_mesi SMALLINT NULL COMMENT 'Come scritto nell''autorizzazione; vuoto se non previsto',
  ultimo_autocontrollo DATE NULL COMMENT 'Ultimo autocontrollo',
  prossimo_autocontrollo DATE NULL COMMENT 'Prossimo autocontrollo',
  prossima_scadenza DATE NULL COMMENT 'Prossima scadenza',
  prossimo_adempimento VARCHAR(120) NULL COMMENT 'Che cosa scade',
  da_completare VARCHAR(255) NULL COMMENT 'Da completare',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_scarichi_sede_id (sede_id),
  CONSTRAINT fk_mt_scarichi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_scarichi_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_scarichi_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_scarichi_autorizzazione_id (autorizzazione_id),
  CONSTRAINT fk_mt_scarichi_autorizzazione_id FOREIGN KEY (autorizzazione_id) REFERENCES mt_autorizzazioni (id),
  KEY ix_mt_scarichi_prossima_scadenza (prossima_scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Scarichi e fosse [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_scarichi_interventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  scarico_id BIGINT UNSIGNED NOT NULL COMMENT 'Scarico',
  tipo VARCHAR(30) NOT NULL COMMENT 'Tipo',
  data DATE NOT NULL COMMENT 'Data',
  esito VARCHAR(30) NULL COMMENT 'Esito',
  ditta VARCHAR(100) NULL COMMENT 'Laboratorio o ente',
  documento VARCHAR(100) NULL COMMENT 'Rapporto di prova o verbale',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_scarichi_interventi_scarico_id (scarico_id),
  CONSTRAINT fk_mt_scarichi_interventi_scarico_id FOREIGN KEY (scarico_id) REFERENCES mt_scarichi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Autocontrolli e svuotamenti [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_pozzi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  codice_impianto VARCHAR(30) NULL COMMENT 'Codice dell''impianto nel gestionale tecnico dell''ente (non si censisce due volte)',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  ubicazione VARCHAR(150) NULL COMMENT 'Piano, locale tecnico',
  stato VARCHAR(20) NOT NULL DEFAULT 'in esercizio' COMMENT 'Stato',
  pratica VARCHAR(50) NULL COMMENT 'Codice della concessione presso l''ente',
  autorizzazione_id BIGINT UNSIGNED NULL COMMENT 'La concessione di derivazione, con la scadenza',
  uso VARCHAR(30) NULL COMMENT 'Uso',
  profondita_m NUMERIC(7, 2) NULL COMMENT 'Profondità (m)',
  portata_ls NUMERIC(8, 3) NULL COMMENT 'Portata massima (l/s)',
  volume_annuo_mc INTEGER NULL COMMENT 'Volume concesso (m³/anno)',
  misuratore TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Contatore dei volumi (art. 95 D.Lgs. 152/2006)',
  matricola_misuratore VARCHAR(50) NULL COMMENT 'Matricola del misuratore',
  comunicazione_entro VARCHAR(5) NULL DEFAULT '31/01' COMMENT 'Ogni 31 gennaio, per i volumi dell''anno prima. Si cambia se il disciplinare della concessione dice altro; vuoto se non dovuta',
  primo_anno SMALLINT NULL COMMENT 'Serve finché non c''è una lettura registrata',
  anno_da_comunicare SMALLINT NULL COMMENT 'Il primo anno senza comunicazione',
  prossima_scadenza DATE NULL COMMENT 'Prossima comunicazione',
  da_completare VARCHAR(255) NULL COMMENT 'Da completare',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_pozzi_sede_id (sede_id),
  CONSTRAINT fk_mt_pozzi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_pozzi_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_pozzi_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_pozzi_autorizzazione_id (autorizzazione_id),
  CONSTRAINT fk_mt_pozzi_autorizzazione_id FOREIGN KEY (autorizzazione_id) REFERENCES mt_autorizzazioni (id),
  KEY ix_mt_pozzi_prossima_scadenza (prossima_scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Pozzi [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_pozzi_prelievi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  pozzo_id BIGINT UNSIGNED NOT NULL COMMENT 'Pozzo',
  anno SMALLINT NOT NULL COMMENT 'Anno dei volumi prelevati, una riga per anno',
  lettura NUMERIC(12, 2) NULL COMMENT 'Lettura del misuratore',
  volume_mc NUMERIC(12, 2) NULL COMMENT 'Volume prelevato (m³)',
  comunicato_il DATE NULL COMMENT 'Comunicato il',
  protocollo VARCHAR(100) NULL COMMENT 'Protocollo',
  oltre_concessione TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Oltre il volume concesso',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_pozzi_prelievi_pozzo_id (pozzo_id),
  CONSTRAINT fk_mt_pozzi_prelievi_pozzo_id FOREIGN KEY (pozzo_id) REFERENCES mt_pozzi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Prelievi dai pozzi [AURA manutenzione]';

-- Verifica
SELECT 'mt_emissioni_impianti' AS tabella, COUNT(*) AS righe FROM mt_emissioni_impianti
UNION ALL SELECT 'mt_emissioni_controlli' AS tabella, COUNT(*) AS righe FROM mt_emissioni_controlli
UNION ALL SELECT 'mt_scarichi' AS tabella, COUNT(*) AS righe FROM mt_scarichi
UNION ALL SELECT 'mt_scarichi_interventi' AS tabella, COUNT(*) AS righe FROM mt_scarichi_interventi
UNION ALL SELECT 'mt_pozzi' AS tabella, COUNT(*) AS righe FROM mt_pozzi
UNION ALL SELECT 'mt_pozzi_prelievi' AS tabella, COUNT(*) AS righe FROM mt_pozzi_prelievi;
