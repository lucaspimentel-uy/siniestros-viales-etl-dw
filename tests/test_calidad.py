"""
tests/test_calidad.py — Suite de calidad de datos para el pipeline LIDIA
UTEC ITR Norte 2026

Cubre las 4 dimensiones de calidad definidas en EC3:
  1. Completitud   : % de NULLs por columna crítica (umbral: < 50 %)
  2. Unicidad      : COUNT(*) == COUNT(DISTINCT id_accidente)
  3. Consistencia  : fechas dentro del rango operativo 2018–2025
  4. Validez       : gravedad solo en {fatal, grave, leve, solo_danos}

Modelo objetivo (CLAUDE.md §3): 6 entidades, SIN tabla persona.
  accidentes.gravedad VARCHAR(20) CHECK IN ('fatal','grave','leve','solo_danos')

Ejecutar:
  pip install pytest psycopg2-binary pymongo python-dotenv
  pytest tests/test_calidad.py -v
"""

import os
import sys
from pathlib import Path

import pytest
import psycopg2
from pymongo import MongoClient

# ----------------------------------------------------------------
# Carga de variables de entorno (centralizada en config.py)
# ----------------------------------------------------------------
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import config  # noqa: F401  (importarlo carga config/.env.<perfil>)

# ----------------------------------------------------------------
# Vocabulario controlado
# ----------------------------------------------------------------
GRAVEDAD_VALIDA = {"fatal", "grave", "leve", "solo_danos"}
PAISES_VALIDOS  = ["Uruguay", "Brasil", "España"]

# ----------------------------------------------------------------
# Fixtures de conexión
# ----------------------------------------------------------------

@pytest.fixture(scope="session")
def pg_conn():
    """Conexión PostgreSQL usando el usuario de solo lectura (dashboard_user)."""
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", 5432)),
        dbname=os.getenv("POSTGRES_DB", "siniestros_db"),
        user=os.getenv("PG_DASHBOARD_USER", "dashboard_user"),
        password=os.getenv("PG_DASHBOARD_PASSWORD"),
        # Deshabilita parallel workers para evitar ENOSPC en /dev/shm de Docker
        options="-c max_parallel_workers_per_gather=0",
    )
    conn.set_session(readonly=True, autocommit=True)
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def mongo_col(pg_conn):
    """Colección MongoDB usando el usuario de solo lectura."""
    host    = os.getenv("MONGO_HOST", "localhost")
    port    = int(os.getenv("MONGO_PORT", 27017))
    db_name = os.getenv("MONGO_DB", "siniestros_nosql")
    user    = os.getenv("MONGO_DASHBOARD_USER")
    pwd     = os.getenv("MONGO_DASHBOARD_PASSWORD")
    # dashboard_mongo vive en la DB siniestros_nosql (no en admin)
    auth_db = db_name
    # directConnection=true evita la resolución de hostnames internos de Docker
    uri     = f"mongodb://{user}:{pwd}@{host}:{port}/{db_name}?authSource={auth_db}&directConnection=true"
    client  = MongoClient(uri, serverSelectionTimeoutMS=5000)
    col     = client[db_name]["accidentes"]
    yield col
    client.close()


# ----------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------

def _query(conn, sql: str):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def _scalar(conn, sql: str):
    return _query(conn, sql)[0][0]


# ================================================================
# 1. COMPLETITUD — NULLs por columna crítica (umbral: < 50 %)
# ================================================================

COLUMNAS_CRITICAS_PG = [
    ("clave_natural",  "proyecto.accidentes"),
    ("fecha",          "proyecto.accidentes"),
    ("gravedad",       "proyecto.accidentes"),
    ("tipo_accidente", "proyecto.accidentes"),
    ("pais",           "proyecto.ubicacion"),
    ("region",         "proyecto.ubicacion"),
    ("tipo_vehiculo",  "proyecto.vehiculo"),
]

