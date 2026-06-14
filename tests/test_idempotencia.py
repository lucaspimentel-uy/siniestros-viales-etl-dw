"""
tests/test_idempotencia.py — §4.2.5 Idempotencia de carga (modelo nuevo: UPSERT)
UTEC ITR Norte 2026

Desde el refactor de idempotencia (docs/refactor_idempotencia.md) la idempotencia
NO recae en "borrar y recargar", sino en **UPSERT por clave natural**:
  PostgreSQL → INSERT ... ON CONFLICT (clave_natural) DO UPDATE
  MongoDB    → replace_one({clave_natural}, ..., upsert=True)

Estrategia probada (aislada con transacción + ROLLBACK, sin tocar producción):
  - UPSERT de un lote sintético de K registros con clave_natural única.
  - Verificar COUNT = K.
  - UPSERT del MISMO lote otra vez → COUNT sigue siendo K (no 2K).  ← idempotencia
  - UPSERT del lote con un campo modificado → COUNT sigue K y el valor se actualiza.
  - ROLLBACK al finalizar — producción sin cambios.

Ejecutar:
  pytest tests/test_idempotencia.py -v
"""

import os
import sys
import hashlib
import datetime
from pathlib import Path

import pytest
import psycopg2
from psycopg2.extras import execute_values

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import config  # noqa: F401  (importarlo carga config/.env.<perfil>)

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


def _clave(i: int) -> str:
    """Clave natural determinística de test (32 chars, prefijo de marcador)."""
    return hashlib.md5(f"IDEMTEST|{TIPO_IDEM}|{i}".encode("utf-8")).hexdigest()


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


@pytest.fixture(scope="module")
def total_baseline(pg_read):
    """Total de accidentes ANTES de cualquier escritura de test (para verificar
    que el ROLLBACK deja producción intacta, sin hardcodear el volumen)."""
    cur = pg_read.cursor()
    cur.execute("SELECT COUNT(*) FROM proyecto.accidentes")
    n = cur.fetchone()[0]
    cur.close()
    return n


@pytest.fixture(scope="module")
def ids_dimensiones(pg_write):
    """Obtiene un id_ubicacion e id_vehiculo existentes para usar como FK."""
    cur = pg_write.cursor()
    cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
    row_ub = cur.fetchone()
    cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
    row_veh = cur.fetchone()
    cur.close()
    if not row_ub or not row_veh:
        pytest.skip("Sin dimensiones cargadas (BD vacía) — correr el ETL primero")
    return row_ub[0], row_veh[0]


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _scalar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def _construir_lote(id_ubicacion, id_vehiculo, gravedad_fija=None):
    """K tuplas para UPSERT en accidentes, con clave_natural única y marcador."""
    gravedades = ["fatal", "grave", "leve", "solo_danos"]
    return [
        (
            _clave(i),
            FECHA_TEST,
            f"{i % 24:02d}:00",
            TIPO_IDEM,
            gravedad_fija or gravedades[i % 4],
            round(-34.90 + i * 0.001, 6),
            round(-56.17 + i * 0.001, 6),
            id_ubicacion,
            id_vehiculo,
            1,
        )
        for i in range(K)
    ]


def _upsert_lote(cur, lote):
    """UPSERT por clave_natural — el mismo mecanismo que usa el loader real."""
    execute_values(
        cur,
        """
        INSERT INTO proyecto.accidentes
            (clave_natural, fecha, hora, tipo_accidente, gravedad, latitud, longitud,
             id_ubicacion, id_vehiculo, id_fuente)
        VALUES %s
        ON CONFLICT (clave_natural) DO UPDATE SET
            gravedad       = EXCLUDED.gravedad,
            tipo_accidente = EXCLUDED.tipo_accidente
        """,
        lote,
        page_size=len(lote),
    )


def _contar_marcados(cur) -> int:
    return _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_IDEM,))


