# Refactor de idempotencia del ETL — de "borrar y recargar" a UPSERT por clave natural

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales · UTEC ITR Norte 2026**
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Rama:** `feature/m7-dashboard`

> Documento para el informe. Describe el rediseño que volvió **idempotente todo el
> pipeline** sin depender de borrar los datos primero, las decisiones de modelado
> que implicó y la evidencia de la prueba.

---

## 1. Problema: la idempotencia no debe recaer en "borrar todo"

El ETL original garantizaba la idempotencia **borrando todas las tablas antes de
cargar** (`TRUNCATE`/`DELETE` + `db.accidentes.drop()`). Funciona, pero tiene
costos serios:

- **Ventana destructiva**: durante la recarga la BD queda vacía o parcial; el
  dashboard y cualquier lector ven un estado incompleto.
- **Pierde el enriquecimiento**: el clima (Open-Meteo) y la geocodificación no
  están en los archivos fuente; cada recarga completa los borraba y obligaba a
  rehacerlos (horas de API).
- **Impide el incremental/CDC**: si la única forma de no duplicar es vaciar, no se
  puede agregar "solo lo nuevo".
- **Las primitivas de inserción NO eran idempotentes por sí mismas**: `cargar_pais`
  (PG) e `insert_many` (Mongo) eran *inserts planos*. Correr el pipeline sin el
  borrado previo **duplicaba todo**.

**Decisión (consensuada con el equipo):** idempotencia **por clave natural
(UPSERT)**. Misma entrada ⇒ mismo estado final, **sin borrar y sin duplicar**.
Alineado con CLAUDE.md §3.6.

---

## 2. Clave natural por fuente

La idempotencia real necesita una **clave natural estable** que identifique cada
registro de origen. Se analizaron los archivos crudos:

| Fuente | Clave natural | Hallazgo del análisis |
|--------|---------------|------------------------|
| **Brasil (RENAEST)** | `num_acidente` | ✅ 0 nulos, 0 duplicados (muestra 500k) — ID limpio |
| **Uruguay (UNASEV)** | hash MD5 de la fila cruda | sin ID propio; solo **347/224.694 colisiones (0,15%)** = duplicados reales de la fuente |
| **España (DGT)** | hash MD5 de la fila cruda | `ID_ACCIDENTE` y `SECUENCIAL` **inservibles** (58% de `SECUENCIAL` es NULL) → hash de fila |

**Implementación** (`etl/transform/transformer.py`): se calcula una columna
`clave_natural` = `md5(prefijo_id_fuente + '|' + identidad_de_origen)`:

- BR → `md5("2|" + num_acidente)`
- ES → `md5("3|" + concatenación de TODAS las columnas crudas de la fila)`
- UY → `md5("1|" + concatenación de TODAS las columnas crudas de la fila)`

El prefijo `id_fuente` evita colisiones entre países. El hash de fila solo colapsa
filas **byte-idénticas** (duplicados reales en el origen), lo cual es el
comportamiento correcto.

> ⚠️ **Gotcha resuelto:** al concatenar columnas con `Series.str.cat`, un único
> valor NULL **propaga NaN a toda la fila** si no se pasa `na_rep`. Sin el fix,
> las 10.000 filas de España colapsaban a una sola clave (`md5('3|nan')`). La
> solución: `str.cat(..., na_rep='nan')`, que convierte los nulos en el literal
> `'nan'` de forma determinística.

---

## 3. Modelo de datos: dimensiones deduplicadas (snowflake real)

El ETL original insertaba **una fila de `ubicacion` y `vehiculo` por cada hecho**
(~9,26 M filas de dimensión). Para que el UPSERT del hecho no dejara dimensiones
huérfanas, se pasó al modelo dimensional correcto:

- `ubicacion`: `UNIQUE NULLS NOT DISTINCT (pais, region, municipio)`
- `vehiculo`: `UNIQUE (tipo_vehiculo)`
- `condicion_climatica`: `UNIQUE NULLS NOT DISTINCT (latitud, longitud, fecha, hora)`
- `accidentes`: `clave_natural CHAR(32) NOT NULL UNIQUE`

