# CLAUDE.md — Proyecto LIDIA · Ecosistema de Datos Siniestros Viales

**UTEC ITR Norte 2026 | Licenciatura en Ingeniería de Datos e IA (LIDIA)**
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado

> Este archivo da contexto al asistente de IA (Claude Code, Cursor, etc.) que el equipo use sobre el repositorio. **El estado documentado aquí es el ESTADO OBJETIVO** definido por el informe final del proyecto. Cuando el código actual diverja del estado objetivo, las divergencias están listadas en la sección **§9 BRECHAS PENDIENTES**.

---

## 1. Descripción del proyecto

Pipeline ETL + Data Warehouse híbrido (SQL + NoSQL) que integra, normaliza y enriquece registros de siniestralidad vial de **Uruguay, Brasil y España** sobre el período **2018–2025** (intersección comparable estricta 2018–2024). Los datos se sirven a través de un dashboard analítico que responde a diez preguntas predefinidas (Q1–Q10).

El proyecto **no busca explicar causalmente la siniestralidad vial**: construye la infraestructura técnica que habilita análisis descriptivos comparables, reproducibles y trazables entre los tres países.

---

## 2. Stack tecnológico

- **Python 3**: pandas, psycopg2, pymongo, requests, python-dotenv, openpyxl, chardet, pyproj
- **PostgreSQL 15**: Data Warehouse relacional (esquema `proyecto`), normalizado en 3FN bajo modelo snowflake
- **MongoDB 6.0**: Capa documental (base `siniestros_nosql`, colección `accidentes`) — Landing Zone climática + colección analítica enriquecida
- **Streamlit + Plotly**: Dashboard analítico (10 visualizaciones alineadas a Q1–Q10)
- **Docker / Docker Compose**: Orquestación de todos los servicios
- **Open-Meteo API**: Enriquecimiento meteorológico histórico por coordenada + timestamp

---

## 3. Decisiones técnicas no negociables (estado objetivo)

Las siguientes decisiones están consolidadas en el informe final y son la fuente de verdad del proyecto:

### 3.1 Fuentes de datos vigentes

| País | Organismo | Tipo de acceso | Formato | Cobertura |
|------|-----------|----------------|---------|-----------|
| Uruguay | UNASEV (Unidad Nacional de Seguridad Vial) | Descarga directa | CSV (UTF-8) | Nacional |
| Brasil | **RENAEST** (Registro Nacional de Acidentes e Estatísticas de Trânsito) — gestionado por SENATRAN | Descarga directa | CSV (UTF-8) | Nacional |
| España | **DGT** (Dirección General de Tráfico) — datos nacionales | Descarga directa | XLSX (Latin-1) | Nacional |
| — | Open-Meteo (enriquecimiento climático) | API REST | JSON | Internacional |
| — | OMS / GHO (indicadores macro) | Descarga directa | CSV / JSON | Internacional |

> ❌ **NO usar PRF (Polícia Rodoviária Federal)** — fuente vieja, exclusiva de vías federales, descartada por incoherencia con cobertura nacional simétrica.
> ❌ **NO usar DGT solo Madrid** — la fuente correcta es DGT nacional con cobertura territorial completa.

### 3.2 Período y volúmenes

- **Ventana operativa del sistema**: 2018–2025
- **Intersección estricta para comparación simultánea**: 2018–2024 (España no publica 2025)
- **UNASEV**: 2018–2025 → 224.694 registros
- **RENAEST**: 2018–2025 → 8.371.800 registros
- **DGT**: 2018–2024 → 670.418 registros
- **Total agregado**: 9.266.912 registros
- Brasil concentra ~89 % del volumen → consultas comparativas **siempre normalizadas por país** (proporciones intra-país), nunca volúmenes absolutos agregados.

### 3.3 Modelo de datos (6 entidades — sin Persona)

