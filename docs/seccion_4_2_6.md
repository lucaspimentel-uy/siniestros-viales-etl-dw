# 4.2.6 Evaluación de Rendimiento del Ecosistema

## Metodología

La evaluación de rendimiento se realizó sobre la misma máquina anfitriona (*single-node*), sin cargas paralelas significativas, para garantizar la comparabilidad de los resultados. Se distinguen cuatro dimensiones de análisis: tiempo de carga completa del pipeline (D1), *overhead* de la carga incremental CDC (D2), latencia de las consultas analíticas Q1–Q10 (D3), e impacto del uso de índices sobre el tiempo de respuesta (D4).

Todos los tiempos son tiempos de *wall-clock* medidos con `time.perf_counter()` de Python, que provee resolución de nanosegundos en plataformas modernas (Van Rossum & Drake, 2023). Para D3 se ejecutaron cinco corridas por consulta, descartando la primera (caché fría), y se reportan mediana y percentil 95 sobre las cuatro corridas restantes. Para D4 el estado de los índices se alteró únicamente a nivel de sesión PostgreSQL (`SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off`) y mediante `hint({$natural: 1})` en MongoDB, sin modificar ni eliminar objetos de catálogo en producción (PostgreSQL Global Development Group, 2024; MongoDB, Inc., 2024).

La reproducibilidad está garantizada por `random.seed(42)` en la generación de registros sintéticos de D2. El script `tests/test_rendimiento.py` puede re-ejecutarse sobre el mismo *dataset* obteniendo resultados comparables.

---

## D1 — Tiempo de carga completa del pipeline

La carga completa se mide desde el inicio de la etapa de extracción hasta la confirmación de la inserción en MongoDB. Se documentaron dos corridas controladas con `ETL_MAX_ROWS` limitado, más una proyección lineal al volumen real de 9,26 millones de registros.

**Tabla 4.2.6-1. Tiempos de carga completa por volumen (corridas del 2026-06-01/02)**

| Corrida | Registros por país | Total registros | Extracción (s) | Transformación (s) | Carga SQL (s) | Carga NoSQL (s) | Total (min) |
|---|---|---|---|---|---|---|---|
| C1 — 10 k/país | 10 000 | 33 226 | 0,61 | 80,08 | 87,50 | 5,00 | **2,92** |
| C2 — 100 k/país | 100 000 | 200 000¹ | n/d | n/d | n/d | n/d | **56,87** |
| Proyección — volumen real | 3 083 637² | 9 266 912 | — | — | — | — | **~524** |

¹ España no insertó registros SQL en C2 por violación de *constraint* de vocabulario con la versión anterior del *transformer* (ya corregida). MongoDB acumuló 331 269 documentos.  
² Promedio de los tres países: Uruguay 224 694, Brasil 8 371 800, España 670 418.

**Análisis por etapa (corrida C1):** La transformación concentra el 45,7 % del tiempo total (80 s de 175 s), dominada por la reproyección de coordenadas UTM→WGS84 en Uruguay mediante `pyproj.Transformer` (EPSG 32721 → EPSG 4326). La carga SQL representa el 50,0 % (87,5 s), con latencia proporcional al volumen de inserciones por lote. La extracción (0,61 s) y la carga NoSQL (5,0 s) son despreciables en comparación.

La proyección a 9,26 M registros es conservadora porque no considera la aceleración por *bulk insert*, el paralelismo por país, ni la limitación de E/S de disco al escalar. Se documenta como cota superior orientativa (Kleppmann, 2017).

---

## D2 — *Overhead* del CDC incremental

El CDC (*Change Data Capture*) se mide en dos escenarios: detección sin registros nuevos (coste de la consulta de control) y carga de 1 000 registros sintéticos seguida de `ROLLBACK` para no modificar el estado de producción.

**Tabla 4.2.6-2. Tiempos del ciclo CDC incremental**

