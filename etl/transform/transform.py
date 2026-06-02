"""
transform.py — Transformación y normalización
Proyecto LIDIA · Grupo 04 · UTEC ITR Norte
"""

import pandas as pd
import numpy as np
import logging
import re
import os
from dotenv import load_dotenv

load_dotenv('/app/config/.env')
LOG_PATH = os.getenv('LOG_PATH', '/app/logs')

logging.basicConfig(
    filename=LOG_PATH + '/etl.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# ── Utilidades ─────────────────────────────────────────────────────────────

def utm_a_wgs84(x, y, zona, hemisferio='S'):
    try:
        from pyproj import Proj, transform as pj_transform, Transformer
        transformer = Transformer.from_crs(
            f"epsg:{32600 + zona if hemisferio == 'N' else 32700 + zona}",
            "epsg:4326", always_xy=True
        )
        lon, lat = transformer.transform(float(x), float(y))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None, None
        return round(lat, 6), round(lon, 6)
    except:
        return None, None

def parsear_fecha_mixta(valor):
    for fmt in ['%m/%d/%Y', '%d/%m/%Y', '%Y-%m-%d']:
        try:
            return pd.to_datetime(valor, format=fmt)
        except:
            pass
    return pd.NaT

def normalizar_vehiculo(valor):
    if valor is None or pd.isna(valor):
        return 'Desconocido'
    v = str(valor).strip().upper()
    if any(x in v for x in ['MOTO','MOTOCI','CICLOMOTOR']):
        return 'Moto'
    if any(x in v for x in ['BICI','BICYCLE','CICLO']):
        return 'Bicicleta'
    if any(x in v for x in ['CAMION','CAMINHAO','CAM','TRUCK','FURG']):
        return 'Camión'
    if any(x in v for x in ['BUS','ONIBUS','AUTOBUS','COLECT']):
        return 'Bus'
    if any(x in v for x in ['AUTO','TURISMO','CARRO','CAR','SEDAN']):
        return 'Auto'
    if any(x in v for x in ['PEAT','PEDEST']):
        return 'Peatón'
    if 'NAO INFORMADO' in v or 'NO INFORMADO' in v or 'DESCONOCIDO' in v:
        return 'Desconocido'
    return str(valor).strip()[:50]

def normalizar_resultado(valor):
    if valor is None or (isinstance(valor, float) and np.isnan(valor)):
        return None
    v = str(valor).strip().upper()
    if any(x in v for x in ['FATAL','FALLECIDO','FALLECIDA','OBITO','MORTO','MUERTE','DECESO']):
        return 'FATAL'
    if any(x in v for x in ['GRAVE','HOSPITALI','INGRESO SUPERIOR']):
        return 'HERIDO GRAVE'
    if any(x in v for x in ['LEVE','FERIDO','INGRESO INFERIOR','URGENCIA',
                              'AMBULATORI','ASISTENCIA SANITARIA']):
        return 'HERIDO LEVE'
    if any(x in v for x in ['ILESO','ILESA','SIN ASISTENCIA','INDENE',
                              'NAO INFORMADO','SE DESCONOCE']):
        return 'ILESO'
    return valor

def parsear_rango_edad_brasil(valor):
    if valor is None or pd.isna(valor):
        return None, None
    v = str(valor).upper()
    nums = re.findall(r'\d+', v)
    if len(nums) >= 2:
        return int(nums[0]), int(nums[1])
    if len(nums) == 1:
        return int(nums[0]), int(nums[0])
    return None, None

# ── Uruguay ────────────────────────────────────────────────────────────────

def transformar_uruguay(df_raw):
    logging.info("[TRANSFORM] Iniciando Uruguay (nuevo dataset)...")
    df = df_raw.copy()
    rechazados = []

    # Limpiar espacios en nombres de columnas
    df.columns = df.columns.str.strip()

    df = df.rename(columns={
        'Fecha':             'fecha',
        'Hora':              'hora',
        'Departamento':      'region',
        'Localidad':         'municipio',
        'Tipo de Siniestro': 'tipo_accidente',
        'Gravedad':          'resultado',
        'X':                 'coord_x',
        'Y':                 'coord_y',
    })

    # Normalizar resultado
    MAPA_GRAVEDAD = {
        'FATAL':          'FATAL',
        'GRAVE':          'HERIDO GRAVE',
        'LEVE':           'HERIDO LEVE',
        'SIN LESIONADOS': 'ILESO',
    }
    df['resultado'] = df['resultado'].str.strip().map(MAPA_GRAVEDAD).fillna('ILESO')

    # Fecha
    df['fecha'] = df['fecha'].apply(parsear_fecha_mixta)
    mask_sin_fecha = df['fecha'].isna()
    rechazados.append(df[mask_sin_fecha].assign(motivo_rechazo='Fecha inválida'))
    df = df[~mask_sin_fecha]

    # Coordenadas UTM zona 21S → WGS84
    df['latitud']  = None
    df['longitud'] = None
    mask_coord = df['coord_x'].notna() & df['coord_y'].notna()
    coords = df[mask_coord].apply(
        lambda row: utm_a_wgs84(row['coord_x'], row['coord_y'], zona=21, hemisferio='S'),
        axis=1
    )
    df.loc[mask_coord, 'latitud']  = coords.apply(lambda x: x[0])
    df.loc[mask_coord, 'longitud'] = coords.apply(lambda x: x[1])

    mask_sin_coord = df['latitud'].isna()
    rechazados.append(df[mask_sin_coord].assign(motivo_rechazo='Coordenadas inválidas'))
    df = df[~mask_sin_coord]

    # Hora
    df['hora'] = pd.to_numeric(df['hora'], errors='coerce').apply(
        lambda x: f"{int(x):02d}:00" if pd.notna(x) and 0 <= x <= 23 else None
    )

    # Campos sin datos en este dataset
    df['sexo']         = 'Otro'
    df['edad_min']     = None
    df['edad_max']     = None
    df['tipo_vehiculo'] = 'Desconocido'
    df['pais']         = 'Uruguay'

    rech_df = pd.concat(rechazados, ignore_index=True) if rechazados else pd.DataFrame()
    logging.info(f"[TRANSFORM] Uruguay: {len(df)} válidos | {len(rech_df)} rechazados")
    print(f"✅ Uruguay transformado: {len(df)} válidos | {len(rech_df)} rechazados")
    return df, rech_df

# ── Brasil ─────────────────────────────────────────────────────────────────

def transformar_brasil(datos_raw):
    """
    Brasil: recibe df combinado (join ya hecho en extract).
    """
    logging.info("[TRANSFORM] Iniciando Brasil...")
    rechazados = []
    df = datos_raw['combinado'].copy()

    # Fecha
    df['fecha'] = pd.to_datetime(df['data_acidente'], errors='coerce')
    mask_sin_fecha = df['fecha'].isna()
    rechazados.append(df[mask_sin_fecha].assign(motivo_rechazo='Fecha inválida'))
    df = df[~mask_sin_fecha]

    # Coordenadas
    df['latitud']  = pd.to_numeric(df['latitude_acidente'],  errors='coerce')
    df['longitud'] = pd.to_numeric(df['longitude_acidente'], errors='coerce')

    # Filtrar coords fuera de Brasil
    mask_coord_invalida = (
        df['latitud'].notna() & (
            (df['latitud']  < -35) | (df['latitud']  > 5) |
            (df['longitud'] < -75) | (df['longitud'] > -30)
        )
    )
    rechazados.append(df[mask_coord_invalida].assign(motivo_rechazo='Coordenadas fuera de rango'))
    df.loc[mask_coord_invalida, ['latitud','longitud']] = None

    # Hora
    df['hora'] = df['hora_acidente'].apply(
        lambda x: str(x)[:5] if pd.notna(x) else None
    )

    # Edad
    df[['edad_min','edad_max']] = df['faixa_idade'].apply(
        lambda x: pd.Series(parsear_rango_edad_brasil(x))
    )

    # Sexo
    df['sexo'] = df['genero'].str.strip().str.upper()
    df['sexo'] = df['sexo'].map({
        'MASCULINO':'M','FEMININO':'F','FEMENINO':'F'
    }).fillna('Otro')

    # Resultado
    df['resultado'] = df['gravidade_lesao'].apply(normalizar_resultado)

    # Tipo vehículo
    df['tipo_vehiculo'] = df['tipo_vehiculo_raw'].apply(normalizar_vehiculo)

    # Región y municipio
    df['region']    = df['regiao'].fillna(df['uf_acidente']).fillna('Sin datos')
    df['municipio'] = df['municipio'].fillna('Sin datos')

    # Tipo accidente
    df['tipo_accidente'] = df['tp_acidente'].fillna('Sin datos')

    df['pais'] = 'Brasil'

    rech_df = pd.concat(rechazados, ignore_index=True) if rechazados else pd.DataFrame()
    logging.info(f"[TRANSFORM] Brasil: {len(df)} válidos | {len(rech_df)} rechazados")
    print(f"✅ Brasil transformado: {len(df)} válidos | {len(rech_df)} rechazados")
    return df, rech_df

# ── España ─────────────────────────────────────────────────────────────────

PROVINCIAS = {
    '1':'Álava','2':'Albacete','3':'Alicante','4':'Almería','5':'Ávila',
    '6':'Badajoz','7':'Balears (Illes)','8':'Barcelona','9':'Burgos',
    '10':'Cáceres','11':'Cádiz','12':'Castellón','13':'Ciudad Real',
    '14':'Córdoba','15':'Coruña (A)','16':'Cuenca','17':'Girona',
    '18':'Granada','19':'Guadalajara','20':'Gipuzkoa','21':'Huelva',
    '22':'Huesca','23':'Jaén','24':'León','25':'Lleida','26':'Rioja (La)',
    '27':'Lugo','28':'Madrid','29':'Málaga','30':'Murcia','31':'Navarra',
    '32':'Ourense','33':'Asturias','34':'Palencia','35':'Palmas (Las)',
    '36':'Pontevedra','37':'Salamanca','38':'Santa Cruz de Tenerife',
    '39':'Cantabria','40':'Segovia','41':'Sevilla','42':'Soria',
    '43':'Tarragona','44':'Teruel','45':'Toledo','46':'Valencia',
    '47':'Valladolid','48':'Bizkaia','49':'Zamora','50':'Zaragoza',
    '51':'Ceuta','52':'Melilla',
}

def transformar_espana(df_raw):
    """
    España: datos agregados por accidente.
    TOTAL_MU24H = muertos, TOTAL_HG24H = heridos graves, TOTAL_HL24H = heridos leves.
    Un accidente puede tener múltiples víctimas — expandimos a 1 fila por víctima.
    """
    logging.info("[TRANSFORM] Iniciando España...")
    df = df_raw.copy()
    rechazados = []

    # Convertir numéricos
    for col in ['ANYO','MES','HORA','TOTAL_MU24H','TOTAL_HG24H','TOTAL_HL24H',
                'TOTAL_VICTIMAS_24H','TOTAL_VEHICULOS','COD_PROVINCIA','COD_MUNICIPIO']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')

    # Fecha desde ANYO + MES
    df['fecha'] = pd.to_datetime(
        df['ANYO'].astype(str) + '-' + df['MES'].astype(str).str.zfill(2) + '-01',
        errors='coerce'
    )
    mask_sin_fecha = df['fecha'].isna()
    rechazados.append(df[mask_sin_fecha].assign(motivo_rechazo='Fecha inválida'))
    df = df[~mask_sin_fecha]

    # Hora
    df['hora'] = df['HORA'].apply(
        lambda x: f"{int(x):02d}:00" if pd.notna(x) else None
    )

    # Región desde COD_PROVINCIA
    df['region'] = df['COD_PROVINCIA'].apply(
        lambda x: PROVINCIAS.get(str(int(x)), f'Provincia {int(x)}') if pd.notna(x) else 'Sin datos'
    )
    df['municipio'] = df['COD_MUNICIPIO'].apply(
        lambda x: f"Municipio {int(x)}" if pd.notna(x) else 'Sin datos'
    )

    # Tipo accidente
    df['tipo_accidente'] = df['TIPO_ACCIDENTE'].fillna('Sin datos')

    # Expandir a 1 fila por víctima
    filas = []
    for _, row in df.iterrows():
        mu  = int(row['TOTAL_MU24H'])  if pd.notna(row['TOTAL_MU24H'])  else 0
        hg  = int(row['TOTAL_HG24H'])  if pd.notna(row['TOTAL_HG24H'])  else 0
        hl  = int(row['TOTAL_HL24H'])  if pd.notna(row['TOTAL_HL24H'])  else 0

        base = {
            'fecha':         row['fecha'],
            'hora':          row['hora'],
            'tipo_accidente':row['tipo_accidente'],
            'region':        row['region'],
            'municipio':     row['municipio'],
            'latitud':       None,
            'longitud':      None,
            'pais':          'España',
            'sexo':          'Otro',
            'edad_min':      None,
            'edad_max':      None,
            'tipo_vehiculo': 'Desconocido',
        }

        if mu == 0 and hg == 0 and hl == 0:
            filas.append({**base, 'resultado': 'ILESO'})
        else:
            for _ in range(mu):
                filas.append({**base, 'resultado': 'FATAL'})
            for _ in range(hg):
                filas.append({**base, 'resultado': 'HERIDO GRAVE'})
            for _ in range(hl):
                filas.append({**base, 'resultado': 'HERIDO LEVE'})

    df_out = pd.DataFrame(filas)

    rech_df = pd.concat(rechazados, ignore_index=True) if rechazados else pd.DataFrame()
    logging.info(f"[TRANSFORM] España: {len(df_out)} válidos | {len(rech_df)} rechazados")
    print(f"✅ España transformado: {len(df_out)} válidos | {len(rech_df)} rechazados")
    return df_out, rech_df

# ── Orquestador ────────────────────────────────────────────────────────────

def transformar_todos(datos_raw):
    print("\n🔄 Iniciando transformación...")
    uy, rech_uy = transformar_uruguay(datos_raw['uruguay'])
    br, rech_br = transformar_brasil(datos_raw['brasil'])
    es, rech_es = transformar_espana(datos_raw['espana'])

    rechazados = pd.concat([rech_uy, rech_br, rech_es], ignore_index=True)
    rechazados['fecha_procesamiento'] = pd.Timestamp.now()

    print(f"\n📊 Resumen transformación:")
    print(f"   URUGUAY: {len(uy)} válidos")
    print(f"   BRASIL:  {len(br)} válidos")
    print(f"   ESPAÑA:  {len(es)} válidos")
    print(f"   RECHAZADOS TOTAL: {len(rechazados)}")

    return {
        'uruguay':    uy,
        'brasil':     br,
        'espana':     es,
        'rechazados': rechazados,
    }
