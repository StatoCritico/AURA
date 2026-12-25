-- AURA – Manutenzione (23/12/2026, migrazione 0165): documenti allegati alle righe dei registri (mt_documenti), nuovi
-- impianti di fine lavori (mt_nuovi_impianti) e loro adempimenti (mt_adempimenti). common/manutenzione/documenti.py e
-- nuovi_impianti.py. Serve la 0137 (ambiti.percorso_manutenzione) per archiviare i file. Tabelle nuove, nessun dato
-- esistente cambia: si puo' rilanciare.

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


CREATE TABLE IF NOT EXISTS mt_documenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tabella VARCHAR(64) NOT NULL COMMENT 'Tabella del registro (mt_...)',
  riga_id BIGINT NOT NULL COMMENT 'ID della riga del registro',
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede della riga quando il file è stato archiviato',
  materia VARCHAR(20) NOT NULL COMMENT 'Materia',
  tipo VARCHAR(40) NOT NULL DEFAULT 'altro' COMMENT 'Tipo di documento',
  nome VARCHAR(255) NOT NULL COMMENT 'Nome del file',
  percorso VARCHAR(700) NOT NULL COMMENT 'Relativo all''archivio, o //server/condivisione/...: resta valido anche se cambia la suddivisione in cartelle',
  sha256 VARCHAR(64) NOT NULL COMMENT 'Impronta SHA-256',
  byte BIGINT NOT NULL COMMENT 'Dimensione (byte)',
  data DATE NULL COMMENT 'Data del documento',
  scadenza DATE NULL COMMENT 'Facoltativa',
  collegato TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Sì: il file c''era già nella cartella, non è stato caricato da AURA',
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
  KEY ix_mt_documenti_riga (tabella, riga_id),
  KEY ix_mt_documenti_sede_id (sede_id),
  CONSTRAINT fk_mt_documenti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_documenti_scadenza (scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documenti delle righe dei registri [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_nuovi_impianti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Il contratto che ha eseguito l''intervento: si indica da «Nuovo intervento»',
  operazione VARCHAR(20) NOT NULL DEFAULT 'installato' COMMENT 'Intervento',
  tipo VARCHAR(30) NOT NULL COMMENT 'caldaia = Caldaia o generatore di calore; frigorifera = Macchina frigorifera o pompa di calore; gruppo_elettrogeno = Gruppo elettrogeno; ascensore = Ascensore o montacarichi; terra = Impianto di terra o contro i fulmini; atex = Impianto elettrico in luogo con pericolo di esplosione; cabina = Cabina elettrica; fotovoltaico = Impianto fotovoltaico; serbatoio = Serbatoio o deposito; pressione = Attrezzatura a pressione; sollevamento = Apparecchio di sollevamento; pozzo = Pozzo; scarico = Scarico di acque reflue; locale_medico = Locale medico; antincendio = Impianto antincendio; altro = Altro impianto',
  descrizione VARCHAR(255) NULL COMMENT 'Marca, modello, matricola',
  ubicazione VARCHAR(150) NULL COMMENT 'Piano, locale tecnico',
  codice_impianto VARCHAR(30) NULL COMMENT 'Codice dell''impianto nel gestionale tecnico dell''ente',
  fluido VARCHAR(20) NULL COMMENT 'Vapore: attrezzatura a pressione (PED); acqua calda: denuncia INAIL',
  data_fine_lavori DATE NULL COMMENT 'Fine dei lavori',
  data_esercizio DATE NULL COMMENT 'Per un impianto dismesso: la data di cessazione dell''esercizio',
  data_conformita DATE NULL COMMENT 'Dichiarazione di conformità del',
  potenza_kw NUMERIC(10, 2) NULL COMMENT 'Caldaie: potenza al focolare di tutto l''impianto; gruppi elettrogeni e fotovoltaico: elettrica; macchine frigorifere: utile',
  potenza_termica_kw NUMERIC(10, 2) NULL COMMENT 'Gruppi elettrogeni: potenza termica nominale del motore (combustibile), per le emissioni',
  capacita_mc NUMERIC(10, 2) NULL COMMENT 'Serbatoi: capacità geometrica complessiva; cabine: volume del liquido isolante combustibile',
  contenuto VARCHAR(50) NULL COMMENT 'Serbatoi e depositi',
  co2eq_t NUMERIC(10, 2) NULL COMMENT 'Dalla targa: carica × GWP / 1000; 0 se non contiene gas fluorurati',
  profondita_m NUMERIC(8, 2) NULL COMMENT 'Pozzi: profondità della perforazione',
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
  KEY ix_mt_nuovi_impianti_sede_id (sede_id),
  CONSTRAINT fk_mt_nuovi_impianti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_nuovi_impianti_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_nuovi_impianti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_nuovi_impianti_contratto_id (contratto_id),
  CONSTRAINT fk_mt_nuovi_impianti_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Nuovi impianti [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_adempimenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto',
  regola VARCHAR(40) NULL COMMENT 'Vuoto: adempimento aggiunto a mano',
  materia VARCHAR(20) NOT NULL DEFAULT 'altro' COMMENT 'Materia',
  che_cosa VARCHAR(400) NOT NULL COMMENT 'Che cosa fare',
  quando VARCHAR(150) NULL COMMENT 'Il termine come lo dice la norma',
  termine DATE NULL COMMENT 'Calcolato dalla regola con le date dell''impianto; se si corregge resta quello scritto',
  termine_regola DATE NULL COMMENT 'Termine calcolato',
  norma VARCHAR(255) NULL COMMENT 'Norma',
  registro VARCHAR(64) NULL COMMENT 'Tabella in cui si registra l''impianto o la verifica',
  riga_id BIGINT UNSIGNED NULL COMMENT 'ID della riga creata da questo adempimento',
  stato VARCHAR(20) NOT NULL DEFAULT 'da fare' COMMENT 'Stato',
  fatto_il DATE NULL COMMENT 'Se manca: oggi, quando si segna «fatto»',
  motivo VARCHAR(400) NULL COMMENT 'Obbligatorio per «non dovuto»',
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
  KEY ix_mt_adempimenti_sede_id (sede_id),
  CONSTRAINT fk_mt_adempimenti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_adempimenti_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_adempimenti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_adempimenti_impianto_id (impianto_id),
  CONSTRAINT fk_mt_adempimenti_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_nuovi_impianti (id),
  KEY ix_mt_adempimenti_termine (termine)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Adempimenti dei nuovi impianti [AURA manutenzione]';

-- Verifica
SELECT 'mt_documenti' AS tabella, COUNT(*) AS righe FROM mt_documenti
UNION ALL SELECT 'mt_nuovi_impianti', COUNT(*) FROM mt_nuovi_impianti
UNION ALL SELECT 'mt_adempimenti', COUNT(*) FROM mt_adempimenti;
