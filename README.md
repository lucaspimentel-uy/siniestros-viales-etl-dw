# Ecosistema de Datos Híbrido — Siniestros Viales UY/BR/ES

**UTEC ITR Norte · Licenciatura en Ingeniería de Datos e IA · 2026**
**Integrantes:** Lucas Pimentel · Víctor Uría · Boris Furtado

---

## Descripción

Pipeline ETL + Data Warehouse híbrido que integra, normaliza y enriquece
9.266.912 registros de siniestralidad vial de **Uruguay (UNASEV), Brasil (RENAEST)
y España (DGT)** para el período 2018–2025 (intersección comparable 2018–2024).
Los datos se sirven a través de un dashboard analítico Streamlit que responde a
diez preguntas predefinidas (Q1–Q10), con enriquecimiento climático vía Open-Meteo
e indicadores macro de la OMS.

---

## Arquitectura

```
   Fuentes oficiales (datos abiertos)
        │
        ├── UNASEV (Uruguay) ── CSV
        ├── RENAEST (Brasil) ── CSV (chunked)
        ├── DGT (España) ────── XLSX por año
        ├── Open-Meteo ──────── API REST JSON
        └── WHO GHO ─────────── CSV masivo
        │
        ▼
   ┌───────────────────────────────────────┐
   │   ETL Python (Docker)                 │
   │   Extract → Transform → Load          │
   │   ├── Logging estructurado [prefijo]  │
   │   ├── Idempotente (UPSERT / TRUNCATE) │
   │   ├── CDC high-water-mark por fuente  │
   │   └── Tabla de rechazos              │
   └──────────────┬────────────────────────┘
                  │
          ┌───────┴───────┐
          ▼               ▼
     ┌──────────┐   ┌──────────────┐
     │PostgreSQL│   │   MongoDB    │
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

**PostgreSQL 15** — Data Warehouse relacional en esquema `proyecto`, modelo snowflake
3FN, 6 entidades (accidentes, ubicacion, vehiculo, condicion_climatica, fuente_dato,
indicador_who), replicación WAL streaming Primary → Standby.

**MongoDB 6.0** — Doble rol: landing zone para respuestas JSON de Open-Meteo + colección
`accidentes` enriquecida con documentos anidados y coordenadas GeoJSON (índice 2dsphere).
Replica Set 1 Primary + 2 Secondaries (uno en Atlas Free Tier).

**CDC** diferenciado por fuente: UNASEV y RENAEST por fecha+hora; DGT por hash MD5 de fila;
Open-Meteo snapshot mensual. Estado en `proyecto.cdc_control`.

---

## Estructura del repositorio

| Carpeta / Archivo | Contenido |
|---|---|
| `etl/` | Pipeline ETL: `main.py`, `main_por_pais.py`, subdirs `extract/`, `transform/`, `load/`, `enrich/`, `geocode/`, `cdc/`, `cargar_indicador_who.py` |
| `sql/` | DDL PostgreSQL (`init.sql`, `ddl_indicador_who.sql`), roles, queries analíticas |
| `dashboard/` | Streamlit app `app.py` (Q1–Q10, Plotly) |
| `tests/` | `test_calidad.py`, `test_idempotencia.py`, `test_cdc.py`, `test_rendimiento.py` |
| `docs/` | Documentación técnica: resultados Q1–Q10, secciones del informe, WHO, replicación |
| `data/raw/` | Datasets crudos: `uru_siniestros_unificado.csv`, `Acidentes_DadosAbertos_*.csv`, `espana_unificado.csv`, `EE6F72A_ALL_LATEST_WHO.csv` |
| `config/` | `postgresql.conf`, `pg_hba.conf`, configuración MongoDB |
| `mongo/` | Schema validador e índices (`init_mongo.js`, `02_usuarios.js`) |
| `scripts/` | `backup.sh`, `restore.sh` |
| `evidencia/` | Capturas de pantalla para el informe (replicación, failover, backup) |
| `docker-compose.yml` | Orquestador de los 4 servicios Docker |
| `.env.example` | Plantilla de variables de entorno |
| `CLAUDE.md` | Contexto técnico para asistentes de IA (modelo de datos, decisiones, convenciones) |
| `handoff.md` | Estado del informe final (fuente de verdad de las decisiones acumuladas) |

---

## Requisitos

- **Docker Desktop** ≥ 4.x corriendo (`docker --version`, `docker compose version`)
- **Espacio en disco**: 15 GB libres mínimo (BD PostgreSQL crece hasta ~12 GB con 9.3 M registros)
- **RAM**: 8 GB mínimo, 16 GB recomendado (Brasil se carga en chunks de 200 K filas)
- **Python 3.10+** solo si se ejecutan scripts fuera del contenedor Docker

### Variables de entorno

```bash
cp .env.example .env
# Editar .env con las credenciales del equipo
```

El archivo `.env` no se sube al repositorio (está en `.gitignore`).

---

## Cómo ejecutar

### Levantar la infraestructura

```bash
# Bases de datos
docker compose up -d postgres mongodb

# Esperar healthy (~30 s) y luego inicializar replica set MongoDB
docker compose up -d mongo-setup

# Standby PostgreSQL (opcional, para replicación WAL)
docker compose up -d postgres_standby
```

### Pipeline ETL completo

```bash
# Recomendado — procesa cada país independientemente, usa chunks para Brasil
docker compose run --rm etl python main_por_pais.py

