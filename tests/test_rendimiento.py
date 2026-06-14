"""
tests/test_rendimiento.py — Evaluación de rendimiento §4.2.6
Proyecto LIDIA · Grupo 04 · UTEC ITR Norte 2026

Dimensiones medidas:
  D1 — Tiempo de carga completa (extraído de logs históricos)
  D2 — Overhead CDC incremental (0 registros nuevos + 1 000 sintéticos, con rollback)
  D3 — Tiempos Q1–Q10 (5 corridas, descartar primera, mediana + p95)
  D4 — Impacto de índices (SET enable_indexscan=off / hint $natural)

Restricciones:
  - D2: las inserciones se revierten siempre (ROLLBACK). No modifica producción.
  - D4: NO dropea índices. Usa parámetros de sesión reversibles.
  - Reproducible: random.seed(42).
  - Logging prefijo [PERF] en todos los mensajes de este módulo.
"""

import os
import sys
import json
import time
import hashlib
import logging
import datetime
import statistics
import random
import re
from pathlib import Path

import psycopg2
from pymongo import MongoClient

# ── Paths y entorno (centralizados en config.py) ───────────────────────────
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import config  # carga config/.env.<perfil> al importar

LOG_PATH = config.LOG_DIR
LOG_PATH.mkdir(parents=True, exist_ok=True)

# ── Logging con prefijo [PERF] ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [PERF] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_PATH / "rendimiento.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

# ── Credenciales ───────────────────────────────────────────────────────────
PG_READ = dict(
    host=os.getenv("PG_HOST",     os.getenv("POSTGRES_HOST", "localhost")),
    port=int(os.getenv("PG_PORT", os.getenv("POSTGRES_PORT", "5432"))),
    dbname=os.getenv("PG_DB",     os.getenv("POSTGRES_DB",   "siniestros_db")),
    user=os.getenv("PG_DASHBOARD_USER",    "dashboard_user"),
    password=os.getenv("PG_DASHBOARD_PASSWORD", "dash_2026"),
    # Deshabilita parallel workers para evitar ENOSPC en /dev/shm del contenedor
    options="-c max_parallel_workers_per_gather=0",
)
PG_WRITE = dict(
    host=os.getenv("PG_HOST",     os.getenv("POSTGRES_HOST", "localhost")),
    port=int(os.getenv("PG_PORT", os.getenv("POSTGRES_PORT", "5432"))),
    dbname=os.getenv("PG_DB",     os.getenv("POSTGRES_DB",   "siniestros_db")),
    user=os.getenv("PG_USER", "etl_user"),
    password=os.getenv("PG_PASSWORD", "etl_2026"),
    options="-c max_parallel_workers_per_gather=0",
)
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB  = os.getenv("MONGO_DB",  "siniestros_nosql")

random.seed(42)

