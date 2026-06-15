# Optimización de rendimiento y evidencia de SLA — §4.2.6 (EF)

**Proyecto LIDIA · Grupo 04 · UTEC ITR Norte 2026**
Fecha de medición: **2026-06-15** · Entorno: **local** (mismo entorno del baseline §4.2.6)

> Documento listo para pegar al informe. Toda la evidencia cuantitativa proviene del
> harness reproducible `tests/bench_optimizacion.py`, que reutiliza la metodología del
> baseline (`tests/test_rendimiento.py`). Reporte JSON crudo:
> `logs/reporte_optimizacion_20260615_183826.json`.

---

## 1. Metodología (idéntica al baseline, para comparabilidad)

- Wall-clock con `time.perf_counter()`.
- **5 corridas por consulta; se descarta la primera** (caché fría); **mediana + p95** sobre las 4 restantes.
- **Ejecución serial**: `max_parallel_workers_per_gather = 0` (el `/dev/shm` de 64 MB de Docker
  Desktop fuerza ejecución serial; el baseline usó el mismo parámetro).
- `random.seed(42)`. Usuario de medición `dashboard_user` (sólo lectura), igual que el baseline D3.
- **No se ejecuta `DROP INDEX`.** El "antes" del índice compuesto se obtiene con GUCs de sesión
  reversibles (`enable_indexscan/bitmapscan/indexonlyscan = off`); el "antes" de Q10 es su
  formulación original con `EXTRACT` (no sargable). Cada par antes/después se mide en la **misma
  sesión** ⇒ el factor de mejora es internamente válido con independencia del entorno absoluto.
- Tabla: `proyecto.accidentes` = **9.266.565** filas (baseline documentó 9.266.912; Δ ≈ 0,004 %, sin
  efecto sobre los planes). Se ejecutó `VACUUM ANALYZE` antes de medir **ambos** lados de cada par
  (estado de tabla constante; sólo cambia el índice/formulación).

---

## 2. Optimizaciones aplicadas

Ambos índices quedan versionados en `sql/init.sql` (sección "ÍNDICES para rendimiento analítico")
con `CREATE INDEX IF NOT EXISTS` ⇒ un *rebuild* limpio los incluye.

| ID | Optimización | DDL |
|----|--------------|-----|
| **OPT-1** | Índice **parcial covering** orientado a Q10 (COVID) + reformulación sargable de Q10 | `CREATE INDEX idx_accidentes_fecha_covid ON proyecto.accidentes(fecha, id_ubicacion) WHERE fecha >= DATE '2018-01-01' AND fecha < DATE '2025-01-01';` |
| **OPT-2** | Índice **compuesto** para distribución de gravedad por país/fuente (Q2/Q6) | `CREATE INDEX idx_accidentes_gravedad_fuente ON proyecto.accidentes(gravedad, id_fuente);` *(preexistente desde EC3, commit `d50b1dc`)* |

---

## 3. Tabla ANTES / DESPUÉS por consulta optimizada

| Consulta (optimización) | Antes — mediana (p95) | Después — mediana (p95) | **Factor** | Resultados idénticos |
|---|---:|---:|:---:|:---:|
| **Q10 COVID** — OPT-1 *(EXTRACT → rangos sargables + índice parcial)* | 19.611 ms (22.957 ms) | **5.227 ms** (5.440 ms) | **3,75×** | ✅ 15 filas |
| **Distribución FATAL por país** — OPT-2 *(seq scan → Index Only Scan compuesto)* | 1.424 ms (1.626 ms) | **29 ms** (37 ms) | **48,9×** | ✅ |
| **Distribución total gravedad×país** — OPT-2 *(caso no selectivo)* | 3.075 ms (3.377 ms) | **2.245 ms** (2.495 ms) | **1,37×** | ✅ |

**Referencia longitudinal de Q10:** el baseline documentado de §4.2.6 (2026-06-09) midió Q10 en
**32.510 ms**. Contra ese valor, la versión optimizada (5.227 ms) representa **6,2×** de mejora. Se
reporta el **3,75×** como factor controlado (antes/después en la misma sesión, ya con `VACUUM`),
que es el más conservador y metodológicamente estricto.

---

## 4. Evidencia por optimización (qué se modificó, por qué, qué número lo respalda)

### OPT-1 — Índice parcial covering + reformulación de Q10

**Qué se modificó.**
1. Nuevo índice `idx_accidentes_fecha_covid (fecha, id_ubicacion)` **parcial** (sólo la ventana de
   análisis `[2018-01-01, 2025-01-01)`) y **covering** (incluye `id_ubicacion`).
2. Reformulación de Q10: `EXTRACT(YEAR FROM fecha) IN (2018,2019)` → `fecha >= '2018-01-01' AND
   fecha < '2020-01-01'`; `EXTRACT(YEAR FROM fecha) BETWEEN 2020 AND 2024` → `fecha >= '2020-01-01'
   AND fecha < '2025-01-01'`. **Equivalencia exacta verificada en runtime** (15 filas idénticas).

