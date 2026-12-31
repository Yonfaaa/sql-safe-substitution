# Public workload inputs

Use Python 3.12 on Linux x86-64 and an isolated PostgreSQL cluster. These scripts
replay all 22 TPC-H-derived and 99 TPC-DS-derived queries shipped by DuckDB
1.4.4 (source ID `6ddac802ff`) and all 62 read-only PGExercises queries.
The same DS queries run at two scale factors.
The templates, literal values and query numbers come directly from
`tpch_queries()` and `tpcds_queries()`. The generator copies their bytes
without translating the SQL, choosing templates or modifying constants.
These are derived workloads. The experiment reports no official TPC scores.

## Sources and redistribution

The upstream source trees are [tpch](https://github.com/duckdb/duckdb/tree/v1.4.4/extension/tpch)
and [tpcds](https://github.com/duckdb/duckdb/tree/v1.4.4/extension/tpcds).
The Python distribution of DuckDB and the two extension wheels list the MIT
license. DuckDB checks the signatures on the extension binaries when loading
them. The TPC owns its [benchmark specifications and tools](https://www.tpc.org/tpc_documents_current_versions/current_specifications5.asp).
This archive contains the generator scripts, input hashes and run records.
SQL templates and table files remain in the local, ignored `data` directory.

[PGExercises](https://github.com/AlisdairO/pgexercises/tree/c226557fd393c6c977d4ec398caa5a4cec2089c4)
is a PostgreSQL tutorial by Alisdair Owens. Its two-clause BSD license
accompanies the locally generated files. We sort every exercise file by path
and extract the exact bytes between `|QUERY|` and `|ANSWER|`. We exclude the
entire updates chapter (nine exercises). The load script uses the upstream
`cd` schema and the original data, primary keys, foreign keys and indexes.
It omits role grants, the site-specific database setting and the obsolete
`default_with_oids` setting. It adds COPY boundaries for the split data files.
The generated manifest lists every exercise path, including all exclusions.

## Generate and check

Run from this directory. The data generator uses one thread, one in-memory
DuckDB connection per workload and DuckDB's generated table definitions.

```sh
python -m pip install -r requirements.txt
python generate.py
python generate.py --suite tpcds --scale 1 --data data/sf1
python pgexercises.py
python audit.py --inputs-only
```

The input manifests contain SHA-256 hashes of the engine, extension, load script,
every query and each table's CSV file. Byte-for-byte binary hashes are specific
to the wheel platform and Python ABI. The archived run used the Linux x86-64
Python 3.12 wheels. The checks also compare the complete template numbering,
the two scales' DS query texts and table counts.

## Load and replay

Use four fresh private databases, a UTF-8 cluster with C locale and standard
libpq settings. In particular, run `psql` from each data directory so that
relative `\copy` paths resolve. The following sequence reproduces the standalone
stock PostgreSQL smoke test. The main experiment uses its own server and driver
with the same inputs.

```sh
set -eu
createdb tpch
createdb tpcds
createdb tpcds1
createdb pgexercises
(cd data/tpch && psql -X -d tpch -f load.sql)
(cd data/tpcds && psql -X -d tpcds -f load.sql)
(cd data/sf1/tpcds && psql -X -d tpcds1 -f load.sql)
psql -X -d pgexercises -f data/pgexercises/load.sql
SUITES=pgexercises OUT=data/exercises sh replay.sh
OUT=data/stock sh replay.sh
for db in tpch tpcds tpcds1
do
    psql -X -v ON_ERROR_STOP=1 -d "$db" -f build_indexes.sql
done
OUT=data/indexed sh replay.sh
DATA=data/sf1 SUITES=tpcds TPCDS_DB=tpcds1 OUT=data/indexed1 sh replay.sh
python audit.py --output data/rerun.json
```

The index rule builds one nonunique B-tree on each integer or bigint column
whose name ends in `key` or `_sk`. All runs disable JIT and parallel workers,
use 64 MB work memory and set a 60-second timeout per statement. Optional
`SETTINGS` appends session settings to both plan and result sessions. Each
query produces a separate costs-off JSON plan. The runner removes the
terminating semicolon to wrap the same SQL in `COPY (...) TO STDOUT`. It
sorts the resulting PostgreSQL text rows bytewise and hashes their concatenation
with duplicates intact. This digest ignores row order. A difference under
ties, approximate arithmetic or unordered limits requires separate inspection.
An empty result is counted separately. The standalone exercise measures
portability and coverage. Its digests provide a consistency check, not a
semantic oracle.

The bundled `stock.json` records inputs and observations, including timeout
messages. Inspect fresh runs with `audit.py --output data/rerun.json`.
To verify from the archive alone that the main planner driver consumed
all input statements in source order, run `python audit.py --planner ../results`.
This compares the driver's normalized query hashes for every workload. The
driver removes outer whitespace and the trailing semicolon before execution.
Running `audit.py` without arguments checks exact equality to the full local
snapshot. Plan hashes, environment details and timeout outcomes may vary when
replaying the experiment on another server.
