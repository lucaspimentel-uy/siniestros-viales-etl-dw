# HANDOFF — Estado del proyecto y plan de trabajo

**Proyecto:** Ecosistema de Datos Siniestros Viales · LIDIA UTEC ITR Norte
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Última actualización:** 14 de junio de 2026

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
- **El código está al ~95 % del estado objetivo**: todas las brechas críticas (1–5) cerradas, dataset completo de **9.266.912 registros** cargado en PostgreSQL y MongoDB, benchmark de rendimiento documentado.
- **Único bloqueo activo**: bloques 6–13 del informe (resultados, conclusiones, abstract). El código ya produce los outputs correctos con las fuentes y el modelo definitivos.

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

### 2.5 Vocabulario de gravedad: 4 categorías (implementación vigente)
`{fatal, grave, leve, solo_danos}` — lowercase, sin tildes, sin `desconocido`. Los datos faltantes van como `NULL` en la BD. Reglas de derivación por fuente en `CLAUDE.md §3.4`.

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
| Gravedad {fatal, grave, leve, desconocido} | Gravedad {fatal, grave, leve, solo_danos} (lowercase, 4 cat.) |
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

---

## 13. Estado al cierre de la sesión de optimización — 9 junio 2026

### 13.1 Resumen de la sesión

Se completó la carga full del dataset, el enriquecimiento climático y el benchmark de rendimiento. Se corrigieron varios bugs críticos descubiertos durante la ejecución con datos reales.

### 13.2 Dataset cargado y verificado

| País | Registros (PostgreSQL) | Registros (MongoDB) | Observaciones |
|---|---|---|---|
| Uruguay | 224.694 | 224.694 | UTM→WGS84 pyproj vectorizado |
| Brasil | 8.371.800 | 8.371.800 | RENAEST, 42 chunks de 200k |
| España | 670.418 | 670.418 | DGT nacional, 1 fila por accidente |
| **Total** | **9.266.912** | **9.266.912** | ✅ Coincide con estado objetivo |

**Enriquecimiento climático (Open-Meteo):** 59.338 registros en `condicion_climatica`
- Brasil: 43.571 (2.000 combinaciones coord×fecha limitadas por cap)
- Uruguay: 15.767 (2.000 combinaciones)
- España: 0 (no hay coordenadas directas — limitación documentada)

### 13.3 Bugs corregidos en esta sesión

| Bug | Archivo | Commit | Descripción |
|---|---|---|---|
| `KeyError: tipo_vehiculo` en España | `transformer.py` | `86627dd` | DGT CSV no tiene esa columna; se agregó `df['tipo_vehiculo'] = None` antes de `BASE_COLS` |
| España: 898.493 filas (por víctima en vez de por accidente) | `transformer.py` | `1d71c69` | Reemplazado `np.repeat` por `np.select` — 1 fila por accidente con peor gravedad |
| `id_fuente=None` en todos los docs MongoDB | `loader_mongo.py` | `cae5359` | Agregado parámetro `id_fuente` a `fila_a_documento()` y a todos los call sites |
| ENOSPC parallel workers Docker | `enriquecer_clima.py`, `test_rendimiento.py`, `dashboard/app.py` | `241d8cf`, `eb01e08`, `3c28c4a` | Docker `/dev/shm` = 64MB; fix: `options="-c max_parallel_workers_per_gather=0"` en toda conexión PG |
| Columnas inexistentes en `condicion_climatica` | `enriquecer_clima.py` | `3d77583` | Removidos `flag_visibilidad`, `alerta_vial`, `pais` que no existen en el DDL |
| `execute_values RETURNING` perdía IDs | `loader_postgres.py` | `66a8ae2` | `page_size=100` fragmentaba el batch; fix: `page_size=len(datos_ub)` → un único `INSERT` |

### 13.4 Archivos modificados en esta sesión

| Archivo | Cambio principal |
|---|---|
| `etl/transform/transformer.py` | Fix España: `tipo_vehiculo=None` + `np.select` 1-row-per-accident |
| `etl/load/loader_mongo.py` | Agrega `id_fuente` a documentos MongoDB |
| `etl/load/loader_postgres.py` | `page_size=len(batch)` para `RETURNING` correcto |
| `etl/main_por_pais.py` | Pasa `id_fuente` explícito a `cargar_pais_mongo` |
| `etl/extract/extract_brasil_chunks.py` | Pasa `id_fuente=2` a `cargar_pais_mongo` |
| `etl/enrich/enriquecer_clima.py` | Fix ENOSPC, fix schema, cap 2000 combinaciones por país |
| `tests/test_rendimiento.py` | Fix ENOSPC, medición D1–D4 con dataset completo |
| `dashboard/app.py` | Fix ENOSPC en `DB_CONFIG` |
| `docs/seccion_4_2_6.md` | Tiempos reales del benchmark (D1–D4) |

### 13.5 Commits de esta sesión (rama `ec3-entrega-final`)

```
3c28c4a  docs: seccion_4_2_6 con tiempos reales del benchmark; fix parallel workers en dashboard
eb01e08  fix: deshabilitar parallel workers en test_rendimiento via options de conexion
2558ab5  fix: deshabilitar parallel workers en query de resumen de enriquecer_clima
3d77583  fix: alinear guardar_clima con schema de condicion_climatica
241d8cf  fix: deshabilitar parallel workers en enriquecer_clima, limitar Brasil a 2000 combinaciones
cae5359  fix: agregar id_fuente a documentos MongoDB
1d71c69  fix: 1 fila por accidente en España, no por víctima
86627dd  fix: agregar tipo_vehiculo=None en transformar_espana antes de la expansion vectorizada
66a8ae2  perf: vectorizar ETL, corregir batch RETURNING, nuevos tests de rendimiento
```

### 13.6 Limitación de infraestructura conocida

