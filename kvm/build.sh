#!/bin/sh
set -eu
cd "$(dirname "$0")"
(cd web && npm ci --no-audit --no-fund && npm test && npm run build)
(cd python && python3 -m unittest discover -s tests -q)
exec python3 python/build.py --full --xz "$@"
