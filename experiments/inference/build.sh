#!/usr/bin/env bash
# Run from repository root in the disposable build container.
set -euo pipefail
mode=${1:?expected stock or inferred}
case "$mode" in stock|inferred) ;; *) exit 2 ;; esac
export LC_ALL=C
lab=${LAB:-/tmp/obs}
repo=$PWD
mkdir -p "$lab/$mode"
cd "$lab/$mode"
file=${TARBALL:-$lab/postgresql-18.6.tar.bz2}
if [[ ! -f "$file" ]]; then
    curl -fSL --retry 3 -o "$file" https://ftp.postgresql.org/pub/source/v18.6/postgresql-18.6.tar.bz2
fi
printf '555610c24d53e4316da5b7d3fc25c279d96856d5e0e23ee308c328c5fa881d9f  %s\n' "$file" | sha256sum -c -
if [[ ! -e src/configure ]]; then
    mkdir -p src
    tar xjf "$file" --strip-components=1 -C src
fi
cd src
if [[ ! -f GNUmakefile ]]; then
    ./configure --prefix="$lab/$mode/binroot" --with-icu --without-readline --without-llvm > ../configure.log
fi
if [[ $mode == inferred ]]; then
    (cd "$repo" && python3 -B -m experiments.inference.compile --src "$lab/$mode/src")
fi
make -s -j"${JOBS:-6}" > ../make.log
make -s install > ../install.log
"$lab/$mode/binroot/bin/postgres" --version
