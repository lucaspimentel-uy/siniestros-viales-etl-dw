# HANDOFF — Estado del proyecto y plan de trabajo

**Proyecto:** Ecosistema de Datos Siniestros Viales · LIDIA UTEC ITR Norte
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Última actualización:** 31 de mayo de 2026

> Este documento es la fuente de verdad del **estado de progreso técnico** del proyecto. Lo lee Claude Code (y cualquier asistente de IA) para entender qué se hizo, qué falta, qué está bloqueado y por dónde retomar. Complementa a `CLAUDE.md` (contexto técnico del estado objetivo) y a `README.md` (guía operativa de levantamiento).
>
> **Si vas a programar en el repo, leer en este orden:**
> 1. `CLAUDE.md` — qué es y cómo debe quedar el sistema (estado objetivo)
> 2. `handoff.md` — qué se hizo, qué falta, qué está bloqueado (este archivo)
> 3. `README.md` — cómo correr lo que ya existe

---

## 1. Resumen ejecutivo en 30 segundos

- Estamos construyendo un **DW híbrido SQL + NoSQL** que integra siniestros viales de Uruguay, Brasil y España (2018–2025) con enriquecimiento climático Open-Meteo, dashboard analítico y respuesta a 10 preguntas predefinidas.
- **El informe (.docx) está al 80 % refactorizado** (bloques 1–5 aprobados, faltan 6–13).
- **El código del repo está al ~60 % del estado objetivo**: pipeline ETL funcional, idempotencia y CDC implementados, pero con 9 brechas técnicas pendientes (ver `CLAUDE.md §9`).
- **3 brechas críticas que bloquean cualquier afirmación cuantitativa nueva en el informe**: migrar Brasil PRF → RENAEST, migrar España Madrid → DGT nacional, eliminar entidad `persona`. Hasta resolverlas, cualquier número del EDA que pongamos en el informe será provisorio.

---

## 2. Decisiones acumuladas (NO NEGOCIABLES)

Estas decisiones están consolidadas y no se cambian sin contradicción explícita del equipo. Las repito acá para que Claude Code las tenga a la vista; el detalle completo está en `CLAUDE.md §3`.

### 2.1 Fuentes vigentes
| País | Fuente correcta | Fuente vieja a descartar |
|------|-----------------|--------------------------|
| Uruguay | **UNASEV** | — |
| Brasil | **RENAEST / SENATRAN** | ❌ PRF |
| España | **DGT nacional** | ❌ DGT solo Madrid |
| Clima | **Open-Meteo** | — |
| Macro | **OMS / GHO** | — |

### 2.2 Período
- **Ventana operativa**: 2018–2025
- **Intersección comparable estricta**: 2018–2024 (DGT España no publica 2025)
- UNASEV: 2018–2025 (falta agregar 2025)
- RENAEST: 2018–2025
- DGT: 2018–2024

### 2.3 Volúmenes esperados (estado objetivo del EDA)
- Uruguay: 224.694 registros
- Brasil: 8.371.800 registros
- España: 670.418 registros
- **Total agregado: 9.266.912** (Brasil concentra ~89 %)

### 2.4 Modelo de datos: 6 entidades, SIN `persona`
```
accidentes (hechos)
├── vehiculo (dim)
├── ubicacion (dim)
├── condicion_climatica (dim derivada de Open-Meteo)
├── fuente_dato (dim trazabilidad)
└── indicador_who (dim sin FK directa, JOIN semántico)
```
> ❌ La entidad `persona` (con `sexo`, `edad_min`, `edad_max`) **no existe en el estado objetivo**. El EDA confirma que esas variables no están disponibles de forma comparable.

### 2.5 Vocabulario de gravedad: 3 categorías
`{Fatal, Con víctimas, Sin víctimas}`. NO usar el viejo `{fatal, grave, leve, desconocido}`. Reglas de derivación por fuente en `CLAUDE.md §3.4`.

