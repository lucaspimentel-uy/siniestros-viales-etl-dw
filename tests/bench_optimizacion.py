"""
tests/bench_optimizacion.py — Evidencia de optimización de índices + SLA (EF §4.2.6)
Proyecto LIDIA · Grupo 04 · UTEC ITR Norte 2026

Mide el impacto ANTES/DESPUÉS de las optimizaciones recomendadas en §4.2.6,
con la MISMA metodología del baseline (tests/test_rendimiento.py) para que los
números sean comparables:

  · time.perf_counter() wall-clock
  · 5 corridas por consulta, se descarta la primera (caché fría)
  · mediana + p95 sobre las 4 restantes
  · ejecución SERIAL: max_parallel_workers_per_gather=0
    (el /dev/shm de 64 MB de Docker Desktop fuerza ejecución serial; igual que el baseline)
  · random.seed(42)

Optimizaciones evaluadas (§4.2.6):
  OPT-1  Índice PARCIAL COVERING  idx_accidentes_fecha_covid (fecha, id_ubicacion)
         WHERE fecha ∈ [2018-01-01, 2025-01-01)  —  orientado a Q10 (COVID).
         ANTES  = Q10 con EXTRACT(YEAR FROM fecha)  → predicado NO sargable → Seq Scan.
         DESPUÉS= Q10 reformulada con rangos de fecha → Index Only Scan + HashAggregate.
         (La reformulación preserva el resultado EXACTO; se verifica en runtime.)

  OPT-2  Índice COMPUESTO  idx_accidentes_gravedad_fuente (gravedad, id_fuente)
         — ya presente en el esquema desde EC3 (commit d50b1dc).
         Caso que SÍ aprovecha el índice: distribución de FATALIDADES por país
         (Q6 / Q2 — gravedad='fatal' es selectiva → Index Only Scan sobre el compuesto).
         Caso que NO lo aprovecha: distribución total gravedad×país (full table → Seq Scan).
         ANTES  = GUCs de sesión reversibles enable_indexscan/bitmapscan/indexonlyscan=off.
         DESPUÉS= configuración por defecto (el planner elige el índice).
         No se ejecuta DROP INDEX (metodología D4 del baseline).

SQL vs NoSQL (motores que comparten la consulta):
  · Temporal (Q1): PostgreSQL (JOIN ubicacion) vs MongoDB ($group {pais, $year}).
  · Geoespacial (Q9): MongoDB 2dsphere ($geoNear 5 km Montevideo)
                      vs PostgreSQL bounding-box sobre lat/lon (sin índice espacial).

NO ejecuta DDL. La creación del índice parcial se versiona en sql/init.sql y se
aplica por separado (owner). Este script solo MIDE.
"""
import os
import sys
import json
import time
import datetime
import statistics
import random
from pathlib import Path

import psycopg2
from pymongo import MongoClient

# ── Paths y entorno (centralizados en config.py) ───────────────────────────
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import config  # carga config/.env.<perfil> al importar  # noqa: E402

LOG_PATH = config.LOG_DIR
LOG_PATH.mkdir(parents=True, exist_ok=True)
random.seed(42)

# ── Conexión de MEDICIÓN (idéntica al baseline D3: dashboard_user, serial) ──
PG_READ = dict(
    host=os.getenv("PG_HOST", os.getenv("POSTGRES_HOST", "localhost")),
    port=int(os.getenv("PG_PORT", os.getenv("POSTGRES_PORT", "5432"))),
    dbname=os.getenv("PG_DB", os.getenv("POSTGRES_DB", "siniestros_db")),
    user=os.getenv("PG_DASHBOARD_USER", "dashboard_user"),
    password=os.getenv("PG_DASHBOARD_PASSWORD", "dash_2026"),
    options="-c max_parallel_workers_per_gather=0",
)
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "siniestros_nosql")

N_CORRIDAS = 5

# ════════════════════════════════════════════════════════════════════════════
# Consultas
# ════════════════════════════════════════════════════════════════════════════
# --- OPT-1 · Q10 COVID: ANTES (EXTRACT, no sargable) vs DESPUÉS (rangos) ----
Q10_ANTES = """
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
    SELECT a.pais, a.anio, ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
    FROM anual a JOIN base b ON a.pais = b.pais
    ORDER BY a.pais, a.anio
"""
# DESPUÉS: EXTRACT(YEAR FROM fecha) IN (2018,2019)  ≡  fecha ∈ [2018-01-01, 2020-01-01)
#          EXTRACT(YEAR FROM fecha) BETWEEN 2020 AND 2024 ≡ fecha ∈ [2020-01-01, 2025-01-01)
Q10_DESPUES = """
    WITH base AS (
        SELECT u.pais, COUNT(*)::numeric / 2 AS promedio_base
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE a.fecha >= DATE '2018-01-01' AND a.fecha < DATE '2020-01-01'
        GROUP BY u.pais
    ),
    anual AS (
        SELECT u.pais, EXTRACT(YEAR FROM a.fecha)::int AS anio, COUNT(*)::numeric AS total
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE a.fecha >= DATE '2020-01-01' AND a.fecha < DATE '2025-01-01'
        GROUP BY u.pais, anio
    )
    SELECT a.pais, a.anio, ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
    FROM anual a JOIN base b ON a.pais = b.pais
    ORDER BY a.pais, a.anio
"""

