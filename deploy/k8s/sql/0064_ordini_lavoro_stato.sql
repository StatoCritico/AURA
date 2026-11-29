-- AURA - Ordini di lavoro (OdL): stato e data di emissione (29/11/2026).
-- stato: emesso, in corso, sospeso, concluso, annullato (gli annullati non contano nell'ordinato
-- e nel residuo del contratto). Si puo' rilanciare.

DELIMITER $$
DROP PROCEDURE IF EXISTS aura_0064$$
CREATE PROCEDURE aura_0064()
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                 AND TABLE_NAME = 'ordini_lavoro' AND COLUMN_NAME = 'stato') THEN
    ALTER TABLE ordini_lavoro
      ADD COLUMN stato VARCHAR(20) NOT NULL DEFAULT 'emesso' AFTER numero,
      ADD COLUMN data_emissione DATE NULL AFTER cup,
      ADD CONSTRAINT ck_odl_stato CHECK (stato IN ('emesso', 'in corso', 'sospeso', 'concluso', 'annullato'));
  END IF;
END$$
DELIMITER ;
CALL aura_0064();
DROP PROCEDURE aura_0064;
