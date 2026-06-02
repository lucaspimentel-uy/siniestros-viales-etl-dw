# Plan de ejecución técnica EC3 — Para Claude Code

**Proyecto:** LIDIA · Ecosistema de Datos Siniestros Viales
**Grupo 04:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Etapa:** EC3 — Implementación
**Fecha límite:** 01/06/2026 · Defensa: semana siguiente

---

## Contexto para Claude Code

Hola Claude Code. Este archivo contiene un plan de tareas técnicas que necesito ejecutar antes de la defensa de EC3. Mi otro Claude (chat web) está ayudándome con la **documentación** del informe; vos me ayudás con la **aplicación técnica** y la captura de **evidencia**.

### Cómo está organizado este plan

Cada tarea está marcada con uno de estos tres tags:

- **🖥️ LOCAL** — Se ejecuta en mi entorno local contenerizado con Docker (laptop). Acá viven los 3 nodos del Replica Set MongoDB, los 2 nodos PostgreSQL (Primary + Standby), y el diseño de sharding documentado.
- **🌐 SERVER** — Se ejecuta en el servidor institucional UTEC donde corre el sistema con datos reales (`http://10.200.245.40:18504` para el dashboard). El servidor **no soporta Docker ni sharding**. Allí corre PostgreSQL nativo + MongoDB nativo + ETL Python + Streamlit.
- **🔁 AMBOS** — Cambios de código que deben aplicarse en los dos entornos (típicamente cambios en archivos del repositorio).

### Reglas operativas importantes

1. **Cada tarea genera evidencia** (logs, capturas, archivos). La evidencia se guarda en `/app/logs/` (en el servidor) o en `./logs/` (en local) y se referencia luego en el informe.
2. **Antes de cualquier `DROP` o `UPDATE` masivo, hacer backup** (`pg_dump` del esquema o tabla afectada).
3. **No subir archivos `.env` reales al repositorio.** Mantener solo `.env.example`.
4. **Confirmar conmigo antes de ejecutar** cualquier paso que tenga 🔴 al lado.
5. **Después de cada tarea, actualizar el checklist** al pie de este documento.

### Estructura esperada del repositorio

```
/app/
├── config/
│   ├── .env                    (NO versionar)
│   ├── .env.example            (versionar)
│   ├── postgresql.conf
│   ├── pg_hba.conf
│   ├── init-standby.sh
│   ├── mongod.conf
│   ├── keyfile                 (NO versionar)
│   ├── mongo-entrypoint.sh
│   ├── mongo-rs-init.js
│   └── sharding-commands.js
├── etl/
│   ├── extract.py
│   ├── extract_brasil_chunks.py
│   ├── transform.py
│   ├── load_sql.py
│   ├── load_nosql.py
│   ├── enrich_openmeteo.py
│   ├── main.py
│   └── main_por_pais.py
├── sql/
│   ├── ddl_completo.sql
│   ├── ddl_roles_seguridad.sql
│   └── migracion_gravedad.sql  (a crear en Tarea 1)
├── tests/
│   ├── test_calidad.py
│   ├── test_cdc.py
│   ├── test_idempotencia.py
│   └── test_batch_cdc.py       (a crear en Tarea 5)
├── dashboard/
│   └── app.py                  (Streamlit)
├── logs/
├── backups/                    (a crear en Tarea 8)
├── docker-compose.yml          (solo LOCAL)
└── README.md
```

---

# ORDEN DE EJECUCIÓN RECOMENDADO

Las tareas están ordenadas para minimizar el riesgo. Las primeras son cambios de código que se prueban en local; después vienen ejecuciones sobre datos reales en el servidor; al final, capturas y respaldos.

| # | Tarea | Entorno | Riesgo | Tiempo estimado |
|---|---|---|---|---|
| 1 | Migración de `gravedad` a tabla `accidentes` | 🔁 AMBOS | 🔴 Alto | 2-3 h |
| 2 | Externalizar credencial del dashboard al `.env` | 🔁 AMBOS | 🟢 Bajo | 30 min |
| 3 | Agregar visualización Q10 al dashboard | 🔁 AMBOS | 🟢 Bajo | 1-2 h |
| 4 | Medir tiempos del pipeline completo (full load) | 🌐 SERVER | 🟡 Medio | 4-6 h (carga) |
| 5 | CDC ampliado: batch sintético + estado estacionario | 🌐 SERVER | 🟡 Medio | 1-2 h |
| 6 | Idempotencia sin TRUNCATE | 🌐 SERVER | 🟢 Bajo | 4-6 h |
| 7 | Impacto cuantitativo de índices | 🌐 SERVER | 🟢 Bajo | 1-2 h |
| 8 | Respaldos `pg_dump` + `mongodump` | 🌐 SERVER | 🟢 Bajo | 2-3 h |
| 9 | Capturas de evidencia de replicación | 🖥️ LOCAL | 🟢 Bajo | 30 min |
| 10 | Consolidar Anexo E con docker-compose y sharding-commands | 🖥️ LOCAL | 🟢 Bajo | 30 min |

**Tiempo total estimado:** 16-26 horas distribuidas entre los entornos.

---

# TAREA 1 — 🔴 Migración de `gravedad` a tabla `accidentes`

**Entorno:** 🔁 AMBOS
**Objetivo:** Alinear el modelo implementado con el diseño de la sección 4.1. Mover el atributo `resultado` de `proyecto.persona` a una nueva columna `gravedad` en `proyecto.accidentes`, y eliminar la entidad `persona`.

### Pre-requisitos

- Acceso a PostgreSQL con usuario `usr_admin`.
- **OBLIGATORIO:** ejecutar `pg_dump` del esquema completo ANTES de empezar (ver Tarea 8 — adelantarla solo para esta tarea o ejecutar un dump puntual).

### Pasos

#### 1.1 — Crear script de migración SQL

Crear el archivo `/app/sql/migracion_gravedad.sql` con el siguiente contenido:

```sql
-- migracion_gravedad.sql
-- Migra el atributo gravedad de proyecto.persona a proyecto.accidentes
-- Ejecutar como usr_admin

BEGIN;

-- Paso 1: Agregar columna gravedad a accidentes (sin NOT NULL aún)
ALTER TABLE proyecto.accidentes
    ADD COLUMN gravedad VARCHAR(20);

-- Paso 2: Poblar desde persona
UPDATE proyecto.accidentes a
SET gravedad = p.resultado
FROM proyecto.persona p
WHERE a.id_accidente = p.id_accidente;

-- Paso 3: Verificar nulos antes de aplicar NOT NULL
DO $$
DECLARE
    nulos INT;
BEGIN
    SELECT COUNT(*) INTO nulos
    FROM proyecto.accidentes
    WHERE gravedad IS NULL;

    IF nulos > 0 THEN
        RAISE EXCEPTION 'Hay % registros con gravedad NULL. Migración abortada.', nulos;
    END IF;
END $$;

-- Paso 4: Aplicar restricciones
ALTER TABLE proyecto.accidentes
    ALTER COLUMN gravedad SET NOT NULL,
    ADD CONSTRAINT chk_accidentes_gravedad
        CHECK (gravedad IN ('FATAL', 'HERIDO GRAVE', 'HERIDO LEVE', 'ILESO'));

-- Paso 5: Crear índice sobre gravedad (la columna se va a usar en consultas Q2)
CREATE INDEX IF NOT EXISTS idx_accidentes_gravedad
    ON proyecto.accidentes(gravedad);

-- Paso 6: Eliminar tabla persona (CASCADE elimina FKs entrantes si existen)
DROP TABLE proyecto.persona CASCADE;

COMMIT;

-- Verificación post-migración
SELECT
    'Verificación' AS check,
    COUNT(*) AS total_accidentes,
    COUNT(gravedad) AS con_gravedad,
    COUNT(*) FILTER (WHERE gravedad = 'FATAL') AS fatales,
    COUNT(*) FILTER (WHERE gravedad = 'HERIDO GRAVE') AS heridos_graves,
    COUNT(*) FILTER (WHERE gravedad = 'HERIDO LEVE') AS heridos_leves,
    COUNT(*) FILTER (WHERE gravedad = 'ILESO') AS ilesos
FROM proyecto.accidentes;
```

#### 1.2 — Actualizar el DDL principal

Editar `/app/sql/ddl_completo.sql`:

1. En la definición de `proyecto.accidentes`, agregar la columna:
   ```sql
   gravedad VARCHAR(20) NOT NULL
       CHECK (gravedad IN ('FATAL', 'HERIDO GRAVE', 'HERIDO LEVE', 'ILESO')),
   ```
2. **Eliminar completamente** la definición de la tabla `proyecto.persona`.
3. En la sección de índices, agregar:
   ```sql
   CREATE INDEX idx_accidentes_gravedad ON proyecto.accidentes(gravedad);
   ```

#### 1.3 — Actualizar el módulo de carga ETL

Editar `/app/etl/load_sql.py`:

1. Buscar la función que carga `proyecto.persona`. Eliminar esa función completa.
2. En la función que carga `proyecto.accidentes`, agregar `gravedad` al `INSERT`:
   ```python
   cur.execute("""
       INSERT INTO proyecto.accidentes
           (id_accidente, fecha, hora, id_ubicacion, id_vehiculo,
            id_clima, id_fuente, latitud, longitud, tipo_accidente,
            gravedad)
       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
       ON CONFLICT (id_accidente) DO UPDATE
       SET gravedad = EXCLUDED.gravedad,
           tipo_accidente = EXCLUDED.tipo_accidente
   """, (...))
   ```
3. Eliminar referencias a `proyecto.persona` en cualquier otra función.

#### 1.4 — Actualizar el módulo de transformación

Editar `/app/etl/transform.py`:

1. La columna `resultado` que antes se mapeaba al modelo `persona`, ahora debe mapearse a `gravedad` en el DataFrame que va a `accidentes`.
2. Verificar que el vocabulario homologado siga siendo `{FATAL, HERIDO GRAVE, HERIDO LEVE, ILESO}` (no cambia).

#### 1.5 — Actualizar la carga NoSQL

Editar `/app/etl/load_nosql.py`:

1. En la estructura del documento que se inserta en MongoDB, asegurarse de que `gravedad` esté en el nivel raíz del documento (no anidado).
2. Verificar que el `$jsonSchema` de la colección `accidentes` ya tenga `gravedad` como campo requerido. Si no lo tiene, actualizarlo.

#### 1.6 — Actualizar tests

Editar `/app/tests/test_calidad.py`:

1. En la lista de campos críticos para completitud: reemplazar `'persona.resultado'` por `'accidentes.gravedad'`.
2. En la lista de tablas para verificar PKs: eliminar `persona`.
3. En la lista de tablas para verificar cardinalidad: eliminar `persona`.

Editar `/app/tests/test_idempotencia.py`:

1. Eliminar `persona` de la lista de tablas verificadas.
2. Eliminar la verificación de FK `accidentes → persona`.

#### 1.7 — Actualizar consultas del dashboard

Editar `/app/dashboard/app.py` (o los módulos de consulta que use):

1. Buscar todas las consultas que hagan `JOIN ... persona ... ON id_accidente`. Eliminar el JOIN.
2. Reemplazar `persona.resultado` por `accidentes.gravedad` en todas las consultas SQL.
3. En las consultas MongoDB, reemplazar referencias a `resultado` por `gravedad`.

#### 1.8 — Ejecutar la migración

**🌐 SERVER (primero):**

```bash
# 1. Backup defensivo
pg_dump -U usr_admin -d siniestros_db -n proyecto -F c \
    -f /app/backups/pg_pre_migracion_gravedad_$(date +%F).dump

# 2. Ejecutar migración
psql -U usr_admin -d siniestros_db -f /app/sql/migracion_gravedad.sql

# 3. Verificar resultado (la última query del script debe mostrar 9,494,987 con gravedad poblada)
```

**🖥️ LOCAL (después, si tienen datos en local):**

```bash
docker exec siniestros_postgres psql -U usr_admin -d siniestros_db \
    -f /app/sql/migracion_gravedad.sql
```

#### 1.9 — Re-ejecutar pipeline para validar que el ETL funciona post-migración

**🌐 SERVER:**

⚠️ **NO truncar la base.** Solo correr el ETL para verificar que el código funciona sobre la base ya migrada. Debería ser idempotente (no agregar registros).

```bash
cd /app
python etl/main.py 2>&1 | tee /app/logs/etl_post_migracion_$(date +%F).log
```

#### 1.10 — Verificar el dashboard

**🌐 SERVER:**

1. Abrir `http://10.200.245.40:18504`.
2. Navegar por cada página y confirmar que las visualizaciones cargan sin error.
3. Verificar que los conteos de fatales por país siguen siendo: Brasil 176.534 · España 10.115 · Uruguay 3.248.

### Evidencia a generar

- [ ] `/app/backups/pg_pre_migracion_gravedad_YYYY-MM-DD.dump` (server)
- [ ] `/app/logs/migracion_gravedad_YYYY-MM-DD.log` (output de psql)
- [ ] `/app/logs/etl_post_migracion_YYYY-MM-DD.log`
- [ ] Captura de pantalla del dashboard funcionando post-migración

### Si algo falla

Revertir con:
```bash
pg_restore -U usr_admin -d siniestros_db --clean --if-exists \
    /app/backups/pg_pre_migracion_gravedad_YYYY-MM-DD.dump
```

---

# TAREA 2 — Externalizar credencial del dashboard al `.env`

**Entorno:** 🔁 AMBOS
**Objetivo:** Eliminar la contraseña hardcodeada en el dashboard. Cerrar la brecha de seguridad documentada en la Tabla 4.2.17 del informe.

### Pasos

#### 2.1 — Identificar la credencial hardcodeada

Buscar en `/app/dashboard/app.py`:

```bash
grep -n "password\|contraseña\|psycopg2.connect" /app/dashboard/app.py
```

#### 2.2 — Reemplazar por lectura del `.env`

En `/app/dashboard/app.py`, al inicio del archivo:

```python
import os
from dotenv import load_dotenv

load_dotenv('/app/config/.env')

DASHBOARD_DB_CONFIG = {
    'host':     os.getenv('PG_HOST'),
    'port':     int(os.getenv('PG_PORT', 5432)),
    'user':     os.getenv('DASHBOARD_PG_USER'),     # usr_dashboard
    'password': os.getenv('DASHBOARD_PG_PASSWORD'), # NUEVA variable
    'dbname':   os.getenv('PG_DB'),
}
```

Y reemplazar todas las apariciones de `psycopg2.connect(...)` con conexión hardcodeada por:

```python
conn = psycopg2.connect(**DASHBOARD_DB_CONFIG)
```

#### 2.3 — Agregar las variables al `.env`

En `/app/config/.env` (NO versionar):

```bash
# Dashboard (rol de solo lectura)
DASHBOARD_PG_USER=usr_dashboard
DASHBOARD_PG_PASSWORD=<la contraseña real de usr_dashboard>
```

En `/app/config/.env.example` (versionar):

```bash
# Dashboard (rol de solo lectura)
DASHBOARD_PG_USER=usr_dashboard
DASHBOARD_PG_PASSWORD=changeme
```

#### 2.4 — Verificar funcionamiento

**🌐 SERVER:**

```bash
# Reiniciar el servicio del dashboard
# (Dependiendo de cómo esté lanzado: systemctl, supervisord, screen, nohup, etc.)
# Ejemplo si está con screen:
screen -X -S dashboard quit
screen -dmS dashboard streamlit run /app/dashboard/app.py --server.port 18504 --server.address 0.0.0.0

# Verificar
curl -I http://localhost:18504
# Debe devolver HTTP/1.1 200 OK
```

#### 2.5 — Confirmar que no quedan credenciales en el código

```bash
grep -rn "password\s*=\s*['\"]" /app/dashboard/
# No debe devolver ninguna línea con contraseña literal
```

### Evidencia a generar

- [ ] `git diff` del archivo `/app/dashboard/app.py` mostrando el cambio
- [ ] Captura de pantalla del dashboard funcionando con credencial externa
- [ ] Output de `grep` confirmando ausencia de contraseñas hardcodeadas

---

# TAREA 3 — Agregar visualización Q10 al dashboard

**Entorno:** 🔁 AMBOS
**Objetivo:** Cerrar la cobertura de Q10 (Índice de Disrupción de Movilidad por COVID-19) en la página "Evolución Temporal" del dashboard.

### Pasos

#### 3.1 — Agregar la consulta SQL al módulo de queries

En el archivo del dashboard donde se definen las consultas (probablemente `/app/dashboard/app.py` o un módulo separado), agregar:

```python
QUERY_Q10_INDICE_DISRUPCION = """
WITH base AS (
    SELECT u.pais, COUNT(*)::numeric AS siniestros_base
    FROM proyecto.accidentes a
    JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
    WHERE EXTRACT(YEAR FROM a.fecha) IN (2018, 2019)
    GROUP BY u.pais
),
pandemia AS (
    SELECT u.pais, COUNT(*)::numeric AS siniestros_2020
    FROM proyecto.accidentes a
    JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
    WHERE EXTRACT(YEAR FROM a.fecha) = 2020
    GROUP BY u.pais
)
SELECT
    b.pais,
    b.siniestros_base / 2 AS promedio_pre_covid,
    p.siniestros_2020,
    ROUND(((p.siniestros_2020 / (b.siniestros_base / 2)) - 1) * 100, 2)
        AS indice_disrupcion_pct
FROM base b
JOIN pandemia p ON b.pais = p.pais
ORDER BY indice_disrupcion_pct;
"""
```

#### 3.2 — Agregar la visualización a la página "Evolución Temporal"

En la función que renderiza la página "Evolución Temporal":

```python
import streamlit as st
import pandas as pd
import plotly.express as px  # o el que usen para gráficos

def renderizar_evolucion_temporal(conn):
    # ... visualizaciones existentes (tasa anual, LAG, estacionalidad) ...

    # NUEVO: Q10 - Índice de Disrupción COVID-19
    st.subheader("Q10 — Índice de Disrupción de Movilidad por COVID-19")
    st.markdown(
        "Desviación porcentual de la cantidad de siniestros del año 2020 "
        "respecto a la línea base del bienio 2018-2019 por país."
    )

    df_q10 = pd.read_sql(QUERY_Q10_INDICE_DISRUPCION, conn)

    # KPIs grandes
    col1, col2, col3 = st.columns(3)
    for col, pais in zip([col1, col2, col3], ['Brasil', 'España', 'Uruguay']):
        valor = df_q10[df_q10['pais'] == pais]['indice_disrupcion_pct'].values
        if len(valor) > 0:
            col.metric(
                label=f"Disrupción {pais}",
                value=f"{valor[0]:+.2f}%",
                delta=f"{valor[0]:.2f}% vs línea base",
                delta_color="inverse"  # negativo es bueno (menos siniestros)
            )

    # Gráfico de barras
    fig = px.bar(
        df_q10,
        x='indice_disrupcion_pct',
        y='pais',
        orientation='h',
        title="Caída porcentual de siniestralidad 2020 vs línea base 2018-2019",
        color='indice_disrupcion_pct',
        color_continuous_scale='RdYlGn_r',
        text='indice_disrupcion_pct'
    )
    fig.update_layout(showlegend=False, xaxis_title="% de variación", yaxis_title="")
    fig.update_traces(texttemplate='%{text:.2f}%', textposition='outside')
    st.plotly_chart(fig, use_container_width=True)
```

#### 3.3 — Verificar funcionamiento

**🌐 SERVER:**

1. Reiniciar el servicio del dashboard.
2. Navegar a "Evolución Temporal" y confirmar que el nuevo bloque de Q10 carga.
3. Verificar que los valores tengan sentido (esperable: disrupción negativa en los tres países, más fuerte en Uruguay y España que en Brasil).

### Evidencia a generar

- [ ] Captura de pantalla de la página "Evolución Temporal" mostrando la nueva visualización Q10
- [ ] Output de la consulta SQL ejecutada directamente: `psql -c "..." > q10_resultado.txt`

---

# TAREA 4 — Medir tiempos del pipeline completo

**Entorno:** 🌐 SERVER
**Objetivo:** Generar la evidencia cuantitativa de la sección 4.2.6 (Rendimiento preliminar) del informe.

⚠️ Esta tarea **borra y recarga toda la base**. Coordinen con el equipo antes de ejecutarla. Tiempo estimado: 4-6 horas.

### Pasos

#### 4.1 — Verificar que el pipeline tenga logging de timestamps

En `/app/etl/main_por_pais.py` (o el módulo principal), verificar que cada etapa loggee inicio y fin. Si no lo hace, agregar:

```python
import time
import logging

def medir_etapa(nombre_etapa):
    """Decorator para medir tiempo de cada etapa."""
    def decorator(func):
        def wrapper(*args, **kwargs):
            inicio = time.time()
            logging.info(f"[TIEMPO] INICIO {nombre_etapa} - {time.strftime('%H:%M:%S')}")
            resultado = func(*args, **kwargs)
            fin = time.time()
            duracion = fin - inicio
            logging.info(f"[TIEMPO] FIN {nombre_etapa} - duración: {duracion:.2f}s ({duracion/60:.2f}min)")
            return resultado
        return wrapper
    return decorator

# Aplicar a las funciones principales:
# @medir_etapa("Extracción Uruguay")
# def extraer_uruguay(): ...
```

#### 4.2 — Backup pre-medición (defensivo)

```bash
pg_dump -U usr_admin -d siniestros_db -n proyecto -F c \
    -f /app/backups/pg_pre_full_load_$(date +%F).dump
```

#### 4.3 — Ejecutar carga completa con cronómetro

```bash
cd /app

# Limpiar estado previo (TRUNCATE)
psql -U usr_admin -d siniestros_db -c "
    TRUNCATE proyecto.accidentes,
             proyecto.ubicacion,
             proyecto.vehiculo,
             proyecto.condicion_climatica,
             proyecto.cdc_control
    RESTART IDENTITY CASCADE;
"

# Limpiar MongoDB también
mongosh "mongodb://mongo_admin:***@localhost:27017/siniestros_nosql?authSource=admin" \
    --eval "db.accidentes.deleteMany({})"

# Ejecutar pipeline completo con medición
time python etl/main.py 2>&1 | tee /app/logs/full_load_$(date +%F_%H%M).log
```

#### 4.4 — Extraer tiempos del log

```bash
grep "\[TIEMPO\]" /app/logs/full_load_*.log > /app/logs/tiempos_etapas_$(date +%F).txt
```

#### 4.5 — Medir tiempos de las consultas Q1-Q10

Crear `/app/tests/medir_consultas.py`:

```python
"""
Mide el tiempo de cada consulta Q1-Q10 con EXPLAIN ANALYZE.
Promedia 3 ejecuciones con cache fría entre cada una.
"""
import os
import json
import time
import psycopg2
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv('/app/config/.env')

QUERIES_SQL = {
    'Q1': """
        SELECT EXTRACT(YEAR FROM a.fecha) AS anio, u.pais, COUNT(*)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY anio, u.pais ORDER BY anio, u.pais;
    """,
    'Q2': """
        SELECT u.pais, a.gravedad, COUNT(*)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais, a.gravedad;
    """,
    'Q3': """
        SELECT EXTRACT(DOW FROM a.fecha) IN (0,6) AS es_finde,
               EXTRACT(HOUR FROM a.hora) AS hora, COUNT(*)
        FROM proyecto.accidentes a
        WHERE a.hora IS NOT NULL
        GROUP BY es_finde, hora;
    """,
    'Q4': """
        SELECT u.pais, EXTRACT(DOW FROM a.fecha) AS dow, COUNT(*)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais, dow;
    """,
    'Q5': """
        SELECT u.pais, EXTRACT(MONTH FROM a.fecha) AS mes, COUNT(*)
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais, mes;
    """,
    'Q6': """
        SELECT u.region, u.pais,
               COUNT(*) AS total,
               COUNT(*) FILTER (WHERE a.gravedad='FATAL') AS fatales,
               ROUND(100.0 * COUNT(*) FILTER (WHERE a.gravedad='FATAL') / COUNT(*), 3) AS pct_fatal
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.region, u.pais
        ORDER BY pct_fatal DESC LIMIT 20;
    """,
    'Q8': """
        SELECT cc.estado_clima,
               COUNT(*) AS total,
               COUNT(*) FILTER (WHERE a.gravedad='FATAL') AS fatales
        FROM proyecto.accidentes a
        JOIN proyecto.condicion_climatica cc ON a.id_clima = cc.id_clima
        GROUP BY cc.estado_clima;
    """,
    'Q9': """
        SELECT u.pais,
               COUNT(*) FILTER (WHERE a.latitud IS NOT NULL) AS con_coords
        FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
        GROUP BY u.pais;
    """,
    'Q10': """
        WITH base AS (
            SELECT u.pais, COUNT(*)::numeric AS s
            FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) IN (2018,2019) GROUP BY u.pais
        ), p AS (
            SELECT u.pais, COUNT(*)::numeric AS s
            FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha)=2020 GROUP BY u.pais
        )
        SELECT b.pais, ROUND(((p.s/(b.s/2))-1)*100,2)
        FROM base b JOIN p ON b.pais=p.pais;
    """,
}

def medir_query_sql(conn, query, repeticiones=3):
    """Ejecuta una query 3 veces con cache fría entre cada una, devuelve promedio."""
    tiempos = []
    cur = conn.cursor()
    for _ in range(repeticiones):
        # Cache fría
        cur.execute("DISCARD ALL;")
        conn.commit()

        inicio = time.time()
        cur.execute(query)
        filas = cur.fetchall()
        fin = time.time()
        tiempos.append((fin - inicio) * 1000)  # ms
    cur.close()
    return {
        'tiempo_ms_promedio': round(sum(tiempos) / len(tiempos), 2),
        'tiempo_ms_individual': [round(t, 2) for t in tiempos],
        'filas_devueltas': len(filas)
    }

def medir_query_mongo(client, db_name, pipeline, repeticiones=3):
    """Ejecuta una pipeline de Mongo 3 veces."""
    db = client[db_name]
    tiempos = []
    for _ in range(repeticiones):
        inicio = time.time()
        resultado = list(db.accidentes.aggregate(pipeline))
        fin = time.time()
        tiempos.append((fin - inicio) * 1000)
    return {
        'tiempo_ms_promedio': round(sum(tiempos) / len(tiempos), 2),
        'tiempo_ms_individual': [round(t, 2) for t in tiempos],
        'filas_devueltas': len(resultado)
    }

def main():
    resultados = {}

    # SQL
    conn = psycopg2.connect(
        host=os.getenv('PG_HOST'), port=int(os.getenv('PG_PORT', 5432)),
        user=os.getenv('PG_USER'), password=os.getenv('PG_PASSWORD'),
        dbname=os.getenv('PG_DB')
    )
    for q_name, query in QUERIES_SQL.items():
        print(f"Midiendo {q_name}...")
        resultados[q_name] = medir_query_sql(conn, query)
    conn.close()

    # Mongo Q7
    mongo_uri = os.getenv('MONGO_URI')
    client = MongoClient(mongo_uri)
    pipeline_q7 = [
        {'$match': {'tipo_accidente': {'$ne': None}}},
        {'$group': {'_id': {'pais': '$pais', 'tipo': '$tipo_accidente'}, 'total': {'$sum': 1}}},
        {'$sort': {'total': -1}},
        {'$limit': 100}
    ]
    print("Midiendo Q7 (Mongo)...")
    resultados['Q7'] = medir_query_mongo(client, os.getenv('MONGO_DB', 'siniestros_nosql'), pipeline_q7)
    client.close()

    # Guardar reporte
    timestamp = time.strftime('%Y%m%d_%H%M%S')
    output = f'/app/logs/tiempos_consultas_{timestamp}.json'
    with open(output, 'w') as f:
        json.dump(resultados, f, indent=2)
    print(f"\n✅ Reporte guardado en: {output}")

    # Tabla resumen
    print("\n" + "="*60)
    print(f"{'Pregunta':<10}{'Motor':<10}{'Tiempo (ms)':<15}{'Filas':<10}")
    print("="*60)
    for q, data in sorted(resultados.items()):
        motor = 'NoSQL' if q == 'Q7' else 'SQL'
        print(f"{q:<10}{motor:<10}{data['tiempo_ms_promedio']:<15}{data['filas_devueltas']:<10}")

if __name__ == '__main__':
    main()
```

Ejecutar:

```bash
cd /app
python tests/medir_consultas.py
```

### Evidencia a generar

- [ ] `/app/logs/full_load_YYYY-MM-DD_HHMM.log` — log completo del pipeline
- [ ] `/app/logs/tiempos_etapas_YYYY-MM-DD.txt` — tiempos extraídos por etapa
- [ ] `/app/logs/tiempos_consultas_YYYYMMDD_HHMMSS.json` — tiempos de las 10 consultas

---

# TAREA 5 — CDC ampliado: batch sintético + estado estacionario

**Entorno:** 🌐 SERVER
**Objetivo:** Probar el CDC con un volumen representativo (1.000 registros) y medir el tiempo del CDC en estado estacionario.

### Pasos

#### 5.1 — Crear módulo de testing batch CDC

Crear `/app/tests/test_batch_cdc.py`:

```python
"""
Test CDC con batch sintético de mayor volumen.
Genera N registros con fechas posteriores a 2025-12-31 y verifica
que el CDC los capture correctamente en ambos motores.
"""
import os
import json
import time
import random
from datetime import datetime, timedelta
import psycopg2
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv('/app/config/.env')

BATCH_SIZE = 1000  # Cantidad total de registros sintéticos
DISTRIBUCION = {'Uruguay': 300, 'Brasil': 500, 'España': 200}

def generar_batch_sintetico():
    """Genera registros sintéticos con fechas en Q1 2026."""
    registros = []
    fecha_base = datetime(2026, 1, 1)
    id_actual = 99000000  # IDs altos para que no choquen

    for pais, cantidad in DISTRIBUCION.items():
        for i in range(cantidad):
            id_actual += 1
            registros.append({
                'id_accidente': id_actual,
                'pais': pais,
                'fecha': (fecha_base + timedelta(days=random.randint(0, 89))).date(),
                'hora': f"{random.randint(0,23):02d}:{random.randint(0,59):02d}:00",
                'tipo_accidente': random.choice(['COLISAO', 'ATROPELLAMIENTO', 'VUELCO']),
                'gravedad': random.choice(['FATAL', 'HERIDO GRAVE', 'HERIDO LEVE', 'ILESO']),
                'latitud': None,
                'longitud': None,
            })
    return registros

def insertar_en_origen(registros):
    """Inserta los registros en la fuente que lee el ETL.

    Adaptar según cómo esté estructurada la fuente:
    - Si es CSV: agregar filas al CSV correspondiente
    - Si es tabla staging: INSERT en la tabla
    """
    # OPCIÓN A — Si las fuentes son CSV, generar un CSV adicional:
    import pandas as pd
    df = pd.DataFrame(registros)
    output_path = '/app/data/raw/batch_sintetico_cdc.csv'
    df.to_csv(output_path, index=False)
    print(f"✅ Batch sintético escrito en: {output_path}")

    # IMPORTANTE: ajustar el módulo de extracción para que también lea este CSV.
    # O insertar directo en proyecto.accidentes simulando que vino del ETL:
    return output_path

def conteo_sql():
    conn = psycopg2.connect(
        host=os.getenv('PG_HOST'), port=int(os.getenv('PG_PORT', 5432)),
        user=os.getenv('PG_USER'), password=os.getenv('PG_PASSWORD'),
        dbname=os.getenv('PG_DB')
    )
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM proyecto.accidentes;")
    total = cur.fetchone()[0]
    conn.close()
    return total

def conteo_mongo():
    client = MongoClient(os.getenv('MONGO_URI'))
    db = client[os.getenv('MONGO_DB', 'siniestros_nosql')]
    total = db.accidentes.count_documents({})
    client.close()
    return total

def limpiar_batch():
    """Borra los registros sintéticos para restaurar el estado original."""
    # SQL
    conn = psycopg2.connect(
        host=os.getenv('PG_HOST'), port=int(os.getenv('PG_PORT', 5432)),
        user=os.getenv('PG_USER'), password=os.getenv('PG_PASSWORD'),
        dbname=os.getenv('PG_DB')
    )
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto.accidentes WHERE id_accidente >= 99000000;")
    eliminados_sql = cur.rowcount
    conn.commit()
    conn.close()

    # Mongo
    client = MongoClient(os.getenv('MONGO_URI'))
    db = client[os.getenv('MONGO_DB', 'siniestros_nosql')]
    eliminados_mongo = db.accidentes.delete_many({'id_accidente': {'$gte': 99000000}}).deleted_count
    client.close()

    return eliminados_sql, eliminados_mongo

def main():
    reporte = {
        'timestamp_inicio': datetime.now().isoformat(),
        'batch_size_esperado': BATCH_SIZE,
        'distribucion_esperada': DISTRIBUCION,
    }

    # 1. Conteo inicial
    print("📊 Conteo inicial...")
    sql_antes = conteo_sql()
    mongo_antes = conteo_mongo()
    reporte['sql_antes'] = sql_antes
    reporte['mongo_antes'] = mongo_antes
    print(f"   SQL: {sql_antes:,} | Mongo: {mongo_antes:,}")

    # 2. Generar e insertar batch
    print(f"\n🔧 Generando batch sintético de {BATCH_SIZE} registros...")
    registros = generar_batch_sintetico()
    insertar_en_origen(registros)

    # 3. Ejecutar CDC (medir tiempo)
    print("\n⏱️  Ejecutando CDC...")
    inicio = time.time()
    os.system('cd /app && python etl/main.py --modo cdc >> /app/logs/cdc_batch.log 2>&1')
    fin = time.time()
    tiempo_cdc = fin - inicio
    reporte['tiempo_cdc_segundos'] = round(tiempo_cdc, 2)
    print(f"   CDC completado en {tiempo_cdc:.2f}s")

    # 4. Conteo final
    print("\n📊 Conteo final...")
    sql_despues = conteo_sql()
    mongo_despues = conteo_mongo()
    reporte['sql_despues'] = sql_despues
    reporte['mongo_despues'] = mongo_despues
    reporte['sql_diff'] = sql_despues - sql_antes
    reporte['mongo_diff'] = mongo_despues - mongo_antes
    print(f"   SQL: {sql_despues:,} (Δ {sql_despues - sql_antes:+,})")
    print(f"   Mongo: {mongo_despues:,} (Δ {mongo_despues - mongo_antes:+,})")

    # 5. Validación
    reporte['paso_sql'] = (sql_despues - sql_antes) == BATCH_SIZE
    reporte['paso_mongo'] = (mongo_despues - mongo_antes) == BATCH_SIZE
    reporte['paso_paridad'] = sql_despues == mongo_despues

    # 6. Limpieza
    print("\n🧹 Limpiando batch sintético...")
    eliminados_sql, eliminados_mongo = limpiar_batch()
    print(f"   Eliminados SQL: {eliminados_sql} | Mongo: {eliminados_mongo}")
    reporte['limpieza_sql'] = eliminados_sql
    reporte['limpieza_mongo'] = eliminados_mongo

    # 7. Guardar reporte
    reporte['timestamp_fin'] = datetime.now().isoformat()
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output = f'/app/logs/reporte_batch_cdc_{timestamp}.json'
    with open(output, 'w') as f:
        json.dump(reporte, f, indent=2, default=str)
    print(f"\n✅ Reporte guardado en: {output}")

    # 8. Resumen
    print("\n" + "="*60)
    print(f"Tiempo CDC:        {reporte['tiempo_cdc_segundos']}s")
    print(f"SQL Δ:             {reporte['sql_diff']:+,} (esperado +{BATCH_SIZE})")
    print(f"Mongo Δ:           {reporte['mongo_diff']:+,} (esperado +{BATCH_SIZE})")
    print(f"Paridad SQL=Mongo: {'✅' if reporte['paso_paridad'] else '❌'}")
    print("="*60)

if __name__ == '__main__':
    main()
```