**Por qué.** `EXTRACT(YEAR FROM fecha)` **no es sargable**: el planner no puede usar un índice
B-tree de `fecha` como condición de acceso y debe **filtrar tras escanear**. Con rangos de fecha el
predicado pasa a ser `Index Cond` (seek), y el índice covering permite un **Index Only Scan** (sin
ir al heap de 9,3 M filas). Además, al bajar el costo del escaneo el planner cambia de
`GroupAggregate` con **sort externo a disco** a un **HashAggregate** en memoria.

**Qué número lo respalda — planes (`EXPLAIN ANALYZE`, serial):**

| | ANTES (EXTRACT) | DESPUÉS (rangos + parcial) |
|---|---|---|
| Acceso a `accidentes` | `Index Only Scan ... idx_accidentes_fecha_ubicacion` con **Filter** `EXTRACT(year...)` (lee todo) | `Index Only Scan ... idx_accidentes_fecha_covid` con **Index Cond** `fecha >= / <` (seek) |
| Agregación | `GroupAggregate` + **Sort externo a disco: 129.712 kB** | `HashAggregate` en memoria (409 kB) |
| Heap Fetches | 0 (covering antiguo) | **0** (covering nuevo) |
| Execution Time | 17.097 ms | **6.642 ms** |

> El sort de **~130 MB a disco** desaparece: es la causa raíz del costo de Q10 (la CTE doble la
> hacía la consulta más cara del set, §4.2.6).

### OPT-2 — Índice compuesto `(gravedad, id_fuente)`

**Qué se modificó.** Se evalúa el índice compuesto ya existente sobre dos patrones de consulta.
`id_fuente` ↔ país es 1:1 (1=UNASEV/UY · 2=RENAEST/BR · 3=DGT/ES) ⇒ "por id_fuente" = "por país".

**Por qué.** El compuesto `(gravedad, id_fuente)` tiene a `gravedad` como columna líder. Cuando hay
un **predicado selectivo** sobre `gravedad` (p. ej. `'fatal'` = 189.174 filas, ~2 % del total), el
índice hace un **seek** y, como `id_fuente` está en el índice, resuelve el agregado con un **Index
Only Scan** (Heap Fetches 0), sin tocar la tabla.

**Qué número lo respalda.**
- **Distribución de fatalidades por país** (Q6/Q2): `1.424 ms → 29 ms` = **48,9×**. Plan después:
  `GroupAggregate → Index Only Scan idx_accidentes_gravedad_fuente, Index Cond gravedad='fatal',
  Heap Fetches 0` (38 ms en EXPLAIN).
- **Distribución total** (sin predicado selectivo): `3.075 ms → 2.245 ms` = **1,37×**. Aquí el índice
  sólo habilita un Index Only Scan sobre **toda** la tabla (lee 9,27 M tuplas), por lo que la mejora
  es modesta; el gran beneficio del compuesto aparece **sólo con filtro selectivo**. *(Evidencia
  conservada aunque la mejora sea pequeña, según la consigna.)*

---

## 5. SQL vs NoSQL — consultas representativas

Medición head-to-head con la misma metodología (serial, 5 corridas, mediana + p95).

| Consulta | PostgreSQL — mediana (p95) | MongoDB — mediana (p95) | Más rápido |
|---|---:|---:|:---:|
| **Q1 temporal** — siniestros por país y año (2018–2025) | **11.095 ms** (11.229 ms) · 23 grupos | 20.493 ms (23.540 ms) · 19 grupos | **PostgreSQL (1,85×)** |
| **Q9 geoespacial** — siniestros a ≤5 km de Montevideo | 1.934 ms (2.031 ms) · n=32.927 · *bbox, sin índice espacial* | **412 ms** (542 ms) · n=29.299 · *2dsphere* | **MongoDB (4,7×)** |

**Lectura.**
- En **agregación temporal** PostgreSQL gana: el motor relacional resuelve `GROUP BY año, país` con
  Hash Join + HashAggregate muy eficientes; MongoDB recorre la colección (`$year` + `$group`) sin
  poder apoyarse en un índice para el agrupamiento.
- En **geoespacial** MongoDB gana de forma decisiva: el índice **2dsphere** sobre
  `ubicacion.coordenadas` resuelve `$geoNear` esférico en ~0,4 s, mientras PostgreSQL (sin PostGIS
  ni índice espacial) hace un **Seq Scan** con bounding-box. Esto justifica la decisión de diseño de
  **servir Q9 desde la capa NoSQL** (CLAUDE §3.5, §4 Q9).
- *Comparabilidad:* los conteos difieren (caja vs círculo; colecciones de distinto tamaño: PG 9,27 M
  vs Mongo 8,78 M). Se comparan **tiempos** de la consulta idiomática de cada motor, no el N.

---

## 6. Tabla comparativa consolidada de rendimiento