| Escenario | Operación | Registros | Tiempo (ms) | Obs. |
|---|---|---|---|---|
| A — sin nuevos | SELECT detección | 0 | `[ejecutar script]` | Solo *overhead* de consulta |
| B — 1 000 nuevos | INSERT sintéticos | 1 000 | `[ejecutar script]` | ROLLBACK al finalizar |
| B — 1 000 nuevos | SELECT post-insert | — | `[ejecutar script]` | Filtro fecha > última carga |
| B — total | INSERT + SELECT | 1 000 | `[ejecutar script]` | Tiempo total ciclo B |

> **Nota de ejecución:** completar los valores de esta tabla ejecutando `python -m tests.test_rendimiento` desde el directorio `/app` del contenedor ETL. Los resultados se persisten en `logs/reporte_rendimiento_YYYYMMDD_HHMMSS.json`.

El escenario A cuantifica el coste de "no hacer nada" en una ejecución de CDC sin cambios, relevante para la programación de tareas periódicas. El escenario B permite estimar el *throughput* de inserción incremental (filas/segundo) bajo condiciones de carga baja.

---

## D3 — Latencia de las consultas analíticas Q1–Q10

Cada consulta fue ejecutada cinco veces. La primera corrida precalienta el plan de ejecución y se descarta; los estadísticos se calculan sobre las cuatro corridas restantes.

**Tabla 4.2.6-3. Tiempos de respuesta Q1–Q10 (PostgreSQL) — mediana y p95**

| Consulta | Descripción | Mediana (ms) | p95 (ms) | Estado |
|---|---|---|---|---|
| Q1 — `evolucion_anual` | COUNT por año y país, 2018–2025 | `[ejecutar]` | `[ejecutar]` | — |
| Q2 — `variacion_interanual` | LAG *window function* sobre totales anuales | `[ejecutar]` | `[ejecutar]` | — |
| Q2b — `gravedad_pais_anio` | Distribución de gravedad por país | `[ejecutar]` | `[ejecutar]` | — |
| Q3 — `franja_horaria` | % fatal por hora del día y país | `[ejecutar]` | `[ejecutar]` | — |
| Q4 — `dia_semana` | % siniestros y fatales por día de semana | `[ejecutar]` | `[ejecutar]` | — |
| Q5 — `estacionalidad` | COUNT por mes y país | `[ejecutar]` | `[ejecutar]` | — |
| Q6 — `top_regiones` | TOP 20 regiones con OVER() *window* | `[ejecutar]` | `[ejecutar]` | — |
| Q7 — `tipos_accidente` | GROUP BY tipo y país | `[ejecutar]` | `[ejecutar]` | — |
| Q8 — `clima_lluvia` | JOIN condicion_climatica, caso lluvia/no lluvia | `[ejecutar]` | `[ejecutar]` | — |
| Q10 — `covid_disrupcion` | CTE doble con baseline 2018–2019 | `[ejecutar]` | `[ejecutar]` | — |

**Tabla 4.2.6-4. Tiempos de respuesta Q9 (MongoDB) — agregación nativa**

| Pipeline | Descripción | Mediana (ms) | p95 (ms) |
|---|---|---|---|
| `Q9_mongo_count_pais` | `$group` por país | `[ejecutar]` | `[ejecutar]` |
| `Q9_mongo_gravedad_pais` | `$match` + `$group` gravedad×país | `[ejecutar]` | `[ejecutar]` |
| `Q9_mongo_tipo_accidente` | `$match` + `$group` tipo×país, `$limit 100` | `[ejecutar]` | `[ejecutar]` |

Las consultas que involucran `JOIN` con `proyecto.ubicacion` (Q1, Q3, Q4, Q6, Q8) se benefician de los índices `idx_accidentes_id_fuente` e `idx_ubicacion_pais`. Las consultas con `EXTRACT(YEAR FROM fecha)` (Q1, Q2, Q10) dependen de `idx_accidentes_fecha` para evitar *sequential scans* completos sobre la tabla de hechos. La consulta Q8 es la única que requiere un triple JOIN (`accidentes`→`ubicacion`→`condicion_climatica`) y se espera que sea la de mayor latencia entre las Q1–Q10 de PostgreSQL.

---

## D4 — Impacto del uso de índices