#### 5.2 — Adaptar el módulo de extracción para incluir el CSV sintético

Si el ETL no detecta automáticamente nuevos archivos en `/app/data/raw/`, hay que agregar la lógica de extracción del CSV sintético. **Esto depende de cómo esté estructurado el extract.py actual.** Una alternativa más simple es insertar directo en `proyecto.accidentes` simulando el resultado del ETL, en lugar de pasar por el archivo CSV. Decidir según el diseño del pipeline.

#### 5.3 — Medir CDC en estado estacionario

Antes de inyectar el batch, ejecutar el CDC sobre la base ya cargada y sin novedades:

```bash
cd /app
time python etl/main.py --modo cdc 2>&1 | tee /app/logs/cdc_estado_estacionario_$(date +%F).log
```

Esto debería completarse en segundos (no debe procesar registros nuevos porque la `ultima_fecha` ya está al máximo).

#### 5.4 — Ejecutar test batch CDC

```bash
cd /app
python tests/test_batch_cdc.py
```

### Evidencia a generar

- [ ] `/app/logs/cdc_estado_estacionario_YYYY-MM-DD.log` — tiempo del CDC sin novedades
- [ ] `/app/logs/reporte_batch_cdc_YYYYMMDD_HHMMSS.json` — reporte completo del test batch

---

# TAREA 6 — Idempotencia sin TRUNCATE

**Entorno:** 🌐 SERVER
**Objetivo:** Probar la idempotencia *stricto sensu* del pipeline: ejecutar el ETL sobre la base ya cargada (sin TRUNCATE) y verificar que no se generen duplicados.

### Pasos

#### 6.1 — Crear módulo de test

Crear `/app/tests/test_idempotencia_sin_truncate.py`:

```python
"""
Test de idempotencia stricto sensu: re-ejecuta el pipeline ETL
sobre la base ya cargada (sin TRUNCATE previo) y verifica que
los conteos no cambien y no se generen duplicados.
"""
import os
import json
import time
from datetime import datetime
import psycopg2
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv('/app/config/.env')

def get_conn_sql():
    return psycopg2.connect(
        host=os.getenv('PG_HOST'), port=int(os.getenv('PG_PORT', 5432)),
        user=os.getenv('PG_USER'), password=os.getenv('PG_PASSWORD'),
        dbname=os.getenv('PG_DB')
    )

def conteos_completos():
    """Devuelve conteo de cada tabla SQL + colección Mongo."""
    resultado = {}
    conn = get_conn_sql()
    cur = conn.cursor()
    for tabla in ['accidentes', 'ubicacion', 'vehiculo', 'fuente_dato']:
        cur.execute(f"SELECT COUNT(*) FROM proyecto.{tabla};")
        resultado[f'sql_{tabla}'] = cur.fetchone()[0]
    conn.close()

    client = MongoClient(os.getenv('MONGO_URI'))
    db = client[os.getenv('MONGO_DB', 'siniestros_nosql')]
    resultado['mongo_accidentes'] = db.accidentes.count_documents({})
    client.close()
    return resultado

def detectar_duplicados():
    """Verifica que no haya duplicados en ninguna PK."""
    conn = get_conn_sql()
    cur = conn.cursor()
    duplicados = {}
    for tabla, pk in [('accidentes', 'id_accidente'), ('ubicacion', 'id_ubicacion'),
                       ('vehiculo', 'id_vehiculo'), ('fuente_dato', 'id_fuente')]:
        cur.execute(f"""
            SELECT COUNT(*) FROM (
                SELECT {pk} FROM proyecto.{tabla}
                GROUP BY {pk} HAVING COUNT(*) > 1
            ) dup;
        """)
        duplicados[tabla] = cur.fetchone()[0]
    conn.close()
    return duplicados

def main():
    reporte = {
        'timestamp_inicio': datetime.now().isoformat(),
        'test': 'idempotencia_sin_truncate',
    }

    print("📊 Conteo ANTES de re-ejecución...")
    antes = conteos_completos()
    reporte['conteos_antes'] = antes
    for k, v in antes.items():
        print(f"   {k}: {v:,}")

    print("\n⏱️  Re-ejecutando pipeline ETL completo (SIN TRUNCATE)...")
    inicio = time.time()
    exit_code = os.system('cd /app && python etl/main.py >> /app/logs/idempotencia_rerun.log 2>&1')
    fin = time.time()
    tiempo_rerun = fin - inicio
    reporte['tiempo_rerun_segundos'] = round(tiempo_rerun, 2)
    reporte['exit_code'] = exit_code
    print(f"   Pipeline completado en {tiempo_rerun:.2f}s ({tiempo_rerun/60:.2f}min)")

    print("\n📊 Conteo DESPUÉS de re-ejecución...")
    despues = conteos_completos()
    reporte['conteos_despues'] = despues
    for k, v in despues.items():
        delta = v - antes[k]
        print(f"   {k}: {v:,} (Δ {delta:+,})")

    print("\n🔍 Detectando duplicados...")
    duplicados = detectar_duplicados()
    reporte['duplicados'] = duplicados
    for tabla, n in duplicados.items():
        print(f"   {tabla}: {n} duplicados")

    # Validación final
    sin_diferencias = all(antes[k] == despues[k] for k in antes)
    sin_duplicados = all(n == 0 for n in duplicados.values())
    reporte['paso'] = sin_diferencias and sin_duplicados

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output = f'/app/logs/reporte_idempotencia_sin_truncate_{timestamp}.json'
    with open(output, 'w') as f:
        json.dump(reporte, f, indent=2, default=str)

    print("\n" + "="*60)
    print(f"Sin diferencias en conteos: {'✅' if sin_diferencias else '❌'}")
    print(f"Sin duplicados:             {'✅' if sin_duplicados else '❌'}")
    print(f"RESULTADO: {'✅ IDEMPOTENTE STRICTO SENSU' if reporte['paso'] else '❌ NO IDEMPOTENTE'}")
    print(f"Reporte: {output}")
    print("="*60)

if __name__ == '__main__':
    main()
```