```
accidentes (tabla de hechos)
├── id_accidente SERIAL PK
├── fecha DATE NOT NULL CHECK (≤ CURRENT_DATE)
├── hora TIME
├── tipo_accidente VARCHAR(40)
├── gravedad VARCHAR(20) CHECK ∈ {Fatal, Con víctimas, Sin víctimas}
├── latitud DECIMAL(9,6)
├── longitud DECIMAL(9,6)
├── id_ubicacion FK → ubicacion
├── id_vehiculo FK → vehiculo
├── id_clima FK → condicion_climatica
└── id_fuente FK → fuente_dato

Dimensiones:
- vehiculo (id_vehiculo, tipo_vehiculo)
- ubicacion (id_ubicacion, pais, region, municipio)
- condicion_climatica (id_clima, precipitacion_mm, temperatura_c, ...)
- fuente_dato (id_fuente, nombre_organismo, pais, formato, url_oficial)
- indicador_who (id_indicador, pais, anio, ...) — sin FK directa, JOIN semántico por país+año
```

> ❌ **NO existe la entidad `persona`.** Las variables sexo, edad_min, edad_max, rango etario, alcoholemia y uso de equipamiento de seguridad **NO están disponibles** en los datasets unificados y NO deben formar parte del modelo. Esto fue confirmado por el análisis exploratorio definitivo (EDA).

### 3.4 Vocabulario de gravedad

**Vocabulario controlado: `{fatal, grave, leve, solo_danos}`** (sin tilde, lowercase).  
`desconocido` NO es una categoría — los datos faltantes van como `NULL` en la BD.

Reglas de derivación por fuente:
- **UNASEV** (UY): `FATAL → fatal`; `GRAVE → grave`; `LEVE → leve`; `SIN LESIONADOS → solo_danos`
- **RENAEST** (BR): `qtde_obitos > 0 → fatal`; `qtde_feridos > 0 → leve`; resto → `solo_danos`
  - ⚠️ **LIMITACIÓN BR**: RENAEST no distingue heridos graves de leves → `grave` es siempre `NULL` para Brasil. Documentado como limitación.
- **DGT** (ES): 1 fila por accidente. Gravedad según peor resultado: `TOTAL_MU24H > 0 → fatal`; `elif TOTAL_HG24H > 0 → grave`; `elif TOTAL_HL24H > 0 → leve`; todo 0 → `solo_danos`

### 3.5 Persistencia poliglota

- **PostgreSQL** = Data Warehouse analítico (snowflake 3FN, transacciones ACID, CHECK constraints, replicación WAL primary-standby).
- **MongoDB** doble rol:
  - **Landing Zone** para respuestas JSON crudas de Open-Meteo (sin transformación).
  - **Colección analítica `accidentes`** enriquecida (espejo del DW con subdocumentos y coordenadas geoespaciales).
- **Coordenadas en MongoDB**: GeoJSON Point obligatorio. Formato: `{type: "Point", coordinates: [longitud, latitud]}`. **El orden `[lng, lat]` es OBLIGATORIO** — al revés rompe el índice 2dsphere y las consultas espaciales.
- **Índice 2dsphere** sobre `ubicacion.coordenadas` para soportar Q9 (consultas geoespaciales en áreas metropolitanas).
- **Shard key compuesta** (cuando se active sharding): `{ubicacion.pais: 1, _id: "hashed"}`. Combina data locality regional + distribución uniforme. Evita hot shards en Brasil (89 % del volumen).

### 3.6 ETL e idempotencia

- Diseño modular por fuente: `extract_uy`, `extract_br`, `extract_es`, `extract_meteo`.
- **Idempotencia por CLAVE NATURAL (UPSERT)** — NO recae en "borrar primero" (ver `docs/refactor_idempotencia.md`):
  - Cada hecho lleva `clave_natural CHAR(32)` MD5: BR = `md5('2|'+num_acidente)`; ES/UY = `md5(id_fuente+'|'+hash de la fila cruda)` (DGT/UNASEV no traen ID confiable). Prefijo por `id_fuente`.
  - **Modo por defecto = UPSERT sin borrar**: PostgreSQL `INSERT ... ON CONFLICT (clave_natural) DO UPDATE` (preserva `id_clima`); MongoDB `replace_one({clave_natural}, ..., upsert=True)` con índice único.
  - **Dimensiones deduplicadas** (snowflake real): `ubicacion`/`vehiculo`/`condicion_climatica` con `UNIQUE` + get-or-create. NO una fila de dimensión por hecho.
  - Flag `--rebuild` → `TRUNCATE ... CASCADE` + recarga de cero (sin `RESTART IDENTITY`: `etl_user` no es dueño de las secuencias).
  - `enriquecer_clima` y `rechazados` también idempotentes (upsert / log de última corrida).
