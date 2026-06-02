# 🚦 Ecosistema de Datos · Siniestros Viales Uruguay – Brasil – España

**Universidad Tecnológica del Uruguay (UTEC) · ITR Norte – Rivera**
**Licenciatura en Ingeniería de Datos e Inteligencia Artificial (LIDIA)**
**Quinto semestre · 2026**

**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado

---

## ¿Qué es este proyecto?

Pipeline ETL + Data Warehouse híbrido que integra, normaliza y enriquece registros de siniestralidad vial de **Uruguay, Brasil y España** (período 2018–2025, intersección comparable 2018–2024) sobre una arquitectura SQL + NoSQL, con dashboard analítico que responde a diez preguntas predefinidas (Q1–Q10).

Para el contexto técnico detallado del proyecto (modelo de datos, decisiones de diseño, convenciones de código, brechas pendientes), ver **`CLAUDE.md`**. Este `README` es la guía operativa para levantar el entorno local desde cero.

---

## Estructura del repositorio

```
siniestros/
├── docker-compose.yml         Orquestador principal
├── .env                       Variables de entorno (NO subir a Git)
├── .gitignore
├── README.md                  Este archivo
├── CLAUDE.md                  Contexto técnico para asistentes de IA
├── handoff.md                 Estado del informe final
│
├── sql/
│   └── init.sql               DDL PostgreSQL (se ejecuta al iniciar el contenedor)
├── mongo/
│   └── init_mongo.js          Schema validador + índices MongoDB
│
├── etl/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                Pipeline completo Extract → Transform → Load
│   ├── main_por_pais.py       Variante país-por-país (para Brasil con volumen alto)
│   ├── extract/
│   │   ├── extract.py
│   │   └── extract_brasil_chunks.py
│   ├── transform/transform.py
│   ├── load/
│   │   ├── load_sql.py
│   │   └── load_nosql.py
│   ├── enrich/
│   │   └── enriquecer_clima.py        Open-Meteo
│   ├── geocode/
│   │   └── geocodificar_espana.py     Centroides de provincia
│   └── cdc/
│       └── cdc.py             Captura de cambios incremental
│
├── dashboard/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app.py                 Streamlit (10 visualizaciones, Q1–Q10)
│
├── data/raw/                  Colocar aquí los datasets crudos
│   ├── uy_unasev_siniestros_2018_2025.csv
│   ├── br_renaest_siniestros_2018_2025.csv
│   └── es_dgt_nacional_2018_2024.xlsx
│
├── logs/                      Logs del ETL (se genera automático)
│
└── tests/
    ├── test_calidad.py        4 dimensiones DAMA
    ├── test_idempotencia.py
    └── test_cdc.py
```

---

## Requisitos previos (Windows)

1. **Docker Desktop** instalado y corriendo
   - Descargar: https://www.docker.com/products/docker-desktop/
   - Verificar:
     ```powershell
     docker --version
     docker compose version
     ```

2. **Git** (opcional pero recomendado)
   - Descargar: https://git-scm.com/download/win

3. **Espacio en disco**: al menos **15 GB libres** (el dataset de Brasil unificado pesa ~2,5 GB y la base PostgreSQL crecerá hasta ~12 GB con los 9,3 M de registros).

4. **RAM disponible**: 8 GB mínimo, 16 GB recomendado. Brasil se carga en chunks de 200.000 filas para no exceder memoria.

---

## Levantamiento del entorno local — Paso a paso

### Paso 1 — Configurar variables de entorno

Crear el archivo `.env` en la raíz del proyecto con este contenido:

```ini
# PostgreSQL
PG_HOST=postgres
PG_PORT=5432
PG_DB=siniestros_db
PG_USER=siniestros_user
PG_PASSWORD=siniestros_pass_2026

# MongoDB
MONGO_URI=mongodb://mongo_admin:mongo_pass_2026@mongodb:27017/?authSource=admin
MONGO_DB=siniestros_nosql
MONGO_USER=mongo_admin
MONGO_PASSWORD=mongo_pass_2026

# Open-Meteo
OPENMETEO_BASE_URL=https://archive-api.open-meteo.com/v1/archive

# Rutas dentro del contenedor
RAW_PATH=/app/data/raw
LOG_PATH=/app/logs

# Modo del ETL
ETL_MODE=full
LOG_LEVEL=INFO
```

> ⚠️ **Importante**: el archivo `.env` NO debe subirse al repositorio. Verificar que `.gitignore` lo excluya.

