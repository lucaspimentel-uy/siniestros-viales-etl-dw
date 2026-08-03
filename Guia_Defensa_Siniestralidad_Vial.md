# Guía de defensa — Ecosistema de Datos de Siniestralidad Vial

**Proyecto:** Ecosistema de Datos Híbrido para la Integración y Análisis Comparativo de Siniestros Viales en Uruguay, Brasil y España
**Integrantes:** Juan Lucas Pimentel Barreto · Víctor Samuel Uría Padilla · Boris Samuel Furtado Brum
**Uso:** documento de refuerzo para la defensa (resumen del informe + deep-dives + preguntas probables del tribunal).

> Cómo usar esta guía: la **Parte 1** es el repaso completo del informe. La **Parte 2** profundiza en los tres temas que pidieron (CDC, tabla de rechazos, índices/optimizaciones). La **Parte 3** es un banco de preguntas duras con respuestas listas. La **Parte 4** lista las trampas internas del informe que conviene tener alineadas entre los tres. La **Parte 5** trae las citas APA canónicas por si el tribunal pregunta "¿de dónde sale ese concepto?".

---

## Parte 1 — Resumen detallado del informe

### 1.1 El problema (la frase que tienen que poder decir de memoria)

El problema **no es** analizar la siniestralidad vial: es un problema de ingeniería de datos previo y habilitante. **No existe una infraestructura que permita integrar, homologar y consultar de forma comparable** los registros de siniestralidad de Uruguay (UNASEV), Brasil (RENAEST) y España (DGT), enriquecidos con clima y contexto macro. Sin esa infraestructura, cualquier comparación internacional se rehace de forma artesanal y no reproducible.

Tres desafíos técnicos que estructuran el problema:

1. **Heterogeneidad multidimensional**: codificaciones distintas (UTF-8 en UY/BR, Latin-1 en ES), dos idiomas (ES/PT), granularidades y formatos de fecha incompatibles, más un flujo JSON vía API (Open-Meteo).
2. **Complejidad geoespacial y semántica**: UY y ES usan proyección UTM, Brasil grados decimales; y "gravedad" tiene tres vocabularios distintos (Tipo de resultado en UY, clasificación RENAEST en BR, `cod_lesividad` 1–77 en ES), con definiciones no equivalentes de "fallecido".
3. **Carencia de contexto ambiental**: los registros omiten clima; se subsana con enriquecimiento programático contra la API histórica de Open-Meteo por coordenada y timestamp.

Solución: **ecosistema híbrido SQL + NoSQL con pipeline ETL idempotente y CDC.**

### 1.2 Objetivos

- **General:** diseñar e implementar un ecosistema híbrido SQL + NoSQL que integre, normalice y enriquezca con variables meteorológicas los registros de UY/BR/ES, habilitando análisis comparativo sobre una base unificada, reproducible y trazable.
- **Específicos (6 hitos verificables):** (1) ETL automatizado/reproducible en Python con estandarización a WGS84, homologación por diccionarios y **tabla de rechazos**; (2) Landing Zone documental en MongoDB para el clima crudo; (3) Data Warehouse en PostgreSQL en 3FN/snowflake; (4) gobernanza y calidad (4 dimensiones DAMA) + pipeline idempotente con CDC; (5) dashboard interactivo con correspondencia pregunta→consulta→visualización; (6) responder Q1–Q10 sin lenguaje causal.

### 1.3 Alcance y limitaciones

- **Geográfico:** cobertura nacional completa de UY, BR, ES (urbano + interurbano).
- **Temporal:** ventana **2018–2025**; comparación estricta simultánea **2018–2024** (España no publica 2025).
- **Volumen:** **9.266.912** registros (UY 224.694 · BR 8.371.800 · ES 670.418). **Brasil ≈ 89–90 %** del total → todo comparativo se reporta **normalizado intra-país** (proporciones), nunca en absolutos agregados.
- **Limitaciones clave:** sub-reporte estructural (solo siniestros con parte oficial); asimetría de volumen; RENAEST 2018 subcontado (afecta el baseline de Q10); ~55 % de Brasil sin coordenadas; España sin lat/lon directas (geocodificación por centroide de provincia); CDC capta altas pero no correcciones retroactivas; **no inferencia causal** (solo correlaciones descriptivas).