@pytest.mark.parametrize("columna,tabla", COLUMNAS_CRITICAS_PG)
def test_completitud_postgres(pg_conn, columna, tabla):
    """Porcentaje de NULLs en columnas críticas debe ser < 50 %."""
    total = _scalar(pg_conn, f"SELECT COUNT(*) FROM {tabla}")
    if total == 0:
        pytest.skip(f"Tabla {tabla} vacía — base sin datos cargados")
    nulos   = _scalar(pg_conn, f"SELECT COUNT(*) FROM {tabla} WHERE {columna} IS NULL")
    pct_nulo = nulos / total * 100
    assert pct_nulo < 50, (
        f"{tabla}.{columna}: {pct_nulo:.1f}% NULLs (límite: 50%)"
    )


def test_completitud_mongo_pais(mongo_col):
    """Todos los documentos MongoDB deben tener el campo 'pais'."""
    total    = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    sin_pais = mongo_col.count_documents({"pais": {"$exists": False}})
    pct = sin_pais / total * 100
    assert pct < 1, f"MongoDB: {pct:.2f}% documentos sin campo 'pais'"


def test_completitud_mongo_fecha(mongo_col):
    """Todos los documentos MongoDB deben tener el campo 'fecha'."""
    total     = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    sin_fecha = mongo_col.count_documents({"fecha": {"$exists": False}})
    pct = sin_fecha / total * 100
    assert pct < 1, f"MongoDB: {pct:.2f}% documentos sin campo 'fecha'"


def test_completitud_mongo_gravedad(mongo_col):
    """Todos los documentos MongoDB deben tener el campo 'gravedad' en raíz."""
    total        = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    sin_gravedad = mongo_col.count_documents({"gravedad": {"$exists": False}})
    pct = sin_gravedad / total * 100
    assert pct < 1, f"MongoDB: {pct:.2f}% documentos sin campo 'gravedad'"


# ================================================================
# 2. UNICIDAD — sin duplicados en la clave primaria
# ================================================================

def test_unicidad_postgres_accidentes(pg_conn):
    """id_accidente en proyecto.accidentes debe ser único."""
    total  = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.accidentes")
    unicos = _scalar(pg_conn, "SELECT COUNT(DISTINCT id_accidente) FROM proyecto.accidentes")
    assert total == unicos, (
        f"Duplicados en accidentes: {total:,} filas, {unicos:,} ids distintos "
        f"→ {total - unicos:,} duplicados"
    )


def test_unicidad_clave_natural_postgres(pg_conn):
    """clave_natural debe ser única (base de la idempotencia por UPSERT)."""
    total  = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.accidentes")
    if total == 0:
        pytest.skip("Sin accidentes cargados")
    unicos = _scalar(pg_conn, "SELECT COUNT(DISTINCT clave_natural) FROM proyecto.accidentes")
    assert total == unicos, (
        f"clave_natural duplicada: {total - unicos:,} duplicados "
        f"({total:,} filas, {unicos:,} claves distintas)"
    )


def test_unicidad_postgres_ubicacion(pg_conn):
    """id_ubicacion en proyecto.ubicacion debe ser único."""
    total  = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.ubicacion")
    unicos = _scalar(pg_conn, "SELECT COUNT(DISTINCT id_ubicacion) FROM proyecto.ubicacion")
    assert total == unicos, f"Duplicados en ubicacion: {total - unicos:,}"