### 2.6 Decisiones técnicas clave
- Snowflake en 3FN (no estrella)
- GeoJSON Point en MongoDB con orden `[lng, lat]` obligatorio
- Índice 2dsphere obligatorio para Q9
- Shard key compuesta (futura): `{ubicacion.pais: 1, _id: "hashed"}`
- CDC diferenciado por fuente (UY+BR: fecha; ES: hash MD5; Open-Meteo: snapshot mensual)
- Idempotencia: `TRUNCATE RESTART IDENTITY CASCADE` o UPSERT con clave natural

---

## 3. Estado actual del código del repo

### 3.1 ✅ Lo que ya está funcionando

| Componente | Archivo | Estado |
|---|---|---|
| Extracción Uruguay | `extract.py · extraer_uruguay()` | ✅ Funcional |
| Extracción España (Madrid) | `extract.py · extraer_espana()` | ⚠️ Funcional pero con dataset incorrecto |
| Extracción Brasil (PRF, chunks) | `extract_brasil_chunks.py` | ⚠️ Funcional pero con fuente incorrecta |
| Transformación 3 países | `transform.py` | ⚠️ Funcional, vocabulario gravedad y persona desactualizados |
| Carga PostgreSQL | `load_sql.py` | ⚠️ Funcional, esquema con `persona` desactualizado |
| Carga MongoDB | `load_nosql.py` | ✅ GeoJSON Point correcto; subdocumento `involucrado` desactualizado |
| CDC por fecha | `cdc.py` | ⚠️ Funcional, no diferencia por fuente |
| Enriquecimiento climático | `enriquecer_clima.py` | ✅ Funcional, con cap de 2 K en UY |
| Geocodificación España | `geocodificar_espana.py` | ✅ Funcional (52 provincias hardcoded) |
| Orquestador principal | `main.py` | ✅ Funcional |
| Orquestador país-por-país | `main_por_pais.py` | ✅ Funcional (recomendado para Brasil) |
| Reproyección UTM → WGS84 | `transform.py · utm_a_wgs84()` | ✅ Funcional con `pyproj` |
| Tabla de rechazos | `load_sql.py · cargar_rechazados()` | ✅ Funcional |
| Tabla `cdc_control` | `cdc.py · crear_tabla_control()` | ✅ Funcional |

### 3.2 🔴 Brechas técnicas pendientes

Las 9 brechas están detalladas con plan de acción en `CLAUDE.md §9`. Resumen:

| # | Brecha | Prioridad | Bloquea |
|---|--------|-----------|---------|
| 1 | Eliminar entidad `persona` del DDL y de los scripts | 🔴 Crítica | Coherencia informe ↔ código |
| 2 | Migrar Brasil PRF → RENAEST | 🔴 Crítica | Cifras EDA reales |
| 3 | Migrar España Madrid → DGT nacional | 🔴 Crítica | Cifras EDA reales |
| 4 | Homologar gravedad a 3 categorías | 🔴 Crítica | Vocabulario controlado |
| 5 | Promover `gravedad` al nivel raíz en MongoDB | 🟡 Importante | Q8, Q9 |
| 6 | Aclarar límite de 2 K en enriquecimiento UY | 🟡 Importante | Sección de limitaciones |
| 7 | Diferenciar CDC por fuente | 🟡 Importante | EF: completitud de CDC |
| 8 | Implementar sharding MongoDB | 🟢 Futura | Solo EF, opcional |
| 9 | Reescribir tests post-refactor | 🟢 Futura | Después de Brechas 1–4 |

### 3.3 Orden de refactor recomendado

Las brechas tienen dependencias entre sí. Este es el orden técnico correcto para no romper nada:

```
1. Brecha 2 (Brasil RENAEST)     → independiente, sumar archivos nuevos
2. Brecha 3 (España DGT nacional) → independiente, sumar archivos nuevos
3. Brecha 4 (gravedad 3 cat.)    → cambia transform.py
4. Brecha 1 (eliminar persona)   → cambia DDL + load_sql + load_nosql + transform
5. Brecha 5 (gravedad raíz Mongo) → cambia load_nosql
6. Brecha 7 (CDC por fuente)     → cambia cdc.py
7. Brecha 6 (cap UY)             → decisión + comentario en enriquecer_clima
8. Brecha 9 (tests)              → último, depende de todo lo anterior
9. Brecha 8 (sharding)           → solo si hay tiempo y volumen
```