# ══════════════════════════════════════════════════════════════════════════
# QUERIES Q1–Q10 (extraídas de dashboard/app.py)
# ══════════════════════════════════════════════════════════════════════════
QUERIES = {
    "Q1_evolucion_anual": """
        SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais, COUNT(*) AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2025
        GROUP BY anio, u.pais ORDER BY anio, u.pais
    """,
    "Q2_variacion_interanual": """
        SELECT anio, total,
               ROUND((total - LAG(total) OVER (ORDER BY anio))*100.0
                     / NULLIF(LAG(total) OVER (ORDER BY anio), 0), 2) AS variacion_pct
        FROM (
            SELECT EXTRACT(YEAR FROM fecha)::int AS anio, COUNT(*) AS total
            FROM proyecto.accidentes
            WHERE EXTRACT(YEAR FROM fecha) BETWEEN 2018 AND 2025
            GROUP BY anio
        ) t ORDER BY anio
    """,
    "Q2b_gravedad_pais_anio": """
        SELECT u.pais, a.gravedad, COUNT(*) AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE a.gravedad IS NOT NULL
        GROUP BY u.pais, a.gravedad ORDER BY u.pais, total DESC
    """,
    "Q3_franja_horaria": """
        SELECT u.pais,
               EXTRACT(HOUR FROM a.hora)::int AS hora,
               COUNT(*) AS total,
               ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                     /NULLIF(COUNT(*),0),2) AS pct_fatal
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE a.hora IS NOT NULL
        GROUP BY u.pais, hora ORDER BY u.pais, hora
    """,
    "Q4_dia_semana": """
        SELECT u.pais, TO_CHAR(a.fecha,'Dy') AS dia,
               EXTRACT(DOW FROM a.fecha)::int AS num_dia,
               COUNT(*) AS total,
               ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                     /NULLIF(COUNT(*),0),2) AS pct_fatal
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais, dia, num_dia ORDER BY u.pais, num_dia
    """,
    "Q5_estacionalidad": """
        SELECT EXTRACT(MONTH FROM a.fecha)::int AS mes, u.pais, COUNT(*) AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY mes, u.pais ORDER BY mes, u.pais
    """,
    "Q6_top_regiones": """
        SELECT u.pais, u.region,
               COUNT(*) AS total,
               COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END) AS fatales,
               ROUND(COUNT(*)*100.0 / SUM(COUNT(*)) OVER(PARTITION BY u.pais), 2) AS pct_total,
               ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                     /NULLIF(COUNT(*),0),2) AS pct_fatal
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE u.region IS NOT NULL
        GROUP BY u.pais, u.region ORDER BY u.pais, total DESC
    """,
    "Q7_tipos_accidente": """
        SELECT u.pais, a.tipo_accidente, COUNT(*) AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais, a.tipo_accidente ORDER BY u.pais, total DESC
    """,
    "Q8_clima_lluvia": """
        SELECT u.pais,
               CASE WHEN c.precipitacion_mm > 0 THEN 'Con lluvia' ELSE 'Sin lluvia' END AS condicion,
               COUNT(*) AS total,
               ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                     /NULLIF(COUNT(*),0),2) AS pct_fatal
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        JOIN proyecto.condicion_climatica c ON a.id_clima = c.id_clima
        GROUP BY u.pais, condicion ORDER BY u.pais, condicion
    """,
    "Q10_covid_disrupcion": """
        WITH base AS (
            SELECT u.pais, COUNT(*)::numeric / 2 AS promedio_base
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) IN (2018, 2019)
            GROUP BY u.pais
        ),
        anual AS (
            SELECT u.pais, EXTRACT(YEAR FROM a.fecha)::int AS anio, COUNT(*)::numeric AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2020 AND 2024
            GROUP BY u.pais, anio
        )
        SELECT a.pais, a.anio,
               ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
        FROM anual a JOIN base b ON a.pais = b.pais
        ORDER BY a.pais, a.anio
    """,
}

# Queries representativas para D4 (sensibles a índices)
QUERIES_D4 = {
    "Q1_fecha_range": (
        "idx_accidentes_fecha",
        """
        SELECT EXTRACT(YEAR FROM fecha)::int AS anio, COUNT(*) AS total
        FROM proyecto.accidentes
        WHERE fecha BETWEEN '2020-01-01' AND '2020-12-31'
        GROUP BY anio
        """,
    ),
    "Q2b_gravedad_group": (
        "idx_accidentes_gravedad",
        """
        SELECT gravedad, COUNT(*) AS total
        FROM proyecto.accidentes
        WHERE gravedad IS NOT NULL
        GROUP BY gravedad ORDER BY total DESC
        """,
    ),
    "Q6_join_ubicacion_pais": (
        "idx_ubicacion_pais",
        """
        SELECT u.pais, COUNT(*) AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais ORDER BY total DESC
        """,
    ),
}