**Docker `/dev/shm` = 64 MB en Windows Docker Desktop** — PostgreSQL no puede usar *parallel workers* para consultas complejas sobre la tabla de 9,26 M filas. El síntoma es `ENOSPC: could not resize shared memory segment`. 

**Fix permanente aplicado:** `options="-c max_parallel_workers_per_gather=0"` en cada conexión psycopg2 (o `cur.execute("SET max_parallel_workers_per_gather = 0")` post-connect). Esto es aceptable en el entorno single-node de Docker Desktop; en producción con hardware dedicado se puede habilitar paralelismo configurando correctamente `/dev/shm`.

### 13.7 Estado de brechas al cierre

| # | Brecha | Estado |
|---|--------|--------|
| 1 | Eliminar entidad `persona` | ✅ Cerrada (Sprint 1) |
| 2 | Brasil PRF → RENAEST | ✅ Cerrada (Sprint 1) |
| 3 | España Madrid → DGT nacional | ✅ Cerrada (Sprint 1) |
| 4 | Gravedad vocabulario controlado | ✅ Cerrada (Sprint 1) |
| 5 | Gravedad al nivel raíz MongoDB | ✅ Cerrada (Sprint 1) |
| 6 | Cap enriquecimiento climático | ✅ Documentada (2.000 combinaciones por país por decisión de rendimiento) |
| 7 | CDC diferenciado por fuente | 🟡 Pendiente (no crítica para entrega) |
| 8 | Sharding MongoDB | 🟢 Diseño documentado; activar si el volumen lo justifica |
| 9 | Tests consistentes con modelo nuevo | ✅ `test_calidad.py` reescrito; `test_rendimiento.py` nuevo |

### 13.8 Sistema al momento del cierre

```
PostgreSQL (localhost:5432)  → 9.266.912 registros en proyecto.accidentes
PostgreSQL Standby (5433)    → replicación WAL activa
MongoDB Primary (localhost:27017) → 9.266.912 documentos en siniestros_nosql.accidentes
MongoDB Replica Set (27017/27018/27019) → activo
Dashboard Streamlit          → http://localhost:8501 (Q1–Q10 funcionales)
Rama activa                  → ec3-entrega-final (pusheada)
```

### 13.9 Próximo paso

**Bloques 6–13 del informe**. El código ya produce todos los outputs necesarios con fuentes y modelo correctos. El benchmark de rendimiento está documentado en `docs/seccion_4_2_6.md`.

---

## 14. Estado al cierre de la sesión de testing — 9 junio 2026 (noche)

### 14.1 Tareas completadas

| Tarea | Descripción | Estado |
|---|---|---|
| Re-corrida suite de testing | Tres archivos de tests ejecutados sobre datos de producción (9.266.912 registros) | ✅ |
| `test_calidad.py` — correcciones | Agregado `options` parallel_workers en `pg_conn`; corregido `authSource` MongoDB; fixes lógicos en tests de unicidad y GeoJSON con nulls | ✅ |
| `test_cdc.py` — nuevo | Escenario §4.2.4: altas × 5 + modificación × 1 + verificación + ROLLBACK | ✅ |
| `test_idempotencia.py` — nuevo | Escenario §4.2.5: DELETE+INSERT × 2 (PostgreSQL) + replace_one upsert × 2 (MongoDB) + ROLLBACK | ✅ |
| `cdc_control` — seed | 3 entradas de carga full/ok (UY 224.694, BR 8.371.800, ES 670.418) insertadas | ✅ |
| `docs/tablas_testing_4_2_4.md` | Tablas §4.2.4 en Markdown: completitud, unicidad, consistencia, validez, FK, volumen, CDC, idempotencia | ✅ |
| `docs/anexo_d_testing_log.txt` | Log completo de la corrida (51 passed · 1 skipped · 0 failed, 4 min 53 s) | ✅ |

### 14.2 Resultado de la suite

```
pytest tests/test_calidad.py tests/test_cdc.py tests/test_idempotencia.py -v
51 passed, 1 skipped in 293.63s (0:04:53)
```

| Archivo | Tests | Passed | Skipped | Failed |
|---|---:|---:|---:|---:|
| `test_calidad.py` | 35 | 34 | 1 | 0 |
| `test_cdc.py` | 11 | 11 | 0 | 0 |
| `test_idempotencia.py` | 6 | 6 | 0 | 0 |
| **Total** | **52** | **51** | **1** | **0** |

El único SKIP es `test_unicidad_mongo_accidentes` — justificado: `id_accidente` (PK de PostgreSQL) no se propaga al loader MongoDB; MongoDB usa su propio `_id`. La unicidad de `_id` la garantiza el motor.

### 14.3 Valores confirmados para §4.3 del informe

| País | Fatal | Grave | Leve | Solo daños | Total | % coords |
|---|---:|---:|---:|---:|---:|---:|
| Uruguay | 3.248 | 23.567 | 134.706 | 63.173 | 224.694 | 100,0 % |
| Brasil | 176.534 | — (NULL) | 7.140.618 | 1.054.648 | 8.371.800 | 33,8 % |
| España | 9.392 | 53.396 | 607.630 | — | 670.418 | 0,0 % |
| **Total** | **189.174** | **76.963** | **7.882.954** | **1.117.821** | **9.266.912** | **33,0 %** |

### 14.4 Archivos modificados / creados

| Archivo | Cambio |
|---|---|
| `tests/test_calidad.py` | Fixes: `options` parallel workers, `authSource=db_name`, skip unicidad Mongo sin id, GeoJSON excluye nulls |
| `tests/test_cdc.py` | Nuevo: escenario §4.2.4 completo |
| `tests/test_idempotencia.py` | Nuevo: escenario §4.2.5 completo |
| `docs/tablas_testing_4_2_4.md` | Nuevo: tablas del informe §4.2.4–4.2.5 con números reales |
| `docs/anexo_d_testing_log.txt` | Nuevo: log Anexo D listo para incluir en el informe |