- **CDC diferenciado por fuente**:
  - UNASEV y RENAEST: incremental por fecha+hora.
  - DGT: hash MD5 por fila (detecta modificaciones, no solo altas).
  - Open-Meteo: snapshot mensual.
- **Estado del CDC**: tabla `proyecto.cdc_control` con última fecha procesada, timestamp, conteo.
- **Tabla de rechazos**: `proyecto.rechazados` con motivo + timestamp + datos crudos.

### 3.7 Coordenadas y geocodificación

- **Uruguay**: UTM zona 21S → reproyección a WGS84 con `pyproj.Transformer` (EPSG 32721 → EPSG 4326).
- **Brasil**: WGS84 nativo. ~55 % de nulos (limitación documentada). Filtrar valores fuera del rango físico [-35, 5] lat / [-75, -30] lon.
- **España**: no hay lat/lon directas. Derivar desde `COD_PROVINCIA` (centroide de capital) y opcionalmente `COD_MUNICIPIO`. Pérdida de precisión espacial documentada como limitación.

### 3.8 Replicación

- **PostgreSQL**: streaming replication WAL — 1 Primary (local) + 1 Standby (cloud). Failover manual.
- **MongoDB**: Replica Set nativo — 1 Primary + 2 Secondaries (uno local, uno en Atlas Free Tier). Failover automático por quórum.

---

## 4. Preguntas analíticas Q1–Q10 (referencia del dashboard)

| Q | Pregunta | Variables | Motor |
|---|---|---|---|
| Q1 | Evolución anual del número total de siniestros por país (2018–2024), con variación interanual | `fecha`, `pais` | SQL (LAG) |
| Q2 | Distribución de gravedad homologada por país y año (2018–2024) | `gravedad`, `pais`, `año` | SQL |
| Q3 | Franjas horarias con mayor proporción, laborables vs. fines de semana | `hora`, `dia_semana`, `pais` | SQL |
| Q4 | Día de semana con mayor incidencia por país | `dia_semana`, `pais` | SQL |
| Q5 | Patrón estacional mensual (2018–2024) | `mes`, `pais`, `año` | SQL |
| Q6 | Top 10 regiones/estados con más siniestros fatales por país | `region`, `gravedad=Fatal`, `pais` | SQL |
| Q7 | Tipos de siniestro predominantes (vocabulario común) | `tipo_accidente`, `pais` | SQL |
| Q8 | Precipitación vs. volumen en metrópolis (Montevideo, São Paulo, Madrid) | `precipitacion_mm`, `fecha`, `hora`, `municipio` | SQL + JOIN MongoDB |
| Q9 | Distribución geoespacial en áreas metropolitanas | `coordenadas`, `municipio` | NoSQL (índice 2dsphere) |
| Q10 | Impacto de COVID-19 en volumen y gravedad (baseline 2018–2019) | `fecha`, `gravedad`, `pais` | SQL |

---

## 5. Estructura del proyecto (objetivo)

```
/
├── docker-compose.yml         # Orquestación de los 4 servicios
├── .env                       # Variables de entorno (no commitear)
├── .gitignore
│
├── sql/
│   └── init.sql               # DDL PostgreSQL (6 entidades, sin persona)
├── mongo/
│   └── init_mongo.js          # Schema validador + índices (2dsphere, fecha, pais)
│
├── data/
│   └── raw/                   # CSV/XLSX descargados de los portales oficiales
│       ├── uy_unasev_siniestros_2018_2025.csv
│       ├── br_renaest_siniestros_2018_2025.csv      ← migrar desde archivos PRF actuales
│       └── es_dgt_nacional_2018_2024.xlsx           ← migrar desde Madrid actual
│
├── logs/                      # Logs del ETL (etl.log, cdc.log, clima.log)
│
├── etl/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                # Orquestador (Extract → Transform → Load)
│   ├── main_por_pais.py       # Variante país-por-país para volúmenes grandes
│   ├── extract/
│   │   ├── extract.py         # Orquestador de extracción
│   │   └── extract_brasil_chunks.py  # Carga incremental BR (volumen grande)
│   ├── transform/
│   │   └── transform.py       # Normalización + homologación de vocabularios
│   ├── load/
│   │   ├── load_sql.py        # Carga PostgreSQL
│   │   └── load_nosql.py      # Carga MongoDB
│   ├── enrich/
│   │   └── enriquecer_clima.py        # Open-Meteo
│   ├── geocode/
│   │   └── geocodificar_espana.py     # Centroides de provincia
│   └── cdc/
│       └── cdc.py             # Captura de cambios incremental
│
├── dashboard/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app.py                 # Streamlit (Q1–Q10)
│
└── tests/
    ├── test_calidad.py        # 4 dimensiones DAMA
    ├── test_idempotencia.py
    └── test_cdc.py
```

