-- Datos base de BillCount. Idempotente: se puede volver a correr sin romper nada.
USE billcount;

-- Estados de lectura de un billete.
INSERT INTO bill_statuses (id, code, label) VALUES
  (1, 'ok',        'Leido OK'),
  (2, 'doubtful',  'Dudoso (revisar)'),
  (3, 'unreadable','Serie ilegible'),
  (4, 'duplicate', 'Serie duplicada')
ON DUPLICATE KEY UPDATE label = VALUES(label);

-- Estados de una sesion de conteo.
INSERT INTO session_statuses (id, code, label) VALUES
  (1, 'open',     'Abierta'),
  (2, 'closed',   'Cerrada'),
  (3, 'voided',   'Anulada')
ON DUPLICATE KEY UPDATE label = VALUES(label);

-- Denominaciones ARS en circulacion.
--
-- INVARIANTE: `code` es IDENTICO al nombre de clase del modelo YOLO. El detector
-- busca la denominacion por ese nombre, sin tabla de traduccion en el medio. Si
-- entrenas con clases '200', '500', ... los codigos tienen que ser esos mismos.
-- Si no coinciden, cada billete se guarda con importe NULL y estado 'doubtful'.
--
-- `value_minor` esta en centavos: 1000 pesos = 100000.
INSERT INTO denominations (code, currency, value_minor, label, is_active) VALUES
  ('10',    'ARS',     1000, '$10',      0),
  ('20',    'ARS',     2000, '$20',      0),
  ('50',    'ARS',     5000, '$50',      0),
  ('100',   'ARS',    10000, '$100',     1),
  ('200',   'ARS',    20000, '$200',     1),
  ('500',   'ARS',    50000, '$500',     1),
  ('1000',  'ARS',   100000, '$1.000',   1),
  ('2000',  'ARS',   200000, '$2.000',   1),
  ('10000', 'ARS',  1000000, '$10.000',  1),
  ('20000', 'ARS',  2000000, '$20.000',  1)
ON DUPLICATE KEY UPDATE
  value_minor = VALUES(value_minor),
  label       = VALUES(label);

-- Sitio y camara por defecto. `code` de la camara tiene que coincidir con la
-- variable CAMERA_CODE del contenedor bill-counter.
INSERT INTO sites (code, name) VALUES ('site1', 'Sitio 1')
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO cameras (site_id, code, name, role)
SELECT id, 'cam1', 'Camara de conteo', 'counter' FROM sites WHERE code = 'site1'
ON DUPLICATE KEY UPDATE name = VALUES(name);