### Paso 2 — Descargar y colocar los datasets

Descargar los datasets oficiales y colocarlos en `data/raw/` con los nombres exactos:

| País | Fuente oficial | URL | Archivo destino |
|------|----------------|-----|-----------------|
| Uruguay | UNASEV | https://unasev.gub.uy | `data/raw/uy_unasev_siniestros_2018_2025.csv` |
| Brasil | RENAEST / SENATRAN | https://dados.transportes.gov.br/dataset/renaest | `data/raw/br_renaest_siniestros_2018_2025.csv` |
| España | DGT — datos nacionales | https://www.dgt.es / datos.gob.es | `data/raw/es_dgt_nacional_2018_2024.xlsx` |

> 📋 **Notas sobre los archivos actuales en el repositorio:**
>
> - **Brasil**: actualmente el repo trabaja con archivos **PRF** (`Acidentes_DadosAbertos_*.csv`, `Vitimas_*`, `TipoVeiculo_*`, `Localidade_*`). Estos archivos deben **reemplazarse por el dataset unificado de RENAEST** antes de la entrega final. Ver `CLAUDE.md §9 Brecha 2`.
> - **España**: actualmente el repo trabaja con datos limitados a la Comunidad de Madrid. Deben **reemplazarse por los microdatos nacionales DGT** (52 provincias). Ver `CLAUDE.md §9 Brecha 3`.
> - **Uruguay**: archivo `uru_siniestros_unificado.csv` ya vigente. Solo falta agregar el año 2025.

### Paso 3 — Levantar las bases de datos

```powershell
# Desde la carpeta raíz del proyecto
docker compose up -d postgres mongodb

# Verificar que ambos servicios están sanos
docker compose ps
```

Esperar hasta que ambos servicios reporten `healthy`. Si no llegan a ese estado en 60 segundos, revisar logs:

```powershell
docker compose logs postgres
docker compose logs mongodb
```

### Paso 4 — Ejecutar el pipeline ETL (carga inicial completa)

Hay dos modos de ejecución, según el volumen de los datos:

#### Modo A — Pipeline integral (recomendado si los datasets entran en RAM)

```powershell
docker compose run --rm etl python main.py
```

Este modo ejecuta Extract → Transform → Load en una sola pasada. Funciona bien para Uruguay y España. Para Brasil con el volumen objetivo de 8,4 millones de registros puede causar OOM (Out of Memory).

#### Modo B — Pipeline país-por-país (recomendado para Brasil)

```powershell
docker compose run --rm etl python main_por_pais.py
```

Procesa cada país de forma independiente, libera memoria entre pasos (`gc.collect()`), y para Brasil utiliza el módulo `extract_brasil_chunks.py` que lee el CSV en chunks de 200.000 filas y carga directamente sin acumular el DataFrame completo en memoria.

#### Ver progreso en tiempo real

```powershell
# En otra terminal
type logs\etl.log
# o seguir el log en vivo
Get-Content logs\etl.log -Wait
```

Tiempo estimado de carga inicial completa:
- Uruguay (224 K registros): ~3–5 minutos
- Brasil (8,4 M registros): ~45–60 minutos
- España (670 K registros): ~5–8 minutos
- **Total: ~60–75 minutos** en una máquina con SSD y 16 GB de RAM.

### Paso 5 — Geocodificación de España (post-carga)

España no provee coordenadas directas en los microdatos; se derivan desde el centroide de la capital de cada provincia (`COD_PROVINCIA`).

```powershell
docker compose run --rm etl python geocodificar_espana.py
```

Tiempo estimado: 1–2 minutos. Actualiza ~670 K registros con coordenadas aproximadas.

### Paso 6 — Enriquecimiento climático (post-carga)

Consulta la API histórica de Open-Meteo para cada combinación única de `(lat, lon, fecha, hora)` y persiste los datos en `proyecto.condicion_climatica`.

```powershell
docker compose run --rm etl python enriquecer_clima.py
```

Tiempo estimado: dependiente del número de combinaciones únicas. Uruguay está limitado a 2.000 combinaciones más frecuentes (configurable en el script). Brasil y España procesan combinaciones completas.

> ⚠️ **Rate limiting**: Open-Meteo tiene cuota diaria. El script aplica `time.sleep(0.5)` entre llamadas. Si se interrumpe, simplemente re-ejecutar — el script salta automáticamente las combinaciones ya enriquecidas (`AND a.id_clima IS NULL`).

