#!/bin/sh
set -eu
cd "$(dirname "$0")"
(cd web && npm ci --no-audit --no-fund && npm run test && npm run build)
touch web/dist/.keep
go test ./...
go build -trimpath -o simple-kvm-control .
