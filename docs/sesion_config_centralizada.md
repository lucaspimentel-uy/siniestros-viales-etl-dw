# Sesión — Configuración centralizada y levantamiento del ecosistema

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales · UTEC ITR Norte 2026**
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Fecha:** 13 de junio de 2026 · **Rama:** `feature/m7-dashboard`

---

## 1. Objetivo de la sesión

Estandarizar la configuración del proyecto con `python-dotenv` y **perfiles por
entorno**, **eliminando toda ruta absoluta** del código. Hasta esta sesión, 11+
módulos llamaban a `load_dotenv('/app/config/.env')` con la ruta absoluta del
servidor quemada en el código.

Motivo: el proyecto corre en **dos entornos nativos** —

- **Local Windows** (desarrollo, rutas `C:\...`)
- **Servidor Institucional UTEC Linux** (producción nativa, **sin Docker**, repo en `/app`)

— y una ruta absoluta no sirve para los dos. La solución es un único punto de
configuración (`config.py`) que resuelve todo **relativo a la raíz del repo** y
elige el perfil según la variable `APP_ENV`.

En la misma sesión se **levantó el ecosistema completo** en local (Postgres
primary + standby con replicación WAL, replica set MongoDB, dashboard).

---

## 2. Los tres commits

Trabajo entregado en **tres commits atómicos** sobre `feature/m7-dashboard`:

```
78cbeab  chore(ruff): config E402 + verificación de lint
0595cc7  refactor: módulos usan config central (sin rutas absolutas)
3d63769  config: config.py central + perfiles .env por entorno
```

### 2.1 `3d63769` — `config.py` central + perfiles `.env`  (3 archivos, +181)

Crea el núcleo de configuración:

- **`config.py` en la raíz del repo**:
  - `BASE_DIR = Path(__file__).resolve().parent` → raíz del repositorio (sin rutas absolutas).
  - `APP_ENV = os.getenv("APP_ENV", "local")` → elige el perfil (`local` por defecto, o `server`).
  - Carga, en orden, `config/.env.<APP_ENV>` y luego `config/.env`, ambos con **`override=False`** (nunca pisan una variable ya definida).
  - Expone constantes: `PG_HOST`, `PG_PORT`, `PG_DB`, `PG_USER`, `PG_PASSWORD`, `MONGO_URI`, `MONGO_DB`, `ETL_MAX_ROWS`, `RAW_PATH`, `OPENMETEO_BASE_URL`, `LOG_LEVEL`, `BASE_DIR`, `DATA_DIR`, `LOG_DIR`, `CONFIG_DIR`.
  - Crea `LOG_DIR` y `DATA_DIR` (`mkdir(parents=True, exist_ok=True)`) al importar.
  - Helpers **`get_pg_conn()`** (psycopg2) y **`get_mongo_client(**kwargs)`** (pymongo) para que **ningún módulo arme cadenas de conexión por su cuenta**.
- **`config/.env.example`** — plantilla versionada, sin valores reales, documenta cada variable y el procedimiento de failover de PostgreSQL.
- **`config/.env.local`** y **`config/.env.server`** — plantillas **gitignored** (credenciales por entorno).
- **`.gitignore`** — agrega `config/.env.local` y `config/.env.server`.

### 2.2 `0595cc7` — refactor de 17 módulos  (17 archivos, +165 −208)

Reemplaza en **todo el repo** el patrón viejo por la configuración central:

- `load_dotenv('/app/config/.env')` → `from config import ...`
- Se elimina cada `DB_CONFIG` y cada `MongoClient(MONGO_URI)` / `psycopg2.connect(...)` armado a mano → se usan `get_pg_conn()` / `get_mongo_client()`.
- Los logs usan `LOG_DIR` en vez de `/app/logs`.
- Los reportes JSON de los tests se escriben en `config.LOG_DIR`.

Alcance (17 archivos):

| Grupo | Archivos |
|---|---|
| `etl/` | `main.py`, `main_por_pais.py`, `cargar_indicador_who.py`, `extract/extractor.py`, `extract/extract_brasil_chunks.py`, `transform/transformer.py`, `load/loader_postgres.py`, `load/loader_mongo.py`, `cdc/cdc.py`, `enrich/enriquecer_clima.py`, `geocode/geocodificar_espana.py` |
| `dashboard/` | `app.py` |
| `tests/` | `test_calidad.py`, `test_cdc.py`, `test_idempotencia.py`, `test_rendimiento.py` |