### 1.4 Arquitectura y stack

`Fuentes (CSV/XLS + API Open-Meteo) → ETL Python (Pandas) → Persistencia (PostgreSQL DW 3FN + MongoDB Landing/analítica) → Análisis (SQL + pipelines NoSQL, Q1–Q10) → Dashboard Streamlit`

- **Paradigma ETL clásico** (transformar antes de cargar), no ELT — porque la homologación semántica conviene aplicarla antes de persistir y el volumen (~9,3 M) es procesable en memoria con Python/Pandas (Kleppmann, 2017).
- **Despliegue híbrido:** contenedorización Docker; puertos solo en loopback + red interna `siniestros_net`; solo el dashboard (8501) es público.

### 1.5 Modelo de datos (EER · 3FN · snowflake)

- **Notación Chen**, normalizado a **3FN** (sin dependencias transitivas), esquema **snowflake**.
- **1 tabla de hechos:** `accidentes` (PK `id_accidente` SERIAL; **`clave_natural` CHAR(32) NOT NULL UNIQUE** — MD5 determinístico por registro de origen, base del UPSERT idempotente; `fecha` NOT NULL + CHECK ≤ CURRENT_DATE; `hora`; `tipo_accidente`; `gravedad` CHECK IN {fatal, grave, leve, solo_danos}; `latitud`/`longitud` DECIMAL(9,6) **sin NOT NULL** porque ~55 % de Brasil no tiene coords; FKs: `id_ubicacion`, `id_vehiculo`, `id_clima`, `id_fuente`).
- **5 dimensiones:** `vehiculo` (N:1), `ubicacion` (país·región·municipio, N:1), `condicion_climatica` (derivada por ETL desde Open-Meteo, **1:1**), `fuente_dato` (trazabilidad de origen, N:1), `indicador_who` (consumo de alcohol per cápita OMS — **sin FK directa**, se vincula por **JOIN semántico** por país+año porque su granularidad es nacional/anual y la de hechos es por evento).
- **Por qué 1:1 en clima:** cada siniestro tiene su propia consulta climática por coordenada+timestamp, así que cada accidente referencia una condición climática única.

> ⚠️ Ojo con la diapositiva 8: `cdc_control` **no** es una dimensión y **no** tiene relación con `accidentes` (ver Parte 4).

### 1.6 Pipeline ETL

- **Extract:** CSV/XLS de UY/BR/ES + API Open-Meteo. Brasil se procesa en **42 chunks de 200.000** registros en streaming (no se materializa todo en memoria).
- **Transform:** fechas a ISO, horas, países; **reproyección UTM→WGS84** con `pyproj.Transformer` vectorizado sobre arrays NumPy (EPSG 32721 → EPSG 4326); homologación de gravedad y tipo por diccionarios documentados; limpieza (registros sin fecha se descartan; faltantes de vehículo → "Desconocido"); enriquecimiento climático.
- **Load:** PostgreSQL por **UPSERT** con `psycopg2.extras.execute_values` y `RETURNING` para capturar ids; MongoDB por **`replace_one(upsert=True)`**.
- **Idempotencia** (clave): re-ejecutar el pipeline sobre el mismo input produce el mismo estado final, sin duplicados. Implementada con **`INSERT … ON CONFLICT (clave_natural) DO UPDATE`** en PostgreSQL (habilitado por la constraint `uq_accidentes_clave UNIQUE (clave_natural)`) y **`replace_one(upsert=True)`** en MongoDB. **Clave natural:** MD5 hash determinístico — BR: `md5('2|' + num_acidente)`; UY: `md5('1|' + hash_fila_cruda)`; ES: `md5('3|' + hash_fila_cruda)`.

### 1.7 Calidad y testing (DAMA + suite automatizada)

- Marco **DAMA International (2017)**, 6 dimensiones evaluadas: completitud, unicidad, consistencia temporal, validez de dominios, integridad referencial, cobertura de volumen.
- **Suite ejecutada 2026-06-09:** `51 passed · 1 skipped · 0 failed` en 4 min 53 s sobre 9.266.912 registros. Módulos: `test_calidad.py`, `test_cdc.py`, `test_idempotencia.py`. Cada uno emite un **reporte JSON con marca temporal** (trazabilidad/auditoría).
- El único SKIP: unicidad de `id_accidente` en MongoDB (no se propaga la PK de PG; Mongo usa su propio `_id`). La unicidad por clave natural queda cubierta por el test de idempotencia.
- **Completitud total** en campos críticos (fecha, gravedad, tipo_accidente, país, región, tipo_vehiculo = 0 % NULL). Las coordenadas se excluyen del test de completitud por ser una limitación documentada de fuente.

