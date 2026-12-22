-- Guarda QUE TAN CLARO fue el voto de la denominacion.
--
-- Por que: `denom_conf` es lo seguro que estaba el MODELO en cada frame, que es
-- otra cosa. Un billete puede tener 85% de confianza promedio y aun asi haber
-- salido $1.000 en la mitad de los frames y $2.000 en la otra mitad -- el
-- modelo muy seguro, dos veces, de cosas distintas. Esa es justo la situacion
-- en la que se cuela un error de mil pesos.
--
-- Con la columna, el umbral (hoy 70%) se puede ajustar mirando datos en vez de
-- a ojo: se corre una tanda, se mira que billetes quedaron abajo del umbral y
-- si de verdad eran los equivocados.

SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE()
               AND table_name = 'bills' AND column_name = 'denom_votes');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bills ADD COLUMN denom_votes SMALLINT UNSIGNED NULL AFTER denom_conf',
  'SELECT "bills.denom_votes ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SELECT 'listo: bills.denom_votes' AS resultado;