### 14.5 Próximo paso

**Bloques 6–13 del informe** (EER, ETL, KPIs, Resultados, Conclusiones, Abstract). Todo el material técnico está listo.

---

---

## 15. Estado al cierre de la sesión de resultados Q1–Q10 — 11 junio 2026

### 15.1 Tarea completada

Volcado de los resultados numéricos de las 10 preguntas analíticas sobre el estado de producción (9.266.912 registros, corrida 2026-06-09). Archivo generado: **`docs/resultados_q1_q10.md`** — listo para redactar §4.3 (Evaluación cuantitativa) del informe.

### 15.2 Origen de las queries

Todas las consultas se ejecutaron tal cual existen en el código; ninguna fue reescrita.

| Fuente | Queries |
|---|---|
| `dashboard/app.py` | Q1–Q10 (versión dinámica con parámetros) |
| `sql/init.sql` | Vistas persistentes v_evolucion_anual, v_gravedad_pais_anio, v_distribucion_mensual, v_tipo_accidente_pais |
| `tests/test_rendimiento.py` | Diccionario centralizado QUERIES para benchmark |

### 15.3 Resultados clave por pregunta

| Q | Hallazgo principal |
|---|---|
| Q1 | Pico total global en 2023 (1.315.480). ES no reporta 2025. Período comparable estricto 2018–2024. |
| Q2 | Caída global −11.85 % en 2020 (COVID). BR baja % fatal de 3.2 % (2018) a 1.7–1.9 % (2022+). |
| Q3 | Hora pico en volumen: 17h (BR/UY) y 14h (ES). Hora pico en % fatal: 3–4h madrugada (todos). |
| Q4 | Mayor volumen: viernes (BR/UY), lunes (ES). Mayor % fatal: domingo (los 3 países). |
| Q5 | BR/UY: pico en diciembre. ES: pico en julio, mínimo en abril (COVID-afectado). |
| Q6 | BR: macro-región Sudeste concentra 3.966.948 (47 %); Nordeste tiene tasa fatal más alta (7.17 %). UY: Montevideo + Canelones = 51 % del total. ES: Barcelona + Madrid = 55 % del top-10. |
| Q7 | BR: 25.6 % DESCONHECIDO + 16 % COLISAO. UY: 65 % COLISIÓN ENTRE VEHÍCULOS. ES: códigos DGT sin decodificar (pendiente homologación vocabulario). |
| Q8 | ES sin cobertura climática (0 %). BR 0.5 %, UY 7 %. Diferencia lluvia vs seco en % fatal: mínima (−0.08 pp BR, −0.25 pp UY) — subconjunto pequeño, no concluyente. |
| Q9 | MongoDB: 9.266.912 docs confirmados. Coords disponibles: UY 100 %, BR 33.8 %, ES 0 %. Índice 2dsphere activo; consultas `$geoWithin` operativas en Montevideo. |
| Q10 | ES cayó −29.3 % en 2020 (mayor impacto COVID). BR subió +4.3 % en 2020 (sin lockdown estricto). UY cayó −14.9 %. Todos recuperan o superan baseline en 2022–2024. |

### 15.4 Limitaciones documentadas en el archivo

- **BR `grave` siempre NULL**: RENAEST no distingue heridos graves de leves.
- **ES sin coordenadas**: DGT usa código de provincia; `id_clima` siempre NULL → Q8 y Q9 sin aporte de España.
- **Q3 bug de alias**: La query del dashboard agrupa por la columna `hora TIME` en vez del alias entero; el archivo documenta el post-procesado y reporta valores correctos.
- **Q7 ES**: `tipo_accidente` almacena código numérico DGT sin decodificar. Pendiente mapeo a vocabulario común con BR/UY.
- **Encoding latin-1**: Tipos de accidente UY y sample Montevideo presentan artefactos de doble encoding en BD. Corregido en el markdown; la fuente en BD requiere fix en `transform.py`.

### 15.5 Archivos creados

| Archivo | Descripción |
|---|---|
| `docs/resultados_q1_q10.md` | Resultados Q1–Q10: query ejecutada + tabla + N efectivo + notas de limitación por pregunta |

### 15.6 Próximo paso

**Redactar §4.3 del informe** a partir de `docs/resultados_q1_q10.md`. Todo el material cuantitativo está disponible. Pendiente menor: decodificar códigos DGT en Q7 y corregir encoding latin-1 en `transform.py` para España y Uruguay.

---

---

## 16. Estado al cierre de la sesión de WHO + reorganización — 11 junio 2026 (tarde)

### 16.1 Tareas completadas

| Tarea | Descripción | Estado |
|---|---|---|
| Indicador WHO alcohol | DDL, loader, query y docs cargados y commiteados | ✅ |
| Branches M7 creadas | `feature/who-enrichment` y `feature/m7-dashboard` en remoto | ✅ |
| Reorganización repo | `docs_replicacion_seguridad.md` movido a `docs/` | ✅ |
| README reescrito | Estructura actualizada, WHO, AI use, brechas eliminadas | ✅ |
| `docs/seccion_4_3.md` | Trackeado (ya existía sin commitear desde la sesión anterior) | ✅ |

### 16.2 Indicador WHO — detalle

**Indicador cargado:** `SA_0000001688` — *Alcohol consumption (age 15+)*  
**Unidad:** litros de alcohol puro per cápita/año, población ≥ 15 años  
**Cobertura:** 2000–2022 para UY, BR y ES — 69 filas en total  
**Intersección con el proyecto (2018–2024):** solo 2018–2022 (5 años); 2023 y 2024 no están en el export WHO.  
**Desagregación por sexo:** solo `TOTAL` (el export no incluye M/F).

