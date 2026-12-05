#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for svc in gateway mystery kitchen quiz; do
  python3 -m venv "$svc/.venv"
  "$svc/.venv/bin/python" -m pip install --upgrade pip
  "$svc/.venv/bin/python" -m pip install -e ./shared
  if [[ "$svc" == mystery ]]; then
    "$svc/.venv/bin/python" -m pip install -e './mystery[test]'
  else
    "$svc/.venv/bin/python" -m pip install -r "$svc/requirements.txt"
  fi
done
(cd nuxt && npm ci)
printf '\nSetup complete. Copy .env.example to .env and set long random JWT_SECRET and INTERNAL_SECRET values before starting.\n'