# --- OPT-2 · distribución que SÍ aprovecha (gravedad, id_fuente) -----------
# gravedad='fatal' es selectiva → Index Only Scan sobre el compuesto.
# id_fuente ↔ país es 1:1 (1=UY · 2=BR · 3=ES) → "fatalidades por país".
DIST_FATAL = """
    SELECT id_fuente, COUNT(*) AS fatales
    FROM proyecto.accidentes
    WHERE gravedad = 'fatal'
    GROUP BY id_fuente
    ORDER BY id_fuente
"""
# --- OPT-2 · distribución total que NO aprovecha el índice (full table) ----
DIST_TOTAL = """
    SELECT id_fuente, gravedad, COUNT(*) AS total
    FROM proyecto.accidentes
    WHERE gravedad IS NOT NULL
    GROUP BY id_fuente, gravedad
    ORDER BY id_fuente, gravedad
"""

# --- SQL vs NoSQL · Q1 temporal -------------------------------------------
Q1_SQL = """
    SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais, COUNT(*) AS total
    FROM proyecto.accidentes a
    JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
    WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2025
    GROUP BY anio, u.pais ORDER BY anio, u.pais
"""
Q1_MONGO = [
    {"$group": {"_id": {"pais": "$pais", "anio": {"$year": "$fecha"}}, "total": {"$sum": 1}}},
    {"$sort": {"_id.anio": 1, "_id.pais": 1}},
]

# --- SQL vs NoSQL · Q9 geoespacial (≈5 km de Montevideo) ------------------
MVD = [-56.1645, -34.9011]  # [lng, lat]
Q9_MONGO = [
    {"$geoNear": {
        "near": {"type": "Point", "coordinates": MVD},
        "distanceField": "dist_m",
        "maxDistance": 5000,
        "spherical": True,
        "key": "ubicacion.coordenadas",
    }},
    {"$count": "n"},
]
# Bounding-box equivalente (±0.045° lat ≈ 5 km; ±0.055° lon a esa latitud)
Q9_SQL = """
    SELECT COUNT(*) AS n
    FROM proyecto.accidentes
    WHERE latitud  BETWEEN -34.9461 AND -34.8561
      AND longitud BETWEEN -56.2195 AND -56.1095
"""


# ════════════════════════════════════════════════════════════════════════════
# Primitivas de medición (idénticas al baseline)
# ════════════════════════════════════════════════════════════════════════════
def _resumen(tiempos: list[float]) -> dict:
    """Descarta la 1ª corrida (caché fría); mediana + p95 sobre el resto."""
    if len(tiempos) >= 2:
        muestra = tiempos[1:]
        mediana = statistics.median(muestra)
        p95 = sorted(muestra)[int(len(muestra) * 0.95)] if len(muestra) >= 2 else muestra[-1]
    elif tiempos:
        muestra, mediana, p95 = tiempos, tiempos[0], tiempos[0]
    else:
        muestra, mediana, p95 = [], None, None
    return {
        "tiempos_s": [round(t, 4) for t in tiempos],
        "muestra_s": [round(t, 4) for t in muestra],
        "mediana_ms": round(mediana * 1000, 2) if mediana is not None else None,
        "p95_ms": round(p95 * 1000, 2) if p95 is not None else None,
        "min_ms": round(min(muestra) * 1000, 2) if muestra else None,
        "max_ms": round(max(muestra) * 1000, 2) if muestra else None,
    }


def medir_pg(conn, sql: str, n: int = N_CORRIDAS, setup: list[str] | None = None) -> tuple[dict, list]:
    """Ejecuta `sql` n veces; devuelve (resumen, último_resultset).
    `setup` = sentencias SET aplicadas a la sesión antes de medir (p. ej. GUCs)."""
    cur = conn.cursor()
    if setup:
        for s in setup:
            cur.execute(s)
    tiempos, filas = [], None
    for _ in range(n):
        t0 = time.perf_counter()
        cur.execute(sql)
        filas = cur.fetchall()
        tiempos.append(time.perf_counter() - t0)
    # Reset de GUCs de sesión
    if setup:
        cur.execute("RESET enable_indexscan")
        cur.execute("RESET enable_bitmapscan")
        cur.execute("RESET enable_indexonlyscan")
    cur.close()
    return _resumen(tiempos), filas


