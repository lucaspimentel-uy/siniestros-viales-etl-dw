# Replicación, Sharding y Seguridad — Documentación técnica
**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales**
**UTEC ITR Norte 2026 | Lucas Pimentel · Víctor Uría · Boris Furtado**

---

## 1. Replicación PostgreSQL — WAL Streaming

### 1.1 Arquitectura

```
┌─────────────────────────┐   WAL Streaming   ┌──────────────────────────┐
│   postgres (PRIMARY)    │ ──────────────────▶│  postgres_standby        │
│   puerto: 127.0.0.1:5432│   replicator user  │  puerto: 127.0.0.1:5433  │
│   lectura + escritura   │                    │  solo lectura (hot standby)│
└─────────────────────────┘                    └──────────────────────────┘
```

**Failover:** manual. En caso de caída del primary, cambiar `PG_HOST=postgres_standby` en `.env` y reiniciar el servicio ETL/dashboard.

### 1.2 Configuración

**`config/postgresql.conf` (Primary):**

```
wal_level = replica          -- habilita WAL replication
max_wal_senders = 3          -- max conexiones de standby simultáneas
wal_keep_size = 256MB        -- WAL conservado para reconexión del standby
hot_standby = on             -- permite consultas SELECT en el standby
```

**`config/pg_hba.conf`:**

```
# Solo acepta replicación desde red Docker interna (172.16.0.0/12)
host  replication  replicator  172.16.0.0/12  scram-sha-256
```

**`config/init-standby.sh` (Standby entrypoint):**
1. Espera que el primary responda (pg_isready)
2. Ejecuta `pg_basebackup -R -Xs` — clona los datos y genera `standby.signal` + `primary_conninfo` automáticamente
3. Arranca PostgreSQL en modo `hot_standby`

### 1.3 Usuario de replicación

```sql
CREATE USER replicator
    WITH PASSWORD 'Repl1c4t0r_2026!'
    REPLICATION LOGIN
    CONNECTION LIMIT 3;
```

Definido en `sql/02_roles.sql`. No tiene acceso al esquema `proyecto`.

### 1.4 Verificación

```sql
-- En el PRIMARY (puerto 5432)
SELECT client_addr, state, sent_lsn, replay_lsn, sync_state
FROM pg_stat_replication;
-- Resultado esperado: 1 fila, state = 'streaming'

-- En el STANDBY (puerto 5433)
SELECT pg_is_in_recovery();  -- debe retornar TRUE
-- Intentar una escritura (debe fallar):
INSERT INTO proyecto.ubicacion(pais) VALUES('test');
-- ERROR: cannot execute INSERT in a read-only transaction
```

---

## 2. Replica Set MongoDB

### 2.1 Arquitectura (3 nodos)

```
┌─────────────────────┐
│  mongodb (PRIMARY)  │◀── escrituras + lecturas
│  puerto: 127.0.0.1  │
│  :27017             │
└─────────┬───────────┘
          │  siniestros-rs
    ┌─────┴──────┐
    ▼            ▼
┌──────────┐  ┌──────────┐
│ mongodb2 │  │ mongodb3 │
│SECONDARY │  │ ARBITER  │
│ (datos)  │  │(solo voto│
│ interno  │  │ sin datos)│
└──────────┘  └──────────┘
```

**Failover automático por quórum:** si el PRIMARY cae, el SECONDARY se convierte en nuevo PRIMARY en ~10 segundos (3 votantes: PRIMARY=2 votos, SECONDARY=1 voto, ARBITER=1 voto → quórum = 2).

### 2.2 Configuración

**`config/mongod.conf` (compartido por los 3 nodos):**

```yaml
replication:
  replSetName: "siniestros-rs"
security:
  authorization: enabled
  keyFile: /tmp/mongod-keyfile    # auth inter-nodos
storage:
  wiredTiger:
    engineConfig:
      cacheSizeGB: 0.5
```

**`config/keyfile`:** string base64 compartido por los 3 nodos. Garantiza que solo los nodos autorizados pueden unirse al Replica Set.

**`config/mongo-entrypoint.sh`:** copia el keyfile a `/tmp/mongod-keyfile` con `chmod 400` antes de arrancar mongod. Resuelve la limitación de permisos de archivos en Docker Desktop/Windows.

### 2.3 Inicialización (`config/mongo-rs-init.js`)

Ejecutado por el servicio `mongo-setup` (one-shot). Pasos:

1. `rs.initiate()` con los 3 miembros
2. Espera la elección del PRIMARY (hasta 60s)
3. Crea la colección `accidentes` con el schema validador
4. Crea los 4 índices: `2dsphere`, `pais+fecha`, `gravedad`, `tipo_accidente`
5. Crea los usuarios `etl_mongo` (readWrite) y `dashboard_mongo` (read)

### 2.4 Conexión con Replica Set

Los clientes Python (pymongo) se conectan con la URI que incluye los 3 hosts y el nombre del Replica Set:

```
mongodb://etl_mongo:...@mongodb:27017,mongodb2:27017,mongodb3:27017/?authSource=siniestros_nosql&replicaSet=siniestros-rs
```

pymongo detecta automáticamente quién es el PRIMARY y redirige escrituras/lecturas.

### 2.5 Verificación

```javascript
// Estado del Replica Set
rs.status()
// Resultado esperado:
// { members: [
//   { name: "mongodb:27017",  stateStr: "PRIMARY"   },
//   { name: "mongodb2:27017", stateStr: "SECONDARY" },
//   { name: "mongodb3:27017", stateStr: "ARBITER"   }
// ]}

// Lag de replicación (debe ser ~0)
rs.printSecondaryReplicationInfo()

// Test de failover (solo demo):
// docker stop siniestros_mongodb
// → mongodb2 se convierte en PRIMARY en ~10s
// docker start siniestros_mongodb
// → siniestros_mongodb vuelve como SECONDARY
```