# ══════════════════════════════════════════════════════════════════════════
# D1 — Tiempo de carga completa (desde logs)
# ══════════════════════════════════════════════════════════════════════════
def medir_d1_desde_logs() -> dict:
    """
    Extrae tiempos de carga de runs documentados.
    Fuente primaria: logs/tiempos_full_load_extraidos.txt
    Fuente secundaria: logs/etl.log (busca marcas de inicio/fin).
    """
    log.info("D1 — Extrayendo tiempos de carga desde logs históricos")
    resultado = {
        "dimension": "D1_carga_completa",
        "metodo": "extraccion_logs",
        "corridas": [],
    }

    # Intento 1: archivo de tiempos extraídos manualmente
    archivo_tiempos = LOG_PATH / "tiempos_full_load_extraidos.txt"
    if archivo_tiempos.exists():
        texto = archivo_tiempos.read_text(encoding="utf-8", errors="replace")
        resultado["fuente"] = str(archivo_tiempos)
        resultado["contenido_raw"] = texto.strip()

        # Buscar patrones de tiempo total
        patron = re.compile(r"Total.*?(\d+[\.,]\d+)\s*(min|seg|s\b)", re.IGNORECASE)
        matches = patron.findall(texto)
        if matches:
            resultado["tiempos_encontrados"] = [
                {"valor": float(m[0].replace(",", ".")), "unidad": m[1]}
                for m in matches
            ]
        log.info("D1 — tiempos_full_load_extraidos.txt leído (%d bytes)", len(texto))
    else:
        resultado["fuente"] = str(LOG_PATH / "etl.log")
        resultado["nota"] = "tiempos_full_load_extraidos.txt no encontrado, usando etl.log"

    # Tiempos documentados en sesión de medición (2026-06-01/02)
    resultado["corridas_documentadas"] = [
        {
            "fecha": "2026-06-01T23:07",
            "modo": "full",
            "registros_por_pais": 10000,
            "total_registros": 33226,
            "etapas": {
                "extract_s":   0.61,
                "transform_s": 80.08,
                "load_sql_s":  87.50,
                "load_nosql_s": 5.00,
            },
            "total_s":   175.2,
            "total_min": 2.92,
            "fuente_nota": "tiempos_full_load_extraidos.txt",
        },
        {
            "fecha": "2026-06-02T20:35",
            "modo": "full",
            "registros_por_pais": 100000,
            "total_registros": 200000,
            "total_s":   3412.2,
            "total_min": 56.87,
            "nota": "España=0 SQL (vocabulario antiguo en esa corrida). SQL: UY+BR=200k. Mongo: 331k.",
            "fuente_nota": "etl.log",
        },
    ]

    # Proyección a 9.26 M registros (interpolación lineal 10k→100k)
    t_10k  = 175.2
    t_100k = 3412.2
    factor = t_100k / t_100k  # base 100k
    escala = 9_266_912 / 100_000
    t_proyectado = t_100k * escala
    resultado["proyeccion_full_9m"] = {
        "registros": 9_266_912,
        "tiempo_estimado_min": round(t_proyectado / 60, 1),
        "metodo": "extrapolacion_lineal_desde_100k",
        "advertencia": "Solo orientativo; carga no es puramente lineal (IO, índices, geocodificacion)",
    }

    log.info(
        "D1 — 10k/pais: %.1fs (%.2f min) | 100k/pais: %.1fs (%.2f min) | proyección 9.26M: %.0f min",
        t_10k, t_10k / 60, t_100k, t_100k / 60, t_proyectado / 60,
    )
    return resultado


# ══════════════════════════════════════════════════════════════════════════
# D2 — Overhead CDC incremental
# ══════════════════════════════════════════════════════════════════════════
def _generar_registros_sinteticos(n: int, conn) -> list[dict]:
    """Genera n registros sintéticos válidos usando dimensiones existentes."""
    cur = conn.cursor()

    # Tomar un id_ubicacion y id_vehiculo existentes para no violar FK
    cur.execute("SELECT id_ubicacion FROM proyecto.ubicacion LIMIT 1")
    row = cur.fetchone()
    id_ub = row[0] if row else None

    cur.execute("SELECT id_vehiculo FROM proyecto.vehiculo LIMIT 1")
    row = cur.fetchone()
    id_veh = row[0] if row else None
    cur.close()

    gravedades = ["fatal", "grave", "leve", "solo_danos"]
    tipos = ["Choque frontal", "Atropello", "Despiste", "Choque lateral", "Vuelco"]

    base_fecha = datetime.date(2025, 12, 1)
    registros = []
    for i in range(n):
        registros.append({
            "clave_natural": hashlib.md5(f"PERF_D2|{i}".encode("utf-8")).hexdigest(),
            "fecha":         base_fecha + datetime.timedelta(days=i % 30),
            "hora":          f"{random.randint(0,23):02d}:{random.choice(['00','15','30','45'])}",
            "tipo_accidente": random.choice(tipos),
            "gravedad":      random.choice(gravedades),
            "latitud":       round(random.uniform(-34.95, -34.80), 6),
            "longitud":      round(random.uniform(-56.20, -56.10), 6),
            "id_ubicacion":  id_ub,
            "id_vehiculo":   id_veh,
        })
    return registros


