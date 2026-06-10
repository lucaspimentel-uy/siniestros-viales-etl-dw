"""
tests/test_idempotencia.py — §4.2.5 Idempotencia de carga
UTEC ITR Norte 2026

Verifica que la estrategia DELETE + INSERT produce el mismo estado final
sin importar cuántas veces se ejecute (propiedad fundamental del diseño del ETL).

Estrategia probada:
  - Insertar un lote sintético pequeño (k registros).
  - Verificar COUNT = k.
  - DELETE del mismo lote.
  - Reinsertar el mismo lote.
  - Verificar COUNT = k (no 2k).
  - ROLLBACK al finalizar — producción sin cambios.

Ejecutar:
  pytest tests/test_idempotencia.py -v
"""

import os
import datetime
import random
import pytest
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _env in [os.path.join(_ROOT, ".env"), "/app/config/.env", "/app/.env"]:
    if os.path.exists(_env):
        load_dotenv(_env)
        break

random.seed(42)

PG_WRITE = dict(
    host=os.getenv("POSTGRES_HOST", "localhost"),
    port=int(os.getenv("POSTGRES_PORT", 5432)),
    dbname=os.getenv("POSTGRES_DB", "siniestros_db"),
    user=os.getenv("PG_ETL_USER", "etl_user"),
    password=os.getenv("PG_ETL_PASSWORD", "etl_2026"),
    options="-c max_parallel_workers_per_gather=0",
)

PG_READ = dict(
    host=os.getenv("POSTGRES_HOST", "localhost"),
    port=int(os.getenv("POSTGRES_PORT", 5432)),
    dbname=os.getenv("POSTGRES_DB", "siniestros_db"),
    user=os.getenv("PG_DASHBOARD_USER", "dashboard_user"),
    password=os.getenv("PG_DASHBOARD_PASSWORD", "dash_2026"),
    options="-c max_parallel_workers_per_gather=0",
)

TIPO_IDEM = "TEST_IDEMPOTENCIA_LIDIA"
K = 6  # registros por "carga" de test
FECHA_TEST = datetime.date(2025, 10, 31)

# ─── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def pg_write():
    conn = psycopg2.connect(**PG_WRITE)
    conn.autocommit = False
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture(scope="module")
def pg_read():
    conn = psycopg2.connect(**PG_READ)
    conn.set_session(readonly=True, autocommit=True)
    yield conn
    conn.close()


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _scalar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def _construir_lote(id_ubicacion: int, id_vehiculo: int) -> list[tuple]:
    """Genera K tuplas de datos para accidentes con el marcador de test."""
    gravedades = ["fatal", "grave", "leve", "solo_danos"]
    return [
        (
            FECHA_TEST,
            f"{i % 24:02d}:00",
            TIPO_IDEM,
            gravedades[i % 4],
            round(-34.90 + i * 0.001, 6),
            round(-56.17 + i * 0.001, 6),
            id_ubicacion,
            id_vehiculo,
            1,
        )
        for i in range(K)
    ]


def _insertar_lote(cur, lote: list[tuple]) -> int:
    execute_values(
        cur,
        """
        INSERT INTO proyecto.accidentes
            (fecha, hora, tipo_accidente, gravedad, latitud, longitud,
             id_ubicacion, id_vehiculo, id_fuente)
        VALUES %s
        """,
        lote,
        page_size=len(lote),
    )
    return len(lote)


def _contar_marcados(cur) -> int:
    return _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_IDEM,))


def _eliminar_marcados(cur) -> int:
    cur.execute(
        "DELETE FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_IDEM,)
    )
    return cur.rowcount


# ─────────────────────────────────────────────────────────────────────────────
# Fixture de setup compartido (module-scope para evitar repetir la inserción)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def ids_dimensiones(pg_write):
    """Obtiene un id_ubicacion e id_vehiculo existentes para usar como FK."""
    cur = pg_write.cursor()
    cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
    id_ub = cur.fetchone()[0]
    cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
    id_veh = cur.fetchone()[0]
    cur.close()
    return id_ub, id_veh


