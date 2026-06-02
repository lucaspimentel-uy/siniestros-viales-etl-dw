"""
main_por_pais.py — Pipeline completo país por país
Brasil usa staging en PostgreSQL para evitar OOM con archivos grandes.
"""
import gc
import os
import pandas as pd
from dotenv import load_dotenv
load_dotenv('/app/config/.env')

from extract.extractor import extraer_uruguay, extraer_espana
from transform.transformer import transformar_uruguay, transformar_espana
from extract.extract_brasil_chunks import cargar_brasil_chunks
from load.loader_postgres import get_conn, cargar_fuentes, cargar_pais, limpiar_tablas, cargar_rechazados
from load.loader_mongo import get_client, cargar_pais_mongo

MONGO_DB = os.getenv('MONGO_DB')

# ── Inicializar bases ──────────────────────────────────────────────────────
conn = get_conn()
limpiar_tablas(conn)
cargar_fuentes(conn)
conn.close()

client = get_client()
db = client[MONGO_DB]
db['accidentes'].drop()
print("🧹 Tablas y colección limpiadas\n")

rechazados_total = []

# ══════════════════════════════════════════════════════════════════
# URUGUAY
# ══════════════════════════════════════════════════════════════════
print("📌 Procesando URUGUAY...")
df_raw_uy = extraer_uruguay()
df_uy, rech_uy = transformar_uruguay(df_raw_uy)
del df_raw_uy; gc.collect()

conn = get_conn()
ins, err = cargar_pais(conn, df_uy, 1)
print(f"   SQL: {ins:,} insertados | {err} errores")
conn.close()

ins_m, err_m = cargar_pais_mongo(db, df_uy, 'uruguay')
print(f"   MongoDB: {ins_m:,} insertados")
rechazados_total.append(rech_uy)
del df_uy; gc.collect()

# ══════════════════════════════════════════════════════════════════
# BRASIL — chunks directos sin staging
# ══════════════════════════════════════════════════════════════════
print("\n📌 Procesando BRASIL (chunks directos)...")
total_sql_br, total_mongo_br = cargar_brasil_chunks()

# ══════════════════════════════════════════════════════════════════
# ESPAÑA
# ══════════════════════════════════════════════════════════════════
print("\n📌 Procesando ESPAÑA...")
df_raw_es = extraer_espana()
df_es, rech_es = transformar_espana(df_raw_es)
del df_raw_es; gc.collect()

conn = get_conn()
ins, err = cargar_pais(conn, df_es, 3)
print(f"   SQL: {ins:,} insertados | {err} errores")
conn.close()

ins_m, err_m = cargar_pais_mongo(db, df_es, 'espana')
print(f"   MongoDB: {ins_m:,} insertados")
rechazados_total.append(rech_es)
del df_es; gc.collect()

# ══════════════════════════════════════════════════════════════════
# RECHAZADOS
# ══════════════════════════════════════════════════════════════════
conn = get_conn()
df_rech = pd.concat([r for r in rechazados_total if len(r) > 0], ignore_index=True)
cargar_rechazados(conn, df_rech)
conn.close()
client.close()

print(f"\n✅ Pipeline completado")
print(f"   Uruguay:  {ins:,}")
print(f"   Brasil:   {total_sql_br:,}")
print(f"   Rechazados: {len(df_rech):,}")