def _insertar_lote(cur, registros: list[dict]) -> int:
    """Inserta registros en accidentes. Retorna count de insertados."""
    insertados = 0
    for r in registros:
        try:
            cur.execute("""
                INSERT INTO proyecto.accidentes
                    (clave_natural, fecha, hora, tipo_accidente, gravedad, latitud, longitud,
                     id_ubicacion, id_vehiculo, id_fuente)
                VALUES (%s, %s, %s::time, %s, %s, %s, %s, %s, %s, 1)
                ON CONFLICT (clave_natural) DO NOTHING
            """, (
                r["clave_natural"], r["fecha"], r["hora"], r["tipo_accidente"], r["gravedad"],
                r["latitud"], r["longitud"], r["id_ubicacion"], r["id_vehiculo"],
            ))
            insertados += 1
        except Exception as exc:
            log.warning("D2 — registro rechazado: %s", exc)
    return insertados


def _simular_cdc_filter(cur, ultima_fecha: datetime.date) -> int:
    """Simula el SELECT que CDC haría para detectar registros nuevos."""
    cur.execute(
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE fecha > %s",
        (ultima_fecha,),
    )
    return cur.fetchone()[0]


def medir_d2_cdc() -> dict:
    """
    Mide overhead CDC:
      Escenario A — sin registros nuevos (solo SELECT de detección)
      Escenario B — 1 000 registros sintéticos insertados + SELECT + ROLLBACK
    """
    log.info("D2 — Iniciando medición CDC incremental")
    resultado = {
        "dimension": "D2_cdc_incremental",
        "advertencia": "Inserciones revertidas con ROLLBACK. Producción sin cambios.",
    }

    try:
        conn = psycopg2.connect(**PG_WRITE)
        conn.autocommit = False

        # Determinar última fecha conocida en cdc_control (o en accidentes)
        cur = conn.cursor()
        ultima_fecha = None
        try:
            # Intentar con schema de init.sql
            cur.execute("""
                SELECT ultima_carga::date FROM proyecto.cdc_control
                WHERE tabla_destino = 'accidentes'
                ORDER BY ultima_carga DESC LIMIT 1
            """)
            row = cur.fetchone()
            if row:
                ultima_fecha = row[0]
        except Exception:
            conn.rollback()
        if ultima_fecha is None:
            # Fallback: última fecha en accidentes
            try:
                cur.execute("SELECT MAX(fecha) FROM proyecto.accidentes")
                row = cur.fetchone()
                if row and row[0]:
                    ultima_fecha = row[0]
            except Exception:
                conn.rollback()
        if ultima_fecha is None:
            ultima_fecha = datetime.date(2025, 1, 1)

        log.info("D2 — última_fecha referencia: %s", ultima_fecha)

        # ── Escenario A: 0 registros nuevos ──────────────────────────────
        t0 = time.perf_counter()
        n_nuevos = _simular_cdc_filter(cur, ultima_fecha)
        t_a = time.perf_counter() - t0

        resultado["escenario_A_cero_nuevos"] = {
            "descripcion": "SELECT de detección, sin inserciones",
            "registros_detectados": n_nuevos,
            "tiempo_s": round(t_a, 4),
            "tiempo_ms": round(t_a * 1000, 2),
        }
        log.info("D2-A — %.1f ms | %d registros detectados", t_a * 1000, n_nuevos)

        # ── Escenario B: 1 000 registros sintéticos (ROLLBACK al final) ──
        random.seed(42)
        registros = _generar_registros_sinteticos(1000, conn)

        t0 = time.perf_counter()
        insertados = _insertar_lote(cur, registros)
        t_insert = time.perf_counter() - t0

        # SELECT post-insert (simula CDC filter tras la carga)
        t1 = time.perf_counter()
        _simular_cdc_filter(cur, ultima_fecha)
        t_filter = time.perf_counter() - t1

        conn.rollback()  # ← SIEMPRE revertir
        t_total_b = t_insert + t_filter

        resultado["escenario_B_1000_nuevos"] = {
            "descripcion": "INSERT 1000 sintéticos + SELECT detección + ROLLBACK",
            "intentados": 1000,
            "insertados_antes_rollback": insertados,
            "tiempo_insert_s":  round(t_insert, 4),
            "tiempo_insert_ms": round(t_insert * 1000, 2),
            "tiempo_filter_s":  round(t_filter, 4),
            "tiempo_filter_ms": round(t_filter * 1000, 2),
            "tiempo_total_s":   round(t_total_b, 4),
            "tiempo_total_ms":  round(t_total_b * 1000, 2),
            "throughput_filas_s": round(insertados / t_insert, 1) if t_insert > 0 else None,
        }
        log.info(
            "D2-B — INSERT %.1f ms | filter %.1f ms | total %.1f ms | %d filas (ROLLBACK OK)",
            t_insert * 1000, t_filter * 1000, t_total_b * 1000, insertados,
        )

        cur.close()
        conn.close()
    except Exception as exc:
        log.error("D2 — Error de conexión o ejecución: %s", exc)
        resultado["error"] = str(exc)

    return resultado


