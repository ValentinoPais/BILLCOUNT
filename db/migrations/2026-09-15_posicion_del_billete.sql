-- Agrega la posicion del billete en el cuadro.
--
-- Por que: el descarte de fragmentos tiene que distinguir un FRAGMENTO (el mismo
-- billete con dos ids de ByteTrack) de dos billetes iguales de verdad. Sin la
-- posicion los dos casos son indistinguibles en la tabla; con ella, dos tracks en
-- el mismo lugar y al mismo tiempo son obviamente el mismo objeto.
--
-- Idempotente: si las columnas ya existen, no hace nada.
USE billcount;

SET @existe := (SELECT COUNT(*) FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = 'billcount' AND TABLE_NAME = 'bills'
                  AND COLUMN_NAME = 'pos_x');
SET @sql := IF(@existe = 0,
  'ALTER TABLE bills ADD COLUMN pos_x DECIMAL(6,5) NULL AFTER frames_read,
                     ADD COLUMN pos_y DECIMAL(6,5) NULL AFTER pos_x',
  'SELECT "pos_x/pos_y ya existen" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;
