"""
recarga_es_mongo.py — Completa la carga de ESPAÑA en MongoDB (solo NoSQL).

CONTEXTO
--------
PostgreSQL tiene las 670.418 filas de España (DGT nacional, 2018–2024), pero
MongoDB solo tenía 183.238: años 2018, 2019, 2023 y 2024 AUSENTES; 2020 y 2022
PARCIALES; 2021 completo. Causa: España se carga ÚLTIMA en `cargar_todos_mongo`
(después de Brasil 8,37 M y Uruguay), y la corrida full original quedó
interrumpida durante el tramo de España. Brasil y Uruguay quedaron completos
(coinciden con PostgreSQL al registro).

POR QUÉ UPSERT SIN BORRAR (idempotente, sin duplicados)
-------------------------------------------------------
La `clave_natural` de España = md5('3|' + hash de la fila CRUDA de DGT). NO
cambió: España se lee latin-1 real (no hubo arreglo de encoding como en Uruguay,
cuya clave sí mutó). Se verificó que las clave_natural de los 183.238 docs
existentes están TODAS en PostgreSQL → son un subconjunto de las 670.418. Por
eso basta un UPSERT (`replace_one` por clave_natural, índice único): reemplaza
los 183.238 existentes EN SU LUGAR y agrega los ~487.180 faltantes. Resultado:
670.418 docs ES, sin duplicados.

ALCANCE / SEGURIDAD
-------------------
· Solo MongoDB, solo España. NO modifica PostgreSQL, Brasil ni Uruguay.
· Idempotente: re-ejecutarlo deja el mismo estado final.
· Usa el código real del ETL: extraer_espana / transformar_espana /
  cargar_pais_mongo / crear_indices. Correr standalone (sin Brasil en memoria)
  es liviano y completa sin OOM.

USO (desde la raíz del repo, stack docker arriba, APP_ENV=local):
    PYTHONIOENCODING=utf-8 python scripts/recarga_es_mongo.py
"""
import sys
import time
from pathlib import Path

# Bootstrap: raíz del repo en sys.path (este archivo está en scripts/).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import get_pg_conn, get_mongo_client, MONGO_DB  # noqa: E402
from etl.extract.extractor import extraer_espana  # noqa: E402
from etl.transform.transformer import transformar_espana  # noqa: E402
from etl.load.loader_mongo import cargar_pais_mongo, crear_indices  # noqa: E402

ID_FUENTE_ES = 3


