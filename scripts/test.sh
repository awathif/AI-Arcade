#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for svc in gateway mystery kitchen quiz; do
  echo "== $svc tests =="
  "$svc/.venv/bin/python" -m pytest "$svc/tests" -q
done
(cd nuxt && npm run build)
python3 -m unittest shared.test_core -v
