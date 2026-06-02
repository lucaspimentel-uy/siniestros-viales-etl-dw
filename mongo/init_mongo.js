// ============================================================
// INIT MONGODB — Siniestros Viales
// UTEC ITR Norte 2026
// ============================================================
// Se ejecuta automáticamente al iniciar el contenedor MongoDB.
// Crea la colección con validación de esquema JSON Schema.
// Vocabulario de gravedad (4 categorías): fatal | grave | leve | solo_danos
// ============================================================

db = db.getSiblingDB("siniestros_nosql");

// Guard: en modo Replica Set, el setup lo maneja mongo-rs-init.js (servicio mongo-setup).
// Si el Replica Set ya está iniciado, este script sale sin hacer nada para evitar
// conflictos con el PRIMARY recién elegido.
try {
  const rsStatus = rs.status();
  if (rsStatus.ok === 1) {
    print("[init_mongo] Replica Set activo detectado — setup delegado a mongo-setup service.");
    quit(0);
  }
} catch (e) {
  // rs.status() falla si no hay Replica Set configurado → modo standalone → continuar
}

// Crear colección con validación de esquema
db.createCollection("accidentes", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: ["fecha", "pais", "tipo_accidente", "gravedad", "ubicacion"],
      properties: {
        fecha: {
          bsonType: "date",
          description: "Fecha del siniestro — requerida"
        },
        hora: {
          bsonType: ["string", "null"]
        },
        pais: {
          bsonType: "string",
          enum: ["Uruguay", "Brasil", "España"],
          description: "País de origen del registro"
        },
        tipo_accidente: {
          bsonType: "string"
        },
        gravedad: {
          bsonType: ["string", "null"],
          enum: ["fatal", "grave", "leve", "solo_danos", null],
          description: "Gravedad — vocabulario controlado 4 categorías (grave=NULL para Brasil)"
        },
        ubicacion: {
          bsonType: "object",
          required: ["pais"],
          properties: {
            pais: { bsonType: "string" },
            region: { bsonType: ["string", "null"] },
            municipio: { bsonType: ["string", "null"] },
            coordenadas: {
              bsonType: ["object", "null"],
              properties: {
                type: { bsonType: "string", enum: ["Point"] },
                coordinates: {
                  bsonType: "array",
                  minItems: 2,
                  maxItems: 2,
                  description: "Orden GeoJSON obligatorio: [longitud, latitud]"
                }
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

// Índice geoespacial 2dsphere — obligatorio para Q9 (consultas espaciales)
// Orden de coordenadas: [longitud, latitud] — GeoJSON estándar
db.accidentes.createIndex({ "ubicacion.coordenadas": "2dsphere" });

// Índices para consultas analíticas frecuentes (Q1–Q10)
db.accidentes.createIndex({ "pais": 1, "fecha": 1 });
db.accidentes.createIndex({ "gravedad": 1 });
db.accidentes.createIndex({ "tipo_accidente": 1 });

print("✅ MongoDB inicializado correctamente — colección 'accidentes' lista.");
print("   Gravedad: fatal | grave | leve | solo_danos (grave=NULL para Brasil)");
print("   Índice 2dsphere: ubicacion.coordenadas ([lng, lat])");