> ⚠️ **Atención al refactor de Brecha 1**: hay que migrar la columna `resultado` desde la tabla `persona` (que se elimina) hacia una columna `gravedad` directamente en `accidentes`. Es una migración no trivial, requiere DDL + reload completo.

---

## 4. Estado del informe (.docx)

### 4.1 ✅ Bloques aprobados (5 de 13)

| Bloque | Sección del informe | Estado |
|---|---|---|
| 1 v2 | 1. Introducción + 1.1 Problema | ✅ Aprobado |
| 2 | 1.2 Objetivos (general + 6 específicos) | ✅ Aprobado |
| 3 v2 | 1.3 Alcance (con Q1–Q10) + 1.4 Limitaciones | ✅ Aprobado |
| 4 | 2. Marco Conceptual (13 referencias + 7 subsecciones) | ✅ Aprobado |
| 5 | 3.1, 3.2, 3.3 (Metodología + EDA + Riesgos + Calidad DAMA) | ✅ Aprobado |

### 4.2 🟡 Bloques pendientes (8 de 13)

| Bloque | Sección | Trabajo principal |
|---|---|---|
| 6 | 3.4.2 Diagrama ER/EER conceptual | Integrar `EER-HAY_QUE_AGREGAR_AL_INFORME.md` con notación Chen |
| 7 | 3.4.6 Limpieza Arquitectura | Eliminar referencias a `personas`/`edad`/`sexo` |
| 8 | 3.4.7 Diseño ETL | Eliminar "conversión de rangos etarios"; modularizar por fuente |
| 9 | 3.4.8 KPIs → Q1–Q10 | Reescribir TODOS los KPIs alineados a Q1–Q10 (eliminar KPI alcohol y edad) |
| 10 | Sección 4 Resultados | **Reescritura completa**: 6 entidades, cifras reales del EDA |
| 11 | Sección 5 Conclusiones | Crear desde cero (hoy vacía) |
| 12 | Resumen + Abstract | 150–300 palabras cada uno, hoy vacíos |
| 13 | Limpieza final | Numeración Tablas/Cuadros/Ilustraciones, índice automático |

### 4.3 Archivo de trabajo
`Proyecto_Siniestros_Viales_Actual29_05_V2.md` (~2174 líneas, 210 KB). El usuario lo edita manualmente en Word; los bloques se entregan en markdown y se aplican con Buscar/Reemplazar.

### 4.4 Inconsistencias residuales pendientes en el informe

Detalle completo en chats anteriores. Resumen:
- Encabezados con 7 hashes `#######` (markdown solo soporta 6) → bajar a `######` o renumerar
- Tabla 23 duplicada en sección 3.3.4 → renumerar 24, 25, 26, 27, 28, 29
- Encabezados vacíos residuales en líneas 480, 577, 619, 736, 1016
- Doble numeración 3.4.1.1 (líneas 1052 y 1072) → segunda debe ser 3.4.1.2
- Marca `## REVISAR` (línea 1444) → eliminar
- Referencias a PRF en líneas 1837, 1935, 1940, 2014 → reemplazar por RENAEST
- Tabla con cifras viejas (396.831 / 559.479 / 322.255) en línea 1940 → actualizar a EDA real
- Sección 4 entera del informe viejo (Persona + edad + sexo + 7 entidades) → requiere reescritura completa (Bloque 10)

---

## 5. Bloqueos cruzados informe ↔ código

Esta es la sección clave. Hay **dependencias entre el informe y el código** que conviene tener claras antes de avanzar:

| Bloque del informe | Depende de | Estado |
|---|---|---|
| Bloque 10 (Resultados) | Brecha 1, 2, 3 del código | 🔴 Bloqueado hasta tener cifras reales del EDA con RENAEST + DGT nacional |
| Cifras del EDA en Sección 3.3.2 | Brecha 2, 3 del código | ⚠️ Provisorio — el EDA actual es sobre fuentes objetivo pero los archivos en el repo aún son las viejas |
| Bloque 9 (KPIs Q1–Q10) | Brecha 4 (gravedad 3 cat) | ⚠️ Se puede escribir, pero los KPIs se verifican solo cuando el código produzca el vocabulario nuevo |
| Bloques 6, 7, 8 | Independientes del código | ✅ Se pueden avanzar |
| Bloques 11, 12, 13 | Bloque 10 cerrado | 🟡 Esperan al 10 |