| Dimensión | Métrica | Valor | Fuente |
|---|---|---:|---|
| **Carga completa** | Pipeline full, 9.266.912 reg | ~87,5 min | Baseline §4.2.6 (D1) |
| **Incremental (CDC)** | Overhead detección, 0 nuevos | 2,6 ms | Baseline §4.2.6 (D2) |
| **Incremental (CDC)** | INSERT + filtro, 1.000 reg | 725,5 ms | Baseline §4.2.6 (D2) |
| **Consulta analítica** | Q10 COVID — **antes** | 19.611 ms / *32.510 ms baseline* | bench 2026-06-15 |
| **Consulta analítica** | Q10 COVID — **después (OPT-1)** | **5.227 ms** | bench 2026-06-15 |
| **Impacto índice** | Distribución fatal/país (OPT-2) | 1.424 ms → **29 ms** (48,9×) | bench 2026-06-15 |
| **Impacto índice** | Distribución total gravedad×país (OPT-2) | 3.075 ms → 2.245 ms (1,37×) | bench 2026-06-15 |
| **SQL vs NoSQL** | Q1 temporal | PG 11.095 ms · Mongo 20.493 ms | bench 2026-06-15 |
| **SQL vs NoSQL** | Q9 geoespacial | PG 1.934 ms · **Mongo 412 ms** | bench 2026-06-15 |

> Mediciones Q1–Q9 analíticas restantes (no afectadas por estas optimizaciones) en el baseline
> §4.2.6: Q1 26,7 s · Q2 6,5 s · Q3 15,5 s · Q4 21,1 s · Q5 16,0 s · Q6 15,4 s · Q7 15,2 s · Q8 12,9 s ·
> Q9 Mongo 12,6–18,2 s. La optimización **no altera datos**, sólo planes/tiempos: las 10 consultas
> devuelven los mismos resultados cuantitativos (Q10 antes/después verificado idéntico, 15 filas).

---

## 7. Confirmación de paridad de esquema (un solo sistema)

Es **un solo sistema**: el cambio de esquema se aplica en local **y** en el servidor; la medición
before/after se hace en local por comparabilidad.

| Entorno | Estado | Verificación |
|---|---|---|
| **Local — Primary** (`siniestros_postgres`) | ✅ Ambos índices presentes | `\d proyecto.accidentes` |
| **Local — Standby** (`siniestros_postgres_standby`, WAL) | ✅ Propagados automáticamente por replicación | `pg_is_in_recovery()=t` + `pg_indexes` |
| **DDL versionado** (`sql/init.sql`) | ✅ `idx_accidentes_fecha_covid` + `idx_accidentes_gravedad_fuente` | un *rebuild* limpio los incluye |
| **Servidor UTEC** (`10.200.245.40:15435 / grp04db`) | ⏳ Aplicar in situ (ver runbook §8) | `\d proyecto.accidentes` tras aplicar |

> En la topología de **streaming replication**, el índice se crea **sólo en el primary** y la réplica
> lo recibe vía WAL — no se ejecuta DDL en el standby (es de sólo lectura). Verificado en local.

---

## 8. Runbook — aplicar OPT-1 en el servidor (paridad in situ)

El compuesto `idx_accidentes_gravedad_fuente` ya forma parte del esquema desplegado (EC3). El único
índice **nuevo** a aplicar in situ es el parcial de OPT-1. No se recrean bases; modificación in situ.

```sql
-- Conectarse como owner del esquema proyecto (grp04) a grp04db:
--   psql -h 10.200.245.40 -p 15435 -U grp04 -d grp04db
CREATE INDEX IF NOT EXISTS idx_accidentes_fecha_covid
    ON proyecto.accidentes(fecha, id_ubicacion)
    WHERE fecha >= DATE '2018-01-01' AND fecha < DATE '2025-01-01';

-- Refrescar estadísticas para que el planner adopte el índice:
VACUUM (ANALYZE) proyecto.accidentes;   -- fuera de transacción
```

**Verificación post-aplicación:**
```sql
\d proyecto.accidentes        -- deben figurar idx_accidentes_fecha_covid y idx_accidentes_gravedad_fuente
-- Confirmar adopción del plan (Index Only Scan sobre el índice parcial):
EXPLAIN (ANALYZE, BUFFERS) WITH base AS (
   SELECT u.pais, COUNT(*)::numeric/2 AS pb FROM proyecto.accidentes a
   JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
   WHERE a.fecha >= DATE '2018-01-01' AND a.fecha < DATE '2020-01-01' GROUP BY u.pais)
   SELECT count(*) FROM base;
```
> El dashboard sigue respondiendo igual: las optimizaciones no cambian datos ni semántica. Si la
> base del servidor es Primary de un par con réplica, el índice se propaga por WAL al standby.

---

## 9. Reproducir la evidencia

```bash
# Entorno local arriba (PG + Mongo dockerizados). Desde la raíz del repo:
python tests/bench_optimizacion.py
# Genera logs/reporte_optimizacion_<ts>.json e imprime las tablas antes/después.
```
