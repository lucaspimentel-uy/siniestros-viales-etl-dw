-- ============================================================
-- DDL — Ecosistema de Datos Siniestros Viales
-- PostgreSQL 15 | UTEC ITR Norte 2026
-- ============================================================
-- Este script se ejecuta automáticamente al iniciar el
-- contenedor de PostgreSQL por primera vez.
-- ============================================================

CREATE SCHEMA IF NOT EXISTS proyecto;

-- ------------------------------------------------------------
-- DIMENSIONES
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS proyecto.vehiculo (
    id_vehiculo   SERIAL PRIMARY KEY,
    tipo_vehiculo VARCHAR(100),
    -- Dimensión deduplicada: una fila por tipo. Habilita get-or-create idempotente.
    CONSTRAINT uq_vehiculo_tipo UNIQUE (tipo_vehiculo)
);

CREATE TABLE IF NOT EXISTS proyecto.ubicacion (
    id_ubicacion SERIAL PRIMARY KEY,
    pais         VARCHAR(50),
    region       VARCHAR(100),
    municipio    VARCHAR(100),
    -- Dimensión deduplicada: una fila por (pais,region,municipio). NULLS NOT
    -- DISTINCT (PG15) trata los NULL como iguales para que la dedup sea total.
    CONSTRAINT uq_ubicacion_geo UNIQUE NULLS NOT DISTINCT (pais, region, municipio)
);

CREATE TABLE IF NOT EXISTS proyecto.condicion_climatica (
    id_clima              SERIAL PRIMARY KEY,
    latitud               DECIMAL(9,6),
    longitud              DECIMAL(9,6),
    fecha                 DATE,
    hora                  INT,
    temperatura_c         DECIMAL(5,2),
    precipitacion_mm      DECIMAL(6,2),
    velocidad_viento_kmh  DECIMAL(6,2),
    visibilidad_km        DECIMAL(6,2),
    nubosidad_pct         DECIMAL(5,2),
    codigo_wmo            INT,
    estado_climatico      VARCHAR(40),
    timestamp_consulta    TIMESTAMP,
    -- Clave natural del clima: una fila por (lat,lon,fecha,hora). Hace el
    -- enriquecimiento Open-Meteo idempotente (upsert en vez de insertar duplicados).
    CONSTRAINT uq_clima_punto_hora UNIQUE NULLS NOT DISTINCT (latitud, longitud, fecha, hora)
);

CREATE TABLE IF NOT EXISTS proyecto.fuente_dato (
    id_fuente                INT PRIMARY KEY NOT NULL,
    nombre_organismo         VARCHAR(100),
    pais_origen              VARCHAR(30),
    formato                  VARCHAR(20),
    url_oficial              VARCHAR(255),
    frecuencia_actualizacion VARCHAR(50)
);

-- JOIN semántico por país + año (sin FK directa por granularidad incompatible)
CREATE TABLE IF NOT EXISTS proyecto.indicador_who (
    id_indicador  SERIAL PRIMARY KEY,
    pais          VARCHAR(30),
    anio          INT CHECK (anio >= 2000 AND anio <= 2030),
    indicador     VARCHAR(60),
    valor         DECIMAL(10,4)
);

-- ------------------------------------------------------------
-- TABLA DE HECHOS
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS proyecto.accidentes (
    id_accidente   SERIAL PRIMARY KEY,
    -- Clave natural determinística (MD5) por registro de origen. Es la base de la
    -- idempotencia: el ETL hace UPSERT por clave_natural en vez de borrar+recargar.
    -- BR = md5('2|'+num_acidente); ES/UY = md5(id_fuente+'|'+hash de fila cruda)
    -- (DGT/UNASEV no traen ID confiable). Ver docs/refactor_idempotencia.md.
    clave_natural  CHAR(32) NOT NULL,
    fecha          DATE NOT NULL CHECK (fecha <= CURRENT_DATE),
    hora           TIME,
    tipo_accidente VARCHAR(200),
    gravedad       VARCHAR(20) CHECK (gravedad IN ('fatal', 'grave', 'leve', 'solo_danos')),
    latitud        DECIMAL(9,6),
    longitud       DECIMAL(9,6),
    id_ubicacion   INT REFERENCES proyecto.ubicacion(id_ubicacion),
    id_vehiculo    INT REFERENCES proyecto.vehiculo(id_vehiculo),
    id_clima       INT REFERENCES proyecto.condicion_climatica(id_clima),
    id_fuente      INT REFERENCES proyecto.fuente_dato(id_fuente),
    -- UNIQUE habilita el INSERT ... ON CONFLICT (clave_natural) DO UPDATE del ETL.
    CONSTRAINT uq_accidentes_clave UNIQUE (clave_natural)
);