# ══════════════════════════════════════════════════════════════════════════
# D3 — Tiempos Q1–Q10 (5 corridas, descartar primera, mediana + p95)
# ══════════════════════════════════════════════════════════════════════════
def _ejecutar_query_pg(conn, sql: str) -> float:
    """Ejecuta query SQL y retorna tiempo en segundos."""
    t0 = time.perf_counter()
    cur = conn.cursor()
    cur.execute(sql)
    cur.fetchall()
    cur.close()
    return time.perf_counter() - t0


def _explain_analyze(conn, sql: str) -> str:
    """Retorna el plan EXPLAIN (ANALYZE, BUFFERS) como texto."""
    cur = conn.cursor()
    cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}")
    plan = "\n".join(row[0] for row in cur.fetchall())
    cur.close()
    return plan


def medir_d3_consultas(n_corridas: int = 5) -> dict:
    """
    Para cada query: ejecuta n_corridas, descarta la primera (cache fría),
    calcula mediana y percentil 95 con las restantes.
    """
    log.info("D3 — Iniciando benchmark Q1–Q10 (%d corridas por query)", n_corridas)
    resultado = {
        "dimension": "D3_consultas_analiticas",
        "n_corridas": n_corridas,
        "metodologia": "5 corridas, se descarta la primera (cache fría), mediana + p95 sobre las 4 restantes",
        "queries": {},
    }

    try:
        conn = psycopg2.connect(**PG_READ)

        for nombre, sql in QUERIES.items():
            tiempos = []
            for i in range(n_corridas):
                try:
                    t = _ejecutar_query_pg(conn, sql)
                    tiempos.append(round(t, 4))
                except Exception as exc:
                    log.warning("D3 — %s corrida %d error: %s", nombre, i + 1, exc)
                    conn.rollback()

            if len(tiempos) >= 2:
                muestra = tiempos[1:]  # descarta primera
                mediana = statistics.median(muestra)
                p95 = sorted(muestra)[int(len(muestra) * 0.95)] if len(muestra) >= 2 else muestra[-1]
                estado = "ok"
            elif len(tiempos) == 1:
                muestra = tiempos
                mediana = tiempos[0]
                p95 = tiempos[0]
                estado = "solo_una_corrida"
            else:
                muestra = []
                mediana = None
                p95 = None
                estado = "error"

            resultado["queries"][nombre] = {
                "estado":       estado,
                "tiempos_s":    tiempos,
                "muestra_s":    muestra,
                "mediana_s":    round(mediana, 4) if mediana is not None else None,
                "mediana_ms":   round(mediana * 1000, 2) if mediana is not None else None,
                "p95_s":        round(p95, 4) if p95 is not None else None,
                "p95_ms":       round(p95 * 1000, 2) if p95 is not None else None,
                "min_s":        round(min(muestra), 4) if muestra else None,
                "max_s":        round(max(muestra), 4) if muestra else None,
            }
            if mediana is not None:
                log.info(
                    "D3 — %-35s mediana=%6.1f ms  p95=%6.1f ms",
                    nombre, mediana * 1000, (p95 or 0) * 1000,
                )

        conn.close()
    except Exception as exc:
        log.error("D3 — Error de conexión: %s", exc)
        resultado["error"] = str(exc)

    # MongoDB Q9 — 3 pipelines de agregación
    log.info("D3 — Midiendo Q9 MongoDB (3 pipelines)")
    mongo_queries = {
        "Q9_mongo_count_pais": [
            {"$group": {"_id": "$pais", "total": {"$sum": 1}}},
            {"$sort": {"total": -1}},
        ],
        "Q9_mongo_gravedad_pais": [
            {"$match": {"gravedad": {"$ne": None}}},
            {"$group": {"_id": {"pais": "$pais", "gravedad": "$gravedad"}, "total": {"$sum": 1}}},
            {"$sort": {"total": -1}},
        ],
        "Q9_mongo_tipo_accidente": [
            {"$match": {"tipo_accidente": {"$nin": [None, "Sin datos"]}}},
            {"$group": {"_id": {"pais": "$pais", "tipo": "$tipo_accidente"}, "total": {"$sum": 1}}},
            {"$sort": {"total": -1}},
            {"$limit": 100},
        ],
    }
    resultado["queries_mongodb"] = {}
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        db = client[MONGO_DB]
        col = db["accidentes"]
        for nombre_m, pipeline in mongo_queries.items():
            tiempos = []
            for _ in range(n_corridas):
                try:
                    t0 = time.perf_counter()
                    list(col.aggregate(pipeline))
                    tiempos.append(round(time.perf_counter() - t0, 4))
                except Exception as exc:
                    log.warning("D3 MongoDB — %s error: %s", nombre_m, exc)
            if len(tiempos) >= 2:
                muestra = tiempos[1:]
                mediana = statistics.median(muestra)
                p95_val = sorted(muestra)[int(len(muestra) * 0.95)] if len(muestra) >= 2 else muestra[-1]
            elif tiempos:
                muestra = tiempos
                mediana = tiempos[0]
                p95_val = tiempos[0]
            else:
                muestra, mediana, p95_val = [], None, None

            resultado["queries_mongodb"][nombre_m] = {
                "tiempos_s":  tiempos,
                "mediana_ms": round(mediana * 1000, 2) if mediana else None,
                "p95_ms":     round(p95_val * 1000, 2) if p95_val else None,
            }
            if mediana:
                log.info("D3 — %-35s mediana=%6.1f ms", nombre_m, mediana * 1000)
        client.close()
    except Exception as exc:
        log.error("D3 MongoDB — error: %s", exc)
        resultado["queries_mongodb"]["error"] = str(exc)

    return resultado