#### 6.2 — Ejecutar

```bash
cd /app
python tests/test_idempotencia_sin_truncate.py
```

⚠️ Este test tarda lo mismo que una carga completa (4-6 horas) porque re-ejecuta el pipeline entero. Programar en horario de bajo uso.

#### 6.3 — Si falla (aparecen duplicados)

Si se detectan duplicados, el problema está en la estrategia UPSERT. Verificar en `/app/etl/load_sql.py`:

- Todos los `INSERT` a `proyecto.accidentes` deben tener `ON CONFLICT (id_accidente) DO UPDATE SET ...`.
- Lo mismo para `ubicacion`, `vehiculo`, `fuente_dato`.

Y en `/app/etl/load_nosql.py`:

- Todos los `insert_one` o `insert_many` deben reemplazarse por `update_one(filter, update, upsert=True)` o `bulk_write` con `UpdateOne(..., upsert=True)`.

### Evidencia a generar

- [ ] `/app/logs/idempotencia_rerun.log` — log del pipeline durante la re-ejecución
- [ ] `/app/logs/reporte_idempotencia_sin_truncate_YYYYMMDD_HHMMSS.json` — reporte final

---

# TAREA 7 — Impacto cuantitativo de los índices

**Entorno:** 🌐 SERVER
**Objetivo:** Medir el aporte real de cada índice ejecutando 3 consultas representativas CON y SIN el índice correspondiente.

### Pasos

#### 7.1 — Crear módulo de medición

Crear `/app/tests/medir_impacto_indices.py`:

```python
"""
Mide el impacto de los índices ejecutando consultas representativas
con y sin el índice. Procedimiento:
1. EXPLAIN ANALYZE con índice
2. DROP INDEX
3. EXPLAIN ANALYZE sin índice
4. CREATE INDEX (restaurar)
"""
import os
import json
import time
from datetime import datetime
import psycopg2
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv('/app/config/.env')

# Configuración de pruebas: (consulta, índice a evaluar, comando CREATE para restaurar)
PRUEBAS_SQL = [
    {
        'nombre': 'Q1 - Agregación anual por país',
        'query': """
            SELECT EXTRACT(YEAR FROM a.fecha) AS anio, u.pais, COUNT(*)
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY anio, u.pais;
        """,
        'indices_evaluados': ['idx_accidentes_fecha', 'idx_ubicacion_pais'],
        'restaurar': [
            "CREATE INDEX idx_accidentes_fecha ON proyecto.accidentes(fecha);",
            "CREATE INDEX idx_ubicacion_pais ON proyecto.ubicacion(pais);"
        ],
        'drops': [
            "DROP INDEX IF EXISTS proyecto.idx_accidentes_fecha;",
            "DROP INDEX IF EXISTS proyecto.idx_ubicacion_pais;"
        ]
    },
    {
        'nombre': 'Q6 - Top regiones por letalidad',
        'query': """
            SELECT u.region, u.pais,
                   COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE a.gravedad='FATAL') AS fatales
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.region, u.pais
            ORDER BY fatales DESC LIMIT 20;
        """,
        'indices_evaluados': ['idx_accidentes_id_ubicacion'],
        'restaurar': ["CREATE INDEX idx_accidentes_id_ubicacion ON proyecto.accidentes(id_ubicacion);"],
        'drops': ["DROP INDEX IF EXISTS proyecto.idx_accidentes_id_ubicacion;"]
    },
]

def medir_query(conn, query, repeticiones=3):
    cur = conn.cursor()
    tiempos = []
    for _ in range(repeticiones):
        cur.execute("DISCARD ALL;")
        conn.commit()
        inicio = time.time()
        cur.execute(query)
        cur.fetchall()
        fin = time.time()
        tiempos.append((fin - inicio) * 1000)
    cur.close()
    return round(sum(tiempos) / len(tiempos), 2)

def ejecutar(conn, sql):
    cur = conn.cursor()
    cur.execute(sql)
    conn.commit()
    cur.close()

def main():
    conn = psycopg2.connect(
        host=os.getenv('PG_HOST'), port=int(os.getenv('PG_PORT', 5432)),
        user=os.getenv('PG_USER'), password=os.getenv('PG_PASSWORD'),
        dbname=os.getenv('PG_DB')
    )
    resultados = []

    for prueba in PRUEBAS_SQL:
        print(f"\n📊 {prueba['nombre']}")
        print(f"   Índices: {', '.join(prueba['indices_evaluados'])}")

        # CON índice
        print("   Midiendo CON índice...")
        tiempo_con = medir_query(conn, prueba['query'])
        print(f"   → {tiempo_con} ms")

        # DROP índices
        print("   Eliminando índices...")
        for drop in prueba['drops']:
            ejecutar(conn, drop)

        # SIN índice
        print("   Midiendo SIN índice...")
        tiempo_sin = medir_query(conn, prueba['query'])
        print(f"   → {tiempo_sin} ms")

        # Restaurar índices
        print("   Restaurando índices...")
        for crear in prueba['restaurar']:
            ejecutar(conn, crear)

        mejora_pct = round(((tiempo_sin - tiempo_con) / tiempo_sin) * 100, 2) if tiempo_sin > 0 else 0
        resultados.append({
            'nombre': prueba['nombre'],
            'indices': prueba['indices_evaluados'],
            'tiempo_con_ms': tiempo_con,
            'tiempo_sin_ms': tiempo_sin,
            'mejora_pct': mejora_pct,
            'factor': round(tiempo_sin / tiempo_con, 2) if tiempo_con > 0 else 0
        })
        print(f"   ✅ Mejora: {mejora_pct}% ({round(tiempo_sin/tiempo_con,1)}x más rápido)")

    conn.close()

    # Q9 - MongoDB 2dsphere
    print("\n📊 Q9 - Densidad geoespacial (MongoDB)")
    client = MongoClient(os.getenv('MONGO_URI'))
    db = client[os.getenv('MONGO_DB', 'siniestros_nosql')]

    pipeline_q9 = [
        {'$match': {'ubicacion.coordenadas': {'$exists': True}}},
        {'$group': {'_id': '$pais', 'total': {'$sum': 1}}},
    ]

    # CON 2dsphere
    print("   Midiendo CON 2dsphere...")
    tiempos = []
    for _ in range(3):
        inicio = time.time()
        list(db.accidentes.aggregate(pipeline_q9))
        tiempos.append((time.time() - inicio) * 1000)
    tiempo_con = round(sum(tiempos) / len(tiempos), 2)
    print(f"   → {tiempo_con} ms")

    # DROP 2dsphere
    print("   Eliminando 2dsphere...")
    try:
        db.accidentes.drop_index('idx_2dsphere_coordenadas')
    except Exception:
        # buscar el nombre real del índice
        for idx in db.accidentes.list_indexes():
            if '2dsphere' in str(idx.get('key', {}).values()).lower():
                db.accidentes.drop_index(idx['name'])
                break

    print("   Midiendo SIN 2dsphere...")
    tiempos = []
    for _ in range(3):
        inicio = time.time()
        list(db.accidentes.aggregate(pipeline_q9))
        tiempos.append((time.time() - inicio) * 1000)
    tiempo_sin = round(sum(tiempos) / len(tiempos), 2)
    print(f"   → {tiempo_sin} ms")

    # Restaurar
    print("   Restaurando 2dsphere...")
    db.accidentes.create_index([('ubicacion.coordenadas', '2dsphere')], name='idx_2dsphere_coordenadas')

    client.close()
    mejora_pct = round(((tiempo_sin - tiempo_con) / tiempo_sin) * 100, 2) if tiempo_sin > 0 else 0
    resultados.append({
        'nombre': 'Q9 - Densidad geoespacial (MongoDB)',
        'indices': ['idx_2dsphere_coordenadas'],
        'tiempo_con_ms': tiempo_con,
        'tiempo_sin_ms': tiempo_sin,
        'mejora_pct': mejora_pct,
        'factor': round(tiempo_sin / tiempo_con, 2) if tiempo_con > 0 else 0
    })

    # Guardar reporte
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output = f'/app/logs/impacto_indices_{timestamp}.json'
    with open(output, 'w') as f:
        json.dump(resultados, f, indent=2)

    print("\n" + "="*70)
    print(f"{'Consulta':<40}{'CON':<12}{'SIN':<12}{'Mejora':<10}")
    print("="*70)
    for r in resultados:
        print(f"{r['nombre'][:38]:<40}{r['tiempo_con_ms']:<12}{r['tiempo_sin_ms']:<12}{r['mejora_pct']}%")
    print(f"\n✅ Reporte: {output}")

if __name__ == '__main__':
    main()
```