**Implicación práctica:** se puede seguir avanzando con Bloques 6, 7, 8 del informe en paralelo al refactor del código (Brechas 1–4). Pero Bloque 10 (Resultados) requiere que el código produzca los outputs reales con las fuentes y modelo correctos.

---

## 6. Plan de trabajo recomendado (orden sugerido)

### Sprint 1 — Refactor crítico del código (1–2 semanas)
1. Brecha 2: descargar RENAEST, adaptar `extract.py`/`extract_brasil_chunks.py`
2. Brecha 3: descargar DGT nacional, adaptar `extract.py`
3. Brecha 4: reescribir `transform.py · normalizar_resultado()` con 3 categorías
4. Brecha 1: refactor DDL (`sql/init.sql`) + `load_sql.py` + `load_nosql.py` + `transform.py` para eliminar `persona`
5. Re-correr EDA sobre fuentes nuevas y confirmar cifras

### Sprint 2 — Avance en paralelo del informe
6. Bloque 6 informe (EER conceptual Chen) — independiente del código
7. Bloque 7 informe (limpieza 3.4.6) — independiente del código
8. Bloque 8 informe (3.4.7 ETL) — alinear con código refactorizado

### Sprint 3 — Cierre integrado (1 semana)
9. Bloque 9 (KPIs Q1–Q10) — el código ya produce el vocabulario correcto
10. Bloque 10 (Resultados) — con cifras reales del nuevo pipeline
11. Brecha 5 (gravedad raíz Mongo) + Brecha 7 (CDC diferenciado)
12. Bloque 11 (Conclusiones), Bloque 12 (Resumen/Abstract), Bloque 13 (limpieza final)
13. Brecha 9 (tests post-refactor)

### Opcional para EF
14. Brecha 6 (decisión sobre cap UY)
15. Brecha 8 (sharding MongoDB)

---

## 7. Para Claude Code: cómo retomar el trabajo

### Si te toca refactorizar código
1. Lee `CLAUDE.md` entero, especialmente §3 (decisiones) y §9 (brechas).
2. Identifica la brecha en la que vas a trabajar y respeta el orden de §3.3 arriba.
3. Antes de tocar el DDL, confirma que tenés un backup de los datos cargados (puede tomar ~60 min reproducirlos).
4. Cualquier cambio de esquema requiere `TRUNCATE RESTART IDENTITY CASCADE` + reload completo.
5. Después de cada brecha, correr los tests (`tests/test_calidad.py`, `tests/test_idempotencia.py`) para verificar que no rompiste nada.

### Si te toca redactar bloques del informe
1. Lee `Proyecto_Siniestros_Viales_Actual29_05_V2.md` (o la versión más reciente que el usuario te pase).
2. Lee este `handoff.md` para entender qué bloques están aprobados.
3. El bloque a abordar es siempre el siguiente en la tabla de §4.2.
4. Respeta las decisiones acumuladas de §2 (no las contradigas sin pedir confirmación al usuario).
5. Formato APA 7 para todas las citas e ítems de Referencias.
6. Lenguaje no causal: usar "patrones", "asociaciones", "correlaciones".
7. Bloque por bloque, esperar aprobación antes de continuar.

### Si te toca operar el sistema
1. Lee `README.md` entero.
2. Verifica que `.env` está configurado (no commitearlo).
3. `docker compose up -d postgres mongodb` primero, esperar a `healthy`.
4. Para Brasil con volumen grande, usar `main_por_pais.py` (no `main.py`).
5. Post-carga: geocodificar España + enriquecer clima + verificar conteos.

---

## 8. Archivos del proyecto (mapa de referencia)

### En la raíz del repo
- `CLAUDE.md` — contexto técnico, decisiones, brechas, esquemas
- `README.md` — guía operativa de levantamiento
- `handoff.md` — este archivo (estado de progreso)
- `docker-compose.yml` — orquestación
- `.env` — variables de entorno (NO commitear)

