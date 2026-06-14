-- ============================================================
-- VISTAS MATERIALIZADAS DE PRE-AGREGACIÓN — DASHBOARD
-- Proyecto LIDIA · UTEC ITR Norte 2026
-- ============================================================
-- Motivación (§4.2.6): las consultas analíticas Q1–Q10 tardan 15–42 s sobre
-- los 9 266 912 registros de la tabla de hechos (ejecución serial por la
-- restricción de /dev/shm del entorno Docker). Para la defensa en vivo y el
-- rendimiento percibido del dashboard, se pre-agregan los resultados en vistas
-- materializadas: cada Q pasa a ser una lectura de unas pocas filas (<100 ms).
--
-- Modelo de uso:
--   · Las crea el administrador/ETL (propietario: siniestros_user).
--   · El dashboard (rol `lector`, solo lectura) únicamente las CONSULTA.
--   · Se refrescan tras cada carga ETL (ver bloque REFRESH al final).
--
-- Ejecutar una vez:
--   docker exec -i siniestros_postgres psql -U siniestros_user -d siniestros_db \
--       < sql/vistas_dashboard.sql
--
-- Idempotente: DROP ... IF EXISTS antes de cada CREATE.
-- ============================================================

SET search_path TO proyecto, public;
SET max_parallel_workers_per_gather = 0;   -- coherente con el entorno (§4.2.6)

-- Roles configurables (portabilidad local ↔ server). Por defecto los de LOCAL.
-- En el server UTEC, override en la línea de comandos:
--   psql -v etl_role=siniestros_etl -v read_role=siniestros_lector -f sql/vistas_dashboard.sql
\if :{?etl_role}
\else
  \set etl_role etl_writer
\endif
\if :{?read_role}
\else
  \set read_role lector
\endif

-- ------------------------------------------------------------
-- 1) HECHOS POR PAÍS × AÑO  → base de Q1, Q2, Q10, WHO, Resumen y Calidad
--    Incluye buckets de gravedad y flags de cobertura (coords/clima) para no
--    re-escanear la tabla de hechos en otras páginas.
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_anio_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_anio_pais AS
SELECT u.pais,
       EXTRACT(YEAR FROM a.fecha)::int                          AS anio,
       COUNT(*)                                                 AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal')             AS fatal,
       COUNT(*) FILTER (WHERE a.gravedad = 'grave')             AS grave,
       COUNT(*) FILTER (WHERE a.gravedad = 'leve')              AS leve,
       COUNT(*) FILTER (WHERE a.gravedad = 'solo_danos')        AS solo_danos,
       COUNT(*) FILTER (WHERE a.gravedad IS NOT NULL)           AS con_gravedad,
       COUNT(a.id_clima)                                        AS con_clima,
       COUNT(*) FILTER (WHERE a.latitud IS NOT NULL
                          AND a.longitud IS NOT NULL)           AS con_coords
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(YEAR FROM a.fecha)::int;
CREATE UNIQUE INDEX ix_mv_acc_anio_pais ON proyecto.mv_acc_anio_pais (pais, anio);

-- ------------------------------------------------------------
-- 2) POR PAÍS × MES  → Q5 (estacionalidad)
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_mes_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_mes_pais AS
SELECT u.pais,
       EXTRACT(MONTH FROM a.fecha)::int AS mes,
       COUNT(*)                         AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(MONTH FROM a.fecha)::int;
CREATE UNIQUE INDEX ix_mv_acc_mes_pais ON proyecto.mv_acc_mes_pais (pais, mes);

-- ------------------------------------------------------------
-- 3) POR PAÍS × DÍA DE SEMANA  → Q4
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_dia_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_dia_pais AS
SELECT u.pais,
       EXTRACT(DOW FROM a.fecha)::int               AS num_dia,
       TO_CHAR(a.fecha, 'Dy')                       AS dia,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais, EXTRACT(DOW FROM a.fecha)::int, TO_CHAR(a.fecha, 'Dy');
CREATE UNIQUE INDEX ix_mv_acc_dia_pais ON proyecto.mv_acc_dia_pais (pais, num_dia);

-- ------------------------------------------------------------
-- 4) POR PAÍS × HORA  → Q3 (franja horaria)
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_hora_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_hora_pais AS
SELECT u.pais,
       EXTRACT(HOUR FROM a.hora)::int               AS hora,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
WHERE a.hora IS NOT NULL
GROUP BY u.pais, EXTRACT(HOUR FROM a.hora)::int;
CREATE UNIQUE INDEX ix_mv_acc_hora_pais ON proyecto.mv_acc_hora_pais (pais, hora);

