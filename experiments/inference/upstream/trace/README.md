# Planner decisions in the upstream schedule

From this directory, run the archived comparison with Python 3.9 or newer.
The optional source check verifies each SQL span directly against the files
in the PostgreSQL 18.6 release.

~~~sh
python3 -B compare.py
python3 -B compare.py --source /tmp/obs/inferred/src/src/test/regress/sql
~~~

To repeat collection on the inferred build, use a fresh output directory.
The clusters use the same setup and official schedule as the parent runner.

~~~sh
out=$(mktemp -d)
python3 -B collect.py --out "$out"
python3 -B compare.py --out "$out"
~~~

Each mode runs in a new cluster. Trace collection adds NOTICE messages to
client output. Only the separate runs without tracing serve as regression
comparisons. PostgreSQL logs the current statement on each NOTICE, including
the application name set by pg_regress. A line in a mode's JSONL file lists
test name, session ordinal, session log line, statement SHA-256, site, allow
bit, visited transfers, visits where full and single transfer tables differ,
and detail. Each session ordinal identifies a distinct pair of backend PID
and session ID. Server logs remain in the private temporary cluster. The
statement digest trims only outer whitespace and normalizes CRLF to LF.

The source event records the native predicate decision immediately before
the push or having check in that session. The added event records actual
insertion following a copy check. Neither enters the denominator of checks.
Comparisons pair checks by script, statement digest, site and ordinal within
that triple. The three unpaired statements per mode in stats.sql include
run-specific timestamps. A different transfer at a visited call does not
imply a different decision on the whole expression.

The all sample includes client-generated queries. The literal subset requires
the statement to occur byte-for-byte in its own SQL script after newline
normalization. For each digest literal.json records the first matching line,
zero-based byte offset, byte count and initial keyword, plus selected example
texts. The select subset requires SELECT as the initial keyword. The logged
SQL is the outer command, so a single ALTER or SELECT can trigger several
planning operations. Counts of checks and counts of texts answer distinct
questions. A permission alone does not establish a plan change or speedup.