-- ------------------------------------------------------------
-- TABLA CDC — Control de cargas incrementales
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS proyecto.cdc_control (
    id_cdc                SERIAL PRIMARY KEY,
    tabla_destino         VARCHAR(60)  NOT NULL,
    ultima_carga          TIMESTAMP    NOT NULL DEFAULT NOW(),
    registros_nuevos      INT          DEFAULT 0,
    registros_modificados INT          DEFAULT 0,
    modo_carga            VARCHAR(20)  CHECK (modo_carga IN ('full', 'incremental')),
    estado                VARCHAR(20)  CHECK (estado IN ('ok', 'error', 'running'))
);

-- ------------------------------------------------------------
-- TABLA DE RECHAZOS — Registros que no pasaron validación
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS proyecto.rechazados (
    id                  SERIAL PRIMARY KEY,
    motivo_rechazo      VARCHAR(100),
    fecha_procesamiento TIMESTAMP DEFAULT NOW(),
    datos_raw           TEXT
);

-- ------------------------------------------------------------
-- ÍNDICES para rendimiento analítico
-- ------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_accidentes_fecha
    ON proyecto.accidentes(fecha);

CREATE INDEX IF NOT EXISTS idx_accidentes_ubicacion
    ON proyecto.accidentes(id_ubicacion);

CREATE INDEX IF NOT EXISTS idx_accidentes_tipo
    ON proyecto.accidentes(tipo_accidente);

CREATE INDEX IF NOT EXISTS idx_accidentes_gravedad
    ON proyecto.accidentes(gravedad);

-- Índice compuesto para consultas temporales + geográficas (Q1, Q5, Q10)
CREATE INDEX IF NOT EXISTS idx_accidentes_fecha_ubicacion
    ON proyecto.accidentes(fecha, id_ubicacion);

-- Optimización §4.2.6 (EF) — Índice PARCIAL COVERING orientado a Q10 (COVID).
-- (fecha, id_ubicacion) cubre la ventana de análisis [2018-01-01, 2025-01-01):
--  · COVERING: incluye id_ubicacion ⇒ Index Only Scan (evita el heap de 9,3 M filas).
--  · PARCIAL: solo los años analizados ⇒ índice más chico que el total.
-- Requiere que Q10 use rangos de fecha SARGABLES (fecha >= … AND fecha < …) en
-- lugar de EXTRACT(YEAR FROM fecha) (no sargable). Evidencia antes/después:
-- mediana Q10 32,5 s → ~8,5 s (Seq Scan + sort en disco → Index Only Scan + HashAggregate).
CREATE INDEX IF NOT EXISTS idx_accidentes_fecha_covid
    ON proyecto.accidentes(fecha, id_ubicacion)
    WHERE fecha >= DATE '2018-01-01' AND fecha < DATE '2025-01-01';

-- Optimización §4.2.6 (EF) — Índice compuesto para distribución de gravedad por
-- país/fuente (Q2/Q6). gravedad='fatal' es selectiva ⇒ Index Only Scan sobre
-- (gravedad, id_fuente): "fatalidades por país" 32 s (Seq Scan) → ~0,2 s.
CREATE INDEX IF NOT EXISTS idx_accidentes_gravedad_fuente
    ON proyecto.accidentes(gravedad, id_fuente);

CREATE INDEX IF NOT EXISTS idx_accidentes_id_fuente
    ON proyecto.accidentes(id_fuente);

CREATE INDEX IF NOT EXISTS idx_ubicacion_pais
    ON proyecto.ubicacion(pais);

CREATE INDEX IF NOT EXISTS idx_ubicacion_region
    ON proyecto.ubicacion(region);

CREATE INDEX IF NOT EXISTS idx_vehiculo_tipo
    ON proyecto.vehiculo(tipo_vehiculo);

