#!/bin/sh
set -eu

if [ -n "${CACHE_DIR:-}" ]; then
    mkdir -p "$CACHE_DIR"
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"
