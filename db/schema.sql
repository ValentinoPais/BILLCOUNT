-- ============================================================
--  BillCount — schema relacional (Percona Server 8.4)
--  Conteo de billetes en efectivo: un registro POR BILLETE, con
--  denominacion, numero de serie y trazabilidad al frame que lo leyo.
--
--  Convenciones (heredadas del proyecto de vision):
--    - PK `id` INT UNSIGNED AUTO_INCREMENT (BIGINT en la tabla de hechos).
--    - Lookups en tabla en vez de ENUM (se agregan valores sin ALTER).
--    - Confianzas en basis points 0..10000 (SMALLINT), no float.
--    - Timestamps en UTC; la zona horaria se aplica al mostrar.
-- ============================================================

CREATE DATABASE IF NOT EXISTS billcount
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE billcount;

-- ------------------------------------------------------------
--  Lookups
-- ------------------------------------------------------------

-- Denominaciones. `value_minor` evita floats: el importe se guarda en la
-- unidad minima (centavos). 1000 pesos -> 100000.
CREATE TABLE IF NOT EXISTS denominations (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(32)  NOT NULL,            -- nombre de clase YOLO, ej 'ars_1000'
  currency    CHAR(3)      NOT NULL DEFAULT 'ARS',
  value_minor BIGINT UNSIGNED NOT NULL,         -- centavos
  label       VARCHAR(64)  NOT NULL,            -- etiqueta humana, ej '$1.000'
  is_active   TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_denom_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Estado de lectura de cada billete. Seed: 1=ok 2=dudoso 3=ilegible 4=duplicado.
-- 'dudoso' es el caso clave: los dos seriales del billete no coincidieron, o el
-- consenso multi-frame no llego al umbral. NUNCA se descarta en silencio.
CREATE TABLE IF NOT EXISTS bill_statuses (
  id    TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code  VARCHAR(32) NOT NULL,
  label VARCHAR(64) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_billstatus_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Estado de una sesion de conteo. Seed: 1=abierta 2=cerrada 3=anulada.
CREATE TABLE IF NOT EXISTS session_statuses (
  id    TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code  VARCHAR(32) NOT NULL,
  label VARCHAR(64) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sesstatus_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Infraestructura
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS sites (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  code       VARCHAR(32)  NOT NULL,
  name       VARCHAR(128) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_site_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS cameras (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  site_id    INT UNSIGNED NULL,
  code       VARCHAR(32)  NOT NULL,   -- coincide con CAMERA_CODE del detector
  name       VARCHAR(128) NOT NULL,
  role       VARCHAR(32)  NOT NULL DEFAULT 'counter',  -- 'counter' | 'counter_desk'
  is_active  TINYINT(1)   NOT NULL DEFAULT 1,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_camera_code (code),
  KEY idx_cam_site (site_id),
  CONSTRAINT fk_cam_site FOREIGN KEY (site_id) REFERENCES sites(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Sesiones de conteo (un arqueo = una sesion)
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS count_sessions (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  session_uuid  BINARY(16)   NOT NULL,
  camera_id     INT UNSIGNED NOT NULL,
  status_id     TINYINT UNSIGNED NOT NULL DEFAULT 1,
  label         VARCHAR(128) NOT NULL DEFAULT '',
  started_at    DATETIME(3)  NOT NULL,
  ended_at      DATETIME(3)  NULL,
  -- Totales desnormalizados: el cierre los congela para que un arqueo viejo no
  -- cambie si despues se corrige un billete. La verdad de detalle vive en `bills`.
  bill_count    INT UNSIGNED NOT NULL DEFAULT 0,
  total_minor   BIGINT UNSIGNED NOT NULL DEFAULT 0,
  -- Lo que la caja DEBERIA tener, si algun dia hay de donde sacarlo. NULL = no se sabe.
  expected_minor BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_session_uuid (session_uuid),
  KEY idx_sess_camera (camera_id),
  KEY idx_sess_started (started_at),
  CONSTRAINT fk_sess_camera FOREIGN KEY (camera_id) REFERENCES cameras(id),
  CONSTRAINT fk_sess_status FOREIGN KEY (status_id) REFERENCES session_statuses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Tabla de hechos: UN BILLETE
-- ------------------------------------------------------------

-- Zonas de conteo. La zona tiene IDENTIDAD: si el nombre viviera en cada fila
-- de bills, renombrar "bandeja" a "caja 1" partiria el historial en dos zonas
-- que son la misma y ningun total por zona volveria a cerrar. `code` es el id
-- estable que manda el detector; `label` es la etiqueta, y se puede cambiar.
CREATE TABLE IF NOT EXISTS zones (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(32)  NOT NULL,
  label       VARCHAR(64)  NOT NULL,
  is_active   TINYINT(1)   NOT NULL DEFAULT 1,
  created_at  DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uq_zones_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS bills (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  -- Generado UNA vez por billete en el detector y reusado en cada reintento:
  -- la unique key de abajo convierte un reintento en no-op en vez de un duplicado.
  bill_uuid       BINARY(16)   NOT NULL,
  session_id      INT UNSIGNED NULL,
  camera_id       INT UNSIGNED NOT NULL,
  -- Zona donde se conto. NULL = se conto sin zonas definidas (todo el
  -- cuadro), que es un caso real y distinto de "no se sabe".
  zone_id         INT UNSIGNED NULL,
  denomination_id INT UNSIGNED NULL,          -- NULL = no se pudo clasificar
  status_id       TINYINT UNSIGNED NOT NULL DEFAULT 1,

  -- Serie: texto tal cual se leyo (sin separadores) + confianza del consenso.
  -- NULL cuando la lectura fallo; el billete igual se cuenta (status 'dudoso').
  serial_text     VARCHAR(24)  NULL,
  serial_conf     SMALLINT UNSIGNED NULL,     -- basis points 0..10000
  denom_conf      SMALLINT UNSIGNED NULL,     -- basis points 0..10000
  -- Que tan CLARO fue el voto de la denominacion entre los frames del
  -- track, en basis points. Distinto de denom_conf: un billete puede
  -- tener 85% de confianza promedio y aun asi haber salido $1.000 en la
  -- mitad de los frames y $2.000 en la otra -- el modelo muy seguro, dos
  -- veces, de cosas distintas. Ahi se cuela el error de mil pesos.
  denom_votes     SMALLINT UNSIGNED NULL,

  -- Trazabilidad al video: para poder ir a mirar el frame cuando algo no cierra.
  track_ref       VARCHAR(64)  NULL,          -- id de track de ByteTrack en esa corrida
  frames_read     SMALLINT UNSIGNED NOT NULL DEFAULT 0,  -- cuantos frames votaron
  -- Centro del billete en el cuadro, NORMALIZADO 0..1 (promedio de su track).
  -- Sin esto, distinguir "dos billetes de $500 juntos en la mesa" de "un $500
  -- con dos ids de ByteTrack" es adivinar: los dos casos se ven identicos en la
  -- tabla. Con la posicion, el segundo caso es obvio -- dos tracks en el MISMO
  -- lugar al mismo tiempo son el mismo objeto.
  pos_x           DECIMAL(6,5) NULL,
  pos_y           DECIMAL(6,5) NULL,
  counted_at      DATETIME(3)  NOT NULL,
  video_frame     INT UNSIGNED NULL,
  video_time_sec  DECIMAL(10,3) NULL,

  PRIMARY KEY (id),
  UNIQUE KEY uq_bill_uuid (bill_uuid),
  KEY idx_bill_session (session_id),
  KEY idx_bill_camera_time (camera_id, counted_at),
  -- El indice que hace util todo esto: buscar un serial entre millones de filas.
  KEY idx_bill_serial (serial_text),
  KEY idx_bill_denom (denomination_id),
  KEY idx_bills_zone (zone_id, counted_at),
  CONSTRAINT fk_bills_zone   FOREIGN KEY (zone_id) REFERENCES zones(id),
  CONSTRAINT fk_bill_session FOREIGN KEY (session_id) REFERENCES count_sessions(id),
  CONSTRAINT fk_bill_camera  FOREIGN KEY (camera_id) REFERENCES cameras(id),
  CONSTRAINT fk_bill_denom   FOREIGN KEY (denomination_id) REFERENCES denominations(id),
  CONSTRAINT fk_bill_status  FOREIGN KEY (status_id) REFERENCES bill_statuses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Lecturas por frame: el consenso multi-frame
-- ------------------------------------------------------------
-- Cada billete pasa ~30 frames frente a la camara. Guardar cada lectura
-- individual es lo que permite (a) votar caracter por caracter en vez de
-- confiar en un frame suelto, y (b) auditar DESPUES por que una lectura
-- quedo dudosa, en lugar de tener solo el resultado final.
CREATE TABLE IF NOT EXISTS bill_reads (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  bill_id     BIGINT UNSIGNED NOT NULL,
  frame_no    INT UNSIGNED NULL,
  -- Que serial de los dos del billete se leyo: 1 = horizontal, 2 = vertical.
  -- Que los dos coincidan es el control de calidad barato.
  serial_slot TINYINT UNSIGNED NOT NULL DEFAULT 1,
  serial_text VARCHAR(24)  NULL,
  confidence  SMALLINT UNSIGNED NULL,
  PRIMARY KEY (id),
  KEY idx_read_bill (bill_id),
  CONSTRAINT fk_read_bill FOREIGN KEY (bill_id) REFERENCES bills(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Snapshot por billete
-- ------------------------------------------------------------
-- La imagen NO va en la DB: va al disco (CLIP_DIR) y aca queda la clave
-- relativa + el sha256. Asi la tabla queda chica y la evidencia es verificable.
CREATE TABLE IF NOT EXISTS bill_images (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  bill_id    BIGINT UNSIGNED NOT NULL,
  image_key  VARCHAR(255) NOT NULL,       -- ruta relativa dentro de CLIP_DIR
  sha256     BINARY(32)   NULL,
  nbytes     INT UNSIGNED NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_img_bill (bill_id),
  CONSTRAINT fk_img_bill FOREIGN KEY (bill_id) REFERENCES bills(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------
--  Heartbeat del detector
-- ------------------------------------------------------------
-- El sistema lo opera la misma persona que audita, asi que la AUSENCIA de datos
-- tiene que ser una alarma y no un hueco silencioso. Cada detector escribe aca
-- cada N segundos; si deja de escribir, alguien se entera.
CREATE TABLE IF NOT EXISTS detector_heartbeats (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  camera_id   INT UNSIGNED NOT NULL,
  beat_at     DATETIME(3)  NOT NULL,
  fps         DECIMAL(6,2) NULL,
  note        VARCHAR(255) NOT NULL DEFAULT '',
  PRIMARY KEY (id),
  KEY idx_hb_camera_time (camera_id, beat_at),
  CONSTRAINT fk_hb_camera FOREIGN KEY (camera_id) REFERENCES cameras(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