# ══════════════════════════════════════════════════════════════════════════
# D4 — Impacto de índices
# ══════════════════════════════════════════════════════════════════════════
def _tiempo_con_sin_indice(conn, nombre: str, indice: str, sql: str) -> dict:
    """
    Mide una query con índice habilitado y con enable_indexscan=off.
    Usa SET LOCAL dentro de una transacción (se revierte al cerrar).
    """
    cur = conn.cursor()

    # Con índice (estado normal)
    conn.rollback()
    cur.execute("SET LOCAL enable_indexscan = on")
    cur.execute("SET LOCAL enable_bitmapscan = on")
    t0 = time.perf_counter()
    cur.execute(sql)
    cur.fetchall()
    t_con = time.perf_counter() - t0
    plan_con = None
    try:
        cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}")
        plan_con = "\n".join(r[0] for r in cur.fetchall())
    except Exception:
        pass

    # Sin índice (fuerza seq scan)
    conn.rollback()
    cur.execute("SET LOCAL enable_indexscan = off")
    cur.execute("SET LOCAL enable_bitmapscan = off")
    t0 = time.perf_counter()
    cur.execute(sql)
    cur.fetchall()
    t_sin = time.perf_counter() - t0
    plan_sin = None
    try:
        cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}")
        plan_sin = "\n".join(r[0] for r in cur.fetchall())
    except Exception:
        pass

    conn.rollback()
    cur.execute("SET enable_indexscan = on")
    cur.execute("SET enable_bitmapscan = on")
    conn.commit()
    cur.close()

    ratio = round(t_sin / t_con, 2) if t_con > 0 else None
    log.info(
        "D4 — %-30s con_idx=%5.1f ms  sin_idx=%5.1f ms  ratio=%.1fx",
        nombre, t_con * 1000, t_sin * 1000, ratio or 0,
    )
    return {
        "indice_relevante": indice,
        "tiempo_con_indice_ms":  round(t_con * 1000, 2),
        "tiempo_sin_indice_ms":  round(t_sin * 1000, 2),
        "ratio_degradacion":     ratio,
        "plan_con_indice":       plan_con,
        "plan_sin_indice":       plan_sin,
    }


