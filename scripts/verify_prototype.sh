#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
bash scripts/test.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_usb_isp.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_j1_update.py -v
temp_update=$(mktemp -d)
trap 'rm -rf -- "$temp_update"' EXIT
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror firmware/update/receive.c tests/test_update.c -o "$temp_update/update"
"$temp_update/update"
make -s -C firmware check
make -s -C firmware test
python3 -B hardware/schematic/draw.py --check
python3 -B hardware/schematic/test_schematic.py
python3 -B scripts/check_design.py
python3 -B hardware/enclosure/verify.py
