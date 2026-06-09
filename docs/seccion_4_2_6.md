# 4.2.6 Evaluación de Rendimiento del Ecosistema

## Metodología

La evaluación de rendimiento se realizó sobre la misma máquina anfitriona (*single-node* con Docker Desktop en Windows 11), sin cargas paralelas significativas, para garantizar la comparabilidad de los resultados. Se distinguen cuatro dimensiones de análisis: tiempo de carga completa del pipeline (D1), *overhead* de la carga incremental CDC (D2), latencia de las consultas analíticas Q1–Q10 (D3), e impacto del uso de índices sobre el tiempo de respuesta (D4).

Todos los tiempos son tiempos de *wall-clock* medidos con `time.perf_counter()` de Python, que provee resolución de nanosegundos en plataformas modernas (Van Rossum & Drake, 2023). Para D3 se ejecutaron cinco corridas por consulta, descartando la primera (caché fría), y se reportan mediana y percentil 95 sobre las cuatro corridas restantes. Para D4 el estado de los índices se alteró únicamente a nivel de sesión PostgreSQL (`SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off`) y mediante `hint({$natural: 1})` en MongoDB, sin modificar ni eliminar objetos de catálogo en producción (PostgreSQL Global Development Group, 2024; MongoDB, Inc., 2024).

La reproducibilidad está garantizada por `random.seed(42)` en la generación de registros sintéticos de D2. El script `tests/test_rendimiento.py` puede re-ejecutarse sobre el mismo *dataset* obteniendo resultados comparables. Las mediciones de D3 y D4 se realizaron con `max_parallel_workers_per_gather = 0` a nivel de sesión, dado que el entorno Docker Desktop en Windows limita el segmento de memoria compartida (`/dev/shm`) a 64 MB, insuficiente para alojar *workers* paralelos de PostgreSQL sobre la tabla de 9,26 M filas; los tiempos reportados corresponden por lo tanto a ejecución serial.

---

## D1 — Tiempo de carga completa del pipeline

La carga completa se mide desde el inicio de la etapa de extracción hasta la confirmación de la inserción en MongoDB, ejecutando `main_por_pais.py` con `ETL_MAX_ROWS = 0` (sin límite) sobre el *dataset* completo de 9 266 912 registros.

**Tabla 4.2.6-1. Tiempos medidos por país — carga completa 2026-06-09**

| País | Registros | Extracción (s) | Transformación (s) | Carga SQL (s) | Carga MongoDB (s) | Total (s) |
|---|---|---|---|---|---|---|
| Uruguay | 224 694 | 1,6 | 55,3 | 95,4 | 50,9 | **203,2** |
| Brasil | 8 371 800 | — | — | — | — | **4 764,6** ¹ |
| España | 670 418 | 12,2 | 6,8 | 178,8 | 84,8 | **282,6** |
| **Total** | **9 266 912** | | | | | **~5 250 s (~87,5 min)** |

¹ Brasil se procesa en 42 *chunks* de 200 000 registros (`extract_brasil_chunks.py`); la extracción, transformación y carga se ejecutan en streaming sin materializar el *dataset* completo en memoria.

**Análisis por etapa:** En Uruguay, la transformación concentra el 27,2 % del tiempo total (55,3 s de 203,2 s), dominada principalmente por la reproyección de coordenadas UTM→WGS84 mediante `pyproj.Transformer` (EPSG 32721 → EPSG 4326) vectorizada sobre arrays NumPy — una optimización respecto de la implementación anterior que instanciaba el *transformer* por fila. La carga SQL (95,4 s) utiliza `psycopg2.extras.execute_values` con `page_size = len(lote)` para garantizar que `RETURNING` capture todos los identificadores generados en un único `INSERT` múltiple. Brasil domina el tiempo total (90,7 %) por su volumen de 8,37 M registros, con un *throughput* efectivo de ~1 756 registros/s en la carga SQL. España es la etapa más rápida gracias a la ausencia de reproyección y al menor volumen relativo.

---

## D2 — *Overhead* del CDC incremental

El CDC (*Change Data Capture*) se mide en dos escenarios: detección sin registros nuevos (coste de la consulta de control) y carga de 1 000 registros sintéticos seguida de `ROLLBACK` para no modificar el estado de producción. Medición ejecutada el 2026-06-09 con el *dataset* completo de 9,26 M registros activo.

**Tabla 4.2.6-2. Tiempos del ciclo CDC incremental**