Las dimensiones pasan a ser **tablas de lookup deduplicadas**. El loader hace
*get-or-create* con `INSERT ... ON CONFLICT (...) DO UPDATE ... RETURNING id`
(el `DO UPDATE` no-op permite que `RETURNING` devuelva el id tanto de filas nuevas
como existentes). `NULLS NOT DISTINCT` (PostgreSQL 15) trata los NULL como iguales
para que la deduplicación sea total.

**Efecto medido (muestra 10k/país):** `ubicacion` pasó de ~30.000 a **1.027**
filas; `vehiculo` a **1**.

---

## 4. UPSERT idempotente en ambos motores

- **PostgreSQL** (`load/loader_postgres.py` → `cargar_pais`):
  `INSERT ... ON CONFLICT (clave_natural) DO UPDATE SET ...`. Se preserva
  `id_clima` (NO se pisa) → **el enriquecimiento climático sobrevive a una
  recarga**. `RETURNING (xmax = 0)` distingue altas de modificaciones para el log.
- **MongoDB** (`load/loader_mongo.py` → `cargar_pais_mongo`):
  `bulk_write([ReplaceOne({clave_natural}, doc, upsert=True)])` + índice
  **único** `ix_clave_natural`.
- **Dedup intra-carga**: antes del UPSERT se hace `drop_duplicates(clave_natural)`
  para evitar el error de PostgreSQL *"ON CONFLICT ... cannot affect row a second
  time"* y reflejar duplicados reales del origen.
- **Enriquecimiento climático** (`enrich/enriquecer_clima.py`):
  `INSERT ... ON CONFLICT (lat,lon,fecha,hora) DO UPDATE` → re-ejecutable sin
  duplicar observaciones.
- **Rechazados** (`load/loader_postgres.py` → `cargar_rechazados`): se vacía antes
  de reinsertar → es un **log de la última corrida**, no crece entre ejecuciones.

---

## 5. Modo por defecto y flag `--rebuild`

| Invocación | Comportamiento |
|------------|----------------|
| `python etl/main.py` (default) | **UPSERT idempotente**: no borra nada, reconcilia por clave natural |
| `python etl/main.py --rebuild` | **TRUNCATE + recarga de cero** (reconstrucción completa) |
| `python etl/main_por_pais.py` / `--rebuild` | ídem, por el camino país-por-país (Brasil en chunks) |

Tras la carga SQL se **refrescan automáticamente las vistas materializadas**
`mv_acc_*` del dashboard (`refrescar_matviews`, best-effort).

---

## 6. Cambios por archivo

| Archivo | Cambio |
|---------|--------|
| `sql/init.sql` | `clave_natural CHAR(32) UNIQUE` en `accidentes`; `UNIQUE` en `ubicacion`, `vehiculo`, `condicion_climatica` |
| `etl/transform/transformer.py` | helpers `_concat_filas` (con `na_rep`) y `_md5_serie`; `clave_natural` en las 3 transformaciones |
| `etl/load/loader_postgres.py` | get-or-create de dimensiones; UPSERT de hechos por `clave_natural`; `refrescar_matviews`; `cargar_rechazados` idempotente; `limpiar_tablas` solo en `--rebuild` |
| `etl/load/loader_mongo.py` | `ReplaceOne(upsert=True)` por `clave_natural`; índice único; `clave_natural` en el documento |
| `etl/extract/extract_brasil_chunks.py` | `clave_natural` por chunk (`md5('2|'+num_acidente)`) |
| `etl/enrich/enriquecer_clima.py` | `guardar_clima` con `ON CONFLICT` (upsert) |
| `etl/cdc/cdc.py` | `clave_natural` en los registros sintéticos de simulación |
| `etl/main.py`, `etl/main_por_pais.py` | default UPSERT + flag `--rebuild` + refresh matviews |

---

## 7. Esquema nuevo (extracto)

