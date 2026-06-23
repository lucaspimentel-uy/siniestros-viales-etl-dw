import sys
import hashlib
import logging
import time
from pathlib import Path

import pandas as pd

# Bootstrap: raíz del repo en sys.path (este archivo está en etl/cdc/).
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import get_pg_conn, get_mongo_client, MONGO_DB, LOG_DIR

logging.basicConfig(
    filename=str(LOG_DIR / 'cdc.log'),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Mapa pais (codigo interno del CDC) -> valor real en proyecto.ubicacion.pais.
# El high-water-mark se DERIVA de los datos (MAX(fecha) ya cargada por pais), no de
# una columna de cdc_control: el esquema desplegado (sql/init.sql) registra la corrida
# (tabla_destino/ultima_carga/registros_*/modo_carga/estado), no la fecha tope.
PAIS_DW = {'uruguay': 'Uruguay', 'brasil': 'Brasil', 'espana': 'España'}


def crear_tabla_control(conn):
    """Verifica/crea cdc_control con el MISMO esquema que sql/init.sql.

    En el stack normal la tabla YA existe (la crea init.sql, cuyo dueño es el
    superusuario) y el rol del ETL (etl_user) NO tiene privilegio DDL sobre el
    esquema: por eso el CREATE se intenta de forma tolerante y, si el rol no puede
    crear, se hace rollback y se confirma que la tabla exista (caso normal)."""
    cur = conn.cursor()
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS proyecto.cdc_control (
                id_cdc                SERIAL PRIMARY KEY,
                tabla_destino         VARCHAR(60)  NOT NULL,
                ultima_carga          TIMESTAMP    NOT NULL DEFAULT NOW(),
                registros_nuevos      INT          DEFAULT 0,
                registros_modificados INT          DEFAULT 0,
                modo_carga            VARCHAR(20)  CHECK (modo_carga IN ('full', 'incremental')),
                estado                VARCHAR(20)  CHECK (estado IN ('ok', 'error', 'running'))
            )
        """)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logging.info(f"[CDC] No se pudo CREATE cdc_control ({exc}); se asume preexistente.")
        cur.execute("SELECT to_regclass('proyecto.cdc_control')")
        if cur.fetchone()[0] is None:
            cur.close()
            raise RuntimeError("proyecto.cdc_control no existe y el rol no puede crearla")
    cur.close()
    print("✅ Tabla CDC control verificada")
    logging.info("[CDC] Tabla control verificada")

def get_ultima_fecha(conn, pais):
    """High-water-mark: la fecha mas reciente YA cargada para ese pais.
    Se deriva de proyecto.accidentes (no de cdc_control). Devuelve None si el pais
    no tiene datos todavia (primera ejecucion)."""
    pais_dw = PAIS_DW.get(pais)
    if pais_dw is None:
        return None
    cur = conn.cursor()
    cur.execute("""
        SELECT MAX(a.fecha)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        WHERE u.pais = %s
    """, (pais_dw,))
    row = cur.fetchone()
    cur.close()
    return row[0] if row else None

def actualizar_control(conn, tabla_destino, registros_nuevos, registros_modificados=0,
                       modo_carga='incremental', estado='ok'):
    """Registra una corrida en cdc_control (esquema sql/init.sql)."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO proyecto.cdc_control
            (tabla_destino, registros_nuevos, registros_modificados, modo_carga, estado)
        VALUES (%s, %s, %s, %s, %s)
    """, (tabla_destino, int(registros_nuevos), int(registros_modificados), modo_carga, estado))
    conn.commit()
    cur.close()

def carga_incremental_sql(conn, df, pais, id_fuente):
    from load.loader_postgres import cargar_pais

    tabla_destino = f"accidentes_{pais}"
    ultima_fecha = get_ultima_fecha(conn, pais)

    if ultima_fecha:
        df_nuevo = df[df['fecha'] > pd.Timestamp(ultima_fecha)]
        print(f"   📅 Última fecha procesada: {ultima_fecha}")
        print(f"   📊 Registros nuevos: {len(df_nuevo)}")
    else:
        df_nuevo = df
        print(f"   📅 Primera ejecución — cargando todo")
        print(f"   📊 Registros: {len(df_nuevo)}")

    if len(df_nuevo) == 0:
        print(f"   ℹ️  No hay registros nuevos para {pais}")
        logging.info(f"[CDC] {pais}: sin registros nuevos")
        actualizar_control(conn, tabla_destino, 0, 0, 'incremental', 'ok')
        return 0

    ins, err = cargar_pais(conn, df_nuevo, id_fuente)
    # En el filtro incremental (fecha > watermark) todo es alta -> registros_nuevos=ins.
    actualizar_control(conn, tabla_destino, ins, 0, 'incremental', 'ok')

    logging.info(f"[CDC] {pais}: {ins} nuevos registros insertados")
    return ins

def carga_incremental_mongo(db, df, pais, ultima_fecha, id_fuente):
    from load.loader_mongo import cargar_pais_mongo

    if ultima_fecha:
        df_nuevo = df[df['fecha'] > pd.Timestamp(ultima_fecha)]
    else:
        df_nuevo = df

    if len(df_nuevo) == 0:
        print(f"   ℹ️  No hay documentos nuevos para {pais} en MongoDB")
        return 0

    ins, err = cargar_pais_mongo(db, df_nuevo, pais, id_fuente)
    logging.info(f"[CDC] MongoDB {pais}: {ins} documentos insertados")
    return ins

def simular_nuevos_registros():
    """Registros sintéticos para prueba CDC — modelo sin persona, gravedad 4 categorías."""
    nuevos = pd.DataFrame([
        {
            'fecha':          pd.Timestamp('2025-12-01'),
            'hora':           '08:00',
            'tipo_accidente': 'Choque frontal',
            'gravedad':       'leve',
            'latitud':        -34.9011,
            'longitud':       -56.1645,
            'pais':           'Uruguay',
            'region':         'Montevideo',
            'municipio':      'Montevideo',
            'tipo_vehiculo':  'Auto',
        },
        {
            'fecha':          pd.Timestamp('2025-12-02'),
            'hora':           '14:00',
            'tipo_accidente': 'Atropello',
            'gravedad':       'grave',
            'latitud':        -34.8900,
            'longitud':       -56.1700,
            'pais':           'Uruguay',
            'region':         'Montevideo',
            'municipio':      'Montevideo',
            'tipo_vehiculo':  'Moto',
        },
        {
            'fecha':          pd.Timestamp('2025-12-03'),
            'hora':           '22:00',
            'tipo_accidente': 'Despiste',
            'gravedad':       'fatal',
            'latitud':        -34.8800,
            'longitud':       -56.1800,
            'pais':           'Uruguay',
            'region':         'Canelones',
            'municipio':      'Las Piedras',
            'tipo_vehiculo':  'Auto',
        },
    ])
    # Clave natural determinística para los sintéticos (idempotencia: re-ejecutar
    # el CDC no los duplica, el upsert los reconcilia).
    nuevos['clave_natural'] = nuevos.apply(
        lambda r: hashlib.md5(
            f"1|sim|{r['fecha']}|{r['hora']}|{r['tipo_accidente']}|{r['municipio']}"
            .encode('utf-8')
        ).hexdigest(),
        axis=1,
    )
    return nuevos

def ejecutar_cdc(datos_transformados):
    print("\n" + "=" * 50)
    print("🔄 INICIANDO CDC — CARGA INCREMENTAL")
    print("=" * 50)
    logging.info("=== INICIO CDC ===")
    inicio = time.time()

    conn   = get_pg_conn()
    client = get_mongo_client()
    db     = client[MONGO_DB]

    crear_tabla_control(conn)

    paises = [
        ('uruguay', datos_transformados['uruguay'], 1),
        ('brasil',  datos_transformados['brasil'],  2),
        ('espana',  datos_transformados['espana'],  3),
    ]

    total_nuevos_sql   = 0
    total_nuevos_mongo = 0

    for nombre, df, id_fuente in paises:
        print(f"\n📌 CDC {nombre.upper()}:")
        ultima = get_ultima_fecha(conn, nombre)
        ins_sql   = carga_incremental_sql(conn, df, nombre, id_fuente)
        ins_mongo = carga_incremental_mongo(db, df, nombre, ultima, id_fuente)
        total_nuevos_sql   += ins_sql
        total_nuevos_mongo += ins_mongo

    # Simulación de registros nuevos — LÍNEA CORREGIDA
    print("\n🧪 Simulando 3 registros nuevos de prueba...")
    nuevos = simular_nuevos_registros()
    ins_sim_sql   = carga_incremental_sql(conn, nuevos, 'uruguay_sim', 1)
    ins_sim_mongo = carga_incremental_mongo(db, nuevos, 'uruguay', None, 1)
    print(f"✅ Simulación: {ins_sim_sql} en SQL | {ins_sim_mongo} en MongoDB")

    fin = time.time()
    duracion = round(fin - inicio, 2)

    print(f"\n📊 Resumen CDC:")
    print(f"   Nuevos en SQL:   {total_nuevos_sql}")
    print(f"   Nuevos en Mongo: {total_nuevos_mongo}")
    print(f"   Tiempo:          {duracion} segundos")
    print("=" * 50)
    logging.info(f"=== FIN CDC: {duracion}s ===")

    conn.close()
    client.close()

if __name__ == '__main__':
    from extract import extraer_todos
    from transform import transformar_todos
    datos_raw = extraer_todos()
    datos_tf  = transformar_todos(datos_raw)
    ejecutar_cdc(datos_tf)