### Paso 7 — Carga incremental con CDC (uso continuo)

Una vez hecha la carga inicial, las actualizaciones siguientes deben usar el módulo de captura de cambios:

```powershell
docker compose run --rm etl python cdc.py
```

El CDC procesa únicamente registros con `fecha > ultima_fecha_procesada` (registrada en `proyecto.cdc_control`). Tiempo típico: segundos si no hay datos nuevos.

### Paso 8 — Levantar el Dashboard

```powershell
docker compose up -d dashboard
```

Abrir en el navegador: **http://localhost:8501**

El dashboard expone 10 visualizaciones alineadas con las preguntas analíticas Q1–Q10 del informe.

---

## Comandos útiles

```powershell
# Estado de todos los servicios
docker compose ps

# Logs en tiempo real (todos los servicios)
docker compose logs -f

# Logs de un servicio específico
docker compose logs -f etl
docker compose logs -f postgres
docker compose logs -f mongodb
docker compose logs -f dashboard

# Apagar todo (conserva los datos)
docker compose down

# Apagar todo y ELIMINAR datos (reset completo)
docker compose down -v

# Conectarse a PostgreSQL
docker exec -it siniestros_postgres psql -U siniestros_user -d siniestros_db

# Conectarse a MongoDB
docker exec -it siniestros_mongodb mongosh -u mongo_admin -p mongo_pass_2026

# Re-ejecutar carga limpia (TRUNCATE + reload)
docker compose run --rm etl python main_por_pais.py

# Ejecutar tests de calidad
docker compose run --rm etl python tests/test_calidad.py
docker compose run --rm etl python tests/test_idempotencia.py
docker compose run --rm etl python tests/test_cdc.py
```

---

## Verificación post-carga

Después de la carga inicial, validar los conteos en PostgreSQL:

```sql
-- Volumen total por país
SELECT u.pais, COUNT(*) AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais
ORDER BY total DESC;

-- Volúmenes esperados (estado objetivo):
-- Brasil   8.371.800
-- España     670.418
-- Uruguay    224.694
-- TOTAL    9.266.912
```

Y en MongoDB:

```javascript
// Conteo total
db.accidentes.countDocuments();

// Conteo por país
db.accidentes.aggregate([
  { $group: { _id: "$pais", total: { $sum: 1 } } },
  { $sort: { total: -1 } }
]);
```

---

## Sincronización Local ↔ Servidor UTEC

El proyecto está diseñado para un despliegue híbrido: entorno local del equipo + servidor institucional UTEC. El mismo `docker-compose.yml` aplica en ambos entornos, con la única diferencia de las rutas de red y los volúmenes persistentes.

### Backup desde local

```powershell
# PostgreSQL
docker exec siniestros_postgres pg_dump -U siniestros_user siniestros_db > backup_pg.sql

# MongoDB
docker exec siniestros_mongodb mongodump --uri="mongodb://mongo_admin:mongo_pass_2026@localhost:27017/" --out=/tmp/dump
docker cp siniestros_mongodb:/tmp/dump ./backup_mongo
```

### Restore en servidor

```bash
# PostgreSQL
docker exec -i siniestros_postgres psql -U siniestros_user -d siniestros_db < backup_pg.sql

# MongoDB
docker cp ./backup_mongo siniestros_mongodb:/tmp/dump
docker exec siniestros_mongodb mongorestore --uri="mongodb://mongo_admin:mongo_pass_2026@localhost:27017/" /tmp/dump
```

### Validar consistencia entre entornos

Ejecutar el mismo SQL de verificación en ambos entornos y comparar:

```sql
SELECT
    (SELECT COUNT(*) FROM proyecto.accidentes)         AS total_accidentes,
    (SELECT COUNT(*) FROM proyecto.ubicacion)          AS total_ubicaciones,
    (SELECT COUNT(*) FROM proyecto.condicion_climatica) AS total_climas,
    (SELECT COUNT(*) FROM proyecto.rechazados)         AS total_rechazados;
```

Si los conteos coinciden, ambos entornos están sincronizados. Si difieren, ejecutar `cdc.py` en el entorno desactualizado para que aplique solo los registros nuevos.

---

## Arquitectura del sistema

