# Guía detallada de reproducción en el Servidor — Estandarización local ↔ server

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales · UTEC ITR Norte 2026**
**Equipo:** Lucas Pimentel · Víctor Uría · Boris Furtado
**Rama:** `feature/m7-dashboard`

> Objetivo: dejar el entorno del **Servidor Institucional UTEC** idéntico al
> **local de desarrollo** en todo lo que importa — **mismos usuarios, mismas
> contraseñas, mismos scripts** — de modo que la **única diferencia** entre
> ambos sea el archivo de perfil `config/.env.<APP_ENV>` (hosts de las BD y
> modo de conexión a Mongo). El código Python es **byte por byte el mismo**.

---

## 0. Modelo de estandarización (leer primero)

Todo se resuelve por **un único punto de configuración**: `config.py` (raíz del
repo). Cada script hace `from config import ...` y nunca arma cadenas de conexión
ni rutas absolutas por su cuenta. El entorno se elige con la variable `APP_ENV`:

| `APP_ENV`            | Perfil que carga      | Para qué                          |
|----------------------|-----------------------|-----------------------------------|
| `local` (por defecto)| `config/.env.local`   | Windows de desarrollo (Lucas)     |
| `server`             | `config/.env.server`  | Servidor UTEC (Linux, nativo)     |

Precedencia de variables (la **primera** definición gana, `override=False`):

```
variables del SISTEMA  >  config/.env.<APP_ENV>  >  config/.env
```

### Credenciales — IDÉNTICAS en local y server

| Componente            | Usuario          | Contraseña (valor real)      | Rol               |
|-----------------------|------------------|------------------------------|-------------------|
| PostgreSQL superuser  | `siniestros_user`| ver `.env` (`POSTGRES_PASSWORD`) | superusuario / init |
| PostgreSQL ETL        | `etl_user`       | ver `.env` (`PG_ETL_PASSWORD`)   | `etl_writer` (RW) |
| PostgreSQL dashboard  | `dashboard_user` | ver `.env` (`PG_DASHBOARD_PASSWORD`) | `lector` (RO) |
| PostgreSQL replicación| `replicator`     | ver `.env` (`REPLICATION_PASSWORD`)  | `REPLICATION` |
| MongoDB admin (init)  | `mongo_admin`    | ver `.env` (`MONGO_PASSWORD`)    | root              |
| MongoDB ETL           | `etl_mongo`      | ver `.env` (`MONGO_ETL_PASSWORD`)| `readWrite`       |
| MongoDB dashboard     | `dashboard_mongo`| ver `.env` (`MONGO_DASHBOARD_PASSWORD`) | `read`     |

> ⚠️ **Las contraseñas NO se documentan aquí a propósito** (este archivo SÍ se
> versiona). Los valores reales viven solo en los archivos **gitignored**: `.env`
> (raíz, docker-compose) y `config/.env.local` / `config/.env.server` (config.py).
> Son **dev-tier** (proyecto académico) e **idénticas** en local y server. Para un
> despliegue productivo real, rotar a secretos fuertes **solo** en esos `.env`; el
> código nunca cambia.
>
> **Estandarización:** los tres archivos `.env` comparten los mismos valores. Al
> preparar el server, copiar las contraseñas desde `config/.env.local` (o `.env`)
> a `config/.env.server`, manteniéndolas iguales.

### La ÚNICA diferencia local ↔ server

| Variable    | `local`                                             | `server`                                               |
|-------------|-----------------------------------------------------|--------------------------------------------------------|
| `PG_HOST`   | `localhost`                                         | host que resuelva al Primary (`localhost` si los puertos están publicados) |
| `MONGO_URI` | un nodo + `directConnection=true`                   | replica set completo (`mongodb,mongodb2,mongodb3` + `replicaSet=siniestros-rs`) |