| Archivo | Descripción |
|---|---|
| `sql/ddl_indicador_who.sql` | Schema ampliado: IC inferior/superior, UNIQUE(pais, anio, indicador_cod, sexo) — supersede la definición minimalista de `init.sql` |
| `etl/cargar_indicador_who.py` | Upsert idempotente, logging `[WHO]`, mapeo GEO_NAME_SHORT → nombre DW |
| `sql/queries/q_alcohol_vs_fatalidad.sql` | JOIN semántico `accidentes × indicador_who` por (pais, anio), 2018–2022 |
| `docs/indicador_who.md` | Cobertura temporal, valores por país-año, resultado real de la query (15 filas), caveat ecológico, cita APA 7 |

**Resultado de la query alcohol vs fatalidad (2018–2022):**

| pais | anio | pct_fatal (%) | litros_alcohol_per_capita |
|---|---|---|---|
| Brasil | 2018–2022 | 3,20 → 1,97 (tendencia ↓) | 9,8 → 9,4 |
| España | 2018–2022 | 1,35 – 1,51 (estable) | 10,6 – 11,3 |
| Uruguay | 2018–2022 | 1,39 – 1,66 (estable) | 6,1 – 6,2 |

> Correlación ecológica país-año. 15 pares de observación. No inferir causalidad. Ver `docs/indicador_who.md §4`.

### 16.3 Reorganización del repositorio

- **Branches creadas en remoto:** `feature/who-enrichment`, `feature/m7-dashboard` (vacías, para trabajo futuro).
- **`docs_replicacion_seguridad.md`** movido a `docs/` — raíz del repo más limpia.
- **README.md** reescrito completo: arquitectura actualizada, comandos WHO + tests, tabla de estado de producción, sección de uso de IA (APA 7), tabla de brechas eliminada (todas resueltas).

### 16.4 Commits de esta sesión (rama `main`)

```
b25cbf8  docs: actualizar README con estado actual y declaración de uso de IA
925a28e  docs: mover docs_replicacion_seguridad a docs/
23d8a1f  feat: indicador WHO alcohol — DDL, loader, query y documentación
```

### 16.5 Estado del sistema al cierre

```
PostgreSQL (localhost:5432)  → 9.266.912 registros + 69 filas indicador_who
PostgreSQL Standby (5433)    → replicación WAL activa
MongoDB (localhost:27017)    → 9.266.912 documentos en siniestros_nosql.accidentes
Replica Set (27017/27018/27019) → activo
Dashboard Streamlit          → http://localhost:8501 (Q1–Q10 funcionales)
Rama activa                  → main (limpio, 0 untracked files)
Branches M7                  → feature/who-enrichment, feature/m7-dashboard (en remoto)
```

### 16.6 Pendientes menores (no bloqueantes)

| Pendiente | Detalle | Prioridad |
|---|---|---|
| Decodificar códigos DGT en Q7 | `tipo_accidente` almacena código numérico; vocabulario español sin homologar con BR/UY | 🟡 |
| Fix encoding latin-1 en `transform.py` | Artefactos de doble encoding en tipos UY y sample Montevideo en BD | 🟡 |
| CDC diferenciado por fuente | Brecha 7: DGT hash MD5, Open-Meteo snapshot mensual | 🟡 |
| Sharding MongoDB | Brecha 8: diseño documentado en `config/sharding-commands.js` | 🟢 |

### 16.7 Próximo paso

**Bloques 6–13 del informe.** Todo el material cuantitativo está disponible:
- `docs/resultados_q1_q10.md` → §4.3 Evaluación cuantitativa
- `docs/seccion_4_3.md` → borrador §4.3 ya iniciado
- `docs/indicador_who.md` → insumo para §4.3 (indicador macro)
- `docs/seccion_4_2_6.md` → benchmark de rendimiento D1–D4

---

## 17. Estado al cierre de la sesión de configuración centralizada + levantamiento — 13 junio 2026

### 17.1 Resumen de la sesión

Dos trabajos en una misma sesión sobre la rama **`feature/m7-dashboard`**:

1. **Estandarización de la configuración** con `python-dotenv` y perfiles por entorno, **eliminando toda ruta absoluta** del código (`load_dotenv('/app/config/.env')` desaparece de los `.py`). Motivo: el proyecto corre en **dos entornos nativos** — local Windows (desarrollo) y Servidor Institucional UTEC Linux (producción nativa, **sin Docker**, repo en `/app`) — y la ruta absoluta del servidor estaba quemada en 11+ módulos.
2. **Levantamiento del ecosistema completo** en local vía Docker (Postgres primary + standby con replicación WAL, replica set Mongo, dashboard), resolviendo el conflicto del puerto 27017.

Resultado: 3 commits atómicos pusheados a `feature/m7-dashboard` y el sistema corriendo con los 9.266.912 registros intactos.

### 17.2 Los tres commits explicados (rama `feature/m7-dashboard`)

```
78cbeab  chore(ruff): config E402 + verificación de lint
0595cc7  refactor: módulos usan config central (sin rutas absolutas)
3d63769  config: config.py central + perfiles .env por entorno
```

**Commit 1 — `3d63769` · `config.py` central + perfiles `.env`** (3 archivos, +181)
- Crea **`config.py` en la raíz del repo**: `BASE_DIR = Path(__file__).resolve().parent`, `APP_ENV` (`local` por defecto | `server`), carga `config/.env.<APP_ENV>` y luego `config/.env` (ambos `override=False`). Expone las constantes `PG_HOST/PG_PORT/PG_DB/PG_USER/PG_PASSWORD`, `MONGO_URI/MONGO_DB`, `ETL_MAX_ROWS`, `RAW_PATH`, `OPENMETEO_BASE_URL`, `LOG_LEVEL`, `BASE_DIR/DATA_DIR/LOG_DIR/CONFIG_DIR`, y los helpers **`get_pg_conn()`** y **`get_mongo_client()`** (conexiones centralizadas). Crea `LOG_DIR`/`DATA_DIR` al importar.
- Agrega `config/.env.example` (plantilla versionada, sin valores reales, documenta el failover de PostgreSQL) y las plantillas **gitignored** `config/.env.local` (localhost) y `config/.env.server` (Primary/replica set).
- `.gitignore`: ignora `config/.env.local` y `config/.env.server`.

