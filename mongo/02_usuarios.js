// ============================================================
// USUARIOS MONGODB — Seguridad
// Proyecto LIDIA | UTEC ITR Norte 2026
// ============================================================
// Ejecutar como admin conectado a la base de datos admin.
// Idempotente: verifica existencia antes de crear.
// ============================================================

// Cambiar al contexto de la base operacional
db = db.getSiblingDB("siniestros_nosql");

// ------------------------------------------------------------
// 1. Usuario solo lectura (dashboard Streamlit)
// ------------------------------------------------------------
const dashExists = db.getUser("dashboard_mongo");
if (!dashExists) {
    db.createUser({
        user: "dashboard_mongo",
        pwd:  "dash_mongo_2026",
        roles: [{ role: "read", db: "siniestros_nosql" }],
        customData: {
            descripcion: "Usuario solo lectura para dashboard Streamlit",
            proyecto: "LIDIA - UTEC 2026"
        }
    });
    print("✅ Usuario 'dashboard_mongo' creado (rol: read)");
} else {
    print("ℹ️  Usuario 'dashboard_mongo' ya existe — sin cambios");
}

// ------------------------------------------------------------
// 2. Usuario lectura/escritura (pipeline ETL)
// ------------------------------------------------------------
const etlExists = db.getUser("etl_mongo");
if (!etlExists) {
    db.createUser({
        user: "etl_mongo",
        pwd:  "etl_mongo_2026",
        roles: [{ role: "readWrite", db: "siniestros_nosql" }],
        customData: {
            descripcion: "Usuario lectura/escritura para pipeline ETL",
            proyecto: "LIDIA - UTEC 2026"
        }
    });
    print("✅ Usuario 'etl_mongo' creado (rol: readWrite)");
} else {
    print("ℹ️  Usuario 'etl_mongo' ya existe — sin cambios");
}

// ------------------------------------------------------------
// 3. Verificación
// ------------------------------------------------------------
print("\n=== Usuarios en siniestros_nosql ===");
const users = db.getUsers();
users.users.forEach(u => {
    print(`  ${u.user}  →  roles: ${JSON.stringify(u.roles.map(r => r.role))}`);
});