**Por qué difiere Mongo:** en local el ETL corre **nativo en el host** y habla
con **un** nodo publicado en `localhost:27017`; sin `directConnection=true` el
driver intenta descubrir los nodos por sus nombres internos de Docker
(`mongodb`, `mongodb2`, `mongodb3`), que **no resuelven** fuera de la red de
contenedores. En el server, si el ETL corre dentro de la red de compose (o con
esos nombres en `/etc/hosts`), el URI de replica set completo funciona y aporta
**failover automático**.

---

## 1. Requisitos del servidor

- **SO:** Linux / **Ubuntu** (server institucional UTEC). Probado en local sobre Windows 11.
- **Entorno de trabajo:** **JupyterNotebook** — todos los comandos de esta guía se
  ejecutan desde su **terminal** (New → Terminal), no en celdas de notebook. El
  `export APP_ENV=server` y los `python etl/...` van en esa terminal bash.
- **Python 3.10+** (en local se validó con **3.13**; ver nota de `pyproj` en §6).
- **Docker + Docker Compose** (si las BD corren contenedorizadas) **o** PostgreSQL 15
  y MongoDB 6.0 nativos / institucionales.
- **Disco:** ≥ 15 GB libres (PostgreSQL llega a ~12 GB con 9,3 M registros).
- **RAM:** 8 GB mínimo, 16 GB recomendado (Brasil se carga en chunks de 200 K).

---

## 2. Clonar el repositorio

```bash
sudo mkdir -p /app && sudo chown "$USER" /app
git clone <URL_DEL_REPO> /app
cd /app
git checkout feature/m7-dashboard
```

> `config.py` resuelve `BASE_DIR = Path(__file__).resolve().parent`, así que el
> repo puede vivir en cualquier ruta; `/app` es solo la convención del server.

---

## 3. Crear los archivos `.env` (gitignored)

### 3.0 Información del server a recolectar PRIMERO

El server UTEC ya tiene PostgreSQL y MongoDB con **usuarios propios que difieren
de los de local**. Para completar `config/.env.server` y **estandarizar** (mismos
nombres y contraseñas que local) hay que recolectar:

- [ ] **PostgreSQL**: host/IP, puerto, nombre de la BD, y los **usuarios existentes**
      (nombre + contraseña) con sus roles (¿hay un superusuario para crear/renombrar
      usuarios?).
- [ ] **MongoDB**: host/IP, puerto, nombre de la BD/authSource, **usuarios existentes**
      (nombre + contraseña), y si es **nodo único** (→ `directConnection=true`) o
      **replica set** (→ URI con los nodos + `replicaSet=`).
- [ ] Acceso de **superusuario/admin** para alinear credenciales (crear `etl_user`/
      `etl_mongo`/`dashboard_user`/`dashboard_mongo` con las contraseñas de local,
      o cambiar las de los existentes).

> **Estandarización de usuarios (DECISIÓN tomada):**
> - **PostgreSQL → opción (a): crear los usuarios de local en el server.** Con el
>   superusuario `grp04` se corre `sql/02_roles.sql` (ver §14), que crea
>   `etl_user`/`dashboard_user` + roles `etl_writer`/`lector`/`admin_siniestros` con
>   las **mismas contraseñas que local**. Así `config/.env.server` (PG) es idéntico
>   a `config/.env.local` salvo host/puerto/BD.
> - **MongoDB → no se puede alinear**: el cluster no permite crear usuarios con las
>   credenciales disponibles, así que Mongo usa el usuario institucional `grp04`
>   sobre `grp04db`. Esa es la única divergencia real de credenciales.

---

Hay **dos** archivos `.env` con propósitos distintos:

1. **`/app/.env`** (raíz) — lo consume **docker-compose** para sustituir
   `${VARIABLES}` al levantar contenedores.
2. **`/app/config/.env.server`** — lo consume **config.py** (vía python-dotenv)
   cuando `APP_ENV=server`, para la ejecución **nativa** de ETL/tests/dashboard.

```bash
# 1) .env de docker-compose (raíz)
cp .env.example .env        # luego completar credenciales (ver tabla §0)

# 2) perfil server de config.py
cp config/.env.example config/.env.server   # ya viene completado en esta rama
```