def plan_pg(conn, sql: str, setup: list[str] | None = None) -> str:
    cur = conn.cursor()
    if setup:
        for s in setup:
            cur.execute(s)
    cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + sql)
    plan = "\n".join(r[0] for r in cur.fetchall())
    if setup:
        cur.execute("RESET enable_indexscan")
        cur.execute("RESET enable_bitmapscan")
        cur.execute("RESET enable_indexonlyscan")
    cur.close()
    return plan


def medir_mongo(col, pipeline: list, n: int = N_CORRIDAS) -> tuple[dict, list]:
    tiempos, res = [], None
    for _ in range(n):
        t0 = time.perf_counter()
        res = list(col.aggregate(pipeline, allowDiskUse=True))
        tiempos.append(time.perf_counter() - t0)
    return _resumen(tiempos), res


SEQSCAN_OFF = [
    "SET enable_indexscan = off",
    "SET enable_bitmapscan = off",
    "SET enable_indexonlyscan = off",
]


# ════════════════════════════════════════════════════════════════════════════
# Experimentos
# ════════════════════════════════════════════════════════════════════════════
def exp_opt1_q10(conn) -> dict:
    print("\n[OPT-1] Q10 COVID — índice parcial idx_accidentes_fecha_covid + reformulación sargable")
    antes, filas_a = medir_pg(conn, Q10_ANTES)
    despues, filas_d = medir_pg(conn, Q10_DESPUES)
    iguales = sorted(map(tuple, filas_a)) == sorted(map(tuple, filas_d))
    mejora = round(antes["mediana_ms"] / despues["mediana_ms"], 2) if despues["mediana_ms"] else None
    print(f"   ANTES (EXTRACT)  mediana={antes['mediana_ms']:.1f} ms  p95={antes['p95_ms']:.1f} ms")
    print(f"   DESPUÉS (rangos) mediana={despues['mediana_ms']:.1f} ms  p95={despues['p95_ms']:.1f} ms")
    print(f"   factor mejora = {mejora}x | resultados idénticos = {iguales} ({len(filas_a)} filas)")
    return {
        "optimizacion": "OPT-1 índice parcial covering idx_accidentes_fecha_covid + Q10 sargable",
        "indice": "idx_accidentes_fecha_covid (fecha, id_ubicacion) WHERE fecha ∈ [2018-01-01,2025-01-01)",
        "antes": antes, "despues": despues,
        "factor_mejora": mejora,
        "resultados_identicos": iguales,
        "filas_resultado": len(filas_a),
        "plan_antes": plan_pg(conn, Q10_ANTES),
        "plan_despues": plan_pg(conn, Q10_DESPUES),
    }


def exp_opt2_compuesto(conn) -> dict:
    print("\n[OPT-2] Índice compuesto idx_accidentes_gravedad_fuente (gravedad, id_fuente)")
    # Caso que SÍ aprovecha: fatalidades por país
    sin, fa = medir_pg(conn, DIST_FATAL, setup=list(SEQSCAN_OFF))
    con, fb = medir_pg(conn, DIST_FATAL)
    iguales_f = sorted(map(tuple, fa)) == sorted(map(tuple, fb))
    mejora_f = round(sin["mediana_ms"] / con["mediana_ms"], 2) if con["mediana_ms"] else None
    print(f"   [fatal/país]  SIN índice(seqscan)={sin['mediana_ms']:.1f} ms  "
          f"CON índice={con['mediana_ms']:.1f} ms  factor={mejora_f}x  iguales={iguales_f}")
    # Caso que NO aprovecha: distribución total (full table)
    sin2, ta = medir_pg(conn, DIST_TOTAL, setup=list(SEQSCAN_OFF))
    con2, tb = medir_pg(conn, DIST_TOTAL)
    iguales_t = sorted(map(tuple, ta)) == sorted(map(tuple, tb))
    mejora_t = round(sin2["mediana_ms"] / con2["mediana_ms"], 2) if con2["mediana_ms"] else None
    print(f"   [total]       SIN índice(seqscan)={sin2['mediana_ms']:.1f} ms  "
          f"defecto={con2['mediana_ms']:.1f} ms  factor={mejora_t}x  iguales={iguales_t}")
    return {
        "optimizacion": "OPT-2 índice compuesto (gravedad, id_fuente)",
        "indice": "idx_accidentes_gravedad_fuente (gravedad, id_fuente) — preexistente desde EC3",
        "caso_aprovecha_fatal_por_pais": {
            "consulta": "SELECT id_fuente, COUNT(*) WHERE gravedad='fatal' GROUP BY id_fuente",
            "sin_indice": sin, "con_indice": con,
            "factor_mejora": mejora_f, "resultados_identicos": iguales_f,
            "plan_con_indice": plan_pg(conn, DIST_FATAL),
        },
        "caso_no_aprovecha_distribucion_total": {
            "consulta": "SELECT id_fuente, gravedad, COUNT(*) WHERE gravedad IS NOT NULL GROUP BY id_fuente, gravedad",
            "sin_indice": sin2, "con_indice_o_defecto": con2,
            "factor_mejora": mejora_t, "resultados_identicos": iguales_t,
            "nota": "Sin predicado selectivo el índice solo habilita un Index Only Scan sobre TODA la "
                    "tabla (lee ~9,27 M tuplas, Heap Fetches 0): mejora modesta (~1,4x vs Seq Scan). El gran "
                    "beneficio del compuesto aparece solo con predicado selectivo en gravedad (p. ej. 'fatal').",
            "plan_defecto": plan_pg(conn, DIST_TOTAL),
        },
    }