#### 7.2 — Ejecutar

```bash
cd /app
python tests/medir_impacto_indices.py
```

⚠️ El DROP y CREATE de un índice sobre 9,5 M de registros puede tardar varios minutos. Total estimado: 1-2 horas con todos los DROP/CREATE.

### Evidencia a generar

- [ ] `/app/logs/impacto_indices_YYYYMMDD_HHMMSS.json` — reporte de medición

---

# TAREA 8 — Respaldos `pg_dump` y `mongodump`

**Entorno:** 🌐 SERVER
**Objetivo:** Generar volcados lógicos de las dos bases de datos, verificar integridad y documentar el procedimiento.

### Pasos

#### 8.1 — Crear directorio de respaldos

```bash
mkdir -p /app/backups
chmod 700 /app/backups  # solo el dueño puede leer
```

#### 8.2 — Crear script de respaldo

Crear `/app/scripts/backup.sh`:

```bash
#!/bin/bash
# Respaldo de PostgreSQL y MongoDB

set -e  # abortar si algo falla

FECHA=$(date +%F)
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/app/backups"

# Cargar credenciales del .env
source /app/config/.env

echo "🗄️  Iniciando respaldo - $TIMESTAMP"

# 1. PostgreSQL
echo "📦 PostgreSQL..."
PG_BACKUP="$BACKUP_DIR/pg_${FECHA}.dump"
PGPASSWORD="$PG_PASSWORD" pg_dump \
    -U "$PG_USER" \
    -h "$PG_HOST" \
    -p "$PG_PORT" \
    -d "$PG_DB" \
    -n proyecto \
    -F c \
    -f "$PG_BACKUP"

echo "   ✅ $PG_BACKUP ($(du -h $PG_BACKUP | cut -f1))"

# 2. Verificar integridad del respaldo PG (sin restaurar)
echo "🔍 Verificando integridad PostgreSQL..."
pg_restore --list "$PG_BACKUP" > "$BACKUP_DIR/pg_${FECHA}_listing.txt"
echo "   ✅ Listing: $BACKUP_DIR/pg_${FECHA}_listing.txt"

# 3. MongoDB
echo "📦 MongoDB..."
MONGO_BACKUP="$BACKUP_DIR/mongo_${FECHA}.gz"
mongodump \
    --uri="$MONGO_URI" \
    --gzip \
    --archive="$MONGO_BACKUP" \
    >> "$BACKUP_DIR/mongo_${FECHA}_log.txt" 2>&1

echo "   ✅ $MONGO_BACKUP ($(du -h $MONGO_BACKUP | cut -f1))"

# 4. Resumen
echo ""
echo "📊 Resumen de respaldos:"
ls -lh "$BACKUP_DIR" | grep "$FECHA"

echo ""
echo "✅ Respaldo completado"
```

Dar permisos:

```bash
chmod +x /app/scripts/backup.sh
```

#### 8.3 — Ejecutar respaldo

```bash
/app/scripts/backup.sh 2>&1 | tee /app/logs/backup_$(date +%F).log
```

#### 8.4 — Documentar procedimiento de restauración

Crear `/app/scripts/restore.md`:

```markdown
# Procedimiento de restauración

## Restauración PostgreSQL

```bash
# 1. Crear base limpia (si es necesario)
psql -U usr_admin -d postgres -c "DROP DATABASE IF EXISTS siniestros_db_restored;"
psql -U usr_admin -d postgres -c "CREATE DATABASE siniestros_db_restored;"

# 2. Restaurar
pg_restore -U usr_admin -d siniestros_db_restored /app/backups/pg_YYYY-MM-DD.dump

# 3. Verificar
psql -U usr_admin -d siniestros_db_restored -c "SELECT COUNT(*) FROM proyecto.accidentes;"
# Debe devolver 9,494,987
```

## Restauración MongoDB

```bash
mongorestore \
    --uri="mongodb://mongo_admin:***@localhost:27017/siniestros_nosql?authSource=admin" \
    --gzip \
    --archive=/app/backups/mongo_YYYY-MM-DD.gz \
    --drop  # elimina colecciones existentes antes de restaurar

# Verificar
mongosh "mongodb://mongo_admin:***@localhost:27017/siniestros_nosql?authSource=admin" \
    --eval "db.accidentes.countDocuments({})"
# Debe devolver 9494987
```

## Recuperación alternativa: re-ejecución del pipeline

Si los respaldos no están disponibles o son obsoletos, el sistema puede
reconstruirse re-ejecutando el ETL desde las fuentes públicas, gracias a la
propiedad de idempotencia verificada en `test_idempotencia_sin_truncate.py`.

```bash
cd /app
python etl/main.py
```

Tiempo estimado: 4-6 horas.
```

### Evidencia a generar

- [ ] `/app/backups/pg_YYYY-MM-DD.dump` (binario)
- [ ] `/app/backups/pg_YYYY-MM-DD_listing.txt` (output de pg_restore --list)
- [ ] `/app/backups/mongo_YYYY-MM-DD.gz` (binario)
- [ ] `/app/backups/mongo_YYYY-MM-DD_log.txt` (output del mongodump)
- [ ] `/app/logs/backup_YYYY-MM-DD.log` (log completo de la corrida)
- [ ] Output de `ls -lh /app/backups/` mostrando archivos generados con tamaño

---

# TAREA 9 — Capturas de evidencia de replicación

**Entorno:** 🖥️ LOCAL
**Objetivo:** Generar las capturas que documentan que la replicación PostgreSQL y el Replica Set MongoDB están operativos. Esto va al Anexo E del informe.

### Pasos

#### 9.1 — Levantar el sistema completo en local

```bash
cd /ruta/al/repositorio

# Reset y levantamiento completo
docker compose down -v
docker compose up -d postgres mongodb mongodb2 mongodb3

# Esperar ~30s
sleep 30
docker compose ps  # todos healthy

# Inicializar Replica Set
docker compose up -d mongo-setup
docker compose logs mongo-setup
# Esperar mensaje "✅ Replica Set inicializado"

# Levantar Standby PG
docker compose up -d postgres_standby
sleep 15
```

#### 9.2 — Capturar PostgreSQL Primary → estado de replicación

```bash
docker exec siniestros_postgres psql -U usr_admin -d siniestros_db -c \
    "SELECT client_addr, state, sent_lsn, replay_lsn, sync_state FROM pg_stat_replication;" \
    > evidencia/pg_stat_replication.txt 2>&1

cat evidencia/pg_stat_replication.txt
# Debe mostrar 1 fila con state = 'streaming'
```

#### 9.3 — Capturar PostgreSQL Standby → modo recovery

```bash
docker exec siniestros_postgres_standby psql -U usr_admin -d siniestros_db -c \
    "SELECT pg_is_in_recovery();" \
    > evidencia/pg_is_in_recovery.txt 2>&1

cat evidencia/pg_is_in_recovery.txt
# Debe mostrar 't' (TRUE)
```

#### 9.4 — Capturar intento de escritura sobre Standby (debe fallar)

```bash
docker exec siniestros_postgres_standby psql -U usr_admin -d siniestros_db -c \
    "INSERT INTO proyecto.ubicacion(pais, region) VALUES('test','test');" \
    > evidencia/pg_standby_write_fail.txt 2>&1 || true

cat evidencia/pg_standby_write_fail.txt
# Debe mostrar: ERROR: cannot execute INSERT in a read-only transaction
```

