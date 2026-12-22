-- Estado del conteo. Los timestamps se guardan en UTC y se muestran en hora
-- local (UTC-3): sin eso, un billete contado a las 21:30 del jueves aparece
-- como viernes.
USE billcount;

SELECT '--- RESUMEN ---' AS '';
SELECT
  COUNT(*)                                             AS billetes,
  SUM(b.denomination_id IS NULL)                       AS sin_denominacion,
  FORMAT(COALESCE(SUM(d.value_minor), 0)/100, 2)       AS total_pesos
FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id;

SELECT '--- POR DENOMINACION ---' AS '';
SELECT
  COALESCE(d.label, '(sin clasificar)')                AS denominacion,
  COUNT(*)                                             AS cantidad,
  FORMAT(COALESCE(SUM(d.value_minor), 0)/100, 2)       AS subtotal
FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
GROUP BY d.id, d.label
ORDER BY d.value_minor;

SELECT '--- POR ESTADO ---' AS '';
SELECT s.label AS estado, COUNT(*) AS cantidad
FROM bills b JOIN bill_statuses s ON s.id = b.status_id
GROUP BY s.id, s.label ORDER BY s.id;

SELECT '--- POR DIA (hora local) ---' AS '';
SELECT
  DATE(CONVERT_TZ(b.counted_at, '+00:00', '-03:00'))   AS dia,
  COUNT(*)                                             AS billetes,
  FORMAT(COALESCE(SUM(d.value_minor), 0)/100, 2)       AS total
FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
GROUP BY dia ORDER BY dia DESC;

-- Cada arranque del detector abre una corrida. Con esto se puede hablar de UNA
-- prueba sin borrar la tabla antes: "la corrida 12 conto 26 billetes, del 1184
-- al 1209" se verifica mirando aca.
SELECT '--- ULTIMAS 8 CORRIDAS ---' AS '';
SELECT
  cs.id                                                    AS corrida,
  TIME(CONVERT_TZ(cs.started_at, '+00:00', '-03:00'))      AS empezo,
  COUNT(b.id)                                              AS billetes,
  CONCAT(COALESCE(MIN(b.id), '-'), '..', COALESCE(MAX(b.id), '-')) AS ids,
  FORMAT(COALESCE(SUM(d.value_minor), 0)/100, 2)           AS total,
  SUM(CASE WHEN s.code = 'doubtful' THEN 1 ELSE 0 END)     AS dudosos,
  SUM(IF(bi.id IS NULL, 0, 1))                             AS con_foto
FROM count_sessions cs
LEFT JOIN bills b            ON b.session_id = cs.id
LEFT JOIN denominations d    ON d.id = b.denomination_id
LEFT JOIN bill_statuses s    ON s.id = b.status_id
LEFT JOIN bill_images bi     ON bi.bill_id = b.id
GROUP BY cs.id, cs.started_at
ORDER BY cs.id DESC
LIMIT 8;

SELECT '--- POR ZONA ---' AS '';
SELECT
  COALESCE(z.label, '(sin zona)')                      AS zona,
  COUNT(*)                                             AS billetes,
  FORMAT(SUM(COALESCE(d.value_minor, 0))/100, 2)       AS total
FROM bills b
LEFT JOIN zones z ON z.id = b.zone_id
LEFT JOIN denominations d ON d.id = b.denomination_id
GROUP BY z.id, z.label
ORDER BY COUNT(*) DESC;

-- Los billetes cuya denominacion NO quedo clara: el modelo dijo dos cosas
-- distintas entre los frames del mismo billete. Es donde se cuela un error de
-- mil pesos, asi que van aparte y con su snapshot al lado para poder mirarlos.
SELECT '--- DENOMINACION DUDOSA (voto flojo) ---' AS '';
SELECT
  b.id,
  TIME(CONVERT_TZ(b.counted_at, '+00:00', '-03:00'))   AS hora,
  COALESCE(d.label, '???')                             AS denom,
  ROUND(b.denom_votes/100, 1)                          AS voto_pct,
  ROUND(b.denom_conf/100, 1)                           AS conf_pct,
  b.frames_read                                        AS frames,
  COALESCE(bi.image_key, '-')                          AS snapshot
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
LEFT JOIN bill_images bi ON bi.bill_id = b.id
WHERE b.denom_votes IS NOT NULL AND b.denom_votes < 7000
ORDER BY b.denom_votes ASC LIMIT 20;

SELECT '--- ULTIMOS 15 BILLETES ---' AS '';
SELECT
  b.id,
  TIME(CONVERT_TZ(b.counted_at, '+00:00', '-03:00'))   AS hora,
  COALESCE(d.label, '???')                             AS denom,
  ROUND(b.denom_conf/100, 1)                           AS conf_pct,
  ROUND(b.denom_votes/100, 1)                          AS voto_pct,
  b.frames_read                                        AS frames,
  COALESCE(z.label, '-')                               AS zona,
  COALESCE(b.serial_text, '-')                         AS serie,
  s.code                                               AS estado,
  IF(bi.id IS NULL, '-', 'si')                         AS foto
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
LEFT JOIN zones z ON z.id = b.zone_id
LEFT JOIN bill_images bi ON bi.bill_id = b.id
JOIN bill_statuses s ON s.id = b.status_id
ORDER BY b.id DESC LIMIT 15;

SELECT '--- SNAPSHOTS ---' AS '';
SELECT
  COUNT(*)                                             AS billetes,
  SUM(IF(bi.id IS NULL, 0, 1))                         AS con_foto,
  CONCAT(ROUND(100 * SUM(IF(bi.id IS NULL, 0, 1)) / GREATEST(COUNT(*), 1), 1), '%')
                                                       AS cobertura,
  FORMAT(COALESCE(SUM(bi.nbytes), 0)/1048576, 1)       AS megabytes
FROM bills b
LEFT JOIN bill_images bi ON bi.bill_id = b.id;

SELECT '--- SALUD DEL DETECTOR ---' AS '';
SELECT
  TIME(CONVERT_TZ(MAX(beat_at), '+00:00', '-03:00'))   AS ultimo_latido,
  TIMESTAMPDIFF(SECOND, MAX(beat_at), UTC_TIMESTAMP()) AS hace_segundos,
  ROUND(AVG(fps), 1)                                   AS fps_promedio,
  COUNT(*)                                             AS latidos
FROM detector_heartbeats;

SELECT '--- CODIGOS DE DENOMINACION (tienen que ser los del modelo) ---' AS '';
SELECT code, label, is_active FROM denominations WHERE is_active = 1 ORDER BY value_minor;