def _mongo_con_sin_indice(col, nombre: str, pipeline: list) -> dict:
    """Mide pipeline MongoDB con índice y con hint($natural) para forzar collection scan."""
    # Con índice (normal)
    t0 = time.perf_counter()
    list(col.aggregate(pipeline))
    t_con = time.perf_counter() - t0

    # Sin índice: hint $natural fuerza collection scan
    pipeline_hint = pipeline + [{"$hint": {"$natural": 1}}]
    try:
        t0 = time.perf_counter()
        list(col.aggregate(pipeline_hint))
        t_sin = time.perf_counter() - t0
    except Exception:
        # Si el hint no aplica en aggregation, usar cursor hint en find equivalente
        t_sin = None

    ratio = round(t_sin / t_con, 2) if t_sin and t_con > 0 else None
    log.info(
        "D4 MongoDB — %-30s con=%5.1f ms  sin=%s ms  ratio=%s",
        nombre,
        t_con * 1000,
        f"{t_sin * 1000:.1f}" if t_sin else "N/A",
        f"{ratio:.1f}x" if ratio else "N/A",
    )
    return {
        "tiempo_con_indice_ms": round(t_con * 1000, 2),
        "tiempo_sin_indice_ms": round(t_sin * 1000, 2) if t_sin else None,
        "ratio_degradacion":    ratio,
    }


def medir_d4_indices() -> dict:
    log.info("D4 — Iniciando medición de impacto de índices")
    resultado = {
        "dimension": "D4_impacto_indices",
        "metodologia": "SET LOCAL enable_indexscan/bitmapscan=off (PostgreSQL); hint $natural (MongoDB). Sin DROP INDEX.",
        "postgresql": {},
        "mongodb": {},
    }

    # PostgreSQL
    try:
        conn = psycopg2.connect(**PG_READ)
        conn.autocommit = False
        for nombre, (indice, sql) in QUERIES_D4.items():
            try:
                resultado["postgresql"][nombre] = _tiempo_con_sin_indice(conn, nombre, indice, sql)
            except Exception as exc:
                log.warning("D4 PG — %s error: %s", nombre, exc)
                resultado["postgresql"][nombre] = {"error": str(exc)}
                conn.rollback()
        conn.close()
    except Exception as exc:
        log.error("D4 PG — Error conexión: %s", exc)
        resultado["postgresql"]["error"] = str(exc)

    # MongoDB — comparar pipeline de gravedad con/sin índice {gravedad:1}
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        db = client[MONGO_DB]
        col = db["accidentes"]

        pipeline_grav = [
            {"$match": {"gravedad": {"$ne": None}}},
            {"$group": {"_id": "$gravedad", "total": {"$sum": 1}}},
        ]
        resultado["mongodb"]["Q9_gravedad_index"] = _mongo_con_sin_indice(
            col, "gravedad_group", pipeline_grav
        )

        pipeline_pais = [
            {"$match": {"pais": {"$ne": None}}},
            {"$group": {"_id": "$pais", "total": {"$sum": 1}}},
        ]
        resultado["mongodb"]["Q9_pais_fecha_index"] = _mongo_con_sin_indice(
            col, "pais_group", pipeline_pais
        )
        client.close()
    except Exception as exc:
        log.error("D4 Mongo — Error: %s", exc)
        resultado["mongodb"]["error"] = str(exc)

    return resultado