### En el conocimiento del proyecto (Claude.ai)
- `Proyecto_Siniestros_Viales_Actual29_05_V2.md` — informe oficial en refactor
- `EDA_Siniestros_Viales_UY_BR_ES.md` — EDA definitivo sobre fuentes objetivo
- `EER-HAY_QUE_AGREGAR_AL_INFORME.md` — insumo para Bloque 6 del informe
- `Modelo_de_Trabajo_Final_LIDIA_2025.md` — estructura oficial LIDIA
- `Mapeo_Proyecto_y_Modelo_de_trabajo_final.md` — checklist de evidencias
- `Retroalimentacion_ETAPA_II_(1).md` — feedback docente sobre EC2
- `Devolucion_metodologica_-_Juan_-_Victor_-_Boris.md` — feedback metodológico
- `Correcciones_EC2_LIDIA.md` — auditoría previa con decisiones B.1–B.12
- `Proyecto_Ingeniería_de_Datos_2026.md` — consigna oficial

### En `etl/` del repo
- `main.py` · `main_por_pais.py` · `extract.py` · `extract_brasil_chunks.py`
- `transform.py` · `load_sql.py` · `load_nosql.py`
- `enriquecer_clima.py` · `geocodificar_espana.py` · `cdc.py`

---

## 9. Glosario rápido viejo → nuevo

| Concepto viejo | Concepto vigente |
|---|---|
| PRF (Brasil) | RENAEST / SENATRAN (Brasil) |
| DGT solo Madrid | DGT nacional (52 provincias) |
| Esquema estrella | Snowflake en 3FN |
| 7 entidades con Persona | 6 entidades sin Persona |
| Variables sexo / edad / alcohol | Excluidas del alcance (no disponibles en datasets unificados) |
| Gravedad {fatal, grave, leve, desconocido} | Gravedad {Fatal, Con víctimas, Sin víctimas} |
| 100 % de estandarización WGS84 | "procedimiento para estandarizar..." |
| Alcance urbano exclusivo | Cobertura nacional (urbano + interurbano) |
| Período 2016–2024 / 2020–2024 | Operativo 2018–2025, intersección 2018–2024 |
| 1.278.565 registros (cifra vieja) | 9.266.912 (UY 224.694 + BR 8.371.800 + ES 670.418) |
| Tabla `persona.resultado` | Columna `accidentes.gravedad` |
| KPI alcohol | Eliminado (no hay variable disponible) |
| KPI edad | Eliminado (no hay variable disponible) |

---

## 10. Estado al cierre de esta versión del handoff

**Fecha:** 31 de mayo de 2026 → actualizado 1 de junio de 2026
**Última acción del equipo:** Sprint 1 completado. Entorno local Docker funcional con pipeline ETL, dashboard Streamlit, replicación PostgreSQL WAL + MongoDB Replica Set implementados.

---

## 11. Estado al cierre del Sprint 1 (1 junio 2026)

### 11.1 Brechas cerradas en este sprint

| Brecha | Estado anterior | Estado actual |
|---|---|---|
| 1 — Eliminar `persona` | 🔴 Pendiente | ✅ Cerrada |
| 2 — Brasil RENAEST | 🔴 Pendiente | ✅ Cerrada |
| 3 — España DGT nacional | 🔴 Pendiente | ✅ Cerrada |
| 4 — Gravedad 3 categorías | 🔴 Pendiente | ✅ Cerrada |
| 5 — Gravedad raíz MongoDB | 🟡 Importante | ✅ Cerrada |

### 11.2 Pipeline ETL local — estado