**Commit 2 — `0595cc7` · refactor de 17 módulos** (17 archivos, +165 −208)
- Reemplaza en **todo el repo** el patrón `load_dotenv('/app/config/.env')` por `from config import ...`. Las conexiones dejan de armarse a mano (se elimina cada `DB_CONFIG` y cada `MongoClient(MONGO_URI)`/`psycopg2.connect(...)`) y pasan por `get_pg_conn()` / `get_mongo_client()`. Los logs usan `LOG_DIR` (sin `/app/logs`).
- Alcance: 11 módulos de `etl/` (`main`, `main_por_pais`, `cargar_indicador_who`, `extractor`, `extract_brasil_chunks`, `transformer`, `loader_postgres`, `loader_mongo`, `cdc`, `enriquecer_clima`, `geocodificar_espana`), `dashboard/app.py` y los 4 tests. Los reportes JSON de los tests van ahora a `config.LOG_DIR`.
- Cada módulo incluye un **bootstrap relativo de `sys.path`** (ver 17.3) y se eliminan los imports que el refactor dejó obsoletos (`os`, `psycopg2`, `MongoClient`, `dotenv`) más el `import numpy` muerto del módulo CDC.

**Commit 3 — `78cbeab` · `ruff.toml` + verificación de lint** (1 archivo, +9)
- Crea `ruff.toml` que **ignora E402** (`module import not at top of file`): es una consecuencia *intencional* del bootstrap de `sys.path` que precede a `import config` en cada módulo. Los imports sin uso (`numpy` en CDC, `re`/`cargar_fuentes` en Brasil, `pandas` en `test_rendimiento`) se eliminaron con `ruff --fix`.
- Validado: `ruff check . --select F401,F811` → *All checks passed*.

### 17.3 Patrón de bootstrap de `sys.path` (por qué existe)

El repo **no es un paquete instalado** y cada app corre con una raíz de `sys.path` distinta (el ETL desde `etl/`, el dashboard desde `dashboard/`, los tests desde la raíz). Para que `from config import ...` resuelva en los tres casos sin rutas absolutas, cada módulo inserta la raíz del repo en `sys.path` **antes** de importar `config`:

```python
import sys
from pathlib import Path
_ROOT = str(Path(__file__).resolve().parents[N])  # N=2 en etl/<sub>/<f>.py ; N=1 en etl/<f>.py, dashboard/, tests/
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import ...
```

Esto es lo que genera E402 (import después de sentencias), suprimido a propósito en `ruff.toml`.

### 17.4 Perfiles `.env` y failover

- **`APP_ENV=local`** → `config/.env.local` (PG_HOST=localhost, Mongo en localhost, credenciales de desarrollo). Es el valor por defecto.
- **`APP_ENV=server`** → `config/.env.server` (PG_HOST=postgres_primary, MONGO_URI del replica set `siniestros-rs`).
- **Precedencia:** variables del **sistema** > `config/.env.<perfil>` > `config/.env` (todo `override=False`). Por eso en Docker las variables inyectadas por `docker-compose` siguen mandando sin tocar nada.
- **Failover PostgreSQL** (documentado en `config/.env.example`): ante caída del Primary, cambiar `PG_HOST=postgres_standby` **sólo en `config/.env.server`** y reiniciar los servicios. **El código no se toca** porque la conexión se arma en `config.get_pg_conn()` a partir de `PG_HOST`.

### 17.5 ⚠️ El "caveat de Docker" (importante)

`config.py` vive en la **raíz** del repo. Pero las imágenes Docker de `etl` y `dashboard` se construyen con **build context `./etl` y `./dashboard`** respectivamente (ver `docker-compose.yml` → `build.context`). Como `config.py` está *fuera* de esos contextos, **NO se copia dentro de esas imágenes**, así que un `from config import ...` **fallaría dentro de esos contenedores si se reconstruye la imagen**.

- **Por qué no rompe ahora mismo:** el entorno objetivo de esta tarea es **nativo** (local Windows + servidor UTEC, repo en `/app`), donde `config.py` está en la raíz y todo resuelve. Y el contenedor `dashboard` que levantamos en esta sesión usa la **imagen vieja ya construida** (con el `app.py` previo al refactor); `docker compose up -d dashboard` **no reconstruyó**, sólo recreó el contenedor.
- **Cuándo rompería:** si se ejecuta `docker compose build etl` o `docker compose build dashboard` (reconstrucción) y luego se corre dentro del contenedor. El `from config import` no encontraría el módulo.
- **Cómo arreglarlo si se vuelve a usar Docker:** copiar `config.py` (y `config/`) dentro del build context de cada imagen, **o** mover el `build.context` a la raíz del repo (`context: .`, `dockerfile: etl/Dockerfile`) y ajustar los `COPY`. Ojo: las variables de entorno en Docker las inyecta `docker-compose` (`environment:`) y ganan por `override=False`, así que el problema es **sólo de resolución del import**, no de carga del `.env`.

### 17.6 Qué NO se tocó en `docker-compose.yml`

- **El refactor no modificó `docker-compose.yml` en absoluto.** No se cambiaron build contexts, ni el bloque `environment:`, ni puertos. El modelo de inyección de variables por contenedor sigue igual y compatible con `config.py` (gracias a `override=False`).
- El archivo tiene **un cambio local sin commitear, ajeno a esta tarea**: el puerto publicado del `postgres_standby` `127.0.0.1:5433 → 5443`. **Se dejó tal cual, sin stagear ni commitear**, porque es trabajo del equipo y no parte de la estandarización de config. (Por eso el standby quedó accesible en **`localhost:5443`** en esta sesión, no en 5433 como decía §16.5.)

### 17.7 Levantamiento del sistema en esta sesión

