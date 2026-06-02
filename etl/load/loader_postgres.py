import pandas as pd
import psycopg2
import os
import logging
import numpy as np
from dotenv import load_dotenv

load_dotenv('/app/config/.env')

DB_CONFIG = {
    'host':     os.getenv('PG_HOST'),
    'port':     int(os.getenv('PG_PORT', 5432)),
    'user':     os.getenv('PG_USER'),
    'password': os.getenv('PG_PASSWORD'),
    'dbname':   os.getenv('PG_DB'),
}

LOG_PATH = os.getenv('LOG_PATH', '/app/logs')
logging.basicConfig(
    filename=LOG_PATH + '/etl.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_conn():
    return psycopg2.connect(**DB_CONFIG)

def limpiar(valor):
    """Convierte tipos numpy a tipos nativos de Python."""
    if valor is None or (isinstance(valor, float) and np.isnan(valor)):
        return None
    if isinstance(valor, (np.integer,)):
        return int(valor)
    if isinstance(valor, (np.floating,)):
        return float(valor)
    if isinstance(valor, pd.NaT.__class__):
        return None
    return valor

FUENTES = [
    (1, 'UNASEV',  'Uruguay', 'CSV',  'https://unasev.gub.uy',                           'Anual'),
    (2, 'RENAEST', 'Brasil',  'CSV',  'https://dados.transportes.gov.br/dataset/renaest', 'Anual'),
    (3, 'DGT',     'España',  'CSV',  'https://www.dgt.es',                               'Anual'),
]

def cargar_fuentes(conn):
    cur = conn.cursor()
    for f in FUENTES:
        cur.execute("""
            INSERT INTO proyecto.fuente_dato
                (id_fuente, nombre_organismo, pais_origen, formato, url_oficial, frecuencia_actualizacion)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (id_fuente) DO UPDATE
                SET nombre_organismo         = EXCLUDED.nombre_organismo,
                    formato                  = EXCLUDED.formato,
                    url_oficial              = EXCLUDED.url_oficial
        """, f)
    conn.commit()
    cur.close()
    logging.info("[LOAD_SQL] Fuentes insertadas/actualizadas")
    print("✅ Fuentes cargadas")

def cargar_rechazados(conn, df_rechazados):
    cur = conn.cursor()
    # La tabla proyecto.rechazados ya existe (creada por init.sql)
    for _, row in df_rechazados.iterrows():
        cur.execute("""
            INSERT INTO proyecto.rechazados (motivo_rechazo, fecha_procesamiento, datos_raw)
            VALUES (%s, %s, %s)
        """, (
            row.get('motivo_rechazo', 'Desconocido'),
            row.get('fecha_procesamiento', pd.Timestamp.now()),
            str(row.to_dict())[:500]
        ))
    conn.commit()
    cur.close()
    logging.info(f"[LOAD_SQL] Rechazados: {len(df_rechazados)}")
    print(f"✅ Rechazados cargados: {len(df_rechazados)}")

def cargar_pais(conn, df, id_fuente):
    cur = conn.cursor()
    insertados = 0
    errores = 0

    for _, row in df.iterrows():
        try:
            # 1. Ubicacion
            cur.execute("""
                INSERT INTO proyecto.ubicacion (id_ubicacion, pais, region, municipio)
                VALUES (DEFAULT, %s, %s, %s) RETURNING id_ubicacion
            """, (
                limpiar(row.get('pais')),
                limpiar(row.get('region')),
                limpiar(row.get('municipio')),
            ))
            id_ubicacion = cur.fetchone()[0]

            # 2. Vehiculo
            cur.execute("""
                INSERT INTO proyecto.vehiculo (id_vehiculo, tipo_vehiculo)
                VALUES (DEFAULT, %s) RETURNING id_vehiculo
            """, (limpiar(row.get('tipo_vehiculo', 'Desconocido')),))
            id_vehiculo = cur.fetchone()[0]

            # 3. Accidente (sin id_persona — tabla persona eliminada del modelo)
            cur.execute("""
                INSERT INTO proyecto.accidentes
                    (fecha, hora, tipo_accidente, gravedad,
                     latitud, longitud,
                     id_ubicacion, id_vehiculo, id_fuente)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                limpiar(row.get('fecha')),
                limpiar(row.get('hora')),
                limpiar(row.get('tipo_accidente')),
                limpiar(row.get('gravedad')),
                limpiar(row.get('latitud')),
                limpiar(row.get('longitud')),
                id_ubicacion,
                id_vehiculo,
                id_fuente,
            ))
            insertados += 1

        except Exception as e:
            errores += 1
            conn.rollback()
            if errores <= 3:
                print(f"   ⚠️ Error ejemplo: {e}")
            logging.warning(f"[LOAD_SQL] Error fila: {e}")
            continue

        if insertados % 10000 == 0:
            conn.commit()
            print(f"   ... {insertados} registros insertados")

    conn.commit()
    cur.close()
    return insertados, errores

def limpiar_tablas(conn):
    """Limpia todas las tablas para re-ejecución idempotente."""
    cur = conn.cursor()
    # DELETE en vez de TRUNCATE — etl_user tiene DELETE pero no TRUNCATE
    for tabla in ['proyecto.accidentes', 'proyecto.vehiculo',
                  'proyecto.ubicacion', 'proyecto.rechazados']:
        cur.execute(f"DELETE FROM {tabla}")
    conn.commit()
    cur.close()
    print("🧹 Tablas limpiadas")
    logging.info("[LOAD_SQL] Tablas limpiadas")

def cargar_todos(datos_transformados, limpiar=False):
    print("\n📥 Iniciando carga en PostgreSQL...")
    logging.info("=== INICIO CARGA SQL ===")
    conn = get_conn()

    if limpiar:
        limpiar_tablas(conn)

    cargar_fuentes(conn)

    paises = [
        ('uruguay', 1),
        ('brasil',  2),
        ('espana',  3),
    ]

    for nombre, id_fuente in paises:
        df = datos_transformados[nombre]
        print(f"\n⏳ Cargando {nombre.upper()} ({len(df)} registros)...")
        ins, err = cargar_pais(conn, df, id_fuente)
        logging.info(f"[LOAD_SQL] {nombre.upper()}: {ins} insertados, {err} errores")
        print(f"✅ {nombre.upper()}: {ins} insertados | {err} errores")

    cargar_rechazados(conn, datos_transformados['rechazados'])
    conn.close()
    logging.info("=== FIN CARGA SQL ===")
    print("\n✅ Carga SQL completada")

if __name__ == '__main__':
    from extract import extraer_todos
    from transform import transformar_todos
    datos_raw = extraer_todos()
    datos_tf  = transformar_todos(datos_raw)
    cargar_todos(datos_tf, limpiar=True)
