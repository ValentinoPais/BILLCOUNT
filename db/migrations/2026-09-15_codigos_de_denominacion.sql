-- Alinea denominations.code con los nombres de clase del modelo YOLO.
--
-- Por que: el modelo entrenado emite las clases '200', '500', '1000', '2000' y
-- '10000'. La base tenia 'ars_200', 'ars_500', etc. El detector busca la
-- denominacion por el nombre de clase exacto y a proposito NO la crea sola
-- (una denominacion inventada vale 0 y arruina el total en silencio), asi que
-- con los codigos desalineados TODOS los billetes se guardaban sin importe y
-- marcados como dudosos.
--
-- Aplicar:  scripts\migrar.bat        (o el comando que ese .bat contiene)
-- Es idempotente: se puede correr mas de una vez sin romper nada.

USE billcount;

UPDATE denominations SET code = '10'    WHERE code = 'ars_10';
UPDATE denominations SET code = '20'    WHERE code = 'ars_20';
UPDATE denominations SET code = '50'    WHERE code = 'ars_50';
UPDATE denominations SET code = '100'   WHERE code = 'ars_100';
UPDATE denominations SET code = '200'   WHERE code = 'ars_200';
UPDATE denominations SET code = '500'   WHERE code = 'ars_500';
UPDATE denominations SET code = '1000'  WHERE code = 'ars_1000';
UPDATE denominations SET code = '2000'  WHERE code = 'ars_2000';
UPDATE denominations SET code = '10000' WHERE code = 'ars_10000';
UPDATE denominations SET code = '20000' WHERE code = 'ars_20000';

SELECT code, label, value_minor, is_active FROM denominations ORDER BY value_minor;
