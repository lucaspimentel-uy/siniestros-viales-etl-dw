#!/usr/bin/env bash
# ==============================================================
# backup.sh — Respaldo de PostgreSQL + MongoDB + configuración
# Proyecto LIDIA | UTEC ITR Norte 2026
#
# Uso:
#   bash scripts/backup.sh              # backup completo
#   bash scripts/backup.sh --config-only # solo archivos de config
#
# Requisitos: Docker corriendo con los contenedores del proyecto.
# Los backups se guardan en backups/<timestamp>/
# ==============================================================

set -euo pipefail

# --- Configuración ---------------------------------------------------
BACKUP_ROOT="$(cd "$(dirname "$0")/.." && pwd)/backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_DIR="${BACKUP_ROOT}/${TIMESTAMP}"

PG_CONTAINER="siniestros_postgres"
PG_USER="siniestros_user"
PG_DB="siniestros_db"

MONGO_CONTAINER="siniestros_mongodb"
MONGO_USER="mongo_admin"
MONGO_PASS="mongo_pass_2026"
MONGO_DB="siniestros_nosql"

CONFIG_FILES=(".env" "docker-compose.yml" "sql/init.sql" "sql/02_roles.sql" "mongo/init_mongo.js" "mongo/02_usuarios.js")

# --- Helpers ---------------------------------------------------------
log() { echo "[$(date '+%H:%M:%S')] $*"; }
ok()  { echo "[$(date '+%H:%M:%S')] ✓ $*"; }
err() { echo "[$(date '+%H:%M:%S')] ✗ $*" >&2; exit 1; }

# --- Verificar Docker ------------------------------------------------
check_container() {
    docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -q true \
        || err "Contenedor '$1' no está corriendo. Ejecutá: docker compose up -d"
}

# --- Backup PostgreSQL -----------------------------------------------
backup_postgres() {
    log "Iniciando backup PostgreSQL..."
    mkdir -p "${BACKUP_DIR}/postgres"

    docker exec "${PG_CONTAINER}" \
        pg_dump -U "${PG_USER}" -d "${PG_DB}" --format=custom \
        > "${BACKUP_DIR}/postgres/${PG_DB}_${TIMESTAMP}.dump"

    local size
    size=$(du -sh "${BACKUP_DIR}/postgres/${PG_DB}_${TIMESTAMP}.dump" | cut -f1)
    ok "PostgreSQL → ${BACKUP_DIR}/postgres/${PG_DB}_${TIMESTAMP}.dump (${size})"
}

# --- Backup MongoDB --------------------------------------------------
backup_mongo() {
    log "Iniciando backup MongoDB..."
    mkdir -p "${BACKUP_DIR}/mongo"

    docker exec "${MONGO_CONTAINER}" \
        mongodump \
            --username "${MONGO_USER}" \
            --password "${MONGO_PASS}" \
            --authenticationDatabase admin \
            --db "${MONGO_DB}" \
            --archive \
        > "${BACKUP_DIR}/mongo/${MONGO_DB}_${TIMESTAMP}.archive"

    local size
    size=$(du -sh "${BACKUP_DIR}/mongo/${MONGO_DB}_${TIMESTAMP}.archive" | cut -f1)
    ok "MongoDB → ${BACKUP_DIR}/mongo/${MONGO_DB}_${TIMESTAMP}.archive (${size})"
}

# --- Backup archivos de configuración --------------------------------
backup_config() {
    log "Copiando archivos de configuración..."
    mkdir -p "${BACKUP_DIR}/config"

    local project_root
    project_root="$(cd "$(dirname "$0")/.." && pwd)"

    for f in "${CONFIG_FILES[@]}"; do
        local src="${project_root}/${f}"
        local dest="${BACKUP_DIR}/config/$(basename "${f}")"
        if [ -f "${src}" ]; then
            cp "${src}" "${dest}"
            ok "  ${f}"
        else
            echo "  [SKIP] ${f} no encontrado"
        fi
    done
}

# --- Main ------------------------------------------------------------
main() {
    mkdir -p "${BACKUP_DIR}"
    log "Backup iniciado → ${BACKUP_DIR}"
    echo "----------------------------------------"

    if [[ "${1:-}" == "--config-only" ]]; then
        backup_config
    else
        check_container "${PG_CONTAINER}"
        check_container "${MONGO_CONTAINER}"
        backup_postgres
        backup_mongo
        backup_config
    fi

    echo "----------------------------------------"
    ok "Backup completo en: ${BACKUP_DIR}"
    du -sh "${BACKUP_DIR}"
}

main "$@"
