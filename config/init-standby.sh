#!/bin/bash
# ============================================================
# init-standby.sh — Entrypoint del standby PostgreSQL
# Proyecto LIDIA | UTEC ITR Norte 2026
#
# Flujo:
#   1. Espera que el primary acepte conexiones de replicación
#   2. Limpia PGDATA si hay datos previos (re-ejecución idempotente)
#   3. Ejecuta pg_basebackup (-R -Xs) — clona primary + genera standby.signal
#   4. Arranca PostgreSQL en modo hot_standby
# ============================================================
set -e

PRIMARY_HOST="${PRIMARY_HOST:-postgres}"
PRIMARY_PORT="${PRIMARY_PORT:-5432}"
PGDATA="${PGDATA:-/var/lib/postgresql/data}"

echo "[standby] Esperando que el primary esté disponible en $PRIMARY_HOST:$PRIMARY_PORT..."
until pg_isready -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U replicator -q; do
  echo "[standby] Primary no disponible todavía. Reintentando en 5s..."
  sleep 5
done

echo "[standby] Primary disponible. Iniciando pg_basebackup..."

# Limpiar directorio si tiene datos de una ejecución previa
if [ -f "$PGDATA/PG_VERSION" ]; then
  echo "[standby] Directorio existente detectado — limpiando para pg_basebackup..."
  rm -rf "${PGDATA:?}"/*
fi

PGPASSWORD="$REPLICATION_PASSWORD" pg_basebackup \
  -h "$PRIMARY_HOST" \
  -p "$PRIMARY_PORT" \
  -U replicator \
  -D "$PGDATA" \
  -Fp \
  -Xs \
  -P \
  -R

echo "[standby] pg_basebackup completado. standby.signal y primary_conninfo escritos."
echo "[standby] Arrancando PostgreSQL en modo hot_standby..."

exec docker-entrypoint.sh postgres \
  -c hot_standby=on \
  -c primary_conninfo="host=$PRIMARY_HOST port=$PRIMARY_PORT user=replicator password=$REPLICATION_PASSWORD"