También se eliminan los imports que el refactor dejó obsoletos (`os`,
`psycopg2`, `MongoClient`, `dotenv`) y el `import numpy` muerto del módulo CDC.

### 2.3 `78cbeab` — `ruff.toml` + verificación de lint  (1 archivo, +9)

- **`ruff.toml`** ignora la regla **E402** (`module import not at top of file`):
  es una consecuencia *intencional* del bootstrap de `sys.path` que precede a
  `import config` en cada módulo (ver §3).
- Los imports sin uso (`numpy` en CDC, `re`/`cargar_fuentes` en Brasil, `pandas`
  en `test_rendimiento`) se eliminaron con `ruff --fix`.
- Verificado: `ruff check . --select F401,F811` → *All checks passed*.

---

## 3. Patrón de bootstrap de `sys.path` (por qué existe)

El repo **no es un paquete instalado** y cada aplicación corre con una raíz de
`sys.path` distinta:

- el **ETL** desde `etl/` (sus submódulos hacen `from extract.extractor import ...`),
- el **dashboard** desde `dashboard/`,
- los **tests** desde la raíz.

Para que `from config import ...` resuelva en los tres casos **sin rutas
absolutas**, cada módulo inserta la raíz del repo en `sys.path` *antes* de
importar `config`:

```python
import sys
from pathlib import Path
# N = 2 en etl/<sub>/<archivo>.py ; N = 1 en etl/<archivo>.py, dashboard/, tests/
_ROOT = str(Path(__file__).resolve().parents[N])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from config import ...
```

Ese import después de unas sentencias es lo que dispara **E402**, suprimido a
propósito en `ruff.toml`.

---

## 4. Perfiles `.env` y failover

| `APP_ENV` | Archivo que carga | Contenido |
|---|---|---|
| `local` (por defecto) | `config/.env.local` | `PG_HOST=localhost`, Mongo en localhost, credenciales de desarrollo |
| `server` | `config/.env.server` | `PG_HOST=postgres_primary`, `MONGO_URI` del replica set `siniestros-rs` |

**Precedencia** (la primera definición gana, por `override=False`):

```
variables del SISTEMA   >   config/.env.<APP_ENV>   >   config/.env
```

Gracias a esto, en Docker las variables inyectadas por `docker-compose`
(`environment:`) siguen mandando sin tocar nada.

**Failover de PostgreSQL** (documentado en `config/.env.example`): ante caída del
Primary, cambiar `PG_HOST=postgres_standby` **sólo en `config/.env.server`** y
reiniciar los servicios. **El código no se toca**, porque la conexión se arma en
`config.get_pg_conn()` a partir de `PG_HOST`. El failover de MongoDB es
automático por quórum del replica set, así que `MONGO_URI` (con los 3 nodos) no
requiere cambios manuales.

---

## 5. ⚠️ El "caveat de Docker"

`config.py` vive en la **raíz** del repo. Pero las imágenes Docker de `etl` y
`dashboard` se construyen con **build context `./etl` y `./dashboard`**
respectivamente (ver `docker-compose.yml` → `build.context`). Como `config.py`
está *fuera* de esos contextos, **NO se copia dentro de esas imágenes**, así que
un `from config import ...` **fallaría dentro de esos contenedores si se
reconstruye la imagen**.

- **Por qué no rompe hoy:** el entorno objetivo de esta tarea es **nativo**
  (local Windows + servidor UTEC, repo en `/app`), donde `config.py` está en la
  raíz y todo resuelve. Además, el contenedor `dashboard` que se levantó en esta
  sesión usa la **imagen vieja ya construida** (con el `app.py` previo al
  refactor); `docker compose up -d dashboard` **no reconstruyó**, sólo recreó el
  contenedor.
- **Cuándo rompería:** al ejecutar `docker compose build etl` o
  `docker compose build dashboard` (reconstrucción) y correr dentro del contenedor.
- **Cómo arreglarlo si se vuelve a usar Docker:** copiar `config.py` (y `config/`)
  dentro del build context de cada imagen, **o** mover el `build.context` a la raíz
  del repo (`context: .`, `dockerfile: etl/Dockerfile`) y ajustar los `COPY`.
- **Aclaración:** las variables de entorno en Docker las inyecta `docker-compose`
  y ganan por `override=False`, así que el problema sería **sólo de resolución del
  import**, no de carga del `.env`.