### 1.8 Replicación, replica set y sharding

- **PostgreSQL — WAL streaming:** topología **Primary (5432) + Standby (5443)** en `hot_standby = on`. Parámetros: `wal_level=replica`, `max_wal_senders=3`, `hot_standby=on`. Rol `replicator` con `REPLICATION LOGIN`, `CONNECTION LIMIT 3`. **Failover manual documentado** (cambiar `PG_HOST` a standby y reiniciar). Verificación: `pg_stat_replication` (state='streaming') en el Primary; `pg_is_in_recovery()=TRUE` y escritura que falla con "read-only transaction" en el Standby.
- **MongoDB — Replica Set `siniestros-rs` (3 miembros):** Primary + Secondary + **Arbiter** (solo voto). **Por qué 3 y no 2:** con 2 nodos, ante caída del Primary el Secondary no alcanza mayoría y el sistema queda read-only; con 3 hay **quórum 2/3** → elección automática de Primary en **~10 s** sin intervención. Autenticación entre nodos por keyfile.
- **Sharding — diseñado y versionado, NO activado.** Decisión deliberada: el volumen actual no justifica la complejidad (~10 contenedores + 6 GB RAM extra). Shard key compuesta `{ "ubicacion.pais": 1, "_id": "hashed" }` — `pais` da data locality (las Q filtran por país), `_id: hashed` evita el *hot shard* de Brasil (≈88 %). Limitación: el índice 2dsphere puede coexistir pero no puede ser la shard key → Q9 haría scatter-gather si se activa.

### 1.9 Rendimiento y SLA

- **D1 — Carga completa:** **~87,5 min** para 9,27 M. Brasil domina el **90,7 %** del tiempo (8,37 M en streaming de chunks). UY: la transformación es el 27,2 % por la reproyección de coordenadas (optimizada con `pyproj` vectorizado: de ~29 min estimados por fila a 55 s).
- **D2 — CDC:** detección sin altas = **2,6 ms**; inserción de 1.000 sintéticos + control = **725,5 ms**.
- **D3 — Consultas Q1–Q10 (PostgreSQL, serial):** rango **6,5–32,5 s** (mediana). La más cara: Q10 (32,5 s, CTE doble). La más liviana: Q2 (6,5 s, LAG sobre subconsulta agregada). Q9 en MongoDB: 12,6–18,2 s.
- **D4 — Índices** y **OPT-1/OPT-2:** ver Parte 2.3.
- **SLA:** 4 definidos. Solo **SLA-3 (consultas p95 ≤ 30 s)** se incumplía en línea base por Q10 (p95 41,8 s); **OPT-1 lo bajó a 5,4 s → cumplimiento pleno**. Con paralelismo + hardware dedicado se proyecta mejora de **3–10×**.

### 1.10 Seguridad

- **Privilegio mínimo, 3 roles:** `dashboard_user` (solo SELECT, dashboard), `etl_user` (SELECT + INSERT; UPDATE **solo** en `cdc_control` → protege la inmutabilidad del histórico), `siniestros_user` (admin de la BD). `PUBLIC` revocado sobre el esquema `proyecto`.
- **Vista `v_accidentes_dashboard`** con coordenadas redondeadas (anti-reidentificación).
- **Credenciales externalizadas** en `.env` con `python-dotenv` (sin secretos en código; principio 12-factor — Wiggins, 2017). Se versiona `.env.example`, no los `.env` reales.

### 1.11 Resultados analíticos Q1–Q10 (lo esencial)