> En esta rama `config/.env.server` **ya está completado** con las credenciales
> estandarizadas. Verificar únicamente que `PG_HOST` y `MONGO_URI` coincidan con
> cómo el server expone las BD (ver §0, tabla "única diferencia").

---

## 4. Levantar las bases de datos

### Opción A — Docker Compose (recomendada, igual que en local)

```bash
# 1. Postgres primary + los 3 nodos Mongo
docker compose up -d postgres mongodb mongodb2 mongodb3
# esperar ~30 s a que estén healthy

# 2. Inicializar el replica set Mongo + usuarios + índices (one-shot)
docker compose up -d mongo-setup

# 3. Standby PostgreSQL (replicación WAL streaming)
docker compose up -d postgres_standby
```

Esto crea automáticamente (vía los volúmenes montados en `docker-compose.yml`):

- **PostgreSQL:** esquema `proyecto` + 6 entidades (`sql/init.sql`), roles y
  usuarios (`sql/02_roles.sql`).
- **MongoDB:** validador + índices (`mongo/init_mongo.js`), usuarios
  (`mongo/02_usuarios.js`), replica set (`config/mongo-rs-init.js`).

### Opción B — PostgreSQL / MongoDB nativos en el server

```bash
# PostgreSQL: como superusuario (orden importa)
psql -U siniestros_user -d siniestros_db -f sql/init.sql            # esquema + clave_natural + UNIQUE
psql -U siniestros_user -d siniestros_db -f sql/02_roles.sql        # roles/usuarios
psql -U siniestros_user -d siniestros_db -f sql/ddl_indicador_who.sql
psql -U siniestros_user -d siniestros_db -f sql/vistas_dashboard.sql  # matviews mv_acc_* (dueño: etl_writer)

# MongoDB: como mongo_admin
mongosh -u mongo_admin -p "$MONGO_PASSWORD" --authenticationDatabase admin \
        mongo/init_mongo.js
mongosh -u mongo_admin -p "$MONGO_PASSWORD" --authenticationDatabase admin \
        mongo/02_usuarios.js
```

> **Modelo de idempotencia** (ver `docs/refactor_idempotencia.md`): `sql/init.sql`
> ya define `accidentes.clave_natural` + las `UNIQUE` de dimensiones que habilitan
> el UPSERT. Si el server tenía un esquema viejo (sin esas constraints), recrearlo:
> `psql -U siniestros_user -d siniestros_db -c "DROP SCHEMA IF EXISTS proyecto CASCADE;"`
> y volver a aplicar los 4 scripts en orden.

En este caso, en `config/.env.server` poner `PG_HOST=localhost` y un `MONGO_URI`
acorde a la topología real (replica set o nodo único con `directConnection`).

---

## 5. Colocar los datasets crudos

Copiar a `/app/data/raw/` (no se versionan):

```
uru_siniestros_unificado.csv               # UNASEV  (UY)
Acidentes_DadosAbertos_20260412_Brasil.csv # RENAEST (BR) — ~2.5 GB
espana_unificado.csv                       # DGT     (ES)
EE6F72A_ALL_LATEST_WHO.csv                 # WHO GHO (enriquecimiento)
```

---

## 6. Instalar dependencias Python (ejecución nativa)

```bash
cd /app
python -m venv .venv && source .venv/bin/activate   # recomendado
pip install -r etl/requirements.txt
```

> **Nota `pyproj` en Python 3.13:** `etl/requirements.txt` fija `pyproj==3.6.1`,
> que **no tiene wheels para Python 3.13** (falla al compilar). En 3.13 instalar
> `pyproj>=3.7` (p. ej. `pip install "pyproj>=3.7"`). En Python ≤ 3.12 el pin
> original funciona. (Lo necesita el transform de Uruguay: UTM 21S → WGS84.)

---

## 7. Ejecutar el ETL

Exportar el perfil **una vez por shell**:

```bash
export APP_ENV=server
```

> **Idempotencia (modelo nuevo, ver `docs/refactor_idempotencia.md`):** por
> defecto el ETL hace **UPSERT por clave natural** — NO borra nada y reconcilia.
> Re-ejecutarlo N veces deja el mismo estado final (0 duplicados). El flag
> `--rebuild` fuerza `TRUNCATE`+recarga de cero.

### 7.1 Carga completa (producción)

```bash
# Primera carga del server (DB recién creada) — reconstrucción de cero:
python etl/main_por_pais.py --rebuild

# Cargas posteriores (incremental/re-sincronización idempotente, sin borrar):
python etl/main_por_pais.py
```

`main_por_pais.py` procesa país por país y Brasil en chunks (evita OOM con 8,4 M
filas). Tiempo estimado: Uruguay ~5 min · España ~8 min · Brasil ~60 min · **~75 min**.
Al terminar refresca las matviews `mv_acc_*` automáticamente.

### 7.2 Prueba rápida con muestra de 10 000 filas por país

Útil para validar `config.py` + el pipeline de punta a punta sin cargar todo:

```bash
ETL_MAX_ROWS=10000 python etl/main.py --rebuild   # baseline limpio
ETL_MAX_ROWS=10000 python etl/main.py             # 2ª corrida = idempotente (0 nuevos)
```

> `ETL_MAX_ROWS` se lee en `config.py` y lo respetan **las tres** fuentes,
> incluido el lector en chunks de Brasil. `ETL_MAX_ROWS=0` (o sin definir) = sin
> límite. Correr dos veces y verificar que los conteos NO cambian demuestra la
> idempotencia (ver §11).

### 7.3 Windows / consola con emojis

Los scripts imprimen emojis. En Windows, forzar UTF-8 para evitar
`UnicodeEncodeError`:

```bash
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 ETL_MAX_ROWS=10000 python etl/main.py
```

---

## 8. Enriquecimiento y post-carga

```bash
export APP_ENV=server
python etl/cargar_indicador_who.py     # indicador WHO alcohol (SA_0000001688)
python etl/geocode/geocodificar_espana.py   # centroides de provincia (ES)
python etl/enrich/enriquecer_clima.py  # Open-Meteo (sleep 0.5 s por llamada)
```

---

## 9. Tests

```bash
export APP_ENV=server
pip install pytest
pytest tests/ -v
```

Los tests están actualizados al **modelo nuevo** (clave_natural, dimensiones
deduplicadas, idempotencia por UPSERT): verifican unicidad/completitud de
`clave_natural` (PG y Mongo), idempotencia por UPSERT (corre el lote 2× y
comprueba que no duplica) y el resto de las 4 dimensiones DAMA.

- **Sobre la muestra de 10k/país** (validación local/server): **44 passed,
  11 skipped** — los 11 skips son los tests de **volumen de producción**
  (≥ 8 M) y los `cdc_control` de producción, que se saltan solos cuando la BD
  no tiene el volumen full.
- **Sobre la carga full de producción**: además pasan los tests de volumen
  (Brasil ≥ 7 M, etc.); los skips se reducen a los `cdc_control` si esa tabla
  no está poblada por una corrida de CDC.

---

## 10. Dashboard

### Docker (igual que en local)

```bash
docker compose up -d dashboard
# http://<server>:8501
```

> **Caveat Docker:** los build contexts de `etl` y `dashboard` son `./etl` y
> `./dashboard`, que NO incluyen `config.py` (raíz). `docker-compose.yml` ya lo
> resuelve **montando** `./config.py:/app/config.py:ro` en ambos servicios. Si se
> reconstruyen las imágenes, ese montaje mantiene operativo `from config import`.

### Nativo

```bash
export APP_ENV=server
streamlit run dashboard/app.py --server.port 8501
```

---

## 11. Verificación post-carga

