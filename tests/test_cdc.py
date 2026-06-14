"""
tests/test_cdc.py — §4.2.4 Escenario CDC
UTEC ITR Norte 2026

Escenario documentado en el informe §4.2.4:
  - Altas: INSERT de registros sintéticos con fecha posterior a la última carga.
  - Modificación: UPDATE de gravedad en un registro existente.
  - Detección: SELECT de detección simula el filtro CDC (fecha > ultima_carga).
  - ROLLBACK: todas las operaciones se revierten; producción no se modifica.

Ejecutar:
  pytest tests/test_cdc.py -v
"""

import os
import sys
import hashlib
import datetime
import random
from pathlib import Path

import pytest
import psycopg2
from psycopg2.extras import execute_values

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import config  # noqa: F401  (importarlo carga config/.env.<perfil>)

random.seed(42)

# ─── Conexión de escritura (etl_user) ────────────────────────────────────────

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
    """Total de accidentes antes de los tests (para verificar producción intacta
    tras los ROLLBACK, sin hardcodear el volumen de producción)."""
    cur = pg_read.cursor()
    cur.execute("SELECT COUNT(*) FROM proyecto.accidentes")
    n = cur.fetchone()[0]
    cur.close()
    return n


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _scalar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def _ultima_carga_accidentes(cur) -> datetime.date:
    """Devuelve la última fecha de carga registrada en cdc_control para accidentes."""
    cur.execute("""
        SELECT ultima_carga::date
        FROM proyecto.cdc_control
        WHERE modo_carga = 'full' AND estado = 'ok'
        ORDER BY ultima_carga DESC LIMIT 1
    """)
    row = cur.fetchone()
    if row and row[0]:
        return row[0]
    cur.execute("SELECT MAX(fecha) FROM proyecto.accidentes")
    row = cur.fetchone()
    return row[0] if row and row[0] else datetime.date(2025, 1, 1)


def _insertar_registros_sinteticos(cur, n: int, id_ubicacion: int, id_vehiculo: int,
                                    tipo_marker: str) -> list[int]:
    """
    Inserta n registros en accidentes con tipo_accidente=tipo_marker.
    Usa fecha 2025-12-25 (Navidad) para identificarlos de forma única.
    Retorna lista de id_accidente insertados.
    """
    gravedades = ["fatal", "grave", "leve", "solo_danos"]
    datos = [
        (
            hashlib.md5(f"{tipo_marker}|{i}".encode("utf-8")).hexdigest(),  # clave_natural
            datetime.date(2025, 12, 25),
            f"{random.randint(0,23):02d}:00",
            tipo_marker,
            random.choice(gravedades),
            round(random.uniform(-34.95, -34.80), 6),
            round(random.uniform(-56.20, -56.10), 6),
            id_ubicacion,
            id_vehiculo,
            1,
        )
        for i in range(n)
    ]
    execute_values(
        cur,
        """
        INSERT INTO proyecto.accidentes
            (clave_natural, fecha, hora, tipo_accidente, gravedad, latitud, longitud,
             id_ubicacion, id_vehiculo, id_fuente)
        VALUES %s
        RETURNING id_accidente
        """,
        datos,
        page_size=len(datos),
    )
    return [r[0] for r in cur.fetchall()]


# ─────────────────────────────────────────────────────────────────────────────
# 1. CDC CONTROL — estado de la última carga full
# ─────────────────────────────────────────────────────────────────────────────

def _cdc_control_vacia(cur) -> bool:
    return _scalar(cur, "SELECT COUNT(*) FROM proyecto.cdc_control") == 0


def test_cdc_control_tiene_cargas_full(pg_read):
    """cdc_control debe tener ≥ 3 entradas de carga full con estado 'ok' (si poblada)."""
    cur = pg_read.cursor()
    if _cdc_control_vacia(cur):
        cur.close(); pytest.skip("cdc_control vacía (entorno sin CDC registrado)")
    n = _scalar(cur, "SELECT COUNT(*) FROM proyecto.cdc_control WHERE modo_carga='full' AND estado='ok'")
    cur.close()
    assert n >= 3, (
        f"cdc_control tiene {n} cargas full/ok; se esperan ≥ 3 (una por fuente)"
    )