---

## 6. Comandos frecuentes

```bash
# Levantar todo el ecosistema
docker compose up -d

# Ver logs en tiempo real
docker compose logs -f

# Ejecutar pipeline completo (carga inicial, limpia + carga)
docker compose run --rm etl python main.py

# Pipeline país-por-país (recomendado para Brasil con volumen alto)
docker compose run --rm etl python main_por_pais.py

# Ejecutar solo CDC (carga incremental)
docker compose run --rm etl python cdc.py

# Enriquecimiento climático (post-carga)
docker compose run --rm etl python enriquecer_clima.py

# Geocodificación de España (post-carga)
docker compose run --rm etl python geocodificar_espana.py

# Bajar todos los servicios (conserva datos)
docker compose down

# Bajar y borrar volúmenes (¡reset total!)
docker compose down -v

# Dashboard
# → http://localhost:8501
```

---

## 7. Variables de entorno (.env)

```
# PostgreSQL
PG_HOST=postgres
PG_PORT=5432
PG_DB=siniestros_db
PG_USER=siniestros_user
PG_PASSWORD=<secreto>

# MongoDB
MONGO_URI=mongodb://mongo_admin:<secreto>@mongodb:27017/?authSource=admin
MONGO_DB=siniestros_nosql

# Open-Meteo
OPENMETEO_BASE_URL=https://archive-api.open-meteo.com/v1/archive

# Rutas dentro del contenedor
RAW_PATH=/app/data/raw
LOG_PATH=/app/logs

# Modo del ETL
ETL_MODE=full       # full | incremental
LOG_LEVEL=INFO
```

---

## 8. Convenciones de código

- **Python**: snake_case, logging estructurado con módulo `logging`, una clase por responsabilidad (`Extractor`, `Transformer`, `LoaderPostgres`, `LoaderMongo`).
- **Logs** en `/app/logs/etl.log`, `/app/logs/cdc.log`, `/app/logs/clima.log` dentro del contenedor.
- **Encoding CSV**: probar UTF-8 → Latin-1 → UTF-8-sig en cadena. Latin-1 es habitual en fuentes españolas y brasileñas.
- **Tipos NumPy → Python nativos** antes de insertar en BD (función `limpiar()` en `load_sql.py` y `load_nosql.py`). PostgreSQL/MongoDB no aceptan `np.int64`, `np.float64`, `pd.NaT` ni `np.nan`.
- **Coordenadas en MongoDB**: SIEMPRE `[longitud, latitud]` (orden GeoJSON), nunca al revés.
- **Manejo de errores**: capturar excepción, hacer rollback, contar el error, continuar con el siguiente registro. No abortar el batch por una fila inválida.
- **Idempotencia**: cada script debe poder ejecutarse N veces sobre el mismo input y producir el mismo estado final.

---

## 9. BRECHAS PENDIENTES — Refactor del código hacia el estado objetivo

Esta sección lista las discrepancias actuales entre el código del repositorio y el estado objetivo descrito en este documento. Cada brecha debe resolverse antes de la entrega final (EF) del informe.

### 🔴 Brecha 1 — Eliminar entidad `persona` del modelo