```sql
-- PostgreSQL: volumen por país
SELECT u.pais, COUNT(*) AS total
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
GROUP BY u.pais ORDER BY total DESC;
-- Producción esperada: Brasil 8.371.800 · España 670.418 · Uruguay 224.694
```

```javascript
// MongoDB: conteo por país
db.accidentes.aggregate([
  { $group: { _id: "$pais", total: { $sum: 1 } } },
  { $sort: { total: -1 } }
]);
```

**Verificar idempotencia** (correr el ETL 2× y comprobar que NO crece):

```sql
-- Antes y después de re-ejecutar `python etl/main_por_pais.py` (sin --rebuild):
SELECT COUNT(*) FROM proyecto.accidentes;                 -- debe ser idéntico
SELECT COUNT(*) = COUNT(DISTINCT clave_natural) AS sin_duplicados
FROM proyecto.accidentes;                                  -- debe ser TRUE
```
En la 2ª corrida el log del ETL muestra `0 nuevos / N modificados` por país.

> **Gotcha `/dev/shm`:** si PostgreSQL corre en Docker, las **agregaciones
> grandes** pueden fallar con `could not resize shared memory segment ... No
> space left on device` (workers paralelos sobre el `/dev/shm` de 64 MB del
> contenedor). Mitigación por sesión: `SET max_parallel_workers_per_gather = 0;`
> (ya aplicado en `enriquecer_clima.py`). Solución permanente: agregar
> `shm_size: 1gb` al servicio `postgres` en `docker-compose.yml`.

---

## 12. Failover (resumen)

- **PostgreSQL:** ante caída del Primary, editar **solo** `config/.env.server` →
  `PG_HOST=postgres_standby`, y reiniciar ETL/dashboard. El código no se toca
  (la conexión se arma en `config.get_pg_conn()` a partir de `PG_HOST`).
- **MongoDB:** failover **automático** por quórum del replica set; con el
  `MONGO_URI` de los 3 nodos (perfil server) el driver redescubre el Primary sin
  cambios manuales.

---

## 13. Troubleshooting (lo encontrado al estandarizar)

| Síntoma | Causa | Solución |
|---|---|---|
| `ModuleNotFoundError: config` dentro del contenedor | `config.py` fuera del build context | montaje `./config.py:/app/config.py:ro` (ya en compose para `etl` y `dashboard`) |
| Mongo `ServerSelectionTimeoutError: mongodb:27017 getaddrinfo failed` (nativo) | el driver descubre nombres internos del replica set | usar `directConnection=true` (perfil `local`) o que los nombres resuelvan (perfil `server`) |
| `pyproj` no instala en Python 3.13 | el pin `3.6.1` no tiene wheels para 3.13 | `pip install "pyproj>=3.7"` |
| `UnicodeEncodeError` al imprimir emojis (Windows) | stdout en cp1252 | `PYTHONUTF8=1 PYTHONIOENCODING=utf-8` |
| `could not resize shared memory segment` | `/dev/shm` de 64 MB en el contenedor PG | `SET max_parallel_workers_per_gather=0` o `shm_size: 1gb` |
| OOM al cargar Brasil | 8,4 M filas en memoria | usar `main_por_pais.py`; si persiste, bajar `chunk_size` a 100000 |
| `must be owner of materialized view` al refrescar | matview de otro dueño | `sql/vistas_dashboard.sql` ya las hace `OWNER TO etl_writer` (reaplicarlo) |
| `null value in column "clave_natural"` | esquema viejo o transform desactualizado | recrear esquema (§4 Opción B) con `sql/init.sql` actual |

---

## 14. Runbook — desplegar el modelo nuevo en el server UTEC (`grp04db`)

