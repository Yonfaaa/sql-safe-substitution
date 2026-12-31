# Monitoring dashboard case study

This workload targets an application in which many charts join per-sample
measurements by server and sample ID while a user selects a time range.
It is a purposive case study. The distribution of SQL across dashboards
does not estimate query frequency in other applications.

## Inventory

The source is [pg_profile 4.16](https://github.com/zubkov-andrei/pg_profile/tree/0e80bd0251cf1603b72504dc693f78382563495f/grafana).
The archive includes all six dashboards' JSON fields named `rawSql` in file
order and depth-first document order. This definition includes raw SQL used
for annotations and controls. Other front-end configuration fields are out
of scope. Every slot has its original path, source file digest and exact
string in `slots.json.gz`, with the upstream license in `LICENSE.pg_profile`.

There are 163 slots and 104 distinct raw strings. The main driver trims
outer whitespace and the final semicolon, leaving 103 distinct executed
statements per range. The manifest preserves duplicate slots to recover
the dashboard structure. The two windows reuse the same templates.

## Offline replay

Run from this directory with Python 3.12. The main experiment can restore
the packaged SQL into an empty UTF-8 database without installing extensions.

```sh
python -B dashboard.py
createdb profile
PGDATABASE=profile sh smoke.sh
```

The smoke script loads `data/profile/load.sql` and executes all 326 queries
in the same database. Use `data/profile/queries` for the full window and
`data/narrow/queries` for its final tenth. The driver can validate its
statement IDs and hashes against the manifest with
`python -B dashboard.py --planner ../../results` when both JSONL files
are available.

The snapshot contains 201 samples with increasing timestamps. The server
parameter is 1. Full and narrow intervals cover (1, 201] and (181, 201].
Each time boundary falls 500 ms after its corresponding sample, matching
the dashboard's strict predecessor lookup. The binder expands Grafana's
time filters, sets the four optional text filters to empty strings, and
uses `IO` as the event category. No optional wait-sampling extension or
activity subsampling was enabled. The corresponding charts remain in the
inventory, including those returning zero rows.

## Provenance and fresh sampling

We used a private, network-isolated PostgreSQL 18.7 Alpine instance, a C
locale and stock pg_profile sampling of the instance itself. No user
workload was attached. Samples record the monitor's activity, database
background activity and startup state. The fixture does not represent a
production server's activity levels. The dashboard SQL and schema come
from the application. The two observation windows and server setup come
from this experiment.

The export keeps the 15 relations referenced by the SQL, column types,
nullability, primary keys, local constraints, partitions, indexes, a view
and the SQL function used to read settings. It omits other extension
objects, foreign keys, defaults and triggers needed for writes. Two
vacuum charts also read the target server's built-in `pg_database`.
Like all monitoring snapshots, a new run has different times and counters.
Use the packaged snapshot for matched comparisons.

The following Linux Docker commands collect a new fixture in an isolated
instance. Run in a separate copy of this directory because `--snapshot`
replaces the compressed input and its manifest. The pinned release
archive and source ZIP are SHA-256 checked before use.

```sh
set -eu
python -B dashboard.py --download
docker run --name profile-collector --rm -d --network none \
  -v "$PWD:/w" -w /w -e POSTGRES_HOST_AUTH_METHOD=trust \
  -e POSTGRES_INITDB_ARGS="--locale=C --encoding=UTF8" postgres:18.7-alpine \
  -c listen_addresses= -c shared_preload_libraries=pg_stat_statements \
  -c track_io_timing=on
until docker exec profile-collector pg_isready -U postgres
do
    sleep 1
done
docker exec profile-collector sh -c 'tar xzf data/pg_profile.tar.gz -C "$(pg_config --sharedir)/extension"'
docker exec profile-collector psql -XAt -U postgres -f collect.sql
docker exec profile-collector psql -XqAt -v ON_ERROR_STOP=1 -U postgres -f export.sql -o data/repository.sql
docker stop profile-collector
python -B dashboard.py --snapshot data/repository.sql
```