# Alternativa — todo en una pasada (puede causar OOM con Brasil a 8.4 M registros)
docker compose run --rm etl python main.py
```

Tiempo estimado: Uruguay ~5 min · España ~8 min · Brasil ~60 min · **Total ~75 min**.

### Enriquecimiento climático (Open-Meteo)

```bash
docker compose run --rm etl python enriquecer_clima.py
```

Re-ejecutable: salta automáticamente los registros ya enriquecidos. Aplica sleep de
0.5 s entre llamadas para respetar el rate limit de la API.

### Enriquecimiento WHO

```bash
docker compose run --rm etl python cargar_indicador_who.py
```

Carga el indicador `SA_0000001688` (*Alcohol consumption, age 15+*) para UY/BR/ES,
años 2000–2022. Upsert idempotente. Logging con prefijo `[WHO]`.

### Geocodificación de España

```bash
docker compose run --rm etl python geocodificar_espana.py
```

Deriva coordenadas desde `COD_PROVINCIA` (centroide de capital de provincia).

### Tests

```bash
# Suite completa (calidad, idempotencia, CDC, rendimiento)
docker compose run --rm etl python -m pytest tests/ -v

# O directamente con pytest local (requiere credenciales en .env):
pytest tests/ -v
```

Resultado esperado en producción: **51 passed, 1 skipped, 0 failed**.

### Dashboard

```bash
docker compose up -d dashboard
```

Abrir: **http://localhost:8501**

---

## Comandos útiles

```bash
# Estado de servicios
docker compose ps

# Logs en tiempo real
docker compose logs -f etl
docker compose logs -f postgres

# Conectar a PostgreSQL
docker exec -it siniestros_postgres psql -U siniestros_user -d siniestros_db

# Conectar a MongoDB
docker exec -it siniestros_mongodb mongosh -u mongo_admin -p mongo_pass_2026

# Apagar (conserva datos)
docker compose down

# Reset total (borra volúmenes)
docker compose down -v

# Backup PostgreSQL
docker exec siniestros_postgres pg_dump -U siniestros_user siniestros_db > backup_pg.sql

# Backup MongoDB
docker exec siniestros_mongodb mongodump \
  --uri="mongodb://mongo_admin:mongo_pass_2026@localhost:27017/" --out=/tmp/dump
docker cp siniestros_mongodb:/tmp/dump ./backup_mongo
```

---

## Verificación post-carga

```sql
-- Volumen por país (valores esperados en producción)
SELECT u.pais, COUNT(*) AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais ORDER BY total DESC;
-- Brasil   8.371.800
-- España     670.418
-- Uruguay    224.694
-- TOTAL    9.266.912

-- Indicador WHO cargado
SELECT pais, COUNT(*) AS anios, MIN(anio), MAX(anio)
FROM proyecto.indicador_who GROUP BY pais ORDER BY pais;
```

```javascript
// MongoDB — conteo por país
db.accidentes.aggregate([
  { $group: { _id: "$pais", total: { $sum: 1 } } },
  { $sort: { total: -1 } }
]);
```

---

## Estado del dataset (producción 2026-06-09)

| Fuente | País | Registros | Período |
|---|---|---|---|
| UNASEV | Uruguay | 224.694 | 2018–2025 |
| RENAEST | Brasil | 8.371.800 | 2018–2025 |
| DGT | España | 670.418 | 2018–2024 |
| **Total** | | **9.266.912** | |
| Open-Meteo | UY + BR | 59.338 combinaciones enriquecidas | — |
| WHO GHO (`SA_0000001688`) | UY + BR + ES | 15 pares país-año | 2018–2022 |

---

## Troubleshooting

**PostgreSQL no levanta** → `netstat -ano | findstr 5432` para verificar puerto libre.

**OOM durante carga de Brasil** → usar `main_por_pais.py`; si persiste, reducir
`chunk_size` en `etl/extract/extract_brasil_chunks.py` a 100.000.

**Open-Meteo 429 (rate limit)** → aumentar el sleep a 1.0 s en `enriquecer_clima.py`.

**MongoDB validation failed** → verificar que `gravedad ∈ {fatal, grave, leve, solo_danos}`,
que `ubicacion.coordenadas` use orden `[longitud, latitud]` y que `fecha` sea `datetime`.

**Tests fallan tras re-carga** → verificar que `limpiar_tablas()` hizo
`TRUNCATE ... RESTART IDENTITY CASCADE` antes de la nueva carga.

---

## Uso de herramientas de IA

Este proyecto se desarrolló con asistencia de Claude (Anthropic) como apoyo en la
implementación técnica (depuración del ETL, generación de consultas SQL y pipelines
MongoDB, instrumentación de tests de rendimiento, pulido del dashboard) y en la
redacción del informe final. Todas las decisiones de diseño, la validación de
resultados y la interpretación analítica fueron realizadas y verificadas por los
integrantes del equipo. La herramienta se cita en las referencias del informe
(Anthropic, 2026) conforme a las normas APA 7.

---

*Proyecto LIDIA · Quinto Semestre 2026 · Lucas Pimentel · Víctor Uría · Boris Furtado*
*Última actualización: 11 de junio de 2026.*