| Q | Hallazgo principal |
|---|---|
| **Q1** Evolución anual | Máximo consolidado en 2023 (1.315.480). El salto BR 2018→2019 (+37,7 %) es **artefacto de cobertura parcial de RENAEST 2018**, no variación real. |
| **Q2** Variación + gravedad | 2020 cae −11,9 % (COVID). Brasil tiene la mayor proporción de fatales pero descendente (3,20 %→1,87 %); ES/UY estables en 1,3–1,7 %. |
| **Q3** Franja horaria | Pico de **volumen** en horas de movilidad laboral (17 h en BR/UY, 14 h en ES por el almuerzo mediterráneo); pico de **% fatal** en la madrugada (0–5 h). |
| **Q4** Día de semana | Mayor volumen viernes (BR/UY) / lunes (ES); mayor letalidad el **domingo** (efecto fin de semana nocturno). |
| **Q5** Estacionalidad | Variación mensual leve (<2,2 pp). Máx. diciembre en BR/UY (verano austral), julio en ES. |
| **Q6** Top regiones fatales | UY: Montevideo+Canelones = 50,7 % del top-10. BR: Nordeste con **7,17 % de fatalidad** (cuádruple del Sudeste). ES: Barcelona/Madrid concentran volumen con la menor fatalidad. |
| **Q7** Tipología | Colisiones entre vehículos predominan (>60 % en UY/BR). **Limitación BR:** 31,1 % "Desconocido/sin clasificar". Vocabularios no homologados entre países (trabajo futuro). |
| **Q8** Clima vs siniestralidad | **Exploratorio, no confirmatorio.** Cobertura climática parcial y sesgada a zonas urbanas (BR 0,5 %, UY 7,0 %, ES 0 %). No muestra asociación positiva lluvia→fatalidad; se reporta con todas las salvedades. |
| **Q9** Geoespacial (MongoDB) | Servida con índice **2dsphere**; cobertura de coords 33 % por Brasil. Validada con `$geoWithin`/`$centerSphere` (Montevideo, orden [lon, lat] GeoJSON). |
| **Q10** COVID | ES la mayor disrupción 2020 (**−29,3 %**), UY −14,9 %. **Brasil +4,3 % NO es interpretable** (baseline 2018–2019 distorsionado por subconteo 2018); corregido con solo-2019 da **−10,0 %**, consistente con el resto. Caída transitoria + recuperación a 2022–2024. |

### 1.12 Conclusiones

Objetivo general **alcanzado**: 9.266.912 registros integrados, normalizados y enriquecidos sobre base unificada, reproducible y trazable; Q1–Q10 respondidas; robustez validada (51 pruebas); alta disponibilidad por replicación; SLA cumplidos; **paridad de entornos** (mismo código en local y servidor). Limitaciones reconocidas: CDC solo altas, cobertura geoespacial 33 %, respaldo manual, sharding no activado, medición single-node serial. Trabajo futuro: automatizar respaldo, activar sharding, habilitar paralelismo y reevaluar SLA. **El sistema describe correlaciones, no causalidad.**

---

## Parte 2 — Deep-dives (los tres temas que pidieron)

### 2.1 Funcionamiento del CDC (Change Data Capture)

**Definición:** capacidad de detectar y propagar **solo** los registros nuevos o modificados entre ejecuciones consecutivas, evitando recargar todo el dataset (Kleppmann, 2017).

**Estrategia elegida:** **high-water mark** (marca de agua alta) basada en **fecha de registro**, aplicada de forma homogénea a las tres fuentes.

**Tabla de control `proyecto.cdc_control`:**

| Campo | Tipo | Descripción |
|---|---|---|
| `id_cdc` | SERIAL PK | Identificador autoincremental |
| `tabla_destino` | VARCHAR(60) NOT NULL | Destino de la carga (ej. `accidentes_uy`) |
| `ultima_carga` | TIMESTAMP DEFAULT NOW() | Timestamp de la ejecución |
| `registros_nuevos` | INT | Altas detectadas |
| `registros_modificados` | INT | Modificaciones detectadas |
| `modo_carga` | VARCHAR(20) CHECK IN ('full','incremental') | Tipo de carga |
| `estado` | VARCHAR(20) CHECK IN ('ok','error','running') | Resultado |