---

## 3. Sharding MongoDB — Diseño

### 3.1 Estado actual

**No activado.** CLAUDE.md §9 Brecha 8 lo clasifica como diseño futuro. El volumen actual (~9.3M registros) no justifica la complejidad de una arquitectura sharded. Los comandos listos para ejecutar están en `config/sharding-commands.js`.

### 3.2 Diseño de la Shard Key

```javascript
sh.shardCollection(
  "siniestros_nosql.accidentes",
  { "ubicacion.pais": 1, "_id": "hashed" }
)
```

**Justificación del diseño:**

| Componente | Rol | Motivo |
|---|---|---|
| `ubicacion.pais: 1` | Data locality | Queries Q1–Q10 filtran por país. Co-localizar datos del mismo país en el mismo shard minimiza scatter-gather cross-shard |
| `_id: "hashed"` | Distribución uniforme | Brasil concentra ~89% del volumen. Sin el componente hashed, todos los documentos de Brasil irían al mismo shard (hot shard). El hash sobre `_id` distribuye las inserciones de Brasil uniformemente entre shards |

**Limitación documentada:** el índice `2dsphere` sobre `ubicacion.coordenadas` (Q9) es compatible con sharding pero no puede ser la shard key. Las consultas geoespaciales usarán scatter-gather.

### 3.3 Infraestructura requerida para activar sharding

```
3 × Config Server (CSRS)  ← metadatos del cluster
2 × mongos (routers)       ← punto de entrada para los drivers
N × Shard Replica Sets     ← nodos de datos (cada shard = un Replica Set)
```

Costo estimado: ~10 contenedores adicionales, ~6 GB RAM extra.

---

## 4. Seguridad

### 4.1 Modelo de roles PostgreSQL

```
admin_siniestros  ─── ALL PRIVILEGES en schema proyecto
      │
  etl_writer  ─────── INSERT, UPDATE, DELETE, TRUNCATE en schema proyecto
      │
   lector  ──────────── SELECT en schema proyecto
      │
  dashboard_user (LOGIN, LIMIT 10) ── rol: lector
  etl_user       (LOGIN, LIMIT 5)  ── rol: etl_writer
  replicator     (LOGIN, LIMIT 3)  ── solo REPLICATION, sin acceso a datos
```

### 4.2 Modelo de usuarios MongoDB

| Usuario | Base de datos | Rol | Límite |
|---|---|---|---|
| `mongo_admin` | admin | root | N/A |
| `etl_mongo` | siniestros_nosql | readWrite | N/A |
| `dashboard_mongo` | siniestros_nosql | read | N/A |

### 4.3 Aislamiento de red

- Todas las bases de datos exponen puertos **solo en `127.0.0.1`** (no en `0.0.0.0`).
- La comunicación entre servicios usa la red interna Docker `siniestros_net` (bridge).
- Solo el dashboard expone el puerto 8501 en la red del host.

```yaml
# Puertos seguros (docker-compose.yml):
postgres:  "127.0.0.1:5432:5432"   # solo localhost
mongodb:   "127.0.0.1:27017:27017" # solo localhost
dashboard: "8501:8501"              # acceso público necesario
```

### 4.4 Pendientes para producción

| Mejora | Descripción | Prioridad |
|---|---|---|
| SSL/TLS PostgreSQL | Cifrado de conexiones con certificados X.509 | 🔴 Alta |
| SSL/TLS MongoDB | `net.tls` en mongod.conf con CA interna | 🔴 Alta |
| pgaudit | Auditoría de DDL/DML en PostgreSQL | 🟡 Media |
| MongoDB audit log | `auditLog.destination: file` en mongod.conf | 🟡 Media |
| Secrets manager | Reemplazar `.env` con Docker Secrets o Vault | 🟡 Media |

---

## 5. Secuencia de levantamiento completo

```bash
# Reset total (borra datos)
docker compose down -v

# 1. Bases de datos
docker compose up -d postgres mongodb mongodb2 mongodb3

# 2. Esperar healthchecks (~30s)
docker compose ps

# 3. Inicializar Replica Set MongoDB
docker compose up -d mongo-setup
docker compose logs mongo-setup  # verificar "✅ Replica Set inicializado"

# 4. Clonar standby PostgreSQL
docker compose up -d postgres_standby

# 5. Pipeline ETL (1k/país para test; ETL_MAX_ROWS=0 para full)
docker compose run --rm etl python main.py

# 6. Dashboard → http://localhost:8501
docker compose up -d dashboard
```

---

## 6. Archivos de configuración (resumen)

```
config/
├── postgresql.conf       — WAL replication primary PG
├── pg_hba.conf           — control de acceso PG (solo red interna)
├── init-standby.sh       — entrypoint pg_basebackup + hot_standby
├── mongod.conf           — replSet + security + performance
├── keyfile               — auth inter-nodos MongoDB (base64)
├── mongo-entrypoint.sh   — copia keyfile con chmod 400 (fix Windows)
├── mongo-rs-init.js      — rs.initiate() + colecciones + índices + usuarios
└── sharding-commands.js  — diseño documentado, comandos listos (NO ejecutar en demo)
```

---

*Documentación generada: 1 de junio de 2026*
*Sprint 1 completado — Brechas 1–5 cerradas*
