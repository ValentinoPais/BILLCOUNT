-- Analisis de calidad del conteo: busca la firma del DOBLE CONTEO.
--
-- Hipotesis a probar: cuando ByteTrack le cambia el id a un billete (por una
-- oclusion, un movimiento rapido o un frame perdido), el agregador lo toma como
-- un billete nuevo y lo cuenta dos veces. La firma de eso son tracks CORTOS
-- (cerca del minimo) que aparecen pegados en el tiempo a tracks largos de la
-- misma denominacion.
USE billcount;

SELECT '--- 1. CUANTOS BILLETES POR DURACION DEL TRACK ---' AS '';
SELECT
  CASE
    WHEN frames_read < 10  THEN 'a) 5-9 frames   (sospechoso)'
    WHEN frames_read < 20  THEN 'b) 10-19 frames'
    WHEN frames_read < 50  THEN 'c) 20-49 frames'
    WHEN frames_read < 100 THEN 'd) 50-99 frames'
    ELSE                        'e) 100+ frames'
  END                                        AS duracion,
  COUNT(*)                                   AS billetes,
  ROUND(100*COUNT(*)/(SELECT COUNT(*) FROM bills), 1) AS pct,
  ROUND(AVG(denom_conf)/100, 1)              AS conf_promedio
FROM bills GROUP BY duracion ORDER BY duracion;

SELECT '--- 2. DUPLICADOS POR REPETICION DEL VIDEO ---' AS '';
-- El detector es DETERMINISTA: el mismo billete, en la misma pasada del mismo
-- video, produce exactamente la misma confianza y la misma cantidad de frames.
-- Asi que una terna (denominacion, frames, confianza) repetida NO son billetes
-- distintos: es el MISMO billete contado en pasadas distintas del video (loop)
-- o en corridas distintas del detector.
SELECT
  COALESCE(d.label, '(sin clasificar)')  AS denom,
  b.frames_read                          AS frames,
  ROUND(b.denom_conf/100, 1)             AS conf,
  COUNT(*)                               AS veces_contado,
  GROUP_CONCAT(TIME(CONVERT_TZ(b.counted_at,'+00:00','-03:00'))
               ORDER BY b.counted_at SEPARATOR '  ') AS cuando
FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
GROUP BY b.denomination_id, b.frames_read, b.denom_conf
HAVING COUNT(*) > 1
ORDER BY veces_contado DESC, frames DESC
LIMIT 15;

SELECT '--- 2b. CUANTO INFLA ESA REPETICION ---' AS '';
SELECT
  COUNT(*)                                          AS filas_en_la_tabla,
  COUNT(DISTINCT denomination_id, frames_read, denom_conf) AS billetes_distintos,
  ROUND(COUNT(*) / NULLIF(COUNT(DISTINCT denomination_id, frames_read, denom_conf), 0), 2)
                                                    AS factor_de_inflado
FROM bills;

SELECT '--- 2c. BILLETES SIN IMPORTE ---' AS '';
-- Una fila sin denominacion no suma a ningun total. Si hay muchas, algo esta
-- mal: o el modelo emite una clase que la base no conoce, o falta migrar.
SELECT COUNT(*) AS sin_importe,
       ROUND(100*COUNT(*)/(SELECT COUNT(*) FROM bills), 1) AS pct
FROM bills WHERE denomination_id IS NULL;

SELECT '--- 3. SOSPECHOSOS: track corto pegado a uno largo, misma denominacion ---' AS '';
SELECT
  b.id, TIME(CONVERT_TZ(b.counted_at,'+00:00','-03:00')) AS hora,
  d.label AS denom, b.frames_read AS frames,
  ROUND(b.denom_conf/100,1) AS conf,
  (SELECT MAX(b2.frames_read) FROM bills b2
     WHERE b2.denomination_id = b.denomination_id AND b2.id <> b.id
       AND ABS(TIMESTAMPDIFF(SECOND, b2.counted_at, b.counted_at)) <= 3)
                                                   AS frames_del_vecino
FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
WHERE b.frames_read < 10
ORDER BY b.id DESC LIMIT 20;

SELECT '--- 4. RESUMEN DE CALIDAD ---' AS '';
SELECT
  COUNT(*)                                                     AS total_contados,
  SUM(frames_read < 10)                                        AS tracks_cortos,
  ROUND(100*SUM(frames_read < 10)/COUNT(*), 1)                 AS pct_cortos,
  ROUND(AVG(frames_read), 1)                                   AS frames_promedio,
  MIN(frames_read)                                             AS frames_min,
  MAX(frames_read)                                             AS frames_max,
  TIMESTAMPDIFF(SECOND, MIN(counted_at), MAX(counted_at))      AS segundos_de_corrida
FROM bills;

SELECT '--- 5. RITMO: billetes por minuto ---' AS '';
SELECT
  DATE_FORMAT(CONVERT_TZ(counted_at,'+00:00','-03:00'), '%H:%i') AS minuto,
  COUNT(*)                                                        AS billetes
FROM bills GROUP BY minuto ORDER BY minuto;

SELECT '--- 6. SOLAPAMIENTO: dos tracks de la misma denominacion vivos a la vez ---' AS '';
-- El detector no guarda cuando EMPEZO un track, pero se puede reconstruir:
--   inicio = counted_at - (frames_read / fps)
-- Si dos tracks de la MISMA denominacion estuvieron vivos al mismo tiempo, o
-- hay dos billetes iguales en cuadro, o ByteTrack le cambio el id a uno y lo
-- contamos dos veces. Con 13 billetes conocidos, un solapamiento con un track
-- corto (<20 frames) es casi seguro lo segundo.
SET @fps := 9.0;

WITH t AS (
  SELECT b.id, b.denomination_id, b.frames_read, b.denom_conf, b.counted_at AS fin,
         b.counted_at - INTERVAL (b.frames_read / @fps * 1000000) MICROSECOND AS ini,
         COALESCE(d.label, '???') AS denom
  FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
)
SELECT
  a.denom,
  a.id AS id_largo,  a.frames_read AS frames_largo,  ROUND(a.denom_conf/100,1) AS conf_largo,
  c.id AS id_corto,  c.frames_read AS frames_corto,  ROUND(c.denom_conf/100,1) AS conf_corto,
  ROUND(TIMESTAMPDIFF(MICROSECOND, GREATEST(a.ini,c.ini), LEAST(a.fin,c.fin))/1000000, 1)
      AS segundos_solapados
FROM t a JOIN t c
  ON a.denomination_id <=> c.denomination_id
 AND a.id <> c.id
 AND a.frames_read >= c.frames_read
 AND a.ini < c.fin AND c.ini < a.fin          -- se solapan en el tiempo
WHERE c.frames_read < 20
ORDER BY segundos_solapados DESC
LIMIT 15;

SELECT '--- 7. CUANTOS TRACKS VIVOS A LA VEZ, COMO MAXIMO ---' AS '';
-- Si en algun momento hubo mas tracks abiertos que billetes reales en el video,
-- hay tracks fantasma, sin ninguna duda.
WITH t AS (
  SELECT b.counted_at AS fin,
         b.counted_at - INTERVAL (b.frames_read / 9.0 * 1000000) MICROSECOND AS ini
  FROM bills b
)
SELECT MAX(vivos) AS max_tracks_simultaneos FROM (
  SELECT (SELECT COUNT(*) FROM t x WHERE x.ini <= p.fin AND x.fin >= p.fin) AS vivos
  FROM t p
) q;