> Contexto: BD única `grp04db`, host `10.200.245.40`, PG `:15435`, Mongo `:27024`,
> esquema `proyecto`. **Decisiones del equipo:**
> 1. **Alinear usuarios PG a los de local** — con el superusuario `grp04` se corre
>    `sql/02_roles.sql`, que crea los MISMOS roles/usuarios que local
>    (`etl_user`/`dashboard_user` + roles `etl_writer`/`lector`/`admin_siniestros`).
>    Así `config/.env.server` (PG) queda idéntico a local salvo host/puerto/BD.
> 2. **Recrear el esquema + recargar** (la BD tenía el modelo viejo sin `clave_natural`).
> 3. **MongoDB sigue con `grp04`** (no se pueden crear usuarios en el cluster).
>
> Todo desde la **terminal de JupyterNotebook**.

**Credenciales del superusuario** (no se versionan; sacalas de tus notas):
```bash
cd /app && export APP_ENV=server
export PGPASSWORD='<clave de grp04>'      # superusuario PG del server (grp04)
PSQL="psql -h 10.200.245.40 -p 15435 -U grp04 -d grp04db -v ON_ERROR_STOP=1"
```

**Paso 0 — (recomendado) backup del esquema viejo antes de dropear:**
```bash
pg_dump -h 10.200.245.40 -p 15435 -U grp04 -d grp04db -n proyecto \
  -f /app/backup_proyecto_viejo_$(date +%Y%m%d).sql
```

**Paso 1 — verificar conexión** (ver snippet de §"Verificá la conexión").

**Paso 2 — recrear esquema + usuarios/roles de local + matviews (como `grp04`):**
```bash
$PSQL -c "DROP SCHEMA IF EXISTS proyecto CASCADE;"
$PSQL -f sql/init.sql                          # esquema + clave_natural + UNIQUE
$PSQL -v dbname=grp04db -f sql/02_roles.sql    # crea etl_user/dashboard_user + roles (claves de local) y GRANTs
$PSQL -f sql/ddl_indicador_who.sql             # tabla WHO
$PSQL -f sql/vistas_dashboard.sql              # matviews (owner etl_writer — ya creado por 02_roles)
unset PGPASSWORD
```
> Si `02_roles.sql` aborta en el bloque `replicator` (requiere superusuario real y
> NO se usa en el server), comentá ese bloque y re-corré; el resto es idempotente.
> Como creamos los roles de local, `vistas_dashboard.sql` corre con sus defaults
> (`etl_writer`/`lector`) — sin `-v`.

**Paso 3 — deps Python** (si falta; `pyproj>=3.7` en Py3.13, §6) y **datos crudos** en `/app/data/raw/` (§5).

**Paso 4 — carga full idempotente** (como `etl_user`, vía `.env.server`):
```bash
export APP_ENV=server
python etl/main_por_pais.py --rebuild   # TRUNCATE (vacío) + drop colección Mongo + carga + refresh matviews
```
~75 min (Brasil en chunks). El ETL conecta con `etl_user` (no `grp04`).

**Paso 5 — enriquecimiento y post-carga** (§8): WHO, geocodificación España, clima.

**Paso 6 — verificación** (§11): conteos por país + idempotencia (correr
`python etl/main_por_pais.py` SIN `--rebuild` y comprobar que los conteos NO crecen).

**Notas/Fallbacks del server:**
- Mongo: `--rebuild` dropea `grp04db.accidentes` (`grp04` es su dueño → OK) y recrea
  el índice único `clave_natural`. Si por permisos `etl_user` no pudiera `TRUNCATE`
  en PG, usar el camino sin `--rebuild` (el esquema recién creado está vacío) y
  dropear la colección Mongo una vez: `mongosh "<MONGO_URI>" --eval "db.accidentes.drop()"`.
- `test_idempotencia` (Mongo) usa `authSource=admin`; en el server (`grp04` solo en
  `grp04db`) ese test fallará/omitirá — esperado.
- El dashboard del server lee como `dashboard_user` (rol `lector`) las matviews que
  el ETL refresca automáticamente.

---

*Guía de despliegue/estandarización. Complementa `README.md` (operación local),
`docs/sesion_config_centralizada.md` (diseño de `config.py`),
`docs/refactor_idempotencia.md` (modelo UPSERT/idempotencia) y `CLAUDE.md`
(estado objetivo).*