```sql
CREATE TABLE proyecto.accidentes (
    id_accidente   SERIAL PRIMARY KEY,
    clave_natural  CHAR(32) NOT NULL,
    fecha          DATE NOT NULL CHECK (fecha <= CURRENT_DATE),
    ...
    CONSTRAINT uq_accidentes_clave UNIQUE (clave_natural)
);

CREATE TABLE proyecto.ubicacion (
    id_ubicacion SERIAL PRIMARY KEY,
    pais VARCHAR(50), region VARCHAR(100), municipio VARCHAR(100),
    CONSTRAINT uq_ubicacion_geo UNIQUE NULLS NOT DISTINCT (pais, region, municipio)
);

CREATE TABLE proyecto.vehiculo (
    id_vehiculo SERIAL PRIMARY KEY,
    tipo_vehiculo VARCHAR(100),
    CONSTRAINT uq_vehiculo_tipo UNIQUE (tipo_vehiculo)
);

CREATE TABLE proyecto.condicion_climatica (
    ...,
    CONSTRAINT uq_clima_punto_hora UNIQUE NULLS NOT DISTINCT (latitud, longitud, fecha, hora)
);
```

MongoDB: índice único `ix_clave_natural` sobre `clave_natural` en `accidentes`.

---

## 8. Evidencia de la prueba (muestra 10.000/país)

Se recreó el esquema limpio y se corrió el pipeline **dos veces seguidas con la
misma entrada**:

| Métrica | Run A (`--rebuild`) | Run B (UPSERT, sin borrar) |
|---------|---------------------|----------------------------|
| Uruguay | 9.994 **nuevos** | 0 nuevos / 9.994 **modificados** |
| Brasil  | 10.000 **nuevos** | 0 nuevos / 10.000 **modificados** |
| España  | 10.000 **nuevos** | 0 nuevos / 10.000 **modificados** |
| `accidentes` (PG) | 29.994 | **29.994** (sin crecer) |
| `ubicacion` (PG)  | 1.027 | **1.027** (sin crecer) |
| `vehiculo` (PG)   | 1 | **1** (sin crecer) |
| MongoDB docs | 29.994 | **29.994** (sin crecer) |
| claves distintas (PG=Mongo) | 29.994 | 29.994 (= total → 0 duplicados) |

**Conclusión:** la segunda corrida idéntica **no insertó ni un solo registro
nuevo** (todo cayó en "modificado") y los conteos quedaron **exactamente iguales**.
El pipeline es idempotente sin borrar. Uruguay carga 9.994 (no 10.000) porque el
hash de fila colapsa 6 duplicados reales del CSV de origen — comportamiento
correcto.

Q9 geoespacial verificado tras la carga: índice `2dsphere` operativo
(`$geoWithin`/`$geoNear`).

---

## 9. Limitaciones documentadas

- **España/Uruguay sin ID estable**: si la fuente re-publica una fila **corregida**
  (mismo accidente, un campo cambiado), el hash de fila cambia y se trata como
  **alta nueva**, no como actualización de la existente. Brasil no tiene este
  problema (`num_acidente`). Es una limitación de las fuentes, no del diseño.
- **SERIAL no se reinicia**: se usa `TRUNCATE ... CASCADE` (sin `RESTART IDENTITY`)
  porque `etl_user` (menor privilegio) no es dueño de las secuencias; los IDs
  surrogate pueden cambiar entre `--rebuild`, pero el contenido es idéntico.
- **Validador de MongoDB**: el `--rebuild` hace `drop()` de la colección, que
  pierde el validador de `init_mongo.js` (se vuelve a aplicar corriendo ese script
  o `collMod`). El UPSERT por defecto no dropea, así que conserva el validador.

---

## 10. Cómo reproducir

```bash
# (Re)crear esquema con las nuevas constraints:
docker exec -i siniestros_postgres psql -U siniestros_user -d siniestros_db \
    -c "DROP SCHEMA IF EXISTS proyecto CASCADE;"
for f in init 02_roles ddl_indicador_who vistas_dashboard; do
    docker exec -i siniestros_postgres psql -U siniestros_user -d siniestros_db \
        -v ON_ERROR_STOP=1 -f - < sql/$f.sql
done

# Prueba de idempotencia (muestra 10k/país):
APP_ENV=local ETL_MAX_ROWS=10000 python etl/main.py --rebuild   # Run A (baseline)
APP_ENV=local ETL_MAX_ROWS=10000 python etl/main.py             # Run B (UPSERT)
# Verificar que los conteos NO cambian entre A y B.

# Carga completa de producción (idempotente, sin borrar):
APP_ENV=local python etl/main_por_pais.py
```

---

*Documento de refactor. Complementa `docs/guia_reproduccion_server.md` (despliegue),
`docs/sesion_config_centralizada.md` (config.py) y `CLAUDE.md` (estado objetivo).*