# ─────────────────────────────────────────────────────────────────────────────
# 1. Línea base — marcador limpio antes del test
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_baseline_limpio(pg_read):
    """No debe existir el marcador TIPO_IDEM antes de los tests."""
    cur = pg_read.cursor()
    n = _contar_marcados(cur)
    cur.close()
    assert n == 0, (
        f"El marcador '{TIPO_IDEM}' ya existe ({n} filas). Limpiar la BD."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Primera carga — UPSERT de K registros
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_primera_carga(pg_write, ids_dimensiones):
    """Primera carga: UPSERT K registros → COUNT debe ser K."""
    id_ub, id_veh = ids_dimensiones
    cur = pg_write.cursor()
    _upsert_lote(cur, _construir_lote(id_ub, id_veh))
    n = _contar_marcados(cur)
    cur.close()
    assert n == K, f"Primera carga: {n} registros, esperado {K}"


# ─────────────────────────────────────────────────────────────────────────────
# 3. Segunda carga IDÉNTICA — idempotencia (propiedad central)
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_segunda_carga_no_duplica(pg_write, ids_dimensiones):
    """
    UPSERT del MISMO lote otra vez → COUNT sigue siendo K (no 2K).
    Esta es la idempotencia por clave natural: NO hace falta borrar antes.
    """
    id_ub, id_veh = ids_dimensiones
    cur = pg_write.cursor()
    _upsert_lote(cur, _construir_lote(id_ub, id_veh))  # mismo lote, mismas claves
    n = _contar_marcados(cur)
    cur.close()
    assert n == K, (
        f"Idempotencia fallida: segunda carga produjo {n} registros, "
        f"esperado {K} (no {2 * K})"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. UPSERT con modificación — actualiza en sitio, no duplica
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_upsert_actualiza_sin_duplicar(pg_write, ids_dimensiones):
    """
    UPSERT del lote con la gravedad cambiada → COUNT sigue K y el valor se
    actualiza (DO UPDATE). Demuestra que el upsert reconcilia, no acumula.
    """
    id_ub, id_veh = ids_dimensiones
    cur = pg_write.cursor()
    _upsert_lote(cur, _construir_lote(id_ub, id_veh, gravedad_fija="fatal"))
    n = _contar_marcados(cur)
    distintas_grav = _scalar(cur,
        "SELECT COUNT(DISTINCT gravedad) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_IDEM,))
    todas_fatal = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s AND gravedad = 'fatal'",
        (TIPO_IDEM,))
    cur.close()
    assert n == K, f"Upsert con modificación cambió el conteo: {n} (esperado {K})"
    assert distintas_grav == 1 and todas_fatal == K, (
        "El DO UPDATE no actualizó la gravedad de los K registros a 'fatal'"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 5. Limpieza, ROLLBACK y producción intacta
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_rollback_y_produccion_intacta(pg_write, pg_read, total_baseline):
    """DELETE del lote + ROLLBACK; el total de accidentes queda igual al baseline."""
    cur = pg_write.cursor()
    cur.execute("DELETE FROM proyecto.accidentes WHERE tipo_accidente = %s", (TIPO_IDEM,))
    cur.close()
    pg_write.rollback()

    cur_r = pg_read.cursor()
    total = _scalar(cur_r, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur_r.close()
    assert total == total_baseline, (
        f"Producción alterada: {total:,} (baseline {total_baseline:,}). "
        "El ROLLBACK no revirtió las operaciones."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 6. Idempotencia en MongoDB — replace_one por clave_natural no duplica
# ─────────────────────────────────────────────────────────────────────────────

def test_idempotencia_mongo_upsert_clave_natural():
    """
    replace_one(upsert=True) filtrando por clave_natural no duplica documentos,
    y un segundo upsert con un campo cambiado actualiza en sitio.
    """
    from pymongo import MongoClient

    mongo_host = os.getenv("MONGO_HOST", "localhost")
    mongo_port = int(os.getenv("MONGO_PORT", 27017))
    mongo_db   = os.getenv("MONGO_DB", "siniestros_nosql")
    admin_user = os.getenv("MONGO_USER", "mongo_admin")
    admin_pwd  = os.getenv("MONGO_PASSWORD", "mongo_pass_2026")
    uri = (f"mongodb://{admin_user}:{admin_pwd}@{mongo_host}:{mongo_port}"
           f"/?authSource=admin&directConnection=true")

    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    col = client[mongo_db]["accidentes"]

    clave = _clave(999)
    filtro = {"clave_natural": clave}
    doc = {
        "clave_natural": clave,
        "pais": "Uruguay",
        "fecha": datetime.datetime(2025, 10, 31),
        "tipo_accidente": TIPO_IDEM,
        "gravedad": "leve",
        "id_fuente": 1,
        "ubicacion": {"pais": "Uruguay"},
    }

    try:
        assert col.count_documents(filtro) == 0, "Documento de test ya existe — limpiar MongoDB"

        col.replace_one(filtro, doc, upsert=True)
        assert col.count_documents(filtro) == 1, "Primera upsert: esperado 1 documento"

        # Segunda upsert idéntica → sigue 1 (idempotencia)
        col.replace_one(filtro, doc, upsert=True)
        assert col.count_documents(filtro) == 1, "Idempotencia Mongo fallida: 2 upserts → >1 doc"

        # Upsert con cambio → sigue 1, valor actualizado
        col.replace_one(filtro, {**doc, "gravedad": "fatal"}, upsert=True)
        assert col.count_documents(filtro) == 1, "Upsert con cambio duplicó el documento"
        actual = col.find_one(filtro)
        assert actual["gravedad"] == "fatal", "El replace_one no actualizó la gravedad"
    finally:
        col.delete_many(filtro)
        client.close()
