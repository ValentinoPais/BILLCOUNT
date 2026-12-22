-- Compara la ULTIMA corrida contra lo que de verdad hay en el video.
--
-- Por que existe: "conto 25" no dice nada solo. "Conto 25 y tenia que contar
-- 26, y ademas invento dos $200 y perdio tres $500" dice exactamente donde
-- mirar. Sin esto, cada cambio en el detector se evalua a ojo.
--
-- ============================================================
--  LO QUE HAY EN EL VIDEO. Editar esto al cambiar de video.
--  (Billetes Count Example.mp4: dos tandas iguales de 13)
-- ============================================================
SET @video := 'Billetes Count Example.mp4 (2 tandas de 13)';

DROP TEMPORARY TABLE IF EXISTS esperado;
CREATE TEMPORARY TABLE esperado (code VARCHAR(16) PRIMARY KEY, cantidad INT);
INSERT INTO esperado (code, cantidad) VALUES
  ('200',    2),
  ('500',   10),
  ('1000',   6),
  ('2000',   4),
  ('10000',  4);
-- ============================================================

SELECT CONCAT('--- VERDAD vs ULTIMA CORRIDA --- ', @video) AS '';

SET @corrida := (SELECT MAX(id) FROM count_sessions);

SELECT
  CONCAT('corrida #', @corrida)                          AS corrida,
  (SELECT COUNT(*) FROM bills WHERE session_id = @corrida) AS conto,
  (SELECT SUM(cantidad) FROM esperado)                   AS tenia_que_contar,
  (SELECT COUNT(*) FROM bills WHERE session_id = @corrida)
    - (SELECT SUM(cantidad) FROM esperado)               AS diferencia;

SELECT '--- POR DENOMINACION ---' AS '';
SELECT
  COALESCE(d.label, CONCAT('??? ', COALESCE(x.code, ''))) AS denominacion,
  COALESCE(e.cantidad, 0)                                 AS esperado,
  COALESCE(x.contados, 0)                                 AS contado,
  COALESCE(x.contados, 0) - COALESCE(e.cantidad, 0)       AS diferencia,
  CASE
    WHEN COALESCE(x.contados, 0) = COALESCE(e.cantidad, 0) THEN 'ok'
    WHEN COALESCE(x.contados, 0) >  COALESCE(e.cantidad, 0) THEN 'SOBRAN'
    ELSE 'FALTAN'
  END                                                     AS estado
FROM esperado e
LEFT JOIN (
    SELECT d2.code AS code, COUNT(*) AS contados
    FROM bills b
    JOIN denominations d2 ON d2.id = b.denomination_id
    WHERE b.session_id = @corrida
    GROUP BY d2.code
) x ON x.code = e.code
LEFT JOIN denominations d ON d.code = e.code
ORDER BY CAST(e.code AS UNSIGNED);

SELECT '--- PLATA ---' AS '';
SELECT
  FORMAT((SELECT SUM(e.cantidad * d.value_minor) / 100
          FROM esperado e JOIN denominations d ON d.code = e.code), 2) AS esperado,
  FORMAT((SELECT COALESCE(SUM(d.value_minor), 0) / 100
          FROM bills b LEFT JOIN denominations d ON d.id = b.denomination_id
          WHERE b.session_id = @corrida), 2)                           AS contado;

-- Los billetes de la corrida EN EL ORDEN EN QUE APARECIERON (no en el que se
-- cerraron): asi se puede comparar contra el orden real del video y ver CUAL
-- billete fue el que salio mal, en vez de solo cuantos.
SELECT '--- EN ORDEN DE APARICION ---' AS '';
SELECT
  ROW_NUMBER() OVER (ORDER BY b.video_frame, b.id)      AS n,
  b.video_frame                                          AS primer_frame,
  COALESCE(d.label, '???')                               AS denominacion,
  ROUND(b.denom_votes / 100, 0)                          AS voto_pct,
  b.frames_read                                          AS frames,
  s.code                                                 AS estado
FROM bills b
LEFT JOIN denominations d ON d.id = b.denomination_id
JOIN bill_statuses s ON s.id = b.status_id
WHERE b.session_id = @corrida
ORDER BY b.video_frame, b.id;