**Flujo en 3 pasos:**
1. **High-water mark:** se deriva de `SELECT MAX(fecha) FROM proyecto.accidentes WHERE pais = X` — **no** de `cdc_control`. La tabla de control solo registra el log de auditoría (cuántos registros, si fue full/incremental, si fue ok).
2. **Filtra en memoria:** `df_nuevo = df[df['fecha'] > ultima_fecha]`.
3. **Carga solo las altas:** UPSERT a PostgreSQL y MongoDB; `actualizar_control()` inserta una nueva fila en `cdc_control`. Si `len(df_nuevo) == 0` → no hace nada y loguea "sin registros nuevos".

**Enriquecimiento climático:** diseñado como snapshot mensual; el registro en `cdc_control` es parte del diseño objetivo (aún no implementado en el script actual).

**Limitación conocida (decir antes de que la pregunten):** detecta **altas, no modificaciones retroactivas**, porque el campo `fecha` no cambia ante una corrección de un registro ya cargado. Es **aceptable** porque las tres fuentes publican eventos históricos que raramente se corrigen.

**CDC ≠ idempotencia (distinción que el tribunal puede pedir):**
- **CDC** decide *qué* registros procesar (los nuevos).
- **Idempotencia** garantiza que reprocesar *no duplica* (`INSERT … ON CONFLICT (clave_natural) DO UPDATE` en PG, `replace_one(upsert=True)` en Mongo).

**Validación (`test_cdc.py`), dos niveles:**
1. **Estado de control:** si `cdc_control` no está vacía → verifica ≥ 3 entradas `modo_carga='full' AND estado='ok'` (una por fuente) y el volumen exacto de cada carga full (`accidentes_uy=224.694`, `accidentes_br=8.371.800`, `accidentes_es=670.418`). Si está vacía, esos tests hacen SKIP (comportamiento local normal).
2. **Escenario altas+modificación con ROLLBACK** (no toca producción): insertar 5 sintéticos → detectar 5 → ROLLBACK → 0; UPDATE `gravedad leve→fatal` en 1 → verificar → ROLLBACK → 0; producción intacta (el total se captura dinámicamente al inicio, no está hardcodeado).

**Resultados de ejecución:** las 3 fuentes dieron **0 registros nuevos** porque la `ultima_fecha` = 2025-12-31 (máximo del dataset) → **comportamiento esperado**. La simulación de 3 altas dio **+3 SQL, +3 MongoDB**.

**Rendimiento (D2):** detección sin altas = **2,6 ms** (una corrida diaria es imperceptible); inserción de 1.000 + control = **725,5 ms**; el SELECT de detección post-insert = 0,7 ms gracias a `idx_accidentes_fecha`.

---

### 2.2 Tabla de rechazos del ETL (`proyecto.rechazados`)

**Propósito:** durante el ETL los registros inconsistentes se aíslan en `proyecto.rechazados` (columnas: `id SERIAL PK`, `motivo_rechazo VARCHAR(100)`, `fecha_procesamiento TIMESTAMP DEFAULT NOW()`, `datos_raw TEXT`) con **motivo del rechazo y el dato crudo original**. Garantiza que **ningún dato se descarte silenciosamente** (gobernanza/auditoría, DAMA International, 2017) y permite cuantificar el impacto de cada criterio de limpieza.

**Criterios de rechazo (ejemplos del informe):** coordenadas geográficas inválidas y formatos de fecha incorrectos. Además: **registros sin fecha se descartan** (la fecha es NOT NULL en la tabla de hechos).

**Casos que el EDA detectó como candidatos a rechazo/limpieza:**
- **3.078 registros de Brasil** con coordenadas imposibles (orden 10⁹–10¹⁰, ej. latitud −6.677.848.200) → marcados para descarte y registro en `etl_rechazos`.
- **209.770 registros de Brasil** (2,51 %) con `hora_acidente` codificada como HHMMSS > 235.959 (hora inválida) → el ETL los gestiona explícitamente.

**⚠️ EL PUNTO QUE TIENEN QUE TENER CLARÍSIMO (probable pregunta trampa):**
En el testing, la nota de la tabla `cdc_control` dice **`rechazados = 0 → 0,00 % del total`**. Es decir, el estado final de producción **no tiene registros en `proyecto.rechazados`**. Esto **parece contradecir** la afirmación del EDA de que se descartarían las coordenadas inválidas a la tabla de rechazos.