-- ------------------------------------------------------------
-- 5) POR PAÍS × TIPO DE SINIESTRO  → Q7
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_tipo_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_tipo_pais AS
SELECT u.pais,
       a.tipo_accidente,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
WHERE a.tipo_accidente IS NOT NULL
GROUP BY u.pais, a.tipo_accidente;
CREATE UNIQUE INDEX ix_mv_acc_tipo_pais ON proyecto.mv_acc_tipo_pais (pais, tipo_accidente);

-- ------------------------------------------------------------
-- 6) POR PAÍS × REGIÓN  → Q6 (top regiones)
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_region_pais CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_region_pais AS
SELECT u.pais,
       u.region,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
WHERE u.region IS NOT NULL
GROUP BY u.pais, u.region;
CREATE UNIQUE INDEX ix_mv_acc_region_pais ON proyecto.mv_acc_region_pais (pais, region);

-- ------------------------------------------------------------
-- 7) CLIMA — LLUVIA vs SECO  → Q8
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_clima_lluvia CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_clima_lluvia AS
SELECT u.pais,
       CASE WHEN c.precipitacion_mm > 0 THEN 'Con lluvia' ELSE 'Sin lluvia' END AS condicion,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u           ON a.id_ubicacion = u.id_ubicacion
JOIN proyecto.condicion_climatica c ON a.id_clima     = c.id_clima
GROUP BY u.pais, (CASE WHEN c.precipitacion_mm > 0 THEN 'Con lluvia' ELSE 'Sin lluvia' END);
CREATE UNIQUE INDEX ix_mv_acc_clima_lluvia ON proyecto.mv_acc_clima_lluvia (pais, condicion);

-- ------------------------------------------------------------
-- 8) CLIMA — ESTADO CLIMÁTICO  → Q8
-- ------------------------------------------------------------
DROP MATERIALIZED VIEW IF EXISTS proyecto.mv_acc_clima_estado CASCADE;
CREATE MATERIALIZED VIEW proyecto.mv_acc_clima_estado AS
SELECT u.pais,
       c.estado_climatico,
       COUNT(*)                                     AS total,
       COUNT(*) FILTER (WHERE a.gravedad = 'fatal') AS fatal
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u           ON a.id_ubicacion = u.id_ubicacion
JOIN proyecto.condicion_climatica c ON a.id_clima     = c.id_clima
WHERE c.estado_climatico IS NOT NULL
GROUP BY u.pais, c.estado_climatico;
CREATE UNIQUE INDEX ix_mv_acc_clima_estado ON proyecto.mv_acc_clima_estado (pais, estado_climatico);

-- ------------------------------------------------------------
-- PERMISOS — el rol `lector` (dashboard_user) debe poder SELECT.
-- (GRANT explícito por objeto: ON ALL TABLES no cubre matviews de forma
--  garantizada entre versiones de PostgreSQL.)
-- ------------------------------------------------------------
GRANT SELECT ON
    proyecto.mv_acc_anio_pais,
    proyecto.mv_acc_mes_pais,
    proyecto.mv_acc_dia_pais,
    proyecto.mv_acc_hora_pais,
    proyecto.mv_acc_tipo_pais,
    proyecto.mv_acc_region_pais,
    proyecto.mv_acc_clima_lluvia,
    proyecto.mv_acc_clima_estado
TO :"read_role";

-- ------------------------------------------------------------
-- PROPIETARIO — el ETL (rol etl_writer) debe poder REFRESH.
-- REFRESH MATERIALIZED VIEW exige ser dueño; etl_user es miembro de etl_writer
-- (INHERIT) → al ser etl_writer el dueño, el ETL puede refrescarlas tras cada
-- carga (refrescar_matviews en loader_postgres). El dashboard sigue leyendo
-- como `lector` vía el GRANT SELECT de arriba.
-- ------------------------------------------------------------
ALTER MATERIALIZED VIEW proyecto.mv_acc_anio_pais     OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_mes_pais      OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_dia_pais      OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_hora_pais     OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_tipo_pais     OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_region_pais   OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_clima_lluvia  OWNER TO :"etl_role";
ALTER MATERIALIZED VIEW proyecto.mv_acc_clima_estado  OWNER TO :"etl_role";

-- ============================================================
-- REFRESCO TRAS CARGA ETL
-- ============================================================
-- Como cada matview tiene un índice UNIQUE, se puede refrescar sin bloquear
-- las lecturas del dashboard usando CONCURRENTLY:
--
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_anio_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_mes_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_dia_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_hora_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_tipo_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_region_pais;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_clima_lluvia;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY proyecto.mv_acc_clima_estado;
-- ============================================================