#### 9.5 — Capturar MongoDB Replica Set status

```bash
docker exec siniestros_mongodb mongosh \
    "mongodb://mongo_admin:***@localhost:27017/?authSource=admin" \
    --eval "rs.status()" \
    > evidencia/rs_status.txt 2>&1

cat evidencia/rs_status.txt
# Debe mostrar 3 miembros con stateStr: PRIMARY, SECONDARY, ARBITER
```

#### 9.6 — Capturar lag de replicación Mongo

```bash
docker exec siniestros_mongodb mongosh \
    "mongodb://mongo_admin:***@localhost:27017/?authSource=admin" \
    --eval "rs.printSecondaryReplicationInfo()" \
    > evidencia/rs_lag.txt 2>&1

cat evidencia/rs_lag.txt
# Debe mostrar lag de pocos segundos o cero
```

#### 9.7 — (Opcional pero recomendado) Demostración de failover Mongo

```bash
# Stop del Primary actual
docker stop siniestros_mongodb

# Esperar ~15s y consultar estado desde mongodb2
sleep 15
docker exec siniestros_mongodb2 mongosh \
    "mongodb://mongo_admin:***@localhost:27017/?authSource=admin" \
    --eval "rs.status()" \
    > evidencia/rs_status_post_failover.txt 2>&1

# mongodb2 debería aparecer como PRIMARY ahora
cat evidencia/rs_status_post_failover.txt

# Restaurar
docker start siniestros_mongodb
sleep 10
```

### Evidencia a generar

Todas en el directorio `evidencia/` del repositorio local:

- [ ] `pg_stat_replication.txt`
- [ ] `pg_is_in_recovery.txt`
- [ ] `pg_standby_write_fail.txt`
- [ ] `rs_status.txt`
- [ ] `rs_lag.txt`
- [ ] `rs_status_post_failover.txt` (opcional)

---

# TAREA 10 — Consolidar Anexo E

**Entorno:** 🖥️ LOCAL
**Objetivo:** Generar el contenido completo del Anexo E del informe (docker-compose.yml + sharding-commands.js + capturas de Tarea 9).

### Pasos

#### 10.1 — Verificar que el `docker-compose.yml` esté limpio

```bash
cat docker-compose.yml
```

Confirmar que NO contiene contraseñas hardcodeadas. Si las tiene, reemplazarlas por referencias a variables del `.env`:

```yaml
# Antes:
POSTGRES_PASSWORD: "Repl1c4t0r_2026!"

# Después:
POSTGRES_PASSWORD: ${PG_PASSWORD}
```

#### 10.2 — Verificar que `config/sharding-commands.js` existe

```bash
ls -la config/sharding-commands.js
```

Si no existe, crearlo basado en lo descrito en `docs_replicacion_seguridad.md`:

```javascript
// config/sharding-commands.js
// Comandos para activar sharding sobre la colección accidentes.
// NO ejecutar en EC3 - documentación de diseño futuro.

// 1. Habilitar sharding en la base de datos
sh.enableSharding("siniestros_nosql");

// 2. Crear índice compuesto que respalda la shard key
db.accidentes.createIndex({ "ubicacion.pais": 1, "_id": "hashed" });

// 3. Aplicar la shard key
sh.shardCollection(
    "siniestros_nosql.accidentes",
    { "ubicacion.pais": 1, "_id": "hashed" }
);

// 4. Verificar
sh.status();
```

#### 10.3 — Generar archivo consolidado para el Anexo E

Ejecutar:

```bash
mkdir -p evidencia/anexo_e

# Copiar archivos versionados
cp docker-compose.yml evidencia/anexo_e/
cp config/sharding-commands.js evidencia/anexo_e/
cp config/postgresql.conf evidencia/anexo_e/
cp config/pg_hba.conf evidencia/anexo_e/
cp config/mongod.conf evidencia/anexo_e/
cp config/mongo-rs-init.js evidencia/anexo_e/
cp config/init-standby.sh evidencia/anexo_e/
cp config/mongo-entrypoint.sh evidencia/anexo_e/

# Copiar capturas de Tarea 9
cp evidencia/pg_stat_replication.txt evidencia/anexo_e/
cp evidencia/pg_is_in_recovery.txt evidencia/anexo_e/
cp evidencia/pg_standby_write_fail.txt evidencia/anexo_e/
cp evidencia/rs_status.txt evidencia/anexo_e/
cp evidencia/rs_lag.txt evidencia/anexo_e/

# Listar
ls -la evidencia/anexo_e/
```

### Evidencia a generar

- [ ] Directorio `evidencia/anexo_e/` con todos los archivos consolidados

---

# RESUMEN: Archivos finales que mi otro Claude (chat) necesitará

Una vez completadas todas las tareas, deberíamos tener estos archivos para enviar al chat de documentación:

## Logs y reportes JSON (Tareas 4-7)
- `tiempos_etapas_YYYY-MM-DD.txt`
- `tiempos_consultas_YYYYMMDD_HHMMSS.json`
- `reporte_batch_cdc_YYYYMMDD_HHMMSS.json`
- `cdc_estado_estacionario_YYYY-MM-DD.log`
- `reporte_idempotencia_sin_truncate_YYYYMMDD_HHMMSS.json`
- `impacto_indices_YYYYMMDD_HHMMSS.json`

## Respaldos y verificación (Tarea 8)
- Lista de archivos generados con tamaños (`ls -lh /app/backups/`)
- `pg_YYYY-MM-DD_listing.txt`
- `mongo_YYYY-MM-DD_log.txt`

## Evidencia de replicación (Tareas 9-10)
- `pg_stat_replication.txt`
- `pg_is_in_recovery.txt`
- `pg_standby_write_fail.txt`
- `rs_status.txt`
- `rs_lag.txt`
- Contenido de `docker-compose.yml` y `sharding-commands.js`

## Capturas del dashboard (Tareas 2-3)
- Screenshot de la nueva visualización Q10
- Screenshot del dashboard funcionando post-migración de gravedad

---

# CHECKLIST GENERAL

Marcar a medida que se completen las tareas:

- [ ] **Tarea 1** — Migración gravedad (🔁 ambos)
- [ ] **Tarea 2** — Credencial dashboard al `.env` (🔁 ambos)
- [ ] **Tarea 3** — Visualización Q10 (🔁 ambos)
- [ ] **Tarea 4** — Medición tiempos pipeline (🌐 server)
- [ ] **Tarea 5** — CDC ampliado (🌐 server)
- [ ] **Tarea 6** — Idempotencia sin TRUNCATE (🌐 server)
- [ ] **Tarea 7** — Impacto de índices (🌐 server)
- [ ] **Tarea 8** — Backups pg_dump + mongodump (🌐 server)
- [ ] **Tarea 9** — Capturas replicación (🖥️ local)
- [ ] **Tarea 10** — Consolidar Anexo E (🖥️ local)

---

# NOTAS FINALES PARA CLAUDE CODE

1. **Antes de modificar cualquier archivo del repositorio**, verificar que estamos en una rama feature, no en `main`. Crear una rama nueva si es necesario:
   ```bash
   git checkout -b ec3-cierre-evidencia
   ```

2. **Después de cada tarea exitosa**, hacer commit con mensaje descriptivo:
   ```bash
   git add -A
   git commit -m "EC3 Tarea N: descripción breve"
   ```

3. **No subir al repositorio**:
   - El archivo `config/.env` real.
   - El archivo `config/keyfile`.
   - Los archivos binarios de `/app/backups/`.
   - Verificar que estén en `.gitignore`.

4. **Si una tarea falla**, no avanzar a la siguiente sin entender el motivo. Loggear el error completo, revisar el archivo afectado, y consultar conmigo si no está claro cómo resolverlo.

5. **El servidor institucional NO soporta Docker**. Cualquier comando con `docker` o `docker compose` es exclusivo del entorno local del grupo. Para el servidor, los comandos son nativos: `psql`, `mongosh`, `python`, `streamlit`, etc.

6. **El usuario final del informe es académico**, no técnico operativo. La evidencia debe ser interpretable: nombres de archivo claros, timestamps en formato ISO 8601 (`YYYY-MM-DD HH:MM:SS`), unidades explícitas (ms, segundos, MB), y outputs textuales en lugar de capturas cuando sea posible (más fáciles de citar en LaTeX/Markdown).

¡Suerte con la implementación!
