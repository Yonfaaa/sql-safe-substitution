# PostgreSQL upstream checks

Use the builds from the parent directory. From the repository root, the
offline check needs Python 3.9 or newer.

~~~sh
python3 -B experiments/inference/upstream/audit.py
~~~

For a fresh run on Linux, use an unprivileged account or run as root in
the build container with gosu or su-exec and its postgres account. Set
LAB to the build root (default /tmp/obs). Each run initializes a private
UTF-8 cluster in /tmp, listens only on its own Unix socket, then stops
the server and removes the cluster. Use an output directory outside the
snapshot. The --public-only and --regression-only flags select one test
collection.

~~~sh
out=$(mktemp -d)
for mode in stock off uniform single full
do
  python3 -B experiments/inference/upstream/run.py "$mode" --out "$out" || exit 1
done
python3 -B experiments/inference/upstream/audit.py --out "$out"
~~~

The PostgreSQL 18.6 serial installcheck target invokes pg_regress with
parallel_schedule, --max-concurrent-tests=20 and --max-connections=1.
The runner calls the same driver in a private output directory with the
build's original SQL, loadable test module and expected files. Stock
uses unmodified sources. The other runs use one executable and select
congru.mode through PGOPTIONS. The TAP log and CSV record each scheduled
test. An exact match yields exit status 0, ordinary differences yield 1,
and an incomplete schedule fails the runner. A nonempty regression.diffs
retains the driver's unified diff. The audit checks that each changed
line is inside a QUERY PLAN block bounded by its header and row count.
It also checks the SQL, schedule and reference digests across builds.

The separate public examples comprise seven reported queries and four
controls from four public reports, plus nine examples from two upstream
patches. Several patch examples also occur in the regression schedule.
The two collections have separate denominators. Source URLs appear in
public.sql and the source fields in public.json identify entries in
the bibliography in paper/main.tex. Temporary tables and the name fujii_t avoid collisions.
For the last two examples, we run the SELECT statements from the
published EXPLAIN tests. Each query runs before its plan is collected.

Each allowed entry lists alternative result bags. Each inner list is
empty or contains one row in psql's unaligned format. The window count
includes all rows in its original partition, and DISTINCT ON chooses
the lowest id before applying the filter. For grouped decimal and JSON
values, any member may represent its class. Filtering the representative
may yield an empty bag or the passing representative with the entire
count. Matching one of these alternatives determines validity without
consulting the result of a control query. The auditor recomputes that
test from saved rows, checks the input and oracle hashes, and requires
a plan for every case.
