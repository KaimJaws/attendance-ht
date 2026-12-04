#!/bin/sh
# =============================================================================
# Entrypoint idempotente del contenedor `web` (Django + Gunicorn)
# Escuela Bolivariana "Humberto Tejera" — Mérida
# =============================================================================
set -eu

log() { printf '[entrypoint] %s\n' "$*"; }

DATA_DIR="${APP_DATA_DIR:-/data}"

if [ "${1:-}" != "gunicorn" ] || [ "${SKIP_INIT:-false}" = "true" ]; then
    exec "$@"
fi

# --- 1. Llave secreta persistida en /data ------------------------------------
if [ -z "${DJANGO_SECRET_KEY:-}" ]; then
    KEY_FILE="${DATA_DIR}/secret_key"
    if [ ! -s "${KEY_FILE}" ]; then
        log "Generando DJANGO_SECRET_KEY nueva (primera instalación)..."
        (umask 077; python -c "import secrets; print(secrets.token_urlsafe(64))" > "${KEY_FILE}")
    fi
    DJANGO_SECRET_KEY="$(cat "${KEY_FILE}")"
    export DJANGO_SECRET_KEY
fi

# --- 2. Espera activa a PostgreSQL ------------------------------------------
if [ -n "${POSTGRES_HOST:-}" ]; then
    log "Esperando a PostgreSQL en ${POSTGRES_HOST}:${POSTGRES_PORT:-5432}..."
    python - <<'PY'
import os, sys, time
import psycopg

deadline = time.time() + int(os.environ.get("DB_WAIT_TIMEOUT", "90"))
while True:
    try:
        psycopg.connect(
            host=os.environ["POSTGRES_HOST"],
            port=os.environ.get("POSTGRES_PORT", "5432"),
            dbname=os.environ.get("POSTGRES_DB", "attendance_ht"),
            user=os.environ.get("POSTGRES_USER", "attendance_ht"),
            password=os.environ.get("POSTGRES_PASSWORD", ""),
            connect_timeout=3,
        ).close()
        break
    except Exception as exc:
        if time.time() > deadline:
            print(f"[entrypoint] ERROR: la base de datos no respondió: {exc}", file=sys.stderr)
            sys.exit(1)
        time.sleep(2)
PY
    log "Base de datos disponible."
fi

# --- 3. Migraciones ----------------------------------------------------------
log "Aplicando migraciones..."
python manage.py migrate --noinput

# --- 4. Archivos estáticos ---------------------------------------------------
log "Recopilando archivos estáticos..."
(umask 022; python manage.py collectstatic --noinput --clear >/dev/null)
chmod -R a+rX "${DJANGO_STATIC_ROOT:-/app/staticfiles}"

# --- 5. Datos iniciales esenciales (idempotente) -----------------------------
log "Cargando configuración y administrador inicial..."
python manage.py bootstrap_initial

# --- 6. Datos de demostración opcionales (una sola vez) ----------------------
SEED_MARKER="${DATA_DIR}/.demo_seeded"
if [ "${SEED_DEMO_DATA:-false}" = "true" ] && [ ! -f "${SEED_MARKER}" ]; then
    log "Sembrando datos de demostración escolares (solo esta vez)..."
    python seed.py
    touch "${SEED_MARKER}"
fi

log "Inicialización completa. Arrancando: $*"
exec "$@"