- **Estado actual**: `load_sql.py` (líneas 90–98) inserta en `proyecto.persona (edad_min, edad_max, sexo, resultado)`. `transform.py` produce columnas `sexo`, `edad_min`, `edad_max`. `cdc.py` simula registros con esos campos. `load_nosql.py` arma subdocumento `involucrado` con sexo/edad.
- **Estado objetivo**: la entidad `persona` no existe. El campo `resultado` debe pasar a la tabla de hechos `accidentes` como `gravedad`.
- **Acciones**:
  1. Quitar `proyecto.persona` del DDL `sql/init.sql`.
  2. Quitar el bloque de inserción en `persona` de `load_sql.py` (líneas 90–98).
  3. Agregar columna `gravedad VARCHAR(20)` a `accidentes` con `CHECK gravedad IN ('Fatal', 'Con víctimas', 'Sin víctimas')`.
  4. Reescribir `transform.py` para que `resultado` → `gravedad` con las 3 categorías nuevas.
  5. Quitar `involucrado` del subdocumento MongoDB en `load_nosql.py`; promover `gravedad` al nivel raíz del documento.
  6. Quitar simulación de sexo/edad en `cdc.py simular_nuevos_registros()`.

### 🔴 Brecha 2 — Migrar Brasil de PRF a RENAEST