def exp_sql_vs_nosql(conn, col) -> dict:
    print("\n[SQL vs NoSQL]")
    # Q1 temporal
    q1pg, r_pg = medir_pg(conn, Q1_SQL)
    q1mo, r_mo = medir_mongo(col, Q1_MONGO)
    print(f"   Q1 temporal   PostgreSQL={q1pg['mediana_ms']:.1f} ms ({len(r_pg)} grupos)  |  "
          f"MongoDB={q1mo['mediana_ms']:.1f} ms ({len(r_mo)} grupos)")
    # Q9 geoespacial
    q9pg, r9pg = medir_pg(conn, Q9_SQL)
    n_sql = r9pg[0][0] if r9pg else None
    q9mo, r9mo = medir_mongo(col, Q9_MONGO)
    n_mongo = r9mo[0]["n"] if r9mo else 0
    print(f"   Q9 geoespacial PostgreSQL(bbox, sin idx espacial)={q9pg['mediana_ms']:.1f} ms (n={n_sql})  |  "
          f"MongoDB(2dsphere)={q9mo['mediana_ms']:.1f} ms (n={n_mongo})")
    return {
        "Q1_temporal": {
            "descripcion": "Siniestros por país y año (2018–2025)",
            "postgresql": {**q1pg, "grupos": len(r_pg)},
            "mongodb": {**q1mo, "grupos": len(r_mo)},
        },
        "Q9_geoespacial": {
            "descripcion": "Siniestros a ≤5 km de Montevideo",
            "postgresql_bbox_sin_indice": {**q9pg, "n": n_sql,
                                           "nota": "PostgreSQL no tiene índice espacial; bounding-box → Seq Scan."},
            "mongodb_2dsphere": {**q9mo, "n": n_mongo,
                                 "nota": "Índice 2dsphere sobre ubicacion.coordenadas; $geoNear esférico."},
            "nota_comparabilidad": "Geometrías distintas (caja vs círculo) y conteos de colección distintos "
                                   "(PG 9,27M vs Mongo 8,78M): comparar TIEMPOS de la consulta idiomática, no el N.",
        },
    }


def main():
    ts = datetime.datetime.now()
    print("=" * 70)
    print(f"BENCH OPTIMIZACIÓN — {ts.isoformat()}")
    print(f"PG={PG_READ['host']}:{PG_READ['port']}/{PG_READ['dbname']} (serial) | Mongo={MONGO_DB}")
    print("=" * 70)

    reporte = {
        "metadata": {
            "timestamp": ts.isoformat(),
            "plataforma": sys.platform,
            "metodologia": "5 corridas, descartar 1ª (caché fría), mediana+p95, serial "
                           "(max_parallel_workers_per_gather=0), seed=42 — idéntica al baseline §4.2.6",
            "n_corridas": N_CORRIDAS,
        },
        "OPT1_q10_indice_parcial": None,
        "OPT2_indice_compuesto": None,
        "sql_vs_nosql": None,
    }

    conn = psycopg2.connect(**PG_READ)
    conn.autocommit = True
    reporte["OPT1_q10_indice_parcial"] = exp_opt1_q10(conn)
    reporte["OPT2_indice_compuesto"] = exp_opt2_compuesto(conn)

    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=8000)
        col = client[MONGO_DB]["accidentes"]
        col.estimated_document_count()  # fuerza selección de servidor
        reporte["sql_vs_nosql"] = exp_sql_vs_nosql(conn, col)
        client.close()
    except Exception as exc:  # noqa: BLE001
        print(f"   [WARN] MongoDB no disponible: {exc}")
        reporte["sql_vs_nosql"] = {"error": str(exc)}
    conn.close()

    out = LOG_PATH / f"reporte_optimizacion_{ts.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(reporte, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("\n" + "=" * 70)
    print(f"JSON: {out}")
    print("=" * 70)
    return reporte


if __name__ == "__main__":
    main()