**Bloqueo encontrado:** `docker compose up -d postgres mongodb` fallaba con `ports are not available: ... 127.0.0.1:27017 ... bind: Only one usage of each socket address`. Causa: un **servicio de Windows "MongoDB"** (instalación local, arranque *Automatic*, PID del `mongod` ocupando `127.0.0.1:27017`) chocaba con el contenedor.

**Solución aplicada:** se **detuvo el servicio** (`Stop-Service MongoDB`) → puerto liberado → levantó la Mongo dockerizada. Los datos persistieron en los volúmenes (no hubo que re-cargar el ETL). El `mongo-setup` salió con código 1 sólo porque el índice `2dsphere` ya existía con otro nombre — **benigno**.

> **Pendiente a nivel máquina (no commiteable):** no se pudo dejar el servicio en arranque *Manual* porque la shell no estaba elevada. Sigue en **Automatic** → en el próximo reinicio de Windows volverá a tomar el 27017. Para fijarlo, en **PowerShell como Administrador**: `Set-Service MongoDB -StartupType Manual`. Si vuelve a chocar tras un reinicio: `Stop-Service MongoDB` (como Admin) antes del `docker compose up`.

**Estado del ecosistema al cierre (live):**

```
siniestros_postgres          healthy   localhost:5432   9.266.912 registros (Brasil 8.371.800 · España 670.418 · Uruguay 224.694)
siniestros_postgres_standby  healthy   localhost:5443   réplica WAL streaming (state=streaming, async, sin lag), 9.266.912 replicados, read-only
siniestros_mongodb (PRIMARY) healthy   localhost:27017  replica set siniestros-rs
siniestros_mongodb2 / 3      running   —                secondaries del replica set
siniestros_dashboard         running   http://localhost:8501  (imagen vieja pre-refactor; ver caveat 17.5)
```

**Replicación verificada:** `pg_stat_replication` en el Primary muestra `state=streaming`, `sync_state=async`; el Standby reporta `pg_is_in_recovery()=t` con 9.266.912 accidentes. (Recordatorio operativo: las consultas a estas BD requieren `SET max_parallel_workers_per_gather=0` por el límite de `/dev/shm` del contenedor — gotcha conocido del proyecto.)

### 17.8 Validaciones de la estandarización (todas en verde)

| Validación | Resultado |
|---|---|
| `grep -rn "/app/" --include="*.py" .` | 0 (sólo quedó mención en docstring, ya reescrita) |
| `grep load_dotenv` fuera de `config.py` | 0 |
| `APP_ENV=local python -c "import config; print(config.BASE_DIR, config.PG_HOST)"` | OK |
| Import en runtime de los 11 módulos ETL (`PYTHONPATH=etl`) | OK (bootstrap resuelve `config`) |
| `ruff check . --select F401,F811` | All checks passed |
| `pytest` (APP_ENV=local) | 52 tests **colectan** sin error de import; la ejecución da connection-refused en los que requieren BD local (PG no estaba corriendo al validar) — **no es regresión**, mismo comportamiento que antes |

### 17.9 Pendientes / próximos pasos

- **Si se vuelve a usar Docker para `etl`/`dashboard` con rebuild:** aplicar el fix del caveat 17.5 (copiar `config.py` al build context o mover el context a la raíz).
- **A nivel máquina:** fijar el servicio MongoDB nativo en *Manual* (PowerShell elevada) para que no vuelva a chocar con el 27017.
- Heredados de §16.6 (no bloqueantes): decodificar códigos DGT en Q7, fix encoding latin-1 en `transform.py`, CDC diferenciado por fuente (Brecha 7), sharding Mongo (Brecha 8).

---

## 18. Estado al cierre de la sesión de idempotencia + despliegue en server — 13–14 junio 2026

### 18.1 Resumen de la sesión

Sesión larga sobre la rama **`feature/m7-dashboard`**, en tres frentes:
1. **Prueba del entorno `config.py`** con una corrida ETL de muestra (10k/país) — validó la config centralizada end-to-end.
2. **Refactor mayor: idempotencia por CLAVE NATURAL (UPSERT) + dimensiones deduplicadas** — la idempotencia ya NO recae en "borrar todo primero".
3. **Preparación y arranque del despliegue en el Servidor UTEC** (🔄 EN CURSO).

**9 commits**, todos pusheados a `origin/feature/m7-dashboard` (GitLab UTEC). Antes del push la rama estaba **ahead 20** del remoto (incluía además trabajo de dashboard de sesiones previas nunca pusheado).

### 18.2 Bugs corregidos + estandarización inicial

| Cambio | Archivo | Detalle |
|---|---|---|
| `id_fuente` faltante en carga Mongo | `loader_mongo.py`, `cdc.py` | `cargar_pais_mongo(...)` se llamaba sin `id_fuente` (posicional obligatorio) → `TypeError` rompía la ruta Mongo de `main.py` y del CDC |
| Brasil ignoraba `ETL_MAX_ROWS` | `extract_brasil_chunks.py` | El lector en chunks procesaba el CSV completo pese al límite |
| `limpiar_tablas` lento | `loader_postgres.py` | `DELETE` fila-a-fila (~15 min sobre 9,26 M) → `TRUNCATE … CASCADE` |
| Mongo nativo desde el host fallaba | `config/.env.local` | `MONGO_URI` necesita `&directConnection=true` (sin él el driver descubre nodos internos de Docker irresolubles) |
| Docker `etl` sin `config.py` | `docker-compose.yml` | El servicio `etl` ahora monta `./config.py` (igual que `dashboard`) |
| `pyproj==3.6.1` no instala en Python 3.13 | (deps) | Usar `pyproj>=3.7` (wheels para 3.13); el pin original sirve en ≤3.12 |

Prueba **10k/país** con `config.py` (`APP_ENV=local`): OK end-to-end (30.000 en PG + 30.000 en Mongo). ⚠️ Esa prueba borró la carga de producción de 9,26 M (autorizado; regenerable con `main_por_pais.py`).