```
   Fuentes oficiales (datos abiertos)
        │
        ├── UNASEV (Uruguay) ── CSV
        ├── RENAEST (Brasil) ── CSV (chunked)
        ├── DGT (España) ────── XLSX por año
        └── Open-Meteo ──────── API REST JSON
        │
        ▼
   ┌───────────────────────────────────┐
   │   ETL Python (Docker)             │
   │   Extract → Transform → Load      │
   │   ├── Logging estructurado        │
   │   ├── Idempotente (UPSERT/TRUNCATE)│
   │   ├── CDC por fuente              │
   │   └── Tabla de rechazos           │
   └────────────┬──────────────────────┘
                │
        ┌───────┴───────┐
        ▼               ▼
   ┌──────────┐   ┌──────────────┐
   │PostgreSQL│   │ MongoDB      │
   │ DW 3FN   │   │ Landing Zone │
   │ snowflake│   │ + analítica  │
   │ ACID     │   │ GeoJSON Point│
   │ WAL repl.│   │ Replica Set  │
   └────┬─────┘   └──────┬───────┘
        │                │
        └────────┬───────┘
                 ▼
        ┌───────────────────┐
        │ Streamlit Dashboard│
        │  Q1–Q10            │
        │  localhost:8501    │
        └───────────────────┘
```

---

## Troubleshooting

### El contenedor de PostgreSQL no levanta
- Verificar que el puerto 5432 no esté ocupado: `netstat -ano | findstr 5432`
- Revisar logs: `docker compose logs postgres`
- Cambiar el puerto en `docker-compose.yml` si hay conflicto.

### Error de encoding al leer CSV español
- DGT usa Latin-1. El extractor prueba UTF-8 primero y cae a Latin-1 automáticamente.
- Si falla, forzar manualmente con `encoding='latin-1'` en `extract.py`.

### Brasil — OOM (Out of Memory) durante la carga
- No usar `main.py`; usar `main_por_pais.py` que aplica chunks de 200.000 filas.
- Si persiste, reducir `chunk_size` en `extract_brasil_chunks.py` a 100.000.

### Open-Meteo devuelve 429 (rate limit)
- El script ya aplica `time.sleep(0.5)` entre llamadas.
- Si persiste, aumentar el sleep a 1.0 segundos.
- O ejecutar el script en horarios de menor demanda.

### MongoDB no acepta documentos (validation failed)
- Revisar que `gravedad` esté en el dominio `{Fatal, Con víctimas, Sin víctimas}`.
- Revisar que `ubicacion.coordenadas` use el orden `[longitud, latitud]` (no al revés).
- Revisar que `fecha` sea de tipo `datetime` (no string).

### Tests fallan después de re-ejecutar el pipeline
- Verificar que se hizo `TRUNCATE ... RESTART IDENTITY CASCADE` antes de la nueva carga.
- Verificar que los IDs autoincrementales reinician desde 1 (lo hace `limpiar_tablas()`).

---

## Documentación adicional

- **`CLAUDE.md`**: Contexto técnico completo del proyecto, modelo de datos, decisiones de diseño, convenciones de código y brechas pendientes (uso por asistentes de IA).
- **`handoff.md`**: Estado del informe final del proyecto (fuente de verdad de las decisiones acumuladas).
- **`Proyecto_Siniestros_Viales_Actual29_05_V2.md`**: Informe oficial del proyecto.

---

## Estado actual del repositorio (mayo 2026)

Este `README` documenta el **estado objetivo** del proyecto. Las brechas pendientes entre el código actual y el estado objetivo están detalladas en `CLAUDE.md §9 BRECHAS PENDIENTES`. Las principales son:

| # | Brecha | Prioridad |
|---|--------|-----------|
| 1 | Eliminar entidad `persona` del modelo | 🔴 Crítica |
| 2 | Migrar Brasil de PRF a RENAEST | 🔴 Crítica |
| 3 | Migrar España de Madrid a DGT nacional | 🔴 Crítica |
| 4 | Homologar gravedad a 3 categorías | 🔴 Crítica |
| 5 | Promover `gravedad` al nivel raíz del documento MongoDB | 🟡 Importante |
| 6 | Aclarar limitación del enriquecimiento climático | 🟡 Importante |
| 7 | Diferenciar CDC por fuente | 🟡 Importante |
| 8 | Implementar sharding en MongoDB | 🟢 Futura |
| 9 | Tests automatizados sobre el modelo nuevo | 🟢 Futura |

---

*Proyecto LIDIA · Quinto Semestre 2026*
*Lucas Pimentel · Víctor Uría · Boris Furtado*
*Última actualización: 31 de mayo de 2026.*
