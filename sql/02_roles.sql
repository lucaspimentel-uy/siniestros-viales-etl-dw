-- ============================================================
-- ROLES Y USUARIOS — Seguridad PostgreSQL
-- Proyecto LIDIA | UTEC ITR Norte 2026
-- ============================================================
-- IMPORTANTE: Ejecutar conectado como superusuario (local: siniestros_user;
-- server UTEC: grp04). Idempotente: usa DO $$ ... END $$ para no fallar si los
-- roles/usuarios ya existen.
-- ============================================================
-- Nombre de la BD configurable (para el GRANT CONNECT). Default = local.
-- En el server: psql -v dbname=grp04db -f sql/02_roles.sql
\if :{?dbname}
\else
  \set dbname siniestros_db
\endif

-- ------------------------------------------------------------
-- 1. ROLES (sin LOGIN — agrupan permisos)
-- ------------------------------------------------------------

-- Rol de solo lectura: para el dashboard Streamlit
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lector') THEN
        CREATE ROLE lector NOLOGIN;
    END IF;
END
$$;

-- Rol de escritura ETL: hereda lector + puede insertar/actualizar/borrar
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'etl_writer') THEN
        CREATE ROLE etl_writer NOLOGIN;
    END IF;
END
$$;

-- Rol administrador: control total sobre el esquema
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'admin_siniestros') THEN
        CREATE ROLE admin_siniestros NOLOGIN;
    END IF;
END
$$;

-- ------------------------------------------------------------
-- 2. PERMISOS EN SCHEMA
-- ------------------------------------------------------------

-- lector puede usar el esquema y consultar todas las tablas
GRANT USAGE ON SCHEMA proyecto TO lector;
GRANT SELECT ON ALL TABLES IN SCHEMA proyecto TO lector;
ALTER DEFAULT PRIVILEGES IN SCHEMA proyecto
    GRANT SELECT ON TABLES TO lector;

-- etl_writer hereda lector + puede modificar datos
GRANT lector TO etl_writer;
GRANT INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA proyecto TO etl_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA proyecto TO etl_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA proyecto
    GRANT INSERT, UPDATE, DELETE, TRUNCATE ON TABLES TO etl_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA proyecto
    GRANT USAGE, SELECT ON SEQUENCES TO etl_writer;

-- admin_siniestros hereda etl_writer + control total de schema
GRANT etl_writer TO admin_siniestros;
GRANT ALL PRIVILEGES ON SCHEMA proyecto TO admin_siniestros;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA proyecto TO admin_siniestros;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA proyecto TO admin_siniestros;
ALTER DEFAULT PRIVILEGES IN SCHEMA proyecto
    GRANT ALL ON TABLES TO admin_siniestros;
ALTER DEFAULT PRIVILEGES IN SCHEMA proyecto
    GRANT ALL ON SEQUENCES TO admin_siniestros;

-- ------------------------------------------------------------
-- 3. USUARIOS CONCRETOS (con LOGIN)
-- ------------------------------------------------------------

-- dashboard_user: solo lectura (Streamlit)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dashboard_user') THEN
        CREATE USER dashboard_user WITH PASSWORD 'dash_2026' CONNECTION LIMIT 10;
    END IF;
END
$$;
GRANT lector TO dashboard_user;

-- etl_user: lectura + escritura (pipeline ETL)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'etl_user') THEN
        CREATE USER etl_user WITH PASSWORD 'etl_2026' CONNECTION LIMIT 5;
    END IF;
END
$$;
GRANT etl_writer TO etl_user;

-- Acceso a la base de datos para los nuevos usuarios
GRANT CONNECT ON DATABASE :"dbname" TO dashboard_user;
GRANT CONNECT ON DATABASE :"dbname" TO etl_user;

-- ------------------------------------------------------------
-- 4. VERIFICACIÓN
-- ------------------------------------------------------------

-- Mostrar la jerarquía de roles creada
SELECT
    r.rolname                                           AS rol,
    r.rolcanlogin                                       AS puede_loguearse,
    ARRAY_AGG(m.rolname ORDER BY m.rolname)             AS miembro_de
FROM pg_roles r
LEFT JOIN pg_auth_members am ON am.member = r.oid
LEFT JOIN pg_roles m         ON m.oid = am.roleid
WHERE r.rolname IN ('lector', 'etl_writer', 'admin_siniestros',
                    'dashboard_user', 'etl_user', 'replicator')
GROUP BY r.rolname, r.rolcanlogin
ORDER BY r.rolname;

-- ------------------------------------------------------------
-- 5. USUARIO DE REPLICACIÓN (WAL Streaming)
-- ------------------------------------------------------------

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') THEN
        CREATE USER replicator
            WITH PASSWORD 'Repl1c4t0r_2026!'
            REPLICATION
            LOGIN
            CONNECTION LIMIT 3;
    END IF;
END
$$;

-- El usuario replicator solo necesita acceso de replicación.
-- No se le otorgan permisos sobre el esquema proyecto.
-- La contraseña también está en .env como REPLICATION_PASSWORD.
