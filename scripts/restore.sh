#!/usr/bin/env bash
# ==============================================================
# restore.sh — Recuperación desde backup
# Proyecto LIDIA | UTEC ITR Norte 2026
#
# Uso:
#   bash scripts/restore.sh <directorio_backup>
#   Ejemplo: bash scripts/restore.sh backups/20260521_143000
#
# ADVERTENCIA: sobrescribe todos los datos actuales en la BD.
# ==============================================================

set -euo pipefail

PG_CONTAINER="siniestros_postgres"
PG_USER="siniestros_user"
PG_DB="siniestros_db"

MONGO_CONTAINER="siniestros_mongodb"
MONGO_USER="mongo_admin"
MONGO_PASS="mongo_pass_2026"
MONGO_DB="siniestros_nosql"

log() { echo "[$(date '+%H:%M:%S')] $*"; }
ok()  { echo "[$(date '+%H:%M:%S')] ✓ $*"; }
err() { echo "[$(date '+%H:%M:%S')] ✗ $*" >&2; exit 1; }

check_container() {
    docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -q true \
        || err "Contenedor '$1' no está corriendo. Ejecutá: docker compose up -d"
}

# --- Validar argumento -----------------------------------------------
BACKUP_DIR="${1:-}"
[ -z "${BACKUP_DIR}" ] && err "Uso: bash scripts/restore.sh <directorio_backup>"
[ -d "${BACKUP_DIR}" ] || err "Directorio no encontrado: ${BACKUP_DIR}"

log "Restaurando desde: ${BACKUP_DIR}"
echo "----------------------------------------"

# --- Restaurar PostgreSQL --------------------------------------------
PG_DUMP=$(ls "${BACKUP_DIR}/postgres/"*.dump 2>/dev/null | head -1)
if [ -n "${PG_DUMP}" ]; then
    check_container "${PG_CONTAINER}"
    log "Restaurando PostgreSQL desde $(basename "${PG_DUMP}")..."

    # Eliminar y recrear la BD para restauración limpia
    docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -c \
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${PG_DB}' AND pid <> pg_backend_pid();" postgres

    docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -c \
        "DROP DATABASE IF EXISTS ${PG_DB};" postgres

    docker exec "${PG_CONTAINER}" psql -U "${PG_USER}" -c \
        "CREATE DATABASE ${PG_DB} OWNER ${PG_USER};" postgres

    docker exec -i "${PG_CONTAINER}" \
        pg_restore -U "${PG_USER}" -d "${PG_DB}" --no-owner --role="${PG_USER}" \
        < "${PG_DUMP}"

    ok "PostgreSQL restaurado"
else
    log "[SKIP] No se encontró dump de PostgreSQL en ${BACKUP_DIR}/postgres/"
fi

# --- Restaurar MongoDB -----------------------------------------------
MONGO_ARCHIVE=$(ls "${BACKUP_DIR}/mongo/"*.archive 2>/dev/null | head -1)
if [ -n "${MONGO_ARCHIVE}" ]; then
    check_container "${MONGO_CONTAINER}"
    log "Restaurando MongoDB desde $(basename "${MONGO_ARCHIVE}")..."

    docker exec -i "${MONGO_CONTAINER}" \
        mongorestore \
            --username "${MONGO_USER}" \
            --password "${MONGO_PASS}" \
            --authenticationDatabase admin \
            --db "${MONGO_DB}" \
            --drop \
            --archive \
        < "${MONGO_ARCHIVE}"

    ok "MongoDB restaurado"
else
    log "[SKIP] No se encontró archive de MongoDB en ${BACKUP_DIR}/mongo/"
fi

echo "----------------------------------------"
ok "Restauración completa desde: ${BACKUP_DIR}"
