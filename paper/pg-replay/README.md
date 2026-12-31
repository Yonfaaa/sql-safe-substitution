# Independent Stock PostgreSQL 18.6 and 18.7 Multiset Replay

This directory archives the independent ground-truth replay on unmodified
official `postgres:18.6-alpine` and `postgres:18.7-alpine` images referenced
in Appendices C.3--C.4 of the paper. Both stock releases completed all 389
real-world query executions with zero multiset discrepancies relative to the
archived `off`, `single`, and `full` runs, reproduced all 7 reported wrong
answers, and passed all 13 controls.

## Real-World Workload Summary

| Suite | Distinct Queries | Executions / Version | Nonempty | Bag Discrepancies vs. Archive |
| --- | ---: | ---: | ---: | ---: |
| TPC-H (SF 0.1) | 22 | 22 | 22 | 0 |
| TPC-DS (SF 0.1) | 99 | 99 | 81 | 0 |
| PGExercises | 62 | 62 | 62 | 0 |
| `pg_profile` (All 200 & Last 20 intervals) | 103 | 206 | 90 + 90 | 0 |
| **Total** | **286** | **389** | **345** | **0** |

Each execution verifies the SQL digest, extracts rows via PostgreSQL text
`COPY`, hashes each row with SHA-256, sorts the row hashes to preserve
multiset multiplicities, and hashes the sorted list. Row ordering also
matched identically between stock 18.6 and 18.7 (only unordered PGExercises
query 045 changed row order relative to the archived `off` run while keeping
identical multiset contents across all 34 rows).

## Barrier and Public Bug-Report Checks

Archived plans and outputs are stored in `186-barriers.json`,
`187-barriers.json`, `186-cases.json`, and `187-cases.json`:

- **TPC-DS Q78 barrier check:** Materializing the three grouped CTEs moves
  `d_year = 2000` above the CTE scans and returns the exact same 100 rows as
  native pushdown on both 18.6 and 18.7.
- **PostgreSQL Bug #19713 barrier check:** Adding `OFFSET 0` prevents
  pushing `scale(k) = 1` below `WindowAgg` and restores the correct count `2`
  (versus native wrong answer `1`).
- **20 public bug-report and control queries:** Both stock releases fail on
  all 7 reported wrong-answer queries (3 Malis #19619 decimal queries,
  1 Liu #19713 window query, 1 Fujii ordered `DISTINCT ON` query, and
  2 Qin #19649 `jsonb` queries) and pass all 13 controls.

## Reproducing the Replay

Requires Docker, Node.js, and the generated workload inputs under
`experiments/inference/workloads/data` and
`experiments/inference/workloads/extra/data` (see
`experiments/inference/workloads/README.md`). Run from the repository root:

```powershell
node paper/pg-replay/check.mjs inputs
$workloads = (Resolve-Path experiments/inference/workloads).Path
foreach ($v in '18.6','18.7') {
    $name = 'congru-recheck-' + $v.Replace('.','')
    docker run --rm -d --name $name --network none --shm-size 512m `
      -e POSTGRES_HOST_AUTH_METHOD=trust `
      -e 'POSTGRES_INITDB_ARGS=--locale=C --encoding=UTF8' `
      --mount "type=bind,source=$workloads,target=/inputs,readonly" `
      "postgres:$v-alpine" postgres -c listen_addresses= `
      -c max_parallel_workers_per_gather=0 -c jit=off `
      -c work_mem=64MB -c shared_buffers=256MB -c timezone=UTC
    for ($i=0; $i -lt 60; $i++) {
        docker exec -u postgres $name sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -q'
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    Get-Content -Raw -Encoding UTF8 paper/pg-replay/load.sql |
      docker exec -i -u postgres $name psql -XqAt -d postgres
}
node paper/pg-replay/check.mjs 186 187
node paper/pg-replay/check.mjs barriers
docker stop congru-recheck-186 congru-recheck-187
```