- **Estado actual**: `extract.py` y `extract_brasil_chunks.py` leen archivos PRF (`Acidentes_DadosAbertos_*.csv`, `Vitimas_*`, `TipoVeiculo_*`, `Localidade_*`). `load_sql.py` línea 41 declara la fuente como `'PRF', 'https://www.gov.br/prf'`.
- **Estado objetivo**: Brasil debe ser RENAEST (https://dados.transportes.gov.br/dataset/renaest, gestionado por SENATRAN).
- **Acciones**:
  1. Descargar dataset RENAEST nacional 2018–2025 desde el portal oficial.
  2. Adaptar `extract.py` al nuevo esquema RENAEST (columnas pueden diferir de las de PRF — verificar antes).
  3. Actualizar `load_sql.py` línea 41: `(2, 'RENAEST', 'Brasil', 'CSV', 'https://dados.transportes.gov.br/dataset/renaest', 'Anual')`.
  4. Re-generar EDA sobre la fuente nueva y confirmar las cifras (esperadas: ~8.371.800 registros 2018–2025).
  5. Reemplazar archivos `data/raw/Acidentes_DadosAbertos_*.csv` por archivo unificado RENAEST.

### 🔴 Brecha 3 — Migrar España de "solo Madrid" a DGT nacional

- **Estado actual**: `extract.py` lee `TABLA_ACCIDENTES*.xlsx` (versión Madrid). Volumen actual mucho menor al objetivo.
- **Estado objetivo**: DGT nacional con cobertura territorial completa, ~670.418 registros (2018–2024).
- **Acciones**:
  1. Descargar microdatos DGT nacionales desde https://www.dgt.es / datos.gob.es para 2018, 2019, 2020, 2021, 2022, 2023, 2024.
  2. Verificar esquema (columnas como `TOTAL_MU24H`, `TOTAL_HG24H`, `TOTAL_HL24H` se mantienen; `COD_PROVINCIA` ahora cubre las 52 provincias).
  3. Colocar archivos en `data/raw/` con nombre normalizado (ver §5).
  4. `extract.py`/`transform.py` no requieren cambios estructurales — la lógica de expansión 1 fila por víctima sigue siendo válida.
  5. Si el archivo unificado supera la memoria, replicar el patrón de chunks del módulo Brasil.

### 🔴 Brecha 4 — Homologar vocabulario de gravedad a 3 categorías

- **Estado actual**: `transform.py` `normalizar_resultado()` produce `{FATAL, HERIDO GRAVE, HERIDO LEVE, ILESO}` (4 categorías).
- **Estado objetivo**: `{Fatal, Con víctimas, Sin víctimas}` (3 categorías).
- **Acciones**:
  1. Reescribir `normalizar_resultado()` con las reglas de §3.4 de este documento.
  2. Aplicar el cambio en los 3 países en `transformar_uruguay`, `transformar_brasil`, `transformar_espana`.
  3. Agregar `CHECK` constraint en el DDL: `gravedad IN ('Fatal', 'Con víctimas', 'Sin víctimas')`.
  4. Actualizar dashboard para que las visualizaciones de gravedad usen el vocabulario nuevo.

### 🟡 Brecha 5 — Promover `gravedad` al nivel raíz del documento MongoDB

- **Estado actual**: `load_nosql.py` anida `resultado` dentro de `involucrado.resultado`.
- **Estado objetivo**: `gravedad` en el nivel raíz del documento (paralelo a `fecha`, `tipo_accidente`, `ubicacion`).
- **Acciones**:
  1. Reescribir `fila_a_documento()` en `load_nosql.py`.
  2. Quitar el subdocumento `involucrado` completo.
  3. Agregar `gravedad` al primer nivel.

### 🟡 Brecha 6 — Aclarar limitación del enriquecimiento climático

- **Estado actual**: `enriquecer_clima.py` limita Uruguay a las 2000 combinaciones más frecuentes (`max_combinaciones=2000`).
- **Estado objetivo**: cobertura completa o limitación documentada explícitamente.
- **Acciones**: decidir entre (a) levantar el límite y ejecutar el enriquecimiento completo aceptando tiempo de ejecución mayor, o (b) mantener el límite y documentar la cobertura parcial en la sección de limitaciones del informe.

### 🟡 Brecha 7 — Diferenciar CDC por fuente

- **Estado actual**: `cdc.py` aplica la misma estrategia (incremental por fecha) a las 3 fuentes.
- **Estado objetivo**: estrategias diferenciadas según §3.6:
  - UNASEV y RENAEST: incremental por fecha+hora.
  - DGT: hash MD5 por fila.
  - Open-Meteo: snapshot mensual.
- **Acciones**: reescribir `cdc.py` con tres funciones especializadas (`cdc_uy`, `cdc_br`, `cdc_es_hash`) y un orquestador que las llame según el `id_fuente`.

### 🟢 Brecha 8 — Implementar sharding en MongoDB

- **Estado actual**: replica set sin sharding (apropiado para EC2 y volumen actual).
- **Estado objetivo (futuro)**: sharding con shard key compuesta `{ubicacion.pais: 1, _id: "hashed"}`.
- **Acciones**: documentar como diseño futuro en el informe; activar sharding solo si el volumen lo justifica en EF.

### 🟢 Brecha 9 — Tests automatizados consistentes con el modelo nuevo

- **Estado actual**: tests en `tests/` referencian columnas `persona.resultado`, `persona.edad_min`, etc.
- **Estado objetivo**: tests sobre `accidentes.gravedad` y demás campos del modelo de 6 entidades.
- **Acciones**: reescribir `test_calidad.py` y `test_idempotencia.py` después de aplicar Brecha 1.

---

## 10. Esquema PostgreSQL — Referencia rápida

```sql
-- Esquema proyecto · 6 entidades · 3FN snowflake

CREATE TABLE proyecto.accidentes (
    id_accidente   SERIAL PRIMARY KEY,
    clave_natural  CHAR(32) NOT NULL,                  -- MD5 por registro de origen (idempotencia/UPSERT)
    fecha          DATE NOT NULL CHECK (fecha <= CURRENT_DATE),
    hora           TIME,
    tipo_accidente VARCHAR(40),
    gravedad       VARCHAR(20) CHECK (gravedad IN ('fatal', 'grave', 'leve', 'solo_danos')),
    latitud        DECIMAL(9,6),
    longitud       DECIMAL(9,6),
    id_ubicacion   INT REFERENCES proyecto.ubicacion(id_ubicacion),
    id_vehiculo    INT REFERENCES proyecto.vehiculo(id_vehiculo),
    id_clima       INT REFERENCES proyecto.condicion_climatica(id_clima),
    id_fuente      INT REFERENCES proyecto.fuente_dato(id_fuente),
    CONSTRAINT uq_accidentes_clave UNIQUE (clave_natural)   -- habilita ON CONFLICT DO UPDATE
);

-- Dimensiones DEDUPLICADAS (snowflake real): get-or-create por clave natural.
CREATE TABLE proyecto.ubicacion (
    id_ubicacion  SERIAL PRIMARY KEY,
    pais          VARCHAR(30),
    region        VARCHAR(60),
    municipio     VARCHAR(60),
    CONSTRAINT uq_ubicacion_geo UNIQUE NULLS NOT DISTINCT (pais, region, municipio)
);

CREATE TABLE proyecto.vehiculo (
    id_vehiculo   SERIAL PRIMARY KEY,
    tipo_vehiculo VARCHAR(30),
    CONSTRAINT uq_vehiculo_tipo UNIQUE (tipo_vehiculo)
);

CREATE TABLE proyecto.condicion_climatica (
    id_clima              SERIAL PRIMARY KEY,
    latitud               DECIMAL(9,6),
    longitud              DECIMAL(9,6),
    fecha                 DATE,
    hora                  INT,
    temperatura_c         DECIMAL(5,2),
    precipitacion_mm      DECIMAL(6,2),
    velocidad_viento_kmh  DECIMAL(6,2),
    visibilidad_km        DECIMAL(6,2),
    nubosidad_pct         DECIMAL(5,2),
    codigo_wmo            INT,
    estado_climatico      VARCHAR(40),
    timestamp_consulta    TIMESTAMP
);

CREATE TABLE proyecto.fuente_dato (
    id_fuente                INT PRIMARY KEY,
    nombre_organismo         VARCHAR(100),
    pais_origen              VARCHAR(30),
    formato                  VARCHAR(20),
    url_oficial              VARCHAR(255),
    frecuencia_actualizacion VARCHAR(50)
);

CREATE TABLE proyecto.indicador_who (
    id_indicador     SERIAL PRIMARY KEY,
    pais             VARCHAR(30),
    anio             INT CHECK (anio >= 2000 AND anio <= 2030),
    indicador        VARCHAR(60),
    valor            DECIMAL(10,4)
);

CREATE TABLE proyecto.cdc_control (
    id                    SERIAL PRIMARY KEY,
    pais                  VARCHAR(50),
    ultima_fecha          DATE,
    ultima_ejecucion      TIMESTAMP DEFAULT NOW(),
    registros_procesados  INT
);

CREATE TABLE proyecto.rechazados (
    id                    SERIAL PRIMARY KEY,
    motivo_rechazo        VARCHAR(100),
    fecha_procesamiento   TIMESTAMP,
    datos_raw             TEXT
);

-- Datos semilla de fuente_dato (estado objetivo)
INSERT INTO proyecto.fuente_dato VALUES
    (1, 'UNASEV',  'Uruguay', 'CSV', 'https://unasev.gub.uy',                      'Anual'),
    (2, 'RENAEST', 'Brasil',  'CSV', 'https://dados.transportes.gov.br/dataset/renaest', 'Anual'),
    (3, 'DGT',     'España',  'XLSX','https://www.dgt.es',                         'Anual');
```

---

## 11. MongoDB — Schema validador (referencia)

```javascript
db.createCollection("accidentes", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: ["pais", "fecha", "tipo_accidente", "gravedad", "ubicacion", "id_fuente"],
      properties: {
        pais:           { bsonType: "string", enum: ["Uruguay", "Brasil", "España"] },
        fecha:          { bsonType: "date" },
        hora:           { bsonType: ["string", "null"] },
        tipo_accidente: { bsonType: "string" },
        gravedad:       { bsonType: "string", enum: ["Fatal", "Con víctimas", "Sin víctimas"] },
        ubicacion: {
          bsonType: "object",
          required: ["pais"],
          properties: {
            pais:      { bsonType: "string" },
            region:    { bsonType: ["string", "null"] },
            municipio: { bsonType: ["string", "null"] },
            coordenadas: {
              bsonType: ["object", "null"],
              properties: {
                type:        { bsonType: "string", enum: ["Point"] },
                coordinates: { bsonType: "array", minItems: 2, maxItems: 2 }
              }
            }
          }
        },
        id_fuente: { bsonType: "int" }
      }
    }
  }
});

// Índices obligatorios
db.accidentes.createIndex({ "ubicacion.coordenadas": "2dsphere" });
db.accidentes.createIndex({ pais: 1, fecha: 1 });
db.accidentes.createIndex({ gravedad: 1 });
```

---

## 12. Redes y puertos

- PostgreSQL: `localhost:5432`
- MongoDB: `localhost:27017`
- Streamlit: `localhost:8501`
- Red interna Docker: `siniestros_net` (bridge)

---

## 13. Referencias

- **`README.md`**: guía operativa de levantamiento del entorno local en Windows.
- **`handoff.md`**: estado del informe final del proyecto (fuente de verdad de las decisiones).
- **Informe oficial del proyecto**: `Proyecto_Siniestros_Viales_Actual29_05_V2.md` (en la carpeta de entregas).

---

*Documento mantenido por el equipo del proyecto. Última actualización: 31 de mayo de 2026.*
