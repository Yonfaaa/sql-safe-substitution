#!/bin/sh
# Replay in two preloaded databases. Keep COPY text in a private temp directory.
set -eu
export LC_ALL=C
cd "$(dirname "$0")"
data=${DATA:-data}
out=${OUT:-data/stock}
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/result" "$tmp/sorted" "$tmp/plan" "$tmp/err"; rmdir "$tmp"' EXIT
command -v psql >/dev/null
psql_run() {
    psql -X -v ON_ERROR_STOP=1 -qAt -c "$settings" "$@"
}
settings="SET statement_timeout = '${TIMEOUT:-60s}'; SET max_parallel_workers_per_gather = 0;
SET jit = off; SET work_mem = '64MB'; SET default_transaction_read_only = on;
${SETTINGS:-}"
psql --version > "$out/environment.txt"
printf '%s\n' "$settings" >> "$out/environment.txt"
printf 'suite\tquery\tstatus\trows\tbag_sha256\n' > "$out/runs.tsv"
for suite in ${SUITES:-tpch tpcds}
do
    case "$suite" in
        tpch) export PGDATABASE=${TPCH_DB:-tpch} ;;
        tpcds) export PGDATABASE=${TPCDS_DB:-tpcds} ;;
        pgexercises) export PGDATABASE=${EXERCISES_DB:-pgexercises} ;;
        *) exit 1 ;;
    esac
    psql_run -c 'SELECT version(), current_database(), datcollate FROM pg_database WHERE datname=current_database()' >> "$out/environment.txt"
    for file in "$data/$suite"/queries/*.sql
    do
        q=$(basename "$file" .sql)
        sql=$(sed 's/;[[:space:]]*$//' "$file")
        rows=NA
        digest=NA
        if psql_run -c "EXPLAIN (COSTS OFF, FORMAT JSON) $sql" > "$tmp/plan" 2> "$tmp/err"
        then
            gzip -nc "$tmp/plan" > "$out/$suite-$q.json.gz"
            if psql_run -c "COPY ($sql) TO STDOUT" > "$tmp/result" 2> "$tmp/err"
            then
                status=ok
                rows=$(wc -l < "$tmp/result" | tr -d ' ')
                sort "$tmp/result" > "$tmp/sorted"
                digest=$(sha256sum "$tmp/sorted" | cut -d ' ' -f 1)
            else
                status=execution_error
            fi
        else
            status=plan_error
        fi
        if [ "$status" != ok ]
        then
            if grep -q 'statement timeout' "$tmp/err"
            then
                status=timeout
            fi
            cp "$tmp/err" "$out/$suite-$q.err"
        fi
        printf '%s\t%s\t%s\t%s\t%s\n' "$suite" "$q" "$status" "$rows" "$digest" | tee -a "$out/runs.tsv"
    done
done