-- ------------------------------------------------------------
-- Datos semilla: fuentes de datos oficiales (estado objetivo)
-- ON CONFLICT DO UPDATE garantiza que una re-ejecución
-- actualice registros existentes (útil al migrar de PRF → RENAEST).
-- ------------------------------------------------------------

INSERT INTO proyecto.fuente_dato
    (id_fuente, nombre_organismo, pais_origen, formato, url_oficial, frecuencia_actualizacion)
VALUES
    (1, 'UNASEV',  'Uruguay', 'CSV',
     'https://unasev.gub.uy',
     'Anual'),
    (2, 'RENAEST', 'Brasil',  'CSV',
     'https://dados.transportes.gov.br/dataset/renaest',
     'Anual'),
    (3, 'DGT',     'España',  'XLSX',
     'https://www.dgt.es',
     'Anual')
ON CONFLICT (id_fuente) DO UPDATE
    SET nombre_organismo         = EXCLUDED.nombre_organismo,
        pais_origen              = EXCLUDED.pais_origen,
        formato                  = EXCLUDED.formato,
        url_oficial              = EXCLUDED.url_oficial,
        frecuencia_actualizacion = EXCLUDED.frecuencia_actualizacion;

-- ------------------------------------------------------------
-- VISTAS — Capa de acceso controlado (seguridad + analítica)
-- ------------------------------------------------------------

-- Vista principal: accidentes enriquecidos con ubicación geográfica.
CREATE OR REPLACE VIEW proyecto.v_accidentes_resumen AS
SELECT
    a.id_accidente,
    a.fecha,
    EXTRACT(YEAR  FROM a.fecha)::INT AS anio,
    EXTRACT(MONTH FROM a.fecha)::INT AS mes,
    a.hora,
    a.tipo_accidente,
    a.gravedad,
    u.pais,
    u.region,
    u.municipio
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion;

-- Vista Q1: evolución anual por país con variación interanual (LAG).
CREATE OR REPLACE VIEW proyecto.v_evolucion_anual AS
SELECT
    u.pais,
    EXTRACT(YEAR FROM a.fecha)::INT                                AS anio,
    COUNT(*)                                                       AS total_accidentes,
    LAG(COUNT(*)) OVER (PARTITION BY u.pais
                        ORDER BY EXTRACT(YEAR FROM a.fecha))       AS total_anio_anterior,
    ROUND(
        (COUNT(*) - LAG(COUNT(*)) OVER (
             PARTITION BY u.pais ORDER BY EXTRACT(YEAR FROM a.fecha)
        ))::NUMERIC
        / NULLIF(LAG(COUNT(*)) OVER (
             PARTITION BY u.pais ORDER BY EXTRACT(YEAR FROM a.fecha)
          ), 0) * 100, 2
    )                                                              AS variacion_pct
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(YEAR FROM a.fecha);

-- Vista Q2: distribución de gravedad por país y año.
CREATE OR REPLACE VIEW proyecto.v_gravedad_pais_anio AS
SELECT
    u.pais,
    EXTRACT(YEAR FROM a.fecha)::INT AS anio,
    a.gravedad,
    COUNT(*)                        AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(YEAR FROM a.fecha), a.gravedad;

-- Vista Q5: patrón estacional mensual.
CREATE OR REPLACE VIEW proyecto.v_distribucion_mensual AS
SELECT
    u.pais,
    EXTRACT(YEAR  FROM a.fecha)::INT AS anio,
    EXTRACT(MONTH FROM a.fecha)::INT AS mes,
    COUNT(*)                         AS total_accidentes
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(YEAR FROM a.fecha), EXTRACT(MONTH FROM a.fecha);

-- Vista Q7: tipos de accidente por país.
CREATE OR REPLACE VIEW proyecto.v_tipo_accidente_pais AS
SELECT
    u.pais,
    a.tipo_accidente,
    COUNT(*) AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, a.tipo_accidente;

-- Vista del estado del CDC (trazabilidad de cargas).
CREATE OR REPLACE VIEW proyecto.v_cdc_estado AS
SELECT
    id_cdc,
    tabla_destino,
    modo_carga,
    estado,
    registros_nuevos,
    registros_modificados,
    ultima_carga
FROM proyecto.cdc_control
ORDER BY id_cdc DESC;