| Escenario | Operación | Registros | Tiempo (ms) | Obs. |
|---|---|---|---|---|
| A — sin nuevos | `SELECT` detección (`fecha > última_carga`) | 0 | **2,6** | Solo *overhead* de consulta |
| B — 1 000 nuevos | `INSERT` sintéticos sobre `proyecto.accidentes` | 1 000 | **724,7** | *Throughput*: ~1 381 filas/s |
| B — 1 000 nuevos | `SELECT` post-insert (filtro `fecha >`) | — | **0,7** | Filtro sobre índice `idx_accidentes_fecha` |
| B — total | `INSERT` + `SELECT` + `ROLLBACK` | 1 000 | **725,5** | Estado de producción sin cambios |

El escenario A confirma que el coste de "no hacer nada" en una ejecución CDC sin cambios es despreciable (2,6 ms), lo que hace viable una programación horaria o sub-horaria sin impacto en el sistema. El escenario B muestra que la inserción incremental de 1 000 registros tarda menos de 1 segundo (724,7 ms), con el *SELECT* de detección adicional sumando apenas 0,7 ms gracias al índice `idx_accidentes_fecha`.

---

## D3 — Latencia de las consultas analíticas Q1–Q10

Cada consulta fue ejecutada cinco veces sobre el *dataset* completo (9 266 912 registros en PostgreSQL; 9 266 912 documentos en MongoDB). La primera corrida precalienta el plan de ejecución y se descarta; los estadísticos se calculan sobre las cuatro corridas restantes. Ejecución serial (`max_parallel_workers_per_gather = 0`).

**Tabla 4.2.6-3. Tiempos de respuesta Q1–Q10 (PostgreSQL) — mediana y p95**

| Consulta | Descripción | Mediana (ms) | p95 (ms) | Estado |
|---|---|---|---|---|
| Q1 — `evolucion_anual` | COUNT por año y país, 2018–2025 | **26 686,9** | 28 005,0 | ok |
| Q2 — `variacion_interanual` | LAG *window function* sobre totales anuales | **6 542,1** | 7 408,2 | ok |
| Q2b — `gravedad_pais_anio` | Distribución de gravedad por país | **14 662,6** | 14 870,5 | ok |
| Q3 — `franja_horaria` | % fatal por hora del día y país | **15 489,6** | 17 719,8 | ok |
| Q4 — `dia_semana` | % siniestros y fatales por día de semana | **21 077,7** | 21 449,3 | ok |
| Q5 — `estacionalidad` | COUNT por mes y país | **16 047,8** | 16 866,2 | ok |
| Q6 — `top_regiones` | TOP regiones con `OVER()` *window* | **15 361,4** | 15 540,6 | ok |
| Q7 — `tipos_accidente` | GROUP BY tipo y país | **15 225,2** | 16 736,7 | ok |
| Q8 — `clima_lluvia` | JOIN `condicion_climatica`, lluvia vs. no lluvia | **12 914,4** | 13 140,4 | ok |
| Q10 — `covid_disrupcion` | CTE doble con *baseline* 2018–2019 | **32 510,3** | 41 787,0 | ok |

**Tabla 4.2.6-4. Tiempos de respuesta Q9 (MongoDB) — agregación nativa**

| Pipeline | Descripción | Mediana (ms) | p95 (ms) |
|---|---|---|---|
| `Q9_mongo_count_pais` | `$group` por país | **12 579,2** | 12 793,5 |
| `Q9_mongo_gravedad_pais` | `$match` + `$group` gravedad×país | **17 167,7** | 17 651,4 |
| `Q9_mongo_tipo_accidente` | `$match` + `$group` tipo×país, `$limit 100` | **18 218,4** | 18 545,8 |

Las latencias medidas corresponden a ejecución serial sin paralelismo sobre la tabla de hechos completa. Las consultas con `JOIN` con `proyecto.ubicacion` (Q1, Q3, Q4, Q5, Q6, Q8) muestran tiempos en el rango 12–27 s. La consulta Q10 es la más costosa (32,5 s mediana) por su CTE doble con dos agregaciones completas sobre la tabla de hechos filtradas por año. La consulta Q2 es la más liviana (6,5 s) por operar sobre una subconsulta ya agregada. En entorno de producción con paralelismo habilitado y hardware dedicado, se esperan tiempos entre 3× y 10× menores.

---

## D4 — Impacto del uso de índices

Para cuantificar el beneficio de los índices definidos en `sql/init.sql`, se comparó el tiempo de ejecución con comportamiento normal (*index scan*) versus ejecución forzada a *sequential scan* (`SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off`). En MongoDB se usó `hint({$natural: 1})` para el *pipeline* sin índice.

**Tabla 4.2.6-5. Impacto de índices en PostgreSQL (3 consultas representativas)**

