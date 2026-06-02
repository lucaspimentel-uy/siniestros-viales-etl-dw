#!/bin/bash
# ============================================================
# mongo-entrypoint.sh — Entrypoint para nodos del Replica Set
# Proyecto LIDIA | UTEC ITR Norte 2026
#
# Solución al problema de permisos del keyfile en Docker/Windows:
# Docker Desktop en Windows monta archivos sin permisos Unix 400.
# MongoDB exige chmod 400 en el keyfile o rechaza el arranque.
# Este script copia el keyfile a /tmp con los permisos correctos.
# ============================================================
set -e

echo "[mongo-entrypoint] Configurando keyfile con permisos 400..."
cp /etc/mongod/keyfile /tmp/mongod-keyfile
chmod 400 /tmp/mongod-keyfile
chown mongodb:mongodb /tmp/mongod-keyfile 2>/dev/null || true

echo "[mongo-entrypoint] Keyfile listo. Arrancando mongod..."
exec /usr/local/bin/docker-entrypoint.sh mongod --config /etc/mongod/mongod.conf
