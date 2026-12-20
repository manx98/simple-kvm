#!/bin/sh
set -eu
cd -P -- "$(dirname -- "$0")"
app="$PWD/KVM.PYZ"
if [ ! -r "$app" ]; then
    echo "KVM.PYZ not found next to START.SH" >&2
    exit 1
fi
py=$(command -v python3) || {
    echo "Install Python 3.6 or later first." >&2
    exit 1
}
if [ "$(id -u)" -eq 0 ] || [ -n "${KVM_NO_SUDO:-}" ]; then
    exec "$py" "$app" "$@"
fi
exec sudo -- "$py" "$app" "$@"
