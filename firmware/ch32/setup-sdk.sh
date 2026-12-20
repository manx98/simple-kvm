#!/usr/bin/env bash
# Download only the required, pinned WCH files. Never run any SDK scripts.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
sha=af1c85f9dada11d71ceaa8866b8874399567e97e
manifest=$PWD/ch32/sdk.sha256
dst=$PWD/.tools/ref
if [[ -d "$dst/EVT/EXAM" ]] && (cd "$dst/EVT/EXAM" && sha256sum --check --status "$manifest"); then
  echo "WCH $sha: checksums OK"
  exit
fi
if [[ -e "$dst" ]]; then
  echo 'Existing SDK incomplete or modified. Move .tools/ref aside or specify SDK=.../EVT/EXAM.' >&2
  exit 1
fi
mkdir -p .tools
tmp=$(mktemp -d "$PWD/.tools/wch.XXXXXX")
git init -q "$tmp"
git -C "$tmp" remote add origin https://github.com/openwch/ch32x035.git
git -C "$tmp" config remote.origin.promisor true
git -C "$tmp" config remote.origin.partialclonefilter blob:none
git -C "$tmp" fetch --depth=1 --filter=blob:none --no-tags origin "$sha"
test "$(git -C "$tmp" rev-parse FETCH_HEAD)" = "$sha"
mapfile -t paths < <(awk '{print "EVT/EXAM/" $2}' "$manifest")
git -C "$tmp" -c core.hooksPath=/dev/null checkout "$sha" -- "${paths[@]}"
(cd "$tmp/EVT/EXAM" && sha256sum --check "$manifest")
mv -T "$tmp" "$dst"