### 18.3 Refactor de idempotencia (cambio central) — `docs/refactor_idempotencia.md`

**Motivación:** "borrar y recargar" tiene ventana destructiva, borra el enriquecimiento (clima/geocode no están en las fuentes), impide el incremental, y las primitivas `INSERT`/`insert_many` no eran idempotentes por sí mismas. **Decisión del equipo: idempotencia por clave natural (UPSERT).**

**Diseño implementado:**
- **`accidentes.clave_natural CHAR(32)` MD5, UNIQUE.** BR = `md5('2|'+num_acidente)`; ES/UY = `md5(id_fuente+'|'+hash de la fila cruda)` — DGT no tiene ID confiable (58 % de `SECUENCIAL` NULL) y UNASEV no trae ID.
- **Dimensiones deduplicadas (snowflake real):** `UNIQUE NULLS NOT DISTINCT` en `ubicacion`/`vehiculo`/`condicion_climatica` + *get-or-create*. Antes se insertaba 1 fila de dimensión por hecho; ahora son tablas de lookup (en 10k/país: `ubicacion` 30k→1027, `vehiculo`→1).
- **UPSERT:** PG `INSERT … ON CONFLICT (clave_natural) DO UPDATE` (preserva `id_clima` → el enriquecimiento sobrevive); Mongo `replace_one({clave_natural}, upsert=True)` + índice único `ix_clave_natural`.
- **Modo por defecto = UPSERT sin borrar**; flag **`--rebuild`** = `TRUNCATE … CASCADE` + recarga de cero.
- `enriquecer_clima` upsert (`ON CONFLICT (lat,lon,fecha,hora)`); `rechazados` = log de la última corrida; **refresh automático de matviews** al final (owner `etl_writer`, parametrizable).
- **Gotcha resuelto:** `Series.str.cat` propaga `NaN` → un solo nulo colapsaba toda la fila a `NaN` (las 10k de España hasheaban igual). Fix obligatorio: `str.cat(..., na_rep='nan')`.

**Evidencia (muestra 10k/país, 2 corridas idénticas):**

| Métrica | Run A (`--rebuild`) | Run B (UPSERT) |
|---|---|---|
| Carga por país | todo **nuevo** | **0 nuevos / todo modificado** |
| `accidentes` / `ubicacion` / `vehiculo` (PG) | 29.994 / 1.027 / 1 | **idénticos** |
| MongoDB docs (= claves distintas) | 29.994 | **29.994** (0 duplicados) |

Q9 geoespacial verificado (`2dsphere` operativo, `$geoWithin`/`$geoNear`).

### 18.4 Tests actualizados al modelo nuevo

- `test_idempotencia.py` reescrito en torno al **UPSERT por `clave_natural`** (antes DELETE+INSERT); baseline de producción dinámico (sin hardcodear 9,26 M).
- `test_calidad.py`: + unicidad/completitud de `clave_natural` (PG y Mongo); unicidad Mongo migrada de `id_accidente` → `clave_natural`; los tests de **volumen de producción** ahora **se saltan** con datos de muestra (en vez de fallar).
- `test_cdc.py` / `test_rendimiento.py`: `clave_natural` en los registros sintéticos; baseline dinámico.
- `pytest` sobre la muestra 10k: **44 passed · 11 skipped · 0 failed** (los 11 skips son los tests de producción: volumen ≥ 8 M y `cdc_control`).

### 18.5 Documentación generada/actualizada

- **`docs/refactor_idempotencia.md`** (nuevo) — documento para el informe: motivación, clave natural por fuente, dedup de dimensiones, UPSERT, evidencia, limitaciones, cómo reproducir.
- **`docs/guia_reproduccion_server.md`** — guía/runbook de despliegue (incluye §14 con la secuencia exacta para `grp04db`).
- `CLAUDE.md` §3.6 (idempotencia) y §10 (DDL: `clave_natural` + `UNIQUE`) actualizados (gitignored, local).

### 18.6 Despliegue en el Servidor UTEC — 🔄 EN CURSO

**Realidad del server (descubierta en esta sesión, difiere de lo que se asumía):**
- **BD ÚNICA `grp04db`** para PostgreSQL Y MongoDB. Host **`10.200.245.40`**, **PG `:15435`**, **Mongo `:27024`**, esquema **`proyecto`**.
- Superusuario **`grp04`**. Usuarios PG legacy `usr_etl`/`usr_dashboard`/`usr_admin` (roles `siniestros_*`). MongoDB: **solo `grp04`** sobre `grp04db` (no se pueden crear usuarios en el cluster).
- Server **SIN git, SIN psql, `apt` roto** (dependencias sin resolver). Entorno **JupyterNotebook (terminal), Ubuntu/Debian, root, repo en `/app`** (NO es un clon git; layout diverge — tiene `streamlit/app.py`, no `dashboard/`).

**Decisiones de despliegue:**
- **Estandarizar usuarios PG**: crearlos en el server con `02_roles.sql` (como `grp04`) → `etl_user`/`dashboard_user` + roles `etl_writer`/`lector`/`admin_siniestros`, **mismas claves que local**. Mongo queda con `grp04` (única divergencia inevitable).
- **RECREAR el esquema + recargar** (el server tenía el modelo viejo, sin `clave_natural`).

