import sys
import logging
from pathlib import Path

import pandas as pd
import numpy as np
from pymongo import ReplaceOne

# Bootstrap: raíz del repo en sys.path (este archivo está en etl/load/).
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import get_mongo_client, MONGO_DB, LOG_DIR

logging.basicConfig(
    filename=str(LOG_DIR / 'etl.log'),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_client():
    client = get_mongo_client(serverSelectionTimeoutMS=5000)
    client.server_info()
    print("✅ Conectado a MongoDB")
    return client

def limpiar_valor(v):
    if v is None:
        return None
    if isinstance(v, float) and np.isnan(v):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, 'item'):
        return v.item()
    return v

def fila_a_documento(row, pais, id_fuente):
    lat = limpiar_valor(row.get('latitud'))
    lon = limpiar_valor(row.get('longitud'))
    pais_val = limpiar_valor(row.get('pais', pais))

    coordenadas = (
        {'type': 'Point', 'coordinates': [lon, lat]}
        if lat is not None and lon is not None
        else None
    )

    return {
        'clave_natural':  limpiar_valor(row.get('clave_natural')),
        'pais':           pais_val,
        'fecha':          limpiar_valor(row.get('fecha')),
        'hora':           limpiar_valor(row.get('hora')),
        'tipo_accidente': limpiar_valor(row.get('tipo_accidente')),
        'gravedad':       limpiar_valor(row.get('gravedad')),
        'id_fuente':      id_fuente,
        'ubicacion': {
            'pais':        pais_val,
            'region':      limpiar_valor(row.get('region')),
            'municipio':   limpiar_valor(row.get('municipio')),
            'coordenadas': coordenadas,
        },
    }

def cargar_pais_mongo(db, df, pais, id_fuente, batch_size=5000):
    """Carga IDEMPOTENTE en MongoDB: replace_one(upsert=True) por clave_natural.

    Reemplaza el insert_many plano (que duplicaba en cada corrida). Dedup
    intra-carga por clave_natural y bulk_write de ReplaceOne. Devuelve
    (total_upsertados, errores); loguea altas vs modificaciones.
    """
    collection = db.accidentes
    # Índice único por clave_natural (idempotente; no-op si ya existe).
    collection.create_index('clave_natural', unique=True, name='ix_clave_natural')

    if 'clave_natural' in df.columns:
        df = df.drop_duplicates(subset='clave_natural', keep='last')

    nuevos = modif = errores = 0

    for i in range(0, len(df), batch_size):
        batch = df.iloc[i:i+batch_size]
        ops = []
        for _, row in batch.iterrows():
            try:
                doc = fila_a_documento(row, pais, id_fuente)
                ops.append(ReplaceOne({'clave_natural': doc['clave_natural']},
                                      doc, upsert=True))
            except Exception as e:
                errores += 1
                logging.warning(f"[LOAD_NOSQL] Error doc: {e}")

        if ops:
            try:
                result = collection.bulk_write(ops, ordered=False)
                nuevos += result.upserted_count
                modif  += result.modified_count
            except Exception as e:
                errores += len(ops)
                logging.error(f"[LOAD_NOSQL] Error batch: {e}")

    total = nuevos + modif
    logging.info(f"[LOAD_NOSQL] {pais}: {total} upsertados "
                 f"({nuevos} nuevos / {modif} modif), {errores} err")
    return total, errores

def crear_indices(db):
    """Crea (idempotente) todos los índices documentados de la colección
    'accidentes', incluido el 2dsphere obligatorio para Q9. Debe llamarse
    DESPUÉS de la carga: db.accidentes.drop() elimina la colección y sus
    índices, por lo que recrearlos al inicio (sobre una colección vacía) no
    sobrevive si otro proceso vuelve a dropear. Crearlos al final garantiza
    que existan sobre los datos cargados (ver §11 CLAUDE.md y mongo-rs-init.js)."""
    col = db.accidentes
    # Clave natural única: base de la idempotencia (replace_one upsert).
    col.create_index('clave_natural', unique=True, name='ix_clave_natural')
    col.create_index([('pais', 1)])
    col.create_index([('fecha', 1)])
    col.create_index([('pais', 1), ('fecha', 1)])
    col.create_index([('gravedad', 1)])
    col.create_index([('tipo_accidente', 1)])
    # 2dsphere: orden GeoJSON [longitud, latitud]; v2 es sparse → ignora los
    # documentos con coordenadas NULL (España y ~55% de Brasil).
    col.create_index([('ubicacion.coordenadas', '2dsphere')], name='ix_coord_2dsphere')
    print("✅ Índices creados (clave_natural único, pais, fecha, pais+fecha, gravedad, tipo, 2dsphere)")
    logging.info("[LOAD_NOSQL] Índices creados (incluye 2dsphere)")


def cargar_todos_mongo(datos_transformados, limpiar=False):
    print("\n📥 Iniciando carga en MongoDB...")
    logging.info("=== INICIO CARGA NOSQL ===")

    client = get_client()
    db     = client[MONGO_DB]

    if limpiar:
        db.accidentes.drop()
        print("🧹 Colección limpiada")

    # (nombre, df, id_fuente) — id_fuente es obligatorio en cargar_pais_mongo
    paises = [
        ('uruguay', datos_transformados['uruguay'], 1),
        ('brasil',  datos_transformados['brasil'],  2),
        ('espana',  datos_transformados['espana'],  3),
    ]

    for nombre, df, id_fuente in paises:
        print(f"\n⏳ Cargando {nombre.upper()} en MongoDB ({len(df)} docs)...")
        ins, err = cargar_pais_mongo(db, df, nombre, id_fuente)
        logging.info(f"[LOAD_NOSQL] {nombre.upper()}: {ins} insertados, {err} errores")
        print(f"✅ {nombre.upper()}: {ins} insertados | {err} errores")

    crear_indices(db)   # índices DESPUÉS de la carga (incluye 2dsphere para Q9)

    total = db.accidentes.count_documents({})
    print(f"\n📊 Total documentos en MongoDB: {total:,}")
    logging.info(f"[LOAD_NOSQL] Total documentos: {total}")

    client.close()
    logging.info("=== FIN CARGA NOSQL ===")
    print("\n✅ Carga MongoDB completada")

if __name__ == '__main__':
    from extract import extraer_todos
    from transform import transformar_todos
    datos_raw = extraer_todos()
    datos_tf  = transformar_todos(datos_raw)
    cargar_todos_mongo(datos_tf, limpiar=True)
