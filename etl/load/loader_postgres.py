import sys
import logging
from pathlib import Path

import pandas as pd
import numpy as np
from psycopg2.extras import execute_values

# Bootstrap: raíz del repo en sys.path para poder importar `config` sin rutas
# absolutas (este archivo está en etl/load/ → dos niveles bajo la raíz).
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import get_pg_conn, LOG_DIR

logging.basicConfig(
    filename=str(LOG_DIR / 'etl.log'),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_conn():
    return get_pg_conn()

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
    # Idempotencia: rechazados es un LOG de la última corrida. Se limpia antes de
    # reinsertar (los orquestadores lo llaman una sola vez con el set completo),
    # así una re-ejecución no acumula duplicados.
    cur.execute("DELETE FROM proyecto.rechazados")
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

def _prep_col(df, col, default=None):
    """Extrae una columna del DF como lista de tipos nativos Python (None donde hay NaN/NaT)."""
    if col not in df.columns:
        return [default] * len(df)
    out = []
    for v in df[col]:
        if v is None:
            out.append(default)
        elif isinstance(v, float) and np.isnan(v):
            out.append(default)
        elif isinstance(v, type(pd.NaT)) or v is pd.NaT:
            out.append(default)
        elif isinstance(v, np.integer):
            out.append(int(v))
        elif isinstance(v, np.floating):
            out.append(float(v))
        elif isinstance(v, pd.Timestamp):
            out.append(v.to_pydatetime())
        else:
            out.append(v)
    return out


def _coalesce(valores, default):
    """Reemplaza None por un default (las dimensiones nunca son NULL → dedup limpia)."""
    return [v if v is not None else default for v in valores]


def _upsert_ubicacion(cur, distinct_rows):
    """get-or-create de ubicacion (dimensión deduplicada).

    distinct_rows: lista de tuplas únicas (pais, region, municipio). El
    DO UPDATE (no-op) hace que RETURNING devuelva el id tanto de las filas nuevas
    como de las ya existentes. Devuelve {(pais,region,municipio): id_ubicacion}.
    """
    if not distinct_rows:
        return {}
    execute_values(cur, """
        INSERT INTO proyecto.ubicacion (pais, region, municipio) VALUES %s
        ON CONFLICT (pais, region, municipio) DO UPDATE SET pais = EXCLUDED.pais
        RETURNING id_ubicacion, pais, region, municipio
    """, distinct_rows, page_size=len(distinct_rows))
    return {(p, r, m): i for (i, p, r, m) in cur.fetchall()}


def _upsert_vehiculo(cur, distinct_tipos):
    """get-or-create de vehiculo (dimensión deduplicada).
    distinct_tipos: lista de tuplas (tipo_vehiculo,). Devuelve {tipo: id_vehiculo}."""
    if not distinct_tipos:
        return {}
    execute_values(cur, """
        INSERT INTO proyecto.vehiculo (tipo_vehiculo) VALUES %s
        ON CONFLICT (tipo_vehiculo) DO UPDATE SET tipo_vehiculo = EXCLUDED.tipo_vehiculo
        RETURNING id_vehiculo, tipo_vehiculo
    """, distinct_tipos, page_size=len(distinct_tipos))
    return {t: i for (i, t) in cur.fetchall()}


# UPSERT de la tabla de hechos por clave natural. id_clima NO se actualiza:
# el enriquecimiento climático previo sobrevive a una recarga idempotente.
# RETURNING (xmax = 0) distingue altas (True) de modificaciones (False).
_SQL_UPSERT_ACC = """
    INSERT INTO proyecto.accidentes
        (clave_natural, fecha, hora, tipo_accidente, gravedad, latitud, longitud,
         id_ubicacion, id_vehiculo, id_fuente)
    VALUES %s
    ON CONFLICT (clave_natural) DO UPDATE SET
        fecha          = EXCLUDED.fecha,
        hora           = EXCLUDED.hora,
        tipo_accidente = EXCLUDED.tipo_accidente,
        gravedad       = EXCLUDED.gravedad,
        latitud        = EXCLUDED.latitud,
        longitud       = EXCLUDED.longitud,
        id_ubicacion   = EXCLUDED.id_ubicacion,
        id_vehiculo    = EXCLUDED.id_vehiculo,
        id_fuente      = EXCLUDED.id_fuente
    RETURNING (xmax = 0) AS insertado
"""


def _upsert_fila_a_fila(cur, conn, filas, id_fuente):
    """Fallback fila-a-fila (upsert) cuando un lote falla. filas: lista de dicts."""
    nuevos = modif = err = 0
    for f in filas:
        try:
            map_ub = _upsert_ubicacion(cur, [(f['pais'], f['region'], f['municipio'])])
            map_v  = _upsert_vehiculo(cur, [(f['tipo_vehiculo'],)])
            execute_values(cur, _SQL_UPSERT_ACC, [(
                f['clave_natural'], f['fecha'], f['hora'], f['tipo_accidente'],
                f['gravedad'], f['latitud'], f['longitud'],
                map_ub[(f['pais'], f['region'], f['municipio'])],
                map_v[f['tipo_vehiculo']], id_fuente)], page_size=1)
            insertado = cur.fetchone()[0]
            conn.commit()
            nuevos += 1 if insertado else 0
            modif  += 0 if insertado else 1
        except Exception as exc:
            conn.rollback()
            err += 1
            if err <= 3:
                logging.warning(f"[LOAD_SQL] Error fila: {exc}")
    return nuevos, modif, err


def cargar_pais(conn, df, id_fuente, batch_size=5000):
    """Carga IDEMPOTENTE por clave natural (UPSERT, no borra+recarga).

    1. Dedup intra-carga por clave_natural (evita el error 'ON CONFLICT ... affect
       row twice' y refleja duplicados reales de la fuente).
    2. get-or-create de las dimensiones ubicacion/vehiculo (deduplicadas).
    3. UPSERT de la tabla de hechos: INSERT ... ON CONFLICT (clave_natural) DO UPDATE.

    Devuelve (total_upsertados, errores). Loguea altas vs modificaciones — en una
    segunda corrida idéntica todo cae en 'modificaciones' y nada en 'altas'.
    """
    if df is None or len(df) == 0:
        return 0, 0

    # 1. Dedup por clave natural (una fila por registro de origen)
    if 'clave_natural' in df.columns:
        df = df.drop_duplicates(subset='clave_natural', keep='last')

    clave_v  = _prep_col(df, 'clave_natural')
    pais_v   = _coalesce(_prep_col(df, 'pais', 'Desconocido'), 'Desconocido')
    region_v = _coalesce(_prep_col(df, 'region'), 'Sin datos')
    muni_v   = _coalesce(_prep_col(df, 'municipio'), 'Sin datos')
    tveh_v   = _coalesce(_prep_col(df, 'tipo_vehiculo', 'Desconocido'), 'Desconocido')
    fecha_v  = _prep_col(df, 'fecha')
    hora_v   = _prep_col(df, 'hora')
    tacc_v   = _prep_col(df, 'tipo_accidente')
    grav_v   = _prep_col(df, 'gravedad')
    lat_v    = _prep_col(df, 'latitud')
    lon_v    = _prep_col(df, 'longitud')

    n = len(df)
    nuevos = modif = errores = 0
    cur = conn.cursor()

    for i in range(0, n, batch_size):
        j = min(i + batch_size, n)

        # 2. Dimensiones deduplicadas del lote
        distinct_ub = list({(pais_v[k], region_v[k], muni_v[k]) for k in range(i, j)})
        distinct_v  = list({(tveh_v[k],) for k in range(i, j)})

        try:
            map_ub = _upsert_ubicacion(cur, distinct_ub)
            map_v  = _upsert_vehiculo(cur, distinct_v)

            # 3. Hechos: UPSERT por clave_natural (page_size=len → 1 sentencia,
            #    así el RETURNING se captura completo con fetchall)
            datos_acc = [
                (clave_v[k], fecha_v[k], hora_v[k], tacc_v[k], grav_v[k],
                 lat_v[k], lon_v[k],
                 map_ub[(pais_v[k], region_v[k], muni_v[k])],
                 map_v[tveh_v[k]], id_fuente)
                for k in range(i, j)
            ]
            execute_values(cur, _SQL_UPSERT_ACC, datos_acc, page_size=len(datos_acc))
            res = cur.fetchall()
            conn.commit()
            nuevos += sum(1 for (ins,) in res if ins)
            modif  += sum(1 for (ins,) in res if not ins)

        except Exception as exc:
            conn.rollback()
            logging.warning(f"[LOAD_SQL] Lote {i}:{j} falló ({exc}), reintento fila-a-fila")
            filas = [
                {'clave_natural': clave_v[k], 'pais': pais_v[k], 'region': region_v[k],
                 'municipio': muni_v[k], 'tipo_vehiculo': tveh_v[k], 'fecha': fecha_v[k],
                 'hora': hora_v[k], 'tipo_accidente': tacc_v[k], 'gravedad': grav_v[k],
                 'latitud': lat_v[k], 'longitud': lon_v[k]}
                for k in range(i, j)
            ]
            nf, mf, ef = _upsert_fila_a_fila(cur, conn, filas, id_fuente)
            nuevos += nf; modif += mf; errores += ef

    cur.close()
    total = nuevos + modif
    logging.info(f"[LOAD_SQL] fuente {id_fuente}: {total} upsertados "
                 f"({nuevos} nuevos / {modif} modif), {errores} err")
    if modif and not nuevos:
        print(f"   ♻️  {total:,} upsertados (0 nuevos / {modif:,} modificados → idempotente)")
    else:
        print(f"   ⬆️  {total:,} upsertados ({nuevos:,} nuevos / {modif:,} modificados) | {errores} err")
    return total, errores

def limpiar_tablas(conn):
    """Limpia las tablas para re-ejecución idempotente.

    Usa TRUNCATE ... CASCADE: es instantáneo frente al DELETE fila-a-fila (que
    sobre la carga de producción de 9,26 M tardaba ~15 min) y respeta las FK
    (accidentes → ubicacion/vehiculo) vía CASCADE.

    NOTA de privilegios: se omite RESTART IDENTITY a propósito. etl_user tiene el
    privilegio TRUNCATE (rol etl_writer, sql/02_roles.sql) pero NO es dueño de
    las secuencias SERIAL, y RESTART IDENTITY exige ownership de la secuencia
    ('must be owner of sequence ...'). Reiniciar los SERIAL no es necesario: son
    claves surrogate y nada depende de que empiecen en 1. Si se quisiera el
    RESTART IDENTITY de CLAUDE.md §3.6, habría que correr la limpieza con un rol
    dueño del esquema (rompe el menor privilegio del ETL).
    """
    cur = conn.cursor()
    cur.execute(
        "TRUNCATE proyecto.accidentes, proyecto.vehiculo, "
        "proyecto.ubicacion, proyecto.rechazados CASCADE"
    )
    conn.commit()
    cur.close()
    print("🧹 Tablas limpiadas (TRUNCATE CASCADE)")
    logging.info("[LOAD_SQL] Tablas limpiadas (TRUNCATE CASCADE)")


def refrescar_matviews(conn):
    """Refresca (best-effort) las vistas materializadas mv_* del dashboard tras la
    carga. Si no existen (esquema sin sql/vistas_dashboard.sql) no hace nada."""
    cur = conn.cursor()
    try:
        cur.execute("SET max_parallel_workers_per_gather = 0")  # evita /dev/shm
        cur.execute("SELECT matviewname FROM pg_matviews WHERE schemaname = 'proyecto'")
        mvs = [r[0] for r in cur.fetchall()]
        conn.commit()
    except Exception as exc:
        conn.rollback(); cur.close()
        logging.warning(f"[LOAD_SQL] No se pudieron listar matviews: {exc}")
        return
    refrescadas = 0
    for mv in mvs:
        try:
            cur.execute(f"REFRESH MATERIALIZED VIEW proyecto.{mv}")
            conn.commit()
            refrescadas += 1
        except Exception as exc:
            conn.rollback()
            logging.warning(f"[LOAD_SQL] Falló refresh {mv}: {exc}")
    cur.close()
    if refrescadas:
        print(f"🔄 Matviews refrescadas: {refrescadas}")
        logging.info(f"[LOAD_SQL] Matviews refrescadas: {refrescadas}")

def cargar_todos(datos_transformados, limpiar=False):
    """Carga SQL de los 3 países. limpiar=False (default) → UPSERT idempotente sin
    borrar; limpiar=True (flag --rebuild) → TRUNCATE+recarga de cero."""
    modo = 'REBUILD (TRUNCATE+recarga)' if limpiar else 'UPSERT idempotente'
    print(f"\n📥 Iniciando carga en PostgreSQL... [modo: {modo}]")
    logging.info(f"=== INICIO CARGA SQL ({modo}) ===")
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
        logging.info(f"[LOAD_SQL] {nombre.upper()}: {ins} upsertados, {err} errores")

    cargar_rechazados(conn, datos_transformados['rechazados'])
    refrescar_matviews(conn)
    conn.close()
    logging.info("=== FIN CARGA SQL ===")
    print("\n✅ Carga SQL completada")

if __name__ == '__main__':
    import sys
    from extract import extraer_todos
    from transform import transformar_todos
    datos_raw = extraer_todos()
    datos_tf  = transformar_todos(datos_raw)
    cargar_todos(datos_tf, limpiar='--rebuild' in sys.argv)
