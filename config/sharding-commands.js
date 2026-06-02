// ============================================================
// sharding-commands.js — Diseño documentado de Sharding MongoDB
// Proyecto LIDIA | UTEC ITR Norte 2026
//
// ESTADO: DISEÑO DOCUMENTADO — NO EJECUTAR EN ENTORNO LOCAL
//
// Activar cuando el volumen supere la capacidad del Replica Set actual
// (actualmente ~9.3M documentos). Umbral sugerido: >50M documentos
// o cuando las consultas Q9 (geoespaciales) excedan 5s de latencia.
//
// PREREQUISITO: reemplazar el Replica Set por un Sharded Cluster:
//   - 3 × Config Server Replica Set (CSRS)
//   - 2 × mongos (routers)
//   - N × Shard Replica Sets (mínimo 2 shards)
//
// INFRAESTRUCTURA ADICIONAL en docker-compose.yml:
//   configsvr1/2/3  → mongod --configsvr --replSet configReplSet
//   mongos          → mongos --configdb configReplSet/configsvr1:27019,...
//   shard1/2        → mongod --shardsvr --replSet shard1ReplSet
//
// COSTO ESTIMADO: ~10 contenedores adicionales, ~6 GB RAM extra
// ============================================================


// ── Paso 1: Conectar al mongos (NO al mongod directo) ─────
// mongosh "mongodb://mongo_admin:<pass>@mongos:27017/?authSource=admin"


// ── Paso 2: Registrar los shards ──────────────────────────
sh.addShard("shard1ReplSet/shard1:27018");
sh.addShard("shard2ReplSet/shard2:27018");


// ── Paso 3: Habilitar sharding en la base de datos ────────
sh.enableSharding("siniestros_nosql");


// ── Paso 4: Shard key compuesta ───────────────────────────
// Justificación del diseño (CLAUDE.md §3.5):
//
//   { "ubicacion.pais": 1, "_id": "hashed" }
//
//   - "ubicacion.pais" → data locality por país.
//     Las consultas Q1–Q10 filtran por país — co-localizar datos
//     del mismo país en el mismo shard reduce cross-shard scatter.
//
//   - "_id": "hashed" → distribución uniforme DENTRO de cada país.
//     Brasil concentra ~89% del volumen total. Sin el componente
//     hashed, todos los documentos de Brasil irían al mismo shard
//     creando un hot shard. El hash sobre _id distribuye las
//     inserciones de Brasil de forma uniforme entre los shards.
//
//   LIMITACIÓN: el índice 2dsphere sobre "ubicacion.coordenadas"
//   (usado en Q9) es COMPATIBLE con sharding pero NO puede ser la
//   shard key (los índices geoespaciales no soportan hashing).
//   Las consultas Q9 seguirán funcionando via scatter-gather.

sh.shardCollection(
  "siniestros_nosql.accidentes",
  { "ubicacion.pais": 1, "_id": "hashed" }
);


// ── Paso 5: Verificar distribución ────────────────────────
sh.status();
db.getSiblingDB("siniestros_nosql").accidentes.getShardDistribution();


// ── Paso 6: Actualizar MONGO_URI en .env ──────────────────
// Después de activar sharding, los drivers deben conectarse al
// mongos (router), NO al mongod directamente.
//
// Nueva MONGO_URI (reemplazar en .env):
// mongodb://<user>:<pass>@mongos:27017/?authSource=siniestros_nosql&readPreference=secondaryPreferred