def _scalar(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchone()[0]


def _por_anio_pg(cur):
    cur.execute("""
        SELECT EXTRACT(YEAR FROM fecha)::int, COUNT(*)
        FROM proyecto.accidentes WHERE id_fuente=%s
        GROUP BY 1 ORDER BY 1""", (ID_FUENTE_ES,))
    return dict(cur.fetchall())


def _por_anio_mongo(col):
    out = {}
    for r in col.aggregate([
        {"$match": {"pais": "España"}},
        {"$group": {"_id": {"$year": "$fecha"}, "n": {"$sum": 1}}},
    ]):
        out[r["_id"]] = r["n"]
    return out


def main():
    print("=" * 68)
    print(" RECARGA ESPAÑA en MongoDB (completar carga interrumpida)")
    print("=" * 68)

    # ── Estado ANTES ─────────────────────────────────────────────────────────
    conn = get_pg_conn()
    cur = conn.cursor()
    pg_es = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE id_fuente=%s", (ID_FUENTE_ES,))
    pg_anio = _por_anio_pg(cur)
    cur.close()

    client = get_mongo_client(serverSelectionTimeoutMS=8000)
    db = client[MONGO_DB]
    col = db.accidentes
    es_antes = col.count_documents({"pais": "España"})
    total_antes = col.estimated_document_count()
    mongo_anio_antes = _por_anio_mongo(col)
    print(f"\n[ANTES] Mongo ES: {es_antes:,}  | PG ES: {pg_es:,}  | total Mongo: {total_antes:,}")
    print("        por año (PG → Mongo):")
    for y in sorted(pg_anio):
        print(f"          {y}: {pg_anio[y]:>8,} → {mongo_anio_antes.get(y, 0):>8,}")

    # ── 1. EXTRACT + TRANSFORM España (código real del ETL) ──────────────────
    print("\n[1] EXTRACT + TRANSFORM España")
    t0 = time.perf_counter()
    df_raw = extraer_espana()
    if df_raw is None or len(df_raw) == 0:
        print("❌ No se pudo leer el CSV de España. Abortando (no se tocó nada).")
        client.close()
        conn.close()
        sys.exit(1)
    df_es, rech_es = transformar_espana(df_raw)
    n_claves = df_es["clave_natural"].nunique() if "clave_natural" in df_es.columns else 0
    print(f"    crudas: {len(df_raw):,} | válidas: {len(df_es):,} | claves únicas: {n_claves:,}"
          f" | rechazadas: {len(rech_es):,}  ({time.perf_counter()-t0:.1f}s)")

    # ── 2. UPSERT en MongoDB (sin borrar; idempotente por clave_natural) ─────
    print("\n[2] UPSERT España en MongoDB (replace_one por clave_natural)")
    t0 = time.perf_counter()
    ins_m, err_m = cargar_pais_mongo(db, df_es, "espana", ID_FUENTE_ES)
    print(f"    upsertados: {ins_m:,} | errores: {err_m}  ({time.perf_counter()-t0:.1f}s)")

    # ── 3. Índices (idempotente; incluye 2dsphere para Q9) ───────────────────
    # Tolerante a IndexOptionsConflict (code 85): el 2dsphere ya existe en la
    # colección bajo su nombre por defecto (`ubicacion.coordenadas_2dsphere`,
    # creado por mongo-rs-init.js), mientras que crear_indices() lo pide como
    # `ix_coord_2dsphere`. Mismo índice, distinto nombre → no es un error real
    # (el índice de Q9 está activo); no debe abortar la verificación final.
    print("\n[3] Índices (idempotente)")
    from pymongo.errors import OperationFailure  # noqa: PLC0415
    try:
        crear_indices(db)
    except OperationFailure as e:
        if e.code == 85:  # IndexOptionsConflict — el índice ya existe (otro nombre)
            print(f"    (índices ya presentes, se omite recrear: {e.details.get('errmsg', e)})")
        else:
            raise

    # ── 4. VERIFICACIÓN contra PostgreSQL (fuente de verdad) ─────────────────
    print("\n[4] VERIFICACIÓN")
    es_desp = col.count_documents({"pais": "España"})
    total_desp = col.estimated_document_count()
    mongo_anio_desp = _por_anio_mongo(col)
    print(f"    Mongo ES: {es_antes:,} → {es_desp:,}   (PG: {pg_es:,})")
    print(f"    Mongo total: {total_antes:,} → {total_desp:,}")
    print("    por año (PG → Mongo):")
    ok_anios = True
    for y in sorted(pg_anio):
        m = mongo_anio_desp.get(y, 0)
        flag = "OK" if m == pg_anio[y] else "<-- difiere"
        if m != pg_anio[y]:
            ok_anios = False
        print(f"          {y}: {pg_anio[y]:>8,} → {m:>8,}  {flag}")

    client.close()
    conn.close()

    ok = (es_desp == pg_es and ok_anios)
    if es_desp > pg_es:
        print(f"\n⚠️  Mongo ES ({es_desp:,}) > PG ES ({pg_es:,}): posibles huérfanos por clave_natural.")
    print("\n" + ("✅ RECARGA OK — España completa en MongoDB (mirror de PostgreSQL)."
                  if ok else "⚠️  Revisar: el conteo no coincide con PostgreSQL."))
    print("=" * 68)
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
