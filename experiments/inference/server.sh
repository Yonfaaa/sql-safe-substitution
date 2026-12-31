#!/usr/bin/env bash
# One disposable data directory per build, socket-only access.
set -euo pipefail
mode=$1
case "$mode" in stock|inferred) ;; *) exit 2 ;; esac
lab=${LAB:-/tmp/obs}/$mode
export PATH=$lab/binroot/bin:$PATH
export PGHOST=$lab/socket PGPORT=56444 PGUSER=postgres PGDATABASE=postgres
export PGDATA=$lab/pgdata LC_ALL=C
case "$2" in
start)
    install -d -o postgres -g postgres -m 700 "$PGHOST" "$PGDATA"
    if [[ ! -f "$PGDATA/PG_VERSION" ]]; then
        gosu postgres initdb -D "$PGDATA" --encoding=UTF8 --locale=C -A trust >/dev/null
    fi
    gosu postgres pg_ctl -s -w -l "$PGDATA/server.log" -o "-F -h '' -p $PGPORT -k $PGHOST -c max_parallel_workers_per_gather=0 -c jit=off -c work_mem=64MB -c shared_buffers=256MB -c autovacuum=off" start
    psql -XAtc 'select version()'
    ;;
stop) gosu postgres pg_ctl -w -m fast stop ;;
load)
    for suite in "${@:3}"; do
        db=${suite//\//_}
        createdb "$db"
        subdir=experiments/inference/workloads
        if [[ $suite == profile ]]; then subdir=$subdir/extra; fi
        (cd "$subdir/data/$suite"
         psql -Xq -v ON_ERROR_STOP=1 -d "$db" -f load.sql
         if [[ $suite != pgexercises && $suite != profile ]]; then
             psql -Xq -v ON_ERROR_STOP=1 -d "$db" -f "$OLDPWD/experiments/inference/workloads/build_indexes.sql"
         fi)
    done ;;
*) exit 2 ;;
esac