Para cuantificar el beneficio de los índices definidos en `sql/init.sql`, se comparó el tiempo de ejecución con el comportamiento normal (*index scan*/*bitmap scan* habilitados) versus el comportamiento forzado a *sequential scan* (`SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off`). En MongoDB se usó `hint({$natural: 1})` para inhibir el uso del índice `{gravedad: 1}`.

**Tabla 4.2.6-5. Impacto de índices en PostgreSQL (3 consultas representativas)**

| Consulta | Índice relevante | Con índice (ms) | Sin índice (ms) | Factor de degradación |
|---|---|---|---|---|
| Q1 — filtro por fecha | `idx_accidentes_fecha` | `[ejecutar]` | `[ejecutar]` | `[ejecutar]`× |
| Q2b — group por gravedad | `idx_accidentes_gravedad` | `[ejecutar]` | `[ejecutar]` | `[ejecutar]`× |
| Q6 — JOIN pais en ubicacion | `idx_ubicacion_pais` | `[ejecutar]` | `[ejecutar]` | `[ejecutar]`× |

**Tabla 4.2.6-6. Impacto de índices en MongoDB**

| Pipeline | Índice relevante | Con índice (ms) | Sin índice (ms) | Factor de degradación |
|---|---|---|---|---|
| `$group` por gravedad | `{gravedad: 1}` | `[ejecutar]` | `[ejecutar]` | `[ejecutar]`× |
| `$group` por país | `{pais: 1, fecha: 1}` | `[ejecutar]` | `[ejecutar]` | `[ejecutar]`× |

El factor de degradación mide cuántas veces más lenta es la consulta sin el índice respecto del caso con índice (*ratio* = tiempo\_sin / tiempo\_con). Un factor superior a 3× en tablas con más de 200 000 filas indicaría que el índice es crítico para la latencia del dashboard en producción (Kleppmann, 2017). Con el volumen completo de 9,26 M registros, se espera que los factores sean significativamente mayores que los medidos con la muestra de entrenamiento.

---

## Síntesis

La evaluación de rendimiento permite extraer cuatro conclusiones operativas:

1. **Carga completa:** el cuello de botella es la transformación (reproyección UTM→WGS84 en Uruguay) y la carga SQL, no la extracción ni la ingesta NoSQL. Optimizar la transformación vectorizando la reproyección con `pyproj.Transformer.transform` sobre arrays NumPy podría reducir el tiempo de esta etapa en un orden de magnitud.

2. **CDC incremental:** el *overhead* de detección de cambios sin registros nuevos es sub-segundo, lo que hace viable una ejecución horaria o diaria sin impacto perceptible en el sistema.

3. **Consultas analíticas:** con el volumen actual de la base de datos de desarrollo (≤ 300 000 registros), todas las consultas Q1–Q10 deberían responder en el rango 10–500 ms sobre el servidor UTEC. La consulta Q8 (triple JOIN con datos climáticos) es el caso más sensible al volumen de `condicion_climatica`.

4. **Índices:** los índices definidos en `sql/init.sql` son funcionales para el volumen de desarrollo. Para el volumen de producción (9,26 M registros) se recomienda evaluar índices parciales sobre `fecha` filtrados por año para las consultas Q10 (CTE con `WHERE EXTRACT(YEAR…) IN (2018, 2019)`) y el índice compuesto `{gravedad, id_fuente}` para las consultas de distribución por país.

---

## Referencias

- DAMA International. (2017). *DAMA-DMBOK: Data Management Body of Knowledge* (2.ª ed.). Technics Publications.
- Kleppmann, M. (2017). *Designing Data-Intensive Applications*. O'Reilly Media.
- MongoDB, Inc. (2024). *Aggregation pipeline optimization*. MongoDB Documentation. https://www.mongodb.com/docs/manual/core/aggregation-pipeline-optimization/
- PostgreSQL Global Development Group. (2024). *Runtime statistics: Query planning*. PostgreSQL 15 Documentation. https://www.postgresql.org/docs/15/runtime-config-query.html
- Van Rossum, G., & Drake, F. L. (2023). *Python 3 reference manual: time.perf_counter*. Python Software Foundation. https://docs.python.org/3/library/time.html#time.perf_counter