**La reconciliación (respuesta que tienen que dar todos igual):** la política de diseño fue **"carga sin coordenadas para análisis no espaciales; descarte exclusivo documentado en tabla de rechazos"**. O sea: los registros con coordenadas **ausentes o inválidas no se rechazan del dataset**, sino que se cargan con `latitud/longitud = NULL` para preservarlos en los análisis temporal y tipológico (solo quedan fuera de Q8/Q9). El rechazo "duro" a `etl_rechazos` se reserva para fallos que impiden cargar el registro (p. ej. sin fecha). Como tras la transformación ningún registro quedó sin poder cargarse, el conteo final es 0. **Antes de la defensa, los tres tienen que acordar exactamente esta narrativa y quién la responde**, porque un tribunal atento puede preguntar: *"¿Por qué tu tabla de rechazos está en 0 si en el EDA dijiste que había 3.078 coordenadas imposibles?"*

---

### 2.3 Índices y optimizaciones

#### Índices físicos implementados (Tabla 49)

| Motor | Índice | Atributo(s) | Tipo | Soporta |
|---|---|---|---|---|
| PostgreSQL | `idx_accidentes_fecha` | `accidentes.fecha` | B-tree | Q1, Q5, Q10 |
| PostgreSQL | `idx_accidentes_ubicacion` | `accidentes.id_ubicacion` | B-tree | Q6, Q9 |
| PostgreSQL | `idx_ubicacion_pais` | `ubicacion.pais` | B-tree | Q2, Q4, Q7 |
| MongoDB | `idx_2dsphere_coordenadas` | `ubicacion.coordenadas` | 2dsphere | Q9 |
| MongoDB | `idx_pais_fecha` | `pais, fecha` | Compuesto | Q1, Q5 |
| MongoDB | `idx_gravedad` | `gravedad` | Simple | Q2 |
| MongoDB | `idx_tipo_accidente` | `tipo_accidente` | Simple | Q7 |

#### Impacto medido de índices (D4, PostgreSQL)

| Consulta | Índice | Con índice | Sin índice | Factor |
|---|---|---|---|---|
| Q1 — filtro por fecha | `idx_accidentes_fecha` | 441,9 ms | 1.261,1 ms | **2,85×** |
| Q2b — group por gravedad | `idx_accidentes_gravedad` | 2.449,9 ms | 2.241,0 ms | **0,91×** (¡peor!) |
| Q6 — JOIN país | `idx_ubicacion_pais` | 7.364,9 ms | 13.364,3 ms | **1,81×** |

**Por qué el índice de gravedad da 0,91× (lo van a preguntar):** `gravedad` tiene **cardinalidad baja (4 valores)**; para un `GROUP BY` sobre 9,26 M filas, el planificador prefiere un **sequential scan + agregación en memoria (HashAggregate)**, y el index scan resulta marginalmente más lento. El índice **sí sirve** para consultas selectivas tipo `WHERE gravedad = 'fatal'` con `LIMIT`. (En MongoDB no se pudo medir el "sin índice" porque `hint({$natural:1})` no inhibió el índice de forma fiable en MongoDB 6.0 dentro del replica set — limitación del entorno.)

#### Optimizaciones aplicadas (4.3.3) — ambas versionadas en `sql/init.sql` con `CREATE INDEX IF NOT EXISTS`

**OPT-1 — Q10 (la consulta más cara): reformulación sargable + índice parcial covering.** Dos cambios:
1. Se reemplazó `EXTRACT(YEAR FROM fecha)` (**no sargable** → impide usar índice como condición de acceso) por **comparaciones de rango** (`fecha >= '2018-01-01' AND fecha < '2020-01-01'`, etc.). Resultado idéntico (15 filas).
2. Se creó el **índice parcial covering** `idx_accidentes_fecha_covid` sobre `(fecha, id_ubicacion)`, **restringido** a la ventana `[2018-01-01, 2025-01-01)` e **incluyendo `id_ubicacion` como columna covering** → habilita **Index Only Scan** sin tocar el heap de 9,3 M filas.

Efecto: se eliminó el **ordenamiento externo a disco de ~130 MB**; el plan pasó de `GroupAggregate + Sort` a disco a `HashAggregate` en memoria. `EXPLAIN ANALYZE` cayó de **17.097 ms → 6.642 ms**; mediana **19.611 ms → 5.227 ms = 3,75×** (factor conservador, misma sesión; frente a la línea base de 32.510 ms sería 6,2×, pero reportan el 3,75×).