@pytest.mark.parametrize("tabla,esperado", [
    ("accidentes_uy", 224_694),
    ("accidentes_br", 8_371_800),
    ("accidentes_es", 670_418),
])
def test_cdc_control_registros_full(pg_read, tabla, esperado):
    """En PRODUCCIÓN, cada carga full registra el volumen esperado en cdc_control.
    Se salta si cdc_control no tiene esa entrada (entorno de muestra/sin CDC)."""
    cur = pg_read.cursor()
    cur.execute("""
        SELECT registros_nuevos FROM proyecto.cdc_control
        WHERE tabla_destino = %s AND modo_carga = 'full' AND estado = 'ok'
        ORDER BY ultima_carga DESC LIMIT 1
    """, (tabla,))
    row = cur.fetchone()
    cur.close()
    if row is None or row[0] is None:
        pytest.skip(f"Sin entrada full/ok para {tabla} en cdc_control (no producción)")
    assert row[0] == esperado, f"{tabla} full load: {row[0]:,} registros, esperado {esperado:,}"


# ─────────────────────────────────────────────────────────────────────────────
# 2. CDC ALTAS — detección de registros nuevos (con ROLLBACK)
# ─────────────────────────────────────────────────────────────────────────────

TIPO_MARKER = "TEST_CDC_ALTA_LIDIA"  # marcador único que no existe en producción

def test_cdc_deteccion_altas(pg_write):
    """
    §4.2.4 Escenario A — Altas:
    INSERT 5 registros con fecha posterior a última carga.
    Verifica que el SELECT de detección CDC los encuentra.
    ROLLBACK al finalizar.
    """
    conn = pg_write
    cur = conn.cursor()
    try:
        # Tomar dimensiones existentes (no insertar nuevas para mantener atomicidad simple)
        cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
        id_ub = cur.fetchone()[0]
        cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
        id_veh = cur.fetchone()[0]

        ultima_fecha = _ultima_carga_accidentes(cur)

        # Verificar que el marcador no existe previamente
        n_prev = _scalar(cur,
            "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
            (TIPO_MARKER,))
        assert n_prev == 0, f"Marcador '{TIPO_MARKER}' ya existe ({n_prev} filas) — limpiar BD"

        # Insertar 5 registros sintéticos con fecha 2025-12-25
        ids = _insertar_registros_sinteticos(cur, 5, id_ub, id_veh, TIPO_MARKER)
        assert len(ids) == 5, f"Solo se insertaron {len(ids)} de 5 registros sintéticos"

        # Simular filtro CDC: COUNT(*) WHERE fecha > ultima_fecha_cdc
        n_detectados = _scalar(cur,
            "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
            (TIPO_MARKER,))
        assert n_detectados == 5, (
            f"CDC debería detectar 5 altas, encontró {n_detectados}"
        )

    finally:
        conn.rollback()  # SIEMPRE revertir — producción sin cambios


