#!/bin/sh
set -eu
cd "$(dirname "$0")"
cmd=${FREECAD_CMD:-}
if [ -z "$cmd" ]; then
  cmd=$(command -v freecad.cmd || command -v freecadcmd || command -v FreeCADCmd) || {
    echo 'FreeCADCmd required (tested on FreeCAD 1.1.4).' >&2
    exit 1
  }
fi
# FreeCADCmd can report a Python exception and still exit zero: require a new success marker.
log=$(mktemp)
trap 'rm -f "$log"' EXIT
if ! PYTHONDONTWRITEBYTECODE=1 "$cmd" -c "import runpy; runpy.run_path('build.py')" >"$log" 2>&1 || ! grep -q SIMPLE_KVM_BUILD_OK "$log"; then
  tr '\r' '\n' < "$log" | tail -40 >&2
  exit 1
fi
grep -o 'SIMPLE_KVM_BUILD_OK.*' "$log"

python3 verify.py