**OPT-2 — índice compuesto `idx_accidentes_gravedad_fuente`** (`gravedad` como columna líder, luego `id_fuente`; la correspondencia `id_fuente↔país` es 1:1: 1=UNASEV/UY, 2=RENAEST/BR, 3=DGT/ES):
- Con **predicado selectivo** (`gravedad='fatal'`, ~189.174 ≈ 2 %): **Index Only Scan** → distribución de fatales por país **1.424 ms → 29 ms = 48,9×**.
- **Sin predicado selectivo** (distribución total por gravedad×país): solo recorrido completo del índice → **3.075 ms → 2.245 ms = 1,37×**. Se conserva la evidencia aunque la mejora sea modesta.

**Metodología de medición (4.3.2):** `bench_optimizacion.py`; wall-clock con `time.perf_counter()`; **5 corridas por consulta descartando la primera** (caché fría); mediana + p95 sobre las 4 restantes; ejecución **serial** (`max_parallel_workers_per_gather = 0` por el límite de 64 MB de `/dev/shm` en Docker Desktop); ambos lados antes/después en la **misma sesión** tras `VACUUM ANALYZE`; el estado "sin índice" se logró con parámetros de sesión **reversibles** (`enable_indexscan/bitmapscan/indexonlyscan = off`), **sin `DROP INDEX`** en producción.

---

## Parte 3 — Banco de preguntas probables del tribunal (con respuesta)

**Conceptos de base de datos**
- *¿Qué es un predicado sargable?* → "Search ARGument ABLE": un predicado que puede usar un índice como condición de acceso. `EXTRACT(YEAR FROM fecha)=2020` **no** es sargable (función sobre la columna); `fecha >= '2020-01-01' AND fecha < '2021-01-01'` **sí**.
- *¿Qué es un índice covering / Index Only Scan?* → el índice contiene todas las columnas que la consulta necesita, así el motor responde **sin acceder a la tabla (heap)**.
- *¿Qué es un índice parcial?* → índice construido solo sobre un subconjunto de filas definido por un `WHERE` (aquí, la ventana COVID). Más chico y más rápido para esa porción.
- *¿Por qué 3FN y snowflake y no estrella?* → 3FN elimina dependencias transitivas (ej. país→región); el snowflake normaliza las dimensiones en sub-tablas. Se eligió por integridad y porque el volumen es manejable; la estrella prioriza velocidad de lectura desnormalizando (Kimball & Ross, 2013).
- *¿Por qué persistencia políglota y no solo PostgreSQL?* → cada motor resuelve lo que el otro no: PG es **1,85× más rápido** en agregación temporal (Q1); Mongo es **4,7× más rápido** en geoespacial (Q9) gracias al 2dsphere. No es redundancia.

**CDC e ingeniería del pipeline**
- *¿Cómo detectarías modificaciones, no solo altas?* → necesitaría CDC basado en log (logical decoding/WAL en PostgreSQL, change streams en MongoDB, p. ej. Debezium) o una columna de **hash/versión** por registro. El actual es high-water mark por timestamp, que solo capta inserts.
- *¿Qué garantiza la idempotencia?* → `INSERT … ON CONFLICT (clave_natural) DO UPDATE` (PG) y `replace_one(upsert=True)` (Mongo): N ejecuciones sobre el mismo input → mismo estado, sin duplicados. La clave es el campo `clave_natural CHAR(32)` (MD5 determinístico por registro), que tiene una constraint `UNIQUE` en PG e índice único en Mongo. Validado en `test_idempotencia.py` (doble carga de 6 sintéticos → 6, no 12).
- *¿Por qué ETL y no ELT?* → la homologación semántica conviene aplicarla antes de persistir y el volumen es procesable en memoria (Kleppmann, 2017).

**Alta disponibilidad**
- *¿Por qué 3 nodos en Mongo y 2 en PostgreSQL?* → Mongo necesita **quórum (2/3)** para elección automática de Primary; el Arbiter aporta el voto sin almacenar datos. PostgreSQL usa failover **manual** documentado, así que con Primary+Standby alcanza.
- *¿Diseñaron sharding y no lo activaron?* → sí, decisión deliberada: el volumen actual opera performante sobre el replica set; activar un clúster sharded sumaría ~10 contenedores y 6 GB de RAM sin beneficio. Está versionado en `sharding-commands.js`, listo para activación diferida.