| Componente | Archivo | Estado |
|---|---|---|
| Extracción Uruguay | `etl/extract/extractor.py · extraer_uruguay()` | ✅ Funcional — UTM→WGS84 con pyproj |
| Extracción Brasil | `etl/extract/extractor.py · extraer_brasil()` | ✅ RENAEST — 500k muestra / 0=full |
| Extracción Brasil chunks | `etl/extract/extract_brasil_chunks.py` | ✅ RENAEST — chunks 200k |
| Extracción España | `etl/extract/extractor.py · extraer_espana()` | ✅ DGT nacional (espana_unificado.csv) |
| Transformación 3 países | `etl/transform/transformer.py` | ✅ Gravedad 3 cat, sin persona |
| Carga PostgreSQL | `etl/load/loader_postgres.py` | ✅ Sin persona, columna gravedad |
| Carga MongoDB | `etl/load/loader_mongo.py` | ✅ Gravedad a nivel raíz, GeoJSON [lng,lat] |
| Orquestador principal | `etl/main.py` | ✅ ETL completo en 0.42 min (1k/país) |
| Orquestador por país | `etl/main_por_pais.py` | ✅ Brasil en chunks, recomendado para carga full |
| Dashboard | `dashboard/app.py` | ✅ Modelo nuevo, sin JOIN persona |

### 11.3 Replicación y seguridad implementadas (1 junio 2026)

| Componente | Estado | Archivos |
|---|---|---|
| PostgreSQL WAL replication | ✅ Configurado | `config/postgresql.conf`, `config/pg_hba.conf`, `config/init-standby.sh` |
| PostgreSQL standby | ✅ Configurado | Servicio `postgres_standby` en docker-compose |
| Usuario replicator | ✅ Creado | `sql/02_roles.sql` (bloque 5) |
| MongoDB Replica Set | ✅ Configurado | `config/mongod.conf`, `config/keyfile`, `config/mongo-entrypoint.sh` |
| MongoDB nodos (3) | ✅ Configurado | Servicios `mongodb`, `mongodb2`, `mongodb3` en docker-compose |
| MongoDB rs.initiate() | ✅ Automatizado | `config/mongo-rs-init.js`, servicio `mongo-setup` |
| Sharding MongoDB | 📄 Diseño documentado | `config/sharding-commands.js` |
| Puertos DB restringidos | ✅ 127.0.0.1 only | docker-compose.yml |
| MONGO_URI con replicaSet | ✅ Actualizado | docker-compose etl + dashboard |

### 11.4 Secuencia de levantamiento local (post-Sprint 1)

```bash
docker compose down -v

# 1. Levantar bases de datos
docker compose up -d postgres mongodb mongodb2 mongodb3
# esperar ~30s hasta healthy

# 2. Inicializar Replica Set MongoDB
docker compose up -d mongo-setup

# 3. Clonar standby PostgreSQL
docker compose up -d postgres_standby

# 4. Cargar datos (muestra 1k/país para test; cambiar ETL_MAX_ROWS=0 para full)
docker compose run --rm etl python main.py

# 5. Dashboard
docker compose up -d dashboard
# → http://localhost:8501
```

### 11.5 Verificación de replicación

```sql
-- PostgreSQL primary: ver standby conectado
SELECT client_addr, state, sync_state FROM pg_stat_replication;

-- PostgreSQL standby (puerto 5433): verificar modo read-only
SELECT pg_is_in_recovery();  -- debe ser 't'
```

```javascript
// MongoDB: ver estado del Replica Set
rs.status()  // PRIMARY + SECONDARY + ARBITER
rs.printSecondaryReplicationInfo()  // lag ~0
```

### 11.6 Pendientes (Sprints siguientes)

| # | Tarea | Prioridad |
|---|---|---|
| 6 | Aclarar límite de enriquecimiento climático UY | 🟡 |
| 7 | Diferenciar CDC por fuente (UY fecha, ES hash, BR snapshot) | 🟡 |
| 8 | Sharding activar si volumen lo justifica | 🟢 |
| — | Bloques 6–13 del informe | 📝 |

**Próximo paso:** Bloques 6–9 del informe (EER, ETL, KPIs Q1–Q10, Resultados con cifras reales).

---

## 12. Estado al cierre de la sesión EC3 — 1 junio 2026 (noche)

### 12.1 Tareas EC3 completadas en esta sesión

