#!/usr/bin/env bash
# Optional: Ubuntu 24.04 amd64. apt authenticates its package indices.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
mkdir -p .tools/debs
cd .tools/debs
if [[ ! -x ../cross/usr/bin/riscv64-unknown-elf-gcc ]]; then
  apt-get download gcc-riscv64-unknown-elf=13.2.0-11ubuntu1+12 binutils-riscv64-unknown-elf=2.42-1ubuntu1+6
fi
sha256sum -c <<'HASHES'
d42d42efdaa0563155d0e1263675852255b20864cc525db9265247a5dec2ce30  binutils-riscv64-unknown-elf_2.42-1ubuntu1+6_amd64.deb
47d4670801c391c65513e2002a19280c6bbdba158f5a467ac5100bff813de0e3  gcc-riscv64-unknown-elf_13.2.0-11ubuntu1+12_amd64.deb
HASHES
dpkg-deb -x binutils-riscv64-unknown-elf_2.42-1ubuntu1+6_amd64.deb ../cross
dpkg-deb -x gcc-riscv64-unknown-elf_13.2.0-11ubuntu1+12_amd64.deb ../cross
../cross/usr/bin/riscv64-unknown-elf-gcc --version