**Datos y resultados**
- *El +4,3 % de Brasil en 2020, ¿no contradice el efecto COVID?* → no es interpretable: el baseline 2018–2019 está distorsionado por el subconteo de RENAEST 2018. Corregido con solo-2019 da **−10,0 %**, consistente con ES y UY.
- *¿Por qué Q8 no concluye nada sobre lluvia?* → cobertura climática parcial (0–7 %) y sesgada a zonas urbanas; se reporta como **exploratorio**, sin control de confusores (velocidad, tipo de vía, densidad).

---

## Parte 4 — Inconsistencias internas a alinear antes de la defensa

Estas son cosas que un tribunal detallista podría cruzar entre secciones. **No** son errores graves, pero conviene tener la respuesta lista y dada por los tres por igual:

1. **`etl_rechazos = 0` vs "3.078 coordenadas imposibles" del EDA** → ver la reconciliación en 2.2 (coords inválidas → NULL, no rechazo duro). **Acordar quién y cómo lo explica.**
2. **Total de registros:** el informe usa **9.266.912** como cifra canónica, pero la sección de sharding menciona **9.494.987** y la metodología de optimización **9.266.565**. Si preguntan, la cifra oficial es **9.266.912** (estado de producción 2026-06-09); las otras son una cifra desactualizada/typo y el conteo puntual al momento del bench (diferencia <0,004 %). Conviene revisar y, si hay tiempo, corregir el 9.49 M en el informe.
3. **Cobertura geoespacial:** Tabla 44 dice **3.054.673** con coords; Tabla 74 dice **3.055.673** (diferencia de 1.000). Tener presente que la cifra redonda es **~3,05 M / 33 %**.
4. **Brasil: distribución de gravedad sin "grave"** → RENAEST no distingue heridos graves de leves; todos los heridos van a `leve`. Decirlo proactivamente al hablar de Q2.

---

## Parte 5 — Citas APA 7 canónicas del informe

Para cuando documenten o cuando el tribunal pregunte por la fuente de un concepto:

- CDC, idempotencia, ETL, sistemas de datos intensivos → **Kleppmann, M. (2017).** *Designing data-intensive applications: The big ideas behind reliable, scalable, and maintainable systems.* O'Reilly Media.
- Calidad y gobernanza del dato (6 dimensiones), ética → **DAMA International. (2017).** *DAMA-DMBOK: Data management body of knowledge* (2.ª ed.). Technics Publications.
- Modelado dimensional, Data Warehouse, snowflake/estrella, inmutabilidad del histórico → **Kimball, R., & Ross, M. (2013).** *The data warehouse toolkit: The definitive guide to dimensional modeling* (3.ª ed.). John Wiley & Sons.
- NoSQL y persistencia políglota → **Sadalage, P. J., & Fowler, M. (2012).** *NoSQL distilled: A brief guide to the emerging world of polyglot persistence.* Pearson Education.
- Data Warehouse (clásico) → **Inmon, W. H. (2005).** *Building the data warehouse* (4.ª ed.). John Wiley & Sons.
- Normalización, cardinalidades, DBMS → **Ramakrishnan, R., & Gehrke, J. (2003).** *Database management systems* (3.ª ed.). McGraw-Hill.
- Índices, replicación, planner → **PostgreSQL Global Development Group. (2024).** *PostgreSQL 16 documentation.*
- Replica set, sharding, 2dsphere → **MongoDB, Inc. (2024).** *MongoDB manual.*
- Configuración en el entorno (12-factor) → **Wiggins, A. (2017).** *The twelve-factor app.*
- Contexto de siniestralidad vial → **World Health Organization. (2023).** *Global status report on road safety 2023.*
- API meteorológica → **Open-Meteo. (2024).** *Historical weather API documentation.*

*Formato APA 7 recordatorio rápido:* cita en texto = (Apellido, año); paráfrasis preferida sobre cita textual; cita textual con número de página cuando aplica (Apellido, año, p. XX); en la lista, sangría francesa y orden alfabético.
