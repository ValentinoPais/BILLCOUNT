-- Zonas de conteo: tabla propia + bills.zone_id.
--
-- Por que una tabla y no un texto en bills: la zona tiene identidad. Si el
-- nombre viviera en cada fila, renombrar "bandeja" a "caja 1" partiria el
-- historial en dos zonas que en realidad son la misma, y ningun total por zona
-- volveria a cerrar. Con la tabla, el nombre es una etiqueta que se puede
-- cambiar cuando se quiera y las filas viejas siguen apuntando a la misma zona.
--
-- `code` es el id estable que escribe el Studio (un slug del nombre inicial).
-- Es lo que manda el detector; el resto es para mostrar.

CREATE TABLE IF NOT EXISTS zones (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(32)  NOT NULL,          -- id estable, lo manda el detector
  label       VARCHAR(64)  NOT NULL,          -- nombre para mostrar, cambiable
  is_active   TINYINT(1)   NOT NULL DEFAULT 1,
  created_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uq_zones_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- La zona en la que se conto el billete. NULL = se conto sin zonas definidas
-- (todo el cuadro), que es un caso real y distinto de "no se sabe".
SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE()
               AND table_name = 'bills' AND column_name = 'zone_id');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bills ADD COLUMN zone_id INT UNSIGNED NULL AFTER camera_id',
  'SELECT "bills.zone_id ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @hay := (SELECT COUNT(*) FROM information_schema.statistics
             WHERE table_schema = DATABASE()
               AND table_name = 'bills' AND index_name = 'idx_bills_zone');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bills ADD KEY idx_bills_zone (zone_id, counted_at)',
  'SELECT "idx_bills_zone ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @hay := (SELECT COUNT(*) FROM information_schema.table_constraints
             WHERE table_schema = DATABASE()
               AND table_name = 'bills' AND constraint_name = 'fk_bills_zone');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bills ADD CONSTRAINT fk_bills_zone FOREIGN KEY (zone_id) REFERENCES zones(id)',
  'SELECT "fk_bills_zone ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SELECT 'listo: tabla zones + bills.zone_id' AS resultado;
