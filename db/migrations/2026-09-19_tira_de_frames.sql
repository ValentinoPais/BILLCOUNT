-- La pelicula de cada billete, no solo su mejor foto.
--
-- `bill_images` ya guardaba UNA imagen por billete: la de mayor confianza.
-- Alcanza para mirar la tabla y no alcanza para contestar "¿por que conto ESTE
-- billete?", que es la pregunta que aparece cuando algo sale mal.
--
-- Se amplia la tabla que ya existe en vez de crear otra, porque es la misma
-- cosa: la foto buena es uno de los frames de la tira. Con `mejor` se distingue
-- cual, y la web sigue mostrando una sola por billete en el muro.
--
-- `datos` lleva lo que PASO en ese frame: cada deteccion con su caja, clase,
-- confianza y estado; las dos manos con sus 21 puntos y su rol; la distancia
-- entre manos y si el gesto estaba disparado. Todo normalizado 0..1.
--
-- Va como JSON y no en columnas por una razon: lo que hay que mirar para
-- entender una decision va a cambiar, y cambiar la pagina tiene que alcanzar.
-- Una columna por cosa obligaria a una migracion cada vez que se quiera ver
-- algo nuevo, y a volver a correr el video para llenarla.
--
-- Idempotente: se puede correr las veces que quieras.

SET @t := 'bill_images';

-- idx: el orden dentro de la tira. NULL en las filas viejas, que son la foto
-- unica de billetes contados antes de esto.
SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE() AND table_name = @t
               AND column_name = 'idx');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD COLUMN idx SMALLINT UNSIGNED NULL AFTER image_key',
  'SELECT "bill_images.idx ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE() AND table_name = @t
               AND column_name = 'frame_no');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD COLUMN frame_no INT UNSIGNED NULL AFTER idx',
  'SELECT "bill_images.frame_no ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE() AND table_name = @t
               AND column_name = 't_sec');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD COLUMN t_sec DECIMAL(9,3) NULL AFTER frame_no',
  'SELECT "bill_images.t_sec ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Todo lo que el detector vio y decidio en ese frame.
SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE() AND table_name = @t
               AND column_name = 'datos');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD COLUMN datos JSON NULL AFTER t_sec',
  'SELECT "bill_images.datos ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Cual de la tira es la que va en el muro. Las filas viejas son todas la mejor.
SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE() AND table_name = @t
               AND column_name = 'mejor');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD COLUMN mejor TINYINT(1) NOT NULL DEFAULT 1 AFTER datos',
  'SELECT "bill_images.mejor ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;

-- Recorrer la tira de un billete en orden es la consulta de la pantalla nueva.
SET @hay := (SELECT COUNT(*) FROM information_schema.statistics
             WHERE table_schema = DATABASE() AND table_name = @t
               AND index_name = 'idx_img_bill_orden');
SET @sql := IF(@hay = 0,
  'ALTER TABLE bill_images ADD KEY idx_img_bill_orden (bill_id, idx)',
  'SELECT "idx_img_bill_orden ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;
