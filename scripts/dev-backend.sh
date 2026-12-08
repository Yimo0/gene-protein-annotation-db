#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/../backend"
exec python -m flask --app wsgi run -p 5000 "$@"