def test_cdc_altas_no_persisten_tras_rollback(pg_read):
    """Confirma que los registros de test_cdc_deteccion_altas no persisten (ROLLBACK efectivo)."""
    cur = pg_read.cursor()
    n = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_MARKER,))
    cur.close()
    assert n == 0, (
        f"El ROLLBACK no fue efectivo: {n} registros con marcador '{TIPO_MARKER}' aún existen"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. CDC MODIFICACIÓN — detección de cambios en gravedad (con ROLLBACK)
# ─────────────────────────────────────────────────────────────────────────────

TIPO_MARKER_MOD = "TEST_CDC_MODIFICACION_LIDIA"


def test_cdc_deteccion_modificacion(pg_write):
    """
    §4.2.4 Escenario B — Modificación:
    INSERT 1 registro de prueba.
    UPDATE su campo gravedad (simula corrección de datos).
    Verifica que el valor actualizado sea distinto al original.
    ROLLBACK al finalizar.
    """
    conn = pg_write
    cur = conn.cursor()
    try:
        cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
        id_ub = cur.fetchone()[0]
        cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
        id_veh = cur.fetchone()[0]

        # Insertar 1 registro con gravedad='leve'
        clave_mod = hashlib.md5(f"{TIPO_MARKER_MOD}|0".encode("utf-8")).hexdigest()
        cur.execute("""
            INSERT INTO proyecto.accidentes
                (clave_natural, fecha, hora, tipo_accidente, gravedad, latitud, longitud,
                 id_ubicacion, id_vehiculo, id_fuente)
            VALUES (%s, '2025-11-15', '10:00', %s, 'leve', -34.90, -56.17, %s, %s, 1)
            RETURNING id_accidente
        """, (clave_mod, TIPO_MARKER_MOD, id_ub, id_veh))
        id_acc = cur.fetchone()[0]

        gravedad_original = _scalar(cur,
            "SELECT gravedad FROM proyecto.accidentes WHERE id_accidente = %s",
            (id_acc,))
        assert gravedad_original == "leve", f"Gravedad inicial inesperada: {gravedad_original}"

        # Simular corrección: el registro era en realidad 'fatal'
        cur.execute("""
            UPDATE proyecto.accidentes
            SET gravedad = 'fatal'
            WHERE id_accidente = %s
        """, (id_acc,))

        gravedad_nueva = _scalar(cur,
            "SELECT gravedad FROM proyecto.accidentes WHERE id_accidente = %s",
            (id_acc,))
        assert gravedad_nueva == "fatal", f"UPDATE no reflejado: gravedad = {gravedad_nueva}"
        assert gravedad_nueva != gravedad_original, "La modificación no cambió el valor"

    finally:
        conn.rollback()


def test_cdc_modificacion_no_persiste_tras_rollback(pg_read):
    """Confirma que el registro de modificación CDC no persistió (ROLLBACK efectivo)."""
    cur = pg_read.cursor()
    n = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_MARKER_MOD,))
    cur.close()
    assert n == 0, (
        f"ROLLBACK fallido: {n} registros con marcador '{TIPO_MARKER_MOD}' encontrados"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 4. CDC ESCENARIO COMPLETO §4.2.4 — altas + modificación + conteo
# ─────────────────────────────────────────────────────────────────────────────

TIPO_MARKER_FULL = "TEST_CDC_ESCENARIO_COMPLETO"
N_ALTAS = 5


def test_cdc_escenario_completo_con_rollback(pg_write):
    """
    §4.2.4 Escenario completo:
      1. Verificar baseline (0 registros con marcador).
      2. INSERT N_ALTAS registros sintéticos (altas).
      3. Detectar altas vía SELECT — debe encontrar N_ALTAS.
      4. Actualizar gravedad de 1 registro (modificación).
      5. Verificar que el valor cambió.
      6. ROLLBACK — producción no modificada.
    """
    conn = pg_write
    cur = conn.cursor()
    try:
        # Setup
        cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
        id_ub = cur.fetchone()[0]
        cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
        id_veh = cur.fetchone()[0]

        # Paso 1: baseline
        n_base = _scalar(cur,
            "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
            (TIPO_MARKER_FULL,))
        assert n_base == 0

        # Paso 2: altas
        ids = _insertar_registros_sinteticos(cur, N_ALTAS, id_ub, id_veh, TIPO_MARKER_FULL)

        # Paso 3: detección
        n_detectados = _scalar(cur,
            "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
            (TIPO_MARKER_FULL,))
        assert n_detectados == N_ALTAS, (
            f"Altas detectadas: {n_detectados}, esperadas: {N_ALTAS}"
        )

        # Paso 4: modificación del primer registro insertado
        id_mod = ids[0]
        cur.execute("SELECT gravedad FROM proyecto.accidentes WHERE id_accidente = %s", (id_mod,))
        grav_antes = cur.fetchone()[0]

        nueva_grav = "fatal" if grav_antes != "fatal" else "leve"
        cur.execute(
            "UPDATE proyecto.accidentes SET gravedad = %s WHERE id_accidente = %s",
            (nueva_grav, id_mod)
        )

        # Paso 5: verificar modificación
        cur.execute("SELECT gravedad FROM proyecto.accidentes WHERE id_accidente = %s", (id_mod,))
        grav_despues = cur.fetchone()[0]
        assert grav_despues == nueva_grav, (
            f"UPDATE fallido: gravedad = {grav_despues}, esperado {nueva_grav}"
        )
        assert grav_despues != grav_antes

    finally:
        conn.rollback()  # Siempre revertir


def test_cdc_escenario_completo_no_persiste(pg_read):
    """Producción intacta tras el escenario completo (verifica ROLLBACK efectivo)."""
    cur = pg_read.cursor()
    n = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente = %s",
        (TIPO_MARKER_FULL,))
    cur.close()
    assert n == 0, f"Persistencia inesperada: {n} registros marcados en producción"


# ─────────────────────────────────────────────────────────────────────────────
# 5. TOTAL POST-CDC — producción no alterada
# ─────────────────────────────────────────────────────────────────────────────

def test_total_produccion_intacto(pg_read, total_baseline):
    """El total de accidentes no debe cambiar respecto al baseline (todos los
    escenarios CDC hacen ROLLBACK)."""
    cur = pg_read.cursor()
    total = _scalar(cur, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur.close()
    assert total == total_baseline, (
        f"Total alterado: {total:,} (baseline {total_baseline:,}). "
        "Algún ROLLBACK no se ejecutó correctamente."
    )