| Tarea EC3 | Descripción | Estado |
|---|---|---|
| T2 — Credencial dashboard | Eliminados fallbacks con contraseña en `dashboard/app.py`; agregado `load_dotenv` con búsqueda multi-ruta; creado `.env.example` | ✅ Cerrada |
| Brecha 9 — Tests | `tests/test_calidad.py` reescrito completo: sin referencias a `persona`, vocabulario 3 categorías, rango 2018–2025, volúmenes reales, FK parametrizadas | ✅ Cerrada |
| T9 — Evidencia PG | Capturas de replicación PostgreSQL generadas en `evidencia/` | ✅ Cerrada |
| T10 — Anexo E | Directorio `evidencia/anexo_e/` consolidado con configs de replicación y evidencias | ✅ Cerrada |

> **T1 y T3** (migración gravedad y Q10) ya estaban hechas desde el Sprint 1 — confirmado al leer el código en esta sesión.

### 12.2 Tarea en curso al momento del corte

**T8 — Respaldos `pg_dump` + `mongodump` (🔁 LOCAL)**

Estado: comandos ejecutados parcialmente, se cortó la sesión antes de verificar los archivos generados.

Retomar con (PowerShell, desde la raíz del proyecto):

```powershell
# 1. Definir timestamp y crear carpetas
$TS = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Force "backups\$TS\postgres"
New-Item -ItemType Directory -Force "backups\$TS\mongo"

# 2. PostgreSQL dump dentro del contenedor
docker exec siniestros_postgres pg_dump -U siniestros_user -d siniestros_db -Fc -f /tmp/pg_backup.dump

# 3. Copiar dump a la máquina local
docker cp siniestros_postgres:/tmp/pg_backup.dump "backups\$TS\postgres\siniestros_db_$TS.dump"

# 4. MongoDB dump dentro del contenedor
docker exec siniestros_mongodb mongodump -u mongo_admin -p mongo_pass_2026 --authenticationDatabase admin --db siniestros_nosql --archive=/tmp/mongo_backup.archive

# 5. Copiar archive a la máquina local
docker cp siniestros_mongodb:/tmp/mongo_backup.archive "backups\$TS\mongo\siniestros_nosql_$TS.archive"

# 6. Verificar tamaños (evidencia)
Get-ChildItem "backups\$TS" -Recurse | Select-Object Name, @{N="MB";E={[math]::Round($_.Length/1MB,2)}} | Format-Table -AutoSize
```

### 12.3 Pendientes EC3 locales tras el corte

| Tarea | Estado |
|---|---|
| T8 — Backups pg_dump + mongodump | 🔄 En curso — retomar con comandos de §12.2 |
| T9 — Evidencia MongoDB Replica Set (`rs.status`, `rs.printSecondaryReplicationInfo`) | ⏳ Pendiente — hacer después del backup |
| T9 — (Opcional) Demo failover MongoDB | ⏳ Pendiente |

**Comandos MongoDB para T9 (PowerShell, una línea cada uno):**

```powershell
# rs.status() — miembros del Replica Set
docker exec siniestros_mongodb mongosh --quiet --username mongo_admin --password mongo_pass_2026 --authenticationDatabase admin --eval "JSON.stringify(rs.status().members.map(function(m){return {name:m.name,state:m.stateStr}}),null,2)" | Out-File "evidencia\04_rs_status.txt"
Get-Content "evidencia\04_rs_status.txt"

# rs lag — retraso de replicación
docker exec siniestros_mongodb mongosh --quiet --username mongo_admin --password mongo_pass_2026 --authenticationDatabase admin --eval "rs.printSecondaryReplicationInfo()" | Out-File "evidencia\05_rs_lag.txt"
Get-Content "evidencia\05_rs_lag.txt"
```

### 12.4 Tareas EC3 que requieren el servidor institucional (🌐 SERVER)

Estas no se pueden ejecutar localmente. Coordinar con el equipo para ejecutar en `10.200.245.40`:

| Tarea | Descripción |
|---|---|
| T4 | Medir tiempos del pipeline completo (full load) |
| T5 | CDC batch sintético (1.000 registros) + estado estacionario |
| T6 | Idempotencia sin TRUNCATE |
| T7 | Impacto cuantitativo de índices |

Todos los scripts están listos en `tests/` del plan EC3. Ver `PLAN_CLAUDE_CODE_EC3 (1).md` para los comandos exactos.

---

*Documento mantenido por el equipo del proyecto. Actualizar cada vez que se cierre un sprint o se aprueben bloques del informe.*