# ─────────────────────────────────────────────────────────────────────────────
# 1. Línea base — marcador limpio antes del test
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_baseline_limpio(pg_read):
    """No debe existir el marcador TIPO_IDEM en producción antes de los tests."""
    cur = pg_read.cursor()
    n = _contar_marcados(cur)
    cur.close()
    assert n == 0, (
        f"El marcador '{TIPO_IDEM}' ya existe ({n} filas). "
        "Limpiar la BD antes de correr el test."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Primera carga — INSERT K registros
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_primera_carga(pg_write, ids_dimensiones):
    """Primera carga: INSERT K registros → COUNT debe ser K."""
    id_ub, id_veh = ids_dimensiones
    lote = _construir_lote(id_ub, id_veh)
    cur = pg_write.cursor()
    _insertar_lote(cur, lote)
    n = _contar_marcados(cur)
    cur.close()
    assert n == K, f"Primera carga: {n} registros insertados, esperado {K}"


# ─────────────────────────────────────────────────────────────────────────────
# 3. DELETE del lote
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_delete_lote(pg_write):
    """DELETE del lote de test → COUNT debe volver a 0."""
    cur = pg_write.cursor()
    eliminados = _eliminar_marcados(cur)
    n_post = _contar_marcados(cur)
    cur.close()
    assert eliminados == K, f"DELETE eliminó {eliminados} registros, esperado {K}"
    assert n_post == 0, f"Post-DELETE: quedan {n_post} registros (esperado 0)"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Segunda carga — idempotencia
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_segunda_carga_mismo_resultado(pg_write, ids_dimensiones):
    """
    Segunda carga con los mismos K registros → COUNT sigue siendo K (no 2K).
    Esta es la propiedad de idempotencia: DELETE + INSERT es idempotente.
    """
    id_ub, id_veh = ids_dimensiones
    lote = _construir_lote(id_ub, id_veh)  # mismo lote, misma semilla
    cur = pg_write.cursor()
    _insertar_lote(cur, lote)
    n = _contar_marcados(cur)
    cur.close()
    assert n == K, (
        f"Idempotencia fallida: segunda carga produjo {n} registros, "
        f"esperado {K} (no {2 * K})"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 5. Limpieza y ROLLBACK
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_rollback_y_produccion_intacta(pg_write, pg_read):
    """
    DELETE final del lote de test + ROLLBACK transacción completa.
    Verifica que el total de producción es exactamente 9.266.912.
    """
    cur = pg_write.cursor()
    eliminados = _eliminar_marcados(cur)
    cur.close()
    assert eliminados == K, f"Limpieza: eliminados {eliminados}, esperado {K}"

    # ROLLBACK: todas las operaciones de esta sesión se revierten
    pg_write.rollback()

    # Verificar producción intacta (lectura con usuario de solo lectura)
    cur_r = pg_read.cursor()
    total = _scalar(cur_r, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur_r.close()
    assert total == 9_266_912, (
        f"Producción alterada: {total:,} registros (esperado 9.266.912). "
        "El ROLLBACK no revirtió las operaciones."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 6. Idempotencia en MongoDB — replace_one no duplica documentos
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_mongo_upsert():
    """
    replace_one(upsert=True) con la misma clave no duplica documentos.
    Usa una clave compuesta {pais, fecha, tipo_accidente} con valor único de test.
    """
    from pymongo import MongoClient

    mongo_user = os.getenv("MONGO_DASHBOARD_USER", "dashboard_mongo")
    mongo_pwd  = os.getenv("MONGO_DASHBOARD_PASSWORD", "dash_mongo_2026")
    mongo_host = os.getenv("MONGO_HOST", "localhost")
    mongo_port = int(os.getenv("MONGO_PORT", 27017))
    mongo_db   = os.getenv("MONGO_DB", "siniestros_nosql")

    # Conexión de escritura: usar admin para este test
    admin_user = os.getenv("MONGO_USER", "mongo_admin")
    admin_pwd  = os.getenv("MONGO_PASSWORD", "mongo_pass_2026")
    uri = f"mongodb://{admin_user}:{admin_pwd}@{mongo_host}:{mongo_port}/?authSource=admin&directConnection=true"

    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    db = client[mongo_db]
    col = db["accidentes"]

    filtro = {
        "pais": "Uruguay",
        "fecha": datetime.datetime(2025, 10, 31),
        "tipo_accidente": TIPO_IDEM,
    }
    doc = {
        **filtro,
        "gravedad": "leve",
        "id_fuente": 1,
        "ubicacion": {"pais": "Uruguay"},
    }

    # Contar antes
    n_antes = col.count_documents(filtro)
    assert n_antes == 0, f"Documento de test ya existe ({n_antes}) — limpiar MongoDB"

    # Primera inserción
    col.replace_one(filtro, doc, upsert=True)
    n_1 = col.count_documents(filtro)
    assert n_1 == 1, f"Primera upsert: {n_1} documentos (esperado 1)"

    # Segunda inserción (idempotencia)
    col.replace_one(filtro, doc, upsert=True)
    n_2 = col.count_documents(filtro)
    assert n_2 == 1, (
        f"Idempotencia MongoDB fallida: {n_2} documentos tras 2 upserts (esperado 1)"
    )

    # Limpiar
    col.delete_one(filtro)
    n_final = col.count_documents(filtro)
    assert n_final == 0, "Limpieza MongoDB: documento no eliminado"

    client.close()
