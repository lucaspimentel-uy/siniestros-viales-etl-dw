// ============================================================
// mongo-rs-init.js — Inicialización del Replica Set MongoDB
// Proyecto LIDIA | UTEC ITR Norte 2026
//
// Ejecutado por el servicio mongo-setup (one-shot) después de
// que los 3 nodos estén corriendo.
// Flujo:
//   1. rs.initiate() con 3 miembros
//   2. Espera elección del PRIMARY (hasta 60s)
//   3. Crea colección 'accidentes' con schema validador
//   4. Crea índices (2dsphere + analíticos)
//   5. Crea usuarios etl_mongo y dashboard_mongo
// ============================================================

// Conectar al nodo primario candidato
const adminDb = db.getSiblingDB("admin");

// ── 1. Iniciar el Replica Set ──────────────────────────────
print("[rs-init] Iniciando replica set siniestros-rs...");

let rsStatus;
try {
  rsStatus = rs.status();
  if (rsStatus.ok === 1) {
    print("[rs-init] Replica set ya iniciado — saltando rs.initiate()");
  }
} catch (e) {
  // rs.status() falla si el set no está iniciado → iniciarlo
  const result = rs.initiate({
    _id: "siniestros-rs",
    members: [
      { _id: 0, host: "mongodb:27017",  priority: 2 },
      { _id: 1, host: "mongodb2:27017", priority: 1 },
      { _id: 2, host: "mongodb3:27017", priority: 0, arbiterOnly: true }
    ]
  });
  print("[rs-init] rs.initiate() →", JSON.stringify(result));
}

// ── 2. Esperar elección del PRIMARY ───────────────────────
print("[rs-init] Esperando elección del PRIMARY (hasta 60s)...");
let attempts = 0;
while (attempts < 30) {
  try {
    const status = rs.status();
    const primary = status.members.find(m => m.stateStr === "PRIMARY");
    if (primary) {
      print("[rs-init] PRIMARY elegido:", primary.name);
      break;
    }
  } catch (e) { /* todavía no hay status */ }
  print("[rs-init] Sin PRIMARY aún... intento", (attempts + 1) + "/30");
  sleep(2000);
  attempts++;
}

// ── 3. Crear colección 'accidentes' con schema validador ──
print("[rs-init] Creando colección accidentes...");

const opDb = db.getSiblingDB(process.env.MONGO_DB || "siniestros_nosql");

try {
  opDb.createCollection("accidentes", {
    validator: {
      $jsonSchema: {
        bsonType: "object",
        required: ["fecha", "pais", "tipo_accidente", "gravedad", "ubicacion"],
        properties: {
          fecha:          { bsonType: "date" },
          hora:           { bsonType: ["string", "null"] },
          pais:           { bsonType: "string", enum: ["Uruguay", "Brasil", "España"] },
          tipo_accidente: { bsonType: "string" },
          gravedad: {
            bsonType: ["string", "null"],
            enum: ["fatal", "grave", "leve", "solo_danos", null],
            description: "Vocabulario controlado — 4 categorías (grave=NULL para Brasil)"
          },
          ubicacion: {
            bsonType: "object",
            required: ["pais"],
            properties: {
              pais:      { bsonType: "string" },
              region:    { bsonType: ["string", "null"] },
              municipio: { bsonType: ["string", "null"] },
              coordenadas: {
                bsonType: ["object", "null"],
                properties: {
                  type:        { bsonType: "string", enum: ["Point"] },
                  coordinates: { bsonType: "array", minItems: 2, maxItems: 2,
                                  description: "Orden GeoJSON: [longitud, latitud]" }
                }
              }
            }
          }
        }
      }
    },
    validationLevel: "moderate",
    validationAction: "warn"
  });
  print("[rs-init] Colección accidentes creada.");
} catch (e) {
  if (e.codeName === "NamespaceExists") {
    print("[rs-init] Colección accidentes ya existe — OK");
  } else {
    throw e;
  }
}

// ── 4. Crear índices ───────────────────────────────────────
print("[rs-init] Creando índices...");
opDb.accidentes.createIndex({ "ubicacion.coordenadas": "2dsphere" });
opDb.accidentes.createIndex({ "pais": 1, "fecha": 1 });
opDb.accidentes.createIndex({ "gravedad": 1 });
opDb.accidentes.createIndex({ "tipo_accidente": 1 });
print("[rs-init] Índices creados (2dsphere, pais+fecha, gravedad, tipo_accidente).");

// ── 5. Crear usuarios de aplicación ───────────────────────
print("[rs-init] Creando usuarios de aplicación...");

const ETL_USER  = process.env.MONGO_ETL_USER       || "etl_mongo";
const ETL_PASS  = process.env.MONGO_ETL_PASSWORD   || "etl_mongo_2026";
const DASH_USER = process.env.MONGO_DASHBOARD_USER || "dashboard_mongo";
const DASH_PASS = process.env.MONGO_DASHBOARD_PASSWORD || "dash_mongo_2026";
const DB_NAME   = process.env.MONGO_DB             || "siniestros_nosql";

function crearUsuario(db, user, pwd, role) {
  const existing = db.getUser(user);
  if (!existing) {
    db.createUser({
      user: user, pwd: pwd,
      roles: [{ role: role, db: DB_NAME }],
      customData: { proyecto: "LIDIA UTEC 2026" }
    });
    print("[rs-init] Usuario creado:", user);
  } else {
    print("[rs-init] Usuario ya existe:", user);
  }
}

crearUsuario(opDb, ETL_USER,  ETL_PASS,  "readWrite");
crearUsuario(opDb, DASH_USER, DASH_PASS, "read");

print("[rs-init] ✅ Replica Set inicializado correctamente.");
print("[rs-init]    Replica Set: siniestros-rs");
print("[rs-init]    Nodos: mongodb (PRIMARY) | mongodb2 (SECONDARY) | mongodb3 (ARBITER)");
print("[rs-init]    Colección: accidentes | Índices: 4 | Usuarios: 2");
