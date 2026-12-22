-- La CONFIGURACION con la que corrio cada arqueo, guardada con el arqueo.
--
-- Sin esto, comparar dos corridas es imposible: los numeros estan en la base y
-- los parametros que los produjeron estan en un .env que ya se pisó. "Esta
-- corrida conto mejor" no se puede contestar si no se sabe con que corrio.
--
-- Va como JSON y no en columnas por lo mismo que `bill_images.datos`: lo que
-- hace falta guardar va a cambiar --hoy es el modo y las ventanas, manana sera
-- otra cosa-- y cambiar la pagina tiene que alcanzar. Una columna por parametro
-- obligaria a una migracion cada vez, y a que las corridas viejas queden con
-- columnas vacias que nadie sabe si eran cero o eran "no existia".
--
-- Idempotente: se puede correr las veces que quieras.

SET @hay := (SELECT COUNT(*) FROM information_schema.columns
             WHERE table_schema = DATABASE()
               AND table_name = 'count_sessions' AND column_name = 'config');
SET @sql := IF(@hay = 0,
  'ALTER TABLE count_sessions ADD COLUMN config JSON NULL AFTER label',
  'SELECT "count_sessions.config ya existe" AS nota');
PREPARE st FROM @sql; EXECUTE st; DEALLOCATE PREPARE st;