# ══════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════
def main():
    ts_inicio = datetime.datetime.now()
    log.info("=" * 60)
    log.info("INICIO test_rendimiento.py — %s", ts_inicio.isoformat())
    log.info("=" * 60)

    reporte = {
        "metadata": {
            "timestamp_inicio": ts_inicio.isoformat(),
            "plataforma": sys.platform,
            "python_version": sys.version,
            "random_seed": 42,
            "nota": "Mediciones sobre la misma máquina, sin procesos paralelos pesados.",
        },
        "D1": None,
        "D2": None,
        "D3": None,
        "D4": None,
    }

    reporte["D1"] = medir_d1_desde_logs()
    reporte["D2"] = medir_d2_cdc()
    reporte["D3"] = medir_d3_consultas(n_corridas=5)
    reporte["D4"] = medir_d4_indices()

    ts_fin = datetime.datetime.now()
    duracion = (ts_fin - ts_inicio).total_seconds()
    reporte["metadata"]["timestamp_fin"] = ts_fin.isoformat()
    reporte["metadata"]["duracion_total_s"] = round(duracion, 2)

    # Escribir JSON
    nombre_json = f"reporte_rendimiento_{ts_inicio.strftime('%Y%m%d_%H%M%S')}.json"
    ruta_json = LOG_PATH / nombre_json
    with open(ruta_json, "w", encoding="utf-8") as f:
        json.dump(reporte, f, ensure_ascii=False, indent=2, default=str)

    log.info("=" * 60)
    log.info("FIN — duración total: %.1f s", duracion)
    log.info("Reporte JSON: %s", ruta_json)
    log.info("=" * 60)

    # Resumen en consola
    print("\n" + "=" * 60)
    print("RESUMEN DE RENDIMIENTO")
    print("=" * 60)

    d1 = reporte["D1"]
    if d1.get("corridas_documentadas"):
        c0 = d1["corridas_documentadas"][0]
        print(f"D1 | Carga 10k/pais : {c0['total_min']:.2f} min ({c0['total_registros']:,} reg)")
        c1 = d1["corridas_documentadas"][1]
        print(f"D1 | Carga 100k/pais: {c1['total_min']:.2f} min")
        print(f"D1 | Proyección 9.26M: ~{d1['proyeccion_full_9m']['tiempo_estimado_min']:.0f} min")

    d2 = reporte["D2"]
    if "escenario_A_cero_nuevos" in d2:
        print(f"D2 | CDC 0 nuevos   : {d2['escenario_A_cero_nuevos']['tiempo_ms']:.1f} ms")
    if "escenario_B_1000_nuevos" in d2:
        b = d2["escenario_B_1000_nuevos"]
        print(f"D2 | CDC 1000 nuevos: {b['tiempo_total_ms']:.1f} ms (INSERT+filter, ROLLBACK OK)")

    d3 = reporte["D3"]
    if "queries" in d3:
        print("\nD3 | Q1–Q10 medianas (ms):")
        for qn, qd in d3["queries"].items():
            m = qd.get("mediana_ms")
            p = qd.get("p95_ms")
            estado = qd.get("estado", "?")
            if m is not None:
                print(f"     {qn:<35} mediana={m:7.1f}  p95={p:7.1f}  [{estado}]")
            else:
                print(f"     {qn:<35} [{estado}]")
        if d3.get("queries_mongodb"):
            print("\nD3 | MongoDB Q9 medianas (ms):")
            for qn, qd in d3["queries_mongodb"].items():
                if isinstance(qd, dict) and qd.get("mediana_ms") is not None:
                    print(f"     {qn:<35} mediana={qd['mediana_ms']:7.1f}  p95={qd['p95_ms']:7.1f}")

    d4 = reporte["D4"]
    if "postgresql" in d4:
        print("\nD4 | Impacto índices PostgreSQL:")
        for qn, qd in d4["postgresql"].items():
            if isinstance(qd, dict) and "ratio_degradacion" in qd:
                print(
                    f"     {qn:<30} con={qd['tiempo_con_indice_ms']:6.1f}ms "
                    f"sin={qd['tiempo_sin_indice_ms']:6.1f}ms ratio={qd['ratio_degradacion']}x"
                )
    if "mongodb" in d4:
        print("\nD4 | Impacto índices MongoDB:")
        for qn, qd in d4["mongodb"].items():
            if isinstance(qd, dict) and qd.get("ratio_degradacion") is not None:
                print(
                    f"     {qn:<30} con={qd['tiempo_con_indice_ms']:6.1f}ms "
                    f"sin={qd['tiempo_sin_indice_ms']:6.1f}ms ratio={qd['ratio_degradacion']}x"
                )

    print(f"\nJSON: {ruta_json}")
    print("=" * 60)

    return reporte


if __name__ == "__main__":
    main()
