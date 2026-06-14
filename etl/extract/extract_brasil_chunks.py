"""
extract_brasil_chunks.py — Brasil usando solo Acidentes_DadosAbertos
Cada fila = 1 accidente con totales de víctimas agregados.
Se procesa en chunks de 200k para evitar OOM.
"""
import sys
import gc
import hashlib
import logging
from pathlib import Path

import pandas as pd

# Bootstrap: raíz del repo en sys.path (este archivo está en etl/extract/).
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import get_pg_conn, RAW_PATH, MONGO_DB, LOG_DIR, ETL_MAX_ROWS

logging.basicConfig(
    filename=str(LOG_DIR / 'etl.log'),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def get_conn():
    return get_pg_conn()

def normalizar_gravedad_br(obitos, feridos):
    """Deriva gravedad RENAEST — LIMITACIÓN: BR no distingue grave/leve → grave=NULL."""
    try:
        o = int(obitos) if pd.notna(obitos) else 0
        f = int(feridos) if pd.notna(feridos) else 0
    except Exception:
        o, f = 0, 0
    if o > 0:   return 'fatal'
    if f > 0:   return 'leve'
    return 'solo_danos'

def parsear_hora_br(x):
    if pd.isna(x): return None
    s = str(x).strip().replace('.0','')
    if not s.isdigit(): return None
    s = s.zfill(6)
    h, m = int(s[:2]), int(s[2:4])
    if 0 <= h <= 23 and 0 <= m <= 59:
        return f"{h:02d}:{m:02d}"
    return None

def normalizar_vehiculo_br(v):
    return 'Desconocido'

# Mapeo de UF → región
UF_REGIAO = {
    'AC':'Norte','AM':'Norte','AP':'Norte','PA':'Norte','RO':'Norte','RR':'Norte','TO':'Norte',
    'AL':'Nordeste','BA':'Nordeste','CE':'Nordeste','MA':'Nordeste','PB':'Nordeste',
    'PE':'Nordeste','PI':'Nordeste','RN':'Nordeste','SE':'Nordeste',
    'DF':'Centro-Oeste','GO':'Centro-Oeste','MS':'Centro-Oeste','MT':'Centro-Oeste',
    'ES':'Sudeste','MG':'Sudeste','RJ':'Sudeste','SP':'Sudeste',
    'PR':'Sul','RS':'Sul','SC':'Sul',
}

def cargar_brasil_chunks(chunk_size=200000):
    from load.loader_postgres import get_conn as pg_conn, cargar_pais
    from load.loader_mongo import get_client, cargar_pais_mongo

    total_sql   = 0
    total_mongo = 0
    chunk_num   = 0

    # Límite de filas crudas para pruebas (ETL_MAX_ROWS=0 → sin límite, carga completa)
    cap = ETL_MAX_ROWS or 0
    raw_leidas = 0

    client = get_client()
    db = client[MONGO_DB]

    if cap:
        print(f"   Procesando Acidentes en chunks (ETL_MAX_ROWS={cap:,} → muestra)...")
    else:
        print("   Procesando Acidentes en chunks (sin límite)...")

    # Nombre canónico del archivo RENAEST (archivo único por accidente)
    archivo_brasil = f'{RAW_PATH}/Acidentes_DadosAbertos_20260412_Brasil.csv'

    for chunk in pd.read_csv(
        archivo_brasil,
        sep=';', encoding='latin-1',
        low_memory=False,
        chunksize=chunk_size
    ):
        chunk_num += 1

        # Recortar al límite de muestra si está activo ETL_MAX_ROWS
        if cap:
            restante = cap - raw_leidas
            if restante <= 0:
                break
            if len(chunk) > restante:
                chunk = chunk.head(restante)
        raw_leidas += len(chunk)

        # Fecha
        chunk['fecha'] = pd.to_datetime(chunk['data_acidente'], errors='coerce')
        chunk = chunk[chunk['fecha'].notna()]
        if len(chunk) == 0:
            continue

        # Hora
        chunk['hora'] = chunk['hora_acidente'].apply(parsear_hora_br)

        # Coordenadas (4d — latitude_acidente / longitude_acidente)
        chunk['latitud']  = pd.to_numeric(chunk['latitude_acidente'],  errors='coerce')
        chunk['longitud'] = pd.to_numeric(chunk['longitude_acidente'], errors='coerce')

        # Filtrar coords inválidas de Brasil
        mask_inv = (
            chunk['latitud'].notna() & (
                (chunk['latitud']  < -35) | (chunk['latitud']  > 5)  |
                (chunk['longitud'] < -75) | (chunk['longitud'] > -30)
            )
        )
        chunk.loc[mask_inv, ['latitud', 'longitud']] = None

        # Gravedad — 3 categorías desde conteos numéricos
        chunk['gravedad'] = chunk.apply(
            lambda r: normalizar_gravedad_br(r['qtde_obitos'], r['qtde_feridosilesos']),
            axis=1
        )

        # Región y municipio (4d — bairro_acidente / uf_acidente)
        chunk['region']    = chunk['uf_acidente'].map(UF_REGIAO).fillna('Sin datos')
        chunk['municipio'] = chunk['bairro_acidente'].fillna('Sin datos') if 'bairro_acidente' in chunk.columns else 'Sin datos'

        # Campos fijos — sin sexo / edad_min / edad_max
        chunk['tipo_accidente'] = chunk['tp_acidente'].fillna('Sin datos')
        chunk['tipo_vehiculo']  = 'Desconocido'
        chunk['pais']           = 'Brasil'

        # Clave natural (idempotencia): RENAEST trae num_acidente único.
        chunk['clave_natural'] = chunk['num_acidente'].astype(str).map(
            lambda x: hashlib.md5(f"2|{x}".encode('utf-8')).hexdigest()
        )

        conn_sql = pg_conn()
        ins, err = cargar_pais(conn_sql, chunk, 2)
        conn_sql.close()

        ins_m, _ = cargar_pais_mongo(db, chunk, 'brasil', id_fuente=2)

        total_sql   += ins
        total_mongo += ins_m
        print(f"   Chunk {chunk_num}: {ins:,} SQL | total: {total_sql:,}")
        del chunk
        gc.collect()

    client.close()
    logging.info(f"[BRASIL] {total_sql} SQL | {total_mongo} MongoDB")
    print(f"✅ Brasil: {total_sql:,} SQL | {total_mongo:,} MongoDB")
    return total_sql, total_mongo

if __name__ == '__main__':
    cargar_brasil_chunks()