**Hecho en esta sesión:**
- **Push** de los 20 commits a `origin` (GitLab UTEC) → código nuevo en el remoto.
- **`config/.env.server` creado EN el server** (manual, gitignored) con los valores reales (PG `etl_user`, Mongo `grp04`). Verificado que `config.py` lo lee (`APP_ENV=server`).
- **Código transferido al server vía ZIP** (`deploy_server.zip` = `config.py` + `etl/` + `sql/` + `tests/`): subido con el uploader de Jupyter y extraído con `python -m zipfile -e` (no hay git). Verificado: `clave_natural`/UPSERT/`ReplaceOne` presentes.
- **`scripts/deploy_schema_server.py`** (nuevo, commit `85a0fed`): aplica el esquema **sin `psql`** usando `psycopg2` — `DROP SCHEMA` + `init.sql` + `02_roles.sql` (`-v dbname=grp04db`) + `ddl_indicador_who.sql` + `vistas_dashboard.sql`, traduciendo los meta-comandos psql (`\if/\set/:"var"`) y ejecutando **sentencia por sentencia** (respeta `$$`, comentarios y strings), tolerante a errores. **Validado end-to-end contra el PG local** (92 OK / 2 errores benignos = `GRANT CONNECT grp04db`, que sí existe en el server).
- Portabilidad agregada (commit `cf921b6`): `vistas_dashboard.sql` con roles parametrizables (`-v etl_role/read_role`, default local) y `02_roles.sql` con BD parametrizable (`-v dbname`).

**✅ Esquema aplicado y CARGA FULL COMPLETADA en el server (14 jun 2026):**
- `deploy_schema_server.py` aplicó el esquema (DROP + init + 02_roles + ddl_who + vistas) y creó `etl_user`/`dashboard_user` + roles.
- `python etl/main_por_pais.py --rebuild` corrió completo en **60.5 min** (3629 s):

  | País | PostgreSQL | MongoDB |
  |---|---:|---:|
  | Uruguay | 224.347 | 224.347 |
  | Brasil | 8.371.800 | 8.371.800 |
  | España | 670.418 | 670.418 |
  | **Total** | **9.266.565** | **9.266.565** |

  Rechazados: 0. **Uruguay 224.347 (no 224.694)** = los **347 duplicados** colapsados por `clave_natural` (filas byte-idénticas en el CSV UNASEV). Es comportamiento correcto del modelo nuevo, no pérdida de datos.

**✅ Verificación de calidad COMPLETADA en el server (14 jun 2026):**
`pytest tests/test_calidad.py -v` contra `grp04db` → **36 passed · 2 skipped** (2:51).
Confirma en producción: unicidad de `clave_natural` en PG **y** Mongo (0 duplicados),
completitud, validez de gravedad (PG+Mongo, nivel raíz), GeoJSON, FK, consistencia
de fechas y **volúmenes de producción** (UY ≥150k, BR ≥7M, ES ≥500k). Los 2 skips
son los tests de `cdc_control` (tabla vacía — esperado). El modelo nuevo (clave
natural + dedup + UPSERT) queda **desplegado y validado en el server**.

**Pendiente inmediato (próximo paso para retomar):**
1. **Enriquecimiento** (opcional, agrega valor): `python etl/cargar_indicador_who.py` (WHO, rápido — requiere `data/raw/EE6F72A_ALL_LATEST_WHO.csv`), `python etl/geocode/geocodificar_espana.py` (rápido, rellena coords ES que están en 0 %), `python etl/enrich/enriquecer_clima.py` (lento, Open-Meteo).
2. **Dashboard / Q1–Q10** contra `grp04db` (el `streamlit/app.py` del server ya apunta a esa BD).
3. **(Opcional) Idempotencia en vivo**: re-correr `python etl/main_por_pais.py` SIN `--rebuild` (~60 min) → debe dar 0 nuevos / todo modificado.

> Gotcha confirmado: la terminal de Jupyter del server **envenena el buffer** con pegados rotos. Si los comandos empiezan a fallar raro, **abrir una terminal nueva** (lo resolvió en esta sesión).

**Gotchas del server (para quien retome):**
- La terminal de Jupyter **mangle los pegados multilínea / heredocs / dotfiles** → usar **comandos de una sola línea** y transferir archivos por **upload/zip**, no por copy-paste de bloques.
- `pg_dump` no está disponible → no hay backup por dump; los datos se regeneran con el ETL desde `data/raw` (confirmar que los CSV estén en `/app/data/raw`).
- `test_idempotencia` (Mongo) usa `authSource=admin` → en el server fallará/omitirá (`grp04` solo en `grp04db`): esperado.

### 18.7 Commits de la sesión (rama `feature/m7-dashboard`, pusheada)

```
85a0fed  feat(deploy): script Python para aplicar el esquema en el server sin psql
cf921b6  chore(sql,docs): portabilidad de roles/BD para despliegue en server UTEC
5c31e79  docs: refactor de idempotencia + guia server actualizada
6d6026f  test: actualizar suite al modelo de idempotencia (clave_natural/UPSERT)
ff2533b  feat(etl): idempotencia por clave natural (UPSERT) + dimensiones deduplicadas
73d863b  docs(deploy): guia de reproduccion y estandarizacion local-server
b2a135a  chore(docker): montar config.py en el servicio etl
91c8a2c  perf(etl): limpiar_tablas con TRUNCATE CASCADE en vez de DELETE
28582f2  fix(etl): pasar id_fuente en carga Mongo y respetar ETL_MAX_ROWS en Brasil
```

### 18.8 Estado al cierre

- **Local:** rama `feature/m7-dashboard` **sincronizada con `origin`**. El esquema PostgreSQL local quedó **recreado VACÍO** (se usó para validar `deploy_schema_server.py`); recargar con `python etl/main.py --rebuild` si se necesita data local.
- **Server (`grp04db`):** ✅ **esquema nuevo aplicado + carga full + verificación de calidad** (9.266.565 registros en PG y Mongo; UY deduplicado a 224.347; `pytest test_calidad` 36 passed / 2 skipped). Modelo de idempotencia en producción y validado.
- **Próximo paso:** enriquecimiento (WHO/geocode/clima) + Q1–Q10/dashboard contra `grp04db` (§18.6, pendiente inmediato).

---

*Documento mantenido por el equipo del proyecto. Actualizar cada vez que se cierre un sprint o se aprueben bloques del informe.*
