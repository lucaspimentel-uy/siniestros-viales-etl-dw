r"""
verify_server.py — Verificacion post-carga en el server UTEC (sin psql, sin -c).

Corre TODOS los chequeos y los imprime, para no depender de comandos largos en la
terminal de Jupyter. Usa config.py (conecta como etl_user a grp04db) y pymongo.

Uso (desde /app):
    APP_ENV=server python verify_server.py
"""
import os
import sys

sys.path.insert(0, os.getcwd())   # encuentra config.py si se corre desde /app
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import config

print("=" * 56)
print(f"PostgreSQL: {config.PG_HOST}:{config.PG_PORT}/{config.PG_DB} (user {config.PG_USER})")
print("=" * 56)

c = config.get_pg_conn()
cur = c.cursor()
cur.execute("SET max_parallel_workers_per_gather = 0")

print("\n-- Conteo por pais (matview mv_acc_anio_pais) --")
cur.execute("SELECT pais, SUM(total) AS t FROM proyecto.mv_acc_anio_pais "
            "GROUP BY pais ORDER BY t DESC")
filas = cur.fetchall()
for pais, total in filas:
    print(f"   {pais:12s} {int(total):>12,}")
cur.execute("SELECT COALESCE(SUM(total),0) FROM proyecto.mv_acc_anio_pais")
print(f"   {'TOTAL(matview)':12s} {int(cur.fetchone()[0]):>12,}")

print("\n-- Tablas (filas) --")
for t in ("accidentes", "ubicacion", "vehiculo", "condicion_climatica",
          "indicador_who", "rechazados"):
    try:
        cur.execute(f"SELECT COUNT(*) FROM proyecto.{t}")
        print(f"   {t:22s} {int(cur.fetchone()[0]):>12,}")
    except Exception as e:
        c.rollback()
        print(f"   {t:22s} ERROR: {str(e).strip()[:60]}")

print("\n-- clave_natural unica? (UNIQUE en el esquema lo garantiza) --")
try:
    cur.execute("SELECT COUNT(*), COUNT(DISTINCT clave_natural) FROM proyecto.accidentes")
    tot, dis = cur.fetchone()
    estado = "OK (sin duplicados)" if tot == dis else "DUPLICADOS!"
    print(f"   count={int(tot):,}  distinct={int(dis):,}  -> {estado}")
except Exception as e:
    c.rollback()
    print(f"   ERROR: {str(e).strip()[:80]}")

print("\n-- Matviews del dashboard --")
cur.execute("SELECT matviewname FROM pg_matviews WHERE schemaname='proyecto' ORDER BY 1")
mvs = [r[0] for r in cur.fetchall()]
for mv in mvs:
    cur.execute(f"SELECT COUNT(*) FROM proyecto.{mv}")
    print(f"   {mv:26s} {int(cur.fetchone()[0]):>8,} filas")
c.close()

print("\n" + "=" * 56)
print("MongoDB")
print("=" * 56)
try:
    m = config.get_mongo_client(serverSelectionTimeoutMS=8000)
    col = m[config.MONGO_DB].accidentes
    print(f"   docs accidentes : {col.count_documents({}):,}")
    print(f"   indices         : {[i['name'] for i in col.list_indexes()]}")
    m.close()
except Exception as e:
    print(f"   ERROR Mongo: {str(e).strip()[:100]}")

print("\nVerificacion completada.")