| Consulta | Índice relevante | Con índice (ms) | Sin índice (ms) | Factor de degradación |
|---|---|---|---|---|
| Q1 — filtro por fecha | `idx_accidentes_fecha` | **441,9** | 1 261,1 | **2,85×** |
| Q2b — group por gravedad | `idx_accidentes_gravedad` | **2 449,9** | 2 241,0 | **0,91×** ² |
| Q6 — JOIN país en ubicación | `idx_ubicacion_pais` | **7 364,9** | 13 364,3 | **1,81×** |

² El índice sobre `gravedad` no aporta mejora mensurable para un `GROUP BY` de cardinalidad baja (4 valores distintos) sobre 9,26 M filas: el planificador prefiere un *sequential scan* con agregación en memoria, haciendo que el *index scan* sea marginalmente más lento. El índice sí beneficia consultas de tipo `WHERE gravedad = 'fatal'` con `LIMIT`.

**Tabla 4.2.6-6. Impacto de índices en MongoDB**

| Pipeline | Índice relevante | Con índice (ms) | Sin índice (ms) | Factor |
|---|---|---|---|---|
| `$group` por gravedad | `{gravedad: 1}` | **16 098,6** | N/D ³ | N/D |
| `$group` por país | `{pais: 1, fecha: 1}` | **14 405,0** | N/D ³ | N/D |

³ El `hint({$natural: 1})` aplicado sobre *pipelines* de agregación con `$group` no inhibió el uso del índice de forma consistente en MongoDB 6.0 dentro del entorno de *replica set* del contenedor; los tiempos "sin índice" no pudieron determinarse de forma fiable. Se documenta como limitación del entorno de medición.

---

## Síntesis

La evaluación de rendimiento permite extraer cuatro conclusiones operativas:

1. **Carga completa:** el tiempo total medido fue de **~87,5 minutos** para 9 266 912 registros, dominado en un 90,7 % por Brasil (8,37 M registros en *streaming* de *chunks*). La etapa de transformación de Uruguay fue optimizada mediante `pyproj.Transformer.transform()` vectorizado sobre arrays NumPy, reduciendo la reproyección UTM→WGS84 de ~29 min estimados por fila a 55 s efectivos. La carga SQL utiliza `execute_values` con `page_size = len(lote)` para capturar correctamente los `id` generados por `RETURNING` en un único `INSERT` múltiple.

2. **CDC incremental:** el *overhead* de detección de cambios sin registros nuevos es de **2,6 ms**, confirmando que una ejecución CDC horaria o diaria no impacta perceptiblemente en el sistema. La inserción incremental de 1 000 registros tarda **725,5 ms** incluyendo el `SELECT` de control post-inserción.

3. **Consultas analíticas:** con el *dataset* completo de 9,26 M registros y ejecución serial, las consultas Q1–Q10 responden en el rango **6,5–32,5 s** (mediana). Q10 (*COVID baseline* con CTE doble) es la más costosa; Q2 (*LAG window* sobre subconsulta agregada) es la más liviana. En un entorno con paralelismo habilitado y hardware dedicado, se proyectan tiempos entre 3–10× menores. Los *pipelines* de MongoDB Q9 se ubican en el rango 12,6–18,2 s.

4. **Índices:** el índice `idx_accidentes_fecha` reduce el tiempo del filtro por rango de fechas **2,85×** (441,9 ms vs. 1 261,1 ms); el índice `idx_ubicacion_pais` acelera el `JOIN` por país **1,81×** (7 364,9 ms vs. 13 364,3 ms). El índice sobre `gravedad` no mejora consultas de tipo `GROUP BY` sobre valores de cardinalidad baja, pero es útil para filtros de igualdad (`WHERE gravedad = 'fatal'`). Para el volumen de producción se recomienda evaluar índices parciales sobre `fecha` filtrados por año (para Q10) y el índice compuesto `(gravedad, id_fuente)` (para distribuciones por país).

---

## Referencias

- DAMA International. (2017). *DAMA-DMBOK: Data Management Body of Knowledge* (2.ª ed.). Technics Publications.
- Kleppmann, M. (2017). *Designing Data-Intensive Applications*. O'Reilly Media.
- MongoDB, Inc. (2024). *Aggregation pipeline optimization*. MongoDB Documentation. https://www.mongodb.com/docs/manual/core/aggregation-pipeline-optimization/
- PostgreSQL Global Development Group. (2024). *Runtime statistics: Query planning*. PostgreSQL 15 Documentation. https://www.postgresql.org/docs/15/runtime-config-query.html
- Van Rossum, G., & Drake, F. L. (2023). *Python 3 reference manual: time.perf_counter*. Python Software Foundation. https://docs.python.org/3/library/time.html#time.perf_counter