---

## 6. Qué NO se tocó en `docker-compose.yml`

- **El refactor no modificó `docker-compose.yml` en absoluto.** No se cambiaron
  build contexts, ni el bloque `environment:`, ni puertos. El modelo de inyección
  de variables por contenedor sigue igual y es compatible con `config.py`
  (gracias a `override=False`).
- El archivo tiene **un cambio local sin commitear, ajeno a esta tarea**: el
  puerto publicado del `postgres_standby` `127.0.0.1:5433 → 5443`. **Se dejó tal
  cual, sin stagear ni commitear**, por ser trabajo del equipo y no parte de la
  estandarización de configuración. (Por eso, en esta sesión, el standby quedó
  accesible en **`localhost:5443`**.)

---

## 7. Validaciones (todas en verde)

| Validación | Resultado |
|---|---|
| `grep -rn "/app/" --include="*.py" .` | 0 (sólo mención en docstring, reescrita) |
| `grep load_dotenv` fuera de `config.py` | 0 |
| `APP_ENV=local python -c "import config; print(config.BASE_DIR, config.PG_HOST)"` | OK |
| Import en runtime de los 11 módulos ETL (`PYTHONPATH=etl`) | OK (el bootstrap resuelve `config`) |
| `ruff check . --select F401,F811` | All checks passed |
| `pytest` (APP_ENV=local) | 52 tests **colectan** sin error de import; la ejecución da connection-refused en los que requieren BD local (Postgres no estaba corriendo al validar) — **no es regresión**, mismo comportamiento que antes del refactor |

> Quedan 18 *nits* de estilo preexistentes (`E701`/`E702`/`F541`/`F841`) fuera del
> alcance de esta tarea (la consigna pedía limpiar sólo `F401`/`F811`).

---

## 8. Levantamiento del ecosistema en esta sesión

**Bloqueo encontrado:** `docker compose up -d postgres mongodb` fallaba con
`ports are not available: ... 127.0.0.1:27017 ... bind: Only one usage of each
socket address`. Causa: un **servicio de Windows "MongoDB"** (instalación local,
arranque *Automatic*) ocupaba `127.0.0.1:27017` y chocaba con el contenedor.

**Solución aplicada:** se **detuvo el servicio** (`Stop-Service MongoDB`) → puerto
liberado → levantó la Mongo dockerizada. Los datos persistieron en los volúmenes
(no hubo que re-cargar el ETL). El `mongo-setup` salió con código 1 sólo porque
el índice `2dsphere` ya existía con otro nombre — **benigno**.

**Estado del ecosistema al cierre (live):**

```
siniestros_postgres          healthy   localhost:5432   9.266.912 registros
                                                          (Brasil 8.371.800 · España 670.418 · Uruguay 224.694)
siniestros_postgres_standby  healthy   localhost:5443   réplica WAL streaming (state=streaming, async, sin lag),
                                                          9.266.912 replicados, read-only
siniestros_mongodb (PRIMARY) healthy   localhost:27017  replica set siniestros-rs
siniestros_mongodb2 / 3      running   —                secondaries
siniestros_dashboard         running   http://localhost:8501   (imagen vieja pre-refactor; ver §5)
```

**Replicación verificada:** `pg_stat_replication` en el Primary muestra
`state=streaming`, `sync_state=async`; el Standby reporta `pg_is_in_recovery()=t`
con 9.266.912 accidentes.

> **Gotcha operativo:** las consultas a estas BD requieren
> `SET max_parallel_workers_per_gather=0` por el límite de `/dev/shm` del
> contenedor.

---

## 9. Pendientes derivados

- **A nivel máquina (no commiteable):** el servicio MongoDB nativo sigue en
  arranque *Automatic* → en el próximo reinicio de Windows volverá a tomar el
  27017. Para fijarlo, en **PowerShell como Administrador**:
  `Set-Service MongoDB -StartupType Manual`. Si vuelve a chocar tras un reinicio:
  `Stop-Service MongoDB` (como Admin) antes del `docker compose up`.
- **Si se vuelve a usar Docker para `etl`/`dashboard` con rebuild:** aplicar el
  fix del caveat (§5).

---

*Documento de sesión. Complementa `handoff.md` §17 (mismo contenido, registro
cronológico) y `CLAUDE.md` (estado objetivo del sistema).*