def test_unicidad_mongo_clave_natural(mongo_col):
    """
    clave_natural en MongoDB debe ser única (índice único ix_clave_natural).
    Es la PK de negocio que sostiene el replace_one(upsert) idempotente.
    """
    total = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    pipeline = [
        {"$match": {"clave_natural": {"$ne": None}}},
        {"$group": {"_id": "$clave_natural", "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}},
        {"$count": "duplicados"},
    ]
    result     = list(mongo_col.aggregate(pipeline))
    duplicados = result[0]["duplicados"] if result else 0
    assert duplicados == 0, f"MongoDB: {duplicados:,} clave_natural duplicadas"


def test_completitud_mongo_clave_natural(mongo_col):
    """Todos los documentos MongoDB deben tener clave_natural."""
    total = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    sin_clave = mongo_col.count_documents({"clave_natural": {"$exists": False}})
    pct = sin_clave / total * 100
    assert pct < 1, f"MongoDB: {pct:.2f}% documentos sin clave_natural"


# ================================================================
# 3. CONSISTENCIA — fechas dentro del rango operativo 2018–2025
# ================================================================

def test_consistencia_fechas_rango(pg_conn):
    """100 % de las fechas deben estar dentro de 2018-01-01 y 2025-12-31."""
    fuera_rango = _scalar(
        pg_conn,
        """
        SELECT COUNT(*)
        FROM proyecto.accidentes
        WHERE fecha < '2018-01-01' OR fecha > '2025-12-31'
        """
    )
    assert fuera_rango == 0, (
        f"{fuera_rango:,} registros con fecha fuera del rango 2018–2025"
    )


def test_consistencia_fechas_por_pais(pg_conn):
    """Cada país debe tener registros en su rango esperado."""
    rows = _query(
        pg_conn,
        """
        SELECT u.pais,
               MIN(a.fecha) AS fecha_min,
               MAX(a.fecha) AS fecha_max,
               COUNT(*)     AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE u.pais IS NOT NULL
        GROUP BY u.pais
        ORDER BY u.pais
        """
    )
    if not rows:
        pytest.skip("Sin registros cargados")
    for pais, fmin, fmax, total in rows:
        assert total > 0, f"País {pais} sin registros"
        assert fmin.year >= 2018, f"{pais}: fecha mínima {fmin} < 2018"
        assert fmax.year <= 2025, f"{pais}: fecha máxima {fmax} > 2025"


def test_consistencia_espana_max_2024(pg_conn):
    """España (DGT) no publica 2025 — su fecha máxima debe ser ≤ 2024-12-31."""
    rows = _query(
        pg_conn,
        """
        SELECT MAX(a.fecha)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE u.pais = 'España'
        """
    )
    fmax = rows[0][0] if rows else None
    if fmax is None:
        pytest.skip("Sin registros de España")
    assert fmax.year <= 2024, f"España: fecha máxima {fmax} supera 2024"


def test_consistencia_mongo_fechas(mongo_col):
    """Documentos MongoDB deben tener fechas dentro del rango 2018–2025."""
    from datetime import datetime
    total = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    fuera = mongo_col.count_documents({
        "$or": [
            {"fecha": {"$lt": datetime(2018, 1, 1)}},
            {"fecha": {"$gt": datetime(2025, 12, 31, 23, 59, 59)}},
        ]
    })
    pct = fuera / total * 100
    assert pct < 0.1, (
        f"MongoDB: {fuera:,} docs con fecha fuera de rango ({pct:.3f}%)"
    )


# ================================================================
# 4. VALIDEZ — dominios de valores categóricos
# ================================================================

def test_validez_gravedad_postgres(pg_conn):
    """accidentes.gravedad solo acepta {fatal, grave, leve, solo_danos}."""
    invalidos = _query(
        pg_conn,
        f"""
        SELECT DISTINCT gravedad
        FROM proyecto.accidentes
        WHERE gravedad IS NOT NULL
          AND gravedad NOT IN ({','.join(f"'{g}'" for g in GRAVEDAD_VALIDA)})
        LIMIT 20
        """
    )
    assert len(invalidos) == 0, (
        f"Valores de gravedad inválidos en accidentes: {[r[0] for r in invalidos]}"
    )


def test_validez_gravedad_mongo(mongo_col):
    """gravedad en MongoDB solo acepta {fatal, grave, leve, solo_danos}."""
    invalidos = list(mongo_col.aggregate([
        {"$match": {"gravedad": {"$exists": True, "$ne": None}}},
        {"$group": {"_id": "$gravedad"}},
        {"$match": {"_id": {"$nin": list(GRAVEDAD_VALIDA)}}},
        {"$limit": 10},
    ]))
    assert len(invalidos) == 0, (
        f"Valores de gravedad inválidos en MongoDB: {[v['_id'] for v in invalidos]}"
    )


def test_validez_gravedad_nivel_raiz_mongo(mongo_col):
    """gravedad debe estar en el nivel raíz del documento (no anidado en subdoc)."""
    con_gravedad_raiz = mongo_col.count_documents({"gravedad": {"$exists": True}})
    total             = mongo_col.count_documents({})
    if total == 0:
        pytest.skip("Colección MongoDB vacía")
    pct = con_gravedad_raiz / total * 100
    assert pct > 99, (
        f"Solo {pct:.1f}% de documentos tienen 'gravedad' en raíz "
        f"(esperado > 99%)"
    )


def test_validez_paises_postgres(pg_conn):
    """ubicacion.pais solo debe contener Uruguay, Brasil o España."""
    invalidos = _query(
        pg_conn,
        f"""
        SELECT DISTINCT pais FROM proyecto.ubicacion
        WHERE pais IS NOT NULL
          AND pais NOT IN ({','.join(f"'{p}'" for p in PAISES_VALIDOS)})
        LIMIT 10
        """
    )
    assert len(invalidos) == 0, (
        f"Países inválidos en ubicacion: {[r[0] for r in invalidos]}"
    )


def test_validez_paises_mongo(mongo_col):
    """pais en MongoDB solo debe ser Uruguay, Brasil o España."""
    invalidos = list(mongo_col.aggregate([
        {"$match": {"pais": {"$exists": True}}},
        {"$group": {"_id": "$pais"}},
        {"$match": {"_id": {"$nin": PAISES_VALIDOS}}},
    ]))
    assert len(invalidos) == 0, (
        f"Países inválidos en MongoDB: {[p['_id'] for p in invalidos]}"
    )


def test_validez_coordenadas_geojson_mongo(mongo_col):
    """
    Documentos con coordenadas NO nulas deben tener type='Point' (formato GeoJSON).
    Los documentos con coordenadas=null (España sin coords, ~66 % de Brasil) se excluyen:
    la ausencia de coordenadas es una limitación documentada, no un error de formato.
    """
    con_coords = mongo_col.count_documents(
        {"ubicacion.coordenadas": {"$exists": True, "$ne": None}}
    )
    if con_coords == 0:
        pytest.skip("Sin documentos con coordenadas no nulas")
    tipo_invalido = list(mongo_col.aggregate([
        {"$match": {"ubicacion.coordenadas": {"$exists": True, "$ne": None}}},
        {"$match": {"ubicacion.coordenadas.type": {"$ne": "Point"}}},
        {"$count": "total"},
    ]))
    invalidos = tipo_invalido[0]["total"] if tipo_invalido else 0
    assert invalidos == 0, (
        f"{invalidos:,} documentos con coordenadas no nulas tienen type != 'Point'"
    )


# ================================================================
# 5. INTEGRIDAD REFERENCIAL — FKs no deben tener huérfanos
# ================================================================

@pytest.mark.parametrize("fk_col,dim_tabla,dim_pk", [
    ("id_ubicacion", "proyecto.ubicacion",          "id_ubicacion"),
    ("id_vehiculo",  "proyecto.vehiculo",            "id_vehiculo"),
    ("id_fuente",    "proyecto.fuente_dato",         "id_fuente"),
])
def test_integridad_fk(pg_conn, fk_col, dim_tabla, dim_pk):
    """Todas las FKs en accidentes deben tener un registro en la dimensión."""
    huerfanos = _scalar(
        pg_conn,
        f"""
        SELECT COUNT(*)
        FROM proyecto.accidentes a
        LEFT JOIN {dim_tabla} d ON a.{fk_col} = d.{dim_pk}
        WHERE a.{fk_col} IS NOT NULL
          AND d.{dim_pk} IS NULL
        """
    )
    assert huerfanos == 0, (
        f"{huerfanos:,} accidentes con {fk_col} huérfano en {dim_tabla}"
    )


def test_integridad_fuentes_sembradas(pg_conn):
    """Los 3 organismos semilla (UNASEV, RENAEST, DGT) deben existir en fuente_dato."""
    fuentes = [r[0] for r in _query(pg_conn,
        "SELECT nombre_organismo FROM proyecto.fuente_dato ORDER BY id_fuente")]
    for esperada in ["UNASEV", "RENAEST", "DGT"]:
        assert esperada in fuentes, f"Fuente '{esperada}' no encontrada en fuente_dato"


# ================================================================
# 6. VOLUMEN — totales mínimos esperados en producción
# ================================================================

# Umbral de muestra: por debajo de esto se asume entorno local/muestra (ETL_MAX_ROWS)
# y los tests de volumen de PRODUCCIÓN se saltan en vez de fallar.
MUESTRA_PAIS  = 20_000
MUESTRA_TOTAL = 100_000

@pytest.mark.parametrize("pais,minimo", [
    ("Uruguay", 150_000),
    ("Brasil",  7_000_000),
    ("España",  500_000),
])
def test_volumen_por_pais(pg_conn, pais, minimo):
    """Cada país debe superar el mínimo esperado en PRODUCCIÓN (carga full).
    Se salta en entornos de muestra (ETL_MAX_ROWS)."""
    total = _scalar(
        pg_conn,
        f"""
        SELECT COUNT(*)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE u.pais = '{pais}'
        """
    )
    if total < MUESTRA_PAIS:
        pytest.skip(f"{pais}: {total:,} registros — entorno de muestra, no producción")
    assert total >= minimo, (
        f"{pais}: {total:,} registros, esperado ≥ {minimo:,}"
    )


def test_volumen_total_postgres(pg_conn):
    """Total de accidentes debe superar 8 M en PRODUCCIÓN (las 3 fuentes).
    Se salta en entornos de muestra."""
    total = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.accidentes")
    if total < MUESTRA_TOTAL:
        pytest.skip(f"{total:,} accidentes — entorno de muestra, no producción")
    assert total >= 8_000_000, (
        f"Total accidentes: {total:,}, esperado ≥ 8,000,000"
    )


def test_volumen_total_mongo(mongo_col):
    """MongoDB debe tener ≥ 8 M de documentos en PRODUCCIÓN (carga full).
    Se salta en entornos de muestra."""
    total = mongo_col.count_documents({})
    if total < MUESTRA_TOTAL:
        pytest.skip(f"{total:,} docs — entorno de muestra, no producción")
    assert total >= 8_000_000, f"MongoDB: {total:,} docs, esperado ≥ 8,000,000"


# ================================================================
# 7. CDC — evidencia de control de cargas
# ================================================================

def test_cdc_tiene_registros(pg_conn):
    """La tabla cdc_control debe tener al menos 3 entradas (si está poblada)."""
    total = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.cdc_control")
    if total == 0:
        pytest.skip("cdc_control vacía (entorno sin ejecución de CDC registrada)")
    assert total >= 3, f"cdc_control: solo {total} entradas, esperado ≥ 3"


def test_cdc_tiene_carga_full(pg_conn):
    """Debe existir al menos una carga full exitosa (si cdc_control está poblada)."""
    total = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.cdc_control")
    if total == 0:
        pytest.skip("cdc_control vacía (entorno sin ejecución de CDC registrada)")
    full_ok = _scalar(
        pg_conn,
        "SELECT COUNT(*) FROM proyecto.cdc_control WHERE modo_carga='full' AND estado='ok'"
    )
    assert full_ok >= 1, "No hay ninguna carga full con estado 'ok' en cdc_control"


def test_cdc_sin_errores_recientes(pg_conn):
    """Las últimas 3 ejecuciones del CDC no deben tener estado 'error'."""
    errores = _scalar(
        pg_conn,
        """
        SELECT COUNT(*) FROM (
            SELECT estado FROM proyecto.cdc_control
            ORDER BY ultima_carga DESC LIMIT 3
        ) sub
        WHERE estado = 'error'
        """
    )
    assert errores == 0, f"Hay {errores} ejecuciones recientes con estado 'error' en cdc_control"


def test_rechazados_volumen_acotado(pg_conn):
    """La tabla de rechazados no debe superar el 1 % del total de accidentes."""
    total_acc   = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.accidentes")
    total_rech  = _scalar(pg_conn, "SELECT COUNT(*) FROM proyecto.rechazados")
    if total_acc == 0:
        pytest.skip("Sin accidentes cargados")
    pct = total_rech / total_acc * 100
    assert pct < 1, (
        f"Tabla rechazados: {total_rech:,} registros ({pct:.2f}% del total) — "
        f"supera el umbral del 1%"
    )
